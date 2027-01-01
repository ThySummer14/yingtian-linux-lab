"""Read-only Android return checks. Only publish allowlisted states, never raw ADB output."""

import argparse
import shlex
import sys
import time
from pathlib import Path

from deploy import backup, device
from deploy.common import Problem, json_text, require

# Interpret only Android's active default network, on the device. An unrelated
# validated transport (or an old record in the event log) says nothing about it.
NETWORK = r"""
/^[ \t]*Active default network: / {
    defaults++
    active=$0
    sub(/^[ \t]*Active default network: /, "", active)
}
/^[ \t]*Current Networks:?[ \t]*$/ { current=1; next }
current && /^[^ \t]/ { current=0 }
current && /^[ \t]+NetworkAgentInfo[{]network[{][0-9]+[}] / {
    id=$0
    sub(/^[ \t]+NetworkAgentInfo[{]network[{]/, "", id)
    sub(/[}].*$/, "", id)
    if (id != active) next
    found++
    if (!match($0, / nc[{][[][^]]* Capabilities: [A-Z0-9_&]+( |[]])/)) next
    caps=substr($0, RSTART, RLENGTH-1)
    sub(/^.* Capabilities: /, "", caps)
    if (caps !~ /^[A-Z0-9_]+(&[A-Z0-9_]+)*$/) next
    caps="&" caps "&"
    state="unvalidated"
    if (caps !~ /&INTERNET&/ || caps !~ /&NOT_SUSPENDED&/) state="limited"
    else if (caps ~ /&VALIDATED&/ && caps !~ /&CAPTIVE_PORTAL&/) state="validated"
}
END {
    answer="unknown"
    if (defaults == 1 && active == "none") answer="none"
    if (defaults == 1 && active ~ /^[0-9]+$/ && found == 1 && state != "") answer=state
    print "network=" answer
}
"""

# Do not send full dumpsys records to the computer. Missing tools or unknown
# manufacturer-specific output must not imply that the tablet is ready.
SIGNALS = (
    r"""
echo begin
service check SurfaceFlinger | sed -nE 's/^Service SurfaceFlinger: (found|not found)$/compositor=\1/p'
service check window | sed -nE 's/^Service window: (found|not found)$/window=\1/p'
service check input | sed -nE 's/^Service input: (found|not found)$/input=\1/p'
am get-started-user-state 0 | sed -nE 's/^(RUNNING_UNLOCKED|RUNNING_LOCKED|RUNNING_UNLOCKING|BOOTING|STOPPING|SHUTDOWN)$/storage=\1/p'
dumpsys -t 2 power | sed -nE 's/^[[:space:]]*(mWakefulness=(Awake|Asleep|Dozing|Dreaming)|mWakefulnessChanging=(true|false))$/\1/p'
dumpsys -t 2 window policy | sed -nE 's/^[[:space:]]*((showing|inputRestricted)=(true|false)|screenState=SCREEN_STATE_[A-Z_]+|interactiveState=INTERACTIVE_STATE_[A-Z_]+)$/\1/p'
dumpsys -t 2 input | sed -nE 's/^[[:space:]]*(DispatchEnabled|DispatchFrozen): (true|false)$/\1=\2/p'
dumpsys -t 2 connectivity | awk """
    + shlex.quote(NETWORK)
    + r"""
am get-current-user | sed -nE 's/^0$/owner=yes/p; s/^[1-9][0-9]*$/owner=no/p'
echo end
"""
)

LABELS = {
    "services": "启动、应用和桌面服务",
    "owner": "安卓主用户",
    "storage": "用户存储已解锁",
    "awake": "系统清醒且未切换电源状态",
    "display": "窗口策略报告亮屏和可交互",
    "unlocked": "锁屏已解除",
    "input": "输入分发已启用且未冻结",
}
NETWORK_LABELS = {
    "unknown": "状态未知",
    "none": "没有默认网络",
    "limited": "无互联网能力或已暂停",
    "unvalidated": "未通过安卓联网验证",
    "validated": "已通过安卓联网验证",
}
EXPORT_LABELS = {
    "not_requested": "未选择导出目录",
    "skipped": "系统状态不稳，已跳过目录检查",
    "interrupted": "检查结束时设备状态已改变，无法确认画稿状态",
    "matched": "指定导出目录和备份一致",
    "different": "导出目录与备份有差异，请保留两份原件",
}


def all_known(*values):
    if False in values:
        return False
    return None if None in values else True


def parse(info, raw):
    lines = raw.splitlines()
    require(lines[:1] == ["begin"] and lines[-1:] == ["end"], "状态读取中断。")
    fields = {}
    for line in lines[1:-1]:
        key, _, value = line.partition("=")
        fields[key] = value if key not in fields else None

    def test(key, yes, *no):
        value = fields.get(key)
        return True if value == yes else (False if value in no else None)

    network = fields.get("network")
    return {
        "services": all_known(
            info["booted"],
            info["surface"],
            info["zygote"],
            test("compositor", "found", "not found"),
            test("window", "found", "not found"),
        ),
        "owner": all_known(info["owner"], test("owner", "yes", "no")),
        "storage": test(
            "storage",
            "RUNNING_UNLOCKED",
            "RUNNING_LOCKED",
            "RUNNING_UNLOCKING",
            "BOOTING",
            "STOPPING",
            "SHUTDOWN",
        ),
        "awake": all_known(
            test("mWakefulness", "Awake", "Asleep", "Dozing", "Dreaming"),
            test("mWakefulnessChanging", "false", "true"),
        ),
        "display": all_known(
            test(
                "screenState",
                "SCREEN_STATE_ON",
                "SCREEN_STATE_OFF",
                "SCREEN_STATE_TURNING_OFF",
                "SCREEN_STATE_TURNING_ON",
            ),
            test(
                "interactiveState",
                "INTERACTIVE_STATE_AWAKE",
                "INTERACTIVE_STATE_SLEEP",
                "INTERACTIVE_STATE_GOING_TO_SLEEP",
                "INTERACTIVE_STATE_WAKING",
            ),
        ),
        "unlocked": all_known(test("showing", "false", "true"), test("inputRestricted", "false", "true")),
        "input": all_known(
            test("input", "found", "not found"),
            test("DispatchEnabled", "true", "false"),
            test("DispatchFrozen", "false", "true"),
        ),
        "network": network if network in NETWORK_LABELS else "unknown",
    }


def retail(info):
    require(
        not info["emulator"]
        and info["device"] == "yingtian"
        and info["maker"] == "Xiaomi"
        and info["abi"] == "arm64-v8a",
        "需要连接小米平板 9 Pro Max（yingtian）。",
    )


def sample(target, guard=retail):
    target.same()
    info = target.properties()
    guard(info)
    result = parse(info, target.query(SIGNALS))
    target.same()
    return result


def passed(row):
    return all(row[name] is True for name in LABELS)


def evaluate(rows, need_network, files):
    stable = len(rows) >= 2 and all(passed(row) for row in rows)
    online = stable and all(row["network"] == "validated" for row in rows)
    return {
        "schema": 1,
        "samples": rows,
        "network_required": need_network,
        "export": files,
        "ready": stable and (online or not need_network) and files in ("matched", "not_requested"),
    }


def assess(target, *, samples=3, need_network=False, folder=None, reference=None, guard=retail):
    require(type(samples) is int and 2 <= samples <= 10, "请采样 2 到 10 次。")
    require((folder is None) == (reference is None), "请同时提供 --export 和 --backup。")
    if folder is not None:
        backup.safe_folder(folder)
        _, expected = backup.check_backup(reference)
    rows = []
    for index in range(samples):
        if index:
            time.sleep(1)
        rows.append(sample(target, guard))
    files = "not_requested"
    if folder is not None:
        files = "skipped"
        if all(passed(row) for row in rows):
            actual = backup.remote_manifest(target, backup.remote_index(target, folder))
            rows.append(sample(target, guard))
            if passed(rows[-1]):
                files = "matched" if actual == expected else "different"
            else:
                files = "interrupted"
    return evaluate(rows, need_network, files)


def describe(report):
    rows = report["samples"]
    lines = [f"安卓连续检查 {len(rows)} 次，" + ("所选检查通过。" if report["ready"] else "未通过全部检查。")]
    for name, text in LABELS.items():
        states = [row[name] for row in rows]
        if not all(states):
            prefix = "检查未通过" if False in states else "缺少可靠读数"
            lines.append(f"{prefix}（{text}）。")
    lines.append("默认网络 " + " → ".join(NETWORK_LABELS[row["network"]] for row in rows))
    lines.append(EXPORT_LABELS[report["export"]])
    lines.append("请手动点按、打开画稿并试笔。程序没有验证面板、触控、压感或具体应用。")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="只读核对回到安卓后的系统状态，默认允许离线。")
    parser.add_argument("--transport", type=int, help="多台设备时指定 ADB 临时连接编号")
    parser.add_argument("--samples", default=3, type=int, help="间隔 1 秒，默认 3 次，允许 2 到 10 次")
    parser.add_argument("--require-network", action="store_true", help="要求每次都通过安卓联网验证")
    parser.add_argument("--export", help="明确导出的安卓子目录，例如 Documents/画稿导出")
    parser.add_argument("--backup", type=Path, help="部署助手生成的电脑备份目录")
    parser.add_argument("--json", action="store_true", help="仅输出无设备标识的状态记录")
    args = parser.parse_args(argv)
    try:
        target = device.Bridge().connect(args.transport)
        result = assess(
            target,
            samples=args.samples,
            need_network=args.require_network,
            folder=args.export,
            reference=args.backup,
        )
    except Problem as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError):
        print("读取失败，无法确认安卓状态或备份。请保留所有原件。", file=sys.stderr)
        return 2
    print(json_text(result).rstrip() if args.json else describe(result))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
