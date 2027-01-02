"""Small primitives shared by the command line, packager and simulator."""

import errno
import hashlib
import json
import os
import shutil
import stat
import tempfile
from pathlib import Path


class Problem(Exception):
    """A short message safe to show without including host or device logs."""


def require(ok, message):
    if not ok:
        raise Problem(message)


def regular(path):
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def digest(stream):
    hasher = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        hasher.update(chunk)
    return hasher.hexdigest()


def file_sha(path):
    require(regular(path), "只接受普通文件，不能使用链接。")
    with path.open("rb") as stream:
        return digest(stream)


def parse_json(raw):
    def unique(pairs):
        value = dict(pairs)
        require(len(value) == len(pairs), "JSON 含有重复字段。")
        return value

    def reject(_):
        raise Problem("JSON 含有无效数值。")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject)


def read_json(path, limit=1024 * 1024):
    require(regular(path) and path.stat().st_size <= limit, "找不到记录、记录过大或文件类型异常。")
    try:
        with path.open("rb") as f:
            raw = f.read(limit + 1)
            require(len(raw) <= limit, "记录过大。")
            return parse_json(raw)
    except (ValueError, RecursionError):
        raise Problem("记录不是有效的 JSON。") from None


def json_text(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False, sort_keys=True) + "\n"


def commit_new(temp, path):
    """Commit without replacement. Drives without hard links get a verified exclusive copy."""
    temp.flush()
    os.fsync(temp.fileno())
    try:
        os.link(temp.name, path)
    except OSError as error:
        if error.errno not in (errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS, errno.EPERM):
            raise
        temp.seek(0)
        with path.open("xb") as out:
            shutil.copyfileobj(temp, out, length=1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
        temp.seek(0)
        require(digest(temp) == file_sha(path), "外部存储回读不一致，请保留原件。")


def publish(path, data):
    """Write only to a new file. A backup still needs its final matching digest."""
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    require(not os.path.lexists(path), "输出文件已存在，请指定新文件名。")
    with tempfile.NamedTemporaryFile(dir=path.parent) as temp:
        temp.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        try:
            commit_new(temp, path)
        except FileExistsError:
            raise Problem("输出文件已存在，未覆盖。") from None


def new_dir(path):
    require(not os.path.lexists(path), "目标已存在，请指定新目录。")
    path.mkdir(parents=True, mode=0o700)
