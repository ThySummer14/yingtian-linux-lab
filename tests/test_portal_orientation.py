"""Offline checks for Portal's GNOME resize and virtual tablet evidence."""
import copy
import unittest

from continuity.portal_orientation.__main__ import SAVED, observe, verify
from continuity.portal_orientation.replay import stroke
from deploy.common import Problem, read_json


class PortalOrientationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = read_json(SAVED)

    def test_cold_start_is_not_a_rotating_window(self):
        verify(self.report)
        old = self.report["results"]["parent"]
        new = self.report["results"]["gnome"]
        self.assertEqual(old["cold_90"][2:6], [7, 3408, 2272, 3])
        self.assertEqual(new["cold_90"][2:6], [0, 2272, 3408, 0])
        self.assertEqual(new["swap_90"], [0, 4, 4, 3408, 2272, 1, 1, 0, 0, 4, 1, 7, 1])
        self.assertEqual(new["swap_off"], new["cold_90"])
        self.assertEqual(new["resize"][2:6], [0, 2272, 3392, 0])
        self.assertEqual(new["missing_shell"], old["cold_90"])

    def test_wrong_direction_missing_warning_or_invented_recovery(self):
        for i, value in ((2, 0), (3, 2272), (5, 3), (6, 0), (8, 1), (10, 0), (11, 6), (12, 0)):
            trial = copy.deepcopy(self.report)
            trial["results"]["gnome"]["swap_90"][i] = value
            with self.subTest(column=i), self.assertRaises(Problem):
                verify(trial)
        trial = copy.deepcopy(self.report)
        trial["hardware"] = True
        with self.assertRaises(Problem):
            verify(trial)

    def test_shifted_stylus_missed_button_and_truncation(self):
        row = self.report["results"]["gnome"]["swap_90"]
        points = stroke(2272, 3408)
        trace = b"1 1\n" + b"".join(
            f"{x + 26} {y + 58} {btn}\n".encode() for x, y, btn in points
        )
        self.assertEqual(observe(row[:10], trace, points), row)
        for bad in (
            trace.replace(b"452 2827", b"453 2827"), trace.replace(b" 24\n", b" 8\n"),
            trace.replace(b"1 1\n", b"3 1\n"), trace.rsplit(b"\n", 2)[0],
        ):
            with self.assertRaises(Problem):
                observe(row[:10], bad, points)
