# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the branch's optional whole-frame test with the memory fixture it requires.
Only the disposable test build asks the upstream pointer-refusal fixture to make a merged copy.
Do not remove any check in the renderer or any assertion in the upstream test.
"""
import difflib
import geometry as g
from lab import *

BUFFER="crates/reims-vgpu-vulkan/src/rt_platform/buffer.rs"
TEST=g.GUEST+"/cmdbuf/mode8_vulkan.rs"

def scratch(name="geometry-copy"):
    assert name in {"geometry-copy","geometry-eager"}
    g.FOLDER=W/name/"work/src"
    root=g.duplicate()
    repo=g.SRC/"reims-vgpu"
    parts=[]
    for rel in [BUFFER,TEST]:
        old=(repo/rel).read_text()
        if rel==BUFFER:
            # Reuse the crate's own test double, only within this feature-gated test process.
            s=old.replace("#[cfg(test)]\nthread_local! {\n    /// Whether this thread's imports",
                          '#[cfg(any(test, feature = "testkit"))]\nthread_local! {\n    /// Whether this thread\'s imports')
            s=s.replace("    #[cfg(test)]\n    if POINTER_REFUSED.get() {",
                        '    #[cfg(any(test, feature = "testkit"))]\n    if POINTER_REFUSED.get() {')
            mark="/// The tests' refusal of the thread's pointers"
            s=s.replace(mark,"""/// For this testkit build, ask the existing fake import to reject this thread's pointers.
#[cfg(feature = "testkit")]
pub fn lab_refuse_pointer(on: bool) {
    POINTER_REFUSED.set(on);
}

"""+mark)
        else:
            call="    assert_eq!(dec.decode(&device, heap.as_bytes()).unwrap(), Ok(()));"
            assert old.count(call)==1
            s=old.replace(call,"""    // Exercise the copied-heap path on a Vulkan backend that can also import in place.
    reims_vgpu_vulkan::rt_platform::buffer::lab_refuse_pointer(true);
"""+call+"""
    reims_vgpu_vulkan::rt_platform::buffer::lab_refuse_pointer(false);""")
            assert old.count("assert")==s.count("assert")
        assert old!=s
        parts.extend(difflib.unified_diff(old.splitlines(True),s.splitlines(True),
                    fromfile="a/"+rel,tofile="b/"+rel))
        if (root/rel).read_text()!=s:
            assert (root/rel).read_text()==old
            (root/rel).write_text(s)
    patch=HERE/"fixtures/mode8-copy-test.patch"
    patch.parent.mkdir(exist_ok=True)
    patch.write_text("".join(parts))
    run(["git","apply","--check","--whitespace=error",patch],repo)
    run(["git","apply","--reverse","--check",patch],root)
    return root,digest(patch)

if __name__=="__main__":
    assert __debug__
    air=g.shader()
    root,sha=scratch()
    f=g.binary(root,"copy")
    results=dict(fixture_patch=sha,air=digest(air),runs={})
    for driver in ("kosmic","lvp"):
        results["runs"][driver]=g.exercise(root,f,air,"copy",driver)
        save(REPORTS/"geometry-copy.json",results)
