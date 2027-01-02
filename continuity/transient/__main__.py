"""Check a saved memoryless-image experiment or rebuild both runtime versions offline."""

import argparse
import subprocess
import sys
from pathlib import Path

from continuity.heap.sources import ARCHIVES
from deploy.common import Problem, file_sha, json_text, publish, read_json, require

from .replay import AIR_SHA, HERE, PATCH_SHA, PR, TEXTURE, run

SAVED = HERE / "evidence.json"
SIZES = ((3408, 2272), (2272, 3408), (2560, 1706))


def metadata():
    return {
        "source": {
            "release": ARCHIVES["idroid"][1],
            "metal2vulkan": ARCHIVES["metal2vulkan"][1],
            "pr6441": PR,
            "patch_sha256": PATCH_SHA,
            "texture_sha256": TEXTURE,
            "air_sha256": AIR_SHA,
            "probe_sha256": {name: file_sha(HERE / name) for name in ("lab.rs", "pixels.rs", "replay.py")},
        },
        "driver": "Lavapipe",
        "physical_gpu": False,
        "frame_rate_measured": False,
        "native_lazy_memory_types": 0,
        "panel_columns": ["width", "height", "simulate_lazy", "clear_passes", "texture_allocations"],
        "route_columns": [
            "feedback_loop",
            "tile_image_color_read",
            "raster_order",
            "use_inputs",
            "effective_feedback_loop",
            "transient_attachment",
        ],
        "lifetime_columns": ["distinct_live", "kept_after_drop", "kept_at_249999999ns", "kept_at_250000000ns"],
        "upstream_1170x2532_columns": ["kept", "discarded_after_each_pass"],
        "pixel_columns": ["simulate_lazy", "four_slot_cap", "readbacks", "pixels", "fallbacks"],
    }


def expected(pooled):
    result = {
        "panel": [
            [w, h, simulate, 30, simulate * (1 if pooled else 30)] for w, h in SIZES for simulate in (0, 1)
        ],
        "route": [1, 0, 1, 1, 0, 1],
        "fetch": "failed_before_readback",
        "pixel_control": {
            "groups": [[0, 0, 12, 768, 0], [1, 0, 12, 768, 0], [1, 1, 12, 768, 6]],
            "rgba32uint_sha256": "e6e5d66512f587f76036a4822eece5ffebdbe126a3a68be98992ad3ab3641db9",
        },
        "multisample_resolve": "passed",
    }
    if pooled:
        result.update(lifetime=[33, 32, 32, 0], upstream_1170x2532=[1, 30])
    return result


def verify(data):
    wanted = {**metadata(), "v0.15.2": expected(False), "pr6441": expected(True)}
    require(json_text(data) == json_text(wanted), "临时图像分配、回收或附加回读记录有变化。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", type=Path)
    mode.add_argument("--run", action="store_true")
    for name in ("inputs", "cargo-cache", "vulkan", "output"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args(argv)
    build = (args.inputs, args.cargo_cache, args.vulkan, args.output)
    if args.run:
        if not all(build):
            parser.error("--run 需要 --inputs、--cargo-cache、--vulkan 和 --output。")
        data = {**metadata(), **run(*build[:3], args.scratch)}
    else:
        if any(build) or args.scratch:
            parser.error("重建参数只能与 --run 一起使用。")
        data = read_json(args.verify or SAVED)
    verify(data)
    if args.run:
        publish(args.output, json_text(data))
    print("Lavapipe 模拟惰性分配时，三种尺寸各清屏 30 次，独立纹理分配从 30 次降到 1 次。")
    print("上游原地读取测试在两版均于回读前失败。独立对照各回读 36 张图，共核对 4,608 个像素。")
    print("未运行玄戒 GPU，未测帧率。")


if __name__ == "__main__":
    try:
        main()
    except (Problem, OSError, subprocess.SubprocessError, ValueError) as exc:
        sys.exit(str(exc))
