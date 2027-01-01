#!/usr/bin/env python3
"""Check selected text, host tests and non-Android policy from eight specific upstream PR heads."""
import argparse
import json
import re
import tempfile
from pathlib import Path
from host import checked, compile_classes, java_run
from policy import policy_version
from sources import BASE, OUT, WORK, SRC, MATCH, SHA, blob_id, download, save

PULLS = json.loads((BASE / "experiments/current-prs.json").read_text())
JAVA = {
    6281: ["MacDesktop", "MacDesktopTest"],
    6339: ["MacDesktop", "MacDesktopTest"],
    6341: ["FocusGate", "PadFocusTest", "PadMotion", "PadMotionTest"],
    6342: ["MacDesktop", "MacDesktopTest"],
    6344: ["KeyboardLease", "KeyboardLeaseTest"],
}
EXTRA = {"Gpu.java", "GpuDriverTest.java", "launchd_test.go", "macos.go", "Device.java"}


def inputs(row, fetch):
    n, repo = row["number"], row["head_repo"]
    assert MATCH.fullmatch(repo)
    used = {}
    for path, oid in (row["files"] | row.get("support", {})).items():
        f = Path(path)
        assert not f.is_absolute() and ".." not in f.parts and SHA.fullmatch(oid)
        if f.name not in EXTRA and f.stem not in JAVA.get(n, []) and not path.endswith(".patch"):
            continue
        src = WORK / "prinputs" / oid
        if fetch:
            download(f"https://api.github.com/repos/{repo}/git/blobs/{oid}", src, raw_blob=True)
        content = src.read_bytes()
        assert blob_id(content) == oid, path
        target = SRC / f"pr{n}" / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(content)
        used[f.stem] = target
    return used


def run_pr(row, fetch):
    n = row["number"]
    root = f"pr{n}"
    selected = inputs(row, fetch)
    assert selected
    data = {"head": row["head_sha"], "verified": len(selected)}
    with tempfile.TemporaryDirectory(dir=WORK) as scratch:
        tmp = Path(scratch)
        if n in JAVA:
            files = [selected[c] for c in JAVA[n]]
            checked(compile_classes(tmp, files), root + " compile")
            data["java"] = []
            for cls in JAVA[n]:
                if cls.endswith("Test"):
                    checked(java_run(tmp, "dev.idroid.panel." + cls), root + " " + cls)
                    data["java"].append(cls)
        elif n == 6338:
            policy = policy_version(root, tmp)
            data["policy"] = {k: policy[k] for k in ("upstream_test_methods", "reader_matrix_total_and_matched",
                                                     "has_automatic_reader_rule", "driver_policy_source_blobs")}
        else:
            assert n in (6340, 6343)
            patch = next(v for v in selected.values() if v.suffix == ".patch")
            data["text_only_paths"] = re.findall(r"^diff --git a/(\S+) b/", patch.read_text(), re.M)
    print(n, data["verified"], data.get("java", "policy" if n == 6338 else "text only"), flush=True)
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args()
    save(OUT / "pulls.json", {r["number"]: run_pr(r, args.fetch) for r in PULLS})
