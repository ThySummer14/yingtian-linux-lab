# SPDX-License-Identifier: GPL-3.0-only
"""Compile pinned Anland interface controls offline. No device, external sockets or setup scripts."""

import argparse
import hashlib
import io
import json
import os
import platform
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PINS = {
    "sdk": "1a3e56ae86a58aae0bd620d7b6ee78a5b748f3b2db3bdd92e917f7dc334e4fc7",
    "upstream": "61f98052b14a893192420a4da4c31f6debabfbffee9045290763c64b2f137e39",
    "anland-consumer-source.tar.gz": "a8dd1e89aad3356f91cd6afa45595ff7bf9acdc106d5706a0153184e6201dc60",
    "MilinOS-display-daemon-source.zip": "102c27cc3c866cc26642616d3629785dffbf9d154f6f348bf30c1fa8fc0d3dec",
    "kwin-6.6.7-milin-source.tar.gz": "3c9e5045bc435fb240c2a9b9673805481b429f35ca80098a8fff3e2a30fc52fb",
}
ROLES = {
    "producer": (
        "kwin-6.6.7-milin-source.tar.gz",
        "kwin-source/anland/",
        "libdisplay_producer/anland_device.h",
    ),
    "consumer": (
        "anland-consumer-source.tar.gz",
        "consumer/consumers/anland_v5/",
        "libdisplay_consumer/display_consumer.h",
    ),
    "daemon": ("MilinOS-display-daemon-source.zip", "rebuilt/", "libdisplay_daemon/display_daemon.h"),
}
CONTROLS = ["legacy_declined", "acquire_closed_after_timeout_and_signal", "landscape", "portrait"]


def require(ok, why):
    if not ok:
        raise ValueError(why)


def pinned(path, key):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_size <= 16 * 1024 * 1024, "invalid input")
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == PINS[key], "source digest mismatch")
    return data


def fixture(upstream):
    """Independent little-endian expectation for the C test corpus, not a single wire packet."""
    tail = (0, 0, 0, 0) if upstream else (11, 1, 201, 16)
    data = struct.pack("<10I", 7, 100, 101, 102, 200, 8, *tail)
    data += struct.pack("<4I", 5, 3, 1, 120000)
    data += struct.pack("<4IQI", 32, 5, 3, 1, 0x0102030405060708, 16)
    if not upstream:
        data += struct.pack("<2I2i56x", 1, 2, -7, 11)
        data += struct.pack("<3I2i56x", 1, 1, 2, -7, 11)
    data += struct.pack("<Iiffi", 1, 2, 1.5, 2, 7)
    data += struct.pack("<I16x", 6)
    data += struct.pack("<5I", 13, 9, 1, 3, 17)
    data += struct.pack("<2I3f", 14, 9, 2, 1, 0.75)
    data += struct.pack("<2I3f", 15, 9, -20, 30, 0)
    return data + struct.pack("<5I", 16, 9, 3, 0, 234)


def lines(body, *spans):
    source = body.replace(b"\r", b"").split(b"\n")
    return b"".join(b"\n".join(source[start - 1 : end]) + b"\n" for start, end in spans)


def member(pack, name):
    if isinstance(pack, zipfile.ZipFile):
        return pack.read(name)
    return pack.extractfile(name).read()


def prepare(work, sdk, upstream, release):
    # Never extract an archive tree. Copy only the fixed headers and selected local-I/O functions.
    (work / "upstream/common").mkdir(parents=True)
    (work / "upstream/common/protocol.h").write_bytes(pinned(upstream, "upstream"))
    with zipfile.ZipFile(io.BytesIO(pinned(sdk, "sdk"))) as source:
        for role, (archive, prefix, api) in ROLES.items():
            raw = io.BytesIO(pinned(release / archive, archive))
            with zipfile.ZipFile(raw) if archive.endswith(".zip") else tarfile.open(fileobj=raw) as pack:
                for header in ("common/protocol.h", api):
                    body = source.read("milin-sdk/include/" + role + "/" + header)
                    require(member(pack, prefix + header) == body, "release and SDK headers differ")
                    path = work / role / header
                    path.parent.mkdir(exist_ok=True, parents=True)
                    path.write_bytes(body)
                if role == "producer":
                    producer = member(pack, prefix + "libdisplay_producer/display_producer.c")
                    (work / "anland_tablet.h").write_bytes(
                        member(pack, prefix + "libdisplay_producer/anland_tablet.h")
                    )
                elif role == "consumer":
                    consumer = member(pack, prefix + "libdisplay_consumer/display_consumer.c")
                    socket_io = member(pack, prefix + "common/socket_utils.c")
                    native = member(pack, prefix + "android_consumer/app/src/main/jni/native_consumer.c")
    (work / "record.inc").write_bytes(lines(producer, (46, 54)))
    (work / "acquire.inc").write_bytes(lines(native, (1287, 1297)))
    (work / "transport.inc").write_bytes(
        lines(socket_io, (13, 39), (94, 108))
        + lines(consumer, (201, 221), (423, 499))
        + lines(producer, (286, 342), (412, 456), (682, 796), (800, 1020))
    )


def compare(host, target, upstream=False):
    require(host == target == fixture(upstream), "ABI fixture mismatch")
    return {"bytes": len(host), "sha256": hashlib.sha256(host).hexdigest()}


def check_arm64(path):
    # ELF64, little-endian, ET_REL, EM_AARCH64.
    with path.open("rb") as file:
        header = file.read(20)
    require(header[:6] == b"\x7fELF\x02\x01" and header[16:20] == b"\x01\x00\xb7\x00", "unexpected target")


def controls(result):
    rows = result.decode("ascii").splitlines()
    require(rows[:-1] == CONTROLS, "incomplete host controls")
    metrics = list(map(int, rows[-1].split()))
    require(metrics == [12, 12, 20, 2, 2], "incomplete synthetic frame run")
    return dict(zip(("frames", "delayed_fences", "touch_edges", "pen_frames", "pen_releases"), metrics))


def verify(work, toolchain):
    env = dict(os.environ, TMPDIR=str(work), CLANG_MODULE_CACHE_PATH=str(work / "modules"))

    def run(*args):
        return subprocess.run(args, cwd=work, env=env, check=True, capture_output=True, timeout=40).stdout

    def build(source, *flags):
        common = ["-Wall", "-Wextra", "-Werror", "-std=c11", *flags, HERE / source]
        run(toolchain / "clang", "--target=aarch64-linux-android30", *common, "-c", "-o", "target.o")
        check_arm64(work / "target.o")
        run("clang", *common, "-pthread", "-o", "host")
        return run("./host")

    abi = {}
    for name in (*ROLES, "upstream"):
        result = build("abi.c", "-I", name, "-D" + name.upper())
        run(toolchain / "llvm-objcopy", "--dump-section=.milin=target.bin", "target.o", "copy.o")
        abi[name] = compare(result, (work / "target.bin").read_bytes(), name == "upstream")
    result = build("relay.c", "-I.", "-Iproducer/common", "-Iproducer/libdisplay_producer")
    return {
        "schema": 1,
        "source_sha256": PINS,
        "host": {"system": platform.system(), "machine": platform.machine()},
        "cross_compile": "aarch64-linux-android30",
        "fixtures": abi,
        "host_controls": CONTROLS,
        "synthetic": controls(result),
        "physical_gpu_tested": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("sdk", "upstream", "release", "toolchain"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        with tempfile.TemporaryDirectory(dir=Path.cwd(), prefix="milin-") as tmp:
            work = Path(tmp)
            prepare(work, args.sdk, args.upstream, args.release)
            result = verify(work, args.toolchain.resolve())
    except (OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile, tarfile.TarError, KeyError):
        print("核对未完成。请检查固定源码、编译环境和测试结果。", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
