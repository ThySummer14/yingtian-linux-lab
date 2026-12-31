"""Reject false positives in the saved CPU Venus and wake-up experiments."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from mobile.checks import verify_output
from verify import MOBILE_REPORTS, ROOT, check_report


def read(name):
    return json.loads((ROOT / "evidence" / (name + ".json")).read_text())


class DiskTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.disk = Path(folder.name) / "output"
        self.disk.write_bytes(b"good" + bytes(512))
        self.log = "LAB_OUTPUT 4 " + hashlib.sha256(b"good").hexdigest() + "\r\nLAB_SUCCESS\n"

    def test_only_checked_bytes_are_parsed(self):
        self.assertEqual(verify_output(self.disk, self.log), b"good")

    def test_late_read_error_fails_even_with_a_matching_digest(self):
        with self.assertRaisesRegex(ValueError, "disk error"):
            verify_output(self.disk, self.log + "Buffer I/O error, dev vdd, logical block 0")

    def test_mismatched_archive(self):
        self.disk.write_bytes(b"oops")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            verify_output(self.disk, self.log)

    def test_missing_or_duplicated_receipt(self):
        for log in ("LAB_SUCCESS", self.log * 2):
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                verify_output(self.disk, log)


class MobileTests(unittest.TestCase):
    def reject(self, project, mutate, phase=None):
        result = read(project)
        mutate(result["phases"][phase or project])
        with self.assertRaises(AssertionError):
            check_report(result, project)

    def test_complete_reports(self):
        for name in MOBILE_REPORTS:
            with self.subTest(name=name):
                check_report(read(name), name)

    def test_venus_name_does_not_establish_hardware(self):
        self.reject("graphics", lambda r: r["omarchy_venus"].update(
            deviceType="PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU"), "shared")

    def test_enumeration_cannot_replace_export(self):
        self.reject("graphics", lambda r: r["export"].update(server="exported"), "plain")

    def test_new_connection_needs_a_correct_draw(self):
        self.reject("graphics", lambda r: r["reconnected"]["frames"][1].__setitem__(2, 1), "shared")

    def test_unmodified_launcher_must_reject_the_cpu(self):
        self.reject("graphics", lambda r: r["default_launcher"].update(rendered=True), "shared")

    def test_sleep_needs_both_signals(self):
        self.reject("power", lambda r: r["signals"].pop())

    def test_service_success_is_independent_of_touch(self):
        self.reject("power", lambda r: r["cycles"]["absent"].update(timeout=False))

    def test_watcher_deadline_is_independent_of_post(self):
        self.reject("power", lambda r: r["watcher"]["late"].update(calls=[{"exit": 0}]))

    def test_wake_command_does_not_prove_input_presence(self):
        self.reject("power", lambda r: r["missing_input"].update(input_present=True))

    def test_matching_final_brightness_is_not_enough(self):
        self.reject("power", lambda r: r["watcher"]["max"].update(writes=[4095]))

    def test_alarm_must_wake_the_guest(self):
        self.reject("resume", lambda r: r["cycles"][1].update(rtc_woke_guest=False))

    def test_diagnostic_pci_setting_is_not_the_baseline(self):
        result = read("resume")
        result["gpu_no_reset"] = False
        with self.assertRaises(AssertionError):
            check_report(result, "resume")

    def test_sleep_is_not_a_process_pause(self):
        self.reject("combined", lambda r: r["cycles"]["mid"].update(success=0))

    def test_lock_cannot_keep_a_reader(self):
        self.reject("resume", lambda r: r["checks"][3].update(panel_fds=1))

    def test_pre_suspend_contact_cannot_move_focus(self):
        self.reject("resume", lambda r: r["checks"][6].update(focus=1))

    def test_copy_must_reach_the_compositor(self):
        self.reject("resume", lambda r: r["copied"][1].update(visible=False))

    def test_server_and_client_errors_are_separate(self):
        self.reject("wsi", lambda r: r["default"].update(blob_error=False), "omarchy")

    def test_stock_client_control_must_use_stock_mesa(self):
        self.reject("wsi", lambda r: r["software_before"].update(version="OpenGL ES 3.2 Mesa 26.3.1"), "arch")

    def test_client_swap_is_not_a_visible_frame(self):
        self.reject("combined", lambda r: r["window"].update(visible=[True, True, False]))

    def test_first_tap_must_reach_the_client(self):
        self.reject("combined", lambda r: r["window"]["taps"].pop())

    def test_frozen_userspace_must_be_observed(self):
        self.reject("combined", lambda r: r["cycles"]["max"].update(frozen=["0", "1"]))

    def test_boolean_is_not_an_exit_status(self):
        self.reject("combined", lambda r: r["window"].update(exit=False))
