"""Keep virtual console output, an OS boot and tablet evidence distinct."""

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from continuity import __main__ as overview
from continuity.uefi import __main__ as uefi
from deploy import plan
from deploy.common import Problem, read_json


class BootControlTests(unittest.TestCase):
    def test_records_require_five_distinct_checkpoints(self):
        data = read_json(uefi.SAVED)
        uefi.verify(data)
        for name in ("tablet", "apple_guest", "bootloader_tested", "os_chainloaded_by_test_app"):
            with self.subTest(name=name), self.assertRaises(Problem):
                uefi.verify({**data, name: True})
        data["runs"]["linux-direct"]["diagnostics"] = []
        with self.assertRaises(Problem):
            uefi.verify(data)

    def test_console_cannot_pass_for_a_kernel(self):
        line = "EFI stub: Exiting boot services...\n"
        for key in uefi.CASES:
            efi = key in ("linux-dt", "linux-acpi")
            guest = (line if efi else "") + "".join("YLAB " + s + "\r\n" for s in uefi.expected(key))
            self.assertEqual(uefi.parse(key, guest)["linux_efi_exit"], efi)
            for bad in (guest + "Kernel panic\n", guest + "YLAB extra\n", guest.rsplit("YLAB", 1)[0]):
                with self.assertRaises(Problem):
                    uefi.parse(key, bad)
            other = "linux-direct" if key != "linux-direct" else "console-dt"
            with self.assertRaises(Problem):
                uefi.parse(other, guest)

    def test_guest_has_neither_a_drive_nor_network(self):
        for case in uefi.CASES:
            cmd = uefi.command("qemu", case, "Image")
            self.assertTrue({"-nodefaults", "-no-user-config", "-no-reboot"}.issubset(cmd))
            self.assertEqual(cmd[cmd.index("-nic") + 1], "none")
            self.assertTrue(set(cmd).isdisjoint({"-drive", "-blockdev", "-hda", "-usb", "-netdev", "-virtfs"}))
            self.assertEqual("-bios" in cmd, case != "linux-direct")
            self.assertEqual("-initrd" in cmd, case.startswith("linux-"))
            self.assertEqual(cmd[cmd.index("-kernel") + 1], "Image" if "-initrd" in cmd else "hello.efi")

    @patch("deploy.device.Bridge", side_effect=AssertionError("offline review only"))
    def test_lock_is_separate_from_graphics_and_root(self, _):
        outputs = []
        for locked, expectation in ((True, "已锁定"), (False, "未锁定"), (None, "无法确认")):
            info = dict(plan.example("reference"), locked=locked)
            out = io.StringIO()
            with redirect_stdout(out):
                overview.review(plan.record(info, "reference"))
            lines = out.getvalue().splitlines()
            self.assertIn(expectation, next(line for line in lines if line.startswith("BL ·")))
            self.assertIn("无法证明已有 root", out.getvalue())
            outputs.append(next(line for line in lines if line.startswith("iDroid ·")))
        self.assertEqual(len(set(outputs)), 1)
