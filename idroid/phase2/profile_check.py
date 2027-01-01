# SPDX-License-Identifier: GPL-3.0-or-later
"""Tie the offline matcher to the source and run the fork's actual r56p0 regression tests."""
from gpu_next import *
from driver_profile import INFO,VERSION,RULES,evaluate

def cases():
    ref=dict(driverID=9,driverVersion="0x0e000000",driverInfo=INFO)
    cases=[
        ("retail-reference",{},"match"),
        ("decimal",{"driverID":"VK_DRIVER_ID_ARM_PROPRIETARY","driverVersion":VERSION},"match"),
        ("c-string",{"driverInfo":INFO+"\x00padding"},"match"),
        ("truncated",{"driverInfo":"v1.r56p0-15bet0"},"unknown"),
        ("unreported",{"driverInfo":None},"unknown"),
        ("label-only",{"driverVersion":"r56p0"},"unknown"),
        ("different-ddk",{"driverInfo":INFO[:-1]+"0"},"different"),
        ("suffix",{"driverInfo":INFO+"-vendor"},"different"),
        ("newer-version",{"driverVersion":VERSION+1},"different"),
        ("older-version",{"driverVersion":VERSION-1},"different"),
        ("other-driver",{"driverID":3},"different"),
    ]
    out={}
    for label,changes,state in cases:
        result=evaluate(ref|changes)
        assert result["status"]==state and INFO not in json.dumps(result)
        out[label]=state
    return out

def check(n):
    r=W/n/"work/src/metal2vulkan"
    f=r/"crates/metal2vulkan-runtime/src/driver_bugs.rs"
    text=f.read_text()
    groups=re.findall(r'bug: DriverBug::(\w+),\s+driver: vk::DriverId::ARM_PROPRIETARY,\s+'
                      r'versions: 0x0e00_0000\.\.0x0e00_0001,\s+driver_info_exact: "'+re.escape(INFO)+'",',text)
    assert groups==RULES[n] and text.count('driver_info_exact: "'+INFO+'"')==len(groups)
    assert "info == exact.as_bytes()" in text
    args=TASKS["runtime"][1]
    rc,t=run(["cargo","nextest","run","--locked",*args,"-j","2","-E","test(/mali_r56p0/)"],
        r,log="r56p0-"+n,extra=cargo_env(),timeout=560,must=False)
    counts=report(t,rc)
    assert counts.get("passed",0)>=1 and rc==0
    print(n,groups,counts["passed"],flush=True)
    return dict(source=digest(f),rows=groups,regression=counts)
if __name__=="__main__":
    assert __debug__
    known=(W/"t15/docs/gpu/xring-o3-next.md").read_text()
    assert INFO in known and "0x0e000000" in known and "driver ID 9" in known
    save(REPORTS/"profile.json",dict(cases=cases(),versions={n:check(n) for n in NAMES}))
