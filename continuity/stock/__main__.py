"""Read the fixed OTA's Linux Image and compare two virtual RAM boots. Offline by default."""

import argparse
import bz2
import gzip
import http.client
import lzma
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from continuity.avd import fingerprint
from continuity.stock import kernel as stock, ota
from continuity.stub import __main__ as stub
from continuity.uefi import __main__ as control
from deploy.common import Problem, file_sha, json_text, publish, read_json, require

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SAVED = HERE / "observed.json"
RAMDISK = "620488c22bb4ee41c8fa1931bb9f141b20cbe82ed2e2baab56af854d93d7caf8"
RELEASE = "6.18.21-android17-5-gc3cd730ba182-abogki587179908-4k"
CONFIG = "08d01cd15a30e80543b240a00f462e3b666ba6dc526b87510ea1b2c736e6fc41"
CASES = ("control-direct", "control-efi", "stock-direct", "stock-efi")
NOTICES = {
    **control.NOTICES,
    "kvm_unavailable": "KVM is not available. Ignoring kvm-arm.mode",
    "hyp_unavailable": "HYP mode not available",
}
GKI = {
    "built_in": """
        ARM64 ARM64_4K_PAGES ARM_GIC_V3 ARM_PSCI_FW BINFMT_ELF BINFMT_SCRIPT BLK_DEV_INITRD CMDLINE_EXTEND
        EFI EFI_GENERIC_STUB EFI_PARAMS_FROM_FDT EFI_PARTITION EFI_STUB EXT4_FS F2FS_FS FAT_FS IKCONFIG
        IKCONFIG_PROC INPUT_EVDEV MODULES NLS NLS_CODEPAGE_437 NLS_ISO8859_1 NULL_TTY OF PCI PCI_HOST_GENERIC
        PROC_FS RANDOMIZE_BASE RD_GZIP SCSI_UFSHCD SCSI_UFSHCD_PLATFORM SECURITY SERIAL_AMBA_PL011_CONSOLE
        STACKPROTECTOR_STRONG SYSFS TMPFS UNMAP_KERNEL_AT_EL0 USB_DWC3 USB_GADGET VFAT_FS
    """.split(),
    "module": ["VIRTIO_BLK", "VIRTIO_PCI"],
    "disabled": """
        ACPI ARM64_16K_PAGES CMDLINE_FORCE DEVTMPFS DRM_PANFROST DRM_PANTHOR DRM_VIRTIO_GPU
        EFI_ARMSTUB_DTB_LOADER HW_RANDOM_VIRTIO VIRTIO_MMIO
    """.split(),
    "not_listed": ["DEVTMPFS_MOUNT"],
}


def configuration(data):
    require(ota.digest(data) == CONFIG, "Unknown GKI configuration")
    lines = set(data.decode("utf-8").splitlines())
    require(
        {"CONFIG_ARM64_VA_BITS=39", "CONFIG_ARM64_PA_BITS=48", "CONFIG_PAGE_SHIFT=12"} <= lines,
        "Unexpected GKI address widths",
    )
    require(
        any(line.startswith('CONFIG_CMDLINE="console=ttynull ') for line in lines),
        "Unexpected built-in console",
    )
    groups = {name: [] for name in GKI}
    for key in sorted(key for group in GKI.values() for key in group):
        if "CONFIG_" + key + "=y" in lines:
            state = "built_in"
        elif "CONFIG_" + key + "=m" in lines:
            state = "module"
        elif "# CONFIG_" + key + " is not set" in lines:
            state = "disabled"
        else:
            state = "not_listed"
        groups[state].append(key)
    require(groups == GKI, "Unexpected kernel features")
    return groups


def inspect(image):
    require(ota.digest(image) == stock.IMAGE, "Unrecognized Linux Image")
    require(b"Linux version " + RELEASE.encode() + b" " in image, "Wrong Linux release")
    layout = stub.headers(image, 4096)
    require(
        layout == {"file_bytes": stock.IMAGE_SIZE, "mapped_bytes": 43712512, "entry_rva": 35880276},
        "Unexpected EFI application layout",
    )
    config = re.search(rb"IKCFG_ST(\x1f\x8b.*?)IKCFG_ED", image, re.DOTALL)
    require(config, "Expected an embedded kernel configuration")
    configuration(gzip.decompress(config[1]))


def expected(case):
    require(case in CASES, "Unexpected RAM test")
    is_stock = case.startswith("stock-")
    version = RELEASE if is_stock else "6.18.71-yingtian-lab-efi4k"
    checksum = CONFIG if is_stock else stub.PINS[4096]["virt.generated.config"]
    efi = case.endswith("-efi")
    driver = "no" if is_stock else "yes"
    return [
        f"kernel Linux {version} aarch64",
        "EFI yes" if efi else "EFI no",
        "ACPI no",
        "DT virt",
        f"config {checksum}",
        f"driver virtio_blk {driver}",
        f"driver virtio_rng {driver}",
        "filesystem ext4 yes",
        "filesystem vfat yes",
        "filesystem tmpfs yes",
        "initramfs PID 1",
        "switched tmpfs PID 1",
        "child wrote file",
    ]


def parse(case, output):
    signals = [line[5:] for line in output.splitlines() if line.startswith("YRAM ")]
    require(signals == expected(case), "Unexpected or incomplete guest: " + case)
    require(
        output.find("reboot: Power down") > output.find("YRAM child wrote file"),
        "Expected shutdown after the guest checks",
    )
    require(
        not any(text in output for text in ("Kernel panic", "Synchronous Exception", "BUG:")), "Guest fault"
    )
    require(("efi: EFI v2.7 by EDK II" in output) == case.endswith("-efi"), "Unexpected firmware")
    return {
        "messages": signals,
        "diagnostics": [key for key, text in NOTICES.items() if text in output],
        "guest_shutdown": True,
    }


def command(qemu, case, image):
    require(case in CASES, "Unexpected RAM test")
    mode = "linux-dt" if case.endswith("-efi") else "linux-direct"
    cmd = control.command(qemu, mode, image)
    cmd[-1] = "console=ttyAMA0 loglevel=7 ylab_ram=1 panic=1"
    return cmd


def run(args, image):
    from vm.build import initramfs

    compare = stub.kernel(args.control.resolve(), 4096)
    root = args.qemu_root.resolve()
    binary = root / "bin/qemu-system-aarch64"
    env = {"PATH": os.defpath, "DYLD_LIBRARY_PATH": str(root / "lib")}
    version = subprocess.check_output([binary, "--version"], env=env, timeout=15)
    require(version.splitlines()[0] == b"QEMU emulator version 11.2.0", "Expected QEMU 11.2.0")
    require(file_sha(args.firmware) == control.FIRMWARE_ZIP, "Unexpected EDK II")
    firmware = bz2.decompress(args.firmware.read_bytes())
    require(ota.digest(firmware) == control.FIRMWARE_RAW, "Unexpected firmware")
    require(file_sha(args.ramdisk) == RAMDISK, "Expected lab ramdisk")
    app = subprocess.check_output(["bsdtar", "-xOf", args.ramdisk, "busybox"], timeout=20)
    require(ota.digest(app) == control.BUSYBOX, "Expected lab BusyBox")
    runs = {}
    with tempfile.TemporaryDirectory(prefix="stock-") as temp:
        directory = Path(temp)
        local = directory / "Image"
        local.write_bytes(image)
        (directory / "code.fd").write_bytes(firmware)
        initramfs({"busybox": app, "init": (HERE / "init").read_bytes()}, directory / "init.gz")
        for case in CASES:
            kernel = local if case.startswith("stock-") else compare
            result = subprocess.run(
                command(binary, case, kernel),
                cwd=directory,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=45,
                check=True,
            )
            runs[case] = parse(case, result.stdout.decode("utf-8", errors="replace"))
    return record(runs)


def record(runs):
    return {
        "platform": "QEMU virt, TCG, Cortex-A72, DT, 768 MiB, no network or disk",
        "tablet": False,
        "vendor_modules_loaded": False,
        "xiaomi_bootloader": False,
        "full_ota_checked": False,
        "ota": {
            "host": ota.HOST,
            "path": ota.PATH,
            "bytes": ota.TOTAL,
            "metadata_sha256": ota.METADATA,
            "ranges": {**ota.SPANS, "boot": [stock.START, stock.LENGTH, stock.COMPRESSED]},
            "boot_sha256": stock.PARTITION,
            "boot_v4_ramdisk_bytes": 0,
            "operations": 48,
        },
        "linux": {
            "release": RELEASE,
            "kernel_sha256": stock.IMAGE,
            "config_sha256": CONFIG,
            "features": GKI,
            "virtual_bits": 39,
            "physical_bits": 48,
            "builtin_console": "ttynull",
            "page_bytes": 4096,
            "entry_rva": 35880276,
            "file_bytes": stock.IMAGE_SIZE,
            "mapped_bytes": 43712512,
        },
        "inputs": {
            "control": stub.PINS[4096]["Image"],
            "busybox": control.BUSYBOX,
            "firmware": control.FIRMWARE_RAW,
        },
        "sources": fingerprint(
            HERE,
            (
                "__main__.py",
                "kernel.py",
                "ota.py",
                "init",
                "../uefi/__main__.py",
                "../stub/__main__.py",
                "../../vm/build.py",
            ),
        ),
        "runs": runs,
    }


def verify(data):
    runs = {}
    for case in CASES:
        notices = (
            ["firmware_rng", "firmware_start", "firmware_variables", "no_tpm"]
            if case.endswith("-efi")
            else []
        )
        notices.append("pci_range")
        if case.startswith("stock-"):
            notices.extend(("kvm_unavailable", "hyp_unavailable"))
        runs[case] = {
            "messages": expected(case),
            "diagnostics": notices,
            "guest_shutdown": True,
        }
    require(json_text(data) == json_text(record(runs)), "Evidence does not match the RAM experiments")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="Boot Linux in fresh, diskless QEMU guests")
    mode.add_argument("--inspect", action="store_true", help="Inspect the Linux kernel only")
    mode.add_argument("--verify", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--fetch", action="store_true", help="Read three HTTPS ranges, 13.2 MB in total")
    source.add_argument("--parts", type=Path, help="Use private copies of those exact three ranges")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--firmware", type=Path, default=ROOT / ".work/uefi" / control.FIRMWARE)
    parser.add_argument("--control", type=Path, default=ROOT / ".work/stub-kernels/result")
    parser.add_argument("--ramdisk", type=Path, default=ROOT / ".work/vm/initramfs.gz")
    parser.add_argument("--qemu-root", type=Path, default=ROOT / ".work/tools/runtime")
    args = parser.parse_args()
    if (args.run or args.inspect) != (args.fetch or args.parts is not None):
        parser.error("choose --fetch or --parts only with --run or --inspect")
    if args.output and (not args.run or os.path.lexists(args.output)):
        parser.error("use a new --output file with --run")
    if args.inspect or args.run:
        image = stock.load(args.parts)
        inspect(image)
        print(f"已核对 yingtian OTA 的 Linux {RELEASE} 内核、EFI 入口和内置配置。")
        if args.inspect:
            return
        data = run(args, image)
    else:
        data = read_json(args.verify or SAVED)
    verify(data)
    if args.output:
        publish(args.output, json_text(data))
    print(("实跑" if args.run else "核对记录") + "通过。两种内核各以两种方式进入内存根文件系统并关机。")
    print("未连接平板，未执行小米引导程序或加载厂商模块。")


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        Problem,
        ValueError,
        http.client.HTTPException,
        subprocess.SubprocessError,
        lzma.LZMAError,
    ) as exc:
        sys.exit(str(exc))
