#!/usr/bin/env python3
"""Estimate textual conflicts only. Never write back three-way merge output."""
import re
import subprocess
import tempfile
from pathlib import Path
from heap import CANDIDATES, probe
from sources import OUT, PINS, WORK, save


def load_revision(name, lib):
    data = {}
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        info = probe(name, lib, Path(d), data)
    return info, data


def overlap(left, base, right):
    with tempfile.TemporaryDirectory(dir=WORK) as scratch:
        folder = Path(scratch)
        for label, data in [("current",left), ("base",base), ("candidate",right)]:
            (folder / label).write_bytes(data)
        proc = subprocess.run(["git", "merge-file", "-p", "--diff3", "current", "base", "candidate"],
                              cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
        if proc.returncode < 0 or proc.returncode > 127 or proc.stderr:
            raise ValueError(proc.stderr[:220])
        text = proc.stdout.decode()
        conflicts = [m.start() for m in re.finditer("^<<<<<<< current$", text, re.M)]
        assert len(conflicts) == proc.returncode
        return {"conflict_blocks": len(conflicts), "merged_text_differs_from_target": proc.stdout != left}


def main():
    table = {name: {} for name in PINS}
    for lib in CANDIDATES:
        metadata, control = load_revision("ipad",lib)
        for name in PINS:
            info, candidate = (metadata, control) if name == "ipad" else load_revision(name,lib)
            tests = {}
            for path, content in candidate["before"].items():
                test = overlap(content, control["before"][path], control["after"][path])
                if name == "ipad":
                    assert test["conflict_blocks"] == 0 and test["merged_text_differs_from_target"]
                tests[path] = test
            table[name][lib] = tests
    for name, libs in table.items():
        print(name, {p: r["conflict_blocks"] for d in libs.values() for p,r in d.items() if r["conflict_blocks"]})
    save(OUT / "overlap.json", table)


if __name__ == "__main__":
    main()
