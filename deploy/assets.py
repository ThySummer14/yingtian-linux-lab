"""Pinned public releases only. Never execute, re-sign or unpack an APK."""

import hashlib
import http.client
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from importlib.resources import files
from pathlib import Path, PurePosixPath

from .common import Problem, json_text, new_dir, publish, regular, require

CATALOG = json.loads(files("deploy").joinpath("catalog.json").read_text(encoding="utf-8"))
GROUPS = {"idroid": ("idroid",), "linux": ("linux", "switcher"), "all": tuple(CATALOG)}
DEFAULT_CACHE = Path(".work/deploy/cache")
HOST_SCRIPTS = {"scripts/install.sh", "scripts/build-rootfs.sh", "scripts/update-o3.sh"}


def urls(item):
    repo = item["project"]
    return [
        f"https://github.com/{repo}/releases/download/{item['tag']}/{item['name']}",
        f"https://api.github.com/repos/{repo}/releases/assets/{item['asset']}",
    ]


class ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urllib.parse.urlsplit(newurl)
        require(
            parts.scheme == "https"
            and parts.hostname
            in {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
            and parts.username is None
            and parts.port in (None, 443),
            "下载地址离开了 GitHub 发布页，已中止。",
        )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def checked_data(stream, item):
    buffer = bytearray()
    size = item["size"]
    last = -1
    while len(buffer) <= size:
        chunk = stream.read(min(524288, size + 1 - len(buffer)))
        if not chunk:
            break
        buffer.extend(chunk)
        if getattr(stream, "url", None) and sys.stderr.isatty():
            percent = min(100, len(buffer) * 100 // size)
            if percent != last:
                print(
                    f"\r下载 {item['name']}  {percent}%",
                    file=sys.stderr,
                    end="\n" if percent == 100 else "",
                    flush=True,
                )
                last = percent
    data = bytes(buffer)
    require(
        len(data) == item["size"] and hashlib.sha256(data).hexdigest() == item["sha256"],
        "文件尺寸或 SHA-256 不符，已停止。请换到新目录获取锁定版本。",
    )
    return data


BLOCK = 2 * 1024 * 1024


def piece(item, start, end):
    """Retry a failed range without retaining any expiring release URL or partial file."""
    expected = f"bytes {start}-{end - 1}/{item['size']}"
    for url in urls(item):
        headers = {"Accept": "application/octet-stream", "User-Agent": "yingtian-lab"}
        if end - start < item["size"]:
            headers["Range"] = f"bytes={start}-{end - 1}"
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.build_opener(ReleaseRedirect()).open(req, timeout=90) as stream:
                if stream.status == 200 and start == 0:
                    return checked_data(stream, item)
                if stream.status != 206 or stream.headers.get("Content-Range") != expected:
                    continue
                data = stream.read(end - start + 1)
                if len(data) == end - start:
                    return data
        except (OSError, http.client.HTTPException):
            continue
    raise Problem("下载未完成。请检查网络后重试，或手动放入原始文件 " + item["name"] + "。")


def download(item):
    size = item["size"]
    first = piece(item, 0, min(size, BLOCK))
    if len(first) == size:
        return checked_data(io.BytesIO(first), item)
    result = bytearray(size)
    result[: len(first)] = first
    received = len(first)
    with ThreadPoolExecutor(max_workers=4) as pool:
        tasks = {
            pool.submit(piece, item, start, min(size, start + BLOCK)): start
            for start in range(BLOCK, size, BLOCK)
        }
        try:
            for job in as_completed(tasks):
                offset = tasks[job]
                part = job.result()
                result[offset : offset + len(part)] = part
                received += len(part)
                if sys.stderr.isatty():
                    print(
                        f"\r下载 {item['name']}  {received * 100 // size}%",
                        file=sys.stderr,
                        end="\n" if received == size else "",
                        flush=True,
                    )
        finally:
            for job in tasks:
                job.cancel()
    return checked_data(io.BytesIO(result), item)


def read(cache, key, fetch=False):
    item = CATALOG[key]
    path = cache / item["name"]
    if not os.path.lexists(path) and fetch:
        require(not cache.is_symlink(), "请选择实际缓存目录。")
        data = download(item)
        publish(path, data)
        return data
    require(regular(path), f"缺少 {item['name']} 或路径不安全。请用 prepare --fetch 或手动放入原文件。")
    with path.open("rb") as stream:
        return checked_data(stream, item)


def status(cache):
    result = {}
    for key, item in CATALOG.items():
        if not os.path.lexists(cache / item["name"]):
            result[key] = "missing"
            continue
        try:
            read(cache, key)
            result[key] = "verified"
        except (OSError, Problem):
            result[key] = "invalid"
    return result


def certificate(data, item, apksigner):
    with tempfile.TemporaryDirectory() as tmp:
        apk = Path(tmp) / item["name"]
        apk.write_bytes(data)
        result = subprocess.run(
            [apksigner, "verify", "--print-certs", str(apk)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
            check=False,
        )
    hits = re.findall(
        r"certificate SHA-256 digest:\s*([a-f0-9]{64})\b",
        result.stdout.decode("utf-8", "replace"),
        flags=re.IGNORECASE,
    )
    require(
        result.returncode == 0 and {v.lower() for v in hits} == {item["certificate"]},
        "APK 签名或证书不匹配，请检查签名工具与原始安装包。",
    )
    return item["certificate"]


def release_files(archive):
    """Only checked release members below one known parent. No links or special files."""
    parent = CATALOG["linux"]["name"][:-4] + "/"
    seen = set()
    members = archive.infolist()
    require(len(members) <= 500 and sum(i.file_size for i in members) <= 64 * 1024 * 1024, "压缩包结构异常。")
    for entry in members:
        name = entry.filename
        require(name.startswith(parent) and "\\" not in name, "发布包目录不匹配。")
        stripped = name[len(parent) :].rstrip("/")
        if not stripped and entry.is_dir():
            continue
        path = PurePosixPath(stripped)
        mode = stat.S_IFMT(entry.external_attr >> 16)
        require(
            stripped
            and not path.is_absolute()
            and ".." not in path.parts
            and str(path) == stripped
            and stripped.casefold() not in seen
            and mode in (0, stat.S_IFREG, stat.S_IFDIR),
            "发布包路径、类型或文件名冲突。",
        )
        seen.add(stripped.casefold())
        if not entry.is_dir():
            yield entry, path
    require(
        {"scripts/install.sh", "scripts/build-rootfs.sh", "scripts/o3-native", "scripts/o3-drm-session"}
        <= seen,
        "缺少 Linux 部署文件。",
    )


def prepare(cache, target, fetch=False, apksigner=None):
    result = {}
    for key in GROUPS[target]:
        data = read(cache, key, fetch)
        item = CATALOG[key]
        info = {"name": item["name"], "sha256": item["sha256"], "bytes": len(data)}
        if key == "linux":
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                info["files"] = len(list(release_files(archive)))
                require(archive.testzip() is None, "文件校验失败。")
        elif apksigner:
            info["certificate"] = certificate(data, item, apksigner)
        result[key] = info
    return result


def stage_linux(cache, dest):
    """Produce a local directory with the exact release layout. Never invoke its scripts."""
    data = read(cache, "linux")
    switcher = read(cache, "switcher")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = list(release_files(archive))
        new_dir(dest)
        inventory = {}
        for member, path in members:
            out = dest / path
            out.parent.mkdir(parents=True, exist_ok=True)
            contents = archive.read(member)
            mode = 0o700 if str(path) in HOST_SCRIPTS else 0o600
            with os.fdopen(os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "wb") as f:
                f.write(contents)
            inventory[str(path)] = hashlib.sha256(contents).hexdigest()
        publish(dest / CATALOG["switcher"]["name"], switcher)
        inventory[CATALOG["switcher"]["name"]] = CATALOG["switcher"]["sha256"]
        publish(dest / "yingtian-files.json", json_text(inventory))
    return check_stage(cache, dest)


def check_stage(cache, dest):
    """Compare to the pinned inputs again, independently of the editable inventory."""
    data = read(cache, "linux")
    read(cache, "switcher")
    require(not dest.is_symlink() and dest.is_dir(), "找不到部署目录。")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = {
            str(path): hashlib.sha256(archive.read(member)).hexdigest()
            for member, path in release_files(archive)
        }
    entries[CATALOG["switcher"]["name"]] = CATALOG["switcher"]["sha256"]
    listing = "yingtian-files.json"
    expected = {**entries, listing: hashlib.sha256(json_text(entries).encode()).hexdigest()}
    found = set()
    for path in dest.rglob("*"):
        require(not path.is_symlink(), "部署目录出现链接。")
        if path.is_dir() or (path.name == ".DS_Store" and regular(path)):
            continue
        name = path.relative_to(dest).as_posix()
        require(
            name in expected
            and regular(path)
            and path.stat().st_size <= 64 * 1024 * 1024
            and hashlib.sha256(path.read_bytes()).hexdigest() == expected[name],
            "部署目录内容已改变。",
        )
        if name in HOST_SCRIPTS:
            require(os.access(path, os.X_OK), "入口脚本不可执行，请改用支持执行文件的目录重新准备。")
        found.add(name)
    require(found == set(expected), "部署目录缺少文件。")
    return {
        "files": len(entries),
        "release": CATALOG["linux"]["tag"],
        "state": "staged",
        "rootfs_included": False,
        "scripts_executed": False,
    }
