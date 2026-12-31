"""Read coarse Linux session metadata. No input event device is ever opened."""
import argparse
from pathlib import Path
import json
import os
import stat
import sys

NAME = "Xiaomi_Touch_Input_0"
PREFIX = "input:b0000v06C2p0050"


def properties(node):
    try:
        meta = node.stat()
        if not stat.S_ISCHR(meta.st_mode):
            return None
        label = f"c{os.major(meta.st_rdev)}:{os.minor(meta.st_rdev)}"
        with (Path("/run/udev/data") / label).open(errors="replace") as data:
            return {line[2:].strip() for line in data if line.startswith("E:ID_INPUT_")}
    except OSError:
        return None


def classify(name, alias, tags):
    if name != NAME or not alias.startswith(PREFIX):
        return "different"
    if tags is None:
        return "unknown"
    if ("ID_INPUT_TOUCHSCREEN=1" in tags and "ID_INPUT_KEYBOARD=1" not in tags
            and "ID_INPUT_TABLET=1" not in tags):
        return "panel"
    return "excluded"


def check(sysfs=Path("/sys/class/input"), dev=Path("/dev/input")):
    result = dict(tty1=Path("/dev/tty1").is_char_device(), seat_socket=Path("/run/seatd.sock").is_socket(),
                  matched=0, excluded=0, unknown=0, readable=0, writable=0)
    if not sysfs.is_dir() or not dev.is_dir():
        raise SystemExit("Input metadata unavailable in this session")
    for event in sysfs.glob("event[0-9]*"):
        try:
            name = (event / "device/name").read_text(errors="replace").strip()
            if name != NAME:
                continue
            alias = (event / "device/modalias").read_text(errors="replace").strip()
        except OSError:
            result["unknown"] += 1
            continue
        node = dev / event.name
        kind = classify(name, alias, properties(node))
        if kind == "panel":
            result["matched"] += 1
            result["readable"] += int(os.access(node, os.R_OK))
            result["writable"] += int(os.access(node, os.W_OK))
        elif kind in ("excluded", "unknown"):
            result[kind] += 1
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="inspect this existing, authorized Linux session")
    args = parser.parse_args()
    if not args.local:
        parser.print_help()
        return
    if sys.platform != "linux" or os.getuid() == 0 or os.getuid() != os.geteuid():
        raise SystemExit("Use an ordinary user in the Linux session being measured")
    print(json.dumps(check(), sort_keys=True))


if __name__ == "__main__":
    main()
