"""Offline regressions for S12 frame numbering, timing windows and partial dark bands."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from continuity.timing import __main__ as app
from continuity.timing import model
from deploy.common import Problem, read_json


class TimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = read_json(app.SAVED)

    def test_saved_scope_and_integrity(self):
        with (
            patch("subprocess.run", side_effect=AssertionError),
            patch("socket.socket", side_effect=AssertionError),
        ):
            app.verify(self.saved)
        for field in ("hardware_tablet", "android_service", "device_traces"):
            with self.subTest(field=field), self.assertRaises(Problem):
                app.verify(dict(self.saved, **{field: True}))
        for field in ("files", "sources", "windows_ns", "streams", "black_rows", "assertions"):
            data = deepcopy(self.saved)
            data[field].pop(next(iter(data[field])))
            with self.subTest(field=field), self.assertRaises(Problem):
                app.verify(data)
        with self.assertRaises(Problem):
            app.verify(dict(self.saved, schema=True))

    def test_wrong_sources_never_executed(self):
        with tempfile.TemporaryDirectory() as directory, patch("subprocess.run", side_effect=AssertionError):
            root = Path(directory)
            fake = root / "tests/host/framehinttest.cpp"
            fake.parent.mkdir(parents=True)
            fake.write_text("not a test")
            with self.assertRaisesRegex(Problem, "Unexpected S12 input"):
                app.replay(root, {})

    def test_cursor_consumes_guest_ids_not_host_tickets(self):
        self.assertEqual(model.guest_ids("DCCCDCDCCCCDD"), [1, 5, 7, 12, 13])
        self.assertEqual(self.saved["streams"]["cursor"]["guest_plus_one_model"], [1, 0])
        for name in ("cursor", "consecutive"):
            self.assertEqual(self.saved["streams"][name]["host_ticket"], [4, 3])
        self.assertEqual(model.swap_counts("CD")["host_ticket"], [0, 0])
        for invalid in ("", "CC", "DXD"):
            with self.assertRaises(Problem):
                model.guest_ids(invalid)

    def test_mask_and_synchronization_controls(self):
        controls = self.saved["swap_end_controls"]
        self.assertEqual(controls["CC"], [])
        for key in ("CWD", "CSD", "CMD", "CTD", "CPD"):
            self.assertEqual(controls[key], [2, 3])
        with self.assertRaises(Problem):
            app.verify(dict(self.saved, swap_end_controls=dict(controls, CWD=[])))

    def test_unsigned_guest_order_does_not_hide_host_loss(self):
        rows = self.saved["windows_ns"]
        for key in ("ordinary", "wrap_forward", "last_forward_delta", "cursor_skip"):
            self.assertEqual(rows[key], [14_000_000, 14_000_000, 18_000_000])
        for key in ("ambiguous_half_range", "zero", "duplicate", "reverse", "missed_ticket", "mode_change"):
            self.assertEqual(rows[key], [0, 0, 4_000_000])
        damaged = deepcopy(self.saved)
        damaged["windows_ns"]["missed_ticket"] = rows["cursor_skip"]
        with self.assertRaises(Problem):
            app.verify(damaged)

    def test_eligible_time_is_not_a_report_or_a_frame_rate(self):
        rows = self.saved["windows_ns"]
        self.assertEqual(len(rows), 24)
        for key in (
            "mixed_queues",
            "sequence_gap",
            "overlap",
            "carry_only",
            "parts_33",
            "below_quarter",
            "gap_over_limit",
        ):
            self.assertEqual(rows[key], [0, 0, 4_000_000])
        self.assertEqual(rows["crossing_excluded"], [12_000_000, 12_000_000, 16_000_000])
        self.assertEqual(rows["first_pressure"], [14_000_000, 0, 4_000_000])
        self.assertEqual(rows["quarter"], [8_000_000, 0, 4_000_000])
        self.assertEqual(rows["at_budget"], [8_499_999, 0, 4_000_000])
        self.assertEqual(rows["above_budget"], [8_500_000, 8_500_000, 12_500_000])
        self.assertEqual(rows["gap_limit"][1], 25_000_000)
        self.assertEqual(rows["parts_32"][1], 15_500_000)

    def test_black_runs_count_once_and_include_no_edge(self):
        frames = model.pages()
        self.assertEqual(len(frames), 17)
        self.assertEqual(
            list(model.first_edges(frames)),
            [
                [2, [[272, 15]]],
                [5, [[304, 13]]],
                [7, [[128, 16]]],
                [9, [[128, 17]]],
                [11, []],
                [14, []],
            ],
        )
        self.assertEqual(list(model.first_edges([frames[0], frames[1], frames[16]])), [])
        with self.assertRaises(Problem):
            list(model.first_edges([frames[2][:-1]]))

    def test_alignment_cannot_identify_a_unique_pitch(self):
        hits = self.saved["black_rows"]["pitch_page_hits"]
        self.assertEqual(
            hits,
            [
                [2048, 4096, 0],
                [2112, 4096, 2],
                [6208, 4096, 2],
                [2048, 16384, 0],
                [2112, 16384, 1],
                [6208, 16384, 1],
            ],
        )
        damaged = deepcopy(self.saved)
        damaged["black_rows"]["pitch_page_hits"][2][-1] = 0
        with self.assertRaises(Problem):
            app.verify(damaged)
