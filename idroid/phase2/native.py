# SPDX-License-Identifier: GPL-3.0-or-later
"""Build Android arm64 binaries and upstream static Linux tests, without installation."""
from lab import *

def kernel(n):
    root = W/n
    run(["sh","scripts/build.sh"],root,timeout=900,log="kernel-"+n)
    out = root/"build/android/ikernel"
    arch = run(["file","-b",out])[1].strip()
    assert "ARM aarch64" in arch and "statically linked" in arch, arch
    return {"sha256":digest(out),"bytes":out.stat().st_size, "file":arch}

def host(n):
    root = W/n
    # Sources are stored as regular text. Use /bin/sh explicitly for the nested script.
    test="tests/host/triagelogtest.sh"
    body=(root/test).read_text()
    shrun=body.replace('"$TRIAGE"', 'sh "$TRIAGE"')
    run(["sh","-c",shrun,test],root,log="triage-"+n)
    test="scripts/test-host.sh"
    body=(root/test).read_text()
    assert body.count("sh tests/host/triagelogtest.sh")==1
    recipe=body.replace("sh tests/host/triagelogtest.sh",": # already tested")
    assert '[ "$1" = build ] && exit 0' in recipe
    run(["sh","-c",recipe,test,"build"],root,timeout=2600,log="host-build-"+n,extra={"JOBS":"4"})
    # The upstream local Linux path builds this test on the runner. Cross-build
    # the same sources with Android's static C++ runtime for the firmware-free VM.
    wq = re.search(r"build_workqtest\(\) \{.*?\n\}",body,re.S)[0]
    assert "tests/host/workqtest.cpp" in wq and "kernel/*.cpp" in wq
    pool = body[body.index('PIDS=""'):body.index('OBJ="$(mktemp -d)"')]
    run(["sh","-ec",pool+'OBJ="$(mktemp -d)"\n'+wq+'\nbuild_workqtest\n'],root,timeout=900,
        log="workq-"+n,extra={"JOBS":"4","CXX_HOST":LLVM/"bin/aarch64-linux-android33-clang++"})
    names=re.search(r'\nHOST_TESTS="\n([^"]+)"',body)[1].split()+["workqtest","locktest"]
    assert len(names)==len(set(names))
    bins={t:root/"build/host"/t for t in names}
    for t,path in bins.items():
        hdr=path.read_bytes()[:20]
        assert hdr[:6]==b"\x7fELF\x02\x01" and hdr[18:20]==b"\xb7\x00",t
    return {"triage_log":True, "tests":{t:digest(path) for t,path in bins.items()}}

if __name__=="__main__":
    assert __debug__
    report=dict(ndk=(NDK/"source.properties").read_text().splitlines()[1],
                compiler=run([LLVM/"bin/clang++","--version"])[1].splitlines()[0],
                cmake=run(["cmake","--version"])[1].splitlines()[0],
                ninja=run(["ninja","--version"])[1].strip(),builds={})
    for name in NAMES:
        rec={"kernel":kernel(name)}
        print(name, rec, flush=True)
        rec.update(host(name))
        print(name, "built",len(rec["tests"]), flush=True)
        report["builds"][name]=rec
    save(REPORTS/"native.json",report)
