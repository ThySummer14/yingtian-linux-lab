"""Runs *inside* the disposable userspace as uid 65534, not on Android or macOS."""

import hashlib
import json
import os
import platform
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "/")
import art
import weston


def call(*cmd, seconds=30, env=None, trace=None):
    with Path(trace or "/dev/null").open("wb") as logs:
        out = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=logs,
            timeout=seconds,
            env=env,
            check=False,
        )
    if out.returncode:
        # Fixed program name only. Never export client debug output or paths.
        raise RuntimeError(f"{Path(cmd[0]).name} exited with status {out.returncode}")
    return out.stdout


def diagnostic(*args):
    return json.loads(call("/usr/bin/python3", "-IB", "/yingtian.pyz", *args, "--json", seconds=60))


def movie():
    # Two software control paths. No Android codec, no timings and no audio.
    result = {}
    for codec, container in (("libx264", "h264"), ("libx265", "hevc")):
        dest = "local." + container
        options = ["-x265-params", "pools=1:frame-threads=1"] if codec == "libx265" else []
        call(
            "/usr/bin/ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=128x96:rate=8:duration=1",
            "-frames:v",
            "8",
            "-threads",
            "2",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            codec,
            "-preset",
            "ultrafast",
            *options,
            dest,
        )
        pixels = call(
            "/usr/bin/ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            dest,
            "-map",
            "0:v",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "pipe:1",
        )
        size = 128 * 96
        assert len(pixels) == size * 8
        distinct = {pixels[k : k + size] for k in range(0, len(pixels), size)}
        assert all(min(frame) < 50 and max(frame) > 190 for frame in distinct)
        result[codec] = len(distinct)
    return result


def code():
    Path("demo.py").write_text("print(sum(range(10)))\n")
    assert call("/usr/bin/python3", "-IB", "demo.py") == b"45\n"
    call("/usr/bin/git", "init", "-q")
    call("/usr/bin/git", "add", "--", "demo.py")
    assert call("/usr/bin/git", "show", ":demo.py") == Path("demo.py").read_bytes()
    return True


def run():
    assert os.getuid() == os.getgid() == 65534 and os.getgroups() == []
    assert platform.machine() == "aarch64" and [n for i, n in socket.if_nameindex()] == ["lo"]
    for name in ("blender", "krita", "weston", "git", "python3", "magick", "ffmpeg"):
        with (Path("/usr/bin") / name).open("rb") as f:
            assert f.read(4) == b"\x7fELF", name
    result = {
        "version": platform.python_version(),
        "workflow": code(),
        "user": os.getuid(),
        "isolated": True,
        "arch": platform.machine(),
    }
    result["codec_frames"] = movie()
    assert len(diagnostic("samples", "--dest", "cards")["sha256"]) == 6
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    sock = "desk"
    proc = subprocess.Popen(
        [
            "/usr/bin/weston",
            "--backend=headless",
            "--shell=kiosk-shell.so",
            # No user desktop, only a guest-private Wayland socket and synthetic frames.
            "--debug",
            "--logger-scopes=log,proto",
            "--idle-time=0",
            "--renderer=gl",
            "--width=960",
            "--height=640",
            "--no-config",
            "--socket=" + sock,
            "--idle-time=0",
            "--log=/tmp/work/display.log",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            if (runtime / sock).is_socket() or proc.poll() is not None:
                break
            time.sleep(0.1)
        assert (runtime / sock).is_socket() and proc.poll() is None
        os.environ.update(WAYLAND_DISPLAY=sock, XDG_SESSION_TYPE="wayland", QT_QPA_PLATFORM="wayland")
        for cmd in ("linux-session", "linux-graphics"):
            result[cmd] = diagnostic(cmd)
        call(
            "/usr/bin/krita",
            "--export",
            "--export-filename",
            "/tmp/work/rings.png",
            "/tmp/work/cards/layers.ora",
            seconds=50,
        )
        reference = call("/usr/bin/magick", "cards/reference.png", "-depth", "8", "rgba:-")
        exported = call("/usr/bin/magick", "rings.png", "-depth", "8", "rgba:-")
        result["sample_pixels"] = len(reference) // 4 if reference == exported else 0
        expected = art.make()
        call(
            "/usr/bin/krita",
            "--export",
            "--export-filename",
            "/tmp/work/layers.png",
            "/tmp/work/layers.ora",
            seconds=50,
        )
        got = call("/usr/bin/magick", "layers.png", "-depth", "8", "rgba:-")
        result["layers"] = len(got) // 4 if got == expected else 0
        output = call(
            "/usr/bin/blender",
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--threads",
            "3",
            "--python-exit-code",
            "7",
            "--python",
            "/scene.py",
            seconds=90,
        )
        result["reopened"] = b"REOPEN_OK" in output
        pixels = call("/usr/bin/magick", "render.png", "-depth", "8", "rgba:-")
        center = (32 * 96 + 48) * 4
        result["cycles"] = bool(
            b"RENDER_OK" in output
            and len(pixels) == 96 * 64 * 4
            and not pixels[3]
            and pixels[center + 3] == 255
            and pixels[center + 2] > pixels[center]
        )
        result["model"] = b"MODEL_OK" in output
        custom = Path("/custom/blender-one")
        assert (
            hashlib.sha256(custom.read_bytes()).hexdigest()
            == "397b1c798861bc0fad470c914ddfe8796be3508b8afde49ee0edbbcbae71ab83"
        )
        result["custom"] = b"Blender 5." in call(custom, "--version")
        for label, exe, backend in (
            ("stock", "/usr/bin/blender", "OPENGL"),
            ("milin", custom, "VULKAN"),
            ("vk", "/usr/bin/blender", "VULKAN"),
            ("gl", custom, "OPENGL"),
        ):
            flags = dict(os.environ, BACKEND=backend, WAYLAND_DEBUG="client")
            offset = Path("display.log").stat().st_size
            ui = call(
                exe,
                "--disable-autoexec",
                "--no-window-focus",
                "--window-geometry",
                "0",
                "0",
                "800",
                "560",
                "--gpu-backend",
                backend.lower(),
                "--threads",
                "3",
                "--python-exit-code",
                "8",
                "/tmp/work/block.blend",
                "--python",
                "/view.py",
                seconds=65,
                env=flags,
                trace=label + ".log",
            )
            with Path("display.log").open("rb") as f:
                f.seek(offset)
                fragment = f.read(8 * 1024**2)
                assert not f.read(1)
            connections, events = weston.toplevel(fragment.decode("utf-8", "replace").splitlines())
            Path("window.log").write_text(events, encoding="ascii")
            server = diagnostic("linux-buffers", "window.log")
            result[label + "_connections"] = connections
            result[label + "_server"] = server["state"]
            result[label + "_composed"] = ui.splitlines().count(b"COMPOSED_OK")
            assert server["window_submissions"]["shm"] >= len(art.SEQUENCE)
            files = sorted(Path(".").glob("view*.rgba"))
            frames = [p.read_bytes() for p in files]
            for i, file in enumerate(files):
                file.rename(f"{label}{i}.rgba")
            result[label] = (
                len(set(frames))
                if (b"ADAPTER " + backend.encode() + b" llvmpipe") in ui
                and len(frames) == 4
                and all(art.matches(buf, i) for i, buf in enumerate(frames))
                else 0
            )
            result[label + "_stale"] = (
                bool(frames) and not art.matches(frames[0], 1) and not art.matches(frames[0], 3)
            )
            trace = diagnostic("linux-buffers", label + ".log")
            result[label + "_trace"] = trace["state"]
            result[label + "_warnings"] = trace["warnings"]
            result[label + "_submitted"] = bool((trace["window_submissions"] or {}).get("shm"))
            print("viewport", label, result[label], trace["state"], file=sys.stderr)
        result["desktop_alive"] = proc.poll() is None
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=8)
        else:
            raise RuntimeError("Window server stopped")
    print(json.dumps(result))


if __name__ == "__main__":
    run()
