"""Validate saved observations or a fresh full comparison. No network, Android SDK or VM needed."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from mobile import checks
from mobile.checks import equal

PIN = json.loads((HERE / "inputs.json").read_text())
SAVED = HERE / "results"
DIAGNOSTICS = ("software_no_capture", "software")


def check_desktop(desk, track):
    equal("combined", desk["combined"], checks.combined())
    equal("kernel wake", desk["witness"]["counter_delta"], {"fail": 0, "success": 2})
    equal("local", desk["local"]["visible"], [True, True])
    equal(
        "unmodified WSI",
        desk["default"],
        {
            "attach_error": True,
            "blob_error": True,
            "exit": -6,
            "renderer": checks.ZINK,
            "version": checks.OMARCHY_GL,
            "swaps": [0],
            "visible": [False],
        },
    )
    modes = desk["launch"]
    equal(
        "local launcher",
        modes["local"],
        {
            "socket": True,
            "query": True,
            "outputs": ["Virtual-1"],
            "config_errors": False,
            "swaps": [0, 1],
            "captured": [True, True],
            "capture_failed": False,
            "client_exit": 0,
            "exit": 0,
            "abort": False,
            "no_device": False,
            "drm_import_error": False,
            "keyboard_option_ignored": False,
        },
    )
    equal(
        "release launcher",
        modes["release"],
        {
            "socket": False,
            "query": False,
            "exit": 0,
            "abort": True,
            "no_device": True,
            "drm_import_error": False,
            "keyboard_option_ignored": False,
        },
    )
    if track == "stable":
        for name in DIAGNOSTICS:
            row = modes[name]
            equal(name + ".DRM import error", row["drm_import_error"], True)
            if row.get("captured") == [True, True]:
                raise AssertionError("Unexpectedly saw two frames on the unstable compositor path")
            if name.endswith("no_capture") and row.get("captured"):
                raise AssertionError("Capture was disabled")


def graphics(track, data):
    gpu = data["gpu"]
    equal("no socket", gpu["login_without_socket"], {})
    equal("with socket", gpu["login_with_socket"]["GALLIUM_DRIVER"], "zink")
    bad = {"exit": 2, "rendered": False, "failed_init": True, "no_physical_device": True}
    for name in ("boom", "dhh"):
        client = gpu[name]
        equal(name + ".device", client["vulkan"], checks.REMOTE_DEVICE)
        for key in ("with_cpu", "fresh_client"):
            equal(name + "." + key, client[key], checks.gl(checks.ZINK, True))
        for key in ("default", "disconnected"):
            equal(name + "." + key, client[key], bad)
    abi = gpu["linkage"]
    ok = {"driver_venus": True, "missing_symbols": [], "unresolved": [], "vulkan_exit": 0}
    if track == "stable":
        equal("old SONAME", abi["requires"], "libdisplay-info.so.3")
        equal("missing list", abi["original"]["unresolved"], ["libdisplay-info.so.3"])
        equal("unresolved symbol count", len(abi["original"]["missing_symbols"]), 13)
        for key in ("native_v3", "project_link"):
            equal(key, abi[key], ok)
        for key in ("link", "v4"):
            equal("display data", abi["metadata"][key], abi["metadata"]["v3"])
        equal("SDR and HDR", len(abi["metadata"]["v3"]), 2)
    else:
        equal("new SONAME", abi["requires"], "libdisplay-info.so.4")
        equal("no symlink", abi["original"], ok)
    check_desktop(data["desktop"], track)


def power(report):
    hall = report["hall"]
    equal("lid", hall["lid_suspend_delta"], 0)
    equal("suspend witness", hall["witness"]["suspend"], "none-recorded")
    equal("preserved blank", hall["previously_blank"]["brightness"], 0)
    equal(
        "no tuning nodes",
        report["absent_sysfs"],
        {"cli_exit": 0, "writes": 0, "persisted": "performance", "reported": "performance"},
    )
    equal(
        "no tuning guard",
        report["candidate"],
        {"cli_exit": 1, "restored": True, "persisted": "balanced", "reported": "balanced"},
    )
    equal(
        "cap write rejected",
        report["unwritable_cap"],
        {
            "exit": 0,
            "reported": "performance",
            "persisted": "performance",
            "gpu_min": 854400000,
            "gpu_max": 1248000000,
            "writes": 35,
        },
    )
    equal(
        "profile store rejected",
        report["unwritable_state"],
        {
            "exit": 0,
            "reported": "performance",
            "persisted": "balanced",
            "gpu_min": 854400000,
            "gpu_max": 1593600000,
            "writes": 36,
        },
    )
    games = report["games"]
    for name, cap, wifi, hz, nm in (
        ("power-saver", 518400000, "on", 60, "on"),
        ("balanced", 1248000000, "off", 120, "on"),
        ("performance", 1593600000, "off", 120, "off"),
    ):
        equal(name + ".max", report["boom"][name]["gpu_max"], cap)
        equal(name + ".ps", report["boom"][name]["wifi_ps"], wifi)
        equal(name + ".hz", report["dhh"][name]["refresh_request"], hz)
        equal(name + ".nm", report["dhh"][name]["wifi_ps"], nm)
        close, restore = hall[name]["closed"], hall[name]["opened"]
        equal(
            "closed",
            [close[k] for k in ("gpu_max", "brightness", "wake_requested", "bounce_guard", "saved")],
            [238740000, 0, 0, 0, name],
        )
        equal(
            "reopened",
            [restore[k] for k in ("gpu_max", "brightness", "saved", "persisted")],
            [cap, 1840, None, name],
        )
        for phase, flag, saved, limit in (
            ("after_open", "off", name, 238740000),
            ("explicit_sync", "on", None, cap),
        ):
            early = report["early_light"][name][phase]
            equal(
                "already lit",
                [early[k] for k in ("brightness", "screen_flag", "saved", "gpu_max")],
                [780, flag, saved, limit],
            )
        for mode in ("original", "foreground"):
            for case, code in (("0", 0), ("7", 7), ("signal", -15 if mode == "original" else 143)):
                test = games[mode][name][case]
                equal("exit", test["exit"], code)
                equal("boost", test["events"], ["on", "launch"] + (["off"] if mode == "foreground" else []))
                equal("restored", test["reapplied"], True)
                equal("off alone", test["explicit_off"] == test["before"], name == "balanced")
                if mode == "original":
                    equal("boosted", test["after"]["policy8"], "schedutil")
    for name, hold, restored in (("original", True, False), ("foreground", False, True), ("owner", True, True)):
        row = games["overlap"][name]
        equal("overlap", [row["started_boosted"], row["boost_held"], row["restored"]], [True, hold, restored])


def input_controls(stable):
    motion = stable["gestures"]
    for kind in ("calibrated_high", "calibrated_low", "missing_low", "missing_high"):
        for name in ("boom", "dhh", "followup", "candidate"):
            sample = motion[kind][name]
            equal("one or two fingers", sample["single_or_pair"], 0)
            equal("1 mm", sample["small"], 16 if kind == "missing_high" and name == "boom" else 0)
            equal("20 mm", sample["full"], 0 if kind == "missing_low" and name in ("dhh", "followup") else 16)
    equal(
        "read only",
        motion["access"]["panel_only"],
        {"available": ["panel"], "boom": [], "dhh": [], "followup": ["read"]},
    )
    accessories = stable["accessories"]
    for name in ("base", "boom", "dhh", "combined"):
        pad = accessories[name]["pad"]
        rules = name in ("dhh", "combined")
        equal("pointer", pad["single"]["moved"], name != "base")
        equal("scroll", pad["scroll"]["scrolled"], name != "base")
        equal("unexpected palm", pad["second_palm"]["scrolled"], rules)
        equal("other", pad["other"]["moved"], False)
        for code, data in accessories[name]["pen"].items():
            active = rules or code.endswith("_scaled")
            equal(
                "pen " + code,
                data,
                {
                    "x_resolution": 1212 if active else 0,
                    "accepted": active,
                    "tablet": active,
                    "down": active,
                    "up": active,
                    "light": active,
                    "hard": active,
                },
            )
    for case, row in accessories["activation"].items():
        value = 0 if case == "no_initial_index" else 1212
        equal("hwdb", [row["lookup"], row["hotplug"], row["after_change"]], [True, value, value])
        equal("hint", row["udev_hint"], [value == 1212])


def switches(stable):
    control = stable["switching"]
    for app in ("systemctl", "loginctl"):
        equal(
            "request only",
            control["suspend"][app],
            {"fixture_exit": 127, "suspend_delta": 0, "requested": "/usr/local/lib/o3-tablet/o3-do-suspend"},
        )
    for mode in ("supervisor", "candidate"):
        cases = control[mode]
        equal("supervisor cases", len(cases), 12)
        equal("nonzero exit", cases["session"]["exit42"], True)
        equal("crash recovery", cases["crash"]["watchdog_retried"], True)
        for unit in ("surfaceflinger", "vendor.hwcomposer-3", "zygote"):
            once = cases["once-" + unit]
            equal("persistent", cases[unit]["not_running"], [unit])
            equal("transient", once["not_running"], [] if mode == "candidate" else [unit])
            equal("sentinel", once["restored_marker"], mode == "supervisor")
            equal("retry", once["watchdog_retried"], mode == "candidate")
    net = stable["network"]
    equal("network failure", net["handoff"]["nm_connect_exit"], {"0": 0, "1": 0})
    equal("empty listing", net["handoff"]["clear"]["empty"]["ids_requested"], [100, 101, 102])
    equal("rule before", net["rules"]["release"]["numeric"]["add_attempts"], 1)
    equal("rule after", net["rules"]["candidate"]["numeric"]["add_attempts"], 0)


def comparison(data, index=True):
    equal(
        "source",
        [data["boom"], data["dhh"], data["followup"]],
        [PIN["commit"], checks.CONFIG["omarchy"]["commit"], checks.REFRESH["commit"]],
    )
    inventory = data["archive"]
    equal(
        "release",
        [
            inventory["files"],
            inventory["identical"],
            len(inventory["only_line_endings"]),
            inventory["helper_filenames"],
        ],
        [177, 141, 36, []],
    )
    for key in ("stable", "edge"):
        graphics(key, data["tracks"][key])
    stable = data["tracks"]["stable"]
    if index:
        equal("index", stable["index"], {"helpers": [], "packages": 541})
    equal("Linux build", len(stable["build_checks"]["targets"]), 8)
    power(stable["power"])
    input_controls(stable)
    switches(stable)


def android(result):
    equal("NDK source", result["commit"], PIN["commit"])
    equal("signature", result["release"], {"sha256": PIN["apk"]["sha256"], "v3_verified": True})
    for api in ("29", "37"):
        rows = result["native"]["apis"][api]
        equal("Android bridge count", len(rows), 8)
        equal(
            "tracked prebuilts",
            sorted(name for name, row in rows.items() if row["identical"] is not None),
            sorted(result["matched"]),
        )
        for row in rows.values():
            equal("Android ABI", row["target"], "AArch64 Bionic")
    equal("release bridge count", len(result["matched"]), 7)
    for name, row in result["matched"].items():
        equal(name + " runtime sections", row["differing_allocated_sections"], [])
        if set(row["differing_sections"]) - {".comment", ".symtab"}:
            raise AssertionError("Unexpected release mismatch " + name)
    expected = {
        "android-34-d8-30.0.3-javac8": set(),
        "android-34-d8-30.0.3": {"classes.dex"},
        "android-34-d8-34.0.0": {"classes.dex"},
        "android-37.0-d8-37.0.0": {"classes.dex", "resources.arsc", "AndroidManifest.xml"},
    }
    equal("builds", sorted(result["switcher"]), sorted(expected))
    for name, apk in result["switcher"].items():
        equal(
            name + " artifacts",
            [apk["installed"], apk["signed_by_lab"], apk["release_other_files"]],
            [False, False, []],
        )
        equal(
            "APK entries",
            sorted(apk["entries"]),
            ["AndroidManifest.xml", "classes.dex", "res/drawable/ic_omarchy.xml", "resources.arsc"],
        )
        for item, entry in apk["entries"].items():
            equal(name + " " + item, entry["identical"], item not in expected[name])


def emulator(result):
    equal("switcher digest", result["apk_sha256"], PIN["apk"]["sha256"])
    equal("AOSP ABI", result["device"]["abi"], "arm64-v8a")
    for phase in ("first", "after_tap"):
        equal("rejection", result[phase], {"guidance": True, "rejected": True, "retry_visible": True})
    equal(
        "Android shell",
        result["android_shell"],
        {
            "shell_uid": 2000,
            "syntax_exit": 0,
            "numeric_priority": True,
            "pref_priority": False,
            "physical_match_visible": False,
        },
    )


def saved():
    names = {"comparison.json", "avd.json", "build.json"}
    reports = {}
    for line in (SAVED / "SHA256SUMS").read_text().splitlines():
        expected, name = line.split("  ")
        if name not in names or name in reports:
            raise AssertionError("Unexpected result name")
        payload = (SAVED / name).read_bytes()
        equal(name + " checksum", hashlib.sha256(payload).hexdigest(), expected)
        reports[name] = json.loads(payload)
    equal("saved results", sorted(reports), sorted(names))
    return reports


def rerun(actual, reference):
    """Require exact controls. Accept only documented variance in the two extra launch diagnostics."""
    has_index = "index" in actual["tracks"]["stable"]
    comparison(actual, has_index)

    def fixed(data):
        obj = json.loads(json.dumps(data))
        stable = obj["tracks"]["stable"]
        if not has_index:
            stable.pop("index", None)
        for key in DIAGNOSTICS:
            del stable["desktop"]["launch"][key]
        return obj

    equal("new run", fixed(actual), fixed(reference))
    a = actual["tracks"]["stable"]["desktop"]["launch"]
    b = reference["tracks"]["stable"]["desktop"]["launch"]
    for key in DIAGNOSTICS:
        if a[key] != b[key]:
            print("VARIABLE", key, json.dumps(a[key], sort_keys=True))
    print("Matched both graphics builds and desktop tests. Optional index", "checked" if has_index else "omitted")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, help="fresh comparison.json from study.py --desktop")
    parser.add_argument("--build", type=Path, help="fresh build.json from the full toolchain matrix")
    parser.add_argument("--avd", type=Path, help="fresh avd.json from the AOSP retry test")
    args = parser.parse_args()
    data = saved()
    comparison(data["comparison.json"])
    android(data["build.json"])
    emulator(data["avd.json"])
    print("Verified archive, build, AOSP, graphics, lid, game, input, Wi-Fi and switch controls.")
    print("Expected failures include no physical GPU, no first frame on default WSI and failed restoration cases.")
    if args.run:
        rerun(json.loads(args.run.read_text()), data["comparison.json"])
    for path, name in ((args.build, "build.json"), (args.avd, "avd.json")):
        if path:
            equal(name, json.loads(path.read_text()), data[name])
            print("Matched", name)
    print("This is a software comparison. No retail hardware passed or failed.")


if __name__ == "__main__":
    main()
