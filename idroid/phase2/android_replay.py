# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the union of failed original tests serially with the same binaries, two RAM settings and two renderers."""
from gpu_android_run import *

def sources():
    failures={}
    for n in NAMES:
        for suffix in ("","-8g"):
            path=REPORTS/("lib-android-host-"+n+suffix+".json")
            data=json.loads(path.read_text())
            assert len(data["runs"])>=9
            for k,run_ in data["runs"].items():
                if run_["failed"]:failures.setdefault(k,set()).update(run_["failed"])
    return {k:sorted(v) for k,v in sorted(failures.items())}

def context(call):
    checks={}
    for k,cmd in [
        ("fifo","mkfifo /data/local/tmp/ylib-pipe"),
        ("max_map_count","cat /proc/sys/vm/max_map_count"),
        ("mali","test -e /dev/mali0 || test -e /dev/mali"),
    ]:
        rc,t=call(["shell",cmd],must=False)
        checks[k]=dict(exit=rc,denied="Permission denied" in t or "Operation not permitted" in t,
                numeric=t.strip().isdigit())
    return checks

def experiment(renderer,ram,cases):
    label=f"serial-{renderer}-{ram}"
    data={"requested":cases,"runs":{}}
    with session(driver=renderer,ram_mib=ram) as (call,info):
        data["platform"]=info
        data["checks"]=context(call)
        for n in NAMES:
            root="/data/local/tmp/ylib-"+n
            path=stage(call,n,root,ram,run_label=label)
            rows=json.loads((REPORTS/"lib-android-build.json").read_text())[n]
            data["runs"][n]={key:collect(call,n,key,rows[key],root,path,1,only=names)
                             for key,names in cases.items()}
        save(REPORTS/(label+".json"),data)
    return data

if __name__=="__main__":
    assert __debug__
    selected=sources()
    for render,ram in (("host",3072),("host",8192),("lavapipe",8192)):
        experiment(render,ram,selected)
