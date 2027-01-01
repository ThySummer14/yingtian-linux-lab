# SPDX-License-Identifier: GPL-3.0-or-later
"""Paths and bounded subprocesses for the two source snapshots on the mini."""
from pathlib import Path
import hashlib
import json
import os
import platform
import re
import signal
import subprocess
import sys
import tarfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "experiments"))
from sources import PINS, WORK, archive_for, blob_id, save

NAMES = ("base", "t15")
W = WORK / "phase2"
REPORTS = HERE / "reports"
TOOLS = W / "tools"
JDK = Path(os.environ.get("LAB_JDK", WORK / "tools/java21-mini"))
JAR = Path(os.environ.get("LAB_ANDROID_JAR", WORK / "tools/android-36.jar"))
GO = Path(os.environ.get("LAB_GO", WORK / "tools/go"))
NDK = Path(os.environ.get("ANDROID_NDK", TOOLS / "android-ndk-r30"))
LLVM = NDK / "toolchains/llvm/prebuilt/darwin-x86_64"
RUST = Path(os.environ.get("LAB_RUST", TOOLS / "rust"))
for d in ("tmp", "home", "log", "cache", "out"):
    (W / d).mkdir(parents=True, exist_ok=True)

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def env(**updates):
    path = [TOOLS / "brew/cmake/4.4.3/bin", TOOLS / "brew/ninja/1.13.2/bin", GO / "bin", JDK / "bin",
            RUST / "bin", Path(sys.executable).parent, "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    e = dict(HOME=W / "home", LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8", TMPDIR=W / "tmp",
             PATH=":".join(map(str,path)), ANDROID_NDK=NDK, JAVA_HOME=JDK, PYTHONDONTWRITEBYTECODE="1",
             CMAKE_BUILD_PARALLEL_LEVEL="4", CLANG_MODULE_CACHE_PATH=W / "cache/clang",
             CGO_ENABLED=1, GOMAXPROCS=4, GOCACHE=W / "cache/go-build", GOMODCACHE=W / "cache/go-mod",
             GOPATH=W / "cache/go", GOTOOLCHAIN="local", GOTELEMETRY="off", GOWORK="off",
             GOENV="off", GIT_TERMINAL_PROMPT="0", GIT_CEILING_DIRECTORIES=WORK, CARGO_HOME=W / "cache/cargo", CARGO_BUILD_JOBS=4,
             CARGO_PROFILE_DEV_DEBUG=0, CARGO_PROFILE_TEST_DEBUG=0, CARGO_INCREMENTAL=0)
    e.update(updates)
    return {k:str(v) for k,v in e.items()}

def run(cmd, cwd=W, timeout=120, log=None, must=True, extra=None, payload=None):
    p = subprocess.Popen(list(map(str,cmd)), cwd=cwd, env=env(**(extra or {})),
                         stdin=subprocess.PIPE if payload is not None else subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        output = p.communicate(payload, timeout=timeout)[0]
    except subprocess.TimeoutExpired:
        os.killpg(p.pid,signal.SIGKILL)
        output = p.communicate()[0] + b"\nTIMEOUT"
    text = output.decode(errors="replace")
    if log:
        (W / "log" / (log + ".txt")).write_text(text)
    if p.returncode and must:
        print(text[-1900:], flush=True)
        raise RuntimeError(f"{log or str(cmd[0])} exited {p.returncode}")
    return p.returncode, text

def table(n):
    return json.loads((WORK / "tree/pins.json").read_text())[n]["files"]

def prepare(n):
    hashes, seen = table(n), set()
    target = W / n
    # Treat modes as data. Invoke upstream scripts explicitly with their interpreter.
    with tarfile.open(archive_for(n), "r:gz") as arc:
        for item in arc:
            if item.isdir():
                continue
            prefix, name = item.name.split("/",1)
            assert prefix.endswith("-" + PINS[n]["sha"]) and name in hashes and name not in seen
            path = target / name
            assert path.resolve().is_relative_to(target.resolve()) and not path.is_symlink()
            assert item.size < 20_000_000
            data = item.linkname.encode() if item.issym() else arc.extractfile(item).read()
            if name == "gradlew.bat" and blob_id(data) != hashes[name]:
                data = data.replace(b"\r\n",b"\n")
            assert blob_id(data) == hashes[name], name
            if item.isfile():
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.exists():
                    assert path.read_bytes() == data, f"previous copy differs: {name}"
                else:
                    path.write_bytes(data)
            seen.add(name)
    assert seen == set(hashes)
    return {**PINS[n], "files":len(seen), "archive":digest(archive_for(n))}

if __name__ == "__main__":
    assert __debug__ and platform.machine() == "arm64"
    pins={n:prepare(n) for n in NAMES}
    a,b=map(table,NAMES)
    changes=[dict(path=k,status="add" if k not in a else "remove" if k not in b else "edit",
                  official=a.get(k),tablet=b.get(k)) for k in sorted(a.keys() | b.keys()) if a.get(k)!=b.get(k)]
    print(pins, len(changes), flush=True)
    save(REPORTS / "snapshots.json",dict(pins=pins,changes=changes))
