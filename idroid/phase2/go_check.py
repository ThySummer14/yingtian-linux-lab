# SPDX-License-Identifier: GPL-3.0-or-later
"""Build host + Android utilities and exercise locally generated display and filesystem fixtures."""
from lab import *
import shutil
import tempfile

MODULE="github.com/blacktop/go-apfs"
def one(n):
    src=W/n/"tools/fwprep"
    short=WORK/"t"
    short.mkdir(exist_ok=True)
    opts={"GOPROXY":"off","TMPDIR":short}
    run(["go","mod","verify"],src,extra=opts)
    original=Path(run(["go","list","-m","-f","{{.Dir}}",MODULE],src,extra=opts)[1].strip())
    out=W/"out"/n
    out.mkdir(exist_ok=True)
    def copyfile(f,g):
        Path(g).write_bytes(Path(f).read_bytes())
    with tempfile.TemporaryDirectory(dir=W/"tmp") as tmp:
        path=Path(tmp); apfs=path/"apfs"; cwd=path/"fwprep"
        for root,dest in ((original,apfs),(src,cwd)):
            for file in root.rglob("*"):
                if not file.is_file(): continue
                target=dest/file.relative_to(root)
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(file,target)
        patches=[]
        for patch in ["go-apfs.patch","go-apfs-owner.patch","go-apfs-meta.patch"]:
            if not (src/patch).exists():continue
            run(["patch","-s","-f","-F","0","-p1"],apfs,payload=(src/patch).read_bytes())
            patches.append(patch)
        run(["go","mod","edit","-replace="+MODULE+"=../apfs"],cwd,extra=opts)
        results={"apfs":patches}
        for target in ("host","android"):
            settings=opts.copy()
            if target=="android": settings.update(GOOS="android", GOARCH="arm64", CC=LLVM/"bin/aarch64-linux-android29-clang")
            f=out/("fwprep-"+target)
            run(["go","build","-trimpath",*(["-ldflags=-s -w"] if target=="android" else []),"-o",f,"."],cwd,
                extra=settings,timeout=500,log="go-"+n+"-"+target)
            results[target]=dict(sha256=digest(f),size=f.stat().st_size,format=run(["file","-b",f])[1].strip())
            print(n,target,f.stat().st_size,flush=True)
        vet,log=run(["go","vet","./..."],cwd,extra=opts,must=False,timeout=280,log="vet-"+n)
        results["vet"]=vet
        if vet:print(log[:400])
        # No permission, account, key or device setup on either Mac, no disk images.
        omit=set()
        for path in cwd.glob("*_test.go"):
            text=path.read_text()
            for fn in re.finditer(r"(?ms)^func (Test\w+)\(.*?(?=^func |\Z)", text):
                if (re.search(r"os\.(?:Chmod|Chown)|hdiutil|syscall\.(?:Chmod|Chown)|exec\.Command\(",fn[0])
                    or re.search("Admin|Password|Keychain|Passcode|KeyStore|Account|Signed|BootstrappedKey",fn[1])):
                    omit.add(fn[1])
        results["omitted_by_filter"]=sorted(omit)
        for kind,selection in (("fwprep",["-skip","^("+"|".join(sorted(omit))+")$","."]),("apfs",["-run","^TestReader",MODULE])):
            rc,text=run(["go","test","-json","-count=1","-timeout=180s",*selection],cwd,timeout=280,
                        extra=opts,must=False,log="go-test-"+n+"-"+kind)
            rec={"pass":[],"skip":[],"fail":[]}
            for line in text.splitlines():
                if not line.startswith("{"):continue
                ev=json.loads(line)
                if ev.get("Test") and "/" not in ev["Test"] and ev["Action"] in rec:
                    rec[ev["Action"]].append(ev["Test"])
            print(n,kind,rc,{k:len(v) for k,v in rec.items()},rec["fail"][:5],flush=True)
            results[kind]=dict(status=rc,**rec)
            if rc and not rec["fail"]: print(text[-420:])
        return results
if __name__=="__main__":
    assert __debug__
    results={n:one(n) for n in NAMES}
    save(REPORTS/"go.json",results)
