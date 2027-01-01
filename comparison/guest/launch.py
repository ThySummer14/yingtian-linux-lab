"""Exercise the release launcher itself on virtio DRM, with no Android services."""

import json
import os
import select
import shutil
import signal
import subprocess
import time
from contextlib import nullcontext
from pathlib import Path

import graphics
import presentation
from clockcheck import guard, require
from route import BOOM, session_prefix
from session_trial import as_user


def picture(env, result, capture):
    # Use a separate llvmpipe client. Observe the compositor capture, never the host display.
    result.update(swaps=[], captured=[], capture_failed=False)
    with subprocess.Popen(
        [*as_user("nobody"), "/run/present"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        bufsize=0,
        env=dict(env, SDL_VIDEO_DRIVER="wayland", GALLIUM_DRIVER="llvmpipe", LIBGL_ALWAYS_SOFTWARE="1"),
    ) as app:

        def line():
            require(select.select([app.stdout], [], [], 6)[0], "First frame timed out")
            return app.stdout.readline().decode().strip()

        try:
            require("llvmpipe" in line() and line().startswith("version="), "Client did not start")
            for i in range(2):
                if i:
                    app.stdin.write(b"N")
                require(line() == f"swap={i}", "No client frame")
                result["swaps"].append(i)
                if capture:
                    try:
                        result["captured"].append(presentation.visible(env, i, app))
                    except subprocess.CalledProcessError:
                        result["capture_failed"] = True
                        break
                    if not result["captured"][-1]:
                        break
        finally:
            app.stdin.close()
            try:
                app.wait(timeout=5)
            except subprocess.TimeoutExpired:
                app.kill()
                raise
    result["client_exit"] = app.returncode


def test(mode):
    folder = Path("/run") / ("launch-" + mode)
    runtime = folder / "run"
    home = folder / "home"
    cfg = home / ".config/hypr"
    shutil.copytree("/source/config/hypr", cfg)
    shutil.copytree("/source/etc/xkb", cfg.parent / "xkb")
    for p in BOOM.glob("*.lua"):
        shutil.copyfile(p, cfg / p.name)
    # The isolated desktop has no vendor daemons or Android boot session.
    (cfg / "autostart.lua").write_text("-- lab\n")
    runtime.mkdir()
    for path in (home, runtime, cfg.parent, cfg):
        os.chown(path, 65534, 65534)
    runtime.chmod(0o700)
    env = {
        "PATH": "/usr/bin",
        "HOME": str(home),
        "OMARCHY_PATH": "/source",
        "USER": "nobody",
        "LOGNAME": "nobody",
        "XDG_RUNTIME_DIR": str(runtime),
        "XDG_SEAT": "seat0",
        "XDG_SESSION_TYPE": "wayland",
        "XDG_CURRENT_DESKTOP": "Hyprland",
        "XDG_SESSION_DESKTOP": "Hyprland",
        "HYPRLAND_NO_RT": "1",
        "HYPRLAND_NO_SD_NOTIFY": "1",
        "OMARCHY_TINY": "1",
        "LIBSEAT_BACKEND": "seatd",
        "LANG": "C.UTF-8",
        "AQ_BACKENDS": "drm",
        "AQ_DRM_DEVICES": "/dev/dri/card0",
        "AQ_NO_MODIFIERS": "1",
        "LP_NUM_THREADS": "3",
    }
    prefix = session_prefix() if mode != "local" else ["env", "GALLIUM_DRIVER=llvmpipe"]
    if mode != "release":
        prefix.append("LIBGL_ALWAYS_SOFTWARE=1")
    args = [
        *as_user("nobody", seat=True),
        *prefix,
        "dbus-run-session",
        "--",
        "bash",
        str(BOOM / "o3-hypr-launch"),
        "--config",
        str(cfg / "hyprland.lua"),
    ]
    log = Path("/out") / ("launch-" + mode + ".log")
    result = {"socket": False, "query": False}
    with (
        log.open("w") as file,
        subprocess.Popen(
            args, env=env, stdout=file, stderr=subprocess.STDOUT, cwd=home, start_new_session=True
        ) as client,
    ):
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and client.poll() is None:
                endpoints = list(runtime.glob("hypr/*/.socket.sock"))
                if endpoints:
                    result["socket"] = True
                    env["HYPRLAND_INSTANCE_SIGNATURE"] = endpoints[0].parent.name
                    break
                time.sleep(0.1)
            if result["socket"]:

                def query(*args):
                    return subprocess.run(
                        [*as_user("nobody"), "hyprctl", *args],
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=5,
                        check=True,
                    ).stdout.strip()

                time.sleep(0.6)
                monitors = json.loads(query("-j", "monitors"))
                result.update(
                    query=True, outputs=[m["name"] for m in monitors], config_errors=bool(query("configerrors"))
                )
                (env["WAYLAND_DISPLAY"],) = [p.name for p in runtime.glob("wayland-*") if p.is_socket()]
                picture(env, result, mode != "software_no_capture")
                if client.poll() is None:
                    try:
                        query("dispatch", "hl.dsp.exit()")
                    except subprocess.CalledProcessError:
                        if not result["capture_failed"]:
                            raise
                try:
                    client.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    print("Exit stalled", mode, result, flush=True)
        except (subprocess.SubprocessError, OSError, ValueError, RuntimeError) as exc:
            if not mode.startswith("software"):
                raise
            result["diagnostic_error"] = type(exc).__name__
        finally:
            result["exit"] = client.poll()
            if client.poll() is None:
                os.killpg(client.pid, signal.SIGTERM)
                try:
                    client.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(client.pid, signal.SIGKILL)
                    client.wait(timeout=3)
    text = log.read_text(errors="replace")
    result.update(
        abort="Hyprland terminated by signal 6" in text,
        no_device="failed to choose pdev" in text,
        drm_import_error="failed drmPrimeFDToHandle" in text,
        keyboard_option_ignored="Unrecognized RMLVO option" in text,
    )
    print("launcher", mode, result, flush=True)
    return result


def run():
    guard(("resume",))
    for name in ("o3-nopressure", "o3-aq-drm-shim"):
        path = Path("/usr/local/lib") / (name + ".so")
        require(not path.exists(), "Unexpected pre-existing preload library")
        path.parent.mkdir(exist_ok=True, parents=True)
        subprocess.run(
            ["gcc", "-O2", "-shared", "-fPIC", BOOM / (name + ".c"), "-ldl", "-o", path], check=True, timeout=20
        )
    cases = {}
    modes = ["local", "release"]
    if any((graphics.PACKAGES / "omarchy").glob("vulkan-virtio-android-*:26.3.1-1-*.zst")):
        # Also keep two explicitly variable diagnostics on the stable track.
        modes.extend(("software_no_capture", "software"))
    for mode in modes:
        with nullcontext() if mode == "local" else graphics.service():
            cases[mode] = test(mode)
    return cases
