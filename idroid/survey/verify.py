#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline checks. Optional --observed - accepts inspect_public_logs.py JSON."""
import argparse
import csv
import hashlib
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"


def read(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def table(name):
    path = BASE.parent / "evidence/matrix.csv" if name == "host-matrix.csv" else DATA / name
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def require(ok, label):
    if not ok:
        raise ValueError("未通过 " + label)


def evidence(observed=None):
    log = read("ipad-evidence.json")
    source = log["archives"]
    require(len(source) == 4 and len({i["sha256"] for i in source.values()}) == 3, "附件去重")
    require(source["5637-a"]["sha256"] == source["5637-b"]["sha256"], "#5637 哈希")
    require(log["full_starts_with_baseline"] and log["full_starts_with_early"], "#5241 前缀")
    require({"M367FC", "yingtian", "24B156", "iPad14,1"} <= set(source["5241"]["markers"]["device.txt"]), "主客体标识")
    require(source["5241"]["icon_errors"] == {"ikernel.log": 0, "ikernel-icon-fault-session.log": 224}, "图标计数")
    records = {"5241_full": [], "5637": []}
    for row in table("ipad-handoff.csv"):
        block = records[row["session"]]
        require(int(row["interval"]) == len(block) + 1, "区间顺序")
        numbers = [(float if col == "duration_seconds" else int)(row[col]) for col in log["columns"]]
        require(numbers[1] > 0 and min(numbers) >= 0, "区间范围")
        require(round(numbers[0] / numbers[1], 4) == float(row["app_frames_per_second"]), "交帧速率")
        block.append(numbers)
    require(list(map(len, records.values())) == [2440, 120], "非重复区间")
    records["5241_initial"] = records["5241_full"][:623]
    for k, rows in records.items():
        summary = log[k]
        require(len(rows) == summary["parsed"] == summary["summary_lines"], k + " 解析覆盖")
        rates = [r[0] / r[1] for r in rows if .95 <= r[1] <= 1.05]
        checked = {
            "max_rate_all": round(max(r[0] / r[1] for r in rows), 3),
            "near_one_second": len(rates),
            "near_one_second_at_least_60": sum(f >= 60 for f in rates),
            "near_one_second_at_least_90": sum(f >= 90 for f in rates),
            "near_one_second_median": round(statistics.median(rates), 3),
            "near_one_second_max": round(max(rates), 3),
        }
        require(all(summary[c] == a for c, a in checked.items()), k + " 区间统计")
    if observed is not None:
        for k, rows in records.items():
            require(rows == observed[k].pop("app_handoff_samples"), k + " 附件逐条复查")
        require(observed == log, "公开 ZIP 的哈希、标识和计数与快照一致")


def review_sources(prs):
    tags = table("foldora-releases.csv")
    require([r["tag_name"] for r in tags] == ["o3-" + str(i) for i in range(1507, 1537)], "发布标签序列")
    require(len({r["metal_dir"] for r in tags}) == 9 and
            [r["tag_name"] for r in tags if r["exact_afbc_rule"] == "True"] == ["o3-1513"], "驱动补丁目录和结果")
    versions = table("host-matrix.csv")
    by_key = {r["key"]: r for r in versions}
    require(len(versions) == len(by_key) == 8 and all(r["android_auto"] == "2560x1706" for r in versions),
            "主机模拟自动分辨率")
    for row in versions:
        require(row["source"] == f"https://github.com/{row['repo']}/tree/{row['revision']}", "版本链接")
        expect = row["key"] in ("t15", "tesla", "v13")
        require((row["auto_reader"] == "True") == expect and
                row["native_geometry"] == ("3408x2272" if expect else "") and
                row["native_2x"] == ("1704x1136" if expect else ""), "显示和逻辑桌面条件")
    declared = [r for r in tags if r["apk_hash_declared"]]
    require([r["tag_name"] for r in declared] == ["o3-1511", "o3-1536"], "两版文件摘要")
    require(len({r["apk_hash_declared"] for r in declared}) == 2 and
            len({r["certificate_hash_declared"] for r in declared}) == 1, "声明摘要比较")
    for r in declared:
        require(all(re.fullmatch("[0-9a-f]{64}", r[k]) for k in ("apk_hash_declared", "certificate_hash_declared")),
                "声明格式")
        require(r["manifest_id"] == "dev.idroid.o3" and r["apk_verified"] == "False" and
                r["sha"] == by_key["fold" + r["tag_name"][3:]]["revision"], "源码提交与发布标签对应")
    proposals = table("display-prs.csv")
    ids = {p["number"] for p in proposals}
    require(len(proposals) == 8 and sum(int(p["verified_files"]) for p in proposals) == 23
            and ids == {"6281", *map(str, range(6338, 6345))}, "显示和外设提案")
    require(ids.intersection(r["number"] for r in prs) == {"6338"} and
            next(r["pr_head"] for r in prs if r["number"] == "6338") ==
            next(p["commit"] for p in proposals if p["number"] == "6338"), "PR 跨表去重")
    require(all(p["status"] == "open" and p["device_tested_here"] == "False" for p in proposals), "提案边界")
    return versions, proposals


def match_file(path, records):
    """Read a local file in chunks. No extraction, network, signature check or execution."""
    if not path.is_file():
        raise ValueError("需要提供本地普通文件。")
    checksum = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            checksum.update(chunk)
    digest = checksum.hexdigest()
    return digest, [r["tag_name"] for r in records if digest == r["apk_hash_declared"]]


def check():
    repos = read("repositories.json")
    rows = table("repositories.csv")
    require(len(repos) == len(rows) == len(set(i["repo"].lower() for i in repos)) == 100, "仓库去重")
    for item, csvrow in zip(repos, rows):
        require({k: str(v) for k, v in item.items()} == csvrow, "仓库 CSV")
        require(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", item["sha"]), "版本号")
        require(item["source"] == f"https://github.com/{item['repo']}/tree/{item['sha']}", "仓库来源")
    scope = read("scope.json")
    families = scope["fork_roots"].values()
    require(len(families) == 12 and sum(f["graphql_observed"] for f in families) == scope["forks_observed"] == 4132, "派生数量")
    require(sum(f["branches"] for f in families) == scope["branches_observed"] == 31323, "分支数量")
    require(len(table("queries.csv")) == 119 and len(table("supplemental-searches.csv")) == 24, "检索计数")
    devs = table("unixnu-devices.csv")
    require(len(devs) == len(set(d["repo"] for d in devs)) == 555, "设备登记")
    require({d["repo"] for d in devs if d["soc"] == "XRING O1"} == set(scope["unixnu"]["xring_o1"]), "O1 登记")
    require(not any(re.search(r"yingtian|m367fc|q81a|xring.?o3|pad.?9.?pro.?max", str(d), re.I) for d in devs), "目录内无本机登记")
    papers = table("xring-notes.csv")
    require(len(papers) == len(set(d["blob_sha"] for d in papers)) == 58, "技术记录去重")
    prs = table("device-prs.csv")
    require(len(set(r["number"] for r in prs)) == len(prs) == 21, "本机 PR 数量")
    require(Counter(x["status"] for x in prs) == {"已进 v0.15.1 历史": 14, "仍开放": 6, "关闭未合并": 1}, "PR 状态")
    require(all((r["in_v0151_history"] == "True") == bool(r["merged_sha"] and r["comparison"]) for r in prs), "合并记录")
    locks = table("gpu-locks.csv")
    locked = {(r["repo"], r["branch"], r["package"]): r["locked_commit"] for r in locks}
    packages = {p for repo, branch, p in locked}
    require(len(locked) == len(locks) == 25 and len(packages) == 5, "版本锁")
    for version in ("v0.14.0", "v0.15.1"):
        require(all(locked["tiann/iDroid", "v0.15.1", p] ==
                    locked["TeslaZY/iDroid", "xring-o3-mi-pad-" + version, p] for p in packages),
                "上游与 O3 的底库版本 " + version)
    diffs = table("gpu-patches.csv")
    require(len(diffs) == 345 and all(r["upstream_blob"] != r["fork_blob"] for r in diffs), "文件差异")
    metal = [d for d in diffs if d["repo"] == "TeslaZY/iDroid" and d["package"] == "metal2vulkan" and d["branch"].endswith("v0.14.0")]
    require(Counter(x["change"] for x in metal) == {"upstream_only": 12, "fork_only": 12}, "Mali 图形差异")
    extra = [d for d in diffs if d["branch"] == "xring-o3-mi-pad-v0.15.1"]
    require(Counter(d["package"] for d in extra) == {"metal2vulkan": 12, "reims-vgpu": 5}
            and all(d["change"] == "fork_only" for d in extra), "新版 O3 图形差异")
    versions, proposals = review_sources(prs)
    fps = table("macos-display.csv")
    require(len(fps) == 15, "macOS 样本")
    require(len({r["number"] for r in prs + proposals}) == 28, "跨表唯一 PR")
    for s in fps:
        if s["frames"]:
            mean = int(s["frames"]) / float(s["duration_seconds"])
            require(abs(mean - float(s["mean_fps"])) <= .0051, "实显帧数复算")
    html = (BASE / "index.html").read_text(encoding="utf-8")
    data = json.loads(re.search(r'id="dataset">(.*?)</script>', html, re.S)[1])
    for label, actual in [("repos", repos), ("devices", devs), ("mac", fps), ("patches", prs),
                          ("display", proposals), ("versions", versions)]:
        require(len(actual) == len(data[label]), label + " 网页计数")
        for raw, rendered in zip(actual, data[label]):
            for field, value in rendered.items():
                require(str(raw[field]) == str(value), label + " 网页字段 " + field)
    for dest in re.findall(r"""['"](data/[^'"]+?\.csv)['"]""", html):
        require((BASE / dest).is_file(), "下载链接 " + dest)
    for page in ("README.md", "index.html"):
        s = (BASE / page).read_text(encoding="utf-8")
        for dest in re.findall(r'\]\(([^)]+)\)' if page.endswith(".md") else r'href="([^"]+)"', s):
            if dest.startswith(("#", "https://")):
                continue
            require((BASE / dest.split("#")[0]).is_file(), "本地引用 " + dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--observed", choices=["-"], help="compare with the inspector's JSON on stdin")
    parser.add_argument("--apk", type=Path, help="optionally compare a local file with two published SHA-256 values")
    args = parser.parse_args()
    check()
    evidence(json.load(sys.stdin) if args.observed else None)
    print("通过 · 仓库、版本、设备、PR、图形差异、性能统计、网页数据和本地链接。")
    if args.observed:
        print("通过 · 4 个附件的摘要及逐段数字与快照相同。")
    if args.apk is not None:
        try:
            digest, matches = match_file(args.apk, table("foldora-releases.csv"))
        except (ValueError, OSError):
            parser.error("无法读取指定文件，请检查路径。")
        print("本地文件 SHA-256", digest)
        if not matches:
            print("与作者为 1511 和 1536 公布的两个文件摘要均不一致。版本和来源待确认。")
            sys.exit(1)
        print("文件摘要与作者声明一致 ·", ", ".join(matches))
        print("未安装、执行或上传文件。未验证签名、源码对应关系或设备兼容性。")
