"""Build one native executable. The only runtime target is a fresh guarded AVD."""

import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from continuity.avd import check_info
from continuity.graphics.build import NDK_REV, ROOT
from continuity.graphics.checks import PROFILES
from continuity.native_buffer.live import VM
from deploy.common import file_sha, parse_json, require
from deploy.lab.android import ephemeral_target, system_image

HERE = Path(__file__).resolve().parent
REMOTE = "/data/local/tmp/yt-maskprobe"


def build(ndk, work):
    require("Pkg.Revision = " + NDK_REV in (ndk / "source.properties").read_text().splitlines(),
            "Expected NDK r30")
    executable = work / "probe"
    subprocess.run([
        ndk.resolve() / "toolchains/llvm/prebuilt/darwin-x86_64/bin/clang++",
        "--target=aarch64-linux-android30", "-std=c++17", "-Os", "-static-libstdc++",
        "-Wall", "-Wextra", "-Werror", "-Wl,-z,max-page-size=16384",
        HERE / "probe.cpp", "-lvulkan", "-o", executable,
    ], check=True, cwd=work, timeout=90,
        env={"PATH": os.environ["PATH"], "TMPDIR": str(work), "LC_ALL": "C"})
    return executable


@contextmanager
def exclusive(path):
    deadline = time.monotonic() + 900
    while True:
        try:
            path.mkdir()
            break
        except FileExistsError:
            require(time.monotonic() < deadline, "Another AVD is still running")
            time.sleep(3)
    try:
        yield
    finally:
        path.rmdir()


def exercise(vm, binary, driver, image):
    page = 16384 if image else 4096
    with system_image(vm, image), vm.session(driver=driver, ram_mib=3072) as (call, info):
        target, guard, _ = ephemeral_target(call)
        check_info(info, page)
        guard()
        (device,) = parse_json(target.query("cmd gpu vkjson"))["devices"]
        require(vm.backend_matches(driver, device["properties"]["deviceName"]), "Unexpected renderer")
        memory = device["memory"]
        flags = [t["propertyFlags"] for t in memory["memoryTypes"]]
        require(len(flags) == memory["memoryTypeCount"], "Incomplete memory properties")
        guard()
        call(["push", str(binary), REMOTE])
        results = []
        for readback in (False, True):
            guard()
            code, raw = call(["shell", "timeout 25 " + REMOTE + (" --readback" if readback else "")],
                             limit=35, must=False)
            guard()
            require(code == 0 and len(raw) <= 65536, "Vulkan probe failed or returned excessive data")
            header, gpu = [parse_json(line) for line in raw.splitlines()]
            require(header == {"schema": 1, "page_bytes": page, "readback": readback, "devices": 1}
                    and gpu["index"] == 0 and gpu["propertyFlags"] == flags,
                    "Unexpected probe mode, page size, count or memory table")
            results.append(gpu)
        query, checked = results
        for name, row in checked["resources"].items():
            require(query["resources"][name] == dict(row, bound=None), "Resource requirements changed")
        require(all(v is None for v in query["different_bytes"].values()), "Unexpected work in query mode")
        print(driver, page, "memory table and resource requirements agree across both runs", flush=True)
        return {"renderer": driver, "page_bytes": page, "device": checked}


def matrix(ndk, image16, lock):
    require(__debug__, "Enable assertions for isolated emulator tests")
    phase = ROOT / "idroid/phase2"
    require(file_sha(phase / "android_vm.py") == VM, "Emulator launcher changed")
    sys.path.insert(0, str(phase))
    import android_vm as vm

    folder = ROOT / ".work/results"
    folder.mkdir(parents=True, exist_ok=True)
    runs = []
    with tempfile.TemporaryDirectory(prefix="maskprobe-", dir=folder) as temp:
        binary = build(ndk, Path(temp))
        for image in ((None, image16) if image16 else (None,)):
            for driver in PROFILES:
                with exclusive(lock):
                    runs.append(exercise(vm, binary, driver, image))
    return runs
