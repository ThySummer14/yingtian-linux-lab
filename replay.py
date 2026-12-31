"""Offline exercise of the two pinned Omarchy gesture helpers. No device access."""

import __future__
import ast
import hashlib
import os
from pathlib import Path
import selectors
import struct
from types import SimpleNamespace

from touch.contacts import fresh_tracker

SOURCES = Path(__file__).resolve().parent / "third_party/omarchy"
SHA = {
    "before": "e33fc9aceb7b074088bedbbf4c3d0bb0fa8064d14c278dd2c78dc8ac80dac836",
    "after": "9db9b1bf461313eb33432d7d8ff6fbfdd5dd76604966e6f6e981470114f4de3e",
}
CODES = SimpleNamespace(
    EV_SYN=0, EV_KEY=1, EV_ABS=3, SYN_REPORT=0, SYN_DROPPED=3,
    ABS_MT_SLOT=47, ABS_MT_POSITION_X=53, ABS_MT_POSITION_Y=54,
    ABS_MT_TRACKING_ID=57, BTN_TOUCH=330,
)
FUNCTIONS = {
    "TouchTracker", "sync_touch_devices", "close_tracker", "_eviocgmtslots",
    "dispatch_gesture", "evaluate_swipe", "raw_delta_to_screen_mm",
}
# Screen-left unit vectors expressed in the portrait sensor's raw coordinate axes.
LEFT = [(0, -1), (-1, 0), (0, 1), (1, 0)]


def require(ok, detail):
    if not ok:
        raise AssertionError(detail)


def no_slots(*args):
    raise OSError("Synthetic stream has no previous contacts")


def load(revision, device):
    path = SOURCES / (revision + ".py.txt")
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == SHA[revision], "Snapshot mismatch: " + path.name)
    # Keep just the constants and functions under test. Do not import evdev,
    # launch a daemon, read the desktop state, or dispatch actual commands.
    tree = ast.parse(data, filename=str(path))
    tree.body = [n for n in tree.body if
                 (isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in FUNCTIONS)
                 or (isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant))]
    names = dict(os=os, struct=struct, selectors=selectors, ecodes=CODES,
                 evdev=device, fcntl=SimpleNamespace(ioctl=no_slots))
    code = compile(tree, str(path), "exec", flags=__future__.annotations.compiler_flag)
    exec(code, names)
    return names


class Panel:
    path = "synthetic-panel"
    name = "Xiaomi_Touch_Input_0"

    def __init__(self, readable, writable=False):
        self.readable = readable
        self.writable = writable
        self.frames = []
        self.opens = []

    def list_devices(self, writable=True):
        # Mirrors python-evdev 2.0.0's access filter.
        return [self.path] if self.readable and (self.writable or not writable) else []

    def InputDevice(self, path, readonly=False):
        require(path == self.path and self.readable, "unexpected device")
        self.opens.append("read" if readonly else "read-write preferred")
        return self

    def absinfo(self, code):
        return SimpleNamespace(max=9, value=0, resolution=1212)

    def read(self):
        frame, self.frames = self.frames, []
        return frame

    def close(self):
        pass  # Pipe ownership stays with the harness.


def discover(revision, panel, exercise=None):
    api = load(revision, panel)
    panel.fd, writer = os.pipe()
    trackers = {}
    try:
        with selectors.DefaultSelector() as selector:
            for _ in range(2):
                api["sync_touch_devices"](selector, trackers)
            total = len(trackers)
            if total:
                require(len(panel.opens) == 1, "duplicate tracker on rescan")
                if exercise:
                    exercise(api, trackers[panel.fd])
                api["close_tracker"](selector, trackers, panel.fd)
                require(not trackers, "stale tracker after close")
            return total
    finally:
        os.close(panel.fd)
        os.close(writer)


def event(code, value=0, kind=CODES.EV_ABS):
    return SimpleNamespace(type=kind, code=code, value=value)


def swipe(transform, fingers, direction="left", distance=40000):
    dx, dy = LEFT[transform]
    amount = distance if direction == "left" else -distance
    start = [event(CODES.BTN_TOUCH, 1, CODES.EV_KEY)]
    move = []
    end = [event(CODES.BTN_TOUCH, 0, CODES.EV_KEY)]
    for i in range(fingers):
        x, y = 55000 + 31000 * i, 175000
        slot = event(CODES.ABS_MT_SLOT, i)
        start.extend([slot, event(CODES.ABS_MT_TRACKING_ID, 80 + i),
                      event(CODES.ABS_MT_POSITION_X, x), event(CODES.ABS_MT_POSITION_Y, y)])
        move.extend([slot, event(CODES.ABS_MT_POSITION_X, x + dx * amount),
                     event(CODES.ABS_MT_POSITION_Y, y + dy * amount)])
        end.extend([slot, event(CODES.ABS_MT_TRACKING_ID, -1)])
    for frame in (start, move, end):
        yield frame + [event(CODES.SYN_REPORT, kind=CODES.EV_SYN)]


def snapshot(fingers):
    """Emulate a complete type-B slot snapshot in the pinned helper's buffer."""
    def copy_slots(fd, request, buf, mutate):
        require(fd == -1 and len(buf) == 44 and mutate, "Expected ten simulated slots")
        axis, = struct.unpack_from("I", buf)
        values = {
            CODES.ABS_MT_TRACKING_ID: [80 + i if i < fingers else -1 for i in range(10)],
            CODES.ABS_MT_POSITION_X: [55000 + 31000 * i for i in range(10)],
            CODES.ABS_MT_POSITION_Y: [175000] * 10,
        }
        struct.pack_into("10i", buf, 4, *values[axis])
    return copy_slots


def replay_restart():
    """Compare a continued swipe with a new one on exactly the same frames."""
    panel = Panel(True)
    panel.fd = -1
    api = load("after", panel)
    calls, states = [], []
    guarded = fresh_tracker(api["TouchTracker"], states.append)
    now = 1.0
    api.update(time=SimpleNamespace(monotonic=lambda: now),
               dispatch_gesture=lambda *gesture: calls.append(gesture))

    def feed(tracker, frames):
        nonlocal now
        for frame in frames:
            now += .08
            panel.frames = frame
            tracker.process_events()

    cases = 0
    for turn in range(4):
        api["read_display_transform"] = lambda: turn
        for count in (3, 4):
            api["fcntl"].ioctl = snapshot(count)
            for direction in ("left", "right"):
                want = [(count, direction)]
                full = list(swipe(turn, count, direction))
                # The first move arrives without a new contact-down event.
                small = list(swipe(turn, count, direction, 5000))[1]
                continued = [small, *full[1:]]
                calls.clear()
                states.clear()
                feed(api["TouchTracker"](panel), continued)
                require(calls == want, ("missing positive control", turn, count, direction))
                calls.clear()
                tracker = guarded(panel)
                feed(tracker, continued)
                require(not calls and states == ["waiting", "released"], (calls, states))
                feed(tracker, full)
                require(calls == want, ("lost first fresh gesture", turn, count, direction))
                cases += 1
    return cases


def replay():
    matrix = {}
    for revision in ("before", "after"):
        for permission in ("denied", "read-only"):
            matrix[revision + "/" + permission] = discover(revision, Panel(permission == "read-only"))
    require(list(matrix.values()) == [0, 0, 0, 1], matrix)
    panel = Panel(True)
    results = []
    ignored = []

    def exercise(api, tracker):
        now = 2.0
        calls = []
        api.update(time=SimpleNamespace(monotonic=lambda: now), spawn_async=calls.append)

        def feed(turn, fingers, direction, distance):
            nonlocal now
            api["read_display_transform"] = lambda: turn
            calls.clear()
            now += 1.0
            for frame in swipe(turn, fingers, direction, distance):
                now += .1
                panel.frames = frame
                tracker.process_events()

        for turn in range(4):
            for fingers, motion in ((3, "focus"), (4, "window.move")):
                for direction, offset in (("left", "r+1"), ("right", "r-1")):
                    feed(turn, fingers, direction, 40000)
                    action = 'hl.dsp.' + motion + '({ workspace = "' + offset + '" })'
                    require(calls == [["hyprctl", "dispatch", action]], (turn, fingers, direction, calls))
                    results.append([turn, fingers, direction, motion, offset])
            for fingers, distance in ((1, 40000), (2, 40000), (3, 6000), (4, 6000)):
                feed(turn, fingers, "left", distance)
                require(not calls, ("unexpected dispatch", turn, fingers, distance))
                ignored.append([turn, fingers, distance])

    require(discover("after", panel, exercise) == 1 and panel.opens == ["read"], panel.opens)
    return {"trackers": matrix, "swipes": results, "suppressed": ignored}


if __name__ == "__main__":
    result = replay()
    for scenario, count in result["trackers"].items():
        print(f"{scenario:<20} {count} tracker(s)")
    print(f'PASS  {len(result["swipes"])} dispatches and {len(result["suppressed"])} no-action cases')
    print(f"PASS  {replay_restart()} restart comparisons with a held swipe and the next fresh gesture")
    print("Offline replay, synthetic frames. Nothing was sent to a desktop.")
