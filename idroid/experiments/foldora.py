#!/usr/bin/env python3
"""Replay the driver rule for every Foldora release with source available in the snapshot."""
import argparse
import json
import re
import tempfile
from pathlib import Path

from replay import apply_driver_patches
from sources import BASE, OUT, PINS, SHA, SRC, WORK, blob_id, download, save

DIR = "gpu/patches/metal2vulkan"


def snapshot():
    return tuple(json.loads((BASE / "experiments" / f"foldora-{name}.json").read_text())
                 for name in ("tags", "trees", "extra"))


def collect(extra, fetch):
    seen = {}
    for name in PINS:
        for path in (SRC / name / DIR).iterdir():
            if path.is_file():
                seen[blob_id(path.read_bytes())] = path
    for oid, obj in extra.items():
        rev, filename = obj["rev"], obj["name"]
        assert SHA.fullmatch(rev) and SHA.fullmatch(oid) and re.fullmatch(r"[A-Za-z0-9._+-]+", filename)
        path = WORK / "zpatch" / oid
        if fetch:
            download(f"https://raw.githubusercontent.com/zygame/iDroid_o3/{rev}/{DIR}/{filename}", path)
        assert blob_id(path.read_bytes()) == oid
        seen[oid] = path
    return seen


def main(fetch=False):
    tags, trees, extra = snapshot()
    seen = collect(extra, fetch)
    records, verdicts = {}, {}
    assert len(set(r["tag_name"] for r in tags)) == len(tags)
    for tree_id, tree in trees.items():
        rows = [r for r in tags if r["metal_dir"] == tree_id]
        assert [r["tag_name"] for r in rows] == tree["tags"]
        assert {r["series_blob"] for r in rows} == {tree["files"]["series"]}
        assert len({r["metal"] for r in rows}) == 1
        assert tree["dir"] == DIR and tree["repo"] == "zygame/iDroid_o3"
        with tempfile.TemporaryDirectory(dir=WORK) as scratch:
            folder = Path(scratch)
            for filename, oid in tree["files"].items():
                assert filename == "series" or re.fullmatch(r"[A-Za-z0-9._+-]+\.patch", filename)
                (folder / filename).write_bytes(seen[oid].read_bytes())
            data = apply_driver_patches(tree["tags"][0], folder, rows[0]["metal"], fetch)
            records[tree_id] = dict(tags=tree["tags"], replay=data)
            for row in rows:
                assert [c["at"] for c in data["transitions"]] == [
                    i for i in (row["patch_add"], row["patch_drop"]) if i]
                verdicts[row["tag_name"]] = data["rule_after"]
    assert set(verdicts) == {r["tag_name"] for r in tags}
    print("Covered", len(verdicts), "tags in", len(records), "patch trees")
    print("Exact rule retained", [k for k,v in verdicts.items() if v])
    save(OUT / "foldora.json", dict(results=records, rule_after=verdicts))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fetch", action="store_true", help="also fetch missing pinned upstream files")
    main(p.parse_args().fetch)
