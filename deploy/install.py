"""Fresh installs of two digest-pinned, ordinary APKs. No Android settings changes."""

import re

from . import assets
from .common import Problem, require


def restrictions(info):
    issues = []
    if info["emulator"] or info["device"] != "yingtian" or info["maker"] != "Xiaomi":
        issues.append("需要连接小米平板 9 Pro Max（yingtian）真机。")
    if info["abi"] != "arm64-v8a":
        issues.append("需要 ARM64 安卓系统。")
    if info["owner"] is not True:
        issues.append("请切回安卓主用户。")
    if not all(info[k] is True for k in ("booted", "surface", "zygote")):
        issues.append("安卓尚未完全启动，或显示、应用服务状态不明。")
    return issues


def authorize(device, previous=None):
    device.same()
    current = device.properties()
    blockers = restrictions(current)
    require(not blockers, " ".join(blockers))
    if previous is not None:
        require(all(previous[k] == v for k, v in current.items()), "设备属性发生变化，已中止。")
    return current


def package_issues(info, key):
    issues = restrictions(info)
    api = info["api"]
    if api is None or api < (31 if key == "switcher" else 26):
        issues.append("Android 版本未知或低于此 APK 的最低要求。")
    state = info["packages"][key]
    if state in ("unknown", "different"):
        issues.append("包已存在但内容不同，或无法确认安装状态。保留原应用。")
    free = info["free_kib"]
    if free is None or free * 1024 < assets.CATALOG[key]["size"]:
        issues.append("剩余空间不足或无法读取。")
    return issues


def fresh_install(device, key, payload):
    """Used after the retail gate, or inside a disposable, isolated test AVD."""
    require(device.package(key) == "absent", "包状态变化，取消安装。")
    device.same()
    rc, message = device.shell(
        f"cmd package install -R --user 0 -S {len(payload)}", payload=payload, timeout=150
    )
    if rc or message != "Success":
        reason = re.search(r"\bINSTALL_(?:PARSE_)?FAILED_[A-Z_]{1,60}\b", message)
        reason = reason[0] if reason else "由系统拒绝或结果未知"
        raise Problem(f"安装未确认成功（{reason}）。请先重新扫描。")
    device.same()
    require(device.package(key) == "exact", "安装后无法核实 APK，保留设备现状。请重新扫描。")
    return "verified"


def install(device, cache, key, apply=False, apksigner=None):
    require(key in ("switcher", "idroid"), "仅支持清单中的安卓应用。")
    info = device.scan()
    item = assets.CATALOG[key]
    result = {"package": item["package"], "sha256": item["sha256"], "scope": "apk-only"}
    if info["packages"][key] == "exact":
        return dict(result, state="already-installed")
    blockers = package_issues(info, key)
    require(not blockers, " ".join(blockers))
    payload = assets.read(cache, key)
    if apksigner:
        assets.certificate(payload, item, apksigner)
    if not apply:
        return dict(result, state="preview")
    authorize(device, info)
    return dict(result, state=fresh_install(device, key, payload))
