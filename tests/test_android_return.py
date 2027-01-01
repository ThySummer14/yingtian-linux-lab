"""Regression checks for the Android return companion. Never connect to adb."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from continuity import android
from deploy import plan
from deploy.common import Problem

HEALTHY = """begin
compositor=found
window=found
input=found
storage=RUNNING_UNLOCKED
mWakefulness=Awake
mWakefulnessChanging=false
showing=false
inputRestricted=false
screenState=SCREEN_STATE_ON
interactiveState=INTERACTIVE_STATE_AWAKE
DispatchEnabled=true
DispatchFrozen=false
network=validated
owner=yes
end"""
EVIDENCE = Path(__file__).resolve().parents[1] / "continuity/evidence/android-return.json"


class ReturnChecks(unittest.TestCase):
    def setUp(self):
        self.info = plan.example("reference")
        self.target = Mock()
        self.target.properties.return_value = self.info
        self.target.query.return_value = HEALTHY
        timer = patch.object(android.time, "sleep")
        self.pause = timer.start()
        self.addCleanup(timer.stop)

    def test_gaps_and_mixed_samples_do_not_pass(self):
        for change in (
            ("showing=false", "showing=true"),
            ("mWakefulnessChanging=false", "mWakefulnessChanging=true"),
            ("DispatchFrozen=false", "DispatchFrozen=true"),
            ("DispatchEnabled=true", "DispatchEnabled=true\nDispatchEnabled=false"),
            ("screenState=SCREEN_STATE_ON", "screenState=VENDOR_UNRECOGNIZED"),
            ("storage=RUNNING_UNLOCKED", ""),
            ("owner=yes", "owner=no"),
            ("window=found", "window=not found"),
            ("input=found", "input=not found"),
        ):
            with self.subTest(state=change):
                self.target.query.side_effect = [HEALTHY, HEALTHY.replace(*change), HEALTHY]
                result = android.assess(self.target)
                self.assertFalse(result["ready"])
                self.assertFalse(android.passed(result["samples"][1]))
        with self.assertRaises(Problem):
            android.parse(self.info, HEALTHY[:-3])

    def test_network_choice_requires_all_states_validated(self):
        good = android.parse(self.info, HEALTHY)
        self.assertTrue(android.evaluate([good, good], True, "matched")["ready"])
        self.assertFalse(android.evaluate([good], False, "matched")["ready"])
        for state in ("none", "unvalidated", "unknown", "limited", "alien"):
            rows = [good, android.parse(self.info, HEALTHY.replace("validated", state))]
            self.assertTrue(android.evaluate(rows, False, "not_requested")["ready"])
            self.assertFalse(android.evaluate(rows, True, "not_requested")["ready"])

    def test_replaced_transport_stops_instead_of_reconnecting(self):
        self.target.same.side_effect = [None, None, Problem("offline")]
        with self.assertRaisesRegex(Problem, "offline"):
            android.assess(self.target)
        self.target.query.assert_called_once_with(android.SIGNALS)

    def test_reject_other_target_or_invalid_export(self):
        for change in ({"device": "other"}, {"maker": "other"}, {"emulator": True}, {"abi": "other"}):
            self.target.properties.return_value = dict(self.info, **change)
            with self.assertRaises(Problem):
                android.assess(self.target)
        for args in (
            {"samples": 1},
            {"samples": 11},
            {"folder": "Documents/test"},
            {"folder": "Pictures/../Data", "reference": Path("copy")},
        ):
            with self.assertRaises(Problem):
                android.assess(self.target, **args)
        self.target.query.assert_not_called()

    @patch.object(android.backup, "check_backup", return_value=({}, {"entries": []}))
    @patch.object(android.backup, "remote_manifest", return_value={"entries": []})
    @patch.object(android.backup, "remote_index")
    def test_no_read_when_locked_no_success_if_screen_changes_during_read(self, index, manifest, _):
        def check():
            return android.assess(self.target, samples=2, folder="Pictures/works", reference=Path("copy"))

        lock = HEALTHY.replace("showing=false", "showing=true")
        self.target.query.side_effect = [HEALTHY, lock]
        self.assertEqual(check()["export"], "skipped")
        index.assert_not_called()
        self.target.query.side_effect = [HEALTHY, HEALTHY, lock]
        result = check()
        self.assertFalse(result["ready"])
        self.assertNotEqual(result["export"], "matched")
        manifest.assert_called_once()

    @patch.object(android.device, "Bridge")
    def test_cli_reports_only_fixed_states(self, bridge):
        marker = "private_213"
        bridge.return_value.connect.return_value = self.target
        self.target.query.return_value = HEALTHY.replace("validated", marker)
        for flags, expected in (([], 0), (["--require-network"], 1)):
            out = io.StringIO()
            with redirect_stdout(out):
                rc = android.main(["--transport", "9", "--samples", "2", "--json", *flags])
            self.assertEqual(rc, expected)
            self.assertNotIn(marker, out.getvalue())
            self.assertEqual(json.loads(out.getvalue())["samples"][0]["network"], "unknown")
        bridge.return_value.connect.assert_called_with(9)
        self.target.properties.side_effect = OSError(marker)
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(android.main([]), 2)
        self.assertNotIn(marker, err.getvalue())

    def test_real_avd_states_replay_the_decision(self):
        evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        self.assertIs(evidence["services_passed_asleep"], True)
        self.assertIs(evidence["isolated_avd"], True)
        self.assertIs(evidence["old_transport_rejected_after_reboot"], True)
        self.assertEqual(evidence["network_controls"]["other_network"], "unvalidated")
        self.assertEqual(evidence["network_controls"]["validated"], "validated")
        cases = evidence["cases"]
        for name, result in cases.items():
            with self.subTest(name=name):
                rows = result["samples"]
                self.assertEqual(result, android.evaluate(rows, result["network_required"], result["export"]))
                for row in rows:
                    self.assertEqual(set(row), set(android.LABELS) | {"network"})
                    self.assertTrue(all(type(row[k]) is bool for k in android.LABELS))
                    self.assertIn(row["network"], android.NETWORK_LABELS)
        for key in ("before", "wake", "reboot"):
            self.assertTrue(cases[key]["ready"])
            self.assertEqual(cases[key]["export"], "matched")
        self.assertFalse(cases["sleep"]["ready"])
        self.assertEqual(cases["sleep"]["export"], "skipped")
        for row in cases["sleep"]["samples"]:
            self.assertTrue(row["services"] and row["storage"] and row["input"])
            self.assertFalse(row["unlocked"] or row["awake"] or row["display"])
        self.assertFalse(cases["one_byte_difference"]["ready"])
        self.assertEqual(cases["one_byte_difference"]["export"], "different")
