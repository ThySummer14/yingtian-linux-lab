"""Vim swap and terminal-loss controls in the guarded synthetic guest."""

import json
import os
import re
import subprocess
import time
from pathlib import Path

import graphics
import route
import sleep_trial
from clockcheck import guard, require, until
from edit import command, send, visible
from evdev import UInput
from evdev import ecodes as ev
from inputs import check_guest, create
from session_trial import as_user, desktop

TMUX = ["tmux", "-L", "workbench", "-T", "RGB", "-f", "/dev/null"]


def recover(desk, work, prior=False):
    # A new file only. The existing demo.py and the swap file remain untouched.
    directory = "prior" if prior else "."
    target = "prior/recovered.py" if prior else "recovered.py"
    result = subprocess.run(
        [
            *as_user(desk.user),
            "vim",
            "-N",
            "-u",
            "NONE",
            "-i",
            "NONE",
            "-V1",
            "-es",
            "--cmd",
            "set directory=" + directory,
            "-r",
            "demo.py",
            "-c",
            "write " + target,
            "-c",
            "qa!",
        ],
        cwd=work,
        env=desk.env,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    recovered = work / target
    if prior:
        require("prior/demo.py.swp" in result.stderr, "Expected recovery from the isolated swap snapshot")
    data = recovered.read_text().removesuffix("\n") if not result.returncode and recovered.exists() else None
    return {"exit": result.returncode, "code": data, "missing_block": "E309:" in result.stderr}


def expect(desk, events, digit, p):
    until(lambda: desk.query("activewindow").get("pid") == p.pid, 3)
    until(lambda: events.exists() and events.read_text().splitlines()[-1].endswith(f"print(6*{digit})"), 3)
    until(lambda: visible(desk, digit), 3)


def stop(p):
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(timeout=2)


def editor_command(mode):
    args = [
        *route.session_prefix(),
        "LIBGL_ALWAYS_SOFTWARE=1",
        "MESA_VK_WSI_DEBUG=sw",
        "alacritty",
        "-vv",
        "--title",
        "Draft",
        "-e",
    ]
    if mode == "tmux":
        args += [*TMUX, "new-session", "-s", "draft"]
    args += ["vim", "-N", "-T", "xterm-256color", "-u", "NONE", "-i", "NONE"]
    if mode not in ("ordinary", "preserve", "swap"):
        args += ["-n"]
    args += ["-S", "/lab/guest/recovery.vim", "demo.py"]

    return args


def prepare(desk, keys, mode, proc, work, events, summary):
    file = work / "demo.py"
    expect(desk, events, 0, proc)
    swap, count, millis = map(int, (work / ".policy").read_text().split())
    summary["policy"] = {"swapfile": bool(swap), "updatecount": count, "updatetime_ms": millis}
    if mode == "saved":
        send(keys, ev.KEY_R, ev.KEY_5)
        expect(desk, events, 5, proc)
        send(keys, ev.KEY_SEMICOLON, shift=True)
        send(keys, ev.KEY_W, ev.KEY_ENTER)
        until(lambda: file.read_text() == "print(6*5)\n", 3)
    send(keys, ev.KEY_R, ev.KEY_7)
    expect(desk, events, 7, proc)
    if mode == "preserve":
        send(keys, ev.KEY_SEMICOLON, shift=True)
        send(keys, *(getattr(ev, "KEY_" + c) for c in "PRESERVE"), ev.KEY_ENTER)
    time.sleep(0.4)
    editor = int(events.read_text().split()[0])
    require(Path(f"/proc/{editor}/comm").read_text().strip() == "vim", "Wrong editor")
    require(Path(f"/proc/{editor}").stat().st_uid == 65534, "Expected the unprivileged editor")
    summary["disk_before"] = file.read_text().removesuffix("\n")
    _, flag, line = events.read_text().splitlines()[-1].split()
    summary["draft"] = {"modified": flag == "1", "line": line}
    swp = work / ".demo.py.swp"
    summary["swap_before"] = swp.exists()
    if swp.exists():
        # Capture what was on disk before Vim can handle the terminal loss.
        snapshot = work / "prior"
        command(desk, "mkdir", str(snapshot))
        command(desk, "cp", str(swp), str(snapshot / "demo.py.swp"))
    require(proc.poll() is None, "Terminal exited before proxy stop")

    return editor


def observe_loss(proxy, proc, desk, keys, log, summary):
    summary["proxy_stopped"] = proxy.poll() is not None and not graphics.SOCKET.exists()
    require(summary["proxy_stopped"], "Server still listening")
    if proc.poll() is None and desk.query("activewindow").get("pid") == proc.pid:
        keys.write(ev.EV_KEY, ev.KEY_LEFTCTRL, 1)
        keys.syn()
        send(keys, ev.KEY_L)
        keys.write(ev.EV_KEY, ev.KEY_LEFTCTRL, 0)
        keys.syn()
    try:
        proc.wait(timeout=1.5)
        summary["closed_by_lab"] = False
    except subprocess.TimeoutExpired:
        summary["closed_by_lab"] = True
        stop(proc)
    summary["exit"] = proc.returncode
    (summary["renderer"],) = re.findall(r"Running on (zink.*)", log.read_text())


def reattach(start, desk, keys, editor, events, file, result, summary):
    client = start(["foot", "--title=Recovered", *TMUX, "attach-session", "-t", "draft"])
    try:
        expect(desk, events, 7, client)
        with desk.watch("reattached"), desk.lock():
            result["wake"] = sleep_trial.cycle("mid", 2048)
        expect(desk, events, 7, client)
        send(keys, ev.KEY_R, ev.KEY_8)
        expect(desk, events, 8, client)
        summary["same_editor"] = {int(line.split()[0]) for line in events.read_text().splitlines()} == {editor}
        send(keys, ev.KEY_Z, ev.KEY_Z, shift=True)
        summary["foot_exit"] = client.wait(timeout=5)
        summary["continued"] = file.read_text().removesuffix("\n")
        summary["output"] = command(desk, "python3", str(file)).strip()
    finally:
        stop(client)


def session(desk, keys, mode, result):
    work = Path(desk.env["HOME"]) / ("recover-" + mode)
    command(desk, "mkdir", str(work))
    file = work / "demo.py"
    command(desk, "python3", "-c", "import sys; open(sys.argv[1], 'x').write('print(6*0)\\n')", str(file))
    env = dict(desk.env, XDG_SESSION_TYPE="wayland", WINIT_UNIX_BACKEND="wayland", LAB_CASE=mode)
    events = work / f".{mode}-events"
    log = Path("/out") / (mode + ".log")

    summary = {}
    with log.open("w") as out:

        def start(cmd):
            return subprocess.Popen(
                [*as_user(desk.user), *cmd], cwd=work, env=env, stdout=out, stderr=subprocess.STDOUT
            )

        with graphics.service() as proxy:
            proc = start(editor_command(mode))
            try:
                editor = prepare(desk, keys, mode, proc, work, events, summary)
            except Exception:
                stop(proc)
                raise
        observe_loss(proxy, proc, desk, keys, log, summary)
        process = Path(f"/proc/{editor}/comm")
        if mode != "tmux":
            until(lambda: not process.exists(), 3)
        summary["editor_running"] = process.exists()
        summary["disk_after"] = file.read_text().removesuffix("\n")
        summary["swap_after"] = (work / ".demo.py.swp").exists()
        if mode == "tmux":
            reattach(start, desk, keys, editor, events, file, result, summary)
        elif summary["swap_after"]:
            summary["prior_snapshot"] = recover(desk, work, prior=True)
            summary["recovery"] = recover(desk, work)
            if summary["recovery"]["code"] == "print(6*7)":
                summary["output"] = command(desk, "python3", str(work / "recovered.py")).strip()
            summary["original_unchanged"] = summary["disk_after"] == file.read_text().removesuffix("\n")

    print("Recovery trial", mode, summary, flush=True)
    return summary


def main():
    check_guest()
    guard(("resume",))
    require("/user.slice/lab-ui.scope" in Path("/proc/self/cgroup").read_text(), "Not a user session")
    until(lambda: Path("/run/seatd.sock").is_socket())
    graphics.setup(Path("/source"))
    graphics.install_clients()
    if any((graphics.PACKAGES / "omarchy").glob("vulkan-virtio-android-*:26.3.1-1-*.zst")):
        route.stable_link()
    for package, entries in (
        ("alacritty", ["usr"]),
        ("tmux", ["usr/bin/tmux"]),
        ("libutempter", ["usr/lib/libutempter.so.0", "usr/lib/libutempter.so.1.2.3"]),
    ):
        (archive,) = Path("/lab/extra").glob(package + "-*.pkg.tar.xz")
        subprocess.run(["bsdtar", "-xf", str(archive), "-C", "/", *entries], check=True, timeout=12)
    result = {"desktops": [], "cases": {}, "observers": {}, "protocol": [], "checks": []}
    with (
        sleep_trial.signals(result),
        create(0x0050, "touch") as panel,
        UInput({ev.EV_KEY: list(range(1, 59))}, name="Yingtian Fixture Keyboard", bustype=ev.BUS_USB) as keys,
    ):
        env = dict(os.environ, SCREEN_NODE=panel.device.path)
        with desktop(env, "nobody", result, {"reader": set()}) as desk:
            for mode in ("volatile", "saved", "ordinary", "preserve", "swap", "tmux"):
                result["cases"][mode] = session(desk, keys, mode, result)
    Path("/out/mobile.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
