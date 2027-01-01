#!/usr/bin/env python3
"""Apply the dependency patches to the 11 touched files before checking PR 5409.

Local text snapshot only. This checks neither a whole build nor hardware behavior.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from heap_inputs import CACHE, REVISIONS
from sources import OUT, PINS, WORK, SRC, blob_id, lock, patch_env, save

CANDIDATES = {
    "metal2vulkan": ("Runtime-give-unfit-Private-heap-textures-separate-ba.patch",
                     "0283e2cd8c3558a981e93a5c7b92ea9e032a9115"),
    "reims-vgpu": ("bundle-cache-heap-texture-size-refusals-and-keep-IPC.patch",
                   "d98d6fc1949788fc3b18157b726193817d9d0fce")
}


def touched(data):
    pairs = re.findall(rb"^diff --git a/(\S+) b/(\S+)$", data, re.M)
    return {key.decode() for pair in pairs for key in pair}


def apply(dest, names, data, check=False):
    args = ["git", "apply", "--whitespace=nowarn"]
    if check:
        args.append("--check")
    args.extend("--include=" + p for p in sorted(names))
    return subprocess.run(args + ["-"], input=data, stderr=subprocess.PIPE, stdout=subprocess.PIPE,
                          cwd=dest, env=patch_env(), timeout=30)


def probe(name, lib, dest, capture=None):
    _, url, rev = lock(name, lib)
    assert url == "https://github.com/steelbrain/" + lib
    assert REVISIONS[rev]["lib"] == lib
    orig = REVISIONS[rev]["files"]
    names = set(orig)
    filename, oid = CANDIDATES[lib]
    payload = (SRC / "ipad/gpu/patches" / lib / filename).read_bytes()
    assert blob_id(payload) == oid and touched(payload) == names
    for path, digest in orig.items():
        assert not Path(path).is_absolute() and ".." not in Path(path).parts
        content = (CACHE / digest).read_bytes()
        assert blob_id(content) == digest, path
        target = dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    root = SRC / name / "gpu/patches" / lib
    series = [s.strip() for s in (root / "series").read_text().splitlines()
              if s.strip() and not s.lstrip().startswith("#")]
    assert len(set(series)) == len(series) and set(series) == {p.name for p in root.glob("*.patch")}
    original = filename in series
    # In the control branch the PR is exactly the last patch. Replay it separately.
    if original:
        assert series[-1] == filename and (root / filename).read_bytes() == payload
        series.pop()
    count = 0
    for item in series:
        patch = (root / item).read_bytes()
        if not names.intersection(touched(patch)):
            continue
        go = apply(dest, names, patch)
        if go.returncode:
            raise ValueError((name, item, go.stderr.decode()[:380]))
        count += 1

    before = {p: blob_id((dest / p).read_bytes()) for p in sorted(names)}
    if capture is not None:
        capture["before"] = {p: (dest / p).read_bytes() for p in sorted(names)}
    current = [x.strip() for p in sorted(names) if p.endswith("cache/mod.rs")
               for x in (dest / p).read_text().splitlines() if "const RUNTIME_VERSION:" in x]
    keys = ["logical_heap_texture_size_and_align", "test_automatic_texture_heap_capacity_and_reclaim"]
    markers = {key: [p for p in sorted(names) if key.encode() in (dest / p).read_bytes()] for key in keys}
    full = apply(dest, names, payload, True)
    tests = {p: apply(dest, [p], payload, True).returncode == 0 for p in sorted(names)}
    ok = full.returncode == 0
    assert all(tests.values()) == ok
    after = {}
    if ok:
        result = apply(dest, names, payload)
        assert result.returncode == 0
        after = {p: blob_id((dest / p).read_bytes()) for p in sorted(names)}
        if capture is not None:
            capture["after"] = {p: (dest / p).read_bytes() for p in sorted(names)}
        assert all(after[p] != before[p] for p in names)
    if original:
        assert ok
    print(name, lib, count, "passed", sum(tests.values()), "/", len(tests), [p for p,v in tests.items() if not v], flush=True)
    return dict(upstream_revision=rev, candidate_file=filename, candidate_blob=oid,
                already_in_series=original, prior_patches_touching_files=count, text_applies_at_end=ok,
                per_file=tests, before=before, after=after, runtime_before=current, markers_before=markers)


def main(names):
    data = {}
    for name in names:
        data[name] = {}
        for lib in CANDIDATES:
            with tempfile.TemporaryDirectory(dir=WORK) as d:
                data[name][lib] = probe(name, lib, Path(d))
    if set(names) == set(PINS):
        save(OUT / "heap.json", data)


if __name__ == "__main__":
    names = sys.argv[1:] or list(PINS)
    assert set(names) <= set(PINS)
    main(names)
