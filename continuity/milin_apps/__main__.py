"""Verify a saved MilinOS comparison or repeat it in a disposable ARM64 VM."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from deploy import milin
from deploy.common import Problem, json_text, publish, read_json, require

from .run import driver_digests, run

SAVED = Path(__file__).with_name("observed.json")


def expected():
    result = {
        "arch": "aarch64",
        "version": "3.14.4",
        "user": 65534,
        "isolated": True,
        "workflow": True,
        "layers": 96 * 64,
        "sample_pixels": 960 * 640,
        "reopened": True,
        "cycles": True,
        "model": True,
        "custom": True,
        "desktop_alive": True,
        "codec_frames": {"libx264": 8, "libx265": 8},
        "linux-session": {
            "desktop": "unknown",
            "egl": {"platform": "wayland", "renderers": ["llvmpipe"], "state": "ok"},
            "fps": None,
            "glx": {"renderers": [], "state": "skipped"},
            "session": "wayland",
            "vulkan": {"adapters": ["llvmpipe"], "state": "ok"},
            "wayland": {"presentation": "unknown", "state": "unavailable"},
        },
        "linux-graphics": {
            "gles": {
                "mismatches": [0] * 3,
                "pixels_per_frame": 96 * 64,
                "renderer": "software",
                "state": "verified",
            },
            "venus": {"available": [], "requires": None, "state": "no-client"},
            "vulkan": {"adapters": ["software"], "state": "ok"},
        },
    }
    # A positive screenshot readback does not guarantee a buffer event was visible
    # in the client trace. Do not upgrade an unknown Vulkan path to zero-copy.
    for case in ("stock", "milin", "vk", "gl"):
        gl = case in ("stock", "gl")
        result[case] = 4
        result[case + "_stale"] = True
        result[case + "_trace"] = "shm" if gl else "unknown"
        result[case + "_submitted"] = gl
        result[case + "_warnings"] = [] if gl else ["ambiguous"]
        result[case + "_composed"] = 4
        result[case + "_connections"] = 1 if gl else 2
        result[case + "_server"] = "shm"
    return {"rootfs": milin.ROOTFS, "inputs": driver_digests(), "result": result}


def verify(report):
    require(json_text(report) == json_text(expected()), "米粒应用环境、输入文件或预期画面不匹配。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--release", type=Path, help="directory with both v1.0 volumes, requires the QEMU lab")
    mode.add_argument("--verify", type=Path, help="read a local result without booting a guest")
    parser.add_argument("--output", type=Path, help="new JSON file for a verified VM run")
    args = parser.parse_args(argv)
    if args.output:
        if not args.release:
            parser.error("--output requires --release")
        require(not os.path.lexists(args.output), "请选择一个新文件。")
    data = run(args.release) if args.release else read_json(args.verify or SAVED)
    verify(data)
    if args.output:
        publish(args.output, json_text(data))
    print("已完成隔离虚拟机重放。" if args.release else "已核对保存的米粒应用记录，未启动虚拟机。")
    print("两版 Blender 各经 OpenGL 和 Vulkan 检查四帧，Krita 两份画稿均逐像素匹配。")
    print("使用软件渲染和软件编解码。未验证平板帧率、GPU、压感或视频硬件。")


if __name__ == "__main__":
    try:
        main()
    except (Problem, OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
