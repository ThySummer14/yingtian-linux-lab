"""Plans are advisory. No report, sample, JSON file or HTML page grants write access."""

from . import VERSION, assets
from .common import read_json, require
from .device import FIRMWARE, display_size
from .install import package_issues, restrictions

FIRMWARE_NOTE = "OS4.0.21.0.XBMCNXM"
CASES = ("reference", "limited", "update", "wrong-device", "return-failed", "existing")
LABELS = {"stop": "先解决", "check": "需确认", "ok": "已核对", "note": "说明"}
PACKAGES = {
    "absent": "未安装",
    "exact": "与锁定包一致",
    "different": "其他版本或文件不同",
    "unknown": "无法确认",
}
CACHE_LABELS = {"missing": "未准备", "invalid": "文件异常", "verified": "已核验"}
GIB = 1024 * 1024
SCHEMA = 1


def example(case):
    """Illustrative fields. The model, firmware and Vulkan IDs are public observations."""
    require(case in CASES, "找不到示例。")
    info = {
        "device": "yingtian",
        "maker": "Xiaomi",
        "model": "M367FC",
        "api": 37,
        "firmware": FIRMWARE_NOTE,
        "abi": "arm64-v8a",
        "emulator": False,
        "locked": True,
        "owner": True,
        "booted": True,
        "surface": True,
        "input_service": True,
        "wifi_enabled": True,
        "display_size": "3408x2272",
        "battery_percent": 82,
        "battery_deci_c": 316,
        "zygote": True,
        "memory_kib": 15 * GIB,
        "free_kib": 128 * GIB,
        "lse": True,
        "page_size": 4096,
        "gpu": [
            {
                "driver_id": 9,
                "driver_version": 0x0E000000,
                "conflict": False,
                "state": "match",
                "shader_int64": True,
                "max_compute_invocations": 1024,
            }
        ],
        "packages": {"idroid": "absent", "switcher": "absent"},
    }
    if case == "limited":
        info.update(memory_kib=4 * GIB, free_kib=10 * GIB)
    elif case == "update":
        info.update(firmware=None, gpu=[])
    elif case == "wrong-device":
        info.update(device="other", maker="other", model=None, firmware=None, abi="other", gpu=[])
    elif case == "return-failed":
        info.update(surface=False, zygote=None, input_service=False, wifi_enabled=False)
    elif case == "existing":
        info["packages"] = {"idroid": "different", "switcher": "exact"}
    return info


def item(level, label, body):
    return {"level": level, "label": label, "body": body}


def record(info, source):
    return {"schema": SCHEMA, "source": source, "device": info}


def read_record(file):
    obj = read_json(file)
    require(
        isinstance(obj, dict)
        and set(obj) == {"schema", "source", "device"}
        and type(obj["schema"]) is int
        and obj["schema"] == SCHEMA
        and obj["source"] in ("adb", *CASES),
        "请选择由工具导出的 device.json。",
    )
    info = obj["device"]
    require(isinstance(info, dict) and info.keys() == example("reference").keys(), "设备字段不完整。")
    enums = {
        "maker": ["Xiaomi", "other", None],
        "device": ["yingtian", "other", None],
        "model": ["M367FC", None],
        "abi": ["arm64-v8a", "other", None],
    }
    valid = all(info[k] in allowed for k, allowed in enums.items())
    valid &= all(
        info[k] is None or type(info[k]) is bool
        for k in ("owner", "locked", "booted", "surface", "zygote", "lse", "input_service", "wifi_enabled")
    )
    valid &= type(info["emulator"]) is bool
    display = info["display_size"]
    valid &= display is None or (
        isinstance(display, str) and display_size("Physical size: " + display) == display
    )
    temp = info["battery_deci_c"]
    valid &= temp is None or type(temp) is int and -500 <= temp <= 1200
    valid &= all(
        info[k] is None or type(info[k]) is int and 0 <= info[k] <= limit
        for k, limit in (
            ("memory_kib", 2**34),
            ("free_kib", 2**40),
            ("page_size", 65536),
            ("api", 999),
            ("battery_percent", 100),
        )
    )
    valid &= info["firmware"] is None or (
        isinstance(info["firmware"], str) and bool(FIRMWARE.fullmatch(info["firmware"]))
    )
    pkg = info["packages"]
    valid &= (
        isinstance(pkg, dict)
        and set(pkg) == {"switcher", "idroid"}
        and all(isinstance(s, str) and s in PACKAGES for s in pkg.values())
    )
    require(valid, "设备记录不符合脱敏格式。")
    gpu = info["gpu"]
    require(isinstance(gpu, list) and len(gpu) <= 64, "GPU 记录异常。")
    for row in gpu:
        require(
            isinstance(row, dict)
            and row.keys() == example("reference")["gpu"][0].keys()
            and row["state"] in ("match", "unknown", "different")
            and type(row["conflict"]) is bool
            and (not row["conflict"] or row["state"] == "unknown")
            and (row["state"] != "match" or (row["driver_id"], row["driver_version"]) == (9, 0x0E000000))
            and (type(row["shader_int64"]) is bool or row["shader_int64"] is None)
            and all(
                row[k] is None or type(row[k]) is int and 0 <= row[k] < 2**32
                for k in ("driver_version", "driver_id", "max_compute_invocations")
            ),
            "GPU 记录异常。",
        )
    return obj


def size(kib):
    return "未知" if kib is None else f"{kib / GIB:.1f} GiB"


def storage(kib):
    return "未知" if kib is None else f"{kib * 1024 / 10**9:.1f} GB"


def space(info, gb):
    free = info["free_kib"]
    flag = "check" if free is None else ("ok" if free * 1024 >= gb * 10**9 else "stop")
    available = storage(free)
    if gb == 14:
        body = f"当前 {available}。上游估算约需 14 GB 用于构建，建议为软件和项目另留空间。"
    else:
        download, required = ("10.5", "39.5") if gb == 50 else ("13.7", "51.3")
        body = (
            f"当前 {available}。工具按项目说明的 {gb} GB 规划。"
            f"模拟器中 27.2.1 向导显示下载 {download} GB、需要 {required} GB 可用空间，实际以设备自检为准。"
        )
    return item(flag, "可用空间", body)


def graphics(info):
    devices = info["gpu"]
    if len(devices) != 1 or devices[0]["conflict"]:
        return item("check", "图形驱动", "系统未给出唯一、一致的 Vulkan 记录，请运行应用内检查。")
    row = devices[0]
    if row["shader_int64"] is False or (
        row["max_compute_invocations"] is not None and row["max_compute_invocations"] < 384
    ):
        return item("check", "图形驱动", "这套系统驱动可能无法运行所测版本的 GPU 路径。请看应用自检。")
    if row["state"] == "match":
        return item("note", "图形驱动", "与 O3 的已知修正规则相符。保持自动选择，仍需验证窗口和笔触。")
    return item("check", "图形驱动", "未确认命中所测的 O3 修正规则。首次保留自动选择，先测画面。")


def package_check(info, cache, key):
    installed = info["packages"][key]
    name = assets.CATALOG[key]["name"]
    if installed == "exact":
        return item("ok", "应用已安装", f"{name} 内容一致，跳过安装。")
    if installed != "absent":
        return item("stop", "保留原应用", PACKAGES[installed] + "。本工具只做首次安装，不替换已有版本。")
    level = {"missing": "check", "invalid": "stop", "verified": "ok"}[cache[key]]
    return item(level, "本机安装包", name + " · " + CACHE_LABELS[cache[key]] + "。安卓上尚未安装。")


def route(info, cache, slug):
    shared = restrictions(info)
    checks = []
    if shared:
        checks.append(item("stop", "安卓环境", " ".join(shared)))
    firmware = info["firmware"]
    if info["input_service"] is not True:
        checks.append(
            item(
                "stop" if info["input_service"] is False else "check",
                "安卓输入服务",
                "未确认输入服务可用。请先检查触控和键盘。",
            )
        )
    if firmware == FIRMWARE_NOTE:
        checks.append(item("note", "系统版本", "与社区记录的显示测试版本相同，未验证启动权限或整机兼容性。"))
    else:
        checks.append(
            item("check", "系统版本", "与已收录的显示测试版本不同或无法识别。请重新核对，勿据此降级。")
        )
    if slug == "linux":
        name, detail, variant = "Linux", "Omarchy", "BoomJY " + assets.CATALOG["linux"]["tag"]
        if info["api"] != 37:
            checks.append(item("check", "安卓版本", "作者记录的是 Android 17，当前版本不在这项记录内。"))
        checks.extend(
            [
                space(info, 14),
                package_check(info, cache, "switcher"),
                item(
                    {"missing": "check", "invalid": "stop", "verified": "ok"}[cache["linux"]],
                    "部署文件",
                    CACHE_LABELS[cache["linux"]] + "。原始压缩包不含 Linux 根文件系统。",
                ),
                item("check", "启动条件", "需要已有的临时 root 环境及完整 Linux 用户空间。未探测或申请权限。"),
                item(
                    "check", "切换与恢复", "先另存画稿并验证备份。退出后检查安卓界面、触控、网络和已保存文件。"
                ),
            ]
        )
        action = "核对启动条件，提前准备 Linux 文件。切换器本身无法启动完整桌面。"
        if cache["linux"] != "verified" or cache["switcher"] != "verified":
            commands = ["prepare linux --fetch", "stage-linux --dest .work/omarchy"]
        else:
            commands = ["stage-linux --dest .work/omarchy", "check-stage --dest .work/omarchy"]
    else:
        pad = slug == "ipados"
        name, detail, variant = ("iPadOS" if pad else "macOS"), "iDroid", assets.CATALOG["idroid"]["tag"]
        checks.extend([space(info, 50 if pad else 65), package_check(info, cache, "idroid")])
        value = info["memory_kib"]
        mem = "check" if value is None else ("ok" if value * 1024 >= 6 * 10**9 else "stop")
        checks.append(item(mem, "系统可见内存", size(value) + "。上游要求至少 6 GB，建议 8 GB。"))
        if info["lse"] is not True:
            checks.append(
                item(
                    "stop" if info["lse"] is False else "check",
                    "CPU 指令",
                    "未确认 ARM64 LSE，请以应用检测为准。",
                )
            )
        if info["api"] is None or info["api"] < 30:
            checks.append(item("check", "安卓版本", "硬件图形路径需要 Android 11 或更高版本及受支持的驱动。"))
        checks += [
            graphics(info),
            item(
                "check",
                "应用内设置",
                "使用 iDroid 向导核对系统来源、空间与图形检测。"
                + ("另测主屏、笔压和图标显示。" if pad else "macOS 支持仍在实验阶段，请实测拖窗和常用应用。"),
            ),
        ]
        action = "与另一套 Apple 系统共用 iDroid，只需安装一次。先在应用内检查兼容性。"
        commands = []
        if cache["idroid"] != "verified" and info["packages"]["idroid"] == "absent":
            commands.append("prepare idroid --fetch")
        if info["packages"]["idroid"] == "absent" and not package_issues(info, "idroid"):
            commands.append("install idroid")
    if any(x["level"] == "stop" for x in checks):
        status = "stop"
        action = "先处理下方标出的阻碍。检查结果不代表系统已启动。"
        commands = []
    else:
        status = "check"
    return {
        "slug": slug,
        "title": name,
        "detail": detail,
        "variant": variant,
        "checks": checks,
        "status": status,
        "action": action,
        "commands": commands,
    }


def compare(before, after):
    keys = (
        "maker",
        "device",
        "abi",
        "api",
        "firmware",
        "locked",
        "page_size",
        "owner",
        "booted",
        "surface",
        "zygote",
        "input_service",
        "wifi_enabled",
        "display_size",
        "gpu",
    )

    def change(key):
        return after[key] - before[key] if before[key] is not None and after[key] is not None else None

    unknown = [key for key in keys if any(i[key] is None or i[key] == [] for i in (before, after))]
    return {
        "changed": [k for k in keys if k not in unknown and before[k] != after[k]],
        "unknown": unknown,
        "services": all(after[k] is True for k in ("booted", "surface", "zygote", "input_service")),
        "battery_points": change("battery_percent"),
        "temperature_deci_c": change("battery_deci_c"),
        "free_kib": change("free_kib"),
        "packages": [k for k in before["packages"] if after["packages"][k] != before["packages"][k]],
    }


def build(snapshot, cache, previous=None, replay=False, *, extra=None):
    from .inspection import review

    info = snapshot["device"]
    source = snapshot["source"]
    if previous is not None:
        require(
            previous["source"] == source and previous["device"]["emulator"] == info["emulator"],
            "示例、模拟器与真实设备之间不能混合对比。",
        )
    routes = [route(info, cache, k) for k in ("linux", "macos", "ipados")]
    return {
        "version": VERSION,
        "source": source,
        "replay": replay,
        "device": info,
        "cache": cache,
        "routes": routes,
        "inspection": review(snapshot, extra),
        "comparison": compare(previous["device"], info) if previous is not None else None,
    }
