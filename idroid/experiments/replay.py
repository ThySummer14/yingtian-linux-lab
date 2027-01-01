#!/usr/bin/env python3
"""Apply only the two Rust driver-rule files, in each port's declared series order."""
import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

from sources import BASE, METAL, OUT, PINS, SRC, WORK, blob_id, download, lock, patch_env, save

TARGET = "v1.r56p0-15bet0.62068c9e2b6dab93feff4ddf773d9a12"
PATHS = (METAL, METAL.replace("/driver_bugs.rs", "/tests/driver_bugs.rs"))
BLOBS = json.loads((BASE / "experiments/metal-blobs.json").read_text())


def has_rule(text, rule="OptimalColorAfbc"):
    blocks = re.findall(r"DriverBug\s*\{([^{}]+)\}", text)
    hits = [b for b in blocks if TARGET in b and "DriverBug::"+rule+"," in b]
    if hits:
        assert len(hits) == 1
        assert all(s in hits[0] for s in ("ARM_PROPRIETARY", rule, "driver_info_exact",
                                          "0x0e00_0000..0x0e00_0001")), hits[0]
    return bool(hits)


def replay(name, fetch):
    lib, repo, revision = lock(name)
    assert repo == "https://github.com/steelbrain/metal2vulkan"
    root = SRC / name / "gpu/patches" / lib
    return apply_driver_patches(name, root, revision, fetch)


def apply_driver_patches(name, root, revision, fetch):
    series = [s.strip() for s in (root / "series").read_text().splitlines()
              if s.strip() and not s.lstrip().startswith("#")]
    assert len(set(series)) == len(series) and set(series) == {p.name for p in root.glob("*.patch")}
    with tempfile.TemporaryDirectory(dir=WORK) as scratch:
        dest = Path(scratch)
        for path, checksum in zip(PATHS, BLOBS[revision]):
            file = WORK / "metal" / (revision + "-" + path.split("/src/")[-1].replace("/", "_"))
            if fetch:
                download(f"https://raw.githubusercontent.com/steelbrain/metal2vulkan/{revision}/{path}", file)
            raw = file.read_bytes()
            assert blob_id(raw) == checksum
            target = dest / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)

        driver, tests = [dest / f for f in PATHS]
        before = state = has_rule(driver.read_text())
        changes, applied = [], []
        for n, filename in enumerate(series, 1):
            data = (root / filename).read_bytes()
            if not any(("diff --git a/" + p + " b/" + p).encode() in data for p in PATHS):
                continue
            cmd = ["git", "apply", "--whitespace=nowarn", *["--include=" + p for p in PATHS], "-"]
            proc = subprocess.run(cmd, cwd=dest, env=patch_env(), input=data, stderr=subprocess.PIPE, timeout=20)
            if proc.returncode:
                raise ValueError((name, n, filename, proc.stderr.decode()[:400]))
            applied.append(n)
            new_state = has_rule(driver.read_text())
            if new_state != state:
                changes.append({"at": n, "file": filename, "enabled": new_state})
                state = new_state
        code = tests.read_text()
        test_names = re.findall(r"fn\s+([A-Za-z0-9_]*r56p0[A-Za-z0-9_]*)\(", code)
        result = dict(locked=revision, series_length=len(series), applied_indices=applied,
                      rule_before=before, transitions=changes, rule_after=state,
                      separate_bgra_load=has_rule(driver.read_text(), "SeparateBgraLoad"),
                      related_rust_tests_present=test_names,
                      final_rule_file_blob=blob_id(driver.read_bytes()), final_test_file_blob=blob_id(tests.read_bytes()))
        print(name, len(applied), [(s["at"], s["enabled"]) for s in changes], state, test_names)
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("names", nargs="*")
    opts = parser.parse_args()
    names = opts.names or list(PINS)
    assert all(k in PINS for k in names)
    results = {k: replay(k, opts.fetch) for k in names}
    if set(names) == set(PINS):
        save(OUT / "afbc.json", {"driver_info": TARGET, "scope": list(PATHS), "results": results})
