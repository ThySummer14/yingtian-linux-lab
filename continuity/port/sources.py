"""Stage pinned public sources for the host tests. Never invoke upstream build scripts."""

import hashlib
import http.client
import io
import tarfile
import urllib.request
from pathlib import Path

COMMON = "94eea72791a46ef45beed8cf144c044858704dd1"
GSI = "63930c348c4f4274aa4d85f96084ba36cde1b33d"
MODEM = "82001e0dda82970f44f74f47e6aae6321c7a58d3"
MICODE = "b0fd01e5735d1c276e360a7b68480d9f4309d43c"

ARCHIVE = "https://codeload.github.com/oosexgang/hxnu-mainline-kernel/tar.gz/"
RAW = "https://raw.githubusercontent.com/"
STUB = RAW + f"oosexgang/hxnu-modem-engine/{MODEM}/kernel/"
MALI = RAW + (
    f"MiCode/Xiaomi_Kernel_OpenSource/{MICODE}/xring-modules/drivers/gpu/arm/"
    "avalon_r56p0-15bet0/midgard/include/uapi/gpu/arm/midgard/"
)
# File names and contents are pinned independently of tar timestamps and compression.
ARCHIVES = {
    "common": ("kernel.tgz", COMMON, "a99809b14e7207c816cf63f1353805bf926f3a5124b407cee9187aca210c3c01"),
    "gsi": ("gsi.tgz", GSI, "65d4c3971805c5971f92057cd196422f32a005123cd051c77b3a16a20dc534ce"),
}
EXTRA = {
    "common/bsd/dev/gsi/gsi_modem.c": (
        STUB + "gsi/gsi_modem.c",
        "38f5454479ad06207c9dfacac3a24fd3b0fe6cffbe7239397e806e286c0bfa56",
    ),
    "common/osfmk/gsi/gsi_modem.h": (
        STUB + "protocol/gsi_modem.h",
        "cc9b85b77edd9c2f16ed2f6cba18217c765b2166d34015dab1b515657f2956f5",
    ),
    "mali_kbase_ioctl.h": (
        MALI + "mali_kbase_ioctl.h",
        "3b7fee842b14f87c293391f83edcfade3d9e1f1eafc17b4048bb9dddb3d0fa93",
    ),
    "mali_kbase_csf_ioctl.h": (
        MALI + "csf/mali_kbase_csf_ioctl.h",
        "afb86c308c23455445c903ddce486d0b9d2d4f2fec3f54c9d406fc2928cbe93f",
    ),
}


def selected(root, archive):
    """Read regular C/C++ inputs only. No checkout, symlinks, scripts or prebuilt artifacts."""
    trees = (
        ("bsd/", "osfmk/gsi/", "iokit/Kernel/", "tests/", "boot/loader/")
        if root == "common"
        else (
            "gsi/kernel/",
            "gsi/drivers/",
            "gsi/iokit/",
            "gsi/host/",
            "gsi/gpud/",
            "gsi/daemons/sfshow/",
            "tests/",
        )
    )
    files = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for item in tar:
            name = item.name.partition("/")[2]
            if (
                not item.isfile()
                or not name.startswith(trees)
                or not name.endswith((".c", ".cpp", ".h", ".hpp"))
            ):
                continue
            if ".." in Path(name).parts or name in files or item.size > 1024 * 1024:
                raise ValueError("unexpected source entry")
            files[name] = tar.extractfile(item).read()
    sha = hashlib.sha256()
    for name, data in sorted(files.items()):
        sha.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    return sha.hexdigest(), files


def load(directory, name, url):
    if directory is not None:
        return (directory / name).read_bytes()
    if url.startswith(RAW):
        owner, project, commit, path = url[len(RAW) :].split("/", 3)
        mirror = f"https://api.github.com/repos/{owner}/{project}/contents/{path}?ref={commit}"
        urls = (mirror, url)
    else:
        urls = (url, url.replace("/tar.gz/", "/legacy.tar.gz/"))
    for endpoint in urls:
        request = urllib.request.Request(endpoint, headers={"Accept": "application/vnd.github.raw+json"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read(12 * 1024 * 1024)
        except (OSError, http.client.HTTPException) as exc:
            if endpoint == urls[-1]:
                raise RuntimeError(f"could not fetch {name}. Use --sources with local copies") from exc


def stage(work, directory):
    for root, (name, commit, expected) in ARCHIVES.items():
        digest, files = selected(root, load(directory, name, ARCHIVE + commit))
        if digest != expected:
            raise ValueError(f"unexpected {root} sources")
        for path, data in files.items():
            target = work / root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    for name, (url, expected) in EXTRA.items():
        data = load(directory, Path(name).name, url)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"unexpected source for {name}")
        (work / name).write_bytes(data)
