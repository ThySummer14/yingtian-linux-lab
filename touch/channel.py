"""Guest-only experiment. One synthetic panel and four one-byte gesture codes."""
import fcntl
import grp
import json
import os
from pathlib import Path
import pwd
import runpy
import stat
import subprocess
import sys

# Only these horizontal gestures are in the experiment. No coordinates, strings,
# commands or file descriptors are sent over the anonymous one-way pipe.
ACTIONS = {b"1": (3, "left"), b"2": (3, "right"), b"3": (4, "left"), b"4": (4, "right")}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def decode(code):
    require(code in ACTIONS, "Unknown gesture")
    return ACTIONS[code]


def guest():
    require(os.getuid() != 0 and Path("/lab/guest/channel.py").is_file()
            and "yingtian_lab=1" in Path("/proc/cmdline").read_text().split()
            and {"phase=isolated", "phase=session", "phase=resume"}.intersection(Path("/proc/cmdline").read_text().split())
            and Path("/sys/block/vdb/serial").read_text().strip() == "lab-input", "Lab guest only")
    node = Path(os.environ["SCREEN_NODE"])
    require(node.parent == Path("/dev/input") and node.is_char_device(), "Missing test panel")
    device = (Path("/sys/class/input") / node.name / "device").resolve()
    require(device.parent == Path("/sys/devices/virtual/input")
            and (device / "name").read_text().strip() == "Xiaomi_Touch_Input_0"
            and (device / "modalias").read_text().startswith("input:b0000v06C2p0050"),
            "Only the synthetic test device is permitted")
    require(Path("/run/seatd.sock").is_socket() and not os.access("/run/seatd.sock", os.W_OK),
            "Expected an inaccessible seat socket")
    return node


def pipe_end(fd, mode):
    require(stat.S_ISFIFO(os.fstat(fd).st_mode)
            and (fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE) == mode, "Expected a one-way pipe")


def read_panel(node, api):
    pipe_end(1, os.O_WRONLY)
    require(pwd.getpwuid(os.getuid()).pw_name == "labreader", "Unexpected reader")
    require(os.access(node, os.R_OK) and not os.access(node, os.W_OK), "Unexpected panel access")
    require(Path("/run/lab").is_dir() and not os.access("/run/lab", os.X_OK)
            and not os.access("/run/observer", os.X_OK)
            and "WAYLAND_DISPLAY" not in os.environ,
            "Reader can reach the session runtime")
    supervised = "CONTACTS" in os.environ
    if supervised:
        from contacts import fresh_tracker, guarded_selectors, require_quiet, SessionEnded
        pipe_end(0, os.O_RDONLY)
        require_quiet(0)
        api["selectors"] = guarded_selectors(0)
        if os.environ["CONTACTS"] == "fresh":
            api["TouchTracker"] = fresh_tracker(
                api["TouchTracker"], lambda tag: print(tag, file=sys.stderr, flush=True))
    allowed = {gesture: byte for byte, gesture in ACTIONS.items()}
    sync = api["sync_touch_devices"]

    def send(fingers, direction):
        code = allowed.get((fingers, direction))
        if code:
            if supervised:
                require_quiet(0)
            os.write(1, code)

    def checked_sync(selector, trackers):
        sync(selector, trackers)
        require(len(trackers) == 1 and next(iter(trackers.values())).dev.path == str(node),
                "Expected exactly one synthetic panel")
        panel = next(iter(trackers.values())).dev
        require((fcntl.fcntl(panel.fd, fcntl.F_GETFL) & os.O_ACCMODE) == os.O_RDONLY,
                "Expected a read-only panel descriptor")
        print("reader-ready", file=sys.stderr, flush=True)

    # Reuse the pinned helper's event loop, orientation handling and recognizer.
    # Restrict discovery to the virtual device provided by this guest.
    api["evdev"].list_devices = lambda writable=True: [] if writable else [str(node)]
    api["dispatch_gesture"] = send
    api["sync_touch_devices"] = checked_sync
    if not supervised:
        return api["main"]()
    try:
        return api["main"]()
    except SessionEnded:
        print("watch-ended", file=sys.stderr, flush=True)
        return 0


def dispatch(node, api):
    pipe_end(0, os.O_RDONLY)
    user = pwd.getpwuid(os.getuid()).pw_name
    runtime = os.environ["XDG_RUNTIME_DIR"]
    require((user, runtime) in {("nobody", "/run/lab"), ("observer", "/run/observer")}
            and Path(runtime).stat().st_uid == os.getuid()
            and grp.getgrnam("omarchy-touch").gr_gid not in os.getgroups(),
            "The dispatch process should have no reader group")
    require(not os.access(node, os.R_OK)
            and not os.access(node, os.W_OK), "Unexpected dispatcher panel access")
    only, = json.loads(subprocess.check_output(["hyprctl", "-j", "instances"], timeout=5))
    os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = only["instance"]
    if "CONTACTS" in os.environ:
        # At the lock barrier, EOF must also mean no pending hyprctl children.
        def finish_action(args):
            subprocess.run(args, check=True, capture_output=True, timeout=3)
        api["spawn_async"] = finish_action
        print("account=" + user, flush=True)
    print("dispatcher-ready", flush=True)
    while code := os.read(0, 1):
        api["dispatch_gesture"](*decode(code))
        print(code.decode("ascii"), flush=True)
    print("eof", flush=True)
    return 0


if __name__ == "__main__":
    panel = guest()
    if {"phase=session", "phase=resume"}.intersection(Path("/proc/cmdline").read_text().split()):
        require(os.environ.get("CONTACTS") in {"fresh", "control"}, "Missing contacts mode")
        # Python -I excludes the script directory. Only add the read-only guest fixture.
        sys.path.insert(0, "/lab/guest")
    functions = runpy.run_path("/usr/lib/loa/touch-gestures.py")["main"].__globals__
    mode, = sys.argv[1:]
    sys.exit({"read": read_panel, "dispatch": dispatch}[mode](panel, functions))
