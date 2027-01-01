# SPDX-License-Identifier: GPL-3.0-or-later
"""Use iDroid's own one-process-per-test harness in the disposable Android emulator."""
from android_vm import *
import shlex

# These integration tests invoke desktop tools like cc, nm or otool.
HOST_TARGETS=("graphics-header-test","graphics-wire_sizes-test","graphics-firmware_mode-test","c-c_harness-test","c-exports-test")

def stage(call,n,root,ram_mib=3072,*,run_label=None):
    r=W/n/"work/src/reims-vgpu"
    out=W/"out"/n/(run_label or ("lib-android" if ram_mib==3072 else "lib-android-8g"))
    out.mkdir(exist_ok=True)
    run(["tar","-czf",out/"fixtures.tgz","Cargo.toml","crates","tests","xtask","scripts/internal/walk_window_macos.sh"],
        r,extra={"COPYFILE_DISABLE":"1"},timeout=150)
    call(["shell",f"mkdir -p {root}/bin {root}/src {root}/run"])
    call(["push",out/"fixtures.tgz",root+"/fixtures.tgz"])
    call(["push",W/n/"gpu/tests/lib-tests-device.sh",root+"/run-list.sh"])
    call(["shell",f"tar -C {root}/src -xzf {root}/fixtures.tgz"])
    return out

def collect(call,n,key,rec,root,out,jobs,only=None):
    assert re.fullmatch("[A-Za-z0-9_-]+",key)
    bpath=W/n/"work/src/reims-vgpu"/rec["path"]
    assert digest(bpath)==rec["sha256"]
    exe=root+"/bin/"+key
    cwd=root+"/src/crates/"+rec["crate"]
    d=root+"/run/"+key
    call(["push",bpath,exe],limit=140)
    def names(flag):
        rc,txt=call(["shell",f"cd {cwd} && {exe} --list --format terse {flag}"],limit=70,must=False)
        if rc:raise RuntimeError(f"{key}: {rc} {txt[:140]}")
        return {v[:-6] for v in txt.splitlines() if v.endswith(": test")}
    all_names=names("")
    ignored=names("--ignored")
    cases=sorted(all_names-ignored)
    if only is not None:
        assert set(only)<=set(cases)
        cases=sorted(only)
    assert all(re.fullmatch(r"[\w:.-]+",c) for c in cases)
    result=dict(count=len(cases),ignored=sorted(ignored),failed={},passed=0,
                cases_sha256=hashlib.sha256("\n".join(cases).encode()).hexdigest())
    if not cases:return result
    scripts=[]
    call(["shell",f"mkdir -p {d}"])
    for j in range(min(jobs,len(cases))):
        file=out/(key+f".{j}.txt")
        file.write_text("".join(x+"\n" for x in cases[j::jobs]))
        call(["push",file,d+f"/list.{j}"])
        scripts.append(f"sh {root}/run-list.sh {exe} {cwd} {d}/list.{j} {d}/out.{j} 120 &")
    print(n,key,"running",len(cases),flush=True)
    command="\n".join(scripts)+f"\nwait\ncat {d}/out.*/results.txt"
    rc,t=call(["shell",command],limit=2600,must=False)
    (out/(key+".results")).write_text(t)
    rows=re.findall(r"^(\d+) (\d+) ([\w:.-]+)$",t,re.M)
    assert rc==0 and sorted(x[2] for x in rows)==cases,(rc,len(rows),len(cases),t[-180:])
    result["passed"]=sum(int(status)==0 for status,_,_ in rows)
    out_index={c:(i%jobs,i//jobs+1) for i,c in enumerate(cases)}
    for status,secs,case in rows:
        if status=="0":continue
        result["failed"][case]=int(status)
        j,i=out_index[case]
        if len(result["failed"])<=28:
            _,log=call(["shell",f"head -c 6000 {d}/out.{j}/logs/{i}.log"],must=False)
            (out/(key+"-"+str(j)+"-"+str(i)+".txt")).write_text(log)
    print(n,key,result["passed"],"of",len(cases),flush=True)
    return result

def suite(n,render,jobs=2,prev=None,ram_mib=3072):
    records=json.loads((REPORTS/"lib-android-build.json").read_text())[n]
    tag="lib-android-"+render+"-"+n+("-8g" if ram_mib==8192 else "")
    dest=REPORTS/(tag+".json")
    data=json.loads(dest.read_text()) if dest.exists() and prev=="resume" else {}
    with session(driver=render,ram_mib=ram_mib) as (call,info):
        if ram_mib==8192:assert info["memtotal_kib"]>13*524288,info
        root="/data/local/tmp/ylib"
        out=stage(call,n,root,ram_mib)
        if not data:data=dict(platform=info,host_only=[],runs={})
        assert data["platform"]==info
        for key,rec in sorted(records.items()):
            if key.endswith(HOST_TARGETS):
                if key not in data["host_only"]:data["host_only"].append(key)
                continue
            if key in data["runs"]:continue
            data["runs"][key]=collect(call,n,key,rec,root,out,jobs)
            save(dest,data)
        save(dest,data)
    return data
if __name__=="__main__":
    assert __debug__
    for n in NAMES:
        r=suite(n,"host",2,"resume" if "--resume" in sys.argv else None,8192 if "--8g" in sys.argv else 3072)
        print(n,sum(x["passed"] for x in r["runs"].values()),sum(x["count"] for x in r["runs"].values()),flush=True)
