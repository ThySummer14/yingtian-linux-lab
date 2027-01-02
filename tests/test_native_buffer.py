"""Offline controls for the Android EGL comparison. Never touch ADB in unit tests."""

import unittest
from contextlib import nullcontext
from copy import deepcopy
from unittest.mock import Mock, patch

from continuity.native_buffer import __main__ as audit
from continuity.native_buffer import live
from deploy.common import Problem, read_json


class NativeBufferTests(unittest.TestCase):
    def setUp(self):
        self.record = read_json(audit.SAVED)

    def test_record_requires_two_targets_on_all_renderers(self):
        with patch("subprocess.run", side_effect=AssertionError):
            audit.verify(self.record)
            self.assertEqual(sum(len(run["rows"]) for run in self.record["runs"]), 168)
            self.assertFalse(self.record["comparison"]["ran_kwin"])
            self.record["runs"] = self.record["runs"][:3]
            audit.verify(self.record, (4096,))
            with self.assertRaises(Problem):
                audit.verify(self.record)

    def test_wrong_target_cannot_pass_and_negative_pixels_must_be_detected(self):
        for index, column, value in [
            (0, 4, 1),
            (0, 5, 0x3000),
            (0, 6, 0),
            (0, 7, 0x300C),  # wrong image or EGL status
            (3, 14, 1),
            (4, 11, 0),
            (5, 15, 0),
            (6, 11, 220),  # guard, red, blend, stale rectangle
            (21, 8, 0),
            (21, 9, 1),
            (21, 10, 0),  # missing image, sender or socket cleanup
        ]:
            changed = deepcopy(self.record)
            rows = changed["runs"][-1]["rows"]
            fields = rows[index].split()
            fields[column] = str(value)
            rows[index] = " ".join(fields)
            with self.subTest(index=index, column=column), self.assertRaises(Problem):
                audit.verify(changed)

    def test_unexpected_output_or_missing_shutdown_rejected(self):
        row = self.record["runs"][0]
        text = "\n".join(["native-buffer 4096 1 12608 1 1 1 1", *row["rows"], "released"])
        self.assertEqual(live.parse("host", 4096, 0, text), row)
        for status, raw in [
            (3, text),
            (0, text.replace("released", "")),
            (0, text.replace("4096", "16384")),
            (0, text.replace("1 12608", "1 1")),
            (0, text + "\nother"),
            (0, text.replace("129", "label")),
        ]:
            with self.assertRaises(Problem):
                live.parse("host", 4096, status, raw)

    def test_guard_failure_prevents_transfer(self):
        vm, call = Mock(), Mock()
        vm.session.return_value = nullcontext((call, {}))
        reject = patch.object(live, "ephemeral_target", side_effect=Problem("wrong target"))
        with reject, self.assertRaises(Problem):
            live.exercise(vm, "native-buffer", "host", None)
        call.assert_not_called()

    def test_wrong_vulkan_configuration_prevents_transfer(self):
        vm, call, target, guard = Mock(), Mock(), Mock(), Mock()
        vm.session.return_value = nullcontext((call, {"api": "37.2", "abi": "arm64-v8a", "page_bytes": 4096}))
        vm.backend_matches.return_value = False
        target.query.return_value = '{"devices":[{"properties":{"deviceName":"unconfirmed"}}]}'
        synthetic = patch.object(live, "ephemeral_target", return_value=(target, guard, 7777))
        with synthetic, self.assertRaises(Problem):
            live.exercise(vm, "native-buffer", "host", None)
        guard.assert_called_once()
        call.assert_not_called()
