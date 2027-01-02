"""Audit a device's local maskprobe NDJSON, replay saved records, or test new isolated AVDs."""

import argparse
import subprocess
import sys
from pathlib import Path

from continuity.avd import check_arguments, fingerprint, pages_for
from deploy.common import Problem, json_text, parse_json, publish, read_json, regular, require

from .live import HERE, NDK_REV, PROFILES, ROOT, VM, matrix

SAVED = HERE / "observed.json"
USAGE = {"storage": 32, "upload": 1, "indirect": 256, "indirect_dst": 258,
         "uniform_texel": 4, "download": 2, "image": 7}
DIFF = {"indirect_cpu": "indirect", "image_to_download": "download", "image_to_indirect_dst": "indirect_dst"}
BYTES = 65536
INVALID = "探针记录不完整、越界或相互矛盾。请保留各设备各次运行的独立记录。"


def uint(value, maximum=0xFFFFFFFF):
    return type(value) is int and 0 <= value <= maximum


def candidates(flags, bits):
    """Intersect only indices from this resource and the same physical device's table."""
    require(isinstance(flags, list) and 1 <= len(flags) <= 32 and all(map(uint, flags)), INVALID)
    require(uint(bits) and 0 < bits < (1 << len(flags)), INVALID)

    def mask(properties):
        return sum(1 << i for i, value in enumerate(flags)
                   if bits & (1 << i) and not value & ~15 and value & properties == properties)

    return {"local": mask(1), "visible": mask(2), "coherent_visible": mask(6), "local_coherent_visible": mask(7)}


def device(row, index, readback):
    require(isinstance(row, dict) and set(row) == {"index", "propertyFlags", "resources", "different_bytes"}
            and uint(row["index"]) and row["index"] == index, INVALID)
    resources, diff = row["resources"], row["different_bytes"]
    require(isinstance(resources, dict) and resources.keys() == USAGE.keys()
            and isinstance(diff, dict) and diff.keys() == DIFF.keys(), INVALID)
    options, bindings = {}, {}
    for name, usage in USAGE.items():
        entry = resources[name]
        require(isinstance(entry, dict) and set(entry) == {
            "memoryTypeBits", "size", "alignment", "requiresDedicated", "bound", "usage"
        }, INVALID)
        size, align, bound = entry["size"], entry["alignment"], entry["bound"]
        require(uint(entry["usage"]) and entry["usage"] == usage and type(entry["requiresDedicated"]) is bool
                and uint(size, 2**64 - 1) and size >= (1 if name == "image" else BYTES)
                and uint(align, 2**64 - 1) and align > 0 and not align & (align - 1)
                and (bound is None or uint(bound, 31)), INVALID)
        opts = candidates(row["propertyFlags"], entry["memoryTypeBits"])
        options[name] = opts
        mask = opts["local"] if name == "image" else (opts["coherent_visible"] or opts["visible"])
        bindings[name] = (mask & -mask).bit_length() - 1 if mask and readback else None

    bindings["storage"] = bindings["uniform_texel"] = None
    if bindings["upload"] is None:
        bindings["image"] = None
    if bindings["image"] is None:
        bindings["download"] = bindings["indirect_dst"] = None
    for name, expected in bindings.items():
        require(resources[name]["bound"] == expected
                and (expected is None or resources[name]["size"] <= 16 << 20), INVALID)
    for key, name in DIFF.items():
        require(diff[key] is None if bindings[name] is None else uint(diff[key], 2 * BYTES), INVALID)
    return options


def parse(raw):
    require(isinstance(raw, bytes) and 0 < len(raw) <= 256 * 1024, INVALID)
    lines = raw.decode("utf-8").splitlines()
    require(2 <= len(lines) <= 65, INVALID)
    header, *rows = [parse_json(line) for line in lines]
    require(isinstance(header, dict) and set(header) == {"schema", "devices", "page_bytes", "readback"}
            and uint(header["schema"]) and header["schema"] == 1 and uint(header["devices"])
            and header["devices"] == len(rows) and type(header["readback"]) is bool
            and uint(header["page_bytes"]) and header["page_bytes"] in (4096, 16384, 65536), INVALID)
    options = [device(row, i, header["readback"]) for i, row in enumerate(rows)]
    return header, rows, options


def describe(raw):
    header, rows, options = parse(raw)
    print("当前进程页大小", header["page_bytes"], "字节。仅核对普通 Vulkan 资源，不含外部句柄。")
    mismatch = False
    for index, (row, masks) in enumerate(zip(rows, options)):
        print(f"GPU {index + 1} · 属性表按零起始类型编号排列", " ".join(map(hex, row["propertyFlags"])))
        for name, info in masks.items():
            entry = row["resources"][name]
            bound = "未绑定" if entry["bound"] is None else f"已绑定类型 {entry['bound']}"
            print(f"{name} · 允许 {entry['memoryTypeBits']:#x}，普通 CPU 可见 {info['visible']:#x}，"
                  f"同时本地且一致 {info['local_coherent_visible']:#x}，{bound}。")
        if header["readback"]:
            for key, count in row["different_bytes"].items():
                print(key, "跳过" if count is None else f"两轮共 {count} 字节不一致")
                mismatch |= bool(count)
    print("纯 indirect 只检查 CPU 重新映射。图像复制不验证间接绘制、显示或桥接。")
    return 3 if mismatch else 0


def metadata():
    return {
        "schema": 1, "scope": "Android 37.2 ARM64 AVD / Vulkan 1.1 / no external handles",
        "ndk": NDK_REV, "bytes": BYTES, "rounds": 2, "image": "128x128 RGBA8_UNORM optimal",
        "source_sha256": dict(fingerprint(HERE, ("probe.cpp", "live.py", "__main__.py")), android_vm=VM),
        "checks": ["vkjson_property_flags", "query_matches_readback_requirements"],
    }


def verify(report, pages=(4096, 16384)):
    # Fixed emulator observations, not thresholds for retail hardware.
    expected = []
    for page in pages:
        for driver in PROFILES:
            resources = {}
            for name, usage in USAGE.items():
                image = name == "image" and driver == "host"
                align = {"host": 2048 if image else 256, "lavapipe": 64,
                         "swiftshader": 256 if name in ("storage", "uniform_texel") else 16}[driver]
                resources[name] = {"usage": usage, "memoryTypeBits": 2, "size": BYTES + (512 if image else 0),
                                   "alignment": align, "requiresDedicated": False,
                                   "bound": None if name in ("storage", "uniform_texel") else 1}
            gpu = {"index": 0, "propertyFlags": [1, 15], "resources": resources,
                   "different_bytes": dict.fromkeys(DIFF, 0)}
            device(gpu, 0, True)
            expected.append({"renderer": driver, "page_bytes": page, "device": gpu})
    require(json_text(report) == json_text(dict(metadata(), runs=expected)),
            "模拟器记录、资源掩码、绑定、字节差异或来源指纹与基线不一致。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--inspect", type=Path, help="local probe NDJSON, not cmd gpu vkjson")
    modes.add_argument("--verify", type=Path, help="offline verification of an AVD record")
    modes.add_argument("--run", action="store_true", dest="sources", help="build and test in temporary AVDs")
    parser.add_argument("--ndk", type=Path, default=ROOT / "idroid/.work/phase2/tools/android-ndk-r30")
    parser.add_argument("--image-16k", type=Path, help="also test 16 KiB API 37.2 ARM64 rev 8")
    parser.add_argument("--vm-lock", type=Path, default=ROOT / ".work/vm.lock")
    parser.add_argument("--output", type=Path, help="new file for live AVD results")
    parser.add_argument("--only-4k", action="store_true", help="check three 4 KiB runs with --verify")
    args = parser.parse_args()
    check_arguments(parser, args)
    if args.inspect:
        require(regular(args.inspect) and args.inspect.stat().st_size <= 256 * 1024, INVALID)
        with args.inspect.open("rb") as stream:
            return describe(stream.read(256 * 1024 + 1))
    report = (dict(metadata(), runs=matrix(args.ndk, args.image_16k, args.vm_lock))
              if args.sources else read_json(args.verify or SAVED))
    verify(report, pages_for(args))
    if args.output:
        publish(args.output, json_text(report))
    print("模拟器实验" if args.sources else "离线记录核对", len(report["runs"]), "组，每组 7 项资源、3 条读回检查。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Problem as error:
        sys.exit(str(error))
    except (ValueError, KeyError, RecursionError, OSError, subprocess.SubprocessError):
        sys.exit(INVALID)
