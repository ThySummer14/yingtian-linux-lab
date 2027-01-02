"""Replay a synthetic Metal scene up to the app window. Offline verification is the default."""

import argparse
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

from continuity.avd import check_arguments, fingerprint, pages_for
from continuity.graphics.checks import PROFILES
from continuity.panel.live import VM
from continuity.reims import checks, composition
from continuity.reims.build import LIB, ROOT
from deploy.common import Problem, file_sha, json_text, publish, read_json, require

from . import apk, live
from .build import GPUD, HERE, compile_suite

SAVED = HERE / "observed.json"
SIZES = {"small": [320, 192], "wide": [3408, 2272], "tall": [2272, 3408]}
INPUTS = (
    *apk.APP,
    "apk.py",
    "flow.hpp",
    "flow.cpp",
    "transfer.cpp",
    "retire.cpp",
    "build.py",
    "live.py",
    "__main__.py",
    "../avd_apk.py",
    "../avd.py",
)
FIELDS = (
    "step",
    "consecutive_matches",
    "changed",
    "non_magenta",
    "unexpected",
    "bad_border",
    "unavailable",
    "transient_mismatch",
    "released",
    "valid_fences_waited",
)
STEPS = ("empty", "blue", "partial_green", "green", "blue_again", "detached")
VM_FILE = ROOT / "idroid/phase2/android_vm.py"


def metadata():
    parent = composition.metadata(7, checks.source_digests())
    return {
        **parent,
        "scope": "Self-authored Metal to a test app's window. No guest OS, retail GPU or physical panel.",
        "window_sources_sha256": fingerprint(HERE, INPUTS),
        "emulator_sha256": VM,
        "gpud_cpp_sha256": GPUD,
        "sizes": SIZES,
        "border": 6,
        "columns": FIELDS,
        "steps": STEPS,
        "control_steps": [0, 1, 5],
        "turn_after_step": 2,
        "turn_geometry": {"small": "fixed rectangle", "wide": "rotate layer, invert pixels"},
        "held_rotations": {"6": 90, "7": 180, "8": 270, "9": 0},
        "control_callback_seconds": 5,
        "producer_detach": "plain",
        "control_producer": "single CPU pattern, never reused",
        "guest_booted": False,
        "hardware_tested": False,
    }


def validate_rows(rows, size, route, mode):
    control = route == "control"
    width, height = SIZES[size]
    pixels = width * height
    ids = (0, 1, 5) if control else range(6)
    if mode == "turn":
        require(size in ("small", "wide") and route in live.ROUTES, "Unexpected rotation case")
        ids = (0, 1, 2, 6, 7, 8, 9, 3, 4, 5)
    require(isinstance(rows, list) and len(rows) == len(ids), "Incomplete frame sequence")
    for step, line in zip(ids, rows):
        require(
            isinstance(line, str) and re.fullmatch(r"[0-9]{1,7}(?:,[0-9]{1,7}){9}", line),
            "Malformed window row",
        )
        row = list(map(int, line.split(",")))
        changed = 0 if step == 0 or step >= 6 else 99 * 67 if step == 2 else pixels
        content = 0 if step in (0, 5) else pixels
        released = 1 if step >= 6 else max(0, step - 1)
        if control:
            released = int(step == 5 and mode != "commit")
        require(
            row[:6] == [step, 2, changed, content, 0, 0]
            and row[6] + row[7] <= (88 if size == "small" else 238)
            and row[8:] == [released, released]
            and line == ",".join(map(str, row)),
            "Window pixels, callback or fence differ from the reference. Recheck the device and OS build.",
        )


def verify(data, pages=(4096, 16384)):
    expected = [(page, driver) for page in pages for driver in PROFILES]
    require(
        isinstance(data, dict) and isinstance(data.get("runs"), list) and len(data["runs"]) == len(expected),
        "Missing emulator cases",
    )
    runs = []
    for entry, (page, driver) in zip(data["runs"], expected):
        require(isinstance(entry, dict) and isinstance(entry.get("cases"), dict), "Missing window results")
        cases = {}
        for size, api, route, mode in live.trials(driver):
            key = f"{size}/{api}/{route}/{mode}"
            rows = entry["cases"].get(key)
            validate_rows(rows, size, route, mode)
            cases[key] = rows
        run = {"page_bytes": page, "renderer": driver, "cases": cases}
        if driver == "swiftshader":
            run["preflight"] = checks.REFUSED
        runs.append(run)
    require(
        file_sha(VM_FILE) == VM and json_text(data) == json_text({**metadata(), "runs": runs}),
        "Window evidence or pinned inputs changed",
    )


def run(args):
    require(__debug__ and file_sha(VM_FILE) == VM, "Expected guarded emulator launcher")
    sys.path.insert(0, str(VM_FILE.parent))
    import android_vm as vm

    folder = ROOT / ".work/results"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="window-", dir=folder) as tmp:
        work = Path(tmp)
        data = metadata()
        flow = compile_suite(args.sources, args.headers, args.apk, args.ndk.resolve(), work)
        app = apk.build(work / "instrumentation", flow, work / LIB)
        data["runs"] = []
        for image in [None, args.image_16k] if args.image_16k else [None]:
            for driver in PROFILES:
                result = live.exercise(vm, work, app, driver, image)
                data["runs"].append(result)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, help="pinned gsi.tgz directory")
    parser.add_argument("--headers", type=Path, help="pinned Reims and iDroid source directory")
    parser.add_argument("--apk", type=Path, help="iDroid v0.15.2 APK as library source only")
    parser.add_argument("--ndk", type=Path, default=ROOT / "idroid/.work/phase2/tools/android-ndk-r30")
    parser.add_argument("--image-16k", type=Path, help="also test Android 37.2 google_apis_ps16k rev 8")
    parser.add_argument("--output", type=Path, help="write a new checked JSON record")
    parser.add_argument("--verify", type=Path, help="verify an existing local JSON record")
    parser.add_argument("--only-4k", action="store_true", help="verify a 4 KiB-only trial")
    args = parser.parse_args()
    check_arguments(parser, args)
    if len({bool(args.sources), bool(args.headers), bool(args.apk)}) != 1:
        parser.error("--sources, --headers and --apk must be used together")
    if args.output:
        require(not args.output.exists() and not args.output.is_symlink(), "Output already exists")
    data = run(args) if args.sources else read_json(args.verify or SAVED)
    verify(data, pages_for(args))
    if args.output:
        publish(args.output, json_text(data))
    cases = [key for entry in data["runs"] for key in entry["cases"]]
    controls = sum("/control/" in key for key in cases)
    print(
        ("实跑" if args.sources else "离线核对") + f"通过。{len(data['runs'])} 组安卓模拟器，"
        f"{(len(cases) - controls) * 4} 帧合成与回收，{controls} 组独立清屏对照。"
    )
    print("未启动 Apple 系统，未测试平板。SwiftShader 只做清屏对照，Reims 预检被拒绝。")


if __name__ == "__main__":
    try:
        main()
    except (
        Problem,
        OSError,
        subprocess.SubprocessError,
        tarfile.TarError,
        zipfile.BadZipFile,
        ValueError,
    ) as exc:
        sys.exit(str(exc))
