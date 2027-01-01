"""Rebuild the Reims headers used by the handshake experiment, from two local source archives."""

import hashlib
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from deploy.common import file_sha, read_json, regular, require

HEADERS = read_json(Path(__file__).with_name("headers.json"))
PATCHES = "gpu/patches/reims-vgpu/"


def _read(archive, select):
    pin = HEADERS["archives"][archive.name]
    require(regular(archive) and archive.stat().st_size == pin["size"], "Missing or unexpected " + archive.name)
    # Hash and read the same bytes. Never unpack archive paths or run a build script.
    data = archive.read_bytes()
    require(hashlib.sha256(data).hexdigest() == pin["sha256"], "Archive digest mismatch for " + archive.name)
    prefix = pin["repository"].split("/")[-1] + "-" + pin["commit"] + "/"
    chosen = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as tar:
        for member in tar:
            name = member.name.removeprefix(prefix)
            if member.name.startswith(prefix) and select(name):
                require(member.isfile() and name not in chosen, "Missing or ambiguous source member")
                chosen[name] = tar.extractfile(member).read()
    return chosen


def prepare(sources, dest):
    """Populate a new dest with exactly the 15 pinned, patched headers. Never fetch inputs."""
    require(not os.path.lexists(dest), "Choose a fresh header directory")
    files = HEADERS["files"]
    original = _read(sources / "reims-vgpu.tar.gz", files.__contains__)
    require(original.keys() == files.keys(), "Incomplete Reims header set")
    patches = _read(
        sources / "idroid.tar.gz",
        lambda name: name.startswith(PATCHES) and name.endswith((".patch", "/series")),
    )
    series = patches[PATCHES + "series"].decode().splitlines()
    require(len(series) == HEADERS["series"]["total"], "Unexpected Reims patch count")

    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as scratch:
        root = Path(scratch).resolve()
        work = root / "reims"
        for name, content in original.items():
            out = work / name
            require(out.resolve().is_relative_to(work), "Bad header path")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(content)
        # Stay outside the surrounding checkout even when dest is under .work.
        env = {
            "PATH": os.environ.get("PATH", os.defpath),
            "HOME": str(root),
            "TMPDIR": str(root),
            "GIT_CEILING_DIRECTORIES": str(root),
            "GIT_CONFIG_NOSYSTEM": "1",
            "LC_ALL": "C",
        }
        for position in HEADERS["series"]["apply"]:
            subprocess.run(
                ["git", "apply", "--whitespace=nowarn", *("--include=" + name for name in files), "-"],
                input=patches[PATCHES + series[position - 1]],
                cwd=work,
                env=env,
                check=True,
                timeout=30,
            )
        actual = {f.relative_to(work).as_posix(): file_sha(f) for f in work.rglob("*") if not f.is_dir()}
        require(actual == files, "Patched Reims headers differ from the recorded build")
        shutil.copytree(work, dest, copy_function=shutil.copyfile)
