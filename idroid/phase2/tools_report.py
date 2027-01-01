# SPDX-License-Identifier: GPL-3.0-or-later
"""Export non-identifying tool versions and checksums from this project only."""
from gpu_next import *
from panel_build import SDK,FULL_JDK

def main():
    versions={}
    for name,cmd in {
        "go":["go","version"],"java":[FULL_JDK/"bin/java","-version"],"rustc":["rustc","--version"],
        "cargo":["cargo","--version"],"nextest":["cargo","nextest","--version"],
        "llvm-as":["llvm-as","--version"],"spirv-val":["spirv-val","--version"],
        "metal-as":["xcrun","metal-as","--version"],"metal":["xcrun","metal","--version"],
        "clang":["xcrun","clang","--version"],"git":["git","--version"],
        "cmake":["cmake","--version"],"ninja":["ninja","--version"],
    }.items():
        _,t=run(cmd,extra=cargo_env())
        versions[name]=t.splitlines()[0].strip()
        if name=="llvm-as":versions[name]=next(l.strip() for l in t.splitlines() if "LLVM version" in l)
        assert "/Users/" not in versions[name]
    versions.update(python=platform.python_version(),macos=platform.mac_ver()[0],
                    machine=platform.machine(),gradle="9.9.4",agp="9.5.3")
    for folder in ("platforms/android-37.2","platforms/android-37.0","build-tools/36.0.0","build-tools/37.0.0",
                   "platform-tools","emulator","system-images/android-37.2/default/arm64-v8a"):
        props=(SDK/folder/"source.properties").read_text()
        versions[folder]=re.search(r"(?m)^Pkg.Revision\s*=\s*(\S+)",props)[1]
    for label,tool in [("ndk29",TOOLS/"ndk29"),("ndk30",NDK)]:
        versions[label]=re.search(r"(?m)^Pkg.Revision\s*=\s*(\S+)",(tool/"source.properties").read_text())[1]
    sources={}
    for f in sorted((W/"deps").iterdir()):
        if not f.name.endswith((".zip",".dmg",".tar.xz",".tar.gz",".apk")):continue
        if f.suffix==".apk" and f.name!="official-v0.15.1.apk":continue
        sources[f.name]={"sha256":digest(f),"bytes":f.stat().st_size}
    for tool in ("llvm-as","spirv-val","metal-as"):
        path=Path(run(["which",tool],extra=cargo_env())[1].strip())
        assert path.resolve().is_relative_to(TOOLS)
        sources[tool]={"sha256":digest(path),"bytes":path.stat().st_size}
    save(REPORTS/"tools.json",dict(versions=versions,inputs=sources))
    print(len(versions),"tool versions,",len(sources),"input digests")
if __name__=="__main__":main()
