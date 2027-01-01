#!/usr/bin/env python3
"""Prepare a working copy of selected text files. No builds or device access."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import tarfile
from pathlib import Path, PurePosixPath

BASE = Path(__file__).resolve().parents[1]
WORK = BASE / ".work"
SRC = WORK / "src"
OUT = BASE / "evidence"
PINS = json.loads((BASE / "experiments/versions.json").read_text())
METAL = "crates/metal2vulkan-runtime/src/driver_bugs.rs"
MATCH = re.compile(r"^[\w.-]+/[\w.-]+$")
SHA = re.compile(r"^[0-9a-f]{40}$")


def save(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def blob_id(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\x00" + data).hexdigest()


def patch_env():
    # In a Git checkout, --include sees the parent repository prefix, which
    # silently skips matching files in temporary, unpacked upstream sources.
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
    return dict(env, GIT_CEILING_DIRECTORIES=str(WORK))


def download(url, path, raw_blob=False, *, max_bytes=50_000_000):
    if path.is_file():
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    staging = path.with_suffix(path.suffix + ".part")
    subprocess.run(["curl", "--disable", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                    "--compressed", "--retry", "2", "--connect-timeout", "20",
                    "--max-time", "5400" if max_bytes > 50_000_000 else "1300", "--max-filesize", str(max_bytes),
                    *(["-H", "Accept: application/vnd.github.raw+json"] if raw_blob else []),
                    "-o", str(staging), url], check=True)
    staging.replace(path)


def pull(names):
    path = WORK / "tree/pins.json"
    trees = json.loads(path.read_text()) if path.is_file() else {}
    for name in names:
        repo, rev = PINS[name]["repo"], PINS[name]["sha"]
        assert MATCH.fullmatch(repo) and SHA.fullmatch(rev)
        if name not in trees:
            meta = WORK / "tree" / (name + ".json")
            download(f"https://api.github.com/repos/{repo}/git/trees/{rev}?recursive=1", meta)
            data = json.loads(meta.read_text())
            assert not data["truncated"]
            trees[name] = {"name": repo, "sha": rev, "truncated": False, "files": {
                i["path"]: i["sha"] for i in data["tree"] if i["type"] == "blob"}}
            save(path, trees)
        download(f"https://codeload.github.com/{repo}/tar.gz/{rev}", archive_for(name))


def archive_for(name):
    return WORK / "downloads" / (name + (".tar.gz" if name.startswith("fold") else ".full.tgz"))


def selected(path):
    if path in {"README.md", "AGENTS.md", "gpu/sources.lock", "app/AndroidManifest.xml",
                ".github/workflows/test.yml", "scripts/gpu-sources.sh", "scripts/build-apk.sh"}:
        return True
    if path.startswith(("gpu/patches/metal2vulkan/", "gpu/patches/reims-vgpu/")):
        return path.endswith(("/series", ".patch"))
    return path.startswith(("app/", "gpu/", "tests/", "tools/fwprep/", "docs/gpu/")) and path.endswith(
        (".java", ".aidl", ".py", ".cpp", ".c", ".h", ".hpp", ".xml", ".md", ".go", "/go.mod", "/go.sum"))


def unpack(name, tree):
    pin = PINS[name]
    assert tree["name"] == pin["repo"] and tree["sha"] == pin["sha"] and not tree["truncated"]
    hashes = tree["files"]
    archive = archive_for(name)
    dest = SRC / name
    seen, kept, normalized = set(), set(), []
    with tarfile.open(archive, "r:gz") as tar:
        for item in tar:
            if item.isdir():
                continue
            prefix, path = item.name.split("/", 1)
            assert prefix.endswith("-" + pin["sha"]) and path in hashes and path not in seen
            assert not PurePosixPath(path).is_absolute() and ".." not in PurePosixPath(path).parts
            assert item.size <= 20_000_000
            if item.issym():
                data = item.linkname.encode()
            elif item.isfile():
                data = tar.extractfile(item).read()
            else:
                raise ValueError("unexpected archive type " + path)
            if path == "gradlew.bat" and blob_id(data) != hashes[path]:
                # The repository requests CRLF for *.bat in .gitattributes.
                data = data.replace(b"\r\n", b"\n")
                normalized.append(path)
            assert blob_id(data) == hashes[path], (name, path)
            seen.add(path)
            if not item.isfile() or not selected(path):
                continue
            target = dest / path
            assert not target.is_symlink() and target.resolve().is_relative_to(WORK.resolve())
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(data)
            kept.add(path)
    assert seen == set(hashes), (name, sorted(set(hashes) - seen)[:4])
    print(name, "verified", len(seen), "extracted", len(kept), flush=True)
    return dict(**pin, files_verified=len(seen), text_files_retained=len(kept), crlf_to_lf=normalized)


def lock(name, library="metal2vulkan"):
    for line in (SRC / name / "gpu/sources.lock").read_text().splitlines():
        if line.startswith(library + " "):
            lib, url, rev = line.split()
            assert SHA.fullmatch(rev)
            return lib, url.removesuffix(".git"), rev
    raise ValueError(library)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fetch", action="store_true", help="fetch missing GitHub snapshots")
    p.add_argument("names", nargs="*", help="names in experiments/versions.json, defaults to all")
    args = p.parse_args()
    names = args.names or list(PINS)
    assert all(i in PINS for i in names)
    if args.fetch:
        pull(names)
    trees = json.loads((WORK / "tree/pins.json").read_text())
    result = {name: unpack(name, trees[name]) for name in names}
    if set(names) == set(PINS):
        save(OUT / "sources.json", result)
    for name in names:
        print(name, lock(name)[-1])
