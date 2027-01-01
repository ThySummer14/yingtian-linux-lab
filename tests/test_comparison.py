"""Do not turn missing readings, a zero exit code or a mock into hardware success."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from comparison import verify, witness


def report(name="comparison"):
    return json.loads((verify.SAVED / (name + ".json")).read_text())


class Controls(unittest.TestCase):
    def setUp(self):
        self.full = report()
        self.stable = self.full["tracks"]["stable"]

    def reject(self):
        with self.assertRaises(AssertionError):
            verify.comparison(self.full)

    def test_screen_blank_is_not_suspend(self):
        self.stable["power"]["hall"]["lid_suspend_delta"] = 1
        self.reject()

    def test_no_nodes_persisted_success(self):
        self.stable["power"]["absent_sysfs"]["writes"] = 5
        self.reject()

    def test_early_light_keeps_wrong_profile_until_synced(self):
        self.stable["power"]["early_light"]["balanced"]["after_open"]["gpu_max"] = 1248000000
        self.reject()

    def test_other_writes_cannot_confirm_the_gpu_ceiling(self):
        self.stable["power"]["unwritable_cap"]["gpu_max"] = 1593600000
        self.reject()

    def test_launcher_status_is_not_readiness(self):
        self.stable["desktop"]["launch"]["release"]["query"] = True
        self.reject()

    def test_returning_android_requires_three_services(self):
        self.stable["switching"]["candidate"]["once-zygote"]["not_running"] = ["zygote"]
        self.reject()

    def test_missing_signal_status(self):
        self.stable["power"]["games"]["original"]["performance"]["signal"]["exit"] = 2
        self.reject()

    def test_second_invocation_ending_first(self):
        self.stable["power"]["games"]["overlap"]["foreground"]["boost_held"] = True
        self.reject()

    def test_one_millimetre_movement(self):
        self.stable["gestures"]["missing_high"]["candidate"]["small"] = 1
        self.reject()

    def test_tablet_device_without_pressure(self):
        self.stable["accessories"]["dhh"]["pen"]["deaf"]["hard"] = False
        self.reject()

    def test_no_acceleration_claim(self):
        self.full["tracks"]["edge"]["gpu"]["boom"]["vulkan"]["deviceType"] = "PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU"
        self.reject()

    def test_diagnostic_cannot_hide_missing_display(self):
        del self.stable["desktop"]["launch"]["software"]["drm_import_error"]
        with self.assertRaises((KeyError, AssertionError)):
            verify.comparison(self.full)

    def test_index_only_can_be_omitted(self):
        reference = copy.deepcopy(self.full)
        del self.stable["index"]
        verify.rerun(self.full, reference)
        del self.stable["packages"]
        with self.assertRaises(AssertionError):
            verify.rerun(self.full, reference)

    def test_different_executable_section(self):
        data = report("build")
        data["matched"]["o3_sensor_bridge"]["differing_allocated_sections"] = [".text"]
        with self.assertRaises(AssertionError):
            verify.android(data)

    def test_resources_alone_cannot_confirm_apk_rebuild(self):
        data = report("build")
        best = data["switcher"]["android-34-d8-30.0.3-javac8"]
        best["entries"]["classes.dex"]["identical"] = False
        with self.assertRaises(AssertionError):
            verify.android(data)


class Witness(unittest.TestCase):
    def test_unreadable_or_reversed_counter(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertIsNone(witness.input_hints(root))
            blank = witness.snapshot(root)
            self.assertEqual(witness.compare(blank, blank)["suspend"], "unknown")
            stats = root / "sys/power/suspend_stats"
            stats.mkdir(parents=True)
            (stats / "success").write_text("8\n")
            (stats / "fail").write_text("0\n")
            start = witness.snapshot(root)
            self.assertEqual(witness.compare(start, start)["suspend"], "none-recorded")
            (stats / "success").write_text("9\n")
            ok = witness.snapshot(root)
            self.assertEqual(witness.compare(start, ok)["suspend"], "recorded")
            self.assertEqual(witness.compare(ok, start)["suspend"], "unknown")
            (stats / "fail").write_text("1\n")
            self.assertEqual(witness.compare(start, witness.snapshot(root))["suspend"], "some-failed")
            (stats / "success").write_text("invalid\n")
            self.assertEqual(witness.compare(start, witness.snapshot(root))["suspend"], "unknown")

    def test_unknown_profile_does_not_invent_a_match(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            node = root / "var/lib/o3-power/profile"
            node.parent.mkdir(parents=True)
            node.write_text("invalid")
            first = witness.snapshot(root)
            node.write_text("balanced")
            second = witness.snapshot(root)
            diff = witness.compare(first, second)
            self.assertIn("profile", diff["power_unknown"])
            self.assertNotIn("profile", diff["power_changed"])
            node.write_text("performance")
            self.assertEqual(witness.compare(second, witness.snapshot(root))["power_changed"], ["profile"])

    def test_metadata_does_not_include_unrelated_devices_or_values(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            event = root / "sys/class/input/event2"
            device = event / "device"
            device.mkdir(parents=True)
            (event / "dev").write_text("13:66")
            (device / "name").write_text("Unrelated")
            (device / "modalias").write_text("input:b0000v06C2p0050e0001")
            self.assertEqual(witness.input_hints(root), {"panel": [], "pen": []})
            (device / "name").write_text("Xiaomi_Touch_Input_0")
            self.assertEqual(witness.input_hints(root)["panel"], [None])
            node = root / "run/udev/data/c13:66"
            node.parent.mkdir(parents=True)
            node.write_text("E:EVDEV_ABS_35=::1212\nE:UNRELATED=do-not-include\n")
            self.assertEqual(witness.input_hints(root)["panel"], [False])
            node.write_text(node.read_text() + "E:EVDEV_ABS_36=::1212\n")
            self.assertEqual(witness.input_hints(root), {"panel": [True], "pen": []})
