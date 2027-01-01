"""Unprivileged Linux graphics checks. Run all native driver calls in short-lived child processes."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import linkage
from .common import Problem, require

WIDTH, HEIGHT, FRAMES = 96, 64, 3


def driver(value):
    value = value.casefold()
    if any(
        v in value for v in ("llvmpipe", "lavapipe", "softpipe", "swrast", "swiftshader", "software rasterizer")
    ):
        return "software"
    if any(v in value for v in ("venus", "virtio", "virgl", "zink", "gfxstream")):
        return "bridge"
    if any(v in value for v in ("panvk", "panfrost", "mali", "immortalis")):
        return "arm-gpu"
    return "unknown"


def vulkan_summary(text):
    # Never include UUIDs, device names, driver paths or other raw tool output.
    blocks = re.split(r"^GPU[0-9]+:\s*$", text, flags=re.MULTILINE)[1:]
    devices = []
    for block in blocks[:32]:
        lines = re.findall(
            r"^\s*(deviceType|deviceName|driverName)[ \t]*=[ \t]*([^\r\n]+)", block, re.MULTILINE
        )
        if not lines:
            continue
        value = " ".join(v for _, v in lines)
        cpu = any(k == "deviceType" and v.strip().endswith("_CPU") for k, v in lines)
        devices.append("software" if cpu else driver(value))
    return devices


def draw():
    """Check an RGBA8 GLES2 pbuffer at three different color arrangements."""
    import ctypes as c

    ptr, num, uint = c.c_void_p, c.c_int, c.c_uint
    egl = c.CDLL("libEGL.so.1")
    gl = c.CDLL("libGLESv2.so.2")

    def bind(lib, name, result, *args):
        fn = getattr(lib, name)
        fn.argtypes = list(args)
        fn.restype = result
        return fn

    def ints(*n):
        return (num * len(n))(*n)

    display = bind(egl, "eglGetPlatformDisplay", ptr, uint, ptr, ptr)(0x31DD, None, None)
    require(display and bind(egl, "eglInitialize", uint, ptr, ptr, ptr)(display, None, None), "initialize")
    config = ptr()
    count = num()
    attributes = ints(0x3033, 1, 0x3040, 4, 0x3024, 8, 0x3023, 8, 0x3022, 8, 0x3021, 8, 0x3038)
    choose = bind(egl, "eglChooseConfig", uint, ptr, ptr, ptr, num, ptr)
    require(choose(display, attributes, c.byref(config), 1, c.byref(count)) and count.value == 1, "config")
    require(bind(egl, "eglBindAPI", uint, uint)(0x30A0), "api")
    buffer = bind(egl, "eglCreatePbufferSurface", ptr, ptr, ptr, ptr)(
        display, config, ints(0x3057, WIDTH, 0x3056, HEIGHT, 0x3038)
    )
    context = bind(egl, "eglCreateContext", ptr, ptr, ptr, ptr, ptr)(
        display, config, None, ints(0x3098, 2, 0x3038)
    )
    current = bind(egl, "eglMakeCurrent", uint, ptr, ptr, ptr, ptr)
    require(buffer and context and current(display, buffer, buffer, context), "context")
    label = bind(gl, "glGetString", c.c_char_p, uint)(0x1F01) or b""
    enable = bind(gl, "glEnable", None, uint)
    area = bind(gl, "glScissor", None, num, num, num, num)
    color = bind(gl, "glClearColor", None, c.c_float, c.c_float, c.c_float, c.c_float)
    clear = bind(gl, "glClear", None, uint)
    read = bind(gl, "glReadPixels", None, num, num, num, num, uint, uint, ptr)
    error = bind(gl, "glGetError", uint)
    pixels = (c.c_uint8 * (WIDTH * HEIGHT * 4))()
    colors = ((255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (255, 255, 0, 255))
    errors = []
    enable(0x0C11)
    for frame in range(FRAMES):
        palette = colors[frame:] + colors[:frame]
        for index, rgba in enumerate(palette):
            area(index % 2 * WIDTH // 2, index // 2 * HEIGHT // 2, WIDTH // 2, HEIGHT // 2)
            color(*(n / 255 for n in rgba))
            clear(0x4000)
        read(0, 0, WIDTH, HEIGHT, 0x1908, 0x1401, pixels)
        require(not error(), "readback")
        expected = b"".join(
            (bytes(palette[i]) * (WIDTH // 2) + bytes(palette[i + 1]) * (WIDTH // 2)) * (HEIGHT // 2)
            for i in (0, 2)
        )
        actual = bytes(pixels)
        errors.append(sum(expected[i : i + 4] != actual[i : i + 4] for i in range(0, len(actual), 4)))
    current(display, None, None, None)
    bind(egl, "eglDestroyContext", uint, ptr, ptr)(display, context)
    bind(egl, "eglDestroySurface", uint, ptr, ptr)(display, buffer)
    bind(egl, "eglTerminate", uint, ptr)(display)
    return {"renderer": driver(label.decode("utf-8", "ignore")), "mismatches": errors}


def child():
    require(sys.platform == "linux" and os.geteuid() != 0, "unprivileged Linux only")
    try:
        result = draw()
    except Problem as error:
        result = {"error": str(error)}
    except (OSError, AttributeError, ImportError):
        result = {"error": "library"}
    print(json.dumps(result))


def probe(argv):
    try:
        result = subprocess.run(
            argv,
            timeout=25,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
            env={**os.environ, "LC_ALL": "C", "MESA_SHADER_CACHE_DISABLE": "true"},
        )
    except subprocess.TimeoutExpired:
        return "timeout", ""
    except OSError:
        return "unavailable", ""
    if result.returncode or len(result.stdout) > 2**20:
        return "failed", ""
    return "ok", result.stdout.decode("utf-8", "replace")


def graphics():
    require(sys.platform == "linux" and os.geteuid() != 0, "请在运行中的 Linux 内用普通桌面账号执行。")
    vk = shutil.which("vulkaninfo")
    state, output = probe([vk, "--summary"]) if vk else ("unavailable", "")
    adapters = vulkan_summary(output)
    if state == "ok" and not adapters:
        state = "unknown"
    code = "import sys; sys.path.insert(0,sys.argv[1]); from deploy.graphics import child; child()"
    status, data = probe([sys.executable, "-IB", "-c", code, str(Path(__file__).resolve().parents[1])])
    draw_result = {"state": status, "renderer": "unknown", "mismatches": [], "pixels_per_frame": WIDTH * HEIGHT}
    if status == "ok":
        try:
            decoded = json.loads(data)
        except ValueError:
            decoded = {}
        if not isinstance(decoded, dict):
            decoded = {}
        label = decoded.get("renderer")
        errors = decoded.get("mismatches")
        if (
            label in ("software", "arm-gpu", "bridge", "unknown")
            and isinstance(errors, list)
            and len(errors) == FRAMES
            and all(type(n) is int and 0 <= n <= WIDTH * HEIGHT for n in errors)
        ):
            draw_result.update(
                renderer=label, mismatches=errors, state="mismatch" if any(errors) else "verified"
            )
        else:
            stage = decoded.get("error")
            known = ("library", "initialize", "config", "api", "context", "readback")
            draw_result.update(state=stage if stage in known else "failed")
    return {"vulkan": {"state": state, "adapters": adapters}, "gles": draw_result, "venus": linkage.scan()}


def describe(result):
    draw = result["gles"]
    labels = {
        "software": "软件渲染",
        "arm-gpu": "识别到 ARM 图形驱动",
        "bridge": "图形转接路径",
        "unknown": "驱动类型未知",
    }
    vk = "、".join(labels[v] for v in result["vulkan"]["adapters"]) or "未能确认可用设备"
    if draw["state"] == "verified":
        output = f"{len(draw['mismatches'])} 帧，每帧 {draw['pixels_per_frame']} 个像素，逐像素一致"
    elif draw["state"] == "mismatch":
        output = "画面不符，错误像素数 " + str(draw["mismatches"])
    else:
        output = "未完成，检查系统的 EGL 和 GLES 库及当前会话（" + draw["state"] + "）"
    return "\n".join(
        [
            linkage.describe(result["venus"]),
            "Vulkan 枚举 · " + vk,
            "GLES 离屏绘图 · " + labels[draw["renderer"]] + "，" + output + "。",
            "枚举到的设备与实际绘图路径可能不同。此测试不能证明桌面、游戏使用了硬件加速。",
        ]
    )
