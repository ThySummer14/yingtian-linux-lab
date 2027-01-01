#!/usr/bin/env python3
"""Check saved counts, cross-check outcomes and print a portable comparison table."""
import ast
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KEYS = ["base", "t15", "tesla", "v13", "fold1511", "fold1536", "ipad", "pad"]
NAMES = ["iDroid v0.15.1", "TeslaZY O3 v0.15.1", "TeslaZY O3 v0.14.0", "TeslaZY O3 v0.13.0",
         "iDroid O3 1511", "Foldora O3 1536", "PR #5409", "PadDesk 38"]


def read(stem, folder="evidence"):
    return json.loads((ROOT / folder / (stem + ".json")).read_text())


def conflicts(k, patches, overlaps):
    a = [p for group in patches[k].values() for p,ok in group["per_file"].items() if not ok]
    b = [p for group in overlaps[k].values() for p,t in group.items() if t["conflict_blocks"]]
    assert len({p for group in patches[k].values() for p in group["per_file"]}) == 11
    return len(a), len(b)


def compare():
    for path in (ROOT / "experiments").glob("*.py"):
        ast.parse(path.read_text(), filename=str(path))
    src = read("sources")
    pins = read("versions", "experiments")
    host, driver = read("host")["results"], read("policy")
    desk, modes = read("desktop")["results"], read("scales")["results"]
    afbc = read("afbc")["results"]
    heap, overlap = read("heap"), read("overlap")
    assert all(set(data) == set(KEYS) for data in (src, pins, host, driver, afbc, heap, overlap))
    assert sum(r["files_verified"] for r in src.values()) == 18626
    assert sum(len(r["java"]) for r in host.values()) == 91
    assert sum(len(r["upstream"]) for r in host.values()) == 92
    assert sum(len(v["upstream_test_methods"]) for v in driver.values()) == 19
    assert read("scales")["official_test_with_tablet_functions"] and not read("scales")["hardware_test"]
    assert read("overlay")["labels"] == ["Begin 120 | Glass 60 fps", "Deliv 120 fps | Mode 120 Hz | GPU/system"]
    assert not read("overlay")["device_measurement"]
    table = []
    for k,title in zip(KEYS,NAMES):
        assert all(src[k][i] == value for i,value in pins[k].items())
        assert re.fullmatch("[a-f0-9]{40}", src[k]["sha"])
        assert host[k]["synthetic"] == [[1,121,120.0],[2,61,60.0],[4,31,30.0]]
        assert host[k]["rejected"] == ["disjoint","changed_period"]
        assert desk[k]["auto"] == [2560,1706,320] and desk[k]["width1920"] == [1920,1280,160]
        native = k in {"t15","tesla","v13"}
        assert desk[k]["native"] == ([3408,2272,320] if native else None)
        assert driver[k]["has_automatic_reader_rule"] == native
        assert driver[k]["reader_matrix_total_and_matched"] == ([1512,3] if native else None)
        assert afbc[k]["rule_after"] == (k in {"t15","tesla","v13","base","ipad"})
        assert modes[k]["has_linear_pref_function"] == (k not in {"fold1511","pad"})
        if k != "pad":
            assert modes[k]["upstream_test_passed"]
            case = modes[k]["simulation"][0]
            assert case["closest"] == ([[1704,1136,3408,2272]] if native else [[1680,1120,1680,1120]])
        a,b = conflicts(k,heap,overlap)
        if k in ("base","fold1511","fold1536","ipad","t15"):
            assert (a,b) == {"base":(2,1),"fold1511":(4,3),"fold1536":(5,3),"ipad":(0,0),"t15":(4,3)}[k]
        if k.startswith("fold"):
            assert driver[k]["manifest_package"] == "dev.idroid.o3"
        table.append(dict(name=title,key=k,revision=src[k]["sha"],repo=src[k]["repo"],
                          mac=driver[k]["guests"]["MAC"][1],ipad=driver[k]["guests"]["PAD"][1],
                          android_auto="2560x1706",native_geometry="3408x2272" if native else "",
                          native_2x="1704x1136" if native else "",
                          exact_afbc_rule=afbc[k]["rule_after"],auto_reader=driver[k]["has_automatic_reader_rule"],
                          linear_preference=modes[k]["has_linear_pref_function"],direct_conflicts=a,
                          three_way_conflicts=b,java_classes=len(host[k]["java"]),python_tests=len(host[k]["upstream"]),
                          source="https://github.com/" + src[k]["repo"] + "/tree/" + src[k]["sha"]))
    tags, fold = read("foldora-tags","experiments"), read("foldora")
    assert len(tags) == len(fold["rule_after"]) == 30 and len(fold["results"]) == 9
    for r in tags:
        t = r["tag_name"]
        replay = fold["results"][r["metal_dir"]]
        assert t in replay["tags"] and fold["rule_after"][t] == replay["replay"]["rule_after"] == (t=="o3-1513")
        assert "PAD, MAC" in r["device_list"] and r["metal"] == replay["replay"]["locked"]
    assert [m["at"] for m in afbc["fold1536"]["transitions"]] == [83,100]
    prs = read("pulls")
    assert len(prs)==8 and sum(len(i.get("java",[])) for i in prs.values())==6
    assert sum(i["verified"] for i in prs.values())==23
    assert all(prs[str(i["number"])]["head"] == i["head_sha"] for i in read("current-prs","experiments"))
    sources = prs["6338"]["policy"]
    assert sources["reader_matrix_total_and_matched"]==[1512,3]
    assert driver["t15"]["driver_policy_source_blobs"]["preferReader"] == sources["driver_policy_source_blobs"]["preferReader"]
    for k in ("pr6281","pr6342"):
        assert desk[k]["native"] == [3408,2272,320]
        assert modes[k]["simulation"][0]["closest"] == [[1704,1136,3408,2272]]
    for k in ("t15","pr6339"):
        assert desk[k]["refresh_votes"] == [120,60,120,30,120,60,120]
    return table


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with normal Python, without -O")
    current = compare()
    path = ROOT / "evidence/matrix.csv"
    if path.exists():
        with path.open(encoding="utf-8-sig",newline="") as f:
            assert list(csv.DictReader(f)) == [{k:str(v) for k,v in x.items()} for x in current]
    print("通过 · 8 个完整源码快照，30 个发行标签，8 个 PR，91 组 Java 和 92 个 Python 测试记录。")
