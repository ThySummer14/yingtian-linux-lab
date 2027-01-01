# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare cmd gpu vkjson output and native Vulkan enumeration on the same AVD boot."""
from android_vm import *
from vk_report import report

def main():
    assert __debug__
    run([sys.executable,"-B",HERE/"test_vk_report.py"],log="vkjson-tests")
    check=W/"out/props-vkinfo"
    run([LLVM/"bin/aarch64-linux-android29-clang","-std=c11","-O2","-Wall","-Wextra","-Werror",
         "-fPIE","-pie",HERE/"vkinfo.c","-ldl","-o",check])
    results={}
    for name in ("host","lavapipe","swiftshader"):
        with session(driver=name,ram_mib=3072,timeout=155) as (call,platform):
            call(["push",check,"/data/local/tmp/props-vkinfo"])
            _,live=call(["shell","/data/local/tmp/props-vkinfo libvulkan.so"])
            _,vkjson=call(["shell","cmd gpu vkjson"],limit=45)
            row,=report(json.loads(vkjson))
            props,=[line.split("\t")[1:] for line in live.splitlines() if line.startswith("LAB_DRIVER\t")]
            vk,=[line.split("\t")[1:] for line in live.splitlines() if line.startswith("LAB_VK\t")]
            assert row["driver_id"]==int(props[0]) and row["driver_version"]==int(props[1])
            assert row["max_compute_invocations"]==int(vk[-1])
            assert (row["state"]=="match")==bool(int(props[2])) and not row["conflict"]
            assert backend_matches(name,vk[0])
            results[name]=dict(vkjson=row,native_agrees=True,platform=platform)
            print(name,row,flush=True)
            save(REPORTS/"vkjson.json",results)
if __name__=="__main__":main()
