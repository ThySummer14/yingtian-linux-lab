# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the five graphics packages from gpu/tests/lib-tests.sh for the Android target."""
from lab import *
PACKAGES=["reims-vgpu-"+p for p in ("vulkan","graphics","c","window")]+["reims-vgpu"]
def build(n):
    packages=[x for p in PACKAGES for x in ("-p",p)]
    cmd=["bash","-ec",'. gpu/env.sh; export JEMALLOC_SYS_WITH_LG_PAGE=14 AR="$NDK_BIN/llvm-ar" NM="$NDK_BIN/llvm-nm" RANLIB="$NDK_BIN/llvm-ranlib"; cd "$RVG"; exec cargo test --no-run --locked --target aarch64-linux-android "$@"',
         "build",*packages,"--features","reims-vgpu-vulkan/testkit,reims-vgpu/testkit",
         "--message-format=json-render-diagnostics"]
    rc,txt=run(cmd,W/n,log="lib-arm-"+n,extra=dict(CARGO_BUILD_JOBS=3,CARGO_CACHE_RUSTC_INFO=0,CARGO_NET_OFFLINE="true"),
               timeout=1850,must=False)
    if rc:
        print([l[:160] for l in txt.splitlines() if not l.startswith("{")][-9:])
        raise RuntimeError("Android unit build failed")
    root=W/n/"work/src/reims-vgpu"
    arts={}
    for line in txt.splitlines():
        if not line.startswith("{"):continue
        m=json.loads(line)
        if m.get("reason")!="compiler-artifact" or not m.get("executable") or not m["profile"]["test"]:continue
        crate=Path(m["manifest_path"]).parent.name
        exe=Path(m["executable"])
        assert crate in PACKAGES and exe.is_relative_to(root/"target/aarch64-linux-android")
        key=crate+"-"+m["target"]["name"]+"-"+m["target"]["kind"][0]
        assert re.fullmatch("[A-Za-z0-9_-]+",key) and key not in arts
        arts[key]=dict(crate=crate,path=str(exe.relative_to(root)),sha256=digest(exe))
    print(n,len(arts),len({r["crate"] for r in arts.values()}),flush=True)
    assert {r["crate"] for r in arts.values()}==set(PACKAGES)
    return arts
if __name__=="__main__":
    assert __debug__
    records={}
    for n in NAMES:
        records[n]=build(n)
        save(REPORTS/"lib-android-build.json",records)
