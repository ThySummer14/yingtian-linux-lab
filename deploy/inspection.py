"""Bounded, read-only graphics checks. Do not join observations across adapters or sessions."""

import json
from importlib.resources import files

from continuity import android, eligibility, vulkan
from continuity.crosscheck import PROBE_LIMIT, crosscheck

from . import device, milin, plan
from .common import Problem, regular, require

GROUPS = ("observed", "below", "conflict", "unknown")
LABELS = {"observed": "符合", "below": "低于要求", "conflict": "冲突", "unknown": "未知", "unpaired": "未配对"}
PAIRING = {
    "not_supplied": "未提供独立探针",
    "metadata_conflict": "驱动字段冲突",
    "metadata_missing": "设备或版本信息不足",
    "metadata_mismatch": "驱动或设备不匹配",
    "count_mismatch": "设备数量不同",
    "loader_mismatch": "Vulkan 加载器版本不同",
    "probe_incomplete": "探针记录不完整",
    "ambiguous": "有多个可能的设备",
    "matched": "两份记录的设备及版本字段唯一对应",
}


def limited(path, limit):
    require(regular(path) and 0 < path.stat().st_size <= limit, "报告文件缺失、过大或不是普通文件。")
    with path.open("rb") as f:
        return f.read(limit + 1)


def analyze(raw, *, probe=None, source="file"):
    data = crosscheck(raw, probe)
    data["source"] = source
    data["probe_supplied"] = probe is not None
    return data


def public_sample():
    # Redacted classification of a published O3 vkjson. Never use it as device input.
    data = json.loads(files("deploy").joinpath("o3.json").read_text(encoding="utf-8"))
    data["source"] = "public-5241"
    return data


def partial(info, source):
    # The legacy export deliberately omits the raw Vulkan document.
    result = {
        "source": "summary",
        "record_source": source,
        "emulator": info["emulator"],
        "devices": [],
        "notice": "精简记录只保存两项可比较的读数。请用原扫描的 plan.json 查看当时的详情，或重新扫描。",
    }
    for index, row in enumerate(info["gpu"]):
        summary = vulkan.classify(row)
        summary["unknown"].remove("remainingVkJsonFields")
        result["devices"].append(
            {
                "index": index,
                "vulkan": summary,
                "conditional": {},
                "checks": {},
                "pairing": "metadata_conflict" if row["conflict"] else "not_supplied",
            }
        )
    return result


def boot_observation(target, locked):
    # Corroboration only. Android properties are not hardware attestation.
    avb = target.query("getprop ro.boot.verifiedbootstate")
    avb = avb if avb in ("green", "yellow", "orange") else None
    vbmeta = {"locked": True, "unlocked": False}.get(target.query("getprop ro.boot.vbmeta.device_state"))
    observed = [
        x for x in (locked, vbmeta, {"green": True, "yellow": True, "orange": False}.get(avb)) if x is not None
    ]
    state = (
        "conflict"
        if len(set(observed)) > 1
        else "unknown"
        if locked is None
        else "single"
        if len(observed) < 2
        else "consistent"
    )
    return {"verified_boot": avb, "vbmeta_locked": vbmeta, "state": state}


def boot_summary(boot, locked):
    state = {True: "BL 已锁定", False: "BL 显示未锁定", None: "BL 状态未知"}[locked]
    if boot.get("state") == "conflict":
        return "引导锁读数相互矛盾，暂不采信。请先在设备上核对。"
    note = {"consistent": "可见属性一致", "unknown": "主读数缺失", "single": "只有一项读数"}.get(
        boot.get("state"), "未交叉核对"
    )
    return state + "，" + note + "。安卓属性不能证明解锁来源或能否刷入其他系统。"


def capture(target, info, raw, boot):
    try:
        gpu = analyze(raw, source="live")
        gpu["emulator"] = info["emulator"]
    except Problem:
        info["gpu"] = []
        gpu = {
            "source": "unreadable",
            "devices": [],
            "notice": "系统未返回可核对的 Vulkan 报告。保留自动选择，请运行应用自检。",
        }
    hosts = {}
    if not info["emulator"] and info["maker"] == "Xiaomi" and info["device"] == "yingtian":
        hosts = milin.observe(target)
    return {"gpu": gpu, "host_files": hosts, "boot": boot}


def review(snapshot, extra=None):
    info = snapshot["device"]
    extra = extra or {}
    boot = extra.get("boot", {})
    hxnu = eligibility.review(snapshot)
    if boot.get("state") == "conflict":
        # A disputed unlock is never an observed prerequisite.
        hxnu = eligibility.review({**snapshot, "device": {**info, "locked": None}})
        hxnu["confirm"].insert(0, "引导锁属性矛盾，不能确认 BL 状态。")
    return {
        "gpu": extra["gpu"] if "gpu" in extra else partial(info, snapshot["source"]),
        "boot": boot,
        "boot_summary": boot_summary(boot, info["locked"]),
        "hxnu": hxnu,
        "milin": milin.assess(info, extra.get("host_files")),
    }


def command(args):
    require(args.device or args.transport is None, "连接编号仅用于 --device。")
    require(not args.probe or args.vkjson, "--probe 需要同一次采集的 --vkjson。")
    if args.device:
        target = device.Bridge().connect(args.transport)
        target.same()
        android.retail(target.properties())
        raw = target.query("cmd gpu vkjson")
        target.same()
        return analyze(raw, source="live")
    if args.scan:
        record = plan.read_record(args.scan)
        return partial(record["device"], record["source"])
    if args.example:
        return public_sample()
    probe = limited(args.probe, PROBE_LIMIT) if args.probe else None
    return analyze(limited(args.vkjson, device.SDK_SIZE), probe=probe)


def count_text(item):
    groups = item["vulkan"]
    total = sum(len(groups[k]) for k in GROUPS)
    text = f"GPU {item['index'] + 1} · {total} 项中 " + "，".join(
        f"{len(groups[k])} 项{LABELS[k]}" for k in GROUPS
    )
    if item["pairing"] == "metadata_conflict":
        text += "。驱动字段冲突，暂不采信匹配结果"
    extra = [
        f"{len(item['conditional'][k])} 项{LABELS[k]}"
        for k in ("below", "conflict", "unknown")
        if item["conditional"].get(k)
    ]
    if extra:
        text += "。附加条件" + "，".join(extra)
    return text


def notes(item, paired):
    result = []
    checks = item["vulkan"]
    for key in ("below", "conflict", "unknown"):
        names = checks[key]
        if names:
            result.append(LABELS[key] + " · " + "、".join(names))
    if checks["relaxed"]:
        result.append("精简模式可放宽 " + "、".join(checks["relaxed"]) + "，其余条件仍须满足。")
    for key in ("below", "conflict", "unknown", "observed"):
        extra = item["conditional"].get(key)
        if extra:
            result.append("附加条件" + LABELS[key] + " · " + "、".join(extra))
    if "nullDescriptor" in item["conditional"].get("conflict", ()):
        result.append("nullDescriptor 影响描述符数量边界，单凭这处冲突不能判定失败。")
    if paired or item["pairing"] == "metadata_conflict":
        result.append(PAIRING[item["pairing"]] + "。")
    if item["pairing"] == "matched":
        for name, c in item["checks"].items():
            result.append(name + " · 系统" + LABELS[c["vkjson"]] + "，探针" + LABELS[c["probe"]] + "。")
        missing = [k for k, c in item["checks"].items() if c["agreement"] == "agree" and c["probe"] == "below"]
        if missing:
            result.append("两份报告一致缺少 " + "、".join(missing) + "，精简模式也不能放宽。")
    if checks["conflict"] or any(c["agreement"] in ("conflict", "disagree") for c in item["checks"].values()):
        result.append("读数有冲突。请在同一次启动下重新采集，勿把不同设备的能力拼在一起。")
    return result


def describe(data, short=False):
    lines = [
        {
            "public-5241": "公开 O3 报告 #5241 · 与当前设备无关",
            "summary": "精简记录 · 未重连设备",
            "live": "当前扫描 · 系统 Vulkan 报告",
            "file": "本地 Vulkan 文件 · 未连接设备",
            "unreadable": "本次 GPU 读数不可用",
        }[data["source"]]
    ]
    if data["source"] == "summary" and data.get("record_source") != "adb":
        lines[0] = "示例记录 · 未连接设备"
    elif data.get("emulator"):
        lines[0] = (
            "模拟器精简记录 · 不能代表平板" if data["source"] == "summary" else "模拟器扫描 · 不能代表平板"
        )
    probe = data.get("probe_supplied", False)
    if probe:
        lines.append(f"独立探针可对应 {data['paired']}/{len(data['devices'])} 个设备。")
        if data.get("page_size"):
            lines.append(f"探针环境页大小 {data['page_size'] // 1024} KiB，不能据此推断其他系统的页大小。")
    for item in data["devices"]:
        lines.append(count_text(item))
        if not short:
            lines.extend(notes(item, probe))
    if not data["devices"] and data["source"] == "summary":
        lines.append("没有可比较的 GPU 记录。")
    lines.append(data["notice"])
    return "\n".join(lines)


CASES = {
    "windows": (
        "窗口出现黑条",
        "macOS 下用同一对窗口慢速重叠、停住再拖开。保留自动驱动，记下是内容变黑还是只坏了边缘。",
        "先确认版本及完整驱动信息。只有特定 O3 驱动命中 v0.15.2 的颜色压缩调整。",
    ),
    "snapshot": (
        "松手后时钟或卡片消失",
        "连续滑动后停住，比较动画中和静止后的图像，再切到别的应用并返回。",
        "分别记录圆角、透明度和旧帧。快照读回、显存分配与画面交付都可能影响结果，症状不足以定位原因。",
    ),
    "icons": (
        "主屏图标缺失",
        "对照图标、应用内容和同屏文字，记录重开应用前后是否一致。",
        "图标缓存重建和整窗合成是不同步骤。不要为了验证而清除个人应用数据。",
    ),
    "delivery": (
        "黑屏、停帧或恢复后不刷新",
        "先保存工作。固定应用、画面和驱动，用自动显示方式重试并导出诊断包。",
        "若 macOS 的版本提供 Reader 选项，再仅切换显示方式作对照。auto 也可能使用 Reader，请以同次交付记录为准。",
    ),
}


def symptom(name):
    title, action, meaning = CASES[name]
    return {
        "case": name,
        "title": title,
        "action": action,
        "meaning": meaning,
        "notice": "只提供复测方法，不会改驱动或显示设置。",
    }


def explain_case(data):
    return "\n".join(data[s] for s in ("title", "action", "meaning", "notice"))
