"""Only verified ranges and an observed switch to the new root count."""

import bz2
import hashlib
import lzma
import unittest
from unittest.mock import patch

from continuity.stock import __main__ as stock
from continuity.stock import kernel, ota
from deploy.common import Problem, read_json


class StockTests(unittest.TestCase):
    @patch("continuity.stock.ota.http.client.HTTPSConnection")
    def test_only_partial_response_accepted(self, connect):
        client = connect.return_value
        response = client.getresponse.return_value
        good = {
            "Content-Range": f"bytes 10-12/{ota.TOTAL}",
            "Content-Length": "3",
        }
        response.status = 206
        response.getheader.side_effect = good.get
        response.read.return_value = b"abc"
        self.assertEqual(ota.get_range(10, 3), b"abc")
        client.request.assert_called_once_with("GET", ota.PATH, headers={"Range": "bytes=10-12"})
        response.read.assert_called_once_with(3)
        response.read.reset_mock()
        for code, headers in (
            (200, good),
            (302, good),
            (206, {**good, "Content-Range": "bytes 10-12/13"}),
            (206, {**good, "Content-Length": "4"}),
            (206, {**good, "Transfer-Encoding": "chunked"}),
        ):
            response.status = code
            response.getheader.side_effect = headers.get
            with self.subTest(code=code, headers=headers), self.assertRaises(Problem):
                ota.get_range(10, 3)
        response.read.assert_not_called()
        with self.assertRaises(Problem):
            ota.get_range(0, ota.TOTAL)

    def test_manifest_fields_and_extent_integrity(self):
        self.assertEqual(ota.one(b"\x08\x80\x20", 1), 4096)
        self.assertEqual(ota.one(b"\x0a\x04boot", 1), b"boot")
        for bad in (b"\x0a\x04boo", b"\x08\x80", b"\x08" + b"\xff" * 11, b"\x0f\0", b"\x08\x01\x08\x02"):
            with self.subTest(data=bad), self.assertRaises((ValueError, Problem)):
                ota.one(bad, 1)
        with patch.object(kernel, "CHUNK", 4096):
            for tag, compress in ((1, bz2.compress), (8, lzma.compress)):
                raw = bytes(4096)
                piece = compress(raw)
                op = (tag, 0, len(piece), hashlib.sha256(piece).digest())
                self.assertEqual(kernel.decode(piece, op), raw)
                with self.assertRaises(Problem):
                    kernel.decode(piece[:-1], op)
        with self.assertRaises(Problem):
            kernel.collect([bytes(4096)], None)

    def test_diskless_vm_requires_shutdown_and_an_independent_root(self):
        for case in stock.CASES:
            cmd = stock.command("qemu", case, "Image")
            self.assertEqual(cmd[cmd.index("-nic") + 1], "none")
            self.assertTrue({"-drive", "-blockdev", "-usb", "-virtfs", "-netdev"}.isdisjoint(cmd))
            self.assertEqual("-bios" in cmd, case.endswith("-efi"))
            lines = "".join("YRAM " + s + "\r\n" for s in stock.expected(case))
            if case.endswith("-efi"):
                lines = "efi: EFI v2.7 by EDK II\n" + lines
            output = lines + "reboot: Power down\n"
            self.assertTrue(stock.parse(case, output)["guest_shutdown"])
            for bad in (
                lines,
                output + "Kernel panic\n",
                output.replace("switched tmpfs", "same root"),
                output.replace("driver virtio_blk", "driver missing"),
                output.replace("YRAM config", "YRAM bad"),
            ):
                with self.subTest(case=case), self.assertRaises(Problem):
                    stock.parse(case, bad)

    def test_evidence_separates_kernel_from_retail_device(self):
        data = read_json(stock.SAVED)
        stock.verify(data)
        for key in ("tablet", "vendor_modules_loaded", "xiaomi_bootloader", "full_ota_checked"):
            with self.subTest(key=key), self.assertRaises(Problem):
                stock.verify({**data, key: True})
        data["runs"]["stock-direct"] = data["runs"]["control-direct"]
        with self.assertRaises(Problem):
            stock.verify(data)
