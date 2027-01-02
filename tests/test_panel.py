"""No app build, adb or outside service is needed to verify saved window evidence."""

import sys
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, patch

from continuity.panel import __main__ as panel
from continuity.panel import build, live
from deploy.common import Problem, read_json


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.record = read_json(panel.SAVED)
        self.rows = self.record["runs"][0]["rows"]

    def test_offline_only_checks_complete_matrix_and_exact_scope(self):
        with patch("subprocess.run", side_effect=AssertionError):
            panel.verify(self.record)
            self.assertEqual(len(self.rows), 13)
            self.assertEqual(panel.CARD_PIXELS, 6736)
            self.assertEqual(panel.AREA, 19425)
            for key in ("idroid", "hardware_tablet", "unfiltered"):
                with self.subTest(key=key), self.assertRaises(Problem):
                    panel.verify(dict(self.record, **{key: True}))
            self.record["runs"] = self.record["runs"][:3]
            with self.assertRaises(Problem):
                panel.verify(self.record)
            panel.verify(self.record, (4096,))

    def test_stale_frame_lost_alpha_guard_and_missing_release_are_detected(self):
        faults = [
            (1, "card_pixels", 0),
            (2, "uploaded", 2),
            (2, "changed_from_previous", 1),
            (3, "changed_from_previous", 0),
            (4, "card_pixels", 6736),
            (5, "consecutive_matches", 1),
            (6, "wrong_g", 0),
            (7, "wrong_r", 0),
            (8, "unexpected", 1),
            (9, "bad_border", 1),
            (10, "destroyed", 0),
            (11, "created", 1),
            (12, "released", 1),
            (12, "unavailable", 90),
        ]
        for step, field, value in faults:
            altered = deepcopy(self.record)
            rows = altered["runs"][-1]["rows"]
            parts = rows[step].split(",")
            parts[panel.FIELDS.index(field)] = str(value)
            rows[step] = ",".join(parts)
            with self.subTest(step=step, field=field), self.assertRaises(Problem):
                panel.verify(altered)

    def test_reject_logs_nonzero_status_incomplete_or_malformed_output(self):
        text = "INSTRUMENTATION_RESULT: panel=ok;" + ";".join(self.rows) + "\nINSTRUMENTATION_CODE: -1\n"
        self.assertEqual(live.parse(0, text), self.rows)
        for rc, raw in (
            (2, text),
            (0, text + "anything"),
            (0, text.replace("CODE: -1", "CODE: 0")),
            (0, text.replace(self.rows[-1], "1,2")),
            (0, text.replace("ok", "stop")),
            (0, "INSTRUMENTATION_RESULT: panel=stop;5;7\nINSTRUMENTATION_CODE: 0"),
        ):
            with self.assertRaises(Problem):
                live.parse(rc, raw)

    def test_manifest_disallows_permissions_exported_activity_or_other_app(self):
        raw = (panel.HERE / "AndroidManifest.xml").read_text()
        build.check_manifest(raw)
        for changed in (
            raw.replace(
                "<application", '<uses-permission android:name="android.permission.INTERNET"/><application'
            ),
            raw.replace('exported="false"', 'exported="true"'),
            raw.replace('targetPackage="lab.yingtian.panel"', 'targetPackage="someone.else"'),
        ):
            with self.assertRaises(Problem):
                build.check_manifest(changed)

    def test_early_refusal_precedes_all_adb_commands(self):
        call = Mock()
        with (
            patch.object(live, "ephemeral_target", side_effect=Problem("not isolated")),
            self.assertRaises(Problem),
        ):
            live.collect(call, {}, "host", 4096, None)
        call.assert_not_called()

    def test_guard_rechecks_transport_before_app_install_and_execution(self):
        info = {
            "api": "37.2",
            "abi": "arm64-v8a",
            "page_bytes": 4096,
            "renderer": "host",
            "variant": "userdebug",
        }
        target = Mock()
        vm = SimpleNamespace(backend_matches=lambda driver, label: True)
        for guard_index in range(4):
            target.query.side_effect = ["running", '{"devices":[{"properties":{"deviceName":"synthetic"}}]}']
            guard = Mock(side_effect=[None] * guard_index + [Problem("transport changed")])
            call = Mock(return_value=(0, "Success"))
            with (
                patch.dict(sys.modules, android_vm=vm),
                patch.object(live, "ephemeral_target", return_value=(target, guard, 7001)),
                self.assertRaises(Problem),
            ):
                live.collect(call, info, "host", 4096, "fixture.apk")
            self.assertEqual(call.call_count, int(guard_index == 3))
