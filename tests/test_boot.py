"""A boot can fail after EFI, after mounting a disk, or after a partial GPU flush."""

import hashlib
import io
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from continuity.boot import __main__ as boot
from continuity.boot import machine, screen
from deploy.common import Problem, read_json


class FirmwareTests(unittest.TestCase):
    def test_only_lab_disks_can_be_writable(self):
        for case in machine.CASES:
            with self.subTest(case=case.name):
                cmd = machine.command(
                    Path("/runtime/bin/qemu"), case, Path("/inputs,a/arch.tar"), 3, 4 if case.width else None
                )
                self.assertFalse({"-kernel", "-initrd", "-append", "-dtb", "-netdev", "-fsdev"} & set(cmd))
                self.assertEqual(cmd[cmd.index("-nic") + 1], "none")
                disks = [cmd[i + 1] for i, item in enumerate(cmd) if item == "-drive"]
                self.assertTrue(any("snapshot=on,file=vars.fd" in d for d in disks))
                self.assertTrue(any("file=fat:esp,readonly=on" in d for d in disks))
                if case.phase == "provision":
                    self.assertTrue(any("file=/inputs,,a/arch.tar,readonly=on" in d for d in disks))
                writable = [d.split("file=")[1].split(",")[0] for d in disks if "readonly=off" in d]
                allowed = {"provision": ["root.raw", "art.raw"], "save": ["art.raw"]}
                self.assertEqual(writable, allowed.get(case.phase, []))
                self.assertTrue(all("readonly=" in d or "snapshot=on" in d for d in disks))

    def test_a_linux_line_is_not_the_desktop_and_a_rejection_is_not_a_boot(self):
        record = read_json(boot.SAVED)
        boot.verify(record)
        for name in ("tablet", "xnu", "android", "hardware_graphics", "injected_kernel"):
            with self.subTest(name=name), self.assertRaises(Problem):
                boot.verify({**record, name: True})
        for case, key, value in (
            ("a72-16k", "linux_version_line", True),
            ("wrong-root", "markers", record["runs"]["read-4k"]["markers"]),
            ("read-4k", "powered_down_by_linux", False),
            ("read-16k-panel", "display", record["runs"]["read-4k-panel"]["display"]),
        ):
            bad = read_json(boot.SAVED)
            bad["runs"][case][key] = value
            with self.subTest(case=case), self.assertRaises(Problem):
                boot.verify(bad)

    def test_full_rgb_including_last_scanline_and_shape(self):
        header = b"P6\n48 32\n255\n"
        pixels = screen.SHADES[0] * (48 * 32)
        stripes = (hashlib.sha256(pixels[i : i + 288]).digest() for i in range(0, len(pixels), 288))
        reference = hashlib.sha256(b"".join(stripes)).hexdigest()
        with tempfile.TemporaryDirectory() as directory, ThreadPoolExecutor(2) as pool:
            path = Path(directory) / "frame"
            path.write_bytes(header + pixels)
            self.assertIsNone(screen.raster(path, 48, 32, 1, None))
            for workers in (None, pool):
                self.assertEqual(screen.raster(path, 48, 32, 0, workers), reference)
            path.write_bytes(header + pixels[:-1] + b"\x00")
            self.assertNotEqual(screen.raster(path, 48, 32, 0, pool), reference)
            for blob in (header + pixels[:-1], header + pixels + b"\n", b"P5" + header[2:] + pixels):
                path.write_bytes(blob)
                with self.assertRaises(Problem):
                    screen.raster(path, 48, 32, 0, pool)

    def test_screen_events_and_early_flush_cannot_advance_input(self):
        monitor = screen.Screen(io.BytesIO(), Path("."), machine.CASES[-1], None, None, {})
        with (
            patch.object(monitor, "call") as send,
            patch.object(screen, "raster", side_effect=["early", monitor.expected[0]["rgb16"]]) as digest,
        ):
            monitor.flushed = True
            monitor.capture()
            send.assert_not_called()
            monitor.message("terminal open")
            monitor.capture()
            self.assertEqual(monitor.keys, [])
            monitor.capture()
            self.assertEqual(digest.call_count, 1)
            with self.assertRaises(Problem):
                monitor.message("terminal closed")
            monitor.flushed = True
            monitor.capture()
            self.assertEqual(monitor.keys, ["n"])
            with self.assertRaises(Problem):
                monitor.message("terminal open")
            with self.assertRaises(Problem):
                monitor.finish()
