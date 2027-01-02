"""Rebuild and inspect EFI-capable ARM64 kernels for QEMU virt. Offline by default."""

import argparse
import gzip
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from continuity.avd import fingerprint
from deploy.common import Problem, json_text, new_dir, publish, read_json, regular, require

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SAVED = HERE / "observed.json"
SCRIPTS = (
    "kernel/compile.py",
    "kernel/make.sh",
    "kernel/build-guest.sh",
    "kernel/inputs.json",
    "vm/build.py",
    "vm/run.py",
    "vm/inputs.lock.json",
    "vm/guest/init",
    "third_party/omarchy/refresh.json",
)
REQUIRED = """
    ARM64 OF ARM_GIC_V3 ARM_PSCI_FW EFI EFI_STUB EFI_GENERIC_STUB EFI_PARAMS_FROM_FDT
    EFI_PARTITION FAT_FS VFAT_FS NLS NLS_CODEPAGE_437 NLS_ISO8859_1 EXT4_FS TMPFS
    PCI PCI_HOST_GENERIC VIRTIO_PCI VIRTIO_BLK HW_RANDOM_VIRTIO SERIAL_AMBA_PL011_CONSOLE
    BLK_DEV_INITRD RD_GZIP BINFMT_ELF BINFMT_SCRIPT DEVTMPFS PROC_FS SYSFS IKCONFIG
    SECURITY RANDOMIZE_BASE STACKPROTECTOR_STRONG UNMAP_KERNEL_AT_EL0
""".split()
PINS = {
    4096: {
        "Image": "2868ea188f7a088ba85d49ca7a1dafbb48445a651d432092dd79b6c03f58e184",
        "virt.generated.config": "3f8651c47d11319270a7749538462cfd28105537dd30ca00d1d767968fdd04cb",
        "config_bytes": 72167,
        "file_bytes": 8540672,
        "mapped_bytes": 8912896,
        "entry_rva": 6807812,
    },
    16384: {
        "Image": "7d1f803983d1b99640d953a1adc714acabe63ad2a2f469d772f4a6f8ea8b022c",
        "virt.generated.config": "33e7c866358a850f9056d16462d92c8d0fded9e5881306e97dd6e5ee14729ee2",
        "config_bytes": 72150,
        "file_bytes": 8958464,
        "mapped_bytes": 9502720,
        "entry_rva": 7070268,
    },
}


def suffix(page_bytes):
    require(type(page_bytes) is int and page_bytes in PINS, "Expected a 4 KiB or 16 KiB build")
    return "-yingtian-lab-efi%dk" % (page_bytes // 1024)


def fragment(page_bytes):
    base = (ROOT / "kernel/virt.config").read_text()
    require(
        base.count("-yingtian-lab-virt") == base.count("CONFIG_ARM64_4K_PAGES=y") == 1,
        "Check base configuration",
    )
    base = base.replace("-yingtian-lab-virt", suffix(page_bytes))
    base = base.replace("CONFIG_ARM64_4K_PAGES=y", "CONFIG_ARM64_%dK_PAGES=y" % (page_bytes // 1024))
    return base + "\n" + (HERE / "efi.config").read_text()


def check_config(config, page_bytes):
    lines = set(config.decode("ascii").splitlines())
    required = {"CONFIG_" + key + "=y" for key in REQUIRED}
    required.update(
        {
            "CONFIG_ARM64_%dK_PAGES=y" % (page_bytes // 1024),
            "CONFIG_PAGE_SHIFT=" + str(page_bytes.bit_length() - 1),
            'CONFIG_LOCALVERSION="' + suffix(page_bytes) + '"',
            'CONFIG_CMDLINE=""',
            'CONFIG_INITRAMFS_SOURCE=""',
        }
    )
    require(required <= lines, "Incomplete EFI kernel configuration")
    require(
        not lines.intersection({"CONFIG_ACPI=y", "CONFIG_CMDLINE_FORCE=y"}),
        "Expected DT and external options",
    )


def headers(data, page_bytes):
    """Read both the Linux Image header and the PE32+ entry in our uncompressed build."""
    require(len(data) >= 64 and data[:2] == b"MZ" and data[56:60] == b"ARM\x64", "Not an ARM64 EFI Image")
    mapped, flags = struct.unpack_from("<QQ", data, 16)
    require(
        not flags & 1 and (0, 4096, 16384, 65536)[flags >> 1 & 3] == page_bytes,
        "Wrong kernel page size or byte order",
    )
    (pe,) = struct.unpack_from("<I", data, 60)
    opt = pe + 24
    require(64 <= pe and opt + 70 <= len(data), "Invalid PE offset")
    signature, machine, count, opt_size = struct.unpack_from("<4sHH12xH", data, pe)
    require(signature == b"PE\0\0" and machine == 0xAA64, "Expected AArch64 PE/COFF")
    magic, entry, size, subsystem = struct.unpack_from("<H14xI36xI8xH", data, opt)
    require(magic == 0x20B and subsystem == 10 and size == mapped >= len(data), "Expected EFI application")
    first = opt + opt_size
    end = first + count * 40
    require(112 <= opt_size and end <= len(data), "Truncated PE section table")
    for offset in range(first, end, 40):
        name, virtual, rva, length, raw, attrs = struct.unpack_from("<8sIIII12xI", data, offset)
        if name.rstrip(b"\0") == b".text" and attrs & 0x20000000:
            require(
                end <= raw
                and raw + length <= len(data)
                and rva <= entry < rva + min(length, virtual) <= mapped,
                "Invalid EFI entry",
            )
            return {"file_bytes": len(data), "mapped_bytes": mapped, "entry_rva": entry}
    raise Problem("Missing executable text section")


def inspect(folder, page_bytes):
    require(page_bytes in PINS, "Unsupported kernel page size")
    pin = PINS[page_bytes]
    image, config = folder / "Image", folder / "virt.generated.config"
    require(regular(image) and image.stat().st_size == pin["file_bytes"], "Expected the lab EFI kernel")
    require(
        regular(config) and config.stat().st_size == pin["config_bytes"], "Expected generated configuration"
    )
    data, cfg = image.read_bytes(), config.read_bytes()
    facts = {
        "Image": hashlib.sha256(data).hexdigest(),
        "virt.generated.config": hashlib.sha256(cfg).hexdigest(),
    }
    require(all(pin[name] == value for name, value in facts.items()), "Unrecognized kernel or configuration")
    check_config(cfg, page_bytes)
    block = re.search(rb"IKCFG_ST(\x1f\x8b.*?)IKCFG_ED", data, re.DOTALL)
    require(block, "Missing built-in configuration")
    require(gzip.decompress(block[1]) == cfg, "Configuration does not match the kernel")
    facts["config_bytes"] = len(cfg)
    facts.update(headers(data, page_bytes))
    require(facts == pin, "Unexpected kernel layout")
    return facts


def kernel(folder, page_bytes):
    inspect(folder, page_bytes)
    return folder / "Image"


def record(images):
    return {
        "target": "QEMU virt arm64, EFI stub, external initrd, DT",
        "tablet": False,
        "boot_tested_by_builder": False,
        "sources": fingerprint(
            ROOT,
            SCRIPTS
            + (
                "kernel/virt.config",
                "continuity/stub/efi.config",
                "continuity/stub/__main__.py",
            ),
        ),
        "linux": read_json(ROOT / "kernel/inputs.json")["sha256"],
        "requirements": list(REQUIRED),
        "images_by_page_bytes": {str(n): facts for n, facts in images.items()},
    }


def verify(data):
    require(json_text(data) == json_text(record(PINS)), "Unexpected EFI kernel evidence")


def result(base, page_bytes):
    return base / ("result" if page_bytes == 4096 else "result16")


def build(output):
    """Give the existing compiler a private kernel directory. Share its verified read-only inputs."""
    cache = ROOT / ".work"
    source = cache / "kernel" / Path(read_json(ROOT / "kernel/inputs.json")["source"]).name
    require(regular(source), "Prepare the pinned Linux source in .work/kernel first")
    new_dir(output)
    with tempfile.TemporaryDirectory(prefix="stub-", dir=cache) as tmp:
        tree = Path(tmp)
        for name in SCRIPTS:
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, tree / name)
        work = tree / ".work"
        (work / "kernel").mkdir(parents=True)
        for name in ("vm", "tools", "debian", "arch"):
            (work / name).symlink_to(cache / name, target_is_directory=True)
        os.link(source, work / "kernel" / source.name)
        for size in PINS:
            (tree / "kernel/virt.config").write_text(fragment(size))
            subprocess.run([sys.executable, "-B", "kernel/compile.py"], cwd=tree, check=True)
            private = work / "kernel/result"
            dest = result(output, size)
            new_dir(dest)
            for name in ("Image", "virt.generated.config"):
                shutil.copyfile(private / name, dest / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--build", action="store_true", help="Compile both kernels in private build guests")
    mode.add_argument("--check", type=Path, help="Inspect an existing pair of build directories")
    mode.add_argument("--verify", type=Path, help="Verify a saved JSON record only")
    parser.add_argument("--output", type=Path, help="New build directory for --build")
    args = parser.parse_args()
    if args.build != (args.output is not None):
        parser.error("--build and --output must be used together")
    try:
        if args.build:
            build(args.output)
        folder = args.output or args.check
        if folder is None:
            verify(read_json(args.verify or SAVED))
            print("已核对两种 ARM64 内核的构建记录。")
        else:
            observations = record({size: inspect(result(folder, size), size) for size in PINS})
            verify(observations)
            if args.build:
                publish(folder / "observed.json", json_text(observations))
            print("已核对 4 KiB 和 16 KiB 两份 Linux Image 的内置配置、EFI 入口与文件摘要。")
        print("目标为 QEMU virt。构建检查不验证平板启动。")
    except (OSError, Problem, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
