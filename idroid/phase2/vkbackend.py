# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare one unchanged drawable test with the emulator's macOS Vulkan libraries."""
from gpu_next import DRIVERS
from lab import *
import shutil

ICDS={"kosmic":"libkosmickrisp","lvp":"lvp","molten":"MoltenVK","swift":"vk_swiftshader"}
CASE="rt_platform::swapchain::tests::rt_takes_a_drawable_of_each_format_a_window_has_on_vulkan"

def probe():
    inc=W/"out/inc"
    for folder in ["vk_video","vulkan"]:
        shutil.copytree(LLVM/"sysroot/usr/include"/folder,inc/folder,dirs_exist_ok=True)
    run(["xcrun","clang","-O1","-Wall","-Wextra","-Werror","-I",inc,HERE/"vkinfo.c","-o",W/"out/vkinfo"])
    data={}
    for k,icd in ICDS.items():
        f=DRIVERS/(icd+"_icd.json")
        _,t=run([W/"out/vkinfo",DRIVERS/"libvulkan.dylib"],
                extra={"VK_DRIVER_FILES":f,"DYLD_LIBRARY_PATH":DRIVERS},log="probe-"+k)
        lines=[line.split("\t")[1:] for line in t.splitlines() if line.startswith("LAB_VK\t")]
        assert len(lines)==1
        name,ty,v,size,work=lines[0]
        print(k,name,v,size,work,flush=True)
        data[k]=dict(icd=f.name,icd_sha256=digest(f),name=name,device_type=int(ty),
                     api=v,max_image_2d=int(size),max_compute_workgroup=int(work))
    return data

def compare(n):
    r=W/n/"work/src/reims-vgpu"
    binaries=json.loads((REPORTS/"nextest.json").read_text())[n]["vulkan"]["binaries"]
    assert len(binaries)==1
    name,sha=next(iter(binaries.items()))
    exe,=(r/"target/debug/build/reims-vgpu-vulkan").glob("*/out/"+name)
    assert digest(exe)==sha
    data={}
    for k,icd in ICDS.items():
        dest=W/"out"/n/"compare"/k
        dest.mkdir(parents=True,exist_ok=True)
        shutil.copy2(exe,dest/"run-test")
        shutil.copy2(DRIVERS/"libvulkan.dylib",dest/"libvulkan.1.dylib")
        if k=="kosmic":
            shutil.copy2(DRIVERS/"libvulkan_kosmickrisp.dylib",dest/"libvulkan_kosmickrisp.dylib")
        rc,t=run([dest/"run-test","--exact",CASE,"--nocapture"],r/"crates/reims-vgpu-vulkan",
            extra={"VK_DRIVER_FILES":DRIVERS/(icd+"_icd.json"),"DYLD_LIBRARY_PATH":str(dest)+":"+str(DRIVERS),
                   "LP_NUM_THREADS":2},timeout=70,must=False,log="sample-"+k+"-"+n)
        print(n,k,rc,[l[:140] for l in t.splitlines() if "test result:" in l or "BelowFloor" in l],flush=True)
        assert "running 1 test" in t and (rc or "1 passed" in t)
        data[k]=dict(exit=rc,passed=rc==0,below_floor="BelowFloor" in t or "below the runtime" in t)
    return dict(test_binary_sha256=sha,results=data)

if __name__=="__main__":
    assert __debug__
    result=dict(case=CASE,loader_sha256=digest(DRIVERS/"libvulkan.dylib"),probes=probe(),runs={})
    for n in NAMES:
        result["runs"][n]=compare(n)
        save(REPORTS/"mac-drivers.json",result)
