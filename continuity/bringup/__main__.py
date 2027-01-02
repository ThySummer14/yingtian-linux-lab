"""Compile public O3 UART dependencies inside the ARM64 lab guest, or verify the saved observations."""

import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path

from continuity.avd import fingerprint
from continuity.board import build, drivers
from deploy import common
from deploy.common import Problem, json_text, publish, read_json, require

from . import bindings, evidence, runner, sources

HERE = Path(__file__).resolve().parent
SAVED = HERE / "observed.json"
REFERENCE = "9df5fa208b9f07f6ad24fa61d809778009da003ec6412a3887454aea1e892dcb"


def facts():
    return {
        "scope": "arm64-compile-and-modpost-only",
        "tablet_tested": False,
        "tablet_booted": False,
        "vendor_modules_loaded": False,
        "clock_or_reset_exercised": False,
        "all_modules_linked": False,
        "micode": {"commit": build.MICODE, "inputs_sha256": sources.INPUTS},
        "merged_q81a_dtb_sha256": build.TREES["pad-merged"],
        "linux_6.18.71_tar_xz": drivers.LINUX,
        "scripts": fingerprint(
            HERE,
            (
                "__main__.py",
                "bindings.py",
                "evidence.py",
                "sources.py",
                "sources.txt",
                "syscore.py",
                "kernel.config",
                "make.sh",
                "runner.py",
            ),
        ),
        "shared": fingerprint(
            Path(common.__file__).resolve().parents[1],
            (
                "kernel/build-guest.sh",
                "kernel/inputs.json",
                "vm/build.py",
                "vm/run.py",
                "vm/inputs.lock.json",
                "vm/guest/init",
            ),
        ),
        "tree_reader": fingerprint(build.HERE, ("build.py", "tree.py")),
    }


def verify(data):
    require(isinstance(data, dict) and "observations" in data, "缺少驱动对照记录。")
    result = data["observations"]
    require(
        hashlib.sha256(json_text(result).encode()).hexdigest() == REFERENCE, "编译、依赖或对照记录有差异。"
    )
    require(json_text(data) == json_text({**facts(), "observations": result}), "程序、输入或验证范围有差异。")


def observe(micode, dtb, work):
    require(common.regular(dtb) and dtb.stat().st_size < 2**21, "需要 Q81A 的 pad-merged.dtb。")
    files = sources.load(micode)
    board = bindings.serial(dtb.read_bytes(), files)
    vendor, plan = sources.stage(files)
    logs = runner.compile_linux(work, vendor)
    result = evidence.inspect(plan, logs)
    return {**facts(), "observations": {"serial1": board, "ddk": plan, **result}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="use a disposable, networkless compiler guest")
    mode.add_argument("--verify", type=Path)
    parser.add_argument(
        "--micode", type=Path, help="fixed MiCode checkout containing the paths in sources.txt"
    )
    parser.add_argument("--dtb", type=Path, help="pad-merged.dtb from continuity.board")
    parser.add_argument("--work", type=Path, help="existing directory for a private, disposable build")
    parser.add_argument("--output", type=Path, help="new JSON report only")
    args = parser.parse_args()
    if args.run:
        if not (args.micode and args.dtb and args.work):
            parser.error("--run needs --micode, --dtb and --work")
        require(not args.output or not os.path.lexists(args.output), "请指定新文件。")
        data = observe(args.micode, args.dtb, args.work)
    else:
        if any((args.micode, args.dtb, args.work, args.output)):
            parser.error("source and output paths require --run")
        data = read_json(args.verify or SAVED)
    verify(data)
    if args.output:
        publish(args.output, json_text(data))
    print(("实编" if args.run else "离线核对") + "符合记录。11 个目标中，原版 9 个、适配后 11 个生成 .o。")
    print("两个版本都能单独链接串口相关的 6 个 .ko。全组仍有 10 处引用缺 9 个符号。")
    print("没有加载小米模块、操作平板或验证串口输出。")


if __name__ == "__main__":
    try:
        main()
    except (Problem, OSError, ValueError, KeyError, subprocess.SubprocessError, RuntimeError) as exc:
        sys.exit(str(exc))
