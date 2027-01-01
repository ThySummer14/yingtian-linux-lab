# SPDX-License-Identifier: GPL-3.0-or-later
"""Run real probes and the upstream archive writer in a fresh, isolated Android image."""
from policy_android import *
from report_zip import inspect

def examine():
    for n in NAMES:build(n)
    result={}
    with session(driver="host",ram_mib=8192,timeout=165) as (call,platform):
        for n in NAMES:
            d="/data/local/tmp/ylab-probe/"+n
            out=W/"out"/n
            call(["shell","mkdir -p "+d+"/lib "+d+"/tmp"])
            for lib in DRIVER_LIBS+BUILD_LIBS:
                src=out/("probe" if lib in DRIVER_LIBS else "graphics")/lib
                call(["push",src,d+"/lib/"+lib],limit=80)
            for item in (out/"tests.jar",out/"probe/probe.jar"):
                call(["push",item,d+"/"+item.name])
            cmd=f"""cd {d} && export HOME=$PWD TMPDIR=$PWD/tmp LD_LIBRARY_PATH=$PWD/lib CLASSPATH={CLASSPATH}
timeout 180 app_process -Djava.io.tmpdir=$PWD/tmp /system/bin dev.idroid.panel.GpuExportProbe {d}"""
            rc,t=call(["shell",cmd],limit=195,must=False)
            if rc or t.count("LAB_EXPORT ")!=2:
                _,crash=call(["shell","logcat -b crash -t 35 -v brief"],must=False)
                (W/"log"/("export-"+n+"-failure.txt")).write_text((t+crash)[-5500:])
                raise RuntimeError("export probe failed: "+str(rc))
            result[n]={}
            with tempfile.TemporaryDirectory(dir=W/"tmp") as temp:
                for guest in ("MAC","PAD"):
                    for label,state in [("active","matches"),("updated","stale")]:
                        tag=guest+"-"+label
                        name=tag+".zip"
                        path=Path(temp)/name
                        call(["pull",d+"/"+name,path])
                        entry=inspect(path)
                        assert set(entry)=={"device.txt","gpu-probe.log"}
                        head=entry["device.txt"]
                        assert head==dict(preference="AUTO",state=state,driver="system",mode=None),head
                        assert entry["gpu-probe.log"]["status"]=="ready"
                        result[n][tag]=entry
                        print(n,tag,head["state"],flush=True)
    save(REPORTS/"export-check.json",dict(platform=platform,source=SHA,probes=4,archives=result))

if __name__=="__main__":
    assert __debug__
    examine()
