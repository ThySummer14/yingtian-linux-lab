"""Inspect fixed MilinOS release members without extracting files or executing their contents."""

import hashlib
import io
import re
import struct
import tarfile
import zipfile
from contextlib import ExitStack

from deploy import milin
from deploy.common import file_sha, require

CONSUMER = "anland-consumer-source.tar.gz"
HYBRIS = "MilinOS-libhybris-source.tar.gz"
DAEMON = "MilinOS-display-daemon-source.zip"
BLENDER = "MilinOS-blender-changes.zip"
INDEX = "source-files.tsv"
PINS = {
    CONSUMER: "a8dd1e89aad3356f91cd6afa45595ff7bf9acdc106d5706a0153184e6201dc60",
    HYBRIS: "658c47937d403b18dc40b642ea04a33f3120df03850f2298a025407be4e8ca06",
    DAEMON: "102c27cc3c866cc26642616d3629785dffbf9d154f6f348bf30c1fa8fc0d3dec",
    BLENDER: "9f8de28699195a7170bf022354ca74246a2288855f4768ac0d068e31f20d5f08",
    INDEX: "b0da1e0296e4b21e44b38b7b006311a76c62cba8cd18287ab5699310f86de1c4",
}
BASE = "var/lib/milin-trial/"
LIB = "usr/lib/aarch64-linux-gnu/"
CUSTOM = "root/blender-shadow-lab/bin/blender-one"
DISTRO = "usr/bin/blender"
FFMPEG = "usr/bin/ffmpeg"
CODEC = LIB + "libavcodec.so.62.11.100"
SHIM = "root/shimdir/libvulkan.so.1"
WSI = "root/shimdir/libanland_wsi.so"
ELFS = {CUSTOM, DISTRO, FFMPEG, CODEC, SHIM, WSI}
TEXT = {
    BASE + "session.sh",
    BASE + "check.sh",
    BASE + "desktop.sh",
    "root/blender-zcwin.sh",
    "usr/local/bin/blender",
    "usr/local/bin/blender-safe",
    "usr/share/applications/blender.desktop",
    "var/lib/dpkg/status",
    "usr/local/bin/milin-enc",
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_member(archive, member, limit=4 << 20):
    require(member.isfile() and 0 < member.size <= limit, "Unexpected member type or size")
    return archive.extractfile(member).read()


def elf(raw):
    header = struct.unpack_from("<16sHHIQQQIHHHHHH", raw)
    require(header[0].startswith(b"\x7fELF\x02\x01") and header[2] == 183, "Expected AArch64 ELF")
    section = struct.Struct("<IIQQQQIIQQ")
    require(header[11] == section.size and 0 < header[12] < 512, "Invalid section table")
    rows = [section.unpack_from(raw, header[6] + i * section.size) for i in range(header[12])]
    tables = [r for r in rows if r[1] == 6]
    require(len(tables) == 1 and tables[0][6] < len(rows), "Missing dynamic section")
    dyn = tables[0]
    strings = rows[dyn[6]]
    require(strings[1] == 3, "Missing string table")
    pool = raw[strings[4] : strings[4] + strings[5]]
    needed = []
    for tag, off in struct.iter_unpack("<qQ", memoryview(raw)[dyn[4] : dyn[4] + dyn[5]]):
        if not tag:
            break
        if tag == 1:
            name = pool[off : pool.index(0, off)].decode("ascii")
            require(re.fullmatch(r"lib[\w+.-]+|ld-linux-aarch64\.so\.1", name), "Unexpected shared library")
            needed.append(name)
    require(needed, "Missing dependencies")
    return {
        "bytes": len(raw),
        "sha256": sha(raw),
        "needed_count": len(needed),
        "needed_subset": sorted(
            n
            for n in needed
            if n.startswith(
                (
                    "libvulkan.",
                    "libavcodec.",
                    "libavformat.",
                    "libhybris-",
                    "libwayland-",
                    "libx264.",
                    "libx265.",
                )
            )
        ),
    }


class Parts:
    """Read the two original parts in order. The combined archive never reaches disk."""

    def __init__(self, handles):
        self.handles = iter(handles)
        self.current = next(self.handles)

    def read(self, size):
        chunk = self.current.read(size)
        if not chunk:
            self.current = next(self.handles, self.current)
            chunk = self.current.read(size)
        return chunk


def inspect_system(folder):
    items, binaries, flags, apks = {}, {}, {}, 0
    with ExitStack() as stack:
        stream = Parts([stack.enter_context((folder / n).open("rb")) for n in milin.PARTS])
        with tarfile.open(fileobj=stream, mode="r|gz", bufsize=1 << 17) as archive:
            for member in archive:
                archive.members.clear()
                path = member.name.removeprefix("./")
                require(path != "run/blender", "Unexpected pre-existing launcher")
                apks += int(path.lower().endswith(".apk") and member.isfile())
                if path in TEXT:
                    require(path not in items, "Duplicate script")
                    items[path] = read_member(archive, member)
                if path not in ELFS:
                    continue
                require(path not in binaries, "Duplicate executable")
                raw = read_member(archive, member, 108 << 20)
                binaries[path] = elf(raw)
                if path == CODEC:
                    flags["codec_strings"] = [
                        f"{codec}_{api}"
                        for codec in ("h264", "hevc")
                        for api in ("vaapi", "vulkan", "v4l2m2m", "mediacodec")
                        if f"{codec}_{api}\0".encode() in raw
                    ]
                    flags["mediacodec_build_option"] = b"--enable-mediacodec" in raw
                if path in (CUSTOM, SHIM, WSI):
                    flags[path] = [
                        key
                        for key in (
                            "ANLAND_ZEROCOPY",
                            "ANLAND_VK_DISPATCH_SELF",
                            "ANLAND_EXTENT",
                            "ANLAND_WSI",
                            "ANLAND_WSI_DIAG",
                            "libanland_wsi.so",
                        )
                        if key.encode() + b"\0" in raw
                    ]
                del raw
    require(items.keys() == TEXT and binaries.keys() == ELFS, "Incomplete system archive")
    return items, binaries, flags, apks


def has_codec(data):
    return any(
        s in data
        for s in (
            b"AMediaCodec_",
            b"Landroid/media/MediaCodec;",
            b"android.media.MediaCodec",
            b"milin-enc",
        )
    )


def inspect_support(folder):
    scripts, menus = {}, []
    client = None
    with tarfile.open(folder / milin.SUPPORT, mode="r|gz") as outer:
        for part in outer:
            if part.name not in {"seed.tar.gz", "control.tar.gz", "android.tar.gz"}:
                continue
            with tarfile.open(fileobj=outer.extractfile(part), mode="r|gz", bufsize=1 << 17) as inner:
                for member in inner:
                    key = member.name.removeprefix("./")
                    if part.name == "control.tar.gz" and key in {"control.sh", "console-user.sh"}:
                        scripts[key] = read_member(inner, member)
                    if (
                        part.name == "seed.tar.gz"
                        and (
                            key.endswith("milin-start-blender.desktop")
                            or key.endswith("/contents/ui/main.qml")
                            and "/org.milin." in key
                        )
                        and b"/bin/bash /run/blender" in read_member(inner, member)
                    ):
                        menus.append(key)
                    if key.endswith(".apk") and member.isfile():
                        require(key.endswith("/com.anland.consumer.apk") and client is None, "Unexpected APK")
                        with zipfile.ZipFile(io.BytesIO(read_member(inner, member))) as app:
                            native = app.read("lib/arm64-v8a/libanland_consumer.so")
                            client = {
                                "image_reader": b"AImageReader_" in native,
                                "uses_mediandk": b"libmediandk.so" in native,
                                "codec_markers": any(
                                    has_codec(app.read(n))
                                    for n in app.namelist()
                                    if n.endswith((".dex", ".so"))
                                ),
                            }
    require(
        client
        and b"control.sh boot" in scripts["console-user.sh"]
        and b"/var/lib/milin-trial/session.sh" in scripts["control.sh"],
        "Missing console path",
    )
    require(len(set(menus)) == 5 and sum(n.endswith(".desktop") for n in menus) == 1, "Menu changed")
    return client


def source_evidence(folder):
    for name, digest in PINS.items():
        require(file_sha(folder / name) == digest, "Source supplement changed")
    with tarfile.open(folder / CONSUMER) as archive:
        app = any(
            has_codec(read_member(archive, m))
            for m in archive
            if m.isfile() and m.size and m.name.endswith((".c", ".h", ".cpp", ".java", ".kt"))
        )
    with zipfile.ZipFile(folder / DAEMON) as archive:
        service = any(
            has_codec(archive.read(n))
            for n in archive.namelist()
            if n.endswith((".c", ".h", ".cpp", ".java", ".kt"))
        )
    with tarfile.open(folder / HYBRIS) as archive:
        layer = archive.extractfile("libhybris/compat/media/media_codec_layer.cpp").read()
    with zipfile.ZipFile(folder / BLENDER) as archive:
        require(b"partial source changes" in archive.read("README.txt"), "Review source coverage")
    versions = {}
    for line in (folder / INDEX).read_text(encoding="utf-8").splitlines():
        fields = line.split("\t")
        if fields[0] in ("blender", "ffmpeg") and fields[3].endswith(".orig.tar.xz"):
            require(fields[2] == "MilinOS-v7-distro-source-01.zip", "Source volume changed")
            versions[fields[0]] = fields[1]
    require(set(versions) == {"blender", "ffmpeg"}, "Missing distribution sources")
    return {
        "versions": versions,
        "generic_hybris_media_layer": b"android::MediaCodec::" in layer,
        "consumer_codec_markers": app,
        "display_daemon_codec_markers": service,
    }
