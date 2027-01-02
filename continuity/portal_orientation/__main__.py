"""Verify Portal's window policy and replay isolated Mutter pen and touch handlers."""
import argparse
import subprocess
import sys
from pathlib import Path

from deploy.common import Problem, file_sha, json_text, publish, read_json, require

from .replay import BASE, GNOME, HERE, MUTTER, paths, pen, replay

SAVED = HERE / "evidence.json"
LANDSCAPE = (3408, 2272)
PORTRAIT = LANDSCAPE[::-1]
NORMAL = (0, 0, 0)
LEFT = (7, 7, 7)
RIGHT = (4, 4, 4)
SWAPPED = (0, 4, 4)
# Rust args: w, h, hint at resize, hint after collecting, old w/h (upright), last quarter turn.
# Expectations are independent triples (wanted, allocated, settled), before and after the change.
CASES = {
    "cold_0": ((*LANDSCAPE, 0, 0, 0, 0, 4), "gnome", None, NORMAL, NORMAL),
    "cold_90": ((*PORTRAIT, 4, 4, 0, 0, 4), "gnome", None, LEFT, NORMAL),
    "cold_180": ((*LANDSCAPE, 3, 3, 0, 0, 4), "gnome", None, NORMAL, NORMAL),
    "cold_270": ((*PORTRAIT, 7, 7, 0, 0, 4), "gnome", None, RIGHT, NORMAL),
    "swap_90": ((*PORTRAIT, 4, 4, *LANDSCAPE, 4), "gnome", None, LEFT, SWAPPED),
    "swap_270": ((*PORTRAIT, 7, 7, *LANDSCAPE, 4), "gnome", None, RIGHT, SWAPPED),
    "swap_late": ((*PORTRAIT, 0, 4, *LANDSCAPE, 4), "gnome", None, (0, 4, 7), SWAPPED),
    "swap_cached": ((*PORTRAIT, 4, 4, *LANDSCAPE, 7), "gnome", None, LEFT, (0, 7, 7)),
    "resize": ((2272, 3392, 4, 4, *LANDSCAPE, 4), "gnome", None, LEFT, NORMAL),
    "swap_off": ((*PORTRAIT, 4, 4, *LANDSCAPE, 4), "gnome", 0, NORMAL, NORMAL),
    "force_hint": ((*PORTRAIT, 4, 4, 0, 0, 4), "gnome", 2, RIGHT, RIGHT),
    "missing_shell": ((*PORTRAIT, 4, 4, 0, 0, 4), "missing", None, LEFT, LEFT),
    "plasma": ((*PORTRAIT, 4, 4, 0, 0, 4), "plasma", None, LEFT, LEFT),
}


def metadata():
    trace = read_json(pen.HERE / "evidence.json")["per_revision"]
    require(
        trace["logical_xy"] == [list(p) for p in pen.POINTS]
        and trace["portal_button_masks"] == pen.BUTTONS
        and trace["pressure_eighths"] == list(range(1, 8)),
        "米粒输入参照已变更。",
    )
    return {
        "source_sha256": {name: sha for _, name, _, sha in paths()},
        "portal": {"parent": BASE, "gnome": GNOME},
        "mutter": MUTTER,
        "probe_sha256": {
            path.name: file_sha(path)
            for path in (
                HERE / "window.rs", HERE / "mutter.c", HERE / "replay.py", HERE / "__main__.py",
                pen.HERE / "encode.rs", pen.HERE / "evidence.json",
            )
        },
        "stroke": trace["logical_xy"],
        "window_mock": True,
        "hardware": False,
        "desktop_started": False,
        "columns": [
            "wanted", "allocated_transform", "settled", "buffer_width", "buffer_height",
            "event19", "window_query_request", "after_window_query",
            "buffer_query_request", "after_buffer_query", "warning", "pen_touch_pairs",
            "outside_logical_output",
        ],
    }


def observe(row, samples, points):
    require(len(row) == 10, "窗口返回值不足。")
    lines = samples.decode("ascii").splitlines()
    require(len(lines) == 8, "缺少显示事件或触笔采样。")
    code, warning = map(int, lines[0].split())
    require(code == row[5], "显示变换在传输中改变。")
    outside = 0
    for line, (x, y, buttons) in zip(lines[1:], points):
        # The synthetic logical monitor is half-size, shifted by (13, 29).
        tx, ty, mask = map(int, line.split())
        require((tx, ty, mask) == (x + 26, y + 58, buttons), "触笔坐标或侧键不符。")
        outside += not (26 <= tx < 26 + row[3] and 58 <= ty < 58 + row[4])
    return [*row, warning, len(lines) - 1, outside]


def expected():
    table = {"parent": {}, "gnome": {}}
    for name, (args, _, _, old, new) in CASES.items():
        for label, turns in (("parent", old), ("gnome", new)):
            initial, allocated, settled = turns
            width, height = args[:2]
            rotated = int(settled != 0)
            bw, bh = (height, width) if rotated else (width, height)
            retry = int(label == "gnome" and name in ("swap_90", "swap_270", "swap_late", "swap_cached"))
            code = {0: 0, 4: 1, 7: 3}[settled]
            table[label][name] = [
                initial, allocated, settled, bw, bh, code,
                retry, 0 if retry else settled, 0, settled, rotated, 7, rotated,
            ]
    return {**metadata(), "results": table}


def verify(data):
    require(json_text(data) == json_text(expected()), "窗口、回查、触笔或源码对照不符。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--urls", action="store_true")
    mode.add_argument("--verify", type=Path)
    mode.add_argument("--run", type=Path, metavar="INPUTS")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if bool(args.run) != bool(args.output):
        parser.error("--run 和 --output 需要同时指定。")
    if args.urls:
        for _, key, url, _ in paths():
            print(key, url)
        return
    if args.run:
        data = {**metadata(), "results": replay(args.run, CASES, observe)}
    else:
        data = read_json(args.verify or SAVED)
    verify(data)
    if args.run:
        publish(args.output, json_text(data))
    print(f"Portal 两版各 {len(CASES)} 组。新版 GNOME 冷启动正向，宽高恰好互换时仍可触发预旋转。")
    print("仅离线源码对照，未启动 Android 或 GNOME。")


if __name__ == "__main__":
    try:
        main()
    except (Problem, OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
