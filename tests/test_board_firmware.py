"""Synthetic directory and binding tests. No Xiaomi code, firmware or network access."""

import struct
import unittest
from unittest.mock import patch

from continuity.board import firmware as fw
from deploy.common import Problem, read_json


def header():
    return struct.pack(">10I", fw.FDT, 40, 0, 0, 0, 17, 16, 0, 0, 0)


class FirmwareTests(unittest.TestCase):
    def test_base_is_selected_by_bounds_and_matched_against_an_independent_digest(self):
        blob = header()
        expected = {"dtb_offset": 32 * fw.SIZE + 5, "dtb_bytes": 40, "dtb_sha256": fw.ota.digest(blob)}
        data = b"start" + blob
        self.assertEqual(fw.base_slice(data, expected), blob)
        for wrong in (data[:-1], blob, data + blob, data[:-1] + b"x"):
            with self.subTest(length=len(wrong)), self.assertRaises(Problem):
                fw.base_slice(wrong, expected)

    def test_only_the_identified_overlay_needs_to_be_entirely_within_the_two_operations(self):
        blob = header()
        control = bytearray(384 + 11 * 40)
        struct.pack_into(">8I", control, 0, 0xD7B7AB1E, len(control), 32, 32, 11, 32, 2048, 0)
        entries = []
        for i in range(11):
            uid = fw.Q81A if i == 8 else i
            start = 384 + i * 40
            struct.pack_into(">4I", control, 32 + 32 * i, 40, start, uid, 0)
            control[start : start + 40] = blob
            entries.append(
                {"size": 40, "offset": start, "rev": 0, "id": hex(uid), "sha256": fw.ota.digest(blob)}
            )
        expected = {"selected": 8, "entries": entries}
        data = control[: 384 + 9 * 40]
        self.assertEqual(fw.overlay_slice(data, expected), blob)
        with self.assertRaises(Problem):
            fw.overlay_slice(data[:-1], expected)
        for index, value in ((8, 0), (9, fw.Q81A)):
            bad = data.copy()
            struct.pack_into(">I", bad, 32 + 32 * index + 8, value)
            with self.subTest(index=index), self.assertRaises(Problem):
                fw.overlay_slice(bad, expected)

    def test_only_reference_cells_can_be_renumbered(self):
        def normalized(handle, stream, provider="/smmu"):
            props = {"iommus": struct.pack(">4I", handle, stream, 2, 3)}
            nodes = {provider: {"#iommu-cells": struct.pack(">I", 3)}}
            return fw.normalize(nodes, {handle: provider}, props, "iommus")

        self.assertEqual(normalized(5, 5), normalized(8, 5))
        self.assertNotEqual(normalized(5, 5), normalized(8, 8))
        self.assertNotEqual(normalized(5, 5), normalized(5, 5, "/other"))
        with self.assertRaises(Problem):
            fw.normalize({}, {}, {"gpu-supply": struct.pack(">I", 5)}, "gpu-supply")

    @patch("continuity.stock.ota.get_range", side_effect=AssertionError("unexpected network request"))
    def test_no_network_fallback_and_no_full_firmware_claims(self, _):
        with self.assertRaises(Problem):
            fw.read_operations()
        data = read_json(fw.SAVED)
        fw.verify(data)
        self.assertEqual(data["operation_bytes"], 741504)
        for flag in (
            "hardware_tested",
            "complete_partitions_read",
            "ota_signature_checked",
            "vendor_boot_header_read",
            "blob_outputs",
        ):
            with self.subTest(flag=flag), self.assertRaises(Problem):
                fw.verify({**data, flag: True})
        self.assertEqual(data["observations"]["boards"]["micode"]["fixed"], 30)
        data["observations"]["boards"]["ota"]["fixed"] = 30
        with self.assertRaises(Problem):
            fw.verify(data)
