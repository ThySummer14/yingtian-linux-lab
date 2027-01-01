# SPDX-License-Identifier: GPL-3.0-or-later
"""Collect local macOS reference behaviour. No network connections are opened."""
from lab import *
import select
from contextlib import closing
import tempfile

def vnode(path, act):
    flags=select.KQ_NOTE_WRITE|select.KQ_NOTE_EXTEND|select.KQ_NOTE_ATTRIB|select.KQ_NOTE_LINK
    fd=os.open(path,os.O_RDONLY)
    try:
        with closing(select.kqueue()) as k:
            k.control([select.kevent(fd,filter=select.KQ_FILTER_VNODE,
                flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR, fflags=flags)],0)
            act()
            got=k.control(None,1,1)
            assert len(got)==1
            return got[0].fflags
    finally:
        os.close(fd)

def ref():
    rows=[]
    for i in range(10):
        with tempfile.TemporaryDirectory(dir=W/"tmp") as root:
            p=Path(root); a=p/"a"; b=p/"b"
            create=vnode(p,lambda:a.write_bytes(b"x"))
            with a.open("ab",buffering=0) as writer:
                extend=vnode(a,lambda:writer.write(b"2"))
            with a.open("r+b",buffering=0) as writer:
                overwrite=vnode(a,lambda:writer.write(b"z"))
            rename=vnode(p,lambda:a.rename(b))
            remove=vnode(p,b.unlink)
            rows.append(dict(create=create,extend=extend,overwrite=overwrite,rename=rename,remove=remove))
    dest=W/"out/loopback"
    run(["xcrun","-sdk","macosx","clang","-arch","arm64","-O1","-Wall","-Wextra","-Werror",
         HERE/"loopback.c","-o",dest])
    probes=[]
    for i in range(5):
        _,text=run([dest],timeout=10)
        probes.append([dict(address=a,tag=int(t),flags=int(f),mtu=int(m),loopback=(l=="1"))
                       for a,t,f,m,l in (r.split() for r in text.splitlines())])
    assert all(len(group)==9 for group in probes)
    out=dict(os=platform.mac_ver()[0],darwin=platform.release(),vnode=rows,route=probes)
    print(out["os"],rows[0],probes[0])
    save(REPORTS/"reference.json",out)

if __name__=="__main__":
    ref()
