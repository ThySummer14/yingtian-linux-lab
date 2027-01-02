"""Offline regressions for frame contents, hidden layers and released native handles."""

import unittest
from contextlib import nullcontext
from copy import deepcopy
from unittest.mock import Mock, patch

from continuity.present import __main__ as present
from continuity.present.checks import metal_result
from deploy.common import Problem, read_json


class PresentationTests(unittest.TestCase):
    def test_negative_controls_need_exact_pixels_and_exit_status(self):
        payload = "23 0 2 0 0 6 129 4 12 6 2 5"
        line = "present mixed alpha 4096 " + payload
        self.assertEqual(present.result("mixed", "alpha", 4096, 2, line), payload)
        for code, raw in [
            (0, line),
            (2, line + "\n" + line),
            (2, line.replace("23 0 2", "23 0 1")),  # missed the retained image
            (2, line.replace("0 0 6", "0 0 0")),  # alpha failed to affect the blended output
            (2, line.replace("129 4", "129 12")),  # no handle reuse
            (2, line.replace("6 2 5", "6 1 5")),  # only one image survived hiding
            (2, line.replace("12 6", "12 5")),  # missing direct callback
            (2, line.replace("4096", "16384")),
        ]:
            with self.subTest(raw=raw, code=code), self.assertRaises(Problem):
                present.result("mixed", "alpha", 4096, code, raw)

    def test_metal_bridge_is_separate_from_the_standard_fixture(self):
        normal = "present reader metal 16384 7 0 0 0 0 0 163 2 4 0 2 0"
        negative = "present mixed metal-red 4096 7 2 0 0 0 2 163 4 4 2 2 1"
        self.assertEqual(metal_result("reader", "metal", 16384, 0, normal)["releases"], 4)
        self.assertEqual(metal_result("mixed", "metal-red", 4096, 2, negative)["switches"], 1)
        for label, page, code, raw in [
            ("ahb", 16384, 0, normal),
            ("reader", 4096, 0, normal),
            ("reader", 16384, 0, normal.replace("163 2 4", "163 2 3")),
            ("reader", 16384, 0, normal.replace("0 0 163", "1 0 163")),
            ("reader", 16384, 0, normal + "\nextra"),
        ]:
            with self.subTest(raw=raw, route=label), self.assertRaises(Problem):
                metal_result(label, "metal", page, code, raw)
        with self.assertRaises(Problem):
            metal_result("mixed", "metal-red", 4096, 0, negative)

    def test_offline_report_distinguishes_missing_and_duplicate_runs(self):
        report = read_json(present.SAVED)
        present.verify(report)
        subset = dict(report, runs=report["runs"][:3])
        present.verify(subset, (4096,))
        with self.assertRaises(Problem):
            present.verify(subset)
        for field in ("profile", "source", "control"):
            bad = deepcopy(report)
            if field == "profile":
                bad["runs"][-1] = bad["runs"][0]
            elif field == "source":
                bad["source_sha256"]["probe.cpp"] = "0" * 64
            else:
                del bad["runs"][0]["cases"]["ahb/stale"]
            with self.subTest(field=field), self.assertRaises(Problem):
                present.verify(bad)

    def test_the_guard_runs_before_any_probe_transfer(self):
        vm, call = Mock(), Mock()
        vm.session.return_value = nullcontext((call, {}))
        with patch.object(present, "ephemeral_target", side_effect=Problem("not an isolated AVD")):
            with self.assertRaises(Problem):
                present.exercise(vm, "present", "host", None)
        call.assert_not_called()
