# SPDX-License-Identifier: GPL-3.0-or-later
"""Call the actual compiled Gpu.probe on Android, without signing any new APK.
The small test context supplies preferences, a package time and temporary directories.
"""
from android_vm import *
from panel_build import FULL_JDK
from guide import APK, SHA
import zipfile

DRIVER_LIBS=["libidroid_vulkan.so","libvulkan_freedreno.so","libvulkan_panfrost.so",
             "libhook_impl.so","libmain_hook.so","libfile_redirect_hook.so","libgsl_alloc_hook.so"]
BUILD_LIBS=["libgpuhost.so","libreims_vgpu.so","libreims_vgpu_compile.so"]
CLASSPATH="/system/framework/android.test.base.jar:/system/framework/android.test.mock.jar:tests.jar:probe.jar"

def build(n):
    out=W/"out"/n
    folder=out/"probe"
    folder.mkdir(exist_ok=True)
    f=folder/"classes"
    f.mkdir(exist_ok=True)
    api=SDK/"platforms/android-37.2"
    cp=[api/"android.jar",api/"optional/android.test.mock.jar",out/"input.jar"]
    run([FULL_JDK/"bin/javac","-encoding","UTF-8","--release","8","-Xlint:-options",
         "-d",f,"-cp",":".join(map(str,cp)),HERE/"GpuAppProbe.java",HERE/"GpuExportProbe.java"],log="probe-javac-"+n)
    d8=next((W/"cache/gradle/caches/modules-2/files-2.1/com.android.tools.build/builder/9.5.3").glob("*/builder-9.5.3.jar"))
    run([FULL_JDK/"bin/java","-XX:ActiveProcessorCount=2","-Xmx640m","-cp",d8,"com.android.tools.r8.D8",
          "--min-api","33","--lib",cp[0],"--lib",cp[1],"--classpath",cp[2],
          "--output",folder/"probe.jar",*sorted(f.rglob("*.class"))],timeout=70,log="probe-d8-"+n)
    meta=json.loads((REPORTS/"apk.json").read_text())
    assert digest(APK)==meta["sha256"]==SHA
    with zipfile.ZipFile(APK) as z:
        for lib in DRIVER_LIBS:
            dest=folder/lib
            dest.write_bytes(z.read("lib/arm64-v8a/"+lib))
            assert digest(dest)==meta["libraries"][lib]["sha256"]
    assert set(x.name for x in (out/"graphics").glob("*.so"))>=set(BUILD_LIBS)

def parse(txt):
    rows=[]
    for line in txt.splitlines():
        if not line.startswith("LAB_POLICY "):continue
        _,cycle,answer,driver,style,valid,mali,modes,listens,lacks=line.split()
        assert answer in {"YES","EXPERIMENTAL","APPS","SERVICES","REFUSED","NO_HOST","FAILED"}
        assert driver in {"none","panvk","turnip","system"} and style in {"none","small","adapt","full"}
        assert all(v in ("true","false") for v in [valid,mali,listens,lacks])
        rows.append(dict(boot=int(cycle),verdict=answer,driver=driver,variant=style,
                         stamp_match=valid=="true",mali=mali=="true",modes=int(modes),
                         listening=listens=="true",below_floor_seen=lacks=="true"))
    assert [r["boot"] for r in rows]==[0,1]
    return rows

def series(render):
    results={}
    with session(driver=render,ram_mib=8192) as (call,info):
        for n in NAMES:
            d="/data/local/tmp/ylab-probe/"+n
            out=W/"out"/n
            call(["shell","mkdir -p "+d+"/lib "+d+"/tmp"])
            for lib in DRIVER_LIBS+BUILD_LIBS:
                src=out/("probe" if lib in DRIVER_LIBS else "graphics")/lib
                call(["push",src,d+"/lib/"+lib],limit=80)
            call(["push",out/"tests.jar",d+"/tests.jar"])
            call(["push",out/"probe/probe.jar",d+"/probe.jar"])
            results[n]={}
            for g in ("MAC","PAD"):
                results[n][g]={}
                for m in (("AUTO","SYSTEM","PANVK","TURNIP") if render=="host" else ("AUTO","SYSTEM")):
                    cmd=f"""cd {d} && export HOME=$PWD TMPDIR=$PWD/tmp LD_LIBRARY_PATH=$PWD/lib CLASSPATH={CLASSPATH}
timeout 160 app_process -Djava.io.tmpdir=$PWD/tmp /system/bin dev.idroid.panel.GpuAppProbe {d} {g} {m}"""
                    rc,t=call(["shell",cmd],limit=180,must=False)
                    if rc:
                        # Only our app_process and its own short crash buffer from this empty test image.
                        _,extra=call(["shell","logcat -b crash -t 35 -v brief"],must=False)
                        (W/"log"/("policy-"+render+"-"+n+"-failure.txt")).write_text((t+extra)[-5500:])
                        raise RuntimeError("policy probe failed: "+str(rc))
                    rows=parse(t)
                    results[n][g][m]=rows
                    print(n,g,m,[(r["verdict"],r["driver"],r["stamp_match"]) for r in rows],flush=True)
            save(REPORTS/("policy-android-"+render+".json"),
                 dict(platform=info,driver_source=SHA,driver_libs=DRIVER_LIBS,compiled=BUILD_LIBS,runs=results))

if __name__=="__main__":
    assert __debug__
    for n in NAMES:build(n)
    if "--compile" not in sys.argv:
        for render in sys.argv[1:] or ["host","swiftshader"]:series(render)
