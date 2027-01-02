"""Run the original XRING EFI probe, restore the QEMU FDT, then chainload Linux."""

import argparse
import http.client
import lzma
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from continuity.avd import fingerprint
from continuity.board import firmware as board
from continuity.boot import __main__ as boot
from continuity.boot import disk, machine
from continuity.xring import firmware as xring
from deploy.common import Problem, file_sha, json_text, publish, read_json, require
from vm.build import initramfs

HERE = Path(__file__).resolve().parent
SAVED = HERE / "observed.json"
CASES = ("direct", "bridge", "reject-copy", "no-table")
EFI = {
    "probe": xring.IMAGES["probe"],
    "bridge": "6422762880d3601841ad3bee92ce70fd44fe6b6bc867753d993ebe572c945b6c",
    "reject": "c73fb2be5df0608c36d8aefd1616676cf2db1f4fe032c6030577746f920791dc",
    "boot": disk.APP,
}
PROPERTIES = "068204fbca81c15e34ef147a3ef87008fc0a4d55630bbb3ed9ffe5df57d97b24"
KERNEL = "6.18.71" + disk.stub.suffix(4096)


def facts():
    record = read_json(board.SAVED)
    board.verify(record)
    return {
        "scope": "QEMU 11.2.0 virt, Cortex-A72, TCG, 768 MiB, read-only ESP, no network",
        "tablet": False,
        "xnu": False,
        "linux_received_tablet_tree": False,
        "kernel": disk.stub.PINS[4096]["Image"],
        "busybox": disk.efi.BUSYBOX,
        "edk2": {"code": disk.efi.FIRMWARE_RAW, "vars": disk.VARS_FD},
        "zig": xring.ZIG,
        "applications": EFI,
        "trees": {
            "micode": board.build.TREES["pad-merged"],
            "ota": record["observations"]["sha256"]["merged"],
            "reference": record["scope"],
            "xring_revision": board.build.XRING,
            "micode_revision": board.build.MICODE,
        },
        "sources": fingerprint(
            HERE,
            (
                "__main__.py",
                "bridge.zig",
                "reject.zig",
                "init",
                "../boot/disk.py",
                "../boot/loader.c",
                "../boot/machine.py",
                "../board/firmware.py",
                "../stock/ota.py",
                "../stub/__main__.py",
                "../xring/inputs.py",
                "../../vm/build.py",
            ),
        ),
    }


def expected(case):
    require(case in CASES, "未知桥接对照。")
    events = ["EDK II", "ESP"]
    if case == "no-table":
        return events + ["YLINK rejected no native table"]
    if case != "direct":
        for name, fixed in (("before", 0), ("OTA", 31), ("MICODE", 30), ("after", 0)):
            events.extend(
                [
                    "YLINK " + name,
                    "YT2 entry=aarch64 EL=1 timer_hz=62500000",
                    "YT2 filesystem=true block_io=true",
                    "YT2 gop=absent",
                    "YT2 source=firmware-table",
                ]
            )
            if fixed:
                events.extend(
                    [
                        f"YT2 board=Q81A banks=3 fixed={fixed} gic=match",
                        "YT2 o1_entry=reserved mailbox=outside initrd=missing",
                        "YT2 loaded_image_in_dt=ram",
                    ]
                )
            else:
                events.append("YT2 board=unconfirmed reason=OtherBoard")
            events.append(f"YT2 map_count={62 if fixed else 61} stride=48")
            events.append("YT2 handoff=disabled exit=return")
            if fixed:
                events.append("YLINK restored " + name)
        events.append("YLINK loader same volume")
        if case == "reject-copy":
            return events + ["YLINK copy changed", "YLINK rejected restoration"]
        events.append("YLINK native identical")
    return events + [
        "YBOOT EFI entry",
        "YBOOT EFI same volume",
        "Linux version " + KERNEL,
        f"YLINK Linux {KERNEL} aarch64 PID 1 page 4 KiB",
        "YLINK EFI virt gic-v3 768 MiB",
        f"YLINK properties 285 {PROPERTIES}",
        "reboot: Power down",
    ]


def parse(raw, case):
    require(not any(item in raw for item in machine.UNEXPECTED), f"{case} 发生异常。")
    if case in ("reject-copy", "no-table"):
        require(
            not any(item in raw for item in ("EFI stub:", "Kernel command line:", "Linux version ")),
            "拒绝后仍运行了内核。",
        )
    events = []
    for line in raw.splitlines():
        if line.startswith("UEFI firmware (version edk2-stable202608-"):
            events.append("EDK II")
        elif "BdsDxe: starting Boot" in line and '"UEFI Misc Device"' in line:
            events.append("ESP")
        elif line.startswith(("YT2 ", "YLINK ", "YBOOT ")):
            events.append(line)
        elif "Linux version " in line:
            events.append("Linux version " + line.split("Linux version ", 1)[1].partition(" ")[0])
        elif "reboot: Power down" in line:
            events.append("reboot: Power down")
    require(events == expected(case), f"桥接或拒绝事件与记录不一致 {case}")
    return {"events": events, "diagnostics": [k for k, s in machine.NOTICES.items() if s in raw]}


def verify(record):
    runs = {
        case: {"events": expected(case), "diagnostics": ["rng", "module_start", "no_tpm"]} for case in CASES
    }
    require(json_text(record) == json_text({**facts(), "runs": runs}), "实验来源或启动顺序改变。")


def build(work, args):
    zig = args.inputs.resolve() / "zig-aarch64-macos-0.14.1/zig"
    require(file_sha(zig) == xring.ZIG, "需要原版 Zig 0.14.1 Apple silicon 编译器。")
    for name in ("main.zig", "platform.zig", "fixtures.zig", "replay.zig"):
        shutil.copyfile(args.inputs / "xring/uefi" / name, work / name)
    xring.check_set(work, work.glob("*.zig"), xring.ZIG_SOURCES)
    for name in ("bridge.zig", "reject.zig"):
        shutil.copyfile(HERE / name, work / name)
    env = dict(
        PATH=os.defpath,
        TMPDIR=str(work),
        ZIG_GLOBAL_CACHE_DIR=str(work / "global"),
        ZIG_LOCAL_CACHE_DIR=str(work / "local"),
    )
    for source, image in (("main", "probe"), ("bridge", "bridge"), ("reject", "reject")):
        out = image + ".efi"
        subprocess.run(
            [
                zig,
                "build-exe",
                source + ".zig",
                "-target",
                "aarch64-uefi",
                "-O",
                "ReleaseSmall",
                "-j2",
                "-femit-bin=" + out,
            ],
            cwd=work,
            env=env,
            check=True,
            timeout=120,
        )
        require(file_sha(work / out) == EFI[image], f"EFI 编译结果不符 {image}")
    fw = args.firmware
    disk.unpack(
        work, fw / disk.efi.FIRMWARE, "code.fd", 1703355, disk.efi.FIRMWARE_ZIP, disk.efi.FIRMWARE_RAW
    )
    disk.unpack(work, fw / disk.VARS, "vars.fd", 263, disk.VARS_BZ, disk.VARS_FD)
    disk.application(work, args.ndk)
    esp = work / "esp"
    (esp / "EFI/BOOT").mkdir(parents=True)
    shutil.copyfile(work / "boot.efi", esp / "YLAB.EFI")
    shutil.copyfile(disk.stub.kernel(args.kernels / "result", 4096), esp / "LINUX.EFI")
    archive = args.vm / "initramfs.gz"
    require(file_sha(archive) == disk.RAMDISK, "需要已核验的 BusyBox 归档。")
    busybox = subprocess.check_output(["bsdtar", "-xOf", archive.resolve(), "busybox"], timeout=20)
    require(board.ota.digest(busybox) == disk.efi.BUSYBOX, "BusyBox 版本不符。")
    initramfs({"busybox": busybox, "init": (HERE / "init").read_bytes()}, esp / "INIT.GZ")


def samples(esp, args, trees):
    source = args.inputs / "xring/research/board.json"
    require(file_sha(source) == board.XRING_BOARD, "需要已核对的 UniXNU-XRING 板级摘要。")
    ref = read_json(source)
    vendor, directory = board.read_operations(args.chunks, fetch=args.fetch)
    base = board.base_slice(vendor, ref["vendor_boot"])
    overlay = board.overlay_slice(directory, ref["dtbo"])
    combined = board.merge(base, overlay, args.qemu_root)
    require(board.ota.digest(combined) == ref["merged"]["sha256"] == trees["ota"], "OTA 树摘要不符。")
    (esp / "OTA.DTB").write_bytes(combined)
    shutil.copyfile(args.inputs / "dtbs/pad-merged.dtb", esp / "MICODE.DTB")
    require(file_sha(esp / "MICODE.DTB") == trees["micode"], "公开树摘要不符。")


def run(args):
    record = facts()
    exe, env = machine.emulator(args.qemu_root)
    record["runs"] = {}
    with tempfile.TemporaryDirectory(prefix="yingtian-handoff-") as tmp:
        work = Path(tmp)
        build(work, args)
        esp = work / "esp"
        for case in CASES:
            if case == "bridge":
                samples(esp, args, record["trees"])
            name = {"direct": "boot", "reject-copy": "reject"}.get(case, "bridge")
            shutil.copyfile(work / (name + ".efi"), esp / "EFI/BOOT/BOOTAA64.EFI")
            command = machine.firmware_command(exe, "cortex-a72")
            if case == "no-table":
                i = command.index("-machine") + 1
                command[i] = command[i].replace("acpi=off", "acpi=on")
            guest = subprocess.run(
                command,
                cwd=work,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                check=True,
                timeout=90,
            )
            require(not guest.stderr, "QEMU 输出了额外诊断。")
            record["runs"][case] = parse(guest.stdout.decode(), case)
            print("通过", case, flush=True)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--verify", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--chunks", type=Path)
    source.add_argument("--fetch", action="store_true", help="read the five pinned public OTA ranges")
    parser.add_argument("--inputs", type=Path, default=disk.ROOT / ".work/xring")
    parser.add_argument("--output", type=Path)
    boot.inputs(parser)
    args = parser.parse_args()
    if not args.run and (args.output or args.fetch or args.chunks):
        parser.error("--output, --fetch and --chunks require --run")
    if args.run and not (args.fetch or args.chunks):
        parser.error("choose --chunks DIR or --fetch")
    if args.output:
        require(not os.path.lexists(args.output), "请指定新文件。")
    record = run(args) if args.run else read_json(args.verify or SAVED)
    verify(record)
    if args.output:
        publish(args.output, json_text(record))
    print(("实跑" if args.run else "离线核对") + "通过。4 个 QEMU 对照，8 次原版探针，4 次配置表还原。")
    print("同卷启动 Linux PID 1。与直接启动相比，除 /chosen 外 285 个属性一致。未启动平板或 XNU。")


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        Problem,
        ValueError,
        subprocess.SubprocessError,
        lzma.LZMAError,
        http.client.HTTPException,
    ) as exc:
        sys.exit(str(exc))
