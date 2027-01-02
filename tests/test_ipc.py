"""Checks specific to the two-process app. No live emulator or Binder required."""

import unittest
from copy import deepcopy
from unittest.mock import Mock

from continuity import avd_apk
from continuity.ipc import __main__ as ipc
from continuity.ipc import build, live
from continuity.window import __main__ as single
from deploy.common import Problem, read_json


class CrossProcessTests(unittest.TestCase):
    def setUp(self):
        self.data = read_json(ipc.SAVED)
        self.run = self.data["runs"][0]
        self.turn = self.run["cases"]["wide/reader/turn"]

    def test_every_process_pair_matches_the_original_window(self):
        ipc.verify(self.data)
        reference = read_json(single.SAVED)
        ipc.compare(reference, self.data)
        self.assertEqual(len(self.data["runs"]), 4)
        self.assertEqual(sum(len(g["cases"]) for g in self.data["runs"]), 40)
        self.assertEqual(self.turn["counts"][4:], [4, 3, 1, 1, 1])
        before = reference["runs"][0]["cases"]["wide/ndk/reader/turn"]
        before[4] = before[3]
        with self.assertRaises(Problem):
            ipc.compare(reference, self.data)

    def test_no_inferred_pass_for_missing_route_or_other_app(self):
        for field, value in (("guest_booted", True), ("api", "java"), ("ipc_sources_sha256", {})):
            with self.subTest(field=field), self.assertRaises(Problem):
                ipc.verify({**self.data, field: value})
        self.run["renderer"] = "swiftshader"
        with self.assertRaises(Problem):
            ipc.verify(self.data)
        self.run["renderer"] = "host"
        del self.run["cases"]["tall/ahb/original"]
        with self.assertRaises(Problem):
            ipc.verify(self.data)

    def test_fence_and_pause_counts(self):
        for i, value in enumerate([0, 1, 38, 50, 3, 2, 0, 0, 0]):
            different = deepcopy(self.turn)
            different["counts"][i] = value
            with self.subTest(field=i), self.assertRaises(Problem):
                live.check_case(different, "wide", "reader", "turn")
        different = deepcopy(self.turn)
        different["counts"][-1] = True
        with self.assertRaises(Problem):
            live.check_case(different, "wide", "reader", "turn")
        with self.assertRaises(Problem):
            live.check_case({**self.turn, "identity": 1}, "wide", "reader", "turn")

    def test_instrumentation_rejects_mismatched_or_extra_output(self):
        prefix = "INSTRUMENTATION_RESULT: window=ok;wide;ndk;reader;turn;0;"
        counters = ",".join(map(str, self.turn["counts"]))
        raw = prefix + ";".join(self.turn["rows"]) + ";wire=" + counters + "\nINSTRUMENTATION_CODE: -1\n"
        args = "wide", "reader", "turn"
        self.assertEqual(live.parse(0, raw, *args), self.turn)
        for bad in (
            raw + "extra\n",
            raw.replace("ndk", "java"),
            raw.replace("wire=", "wire=0"),
            raw.replace("wire=", "wire=1;wire="),
            raw.replace("reader", "ahb"),
        ):
            with self.assertRaises(Problem):
                live.parse(0, bad, *args)
        with self.assertRaises(Problem):
            live.parse(1, raw, *args)

    def test_only_the_guarded_package_can_be_stopped(self):
        call = Mock()
        with self.assertRaises(Problem):
            live.exercise_case(call, Mock(side_effect=Problem("wrong target")), "wide", "ahb", "turn")
        with self.assertRaises(Problem):
            live.exercise_case(call, Mock(), "wide", "different", "original")
        call.assert_not_called()
        call.side_effect = [(0, ""), (1, "failed"), (0, "")]
        guard = Mock()
        with self.assertRaises(Problem):
            live.exercise_case(call, guard, "wide", "ahb", "turn")
        self.assertEqual(guard.call_count, 4)
        for item in (call.call_args_list[0], call.call_args_list[-1]):
            self.assertEqual(item.args[0], ["shell", "am force-stop lab.yingtian.ipc"])

    def test_only_private_service_has_a_second_process(self):
        manifest = (build.HERE / "AndroidManifest.xml").read_text()
        avd_apk.check_manifest(manifest, build.PACKAGE)
        for bad in (
            manifest.replace(
                'android:exported="false" android:process', 'android:exported="true" android:process'
            ),
            manifest.replace(":renderer", ":other"),
            manifest.replace(".Producer", ".Other"),
            manifest.replace(
                "<application", '<uses-permission android:name="android.permission.INTERNET"/><application'
            ),
            manifest.replace("lab.yingtian.ipc", "lab.yingtian.window"),
        ):
            with self.assertRaises(Problem):
                avd_apk.check_manifest(bad, build.PACKAGE)
        with self.assertRaises(Problem):
            avd_apk.check_manifest(
                manifest.replace(build.PACKAGE, "lab.yingtian.window"), "lab.yingtian.window"
            )
