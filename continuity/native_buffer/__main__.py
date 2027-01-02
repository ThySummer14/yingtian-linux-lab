"""Check the saved EGL target comparison or replay it in isolated ARM64 Android emulators."""

import argparse
import subprocess
import sys
from pathlib import Path

from continuity.avd import check_arguments, fingerprint, pages_for
from continuity.graphics.build import NDK_REV, ROOT
from continuity.graphics.checks import PROFILES
from deploy.common import Problem, file_sha, json_text, publish, read_json, require

from .live import HERE, PIXELS, VM, matrix

SAVED = HERE / "observed.json"
EGL_SUCCESS = 0x3000
EGL_BAD_PARAMETER = 0x300C
CASES = ("turn0", "turn90", "turn180", "turn270", "red", "alpha", "stale")
# R, A, G+B, row guard bytes, then all RGBA mismatches after blending over white.
DIFFERENCES = {"red": (1, 0, 0, 0, 1), "alpha": (0, 1, 0, 0, 3), "stale": (221, 0, 0, 0, 221)}


def metadata():
    static = read_json(HERE.parent / "milin_graphics/evidence.json")
    kwin, pre = static["rootfs"]["kwin"], static["preprocessed"]
    require(kwin["w2"] == pre["target"] == 1 and pre["standard"] == 0x3140, "Unexpected KWin evidence")
    require(file_sha(HERE.parent / "present/pixels.hpp") == PIXELS, "Changed pixel helper")
    return {
        "schema": 1,
        "scope": "ARM64 Android 37.2 emulators, synthetic AHardwareBuffer only",
        "ndk": NDK_REV,
        "source_sha256": dict(fingerprint(HERE, ("probe.cpp", "live.py")), pixels=PIXELS, android_vm=VM),
        "comparison": {
            "kwin_library_sha256": kwin["library_sha256"],
            "kwin_w2": kwin["w2"],
            "native_target": pre["standard"],
            "ran_kwin": False,
        },
        "extensions": "EGL_ANDROID_image_native_buffer EGL_ANDROID_get_native_client_buffer EGL_KHR_image_base GL_OES_EGL_image",
        "columns": (
            "unix preserve case stride flag_created flag_egl target_created target_egl "
            "images_destroyed ahb_releases sockets_closed red alpha green_blue padding blended"
        ),
        "cases": list(CASES),
    }


def expected_rows():
    rows = []
    for unix in (0, 1):
        for preserve in (0, 1):
            for index, case in enumerate(CASES):
                delta = DIFFERENCES.get(case, (0,) * 5)
                pair = (0, EGL_BAD_PARAMETER, 1, EGL_SUCCESS)
                cleanup = (1, 1 + unix, 2 * unix)
                rows.append(" ".join(map(str, (unix, preserve, index, 129, *pair, *cleanup, *delta))))
    return rows


def verify(report, pages=(4096, 16384)):
    rows = expected_rows()
    runs = [
        {"renderer": driver, "page_bytes": page, "extensions": "1 1 1 1", "rows": rows}
        for page in pages
        for driver in PROFILES
    ]
    require(
        json_text(report) == json_text(dict(metadata(), runs=runs)),
        "Unexpected EGL status, image contents, cleanup, or provenance",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", dest="sources", help="build and run on disposable AVDs")
    parser.add_argument("--ndk", type=Path, default=ROOT / "idroid/.work/phase2/tools/android-ndk-r30")
    parser.add_argument("--image-16k", type=Path, help="also use the Android 37.2 ARM64 16 KiB image, rev 8")
    parser.add_argument("--output", type=Path, help="save a new normalized record")
    parser.add_argument("--verify", type=Path, help="offline check of a saved report")
    parser.add_argument("--only-4k", action="store_true", help="expect three 4 KiB runs with --verify")
    args = parser.parse_args()
    check_arguments(parser, args)
    report = (
        dict(metadata(), runs=matrix(args.ndk, args.image_16k))
        if args.sources
        else read_json(args.verify or SAVED)
    )
    verify(report, pages_for(args))
    if args.output:
        publish(args.output, json_text(report))
    count = sum(len(r["rows"]) for r in report["runs"])
    operation = "模拟器重测" if args.sources else "离线记录核对"
    print(f"{operation}通过，共 {count} 对有效对象。target=1 返回 EGL_BAD_PARAMETER，0x3140 导入和读回通过。")


if __name__ == "__main__":
    try:
        main()
    except (Problem, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
