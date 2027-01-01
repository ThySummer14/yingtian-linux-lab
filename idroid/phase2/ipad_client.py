# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the iPhoneOS portion of the pinned build-gpu.sh in a separate output directory.
Requires an existing Xcode SDK and the matching Apple Metal compiler. No firmware.
"""
from lab import *
from gpu_next import cargo_env

SDK=TOOLS/"apple/Developer/Platforms/iPhoneOS.platform/Developer/SDKs/iPhoneOS.sdk"
def client(n):
    repo=W/n
    src=repo/"scripts/build-gpu.sh"
    assert blob_id(src.read_bytes())==table(n)["scripts/build-gpu.sh"]
    text=src.read_text()
    body=text[text.index("bundle_shader() {"):text.index("    # The watch's:")]
    assert body.count("sdk iphoneos")==4
    body=body.replace("sdk iphoneos",'sdk "$LAB_IOS_SDK"')
    script="set -eu\n. gpu/env.sh\nGPU_OUT=$LAB_OUT\n"+body+"\n}\nbuild_bundle\n"
    root=W/"out"/n/"client-ios"
    opts=cargo_env()|dict(JOBS="2",LAB_OUT=root,LAB_IOS_SDK=SDK)
    run(["bash","-c",script],repo,extra=opts,log="ipad-client-"+n,timeout=820)
    bundle=root/"bundle/reims-graphics.bundle"
    obj=root/"bundle/obj"
    exe=bundle/"reims-graphics"
    run(["codesign","--verify","--strict",bundle])
    arch=run(["lipo","-archs",exe])[1].split()
    assert arch==["arm64e"]
    status=(obj/"status.txt").read_text().splitlines()
    assert len(status)>30 and all(l.startswith("ok ") for l in status)
    wire,=bundle.glob("wire-version-*")
    met={}
    for item in ("RgfxTurn","RgfxPvrtc"):
        f=obj/(item+".metallib")
        content=f.read_bytes()
        assert content[:4]==b"MTLB" and len(content)>32 and content in exe.read_bytes()
        met[item]=dict(sha256=digest(f),size=f.stat().st_size,embedded=True)
    print(n,len(status),arch,wire.name,list(met),flush=True)
    return dict(script=digest(src),binary=digest(exe),arch=arch,size=exe.stat().st_size,
          wire=wire.name,units=len(status),shaders=met,local_ad_hoc=True)

if __name__=="__main__":
    assert __debug__
    version=run(["xcrun","--sdk",SDK,"--show-sdk-version"])[1].strip()
    met=run(["xcrun","--sdk",SDK,"metal","--version"],extra=cargo_env())[1].splitlines()[0]
    data=dict(ios_sdk=version,metal=met,clients={})
    for n in NAMES:
        data["clients"][n]=client(n)
        save(REPORTS/"ipad-client.json",data)
