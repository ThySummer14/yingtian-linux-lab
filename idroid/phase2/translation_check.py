# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay ordered prefixes in a fresh throwaway source tree. Never bless a changed result."""
from gpu_next import *
import tempfile

CASES=("pipeline::compile::tests::the_interface_states_the_textures_read_at_the_fragments_own_pixel",
       "tests::engine_fragment::own_pixel_reads_take_their_colours_input_where_the_word_says_so",
       "tests::golden_hashes::golden_hashes_match_the_table")
DIRECTORY=W/"base/gpu/patches/metal2vulkan"

def source(r):
    f=W/"deps/metal2vulkan.tar.gz"
    control=json.loads((REPORTS/"gpu-sources.json").read_text())["upstream"]["metal2vulkan"]
    assert digest(f)==control["sha256"]
    with tarfile.open(f,"r|gz") as ar:
        for item in ar:
            if item.isdir():continue
            assert item.isfile()
            prefix,rel=item.name.split("/",1)
            assert prefix=="metal2vulkan-"+control["revision"]
            dest=r/rel
            assert dest.resolve().is_relative_to(r) and not dest.exists()
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(ar.extractfile(item).read())
    lock=HERE/"locks/metal2vulkan.lock"
    if not (r/"Cargo.lock").exists():shutil.copyfile(lock,r/"Cargo.lock")
    assert digest(lock)==digest(r/"Cargo.lock")

def subset(r,idx,full=True):
    tests=CASES if full else CASES[:2]
    expr=" | ".join(f"test(={c})" for c in tests)
    rc,txt=run(["cargo","nextest","run","--locked","-p","metal2vulkan","--lib",
                "-j","2","--no-fail-fast","--status-level","fail","-E",expr],r,extra=cargo_env(),
               log=f"shaders-{idx}",timeout=960,must=False)
    out=report(txt,rc)
    if not out["complete"]:
        print(idx,"incomplete",txt[-295:],flush=True)
        return out
    assert out["count"]==len(tests)
    out["tob_mismatches"]=len(re.findall(r"failed: [^\n]+tob_read\n\s+left: \[\]\n\s+right: \[0\]",txt))
    golden=re.search(r"(\d+) cell\(s\) changed.*SEMANTICS_VERSION (\d+), above the table's (\d+)",txt)
    if golden:
        out["golden_delta"],out["output_version"],out["table_version"]=map(int,golden.groups())
    print(idx,out["passed"],"of",out["count"],"texture",out["tob_mismatches"],"golden",out.get("golden_delta"),flush=True)
    return out

def replay(indices,full,destination):
    patches=[line.strip() for line in (DIRECTORY/"series").read_text().splitlines()
             if line.strip() and not line.startswith("#")]
    assert len(patches)==128
    assert 0<=min(indices) and max(indices)<=len(patches)
    result={"names":CASES,"runs":{}}
    with tempfile.TemporaryDirectory(dir=W/"tmp") as d:
        r=Path(d)/"metal2vulkan"
        r.mkdir()
        source(r)
        for i,patch in enumerate(["pristine"]+patches):
            if i>max(indices):break
            if i:
                assert Path(patch).name==patch
                run(["git","apply","--whitespace=nowarn",DIRECTORY/patch],r)
            if i not in indices:continue
            test=subset(r,i,i in full)
            result["runs"][str(i)]={"through":patch,"test":test}
            save(REPORTS/destination,result)

if __name__=="__main__":
    assert __debug__
    replay([0,12,13,49,52,53,54,108,115,116,121,122,128],{0,108,115,116,121,122,128},"shader-control.json")
