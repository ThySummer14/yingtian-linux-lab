"""Check iDroid frame delivery offline or replay it on temporary arm64 Android emulators."""

import argparse
import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from continuity.avd import check_arguments, check_info, fingerprint, pages_for
from continuity.graphics.build import NDK_REV, ROOT
from continuity.graphics.checks import PROFILES
from continuity.reims.inputs import HEADERS
from deploy.common import Problem, json_text, publish, read_json, require
from deploy.lab.android import ephemeral_target, system_image

from .build import HERE, build

SAVED = HERE / "observed.json"
REMOTE = "/data/local/tmp/yt-present"
# Mismatching bytes (R, A, G+B, padding, blended RGBA), including the second read of frame six.
DELTAS = {
    "clean": (0, 0, 0, 0, 0),
    "red": (2, 0, 0, 0, 2),
    "alpha": (0, 2, 0, 0, 6),
    "stale": (442, 0, 0, 0, 442),
}
# Registered native handles, direct release callbacks, transitions.
ROUTES = {"reader": (2, 0, 0), "ahb": (2, 12, 0), "mixed": (4, 6, 5)}
COLUMNS = "reads red alpha green_blue padding blended stride handles releases callbacks held switches"


def expected(route, fault):
    handles, callbacks, switches = ROUTES[route]
    return " ".join(map(str, (23, *DELTAS[fault], 129, handles, 12, callbacks, 2, switches)))


def result(route, fault, page, code, output):
    prefix = f"present {route} {fault} {page} "
    require(
        code == (0 if fault == "clean" else 2) and output.strip() == prefix + expected(route, fault),
        f"Unexpected {route}/{fault} result for {page} byte pages, exit {code}",
    )
    return output.strip().removeprefix(prefix)


def metadata():
    return {
        "schema": 1,
        "scope": "ARM64 AVD 37.2, synthetic producer and GLES consumer",
        "source_sha256": fingerprint(HERE, ("probe.cpp", "pixels.hpp", "build.py", "__main__.py")),
        "archives": HEADERS["archives"],
        "ndk": NDK_REV,
        "columns": COLUMNS,
    }


def verify(report, pages=(4096, 16384)):
    cases = {f"{r}/{f}": expected(r, f) for r in ROUTES for f in DELTAS}
    rows = [{"renderer": d, "page_bytes": p, "cases": cases} for p in pages for d in PROFILES]
    require(
        json_text(report) == json_text(dict(metadata(), runs=rows)), "Incomplete display delivery evidence"
    )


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
        cases = {}
        for route in ROUTES:
            for fault in DELTAS:
                guard()
                code, raw = call(["shell", f"timeout 20 {REMOTE} {route} {fault}"], limit=30, must=False)
                guard()
                cases[f"{route}/{fault}"] = result(route, fault, page, code, raw)
        print(driver, page, len(cases), "frame delivery cases checked", flush=True)
        return {"renderer": driver, "page_bytes": page, "cases": cases}


def run(args):
    require(__debug__, "phase2 requires assertions")
    sys.path.insert(0, str(ROOT / "idroid/phase2"))
    import android_vm as vm

    folder = ROOT / ".work/results"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="present-", dir=folder) as temp:
        report = metadata()
        binary = build(args.sources, args.ndk, Path(temp))
        images = (None, args.image_16k) if args.image_16k else (None,)
        report["runs"] = [exercise(vm, binary, d, image) for image in images for d in PROFILES]
        verify(report, pages_for(args))
        if args.output:
            publish(args.output, json_text(report))
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, help="directory with idroid.tar.gz and reims-vgpu.tar.gz")
    parser.add_argument("--ndk", type=Path, default=ROOT / "idroid/.work/phase2/tools/android-ndk-r30")
    parser.add_argument("--image-16k", type=Path, help="also test Android 37.2 ARM64 16 KiB rev 8")
    parser.add_argument("--output", type=Path, help="save a new normalized AVD report")
    parser.add_argument("--verify", type=Path, help="verify this report offline")
    parser.add_argument("--only-4k", action="store_true", help="expect a 4 KiB-only report with --verify")
    args = parser.parse_args()
    check_arguments(parser, args)
    if args.sources:
        report = run(args)
    else:
        report = read_json(args.verify or SAVED)
        verify(report, pages_for(args))
    print("live" if args.sources else "offline", len(report["runs"]), "AVD configurations checked")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, Problem, tarfile.TarError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
