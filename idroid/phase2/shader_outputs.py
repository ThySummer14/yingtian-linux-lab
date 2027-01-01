#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare complete, observed public-fixture tables, without blessing the upstream baseline."""
from collections import Counter
import tempfile
from shader_candidate import CASES, PATCH, SOURCE, evidence
from gpu_next import *

CRATE = Path("crates/metal2vulkan")
TEST = CRATE / "src/tests/golden_hashes.rs"
REFERENCE = CRATE / "tests/golden_hashes.tsv"
OUTPUT = CRATE / "lab-observed.tsv"
HOOK = "    matches_the_table(&devices, &observed);"


def table(path):
    profiles = {}
    rows = {}
    version = None
    columns = None
    for line in path.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        t = line.split("\t")
        if t[0] == "semantics":
            assert len(t) == 2 and version is None
            version = int(t[1])
        elif t[0] == "profile":
            assert len(t) == 3 and t[1] not in profiles
            profiles[t[1]] = t[2]
        elif t[0] == "fixture":
            assert columns is None and t[1:3] == ["source", "subject"]
            columns = t[3:]
            assert columns == list(profiles)
        else:
            key = (t[0], t[2])
            assert key not in rows and columns and len(t) == len(columns)+3
            rows[key] = (t[1], t[3:])
    assert rows and columns and version
    return dict(semantics=version, profiles=profiles, rows=rows, sha256=digest(path))


def stats(tab):
    return dict(semantics=tab["semantics"], sha256=tab["sha256"], rows=len(tab["rows"]),
                profiles=list(tab["profiles"]), cells=len(tab["rows"])*len(tab["profiles"]))


def compare(a, b):
    assert a["profiles"] == b["profiles"]
    same = a["rows"].keys() & b["rows"].keys()
    counts = Counter()
    by_device = Counter()
    touched = set()
    different = hashlib.sha256()
    for key in sorted(same):
        source, before = a["rows"][key]
        other, after = b["rows"][key]
        assert source == other
        for label, left, right in zip(a["profiles"], before, after, strict=True):
            if left == right:
                counts["unchanged"] += 1
                continue
            is_hash = lambda v: bool(re.fullmatch(r"[0-9a-fA-F]{16}", v))
            category = ("module" if is_hash(left) else "refusal") + "_to_" + (
                        "module" if is_hash(right) else "refusal")
            counts[category] += 1
            touched.add(key)
            by_device[label] += 1
            different.update(json.dumps([*key, label, left, right], separators=(",", ":")).encode()+b"\n")
    cells = len(same)*len(a["profiles"])
    assert cells == sum(counts.values())
    return dict(shared_rows=len(same), left_only_rows=len(a["rows"])-len(same),
                right_only_rows=len(b["rows"])-len(same), compared_cells=cells,
                changed_rows=len(touched), changed_cells=cells-counts["unchanged"],
                counts=dict(counts), changed_per_profile=dict(sorted(by_device.items())),
                differences_sha256=different.hexdigest())


def observe(r, label):
    output = r/OUTPUT
    assert not output.exists()
    rc, text = run(["cargo", "nextest", "run", "--locked", "-p", "metal2vulkan", "--lib",
                    "--status-level", "fail", "-E", "test(="+CASES[-1]+")"], r, extra=cargo_env(),
                   log="public-table-"+label, timeout=2100, must=False)
    result = report(text, rc)
    if not result["complete"]:
        print(text[-1400:], flush=True)
        raise RuntimeError(label)
    # Keep the original failing assertion in place. Never update its reference table.
    assert result["count"] == 1 and result["failed_names"] == [CASES[-1]]
    observed = table(output)
    output.rename(output.with_name(label+".tsv"))
    return observed, evidence(text)["golden_delta"]


def check(n):
    original = W/n/"work/src/metal2vulkan"
    inputs = json.loads((original.parent/"metal2vulkan.lab.json").read_text())
    assert inputs == json.loads((REPORTS/"gpu-sources.json").read_text())["variants"][n]["metal2vulkan"]
    assert digest(W/n/"gpu/patches/metal2vulkan/series") == inputs["series"]
    reference = table(original/REFERENCE)
    receipt = json.loads((REPORTS/f"shader-candidate-{n}.json").read_text())
    assert digest(original/SOURCE) == receipt["control_source"] and digest(PATCH) == receipt["patch_sha256"]
    with tempfile.TemporaryDirectory(dir=W/"tmp") as temp:
        work = Path(temp)/"metal2vulkan"
        shutil.copytree(original, work, ignore=shutil.ignore_patterns("target", ".git"))
        path = work/TEST
        body = path.read_text()
        assert body.count(HOOK) == 1
        dump = '    std::fs::write("lab-observed.tsv", observed.table.render()).unwrap();\n'
        path.write_text(body.replace(HOOK, dump+HOOK))
        before, delta = observe(work, n+"-original")
        run(["git","apply","--check",PATCH],work)
        run(["git","apply",PATCH],work)
        assert digest(work/SOURCE) == receipt["candidate_source"]
        after, new_delta = observe(work, n+"-candidate")
        assert digest(work/REFERENCE) == reference["sha256"] == digest(original/REFERENCE)
        old = compare(reference, before)
        new = compare(reference, after)
        direct = compare(before, after)
        assert (old["changed_cells"], new["changed_cells"]) == (delta, new_delta)
        result = dict(variant=n, revision=PINS[n]["sha"], series=inputs["series"], proof=inputs["proof"],
                      reference=stats(reference), original=stats(before), candidate=stats(after),
                      reference_to_original=old, reference_to_candidate=new, original_to_candidate=direct,
                      patch=receipt["patch_sha256"], source=digest(original/TEST), instrumented=digest(path),
                      upstream_reference_unchanged=True)
        print(n, old["counts"], new["counts"], direct["counts"], flush=True)
        save(REPORTS/f"shader-outputs-{n}.json", result)


if __name__ == "__main__":
    assert __debug__
    for n in NAMES:
        check(n)
