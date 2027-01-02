"""Reject skipped Vulkan tests, changed controls and unsupported hardware claims."""

import struct
import unittest
from unittest.mock import patch

from continuity.transient import __main__ as transient
from continuity.transient.replay import parse, readbacks
from deploy.common import Problem, read_json


class TransientTests(unittest.TestCase):
    def test_default_reads_saved_data_only(self):
        with patch.object(transient, "run", side_effect=AssertionError), patch("builtins.print") as report:
            transient.main([])
        self.assertIn("回读前失败", str(report.call_args_list))

    def test_refuse_overclaims_and_incomplete_controls(self):
        for path, value in (
            (("physical_gpu",), True),
            (("frame_rate_measured",), True),
            (("source", "pr6441"), "0" * 40),
            (("pr6441", "panel", 0, 4), 1),
            (("v0.15.2", "panel", 1, 4), 1),
            (("pr6441", "panel", 3, 4), 30),
            (("pr6441", "lifetime", 3), 32),
            (("pr6441", "upstream_1170x2532"), [1, 1]),
            (("v0.15.2", "fetch"), "passed"),
            (("pr6441", "route", 3), 0),
            (("pr6441", "pixel_control", "groups", 2, 4), 0),
            (("v0.15.2", "pixel_control", "rgba32uint_sha256"), "0" * 64),
        ):
            with self.subTest(path=path):
                data = read_json(transient.SAVED)
                part = data
                for key in path[:-1]:
                    part = part[key]
                part[path[-1]] = value
                with self.assertRaises(Problem):
                    transient.verify(data)

    def test_check_raw_pixels_and_fallbacks_independently(self):
        records = []
        for sim, cap in ((0, 0), (1, 0), (1, 1)):
            for slot in (1, 4):
                for shader in (0, 1):
                    for n in (1, 3, 2):
                        raw = struct.pack("<IIII", n, n * 2, n * 3, n * 4).hex() * 64
                        fallback = cap if slot == 4 else 0
                        records.append(f"LAB pixels {sim} {cap} {slot} {shader} {n} {sim} {fallback} {raw}")
        output = "\n".join(records)
        self.assertEqual(readbacks(output), read_json(transient.SAVED)["pr6441"]["pixel_control"])
        for bad in (
            output[:-2] + "01",
            output.replace("1 1 4 1 2 1 1 ", "1 1 4 1 2 1 0 "),
            "\n".join(records[1:]),
            output + "\n" + records[-1],
        ):
            with self.assertRaises(Problem):
                readbacks(bad)

    def test_a_passing_test_with_an_early_return_is_not_a_measurement(self):
        text = (
            "LAB route 1 0 1 1 0 1\nLAB lifetime 33 32 32 0\n"
            "transient memory: llvmpipe (CPU): kept true: 1 allocations\n"
            "transient memory: llvmpipe (CPU): kept false: 30 allocations\n"
        )
        self.assertEqual(parse(text, True)["upstream_1170x2532"], [1, 30])
        with self.assertRaises(Problem):
            parse(text + "transient memory: llvmpipe (CPU): each image needs its own\n", True)
        with self.assertRaises(Problem):
            parse(text.replace("kept false", "kept true"), True)
