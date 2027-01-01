"""Replay the upstream switch supervisor only; record requests instead of touching Android."""

import re
import subprocess
from pathlib import Path

from clockcheck import count, guard, require
from common import BOOM, LOCAL, executable


def wrapper_probe():
    """Only log the requested helper. Never invoke sudo or a suspend operation."""
    directory = Path("/run/wrappers")
    for name in ("loginctl", "systemctl"):
        executable(directory / name, (BOOM / name).read_text())
    target = LOCAL / "o3-suspend"
    executable(target, (BOOM / target.name).read_text())
    log = Path("/tmp/suspend-request")
    # Refuse everything beyond a read-only existence test, even for a present file.
    executable(
        LOCAL / "sudo",
        '#!/bin/bash\necho "$2" > /tmp/suspend-request\nif [ -x "$2" ]; then exit 125; else exit 127; fi\n',
    )
    result = {}
    try:
        for tool in ("systemctl", "loginctl"):
            log.unlink(missing_ok=True)
            before = count("success")
            proc = subprocess.run(
                ["setpriv", "--reuid=nobody", "--regid=nobody", "--clear-groups", directory / tool, "suspend"],
                capture_output=True,
                check=False,
                timeout=6,
            )
            result[tool] = {
                "requested": log.read_text().strip(),
                "fixture_exit": proc.returncode,
                "suspend_delta": count("success") - before,
            }
    finally:
        (LOCAL / "sudo").unlink()
    return result


# Only these functions are selected from the pinned source. Each side effect at the
# Android boundary becomes a log entry or a write to /run/cases in the throwaway VM.
FUNCTIONS = ("android_graphics_stop", "android_graphics_start", "desktop_watchdog", "desktop_run")
IGNORED = (
    "session_kill",
    "netd_clear_networks",
    "desktop_backlight",
    "mount",
    "sleep",
    "audio_start",
    "mic_start",
    "wifi_start",
    "bt_start",
    "fp_start",
    "cam_start",
    "sensor_start",
    "fp_stop",
    "bt_stop",
    "ai_stop",
    "wifi_stop",
    "cam_stop",
    "sensor_stop",
    "mic_stop",
    "audio_stop",
)
STUBS = """
SVC_HWC=vendor.hwcomposer-3
SVC_SF=surfaceflinger
BACKLIGHT=$BASE/sys/backlight
DLOG=$BASE/desktop.log
DLOCK=$BASE/desktop.pid
DRESTORED=$BASE/.desktop_restored
R=$BASE/guest
start() { [ "$fault" != startup ]; }
gpu-start() { [ "$fault" != gpu ]; }
svc_state() { cat "$BASE/$1"; }
setprop() {
  echo "$1 $2" >> "$BASE/events"
  if [ "$2" = zygote_secondary ]; then return 0; fi
  if [ "$1" = ctl.start ]; then
    if [ "$fault" = "$2" ]; then return 1; fi
    if [ "$fault" = "once-$2" ] && [ ! -f "$BASE/failed" ]; then
      touch "$BASE/failed"; return 1
    fi
    echo running > "$BASE/$2"
  else
    if [ "$fault" = busy ] && [ "$2" = "$SVC_HWC" ]; then return 1; fi
    echo stopped > "$BASE/$2"
  fi
}
chroot() {
  echo "session $(svc_state "$SVC_HWC")" >> "$BASE/events"
  if [ "$fault" = session ]; then return 42; fi
  return 0
}
"""
RUN = """
if [ "$fault" = crash ]; then
  android_graphics_stop >> "$DLOG"
else
  desktop_run
fi
wait
[ -f "$DRESTORED" ] && echo marker >> "$BASE/events"
desktop_watchdog
"""


def candidate(program):
    """What-if control over stubs only. Keep the original single watchdog pass."""
    changes = {
        '  gpu-start >> "$DLOG" 2>&1': '  gpu-start >> "$DLOG" 2>&1 || { rm -f "$DLOCK"; return 1; }',
        '  : > "$DRESTORED"': '  all_ready && : > "$DRESTORED"',
        '  if { [ "$_sf"': '  if ! all_ready || { [ "$_sf"',
        '  chroot "$R" /usr/bin/env': '  [ "$(svc_state "$SVC_HWC")" = stopped ] && chroot "$R" /usr/bin/env',
    }
    for key, value in changes.items():
        require(program.count(key) == 1, "Switch candidate no longer applies")
        program = program.replace(key, value)
    return (
        """
all_ready() {
  for unit in "$SVC_HWC" "$SVC_SF" zygote; do
    [ "$(svc_state "$unit")" = running ] || return 1
  done
}
"""
        + program
    )


def boot_cases(use_guard=False):
    text = (BOOM / "o3-native").read_text()
    require(not re.search(r"^set -.*e", text, re.MULTILINE), "Supervisor now checks shell errors")
    functions = []
    for name in FUNCTIONS:
        (body,) = re.findall(r"^" + name + r"\(\) \{.*?^\}", text, re.MULTILINE | re.DOTALL)
        functions.append(
            body.replace("/sys/", "$BASE/sys/")
            .replace("/dev/", "$BASE/dev/")
            .replace("$BASE/dev/null", "/dev/null")
        )
    stubs = "".join(n + "() { :; }\n" for n in IGNORED)
    program = STUBS + stubs + "\n".join(functions) + RUN
    if use_guard:
        program = candidate(program)
    result = {}
    for fault in (
        "normal",
        "startup",
        "gpu",
        "session",
        "busy",
        "crash",
        "vendor.hwcomposer-3",
        "surfaceflinger",
        "zygote",
        "once-vendor.hwcomposer-3",
        "once-surfaceflinger",
        "once-zygote",
    ):
        base = Path("/run/cases") / ("guard" if use_guard else "stock") / fault
        for name in ("sys/backlight", "sys/power", "sys/class/hall/xiaomi_hall", "sys/class/input/input0"):
            (base / name).mkdir(parents=True)
        screen = base / "sys/backlight/brightness"
        screen.write_text("588\n")
        (base / "events").touch()
        services = ("vendor.hwcomposer-3", "surfaceflinger", "zygote")
        for service in services:
            (base / service).write_text("running\n")
        proc = subprocess.run(
            ["bash", "-c", program],
            env={"BASE": str(base), "fault": fault, "PATH": "/usr/bin"},
            timeout=10,
            capture_output=True,
            check=False,
            text=True,
        )
        require(proc.returncode == 0 and not proc.stderr, "Unexpected supervisor exit " + proc.stderr[-280:])
        events = (base / "events").read_text().splitlines()
        markers = (base / "desktop.log").read_text()
        running = {name: (base / name).read_text().strip() for name in services}
        result[fault] = {
            "entered_with": next((s.split()[1] for s in events if s.startswith("session ")), None),
            "exit42": "session exited rc=42" in markers,
            "restored_marker": "marker" in events,
            "watchdog_retried": "[watchdog " in markers and "restoring android" in markers,
            "not_running": [s for s in services if running[s] != "running"],
            "brightness": int(screen.read_text()),
            "requests": [s for s in events if s.startswith("ctl.")],
        }
    return result


def run():
    guard(("shared",))
    return {"suspend": wrapper_probe(), "supervisor": boot_cases(), "candidate": boot_cases(True)}
