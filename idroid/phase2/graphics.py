# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the complete upstream GPU patch series against independently hashed archives."""
from lab import *
from sources import download, MATCH, SHA
import shutil, tempfile
DEPS = W / "deps"
PACKAGES = ("metal2vulkan", "reims-vgpu", "libadrenotools")

def prepare(component, fetch=False):
    lock=[l.split() for l in (W/"base/gpu/sources.lock").read_text().splitlines() if l.startswith(component+" ")][0]
    name,repo,rev=lock
    assert (W/"base/gpu/sources.lock").read_bytes()==(W/"t15/gpu/sources.lock").read_bytes()
    slug=repo.removeprefix("https://github.com/")
    assert repo=="https://github.com/"+slug and MATCH.fullmatch(slug) and SHA.fullmatch(rev)
    assert name==component==slug.split("/")[1] and name in PACKAGES
    if fetch:
        download(f"https://api.github.com/repos/{slug}/git/trees/{rev}?recursive=1",DEPS/(name+".json"))
        download(f"https://codeload.github.com/{slug}/tar.gz/{rev}",DEPS/(name+".tar.gz"),
                 max_bytes=128_000_000)
    tree=json.loads((DEPS/(name+".json")).read_text())
    assert tree["sha"]==rev and not tree["truncated"]
    # Accept GitHub's recursive tree as well as the compact cache. A Git tree
    # lists directories and submodules, but neither has a blob in the archive.
    hashes={r["path"]:r["sha"] for r in tree["tree"] if r["mode"] in {"100644","100755","120000"}}
    src=DEPS/(name+".tar.gz")
    count=0
    seen=set()
    size=0
    with tarfile.open(src,"r|gz") as arc:
        for entry in arc:
            if entry.isdir():continue
            prefix,path=entry.name.split("/",1)
            assert prefix==name+"-"+rev and path in hashes and path not in seen
            assert not Path(path).is_absolute() and ".." not in Path(path).parts
            assert entry.size<70_000_000 and (entry.issym() or entry.isfile()),path
            data=entry.linkname.encode() if entry.issym() else arc.extractfile(entry).read()
            if blob_id(data)!=hashes[path]:
                if blob_id(data.replace(b"\r\n",b"\n"))==hashes[path]:
                    data=data.replace(b"\r\n",b"\n")
                else:raise RuntimeError(("different from published blob",path))
            seen.add(path)
            if entry.issym():continue
            count+=1;size+=len(data)
    assert seen==hashes.keys(), (component,len(set(hashes)-seen),sorted(set(hashes)-seen)[:5])
    print(name, "checked",len(seen),"files",flush=True)
    return dict(repo=repo,revision=rev,verified=len(seen),regular=count,bytes=size,sha256=digest(src))

def apply(n,component,verified):
    tree=W/n/"work/src"
    target=tree/component
    tree.mkdir(parents=True,exist_ok=True)
    manifest=W/n/"gpu/patches"/component
    patches=[v.strip() for v in (manifest/"series").read_text().splitlines() if v.strip() and not v.startswith("#")]
    assert len(set(patches))==len(patches) and set(patches)=={f.name for f in manifest.glob("*.patch")}
    base=DEPS/(component+".tar.gz")
    proof=hashlib.sha256((verified["sha256"]+"".join(digest(manifest/x) for x in patches)).encode()).hexdigest()
    record=tree/(component+".lab.json")
    if record.exists() and target.is_dir():
        prev=json.loads(record.read_text())
        assert prev["proof"]==proof
        return prev
    assert not target.exists()
    tmp=Path(tempfile.mkdtemp(dir=tree))
    with tarfile.open(base,"r|gz") as archive:
        for entry in archive:
            if not entry.isfile(): continue
            path=entry.name.split("/",1)[1]
            dst=tmp/path
            assert dst.resolve().is_relative_to(tmp)
            dst.parent.mkdir(exist_ok=True,parents=True)
            dst.write_bytes(archive.extractfile(entry).read())
    mechanical=""
    if (manifest/"prepare.sh").is_file():
        assert component=="reims-vgpu"
        mechanical=run(["bash",manifest/"prepare.sh"],tmp)[1].strip().splitlines()[-1]
    for idx,patch in enumerate(patches,1):
        assert Path(patch).name==patch
        result,log=run(["git","apply","--whitespace=nowarn",manifest/patch],tmp,must=False)
        if result:
            raise RuntimeError((n,component,idx,patch,log[:630]))
    tmp.rename(target)
    print(n,component,len(patches),mechanical,flush=True)
    doc=dict(proof=proof,patches=len(patches),mechanical=mechanical,series=digest(manifest/"series"))
    save(record,doc)
    return doc
if __name__=="__main__":
    assert __debug__
    data=dict(upstream={},variants={k:{} for k in NAMES})
    for component in PACKAGES:
        data["upstream"][component]=prepare(component, "--fetch" in sys.argv)
        for n in NAMES:
            data["variants"][n][component]=apply(n,component,data["upstream"][component])
    save(REPORTS/"gpu-sources.json",data)
