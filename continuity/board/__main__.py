"""Audit a fixed public Q81A source tree and Linux host controls. No network or hardware required."""

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from continuity.avd import fingerprint
from deploy.common import Problem, file_sha, json_text, new_dir, publish, read_json, require

from . import build, drivers, tree

HERE = Path(__file__).resolve().parent
SAVED = HERE / "observed.json"
REFERENCE = "1f0081b11754855d02193691df94bd34e9ed5ce074365cb9c79f92f3e712cae8"


def facts():
    return {
        "scope": "public-dts-and-isolated-driver-functions",
        "tablet": False,
        "os_booted": False,
        "hardware_drivers_tested": False,
        "firmware_or_runtime_memory_verified": False,
        "micode": {"commit": build.MICODE, "sources_sha256": build.INPUTS},
        "xring": {"commit": build.XRING, "comparison_sha256": build.COMPARISON},
        "linux_6.18.71_tar_xz": drivers.LINUX,
        "dtb_sha256": build.TREES,
        "scripts": fingerprint(
            HERE, ("sources.txt", "build.py", "tree.py", "drivers.py", "probe.c", "__main__.py")
        ),
    }


def verify(data):
    require(isinstance(data, dict) and "observations" in data, "缺少板级观测。")
    observed = data["observations"]
    require(
        hashlib.sha256(json_text(observed).encode()).hexdigest() == REFERENCE, "板型、内存或驱动对照不同。"
    )
    require(json_text(data) == json_text({**facts(), "observations": observed}), "来源、程序或验证范围不同。")


def observe(args):
    source = args.xring / "research/comparison.json"
    require(file_sha(source) == build.COMPARISON, "需要固定版 UniXNU-XRING 的静态设备树摘要。")
    comparison = read_json(source)
    require(not comparison["physical_devices_tested"], "这里仅核对静态样本。")
    with tempfile.TemporaryDirectory(prefix="yingtian-source-") as scratch:
        work = Path(scratch)
        count = build.stage(args.micode, work)
        blobs, warnings, identities = {}, {}, {}

        def collect(name, result):
            key, blob, log = result
            nodes = tree.nodes(blob)
            accepted = tree.q81a(nodes)
            require(accepted == (name == "pad"), "平板和对照板的区分失败。")
            identities[key] = {**tree.identity(nodes), "q81a": accepted}
            blobs[key], warnings[name] = blob, log
            return nodes

        collect("basic", build.compile_tree(work, args.tools, "basic"))
        # Q18 is an independent control. Scan Linux as soon as Q81A is ready, then join before publishing.
        with ThreadPoolExecutor(max_workers=1) as worker:
            phone = worker.submit(build.compile_tree, work, args.tools, "phone")
            pad = collect("pad", build.compile_tree(work, args.tools, "pad"))
            board = tree.analyze(pad, comparison)
            checks = drivers.compare(work, args.linux, board)
            collect("phone", phone.result())
        result = {
            "micode_files": count,
            "identities": identities,
            "dtc_warnings": warnings,
            "q81a": board,
            "drivers": checks,
        }
    return {**facts(), "observations": result}, blobs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--run", action="store_true", help="rebuild from local sources and run isolated C checks"
    )
    mode.add_argument("--verify", type=Path)
    parser.add_argument("--micode", type=Path, help="MiCode source root containing the files in sources.txt")
    parser.add_argument("--xring", type=Path, help="UniXNU-XRING checkout")
    parser.add_argument("--linux", type=Path, help="linux-6.18.71.tar.xz")
    parser.add_argument("--tools", type=Path, help="optional dtc installation root with bin/ and lib/")
    parser.add_argument("--output", type=Path, help="new report file")
    parser.add_argument("--save-dtbs", type=Path, help="new directory for three local replay inputs")
    args = parser.parse_args()
    if args.run:
        if not (args.micode and args.xring and args.linux):
            parser.error("--run needs --micode, --xring and --linux")
        for path in (args.output, args.save_dtbs):
            require(not path or not os.path.lexists(path), "请使用新的输出路径。")
        if args.output and args.save_dtbs:
            require(
                not args.output.resolve().is_relative_to(args.save_dtbs.resolve())
                and not args.save_dtbs.resolve().is_relative_to(args.output.resolve()),
                "请分开存放报告和设备树。",
            )
        data, blobs = observe(args)
    else:
        if any((args.micode, args.xring, args.linux, args.tools, args.output, args.save_dtbs)):
            parser.error("source and output paths require --run")
        data = read_json(args.verify or SAVED)
    verify(data)
    if args.save_dtbs:
        new_dir(args.save_dtbs)
        for name, blob in blobs.items():
            publish(args.save_dtbs / (name + ".dtb"), blob)
    if args.output:
        publish(args.output, json_text(data))
    print(
        ("实跑" if args.run else "离线核对") + "通过。公开 Q81A 和 OTA 摘要均为三段 8 GiB，保留节点相差两项。"
    )
    print("八个 SMMU 节点均声明三个参数。独立函数测试中通用驱动要求一个，O3 驱动要求三个。")
    print("没有启动平板、加载驱动或验证运行时内存。")


if __name__ == "__main__":
    try:
        main()
    except (Problem, OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
