"""Read the specific display ABI used by the Android Venus client without loading any library."""

import re
import struct
from pathlib import Path

from .common import Problem, regular, require

CLIENT = "libvulkan_virtio.so"
PATTERN = re.compile(rb"libdisplay-info\.so\.([0-9]{1,3})\x00")
SECTION = struct.Struct("<IIQQQQIIQQ")
DYNAMIC = struct.Struct("<qQ")
NEEDED = 1
SONAME = 14


def versions(path, tag):
    """Bounded ELF64-LE section reads, restricted to AArch64 shared objects."""
    try:
        require(regular(path), "file")
        with path.open("rb") as stream:
            size = path.stat().st_size

            def view(offset, length):
                require(0 <= offset <= size and 0 < length <= 8 * 1024**2 and offset + length <= size, "bounds")
                stream.seek(offset)
                value = stream.read(length)
                require(len(value) == length, "short read")
                return value

            header = view(0, 64)
            require(
                header[:7] == b"\x7fELF\x02\x01\x01" and struct.unpack_from("<HH", header, 16) == (3, 183),
                "machine",
            )
            offset = struct.unpack_from("<Q", header, 40)[0]
            width, count = struct.unpack_from("<HH", header, 58)
            require(width == SECTION.size and 0 < count <= 4096, "sections")
            sections = list(SECTION.iter_unpack(view(offset, count * width)))
            records = [s for s in sections if s[1] == 6]
            require(len(records) == 1 and records[0][6] < count, "dynamic section")
            data = records[0]
            linked = sections[data[6]]
            require(data[9] == DYNAMIC.size and linked[1] == 3, "dynamic string table")
            strings = view(linked[4], linked[5])
            result = []
            for key, index in DYNAMIC.iter_unpack(view(data[4], data[5])):
                if key == 0:
                    return sorted(set(result))
                if key != tag:
                    continue
                require(index < len(strings), "bad string reference")
                found = PATTERN.match(strings, index)
                if found:
                    result.append(int(found[1]))
    except (OSError, Problem, ValueError, struct.error):
        return None
    return None


def scan(directory=Path("/usr/lib")):
    """Scope to the selected directory, including relative SONAME links within it."""
    result = {"state": "unknown", "requires": None, "available": []}
    try:
        base = directory.resolve(strict=True)
        require(base.is_dir(), "library directory")

        def local(name):
            path = base / name
            require(not path.is_symlink() or not Path(path.readlink()).is_absolute(), "outside directory")
            resolved = path.resolve(strict=False)
            require(resolved.parent == base, "outside directory")
            return resolved

        client = local(CLIENT)
        if not client.exists():
            return dict(result, state="no-client")
        needs = versions(client, NEEDED)
        if needs == []:
            return dict(result, state="not-needed")
        if not needs or len(needs) != 1:
            return result
        major = needs[0]
        result["requires"] = major
        for number in sorted({3, 4, major}):
            path = local(f"libdisplay-info.so.{number}")
            if not path.exists():
                if number == major:
                    result["state"] = "missing"
                continue
            provided = versions(path, SONAME)
            if provided == [number]:
                result["available"].append(number)
                if number == major:
                    result["state"] = "matched"
            elif number == major and provided:
                result["state"] = "different"
        return result
    except (Problem, OSError, RuntimeError):
        return dict(result, state="unknown")


def describe(data):
    state = data["state"]
    message = {
        "unknown": "无法确认库版本",
        "no-client": "未找到 Android Venus 客户端",
        "not-needed": "未发现对 libdisplay-info 主版本的直接依赖",
        "matched": "所需库名与内部版本一致",
        "different": "库名与内部版本不一致，先检查上游配套版本",
        "missing": "所选目录缺少对应版本，先检查上游配套版本",
    }[state]
    if data["requires"] is not None:
        present = "、".join(f".so.{n}" for n in data["available"]) or "未确认"
        message = f"需要 libdisplay-info.so.{data['requires']}，核实到 {present}。" + message
    return "Venus 依赖 · " + message + "。仅检查指定目录，私有库路径需另测。"
