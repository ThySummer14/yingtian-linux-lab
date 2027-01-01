"""Synthetic hall, light and devfreq nodes with a real evdev loop and profile socket."""

import grp
import os
import re
import runpy
import subprocess
import time
from pathlib import Path

import game
import profiles
import witness
from clockcheck import count, guard, require, until
from common import BOOM, LOCAL, command, daemon, executable
from evdev import UInput
from evdev import ecodes as ev

SYS = Path("/run/o3-test/sys")
GPU = SYS / "class/devfreq/gpufreq_core"
BL = SYS / "class/backlight/panel0-backlight/brightness"
LOG = Path("/run/o3-logs/powerd.log")
SAVED = Path("/tmp/o3_saved_power_profile")
AS_USER = ["setpriv", "--reuid=droid", "--regid=982", "--init-groups"]
TOGGLE = LOCAL / "o3-screen-toggle"
CLI = LOCAL / "powerprofilesctl"
LID = Path("/tmp/o3_lid_closed")
SLEPT = Path("/tmp/o3_lid_slept")


def prepare():
    try:
        grp.getgrgid(982)
    except KeyError:
        command("groupadd", "-g", "982", "fixture")
    command("useradd", "-u", "1000", "-g", "982", "-M", "droid")
    LOG.parent.mkdir(exist_ok=True)
    for path in (BL.parent, GPU / "dynamic", GPU.parent / "gpufreq_top", SYS / "class/thermal/thermal_message"):
        path.mkdir(parents=True, exist_ok=True)
    for n in (0, 4, 8):
        (SYS / f"devices/system/cpu/cpufreq/policy{n}/xres").mkdir(parents=True)
    BL.write_text("1840")
    os.chown(BL, 1000, 982)
    for n in ("o3-lid-watch", "o3-screen-toggle", "omarchy-brightness-display"):
        script = (BOOM / n).read_text().replace("/sys/class/backlight/", str(SYS) + "/class/backlight/")
        executable(LOCAL / n, script)
    executable(LOCAL / "o3-powerd", (BOOM / "o3-powerd").read_text().replace("/sys/", str(SYS) + "/"))
    executable(CLI, (BOOM / CLI.name).read_text())
    executable(LOCAL / "iw", '#!/bin/bash\n[[ -d /run/o3-test/sys ]] || exit 1\necho "$*" > /run/o3-test/wifi\n')
    executable(LOCAL / "omarchy-shell", '#!/bin/bash\necho "$*" >> /tmp/requested-actions\n')


def state():
    return {
        "brightness": int(BL.read_text()),
        "visible_profile": command(*AS_USER, CLI, "get"),
        "persisted": Path("/var/lib/o3-power/profile").read_text().strip(),
        "saved": SAVED.read_text().strip() if SAVED.exists() else None,
        "gpu_max": int((GPU / "max_freq").read_text()),
    }


def apply(name):
    command(*AS_USER, CLI, "set", name)
    return {
        "gpu_min": int((GPU / "min_freq").read_text()),
        "gpu_max": int((GPU / "max_freq").read_text()),
        "poll_ms": int((GPU / "polling_interval").read_text()),
        "policy": int((GPU / "dynamic/policy_index").read_text()),
        "wifi_ps": Path("/run/o3-test/wifi").read_text().split()[-1],
        "hispeed": [
            int((SYS / f"devices/system/cpu/cpufreq/policy{n}/xres/hispeed_freq").read_text()) for n in (0, 4, 8)
        ],
    }


def hall():
    log = Path("/out/hall.log")
    start = count("success")
    first = witness.snapshot()
    result = {}
    with (
        UInput({ev.EV_SW: [ev.SW_LID, ev.SW_TABLET_MODE]}, name="xiaomi-hall") as panel,
        daemon(log, LOCAL / "o3-lid-watch") as watcher,
    ):

        def signal(value, code=ev.SW_LID):
            panel.write(ev.EV_SW, code, value)
            panel.syn()

        until(lambda: "initial lid_closed=False" in log.read_text() or watcher.poll() is not None)
        require(watcher.poll() is None, "No hall watcher")
        signal(1, ev.SW_TABLET_MODE)
        signal(1)
        signal(0)
        until(lambda: "SW_LID=0" in log.read_text())
        time.sleep(0.35)
        result["bounce"] = state()
        for profile in ("power-saver", "balanced", "performance"):
            command(*AS_USER, CLI, "set", profile)
            signal(1)
            until(lambda: SLEPT.exists())
            closed = state()
            # Even after the brief wake suppression interval, the cover should win.
            Path("/tmp/o3_screen_off_ts").write_text("1")
            command(*AS_USER, LOCAL / "omarchy-brightness-display", "on")
            closed["wake_requested"] = int(BL.read_text())
            BL.write_text("780")
            until(lambda: BL.read_text().strip() == "0")
            closed["bounce_guard"] = int(BL.read_text())
            signal(0)
            until(lambda: not SLEPT.exists() and not LID.exists())
            result[profile] = {"closed": closed, "opened": state()}
        command(*AS_USER, TOGGLE, "off")
        signal(1)
        until(lambda: "lid closed while screen already off" in log.read_text())
        signal(0)
        until(lambda: "leaving display unchanged" in log.read_text())
        result["previously_blank"] = state()
        command(*AS_USER, TOGGLE, "on")
        require(watcher.poll() is None, "Hall watcher stopped")
        result["lid_suspend_delta"] = count("success") - start
        result["witness"] = witness.compare(first, witness.snapshot())
        result["lock_requests"] = Path("/tmp/requested-actions").read_text().splitlines().count("-q lock lock")
    return result


def early_light():
    # Deterministically interleave a brightness change between the two handlers.
    # This tests the branch, not its timing or frequency on a physical tablet.
    api = runpy.run_path(str(LOCAL / "o3-lid-watch"))
    watcher = api["LidWatcher"]()
    results = {}
    try:
        for profile in ("power-saver", "balanced", "performance"):
            apply(profile)
            BL.write_text("1840")
            watcher.apply_transition(True)
            require(SLEPT.exists() and state()["brightness"] == 0, "No prior lid event")
            BL.write_text("780")
            watcher.apply_transition(False)
            require(not LID.exists() and not SLEPT.exists(), "Lid flags did not clear")
            after = state()
            after["screen_flag"] = Path("/tmp/o3_screen_state").read_text().strip()
            # Positive control: the release toggle has a dedicated already-lit branch.
            require(api["run_toggle"]("on") == 0, "Early-light sync failed")
            synced = state()
            synced["screen_flag"] = Path("/tmp/o3_screen_state").read_text().strip()
            results[profile] = {"after_open": after, "explicit_sync": synced}
    finally:
        watcher.sel.close()
    return results


def partial(target, log):
    # Block exactly one file write while leaving sibling nodes operational.
    apply("balanced")
    previous = target.with_name(target.name + ".old")
    target.rename(previous)
    target.mkdir()
    try:
        attempt = subprocess.run([*AS_USER, CLI, "set", "performance"], capture_output=True, check=False, timeout=5)
    finally:
        target.rmdir()
        previous.rename(target)
    writes = re.findall(r"applied profile=performance sysfs_writes=(\d+)", log.read_text())
    report = {
        "exit": attempt.returncode,
        "reported": command(*AS_USER, CLI, "get"),
        "persisted": Path("/var/lib/o3-power/profile").read_text().strip(),
        "gpu_max": int((GPU / "max_freq").read_text()),
        "gpu_min": int((GPU / "min_freq").read_text()),
        "writes": int(writes[-1]),
    }
    apply("balanced")
    return report


def run():
    guard(("shared",))
    result = {"dhh": profiles.run()}
    prepare()
    env = dict(os.environ, PATH="/usr/local/bin:/usr/bin", HOME="/home/droid")
    with daemon(Path("/out/powerd.log"), LOCAL / "o3-powerd", env=env) as server:
        until(lambda: Path("/run/o3-power/ctl.sock").is_socket() or server.poll() is not None)
        require(server.poll() is None, "Power daemon failed")
        result["boom"] = {name: apply(name) for name in ("power-saver", "balanced", "performance")}
        result["reject_persisted_standby"] = subprocess.run(
            [*AS_USER, CLI, "set", "standby"], timeout=5, capture_output=True, check=False
        ).returncode
        result["hall"] = hall()
        result["early_light"] = early_light()
        result["games"] = game.run(SYS, CLI, apply)
        result["unwritable_cap"] = partial(GPU / "max_freq", LOG)
        result["unwritable_state"] = partial(Path("/var/lib/o3-power/profile"), LOG)
        # Simulate all hardware bindings disappearing, keeping socket and config writable.
        SYS.rename(SYS.with_name("offline"))
        status = subprocess.run([*AS_USER, CLI, "set", "performance"], capture_output=True, check=False, timeout=5)
        writes = re.findall(r"applied profile=performance sysfs_writes=(\d+)", LOG.read_text())
        result["absent_sysfs"] = {
            "cli_exit": status.returncode,
            "writes": int(writes[-1]),
            "reported": command(*AS_USER, CLI, "get"),
            "persisted": Path("/var/lib/o3-power/profile").read_text().strip(),
        }
        SYS.with_name("offline").rename(SYS)

    # In-memory candidate. A successful response must not replace the last
    # persisted choice when no tuning files accepted a write.
    source = (LOCAL / "o3-powerd").read_text()
    anchor = '    if name != "standby":'
    require(source.count(anchor) == 1, "Power candidate no longer applies")
    candidate = LOCAL / "fixture-powerd"
    executable(
        candidate, source.replace(anchor, '    if ok == 0:\n        return False, "no tuning writes"\n' + anchor)
    )
    with daemon(Path("/out/fixture-powerd.log"), candidate, env=env) as server:
        until(lambda: Path("/run/o3-power/ctl.sock").is_socket() or server.poll() is not None)
        require(server.poll() is None, "Candidate power daemon failed")
        require(apply("balanced") == result["boom"]["balanced"], "Balanced configuration changed")
        SYS.rename(SYS.with_name("offline"))
        attempt = subprocess.run([*AS_USER, CLI, "set", "performance"], capture_output=True, check=False, timeout=5)
        result["candidate"] = {
            "cli_exit": attempt.returncode,
            "reported": command(*AS_USER, CLI, "get"),
            "persisted": Path("/var/lib/o3-power/profile").read_text().strip(),
        }
        SYS.with_name("offline").rename(SYS)
        result["candidate"]["restored"] = apply("performance") == result["boom"]["performance"]
    return result
