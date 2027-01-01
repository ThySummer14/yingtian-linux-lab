"""Reject misleading follow-up A/B, reproducibility, peripheral and OTA reports."""
import json
import os
import re
import subprocess
import unittest

from verify import FOLLOWUP, FOLLOWUP_REPORTS, ROOT, check_report, check_sources


def read(name):
    return json.loads((ROOT / "evidence" / (name + ".json")).read_text())


class FollowupTests(unittest.TestCase):
    def reject(self, project, mutate):
        result = read(project)
        check_report(result, project)
        mutate(result["phases"])
        with self.assertRaises(AssertionError):
            check_report(result, project)

    def test_sources_and_complete_reports(self):
        check_sources()
        for name in FOLLOWUP_REPORTS:
            with self.subTest(name=name):
                check_report(read(name), name)

    # sleep-ab
    def test_sleep_unpatched_must_reproduce_backlight_bug(self):
        self.reject("sleep-ab", lambda r: r["unpatched"]["cycles"]["without_backlight_watch"].update(
            backlight_black_screen_bug=False))

    def test_sleep_patched_must_restore_hw_register(self):
        self.reject("sleep-ab", lambda r: r["patched"]["cycles"]["without_backlight_watch"].update(
            hw_register_final=0))

    def test_sleep_unpatched_must_show_frozen_profile_stall(self):
        self.reject("sleep-ab", lambda r: r["unpatched"]["cycles"]["without_backlight_watch"].update(
            profile_stalled_while_frozen=False))

    def test_sleep_patched_must_retry_dpms_on(self):
        self.reject("sleep-ab", lambda r: r["patched"]["stuck_dpms_off"].update(dpms_on_calls=1))

    def test_sleep_patched_must_warn_on_stuck_dpms_off(self):
        self.reject("sleep-ab", lambda r: r["patched"]["stuck_dpms_off"].update(
            emitted_warning_on_stuck_off=False))

    def test_sleep_patched_must_extend_watcher_timeout(self):
        self.reject("sleep-ab", lambda r: r["patched"]["late_switch_6_5s"].update(timeout_arg=5))

    def test_sleep_patched_must_warn_when_touch_input_missing(self):
        self.reject("sleep-ab", lambda r: r["patched"]["missing_touch_input"].update(warning=False))

    def test_sw_lid_must_wake_via_rtc(self):
        self.reject("sleep-ab", lambda r: r["sw_lid"]["cycle"].update(rtc_woke_guest=False))

    def test_venus_crash_must_fail_old_window_frame(self):
        self.reject("sleep-ab", lambda r: r["venus_crash"]["during_s2idle"].update(
            old_frame1_visible=True))

    def test_verify_kit_must_wait_for_delayed_socket(self):
        self.reject("sleep-ab", lambda r: r["verify_kit"]["venus_service"].update(
            waited_for_delayed_socket=False))

    def test_verify_kit_collector_must_redact_ipv4(self):
        self.reject("sleep-ab", lambda r: r["verify_kit"]["collector"].update(raw_ipv4_found=True))

    # peripherals
    def test_mtk_uart_unpatched_must_create_regular_file(self):
        self.reject("peripherals", lambda r: r["unpatched"]["mtk_uart_boot_race"].update(
            wmtWifi_became_regular_file=False))

    def test_mtk_uart_patched_must_not_create_regular_file(self):
        self.reject("peripherals", lambda r: r["patched"]["mtk_uart_boot_race"].update(
            wmtWifi_became_regular_file=True))

    def test_bt_bridge_patched_must_exit_on_eof(self):
        self.reject("peripherals", lambda r: r["patched"]["bt_bridge_eof_and_backpressure"]["eof_spin"].update(
            exited_on_eof=False))

    def test_bt_bridge_patched_must_preserve_backpressure_bytes(self):
        self.reject("peripherals", lambda r: r["patched"]["bt_bridge_eof_and_backpressure"]["backpressure"].update(
            received_len=0))

    def test_usb_gadget_must_start_before_enable(self):
        self.reject("peripherals", lambda r: r["patched"]["usb_gadget_persistence_and_pmic_udev"].update(
            enable_order_start_before_enable=False))

    def test_autorotate_patched_must_apply_transform(self):
        self.reject("peripherals", lambda r: r["patched"]["autorotate_uid1001_and_frozen"].update(
            final_transform=0))

    def test_osk_toggle_patched_must_succeed(self):
        self.reject("peripherals", lambda r: r["patched"]["osk_sticky_and_toggle_race"].update(
            toggle_set_visible_succeeded=False))

    def test_wifi_dispatcher_must_disable_power_save(self):
        self.reject("peripherals", lambda r: r["patched"]["wifi_post_sleep_ps_and_touch_replug"].update(
            iw_ps_calls_on_nm_up=[]))

    def test_peripherals_tablet_suite_count(self):
        self.reject("peripherals", lambda r: r["patched"].update(tablet_test_lines=28))

    # venus-repro
    def test_virgl_android_size_delta_must_be_zero(self):
        self.reject("venus-repro", lambda r: r["virgl_repro"]["virglrenderer_android"].update(
            size_delta_bytes=16))

    def test_virgl_android_must_have_no_glibc_dep(self):
        self.reject("venus-repro", lambda r: r["virgl_repro"]["virglrenderer_android"].update(
            has_glibc_dep=True))

    def test_unpatched_compositor_must_hit_command_id_error(self):
        self.reject("venus-repro", lambda r: r["compositor_unpatched"].update(
            vtest_command_id_error=False))

    def test_opcode39_compositor_must_boot(self):
        self.reject("venus-repro", lambda r: r["compositor_opcode39"]["attempts"]["venus_exact_sw_env"].update(
            booted=False))

    def test_opcode39_compositor_still_hits_drm_prime_error(self):
        self.reject("venus-repro", lambda r: r["compositor_opcode39"]["attempts"]["venus_exact_sw_env"].update(
            drm_prime_error=False))

    def test_wsi_deep_pure_vulkan_must_keep_wl_error2(self):
        self.reject("venus-repro", lambda r: r["wsi_deep"]["probes"]["omarchy_venus_vk_wsi"].update(
            wl_error2=0))

    # ota-hardening
    def test_dirty_ext4_unpatched_must_fail_mount(self):
        self.reject("ota-hardening", lambda r: r["unpatched"]["dirty_journal_vendor_b"].update(
            unpatched_exit_code=0))

    def test_ota_same_kernel_must_prune_removed_module(self):
        self.reject("ota-hardening", lambda r: r["patched"]["ota_same_kernel_slot_b"].update(
            removed_ko_pruned=False))

    def test_ota_new_kernel_must_preserve_arch_firmware(self):
        self.reject("ota-hardening", lambda r: r["patched"]["ota_new_kernel_slot_b"].update(
            arch_owned_preserved=False))

    def test_ota_repeat_boot_must_skip_idempotently(self):
        self.reject("ota-hardening", lambda r: r["patched"]["idempotent_repeat"].update(
            idempotent_skip=False))

    def test_lpmap_must_enforce_slot_bounds(self):
        self.reject("ota-hardening", lambda r: r["patched"]["lpmap"].update(slot_bounds_enforced=False))

    def test_lpmap_must_fallback_to_backup_metadata(self):
        self.reject("ota-hardening", lambda r: r["patched"]["lpmap"].update(
            backup_metadata_fallback_worked=False))

    def test_lpmap_must_fallback_to_backup_geometry(self):
        self.reject("ota-hardening", lambda r: r["patched"]["lpmap"].update(
            backup_geometry_fallback_worked=False))

    # xnulinux-618
    def test_xnulinux_fki_iface_must_pass_20(self):
        self.reject("xnulinux-618", lambda r: r["fki_va48_runtime"].update(iface_pass=19))

    def test_xnulinux_fki_hostcall_must_pass_9(self):
        self.reject("xnulinux-618", lambda r: r["fki_va48_runtime"].update(hostcall_pass=8))

    def test_xnulinux_va39_must_reject_window_l1_with_eopnotsupp(self):
        self.reject("xnulinux-618", lambda r: r["va39_negative_control"].update(fki_window_l1_errno=0))

    def test_xnulinux_va39_must_show_lazy_arch_init(self):
        self.reject("xnulinux-618", lambda r: r["va39_negative_control"].update(insmod_fki_rc=1))

    def test_xnulinux_xnu_ko_kotest_must_pass_85(self):
        self.reject("xnulinux-618", lambda r: r["xnu_ko_618"].update(kotest_passed_cases=84))

    def test_xnulinux_xnu_ko_must_have_zero_oops(self):
        self.reject("xnulinux-618", lambda r: r["xnu_ko_618"].update(oops_or_bug_count=1))

    def test_xnulinux_smmu_must_have_zero_unguarded_el2_calls(self):
        self.reject("xnulinux-618", lambda r: r["micode_nvhe_audit"].update(
            xring_smmuv3_unguarded_el2_calls=1))

    # unified-virgl
    def test_unified_virgl_patches_must_apply_cleanly(self):
        self.reject("unified-virgl", lambda r: r["patch_matrix"].update(rebased_opcode39_rc=1))

    def test_unified_virgl_0002_must_fail_on_07a5bc398d_baseline(self):
        self.reject("unified-virgl", lambda r: r["patch_matrix"].update(
            **{"0002_on_07a5bc398d_rc": 0}))

    def test_unified_virgl_must_export_import_blob(self):
        self.reject("unified-virgl", lambda r: r["installed_artifacts"].update(
            libvirglrenderer_exports_import_blob=False))

    def test_unified_virgl_xnudrmd_test_must_pass(self):
        self.reject("unified-virgl", lambda r: r["xnudrmd_test_virgl"].update(test_virgl_rc=1))

    def test_unified_virgl_hyprland_must_boot_without_cmdid_error(self):
        self.reject("unified-virgl", lambda r: r["hyprland_opcode39"]["attempts"]["venus_exact_sw_env"].update(
            vtest_command_id_error=True))

    def test_unified_virgl_hyprland_must_match_export_hashes(self):
        self.reject("unified-virgl", lambda r: r["hyprland_opcode39"].update(
            installed_sha256_match_export=False))

    # puredarwin-el1
    def test_puredarwin_no_pan_control_must_reproduce_pcb533(self):
        self.reject("puredarwin-el1", lambda r: r["va48_no_pan_control"].update(
            pan_disabled_panic_pcb533=False))

    def test_puredarwin_pan_cpus1_must_have_zero_panics(self):
        self.reject("puredarwin-el1", lambda r: r["va48_with_pan_smp"]["cpus_1"].update(
            pan_panic_count=1))

    def test_puredarwin_pan_cpus2_must_bring_cpu1_online(self):
        self.reject("puredarwin-el1", lambda r: r["va48_with_pan_smp"]["cpus_2"].update(
            cpu1_online=False))

    def test_puredarwin_pan_cpus2_must_ack_stop_on_both_cpus(self):
        self.reject("puredarwin-el1", lambda r: r["va48_with_pan_smp"]["cpus_2"].update(
            stop_ack_count=1))

    def test_puredarwin_va39_real_xnu_must_fail_with_minus95(self):
        self.reject("puredarwin-el1", lambda r: r["va39_real_xnu_negative"].update(errno=0))

    def test_puredarwin_virgl_rlimit_4096_must_capture_1362_limit(self):
        self.reject("puredarwin-el1", lambda r: r["virgl_devmem_and_hosted_tools"].update(
            rlimit_4096_failed_allocation=1500))

    def test_puredarwin_virgl_rlimit_16384_must_pass_15(self):
        self.reject("puredarwin-el1", lambda r: r["virgl_devmem_and_hosted_tools"].update(
            rlimit_16384_tests_passed=14))

    def test_puredarwin_pkvm_display_must_record_missing_guard(self):
        self.reject("puredarwin-el1", lambda r: r["micode_pkvm_4module_audit"].update(
            xring_pkvm_display_nvhe_guard=True))

    # puredarwin-userland
    def test_puredarwin_userland_icu_must_resign_three_dylibs(self):
        self.reject("puredarwin-userland", lambda r: r["pd_image_build"].update(
            icu_unsigned_resigned_ok_count=2))

    def test_puredarwin_userland_hfs_must_verify_and_patch_root_owner(self):
        self.reject("puredarwin-userland", lambda r: r["pd_image_build"].update(
            fsck_hfs_fn_rc=8))
        self.reject("puredarwin-userland", lambda r: r["pd_image_build"].update(
            diskutil_verify_rc=1))
        self.reject("puredarwin-userland", lambda r: r["pd_image_build"].update(
            owner_root_verified=False))

    def test_puredarwin_userland_preempt_none_must_reproduce_esr(self):
        self.reject("puredarwin-userland", lambda r: r["preempt_none_negative_control"].update(
            el1_perm_fault_esr="0x0"))
        self.reject("puredarwin-userland", lambda r: r["preempt_none_negative_control"].update(
            insmod_exited_irqs_disabled_seen=False))

    def test_puredarwin_userland_preempt_kernel_must_enable_preempt_count(self):
        self.reject("puredarwin-userland", lambda r: r["preempt_kernel_build"].update(
            preempt_count_enabled=False))

    def test_puredarwin_userland_single_user_shell_checks(self):
        self.reject("puredarwin-userland", lambda r: r["puredarwin_single_user_shell"].update(
            marker_end_out=False))
        self.reject("puredarwin-userland", lambda r: r["puredarwin_single_user_shell"].update(
            hw_ncpu=1))
        self.reject("puredarwin-userland", lambda r: r["puredarwin_single_user_shell"].update(
            halted_seen=False))
        self.reject("puredarwin-userland", lambda r: r["puredarwin_single_user_shell"].update(
            linux_oops_count=1))
        self.reject("puredarwin-userland", lambda r: r["puredarwin_single_user_shell"].update(
            rmmod_fki_rc=1))

    def test_puredarwin_userland_multi_user_must_have_zero_oops(self):
        self.reject("puredarwin-userland", lambda r: r["puredarwin_multi_user_probe"].update(
            linux_oops_count=1))
        self.reject("puredarwin-userland", lambda r: r["puredarwin_multi_user_probe"].update(
            getty_console_seen=False))
        self.reject("puredarwin-userland", lambda r: r["puredarwin_multi_user_probe"].update(
            halted_seen=False))


class PatchAndCollectorHygieneTests(unittest.TestCase):
    def test_patch_file_counts_and_disjoint_sets(self):
        folder = ROOT / "third_party/omarchy"
        file_sets = {}
        for key, meta in FOLLOWUP["patches"].items():
            text = (folder / meta["file"]).read_text()
            targets = re.findall(r"^diff --git a/(\S+) b/(\S+)$", text, re.MULTILINE)
            paths = {dst for _, dst in targets}
            self.assertEqual(len(targets), meta["file_count"], key)
            self.assertEqual(len(paths), meta["file_count"], key)
            file_sets[key] = paths
            for pattern in (r"/Users/", r"\b192\.168\.", r"\b10\.0\.", r"([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}"):
                self.assertIsNone(re.search(pattern, text), f"{key}: {pattern}")
        self.assertEqual(file_sets["sleep-wake"] & file_sets["peripherals"], set())
        vu = FOLLOWUP["virglrenderer_unified"]
        vu_text = (ROOT / vu["patch_path"]).read_text()
        vu_targets = re.findall(r"^diff --git i/(\S+) w/(\S+)$", vu_text, re.MULTILINE)
        self.assertEqual(len(vu_targets), vu["file_count"])
        for pattern in (r"/Users/", r"\b192\.168\.", r"\b10\.0\.", r"([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}"):
            self.assertIsNone(re.search(pattern, vu_text), f"virglrenderer_unified: {pattern}")

    def test_collector_syntax_and_cli_contract(self):
        script = ROOT / FOLLOWUP["collector"]["path"]
        self.assertTrue(os.access(script, os.X_OK))
        self.assertEqual(subprocess.run(["bash", "-n", str(script)]).returncode, 0)
        help_run = subprocess.run([str(script), "--help"], capture_output=True, text=True)
        self.assertEqual(help_run.returncode, 0)
        self.assertIn("--phase", help_run.stdout)
        bad_run = subprocess.run([str(script), "--phase", "invalid"], capture_output=True, text=True)
        self.assertEqual(bad_run.returncode, 2)
