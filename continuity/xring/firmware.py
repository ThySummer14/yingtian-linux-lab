"""Run the original diagnostic in QEMU, including the configuration-table path."""

import bz2
import hashlib
import os
import re
import selectors
import shutil
import subprocess
from pathlib import Path
from time import monotonic

from continuity.board.build import TREES
from continuity.uefi.__main__ import FIRMWARE_RAW, FIRMWARE_ZIP, NOTICES
from deploy.common import file_sha, require

from .inputs import ZIG_SOURCES, check_set

HERE = Path(__file__).resolve().parent
ZIG = "b3de43be2f2a65738c11d6bba5520e3e2f75a3aadbedd4ac3640a6a107fcd593"
IMAGES = {
    "probe": "990f644e7d9632e4a94c3fd2de2c257bf4eac5ae2aaa7211fdfa6b4aeae9e914",
    "pad": "3ded68c439c7c35a6a38cbbf415ee5def2fe89344a6ae9eb19efd7eb7e5d6e62",
    "phone": "eefc94a8ac0a5eb52722b29e727ff7017c04c75baa6bb5453a88677ef35de45d",
    "base": "b44d50db1b872f0f95dcdc07493f832aebd64ad1835d9db8961dbec019490990",
    "suite": "313f8805781d1604e3fa5a9501f820228302449b769730018c40a12e57a56da9",
}
CASES = ("acpi", "acpi-video", "dt", "dt-video")
VISITS = (
    "before",
    "sample-pad",
    "sample-phone",
    "sample-base",
    "after",
    "embedded-pad",
    "embedded-phone",
    "embedded-base",
)
MENU = re.compile(rb'BdsDxe: starting Boot[0-9A-Fa-f]{4} "BootManagerMenuApp"')


def prepare(work, inputs, bios):
    zig = inputs / "zig-aarch64-macos-0.14.1/zig"
    require(file_sha(zig) == ZIG, "Expected the official Zig 0.14.1 Apple silicon compiler")
    for name in ("platform", "main", "replay", "fixtures"):
        shutil.copyfile(inputs / "xring/uefi" / (name + ".zig"), work / (name + ".zig"))
    check_set(work, work.glob("*.zig"), ZIG_SOURCES)
    shutil.copyfile(HERE / "suite.zig", work / "suite.zig")
    require(file_sha(bios) == FIRMWARE_ZIP, "Unexpected EDK II archive")
    raw = bz2.decompress(bios.read_bytes())
    require(hashlib.sha256(raw).hexdigest() == FIRMWARE_RAW, "Unexpected EDK II firmware")
    (work / "code.fd").write_bytes(raw)
    sdk = subprocess.check_output(["/usr/bin/xcrun", "--show-sdk-path"], text=True).strip()
    env = dict(
        PATH=os.defpath,
        TMPDIR=str(work),
        SDKROOT=sdk,
        ZIG_GLOBAL_CACHE_DIR=str(work / "global"),
        ZIG_LOCAL_CACHE_DIR=str(work / "local"),
    )

    def build(*args):
        return subprocess.check_output([zig, *args], cwd=work, env=env, stderr=subprocess.STDOUT, timeout=120)

    build("fmt", "--check", "main.zig", "platform.zig", "replay.zig", "suite.zig")
    tests = build("test", "platform.zig", "--sysroot", sdk, "-lc", "-target", "aarch64-macos.13.0", "-j2")
    require(b"All 2 tests passed." in tests, "Platform tests incomplete")
    for image in IMAGES:
        src = {"probe": "main", "suite": "suite"}.get(image, "replay")
        if src == "replay":
            label = "basic" if image == "base" else image + "-merged"
            blob = work / (image + ".dtb")
            shutil.copyfile(inputs / "dtbs" / (label + ".dtb"), blob)
            require(file_sha(blob) == TREES[label], f"Wrong device tree for {label}")
            shutil.copyfile(blob, work / "fixture.dtb")
        out = image + ".efi"
        build(
            "build-exe",
            src + ".zig",
            "-target",
            "aarch64-uefi",
            "-O",
            "ReleaseSmall",
            "-j2",
            "-femit-bin=" + out,
        )
        require(file_sha(work / out) == IMAGES[image], f"Unexpected EFI build: {image}")
    esp = work / "esp/EFI/BOOT"
    esp.mkdir(parents=True)
    shutil.copyfile(work / "suite.efi", esp / "BOOTAA64.EFI")


def command(qemu, case, *, reference=False):
    require(case in CASES, "Unknown guest")
    acpi = "on" if case.startswith("acpi") else "off"
    args = [
        qemu,
        "-machine",
        f"virt,accel=tcg,gic-version=3,acpi={acpi}",
        "-cpu",
        "cortex-a72",
        "-m",
        "512M",
        "-nodefaults",
        "-no-user-config",
        "-nic",
        "none",
        "-monitor",
        "none",
        "-display",
        "none",
        "-serial",
        "stdio",
        "-bios",
        "code.fd",
        "-no-reboot",
        "-drive",
        "if=none,id=esp,format=raw,readonly=on,file=fat:esp",
        "-device",
        "virtio-blk-device,drive=esp",
    ]
    if not reference:
        args += ["-boot", "menu=on,splash-time=0"]
    if case.endswith("-video"):
        args += ["-device", "virtio-gpu-pci"]
    return args


def observe(work, args, env):
    """Read the serial pipe once. Keep a timing trace out of the portable result."""
    raw = bytearray()
    started = monotonic()
    cpu = os.times()
    first = None
    overlap = len(b'BdsDxe: starting Boot0000 "BootManagerMenuApp"')
    with (
        selectors.DefaultSelector() as selector,
        subprocess.Popen(
            args,
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ) as child,
    ):
        selector.register(child.stdout, selectors.EVENT_READ)
        try:
            while selector.select(max(0, started + 60 - monotonic())):
                start = max(0, len(raw) - overlap)
                block = os.read(child.stdout.fileno(), 16384)
                if not block:
                    break
                raw.extend(block)
                if first is None and b"LAB before" in raw[start:]:
                    first = monotonic()
                if MENU.search(raw, start):
                    break
                require(monotonic() < started + 60, "Unfinished EFI diagnostic")
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
    require(first is not None, "No diagnostic entry")
    done = os.times()
    seconds = done.children_user + done.children_system - cpu.children_user - cpu.children_system
    return bytes(raw), (first - started, monotonic() - started, seconds)


def parse(raw, case):
    require(case in CASES, "Unknown guest")
    stop = raw.rfind(b"LAB done")
    menu = list(MENU.finditer(raw))
    require(stop >= 0 and len(menu) == 1 and menu[0].start() > stop, "No return to EDK II")
    text = raw.decode(errors="replace")
    require("Synchronous Exception" not in text and "Kernel panic" not in text, "Unexpected guest fault")
    messages = [s for s in text.splitlines() if s.startswith(("YT2 ", "LAB "))]
    cursor = iter(messages)

    def expect(line):
        require(next(cursor, None) == line, f"{case}: expected {line}")

    video = case.endswith("-video")
    base = "NoTable" if case.startswith("acpi") else "OtherBoard"
    maps, boards = [], []
    for visit in VISITS:
        expect("LAB " + visit)
        expect("YT2 entry=aarch64 EL=1 timer_hz=62500000")
        expect("YT2 filesystem=true block_io=true")
        expect("YT2 gop=" + ("1280x800 stride=1280 format=3" if video else "absent"))
        embedded = visit.startswith("embedded-")
        expect("YT2 source=" + ("embedded-test-only" if embedded else "firmware-table"))
        if visit.endswith("-pad"):
            expect("YT2 board=Q81A banks=3 fixed=30 gic=match")
            expect("YT2 o1_entry=reserved mailbox=outside initrd=missing")
            if not embedded:
                expect("YT2 loaded_image_in_dt=ram")
            boards.append("Q81A")
        else:
            reason = base if visit in ("before", "after") else "OtherBoard"
            expect("YT2 board=unconfirmed reason=" + reason)
            boards.append(reason)
        match = re.fullmatch(r"YT2 map_count=([1-9]\d*) stride=48", next(cursor, ""))
        require(match, f"{case}: no valid memory map")
        maps.append(int(match[1]))
        expect("YT2 handoff=disabled exit=return")
        if visit.startswith("sample-"):
            expect("LAB restored")
    expect("LAB done")
    require(next(cursor, None) is None and maps[0] == maps[4], "Unexpected events or map count after restore")
    return {
        "observations": boards,
        "map_counts": maps,
        "graphics_output": "1280x800" if video else "absent",
        "firmware_notices": [k for k, s in NOTICES.items() if s in text],
        "table_restorations": 3,
        "returned_to_menu": True,
    }


def run(work, inputs, qroot, bios, compare_menu):
    qemu = qroot / "bin/qemu-system-aarch64"
    env = {"PATH": os.defpath, "DYLD_LIBRARY_PATH": str(qroot / "lib")}
    version = subprocess.check_output([qemu, "--version"], env=env, timeout=15).splitlines()[0]
    require(version == b"QEMU emulator version 11.2.0", "Expected QEMU 11.2.0")
    prepare(work, inputs, bios)

    def series(reference):
        cases = {}
        profile = "固件默认" if reference else "无人值守"
        for name in CASES:
            raw, times = observe(work, command(qemu, name, reference=reference), env)
            cases[name] = parse(raw, name)
            print(
                f"QEMU {name} {profile}  进入父程序 {times[0]:.3f} s，"
                f"整组 {times[1]:.3f} s，子进程 CPU {times[2]:.3f} s"
            )
        return cases

    cases = series(False)
    if compare_menu:
        require(series(True) == cases, "Menu wait changed diagnostic results")
        print("另外 4 次保留启动菜单等待的对照结果一致。")
    return {
        "mode": "TCG virt Cortex-A72, 512 MiB, private read-only ESP, no network",
        "cases": cases,
        "menu": "on, splash-time=0",
        "visits": list(VISITS),
        "qemu": version.decode(),
        "firmware": FIRMWARE_RAW,
        "zig": "0.14.1",
        "platform_tests": 2,
        "device_trees": TREES,
        "images": IMAGES,
        "q81a": {
            "banks": 3,
            "fixed_ranges_including_disabled": 30,
            "gic": "match",
            "o1_entry": "reserved",
            "mailbox": "outside",
            "initrd": "missing",
            "test_image_in_sample_ram": True,
        },
        "hardware": False,
        "xnu": False,
        "bootloader_tested": False,
    }
