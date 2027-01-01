"""Check the saved, redacted deployment evidence or a fresh set of emulator runs."""

import argparse
import hashlib
from pathlib import Path

from deploy import VERSION, assets, bundle, pack
from deploy.common import file_sha, json_text, read_json, require
from deploy.lab import release

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent / "evidence"
PROBES = ("shell", "python", "git", "nvim", "hyprland", "wifi_cli", "terminal", "edit_run_stage")


def exact(actual, expected, label):
    require(json_text(actual) == json_text(expected), label + " result differs from the measured snapshot")


def linux(result, full=True):
    raw = dict(result)
    inventory = raw.pop("base_inventory")
    exact(inventory, {"core": 0, "extras": 9, "platform": 0}, "offline inventory")
    userspace = raw.pop("userspace", None) if full else None
    exact(raw, bundle.LOCK, "pacman plan")
    require(
        bundle.LOCK["signature"]
        == {
            "valid": True,
            "wrong_input_rejected": True,
            "fingerprint": "68B3537F39A313B3E574D06777193F152BDBE6A6",
        },
        "missing base signature",
    )
    packages = bundle.inventory("packages")
    selected = {name.rsplit("-", 3)[0] for name in packages}
    require(
        len(selected) == len(packages) and all(set(group) <= selected for group in raw["names"].values()),
        "missing a requested package",
    )
    combined = raw["resolve"]["combined"]
    require(
        len(packages) == combined["count"] == 613
        and sum(r[0] for r in packages.values()) == combined["download_bytes"] == 1680178280,
        "unexpected package transaction",
    )
    if not full:
        return
    cpu = {
        "vulkan": {"state": "ok", "adapters": ["software"]},
        "gles": {
            "state": "verified",
            "renderer": "software",
            "pixels_per_frame": 6144,
            "mismatches": [0, 0, 0],
        },
    }
    unavailable = {
        "vulkan": {"state": "failed", "adapters": []},
        "gles": {"state": "initialize", "renderer": "unknown", "pixels_per_frame": 6144, "mismatches": []},
    }
    cpu["venus"] = unavailable["venus"] = {"state": "missing", "requires": 3, "available": [4]}
    graphics = {"cpu": {"exit": 0, "result": cpu}, "unavailable": {"exit": 3, "result": unavailable}}
    exact(
        userspace,
        {
            "verified": {"core": 98, "extra": 481, "omarchy": 34},
            "with_usr": 610,
            "metadata": 613,
            "hooks_run": False,
            "graphics": graphics,
            "loader": "missing-3",
            "probes": {k: {"exit": 0, "output": True} for k in PROBES},
        },
        "offline userspace",
    )
    return {
        "base_inventory": inventory,
        "userspace": userspace,
        "plan_sha256": file_sha(HERE.parent / "linux.lock.json"),
    }


def android(data, profile, title, page_bytes=4096):
    gpu = "host" if profile == "host" else "swiftshader"
    ram = 3072 if profile == "low-memory" else 8192
    expected_check = {
        "selected": title,
        "version": "27.2.1",
        "last_tap": "Start",
        "status": {"host": "draw", "swiftshader": "gpu-incomplete", "low-memory": "low-memory"}[profile],
        "download": "10.5 GB" if title == "iPadOS" else "13.7 GB",
        "space": None if ram == 3072 else ("39.5 GB" if title == "iPadOS" else "51.3 GB"),
    }
    expected = {
        "device": {
            "abi": "arm64-v8a",
            "api": "37.2",
            "variant": "userdebug",
            "renderer": gpu,
            "ram_mib": ram,
            "page_bytes": page_bytes,
        },
        "preflight": expected_check,
        "backup": {"files": 3, "bytes": 2097159, "roundtrip": True, "changed_copy_blocked": True},
        "portable_scan": True,
        "rescan": {
            "services": True,
            "after_install": ["idroid", "switcher"],
            "display": True,
            "wifi_switch": True,
            "battery": True,
        },
        "packages": {},
    }
    for key, screen in [("switcher", "switch-refused"), ("idroid", "welcome-with-both-choices")]:
        expected["packages"][key] = {
            "sha256": assets.CATALOG[key]["sha256"],
            "install": "verified",
            "retail_gate": True,
            "repeat_skipped": True,
            "replace_refused": True,
            "screen": screen,
        }
    exact(data, expected, "AOSP " + gpu)


def desktop(data, track):
    expected = {
        "track": track,
        "comparison_desktop_verified": True,
        "terminal": {
            "capabilities": 0,
            "uid": 65534,
            "no_tty": 2,
            "venus": {
                "exit": 3 if track == "stable" else 0,
                "result": {
                    "state": "different" if track == "stable" else "matched",
                    "requires": 3 if track == "stable" else 4,
                    "available": [4],
                },
            },
            "counter_delta": {"success": 2, "fail": 0},
            "initial_control": "none-recorded",
            "power_changed": [],
            "suspend": "recorded",
            "power_unknown": [
                "ddr_min",
                "gpu_max",
                "gpu_min",
                "gpu_policy",
                "gpu_top",
                "policy4",
                "policy8",
                "profile",
            ],
        },
    }
    exact(data, expected, "desktop " + track)


def verify(path):
    release.check(read_json(path / "idroid-release.json"))
    for profile in ("host", "swiftshader", "low-memory"):
        for title in ("macOS", "iPadOS"):
            for prefix, size in (("", 4096), ("16k-", 16384)):
                source = path / f"android-{prefix}{profile}-{title.lower()}.json"
                android(read_json(source), profile, title, size)
    for track in ("edge", "stable"):
        desktop(read_json(path / ("desktop-" + track + ".json")), track)
    report = read_json(path / "linux.json")
    actual = linux(dict(bundle.LOCK, base_inventory=report["base_inventory"], userspace=report["userspace"]))
    exact(report, actual, "Linux")
    tool = hashlib.sha256(pack.build()).hexdigest()
    require(
        (path / "portable.sha256").read_bytes() == (tool + "  yingtian.pyz\n").encode(),
        "zipapp digest mismatch",
    )
    print(
        f"Verified Yingtian {VERSION} · 12 Android trials, two QEMU desktop tracks, 613 packages, {len(PROBES)} user probes"
    )
    print("Portable SHA-256", tool)
    print("Emulators only. No retail boot, graphics acceleration or hardware suspend claim.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, default=EVIDENCE)
    verify(parser.parse_args().path)
