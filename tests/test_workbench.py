"""Reject plausible but incomplete continuity claims from the CPU-only guest."""

import unittest

from continuity import desktop, desktop_recovery
from deploy.common import read_json


def saved(track="stable"):
    return read_json(desktop.HERE / "evidence" / f"desktop-{track}.json")


class Recovery(unittest.TestCase):
    def test_disconnected_terminals(self):
        for track in desktop.TRACKS:
            data = read_json(desktop.HERE / "evidence" / f"desktop-recovery-{track}.json")
            desktop_recovery.verify(data, track)

    def test_only_prior_and_recovered_files_count(self):
        for case, key, invalid in (
            ("volatile", "disk_after", "print(6*7)"),
            ("saved", "disk_before", "print(6*0)"),
            ("ordinary", "prior_snapshot", {"exit": 0, "code": "print(6*7)"}),
            ("preserve", "original_unchanged", False),
            ("swap", "recovery", {"exit": 1, "code": "print(6*7)"}),
            ("tmux", "closed_by_lab", True),
            ("tmux", "same_editor", False),
        ):
            with self.subTest(case=case, key=key):
                report = read_json(desktop.HERE / "evidence/desktop-recovery-edge.json")
                report["session"]["cases"][case][key] = invalid
                with self.assertRaisesRegex(AssertionError, key):
                    desktop_recovery.verify(report, "edge")


class Workbench(unittest.TestCase):
    def test_both_tracks(self):
        for track in desktop.TRACKS:
            desktop.verify(saved(track), track)

    def test_track_is_bound_to_actual_packages(self):
        report = saved()
        report["track"] = "edge"
        with self.assertRaisesRegex(AssertionError, "inputs"):
            desktop.verify(report, "edge")

    def test_reject_incomplete_workflows(self):
        changes = (
            ("cycles.venus-low.heartbeat_paused", False),
            ("cycles.foot-mid.rtc_woke_guest", False),
            ("counter_delta.success", 5),
            ("no_server_after_save", False),
            ("terminals.venus.wake_redraws", 2),
            ("terminals.venus.edits", [0, 1, 3, 5, 7]),
            ("terminals.venus.locked_edits_rejected", 5),
            ("terminals.venus.same_editor", False),
            ("terminals.foot.same_window", False),
            ("terminals.foot.unsaved_until_exit", False),
            ("terminals.foot.staged", "print(6*7)\n"),
            ("terminals.reopen.output", "42"),
            ("terminals.default.attach_error", False),
            ("terminals.default.exit", True),
            ("vulkan.deviceType", "PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU"),
        )
        for path, invalid in changes:
            with self.subTest(path=path):
                report = saved()
                node = report["session"]
                *fields, field = path.split(".")
                for key in fields:
                    node = node[key]
                node[field] = invalid
                with self.assertRaisesRegex(AssertionError, field):
                    desktop.verify(report, "stable")
