"""Three readers; only synthetic multitouch, pen and keyboard devices enter this test."""

import fcntl
import json
import os
import runpy
import selectors
import sys
import time
from pathlib import Path

from clockcheck import guard, require
from common import BOOM, DHH, command
from evdev import AbsInfo, InputDevice, UInput
from evdev import ecodes as ev
from inputs import create

READERS = {
    "boom": BOOM / "touch-gestures.py",
    "dhh": DHH / "xiaomi-yingtian/usr/lib/loa/touch-gestures.py",
    "followup": Path("/lab/guest/followup.py"),
}


def reader(name):
    if name != "candidate":
        return runpy.run_path(str(READERS[name]))
    # What-if only. Keep the VM fallback, prefer explicit axis data and constrain
    # the physical fallback to the full panel signature from the yingtian hwdb.
    text = READERS["boom"].read_text()
    anchor = "            if abs_x and abs_x.resolution > 0:"
    require(text.count(anchor) == 1, "Reader changed")
    fix = """            if (dev.name == "Xiaomi_Touch_Input_0"
                and (dev.info.bustype, dev.info.vendor, dev.info.product) == (0, 0x06C2, 0x0050)
                and abs_x and abs_y and (abs_x.min, abs_y.min, abs_x.max, abs_y.max) == (0, 0, 227199, 340799)):
                self.res_x = self.res_y = 1212.0
"""
    guard(("shared",))
    candidate = Path("/run/fixture-reader.py")
    if not candidate.exists():
        candidate.write_text(text.replace(anchor, fix + anchor))
    return runpy.run_path(str(candidate))


def user_probe(nodes):
    require(
        os.getuid() != 0 and Path("/sys/block/vdb/serial").read_text().strip() == "lab-input",
        "Input probe must run as a guest-only test user",
    )
    result = {"available": sorted(k for k, path in nodes.items() if os.access(path, os.R_OK))}
    for name in READERS:
        module = reader(name)
        with selectors.DefaultSelector() as sel:
            trackers = {}
            module["sync_touch_devices"](sel, trackers)
            module["sync_touch_devices"](sel, trackers)
            flags = []
            for fd in list(trackers):
                require(trackers[fd].dev.path == nodes["panel"], "A non-panel was tracked")
                mode = fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE
                flags.append({os.O_RDONLY: "read", os.O_RDWR: "read-write"}[mode])
                module["close_tracker"](sel, trackers, fd)
            result[name] = flags
    print(json.dumps(result))


def access():
    with (
        create(0x50, "touch") as touch,
        create(0xDEAD, "pen") as pen,
        UInput({ev.EV_KEY: [ev.KEY_A]}, name="lab keyboard") as keyboard,
    ):
        command("udevadm", "settle", "--timeout=5")
        nodes = {k: v.device.path for k, v in (("panel", touch), ("pen", pen), ("keyboard", keyboard))}
        out = {}
        for scenario in ("none", "panel_only", "shared_input"):
            for key, node in nodes.items():
                mode = 0o600
                if scenario == "panel_only" and key == "panel":
                    mode = 0o640
                if scenario == "shared_input":
                    mode = 0o660
                os.chown(node, 0, 982)
                os.chmod(node, mode)
            data = command(
                "setpriv", "--reuid=droid", "--regid=982", "--clear-groups", "python3", __file__, json.dumps(nodes)
            )
            out[scenario] = json.loads(data)
        return out


def panel(resolution, scale):
    axes = [
        (code, AbsInfo(0, 0, limit, 0, 0, res))
        for code, limit, res in (
            (ev.ABS_MT_SLOT, 9, 0),
            (ev.ABS_MT_TRACKING_ID, 65535, 0),
            (ev.ABS_MT_POSITION_X, 2272 * scale - 1, resolution),
            (ev.ABS_MT_POSITION_Y, 3408 * scale - 1, resolution),
        )
    ]
    return UInput(
        {ev.EV_ABS: axes, ev.EV_KEY: [ev.BTN_TOUCH]},
        name="Xiaomi_Touch_Input_0",
        vendor=0x06C2,
        product=0x0050,
        bustype=0,
        version=1,
        input_props=[ev.INPUT_PROP_DIRECT],
    )


def motion(device, trackers, fingers, transform, sign, delta, scale, serial):
    dx, dy = ((0, 1), (1, 0), (0, -1), (-1, 0))[transform]
    for step in (0, 1, 2):
        if step == 1:
            time.sleep(0.045)  # original recognizers settle over 35 ms
        if step == 0:
            device.write(ev.EV_KEY, ev.BTN_TOUCH, 1)
        for slot in range(fingers):
            device.write(ev.EV_ABS, ev.ABS_MT_SLOT, slot)
            if step != 1:
                device.write(ev.EV_ABS, ev.ABS_MT_TRACKING_ID, serial * 10 + slot if step == 0 else -1)
            if step < 2:
                for code, value in (
                    (ev.ABS_MT_POSITION_X, (1020 + 75 * slot) * scale + step * dx * delta * sign),
                    (ev.ABS_MT_POSITION_Y, 1704 * scale + step * dy * delta * sign),
                ):
                    device.write(ev.EV_ABS, code, value)
        if step == 2:
            device.write(ev.EV_KEY, ev.BTN_TOUCH, 0)
        device.syn()
        for tracker in trackers.values():
            tracker.process_events()


def swipes(resolution, actual, scale):
    # Only the sensor orientation and desktop command sink are substituted. All readers
    # see the same kernel-generated events on distinct evdev file descriptors.
    modules = {name: reader(name) for name in (*READERS, "candidate")}
    results = {}
    with panel(resolution, scale) as device:
        trackers, seen = {}, {}
        try:
            for name, module in modules.items():
                stream = InputDevice(device.device.path, readonly=True)
                os.set_blocking(stream.fd, False)
                tracker = module["TouchTracker"](stream)
                trackers[name] = tracker
                seen[name] = []
                scope = tracker.process_events.__globals__
                scope["dispatch_gesture"] = lambda n, d, key=name: seen[key].append((n, d))
                scope["read_display_transform"] = lambda: transform
                results[name] = {"units": int(tracker.res_x), "small": 0, "full": 0, "single_or_pair": 0}
            serial = 0
            for transform in range(4):
                for sign in (-1, 1):
                    for n in (1, 2, 3, 4):
                        for mm in (1, 20) if n >= 3 else (20,):
                            serial += 1
                            for calls in seen.values():
                                calls.clear()
                            motion(device, trackers, n, transform, sign, mm * actual, scale, serial)
                            direction = "right" if sign == 1 else "left"
                            for name, calls in seen.items():
                                require(calls in ([], [(n, direction)]), f"Unexpected gesture {name} {calls}")
                                key = "single_or_pair" if n < 3 else ("small" if mm == 1 else "full")
                                results[name][key] += len(calls)
        finally:
            for tracker in trackers.values():
                tracker.dev.close()
    return results


def run():
    guard(("shared",))
    return {
        "access": access(),
        "missing_high": swipes(0, 1212, 100),
        "calibrated_high": swipes(1212, 1212, 100),
        "calibrated_low": swipes(12, 12, 1),
        "missing_low": swipes(0, 12, 1),
    }


if __name__ == "__main__":
    user_probe(json.loads(sys.argv[1]))
