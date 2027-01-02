"""Classify a local WAYLAND_DEBUG=client trace. Never print or persist log text."""

import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from .common import Problem, regular, require

MAX_BYTES = 64 * 1024 * 1024
MAX_LINE = 64 * 1024
MAX_LINES = 500000
MAX_OBJECTS = 65536
READ_ERROR = "请提供本地普通文件，不能是链接、空文件或超过 64 MiB。"

# libwayland prints either @ or # before object IDs. TID and event queue names
# are not connection identifiers. Ignore their contents, titles and all paths.
_CALL = re.compile(
    r"\s*\[\s*(?:[0-9]{1,15}|[0-9]{2}:[0-9]{2}:[0-9]{2})\.[0-9]{1,9}\]\s+"
    r"(?:TID#[0-9]+ +)?(?:\{[^}\r\n]*\} +)?(?:(->|discarded) +)?"
    r"([a-z0-9_]+)[@#]([0-9]{1,10})\.([a-z0-9_]+)\("
)
_COLOR = re.compile(r"\033\[[0-9;]{0,20}m")
_ID = r"[@#]([1-9][0-9]{0,9})"
_INT = r", *-?[0-9]{1,10}"
_PARAMS = "zwp_linux_buffer_params_v1"
_EVENTS = {"delete_id", "failed", "created", "error"}
_ARGS = {
    "wl_display.get_registry": "new id wl_registry" + _ID,
    "wl_display.sync": "new id wl_callback" + _ID,
    "wl_display.delete_id": r"([1-9][0-9]{0,9})",
    "wl_display.error": ".*",
    "wl_compositor.create_surface": "new id wl_surface" + _ID,
    "xdg_wm_base.get_xdg_surface": "new id xdg_surface" + _ID + r", *wl_surface" + _ID,
    "xdg_surface.get_toplevel": "new id xdg_toplevel" + _ID,
    "wl_shm_pool.create_buffer": "new id wl_buffer" + _ID + _INT * 5,
    _PARAMS + ".create_immed": "new id wl_buffer" + _ID + _INT * 4,
    _PARAMS + ".create": r"[0-9]{1,10}" + _INT * 3,
    _PARAMS + ".created": "new id wl_buffer" + _ID,
    _PARAMS + ".failed": "",
    "wl_surface.attach": r"(?:wl_buffer" + _ID + "|nil)" + _INT * 2,
    "wl_surface.commit": "",
}
for _kind in ("wl_surface", "wl_buffer", "xdg_surface", "xdg_toplevel", _PARAMS):
    _ARGS[_kind + ".destroy"] = ""


def _counts():
    return {"dmabuf": 0, "shm": 0, "unknown": 0}


def _route(counts):
    if counts["unknown"]:
        return "unknown"
    if counts["dmabuf"]:
        return "mixed" if counts["shm"] else "dmabuf"
    return "shm" if counts["shm"] else "unknown"


@dataclass
class _Buffer:
    source: str
    live: bool = True


class _Surface:
    pending = None
    window = None


class _Trace:
    def __init__(self):
        self.objects = {}
        self.windows = []
        self.buffers = dict.fromkeys(("create_immed", "create", "created", "failed", "shm"), 0)
        self.all = _counts()
        self.top = _counts()
        self.attach = self.commit = self.requests = 0
        self.warnings = set()

    def add(self, number, kind, value=None):
        # Separate connections can start with the same ID even for one app.
        if number in self.objects or number == 1:
            self.warnings.add("ambiguous")
        require(len(self.objects) < MAX_OBJECTS, "并存对象过多，请使用较短的单应用记录。")
        self.objects[number] = (kind, value)

    def get(self, number, expected):
        kind, value = self.objects.get(number, (None, None))
        if kind and kind != expected:
            self.warnings.add("ambiguous")
            return None
        return value

    def retire(self, number, expected=None):
        kind, value = self.objects.pop(number, (None, None))
        if expected and kind and kind != expected:
            self.warnings.add("ambiguous")
        if kind == "wl_buffer":
            # A pending buffer destroyed before commit has unspecified effect.
            value.live = False
        elif kind in ("xdg_surface", "xdg_toplevel", "wl_surface") and value:
            value.window = None

    def consume(self, line):
        match = _CALL.match(line)
        if not match:
            return
        arrow, interface, raw, method = match.groups()
        spec = _ARGS.get(interface + "." + method)
        if spec is None:
            if not line.endswith(")"):
                self.warnings.add("incomplete")
            return
        args = re.fullmatch(spec + r"\)", line[match.end() :])
        if not args or (arrow == "->") == (method in _EVENTS):
            self.warnings.add("format")
            return
        number = int(raw)
        ids = [int(v) if v is not None else None for v in args.groups()]
        if (
            not 0 < number <= 0xFFFFFFFF
            or any(v and v > 0xFFFFFFFF for v in ids)
            or (number == 1) != (interface == "wl_display")
        ):
            self.warnings.add("format")
            return
        if arrow == "discarded" and method != "failed":
            return
        if arrow == "->":
            self.requests += 1
        if method == "error":
            self.warnings.add("protocol_error")
        elif method == "delete_id":
            self.retire(ids[0])
        elif method == "destroy":
            self.retire(number, interface)
        elif method == "get_registry":
            self.add(ids[0], "wl_registry")
        elif method == "sync":
            self.add(ids[0], "wl_callback")
        elif method == "create_surface":
            self.add(ids[0], "wl_surface", _Surface())
        elif method == "get_xdg_surface":
            self.add(ids[0], "xdg_surface", self.get(ids[1], "wl_surface"))
        elif method == "get_toplevel":
            surface = self.get(number, "xdg_surface")
            self.add(ids[0], "xdg_toplevel", surface)
            if surface is None:
                self.warnings.add("incomplete")
            elif surface.window is not None:
                self.warnings.add("ambiguous")
            else:
                if surface.pending:
                    self.warnings.add("incomplete")
                surface.window = _counts()
                self.windows.append(surface.window)
        elif method == "create_buffer":
            self.buffers["shm"] += 1
            self.add(ids[0], "wl_buffer", _Buffer("shm"))
        elif interface == _PARAMS:
            self.dmabuf(number, method, ids)
        else:
            self.submit(number, method, ids)

    def dmabuf(self, number, method, ids):
        self.buffers[method] += 1
        if method == "create":
            self.add(number, _PARAMS, "waiting")
        elif method == "create_immed":
            buffer = _Buffer("dmabuf")
            self.add(number, _PARAMS, buffer)
            self.add(ids[0], "wl_buffer", buffer)
        elif method == "created":
            if self.get(number, _PARAMS) == "waiting":
                self.objects[number] = (_PARAMS, "done")
                self.add(ids[0], "wl_buffer", _Buffer("dmabuf"))
            else:
                self.warnings.add("incomplete")
        elif method == "failed":
            # Even create_immed can receive a late failed event.
            pending = self.get(number, _PARAMS)
            if isinstance(pending, _Buffer):
                pending.live = False
            self.retire(number, _PARAMS)
            self.warnings.add("failed")

    def submit(self, number, method, ids):
        surface = self.get(number, "wl_surface")
        if surface is None:
            self.warnings.add("incomplete")
            surface = _Surface()
            self.add(number, "wl_surface", surface)
        if method == "attach":
            self.attach += 1
            # Replacing an uncommitted attach, including with nil, cancels it.
            surface.pending = None
            if ids[0] is not None:
                surface.pending = self.get(ids[0], "wl_buffer") or _Buffer("unknown")
            return
        self.commit += 1
        buffer, surface.pending = surface.pending, None
        if buffer is not None:
            route = buffer.source if buffer.live else "unknown"
            self.all[route] += 1
            if surface.window is not None:
                surface.window[route] += 1
                self.top[route] += 1

    def result(self):
        require(self.requests, "没有读到 WAYLAND_DEBUG=client 请求，请检查日志格式与采集范围。")
        for kind, obj in self.objects.values():
            if (kind == _PARAMS and obj == "waiting") or (kind == "wl_surface" and obj.pending):
                self.warnings.add("pending")
        valid = not self.warnings.intersection({"ambiguous", "format", "protocol_error"})
        windows = dict(_counts(), mixed=0)
        for counts in self.windows:
            windows[_route(counts)] += 1
        return {
            "state": "unknown" if self.warnings else _route(self.top),
            "buffers": self.buffers,
            "attach": self.attach,
            "commit": self.commit,
            "submissions": self.all if valid else None,
            "window_submissions": self.top if valid else None,
            "windows": windows if valid else None,
            "warnings": sorted(self.warnings),
        }


def inspect(path):
    """Read one bounded, regular file. All emitted values are counts or fixed labels."""
    trace = _Trace()
    try:
        path = Path(path)
        require(regular(path), READ_ERROR)
        flags = (
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_BINARY", 0)
        )
        with os.fdopen(os.open(path, flags), "rb") as stream:
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= MAX_BYTES, READ_ERROR)
            size = lines = 0
            while True:
                raw = stream.readline(MAX_LINE + 1)
                if not raw:
                    break
                size += len(raw)
                lines += 1
                require(
                    size <= MAX_BYTES and len(raw) <= MAX_LINE and lines <= MAX_LINES and b"\0" not in raw,
                    "请使用较短的纯文本记录，最多 50 万行，单行不能超过 64 KiB。",
                )
                line = _COLOR.sub("", raw.decode("ascii", "replace").rstrip("\r\n"))
                if not raw.endswith(b"\n") and not line.endswith(")"):
                    trace.warnings.add("incomplete")
                trace.consume(line)
            require(size == info.st_size, "记录仍在写入或不完整，请采集结束后再检查。")
    except (ValueError, OSError, TypeError):
        raise Problem(READ_ERROR) from None
    return trace.result()


_WARNINGS = {
    "ambiguous": "对象编号发生冲突，可能混有多条连接。不要拼接进程或多次运行的记录。",
    "format": "关键消息方向或格式异常，请单独采集客户端日志。",
    "protocol_error": "出现 Wayland 协议错误，不能确认窗口路径。",
    "failed": "发现 DMA-BUF 创建失败。即使已发出提交请求，也不能据此确认导入成功。",
    "incomplete": "记录不完整，可能缺少对象的创建或关联信息。",
    "pending": "仍有未完成的创建或挂接，请从应用启动持续采集到正常退出。",
}


def describe(data):
    status = {
        "dmabuf": "观察到 DMA-BUF 提交请求",
        "shm": "观察到 wl_shm 提交请求",
        "mixed": "两种提交请求都出现过",
        "unknown": "无法判断",
    }
    b = data["buffers"]
    lines = [
        "Wayland 顶层窗口 · " + status[data["state"]],
        (
            f"DMA-BUF 立即创建请求 {b['create_immed']}，异步请求 {b['create']}，"
            f"异步创建事件 {b['created']}，失败事件 {b['failed']}。wl_shm 创建请求 {b['shm']}。"
        ),
        f"客户端发出的请求共 attach {data['attach']} 次，commit {data['commit']} 次。",
    ]
    if data["windows"] is not None:
        for key, name in (("submissions", "全部表面"), ("window_submissions", "直接顶层窗口")):
            c = data[key]
            lines.append(
                f"{name}的非空挂接并提交 · DMA-BUF {c['dmabuf']}，wl_shm {c['shm']}，来源未知 {c['unknown']}。"
            )
        w = data["windows"]
        lines.append(
            f"窗口数 · 仅观察到 DMA-BUF {w['dmabuf']}，仅观察到 wl_shm {w['shm']}，"
            f"两者皆有 {w['mixed']}，无法判断 {w['unknown']}。"
        )
    else:
        lines.append("无法可靠关联编号，已省略按表面和窗口配对的统计。")
    lines.extend(_WARNINGS[key] for key in data["warnings"])
    if data["state"] == "unknown" and not data["warnings"]:
        lines.append("缺少可归属的完整提交，或有来源未知的窗口缓冲区。请核对应用是否以 Wayland 原生窗口运行。")
    lines.append(
        "窗口结论只覆盖直接对应 xdg_toplevel 的表面。无法证明实际上屏、GPU 加速、零拷贝或帧率。原始日志可能含私密信息，请勿分享。"
    )
    return "\n".join(lines)
