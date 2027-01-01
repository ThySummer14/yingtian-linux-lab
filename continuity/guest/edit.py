"""Exercise Vim in real Wayland terminals only inside the diskless resume guest."""

import io
import json
import os
import re
import subprocess
import time
from pathlib import Path

import graphics
import route
import sleep_trial
import witness
from clockcheck import guard, require, until
from evdev import UInput
from evdev import ecodes as ev
from inputs import check_guest, create
from PIL import Image
from session_trial import as_user, desktop

COLORS = {0: "126a9b", 1: "199643", 3: "a21d6e", 5: "ef9428", 7: "6127ba", 8: "2a929c", 9: "c03633"}


def send(keys, *codes, shift=False):
    def event(code, value):
        keys.write(ev.EV_KEY, code, value)
        keys.syn()
        time.sleep(0.024)

    if shift:
        event(ev.KEY_LEFTSHIFT, 1)
    for code in codes:
        event(code, 1)
        event(code, 0)
    if shift:
        event(ev.KEY_LEFTSHIFT, 0)


def visible(desk, digit):
    raw = subprocess.check_output([*as_user(desk.user), "grim", "-t", "ppm", "-"], env=desk.env, timeout=4)
    with Image.open(io.BytesIO(raw)) as img:
        samples = img.resize((32, 24), Image.Resampling.NEAREST).getcolors(768)
        rgb = bytes.fromhex(COLORS[digit])
        matches = sum(n for n, seen in samples if all(abs(a - b) <= 6 for a, b in zip(rgb, seen)))
        return matches >= 128


def command(desk, *args):
    proc = desk.call(*args)
    require(proc.returncode == 0, "Guest command failed " + proc.stderr[-285:])
    return proc.stdout


def edit(desk, keys, work, mode, cycles):
    args = ["foot", "--title=Lab"]
    if mode != "foot":
        prefix = ["env", "GALLIUM_DRIVER=llvmpipe"] if mode == "reopen" else route.session_prefix()
        args = [*prefix, "LIBGL_ALWAYS_SOFTWARE=1"]
        if mode == "venus":
            args += ["MESA_VK_WSI_DEBUG=sw"]
        args += ["alacritty", "-vv", "--title", "Lab", "-e"]
    args += [
        "vim",
        "-T",
        "xterm-256color",
        "-N",
        "-u",
        "NONE",
        "-i",
        "NONE",
        "-n",
        "-S",
        "/lab/guest/work.vim",
        "demo.py",
    ]
    log = Path("/out") / (mode + ".log")
    events = work / f".{mode}-events"
    env = dict(desk.env, XDG_SESSION_TYPE="wayland", WINIT_UNIX_BACKEND="wayland", LAB_CASE=mode)
    summary = {}
    with (
        log.open("w") as out,
        subprocess.Popen(
            [*as_user(desk.user), *args], cwd=work, env=env, stdout=out, stderr=subprocess.STDOUT
        ) as proc,
    ):
        try:

            def focused():
                active = desk.query("activewindow")
                return active.get("address") if active.get("pid") == proc.pid else None

            until(lambda: proc.poll() is not None or (events.exists() and focused()))
            if proc.poll() is None:
                summary = write(desk, keys, mode, cycles, work, proc, focused, events)
            summary["exit"] = proc.wait(timeout=4)
        except Exception:
            print(mode, events.read_text() if events.exists() else "no events", flush=True)
            print(log.read_text()[-580:], flush=True)
            raise
        finally:
            if proc.poll() is None:
                proc.terminate()

    err = log.read_text()
    if mode != "foot":
        summary["attach_error"] = "invalid arguments for wl_surface" in err and ".attach" in err
        summary["wayland"] = "Running on Wayland" in err
        (summary["renderer"],) = re.findall(r"Running on ((?:zink|llvmpipe).*)", err)
    print("terminal", mode, summary)
    return summary


def write(desk, keys, mode, cycles, work, proc, focused, events):
    window = focused()
    require(window, "No Vim window")
    # Verify continuity in the next process as well as in the active editor.
    start = {"default": 0, "venus": 0, "foot": 7, "reopen": 8}[mode]
    file = work / "demo.py"
    editor = int(events.read_text().split()[0])
    uid = Path(f"/proc/{editor}").stat().st_uid
    require(uid == 65534, "Editor should be unprivileged")
    history = []
    digits = []
    frames = 0

    def attend():
        require(proc.poll() is None and focused() == window, "Lost terminal focus")
        require(Path(f"/proc/{editor}/comm").read_text().strip() == "vim", "Editor exited")

    def check(digit):
        nonlocal frames
        attend()
        digits.append(digit)
        history.append(f"{editor} {int(bool(history))} print(6*{digit})")
        until(lambda: events.read_text().splitlines() == history, 3)
        until(lambda: visible(desk, digit), 3)
        frames += 1
        require(file.read_text() == f"print(6*{start})\n", "File was saved before requested")

    check(start)
    locked = resumed = 0
    if mode in ("venus", "foot"):
        # The exact same r9 must work unlocked before it can serve as a negative control.
        send(keys, ev.KEY_R, ev.KEY_9)
        check(9)
        send(keys, ev.KEY_R, ev.KEY_1)
        check(1)
        for case, level, digit in (
            ("mid", 2048, 3),
            ("max", 4095, 5),
            ("low", 128, 7 if mode == "venus" else 8),
        ):
            with desk.lock():
                send(keys, ev.KEY_R, ev.KEY_9)
                cycles[mode + "-" + case] = sleep_trial.cycle(case, level)
                require(desk.query("monitors")[0]["dpmsStatus"], "Display did not wake")
                send(keys, ev.KEY_R, ev.KEY_9)
                time.sleep(0.1)
                require(events.read_text().splitlines() == history, "Key reached Vim while locked")
                locked += 2
            until(lambda: focused() == window)
            until(lambda: visible(desk, digits[-1]), 3)
            resumed += 1
            require(events.read_text().splitlines() == history, "Stale keys after unlocking")
            send(keys, ev.KEY_R, getattr(ev, f"KEY_{digit}"))
            check(digit)

    attend()
    send(keys, ev.KEY_Z, ev.KEY_Z, shift=True)
    require(proc.wait(timeout=6) == 0, "Terminal did not exit cleanly")
    if mode != "reopen":
        command(desk, "git", "-C", str(work), "add", "demo.py")
    staged = command(desk, "git", "-C", str(work), "show", ":demo.py")
    command(desk, "git", "-C", str(work), "diff", "--quiet", "--", "demo.py")
    require(staged == file.read_text() and events.read_text().splitlines() == history, "Unexpected final edit")
    return {
        "editor_uid": uid,
        "edits": digits,
        "locked_edits_rejected": locked,
        "same_editor": True,
        "same_window": True,
        "visible_frames": frames,
        "wake_redraws": resumed,
        "unsaved_until_exit": True,
        "staged": staged,
        "output": command(desk, "python3", str(file)).strip(),
    }


def main():
    check_guest()
    guard(("resume",))
    result = sleep_trial.initial()
    result.update(desktops=[], observers={}, protocol=[], checks=[], cycles={}, terminals={})
    require("/user.slice/lab-ui.scope" in Path("/proc/self/cgroup").read_text(), "Not a user session")
    connector = Path("/sys/class/drm/card0-Virtual-1/dpms")
    require(connector.samefile(sleep_trial.FIX / "dpms"), "Expected the DRM connector")
    until(lambda: Path("/run/seatd.sock").is_socket())
    graphics.setup(Path("/source"))
    graphics.install_clients()
    if any((graphics.PACKAGES / "omarchy").glob("vulkan-virtio-android-*:26.3.1-1-*.zst")):
        route.stable_link()
    (package,) = Path("/lab/extra").glob("alacritty-*.pkg.tar.xz")
    subprocess.run(["bsdtar", "-xf", str(package), "-C", "/", "usr"], check=True, timeout=15)
    before = witness.snapshot()
    with (
        sleep_trial.signals(result),
        create(0x0050, "touch") as panel,
        UInput({ev.EV_KEY: list(range(1, 59))}, name="Yingtian Fixture Keyboard", bustype=ev.BUS_USB) as keys,
    ):
        env = dict(os.environ, SCREEN_NODE=panel.device.path)
        with desktop(env, "nobody", result, {"reader": set()}) as desk:
            (monitor,) = desk.query("monitors")
            result["connector"] = monitor["name"]
            require(monitor["dpmsStatus"] and sleep_trial.lines("dpms") == ["On"], "Display off")
            work = Path(desk.env["HOME"]) / "project"
            command(desk, "git", "init", "-q", str(work))
            command(
                desk,
                "python3",
                "-c",
                "import sys; open(sys.argv[1], 'x').write('print(6*0)\\n')",
                str(work / "demo.py"),
            )
            with graphics.service():
                result["vulkan"] = graphics.vulkan({}, route.session_prefix())
                result["terminals"]["default"] = edit(desk, keys, work, "default", result["cycles"])
                # The upstream observer process has a 30 s alarm. One subscription per editing session.
                with desk.watch("venus"):
                    result["terminals"]["venus"] = edit(desk, keys, work, "venus", result["cycles"])
            result["no_server_after_save"] = not graphics.SOCKET.exists()
            require(result["no_server_after_save"], "Fallback needs the Venus service stopped")
            with desk.watch("foot"):
                result["terminals"]["foot"] = edit(desk, keys, work, "foot", result["cycles"])
            result["terminals"]["reopen"] = edit(desk, keys, work, "reopen", result["cycles"])
    result["counter_delta"] = witness.compare(before, witness.snapshot())["counter_delta"]
    Path("/out/mobile.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
