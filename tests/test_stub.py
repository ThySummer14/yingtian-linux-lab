"""An ARM64 Linux Image is not necessarily a usable EFI application."""

import gzip
import hashlib
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from continuity.stub import __main__ as stub
from deploy.common import Problem, read_json


def fixture():
    data = bytearray(1024)
    data[:2] = b"MZ"
    struct.pack_into("<QQ", data, 16, 8192, 10)
    struct.pack_into("<4sI", data, 56, b"ARM\x64", 64)
    struct.pack_into("<4sHH12xH", data, 64, b"PE\0\0", 0xAA64, 1, 160)
    struct.pack_into("<H14xI36xI8xH", data, 88, 0x20B, 4096, 8192, 10)
    struct.pack_into("<8sIIII12xI", data, 248, b".text", 512, 4096, 512, 512, 0x60000020)
    return data


class StubTests(unittest.TestCase):
    def test_record_does_not_claim_a_boot_or_tablet(self):
        data = read_json(stub.SAVED)
        stub.verify(data)
        for name in ("tablet", "boot_tested_by_builder"):
            with self.subTest(name=name), self.assertRaises(Problem):
                stub.verify({**data, name: True})
        data["images_by_page_bytes"]["4096"] = data["images_by_page_bytes"]["16384"]
        with self.assertRaises(Problem):
            stub.verify(data)

    def test_config_selects_one_granule_and_external_inputs(self):
        for n, other in ((4096, 16384), (16384, 4096)):
            fragment = stub.fragment(n)
            self.assertIn(f"CONFIG_ARM64_{n // 1024}K_PAGES=y", fragment)
            self.assertNotIn(f"CONFIG_ARM64_{other // 1024}K_PAGES=y", fragment)
            self.assertIn("CONFIG_EFI=y", fragment)
            self.assertIn("CONFIG_RANDOMIZE_BASE=y", fragment)
        with self.assertRaises(Problem):
            stub.fragment(8192)
        with self.assertRaises(Problem):
            stub.check_config(stub.fragment(4096).encode(), 4096)

    def test_linux_flags_and_executable_efi_entry_must_agree(self):
        self.assertEqual(stub.headers(fixture(), 4096)["entry_rva"], 4096)
        with self.assertRaises(Problem):
            stub.headers(fixture(), 16384)
        for offset, fmt, value in (
            (0, "H", 0),
            (16, "Q", 4096),
            (24, "Q", 11),
            (56, "I", 0),
            (60, "I", 1000),
            (64, "I", 0),
            (68, "H", 0x8664),
            (70, "H", 23),
            (84, "H", 71),
            (88, "H", 0x10B),
            (104, "I", 4608),
            (156, "H", 3),
            (268, "I", 0),
            (268, "I", 513),
            (284, "I", 0x40000020),
        ):
            data = fixture()
            struct.pack_into("<" + fmt, data, offset, value)
            with self.subTest(offset=offset), self.assertRaises(Problem):
                stub.headers(data, 4096)

    def test_generated_config_must_match_embedded_bytes_even_when_pinned(self):
        lines = ["CONFIG_" + name + "=y" for name in stub.REQUIRED] + [
            "CONFIG_ARM64_4K_PAGES=y",
            "CONFIG_PAGE_SHIFT=12",
            'CONFIG_LOCALVERSION="-yingtian-lab-efi4k"',
            'CONFIG_CMDLINE=""',
            'CONFIG_INITRAMFS_SOURCE=""',
        ]
        cfg = "\n".join(lines).encode()
        for change in (b"CONFIG_EFI_STUB=y", b"CONFIG_UNMAP_KERNEL_AT_EL0=y", b'CONFIG_INITRAMFS_SOURCE=""'):
            with self.subTest(change=change), self.assertRaises(Problem):
                stub.check_config(cfg.replace(change, b""), 4096)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "virt.generated.config").write_bytes(cfg)
            for mismatch in (False, True):
                data = fixture()
                packed = (
                    b"IKCFG_ST" + gzip.compress(cfg + (b"\n" if mismatch else b""), mtime=0) + b"IKCFG_ED"
                )
                data[512 : 512 + len(packed)] = packed
                (folder / "Image").write_bytes(data)
                pin = {
                    **stub.headers(data, 4096),
                    "config_bytes": len(cfg),
                    "Image": hashlib.sha256(data).hexdigest(),
                    "virt.generated.config": hashlib.sha256(cfg).hexdigest(),
                }
                with patch.dict(stub.PINS, {4096: pin}):
                    if mismatch:
                        with self.assertRaises(Problem):
                            stub.kernel(folder, 4096)
                    else:
                        self.assertEqual(stub.kernel(folder, 4096), folder / "Image")
