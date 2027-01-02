"""Check recorded firmware boots, or build private QEMU guests on an Apple silicon Mac."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from continuity.avd import fingerprint
from continuity.stub import __main__ as stub
from deploy.common import Problem, json_text, new_dir, publish, read_json, require

from . import disk, machine, screen

HERE, ROOT = disk.HERE, disk.ROOT
SAVED = HERE / "observed.json"


def facts():
    return {
        "machine": "QEMU 11.2.0 virt DT, no network, fresh EDK II variables",
        "android": False,
        "tablet": False,
        "xnu": False,
        "injected_kernel": False,
        "hardware_graphics": False,
        "boot_volume": "virtual read-only FAT /EFI/BOOT/BOOTAA64.EFI",
        "root": "private ext4, mounted read-only on desktop boots",
        "drawing": {"name": "layers.ora", "sha256": disk.ART, "bytes": 41959},
        "firmware": {disk.efi.FIRMWARE: disk.efi.FIRMWARE_ZIP, disk.VARS: disk.VARS_BZ},
        "efi_application": disk.APP,
        "linux": {str(page): pin["Image"] for page, pin in stub.PINS.items()},
        "userspace": {"arch.tar": disk.ARCH, "busybox": disk.efi.BUSYBOX},
        "sources": fingerprint(
            HERE,
            (
                "__main__.py",
                "machine.py",
                "disk.py",
                "screen.py",
                "frames.json",
                "loader.c",
                "init",
                "prepare",
                "client",
                "session",
                "lab.service",
                "../../vm/build.py",
                "../../deploy/samples.py",
                "../stub/__main__.py",
                "../uefi/__main__.py",
            ),
        ),
    }


def markers(case):
    result = ["EFI entry"]
    if case.name == "missing-kernel":
        return result + ["kernel not found"]
    result.append("EFI same volume")
    if case.name == "a72-16k":
        return result + ["kernel returned"]
    result += [
        "Linux 6.18.71" + stub.suffix(case.page) + " aarch64",
        "PID 1 EFI QEMU virt",
        f"page KiB {case.page // 1024}",
        "ESP read only",
    ]
    if case.phase == "probe":
        return result + ["probe complete"]
    if case.phase == "provision":
        return result + ["provisioning", "empty volumes verified", "Arch extracted", "root prepared"]
    if case.name == "wrong-root":
        return result + ["root rejected"]
    return result + [
        "ext4 read only",
        "systemd Arch Linux ARM",
        "seat ready",
        f"Sway 65534 {case.width}x{case.height} keyboard pointer",
        f"artwork {case.phase} 41959",
        "terminal open",
        "keyboard n",
        "terminal closed",
        "clean exit",
    ]


def expected(case):
    linux = case.name not in ("missing-kernel", "a72-16k")
    notice = ["rng", "module_start", "no_tpm"]
    display = None
    if case.width:
        notice.extend(["no_bpf_lib", "no_gpt_loader_id"])
        display = {"keys": ["n", "q", "f12"], "rgb16": [item["rgb16"] for item in screen.frames(case)]}
    return {
        "firmware": "EDK II",
        "virtual_cpu": case.cpu,
        "markers": markers(case),
        "linux_version_line": linux,
        "powered_down_by_linux": linux,
        "cpu_rejected_16k": case.name == "a72-16k",
        "display": display,
        "diagnostics": notice,
    }


def verify(record):
    stub.verify(read_json(stub.SAVED))
    require(isinstance(record, dict) and isinstance(record.get("runs"), dict), "启动记录格式错误。")
    runs = {case.name: expected(case) for case in machine.CASES}
    for name, spec in runs.items():
        require(json_text(record["runs"].get(name)) == json_text(spec), f"启动结果与预期不同 {name}")
    require(json_text(record) == json_text({**facts(), "runs": runs}), "启动环境或来源不同。")


def inputs(parser):
    where = ROOT / ".work"
    parser.add_argument("--vm", type=Path, default=where / "vm")
    parser.add_argument("--kernels", type=Path, default=where / "stub-kernels")
    parser.add_argument("--firmware", type=Path, default=where / "uefi")
    parser.add_argument("--ndk", type=Path, default=ROOT / "idroid/.work/phase2/tools/android-ndk-r30")
    parser.add_argument("--qemu-root", type=Path, default=where / "tools/runtime")


def run(args, benchmark=None):
    stub.verify(read_json(stub.SAVED))
    qemu = machine.emulator(args.qemu_root)
    if args.frames:
        new_dir(args.frames)
    runs = {}
    with (
        tempfile.TemporaryDirectory(prefix="yingtian-virt-") as d,
        ThreadPoolExecutor(max_workers=os.cpu_count() or 1) as pool,
    ):
        work = Path(d)
        archive = disk.prepare(work, args)
        for case in machine.CASES:
            result, _ = machine.boot(work, qemu, archive, case, pool, args.frames)
            require(json_text(result) == json_text(expected(case)), f"检查未通过 {case.name}")
            runs[case.name] = result
            print("通过", case.name, flush=True)
        if benchmark:
            benchmark(work, qemu, archive, pool)
    return {**facts(), "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--verify", type=Path)
    parser.add_argument("--frames", type=Path, help="new directory for synthetic QEMU PPM frames")
    parser.add_argument("--output", type=Path)
    inputs(parser)
    args = parser.parse_args()
    if (args.output or args.frames) and not args.run:
        parser.error("--frames and --output require --run")
    if args.output:
        require(not os.path.lexists(args.output), "输出文件已存在。")
        if args.frames:
            require(not args.output.resolve().is_relative_to(args.frames.resolve()), "请分开存放画面与记录。")
    record = run(args) if args.run else read_json(args.verify or SAVED)
    verify(record)
    if args.output:
        publish(args.output, json_text(record))
    print(
        ("实跑" if args.run else "离线核对") + "通过。11 组启动，含 3 组预期拒绝、5 次桌面和 10 帧整图检查。"
    )
    print("虚拟机通过 EFI 启动 Linux。未在平板启动，未验证解锁、玄戒图形或 Apple 系统。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, Problem, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
