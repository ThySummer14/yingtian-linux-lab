"""A transport-bound local ADB client. Never include serials or raw diagnostics in reports."""

import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from .assets import CATALOG
from .common import Problem, parse_json, require

PROPS = {
    "codename": "ro.product.device",
    "maker": "ro.product.manufacturer",
    "model": "ro.product.model",
    "api": "ro.build.version.sdk",
    "abi": "ro.product.cpu.abi",
    "build": "ro.build.version.incremental",
    "hyperos": "ro.mi.os.version.incremental",
    "locked": "ro.boot.flash.locked",
    "emulator": "ro.kernel.qemu",
    "boot_emulator": "ro.boot.qemu",
    "boot": "sys.boot_completed",
    "surface": "init.svc.surfaceflinger",
    "zygote": "init.svc.zygote",
}
FIRMWARE = re.compile(r"(?:OS|V)[0-9]+(?:\.[0-9]+){2,4}\.[A-Z]{7,10}")
SDK_SIZE = 4 * 1024 * 1024


def adb_binary():
    path = shutil.which("adb")
    if path:
        return path
    for env in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if os.environ.get(env):
            path = Path(os.environ[env]) / "platform-tools" / "adb"
            if path.is_file():
                return str(path)
    for root in (Path.home() / "Library/Android/sdk", Path.home() / "Android/Sdk"):
        path = root / "platform-tools/adb"
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    raise Problem("未找到 adb。请安装 Android SDK Platform-Tools，或先运行 demo。")


def connections(raw):
    lines = raw.strip().splitlines()
    require(lines and lines[0].strip() == "List of devices attached", "ADB 未返回有效设备列表。")
    rows = {}
    for line in lines[1:]:
        if not line.strip():
            continue
        items = line.split()
        match = re.search(r"\btransport_id:([1-9]\d*)\b", line)
        require(len(items) >= 2 and match, "ADB 设备状态异常或工具过旧，请更新 Platform-Tools 后重连。")
        number = int(match[1])
        require(number not in rows, "ADB 连接编号发生冲突，请重连。")
        rows[number] = (items[0], items[1])
    return rows


def select(rows, number=None):
    require(rows, "没有检测到安卓设备。离线查看示例请用 demo。")
    if number is None:
        require(len(rows) == 1, "检测到多台设备，请拔掉其他设备，或用 devices 查看编号后指定 --transport。")
        number = next(iter(rows))
    require(number in rows, "设备连接已变化，请重新选择。")
    serial, state = rows[number]
    require(state != "unauthorized", "安卓设备尚未授权这台电脑，请在设备上核对连接。")
    require(state == "device", "设备离线或处于其他模式，请回到安卓并重新连接。")
    return number, serial


class Bridge:
    def __init__(self, port=5037):
        require(type(port) is int and 1 <= port <= 65535, "ADB 端口不合法。")
        self.prefix = [adb_binary(), "-H", "127.0.0.1", "-P", str(port)]

    def run(self, args, timeout=16, **options):
        try:
            result = subprocess.run(
                [*self.prefix, *args],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=False,
                **options,
            )
        except subprocess.TimeoutExpired:
            raise Problem("ADB 超时。设备状态待确认，请重连并重新检查，不要直接重复写入。") from None
        return result.returncode, result.stdout

    def devices(self):
        rc, output = self.run(["devices", "-l"], stdin=subprocess.DEVNULL)
        require(rc == 0, "无法联系本地 ADB 服务。请先确认 adb devices 可用。")
        return connections(output.decode("utf-8", "replace"))

    def connect(self, transport=None):
        number, serial = select(self.devices(), transport)
        return Device(self, number, serial)


class Device:
    def __init__(self, bridge, number, serial):
        self.bridge, self.number, self._serial = bridge, number, serial

    def same(self):
        require(
            select(self.bridge.devices(), self.number) == (self.number, self._serial),
            "原设备已断开，操作已中止。",
        )

    def args(self, command):
        return ["-t", str(self.number), "shell", "-T", command]

    def shell(self, command, timeout=16, payload=None):
        kw = {"stdin": subprocess.DEVNULL} if payload is None else {"input": payload}
        rc, out = self.bridge.run(self.args(command), timeout, **kw)
        require(len(out) <= SDK_SIZE, "设备返回数据量异常。")
        return rc, out.decode("utf-8", "replace").strip()

    def query(self, command):
        code, out = self.shell(command)
        return out if code == 0 else ""

    def properties(self):
        raw = self.query(
            "; ".join("getprop " + v for v in PROPS.values()) + "; am get-current-user; echo __END__"
        )
        lines = raw.splitlines()
        require(len(lines) == len(PROPS) + 2 and lines[-1] == "__END__", "无法完整读取设备属性。")
        props = dict(zip(PROPS, lines))
        props["user"] = lines[-2]
        return identity(props)

    def package(self, key):
        item = CATALOG[key]
        name = item["package"]
        rc, listing = self.shell("cmd package list packages -u --show-versioncode --user 0 " + name)
        if rc:
            return "unknown"
        if not listing:
            return "absent"
        match = re.fullmatch(r"package:" + re.escape(name) + r"\s+versionCode:(\d+)", listing)
        if not match:
            return "unknown"
        if match[1] != str(item["version_code"]):
            return "different"
        result = self.query("pm path --user 0 " + name)
        apk = re.fullmatch(r"package:(/data/app/[-_+=~a-zA-Z0-9./]+/base\.apk)", result)
        if not apk or ".." in apk[1]:
            return "unknown"
        actual = self.query("sha256sum " + shlex.quote(apk[1])).split()
        if not actual or not re.fullmatch(r"[0-9a-f]{64}", actual[0]):
            return "unknown"
        return "exact" if actual[0] == item["sha256"] else "different"

    def scan(self, *, extended=False):
        self.same()
        summary = self.properties()
        raw = self.query("cmd gpu vkjson")
        summary.update(
            input_service={"Service input: found": True, "Service input: not found": False}.get(
                self.query("service check input")
            ),
            wifi_enabled={"1": True, "0": False}.get(self.query("settings get global wifi_on")),
            display_size=display_size(self.query("wm size")),
            battery_percent=bounded_int(self.query("cmd battery get level"), 100),
            battery_deci_c=battery_temperature(self.query("cmd battery get temp")),
            memory_kib=memory(self.query("head -n 1 /proc/meminfo")),
            free_kib=free_space(self.query("df -k /data")),
            lse=atomics(self.query("grep '^Features' /proc/cpuinfo")),
            page_size=bounded_int(self.query("getconf PAGE_SIZE"), 65536),
            gpu=gpu(raw),
            packages={k: self.package(k) for k in ("idroid", "switcher")},
        )
        from .inspection import boot_observation, capture

        boot = boot_observation(self, summary["locked"])
        if boot["state"] == "conflict":
            summary["locked"] = None
        if extended:
            extra = capture(self, summary, raw, boot)
            self.same()
            return summary, extra
        self.same()
        return summary


def bounded_int(value, limit):
    if isinstance(value, str) and re.fullmatch("[0-9]{1,15}", value) and 0 <= int(value) <= limit:
        return int(value)
    return None


def display_size(value):
    match = re.fullmatch(
        r"Physical size: ([1-9]\d{0,4}x[1-9]\d{0,4})(?:\r?\nOverride size: ([1-9]\d{0,4}x[1-9]\d{0,4}))?", value
    )
    if match:
        return match[2] or match[1]
    return None


def battery_temperature(value):
    if re.fullmatch(r"-?\d{1,4}", value) and -500 <= int(value) <= 1200:
        return int(value)
    return None


def identity(props):
    def valid(val, yes, no):
        return True if val == yes else False if val == no else None

    codename = props["codename"].casefold()
    maker = props["maker"].casefold()
    abi = props["abi"]
    firmwares = {p for p in (props["build"], props["hyperos"]) if FIRMWARE.fullmatch(p)}
    return {
        "device": "yingtian" if codename == "yingtian" else ("other" if codename else None),
        "maker": "Xiaomi" if maker == "xiaomi" else ("other" if maker else None),
        "model": "M367FC" if props["model"].upper() == "M367FC" else None,
        "api": bounded_int(props["api"], 999),
        "abi": "arm64-v8a" if abi == "arm64-v8a" else ("other" if abi else None),
        "firmware": next(iter(firmwares)) if len(firmwares) == 1 else None,
        "emulator": "1" in (props["emulator"], props["boot_emulator"]),
        "locked": valid(props["locked"], "1", "0"),
        "owner": props["user"] == "0" if props["user"].isdigit() else None,
        "booted": valid(props["boot"], "1", "0"),
        "surface": valid(props["surface"], "running", "stopped"),
        "zygote": valid(props["zygote"], "running", "stopped"),
    }


def memory(raw):
    match = re.fullmatch(r"MemTotal:\s+(\d+) kB", raw)
    return bounded_int(match[1], 2**34) if match else None


def free_space(raw):
    # The mount name can be /data/user/0 even when df was asked for /data.
    lines = raw.splitlines()
    if len(lines) == 2:
        fields = lines[-1].split()
        if len(fields) == 6 and fields[-1].startswith("/data") and re.fullmatch(r"\d+%", fields[-2]):
            return bounded_int(fields[3], 2**40)
    return None


def atomics(raw):
    lines = raw.splitlines()
    if lines and all(l.startswith("Features") and ":" in l for l in lines):
        return all("atomics" in l.split() for l in lines)
    return None


def gpu(raw):
    """Re-use the two pinned driver rules. Report no strings from device properties."""
    if len(raw) > SDK_SIZE:
        return []
    phase2 = str(Path(__file__).resolve().parents[1] / "idroid" / "phase2")
    sys.path.insert(0, phase2)
    try:
        from vk_report import report

        return report(parse_json(raw))
    except (Problem, ValueError, OverflowError, RecursionError):
        return []
    finally:
        sys.path.pop(0)
