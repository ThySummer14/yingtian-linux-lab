# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded, disposable QEMU test process limits only. No host setting changes."""
from vm import *
def probe():
    files={n+"/"+t:W/n/"build/host"/t for n in NAMES for t in ["iokittest","chroottest"]}
    spec=r"""
echo DEFAULTNOFILE $(ulimit -Sn) $(ulimit -Hn)
# Frame counters use earlier timestamps. Let the guest monotonic clock advance.
while [ "$(cut -d. -f1 /proc/uptime)" -lt 12 ]; do sleep 1; done
for m in 1024 1999 2000 2001 2048 4096; do
 [ "$m" -le "$(ulimit -Hn)" ] || exit 3
 for n in base t15; do
  for t in iokittest chroottest; do
   (ulimit -Sn "$m" && timeout -s KILL 25 /$n/$t) >/tmp/fd 2>&1
   rc=$?
   echo LIMIT "$m" "$n" "$t" "$rc"
   if [ "$rc" != 0 ]; then grep -i ^fail /tmp/fd|head -3; fi
  done
 done
done
"""
    t=launch("fd-limits",spec,files,memory=1820,timeout=530)
    d=re.search(r"DEFAULTNOFILE (\d+) (\d+)",t)
    assert d,t[:420]
    rows=[dict(limit=int(m),branch=n,test=test,exit=int(status)) for m,n,test,status in re.findall(
        r"^LIMIT (\d+) (\w+) (\w+) (\d+)",t,re.M)]
    assert len(rows)==24 and all((r["exit"]==0)==(r["limit"]>2000) for r in rows)
    print(d[0],[(r["limit"],r["test"],r["exit"])for r in rows if r["branch"]=="base"])
    save(REPORTS/"fd-limits.json",dict(soft=int(d[1]),hard=int(d[2]),cases=rows))
if __name__=="__main__":probe()
