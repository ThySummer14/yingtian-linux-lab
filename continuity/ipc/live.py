"""One new, guarded AVD per page size and renderer. No external ADB target."""

import re
import time

from continuity.window import __main__ as window
from continuity.window import live
from deploy.common import Problem, require
from deploy.lab.android import system_image

from .build import PACKAGE

DRIVERS = ("host", "lavapipe")
COUNTERS = (
    "received",
    "registrations",
    "replays",
    "acquire_fences",
    "release_fences",
    "prior_checks",
    "pauses",
    "resumes",
    "stale_acks",
)


def trials():
    for size in window.SIZES:
        for route in live.ROUTES:
            yield size, route, "original"
            if size != "tall":
                yield size, route, "turn"


def check_case(case, size, route, mode):
    require(isinstance(case, dict) and case.keys() == {"rows", "counts"}, "Unexpected IPC record")
    window.validate_rows(case["rows"], size, route, mode)
    items = case["counts"]
    require(
        isinstance(items, list) and len(items) == len(COUNTERS) and all(type(v) is int for v in items),
        "Invalid cross-process counts",
    )
    total, registrations, replayed, supplied, *tail = items
    require(
        0 <= replayed <= 33
        and total == 4 + replayed
        and 2 <= registrations <= min(16, total)
        and 0 <= supplied <= total
        and tail == [4, 3] + [int(mode == "turn")] * 3,
        "Buffer registration, fence ownership or pause protocol changed",
    )


def parse(code, raw, size, route, mode):
    lines = raw.strip().splitlines()
    if len(lines) == 2 and lines[0].startswith("INSTRUMENTATION_RESULT: window=stop;"):
        live.parse(code, raw, "ndk", route, mode, size)
    require(len(lines) == 2 and lines[0].count(";wire=") == 1, "No completed cross-process trial")
    first, counts = lines[0].split(";wire=")
    require(re.fullmatch(r"(?:0|[1-9][0-9]?)(?:,(?:0|[1-9][0-9]?)){8}", counts), "Malformed counts")
    rows = live.parse(code, first + "\n" + lines[1], "ndk", route, mode, size)
    case = {"rows": rows, "counts": [int(v) for v in counts.split(",")]}
    check_case(case, size, route, mode)
    return case


def exercise_case(call, guard, size, route, mode):
    require((size, route, mode) in trials(), "Unexpected IPC fixture")
    command = f"am instrument -w -r -e route {route} -e mode {mode} -e api ndk -e size {size} {PACKAGE}/.Check"

    def stop_lab():
        # Only the disposable lab package. Android can otherwise retain the renderer
        # in a cached process after a successful instrumentation trial.
        guard()
        code, reply = call(["shell", "am force-stop " + PACKAGE], must=False, limit=20)
        require(code == 0 and not reply.strip(), "Could not close the isolated test package")

    stop_lab()
    try:
        guard()
        code, raw = call(["shell", command], limit=380 if mode == "turn" else 220, must=False)
        guard()
        return parse(code, raw, size, route, mode)
    finally:
        stop_lab()


def exercise(vm, apk_path, driver, image):
    require(driver in DRIVERS, "Unsupported Reims environment")
    page = 16384 if image else 4096
    cases = {}
    with system_image(vm, image), vm.session(driver=driver, ram_mib=8192) as (call, info):
        guard = live.prepare(vm, call, info, page, driver)
        time.sleep(5)
        live.install(call, guard, apk_path)
        current = "small"
        for size, route, mode in trials():
            if current != size:
                live.screen(call, guard, size)
                current = size
            key = f"{size}/{route}/{mode}"
            try:
                cases[key] = exercise_case(call, guard, size, route, mode)
            except Problem as exc:
                raise Problem(f"{page} {driver} {key}: {exc}") from exc
            print(page, driver, key, "checked", flush=True)
    return {"page_bytes": page, "renderer": driver, "cases": cases}
