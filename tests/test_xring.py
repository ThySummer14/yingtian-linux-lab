"""A guest seeing a test DTB is not a tablet boot."""

import struct
import tempfile
import unittest
from pathlib import Path

from continuity.xring import __main__ as xr, firmware, interfaces
from deploy.common import Problem, read_json


def console():
    lines = []
    for visit in firmware.VISITS:
        embedded = visit.startswith("embedded-")
        lines += [
            "LAB " + visit,
            "YT2 entry=aarch64 EL=1 timer_hz=62500000",
            "YT2 filesystem=true block_io=true",
            "YT2 gop=absent",
            "YT2 source=" + ("embedded-test-only" if embedded else "firmware-table"),
        ]
        if visit.endswith("-pad"):
            lines += [
                "YT2 board=Q81A banks=3 fixed=30 gic=match",
                "YT2 o1_entry=reserved mailbox=outside initrd=missing",
            ]
            if not embedded:
                lines.append("YT2 loaded_image_in_dt=ram")
        else:
            reason = "NoTable" if visit in ("before", "after") else "OtherBoard"
            lines.append("YT2 board=unconfirmed reason=" + reason)
        lines += ["YT2 map_count=66 stride=48", "YT2 handoff=disabled exit=return"]
        if visit.startswith("sample-"):
            lines.append("LAB restored")
    lines += ["LAB done", 'BdsDxe: starting Boot0000 "BootManagerMenuApp"']
    return "\r\n".join(lines).encode()


class XringTests(unittest.TestCase):
    def test_source_ota_and_host_observations_stay_distinct(self):
        data = read_json(xr.SAVED)
        xr.verify(data)
        for key, field, value in [
            ("firmware", "hardware", True),
            ("firmware", "xnu", True),
            ("catalog", "2A_embedded_ota_fixed_ranges", 30),
            ("catalog", "unlisted_and_used_by", {}),
            ("interfaces", "sdks", {}),
            ("sources_sha256", "suite.zig", "changed"),
        ]:
            with self.subTest(field=field), self.assertRaises(Problem):
                xr.verify({**data, key: {**data[key], field: value}})

    def test_sequence_checks_table_origin_and_restoration(self):
        trace = console()
        result = firmware.parse(trace, "acpi")
        self.assertEqual(result["observations"].count("Q81A"), 2)
        self.assertEqual(result["table_restorations"], 3)
        for old, new in [
            (b"LAB restored", b""),
            (b"LAB after", b"LAB before"),
            (b"embedded-test-only", b"firmware-table"),
            (b"loaded_image_in_dt=ram", b""),
            (b"map_count=66", b"map_count=67"),
            (b"fixed=30", b"fixed=31"),
            (b"OtherBoard", b"NoTable"),
            (b"LAB done", b"LAB done\r\nLAB done"),
            (b"BootManagerMenuApp", b"menu"),
        ]:
            with self.subTest(old=old), self.assertRaises(Problem):
                firmware.parse(trace.replace(old, new, 1), "acpi")
        for other in ("acpi-video", "dt", "dt-video"):
            with self.subTest(other=other), self.assertRaises(Problem):
                firmware.parse(trace, other)

    def test_qemu_has_one_read_only_fat_source_and_no_host_devices(self):
        for case in firmware.CASES:
            default = firmware.command("qemu", case, reference=True)
            automatic = firmware.command("qemu", case)
            self.assertEqual(default.count("-drive"), 1)
            self.assertEqual(
                default[default.index("-drive") + 1], "if=none,id=esp,format=raw,readonly=on,file=fat:esp"
            )
            self.assertEqual(default[default.index("-nic") + 1], "none")
            self.assertTrue(
                set(default).isdisjoint({"-usb", "-netdev", "-virtfs", "-kernel", "-dtb", "-hda"})
            )
            offset = automatic.index("-boot")
            self.assertEqual(automatic[offset + 1], "menu=on,splash-time=0")
            self.assertEqual(automatic[:offset] + automatic[offset + 2 :], default)

    def test_an_interface_constant_is_never_imported_or_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "probe.py"
            path.write_text('raise ValueError("must not run")\nspec = "class Test {}"\n')
            self.assertEqual(interfaces.sample(path, "class Test"), "class Test {}")
            path.write_text(path.read_text() + 'other = "class Test {}"\n')
            with self.assertRaises(Problem):
                interfaces.sample(path, "class Test")

    def test_macho_checks_both_target_and_product_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "example"
            header = struct.pack("<4I", 0xFEEDFACF, 0x0100000C, 0, 6)
            path.write_bytes(header)
            interfaces.check_arm64(path, 6)
            for data in (header[:8], header[:4] + b"\x07" + header[5:], header[:12] + b"\x01\0\0\0"):
                path.write_bytes(data)
                with self.assertRaises(Problem):
                    interfaces.check_arm64(path, 6)
