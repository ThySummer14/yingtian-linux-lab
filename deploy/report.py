"""Render audit results into a static file. No device or network access from the UI."""

import sys
from html import escape
from importlib.resources import files

from . import assets, plan


def cmdline(command, portable=False):
    prefix = "python3 yingtian.pyz" if portable or sys.argv[0].endswith(".pyz") else "python3 -m deploy"
    return prefix + " " + command


def detector(info):
    if info["emulator"]:
        return "安卓模拟器"
    if info["device"] != "yingtian" or info["maker"] != "Xiaomi":
        return "未确认目标机型"
    return "小米平板 9 Pro Max"


def provenance(data):
    if data["source"] != "adb":
        return "示例数据 · 未连接平板"
    return "历史记录 · 未重新连接" if data["replay"] else "ADB 只读扫描"


def delta(summary):
    if not summary:
        return ""
    names = {
        "device": "代号",
        "maker": "厂商",
        "abi": "处理器",
        "api": "API",
        "firmware": "固件",
        "owner": "安卓用户",
        "booted": "系统启动",
        "surface": "显示服务",
        "zygote": "应用服务",
        "gpu": "图形驱动",
        "input_service": "输入服务",
        "wifi_enabled": "Wi-Fi 开关",
        "display_size": "屏幕尺寸",
        "locked": "启动锁状态",
        "page_size": "内存页大小",
        "idroid": "iDroid",
        "switcher": "OmarchySwitch",
    }
    state = "系统已启动，显示、应用与输入服务均可用" if summary["services"] else "安卓服务未恢复或无法核实"
    lines = [state]
    if summary["battery_points"] is not None:
        lines.append(f"电量变化 {summary['battery_points']:+d} 个百分点")
    if summary["temperature_deci_c"] is not None:
        lines.append(f"电池温度变化 {summary['temperature_deci_c'] / 10:+.1f} °C")
    if summary["free_kib"] is not None:
        lines.append(f"可用空间变化 {summary['free_kib'] / 1024:+.0f} MiB")
    for key, label in (("changed", "出现变化"), ("unknown", "无法比较"), ("packages", "应用状态变化")):
        if summary[key]:
            lines.append(label + " · " + "、".join(names[n] for n in summary[key]))
    return "。".join(lines) + "。两次扫描请选同一台设备，另测触控、网络和文件。"


def pages(info):
    value = info["page_size"]
    if value is None or value == 0:
        return "未知"
    return f"{value // 1024} KiB" if value % 1024 == 0 else f"{value} B"


def energy(info):
    percent = info["battery_percent"]
    temp = info["battery_deci_c"]
    return " · ".join(
        [
            f"{percent}%" if percent is not None else "未知",
            f"{temp / 10:.1f} °C" if temp is not None else "未知",
        ]
    )


def describe(args, data):
    cmd = args.cmd
    if cmd in ("demo", "scan", "review"):
        d = data["device"]
        lines = [
            provenance(data) + "  /  " + detector(d),
            f"固件 {d['firmware'] or '未知'}    可见内存 {plan.size(d['memory_kib'])}    可用空间 {plan.storage(d['free_kib'])}",
        ]
        lines.append(f"内存页大小 {pages(d)}    电量与电池温度 {energy(d)}")
        if data["comparison"]:
            lines.append(delta(data["comparison"]))
        for row in data["routes"]:
            lines.append("\n" + row["title"] + "  ·  " + row["action"])
            for x in row["checks"]:
                lines.append(f"  {plan.LABELS[x['level']]}  {x['label']}  {x['body']}")
        if args.output:
            lines.append("\n已保存到 " + str(args.output / "index.html"))
        return "\n".join(lines)
    if cmd == "devices":
        return "\n".join(f"连接 {d['transport']} · {d['state']}" for d in data["devices"]) or "未连接设备。"
    if cmd == "doctor":
        rows = [
            "部署助手 " + data["version"] + "  /  Python " + data["python"],
            "ADB " + ("可用" if data["adb"] else "未找到，仍可离线预演"),
            "apksigner " + ("可用" if data["apksigner_on_path"] else "未在 PATH 中找到，额外证书检查可选"),
        ]
        rows.extend(assets.CATALOG[k]["name"] + " · " + plan.CACHE_LABELS[v] for k, v in data["cache"].items())
        return "\n".join(rows)
    if cmd == "prepare":
        return "\n".join(
            x["name"] + " · SHA-256 一致" + ("，签名与证书一致" if "certificate" in x else "")
            for x in data.values()
        )
    if cmd in ("stage-linux", "check-stage"):
        return f"已核对 {data['files']} 个文件。仅包含部署文件与切换器，未构建 rootfs，未执行上游脚本。"
    if cmd in ("make-kit", "check-kit"):
        from .kit import KINDS

        return f"{KINDS[data['contents']]} · 已核对 {data['files']} 个文件，合计 {data['bytes']:,} 字节。\n工具 SHA-256  {data['sha256']}"
    if cmd == "linux-cache":
        title = f"文件核对 {data['verified']}/{data['files']} · 合计 {data['bytes']:,} 字节"
        if data["complete"]:
            return title + "。锁定文件已备好。尚未安装，线上软件源可能继续更新。"
        return title + "。尚未齐全。使用 --json 获取全部异常项。\n" + "\n".join(list(data["failures"])[:4])
    if cmd == "linux-deps":
        labels = {"core": "BoomJY 核心", "extras": "BoomJY 额外", "platform": "Omarchy Android 平台"}
        return "\n".join(
            f"{labels[k]} · 已装 {g['present']}/{g['requested']} · 缺少 "
            + ("、".join(g["missing"]) or "无")
            + " · 版本和实验不同 "
            + ("、".join(g["different_version"]) or "无")
            for k, g in data.items()
        )
    if cmd == "install":
        state = {
            "verified": "已首次安装并核对设备上的 APK",
            "already-installed": "已安装相同文件，跳过",
            "preview": "仅预演。加 --apply 才会首次安装此 APK",
        }[data["state"]]
        return f"{data['package']} · {state}。未启动应用或部署系统本体。"
    if cmd in ("backup", "restore", "verify"):
        state = {"backup": "已备份并验证", "verify": "备份完整", "restore": "已恢复并回读核对"}[cmd]
        if data.get("state") == "preview":
            state = "仅预演，加入 --apply 才会写入新目录"
        return f"{state} · {data['files']} 个文件，{data['bytes']} 字节" + (
            "\n" + data["directory"] if "directory" in data else ""
        )
    if cmd == "idroid-log":
        return data["summary"]
    if cmd == "linux-libs":
        from . import linkage

        return linkage.describe(data)
    if cmd == "linux-graphics":
        from .graphics import describe as render_graphics

        return render_graphics(data)
    if cmd == "linux-review":
        counts = data["counter_delta"]

        def show(n):
            return "未知" if n is None else str(n)

        return "\n".join(
            (
                data["summary"],
                f"成功增量 {show(counts['success'])}，失败增量 {show(counts['fail'])}",
                "电源变化 · " + ("、".join(data["power_changed"]) or "无已知变化"),
                "无法比较 · " + ("、".join(data["power_unknown"]) or "无"),
            )
        )
    raise ValueError("unsupported text format")


def commands(rows, portable=False):
    return "".join(
        '<div class="command"><code>'
        + escape(cmdline(row, portable))
        + '</code><button type="button" class="copy">复制</button></div>'
        for row in rows
    )


def followup(slug, portable):
    if slug == "linux":
        title = "进入 Linux 后怎么验收"
        body = (
            "把工具带到 Linux，在桌面普通账号下检查已装软件和实际绘图。最后一条命令会等待你合盖、开盖后按回车。"
            "计数增加后还要检查原窗口、触摸和键盘。"
        )
        lines = ["linux-deps", "linux-libs", "linux-graphics", "linux-check --pair --save sleep.json"]
    else:
        title = "如何核对 iDroid 的图形结果"
        body = (
            "在 iDroid 中保留自动驱动选择，先看应用自检。若画面异常，将应用导出的诊断 ZIP "
            "放到电脑工具目录并另存为 idroid.zip。以下命令只在本机分析。"
        )
        lines = ["idroid-log idroid.zip"]
    return f"<details><summary>{title}</summary><p>{body}</p>" + commands(lines, portable) + "</details>"


def render(data, portable=False):
    d = data["device"]
    tabs, panels = [], []
    for i, r in enumerate(data["routes"]):
        slug = r["slug"]
        stopped = r["status"] == "stop"
        tabs.append(
            f'<button id="tab-{slug}" role="tab" aria-controls="p-{slug}" aria-selected="{str(i == 0).lower()}">'
            f"{escape(r['title'])}</button>"
        )
        rows = "".join(
            f'<li class="{x["level"]}"><span>{plan.LABELS[x["level"]]}</span>'
            f"<div><b>{escape(x['label'])}</b><p>{escape(x['body'])}</p></div></li>"
            for x in r["checks"]
        )
        tag = "有阻碍" if stopped else "待实机核对"
        heading = "需要先处理的问题" if stopped else "下一步"
        panels.append(
            f'<article id="p-{slug}" role="tabpanel" aria-labelledby="tab-{slug}" tabindex="0">'
            f"<header><h2>{escape(r['detail'])} <small>{escape(r['variant'])}</small></h2>"
            f'<strong class="{r["status"]}">{tag}</strong></header>'
            f'<div class="advice"><b>{heading}</b><p>{escape(r["action"])}</p>'
            + commands(r["commands"], portable)
            + f"</div><ul>{rows}</ul>"
            + ("" if stopped else followup(slug, portable))
            + "</article>"
        )
    entries = [
        ("机型代号", "yingtian" if d["device"] == "yingtian" else "未匹配"),
        ("系统版本", d["firmware"] or "未知"),
        ("Android API", str(d["api"] or "未知")),
        ("系统可见内存", plan.size(d["memory_kib"])),
        ("内存页大小", pages(d)),
        ("当前可用空间", plan.storage(d["free_kib"])),
        ("启动锁状态", {True: "已锁定", False: "未锁定", None: "未知"}[d["locked"]]),
        ("屏幕尺寸", (d["display_size"] or "未知").replace("x", " × ")),
        ("安卓输入服务", {True: "可用", False: "未找到", None: "未知"}[d["input_service"]]),
        ("Wi-Fi 开关", {True: "开启", False: "关闭", None: "未知"}[d["wifi_enabled"]]),
        ("电量与电池温度", energy(d)),
        ("iDroid", plan.PACKAGES[d["packages"]["idroid"]]),
        ("切换器", plan.PACKAGES[d["packages"]["switcher"]]),
    ]
    summary = delta(data["comparison"])
    fields = {
        "SOURCE": escape(provenance(data)),
        "DEVICE": escape(detector(d)),
        "DELTA": '<section class="change"><b>与上次对比</b><p>' + escape(summary) + "</p></section>"
        if summary
        else "",
        "INFO": "".join(f"<div><dt>{k}</dt><dd>{escape(v)}</dd></div>" for k, v in entries),
        "TABS": "".join(tabs),
        "PANELS": "".join(panels),
        "BACKUP": commands(
            [
                "backup --device Documents/画稿导出 --dest .work/first-backup",
                "verify .work/first-backup",
                "restore .work/first-backup --dest .work/restore-test",
            ],
            portable,
        ),
        "SCAN": commands(["scan --output .work/first-scan"], portable),
        "RETURN": commands(
            ["scan --before .work/first-scan/device.json --output .work/after-return"], portable
        ),
        "VERSION": data["version"],
    }
    template = files("deploy").joinpath("template.html").read_text(encoding="utf-8")
    for key, text in fields.items():
        template = template.replace("@@" + key + "@@", text)
    return template
