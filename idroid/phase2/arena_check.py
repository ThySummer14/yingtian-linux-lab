# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the shared-memory test's host page assumption. Only the scratch test is changed."""
import difflib
import shlex
import shutil
import tempfile
from gki import *

REL=Path("tests/host/locktest.cpp")
PATCH=HERE/"patches/locktest-page-padding.patch"
TARGET=W/"out/align-arena"
ORIGINAL="""      // Reserve all but 4096 bytes (4 x 1024-byte blocks) of the 8 GiB virtual arena.
      void* pad = shm::alloc((8ull << 30) - 8192 - 16);
      if (!pad) _exit(2);"""
CHANGED="""      // The arena header rounds up to a host page; a large allocation also
      // occupies whole pages. Leave one page, then consume individual 4 KiB
      // blocks until exactly one refill (4 x 1024 bytes) remains.
      constexpr size_t block_header = 16;
      constexpr size_t refill = 4 * 1024;
      const size_t page = static_cast<size_t>(getpagesize());
      void* pad = shm::alloc((8ull << 30) - 2 * page - block_header);
      if (!pad) _exit(2);
      for (size_t used = refill; used < page; used += refill) {
        if (!shm::alloc(refill - block_header)) _exit(2);
      }"""
def prepare_case(n):
    top=W/n
    original=(top/REL).read_text()
    recipe=(top/"scripts/test-host.sh").read_text()
    flags=shlex.split(re.search(r'KFLAGS="([^"]+)"',recipe)[1])
    opts="-Wl,--wrap=kill,--wrap=syscall,--wrap=clock_gettime"
    parts=["commpage","shm","counter","bsd_lock","proc","darwin"]
    rule=next(s for s in recipe.splitlines() if s.split()[:2]==["link_test","locktest"])
    assert shlex.split(rule)[2:]==[opts,str(REL)]+["$OBJ/"+p+".o" for p in parts]
    modified=original.replace(ORIGINAL,CHANGED)
    assert original.count(ORIGINAL)==1 and modified!=original
    if n=="base":
        PATCH.write_text("".join(difflib.unified_diff(original.splitlines(True),modified.splitlines(True),
                          "a/"+str(REL),"b/"+str(REL))))
    TARGET.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=W/"tmp") as tmp:
        root=Path(tmp)
        (root/REL.parent).mkdir(parents=True)
        shutil.copytree(top/"kernel",root/"kernel")
        f=root/REL
        f.write_text(original)
        run(["git","apply","--check",PATCH],root)
        run(["git","apply",PATCH],root)
        assert f.read_text()==modified
        cc=[LLVM/"bin/clang++",*flags]
        objects=[]
        for src in parts:
            objects.append(src+".o")
            run([*cc,"-c","kernel/"+src+".cpp","-o",objects[-1]],root,timeout=150)
        def build(label):
            run([*cc,"-static","-Wl,--gc-sections",opts,REL,*objects,"-o",TARGET/(n+label)],root,timeout=120)
        build("")
        # An extra 4 KiB leaves nothing for the four concurrent workers. That
        # negative control must continue to trip the existing assertion.
        f.write_text(modified.replace("used = refill;","used = 0;"))
        build("-negative")
    assert (top/REL).read_text()==original

def main():
    assert __debug__
    files={}
    for n in NAMES:
        prepare_case(n)
        old=W/n/"build/host/locktest"
        assert digest(old)==json.loads((REPORTS/"native.json").read_text())["builds"][n]["tests"]["locktest"]
        files.update({n+"-fixed":TARGET/n,n+"-negative":TARGET/(n+"-negative"),n+"-old":old})
    result=dict(patch=digest(PATCH),binaries={k:digest(path)for k,path in files.items()},results={})
    for k in (16,4):
        image,doc=inputs(k)
        raw=launch("arena-check-"+str(k),"""
        ulimit -Sn 4096 || exit 2
        for n in base-old base-fixed base-negative t15-old t15-fixed t15-negative; do
           timeout -s KILL 45 /$n > /tmp/run 2>&1
           echo LABARENA "$n" "$?" "$(grep -c 'near-capacity concurrent refill: FAILED' /tmp/run)"
        done
        """,files,memory=2048,timeout=345,kernel=(image,doc["sha256"]))
        data={label:dict(exit=int(code),refill_failed=int(where))for label,code,where in
              re.findall(r"LABARENA (\S+) (\d+) (\d+)",raw)}
        print(k,data,flush=True)
        assert set(data)==set(files)
        result["results"][str(k)]=data
        save(REPORTS/"arena.json",result)

if __name__=="__main__":main()
