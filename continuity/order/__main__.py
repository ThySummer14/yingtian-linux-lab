"""Replay process-private IOSurface copies using in-process, synthetic macOS Metal buffers."""

import argparse
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path

from .sources import ARCHIVES, BUNDLE, HEAD, HERE, PARENT, PATCH, WIRE, fragments, run, stage

TRIALS = 8
COLUMNS = ["callback", "registered", "parked", "seed_advanced", "early", "retry", "cpu", "failed"]
EXPECTED = {
    "stock": [0, 0, 0, 1, 17, 84, 152, 230],
    "simulated": [1, 1, 1, 1, 84, 84, 152, 152],
    "deny_note": [1, 0, 0, 1, 17, 84, 152, 152],
    "deny_read": [1, 1, 0, 1, 17, 84, 152, 152],
    "deny_write": [1, 1, 1, 0, 17, 17, 152, 152],
}


def parse(trace, patched):
    lines = iter(trace.splitlines())
    offer = next(lines, "").split()
    if len(offer) != 2 or offer[0] != "OFFER" or not offer[1].isdecimal():
        raise ValueError("Missing feature word")
    bits = int(offer[1])
    if not bits or bits & (1 << 36):
        raise ValueError("Host capabilities changed")
    records = {}
    for _ in range(TRIALS):
        for name in list(EXPECTED) if patched else ["stock"]:
            row = next(lines, "").split()
            if row[:2] != ["OBS", name] or [int(x) for x in row[2:]] != EXPECTED[name]:
                raise ValueError("Unexpected ordering at " + name)
            records[name] = list(map(int, row[2:]))
    if list(lines) != ["DONE"]:
        raise ValueError("Missing end marker or extra data")
    return {"all_optional_inputs": bits, "records": records, "trials_each": TRIALS}


def experiment(root, patched):
    include = ["-I" + BUNDLE, "-Iguest/kext/src", "-I" + WIRE]
    objc = ["clang++", "-std=c++17", "-fobjc-arc", "-fblocks", *include]
    warnings, tests = {}, {}
    for src in ("RgfxCommandObjects", "RgfxIOSurface", "RgfxMetalDevice"):
        invocation = [
            *objc,
            "-fsyntax-only",
            "-Wno-deprecated-declarations",
            "-Wno-protocol",
            "-include",
            BUNDLE + "RgfxSdkCompat.h",
            BUNDLE + src + ".mm",
        ]
        diag = run(invocation, root).stderr
        warnings[src] = diag.count(b"warning:")
    for suite in ("surface_reads", "surface_locks", "surface_hold"):
        src = "guest/kext/tests/" + suite + "_test.cpp"
        run(["clang++", "-std=c++17", *include, src, "-o", suite], root)
        result = run(["./" + suite], root)
        count = re.search(rb"OK \((\d+) checks\)", result.stdout)
        tests[suite] = {"exit": result.returncode, "reported_checks": int(count[1]) if count else None}
    fragments(root, patched)
    shutil.copyfile(HERE / "replay.mm", root / "replay.mm")
    run(
        [
            *objc,
            "-DPATCHED=" + str(int(patched)),
            "replay.mm",
            "-framework",
            "Foundation",
            "-framework",
            "IOSurface",
            "-framework",
            "Metal",
            "-o",
            "replay",
        ],
        root,
    )
    trial = run(["./replay"], root)
    return {
        **parse(trial.stdout.decode("ascii"), patched),
        "syntax_warning_counts": warnings,
        "original_tests": tests,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("inputs", type=Path, nargs="?")
    p.add_argument("--urls", action="store_true")
    p.add_argument("--scratch", type=Path)
    args = p.parse_args()
    if args.urls:
        for name in ("idroid", "reims-vgpu"):
            repo, rev, _ = ARCHIVES[name]
            print(f"{name}.tar.gz https://codeload.github.com/{repo}/tar.gz/{rev}")
        print(
            f"{PATCH} https://api.github.com/repos/tiann/iDroid/contents/gpu/patches/reims-vgpu/{PATCH}?ref={HEAD}"
        )
        return
    if not args.inputs:
        p.error("Provide offline inputs")
    with tempfile.TemporaryDirectory(dir=args.scratch, prefix="iosurface-order-") as temp:
        base, candidate = stage(args.inputs.resolve(), Path(temp).resolve())
        report = {
            "scope": "native Metal blits and IOSurface, one process, two threads, simulated host callback",
            "revisions": [PARENT, HEAD],
            "fixture_sha256": hashlib.sha256((HERE / "replay.mm").read_bytes()).hexdigest(),
            "columns": COLUMNS,
            "parent": experiment(base, False),
            "pr6343": experiment(candidate, True),
        }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
