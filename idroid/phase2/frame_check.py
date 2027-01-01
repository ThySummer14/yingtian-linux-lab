#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Local timing summary, using the actual pinned TeslaZY SurfaceFlinger parser."""
import argparse
import json
from pathlib import Path
from vendor.present import frames

SECOND=1_000_000_000
MAX_BYTES=16*1024*1024

def summarize(lines,start=None,seconds=12):
    lines=list(lines)
    period,shown=frames(lines,allow_period_changes=True)
    if start is None:
        duration=shown[-1]-shown[0]
        rate=(len(shown)-1)*SECOND/duration
        kind="first_to_last"
    else:
        if not (0<seconds<=600 and 0<start<2**63):raise ValueError()
        duration=seconds*SECOND
        end=start+duration
        if shown[0]>start or shown[-1]<end:raise ValueError()
        shown=[t for t in shown if start<=t<end]
        if len(shown)<2:raise ValueError()
        rate=len(shown)/seconds
        kind="fixed_window"
    gaps=sorted(b-a for a,b in zip(shown,shown[1:]))
    def percentile(p):return round(gaps[(len(gaps)*p+99)//100-1]/1e6,4)
    long=sum(i>20_000_000 for i in gaps)
    return dict(window=kind,frames=len(shown),duration_s=round(duration/SECOND,6),
                hz=round(SECOND/period,2) if period else None,fps=round(rate,3),
                p95_ms=percentile(95),p99_ms=percentile(99),max_ms=percentile(100),
                over20=long,intervals=len(gaps),over20_pct=round(100*long/len(gaps),2))

def demo():
    # Exactly two frames per four refresh ticks in both examples.
    start=2*SECOND
    def series(offset):
        yield "8333333"
        for i in range(721):
            t=start+(i//2*4+i%2*offset)*SECOND//120
            yield f"{t-1_000_000} {t} {t-500_000}"
    return {k:summarize(series(v),start) for k,v in (("均匀的合成数据",2),("时快时慢的合成数据",1))}

def explain(result):
    period="刷新周期有变化" if result["hz"] is None else f'采样周期约合 {result["hz"]:g} Hz'
    window="以首尾帧为界" if result["window"]=="first_to_last" else "指定时间窗"
    return (f'{window}，{result["duration_s"]} 秒，{result["frames"]} 帧，{period}。\n'
            f'平均 {result["fps"]:.2f} FPS，P95 间隔 {result["p95_ms"]:.2f} ms，'
            f'最长 {result["max_ms"]:.2f} ms，超过 20 ms 的间隔 '
            f'{result["over20"]}/{result["intervals"]}（{result["over20_pct"]:.2f}%）。')

def main():
    p=argparse.ArgumentParser(description="离线分析单个 Android 图层连续的 SurfaceFlinger --latency 文本，不连接设备。")
    p.add_argument("capture",nargs="?")
    p.add_argument("--demo",action="store_true")
    p.add_argument("--start-ns",type=int,help="同一时钟的输入起点，单位为纳秒")
    p.add_argument("--seconds",type=int,help="固定时间窗长度，默认 12 秒")
    p.add_argument("--json",action="store_true")
    a=p.parse_args()
    if (bool(a.capture)==a.demo or (a.demo and a.start_ns is not None) or
        (a.seconds is not None and a.start_ns is None)):
        p.error("指定一个文件或使用 --demo。指定时长必须同时提供起点。")
    if a.demo:out=demo()
    else:
        try:
            path=Path(a.capture)
            if not path.is_file():raise ValueError()
            with path.open("rb") as f:raw=f.read(MAX_BYTES+1)
            if len(raw)>MAX_BYTES or raw.count(b"\n")>250_000:raise ValueError()
            out={"图层时序":summarize(raw.decode("utf-8").splitlines(),a.start_ns,
                                    12 if a.seconds is None else a.seconds)}
        except (ValueError,OSError,OverflowError):
            p.error("请使用单图层的完整连续采样。时间窗需被覆盖，文件最多 16 MiB、25 万行。")
    if a.json:print(json.dumps(out,ensure_ascii=False,indent=2))
    else:
        for label,data in out.items():print(label+"\n"+explain(data))
        print("只反映这段时间内该图层的呈现节奏。静止和等待也可能产生长间隔。")

if __name__=="__main__":main()
