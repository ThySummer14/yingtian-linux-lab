# SPDX-License-Identifier: GPL-3.0-or-later
"""Negative, A/A and A/B controls. Eager preparation is an experiment, not a suggested default.
The decoder still checks its own opt-in. The optional test deliberately overrides that check.
"""
from geometry_copy import *
import gpu_next
import time

def eager(root):
    # Isolate the runtime's duplicate environment read, without weakening one_path
    # or changing the condition for any actual draw in the command decoder.
    rel="crates/metal2vulkan-runtime/src/render.rs"
    orig=g.SRC/"metal2vulkan"
    old=(orig/rel).read_text()
    block='''    static ENABLED: std::sync::LazyLock<bool> = std::sync::LazyLock::new(|| {
        std::env::var("IDROID_MODE8_GEOMETRY").as_deref() == Ok("1")
    });
    let geometry = if !*ENABLED {
        Err([1, 0, 0])
    } else if gates != 0 {'''
    assert old.count(block)==1
    updated=old.replace(block,"""    // Lab-only cost tradeoff: prepare every eligible plan. The decoder
    // remains responsible for deciding whether to request geometry.
    let geometry = if gates != 0 {""")
    patch=HERE/"fixtures/eager-preparation-only.patch"
    patch.write_text("".join(difflib.unified_diff(old.splitlines(True),updated.splitlines(True),
                       fromfile="a/"+rel,tofile="b/"+rel)))
    assert root==W/"geometry-eager/work/src/metal2vulkan"
    run(["git","apply","--check","--whitespace=error",patch],orig)
    if (root/rel).read_text()==old:run(["git","apply",patch],root)
    assert (root/rel).read_text()==updated
    return digest(patch)

def main():
    air=g.shader()
    records=dict(air=digest(air),case=g.CASE,runs={})
    for name in ["geometry-copy","geometry-eager"]:
        r,sha=scratch(name)
        altered=name.endswith("eager")
        results={"fixture_patch":sha}
        if altered:
            results["experiment_patch"]=eager(r.parent/"metal2vulkan")
            results["runtime"]=gpu_next.check(name,"runtime")
        exe=g.binary(r,name)
        for icd in ("kosmic","lvp"):
            group={}
            for tag,on,aa in [("decoder_forced_without_env",False,False),("aa",True,True),("ab",True,False)]:
                result=g.exercise(r,exe,air,name+"-"+tag,icd,enabled=on,aa=aa)
                group[tag]=result
            results[icd]=group
            records["runs"][name]=results
            save(REPORTS/"geometry-controls.json",records)
    # Ensure the upstream tests, including one_path and 40-pair comparison, are unchanged.
    for name in ["geometry-copy","geometry-eager"]:
        for rel in ["crates/metal2vulkan-runtime/src/tests/one_path.rs","crates/metal2vulkan-runtime/src/geometry.rs"]:
            assert digest(W/name/"work/src/metal2vulkan"/rel)==digest(g.SRC/"metal2vulkan"/rel)
        flag=g.GUEST+"/cmdbuf/mode8.rs"
        assert digest(W/name/"work/src/reims-vgpu"/flag)==digest(g.SRC/"reims-vgpu"/flag)
if __name__=="__main__":
    assert __debug__
    main()
