"""Validate a synthetic S12 timing record or replay it from a local TeslaZY/iDroid source tree."""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

from continuity.avd import fingerprint
from deploy.common import Problem, json_text, publish, read_json, require

from .model import CONTROLS, HEIGHT, STREAMS, WIDTH, geometry, pages, scenarios, swap_counts
from .upstream import COMMIT, PINS, replay

HERE = Path(__file__).resolve().parent
SAVED = HERE / "observed.json"


def reference():
    return {
        "schema": 1,
        "commit": COMMIT,
        "scope": "synthetic host timing, fake service, gray8 fixtures only",
        "hardware_tablet": False,
        "android_service": False,
        "device_traces": False,
        "files": fingerprint(HERE, ("model.py", "upstream.py", "cursor.cpp", "__main__.py")),
        "sources": PINS.copy(),
        "assertions": {"cpu": 13, "gpu": 23, "python": 6},
        "counts": ["eligible", "structured"],
        "swap_end_controls": {seq: ([] if seq == "CC" else [2, 3]) for seq in CONTROLS},
        "streams": {label: swap_counts(stream) for label, stream in STREAMS.items()},
        "window_columns": ["eligible_gpu", "structured_gpu", "reported_total"],
        "windows_ns": {name: expected for name, _, expected in scenarios()},
        "gray8": {"size": [WIDTH, HEIGHT], "sha256": hashlib.sha256(b"".join(pages())).hexdigest()},
        "black_rows": geometry(),
    }


def verify(data):
    require(json_text(data) == json_text(reference()), "S12 记录缺项，或来源、计时和黑行结果与预期不符。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sources", type=Path, help="replay reviewed tests from a pinned iDroid checkout")
    mode.add_argument("--verify", type=Path, help="verify another record offline")
    mode.add_argument(
        "--gray8", type=Path, help="write synthetic gray8 frames for the optional upstream analyzer"
    )
    parser.add_argument("--output", type=Path, help="save a new replay result without overwriting")
    args = parser.parse_args()
    if args.output and not args.sources:
        parser.error("--output requires --sources")
    if args.gray8:
        publish(args.gray8, b"".join(pages()))
        return
    data = replay(args.sources, reference()) if args.sources else read_json(args.verify or SAVED)
    verify(data)
    if args.output:
        publish(args.output, json_text(data))
    status = "源码回放" if args.sources else "离线核对"
    print(
        f"S12 {status}通过。{len(data['streams'])} 组编号，{len(data['windows_ns'])} 个计时边界，"
        f"{len(data['black_rows']['first_frames'])} 段合成局部黑屏。未测平板帧率。"
    )


if __name__ == "__main__":
    try:
        main()
    except (OSError, Problem, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
