"""Fetch only the 11 original paths touched by the PR at each pinned revision."""
import concurrent.futures
import json
import re
import sys
from sources import BASE, SHA, WORK, download, blob_id

REVISIONS = json.loads((BASE / "experiments/heap-inputs.json").read_text())
CACHE = WORK / "heap"


def fetch(job):
    rev, lib, name, oid = job
    assert lib in ("metal2vulkan", "reims-vgpu") and SHA.fullmatch(rev) and SHA.fullmatch(oid)
    assert re.fullmatch(r"[a-zA-Z0-9_./-]+", name) and ".." not in name
    target = CACHE / oid
    download(f"https://api.github.com/repos/steelbrain/{lib}/git/blobs/{oid}", target, raw_blob=True)
    data = target.read_bytes()
    assert blob_id(data) == oid, name
    print(rev[:7], name, len(data), flush=True)
    return len(data)


if __name__ == "__main__":
    if sys.argv[1:] != ["--fetch"]:
        raise SystemExit("Use --fetch for public GitHub source files")
    jobs = {oid: (rev, d["lib"], name, oid) for rev,d in REVISIONS.items() for name,oid in d["files"].items()}
    with concurrent.futures.ThreadPoolExecutor(5) as workers:
        result = list(workers.map(fetch, jobs.values()))
    print("Verified", len(result), "files,", sum(result), "bytes")
