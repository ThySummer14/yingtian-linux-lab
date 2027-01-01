#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check only the two O3-specific r56p0 rows at the pinned revisions.
One local JSON object for ONE Vulkan physical device. Nothing is sent or installed.
"""
import argparse
import json
from pathlib import Path
import re
import sys

INFO="v1.r56p0-15bet0.62068c9e2b6dab93feff4ddf773d9a12"
VERSION=0x0E000000
RULES={"base":["OptimalColorAfbc"],"t15":["OptimalColorAfbc","SeparateBgraLoad"]}
EXPLANATIONS={
    "match":"这套驱动信息命中两版的压缩修正规则，还命中平板分支额外的 BGRA 局部更新规则。仍需实测窗口黑条。",
    "different":"这套信息不匹配所查的 O3 专用规则。其他兼容处理仍可能生效。建议先用自动，保留本机系统更新。",
    "unknown":"缺少可核对的信息。请从同一台设备的同一个 Vulkan 驱动取得 driverID、driverVersion 和完整 driverInfo。仅凭 r56p0 无法确认。",
}
def number(value):
    if type(value) is int and 0<=value<=0xFFFFFFFF:return value
    if isinstance(value,str):
        v=value.strip()
        if re.fullmatch(r"0[xX][0-9A-Fa-f]{1,8}",v):return int(v,16)
        if re.fullmatch(r"\d{1,10}",v) and int(v)<=0xFFFFFFFF:return int(v)
    return None

def evaluate(data):
    if type(data) is not dict:raise ValueError()
    did=data.get("driverID")
    if did in ("VK_DRIVER_ID_ARM_PROPRIETARY","ARM_PROPRIETARY"):did=9
    else:did=number(did)
    version=number(data.get("driverVersion"))
    raw=data.get("driverInfo")
    info=raw.partition("\x00")[0] if isinstance(raw,str) else ""
    checks={"driverID":None if did is None else did==9,
            "driverVersion":None if version is None else version==VERSION,
            # A truncated prefix or a visibly abbreviated value is not negative evidence.
            "driverInfo":None if not info or (info!=INFO and INFO.startswith(info)) or
                         info.endswith(("...","…")) else info==INFO}
    values=checks.values()
    state="different" if False in values else "unknown" if None in values else "match"
    rules=RULES if state=="match" else {k:[] for k in RULES} if state=="different" else None
    return dict(status=state,fields=checks,matching_o3_rows=rules,advice=EXPLANATIONS[state])

if __name__=="__main__":
    p=argparse.ArgumentParser(description="只核对本次固定的两版 iDroid 对 O3 的专用驱动规则。")
    p.add_argument("profile",help="同一驱动的单个 JSON 对象，使用 - 读标准输入")
    p.add_argument("--json",action="store_true")
    a=p.parse_args()
    try:
        if a.profile=="-":raw=sys.stdin.buffer.read(65537)
        else:
            with Path(a.profile).open("rb") as f:raw=f.read(65537)
        if len(raw)>65536:raise ValueError()
        result=evaluate(json.loads(raw))
    except (OSError,ValueError,RecursionError):
        p.error("需要单个小于等于 64 KiB 的 JSON 对象。")
    print(json.dumps(result,ensure_ascii=False,indent=2) if a.json else result["advice"])
