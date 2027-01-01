"""Rebuild with the release's NDK versions. Never load a distributed ELF."""

import os
import struct
import subprocess
from pathlib import Path


def sections(binary):
    raw = binary.read_bytes()
    if raw[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", raw, 18)[0] != 183:
        raise ValueError("Expected AArch64 ELF64")
    (start,) = struct.unpack_from("<Q", raw, 40)
    size, count, table = struct.unpack_from("<HHH", raw, 58)
    if size != 64 or not 0 < table < count < 256 or start + count * size > len(raw):
        raise ValueError("Unexpected section table")
    sections = [struct.unpack_from("<IIQQQQIIQQ", raw, start + i * size) for i in range(count)]
    names = sections[table]
    strings = raw[names[4] : names[4] + names[5]]
    out = {}
    for offset, kind, flags, addr, pos, length, link, info, alignment, unit in sections[1:]:
        key = strings[offset : strings.index(b"\0", offset)].decode("ascii")
        if not key or key in out or (kind != 8 and pos + length > len(raw)):
            raise ValueError("Unexpected section")
        data = b"" if kind == 8 else raw[pos : pos + length]
        out[key] = (kind, flags, addr, length, link, info, alignment, unit, data)
    return out


def match(source, shipped, ndk, opt, libraries, flags, output):
    before = sections(shipped)
    note = before[".note.android.ident"][-1]
    api = struct.unpack_from("<I", note, 20)[0]
    tag = note[24:88].split(b"\0", 1)[0].decode("ascii")
    (cc,) = (ndk / "toolchains/llvm/prebuilt").glob("*/bin/clang")
    # The link order affects even the order of imports and their call sites.
    args = [cc, "--target=aarch64-linux-android" + str(api), opt, *flags, source.name, *libraries, "-o", output]
    subprocess.run(args, cwd=source.parent, timeout=45, check=True, capture_output=True)
    after = sections(output)
    delta = sorted(key for key in set(before) | set(after) if before.get(key) != after.get(key))
    allocated = [key for key in delta if (before.get(key, (0, 0))[1] | after.get(key, (0, 0))[1]) & 2]
    revision = (ndk / "source.properties").read_text().split("Pkg.Revision = ")[1].splitlines()[0]
    if revision != {"r27c": "27.2.12479018", "r29": "29.0.14206865"}.get(tag):
        raise ValueError("Toolchain differs from Android note")
    return {
        "api": api,
        "tag": tag,
        "revision": revision,
        "options": [opt, *flags, source.name, *libraries],
        "identical": output.read_bytes() == shipped.read_bytes(),
        "differing_sections": delta,
        "differing_allocated_sections": allocated,
    }


def configuration(name):
    if name == "o3_npu_sidecar":
        return (
            "NDK27_HOME",
            "-O3",
            [],
            [
                "-fPIE",
                "-pie",
                "-Wl,--dynamic-linker=/system/bin/linker64",
                "-Wl,--allow-shlib-undefined",
                "-Wl,-rpath,/vendor/lib64:/system/lib64",
                "-ldl",
                "-lm",
            ],
        )
    if name == "o3_aidl_audio_sink":
        return ("NDK27_HOME", "-O2", ["-lm", "-ldl"], [])
    if name == "o3_aidl_audio_source":
        return ("NDK29_HOME", "-O2", ["-lm"], ["-ldl"])
    return ("NDK29_HOME", "-O2", ["-ldl"], [])


def compare(folder, out):
    result = {}
    for binary in sorted(folder.glob("*.distributed")):
        name = binary.stem
        key, opt, libs, flags = configuration(name)
        ndk = Path(os.environ[key]).resolve()
        result[name] = match(folder / (name + ".c"), binary, ndk, opt, libs, flags, out / name)
    return result
