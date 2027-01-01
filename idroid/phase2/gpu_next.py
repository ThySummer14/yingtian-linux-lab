# SPDX-License-Identifier: GPL-3.0-or-later
"""Use each project's own nextest configuration. Do not share loggers between test cases."""
from lab import *
import shutil

DRIVERS=TOOLS/"android/emulator/lib64/vulkan"
TASKS={
    "core":("reims-vgpu",["-p","reims-vgpu-c","-p","reims-vgpu"]),
    "runtime":("metal2vulkan",["-p","metal2vulkan-runtime","--lib"]),
    "graphics":("reims-vgpu",["-p","reims-vgpu-graphics"]),
    "vulkan":("reims-vgpu",["-p","reims-vgpu-vulkan","--lib"]),
    "translation":("metal2vulkan",["-p","metal2vulkan","-p","metal2vulkan-air","--lib"]),
}
def cargo_env():
    # xcrun also looks on PATH. Keep the system compiler first, allow only the
    # downloaded Metal component and the NDK tools to fill missing commands.
    programs=[TOOLS/"nextest",TOOLS/"brew/spirv-tools/1.4.370.0/bin",env()["PATH"],TOOLS/"apple/Developer/Toolchains/Metal.xctoolchain/usr/bin",
              LLVM/"bin",NDK/"shader-tools/darwin-x86_64"]
    return dict(CARGO_CACHE_RUSTC_INFO="0",RUSTC_WRAPPER="",CARGO_NET_OFFLINE="true",
                PATH=":".join(map(str,programs)),CARGO_BUILD_JOBS="3",VK_DRIVER_FILES=DRIVERS/"libkosmickrisp_icd.json")

def prepare(r,args,tag):
    rc,txt=run(["cargo","test","--no-run","--locked",*args,"--message-format=json-render-diagnostics"],r,
        extra=cargo_env(),timeout=1600,log="prep-"+tag,must=False)
    if rc:
        print([l[:155]for l in txt.splitlines() if not l.startswith("{")][-4:],flush=True)
        return []
    execs=[]
    for l in txt.splitlines():
        if not l.startswith("{"):continue
        data=json.loads(l)
        if not (data.get("executable") and data.get("profile",{}).get("test")):continue
        f=Path(data["executable"])
        assert f.is_relative_to(r/"target")
        execs.append(f)
        if r.name=="reims-vgpu":
            lib=f.parent.parent/"lib"
            lib.mkdir(exist_ok=True)
            for name,src in [("libvulkan.1.dylib","libvulkan.dylib"),("libvulkan_kosmickrisp.dylib","libvulkan_kosmickrisp.dylib")]:
                if not (lib/name).exists():shutil.copy2(DRIVERS/src,lib/name)
                assert digest(lib/name)==digest(DRIVERS/src)
    return execs

def report(txt,rc):
    m=re.search(r"Summary\s+\[[^\]]*\] (\d+) tests? run: (\d+) passed(?: \([^)]*\))?(?:, (\d+) failed(?: \([^)]*\))?)?, (\d+) skipped",txt)
    if not m:
        return dict(exit=rc,complete=False)
    count,passed,failed,skipped=(int(k or 0) for k in m.groups())
    assert passed+failed==count and (rc==0)==(failed==0)
    fail_names=sorted(set(re.findall(r"^\s*FAIL \[.*?\]\s+\(\s*\d+/\d+\) [^ ]+ (\S+)",txt,re.M)))
    assert len(fail_names)==failed,(len(fail_names),failed)
    return dict(exit=rc,complete=True,count=count,passed=passed,failed=failed,skipped=skipped,failed_names=fail_names)

def check(n,task):
    folder,args=TASKS[task]
    r=W/n/"work/src"/folder
    tag="group-"+n+"-"+task
    files=prepare(r,args,tag)
    if not files:return dict(complete=False,compiled=False)
    rc,txt=run(["cargo","nextest","run","--locked",*args,"-j","3","--no-fail-fast","--status-level","fail"],
        r,extra=cargo_env(),log=tag,must=False,timeout=2400)
    out=report(txt,rc)
    out["binaries"]={f.name:digest(f) for f in files}
    print(n,task,rc,[l.strip()[:145] for l in txt.splitlines() if "Summary" in l] or txt[-172:],flush=True)
    return out

if __name__=="__main__":
    assert __debug__
    dest=REPORTS/"nextest.json"
    result=json.loads(dest.read_text()) if dest.exists() else {n:{} for n in NAMES}
    for task in (sys.argv[1:] or list(TASKS)):
        for n in NAMES:
            result[n][task]=check(n,task)
            save(dest,result)
        if task=="translation":save(REPORTS/"translation.json",{x:result[x][task] for x in NAMES})
