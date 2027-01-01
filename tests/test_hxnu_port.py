"""Offline controls for the HackiOS tablet fixtures."""

import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from continuity.port import alignment, run, sources

PANEL = ((2271, 0), (2271, 3407), (0, 3407), (0, 0), (1135, 1703))


class TouchAlignment(unittest.TestCase):
    def test_inverted_axes_and_unequal_nonzero_sensor_ranges(self):
        self.assertEqual(alignment.fit(PANEL, (0, 2271), (0, 3407)), 3)
        shifted = [(x + 50, y - 100) for x, y in PANEL]
        self.assertEqual(alignment.fit(shifted, (50, 2321), (-100, 3307)), 3)

    def test_incomplete_mirrored_and_noisy_centre_rejected(self):
        for points in (
            PANEL[:-1],
            (*PANEL[:1], *reversed(PANEL[1:4]), PANEL[4]),
            (*PANEL[:4], (1135, 500)),
            (*PANEL[:4], (2272, 100)),
        ):
            with self.assertRaises(ValueError):
                alignment.fit(points, (0, 2271), (0, 3407))

    def test_replay_uses_all_five_measured_taps(self):
        trace = "tap 0 0\ntap 65535 0\ntap 0 65535\ntap 65535 65535\ntap 32753 32757\n"
        self.assertEqual(run.rotations(trace), [3, 0, 1, 2])
        with self.assertRaises(ValueError):
            run.rotations(trace + "tap 0 0\n")
        with self.assertRaises(ValueError):
            run.rotations(trace.replace("tap 65535 0", "tap 0 0"))

    def test_letterbox_margins_are_not_edge_taps(self):
        area = alignment.viewport((2436, 1125), (3408, 2272))
        self.assertEqual(area, (0, 349, 3408, 1574))
        self.assertIsNone(alignment.screen_point((1704, 348), area))
        self.assertIsNone(alignment.screen_point((1704, 1923), area))
        self.assertEqual(alignment.screen_point((0, 349), area), (0, 0))
        self.assertEqual(alignment.screen_point((3407, 1922), area), (65535, 65535))

    def test_portrait_and_native_canvas(self):
        area = alignment.viewport((1125, 2436), (3408, 2272))
        self.assertEqual(area, (1179, 0, 1050, 2272))
        self.assertIsNone(alignment.screen_point((1178, 600), area))
        self.assertIsNone(alignment.screen_point((2229, 600), area))
        self.assertEqual(alignment.viewport((1704, 1136), (3408, 2272)), (0, 0, 3408, 2272))
        with self.assertRaises(ValueError):
            alignment.viewport((1, 0), (3408, 2272))


class PortEvidence(unittest.TestCase):
    def test_modified_source_rejected_before_compilation(self):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:gz") as archive:
            archive.addfile(tarfile.TarInfo("archive/tests/changed.c"))
        with tempfile.TemporaryDirectory() as tmp, patch.object(sources, "load", return_value=data.getvalue()):
            with self.assertRaisesRegex(ValueError, "unexpected common"):
                sources.stage(Path(tmp), None)
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_marker_required_even_if_a_scenario_exits_zero(self):
        with patch.object(run, "invoke") as command:
            command.return_value.stdout = "buffers"
            command.return_value.stderr = ""
            with self.assertRaises(ValueError):
                run.scenarios(None, "./gpu")

    def test_saved_host_scope_and_controls(self):
        report = json.loads(run.SAVED.read_text())
        self.assertEqual(report["environment"], "synthetic-host-only")
        self.assertEqual(report["commits"], [sources.COMMON, sources.GSI, sources.MODEM, sources.MICODE])
        self.assertIs(report["corrupt_scan_rejected"], True)
        self.assertEqual(report["input_transform_by_display_transform"], [3, 0, 1, 2])
        self.assertEqual(report["tablet"]["events_checked"], 13)
        self.assertEqual(report["interfaces"]["host_page_bytes_from_source"], 4096)
        self.assertEqual(report["interfaces"]["jm"], {"major": 11, "minor": 35, "version_check_nr": 0})
        self.assertEqual(report["interfaces"]["csf"], {"major": 1, "minor": 39, "version_check_nr": 52})
        self.assertEqual(
            {k: len(set(v)) for k, v in report["cases"].items()}, {"gpu": 11, "pace": 9, "drivers": 19}
        )
        self.assertEqual(set(report["panels"]), {"3408x2272", "2272x3408"})
        for row in report["panels"].values():
            self.assertEqual((row["drm_checks"], row["software_scaled"], row["sf_acknowledged"]), (24, 1, 9))
        shapes = report["centered_square_100px_on_landscape_panel"]
        self.assertEqual(shapes["1125x2436"]["full_panel"], [302, 93])
        self.assertEqual(shapes["2436x1125"]["full_panel"], [139, 201])
        self.assertEqual(shapes["1704x1136"]["full_panel"], [200, 200])
        for row in shapes.values():
            x, y = row["inside_viewport"]
            self.assertLessEqual(abs(x - y), 1)
        delays = report["first_refresh_us_after_simulated_gap"]
        self.assertEqual(set(delays), {"60", "90", "120", "144"})
        for rate, usec in delays.items():
            self.assertGreaterEqual(usec, 2800)
            self.assertLess(usec, 2_000_000 / int(rate))
