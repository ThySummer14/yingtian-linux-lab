# SPDX-License-Identifier: GPL-3.0-or-later
"""Upstream graphics library tests, on a Mac, no driver override and no guest."""
from lab import *
import shutil

def check(n,source,package,fetch):
    r=W/n/"work/src"/source
    lock=r/"Cargo.lock"
    if not lock.exists():
        assert source=="metal2vulkan"
        shutil.copyfile(HERE/"locks/metal2vulkan.lock",lock)
    if source=="metal2vulkan":
        assert digest(lock)==digest(HERE/"locks/metal2vulkan.lock")
    opts={"RUSTC_WRAPPER":"","CARGO_BUILD_JOBS":"3","CARGO_NET_RETRY":"3"}
    cmd=["cargo","test","--locked","--lib","-p",package]
    if not fetch:cmd+=["--offline"]
    cmd+=["--","--test-threads=3"]
    log="unit-"+package+"-"+n
    rc,txt=run(cmd,r,timeout=2600,log=log,must=False,extra=opts)
    result=re.findall(r"^test result: (\w+). (\d+) passed; (\d+) failed; (\d+) ignored; (\d+) measured; (\d+) filtered out;",txt,re.M)
    print(n,package,rc,result[-1:] or txt[-470:],flush=True)
    if not result:
        return dict(returncode=rc,compiled=False)
    status,passed,failed,ignored,measured,filtered=result[-1]
    assert not int(filtered) and not int(measured)
    ok=re.findall(r"^test ([A-Za-z0-9_:.-]+) \.\.\. ok$",txt,re.M)
    failed_names=re.findall(r"^test ([A-Za-z0-9_:.-]+) \.\.\. FAILED$",txt,re.M)
    report=dict(compiled=True,returncode=rc,status=status,passed=int(passed),failed=int(failed),ignored=int(ignored),
                failed_names=failed_names,lock_sha256=digest(lock))
    report["selected"]=[x for x in ok if re.search(r"(driver_bugs::|floor::|device_choice::|mali|panvk|xring|reader_|surface_write|rotated_scissor|mipmap_blit|metal_to_vk)",x,re.I)]
    return report

PACKAGES=[("metal2vulkan","metal2vulkan-runtime"),("reims-vgpu","reims-vgpu-vulkan")]
if __name__=="__main__":
    assert __debug__
    out={}
    for n in NAMES:
        out[n]={}
        for src,pkg in PACKAGES:
            out[n][pkg]=check(n,src,pkg,"--fetch" in sys.argv)
            save(REPORTS/"gpu-tests.json",out)
