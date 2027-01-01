"""Read a saved deployment scan offline. Never infer a boot verdict from a checklist."""

import argparse
import sys
from pathlib import Path

from deploy import plan
from deploy.common import Problem, json_text

RELEASE = "gsi-27.2-20270101"


def review(record):
    info = record["device"]
    if info["emulator"]:
        scope = "模拟器记录，不能代表零售平板。"
    elif info["device"] == "other" or info["maker"] == "other":
        scope = "机型不符，这份记录不能用于判断 Xiaomi yingtian。"
    elif info["device"] == "yingtian" and info["maker"] == "Xiaomi":
        scope = "记录机型为 Xiaomi yingtian。"
    else:
        scope = "机型信息不足，尚未确认 Xiaomi yingtian。"

    unmet, observed, confirm = [], [], []
    if info["locked"] is True:
        unmet.append("Bootloader 已锁定，该预发布要求未锁定。")
    elif info["locked"] is False:
        observed.append("记录显示 Bootloader 未锁定。")
    else:
        confirm.append("Bootloader 状态未知，该预发布要求未锁定。")

    api = info["api"]
    if not api:
        confirm.append("Android 版本未知，要求 Android 12 或更高版本。")
    elif api < 31:
        unmet.append(f"API {api} 低于 Android 12（API 31）。")
    else:
        observed.append(f"Android API {api} 达到版本要求。")

    free = info["free_kib"]
    if free is None:
        confirm.append("/data 可用空间未知，发布说明要求 27 GB。")
    else:
        amount = f"/data 可用 {free:,} KiB"
        if free * 1024 < 27_000_000_000:
            unmet.append(amount + "，低于 27 GB。")
        elif free < 27 * plan.GIB:
            confirm.append(amount + "，达到 27 GB 但低于 27 GiB，需确认容量单位。")
        else:
            observed.append(amount + "，达到 27 GiB。")

    if info["abi"] != "arm64-v8a":
        confirm.append("默认 ABI 未显示 arm64-v8a，仍需核实 ARM64 运行环境。")
    confirm.extend(
        [
            "另须确认设备和厂商系统支持此次 DSU 启动，且 userdata 能分配至少 24 GB。",
            "需核实 ARMv8.2-A 和指针认证能力。默认 ABI、LSE 或芯片名称不足以判断。",
            "需核实宿主 Linux 版本，至少 5.4，支持指针认证时至少 5.13。",
        ]
    )
    page = info["page_size"]
    if page == 4096:
        fixed_source = "主机页 4 KiB，符合该源码的页大小检查。"
    elif page in (16384, 65536):
        fixed_source = f"主机页 {page // 1024} KiB，该源码要求 4 KiB，会在启动早期退出。"
    else:
        fixed_source = "主机页大小未知或异常，该源码要求 4 KiB。"

    return {
        "release": RELEASE,
        "source": "文件标为 ADB 扫描，需确认来源与时效。"
        if record["source"] == "adb"
        else "演示数据，不代表真机。",
        "scope": scope,
        "unmet": unmet,
        "observed": observed,
        "confirm": confirm,
        "fixed_source": fixed_source + "仅对应 common 94eea727 和 gsi 63930c34，无法据此判断预编译包。",
        "notice": (
            "此预发布有循环重启风险，勿使用个人账号。仅供 HXNU GSI 条件核对，无法判定实际安装和启动结果。"
            "此结论不适用于 iDroid App 或 Omarchy。"
        ),
    }


def describe(result):
    lines = ["HXNU " + result["release"], result["source"] + result["scope"]]
    for key, label in (("unmet", "已知不满足"), ("observed", "记录所见"), ("confirm", "仍需确认")):
        if result[key]:
            lines.extend([label, *("  - " + item for item in result[key])])
    lines.extend(["固定源码", "  - " + result["fixed_source"], result["notice"]])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="离线核对 HXNU GSI 预发布条件，不连接 ADB。")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("record", nargs="?", type=Path, help="部署助手保存的 device.json")
    inputs.add_argument("--demo", nargs="?", const="reference", choices=plan.CASES, help="用内置示例演练")
    parser.add_argument("--json", action="store_true", help="显示同一份核对结果的 JSON")
    args = parser.parse_args(argv)
    try:
        record = plan.record(plan.example(args.demo), args.demo) if args.demo else plan.read_record(args.record)
        result = review(record)
    except (Problem, OSError, ValueError, RecursionError):
        print("无法读取有效的 device.json，请选择部署助手保存的原始记录。", file=sys.stderr)
        return 2
    print(json_text(result).rstrip() if args.json else describe(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
