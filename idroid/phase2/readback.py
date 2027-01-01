# SPDX-License-Identifier: GPL-3.0-or-later
from android_vm import *
from graphics_build import elf
import re

def compile_test(n):
    lib=W/"out"/n/"graphics"
    exe=lib/"gpu-check"
    inc=W/n/"work/src/reims-vgpu/crates/reims-vgpu-c/include"
    run([LLVM/"bin/aarch64-linux-android33-clang","-std=c11","-O2","-Wall","-Werror","-fPIE","-pie","-I",inc,
         HERE/"readback.c","-L",lib,"-lreims_vgpu","-ldl","-o",exe])
    assert "libreims_vgpu.so" in elf(exe)["needed"]
    return exe

def exercise(driver):
    results={}
    with session(driver=driver) as (call,info):
        for n in NAMES:
            d="/data/local/tmp/yrb-"+n
            call(["shell","mkdir -p "+d+"/tmp"])
            test=compile_test(n)
            for f in [test,test.parent/"libreims_vgpu.so"]:
                call(["push",f,d+"/"+f.name])
            for mode in ("full","small"):
                opts="export M2V_SMALL_FLOOR=1;" if mode=="small" else ""
                rc,t=call(["shell",f"cd {d} && export LD_LIBRARY_PATH=$PWD HOME=$PWD TMPDIR=$PWD/tmp; {opts} timeout 100 ./gpu-check"],limit=130,must=False)
                (W/"log"/f"checks-{driver}-{n}-{mode}.txt").write_text(t)
                checks=re.search(r"^LAB_CHECK (\d) (\d)$",t,re.M)
                plane=re.search(r"^LAB_PLANE ([0-9 ]+)$",t,re.M)
                print(n,mode,rc,checks[0] if checks else t[:164],flush=True)
                right=re.findall(r"^([\w-]+): right(?: |$)",t,re.M)
                wrong=re.findall(r"^([\w-]+): wrong(?: |$)",t,re.M)
                skipped=[dict(case=k,why=re.sub(r"\s+\(\d+ ms\)$","",msg)) for k,msg in
                         re.findall(r"^([\w-]+): not run: (?:not run: )?(.+)$",t,re.M)]
                results.setdefault(n,{})[mode]=dict(exit=rc,ok=checks and bool(int(checks[1])),
                    passed=right,wrong=wrong,skipped=skipped,
                    clean=checks and bool(int(checks[2])),plane=[int(v) for v in plane[1].split()] if plane else None)
    save(REPORTS/("readback-"+driver+".json"),dict(platform=info,runs=results))
if __name__=="__main__":
    assert __debug__
    for d in sys.argv[1:] or ["host","lavapipe","swiftshader"]:exercise(d)
