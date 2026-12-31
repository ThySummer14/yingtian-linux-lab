"""Exercise real logind, real systemd hooks and virtual hardware markers."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import time

import backlight

from clockcheck import awake_control, count, guard, require, suspend, until
from inputs import check_guest, create

FIX = Path("/run/model")
MANAGER = ["org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager"]


def command(*args, timeout=25):
    return subprocess.check_output(args, timeout=timeout, text=True).strip()


def dbus(method, *arguments, operation="call"):
    data = command("busctl", "--json=short", operation, *MANAGER, method, *arguments)
    return json.loads(data)["data"] if data else None


def inhibited():
    return any(row[1] == "LoA Power" and row[0] == "sleep" and row[3] == "delay"
               for row in dbus("ListInhibitors")[0])


def lines(name):
    path = FIX / name
    return path.read_text().splitlines() if path.exists() else []


def cycle(case, brightness):
    for name in ("radio-events", "panel-events", "panel-errors", "profile-events", "wifi-events",
                 "touch-events", "display-events", "frozen-events"):
        (FIX / name).write_text("")
    (FIX / "panel/brightness").write_text(str(brightness))
    (FIX / "panel/max_brightness").write_text("4095")
    if (FIX / "dpms").is_symlink():
        require(lines("dpms") == ["On"], "Virtual panel is not on")
    else:
        (FIX / "dpms").write_text("On")
    (FIX / "wlan0/operstate").write_text("up")
    switch = FIX / "switch_state"
    if case == "absent":
        switch.rename(FIX / "unplugged")
    else:
        switch.write_text("")
    until(inhibited)
    before = count("success")

    def request():
        dbus("Suspend", "b", "false")
        until(lambda: count("success") != before and len(lines("panel-events")) == 2
              and len(lines("radio-events")) == 2 and inhibited() and lines("dpms") == ["On"], 22)

    result = suspend(request, 5)
    result.update(
        service=command("systemctl", "show", "systemd-suspend.service", "-p", "Result", "--value"),
        delay_reacquired=inhibited(), display=lines("display-events"),
        radio=lines("radio-events"), panel=lines("panel-events"),
        frozen=lines("frozen-events"),
        wifi=lines("wifi-events"), profile=lines("profile-events"), touch=lines("touch-events"),
        timeout=any("timed out waiting" in s for s in lines("panel-errors")),
        saved=int((FIX / "saved").read_text()),
        restored=int((FIX / "panel/brightness").read_text()),
        snapshot_removed=not Path("/run/loa-sleep-brightness").exists(),
    )
    print(case, result, flush=True)
    return result


def initial():
    require(Path("/proc/1/comm").read_text().strip() == "systemd", "Missing init system")
    result = {"systemd": command("systemctl", "--version").split()[1],
              "can_suspend": dbus("CanSuspend")[0], "awake": awake_control()}
    result["lid_policy"] = {"HandleLidSwitch" + key: dbus("HandleLidSwitch" + key, operation="get-property")
                            for key in ("", "ExternalPower", "Docked")}
    print(result)
    return result


@contextmanager
def signals(result):
    log = Path("/out/signals")
    with log.open("w") as out, subprocess.Popen(
        ["stdbuf", "-oL", "dbus-monitor", "--system",
         "type='signal',sender='org.freedesktop.login1',interface='org.freedesktop.login1.Manager',member='PrepareForSleep'"],
        stdout=out, stderr=subprocess.STDOUT) as monitor:
        try:
            until(lambda: "NameAcquired" in log.read_text())
            yield
            time.sleep(.1)
            require(monitor.poll() is None, "Lost signal subscriber")
        finally:
            monitor.terminate()
            monitor.wait(timeout=3)
    result["signals"] = [s.strip().split()[1] for s in log.read_text().splitlines()
                         if s.strip().startswith("boolean ")]


def main():
    check_guest()
    guard(("power",))
    result = initial()
    with signals(result):
        with create(0x0050, "touch"):
            result["cycles"] = {case: cycle(case, level) for case, level in
                                (("mid", 2048), ("max", 4095), ("absent", 1234))}
            result["watcher"] = backlight.replay()
        result["missing_input"] = backlight.missing_input()
    Path("/out/mobile.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
