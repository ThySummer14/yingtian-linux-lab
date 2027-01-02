"""MSL -> iDroid ARM64 runtime -> two Android delivery routes. Synthetic inputs only."""

from continuity.avd import fingerprint
from continuity.graphics.checks import PROFILES
from continuity.present import build as delivery
from continuity.present.checks import metal_result
from deploy.common import json_text, require

from . import checks
from .build import HERE

SAVED = HERE.parent / "evidence/composition.json"
SHADERS = ("air", "zero", "fetch", "export", "wide", "tall")
PANELS = ("reader", "ahb")
MODES = SHADERS + tuple(route + "/" + mode for route in PANELS for mode in ("panel", "panel-wide"))
BRIDGE = tuple((route, fault) for route in ("ahb", "reader", "mixed") for fault in ("metal", "metal-red"))
END = ["closed 1 1 16", "success 1"]
SNAPSHOT = ["transparent", "snapshot", "changed", "preserved", "composed", "still", "resumed"]


def expected(mode):
    start = [checks.HELLO]
    if mode == "air":
        return start + ["reims-test: create library"]
    start.extend(["lib ok", "pipe card"])
    if mode == "fetch":
        return start + ["pipe fetch", "layer original 0", "layer in-place 0"] + END
    start.extend(["pipe snapshot", "pipe snapshot"])
    if mode == "zero":
        return start + ["layer transparent 0", "layer snapshot 6736", "reims-test: pixels"]
    if mode in ("export", "wide", "tall"):
        return start + [f"layer {name} 0" for name in SNAPSHOT] + END
    require(mode in MODES, "unknown Metal case")
    route, which = mode.split("/")
    size = "320 192" if which == "panel" else "3408 2272"
    items = [f"panel start {size} {route}", *start, *(f"layer {name} 0" for name in SNAPSHOT[:3]), "pipe fetch"]
    for step, phase in enumerate(("blue", "fetch", "green", "resume"), 1):
        items.extend([f"layer display-{phase} 0", f"display {step}"])
    return items + ["display 0", END[0], "panel verified 4 3 3", END[1]]


def result(mode, code, raw):
    prefix = ("hello ", "lib ", "pipe ", "layer ", "panel ", "display ", "closed ", "success ", "reims-test:")
    lines = [s for s in raw.splitlines() if s.startswith(prefix)]
    require(lines == expected(mode), f"{mode} display events changed")
    if mode == "air":
        require(
            code == 2 and "rt-refused-translation" in raw and "Container(BadMagic)" in raw,
            "expected raw AIR rejection",
        )
        return "raw-air-rejected"
    require("rt-refused" not in raw and "rt-device-lost" not in raw, "unexpected graphics refusal")
    require(code == (2 if mode == "zero" else 0), f"{mode} unexpected status")
    if mode == "zero":
        return "zero-swizzle-rejected-6736"
    return lines


def metadata(errors, inputs):
    return {
        **checks.metadata(errors, inputs),
        "scope": "Synthetic MSL and display pipe, Android native buffers and EGL readback. No Apple OS or retail GPU.",
        "composition_sources_sha256": fingerprint(HERE, ("display.cpp", "layers.metal", "composition.py")),
        "delivery_sources_sha256": fingerprint(
            delivery.HERE, ("probe.cpp", "pixels.hpp", "build.py", "checks.py")
        ),
        "compiler": ["xcrun", "macosx", "metal -c", "metallib"],
    }


def bridge_expected(route, mode):
    changes = 2 if mode == "metal-red" else 0
    mixed = route == "mixed"
    return {
        "reads": 7,
        "red": changes,
        "alpha": 0,
        "green_blue": 0,
        "padding": 0,
        "blended": changes,
        "stride": 163,
        "handles": 4 if mixed else 2,
        "releases": 4,
        "callbacks": {"reader": 0, "ahb": 4, "mixed": 2}[route],
        "held": 2,
        "switches": int(mixed),
    }


def verify(data, pages=(4096, 16384)):
    expected_cases = {mode: expected(mode) for mode in MODES}
    expected_cases.update(air="raw-air-rejected", zero="zero-swizzle-rejected-6736")
    expected_cases.update({route + "/" + mode: bridge_expected(route, mode) for route, mode in BRIDGE})
    runs = [
        {
            "renderer": driver,
            "page_bytes": page,
            "cases": {"export": checks.REFUSED} if driver == "swiftshader" else expected_cases,
        }
        for page in pages
        for driver in PROFILES
    ]
    require(
        json_text(data) == json_text({**metadata(7, checks.source_digests()), "runs": runs}),
        "Composition recording or sources changed",
    )


def exercise(call, guard, work, remote, driver, page):
    for file in (work / "layers.air", work / "layers.metallib", work / "delivery/present"):
        guard()
        call(["push", str(file), remote + "/" + file.name])

    def execute(tool):
        guard()
        answer = call(["shell", f"cd {remote} && env LD_LIBRARY_PATH=$PWD {tool}"], limit=78, must=False)
        guard()
        return answer

    if driver == "swiftshader":
        return {"export": checks.result("swiftshader", *execute("timeout 40 ./check export"))}
    results = {}
    for mode in MODES:
        setting, _, option = mode.rpartition("/")
        route = f"LAB_NATIVE={setting} " if setting else ""
        results[mode] = result(mode, *execute(route + "timeout 65 ./check " + option))
        print(driver, page, mode, "verified", flush=True)
    for route, fault in BRIDGE:
        results[route + "/" + fault] = metal_result(
            route, fault, page, *execute(f"timeout 45 ./present {route} {fault}")
        )
    return results
