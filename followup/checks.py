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


def check_followup(report, project):
    builders = {
        "sleep-ab": _sleep_ab,
        "peripherals": _peripherals,
        "venus-repro": _venus_repro,
        "ota-hardening": _ota_hardening,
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
