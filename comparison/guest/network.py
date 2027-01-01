"""Exercise the pinned network handoff logic with a shell recorder. No real network calls."""

import re
import subprocess
from pathlib import Path

from clockcheck import guard, require
from common import BOOM, DHH, command, executable


def block(text, name):
    (body,) = re.findall(r"^" + name + r"\(\) \{.*?^\}", text, re.MULTILINE | re.DOTALL)
    return body


def simulate(program, **variables):
    return subprocess.run(
        ["bash", "-c", program],
        timeout=4,
        capture_output=True,
        text=True,
        env=dict(PATH="/usr/bin", **variables),
        check=True,
    ).stdout.splitlines()


def handoff(native):
    clear = block(native, "netd_clear_networks")
    stop = block(native, "android_graphics_stop")
    require(stop.index("netd_clear_networks") < stop.index("setprop ctl.stop zygote"), "Cleanup moved")
    # Intercept timeout itself, including every ndc call. The data contains fabricated IDs only.
    body = (
        """
timeout() {
    if [ "$1" = 5 ]; then printf '%s\\n' "$LIST"; return 0; fi
    echo "$7" >&3
    return "$FAIL"
}
exec 3>&1
"""
        + clear
        + '\nnetd_clear_networks\necho "rc=$?"\n'
    )
    cases = {}
    for case, listing in (
        ("one", "145 PHYSICAL wlan0"),
        ("mixed", "145 PHYSICAL wlan0\n146 PHYSICAL eth0\n147 VIRTUAL test"),
        ("empty", ""),
        ("changed_format", "netId=178 PHYSICAL wlan0"),
        ("rejected", "145 PHYSICAL wlan0"),
    ):
        rows = simulate(body, LIST=listing, FAIL="1" if case == "rejected" else "0")
        cases[case] = {"ids_requested": [int(row) for row in rows[:-1]], "exit": int(rows[-1].split("=")[1])}
    # Stop before any credential parsing. NetworkManager is already running in both tests.
    nm = block(native, "wifi_start").split('  [ -f "$WIFI_CONF" ]')[0]
    require("nmcli dev connect wlan0" in nm, "Wrong branch")
    nm = (
        """pgrep() { return 0; }
ip() { :; }
chroot() { return "$FAIL"; }
"""
        + nm
        + '  return 99\n}\nwifi_start\necho "$?"'
    )
    return {
        "clear_before_zygote": True,
        "clear": cases,
        "nm_connect_exit": {code: int(simulate(nm, FAIL=code)[-1]) for code in ("0", "1")},
    }


def routing(native):
    desktop = (BOOM / "o3-drm-session").read_text()
    (add,) = [s for s in desktop.splitlines() if "ip rule show" in s and "9000" in s]
    (remove,) = [s for s in block(native, "wifi_stop").splitlines() if "ip rule del" in s]
    # The recorder accepts duplicates by design. Count attempts separately from kernel acceptance.
    stub = """
ip() {
    case "$*" in
      "rule show") [ "$N" -eq 0 ] || echo "$PREFIX""9000: from all lookup main" ;;
      "rule add pref 9000 lookup main") N=$((N+1)); added=$((added+1)) ;;
      "rule del pref 9000 lookup main") [ "$N" -gt 0 ] || return 2; N=$((N-1)) ;;
      *) exit 32 ;;
    esac
}
added=0
"""
    results = {}
    for key, line in (
        ("release", add),
        ("candidate", add.replace("grep -q 'pref 9000:", "grep -Eq '^[[:space:]]*(pref )?9000:")),
    ):
        results[key] = {}
        for style, count, prefix in (("fresh", "0", ""), ("numeric", "1", ""), ("pref", "1", "pref ")):
            values = simulate(f'{stub}\n{line}\necho "$added"\n{remove}\necho "$N"', N=count, PREFIX=prefix)
            results[key][style] = {"add_attempts": int(values[0]), "remaining": int(values[1])}
    return results


def dhh_sleep():
    script = (DHH / "xring-o3/usr/lib/systemd/system-sleep/xring-sleep.sh").read_text()
    work = Path("/run/radio")
    radio = work / "wlan0"
    work.mkdir()
    log = work / "log"
    for name, body in (
        ("iw", 'echo "$*" >> /run/radio/log; exit "$FAIL"'),
        ("profile", 'echo "profile $*" >> /run/radio/log'),
        ("sleep", 'echo "$1" >> /run/radio/log'),
    ):
        executable(work / name, "#!/bin/bash\n" + body + "\n")
    hook = work / "hook"
    hook.write_text(
        script.replace("/sys/class/net/wlan0", str(radio)).replace(
            "/usr/lib/loa/power-profile.sh", str(work / "profile")
        )
    )
    cases = {}
    for case in ("absent", "down", "busy"):
        if case != "absent":
            radio.mkdir(exist_ok=True)
            (radio / "operstate").write_text("down\n" if case == "down" else "up\n")
        log.write_text("")
        for when in ("pre", "post"):
            command(
                "bash",
                hook,
                when,
                "suspend",
                env={"PATH": str(work) + ":/usr/bin", "FAIL": "1" if case == "busy" else "0"},
            )
        cases[case] = log.read_text().splitlines()
    return cases


def run():
    guard(("shared",))
    native = (BOOM / "o3-native").read_text()
    return {"handoff": handoff(native), "rules": routing(native), "dhh": dhh_sleep()}
