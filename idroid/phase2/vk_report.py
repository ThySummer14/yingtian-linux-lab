#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read Android cmd gpu vkjson per physical device. No ADB and no raw output."""
import argparse
import json
import math
from pathlib import Path
import sys
from driver_profile import evaluate,number,EXPLANATIONS

LIMIT=4*1024*1024

def object_or_empty(x):
    return x if type(x) is dict else {}

def uint(value):
    # vkjson commonly encodes Vk uint32 fields as JSON doubles such as 29.0.
    if type(value) is float:
        if not math.isfinite(value) or not value.is_integer():return None
        value=int(value)
    return number(value)

def device(row):
    props=object_or_empty(row.get("properties"))
    fields=(row.get("driverProperties"),
            object_or_empty(row.get("core12")).get("properties"),
            object_or_empty(row.get("VK_KHR_driver_properties")).get("driverPropertiesKHR"))
    ids,versions=set(),set()
    for part in fields:
        sub=object_or_empty(part)
        did=sub.get("driverID")
        did=9 if did in ("ARM_PROPRIETARY","VK_DRIVER_ID_ARM_PROPRIETARY") else uint(did)
        if did is not None:ids.add(did)
        info=sub.get("driverInfo")
        if isinstance(info,str) and info:versions.add(info.partition("\x00")[0])
    conflict=len(ids)>1 or len(versions)>1
    version=uint(props.get("driverVersion"))
    code=next(iter(ids)) if len(ids)==1 else None
    details=next(iter(versions)) if len(versions)==1 else None
    result=evaluate(dict(driverID=code,driverVersion=version,driverInfo=details))
    features=object_or_empty(row.get("features"))
    bit=features.get("shaderInt64")
    if type(bit) is not bool:
        bit=uint(bit)
        bit=bool(bit) if bit in (0,1) else None
    return dict(driver_id=code,driver_version=version,conflict=conflict,
                state="unknown" if conflict else result["status"],shader_int64=bit,
                max_compute_invocations=uint(object_or_empty(props.get("limits")).get("maxComputeWorkGroupInvocations")))

def report(data):
    devices=object_or_empty(data).get("devices")
    if not isinstance(devices,list) or not 1<=len(devices)<=64 or any(type(row)is not dict for row in devices):
        raise ValueError()
    return [device(row) for row in devices]

def describe(rows):
    lines=[]
    for idx,r in enumerate(rows,1):
        version="未知" if r["driver_version"] is None else f'0x{r["driver_version"]:08x}'
        did=r["driver_id"] if r["driver_id"] is not None else "未知"
        lines.append(f"设备 {idx} 的驱动 ID 为 {did}，版本为 {version}。")
        lines.append("同一项里的驱动字段互相冲突，无法判断。" if r["conflict"] else EXPLANATIONS[r["state"]])
    lines.append("这里只检查系统列出的驱动，无法据此判断 iDroid 正在使用的驱动或帧率。")
    return "\n".join(lines)

def main():
    p=argparse.ArgumentParser(description="按 Vulkan 设备分别检查 Android GPU JSON。不会上传或打印原文。")
    p.add_argument("file",help="cmd gpu vkjson 输出，- 代表标准输入")
    p.add_argument("--json",action="store_true")
    args=p.parse_args()
    try:
        if args.file=="-":raw=sys.stdin.buffer.read(LIMIT+1)
        else:
            with Path(args.file).open("rb") as f:raw=f.read(LIMIT+1)
        if len(raw)>LIMIT:raise ValueError()
        rows=report(json.loads(raw))
    except (ValueError,OSError,RecursionError,OverflowError):
        p.error("无法识别此设备的输出。需包含 devices 列表，最多 4 MiB。也可以使用手动核对。")
    print(json.dumps(rows,ensure_ascii=False,indent=2) if args.json else describe(rows))

if __name__=="__main__":main()
