"""Only the guarded Android emulator can install this transient test package."""

import json
import re
import time

from continuity.avd import check_info
from continuity.reims import checks
from continuity.reims.build import LIB
from deploy.common import Problem, require
from deploy.lab.android import ephemeral_target, system_image

from .apk import PACKAGE

ROUTES = ("reader", "ahb")
MODES = ("original", "copy")
APIS = ("java", "ndk")
CONTROLS = ("plain", "commit", "complete", "swap")
REMOTE = "/data/local/tmp/yingtian-window"


def parse(code, raw, api, route, mode, size="small"):
    prefix = "INSTRUMENTATION_RESULT: window="
    lines = raw.strip().splitlines()
    require(code == 0 and len(lines) == 2 and lines[0].startswith(prefix), "Missing window result")
    body = lines[0][len(prefix) :]
    if re.fullmatch(r"stop;[0-5];(?:[1-9]|1[0-9])", body):
        raise Problem("Window stopped at step / check " + body[5:].replace(";", " / "))
    path = 2 if route == "control" else int(mode == "copy")
    count = 3 if route == "control" else 10 if mode == "turn" else 6
    start = f"ok;{size};{api};{route};{mode};{path}"
    require(
        lines[1] == "INSTRUMENTATION_CODE: -1"
        and body.startswith(start)
        and re.fullmatch(r"(?:;[0-9]{1,7}(?:,[0-9]{1,7}){9}){" + str(count) + r"}", body[len(start) :]),
        "Unexpected window reply",
    )
    return body.split(";")[6:]


def prepare(vm, call, info, page, driver):
    target, guard, _ = ephemeral_target(call)
    check_info(info, page)
    require(info["renderer"] == driver and info["variant"] == "userdebug", "Expected an isolated emulator")
    guard()
    require(target.query("getprop init.svc.surfaceflinger") == "running", "Missing Android compositor")
    guard()
    devices = json.loads(target.query("cmd gpu vkjson"))["devices"]
    require(
        len(devices) == 1 and vm.backend_matches(driver, devices[0]["properties"]["deviceName"]),
        "Wrong renderer",
    )
    guard()
    return guard


def install(call, guard, apk):
    guard()
    code, raw = call(["install", "--no-streaming", str(apk)], limit=55, must=False)
    guard()
    require(code == 0 and "Success" in raw.splitlines(), "Lab-only APK install failed")


SCREENS = {"wide": "3660x2520", "tall": "2400x3660"}


def screen(call, guard, size):
    # Only a throwaway guarded emulator. Its display override dies with it.
    dims = SCREENS[size]
    guard()
    call(["shell", "wm size " + dims])
    time.sleep(3)
    guard()
    code, raw = call(["shell", "wm size"])
    require(code == 0 and "Override size: " + dims in raw.splitlines(), "Unexpected AVD display size")
    guard()


def present(call, guard, api, route, mode, size="small"):
    require(size == "small" or (size in SCREENS and route in ROUTES), "Unexpected panel size")
    require(
        api in APIS
        and (
            (route in ROUTES and (mode in MODES or (mode == "turn" and size in ("small", "wide"))))
            or (route == "control" and mode in CONTROLS)
        ),
        "Unknown fixture",
    )
    command = (
        f"am instrument -w -r -e route {route} -e mode {mode} -e api {api} -e size {size} {PACKAGE}/.Check"
    )
    guard()
    code, raw = call(["shell", command], limit=360 if mode == "turn" else 220, must=False)
    guard()
    return parse(code, raw, api, route, mode, size)


def preflight(call, guard, work):
    guard()
    call(["shell", "mkdir " + REMOTE])
    for name in ("gpud-test", "check", LIB, "layers.metallib"):
        guard()
        call(["push", str(work / name), f"{REMOTE}/{name}"])
    guard()
    command = f"cd {REMOTE} && env LD_LIBRARY_PATH=$PWD timeout 40 ./check export"
    result = call(["shell", command], limit=55, must=False)
    guard()
    return checks.result("swiftshader", *result)


def trials(driver):
    for api in APIS:
        for test in CONTROLS:
            yield "small", api, "control", test
    if driver != "swiftshader":
        for size in ("small", *SCREENS):
            for api in APIS:
                for route in ROUTES:
                    for mode in MODES:
                        yield size, api, route, mode
                    if size in ("small", "wide"):
                        yield size, api, route, "turn"


def exercise(vm, work, apk, driver, image):
    page = 16384 if image else 4096
    result = {"page_bytes": page, "renderer": driver}
    with system_image(vm, image), vm.session(driver=driver, ram_mib=8192) as (call, info):
        guard = prepare(vm, call, info, page, driver)
        if driver == "swiftshader":
            result["preflight"] = preflight(call, guard, work)
            print(page, driver, "refusal before HELLO checked", flush=True)
        # The one-frame CPU controls have no Reims dependency at runtime.
        # Run them even when the independent Reims preflight refused the device.
        time.sleep(5)
        install(call, guard, apk)
        cases = {}
        current = "small"
        for size, api, route, mode in trials(driver):
            if current != size:
                screen(call, guard, size)
                current = size
            key = f"{size}/{api}/{route}/{mode}"
            cases[key] = present(call, guard, api, route, mode, size)
            print(page, driver, key, "captured", flush=True)
        result["cases"] = cases
    return result
