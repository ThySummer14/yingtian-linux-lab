# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the signed official app's welcome and device-check pages on a fresh AOSP image.
No app permission grants or system settings. There is no action after Start on the welcome page.
"""
from android_vm import *
import xml.etree.ElementTree as ET

PACKAGE="dev.idroid.panel"
APK=W/"deps/official-v0.15.1.apk"
SHA="70450952af10d33b318b9e22bfb71b3aa67a6378235a6089bab0df44dbc9384d"
GUEST={"mac":("macOS","MacBookAir10,1"),"pad":("iPadOS","iPad14,1")}

def dump(call,label):
    path="/data/local/tmp/ylab-ui.xml"
    for _ in range(4):
        rc,txt=call(["shell","uiautomator dump "+path],limit=30,must=False)
        if not rc and "dumped" in txt.lower():
            rc,xml=call(["exec-out","cat",path],must=False)
            if rc==0 and "<hierarchy" in xml:
                root=ET.fromstring(xml)
                nodes=[n.attrib for n in root.iter("node") if n.get("package")==PACKAGE]
                if nodes:
                    lines=[" ".join(n.get("text","").split()) for n in nodes if n.get("text","").strip()]
                    (W/"log"/("ui-"+label+".txt")).write_text("\n".join(lines))
                    return nodes,lines
        time.sleep(1.0)
    raise RuntimeError("expected the lab's iDroid welcome or check page")

def tap_welcome(call,nodes,title):
    texts=[n["text"] for n in nodes]
    assert "Welcome to iDroid" in texts and "Start" in texts
    assert title in ("Start","iPadOS","macOS")
    match,=[n for n in nodes if n["text"]==title or (title!="Start" and n["text"].startswith(title+" "))]
    assert match["enabled"]=="true"
    x,y,a,b=map(int,re.findall(r"\d+",match["bounds"]))
    assert 0<=x<a<=900 and 0<=y<b<=1440
    call(["shell","input","tap",str((x+a)//2),str((y+b)//2)])

def one(guest,render="host",ram=8192):
    assert guest in GUEST
    tag=guest+"-"+render+"-"+str(ram)
    official=json.loads((REPORTS/"apk.json").read_text())
    assert digest(APK)==SHA==official["sha256"] and set(official["schemes"])=={"v2","v3"}
    with session(driver=render,ram_mib=ram) as (call,info):
        check=W/"out/guide-vkinfo"
        run([LLVM/"bin/aarch64-linux-android29-clang","-std=c11","-O2","-Wall","-Wextra","-Werror",
             "-fPIE","-pie",HERE/"vkinfo.c","-ldl","-o",check])
        call(["push",check,"/data/local/tmp/guide-vkinfo"])
        _,device=call(["shell","/data/local/tmp/guide-vkinfo libvulkan.so"])
        vk,=[line.split("\t")[1:] for line in device.splitlines() if line.startswith("LAB_VK\t")]
        props,=[line.split("\t")[1:] for line in device.splitlines() if line.startswith("LAB_DRIVER\t")]
        assert props[-1]=="0" and backend_matches(render,vk[0])
        info.update(vulkan=vk,driver_id=int(props[0]),driver_version=int(props[1]),xring_match=props[-1]=="1")
        assert PACKAGE not in call(["shell","pm list packages "+PACKAGE])[1]
        assert "Success" in call(["install","--no-streaming",APK],limit=115)[1]
        call(["shell","am start -W -n "+PACKAGE+"/.MainActivity"],limit=65)
        time.sleep(2)
        name,identifier=GUEST[guest]
        nodes,lines=dump(call,tag+"-welcome")
        print(name,"welcome",lines[:4],flush=True)
        tap_welcome(call,nodes,name)
        time.sleep(1.5)
        nodes,lines=dump(call,tag+"-selected")
        def read(path):
            assert path in {"device",guest+"/gpu-probe.log",guest+"/gpu-driver"}
            rc,out=call(["shell","run-as "+PACKAGE+" cat files/"+path],must=False)
            return out if not rc else ""
        assert read("device").strip()==identifier
        tap_welcome(call,nodes,"Start")
        time.sleep(2.2)
        for _ in range(10):
            _,lines=dump(call,tag+"-checked")
            if any("Checking the GPU" in l for l in lines):
                time.sleep(1.5)
                continue
            if "Checking this device" in lines or "This device is not supported" in lines:break
            time.sleep(0.8)
        assert "Checking this device" in lines or "This device is not supported" in lines,lines[:3]
        if ram==8192 and render in {"host","lavapipe"}:
            # Only the disposable empty lab image is eligible for capture.
            assert "Checking this device" in lines and "Graphics" in lines
            assert "The GPU can draw for "+name+"." in lines
            snap=HERE/"screens"
            snap.mkdir(exist_ok=True)
            call(["shell","screencap -p /data/local/tmp/ylab-check.png"])
            dst=snap/(tag+".png")
            call(["pull","/data/local/tmp/ylab-check.png",dst])
            assert dst.read_bytes()[:8]==b"\x89PNG\r\n\x1a\n"
        log=read(guest+"/gpu-probe.log")
        cache=read(guest+"/gpu-driver").splitlines()
        # Keep only allowlisted status. No raw stamp or socket identifier is exported.
        record=cache[0] if cache and cache[0] in {"system","panvk","turnip"} else None
        modes=cache[2] if len(cache)>2 and cache[2] in {"small","adapt","small-adapt"} else None
        welcome=(W/"log"/("ui-"+tag+"-selected.txt")).read_text().splitlines()
        row=next(i for i,l in enumerate(welcome) if l.startswith(name+" "))
        download=re.search(r"([\d.]+ GB) to download",welcome[row+1])
        space=re.search(r"([\d.]+ GB) are needed"," ".join(lines))
        state=dict(platform=info,guest=name,version=welcome[row].split()[1],
            page_download=download[1] if download else None,page_free_required=space[1] if space else None,
            check_text=[l for l in lines if l.startswith(("The GPU ","The CPU draws ","Experimental GPU ","Checking the GPU"))],
            last_action="Start on welcome",
            apk_sha256=SHA,device_selected=True,check_page=True,log_present=bool(log),page_title=lines[0],
            listening="gpu-host: listening on " in log,missing_features="it lacks" in log,
            driver=record,cache_has_mode_row=len(cache)>2,mode=modes,
            auto=bool(len(cache)>1 and cache[1].endswith(" AUTO")),
            gpu_ok=any("The GPU can draw for " in l for l in lines),
            memory_block=any("at least 6 GB" in l for l in lines),
            cpu_block=any("Missing:" in l or "Not a 64-bit" in l for l in lines),
            kernel_block=any("required PAC features" in l or "or later is needed" in l for l in lines),
            download_clicked=False)
        if ram==8192 and render in {"host","lavapipe"}:state["image_sha256"]=digest(dst)
        print(name,"result",record,state["listening"],state["gpu_ok"],[l[:120] for l in lines[:13]],flush=True)
        save(REPORTS/("guide-"+tag+".json"),state)
        return state

if __name__=="__main__":
    assert __debug__
    one(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else "host",int(sys.argv[3]) if len(sys.argv)>3 else 8192)
