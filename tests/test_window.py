"""Recheck normalized app results, including the negative teardown control, without adb."""

import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

from continuity.window import __main__ as window
from continuity.window import live
from deploy.common import Problem, read_json


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.data = read_json(window.SAVED)
        self.key = "wide/ndk/reader/original"
        self.cases = self.data["runs"][0]["cases"]
        self.rows = self.cases[self.key]

    def test_offline_replay_and_exact_coverage(self):
        with patch("subprocess.run", side_effect=AssertionError):
            window.verify(self.data)
            self.assertEqual([len(r["cases"]) for r in self.data["runs"]], [40, 8, 40] * 2)
        self.data["runs"] = self.data["runs"][:3]
        window.verify(self.data, (4096,))
        with self.assertRaises(Problem):
            window.verify(self.data)

    def test_missing_case_or_mislabeled_environment(self):
        for field, value in (
            ("guest_booted", True),
            ("hardware_tested", True),
            ("border", 2),
            ("window_sources_sha256", {}),
            ("producer_detach", "commit"),
        ):
            with self.subTest(field=field), self.assertRaises(Problem):
                window.verify({**self.data, field: value})
        self.data["runs"][0]["renderer"] = "swiftshader"
        with self.assertRaises(Problem):
            window.verify(self.data)
        self.data["runs"][0]["renderer"] = "host"
        del self.cases["tall/java/ahb/copy"]
        with self.assertRaises(Problem):
            window.verify(self.data)

    def test_swiftshader_control_is_not_a_producer_pass(self):
        other = self.data["runs"][1]
        self.assertEqual(other["preflight"], "below-runtime-floor")
        self.assertTrue(all("/control/" in key for key in other["cases"]))
        other["cases"][self.key] = self.rows
        with self.assertRaises(Problem):
            window.verify(self.data)

    def test_failed_pixels_missing_release_and_noncanonical_numbers(self):
        for step, column, value in (
            (2, 0, 3),
            (1, 1, 1),
            (2, 2, 6632),
            (1, 3, 61440),
            (2, 4, 1),
            (3, 5, 1),
            (2, 6, 239),
            (4, 7, 500),
            (4, 8, 4),
            (5, 8, 3),
            (5, 9, 3),
            (0, 2, "00"),
        ):
            bad = list(self.rows)
            fields = bad[step].split(",")
            fields[column] = str(value)
            bad[step] = ",".join(fields)
            with self.subTest(step=step, column=column), self.assertRaises(Problem):
                window.validate_rows(bad, "wide", "reader", "original")
        for rows in (None, self.rows[1:], [True] * 6, self.rows + [self.rows[-1]]):
            with self.assertRaises(Problem):
                window.validate_rows(rows, "wide", "reader", "original")

    def test_rotation_cannot_release_or_change_the_current_frame(self):
        rows = self.cases["small/ndk/reader/turn"]
        large = self.cases["wide/java/ahb/turn"]
        for line in large[3:7]:
            self.assertEqual(line.split(",")[2:4], ["0", "7742976"])
        with self.assertRaises(Problem):
            window.validate_rows(large, "small", "ahb", "turn")
        self.assertEqual([int(line.split(",")[0]) for line in rows], [0, 1, 2, 6, 7, 8, 9, 3, 4, 5])
        for column, value in ((0, "8"), (2, "1"), (8, "2"), (9, "0")):
            changed = rows.copy()
            fields = changed[4].split(",")
            fields[column] = value
            changed[4] = ",".join(fields)
            with self.assertRaises(Problem):
                window.validate_rows(changed, "small", "reader", "turn")
        with self.assertRaises(Problem):
            window.validate_rows(rows, "tall", "reader", "turn")

    def test_pixel_clear_does_not_imply_callback(self):
        control = deepcopy(self.cases["small/ndk/control/commit"])
        self.assertEqual(control[-1].split(",")[-2:], ["0", "0"])
        for test in ("plain", "complete", "swap"):
            with self.assertRaises(Problem):
                window.validate_rows(control, "small", "control", test)
        self.cases["small/ndk/control/commit"] = self.cases["small/ndk/control/plain"]
        with self.assertRaises(Problem):
            window.verify(self.data)

    def test_replies_must_identify_the_exact_trial_and_no_more(self):
        line = "INSTRUMENTATION_RESULT: window=ok;wide;ndk;reader;original;0;" + ";".join(self.rows)
        raw = line + "\nINSTRUMENTATION_CODE: -1\n"
        args = ("ndk", "reader", "original", "wide")
        self.assertEqual(live.parse(0, raw, *args), self.rows)
        for bad in (
            raw + "other\n",
            raw.replace("wide", "tall"),
            raw.replace("reader", "ahb"),
            raw.replace("original;0", "original;1"),
            raw.replace("-1", "0"),
            raw.replace("ndk", "java"),
        ):
            with self.assertRaises(Problem):
                live.parse(0, bad, *args)
        with self.assertRaisesRegex(Problem, "5 / 7"):
            live.parse(0, "INSTRUMENTATION_RESULT: window=stop;5;7\nINSTRUMENTATION_CODE: 0", *args)

    def test_no_action_without_guard_and_no_arbitrary_screen_size(self):
        guard = Mock(side_effect=Problem("wrong target"))
        call = Mock()
        with self.assertRaises(Problem):
            live.screen(call, guard, "wide")
        with self.assertRaises(Problem):
            live.present(call, guard, "java", "reader", "original")
        for invalid in (
            ("java", "ahb", "cmd", "small"),
            ("ndk", "control", "plain", "wide"),
            ("ndk", "reader", "copy", "0x0"),
            ("jni", "ahb", "original", "small"),
        ):
            with self.assertRaises(Problem):
                live.present(call, guard, *invalid)
        self.assertEqual(guard.call_count, 2)
        call.assert_not_called()
