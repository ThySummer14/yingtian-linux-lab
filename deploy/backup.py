"""Portable checksummed copies of a single explicitly exported, non-private folder."""

import os
import re
import secrets
import shlex
import shutil
import stat
import subprocess
import unicodedata
from pathlib import Path, PurePosixPath

from .common import (
    file_sha,
    json_text,
    new_dir,
    publish,
    read_json,
    regular,
    require,
)
from .device import free_space
from .install import authorize

MAX_ENTRIES = 10000
MAX_INDEX = 16 * 1024 * 1024
PUBLIC = "/storage/emulated/0/"
ROOTS = ("Documents", "Download", "Pictures")
IGNORED = {".DS_Store", ".nomedia"}


def relative(name):
    require(isinstance(name, str) and 0 < len(name) <= 1024, "备份路径格式错误。")
    clean = unicodedata.normalize("NFC", name)
    p = PurePosixPath(clean)
    require(
        str(p) == clean
        and p.parts
        and not p.is_absolute()
        and ".." not in p.parts
        and "\\" not in clean
        and not any(unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in clean),
        "不安全的路径或文件名。",
    )
    for part in p.parts:
        lower = part.casefold()
        require(
            not part.startswith(".")
            and not lower.endswith((".key", ".pem", ".pfx", ".p12", ".keystore", ".jks"))
            and lower
            not in ("id_rsa", "id_ed25519", "credentials", "credentials.json", "token.json", "adbkey"),
            "目录含隐藏文件或疑似凭证，请只选导出的作品和项目。",
        )
    return clean


def register(index, raw, kind, source):
    name = relative(raw)
    require(len(index) < MAX_ENTRIES and name not in index, "条目过多或文件名重复。")
    require(kind in ("dir", "file"), "备份只接受文件和目录。")
    index[name] = (kind, source)


def validate_tree(index):
    seen = set()
    for name in index:
        key = unicodedata.normalize("NFC", name.casefold())
        require(key not in seen, "文件名大小写或 Unicode 形式冲突。")
        seen.add(key)
        parent = str(PurePosixPath(name).parent)
        require(parent == "." or index.get(parent, (None,))[0] == "dir", "目录层级缺失。")
    require(any(k == "file" for k, _ in index.values()), "没有找到可备份的文件。")
    return index


def local_index(folder, ignore_metadata=True):
    require(folder.is_dir() and not folder.is_symlink(), "来源必须是普通文件夹。")
    index = {}
    pending = [folder]
    while pending:
        for p in pending.pop().iterdir():
            mode = p.lstat().st_mode
            require(stat.S_ISDIR(mode) or stat.S_ISREG(mode), "遇到链接或特殊文件，已停止。")
            if (p.name == ".DS_Store" or ignore_metadata and p.name in IGNORED) and stat.S_ISREG(mode):
                continue
            kind = "dir" if stat.S_ISDIR(mode) else "file"
            if kind == "dir":
                pending.append(p)
            register(index, p.relative_to(folder).as_posix(), kind, p)
    return validate_tree(index)


def describe(index):
    rows = []
    for name, (kind, path) in sorted(index.items()):
        row = {"name": name, "kind": kind}
        if kind == "file":
            row.update(sha256=file_sha(path), size=path.stat().st_size)
        rows.append(row)
    return {"schema": 1, "type": "yingtian-export", "entries": rows}


def stats(manifest):
    files = [row for row in manifest["entries"] if row["kind"] == "file"]
    return {"files": len(files), "bytes": sum(row["size"] for row in files)}


def check_backup(folder):
    require(folder.is_dir() and not folder.is_symlink(), "未找到备份目录。")
    found = {x.name for x in folder.iterdir() if x.name != ".DS_Store" or not regular(x)}
    require(found == {"files", "manifest.json", "manifest.sha256"}, "备份未完成或有额外内容。请保留原件。")
    document = folder / "manifest.json"
    stamp = folder / "manifest.sha256"
    require(
        regular(stamp)
        and stamp.stat().st_size == 65
        and stamp.read_bytes() == (file_sha(document) + "\n").encode(),
        "备份清单已改变。",
    )
    manifest = read_json(document, MAX_INDEX)
    index = local_index(folder / "files", False)
    actual = describe(index)
    require(
        actual == manifest and document.read_bytes() == json_text(actual).encode(),
        "文件缺失、增加或内容已改变，不能恢复。",
    )
    return index, actual


def room_for(dest, manifest):
    parent = dest.absolute().parent
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    require(shutil.disk_usage(parent).free >= stats(manifest)["bytes"], "电脑上的可用空间不足，未复制文件。")


def transfer_local(src, dst):
    require(regular(src), "来源已改变。")
    with src.open("rb") as stream, dst.open("xb") as dest:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            dest.write(chunk)
        dest.flush()
        os.fsync(dest.fileno())


def copy_tree(index, dest, transfer):
    new_dir(dest)
    for name, (kind, path) in sorted(index.items()):
        target = dest / name
        if kind == "dir":
            target.mkdir()
        else:
            transfer(path, target)


def aside(folder, dest):
    require(
        folder.resolve() != dest.resolve() and folder.resolve() not in dest.resolve().parents,
        "请把目标放在原目录外。",
    )


def backup_local(source, dest):
    resolved = source.resolve()
    require(resolved != Path.home().resolve() and resolved.name, "请选择独立的导出目录。")
    relative(resolved.name)
    aside(source, dest)
    index = local_index(source)
    manifest = describe(index)
    room_for(dest, manifest)
    new_dir(dest)
    copy_tree(index, dest / "files", transfer_local)
    require(describe(local_index(source)) == manifest, "备份期间原文件发生变化。请使用新目录重试。")
    return finish(dest, manifest)


def finish(dest, manifest):
    actual = describe(local_index(dest / "files", False))
    require(actual == manifest, "写入后内容不一致，未标记为成功。")
    contents = json_text(manifest)
    require(len(contents.encode()) <= MAX_INDEX, "清单过大，请把导出分成多个文件夹。")
    publish(dest / "manifest.json", contents)
    publish(dest / "manifest.sha256", file_sha(dest / "manifest.json") + "\n")
    return stats(check_backup(dest)[1])


def restore_local(folder, dest):
    aside(folder, dest)
    index, manifest = check_backup(folder)
    room_for(dest, manifest)
    copy_tree(index, dest, transfer_local)
    require(describe(local_index(dest, False)) == manifest, "恢复后文件发生变化。请保留备份。")
    return stats(manifest)


def quote(value):
    return shlex.quote(str(value))


def safe_folder(folder):
    parts = relative(folder).split("/")
    require(len(parts) >= 2 and parts[0] in ROOTS, "请选择 Documents、Pictures 或 Download 下的独立导出目录。")
    return PUBLIC + folder


def remote_meta(device, path):
    q = quote(path)
    rc, result = device.shell(f"test -f {q} && test ! -L {q} && stat -c %s {q} && sha256sum < {q}", timeout=600)
    fields = result.split()
    require(
        rc == 0 and len(fields) == 3 and fields[0].isdecimal() and re.fullmatch("[a-f0-9]{64}", fields[1]),
        "无法读取安卓文件或计算其摘要。",
    )
    return {"sha256": fields[1], "size": int(fields[0])}


def remote_index(device, folder):
    root = safe_folder(folder)
    parts = folder.split("/")
    parents = [quote(PUBLIC + "/".join(parts[: i + 1])) for i in range(len(parts))]
    tests = " && ".join(f"test -d {p} && test ! -L {p}" for p in parents)
    # No user-provided shell fragments; names are individually quoted and NUL-delimited.
    command = tests + " && find " + quote(root) + " -mindepth 1 -print0"
    rc, raw = device.bridge.run(device.args(command), timeout=90, stdin=subprocess.DEVNULL)
    require(
        rc == 0 and len(raw) <= MAX_INDEX and raw.endswith(b"\0"), "无法读取导出目录，目录不存在、为空或过大。"
    )
    index = {}
    for blob in raw[:-1].split(b"\0"):
        name = blob.decode("utf-8")
        require(name.startswith(root + "/"), "文件不在所选目录内。")
        q = quote(name)
        kind = device.query(
            f"if test -L {q}; then echo link; elif test -d {q}; then echo dir; elif test -f {q}; then echo file; fi"
        )
        if kind == "file" and name.rsplit("/", 1)[-1] in IGNORED:
            continue
        register(index, name[len(root) + 1 :], kind, name)
    return validate_tree(index)


def remote_manifest(device, index):
    rows = []
    for name, (kind, path) in sorted(index.items()):
        row = {"name": name, "kind": kind}
        if kind == "file":
            row.update(remote_meta(device, path))
        rows.append(row)
    return {"schema": 1, "type": "yingtian-export", "entries": rows}


def backup_device(device, source, dest):
    before = authorize(device)
    return export_files(device, source, dest, lambda: authorize(device, before))


def export_files(device, source, dest, check):
    check()
    index = remote_index(device, source)
    manifest = remote_manifest(device, index)

    def copy_file(remote, local):
        device.same()
        with local.open("xb") as sink:
            result = subprocess.run(
                [*device.bridge.prefix, *device.args("cat " + quote(remote))],
                stdin=subprocess.DEVNULL,
                stdout=sink,
                stderr=subprocess.DEVNULL,
                timeout=1800,
                check=False,
            )
            require(result.returncode == 0, "安卓读取中断，未完成备份。")
            sink.flush()
            os.fsync(sink.fileno())

    room_for(dest, manifest)
    new_dir(dest)
    copy_tree(index, dest / "files", copy_file)
    check()
    require(
        remote_manifest(device, remote_index(device, source)) == manifest,
        "备份期间安卓原件有变化，未标记为成功。",
    )
    return finish(dest, manifest)


def restore_device(device, folder, apply):
    before = authorize(device)
    return import_files(device, folder, apply, lambda: authorize(device, before))


def import_files(device, folder, apply, check):
    index, manifest = check_backup(folder)
    check()
    result = stats(manifest)
    if not apply:
        return dict(result, state="preview")
    available = free_space(device.query("df -k /data"))
    require(available is not None and available * 1024 >= result["bytes"], "安卓可用空间不足或无法核对。")
    check()
    name = "Documents/Yingtian-Restored-" + secrets.token_hex(6)
    root = safe_folder(name)
    cmd = f"test -d {PUBLIC}Documents && test ! -L {PUBLIC}Documents && mkdir {quote(root)}"
    require(device.shell(cmd)[0] == 0, "不能新建恢复目录，未写入文件。")
    for entry, (kind, path) in sorted(index.items()):
        device.same()
        q = quote(root + "/" + entry)
        if kind == "dir":
            require(device.shell("mkdir " + q)[0] == 0, "目录写入失败，请保留备份。")
            continue
        require(regular(path), "来源改变，已停止。")
        with path.open("rb") as stream:
            rc, _ = device.bridge.run(device.args("set -C; cat > " + q), timeout=1800, stdin=stream)
        require(rc == 0, "写入中断，请保留备份并检查新目录。")
    check()
    require(remote_manifest(device, remote_index(device, name)) == manifest, "设备回读内容不一致，请保留备份。")
    return dict(result, state="verified", directory=name)
