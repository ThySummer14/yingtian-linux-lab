"""Local lab APK only. All adb operations are scoped to a guarded throwaway ARM64 emulator."""

import json
import re
import sys
import tempfile
from pathlib import Path

from continuity.avd import check_info
from deploy.common import Problem, file_sha, require
from deploy.lab.android import ephemeral_target, system_image

from .build import PACKAGE, PATTERN, ROOT, build

VM = "3f03e7d9ee780199d6d328958343898fec080fc40443397a846c390f49c0bafd"
CARD = "e024d939f7fa5eb4919c4fb311d3779d8fa3fa7b32fd8ca67b761ce22ce983ff"
DRIVERS = ("host", "swiftshader", "lavapipe")


def parse(code, raw):
    prefix = "INSTRUMENTATION_RESULT: panel="
    lines = raw.strip().splitlines()
    require(code == 0 and len(lines) == 2 and lines[0].startswith(prefix), "Missing isolated panel result")
    body = lines[0][len(prefix) :]
    if re.fullmatch(r"stop;\d{1,2};\d{1,2}", body):
        raise Problem("Window probe stopped at step / check " + body[5:].replace(";", " / "))
    require(
        lines[1] == "INSTRUMENTATION_CODE: -1"
        and re.fullmatch(r"ok(?:;[0-9]{1,5}(?:,[0-9]{1,5}){16}){13}", body),
        "Unexpected instrumentation reply",
    )
    return body.split(";")[1:]


def collect(call, info, driver, page, apk):
    target, guard, _ = ephemeral_target(call)
    check_info(info, page)
    require(info["renderer"] == driver and info["variant"] == "userdebug", "Expected an isolated emulator")
    guard()
    require(target.query("getprop init.svc.surfaceflinger") == "running", "Missing Android compositor")
    guard()
    devices = json.loads(target.query("cmd gpu vkjson"))["devices"]
    from android_vm import backend_matches

    require(
        len(devices) == 1 and backend_matches(driver, devices[0]["properties"]["deviceName"]),
        "Wrong renderer",
    )
    guard()
    code, raw = call(["install", "--no-streaming", str(apk)], limit=55, must=False)
    require(code == 0 and "Success" in raw.splitlines(), "Lab-only APK install failed")
    guard()
    code, raw = call(["shell", "am instrument -w -r " + PACKAGE + "/.Check"], limit=85, must=False)
    guard()
    return {"page_bytes": page, "renderer": driver, "rows": parse(code, raw)}


def matrix(image16):
    require(__debug__, "Emulator guard needs assertions enabled")
    phase = ROOT / "idroid/phase2"
    require(file_sha(phase / "android_vm.py") == VM and file_sha(PATTERN) == CARD, "Lab inputs changed")
    sys.path.insert(0, str(phase))
    import android_vm as vm

    folder = ROOT / ".work/results"
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    with tempfile.TemporaryDirectory(prefix="panel-", dir=folder) as tmp:
        apk = build(Path(tmp))
        for image in (None, image16) if image16 else (None,):
            page = 16384 if image else 4096
            for driver in DRIVERS:
                with system_image(vm, image), vm.session(driver=driver, ram_mib=3072) as (call, info):
                    result = collect(call, info, driver, page, apk)
                    results.append(result)
                    print(page, driver, "own window checked", flush=True)
    return results
