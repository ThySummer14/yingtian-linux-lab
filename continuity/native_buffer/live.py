"""Build a single NDK executable and collect an integer-only result on disposable AVDs."""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from continuity.avd import check_info
from continuity.graphics.build import NDK_REV, ROOT
from continuity.graphics.checks import PROFILES
from deploy.common import file_sha, require
from deploy.lab.android import ephemeral_target, system_image

HERE = Path(__file__).resolve().parent
REMOTE = "/data/local/tmp/yt-native-buffer"
PIXELS = "8eef6221c9c14f2430ce669fade8737fbb8b4e060fd97ac6935188d3ba32634e"
VM = "3f03e7d9ee780199d6d328958343898fec080fc40443397a846c390f49c0bafd"


def build(ndk, work):
    require(
        "Pkg.Revision = " + NDK_REV in (ndk / "source.properties").read_text().splitlines(),
        "expected NDK r30",
    )
    require(file_sha(HERE.parent / "present/pixels.hpp") == PIXELS, "pixel helper changed")
    binary = work / "native-buffer"
    subprocess.run(
        [
            ndk.resolve() / "toolchains/llvm/prebuilt/darwin-x86_64/bin/clang++",
            "--target=aarch64-linux-android30",
            "-std=c++17",
            "-O2",
            "-static-libstdc++",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Wno-unused-function",
            HERE / "probe.cpp",
            "-landroid",
            "-lEGL",
            "-lGLESv3",
            "-o",
            binary,
        ],
        check=True,
        timeout=90,
        cwd=work,
        env={"PATH": os.environ["PATH"], "TMPDIR": str(work), "LC_ALL": "C"},
    )
    return binary


def parse(driver, page, code, output):
    lines = output.strip().splitlines()
    require(code == 0 and len(lines) == 30 and lines[-1] == "released", "Incomplete native buffer probe")
    prefix = f"native-buffer {page} 1 12608 "
    require(
        lines[0].startswith(prefix) and re.fullmatch(r"[01] [01] [01] [01]", lines[0][len(prefix) :]),
        "Unexpected native buffer header",
    )
    rows = lines[1:-1]
    require(
        all(re.fullmatch(r"(?:[0-9]{1,6} ){15}[0-9]{1,6}", r) for r in rows), "Unexpected result structure"
    )
    return {"renderer": driver, "page_bytes": page, "extensions": lines[0][len(prefix) :], "rows": rows}


def exercise(vm, binary, driver, image):
    page = 16384 if image else 4096
    with system_image(vm, image), vm.session(driver=driver, ram_mib=8192) as (call, info):
        target, guard, _ = ephemeral_target(call)
        check_info(info, page)
        guard()
        devices = json.loads(target.query("cmd gpu vkjson"))["devices"]
        require(
            len(devices) == 1 and vm.backend_matches(driver, devices[0]["properties"]["deviceName"]),
            "unexpected AVD renderer",
        )
        guard()
        call(["push", str(binary), REMOTE])
        guard()
        code, raw = call(["shell", f"timeout 40 {REMOTE}"], limit=50, must=False)
        guard()
        result = parse(driver, page, code, raw)
        print(driver, page, "28 target pairs collected", flush=True)
        return result


def matrix(ndk, image16):
    require(__debug__, "phase2 requires assertions")
    phase = ROOT / "idroid/phase2"
    require(file_sha(phase / "android_vm.py") == VM, "emulator launcher changed")
    sys.path.insert(0, str(phase))
    import android_vm as vm

    folder = ROOT / ".work/results"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="native-buffer-", dir=folder) as tmp:
        binary = build(ndk, Path(tmp))
        images = (None, image16) if image16 else (None,)
        return [exercise(vm, binary, driver, image) for image in images for driver in PROFILES]
