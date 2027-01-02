"""Five diskless QEMU controls. Without --run, only verify local observations."""

import argparse
import bz2
import hashlib
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from continuity.avd import fingerprint
from deploy.common import Problem, file_sha, json_text, publish, read_json, regular, require

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SAVED = HERE / "observed.json"
FIRMWARE = "edk2-aarch64-code.fd.bz2"
FIRMWARE_ZIP = "39f67ec7f4b02b821a513dea561b8c33218eb1cb6a081f4deb737809883934f2"
FIRMWARE_RAW = "67b319d14dc0d20333950b22df5732c8f1a5d39de22208783341be2f9052d3c0"
IMAGE = "0c57da85c644612106cba32d3528151c73b752ad72eb0f20b898f677406e5e65"
BUSYBOX = "7d93682be37cf6ed46699f6fff546b80bf133cf8ec342c2d04bc23387f78bc34"
EFI_APP = "f244775d2ef760864199e25d59bfe99d218d28139022fee4c8d1cb807f584145"
CASES = ("console-dt", "console-acpi", "linux-dt", "linux-acpi", "linux-direct")
NOTICES = {
    "firmware_rng": "ArmTrngLib could not be correctly initialized",
    "firmware_start": "start failed:",
    "firmware_variables": "WorkSpaceRefresh failed",
    "no_tpm": "Tpm2SubmitCommand - Tcg2 - Not Found",
    "pci_range": "Memory resource size exceeds max for 32 bits",
}


def expected(case):
    require(case in CASES, "Unknown boot control")
    acpi = case.endswith("-acpi")
    direct = case == "linux-direct"
    if case.startswith("console"):
        return [
            "ARM64 EFI console ready",
            "FDT no" if acpi else "FDT yes",
            "ACPI2 yes" if acpi else "ACPI2 no",
            "returning to firmware",
        ]
    return [
        "kernel Linux 6.12.117+deb13-arm64 aarch64",
        "EFI no" if direct else "EFI yes",
        "ACPI yes" if acpi else "ACPI no",
        "board no DT" if acpi else "board QEMU virt",
        "userspace PID 1",
    ]


def parse(case, raw):
    markers = [line[5:] for line in raw.splitlines() if line.startswith("YLAB ")]
    require(markers == expected(case), f"{case}: incomplete or unexpected guest messages")
    stub = "EFI stub: Exiting boot services..." in raw
    require(stub == (case in ("linux-dt", "linux-acpi")), "Unexpected EFI kernel path")
    require(
        not any(
            x in raw for x in ("Kernel panic", "Synchronous Exception", "KASLR disabled due to lack of seed")
        ),
        "Unexpected boot failure or missing guest entropy",
    )
    return {
        "messages": markers,
        "linux_efi_exit": stub,
        "diagnostics": [k for k, needle in NOTICES.items() if needle in raw],
    }


def facts():
    return {
        "platform": "QEMU 11.2.0 arm64 virt, Cortex-A72, TCG, no disk, no network",
        "tablet": False,
        "bootloader_tested": False,
        "apple_guest": False,
        "os_chainloaded_by_test_app": False,
        "sources": fingerprint(HERE, ("hello.c", "init", "__main__.py", "../../vm/build.py")),
        "inputs": {FIRMWARE: FIRMWARE_ZIP, "firmware": FIRMWARE_RAW, "kernel": IMAGE, "busybox": BUSYBOX},
        "application": EFI_APP,
    }


def verify(record):
    require(isinstance(record, dict) and isinstance(record.get("runs"), dict), "Expected boot results")
    runs = {}
    for case in CASES:
        firmware = (
            [] if case == "linux-direct" else ["firmware_rng", "firmware_start", "firmware_variables", "no_tpm"]
        )
        pci = ["pci_range"] if case in ("linux-dt", "linux-direct") else []
        runs[case] = {
            "messages": expected(case),
            "linux_efi_exit": case in ("linux-dt", "linux-acpi"),
            "diagnostics": firmware + pci,
        }
    require(json_text(record) == json_text({**facts(), "runs": runs}), "Inconsistent boot experiment")


def build(work, args):
    from vm.build import initramfs

    def local(path):
        require(regular(path), "Missing file: " + path.name)
        return path.resolve()

    compiler = args.ndk.resolve() / "toolchains/llvm/prebuilt/darwin-x86_64/bin"
    clang, link = compiler / "clang", compiler / "lld-link"
    require(regular(args.firmware) and args.firmware.stat().st_size == 1703355, "Expected QEMU 11.2 firmware")
    packed = args.firmware.read_bytes()
    require(hashlib.sha256(packed).hexdigest() == FIRMWARE_ZIP, "Unrecognized firmware archive")
    firmware = bz2.decompress(packed)
    require(hashlib.sha256(firmware).hexdigest() == FIRMWARE_RAW, "Unrecognized firmware")
    (work / "code.fd").write_bytes(firmware)
    kernel = local(args.vm / "Image")
    require(file_sha(kernel) == IMAGE, "Expected the lab's pinned Debian kernel")
    ramdisk = local(args.vm / "initramfs.gz")
    require(
        ramdisk.stat().st_size < 8 * 1024 * 1024
        and file_sha(ramdisk) == "620488c22bb4ee41c8fa1931bb9f141b20cbe82ed2e2baab56af854d93d7caf8",
        "Expected the pinned lab ramdisk",
    )
    app = subprocess.check_output(["bsdtar", "-xOf", ramdisk, "busybox"], timeout=20)
    require(hashlib.sha256(app).hexdigest() == BUSYBOX, "Expected the lab's pinned BusyBox")
    initramfs({"busybox": app, "init": (HERE / "init").read_bytes()}, work / "init.gz")
    common = {"cwd": work, "check": True, "timeout": 40, "env": {"PATH": os.defpath, "TMPDIR": str(work)}}
    subprocess.run(
        [
            clang,
            "--target=aarch64-windows-msvc",
            "-std=c11",
            "-ffreestanding",
            "-fno-builtin",
            "-fshort-wchar",
            "-Wall",
            "-Werror",
            "-Os",
            "-c",
            HERE / "hello.c",
            "-o",
            "hello.obj",
        ],
        **common,
    )
    subprocess.run(
        [
            link,
            "/machine:arm64",
            "/subsystem:efi_application",
            "/entry:efi_main",
            "/nodefaultlib",
            "/timestamp:0",
            "/out:hello.efi",
            "hello.obj",
        ],
        **common,
    )
    require(file_sha(work / "hello.efi") == EFI_APP, "Recheck the ARM64 EFI build and NDK version")
    return kernel


def command(qemu, case, kernel):
    require(case in CASES, "Unknown guest")
    acpi = "on" if case.endswith("-acpi") else "off"
    cmd = [
        qemu,
        "-machine",
        f"virt,accel=tcg,acpi={acpi}",
        "-cpu",
        "cortex-a72",
        "-m",
        "768",
        "-nodefaults",
        "-no-user-config",
        "-nic",
        "none",
        "-monitor",
        "none",
        "-display",
        "none",
        "-device",
        "virtio-rng-device",
        "-serial",
        "stdio",
        "-no-reboot",
    ]
    if case != "linux-direct":
        cmd += ["-bios", "code.fd"]
    if case.startswith("console"):
        return cmd + ["-kernel", "hello.efi"]
    return cmd + [
        "-kernel",
        kernel,
        "-initrd",
        "init.gz",
        "-append",
        "console=ttyAMA0 loglevel=5 ylab_console=1",
    ]


def observe(work, cmd, env, case):
    # Stop only the child we started. Its terminal line is a checkpoint, not an OS shutdown.
    trace = work / (case + ".txt")
    last = ("YLAB " + expected(case)[-1]).encode()
    with trace.open("xb") as out:
        process = subprocess.Popen(
            cmd, cwd=work, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env
        )
        try:
            end = time.monotonic() + 45
            while process.poll() is None and time.monotonic() < end:
                require(trace.stat().st_size < (1 << 20), "Unexpected console volume")
                if last in trace.read_bytes():
                    break
                time.sleep(0.10)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
    return parse(case, trace.read_text(errors="replace"))


def run(args):
    qroot = args.qemu_root.resolve()
    binary = qroot / "bin/qemu-system-aarch64"
    env = {"PATH": os.defpath, "DYLD_LIBRARY_PATH": str(qroot / "lib")}
    version = subprocess.check_output([binary, "--version"], env=env, timeout=15)
    require(version.splitlines()[0] == b"QEMU emulator version 11.2.0", "Expected QEMU 11.2.0")
    with tempfile.TemporaryDirectory(prefix="yingtian-console-") as directory:
        work = Path(directory)
        kernel = build(work, args)
        return {
            **facts(),
            "runs": {case: observe(work, command(binary, case, kernel), env, case) for case in CASES},
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="build and run a diskless virtual guest on the Mac")
    mode.add_argument("--verify", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--firmware", type=Path, default=ROOT / ".work/uefi" / FIRMWARE)
    parser.add_argument("--vm", type=Path, default=ROOT / ".work/vm")
    parser.add_argument("--qemu-root", type=Path, default=ROOT / ".work/tools/runtime")
    parser.add_argument("--ndk", type=Path, default=ROOT / "idroid/.work/phase2/tools/android-ndk-r30")
    args = parser.parse_args()
    if args.output and not args.run:
        parser.error("--output needs --run")
    if args.output:
        require(not args.output.is_symlink() and not args.output.exists(), "Choose a new result file")
    data = run(args) if args.run else read_json(args.verify or SAVED)
    verify(data)
    if args.output:
        publish(args.output, json_text(data))
    print(("实跑" if args.run else "离线核对") + "通过。QEMU 两组 UEFI 控制台试验，三组 Linux 启动至 PID 1。")
    print("各次独立启动。未在小米平板启动，未验证 BL 状态或 macOS。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, Problem, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
