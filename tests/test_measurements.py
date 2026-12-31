"""Ensure that an incomplete or misleading comparison fails verification."""
import json
import unittest

from verify import ROOT, check_report


def saved(case):
    return json.loads((ROOT / "evidence" / (case + ".json")).read_text())


class FalsificationTests(unittest.TestCase):
    def reject(self, case, change):
        report = saved(case)
        check_report(report, case)
        change(report["phases"])
        with self.assertRaises(AssertionError):
            check_report(report, case)

    def test_zero_exit_does_not_imply_a_greeter(self):
        self.reject("firstboot", lambda r: r["novt"]["greetd"]["reset"].update(reached="yes"))

    def test_owner_skipped_is_different_from_stdin_failure(self):
        self.reject("firstboot", lambda r: r["novt"]["owner"]["pending"].update(ConditionResult="no"))

    def test_seat_negative_control(self):
        self.reject("firstboot", lambda r: r["vt"]["seat"]["video"].update(connected="yes"))

    def test_hybrid_keyboard_not_readable(self):
        def grant(r):
            r["devices"]["stages"]["hotplug"]["users"]["existing"]["access"]["hybrid"] = ["read"]
        self.reject("touch", grant)

    def test_touch_must_be_read_only(self):
        def grant(r):
            r["devices"]["stages"]["after-change"]["users"]["provisioned"]["access"]["panel"].append("write")
        self.reject("touch", grant)

    def test_missing_control(self):
        self.reject("touch", lambda r: r["devices"]["stages"]["before"]["nodes"].pop("wrong-vendor"))

    def test_missing_swipe(self):
        self.reject("touch", lambda r: r["devices"]["rotations"].pop())

    def test_wrong_workspace_even_when_recorded_expected_matches(self):
        def change(r):
            r["devices"]["rotations"][0].update(desktop=1, expected=[1, 2])
        self.reject("touch", change)

    def test_changed_baseline(self):
        self.reject("touch", lambda r: r["baseline"].update(actions=r["devices"]["actions"]))

    def test_live_socket_is_insufficient_without_outer_pixels(self):
        self.reject("bridge", lambda r: r["bridge"].update(visible=False))

    def test_count_contacts_instead_of_taps(self):
        self.reject("bridge", lambda r: r["bridge"].update(contacts=[1, 1, 1, 1]))

    def test_stale_registered_device_is_not_masked_by_a_later_change(self):
        def replace(r):
            stages = r["liveold"]["stages"]
            stages["registered"] = stages["after-change"]
        self.reject("live", replace)

    def test_replacement_refreshes_without_a_second_event(self):
        def replace(r):
            r["livenew"]["stages"]["registered"] = r["liveold"]["stages"]["registered"]
        self.reject("live", replace)

    def test_pre_login_groups_cannot_read(self):
        def grant(r):
            r["livenew"]["stages"]["registered"]["users"]["prior-groups"]["access"]["panel"] = ["read"]
        self.reject("live", grant)

    def test_live_does_not_start_first_boot_services(self):
        self.reject("live", lambda r: r["livenew"].update(first_boot_started=True))

    def test_normal_compositor_exit_is_required(self):
        self.reject("touch", lambda r: r["refresh"].update(exit=139))

    def test_plugin_cannot_rely_on_evdev(self):
        self.reject("plugin", lambda r: r["plugin"]["controls"].update(panel_access="read"))

    def test_readable_metadata_must_agree_with_real_guest_opens(self):
        def contradict(r):
            r["livenew"]["stages"]["registered"]["users"]["existing"]["metadata"]["readable"] = 0
        self.reject("live", contradict)

    def test_unrelated_kernel_change_is_not_a_terminal_control(self):
        def alter(record):
            record["kernel_delta"]["CONFIG_UNRELATED"] = ["y", None]
        report = saved("firstboot")
        check_report(report, "firstboot")
        alter(report)
        with self.assertRaises(AssertionError):
            check_report(report, "firstboot")

    def test_isolated_owner_has_no_panel_access(self):
        def grant(r):
            r["isolated"]["stages"]["hotplug"]["users"]["existing"]["access"]["panel"] = ["read"]
        self.reject("isolated", grant)

    def test_unknown_or_extra_gesture_is_rejected(self):
        def append(r):
            r["isolated"]["channel"]["codes"].append("5")
        self.reject("isolated", append)

    def test_disconnected_reader_stops_dispatch(self):
        def change(r):
            r["isolated"]["actions"][-1] = "stopped 2 2"
        self.reject("isolated", change)

    def test_starting_while_locked_needs_the_initial_notification(self):
        self.reject("session", lambda r: r["session"]["observers"]["during-lock"].pop(0))

    def test_hidden_reader_is_a_failure_even_if_the_window_does_not_move(self):
        def keep_reading(r):
            next(m for m in r["session"]["checks"] if m["step"] == "locked-three")["reader"] = True
        self.reject("session", keep_reading)

    def test_inactive_channel_must_release_the_panel(self):
        def keep_open(r):
            next(m for m in r["session"]["checks"] if m["step"] == "external-locked")["panel_fds"] = 1
        self.reject("session", keep_open)

    def test_control_must_actually_move_the_workspace(self):
        def no_control(r):
            next(m for m in r["session"]["checks"] if m["step"] == "continued-control")["focus"] = 1
        self.reject("session", no_control)

    def test_lock_or_eof_must_wake_the_reader(self):
        for name in ("notify", "handoff", "clear"):
            def manual_stop(r):
                channel = next(c for c in r["session"]["channels"] if c["name"] == name)
                channel["reader"].remove("watch-ended")
            with self.subTest(name=name):
                self.reject("session", manual_stop)

    def test_reusing_previous_pipe_is_a_failure(self):
        self.reject("session", lambda r: r["session"]["distinct"].update(pipe=6))

    def test_old_contact_cannot_be_dispatched_to_new_identity(self):
        def stale(r):
            channel = next(c for c in r["session"]["channels"] if c["name"] == "handoff")
            channel["dispatch"].insert(2, "3")
        self.reject("session", stale)

    def test_missing_ipc_cannot_be_reported_as_a_successful_start(self):
        self.reject("session", lambda r: r["session"]["missing_ipc"].update(admitted=True))
