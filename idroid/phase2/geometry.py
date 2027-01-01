# SPDX-License-Identifier: GPL-3.0-or-later
"""Reproduce the optional O3 3408x2272 BGRA test with a new Apple-compiled shader.
Plain runs use the original branch. Separate scratch copies can print gate decisions.
"""
from gpu_next import *
import struct

SRC=W/"t15/work/src"
GUEST="crates/reims-vgpu/src/graphics/decode"
FOLDER=W/"geometry/work/src"
FLAGS=["-p","reims-vgpu","--features","testkit","--lib"]
CASE="graphics::decode::cmdbuf::mode8_vulkan::mode8_cached_surface_pixels_and_writer_refusal"

def shader(msl=None,name="rectangle"):
    msl=msl or HERE/"rectangle.metal"
    f=W/("out/"+name+".air")
    run(["xcrun","--sdk","macosx","metal","-c",msl,"-o",f],extra=cargo_env(),log="msl-"+name)
    raw=f.read_bytes()
    if raw.startswith(b"\xde\xc0\x17\x0b"):
        start,sz=struct.unpack_from("<II",raw,8)
        assert raw[start:start+4]==b"BC\xc0\xde" and len(raw)>=start+sz
    else: assert raw.startswith(b"BC\xc0\xde")
    return f

def duplicate():
    for project in ("metal2vulkan","reims-vgpu"):
        dest=FOLDER/project
        if not dest.exists():
            shutil.copytree(SRC/project,dest,ignore=shutil.ignore_patterns("target",".git"))
    return FOLDER/"reims-vgpu"

def trace(r):
    assert r==FOLDER/"reims-vgpu"
    def amend(rel,edits):
        s=(SRC/"reims-vgpu"/rel).read_text()
        for before,after in edits:
            assert s.count(before)==1,before
            s=s.replace(before,after)
        (r/rel).write_text(s)
    amend(GUEST+"/cmdbuf.rs",[
        ("let dealt = (split.as_ref().filter(|_| may_deal && !events.mode8))",
         'eprintln!("YDBG mode8={} admitted={} recorded={} held={} behind={} whole={}", mode8,events.mode8,recorded.is_some(),self.pieces_held.get(),behind,whole);\n'
         '        let dealt = (split.as_ref().filter(|_| may_deal && !events.mode8))'),
        ("if events.mode8 && let Some([0, 0, w, h]) = hints.render_area {",
         'if events.mode8 {eprintln!("YDBG area={:?}", hints.render_area);}\n'
         '                if events.mode8 && let Some([0, 0, w, h]) = hints.render_area {'),
        ("mode8::observed(local);",'eprintln!("YDBG local={:?}",local); mode8::observed(local);')])
    amend(GUEST+"/cmdbuf/mode8.rs",[
        ("let bytes = entry.bytes?;\n        let (start, length) = entry.span?;",
          'eprintln!("YDBG entry bytes={} span={}",entry.bytes.is_some(),entry.span.is_some());\n'
          '        let bytes = entry.bytes?;\n        let (start, length) = entry.span?;'),
        ("let word = base.checked_add(offset)?;",
         'eprintln!("YDBG authorized"); let word = base.checked_add(offset)?;'),
        ("let entry = self.geometry_entry(color.texture_obj_id)?;",
         'eprintln!("YDBG selected={}", color.texture_obj_id); let entry = self.geometry_entry(color.texture_obj_id)?;'),
        ("if entry.shape.as_ref()?.block != block",
         'eprintln!("YDBG isolated={} shape={} grant={}", texture.isolated_geometry_image(), entry.shape.is_some(),entry.geometry_grant.is_some());\n'
         '        if entry.shape.as_ref()?.block != block'),
        ("let [x, y, width, height] = pipeline?.indexed_geometry_bounds(",
         'eprintln!("YDBG drawing"); let [x, y, width, height] = pipeline?.indexed_geometry_bounds(')])
    amend("crates/reims-vgpu-vulkan/src/rt_platform/buffer.rs",[
        ("let rt = self.made_rt()?;\n        let copy = self.copied()?;",
         'let rt = self.made_rt().or_else(||{eprintln!("YDBG no-buffer");None})?;\n'
         '        let copy = self.copied().or_else(||{eprintln!("YDBG no-copy");None})?;'),
        ("|| !command.rt().can_read_geometry_block(rt.block())\n        {\n            return None;",
         '|| !command.rt().can_read_geometry_block(rt.block())\n        {\n'
         '            eprintln!("YDBG block-rejected"); return None;')])
    amend("crates/reims-vgpu-vulkan/src/rt_platform/copied.rs",[
        ("if self.kind != Kind::Merges || !matches!(width, 2 | 4) || at % width != 0 {",
         'eprintln!("YDBG copied merge={}", self.kind==Kind::Merges);\n'
         '        if self.kind != Kind::Merges || !matches!(width, 2 | 4) || at % width != 0 {'),
        ("let mut base = self.base.try_lock()?;\n        if base.may_have_writer(chunk) {",
         'let mut base = self.base.try_lock().or_else(||{eprintln!("YDBG contended");None})?;\n'
         '        if base.may_have_writer(chunk) {eprintln!("YDBG writer");')])
    amend("crates/reims-vgpu-vulkan/src/rt_platform/render_pipeline.rs",[
        ("self.rt.indexed_position_bounds(viewport, count, index, word).ok()",
         'self.rt.indexed_position_bounds(viewport, count, index, word).inspect_err(|e| eprintln!("YDBG reason={:?}",e)).ok()')])

def binary(r,tag):
    f,=prepare(r,FLAGS,"geometry-"+tag)
    assert CASE+": test" in run([f,"--list","--ignored"])[1]
    return f

def exercise(r,exe,air,tag,icd="kosmic",enabled=True,aa=False):
    options=cargo_env()|{"IDROID_MODE8_AIR":air}
    if enabled:options["IDROID_MODE8_GEOMETRY"]="1"
    if aa:options["IDROID_MODE8_AA"]="1"
    if icd!="kosmic":
        dest=W/"out"/("geometry-"+icd)
        dest.mkdir(exist_ok=True)
        shutil.copy2(exe,dest/"run")
        shutil.copy2(DRIVERS/"libvulkan.dylib",dest/"libvulkan.1.dylib")
        exe=dest/"run"
        assert icd=="lvp"
        options.update(VK_DRIVER_FILES=DRIVERS/"lvp_icd.json",LP_NUM_THREADS="3",
                       DYLD_LIBRARY_PATH=str(dest)+":"+str(DRIVERS))
    log="geo-"+tag+"-"+icd
    rc,t=run([exe,"--ignored","--exact",CASE,"--nocapture","--test-threads=1"],
             r/"crates/reims-vgpu",extra=options,log=log,timeout=350,must=False)
    gate=re.search(r"failed: four checked bounds\n\s*left: (\d+)\n\s*right: (\d+)",t)
    pairs=re.findall(r"MODE8 pair (\d+) \((\d+), (\d+), (\d+)\) \((\d+), (\d+), (\d+)\)",t)
    passed=rc==0 and "1 passed" in t and len(pairs)==40
    traces=[l[l.index("YDBG ")+5:].strip()[:150] for l in t.splitlines() if "YDBG " in l]
    print(log,rc,"gate",gate.groups() if gate else None,"pairs",len(pairs),flush=True)
    if traces:print(list(dict.fromkeys(traces))[:12],flush=True)
    failure=re.search(r"panicked at .*?mode8_vulkan.rs:(\d+):",t)
    if failure: print("test line",failure[1],flush=True)
    return dict(exit=rc,passed=passed,enabled=enabled,driver=icd,
                failed_line=int(failure[1]) if failure else None,
                checked_bounds=int(gate[1]) if gate else 4 if passed else None,
                pairs=len(pairs),binary=digest(exe),traces=sorted(set(traces))[:20])

if __name__=="__main__":
    assert __debug__
    air=shader()
    result=dict(air=digest(air),shader=digest(HERE/"rectangle.metal"),case=CASE,
                fixture="independent Metal vertex+fragment",runs={})
    for kind in ["original","trace"]:
        r=SRC/"reims-vgpu" if kind=="original" else duplicate()
        if kind=="trace":trace(r)
        exe=binary(r,kind)
        for d in ["kosmic","lvp"]:
            result["runs"][kind+"-"+d]=exercise(r,exe,air,kind,d)
            save(REPORTS/"geometry.json",result)
