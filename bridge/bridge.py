"""Compare a Wayland client with a second compositor on a synthetic touchscreen."""
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import time

from PIL import Image

from inputs import check_guest, create, ev, run

check_guest()
assert not Path("/dev/tty1").exists()
out = Path("/out")
runtime = Path(os.environ["XDG_RUNTIME_DIR"])
session = dict(os.environ, LIBGL_ALWAYS_SOFTWARE="1", GALLIUM_DRIVER="llvmpipe", LP_NUM_THREADS="2",
               OMARCHY_TINY="1", HYPRLAND_NO_RT="1", HYPRLAND_NO_SD_NOTIFY="1",
               LIBSEAT_BACKEND="seatd", XDG_SEAT="seat0", XDG_SESSION_TYPE="wayland",
               XDG_CURRENT_DESKTOP="Hyprland", QT_QPA_PLATFORM="wayland")
session["PATH"] = session["OMARCHY_PATH"] + "/bin:" + session["PATH"]
identity = ["setpriv", "--reuid=65534", "--regid=65534", "--no-new-privs"]
outer = [*identity, "--groups=render,video,seat"]
client = [*identity, "--clear-groups"]
config = Path(session["HOME"]) / ".config/hypr/hyprland.lua"
run(*outer, "mkdir", "-p", str(config.parents[1]), str(runtime / "hypr"))
run(*outer, "cp", "-R", "config/hypr", str(config.parent))
wm = ["dbus-run-session", "--", "Hyprland", "--config", str(config)]
results = {}


@contextmanager
def process(args, env, name):
    with (out / name).open("w") as log:
        p = subprocess.Popen(args, env=env, stdout=log, stderr=subprocess.STDOUT,
                             start_new_session=True)
        try:
            yield p
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)
                try:
                    p.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait(timeout=3)


def wait_for(pred, proc, seconds=8):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit and proc.poll() is None:
        found = pred()
        if found:
            return found
        time.sleep(.05)
    return None


def tap(panel, count):
    panel.write(ev.EV_KEY, ev.BTN_TOUCH, 1)
    for i in range(count):
        for code, value in [(ev.ABS_MT_SLOT, i), (ev.ABS_MT_TRACKING_ID, count * 10 + i),
                            (ev.ABS_MT_POSITION_X, 102000 + 7500 * i),
                            (ev.ABS_MT_POSITION_Y, 170400)]:
            panel.write(ev.EV_ABS, code, value)
    panel.syn()
    time.sleep(.13)
    for i in range(count):
        panel.write(ev.EV_ABS, ev.ABS_MT_SLOT, i)
        panel.write(ev.EV_ABS, ev.ABS_MT_TRACKING_ID, -1)
    panel.write(ev.EV_KEY, ev.BTN_TOUCH, 0)
    panel.syn()
    time.sleep(.28)


def display_socket(exclude=None):
    return next((f.name for f in runtime.glob("wayland-*") if f.is_socket() and f.name != exclude), None)


def visible(env):
    # Compare an in-memory frame of the outer guest to the known solid test color.
    # A live socket alone cannot demonstrate successful presentation.
    raw = subprocess.check_output([*client, "grim", "-t", "ppm", "-"], env=env, timeout=6)
    with Image.open(io.BytesIO(raw)) as frame:
        points = [frame.getpixel((frame.width * i // 10, frame.height * j // 10))
                  for i in range(3, 8) for j in range(3, 8)]
        return sum(max(abs(a - b) for a, b in zip(p, (38, 200, 171))) < 8 for p in points) >= 8


def test_clients(panel, socket):
    env = dict(session, WAYLAND_DISPLAY=socket)
    results["tty1"] = Path("/dev/tty1").exists()
    results["no_extra_groups"] = run(*client, "id", "-G").split() == ["65534"]
    for key, flag, node in [("raw_input", "-r", panel.device.path), ("seat", "-w", "/run/seatd.sock")]:
        assert Path(node).exists()
        status = subprocess.run([*client, "test", flag, node]).returncode
        assert status == 1, (key, status)
        results[key] = False
    results["empty"] = visible(env)
    with process([*client, "/run/window"], env, "window.txt") as proc:
        def text():
            return (out / "window.txt").read_text()

        assert wait_for(lambda: "submitted=yes" in text(), proc)
        time.sleep(.8)
        results["visible"] = visible(env)
        for count in (1, 2, 3, 4):
            tap(panel, count)
        print(text(), flush=True)
        lines = text().splitlines()
        results.update(touch="wl_touch=yes" in lines, dmabuf="dmabuf=yes" in lines,
                       submitted="submitted=yes" in lines, cancelled=lines.count("cancelled"),
                       contacts=[int(x.split("=")[1]) for x in lines if x.startswith("contacts=")])
    time.sleep(.4)
    results["cleared"] = not visible(env)
    for label, rights in [("isolated", client), ("render", [*identity, "--groups=render"])]:
        with process([*rights, *wm], env, label + ".log") as inner:
            sock = wait_for(lambda: display_socket(socket), inner)
            time.sleep(.4)
            ok = False
            if sock and inner.poll() is None:
                result = subprocess.run([*rights, "wayland-info"], env=dict(env, WAYLAND_DISPLAY=sock),
                                        timeout=4, capture_output=True)
                ok = result.returncode == 0 and b"xdg_wm_base" in result.stdout
            assert ok and inner.poll() is None, label
            with process([*rights, "/run/window"], dict(env, WAYLAND_DISPLAY=sock), label + ".txt") as win:
                log = out / (label + ".txt")
                submitted = bool(wait_for(lambda: "submitted=yes" in log.read_text(), win, seconds=3))
                time.sleep(.8)
                seen = visible(env)
                for count in (1, 2, 3, 4):
                    tap(panel, count)
                messages = log.read_text().splitlines()
                results[label] = {
                    "connected": ok, "submitted": submitted, "visible": seen, "wl_touch": "wl_touch=yes" in messages,
                    "contacts": [int(x.split("=")[1]) for x in messages if x.startswith("contacts=")],
                    "allocation_denied": "DRM_IOCTL_MODE_CREATE_DUMB failed: Permission denied"
                    in (out / (label + ".log")).read_text(),
                }
                print(label, results[label], flush=True)
        time.sleep(.4)
    (out / "bridge.json").write_text(json.dumps(results, indent=2) + "\n")


with create(0x0050, "touch") as panel:
    run("udevadm", "settle", "--timeout=10")
    with process(["seatd", "-g", "seat"], dict(os.environ, SEATD_VTBOUND="0"), "seat.log") as seat:
        assert wait_for(lambda: Path("/run/seatd.sock").is_socket(), seat)
        with process([*outer, *wm], session, "outer.log") as parent:
            socket = wait_for(display_socket, parent)
            assert socket
            time.sleep(.8)
            test_clients(panel, socket)
            assert parent.poll() is None
