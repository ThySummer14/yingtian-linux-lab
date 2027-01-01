# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the real ARM64 Android GPU host and Android framework tests in a new AVD."""
from android_vm import *
from panel_tests import FULL_JDK,PKG
import zipfile
import uuid

CASES="""AmbientLight AudioEof AudioFocusGain AudioVolumeReconnect CameraProfile GamepadExtras
HapticTiming InstallHistory InstallShare LogTail MacMenuBar GpuDriver GpuCacheKey DeviceTier
MacDesktop MacKeyMap PhoneDisplay TouchSlots ExternalTrackpad ExternalTouch
ScrollPacing ColorTransformState PenState ThermalSnapshot PadFocus PadMotion DesktopShape""".split()
def dex(n):
    out=W/"out"/n
    classes=W/n/"build/apk/classes"
    files=out/"input.jar"
    with zipfile.ZipFile(files,"w",zipfile.ZIP_DEFLATED) as z:
        for base in (classes,out/"extra",out/"panel"):
            for f in base.rglob("*.class"):
                z.write(f,str(f.relative_to(base)))
    stdlib=next((W/"cache/gradle/caches/modules-2/files-2.1/org.jetbrains.kotlin/kotlin-stdlib/2.5.0").glob("*/*.jar"))
    target=out/"tests.jar"
    # AGP's D8 understands the same Kotlin metadata as the original build.
    d8=next((W/"cache/gradle/caches/modules-2/files-2.1/com.android.tools.build/builder/9.5.3").glob("*/builder-9.5.3.jar"))
    run([FULL_JDK/"bin/java","-Xmx1400m","-XX:ActiveProcessorCount=3","-cp",d8,"com.android.tools.r8.D8",
         "--min-api","33","--lib",SDK/"platforms/android-37.2/android.jar","--output",target,files,stdlib],
        timeout=320,log="dex-"+n)
    assert "classes.dex" in zipfile.ZipFile(target).namelist()
    print(n,"dex",target.stat().st_size,flush=True)
    return target

def gpu_probe(call,n,path,mode,tag):
    # The default system driver, as used by Gpu.probe(). No vendor library overrides.
    # The reduced floor is an independent diagnostic. It is not Auto's default for a Mac.
    sock="@dev.idroid.panel.gpu-probe."+str(uuid.uuid4())
    small="export M2V_SMALL_FLOOR=1" if mode=="small" else ":"
    script=f"""cd {path} || exit 5
export HOME=$PWD TMPDIR=$PWD/tmp XDG_CACHE_HOME=$PWD/.cache MESA_SHADER_CACHE_DIR=$PWD/.cache/mesa LD_LIBRARY_PATH=$PWD
mkdir -p "$TMPDIR" "$MESA_SHADER_CACHE_DIR"
{small}
: > probe.log
./gpu-host -v {sock} > probe.log 2>&1 &
p=$!
i=0
until grep -Fq 'gpu-host: listening on {sock}' probe.log || ! kill -0 "$p" 2>/dev/null; do
  sleep 0.1
  i=$((i+1))
  if [ "$i" -ge 150 ]; then echo LAB_PROBE_TIMEOUT; break; fi
done
if kill -0 "$p" 2>/dev/null; then kill -TERM "$p"; fi
wait "$p"; echo LAB_PROBE_EXIT $?
cat probe.log
"""
    rc,t=call(["shell",script],limit=34,must=False)
    assert rc==0,(rc,t[:155])
    t=t.replace(sock,"<probe>")
    (W/"log"/(tag+"-"+n+"-"+mode+".txt")).write_text(t)
    ready="gpu-host: listening on <probe>" in t
    floor=next((line for line in t.splitlines() if "below the runtime" in line),None)
    reason="listening" if ready else "timeout" if "LAB_PROBE_TIMEOUT" in t else "below_floor" if floor else "other"
    codes=re.findall(r"LAB_PROBE_EXIT (\d+)",t)
    print(n,mode,reason,(floor or t[:150])[:190],flush=True)
    return dict(ready=ready,reason=reason,exit=int(codes[-1]) if codes else None,
                lacks=(floor.split("it lacks ")[-1].split("); refused")[0].split("; BelowFloor")[0][:1800] if floor else None))

def run_avd(render,java):
    tag="avd-"+render
    check=W/"out/android-vkinfo"
    run([LLVM/"bin/aarch64-linux-android29-clang","-O2","-fPIE","-pie",HERE/"vkinfo.c","-ldl","-o",check])
    with session(driver=render) as (call,info):
        d="/data/local/tmp/ylab"
        call(["shell","mkdir -p "+d])
        call(["push",check,d+"/vkinfo"])
        rc,txt=call(["shell",d+"/vkinfo libvulkan.so"],must=False)
        print("Vulkan",rc,txt[:142],flush=True)
        info["vulkan"]=[l.split("\t")[1:] for l in txt.splitlines() if l.startswith("LAB_VK\t")]
        info["vulkan_exit"]=rc
        info["kbase"]=call(["shell","if [ -e /dev/mali0 ] || [ -e /dev/mali ]; then echo yes; else echo no; fi"])[1].strip()=="yes"
        results=dict(platform=info,probes={},tests={})
        for n in NAMES:
            path=d+"/"+n
            call(["shell","mkdir -p "+path+"/tmp"])
            r=W/n/"build/gpu/host"
            for src in (r/"bin/gpu-host",r/"bin/reims-vgpu-compile",W/"out"/n/"graphics/libreims_vgpu.so"):
                call(["push",src,path+"/"+src.name],limit=80)
            results["probes"][n]={a:gpu_probe(call,n,path,a,tag) for a in ("full","small")}
            if java:
                testjar=W/"out"/n/"tests.jar"
                call(["push",testjar,path+"/tests.jar"])
                cases=[t for t in CASES if (W/n/"tests/android"/(t+"Test.java")).exists()]
                results["tests"][n]={}
                for t in cases:
                    line="cd "+path+" && export CLASSPATH=$PWD/tests.jar && timeout 28 app_process -Djava.io.tmpdir=$PWD/tmp /system/bin "+PKG+t+"Test"
                    if t=="CameraProfile":line+=" $PWD/tmp"
                    rc,txt=call(["shell",line],limit=38,must=False)
                    (W/"log"/(tag+"-"+n+"-"+t+".txt")).write_text(txt)
                    results["tests"][n][t]=rc
                    if rc:
                        print("failure",n,t,rc,txt[-205:],flush=True)
                        if t=="AudioEof":
                            _,crash=call(["shell","logcat -b crash -t 55 -v brief"],must=False)
                            combined=txt+"\n"+crash
                            results.setdefault("audio_eof_flags",{})[n]=dict(
                                bind="LocalSocket.bind" in combined,denied="Permission denied" in combined,
                                audio_case="AudioEofTest" in combined)
                print(n,"Android tests",len(cases),"passed",sum(v==0 for v in results["tests"][n].values()),flush=True)
            save(REPORTS/(tag+".json"),results)

if __name__=="__main__":
    assert __debug__
    driver=sys.argv[1] if len(sys.argv)>1 else "swiftshader"
    java="--probe-only" not in sys.argv
    if java:
        for n in NAMES:dex(n)
    run_avd(driver,java)
