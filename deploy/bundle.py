"""Optional offline cache of one measured pacman transaction. Never installs packages."""

import hashlib
import http.client
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from importlib.resources import files

from .common import Problem, commit_new, file_sha, regular, require

ARCH = json.loads(files("deploy").joinpath("arch.json").read_text(encoding="utf-8"))
METADATA = json.loads(files("deploy").joinpath("lab").joinpath("packages.json").read_text(encoding="utf-8"))
LOCK = json.loads(files("deploy").joinpath("linux.lock.json").read_text(encoding="utf-8"))
MIRRORS = (
    "mirrors.tuna.tsinghua.edu.cn/archlinuxarm",
    "mirrors.ustc.edu.cn/archlinuxarm",
    "arm-mirror.omarchy.org",
    "de3.mirror.archlinuxarm.org",
)
OMARCHY = ("pkgs.omarchy.cn", "pkgs.omarchy.org")


class MirrorRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urllib.parse.urlsplit(newurl)
        require(
            u.scheme == "https"
            and u.username is None
            and u.port in (None, 443)
            and u.hostname in frozenset(x.split("/")[0] for x in (*MIRRORS, *OMARCHY)),
            "镜像跳转不在允许的来源内。",
        )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def inventory(section):
    require(section in ("base", "packages", "all", "metadata"), "未识别的缓存类型。")
    records = {}
    if section in ("all", "base"):
        for name, meta in ARCH.items():
            records[name] = (meta["size"], meta["sha256"], [meta["url"]])
    if section in ("all", "packages"):
        for repo, name, sha, size in LOCK["packages"]:
            require(
                repo in ("core", "extra", "omarchy")
                and re.fullmatch(r"[a-z0-9][a-z0-9+.:_-]*\.pkg\.tar\.(xz|zst)", name)
                and name not in records
                and re.fullmatch("[a-f0-9]{64}", sha)
                and 0 < int(size) < 2**31,
                "内置软件清单有误。",
            )
            if repo == "omarchy":
                urls = [f"https://{site}/stable/aarch64/{name}" for site in OMARCHY]
            else:
                urls = [f"https://{site}/aarch64/{repo}/{name}" for site in MIRRORS]
            records[name] = (int(size), sha, urls)
    if section in ("all", "metadata"):
        for name, meta in METADATA.items():
            if name in records:
                require(records[name][:2] == (meta["size"], meta["sha256"]), "索引记录冲突。")
                continue
            records[name] = (meta["size"], meta["sha256"], [meta["url"]])
    return records


def matches(path, size, sha):
    return regular(path) and path.stat().st_size == size and file_sha(path) == sha


def transfer(stream, destination, size, sha):
    """Bound the stream, verify first, then publish without overwriting earlier data."""
    checksum = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=destination.parent) as temp:
        remaining = size
        while remaining:
            chunk = stream.read(min(remaining, 1024 * 1024))
            if not chunk:
                return False
            temp.write(chunk)
            checksum.update(chunk)
            remaining -= len(chunk)
        if stream.read(1) or checksum.hexdigest() != sha:
            return False
        try:
            commit_new(temp, destination)
        except FileExistsError:
            return matches(destination, size, sha)
    return True


def obtain(dest, size, sha, urls, sources, fetch):
    if os.path.lexists(dest):
        return "verified" if matches(dest, size, sha) else "invalid"
    for root in sources:
        source = root / dest.name
        if regular(source) and source.stat().st_size == size:
            with source.open("rb") as f:
                if transfer(f, dest, size, sha):
                    return "verified"
    if not fetch:
        return "missing"
    opener = urllib.request.build_opener(MirrorRedirect())
    state = "unavailable"
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "yingtian-lab"})
            with opener.open(req, timeout=75) as stream:
                if transfer(stream, dest, size, sha):
                    return "verified"
                state = "changed"
        except (OSError, http.client.HTTPException, Problem):
            continue
    return state


def audit(dest, section="all", fetch=False, sources=(), progress=False):
    records = inventory(section)
    needed = sum(x[0] for x in records.values())
    if fetch or sources:
        dest.mkdir(exist_ok=True, parents=True)
        require(dest.is_dir() and not dest.is_symlink(), "请选择实际缓存目录。")
        missing = sum(r[0] for n, r in records.items() if not os.path.lexists(dest / n))
        require(shutil.disk_usage(dest).free >= missing, "电脑上的可用空间不足。")
    failures = {}
    done = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        tasks = {pool.submit(obtain, dest / n, *row, sources, fetch): n for n, row in records.items()}
        for task in as_completed(tasks):
            name = tasks[task]
            state = task.result()
            done += 1
            if state != "verified":
                failures[name] = state
            if progress and (done % 25 == 0 or done == len(records) or state != "verified"):
                print(f"核对 {done}/{len(records)} · 缺失或异常 {len(failures)}", file=sys.stderr, flush=True)
    return {
        "files": len(records),
        "verified": done - len(failures),
        "bytes": needed,
        "failures": dict(sorted(failures.items())),
        "complete": not failures,
    }


def pinned_versions():
    versions = {}
    for _, filename, _, _ in LOCK["packages"]:
        name, version, release, _ = filename.rsplit("-", 3)
        require(name not in versions, "内置软件清单里存在相同软件的不同版本。")
        versions[name] = version + "-" + release
    return versions


def installed(database=None):
    """Read only ALPM local records. Do not execute a mounted system's binaries."""
    from pathlib import Path

    if database is None:
        require(sys.platform == "linux", "请在 Linux 内运行，或通过 --database 指向离线的 var/lib/pacman。")
        database = Path("/var/lib/pacman")
    local = database / "local"
    require(
        database.is_dir()
        and local.is_dir()
        and not local.is_symlink()
        and not database.is_symlink()
        and regular(local / "ALPM_DB_VERSION"),
        "找不到 pacman 本地数据库。",
    )
    names = {n for group in LOCK["names"].values() for n in group}
    pins = pinned_versions()
    present = set()
    other = set()
    for count, folder in enumerate(local.iterdir(), 1):
        require(count <= 50000, "数据库条目过多。")
        if folder.name in ("ALPM_DB_VERSION", ".DS_Store"):
            continue
        path = folder / "desc"
        require(
            folder.is_dir() and not folder.is_symlink() and regular(path) and path.stat().st_size <= 2**20,
            "软件包数据库不完整，无法判断缺失项。",
        )
        record = path.read_bytes()
        package = re.findall(rb"^%NAME%\n([A-Za-z0-9+_.@-]+)\n", record, re.MULTILINE)
        versions = re.findall(rb"^%VERSION%\n([^\n]+)\n", record, re.MULTILINE)
        require(
            len(package) == 1 and len(versions) == 1,
            "软件包记录格式异常。",
        )
        name = package[0].decode("ascii")
        require(folder.name.startswith(name + "-"), "软件包名称与目录不符。")
        if name in names or name in ("pacman", "filesystem"):
            require(name not in present, "软件包记录重复。")
            present.add(name)
            if name in names and versions[0] != pins[name].encode("ascii"):
                other.add(name)
    require({"pacman", "filesystem"} <= present, "缺少基础包记录，无法判断缺失项。")
    result = {}
    for key, group in LOCK["names"].items():
        result[key] = {
            "requested": len(group),
            "present": len(set(group) & present),
            "missing": sorted(set(group) - present),
            "different_version": sorted(set(group) & other),
        }
    return result
