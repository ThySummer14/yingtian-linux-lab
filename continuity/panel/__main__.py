"""Verify the saved panel checks offline, or run the no-permission test APK on isolated AVDs."""

import argparse
import re
import subprocess
import sys
from pathlib import Path

from continuity.avd import fingerprint
from deploy.common import Problem, file_sha, json_text, publish, read_json, require

from .build import HERE, PATTERN
from .live import CARD, DRIVERS, matrix

SAVED = HERE / "observed.json"
INPUTS = ("AndroidManifest.xml", "Panel.java", "Check.java", "card.cpp", "build.py", "live.py", "../avd_apk.py")
AREA = 175 * 111
CARD_PIXELS = sum(
    max(0, abs(2 * x - 161) - 90) ** 2 + max(0, abs(2 * y - 97) - 42) ** 2 <= 400
    for y in range(99)
    for x in range(163)
)
STEPS = (
    "blue",
    "card",
    "retain",
    "green",
    "hide",
    "show",
    "bad_alpha",
    "bad_red",
    "repair",
    "detach",
    "destroy_surface",
    "recreate",
    "release",
)
FIELDS = (
    "step",
    "created",
    "destroyed",
    "background_posts",
    "uploaded",
    "committed",
    "released",
    "consecutive_matches",
    "card_pixels",
    "changed_from_previous",
    "wrong_r",
    "wrong_g",
    "wrong_b",
    "unexpected",
    "bad_border",
    "unavailable",
    "transient_mismatch",
)


def expected():
    changes = (
        0,
        CARD_PIXELS,
        0,
        AREA,
        CARD_PIXELS,
        CARD_PIXELS,
        1,
        2,
        1,
        CARD_PIXELS,
        AREA,
        AREA,
        CARD_PIXELS,
    )
    rows = []
    posts = uploads = commits = releases = 0
    for n, changed in enumerate(changes):
        posts += n in (0, 3, 11)
        uploads += n in (1, 6, 7, 8, 11)
        commits += n in (1, 4, 5, 6, 7, 8, 9, 11, 12)
        releases += n in (9, 12)
        covered = CARD_PIXELS if n in (1, 2, 3, 5, 6, 7, 8, 11) else 0
        fields = (
            n,
            1 + (n >= 11),
            int(n >= 10),
            posts,
            uploads,
            commits,
            releases,
            2,
            covered,
            changed,
            int(n == 7),
            int(n == 6),
            0,
            0,
            0,
        )
        rows.append(",".join(map(str, fields)))
    return rows


def record(runs):
    return {
        "schema": 1,
        "scope": "isolated ARM64 Android 37.2, UiAutomation.takeScreenshot(Window), own app only",
        "hardware_tablet": False,
        "idroid": False,
        "surface_pixels": AREA,
        "pixel_format": "RGBA_8888",
        "fingerprints": fingerprint(HERE, INPUTS),
        "pattern_sha256": file_sha(PATTERN),
        "fields": list(FIELDS),
        "steps": list(STEPS),
        "runs": runs,
    }


def verify(data, pages=(4096, 16384)):
    require(file_sha(PATTERN) == CARD, "Reims reference pattern changed")
    rows = expected()
    require(isinstance(data, dict) and isinstance(data.get("runs"), list), "Missing panel runs")
    environments = [(p, d) for p in pages for d in DRIVERS]
    require(len(data["runs"]) == len(environments), "Missing or duplicate environment")
    runs = []
    for run, (page, driver) in zip(data["runs"], environments):
        require(isinstance(run, dict) and isinstance(run.get("rows"), list), "Missing window rows")
        require(len(run["rows"]) == len(rows), "Incomplete window lifecycle")
        for actual, baseline in zip(run["rows"], rows):
            require(isinstance(actual, str), "Invalid row")
            match = re.fullmatch(re.escape(baseline) + r",([0-9]{1,2}),([0-9]{1,2})", actual)
            require(match and sum(map(int, match.groups())) <= 88, "Window state or retry count mismatch")
        runs.append({"page_bytes": page, "renderer": driver, "rows": run["rows"]})
    require(json_text(data) == json_text(record(runs)), "Incomplete or inconsistent panel evidence")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="build the lab APK and start disposable AVDs")
    mode.add_argument("--verify", type=Path, help="verify a separate evidence file")
    parser.add_argument("--image-16k", type=Path, help="additional Android 37.2 16 KiB ARM64 system image")
    parser.add_argument("--only-4k", action="store_true", help="verify a 4 KiB-only trial")
    parser.add_argument("--output", type=Path, help="save a new checked report")
    args = parser.parse_args()
    if args.only_4k and not args.verify:
        parser.error("--only-4k requires an explicit --verify")
    if not args.run and (args.image_16k or args.output):
        parser.error("--image-16k and --output require --run")
    if args.output:
        require(not args.output.exists() and not args.output.is_symlink(), "Output already exists")
    pages = (4096,) if args.only_4k or (args.run and not args.image_16k) else (4096, 16384)
    data = record(matrix(args.image_16k)) if args.run else read_json(args.verify or SAVED)
    verify(data, pages)
    if args.output:
        publish(args.output, json_text(data))
    n = len(data["runs"])
    print(
        ("实跑" if args.run else "离线核对") + f"通过。{n} 组模拟器，{n * len(STEPS)} 个窗口状态，未实测平板。"
    )


if __name__ == "__main__":
    try:
        main()
    except (OSError, Problem, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
