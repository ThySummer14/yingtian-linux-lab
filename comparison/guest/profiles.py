"""Apply DHH's real shell profiles against a fake XRING sysfs and monitor IPC."""

import json
import os
import re
import socket
from pathlib import Path

from clockcheck import guard
from common import DHH, command, executable


def run():
    guard(("shared",))
    path = Path("/run/dhh")
    path.mkdir()
    root = path / "sys"
    dev = root / "class/devfreq"
    gpu = dev / "gpufreq_core/dynamic/policy_index"
    l3 = dev / "l3_devfreq/governor"
    ddr = dev / "ddr_devfreq/min_freq"
    ddr_max = dev / "ddr_devfreq/max_freq"
    cpu = root / "devices/system/cpu"
    (root / "class/net/wlan0").mkdir(parents=True)
    for n in (0, 4, 8):
        (cpu / f"cpufreq/policy{n}/xres").mkdir(parents=True)
    for node in (ddr, ddr_max, gpu, l3, cpu / "cpu4/core_ctl/enable", cpu / "cpu8/core_ctl/enable"):
        node.parent.mkdir(exist_ok=True, parents=True)
        node.touch()
    commands = {
        "powerprofilesctl": 'echo "$PROFILE"',
        "nmcli": 'if [[ "$2" == GENERAL.CON-UUID ]]; then echo demo; else echo "$PS"; fi',
        "iw": 'echo "$*" > /run/dhh/wifi',
        # Account lookup, graphical monitor and switching users are fixture boundaries.
        "getent": "echo sample:x:1000:1000::/:/bin/bash",
        "runuser": 'shift 3; exec "$@"',
        "hyprctl": 'if [[ "$1" == -j ]]; then echo "$MON"; else echo "$2" > /run/dhh/switch; fi',
    }
    for name, source in commands.items():
        executable(path / name, "#!/bin/bash\n" + source + "\n")
    upstream = (DHH / "xring-o3/usr/lib/loa/power-profile.sh").read_text()
    script = path / "test.sh"
    script.write_text(upstream.replace("/sys/", str(root) + "/").replace("/run/user/1000", "/run/dhh/test"))
    sock = path / "test/hypr/model/.socket.sock"
    sock.parent.mkdir(parents=True)

    def apply(name, ps="0", on=True, hz=90):
        for log in ("switch", "wifi"):
            (path / log).unlink(missing_ok=True)
        monitor = {
            "name": "DSI-1",
            "dpmsStatus": on,
            "refreshRate": hz,
            "x": 34,
            "y": 16,
            "scale": 2,
            "transform": 3,
        }
        env = dict(os.environ, PROFILE=name, PS=ps, MON=json.dumps([monitor]), PATH=str(path) + ":/usr/bin")
        command("bash", script, "apply", env=env)
        switch = (path / "switch").read_text().strip() if (path / "switch").is_file() else ""
        requested = re.search(r"3408x2272@(\d+)", switch)
        wifi = (path / "wifi").read_text().split()[-1] if (path / "wifi").is_file() else None
        return {
            "ddr_min": int(ddr.read_text()),
            "ddr_max": int(ddr_max.read_text()),
            "gpu_policy": int(gpu.read_text()),
            "l3": l3.read_text().strip(),
            "wifi_ps": wifi,
            "refresh_request": int(requested[1]) if requested else None,
            "geometry_kept": all(x in switch for x in ('"34x16"', "scale = 2", "transform = 3"))
            if switch
            else None,
            "hispeed": [int((cpu / f"cpufreq/policy{n}/xres/hispeed_freq").read_text()) for n in (0, 4, 8)],
        }

    with socket.socket(socket.AF_UNIX) as endpoint:
        endpoint.bind(str(sock))
        out = {name: apply(name) for name in ("power-saver", "balanced", "performance")}
        out["overrides"] = {
            "explicit_wifi": apply("balanced", ps="2")["wifi_ps"],
            "screen_off": apply("balanced", on=False)["refresh_request"],
            "already_at_rate": apply("balanced", hz=119.94)["refresh_request"],
        }
    return out
