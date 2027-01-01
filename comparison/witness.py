"""Compare two snapshots in one Linux process. Read-only, no root or dependencies."""

import argparse
import json
import sys
import time
from pathlib import Path


def number(node):
    try:
        value = node.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None
    return int(value) if value.isdecimal() and len(value) <= 18 else None


def choice(node, allowed):
    try:
        value = node.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None
    return value if value in allowed else None


def input_hints(root):
    """Report device-specific udev hints. Do not open any /dev/input node."""
    base = root / "sys/class/input"
    result = {"panel": [], "pen": []}
    try:
        devices = list(base.iterdir())
    except OSError:
        return None
    for event in sorted(devices):
        if not event.name.startswith("event") or not event.name[5:].isdecimal():
            continue
        try:
            target = event / "device"
            alias = (target / "modalias").read_text().strip()
            if not alias.startswith("input:b0000v06C2p"):
                continue
            name = (target / "name").read_text().strip()
            product = alias.partition("v06C2p")[2][:4]
            if name == "Xiaomi_Touch_Input_0" and product == "0050":
                key, axes = "panel", ("35", "36")
            elif name.startswith("Xiaomi_Touch_Stylus_Input_0") and product in ("DEAD", "DEAF", "DEAB"):
                key, axes = "pen", ("00", "01")
            else:
                continue
            number_pair = (event / "dev").read_text().strip()
            if not (number_pair.count(":") == 1 and all(part.isdecimal() for part in number_pair.split(":"))):
                continue
        except OSError:
            continue
        try:
            props = (root / "run/udev/data" / ("c" + number_pair)).read_text(errors="replace").splitlines()
            found = all("E:EVDEV_ABS_" + axis + "=::1212" in props for axis in axes)
        except OSError:
            found = None
        result[key].append(found)
    return result


def snapshot(root=Path("/")):
    sysfs = root / "sys"
    gpu = sysfs / "class/devfreq/gpufreq_core"
    cpu = sysfs / "devices/system/cpu/cpufreq"
    battery = sysfs / "class/power_supply/battery"
    state = sysfs / "power/suspend_stats"
    try:
        socket_seen = (root / "run/venus/vtest.sock").is_socket()
    except OSError:
        socket_seen = None
    return {
        "suspend": {k: number(state / k) for k in ("success", "fail")},
        "power": {
            "profile": choice(root / "var/lib/o3-power/profile", ("power-saver", "balanced", "performance")),
            "gpu_max": number(gpu / "max_freq"),
            "gpu_min": number(gpu / "min_freq"),
            "gpu_policy": number(gpu / "dynamic/policy_index"),
            "gpu_top": choice(gpu.parent / "gpufreq_top/governor", ("simple_ondemand", "performance", "powersave")),
            "policy4": choice(cpu / "policy4/scaling_governor", ("xres", "schedutil")),
            "policy8": choice(cpu / "policy8/scaling_governor", ("xres", "schedutil")),
            "ddr_min": number(gpu.parent / "ddr_devfreq/min_freq"),
        },
        "brightness": number(sysfs / "class/backlight/panel0-backlight/brightness"),
        "battery_pct": number(battery / "capacity"),
        "battery_status": choice(battery / "status", ("Charging", "Discharging", "Full", "Not charging")),
        "venus_socket_seen": socket_seen,
        "udev_1212_hint": input_hints(root),
    }


def compare(before, after):
    diff = {}
    for field in ("success", "fail"):
        a, b = before["suspend"][field], after["suspend"][field]
        diff[field] = b - a if a is not None and b is not None and b >= a else None
    if None in diff.values():
        status = "unknown"
    elif diff["fail"]:
        status = "some-failed"
    elif diff["success"]:
        status = "recorded"
    else:
        status = "none-recorded"
    unknown, changed = [], []
    for key, a in before["power"].items():
        b = after["power"][key]
        if a is None or b is None:
            unknown.append(key)
        elif a != b:
            changed.append(key)
    return {
        "suspend": status,
        "counter_delta": diff,
        "power_changed": sorted(changed),
        "power_unknown": sorted(unknown),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--pair", action="store_true", help="wait for Enter in the same terminal before the second sample"
    )
    args = p.parse_args()
    if sys.platform != "linux":
        p.error("Run inside the Linux session on the tablet")
    if args.pair and not sys.stdin.isatty():
        p.error("--pair needs an interactive terminal")
    first = snapshot()
    if not args.pair:
        print(json.dumps(first, indent=2))
        return
    start = time.clock_gettime(time.CLOCK_BOOTTIME)
    print("First sample recorded. Do one test, return to this terminal, then press Enter.", file=sys.stderr)
    input()
    last = snapshot()
    seconds = time.clock_gettime(time.CLOCK_BOOTTIME) - start
    print(
        json.dumps(
            {
                "before": first,
                "after": last,
                "elapsed_seconds": round(seconds, 1),
                "comparison": compare(first, last),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
