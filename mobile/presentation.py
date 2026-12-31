"""Compare GLES client samples with pixels on the guest compositor's output."""
import io
from pathlib import Path
import select
import subprocess
import time

from PIL import Image

from clockcheck import guard, require
from graphics import BASE, CPU_TARGET, PACKAGES, VTEST, ZINK, run_as
from inputs import tap

TOP_DOWN = [(0, 0, 255), (255, 255, 0), (255, 0, 0), (0, 255, 0)]


def visible(env, frame, proc):
    deadline = time.monotonic() + 3
    while True:
        if proc.poll() is not None:
            return False
        try:
            raw = subprocess.check_output([*run_as(), "grim", "-t", "ppm", "-"], env=env, timeout=3)
        except subprocess.TimeoutExpired:
            print("Capture timeout", frame, flush=True)
            return False
        with Image.open(io.BytesIO(raw)) as image:
            w, h = image.size
            samples = [image.getpixel((w * x // 4, h * y // 4)) for y in (1, 3) for x in (1, 3)]
        expected = [TOP_DOWN[i ^ (frame % 2)] for i in range(4)]
        if all(abs(a - b) <= 6 for rgb, ref in zip(samples, expected) for a, b in zip(rgb, ref)):
            return True
        if time.monotonic() >= deadline:
            print("Mismatched samples", samples, flush=True)
            return False
        time.sleep(.1)


def test_window(desk, label, pixels=None, number=0, between=None, panel=None):
    guard(("resume",))
    env = {**BASE, "SDL_VIDEO_DRIVER": "wayland", "XDG_SESSION_TYPE": "wayland",
           "XDG_RUNTIME_DIR": desk.env["XDG_RUNTIME_DIR"], "WAYLAND_DISPLAY": desk.env["WAYLAND_DISPLAY"]}
    require(env["XDG_RUNTIME_DIR"] == "/run/lab", "Expected the test compositor")
    if label in ("venus", "default"):
        if (PACKAGES / "omarchy").is_dir():
            commands = list(CPU_TARGET)
        else:
            commands = ["env", "LIBGL_ALWAYS_SOFTWARE=1", *[k + "=" + v for k, v in {**ZINK, **VTEST}.items()]]
        if label == "venus":
            commands.append("MESA_VK_WSI_DEBUG=sw")
    else:
        commands = ["env", "LIBGL_ALWAYS_SOFTWARE=1", "GALLIUM_DRIVER=llvmpipe"]
    server = Path("/out/server.log")
    offset = server.stat().st_size
    args = ["/run/present"] if pixels is None else ["/run/present", "--copy"]
    result = {"swaps": [], "visible": []}
    with open("/out/" + label + "-window.log", "w") as log, subprocess.Popen(
            [*run_as(), *commands, *args], env=env, cwd="/",
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, bufsize=0) as proc:
        def line():
            require(select.select([proc.stdout], [], [], 8)[0], "Wayland client timed out")
            return proc.stdout.readline().decode().strip()

        try:
            if pixels is not None:
                require(len(pixels) == proc.stdin.write(pixels), "Short pixel transfer")
            first = line()
            if pixels is not None:
                require(first == "source=rgba" and line() == "copy", "No copy")
                result = {"frame": number, "visible": visible(env, number, proc)}
            elif first.startswith("renderer="):
                result["renderer"] = first.partition("=")[2]
                version = line()
                require(version.startswith("version="), "Missing GL version")
                result["version"] = version.partition("=")[2]
                for i in range(3 if between else 2):
                    if i:
                        if between:
                            between(i)
                        proc.stdin.write(b"N")
                    if line() != "swap=" + str(i):
                        break
                    result["swaps"].append(i)
                    result["visible"].append(visible(env, i, proc))
                    if not result["visible"][-1]:
                        break
                    if panel is not None:
                        require(not select.select([proc.stdout], [], [], .05)[0], "Stale tap")
                        tap(panel, 1)
                        pair = [line(), line()]
                        require(pair == ["down", "up"] and not select.select([proc.stdout], [], [], .15)[0],
                                "Expected a single tap")
                        result.setdefault("taps", []).append(pair)
            proc.stdin.close()
            try:
                result["exit"] = proc.wait(timeout=6)
            except subprocess.TimeoutExpired:
                if label != "default" or result["visible"] != [False]:
                    raise
                # A rejected buffer can stall this client. Preserve the timeout
                # and the harness intervention, then check a new client.
                result["shutdown_timeout"] = True
                proc.kill()
                result["exit"] = proc.wait(timeout=3)
        finally:
            if proc.poll() is None:
                proc.kill()
    if label in ("venus", "default"):
        errors = Path(f"/out/{label}-window.log").read_text()
        result["attach_error"] = "invalid arguments for wl_surface" in errors and ".attach" in errors
        result["blob_error"] = b"virgl_renderer_resource_create_blob which failed" in server.read_bytes()[offset:]
    print("Presentation", label, result, flush=True)
    return result


def setup():
    guard(("resume",))
    subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "/lab/guest/present.c",
                    "-lSDL3", "-lGLESv2", "-o", "/run/present"], timeout=20, check=True)


def compare(desk):
    print("Monitor", [{k: m.get(k) for k in ("name", "width", "height", "dpmsStatus", "disabled")}
                      for m in desk.query("monitors")], flush=True)
    return {"direct": test_window(desk, "direct"), "venus": test_window(desk, "venus")}
