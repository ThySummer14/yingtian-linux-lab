# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay upstream offline timing tests, then validate synthetic drags through TeslaZY's actual parser."""
from lab import *
import importlib
import math
import shutil

def tests(n):
    root=W/n/"gpu/perf"
    # The shell tests supply their own adb fixtures. The lab PATH has no real adb.
    assert shutil.which("adb",path=env()["PATH"]) is None
    rc,txt=run([sys.executable,"-B","-m","unittest","discover","-v","-s","."],root,
               log="timing-tests-"+n,must=False,timeout=300)
    total=int(re.search(r"^Ran (\d+) tests?",txt,re.M)[1])
    failures=re.findall(r"^(?:ERROR|FAIL): (test_\w+)",txt,re.M)
    skipped=len(re.findall(r" \.\.\. skipped ",txt))
    assert bool(rc)==bool(failures)
    return dict(total=total,skipped=skipped,failed=failures,passed=total-skipped-len(failures),
                parser=digest(root/"present.py"),cases=sorted(f.name for f in root.glob("test_*.py")))

def trace(ticks,repeat=False,dynamic=False):
    # At 120 Hz, one tick is 1/120 s. Repeated ready-buffer ids should not add frames.
    start=2_000_000_000
    header=str(1_000_000_000//120)
    lines=[header]
    for idx,n in enumerate(ticks):
        t=start+n*1_000_000_000//120
        line=f"{t-1_000_000} {t} {t-500_000}"
        lines.append(line)
        if idx==125 and dynamic: lines.extend(["16666666",line])
        if repeat and idx%25==0:lines.append(f"{t-1_000_000} {t+8_333_333} {t-500_000}")
    return lines,start

def synthetic():
    sys.path.insert(0,str(W/"t15/gpu/perf"))
    b=importlib.import_module("s7r_baseline")
    pairs={}
    smooth=list(range(0,1441,2))
    burst=[n for i in range(0,1440,4) for n in (i,i+1)]+[1440]
    for name,ticks,repeat,dynamic in [("even",smooth,False,False),("uneven",burst,False,False),
            ("repeated",smooth,True,False),("dynamic",smooth,False,True)]:
        lines,start=trace(ticks,repeat,dynamic)
        bins,gaps=b.window(lines,start,dynamic=dynamic)
        stats=b.summarize([(bins,gaps,[0.0])])
        stats.pop("peak") # no thermal samples
        assert stats["fps"]==60 and stats["intervals"]==719 and stats["frames"]==720
        assert stats["over20"]==(359 if name=="uneven" else 0)
        pairs[name]=stats
    assert pairs["even"]==pairs["repeated"]==pairs["dynamic"]
    assert pairs["uneven"]["p95"]==25.0
    controls={}
    for name,lines in [("disjoint",["8333333","1 2 1","8333333","3 4 3"]),
                       ("dynamic_in_fixed",trace(smooth,False,True)[0]),
                       ("ends_early",trace(smooth[:-1])[0])]:
        try:b.window(lines,2_000_000_000)
        except ValueError:controls[name]="rejected"
        else:raise AssertionError(name)
    return dict(kind="synthetic 12s, 120Hz, no tablet or thermal data",timing=pairs,
                negative=controls,s7r=digest(Path(b.__file__)))

if __name__=="__main__":
    assert __debug__
    result={n:tests(n) for n in NAMES}
    result["controls"]=synthetic()
    save(REPORTS/"performance.json",result)
    print({n:result[n]for n in NAMES})
