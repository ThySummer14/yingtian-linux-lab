"""Strict, offline expectations for the follow-up A/B, reproducibility and OTA reports."""
import json
from pathlib import Path

from mobile.checks import AWAKE, REMOTE_DEVICE, equal, sleep

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "vm/inputs.lock.json").read_text())
FOLLOWUP = json.loads((ROOT / "third_party/omarchy/followup.json").read_text())
OMARCHY_PKGS_COMMIT = "80a2e27da5f64311fdc5c251ab5d399f621395a2"


def _sleep_cycle(base_seconds, **extra):
    return dict(sleep(base_seconds), service="success", delay_reacquired=True, **extra)


def _sleep_ab():
    patches = FOLLOWUP["patches"]
    return {
        "patch": patches["sleep-wake"]["file"],
        "phases": {
            "unpatched": {
                "systemd": "263",
                "can_suspend": "yes",
                "awake": AWAKE,
                "cycles": {
                    "without_backlight_watch": _sleep_cycle(
                        5,
                        profile_calls_while_frozen=2,
                        profile_stalled_while_frozen=True,
                        sysfs_final=2048,
                        hw_register_final=0,
                        backlight_black_screen_bug=True,
                        window_fb_visible=True,
                        window_tap=["down", "up"],
                    ),
                    "with_backlight_watch": _sleep_cycle(
                        5,
                        profile_calls_while_frozen=2,
                        profile_stalled_while_frozen=True,
                        sysfs_final=2048,
                        hw_register_final=2048,
                        backlight_black_screen_bug=False,
                        window_fb_visible=True,
                        window_tap=["down", "up"],
                    ),
                },
                "stuck_dpms_off": {
                    "dpms_after_pre": "Off",
                    "dpms_after_post": "Off",
                    "dpms_on_calls": 1,
                    "inhibitor_acquired_count": 2,
                    "inhibitor_reacquired_while_dpms_off": True,
                    "emitted_warning_on_stuck_off": False,
                },
                "late_switch_6_5s": {"timeout_arg": 5, "watcher_timed_out": True},
                "missing_touch_input": {"exit": 0, "touch": ["tp-suspend-off"], "warning": False},
            },
            "patched": {
                "patch_status": ["APPLIED_OK", "TESTS_OK"],
                "tablet_test_lines": patches["sleep-wake"]["tablet_test_lines"],
                "systemd": "263",
                "can_suspend": "yes",
                "awake": AWAKE,
                "cycles": {
                    "without_backlight_watch": _sleep_cycle(
                        5,
                        profile_calls_while_frozen=1,
                        profile_calls_after_dpms_on=1,
                        profile_stalled_while_frozen=False,
                        sysfs_final=2048,
                        hw_register_final=2048,
                        backlight_black_screen_bug=False,
                        backlight_nudge_writes=[2049, 2048],
                        window_fb_visible=True,
                        window_tap=["down", "up"],
                    ),
                    "with_backlight_watch": _sleep_cycle(
                        5,
                        profile_calls_while_frozen=1,
                        profile_calls_after_dpms_on=1,
                        profile_stalled_while_frozen=False,
                        sysfs_final=2048,
                        hw_register_final=2048,
                        backlight_black_screen_bug=False,
                        window_fb_visible=True,
                        window_tap=["down", "up"],
                    ),
                },
                "stuck_dpms_off": {
                    "dpms_after_pre": "Off",
                    "dpms_after_post": "Off",
                    "dpms_on_calls": 3,
                    "inhibitor_acquired_count": 2,
                    "emitted_warning_on_stuck_off": True,
                },
                "late_switch_6_5s": {"timeout_arg": 12, "exit": 0, "touch": ["tp-suspend-off"]},
                "missing_touch_input": {"exit": 0, "touch": ["tp-suspend-off"], "warning": True},
            },
            "sw_lid": {
                "default_udev_tagged_hall": True,
                "logind_watching_hall": True,
                "autorotate_pre": {
                    "initial_mode": "keyboard-locked",
                    "initial_transform": 0,
                    "tablet_mode": "auto",
                    "bridge_running": True,
                    "display_transform": 1,
                    "input_transform": 0,
                    "hypr_transform": 1,
                },
                "cycle": dict(
                    sleep(5),
                    trigger="SW_LID=1",
                    frame0_visible=True,
                    frame0_tap=["down", "up"],
                    frame1_visible=True,
                    frame1_tap=["down", "up"],
                    window_exit=0,
                ),
                "autorotate_post": {
                    "alive_after_s2idle": True,
                    "post_wake_transform": 0,
                    "hypr_transform": 0,
                    "relocked_mode": "keyboard-locked",
                    "bridge_running_after_relock": False,
                },
            },
            "venus_crash": {
                "during_awake": {
                    "old_frame0_visible": True,
                    "server_kill_exit": -9,
                    "old_alive_after_restart": False,
                    "old_exit": -6,
                    "old_frame1_visible": False,
                    "hyprland_alive": True,
                    "restarted_server_alive": True,
                    "new_window_visible": [True, True],
                    "new_window_exit": 0,
                },
                "during_s2idle": {
                    "sleep_success": 1,
                    "rtc_woke_guest": True,
                    "old_frame0_visible": True,
                    "server_kill_exit": -9,
                    "old_alive_after_unlock": False,
                    "old_exit": -13,
                    "old_frame1_visible": False,
                    "restarted_server_alive": True,
                    "new_window_visible": [True, True],
                    "new_window_taps": [["down", "up"], ["down", "up"]],
                    "new_window_exit": 0,
                },
            },
            "verify_kit": {
                "patch_status": ["APPLIED_OK", "TESTS_OK"],
                "tablet_test_lines": patches["sleep-wake"]["tablet_test_lines"],
                "venus_service": {
                    "before_desktop": True,
                    "exec_start_pre_rm": True,
                    "exec_start_post_wait": True,
                    "stale_file_removed": True,
                    "waited_for_delayed_socket": True,
                    "socket_ready_on_start_return": True,
                    "active_state": "active",
                    "sub_state": "running",
                    "n_restarts": 0,
                },
                "collector": {
                    "exit_code": 0,
                    "stderr_empty": True,
                    "schema": "yingtian-collect-summary/v1",
                    "venus_socket_exists": True,
                    "venus_socket_is_socket": True,
                    "venus_socket_mode": "0o770",
                    "raw_ipv4_found": False,
                    "raw_mac_found": False,
                },
            },
        },
    }


def _peripherals():
    patches = FOLLOWUP["patches"]
    cond = ["ActiveState=inactive", "SubState=dead", "ConditionResult=no"]
    return {
        "patches": [patches["sleep-wake"]["file"], patches["peripherals"]["file"]],
        "phases": {
            "unpatched": {
                "mtk_uart_boot_race": {
                    "uart_started_before_modules_done": True,
                    "wmt_regular_seen_by_modules": True,
                    "wmtWifi_exists_after_race": True,
                    "wmtWifi_became_regular_file": True,
                    "wmtWifi_regular_content": "1",
                    "char_device_missing_logged": False,
                },
                "bt_bridge_eof_and_backpressure": {
                    "eof_spin": {
                        "exited_on_eof": False,
                        "exit_code": 0,
                        "spin_loop_detected": True,
                        "stderr_has_eof": False,
                    },
                    "backpressure": {
                        "exit_code": 0,
                        "filler_bytes": 180224,
                        "received_len": 0,
                        "received_exact": False,
                        "write_err_logged": True,
                    },
                    "sigterm_during_wait": {"exited_within_1s": True, "exit_code": -15},
                },
                "usb_gadget_persistence_and_pmic_udev": {
                    "installer_enables_usb_gadget": False,
                    "installer_starts_usb_gadget": False,
                    "installer_reloads_udev": False,
                    "installer_triggers_i2c_udev": False,
                    "enable_systemctl_calls": ["start loa-usb-gadget.service"],
                    "enable_calls_systemctl_enable": False,
                    "enable_order_start_before_enable": False,
                    "condition_without_flag": cond,
                },
                "autorotate_uid1001_and_frozen": {
                    "user_1000_exists": False,
                    "initial_transform": 0,
                    "final_transform": 0,
                    "hypr_connected": False,
                    "state_display_transform": 1,
                    "unfrozen_apply_ok": False,
                    "frozen_apply_returned": False,
                    "on_hypr_event_kept_sock_on_eagain": False,
                },
                "osk_sticky_and_toggle_race": {
                    "supervisor_start_attempts": 1,
                    "supervisor_osk_active": False,
                    "supervisor_exit_code": 0,
                    "toggle_exit_code": 0,
                    "toggle_set_visible_calls": 1,
                    "toggle_set_visible_succeeded": False,
                },
                "wifi_post_sleep_ps_and_touch_replug": {
                    "iw_ps_calls_during_post": [],
                    "dispatcher_exists": False,
                    "iw_ps_calls_on_nm_up": [],
                    "touch_replug_dispatched": True,
                    "touch_gestures_exit_code": 0,
                    "import_vendor_ext4_noload": False,
                },
            },
            "patched": {
                "patch_status": ["SLEEP_APPLIED_OK", "PERIPH_APPLIED_OK", "TESTS_OK"],
                "tablet_test_lines": patches["peripherals"]["tablet_test_lines"],
                "mtk_uart_boot_race": {
                    "uart_started_before_modules_done": False,
                    "wmt_regular_seen_by_modules": False,
                    "wmtWifi_exists_after_race": False,
                    "wmtWifi_became_regular_file": False,
                    "wmtWifi_regular_content": None,
                    "char_device_missing_logged": True,
                    "valid_chardev_subtest": {"start_succeeded": True, "wrote_1": True},
                },
                "bt_bridge_eof_and_backpressure": {
                    "eof_spin": {
                        "exited_on_eof": True,
                        "exit_code": 1,
                        "spin_loop_detected": False,
                        "select_calls": 1,
                        "stderr_has_eof": True,
                    },
                    "backpressure": {
                        "exit_code": 0,
                        "filler_bytes": 180224,
                        "received_len": 259,
                        "received_exact": True,
                        "write_err_logged": False,
                    },
                    "sigterm_during_wait": {"exited_within_1s": True, "exit_code": 0},
                },
                "usb_gadget_persistence_and_pmic_udev": {
                    "installer_enables_usb_gadget": True,
                    "installer_starts_usb_gadget": False,
                    "installer_reloads_udev": True,
                    "installer_triggers_i2c_udev": True,
                    "enable_systemctl_calls": [
                        "start loa-usb-gadget.service",
                        "enable loa-usb-gadget.service",
                    ],
                    "enable_calls_systemctl_enable": True,
                    "enable_order_start_before_enable": True,
                    "condition_without_flag": cond,
                },
                "autorotate_uid1001_and_frozen": {
                    "user_1000_exists": False,
                    "initial_transform": 0,
                    "final_transform": 1,
                    "hypr_connected": True,
                    "state_display_transform": 1,
                    "unfrozen_apply_ok": True,
                    "frozen_apply_returned": False,
                    "on_hypr_event_kept_sock_on_eagain": True,
                },
                "osk_sticky_and_toggle_race": {
                    "supervisor_start_attempts": 2,
                    "supervisor_osk_active": True,
                    "supervisor_exit_code": 0,
                    "toggle_exit_code": 0,
                    "toggle_set_visible_calls": 4,
                    "toggle_set_visible_succeeded": True,
                },
                "wifi_post_sleep_ps_and_touch_replug": {
                    "iw_ps_calls_during_post": [],
                    "dispatcher_exists": True,
                    "iw_ps_calls_on_nm_up": ["dev wlan0 set power_save off"],
                    "touch_replug_dispatched": True,
                    "touch_gestures_exit_code": 0,
                    "import_vendor_ext4_noload": True,
                },
            },
        },
    }


def _venus_repro():
    booted_sw = {
        "booted": True,
        "vtest_command_id_error": False,
        "import_blob_error": False,
        "create_blob_error": False,
        "drm_prime_error": True,
        "init_mgpu_count": 0,
        "grim_ok": False,
        "grim_bytes": 0,
    }
    return {
        "omarchy_pkgs_commit": OMARCHY_PKGS_COMMIT,
        "phases": {
            "wsi_deep": {
                "vulkan": REMOTE_DEVICE,
                "probes": {
                    "stock_lvp_vk_wsi": {"exit": 0, "present_rc": 0, "wl_error": 0, "wl_error2": 0},
                    "stock_arch_venus_vk_wsi": {"exit": 20, "present_rc": 0, "wl_error": 0, "wl_error2": 22},
                    "omarchy_venus_vk_wsi": {"exit": 20, "present_rc": 0, "wl_error": 0, "wl_error2": 22},
                    "stock_arch_zink_default": {"exit": -9},
                    "omarchy_zink_default": {"exit": -6},
                    "omarchy_zink_sw_control": {"exit": 0},
                },
                "server_alive_end": True,
            },
            "virgl_repro": {
                "virglrenderer_android": {
                    "size_bytes": 2854936,
                    "official_size_bytes": 2854936,
                    "size_delta_bytes": 0,
                    "byte_identical": False,
                    "built_sha256": "83214faaf1c305502a61fa3e42b2032a4fbfb479253578f1491cab09bda8e156",
                    "official_sha256": "ab2be5354c4b18e6072211468ae9c1f1a726d02d7cb7ec3b16c27719f283f7b",
                    "interpreter": "/system/bin/bootstrap/linker64",
                    "same_interpreter": True,
                    "dt_needed": ["liblog.so", "libdl.so", "libc.so"],
                    "same_dt_needed": True,
                    "has_glibc_dep": False,
                    "pt_load_align_max": 16384,
                    "same_pt_load_align_max": True,
                    "built_clang": "23.1.7",
                    "official_clang": "23.1.5",
                    "has_viruaisor_str": True,
                    "has_import_blob_str": True,
                    "has_vcmd_cmd_err_str": True,
                },
                "virglrenderer_linux_opcode39": {
                    "size_bytes": 149384,
                    "sha256": "3a3d5db25e623402b47c7c0ae33a6c8f23a23f5a3d1b7558260964e9c2451f54",
                    "interpreter": "/lib/ld-linux-aarch64.so.1",
                    "has_glibc_dep": True,
                    "help_has_venus": True,
                    "has_import_blob_str": True,
                },
            },
            "compositor_unpatched": {
                "server": "linux-virglrenderer-1.3.0-2",
                "booted": False,
                "exit_code": 134,
                "vtest_command_id_error": True,
                "drm_prime_error": True,
                "init_mgpu_count": 0,
                "drm0_retry_booted": False,
                "drm0_retry_exit": 134,
            },
            "compositor_opcode39": {
                "server": "linux-virglrenderer-07a5bc398d-opcode39",
                "attempts": {
                    "venus_exact_sw_env": dict(booted_sw),
                    "venus_exact_sw_env_card0": dict(booted_sw),
                    "venus_no_sw_override": {
                        "booted": False,
                        "exit_code": 134,
                        "vtest_command_id_error": False,
                        "import_blob_error": False,
                        "create_blob_error": False,
                        "drm_prime_error": False,
                        "init_mgpu_count": 0,
                    },
                },
                "wsi_probes_on_llvmpipe_hypr": {
                    "omarchy_venus_pure_vk": {
                        "exit": 20,
                        "vtest_command_id_error": False,
                        "import_blob_error": False,
                        "create_blob_error": False,
                    },
                    "omarchy_zink_default": {
                        "exit": -6,
                        "vtest_command_id_error": False,
                        "import_blob_error": False,
                        "create_blob_error": True,
                    },
                    "omarchy_zink_norp": {
                        "exit": -6,
                        "vtest_command_id_error": False,
                        "import_blob_error": False,
                        "create_blob_error": True,
                    },
                    "omarchy_zink_sw_control": {
                        "exit": 0,
                        "vtest_command_id_error": False,
                        "import_blob_error": False,
                        "create_blob_error": False,
                    },
                },
                "server_alive_end": True,
            },
        },
    }


def _ota_hardening():
    patches = FOLLOWUP["patches"]
    return {
        "patches": [
            patches["sleep-wake"]["file"],
            patches["peripherals"]["file"],
            patches["ota-hardening"]["file"],
        ],
        "phases": {
            "unpatched": {
                "cold_boot_slot_a": {
                    "exit_code": 0,
                    "nvdata_blockdev_getro": "1",
                    "nvdata_wifi_present": True,
                    "imported_test_mod": "KO_V1",
                    "imported_sys_mod": "SYS_V1",
                    "ignored_16k_excluded": True,
                    "imported_wifi_fw": "FW_V1",
                    "marker": "6.18.21-k1",
                },
                "dirty_journal_vendor_b": {
                    "unpatched_exit_code": 32,
                    "unpatched_vendor_b_mounted": False,
                    "noload_exit_code": 0,
                    "noload_vendor_b_mounted": True,
                },
                "ota_same_kernel_slot_b": {
                    "android_vendor_dlkm_ko": "KO_V2",
                    "imported_k1_ko": "KO_V1",
                    "ota_same_kernel_stale_ko": True,
                },
                "ota_new_kernel_slot_b": {
                    "exit_code": 0,
                    "android_vendor_fw": "FW_V2",
                    "imported_k2_ko": "KO_V2",
                    "imported_wifi_fw_after_k2": "FW_V1",
                    "marker": "6.18.22-k2",
                    "ota_new_kernel_stale_firmware": True,
                },
                "lpmap": {
                    "oob_md_slots_1_rc": 0,
                    "missing_slot_bounds_check": True,
                    "corrupt_primary_with_valid_backup_rc": 1,
                    "lacks_backup_metadata_fallback": True,
                },
            },
            "patched": {
                "patch_status": ["SLEEP_APPLIED_OK", "PERIPH_APPLIED_OK", "OTA_APPLIED_OK", "TESTS_OK"],
                "tablet_test_lines": patches["ota-hardening"]["tablet_test_lines"],
                "cold_boot_slot_a": {
                    "exit_code": 0,
                    "wifi_fw": "FW_V1",
                    "arch_owned_fw": "ARCH_ORIG",
                    "marker": "6.18.21-k1",
                    "meta_starts_with_a": True,
                    "manifest": ["odm.bin", "wifi.bin"],
                    "manifest_has_wifi_only": True,
                },
                "dirty_journal_vendor_b": {
                    "exit_code": 0,
                    "vendor_b_mounted": True,
                },
                "ota_same_kernel_slot_b": {
                    "imported_k1_ko": "KO_V2",
                    "removed_ko_pruned": True,
                    "imported_wifi_fw": "FW_V2",
                    "arch_owned_fw": "ARCH_ORIG",
                    "ota_same_kernel_stale_ko": False,
                    "ota_same_kernel_stale_fw": False,
                    "arch_owned_preserved": True,
                },
                "ota_new_kernel_slot_b": {
                    "exit_code": 0,
                    "imported_k2_ko": "KO_V2",
                    "imported_wifi_fw": "FW_V2",
                    "arch_owned_fw": "ARCH_ORIG",
                    "marker": "6.18.22-k2",
                    "ota_new_kernel_stale_firmware": False,
                    "arch_owned_preserved": True,
                },
                "idempotent_repeat": {
                    "exit_code": 0,
                    "idempotent_skip": True,
                },
                "lpmap": {
                    "oob_md_slots_1_rc": 1,
                    "slot_bounds_enforced": True,
                    "backup_meta_rc": 0,
                    "backup_metadata_fallback_worked": True,
                    "backup_geom_rc": 0,
                    "backup_geometry_fallback_worked": True,
                },
            },
        },
    }


def _xnulinux_618():
    return {
        "xnulinux_commit": "e1aacf6ce3018139ac3457b0e540056818fd3af1",
        "micode_commit": "b0fd01e5735d1c276e360a7b68480d9f4309d43c",
        "phases": {
            "fki_va48_build": {
                "kernel_release": "6.18.71-yingtian-lab-fki",
                "gcc": "16.1.1",
                "archive_bytes": 10260480,
                "archive_sha256": "b26336094dbf0dfb9714a2ccbbea3df14feeb159085a62850a3b71f25b6b40d9",
                "image_sha256": "f4edd6438a133aa725318b948c7d05eede1bf1a548e96eac629132534d6f403d",
                "fki_build_rc": 0,
                "iface_build_rc": 0,
                "hostcall_build_rc": 0,
                "helpers_build_rc": 0,
                "chan_test_rc": 0,
                "chan_test_mode": "asan+ubsan",
                "window_test_rc": 0,
                "window_test_mode": "asan+ubsan",
                "va_bits": 48,
                "pagesize": 4096,
                "zone_device": True,
            },
            "fki_va48_runtime": {
                "uname_r": "6.18.71-yingtian-lab-fki",
                "pagesize": 4096,
                "archive_bytes": 30720,
                "archive_sha256": "b2eb8111371dd0fd503eb6a1693e3221847e0a86c4f0e229a0d8722c09f94e9a",
                "has_paca": True,
                "has_pacg": True,
                "carve_base_hex": "0x140000000",
                "carve_mb": 256,
                "initial_insmod_rc": 0,
                "iface_pass": 20,
                "iface_total": 20,
                "carve_overlap_refused_errno": -16,
                "hostcall_pass": 9,
                "hostcall_total": 9,
                "undef_ok": True,
            },
            "va39_negative_control": {
                "kernel_release": "6.18.71-yingtian-lab-fki-va39",
                "va_bits": 39,
                "pgtable_levels": 3,
                "build_archive_bytes": 9748480,
                "build_archive_sha256": "4cfc638a38df2b0e0d87903fec1eb5c702d36621f5eedf46c4b3e63b3d89fae1",
                "image_sha256": "fc3a3bd4ba1026c3b7ad2c19cd1131ce391101ea88c397ab65c674ab7db8b5d5",
                "fki_build_rc": 0,
                "insmod_fki_rc": 0,
                "ifacetest_mem_enter_fault_ok": True,
                "fki_arch_init_checks_t1sz": False,
                "runtime_archive_sha256": "ea5368070c219886d92f51504eca6cedf0ad9c02526a15752578504d665a4bf6",
                "winprobe_archive_sha256": "7c2f7fa7b64c867f474f5bffcb47850f8a4b3c11ac338643302e9ead584f67c0",
                "fki_window_l1_errno": -95,
                "fki_window_l1_message_matched": True,
                "io_errors_vd": 0,
            },
            "xnu_ko_618": {
                "kernel_release": "6.18.71-yingtian-lab-fki",
                "build_archive_bytes": 122880,
                "build_archive_sha256": "4f8c5127999d155aefa9a2e93d9b0fdbf950054a527fefb0a60a887e95f14c71",
                "xnu_build_rc": 0,
                "xnu_ko_bytes": 105048,
                "xnu_ko_sha256": "67a940510fa832d8645b3426574eb54ffe99fbd99aecfa3152ba6776e7e94e1a",
                "kotest_rc": 0,
                "kotest_mode": "asan+ubsan",
                "kotest_passed_cases": 85,
                "kotest_archive_sha256": "8454acb7ac8ab86b527ae751056b2f393c18c243e434e5f213b149d2a72ee0db",
                "runtime_archive_sha256": "4381c02b98ce899e84721090afb8ebe1dc632c1790e95277c736216dfc081e0c",
                "insmod_fki_rc": 0,
                "insmod_xnu_no_image_errno_dmesg": -2,
                "oops_or_bug_count": 0,
                "rmmod_fki_rc": 0,
                "io_errors_vd": 0,
            },
            "micode_nvhe_audit": {
                "xring_smmuv3_pkvm_guard_count": 26,
                "xring_smmuv3_unguarded_el2_calls": 0,
                "xring_io_pgtable_unguarded_el2_calls": 0,
                "xring_pkvm_smmu_nvhe_noop": True,
                "dpu_veu_smmu_hardcoded_in_build_ddk": True,
                "dpu_smmu_has_non_smmu_fallback": True,
                "mali_pm_direct_el2_hvc_found": False,
                "va_bits_hardcoding_found_in_mali_or_mitee": False,
            },
        },
    }


def _unified_virgl():
    vu = FOLLOWUP["virglrenderer_unified"]
    booted_sw = {
        "booted": True,
        "vtest_command_id_error": False,
        "import_blob_error": False,
        "create_blob_error": False,
        "drm_prime_error": True,
        "grim_ok": False,
        "grim_bytes": 0,
    }
    return {
        "xnulinux_commit": vu["xnulinux_commit"],
        "virglrenderer_commit": vu["virglrenderer_commit"],
        "venus_protocol_tag": vu["venus_protocol_tag"],
        "phases": {
            "sources": {
                "virglrenderer_bytes": 1084936,
                "virglrenderer_sha256": "28da94326eb37150971a958046658ac8675eeb7cdf9fb270f8c0a235639ba8c0",
                "venus_protocol_bytes": 563775,
                "venus_protocol_sha256": "c5a362ca28e0a35042db1baeadaf9183500b216841e49d72714b80bae50b4445",
            },
            "patch_matrix": {
                "0001_tombstone_rc": 0,
                "0001_tombstone_sha256": "eaf27d55ef8383225d4910c8e9d820ecea92dc668353386628cd39c57ea7fe90",
                "0002_shm_host_ptr_rc": 0,
                "0002_shm_host_ptr_sha256": "4554508c9117199734902a3431e75a053640a8f3015d212c234ec21f",
                "0002_on_07a5bc398d_rc": 1,
                "rebased_opcode39_rc": 0,
                "rebased_opcode39_bytes": vu["bytes"],
                "rebased_opcode39_sha256": vu["sha256"],
                "fuzz_level": 0,
            },
            "installed_artifacts": {
                "render_server_worker": "process",
                "meson_mode": "default_with_vrend",
                "reproducible_across_two_builds": True,
                "export_archive_sha256": "76be19aa5e6725cc87a81619fd60515bbdaba10ad45fa972f232f9f60e7f3bec",
                "libvirglrenderer_bytes": 2415912,
                "libvirglrenderer_sha256": "11ae306b4a2d20ce6bb4846385610a48c06d781fffe405c7d8961a47914bf2db",
                "libvirglrenderer_exports_import_blob": True,
                "libvirglrenderer_has_tombstone_and_ext_mem_host": True,
                "render_server_bytes": 1822768,
                "render_server_sha256": "8c4d79a80d98fc89f20b5c86031c3dd96a9639ada6c4621d05c59f46b186ce07",
                "render_server_has_tombstone_and_ext_mem_host": True,
                "test_server_bytes": 216576,
                "test_server_sha256": "8b222483e39b484e9b7c22146593f980ac33dcb4a66fa1ad518b772b0e6dbbe9",
                "test_server_has_import_blob_and_venus": True,
            },
            "xnudrmd_test_virgl": {
                "build_archive_sha256": "9d32a8b6ae82e8080fd47390631c579cac0163dbd562f656dd5e2cf7fba124fa",
                "xnudrmd_build_rc": 0,
                "xnudrmd_sha256": "c257bf6057a83d3bffbc893aabfe4aebde70e18e89a33a6a4220f8f8d91b79a8",
                "linked_libvirglrenderer": "/usr/local/lib/libvirglrenderer.so.1",
                "test_virgl_rc": 0,
                "vulkan_version": "Vulkan 1.4.370",
                "clients_255_ok": True,
                "rounds_6000_ok": True,
                "io_errors_vd": 0,
            },
            "hyprland_opcode39": {
                "archive_bytes": 460800,
                "archive_sha256": "fc960769d433027eb46e2ea1601c2f4d2feeeac550a64f758b56a10a44d79cb4",
                "installed_sha256_match_export": True,
                "linked_libvirglrenderer": "/usr/local/lib/libvirglrenderer.so.1",
                "attempts": {
                    "venus_exact_sw_env": dict(booted_sw),
                    "venus_exact_sw_env_card0": dict(booted_sw),
                    "venus_no_sw_override": {
                        "booted": False,
                        "exit_code": 134,
                        "vtest_command_id_error": False,
                    },
                },
                "wsi_probes_on_llvmpipe_hypr": {
                    "omarchy_venus_pure_vk": {
                        "exit": 20,
                        "vtest_command_id_error": False,
                        "wl_error2": 22,
                    },
                    "omarchy_zink_default": {
                        "exit": -6,
                        "vtest_command_id_error": False,
                        "create_blob_error": True,
                    },
                    "omarchy_zink_norp": {
                        "exit": -6,
                        "vtest_command_id_error": False,
                        "create_blob_error": True,
                    },
                    "omarchy_zink_sw_control": {
                        "exit": 0,
                        "vtest_command_id_error": False,
                        "import_blob_error": False,
                        "create_blob_error": False,
                    },
                },
                "server_alive_end": True,
                "signals": [],
                "parity_with_07a5bc398d_opcode39": True,
                "io_errors_vd": 0,
            },
        },
    }


def check_followup(report, project):
    builders = {
        "sleep-ab": _sleep_ab,
        "peripherals": _peripherals,
        "venus-repro": _venus_repro,
        "ota-hardening": _ota_hardening,
        "xnulinux-618": _xnulinux_618,
        "unified-virgl": _unified_virgl,
    }
    if project not in builders:
        raise ValueError(project)
    expected = {
        "project": project,
        "target": "aarch64 virt",
        "base": CONFIG["omarchy"]["commit"],
    }
    expected.update(builders[project]())
    equal(project, report, expected)
