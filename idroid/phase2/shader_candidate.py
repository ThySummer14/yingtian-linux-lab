# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the unmodified translator checks, then seven additional guard cases."""
from translation_check import CASES
from gpu_next import *
import tempfile

PATCH=HERE/"patches/metal2vulkan-own-pixel.patch"
SOURCE=Path("crates/metal2vulkan/src/spirv/requirements/own_pixel.rs")
EXTRA="spirv::requirements::own_pixel::tests::under_the_identity_domains_a_slots_element_is_its_binding"

def evidence(txt):
    hits=re.findall(r"failed: ([^\n]+) tob_read\n\s+left: \[\]\n\s+right: \[0\]",txt)
    out={"tob_mismatches":len(hits),"profiles":sorted(hits)}
    golden=re.search(r"(\d+) cell\(s\) changed.*SEMANTICS_VERSION (\d+), above the table's (\d+)",txt)
    if golden:
        out["golden_delta"],out["output_version"],out["table_version"]=map(int,golden.groups())
    return out

def check_variant(r,name,full=False):
    args=TASKS["translation"][1] if full else ["-p","metal2vulkan","--lib"]
    filters=[] if full else ["-E"," | ".join("test(="+t+")" for t in (*CASES[:2],EXTRA))]
    rc,txt=run(["cargo","nextest","run","--locked",*args,"-j","3","--no-fail-fast",
               "--status-level","fail",*filters],r,extra=cargo_env(),log=name,timeout=4200,must=False)
    result=report(txt,rc)
    if not result["complete"]:
        print(txt[-1550:],flush=True)
        raise RuntimeError(name+" did not complete")
    result.update(evidence(txt))
    print(name,result["passed"],"of",result["count"],result["failed_names"][:4],result.get("golden_delta"),flush=True)
    return result

def try_patch(n,full):
    origin=W/n/"work/src/metal2vulkan"
    patch=PATCH.read_text()
    tests="--- a/"+str(SOURCE.with_suffix("")/"tests.rs")
    impl,sep,extra=patch.partition(tests)
    assert sep and impl.startswith("--- a/"+str(SOURCE)+"\n") and (sep+extra).count("--- a/")==1
    out={"patch_sha256":digest(PATCH),"control_source":digest(origin/SOURCE)}
    path=REPORTS/("shader-candidate-"+n+(".json" if full else "-focused.json"))
    with tempfile.TemporaryDirectory(dir=W/"tmp") as temp:
        r=Path(temp)/"metal2vulkan"
        shutil.copytree(origin,r,ignore=shutil.ignore_patterns("target",".git"))
        def apply(change):
            run(["git","apply","--check","-"],r,payload=change.encode())
            run(["git","apply","-"],r,payload=change.encode())
        apply(sep+extra)
        assert digest(r/SOURCE)==digest(origin/SOURCE)
        out["control"]=check_variant(r,"guard-control-"+n)
        assert out["control"]["count"]==3 and set(out["control"]["failed_names"])==set((*CASES[:2],EXTRA))
        save(path,out)
        apply(impl)
        out["candidate_source"]=digest(r/SOURCE)
        out["focused"]=check_variant(r,"guard-change-"+n)
        assert out["focused"]["count"]==out["focused"]["passed"]==3
        save(path,out)
        if full:
            out["full"]=check_variant(r,"guard-full-"+n,True)
            save(path,out)
    assert digest(origin/SOURCE)==out["control_source"]

if __name__=="__main__":
    assert __debug__
    for label in [n for n in NAMES if n in sys.argv] or NAMES:
        try_patch(label,"--focused" not in sys.argv)
