#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read a local iDroid GPU log without ADB or network access. Never echo raw input."""
import argparse
import json
from pathlib import Path
import re
import sys

MAX_BYTES=64*1024*1024
FEATURES=("shaderInt64","shaderInt16","shaderInt8","shaderImageGatherExtended","shaderOutputLayer",
          "shaderDrawParameters","tessellationShader","maxComputeWorkGroupInvocations",
          "maxComputeWorkGroupSize","vkGetDescriptorSetLayoutSupport")
DRIVERS={"system":"系统驱动","turnip":"Turnip","panvk":"PanVK"}
MODES={"small":"精简模式","adapt":"适配模式","":"未记录精简模式"}
ADVICE={
    "lost":"日志中出现 GPU 设备丢失。先保留原始记录，再用相同场景复测。若是手选驱动，可先恢复自动。",
    "mixed":"这份日志同时有成功和失败信号。应用可能试过多条路径，按本次检查结果和最近一次启动日志核对。",
    "ready":"图形服务至少有一次进入监听。还要看桌面能否出图、颜色是否正常、切换应用后是否稳定。",
    "floor":"至少一次尝试未达到图形库的功能要求。先用自动重试，核对应用版本和系统版本。只看 Vulkan 版本号无法确定原因。",
    "no_device":"服务报告没有可用图形设备。先查看本次向导详情，确认应用带有 GPU 组件，并用自动重试。",
    "incomplete":"向导报告检查未完成。需要同一次的 GPU 检查日志来区分驱动能力、超时和其他启动错误。",
    "unknown":"现有片段无法判断。请在本机用同一次运行的 gpu-probe.log 或 gpu-host.log 再检查。",
}
def cached(data):
    lines=data.splitlines()
    if len(lines) not in {2,3} or lines[0] not in DRIVERS or not lines[1].strip():return None
    mode=lines[2] if len(lines)==3 else ""
    if mode not in MODES or (len(lines)==3 and not mode):return None
    choice=lines[1].split()[-1]
    return dict(driver=lines[0],mode=mode or "unspecified",
                choice=choice if choice in {"AUTO","SYSTEM","PANVK","TURNIP"} else "unknown")

SUMMARY=re.compile(r"^- GPU driver: preference (AUTO|SYSTEM|PANVK|TURNIP), cached "
                   r"(?:(none|invalid)|(system|panvk|turnip)(?:/(small|adapt))? \((stamp matches|stale)\))$")
# DisplayOut uses gpu-host's say(), which writes an exact line. Do not match prose or negation.
DELIVERED=re.compile(r"(?:gpu-host: )?the display: delivered seq=[0-9]{1,10} swap=[0-9]{1,10} via (AImageReader|direct AHB)[ \t]*")
POLICY=re.compile(r"(?:gpu-host: )?display policy: (reader|auto)[ \t]*")

def summary(text):
    # The exported device.txt has a strict format in both pins. Do not combine profiles.
    rows=[l for l in text.splitlines() if l.startswith("- GPU driver:")]
    if len(rows)!=1:return None
    match=SUMMARY.fullmatch(rows[0])
    if not match:return None
    pref,empty,driver,mode,fresh=match.groups()
    return dict(preference=pref,state=empty or ("matches" if fresh=="stamp matches" else "stale"),
                driver=driver,mode=mode or None)

def summary_text(info):
    if not info:return ""
    state={"stale":"已过期","matches":"版本及设置相符","invalid":"记录无效","none":"没有记录"}[info["state"]]
    if info["driver"]:
        state=DRIVERS[info["driver"]]+(" · "+MODES[info["mode"]] if info["mode"] else "")+"（"+state+"）"
    return "偏好为 "+info["preference"]+"。上次的驱动缓存为 "+state+"。缓存不能确认当前驱动。"

def analyze(text,record=None):
    ready="gpu-host: listening on " in text
    lost="(rt-device-lost)" in text
    floor=False
    features=set()
    policy=set()
    delivered=set()
    for line in text.splitlines():
        if "below the runtime" in line and "floor: it lacks" in line:
            floor=True
            features.update(k for k in FEATURES if k in line)
        delivery=DELIVERED.fullmatch(line)
        if delivery:delivered.add(delivery[1])
        preference=POLICY.fullmatch(line)
        if preference:policy.add(preference[1])
    none="gpu-host: no graphics device" in text
    incomplete="The GPU check could not finish" in text
    if lost:code="lost"
    elif ready and (none or floor or incomplete):code="mixed"
    elif ready:code="ready"
    elif floor:code="floor"
    elif none:code="no_device"
    elif incomplete:code="incomplete"
    else:code="unknown"
    return dict(status=code,advice=ADVICE[code],listening_seen=ready,loss_seen=lost,
                below_floor_seen=floor,no_device_seen=none,missing_hints=sorted(features),
                display_preferences=sorted(policy),delivery_seen=sorted(delivered),
                exported_summary=summary(text),cache=cached(record) if record is not None else None,
                cache_supplied=record is not None)

def explain(d):
    lines=[] if d["status"]=="unknown" and (d["delivery_seen"] or d["display_preferences"]) else [d["advice"]]
    if d["missing_hints"]:lines.append("日志提到的能力包括 "+"、".join(d["missing_hints"])+"。")
    if d["display_preferences"]:
        lines.append("显示策略记录为 "+"、".join(d["display_preferences"])+"。这条记录不能证明最终用了哪种画面交付路径。")
    if d["delivery_seen"]:
        lines.append("日志中实际记录了画面交付路径 "+"、".join(d["delivery_seen"])+"。只能确认这些帧，无法据此推算帧率。")
    if d["exported_summary"]:lines.append(summary_text(d["exported_summary"]))
    if d["cache"]:
        c=d["cache"]
        mode=MODES.get(c["mode"],MODES[""])
        lines.append(f"缓存记录了 {DRIVERS[c['driver']]}，偏好为 {c['choice']}，{mode}。")
        lines.append("缓存可能已经过期。这里只看历史记录，无法凭它确认当前驱动。")
    elif d["cache_supplied"]:lines.append("未识别出有效的驱动缓存记录。")
    return "\n".join(lines)

def read(path,bound):
    if path=="-":raw=sys.stdin.buffer.read(bound+1)
    else:
        with Path(path).open("rb") as f:raw=f.read(bound+1)
    if len(raw)>bound:raise ValueError()
    return raw.decode("utf-8","replace")

def main():
    p=argparse.ArgumentParser(description="离线检查一份 iDroid GPU 日志。仅输出预设诊断字段。")
    p.add_argument("log",help="本地日志文件，用 - 从标准输入读取")
    p.add_argument("--record",help="可选的 gpu-driver 文件，仅读取历史驱动记录")
    p.add_argument("--json",action="store_true",help="输出 JSON")
    a=p.parse_args()
    if a.record=="-" and a.log=="-":p.error("两份输入不能同时使用标准输入")
    try:
        data=analyze(read(a.log,MAX_BYTES),read(a.record,8192) if a.record else None)
    except (OSError,ValueError):
        p.error("无法读取文件或超过大小限制。单份日志最多 64 MiB，缓存记录最多 8 KiB。")
    print(json.dumps(data,ensure_ascii=False,indent=2) if a.json else explain(data))

if __name__=="__main__":main()
