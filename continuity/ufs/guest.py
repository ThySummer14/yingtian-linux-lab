"""Exercise only emulated read-only LUNs and virtual USB devices."""

import hashlib
import shutil
import socket
import struct
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path

from continuity.boot import disk, machine, screen
from continuity.stock import __main__ as stock
from deploy.common import Problem, regular, require
from vm.build import initramfs

HERE = Path(__file__).resolve().parent
CASES = ("no-bootconfig", "virtio-only", "swapped", "no-art", "ufs")
FILES = ("init", "session", "client", "paint.py", "waitusb")
NOTICES = {
    **machine.NOTICES,
    "no_kvm": "KVM is not available",
    "ufs_default_clock": "Undefined ref clk gating wait time, use default 255us",
    "no_bootconfig": "but no bootconfig found",
    "no_efivarfs": "request_module fs-efivarfs succeeded, but still no fs",
    "no_autofs4": "Failed to find module 'autofs4'",
}
BOTH = "049ad73dca533ba5dbb989587d90cfc3723b4fdc6ce8c88b6f1129e4438cbcc3"
BASE = "bd07825a467c8c2c0cccca9222b1d5dafe7eea6b738d64c98e5238ae52558690"
SAMPLE = b'ylab.target = "qemu-virt"\n\0'


def trailer(size):
    body = SAMPLE + b"\0" * (-(size + len(SAMPLE)) % 4)
    return body + struct.pack("<II", len(body), sum(body)) + b"#BOOTCONFIG\n"


def stage(work, vm, image):
    for name in ("root.raw", "art.raw", "boot.efi"):
        require(regular(work / name), "Expected private firmware lab inputs")
    esp = work / "esp"
    (esp / "EFI/BOOT").mkdir(parents=True)
    shutil.copyfile(work / "boot.efi", esp / "EFI/BOOT/BOOTAA64.EFI")
    (esp / "LINUX.EFI").write_bytes(image)
    files = {key: (HERE / key).read_bytes() for key in FILES}
    files["busybox"] = subprocess.check_output(["bsdtar", "-xOf", vm.resolve() / "initramfs.gz", "busybox"])
    require(hashlib.sha256(files["busybox"]).hexdigest() == disk.efi.BUSYBOX, "Wrong BusyBox version")
    files["lab.service"] = (disk.HERE / "lab.service").read_bytes()
    files["config"] = (stock.CONFIG + "  -\n").encode()
    files["expected"] = (disk.ART + "  /home/studio/layers.ora\n").encode()
    initramfs(files, esp / "INIT.GZ")
    return esp / "INIT.GZ"


def command(exe, case, fd):
    require(case in CASES, "Unexpected UFS test")
    cmd = machine.firmware_command(exe, "host")
    if case == "virtio-only":
        for name in ("root", "art"):
            cmd += machine.block(name, name + ".raw")
    else:
        cmd += ["-device", "ufs,serial=YINGTIANLAB,id=ufs0"]
        names = ("art", "root") if case == "swapped" else ("root", "art")
        for lun, name in enumerate(names):
            if name == "art" and case == "no-art":
                continue
            cmd += [
                "-drive",
                f"if=none,id={name},format=raw,readonly=on,file={name}.raw",
                "-device",
                f"ufs-lu,drive={name},bus=ufs0,lun={lun}",
            ]
    cmd += [
        "-device",
        "qemu-xhci,id=hub",
        "-device",
        "usb-kbd,bus=hub.0",
        "-device",
        "usb-tablet,bus=hub.0",
        "-chardev",
        f"socket,id=local,fd={fd}",
        "-object",
        "monitor-qmp,id=testqmp,chardev=local",
    ]
    return cmd


class Input(screen.Controls):
    def __init__(self, stream):
        super().__init__(stream)
        self.clicked = False

    def message(self, marker):
        if marker == "terminal open":
            self.key("n")
        elif marker == "both " + BOTH:
            require(self.keys == ["n"] and not self.clicked, "Early or repeated click")
            self.call(
                "input-send-event",
                events=[{"type": "abs", "data": {"axis": axis, "value": 16384}} for axis in "xy"],
            )
            for down in (True, False):
                self.call(
                    "input-send-event", events=[{"type": "btn", "data": {"button": "left", "down": down}}]
                )
            self.clicked = True
        elif marker == "base " + BASE:
            require(self.clicked, "Layer changed before click")
            self.key("q")
        elif marker == "terminal closed":
            self.key("f12")
        elif marker.startswith(("both ", "base ")):
            raise Problem("Unexpected OpenRaster frame")


def collect(process, monitor):
    rows, markers = [], []
    for stream, batch in machine.batches(process, None, time.monotonic() + 60):
        for line in batch:
            require(stream is process.stdout or not line, "Unexpected QEMU diagnostic")
            require(not any(s in line for s in machine.UNEXPECTED), "Unexpected Linux or firmware error")
            rows.append(line)
            if line.startswith("YBOOT "):
                markers.append(line[6:])
            if line.startswith("YUFS "):
                item = line[5:]
                require("failure" not in item and "failed" not in item, "Guest check failed: " + item)
                markers.append(item)
                monitor.message(item)
    require(process.wait(timeout=10) == 0, "Guest did not power down")
    log = "\n".join(rows)
    require(
        all(
            x in log
            for x in (
                "BdsDxe: starting Boot",
                "Linux version " + stock.RELEASE + " ",
                "random: crng init done",
                "reboot: Power down",
            )
        ),
        "Missing firmware, kernel, randomness or shutdown evidence",
    )
    return {
        "markers": markers,
        "diagnostics": [key for key, message in NOTICES.items() if message in log],
        "write_protected_disks": log.count("Write Protect is on"),
        "ufs_pci": "ufshcd 0000:00:03.0:" in log,
        "usb_keys": monitor.keys,
        "usb_clicked": monitor.clicked,
        "poweroff": True,
    }


def run(work, qemu, case):
    exe, env = qemu
    with ExitStack() as stack:
        local, child = socket.socketpair()
        stack.enter_context(local)
        stack.enter_context(child)
        local.settimeout(15)
        monitor = Input(stack.enter_context(local.makefile("rwb")))
        process = stack.enter_context(
            subprocess.Popen(
                command(exe, case, child.fileno()),
                cwd=work,
                env=env,
                pass_fds=(child.fileno(),),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
            )
        )
        try:
            child.close()
            monitor.start()
            return collect(process, monitor)
        finally:
            if process.poll() is None:
                process.kill()
