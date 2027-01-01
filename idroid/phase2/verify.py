#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the public-format records only. No network, ADB, SDK, secrets or private work directory."""
import argparse
import ast
from collections import Counter
import csv
import hashlib
import itertools
import json
from pathlib import Path
import sys
import unittest

from page import render
from driver_profile import evaluate,INFO,VERSION
from frame_check import demo

HERE=Path(__file__).resolve().parent
REPORTS=HERE/"reports"
MANIFEST=HERE/"SHA256SUMS"
NAMES=("base","t15")
SHAS=("666fa2a1caaedbe0404ad2f207abed73b1f880b3","31e3dabffc3c66d01e780ddb2f755d787cf554b0")
APK="70450952af10d33b318b9e22bfb71b3aa67a6378235a6089bab0df44dbc9384d"
EXTRAS={"socktest","keventvnodetest"}

def read(stem):
    return json.loads((REPORTS/(stem+".json")).read_text(encoding="utf-8"))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def files():
    extensions={".py",".java",".cpp",".c",".metal",".md",".html",".patch",".lock",".csv",".json",".png"}
    for item in sorted(HERE.rglob("*")):
        local=item.relative_to(HERE)
        if "__pycache__" in local.parts or any(s.startswith(".") for s in local.parts):continue
        assert not item.is_symlink(),local
        if not item.is_file() or item==MANIFEST:continue
        assert item.suffix in extensions or local.as_posix()=="LICENSE",local
        if len(local.parts)>1:assert local.parts[0] in {"patches","screens","reports","locks","fixtures","vendor"},local
        yield item

def manifest():
    return "".join(sha(p)+"  "+p.relative_to(HERE).as_posix()+"\n" for p in files())

def sources():
    pins=read("snapshots")
    assert tuple(pins["pins"][n]["sha"] for n in NAMES)==SHAS
    assert [pins["pins"][n]["files"] for n in NAMES]==[2810,2875]
    assert len(pins["changes"])==169 and len(read("branch"))==9
    assert read("branch")[-1]["sha"]==SHAS[1]
    deps=read("gpu-sources")
    for k,rev,total,patches in [
        ("metal2vulkan","9d1c797cecca18753654ff53e7e088c65bd083f1",11131,[128,140]),
        ("reims-vgpu","54088c083375e137b27a1cc341d1333e0948c391",2743,[73,78]),
        ("libadrenotools","8fae8ce254dfc1344527e05301e43f37dea2df80",43,[1,1])]:
        src=deps["upstream"][k]
        assert (src["revision"],src["verified"])==(rev,total)
        assert [deps["variants"][n][k]["patches"] for n in NAMES]==patches
    app=read("apk")
    assert app["tag"]=="v0.15.1" and app["sha256"]==APK==read("tools")["inputs"]["official-v0.15.1.apk"]["sha256"]
    assert app["zipalign_16k"] and set(app["schemes"])=={"v2","v3"} and app["size"]==44699164
    libs=app["libraries"]
    assert len(libs)==16 and {"libvulkan_panfrost.so","libvulkan_freedreno.so","libidroid_vulkan.so"}<=set(libs)
    assert all(i["min_alignment"]>=16384 and i["congruent16k"] for i in libs.values())
    for n in NAMES:
        built=read("graphics-build")["builds"][n]
        assert len(built["android"])==6 and all(i["congruent16k"] for i in built["android"].values())
        if n=="base":
            assert {key for key,i in built["android"].items() if i["sha256"]==libs[key]["sha256"]}=={"libgpuhost.so"}
            assert built["mac"]["sha256"]==app["client"]["mac"]["sha256"]
        assert built["mac"]["arch"]==["arm64","arm64e"]
        assert len(built["mac"]["tests"])==6 and all(item["compiled"] and item["exit"]==0 for item in built["mac"]["tests"].values())
        ipad=read("ipad-client")["clients"][n]
        assert ipad["units"]==80 and ipad["wire"]=="wire-version-3" and ipad["arch"]==["arm64e"]
        assert len(ipad["shaders"])==2 and all(i["embedded"] for i in ipad["shaders"].values())
    print("固定源码、补丁计数、签名与构建记录一致")

def drivers():
    counts=Counter()
    rows=[]
    for n in NAMES:
        with (REPORTS/("matrix-"+n+".csv")).open(encoding="utf-8",newline="") as f:
            table=list(csv.DictReader(f))
        assert len(table)==2880==read("matrix")["cases_per_version"]
        assert len({tuple(list(x.values())[:8]) for x in table})==2880
        for row in table:
            order=row["order"].split(">")
            first=order[0]
            if row["preference"]=="AUTO":
                if row["history"] in {"clean","mode","ota","update"}:assert first=="system/full/YES"
                if row["kbase"]=="false":assert "panvk/" not in row["order"]
            assert (row["full_reader_override"]=="true")==(
                n=="t15" and row["guest"]=="MAC" and first=="system/full/YES")
            assert (row["auto_cap60"]=="true")==(row["ram_gib"]=="6" or "/small/" in first or "/adapt/" in first)
        rows.append(table)
    for a,b in zip(*rows):
        counts.update(k for k in a if a[k]!=b[k])
    assert dict(counts)==read("matrix")["differences"]=={"full_reader_override":1008}
    records=read("profile")
    assert len(records["cases"])==11
    sample={"driverID":9,"driverVersion":VERSION,"driverInfo":INFO}
    data=evaluate(sample)
    assert data["status"]=="match"
    assert evaluate(dict(sample,driverVersion=VERSION+1))["status"]=="different"
    assert evaluate(dict(sample,driverInfo=INFO[:12]))["status"]=="unknown"
    for n in NAMES:
        v=records["versions"][n]
        assert v["rows"]==data["matching_o3_rows"][n] and v["regression"]["passed"]==1
    print("逐行核对 5,760 组驱动选择与 O3 版本匹配")

def android():
    for g,backend in itertools.product(("mac","pad"),("host","lavapipe","swiftshader")):
        rec=read("guide-"+g+"-"+backend+"-8192")
        assert rec["apk_sha256"]==APK and not rec["download_clicked"] and rec["device_selected"]
        assert rec["platform"]["driver_id"]==29 and not rec["platform"]["xring_match"]
        if backend=="host":assert rec["platform"]["vulkan"][0]=="Goldfish GFXStream (Apple M6)"
        if backend!="swiftshader":
            assert rec["image_sha256"]==sha(HERE/"screens"/f"{g}-{backend}-8192.png")
        assert rec["version"]=="27.2.1" and rec["guest"]=={"mac":"macOS","pad":"iPadOS"}[g]
        assert (rec["page_download"],rec["page_free_required"])==(
            ("13.7 GB","51.3 GB") if g=="mac" else ("10.5 GB","39.5 GB"))
        assert rec["gpu_ok"]==rec["listening"]==rec["auto"]==(backend!="swiftshader")
        assert rec["driver"]==("system" if rec["gpu_ok"] else None)
    low=read("guide-mac-host-3072")
    assert low["memory_block"] and not any(low[k] for k in ("download_clicked","log_present","gpu_ok"))
    for backend,count in [("host",32),("swiftshader",16)]:
        item=read("policy-android-"+backend)
        assert item["driver_source"]==APK
        checks=[s for n in NAMES for g in ("MAC","PAD") for pair in item["runs"][n][g].values() for s in pair]
        assert len(checks)==count
        for s in checks:
            assert s["modes"]==4 and not s["mali"]
            if backend=="host":
                assert s["driver"]=="system" and s["variant"]=="full" and s["stamp_match"] and s["verdict"]=="YES"
            else:assert s["driver"]=="none" and not s["stamp_match"] and not s["listening"]
    for backend in ("host","lavapipe","swiftshader"):
        for n in NAMES:
            for mode in ("full","small"):
                x=read("readback-"+backend)["runs"][n][mode]
                ok=backend!="swiftshader"
                assert x["ok"]==ok and not x["wrong"] and x["clean"]
                assert (len(x["passed"]),len(x["skipped"]))==((17,6) if ok else (0,0))
    arch=read("export-check")
    assert arch["probes"]==4 and arch["source"]==APK
    for n,key,stamp in itertools.product(NAMES,("MAC","PAD"),("active","updated")):
        report=arch["archives"][n][key+"-"+stamp]
        assert report["device.txt"]==dict(driver="system",mode=None,preference="AUTO",
                state="matches" if stamp=="active" else "stale")
        assert report["gpu-probe.log"]["status"]=="ready"
    diag=read("diagnostics")
    assert len(diag)==18 and set(x["status"] for x in diag.values())=={"floor","ready"}
    assert (HERE/"iDroid-GPU.html").read_text(encoding="utf-8")==render()
    print("7 次官方向导、48 次探测、像素读回、日志存档与离线页面一致")

def failed(rows):
    return {case for group in rows.values() for case in group["failed"]}

def components():
    failures={}
    for n,panels,instrumented,total in [("base",78,25,3768),("t15",81,27,3770)]:
        all_tests=[v for suite in read("panel")[n]["tests"].values() for v in suite.values()]
        assert len(all_tests)==panels and not any(all_tests)
        cases=read("avd-swiftshader")["tests"][n]
        assert len(cases)==instrumented and {k:v for k,v in cases.items() if v}=={"AudioEof":137}
        assert all(read("avd-swiftshader")["audio_eof_flags"][n].values())
        go=read("go")[n]
        assert go["vet"]==0 and len(go["omitted_by_filter"])==33
        assert [len(go[s]["pass"]) for s in ("fwprep","apfs")]==[318 if n=="base" else 320,19]
        assert len(go["fwprep"]["skip"])==2 and not go["fwprep"]["fail"] and not go["apfs"]["fail"]
        timing=read("performance")[n]
        assert timing["passed"]==timing["total"]==(29 if n=="base" else 38)
        assert {k for k,v in read("mac-drivers")["runs"][n]["results"].items() if v["passed"]}=={"kosmic","lvp"}
        bad=[]
        for suffix,expected in [("",38),("-8g",6)]:
            blocks=read("lib-android-host-"+n+suffix)["runs"]
            assert sum(row["count"] for row in blocks.values())==total
            assert sum(row["passed"] for row in blocks.values())==total-expected
            bad.append(failed(blocks))
            assert len(bad[-1])==expected
        assert bad[1]<bad[0]
        failures[n]=bad
        for ix,test in ((0,"host-3072"),(1,"host-8192"),(1,"lavapipe-8192")):
            retry=read("serial-"+test)
            assert sum(x["count"] for x in retry["runs"][n].values())==38
            assert failed(retry["runs"][n])==bad[ix]
    assert failures["base"]==failures["t15"]
    demo=read("performance")["controls"]["timing"]
    assert demo["even"]["fps"]==demo["uneven"]["fps"]==60
    assert demo["even"]["over20"]==0 and demo["uneven"]["over20"]==359
    print("应用、Go、Android ARM64 图形组件和帧间隔对照一致")

def graphics():
    base=read("nextest")
    journey=read("shader-control")
    assert len(journey["runs"])==13
    for k,entry in journey["runs"].items():
        rec=entry["test"]
        assert rec["complete"]
        if int(k)<116:
            assert rec["passed"]==rec["count"] and not rec["tob_mismatches"]
        else:
            assert rec["failed"]==3 and rec["tob_mismatches"]==2
            assert rec["golden_delta"]==2723 and rec["table_version"]==2728
            assert rec["output_version"]==(2729 if int(k)<122 else 2730)
    for n,num in (("base",0),("t15",1)):
        for key,expected in [("core",(2073,2075)),("runtime",((523,524) if num else (509,509))),
                             ("vulkan",(894+num,894+num)),("graphics",(402+num,402+num)),
                             ("translation",(3887+num,3890+num))]:
            item=base[n][key]
            assert item["complete"] and (item["passed"],item["count"])==expected
            assert item["count"]==item["failed"]+item["passed"] and len(item["failed_names"])==item["failed"]
        assert base[n]["translation"]==read("translation")[n]
        assert set(base[n]["translation"]["failed_names"])==set(journey["names"])
        x=read("translation-delta")[n]
        assert (x["tob_mismatches"],x["golden_delta"],x["output_version"],x["table_version"])==(2,2723,2730,2728)
        candidate=read("shader-candidate-"+n)
        assert candidate["patch_sha256"]==sha(HERE/"patches/metal2vulkan-own-pixel.patch")
        assert candidate["control"]["failed"]==3 and candidate["focused"]["passed"]==3
        full=candidate["full"]
        assert full["count"]==3890+num and full["passed"]==3889+num and full["skipped"]==19
        assert full["failed_names"]==journey["names"][-1:] and not full["tob_mismatches"]
        assert full["golden_delta"]==2723
        out=read("shader-outputs-"+n)
        series=read("gpu-sources")["variants"][n]["metal2vulkan"]
        assert (out["variant"],out["revision"])==(n,SHAS[num])
        assert (out["proof"],out["series"])==(series["proof"],series["series"])
        assert out["upstream_reference_unchanged"] and out["patch"]==candidate["patch_sha256"]
        assert out["original"]==out["candidate"] and out["original"]["semantics"]==2730
        assert out["reference"]["semantics"]==2728
        for kind in ("reference","original","candidate"):
            t=out[kind]
            assert (t["rows"],len(t["profiles"]),t["cells"])==(5338,15,80070)
            assert t["profiles"]==out["original"]["profiles"]
        diff=out["reference_to_original"]
        assert diff==out["reference_to_candidate"] and diff["changed_cells"]==2723
        assert diff["changed_per_profile"]=={"moltenvk-m3":1398,"runtime-floor":1325}
        assert diff["counts"]=={"unchanged":77347,"module_to_module":2723}
        direct=out["original_to_candidate"]
        assert direct["changed_cells"]==0 and direct["counts"]=={"unchanged":80070}
        assert direct["left_only_rows"]==direct["right_only_rows"]==0
        headers=read("exports")[n]
        assert headers["before"]["failed"]==2 and headers["after"]["passed"]==3
        assert headers["android_c"] and headers["android_cpp"]
        assert headers["sha256"]==sha(HERE/"patches/reims-linear-layout-header.patch")
    assert read("shader-outputs-base")["reference_to_original"]==read("shader-outputs-t15")["reference_to_original"]
    geo=read("geometry")
    ctrl=read("geometry-controls")["runs"]
    assert ctrl["geometry-eager"]["runtime"]["passed"]==524
    for d in ("kosmic","lvp"):
        assert geo["runs"]["original-"+d]["failed_line"]==394
        assert "no-copy" in geo["runs"]["trace-"+d]["traces"]
        cp=read("geometry-copy")["runs"][d]
        assert cp["passed"] and cp["pairs"]==40 and cp["checked_bounds"]==4
        for group in ("geometry-copy","geometry-eager"):
            pair=ctrl[group][d]
            assert pair["decoder_forced_without_env"]["passed"]==(group=="geometry-eager")
            assert all(pair[test]["passed"] and pair[test]["checked_bounds"]==4 and
                       pair[test]["pairs"]==40 for test in ("aa","ab"))
    assert sha(HERE/"vendor/present.py")==read("performance")["t15"]["parser"]
    for sim,tag in zip(demo().values(),("even","uneven")):
        ref=read("performance")["controls"]["timing"][tag]
        assert (sim["frames"],sim["over20"],sim["fps"])==(ref["frames"],ref["over20"],ref["fps"])
        assert abs(sim["p95_ms"]-ref["p95"])<0.001
    print("图形库原始失败、候选补丁、几何实验与帧间隔算法一致")

def check_guest(result,count,page):
    tests=result["tests"]
    assert len(tests)==count and result["page_kib"]==page
    assert result["passed"]==sum(not code for code in tests.values())
    assert result["cli_usage"] and result["soft_nofile"]==4096 and result["sensor_uptime"]>=36
    return {k for k,code in tests.items() if code}

def system():
    reference=read("reference")
    assert len(reference["vnode"])==10 and all(v==dict(create=2,rename=2,remove=2,extend=6,overwrite=2) for v in reference["vnode"])
    old=[t for rows in reference["route"] for t in rows if t["tag"]==13]
    assert len(old)==15 and all(t["flags"]==35 and t["loopback"] and t["mtu"]==0 for t in old)
    fd=read("fd-limits")["cases"]
    assert len(fd)==24 and all((s["limit"]>2000)==(s["exit"]==0) for s in fd)
    for suffix in ("","-ndk29"):
        group=read("vm-fixed"+suffix)
        assert not group["network"] and group["disks"]==0
        for n,count in (("base",155),("t15",157)):
            rec=group["results"][n]
            assert set(rec["tests"])==set(read("native"+suffix)["builds"][n]["tests"])
            assert check_guest(rec,count,4)==(EXTRAS if n=="t15" else set())
    for label,digest in read("candidate-build")["patches"].items():
        assert sha(HERE/("patches/"+label+".patch"))==digest
    assert not check_guest(read("candidate-vm"),157,4)
    print("Darwin 对照、两版 NDK 内核与原始 ARM64 运行结果一致")


def diagnostics():
    trace=read("welcome-trace")
    assert trace["source_sha256"]==APK and trace["layer"]=="Android iDroid welcome"
    assert trace["system_selections"]==["macOS","iPadOS","macOS"]
    assert trace["windows"]==4 and trace["total_presentations"]>=2
    assert not trace["firmware_download"] and not trace["start_tapped"]
    live=read("vkjson")
    assert set(live)=={"host","lavapipe","swiftshader"}
    for name,d in live.items():
        row=d["vkjson"]
        assert d["native_agrees"] and not row["conflict"] and row["state"]=="different"
        assert row["driver_id"]==29 and row["shader_int64"]==(name!="swiftshader")
        assert row["max_compute_invocations"]==(256 if name=="swiftshader" else 1024)
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(name)
             for name in ("test_diagnose","test_report_zip","test_vk_report"))
    result=unittest.TextTestRunner(verbosity=0).run(suite)
    assert result.testsRun==15 and result.wasSuccessful()
    print("Android Vulkan JSON 与原生枚举一致，日志解析回归通过")

def controls():
    threads=read("thread-stack")
    arena=read("arena")
    assert threads["patch"]==sha(HERE/"patches/threadinfo-page-alignment.patch")
    assert arena["patch"]==sha(HERE/"patches/locktest-page-padding.patch")
    for page in ("4","16"):
        t=threads["results"][page]
        assert t["stack"]==([[4096,8192,0,0]]*2 if page=="4" else
                             [[16384,8192,22,0],[16384,16384,0,0]])
        for n in NAMES:
            for variant in ("old","fixed","negative"):
                label=n+"-"+variant
                fail=int(variant=="negative" or (variant=="old" and page=="16"))
                assert arena["results"][page][label]==dict(exit=fail,refill_failed=fail)
                if variant!="negative":assert t["tests"][label]==[[fail,fail]]*3
            runs=read("fileport-repeat")["results"][page][n]
            assert len(runs)==12 and not any(row["exit"] for row in runs)
    print("4 KiB 与 16 KiB 的线程栈、共享内存对照和独立复跑结果一致")

def gki():
    images=read("gki-inputs")
    assert [images[k]["blob"] for k in ("4","16")]==[
        "1402bdad977d6337e16bcdb2302b16669b82f691","ecdeb89f48f9c6041a260530ffde4b8ed3dc72e8"]
    early={"pathtest","xattrtest","iokittest","inocachetest","fchmodexttest",
           "diskimagetest","dirstatstest","sandboxtest"}
    for stage,scope in [("gki",early),("gki-ext",{"xattrtest","sandboxtest"}),
                         ("gki-ext256",{"sandboxtest"}),("gki-final",set()),("gki-combined",set())]:
        group=read(stage)
        assert group["images"]==images and not group["network"] and group["disks"]==0
        if stage in ("gki-final","gki-combined"):
            assert group["inode_bytes"]==256 and group["data_local_tmp"]==group["filesystem"]=="ext4"
        for page in ("4","16"):
            for n,count in (("base",155),("t15",157)):
                record=group["results"][page][n]
                assert "6.12.90-android16-6-" in record["linux"]
                actual=check_guest(record,count,int(page))
                expected=scope | (EXTRAS if n=="t15" else set())
                if page=="16":expected=expected|{"locktest","threadinfotest"}
                if stage=="gki-combined":expected=set()
                if (stage,page,n) in {("gki","16","t15"),("gki-ext256","4","t15"),
                                      ("gki-combined","4","base")}:
                    expected=expected|{"fileporttest"}
                assert actual==expected,(stage,page,n,actual,expected)
    combined=read("gki-combined")
    repeat=read("gki-repeat")
    base_patches=[read("thread-stack")["patch"],read("arena")["patch"]]
    assert combined["patches"]=={"base":base_patches,
            "t15":base_patches+list(read("candidate-build")["patches"].values())}
    assert repeat["patches"]=={"base":base_patches} and repeat["images"]=={"4":images["4"]}
    for key in ("network","disks","filesystem","data_local_tmp","fixture_mib","inode_bytes","drivers_changed"):
        assert combined[key]==repeat[key]
    assert not combined["drivers_changed"] and set(repeat["results"])=={"4"}
    assert set(repeat["results"]["4"])=={"base"}
    before=combined["results"]["4"]["base"]
    after=repeat["results"]["4"]["base"]
    assert before["tests"]["fileporttest"]==134 and before["linux"]==after["linux"]
    assert before["tests"].keys()==after["tests"].keys() and not check_guest(after,155,4)
    print("两种页大小、四种文件系统设置、候选改动和复测的完整套件结果一致")

def main():
    parser=argparse.ArgumentParser(description="离线核对保存的记录与已知失败，不会重跑编译、模拟器或上游测试。")
    options=parser.add_mutually_exclusive_group()
    options.add_argument("--work",action="store_true",help="开发时只核对数据，不核对清单")
    options.add_argument("--write-manifest",action="store_true",help="全部核对成功后写入新清单")
    args=parser.parse_args()
    if not __debug__:sys.exit("请关闭 Python 的 -O 优化模式，以运行全部断言。")
    for p in files():
        if p.suffix==".py":ast.parse(p.read_text(encoding="utf-8"),filename=str(p.name))
        if p.suffix==".json":json.loads(p.read_bytes())
    if not (args.work or args.write_manifest):
        assert MANIFEST.read_text(encoding="utf-8")==manifest(),"SHA256SUMS 与内容不符"
    for fn in (sources,drivers,android,components,graphics,system,diagnostics,controls,gki):
        fn()
    if args.write_manifest:MANIFEST.write_text(manifest(),encoding="utf-8")
    print("已核对保存的结果，涵盖明确标注的失败与跳过。")
if __name__=="__main__":main()
