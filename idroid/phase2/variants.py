# SPDX-License-Identifier: GPL-3.0-or-later
"""Local candidate patches. Never edit either pinned source directory."""
import difflib
import shutil
import tempfile
from lab import *

PATCH=HERE/"patches"
PATCH.mkdir(exist_ok=True)
def change(root,orig,files,name):
    patch=PATCH/(name+".patch")
    parts=[]
    for rel,txt in files.items():
        path=orig/rel
        before=path.read_text()
        tgt=root/rel
        tgt.parent.mkdir(parents=True,exist_ok=True)
        if not tgt.exists():shutil.copyfile(path,tgt)
        assert tgt.read_text()==before and txt!=before
        parts.extend(difflib.unified_diff(before.splitlines(True),txt.splitlines(True),
                                          fromfile="a/"+rel,tofile="b/"+rel))
    diff="".join(parts)
    if patch.exists():assert diff==patch.read_text(),patch
    else:patch.write_text(diff)
    for opts in (["--check"],[]):
        run(["git","apply","--whitespace=error",*opts,patch],root)
    for rel,txt in files.items():assert (root/rel).read_text()==txt
    return digest(patch)

def exports(n):
    root=W/n/"work/src/reims-vgpu"
    rel="crates/reims-vgpu-c/include/reims_vgpu.h"
    original=(root/rel).read_text()
    declaration="""
// Writes the latest Vulkan device's linear plane layout to four uint32_t values:
// alignment, size alignment, render-target tile bytes and header bytes.
// Pass a writable array of four elements. A null pointer returns false.
bool rvg_graphics_linear_plane_layout(uint32_t *out);
"""
    anchor="void rvg_write_counts(void);\n"
    assert original.count(anchor)==1
    updated=original.replace(anchor,anchor+declaration)
    (exe,)=[x for x in (root/"target/debug/build/reims-vgpu-c").glob("*/out/exports-*") if x.suffix==""]
    def run_test(r,tag):
        crate=r/"crates/reims-vgpu-c"
        rc,t=run([exe,"--test-threads=1"],crate,extra={"CARGO_MANIFEST_DIR":crate},must=False,log=tag+"-"+n)
        m=re.search(r"test result: \w+\. (\d+) passed; (\d+) failed;",t)
        assert m is not None
        return dict(passed=int(m[1]),failed=int(m[2]),exit=rc)
    before=run_test(root,"exports-before")
    with tempfile.TemporaryDirectory(dir=W/"tmp") as tmp:
        r=Path(tmp)
        shutil.copytree(root/"crates/reims-vgpu-c",r/"crates/reims-vgpu-c")
        sha=change(r,root,{rel:updated},"reims-linear-layout-header")
        after=run_test(r,"exports-after")
        # Check the declaration from C and C++ against the exact functions in both Android builds.
        inc=r/Path(rel).parent
        check='#include "reims_vgpu.h"\nint main(void) { uint32_t v[4]; return !rvg_graphics_linear_plane_layout(v); }\n'
        for lang,cc in [("c","clang"),("c++","clang++")]:
            run([LLVM/("bin/aarch64-linux-android33-"+cc),"-I",inc,"-Wall","-Werror","-x",lang,"-",
                 "-L",W/"out"/n/"graphics","-lreims_vgpu","-o",r/cc],r,payload=check.encode())
    assert before["failed"]==2 and after["passed"]==before["passed"]+2 and after["exit"]==0
    assert (root/rel).read_text()==original
    return dict(before=before,after=after,sha256=sha,android_c=True,android_cpp=True)

if __name__=="__main__":
    assert __debug__
    records={n:exports(n) for n in NAMES}
    print(records)
    save(REPORTS/"exports.json",records)
