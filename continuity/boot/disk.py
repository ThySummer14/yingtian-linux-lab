"""Construct temporary firmware media and an empty, private lab root. No host mounts."""

import bz2
import hashlib
import os
import shutil
import subprocess
from pathlib import Path

from continuity.stub import __main__ as stub
from continuity.uefi import __main__ as efi
from deploy.common import file_sha, regular, require
from deploy.samples import drawing
from vm.build import initramfs

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
VARS = "edk2-aarch64-vars.fd.bz2"
VARS_BZ = "0011d83b5e67c691a58e3ae25a2e7fdf1d245a73d1b2b8bccb24af1a8c2e2523"
VARS_FD = "b3b855c5a80310168051164986855692d1bdb06e67619856177965cd87c6774f"
ARCH = "48e4913640a132f2b96252cbf3f2ea4989952eba7ea0009ef1bf03cf35f99c67"
RAMDISK = "620488c22bb4ee41c8fa1931bb9f141b20cbe82ed2e2baab56af854d93d7caf8"
ART = "12e3ff8e75047272ff8a769342c15f5ddcfcfc5bc5a474ec6b94bada5b3fbe45"
APP = "eba127ac8b42e9eabd7ce50b87c07524eb02437385556516f0461f472af48755"
TOOLS = (
    "etc/mke2fs.conf",
    "usr/bin/mke2fs",
    "usr/bin/cmp",
    "usr/lib/ld-linux-aarch64.so.1",
    "usr/lib/libc.so.6",
    "usr/lib/libblkid.so.1*",
    "usr/lib/libuuid.so.1*",
    "usr/lib/libext2fs.so.2*",
    "usr/lib/libcom_err.so.2*",
    "usr/lib/libe2p.so.2*",
)


def checked(path, size, digest):
    require(regular(path) and path.stat().st_size == size, f"Check input size for {path.name}")
    require(file_sha(path) == digest, f"Check pinned input {path.name}")
    return path


def unpack(work, source, name, size, packed, expanded):
    data = bz2.decompress(checked(source, size, packed).read_bytes())
    require(hashlib.sha256(data).hexdigest() == expanded, "Unrecognized firmware")
    (work / name).write_bytes(data)


def application(work, ndk, *, query=False):
    tools = ndk.resolve() / "toolchains/llvm/prebuilt/darwin-x86_64/bin"
    options = {"cwd": work, "timeout": 40, "check": True, "env": {"PATH": os.defpath, "TMPDIR": str(work)}}
    target = "query.efi" if query else "boot.efi"
    subprocess.run(
        [
            tools / "clang",
            "--target=aarch64-windows-msvc",
            "-std=c11",
            "-ffreestanding",
            "-fno-builtin",
            "-fshort-wchar",
            "-Wall",
            "-Werror",
            "-Os",
            *(["-DQUERY_CONSOLE"] if query else []),
            "-c",
            HERE / "loader.c",
            "-o",
            "loader.obj",
        ],
        **options,
    )
    subprocess.run(
        [
            tools / "lld-link",
            "/machine:arm64",
            "/subsystem:efi_application",
            "/entry:efi_main",
            "/nodefaultlib",
            "/base:0",
            "/timestamp:0",
            "/out:" + target,
            "loader.obj",
        ],
        **options,
    )
    if not query:
        require(file_sha(work / target) == APP, "Check the EFI build and NDK version")


def prepare(work, args):
    fw = args.firmware.resolve()
    unpack(work, fw / efi.FIRMWARE, "code.fd", 1703355, efi.FIRMWARE_ZIP, efi.FIRMWARE_RAW)
    unpack(work, fw / VARS, "vars.fd", 263, VARS_BZ, VARS_FD)
    application(work, args.ndk)
    for size, directory in ((4096, "result"), (16384, "result16")):
        kernel = stub.kernel(args.kernels / directory, size)
        shutil.copyfile(kernel, work / f"{size}.efi")

    vm = args.vm.resolve()
    archive = checked(vm / "arch.tar", 1910476800, ARCH)
    source = vm / "initramfs.gz"
    require(regular(source) and file_sha(source) == RAMDISK, "Check the lab BusyBox archive")
    busybox = subprocess.check_output(["bsdtar", "-xOf", source, "busybox"], timeout=20)
    require(hashlib.sha256(busybox).hexdigest() == efi.BUSYBOX, "Check the BusyBox binary")
    art = drawing()["layers.ora"]
    require(hashlib.sha256(art).hexdigest() == ART, "Unexpected generated OpenRaster sample")

    # Forward just the formatter, zero comparator, loader and libraries. No Linux tree on APFS.
    tools = subprocess.check_output(
        ["bsdtar", "-cf", "-", "--format=gnutar", *("--include=" + f for f in TOOLS), "@" + str(archive)],
        timeout=120,
    )
    for phase in ("probe", "provision", "save", "read"):
        files = {"busybox": busybox, "init": (HERE / "init").read_bytes(), "phase": phase.encode()}
        if phase == "provision":
            files.update({"tools.tar": tools, "prepare": (HERE / "prepare").read_bytes()})
        if phase in ("read", "save"):
            for name in ("session", "client", "lab.service"):
                files[name] = (HERE / name).read_bytes()
            files["expected"] = (ART + "  /home/studio/layers.ora\n").encode()
            if phase == "save":
                files["sample.ora"] = art
        initramfs(files, work / (phase + ".gz"))

    # Only these two fresh regular files can become writable data disks in the guest.
    for name, mib in (("root.raw", 3072), ("art.raw", 128)):
        with (work / name).open("xb") as stream:
            stream.truncate(mib << 20)
    return archive


def volume(work, case, *, query=False):
    # QEMU presents this private directory as a read-only FAT volume. Do not expose its parent.
    esp = work / "esp"
    (esp / "EFI/BOOT").mkdir(parents=True)
    shutil.copyfile(work / ("query.efi" if query else "boot.efi"), esp / "EFI/BOOT/BOOTAA64.EFI")
    if case.name != "missing-kernel":
        shutil.copyfile(work / f"{case.page}.efi", esp / "LINUX.EFI")
    shutil.copyfile(work / (case.phase + ".gz"), esp / "INIT.GZ")
    return esp
