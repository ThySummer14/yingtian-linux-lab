"""Compare iDroid's macOS panel, GPU host mode and Android window aspect, offline."""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

from deploy.common import Problem, file_sha, json_text, publish, read_json, require

from .replay import ARCHIVES, HERE, PROBE, run_version

SAVED = HERE / "evidence.json"
AUTO = "2560x1706@320"
PORTRAIT = "1706x2560@320"
NATIVE = "3408x2272@320"
TALL = "2272x3408@320"
# name, width cap, portrait preference, attached, ikernel arguments, expected effective panel
CASES = (
    ("auto", 0, 0, 0, "", AUTO),
    ("auto_portrait", 0, 1, 0, "", PORTRAIT),
    ("limit", 1920, 0, 0, "", "1920x1280@160"),
    ("native", 0, 0, 0, "--panel 3408x2272@320", NATIVE),
    ("no_density", 0, 0, 0, "--panel 3408x2272", NATIVE),
    ("portrait_override", 0, 0, 0, "--panel 2272x3408", TALL),
    ("attached", 0, 0, 1, "--panel 2272x3408", TALL),
    ("landscape_override", 0, 1, 0, "--panel 3408x2272", NATIVE),
    ("different_ratio", 0, 0, 0, "--panel 1920x1080@160", "1920x1080@160"),
    ("low_density", 0, 0, 0, "--panel 3408x2272@189", "3408x2272@189"),
    ("high_density", 0, 0, 0, "--panel 3408x2272@190", "3408x2272@190"),
    ("bad_density", 0, 0, 0, "--panel 3408x2272@1001", NATIVE),
    ("bad_width", 0, 0, 0, "--panel 319x2272@480", AUTO),
    ("bad_height", 0, 0, 0, "--panel 2272x4097@480", AUTO),
    ("bad_spec", 0, 0, 0, "--panel invalid", AUTO),
    ("missing_value", 0, 0, 0, "--panel", AUTO),
    ("after_program", 0, 0, 0, "guest --panel 3408x2272", AUTO),
    ("last_valid", 0, 0, 0, "--panel 1920x1080@240 --panel 3408x2272 --panel bad", "3408x2272@240"),
)


def expected(merged):
    preference = "unspecified" if merged else "portrait"
    rows = []
    for name, cap, portrait, _, _, spec in CASES:
        default = "1920x1280@160" if cap else (PORTRAIT if portrait else AUTO)
        mode = (spec if merged else default).split("@")[0]
        width, height = map(int, mode.split("x"))
        rows.append([name, spec, mode, round(width * 1_000_000 / height)])
    return {
        "orientation": {
            "MainActivity": "unspecified",
            "SetupActivity": preference,
            "SettingsActivity": preference,
        },
        "rows": rows,
    }


def metadata():
    return {
        "archives": {key: {"commit": sha, "sha256": digest} for key, (sha, digest) in ARCHIVES.items()},
        "probe_sha256": file_sha(PROBE),
        "replay_sha256": file_sha(HERE / "replay.py"),
        "cases_sha256": hashlib.sha256(json_text(CASES).encode()).hexdigest(),
        "display": [3408, 2272, 320],
        "physical_device": False,
        "guest_booted": False,
        "columns": ["case", "effective_panel", "gpu_mode", "view_aspect_millionths"],
    }


def verify(data):
    wanted = {**metadata(), "v0.15.2": expected(False), "merged": expected(True)}
    require(json_text(data) == json_text(wanted), "面板尺寸、方向或上游版本与预期不符。")


def replay(release, merged):
    args = [":".join(map(str, case[:-1])) for case in CASES]
    return {
        **metadata(),
        "v0.15.2": run_version(release, "v0.15.2", args),
        "merged": run_version(merged, "merged", args),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", type=Path)
    mode.add_argument("--run", type=Path, nargs=2, metavar=("RELEASE_TAR_GZ", "MERGED_TAR_GZ"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if bool(args.run) != bool(args.output):
        parser.error("--run 和 --output 需要同时指定。")
    data = replay(*args.run) if args.run else read_json(args.verify or SAVED)
    verify(data)
    if args.run:
        publish(args.output, json_text(data))
    print(f"两版各 {len(CASES)} 组 macOS 尺寸及 Android 方向声明符合预期。")
    for key in ARCHIVES:
        different = sum(row[1].split("@")[0] != row[2] for row in data[key]["rows"])
        print(f"{key} · GPU 模式与面板尺寸不一致的有 {different} 组。")
    print("仅检查源码选取的参数，未启动苹果系统。")


if __name__ == "__main__":
    try:
        main()
    except (Problem, OSError, subprocess.SubprocessError, ValueError) as exc:
        sys.exit(str(exc))
