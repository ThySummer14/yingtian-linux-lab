"""Launch self-contained firmware boots and collect ordered events via separate pipes."""

import os
import selectors
import shutil
import socket
import subprocess
import time
from contextlib import ExitStack
from typing import NamedTuple

from deploy.common import Problem, regular, require
from . import disk, screen


class Case(NamedTuple):
    name: str
    page: int
    phase: str = "probe"
    cpu: str = "host"
    width: int = 0

    @property
    def height(self):
        return {0: 0, 1200: 800, 3408: 2272}[self.width]


CASES = (
    Case("missing-kernel", 4096),
    Case("a72-4k", 4096, cpu="cortex-a72"),
    Case("a72-16k", 16384, cpu="cortex-a72"),
    Case("max-16k", 16384, cpu="max"),
    Case("make-root", 4096, "provision"),
    Case("wrong-root", 4096, "read"),
    Case("write-4k", 4096, "save", width=1200),
    Case("read-16k-panel", 16384, "read", width=3408),
    Case("read-16k", 16384, "read", width=1200),
    Case("read-4k-panel", 4096, "read", width=3408),
    Case("read-4k", 4096, "read", width=1200),
)
CPU_REJECT = "EFI stub: ERROR: This 16 KB granular kernel is not supported by your CPU"
NOTICES = {
    "rng": "ArmTrngLib could not be correctly initialized",
    "module_start": "start failed:",
    "no_tpm": "Tpm2SubmitCommand - Tcg2 - Not Found",
    "no_bpf_lib": "Neither libbpf.so.1 nor libbpf.so.0",
    "no_gpt_loader_id": "EFI loader partition unknown",
}
UNEXPECTED = (
    "Kernel panic",
    "Synchronous Exception",
    "KASLR disabled due to lack of seed",
    "Oops:",
    "WorkSpaceRefresh failed",
    "ConvertPages: failed",
    "BUG:",
    "segfault at ",
    "YBOOT init failure",
    "YBOOT session failed",
    "YBOOT client failure",
    "Failed to connect stdout to the journal socket",
)


def emulator(root):
    root = root.resolve()
    exe = root / "bin/qemu-system-aarch64"
    env = {"PATH": os.defpath, "DYLD_LIBRARY_PATH": str(root / "lib")}
    output = subprocess.check_output([exe, "--version"], env=env, timeout=15)
    require(output.splitlines()[0] == b"QEMU emulator version 11.2.0", "Expected QEMU 11.2.0")
    return exe, env


def block(label, filename, *, writable=False, boot=False):
    opts = f"if=none,format=raw,id={label},file={str(filename).replace(',', ',,')}"
    device = f"virtio-blk-pci,drive={label},serial=ylab-{label}"
    return [
        "-drive",
        opts + (",readonly=off" if writable else ",readonly=on"),
        "-device",
        device + (",bootindex=1" if boot else ""),
    ]


def firmware_command(exe, cpu, *, menu=False):
    cmd = [
        exe,
        "-L",
        exe.parent.parent / "share/qemu",
        "-machine",
        "virt,gic-version=3,acpi=off,highmem=off",
        "-cpu",
        cpu,
        "-accel",
        "hvf" if cpu == "host" else "tcg",
        "-smp",
        "2" if cpu == "host" else "1",
        "-m",
        "768M",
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
        "-no-reboot",
        "-drive",
        "if=pflash,unit=0,format=raw,readonly=on,file=code.fd",
        "-drive",
        "if=pflash,unit=1,format=raw,snapshot=on,file=vars.fd",
        *block("esp", "fat:esp", boot=True),
        "-device",
        "virtio-rng-pci",
    ]
    if not menu:
        cmd += ["-boot", "menu=on,splash-time=0"]
    return cmd


def command(exe, case, archive, events_fd, fd=None, *, menu=False):
    require(case in CASES and bool(case.width) == (fd is not None), "Unexpected guest setup")
    cmd = firmware_command(exe, case.cpu, menu=menu)
    if case.phase == "provision":
        cmd += block("archive", archive)
        cmd += block("empty", "root.raw", writable=True)
        cmd += block("empty-art", "art.raw", writable=True)
    elif case.phase in {"read", "save"}:
        if case.width:
            cmd += [
                "-device",
                f"virtio-gpu-pci,xres={case.width},yres={case.height}",
                "-device",
                "virtio-keyboard-pci",
                "-device",
                "virtio-tablet-pci",
            ]
        cmd += block("other" if case.name == "wrong-root" else "root", "root.raw")
        cmd += block("art", "art.raw", writable=case.phase == "save")
    if fd is not None:
        cmd += [
            "-chardev",
            f"socket,id=local,fd={fd}",
            "-object",
            "monitor-qmp,id=testqmp,chardev=local",
            "-trace",
            "enable=virtio_gpu_cmd_res_flush",
        ]
    cmd += [
        "-chardev",
        f"socket,id=status,fd={events_fd}",
        "-device",
        "virtio-serial-pci",
        "-device",
        "virtserialport,chardev=status,name=ylab.events",
    ]
    return cmd


def batches(proc, status, deadline):
    # Firmware/printk, GPU traces and guest messages must not share a byte stream.
    streams = {proc.stdout: b"", proc.stderr: b""}
    if status is not None:
        streams[status] = b""
    with selectors.DefaultSelector() as selector:
        for stream in streams:
            selector.register(stream, selectors.EVENT_READ)
        while selector.get_map():
            events = selector.select(deadline - time.monotonic())
            require(events and time.monotonic() < deadline, "No complete boot before the watchdog")
            for key, _ in events:
                part = os.read(key.fd, 65536)
                prefix = streams[key.fileobj]
                if part:
                    rows = (prefix + part).split(b"\n")
                    streams[key.fileobj] = rows.pop()
                else:
                    selector.unregister(key.fileobj)
                    rows = [prefix] if prefix else []
                yield key.fileobj, [s.decode(errors="replace").rstrip("\r") for s in rows]


def collect(proc, status, case, monitor, clock):
    rows, marks = [], []
    last = "power-on"
    try:
        for stream, lines in batches(proc, status, time.monotonic() + 120):
            for line in lines:
                require(not any(item in line for item in UNEXPECTED), f"{case.name}: failed after {last}")
                if stream is proc.stderr:
                    if monitor and line.startswith("virtio_gpu_cmd_res_flush "):
                        monitor.flushed = True
                    elif line:
                        raise Problem("Unexpected QEMU diagnostic in " + case.name)
                    continue
                rows.append(line)
                if line.startswith("YBOOT "):
                    last = line[6:]
                    firmware_event = last in (
                        "EFI entry",
                        "EFI same volume",
                        "kernel not found",
                        "kernel returned",
                    )
                    require((stream is proc.stdout) == firmware_event, "Boot marker on the wrong channel")
                    clock[last] = time.perf_counter_ns()
                    marks.append(last)
                    if monitor:
                        monitor.message(last)
            if monitor:
                monitor.capture()
    except Problem as fail:
        raise Problem(f"{case.name} after {last}: {fail}") from fail
    require(proc.wait(timeout=10) == 0, "QEMU exited abnormally")
    clock["exit"] = time.perf_counter_ns()
    raw = "\n".join(rows)
    require("BdsDxe: starting Boot" in raw, "No firmware boot entry")
    return {
        "markers": marks,
        "firmware": "EDK II",
        "virtual_cpu": case.cpu,
        "linux_version_line": "Linux version 6.18.71" in raw,
        "powered_down_by_linux": "reboot: Power down" in raw,
        "cpu_rejected_16k": CPU_REJECT in raw,
        "display": monitor.finish() if monitor else None,
        "diagnostics": [k for k, message in NOTICES.items() if message in raw],
    }


def boot(work, qemu, archive, case, workers=None, export=None, *, menu=False, query=False):
    exe, env = qemu
    with ExitStack() as stack:
        esp = disk.volume(work, case, query=query)
        stack.callback(shutil.rmtree, esp)
        for name in ("root.raw", "art.raw"):
            require(regular(work / name), "Missing private lab disk")
        clock = {}
        monitor = None
        if case.width:
            local, child = socket.socketpair()
            stack.enter_context(local)
            stack.enter_context(child)
            local.settimeout(15)
            channel = stack.enter_context(local.makefile("rwb"))
            monitor = screen.Screen(channel, work, case, workers, export, clock)
        status, writer = socket.socketpair()
        stack.enter_context(status)
        stack.enter_context(writer)
        fds = (writer.fileno(), child.fileno()) if monitor else (writer.fileno(),)
        cmd = command(exe, case, archive, *fds, menu=menu)
        clock["start"] = time.perf_counter_ns()
        process = stack.enter_context(
            subprocess.Popen(
                cmd,
                env=env,
                cwd=work,
                pass_fds=fds,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
            )
        )
        try:
            writer.close()
            if monitor:
                child.close()
                monitor.start()
            result = collect(process, status, case, monitor, clock)
        finally:
            if process.poll() is None:
                process.kill()
        return result, clock
