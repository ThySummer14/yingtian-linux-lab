# SPDX-License-Identifier: GPL-3.0-or-later
"""Distinguish early-boot, transient and persistent failures in the diskless lab."""
from vm import *

def probe(tag, warm=False):
    cases=["sensorstest","iokittest","chroottest","keventvnodetest","socktest"]
    files={n+"/"+t:W/n/"build/host"/t for n in NAMES for t in cases}
    s="""
    run_one() {
        echo TRIAL "$1" "$2" "$3" "$(cut -d. -f1 /proc/uptime)"
        timeout -s KILL 22 /$1/$2 >/tmp/probe.log 2>&1
        status=$?
        echo SUMMARY "$1" "$2" "$3" "$status"
        if [ "$status" != 0 ]; then
          grep -iE 'FAIL|error:|unexpected|want |not ok' /tmp/probe.log |head -18
        fi
    }
    for n in base t15; do run_one $n sensorstest cold; done
    for n in base t15; do run_one $n iokittest cold; done
    for n in base t15; do run_one $n chroottest early; done
    for i in 1 2; do
       for n in t15 base; do
           run_one $n keventvnodetest $i
           run_one $n socktest $i
       done
    done
    # The original location tests hand the kernel timestamps 30 seconds in the past.
    while [ "$(cut -d. -f1 /proc/uptime)" -lt 36 ]; do /busybox sleep 1; done
    for n in base t15; do
        run_one $n sensorstest aged
        run_one $n iokittest aged
        run_one $n chroottest aged
    done
    """
    t=launch(tag,s,files,timeout=340,memory=1680)
    times={(a,b,c):int(d) for a,b,c,d in re.findall(r"^TRIAL (\w+) (\w+) (\w+) (\d+)",t,re.M)}
    results=[dict(branch=a,test=b,case=c,uptime_s=times[a,b,c],exit=int(d)) for a,b,c,d in re.findall(
        r"^SUMMARY (\w+) (\w+) (\w+) (\d+)",t,re.M)]
    print(tag,len(results),[(q["branch"],q["test"],q["case"]) for q in results if q["exit"]])
    assert len(results)==len(times)==20
    save(REPORTS/(tag+".json"),results)
if __name__=="__main__":
    probe("probe-"+sys.argv[1])
