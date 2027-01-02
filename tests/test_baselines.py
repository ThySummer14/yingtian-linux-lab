"""The aggregate offline check must bind the screen, pen and original protocol experiments."""

import unittest
from unittest.mock import patch

from continuity import baselines
from deploy.common import Problem, read_json


class DisplayBaselineTests(unittest.TestCase):
    def test_aggregate_reads_the_actual_display_record(self):
        screen = baselines.HERE / "portal_display/evidence.json"
        original = read_json(screen)
        heaps = read_json(baselines.HERE / "heap/evidence.json")
        baselines.check(heaps)

        def read(path):
            return {**original, "physical_gpu": True} if path == screen else read_json(path)

        with patch.object(baselines, "read_json", read), self.assertRaises(Problem):
            baselines.check(heaps)

    def test_window_and_allocation_use_same_release_and_sizes(self):
        def data():
            return [
                read_json(module.SAVED)
                for module in (baselines.window, baselines.panel_size, baselines.transient)
            ]

        for version in ("v0.15.2", "pr6441"):
            frames, panel, memory = data()
            memory[version]["panel"][-1][0] += 1
            with self.assertRaises(Problem):
                baselines.check_display_inputs(frames, panel, memory)
        frames, panel, memory = data()
        panel["archives"]["v0.15.2"]["commit"] = "different"
        with self.assertRaises(Problem):
            baselines.check_display_inputs(frames, panel, memory)

    def test_mismatched_inputs_and_incomplete_trace(self):
        names = ("milin_wire", "milin_graphics", "portal", "portal_input", "portal_display")
        for path, replacement in (
            (("portal_receivers", 0), "other"),
            (("size_control_revision",), "other"),
            (("android_fences",), True),
            (("installable",), True),
            (("milin_sha256", "sdk"), "other"),
            (("portal_sha256", "old/" + baselines.receivers.CPP), "other"),
            (("entry_bytes", "milin"), 28),
            (("layouts", 2, -1), 20480),
            (("per_revision", "frames_read_back"), 65),
            (("per_revision", "fd_sets", "different"), 1),
            (("per_revision", "rejected_completions", 5), "accepted_skip"),
            (("per_revision", "direct_no_fd_status_and_milin_result", 1, 1), 0),
        ):
            with self.subTest(path=path):
                records = [read_json(baselines.HERE / name / "evidence.json") for name in names]
                target = records[-1]
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = replacement
                with self.assertRaises((Problem, ValueError)):
                    baselines.check_bridges(*records)
