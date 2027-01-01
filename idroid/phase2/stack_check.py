# SPDX-License-Identifier: GPL-3.0-or-later
"""Isolate the NDK pthread stack constraint in the host fixture from sigaltstack."""
import difflib
import shutil
import shlex
import tempfile
from gki import *

REL=Path("tests/host/threadinfotest.cpp")
OLD="""  void* stack = reinterpret_cast<void*>(base + ThreadHost::kAltStackOffset);
  const size_t stack_sz = ThreadHost::kStackSize - ThreadHost::kAltStackOffset;"""
NEW="""  // This test uses a pthread stack to put the worker inside ThreadHost's range.
  // Unlike sigaltstack, bionic requires the supplied stack to be page aligned.
  const size_t page = static_cast<size_t>(getpagesize());
  const size_t offset = (ThreadHost::kAltStackOffset + page - 1) / page * page;
  void* stack = reinterpret_cast<void*>(base + offset);
  const size_t stack_sz = ThreadHost::kStackSize - offset;"""
TARGET=W/"out/align-host"
PATCH=HERE/"patches/threadinfo-page-alignment.patch"

def compile_case(name,out):
    root=W/name
    before=(root/REL).read_text()
    header=(root/"kernel/signals.h").read_text()
    assert "kAltStackOffset = 0x2000;" in header and "kStackSize = 0x40000;" in header
    assert before.count(OLD)==1 and "sigaltstack(&ss, nullptr)" in (root/"kernel/signals.cpp").read_text()
    script=(root/"scripts/test-host.sh").read_text()
    assert 'link_test threadinfotest tests/host/threadinfotest.cpp "$OBJ/mig.o" "$OBJ/signals.o"' in script
    flags=shlex.split(re.search(r'KFLAGS="([^"]+)"',script)[1])
    assert "--target=aarch64-linux-android33" in flags
    cxx=[LLVM/"bin/clang++",*flags]
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=W/"tmp") as temp:
        scratch=Path(temp)
        (scratch/REL.parent).mkdir(parents=True)
        shutil.copytree(root/"kernel",scratch/"kernel")
        after=before.replace(OLD,NEW)
        if name=="base":
            body="".join(difflib.unified_diff(before.splitlines(True),after.splitlines(True),
                                          "a/"+str(REL),"b/"+str(REL),n=3))
            PATCH.write_text(body)
        f=scratch/REL
        f.write_text(before)
        run(["git","apply","--check",PATCH],scratch)
        run(["git","apply",PATCH],scratch)
        assert f.read_text()==after
        run([*cxx,"-static","-Wl,--gc-sections",REL,"kernel/mig.cpp","kernel/signals.cpp",
             "-o",out/name],scratch,timeout=180,log="thread-fixture-"+name)
    if name=="base":
        run([*cxx,"-static",HERE/"stack_probe.cpp","-o",out/"probe"],log="stack-probe")
    assert (root/REL).read_text()==before

def main():
    assert __debug__
    files={}
    manifest=json.loads((REPORTS/"native.json").read_text())["builds"]
    for name in NAMES:
        compile_case(name,TARGET)
        old=W/name/"build/host/threadinfotest"
        assert digest(old)==manifest[name]["tests"]["threadinfotest"]
        files[name+"-old"]=old
        files[name+"-fixed"]=TARGET/name
    report=dict(patch=digest(PATCH),built={tag:digest(v) for tag,v in files.items()},results={})
    for k in BLOBS:
        image,doc=inputs(k)
        txt=launch("thread-check-"+str(k),"""
        ulimit -Sn 4096 || exit 2
        /probe
        for n in base-old base-fixed t15-old t15-fixed; do
            for i in 1 2 3; do
                timeout -s KILL 25 /$n > /tmp/run 2>&1
                echo LAB_THREAD "$n" "$?" "$(grep -c 'FAIL set ThreadHost-backed pthread stack' /tmp/run)"
            done
        done""",dict(files,probe=TARGET/"probe"),memory=1536,kernel=(image,doc["sha256"]),timeout=350)
        stacks=[list(map(int,r)) for r in re.findall(r"STACK_RESULT (\d+) (\d+) (\d+) (\d+)",txt)]
        results={name:[] for name in files}
        for name,status,where in re.findall(r"LAB_THREAD (\S+) (\d+) (\d+)",txt):
            results[name].append([int(status),int(where)])
        print(k,stacks,results,flush=True)
        report["results"][str(k)]=dict(columns=["page_bytes","offset","pthread","sigaltstack"],
                                      stack=stacks,case_columns=["exit","failure_mentions"],tests=results)
        save(REPORTS/"thread-stack.json",report)
if __name__=="__main__":main()
