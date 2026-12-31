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
            and "phase=isolated" in Path("/proc/cmdline").read_text().split()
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
            and "WAYLAND_DISPLAY" not in os.environ,
            "Reader can reach the session runtime")
    allowed = {gesture: byte for byte, gesture in ACTIONS.items()}
    sync = api["sync_touch_devices"]

    def send(fingers, direction):
        code = allowed.get((fingers, direction))
        if code:
            os.write(1, code)

    def checked_sync(selector, trackers):
        sync(selector, trackers)
        require(len(trackers) == 1 and next(iter(trackers.values())).dev.path == str(node),
                "Expected exactly one synthetic panel")
        print("reader-ready", file=sys.stderr, flush=True)

    # Reuse the pinned helper's event loop, orientation handling and recognizer.
    # Restrict discovery to the virtual device provided by this guest.
    api["evdev"].list_devices = lambda writable=True: [] if writable else [str(node)]
    api["dispatch_gesture"] = send
    api["sync_touch_devices"] = checked_sync
    return api["main"]()


def dispatch(node, api):
    pipe_end(0, os.O_RDONLY)
    require(os.getuid() == 65534 and grp.getgrnam("omarchy-touch").gr_gid not in os.getgroups(),
            "The dispatch process should have no reader group")
    require(not os.access(node, os.R_OK)
            and not os.access(node, os.W_OK), "Unexpected dispatcher panel access")
    only, = json.loads(subprocess.check_output(["hyprctl", "-j", "instances"], timeout=5))
    os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = only["instance"]
    print("dispatcher-ready", flush=True)
    while code := os.read(0, 1):
        api["dispatch_gesture"](*decode(code))
        print(code.decode("ascii"), flush=True)
    print("eof", flush=True)
    return 0


if __name__ == "__main__":
    panel = guest()
    functions = runpy.run_path("/usr/lib/loa/touch-gestures.py")["main"].__globals__
    mode, = sys.argv[1:]
    sys.exit({"read": read_panel, "dispatch": dispatch}[mode](panel, functions))
