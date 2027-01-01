# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify and inventory the official release without executing it. Guide runs use a fresh AVD."""
from panel_build import *
from graphics_build import elf
import zipfile
import tempfile

TAG="v0.15.1"
EXPECTED="70450952af10d33b318b9e22bfb71b3aa67a6378235a6089bab0df44dbc9384d"
def inventory():
    release=json.loads((W/"deps/tiann-releases.json").read_text())
    fork=json.loads((W/"deps/TeslaZY-releases.json").read_text())
    assert release["tag_name"]==TAG and isinstance(fork,list)
    asset=next(x for x in release["assets"] if x["name"]=="iDroid-"+TAG+".apk")
    path=W/"deps"/("official-"+TAG+".apk")
    assert asset["size"]==path.stat().st_size and asset["digest"]=="sha256:"+digest(path)=="sha256:"+EXPECTED
    bt=SDK/"build-tools/36.0.0"
    _,txt=run(["sh",bt/"apksigner","verify","--verbose",path],extra={"JAVA_HOME":FULL_JDK})
    schemes=re.findall(r"Verified using (v[\d.]+) scheme .*?: true",txt)
    assert set(schemes)>={"v2","v3"}
    rc,_=run([bt/"zipalign","-c","-P","16","4",path])
    _,badging=run([bt/"aapt2","dump","badging",path])
    attrs=dict(re.findall(r"([A-Za-z]+)='([^']*)'",badging.splitlines()[0]))
    assert attrs["name"]=="dev.idroid.panel" and attrs["versionName"]=="0.15.1"
    libs={}; clients={}
    with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory(dir=W/"tmp") as tmp:
        names=z.namelist()
        assert len(names)==len(set(names))
        for name in names:
            if not re.fullmatch(r"lib/arm64-v8a/[A-Za-z0-9._-]+\.so",name):continue
            f=Path(tmp)/Path(name).name
            f.write_bytes(z.read(name))
            libs[f.name]=elf(f)
            libs[f.name]["compressed"]=z.getinfo(name).compress_type!=zipfile.ZIP_STORED
            for n in NAMES:
                built=W/"out"/n/"graphics"/f.name
                if built.is_file():
                    libs[f.name][n+"_identical"]=digest(built)==libs[f.name]["sha256"]
        for guest,name in {"mac":"gpu-mac/reims-graphics.bundle/Contents/MacOS/reims-graphics",
                           "mobile":"gpu/reims-graphics.bundle/reims-graphics"}.items():
            f=Path(tmp)/guest
            f.write_bytes(z.read("assets/"+name))
            arch=run(["lipo","-archs",f])[1].strip().split()
            clients[guest]={"size":f.stat().st_size,"sha256":digest(f),"arch":arch}
    assert {"libgpuhost.so","libidroid_vulkan.so","libvulkan_freedreno.so","libvulkan_panfrost.so"}<=libs.keys()
    out=dict(tag=TAG,url=asset["browser_download_url"],asset_id=asset["id"],size=asset["size"],sha256=EXPECTED,
             zipalign_16k=rc==0,schemes=schemes,app=attrs,libraries=libs,client=clients,teslazy_published_tags=[r["tag_name"] for r in fork])
    print(attrs["versionCode"],schemes,len(libs),[n for n,v in libs.items() if v.get("base_identical")],
          [n for n,v in libs.items() if v["min_alignment"]<16384 or not v["congruent16k"]],clients["mac"]["arch"])
    save(REPORTS/"apk.json",out)
if __name__=="__main__":
    assert __debug__
    inventory()
