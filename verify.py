"""Validate the measurements against explicit controls, offline."""
import argparse
import hashlib
import json
from pathlib import Path

import replay

ROOT = Path(__file__).resolve().parent
LOCK = json.loads((ROOT / "vm/inputs.lock.json").read_text())
VERSION = json.loads((ROOT / "kernel/inputs.json").read_text())["version"]
REFRESH = json.loads((ROOT / "third_party/omarchy/refresh.json").read_text())
TAGS = {
    "panel": ["touchscreen"], "near-product": ["touchscreen"], "same-id-usb": ["touchscreen"],
    "wrong-name": ["touchscreen"], "wrong-vendor": ["touchscreen"], "keyboard": ["keyboard"],
    "hybrid": ["keyboard", "touchscreen"], "combined-pen": ["tablet"],
    "pen-dead": ["tablet"], "pen-deaf": ["tablet"], "pen-deab": ["tablet"],
}
EXPECT = {"three-left": [2, 2], "four-right": [1, 1], "four-left": [2, 2], "three-right": [1, 2]}


def same(label, actual, expected):
    if type(actual) is not type(expected) or actual != expected:
        raise AssertionError(f"{label} expected {expected!r}, got {actual!r}")


def check_sources():
    folder = ROOT / "third_party/omarchy"
    patch = (folder / "26041.patch").read_bytes()
    same("patch", hashlib.sha256(patch).hexdigest(), LOCK["candidate"]["patch_sha256"])
    same("upstream parent", REFRESH["parent"], LOCK["candidate"]["commit"])
    update = (folder / "26044.patch").read_bytes()
    same("input refresh patch", hashlib.sha256(update).hexdigest(), REFRESH["patch_sha256"])
    name = "default/android/xiaomi-yingtian/usr/lib/loa/touch-gestures.py"
    same("candidate helper", replay.SHA["after"], LOCK["candidate"]["files"][name])
    for key, digest in replay.SHA.items():
        same(key, hashlib.sha256((folder / (key + ".py.txt")).read_bytes()).hexdigest(), digest)


def check_kernel_delta(delta):
    consoles = ("VT", "CONSOLE_TRANSLATIONS", "VT_CONSOLE", "VT_HW_CONSOLE_BINDING", "DUMMY_CONSOLE",
                "FRAMEBUFFER_CONSOLE", "FRAMEBUFFER_CONSOLE_DETECT_PRIMARY", "FONT_SUPPORT",
                "FONT_8x8", "FONT_8x16")
    expected = {"CONFIG_" + name: ["y", None] for name in consoles}
    expected["CONFIG_DUMMY_CONSOLE_COLUMNS"] = ["80", None]
    expected["CONFIG_DUMMY_CONSOLE_ROWS"] = ["25", None]
    expected["CONFIG_LOCALVERSION"] = ['"-yingtian-lab-virt"', '"-yingtian-lab-novt"']
    same("matching kernels apart from local name and VT dependencies", delta, expected)


def check_login(record, vt):
    suffix = "virt" if vt else "novt"
    same("kernel", record["kernel"], VERSION + "-yingtian-lab-" + suffix)
    same("tty1", record["tty1"], "yes" if vt else "no")
    same("owner controls", set(record["owner"]), {"plain", "pending", "wipe"})
    for key, unit in record["owner"].items():
        pending = key == "pending"
        ran = pending and vt
        failed = pending and not vt
        same(key, unit, {
            "StandardInput": "tty", "StandardOutput": "tty", "TTYPath": "/dev/tty1",
            "ConditionResult": "yes" if pending else "no", "Reached": "yes" if ran else "no",
            "ExecMainStatus": "208" if failed else "0", "Result": "exit-code" if failed else "success",
            "ActiveState": "failed" if failed else "active" if ran else "inactive",
            "SubState": "failed" if failed else "exited" if ran else "dead",
        })
    same("greetd controls", set(record["greetd"]), {"reset", "existing"})
    for role, greeter in record["greetd"].items():
        # A zero exit without a marker means the greeter never ran in this build.
        expected = {"status": "0", "reached": "no", "vt1": True, "tty_missing": True}
        if vt:
            expected.update(status="124", reached="yes", tty_missing=False,
                            identity="greeter", terminal="/dev/tty1")
        same("greetd " + role, greeter, expected)
    same("seat controls", record["seat"], {
        "socket": "root:seat 770", "unit": "disabled",
        "video": {"connected": "no", "status": "2"},
        "member": {"connected": "yes", "enabled": "yes", "status": "0"},
    })


def check_stage(record, stage, phase):
    live = phase in ("liveold", "livenew")
    active = phase != "baseline" and stage != "before" and not (phase == "liveold" and stage == "registered")
    same("device controls", set(record["nodes"]), set(TAGS))
    for name, tags in TAGS.items():
        rights = ["omarchy-touch", "0o640"] if active and name == "panel" else ["input", "0o660"]
        same(stage + " " + name, record["nodes"][name], [0, *rights, *tags])
    roles = {"control"} if stage == "before" else {"control", "existing", "prior-groups" if live else "provisioned"}
    if phase == "isolated" and stage != "before":
        roles = {"reader", "control", "existing"}
    same(stage + " accounts", set(record["users"]), roles)
    for role, row in record["users"].items():
        allowed = active and (role == "reader" if phase == "isolated" else role in ("existing", "provisioned"))
        label = stage + " " + role
        same(label + " writable filter", row["default_list"], False)
        same(label + " read filter", row["read_list"], allowed)
        same(label + " trackers", row["trackers"], ["panel"] if allowed else [])
        if live and role in ("existing", "prior-groups"):
            same(label + " metadata agrees with opens", row["metadata"], {
                "tty1": False, "seat_socket": False, "matched": 1, "excluded": 3, "unknown": 0,
                "readable": int(allowed), "writable": 0,
            })
        same(label + " access", set(row["access"]), set(TAGS))
        for name, access in row["access"].items():
            same(label + " " + name, access, ["read"] if allowed and name == "panel" else [])


def check_desktop(record, gestures, plugin=False, isolated=False):
    same("Hyprland", record["hyprland"], "0.57.2")
    same("Hyprland build", record["hyprland_commit"], "11cbc6c577b84ffb1edf4df3fc5b6128c3ae6947")
    same("config errors", record["config_errors"], False)
    if plugin:
        same("recorded exit status is an integer", type(record["exit"]) is int, True)
        if record["exit"] not in (0, 139):
            raise AssertionError(f"Unexpected plugin shutdown status {record['exit']}")
    else:
        same("Hyprland exit", record["exit"], 0)
    initial = ["start 1 1", "single 1 1", "pair 1 1"]
    final = ["move 2 2", "switch 1 2"] if gestures else ["move 1 1", "switch 1 1"]
    if isolated:
        final.append("stopped 1 2")
    same("workspace and window", record["actions"], initial + final)
    if gestures:
        sequence = [(t, k, v) for t in range(4) for k, v in EXPECT.items()]
        same("number of rotations and swipes", len(record["rotations"]), len(sequence))
        for turn, (t, key, expected) in zip(record["rotations"], sequence):
            same("rotation", turn["transform"], t)
            same("swipe", turn["swipe"], key)
            same("expected workspace pair", turn["expected"], expected)
            same(f"transform {t} {key}", [turn["desktop"], turn["window"]], expected)


def check_touch(record, phase):
    live = phase in ("liveold", "livenew")
    refreshed = phase in ("refresh", "livenew", "isolated")
    stages = {"before", "after-change", "hotplug"}
    if live:
        same("live install left first-boot services alone", record["first_boot_started"], False)
        stages.add("registered")
    else:
        check_desktop(record, phase != "baseline", isolated=phase == "isolated")
    if phase == "isolated":
        same("reader codes", record["channel"], {
            "reader_ready": True, "dispatcher_ready": True, "eof": True,
            "codes": ["3", "2"] + ["1", "4", "3", "2"] * 4,
        })
        same("live reader fixture", record["first_boot_started"], False)
    if phase != "baseline":
        same("four changed files", record["verified_26041"], True)
    if refreshed:
        same("two refreshed files", record["verified_26044"], True)
    same("tablet assertions", record["tablet_tests"], 20 if refreshed else 18 if phase == "baseline" else 19)
    same("tablet skip/failure", record["skipped_or_failed"], False)
    same("udev controls", set(record["stages"]), stages)
    for stage, evidence in record["stages"].items():
        check_stage(evidence, stage, phase)


def check_bridge(row):
    # These last two controls are expected limitations on virtio + llvmpipe.
    # A successful nested presentation is a changed result worth investigating.
    expected = {
        "tty1": False, "no_extra_groups": True, "raw_input": False, "seat": False,
        "empty": False, "visible": True, "cleared": True, "touch": True, "dmabuf": True,
        "submitted": True, "cancelled": 0, "contacts": [1, 2, 3, 4],
    }
    for label in ("isolated", "render"):
        expected[label] = {"connected": True, "submitted": True, "visible": False,
                           "wl_touch": False, "contacts": [], "allocation_denied": True}
    same("Wayland presentation controls", row, expected)


def check_report(report, project):
    same("experiment", report["project"], project)
    same("machine", report["target"], "aarch64 virt")
    same("Omarchy base", report["base"], LOCK["omarchy"]["commit"])
    cases = report["phases"]
    if project == "firstboot":
        check_kernel_delta(report["kernel_delta"])
        same("first-boot guests", set(cases), {"novt", "vt"})
        check_login(cases["novt"], False)
        check_login(cases["vt"], True)
    elif project == "plugin":
        same("plugin guests", set(cases), {"plugin", "unbound"})
        for name, guest in cases.items():
            same("Hyprgrass build", guest["modules"], {"hyprgrass": "v0.8.2"})
            same("disabled helper", guest["controls"], {"panel_access": "denied", "helper": "absent"})
            check_desktop(guest, name == "plugin", plugin=True)
    elif project == "bridge":
        same("Wayland guest", set(cases), {"bridge"})
        check_bridge(cases["bridge"])
    elif project in ("touch", "live", "isolated"):
        same("Omarchy candidate", report["candidate"], LOCK["candidate"]["commit"])
        same("Omarchy refresh", report["refresh"], REFRESH["commit"])
        phases = {"liveold", "livenew"} if project == "live" else {"baseline", "devices", "refresh"}
        if project == "isolated":
            phases = {"isolated"}
        same(project + " guests", set(cases), phases)
        for phase, guest in cases.items():
            check_touch(guest, phase)
    else:
        raise ValueError(project)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=ROOT / "evidence")
    args = parser.parse_args()
    check_sources()
    print("PASS  pinned source snapshots and patch match their hashes")
    for name in ("firstboot", "touch", "live", "bridge", "isolated", "plugin"):
        path = args.folder / (name + ".json")
        if name == "plugin" and not path.exists() and args.folder != ROOT / "evidence":
            print("SKIP  optional Hyprgrass experiment absent")
            continue
        report = json.loads(path.read_text())
        check_report(report, name)
        if name == "plugin":
            exits = {key: row["exit"] for key, row in report["phases"].items()}
            if any(exits.values()):
                print("KNOWN FAILURE  plugin gestures matched but Hyprland exited abnormally", exits)
                continue
        print("PASS ", name, "measurements match the expected controls")
    print("Checked existing reports only. Use vm/experiment.py to produce new ones.")


if __name__ == "__main__":
    main()
