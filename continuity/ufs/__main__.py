"""Use the unchanged OTA Linux Image and the private Arch and artwork disks from continuity.boot."""

import argparse
import http.client
import lzma
import os
import subprocess
import sys
from pathlib import Path

from continuity.avd import fingerprint
from continuity.boot import __main__ as boot
from continuity.boot import disk
from continuity.stock import __main__ as stock
from continuity.stock import kernel
from deploy.common import Problem, file_sha, json_text, publish, read_json, require

from . import guest

SAVED = guest.HERE / "observed.json"


def facts():
    return {
        "platform": "QEMU 11.2 virt, EDK II, Linux EFI stub, no network",
        "tablet": False,
        "xiaomi_bootloader": False,
        "android_userspace": False,
        "vendor_modules_loaded": False,
        "physical_ufs": False,
        "gpu_acceleration": False,
        "scanout": False,
        "gki": {"release": stock.RELEASE, "sha256": kernel.IMAGE, "config": stock.CONFIG},
        "application": disk.APP,
        "disks": ["LUN0 read-only 3072 MiB Arch Linux ARM", "LUN1 read-only 128 MiB artwork"],
        "art": disk.ART,
        "display": "960x640 Sway headless, pixman, grim RGB",
        "sources": fingerprint(
            guest.HERE,
            ("__main__.py", "guest.py", *guest.FILES, "../stock/observed.json", "../boot/observed.json"),
        ),
    }


def expected(case):
    require(case in guest.CASES, "Unknown storage test")
    desktop = case == "ufs"
    marks = ["EFI entry", "EFI same volume", f"PID 1 {stock.RELEASE} aarch64", "config verified"]
    notices = ["rng", "module_start", "no_tpm"]
    if desktop:
        notices += ["no_bpf_lib", "no_gpt_loader_id"]
    notices.append("no_kvm")
    if case != "virtio-only":
        notices.append("ufs_default_clock")
    if case == "no-bootconfig":
        notices.append("no_bootconfig")
        marks.append("rejected missing bootconfig")
    else:
        marks.append("bootconfig read")
        if desktop:
            notices += ["no_efivarfs", "no_autofs4"]
            marks += [
                "read only LUNs 0 1",
                "ext4 switch",
                "systemd Arch Linux ARM",
                "Sway 65534 960x640 USB keyboard pointer",
                "artwork verified",
                "terminal open",
                "keyboard n",
                "both " + guest.BOTH,
                "base " + guest.BASE,
                "keyboard q",
                "terminal closed",
                "clean exit",
            ]
        else:
            reason = {"virtio-only": "no controller", "swapped": "system LUN", "no-art": "art LUN"}
            marks.append("rejected " + reason[case])
    return {
        "markers": marks,
        "diagnostics": notices,
        "write_protected_disks": {"virtio-only": 0, "no-art": 1}.get(case, 2),
        "ufs_pci": case != "virtio-only",
        "usb_keys": ["n", "q", "f12"] if desktop else [],
        "usb_clicked": desktop,
        "poweroff": True,
    }


def verify(record):
    boot.verify(read_json(boot.SAVED))
    stock.verify(read_json(stock.SAVED))
    wanted = {case: expected(case) for case in guest.CASES}
    require(json_text(record) == json_text({**facts(), "runs": wanted}), "原厂内核启动证据与预期不同。")


def run(args):
    image = kernel.load(args.parts)
    stock.inspect(image)
    runs = {}

    def exercise(work, qemu, archive, pool):
        ramdisk = guest.stage(work, args.vm, image)
        for case in guest.CASES:
            if case == "virtio-only":
                # All subsequent boots use the same initial filesystem plus a diagnostic XBC record.
                with ramdisk.open("ab") as stream:
                    stream.write(guest.trailer(stream.tell()))
            got = guest.run(work, qemu, case)
            require(json_text(got) == json_text(expected(case)), f"Storage or desktop mismatch in {case}")
            runs[case] = got
            print("通过", case, flush=True)
        require(file_sha(work / "esp/LINUX.EFI") == kernel.IMAGE, "Kernel changed")

    boot.verify(boot.run(args, benchmark=exercise))
    return {**facts(), "runs": runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--verify", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--fetch", action="store_true", help="read the three pinned HTTPS ranges")
    source.add_argument("--parts", type=Path, help="local stock OTA ranges")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--frames", type=Path, help="optional new folder for the preceding virtio GPU run only"
    )
    boot.inputs(parser)
    args = parser.parse_args()
    if args.run != (args.fetch or args.parts is not None):
        parser.error("choose --fetch or --parts only with --run")
    if not args.run and (args.output or args.frames):
        parser.error("use --output and --frames only with --run")
    if args.output:
        require(not os.path.lexists(args.output), "输出已存在。")
        if args.frames:
            require(not args.output.resolve().is_relative_to(args.frames.resolve()), "请分开存放画面与记录。")
    record = run(args) if args.run else read_json(args.verify or SAVED)
    verify(record)
    if args.output:
        publish(args.output, json_text(record))
    print(("实跑" if args.run else "离线核对") + "通过。原厂内核 5 组，含 4 组按预期拒绝。")
    print("虚拟 UFS 只读启动 Arch，两张图层画面均通过。未验证玄戒 UFS、GPU、屏幕或真机启动。")


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        ValueError,
        http.client.HTTPException,
        lzma.LZMAError,
        Problem,
        subprocess.SubprocessError,
    ) as exc:
        sys.exit(str(exc))
