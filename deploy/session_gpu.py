"""Read-only clues from a user's local Linux desktop. No window or timing benchmark."""

import os
import re
import shutil
import subprocess
import sys

from . import graphics
from .common import require

# Preserve selection of local driver libraries and Venus, without inheriting log destinations.
DRIVER_ENV = (
    "HOME",
    "XAUTHORITY",
    "XDG_RUNTIME_DIR",
    "XDG_DATA_DIRS",
    "XDG_CONFIG_HOME",
    "WAYLAND_DISPLAY",
    "LD_LIBRARY_PATH",
    "LIBGL_DRIVERS_PATH",
    "LIBGL_ALWAYS_SOFTWARE",
    "LIBGL_ALWAYS_INDIRECT",
    "VK_DRIVER_FILES",
    "VK_ICD_FILENAMES",
    "VK_ADD_DRIVER_FILES",
    "VK_LOADER_DRIVERS_SELECT",
    "VK_LOADER_DRIVERS_DISABLE",
    "VTEST_SOCKET_NAME",
    "VN_PERF",
    "DRI_PRIME",
    "MESA_NO_ERROR",
    "MESA_VK_DEVICE_SELECT",
    "MESA_VK_DEVICE_SELECT_FORCE_DEFAULT_DEVICE",
    "MESA_LOADER_DRIVER_OVERRIDE",
    "GALLIUM_DRIVER",
    "__EGL_VENDOR_LIBRARY_FILENAMES",
    "__EGL_VENDOR_LIBRARY_DIRS",
    "__GLX_VENDOR_LIBRARY_NAME",
)
LABEL = {
    "unknown": "未知",
    "software": "软件渲染",
    "llvmpipe": "llvmpipe 软件渲染",
    "arm-gpu": "ARM 图形驱动",
    "mali": "Mali 驱动线索",
    "bridge": "图形转接",
    "venus": "Venus 转接",
    "zink": "Zink 转接",
    "zink-mali": "Zink / Mali 驱动线索",
    "zink-venus": "Zink 经 Venus 转接",
    "other-gpu": "其他 GPU 驱动线索",
}
STATES = {
    "skipped": "无本地会话线索，跳过",
    "unavailable": "工具不可用",
    "timeout": "超时",
    "failed": "查询未完成",
    "unknown": "未读到有效结果",
}


def _query(env, name, *args):
    tool = shutil.which(name)
    if not tool:
        return "unavailable", ""
    try:
        result = subprocess.run(
            [tool, *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=4,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "timeout", ""
    except OSError:
        return "unavailable", ""
    if result.returncode or len(result.stdout) > 2**20:
        return "failed", ""
    return "ok", result.stdout.decode("utf-8", "replace")


def _label(text, category=None):
    name = text.casefold()
    category = category or graphics.driver(name)
    # Software behind a bridge is still software. A CPU device type outranks any driver name.
    if category == "software" or graphics.driver(name) == "software":
        return "llvmpipe" if "llvmpipe" in name else "software"
    zink = "zink" in name
    if "venus" in name:
        return "zink-venus" if zink else "venus"
    if any(word in name for word in ("virtio", "virgl", "gfxstream")):
        return "bridge"
    if "mali" in name or "immortalis" in name:
        return "zink-mali" if zink else "mali"
    if zink:
        return "zink"
    if re.search(r"\b(nvidia|intel|radeon|adreno|freedreno|turnip)\b", name):
        return "other-gpu"
    return category


def _adapters(text):
    result = []
    for block in re.split(r"^GPU[0-9]+:\s*$", text, flags=re.MULTILINE)[1:33]:
        categories = graphics.vulkan_summary("GPU0:\n" + block)
        if categories:
            values = re.findall(
                r"^[ \t]*(?:deviceName|driverName|driverID)[ \t]*=[ \t]*([^\r\n]+)", block, re.MULTILINE
            )
            result.append(_label(" ".join(values), categories[0]))
    return result


def _renderers(text, platform):
    if platform == "glx":
        names = re.findall(r"^OpenGL renderer string:[ \t]*(.+)$", text, re.MULTILINE)
    else:
        # Never mix Wayland with surfaceless, X11, GBM or a fallback default display.
        sections = re.split(r"^([^\r\n]+) platform:[ \t]*$", text, flags=re.MULTILINE)
        names = []
        for title, body in zip(sections[1::2], sections[2::2]):
            if title.casefold() == platform:
                names.extend(
                    re.findall(
                        r"^OpenGL(?: (?:core|compatibility|ES) profile)? renderer:[ \t]*(.+)$",
                        body,
                        re.MULTILINE,
                    )
                )
    return list(dict.fromkeys(_label(s) for s in names))


def _desktop():
    words = set(
        re.split(
            r"[:;\s-]+",
            " ".join(
                os.environ.get(k, "") for k in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION")
            ).casefold(),
        )
    )
    kde = (
        bool({"kde", "plasma", "plasmawayland"} & words) or os.getenv("KDE_FULL_SESSION", "").lower() == "true"
    )
    hypr = "hyprland" in words or bool(os.getenv("HYPRLAND_INSTANCE_SIGNATURE"))
    return "unknown" if kde == hypr else ("kde" if kde else "hyprland")


def observe():
    require(sys.platform == "linux" and os.geteuid() != 0, "请在运行中的 Linux 桌面内用普通账号执行。")
    env = {k: os.environ[k] for k in DRIVER_ENV if k in os.environ}
    env.update(
        LC_ALL="C", MESA_SHADER_CACHE_DISABLE="true", __GL_SHADER_DISK_CACHE="0", XDG_CACHE_HOME="/dev/null"
    )
    display = os.getenv("DISPLAY", "")
    local_x = bool(re.fullmatch(r":[0-9]+(?:\.[0-9]+)?", display))
    if local_x:
        env["DISPLAY"] = display
    if "vtest" in os.getenv("VN_DEBUG", "").split(","):
        env["VN_DEBUG"] = "vtest"
    if "sw" in os.getenv("MESA_VK_WSI_DEBUG", "").split(","):
        env["MESA_VK_WSI_DEBUG"] = "sw"
    wl = bool(os.getenv("WAYLAND_DISPLAY")) or os.getenv("XDG_SESSION_TYPE") == "wayland"
    session = "wayland" if wl else ("x11" if local_x else "unknown")

    def query(enabled, *args):
        return _query(env, *args) if enabled else ("skipped", "")

    state, raw = query(wl, "wayland-info", "-i", "wp_presentation")
    feedback = "unknown"
    if state == "ok":
        feedback = (
            "advertised"
            if re.search(r"""^\s*interface:\s*['"]wp_presentation['"],""", raw, re.MULTILINE)
            else "not-seen"
        )
    wayland = {"state": state, "presentation": feedback}

    def read(state, values, key):
        return {"state": "unknown" if state == "ok" and not values else state, key: values}

    state, raw = query(True, "vulkaninfo", "--summary")
    vk = read(state, _adapters(raw), "adapters")
    state, raw = query(wl or local_x, "eglinfo", "-B", "-p", session)
    egl = dict(read(state, _renderers(raw, session), "renderers"), platform=session)
    state, raw = query(local_x, "glxinfo", "-B")
    glx = read(state, _renderers(raw, "glx"), "renderers")
    return {
        "desktop": _desktop(),
        "session": session,
        "wayland": wayland,
        "vulkan": vk,
        "egl": egl,
        "glx": glx,
        "fps": None,
    }


def describe(data):
    desktop = {"kde": "KDE", "hyprland": "Hyprland"}.get(data["desktop"], "桌面未知")
    session = {"wayland": "Wayland", "x11": "X11"}.get(data["session"], "协议未知")

    def items(group, key="renderers"):
        row = data[group]
        return "、".join(LABEL.get(s, "未知") for s in row[key]) or STATES.get(row["state"], "未知")

    wl = data["wayland"]
    feedback = {"advertised": "会话提供逐帧反馈接口", "not-seen": "未发现逐帧反馈接口"}.get(
        wl["presentation"], STATES.get(wl["state"], "未知")
    )
    return "\n".join(
        [
            f"桌面线索 · {desktop} / {session}",
            "Vulkan 可见设备 · " + items("vulkan", "adapters"),
            f"EGL 查询上下文（{session}） · " + items("egl"),
            "GLX 查询上下文（X11 或 XWayland） · " + items("glx"),
            f"Wayland · {feedback}。未采集实际帧率。",
            "各项只反映查询工具看到的驱动，无法证明桌面或应用窗口使用了硬件加速、零拷贝或已实际上屏。",
        ]
    )
