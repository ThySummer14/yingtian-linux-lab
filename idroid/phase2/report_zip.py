#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read only the allowlisted entries in a locally saved iDroid diagnostics ZIP.
No extraction, no raw messages, paths, device identifiers or version strings in output.
"""
import argparse
import json
from pathlib import Path
import stat
import zipfile
import zlib

from diagnose import analyze,explain,summary,summary_text

MIB=1<<20
FILES={"device.txt":MIB,**{n:17*MIB for n in ("gpu-probe.log","gpu-host.log","gpu-host.lost.log")}}
LABELS={"gpu-probe.log":"设备检查记录，可能早于当前版本",
        "gpu-host.log":"图形服务记录","gpu-host.lost.log":"设备丢失时留存的历史片段"}

def inspect(path):
    found={}
    p=Path(path)
    if not p.is_file() or p.stat().st_size>192*MIB:raise ValueError()
    with zipfile.ZipFile(p,"r") as z:
        if len(z.infolist())>512:raise ValueError()
        for item in z.infolist():
            key=item.filename
            if key not in FILES:continue
            if (key in found or item.orig_filename!=key or item.flag_bits&1 or
                stat.S_ISLNK(item.external_attr>>16) or item.file_size>FILES[key] or
                item.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED)):
                raise ValueError()
            with z.open(item) as f:raw=f.read(FILES[key]+1)
            if len(raw)!=item.file_size:raise ValueError()
            text=raw.decode("utf-8","replace")
            if key=="device.txt":found[key]=summary(text)
            else:
                # A device header pasted into a host log is not the archive header.
                entry=analyze(text)
                entry["exported_summary"]=None
                found[key]=entry
    if not found:raise ValueError()
    return found

def describe(result):
    lines=[]
    if "device.txt" in result:
        lines.append(summary_text(result["device.txt"]) or "未读到唯一、有效的驱动摘要。")
    for name,desc in LABELS.items():
        if name not in result:continue
        lines.extend(["",name+"（"+desc+"）",explain(result[name])])
    return "\n".join(lines).strip()

if __name__=="__main__":
    a=argparse.ArgumentParser(description="仅检查保存在本机的 iDroid 诊断 ZIP，不解包、不上传。")
    a.add_argument("archive")
    a.add_argument("--json",action="store_true")
    args=a.parse_args()
    try:data=inspect(args.archive)
    except (OSError,ValueError,RuntimeError,EOFError,zipfile.BadZipFile,zlib.error,OverflowError):
        a.error("文件无法读取、格式有误、超过大小上限或缺少可识别的 GPU 记录。")
    print(json.dumps(data,ensure_ascii=False,indent=2) if args.json else describe(data))
