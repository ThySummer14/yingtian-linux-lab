# SPDX-License-Identifier: GPL-3.0-or-later
"""Rebuild Android-side GPU and display targets plus the macOS Metal client. No installation."""
from lab import *
import shutil

def elf(path):
    rd=LLVM/"bin/llvm-readelf"
    _,hdr=run([rd,"--file-header","-lW","-d",path])
    assert "AArch64" in hdr
    loads=[line.split() for line in hdr.splitlines() if line.strip().startswith("LOAD ")]
    assert loads
    return dict(sha256=digest(path),size=path.stat().st_size,
                min_alignment=min(int(v[-1],0) for v in loads),
                congruent16k=all((int(v[1],0)-int(v[2],0))%16384==0 for v in loads),
                needed=re.findall(r"Shared library: \[([^\]]+)\]",hdr))

def android(n,build):
    r=W/n
    d=r/"build/gpu"
    if build:
        run(["bash","scripts/build-gpu.sh","lib","host"],r,timeout=2100,log="gpu-lib-"+n,
            extra={"CARGO_NET_OFFLINE":"true","CARGO_BUILD_JOBS":3,"CARGO_PROFILE_RELEASE_CODEGEN_UNITS":"8"})
    out=W/"out"/n/"graphics"
    out.mkdir(parents=True,exist_ok=True)
    cc=LLVM/"bin/aarch64-linux-android29-clang"
    strip=LLVM/"bin/llvm-strip"
    args=[cc,"-O2","-Wall","-Wextra"]
    run(args+["-shared","-fPIC","-o",out/"libidroidpanel.so","app/jni/display.c","app/jni/video.c",
              "-landroid","-lnativewindow","-llog","-ldl"],r,log="display-"+n)
    run(args+["-fPIE","-pie","-o",out/"libidroidrelay.so","tools/display-relay.c"],r,log="relay-"+n)
    for dest,src in [("libgpuhost.so","bin/gpu-host"),("libreims_vgpu.so","lib/libreims_vgpu.so"),
                     ("libreims_vgpu_compile.so","bin/reims-vgpu-compile")]:
        run([strip,"-o",out/dest,d/"host"/src])
    run([strip,"--strip-debug","-o",out/"libikernel.so",r/"build/android/ikernel"])
    libs={f.name:elf(f) for f in sorted(out.glob("*.so"))}
    assert len(libs)==6
    assert "libreims_vgpu.so" in libs["libgpuhost.so"]["needed"]
    return libs

def mac(n,build):
    r=W/n/"work/src/reims-vgpu/guest/bundle"
    out=W/n/"build/gpu/bundle-mac/build"
    out.mkdir(parents=True,exist_ok=True)
    if build:
        run(["make","-j3","BUILD="+str(out),"PACKAGE_ARCHS=arm64e arm64","package"],r,timeout=1320,log="bundle-mac-"+n)
    bundle=out/"package/reims-graphics.bundle"
    exe=bundle/"Contents/MacOS/reims-graphics"
    run(["codesign","--verify","--strict",bundle])
    arch=run(["lipo","-archs",exe])[1].strip().split()
    assert sorted(arch)==["arm64","arm64e"]
    items=["serializer_tests","video_h264_tests","video_h265_tests","video_driver_tests",
           "inherited_tests","protocol_members_tests"]
    tests={}
    for test in items:
        cmd=["make","-j3","BUILD="+str(out),"ARCH=arm64",out/test]
        rc,txt=run(cmd,r,timeout=480,must=False,log="make-"+test+"-"+n)
        if rc:
            print("compile",test,rc,txt[-330:],flush=True)
            tests[test]={"compiled":False}
            continue
        args=[]
        if test in ("inherited_tests","protocol_members_tests"):args=[exe]
        if test=="protocol_members_tests":args+=["tests/protocol_members.txt","tests/protocol_members_releases.txt","src"]
        rc,txt=run([out/test,*args],r,timeout=210,must=False,log="run-"+test+"-"+n)
        print(n,test,rc,txt[-160:],flush=True)
        tests[test]=dict(compiled=True,exit=rc)
    return dict(sha256=digest(exe),size=exe.stat().st_size,arch=arch,local_ad_hoc=True,tests=tests)

if __name__=="__main__":
    assert __debug__
    build="--reuse" not in sys.argv
    out=dict(rust=run(["rustc","--version"])[1].strip(),sdk=run(["xcrun","-sdk","macosx","--show-sdk-version"])[1].strip(),
             builds={})
    for n in NAMES:
        out["builds"][n]=dict(android=android(n,build),mac=mac(n,build))
        save(REPORTS/"graphics-build.json",out)
