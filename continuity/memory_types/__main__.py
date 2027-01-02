"""Offline memory-type evidence or a CPU-only replay of pinned MaliBridge selectors."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from deploy.common import Problem, file_sha, json_text, publish, read_json, require

from .replay import (
    FLAGS,
    HERE,
    MASKS,
    MODES,
    REPORTED,
    RESOURCES,
    SOURCES,
    USAGES,
    VERSIONS,
    WORKFLOW,
    compile_version,
    read_source,
    source_urls,
)

SAVED = HERE / "observed.json"
VKJSON_5241 = "d66a63a71884d9709d7d4c5a12dccfe5cfbe9d58355172a77343f099dcfe0240"
REFERENCE = "25f250307f5b691c354dae85784c8774342157a5051450f4d39fdeb08fc90f93"
DEFAULT = (
    HERE.parents[1]
    / "idroid/.work/phase2/tools/android-ndk-r30/toolchains/llvm/prebuilt/darwin-x86_64/sysroot/usr/include"
)


def candidates(table, driver_mask, bits):
    """Translate client bits back into server indices without claiming a successful binding."""
    require(0 <= bits < 1 << len(table), "Client bit beyond reported table")
    visible = coherent = outside = 0
    for i, (index, flags, shared) in enumerate(table):
        require(0 <= index < len(FLAGS) and shared in (0, 1), "Unexpected server index or sharing flag")
        if bits & (1 << i):
            if flags & 2:
                visible |= 1 << i
            if flags & 7 == 7:
                coherent |= 1 << i
            if not driver_mask & (1 << index):
                outside |= 1 << index
    return {
        "client_mask": bits,
        "visible_client_mask": visible,
        "local_visible_coherent_mask": coherent,
        "extra_driver_mask": outside,
    }


def parse(output, with_model):
    lines = output.splitlines()
    model = None
    if with_model:
        require(lines, "Missing upstream model")
        row = lines.pop(0).split()
        n = len(USAGES)
        require(len(row) == 2 + 2 * n and row[0] == "model", "Missing upstream predictions")
        model = {
            "table_matches_22_flags": True,
            "image": int(row[1], 16),
            "without_handle": dict(zip(USAGES, (int(x, 16) for x in row[2 : 2 + n]))),
            "with_handle": dict(zip(USAGES, (int(x, 16) for x in row[2 + n :]))),
        }
    require(len(lines) == len(MODES) * (1 + len(RESOURCES)), "Incomplete selector run")
    rows = iter(lines)
    models = {}
    for mode in MODES:
        header = next(rows).split()
        require(header[0] == "table" and 2 < len(header) <= 34, "Missing table")
        types = []
        for part in header[2:]:
            index, flags, shared = part.split(":")
            types.append([int(index), int(flags, 16), int(shared)])
        cols = {}
        for name, expected in zip(RESOURCES, MASKS):
            raw, mask = (int(s, 16) for s in next(rows).split())
            require(raw == expected, "Wrong resource order")
            cols[name] = candidates(types, raw, mask)
        models[mode] = (int(header[1], 16), types, cols)
    return model, models


def inspect_version(folder, version, include):
    selected, output = compile_version(folder, version, include)
    predictions, models = parse(output, version != "v0.5")
    dl, table, cols = models["table"]
    require(models["alternate_type1"] == models["table"], "The type 1 discrepancy matters here")
    if version == "v0.5.2":
        expected = [
            [n, flags, int(i in REPORTED["client_shared"])]
            for i, (n, flags) in enumerate(zip(REPORTED["client_to_driver"], REPORTED["client_flags"]))
        ]
        require(
            table == expected and dl == REPORTED["selected_driver_mask"],
            "Cannot reconstruct the reported client table",
        )
        require(
            all(cols[n]["client_mask"] == v for n, v in REPORTED["client_masks"].items()),
            "Reported masks differ",
        )

    def masks(profile, field):
        return [models[profile][2][n][field] for n in RESOURCES[:4]]

    return {
        "commit": SOURCES[version]["commit"],
        "selector_sha256": hashlib.sha256(selected.encode()).hexdigest(),
        "run_sha256": hashlib.sha256(output.encode()).hexdigest(),
        "selected_driver_mask": dl,
        "upstream_synthetic_model": predictions,
        "client_types": [f"{index}:0x{flags:x}:{shared}" for index, flags, shared in table],
        "resources": {name: cols[name] for name in RESOURCES[:4]},
        "controls": {
            "type1_as_0x7_is_identical": True,
            "denied_sharing_masks": [cols[n]["client_mask"] for n in RESOURCES[4:6]],
            "lazy_and_empty_masks": [cols[n]["client_mask"] for n in RESOURCES[6:]],
            "without_strategy": masks("no_strategy", "client_mask"),
            "without_coherence_promotion": masks("no_coherence", "client_mask"),
            "without_promotion_local_visible_coherent": masks("no_coherence", "local_visible_coherent_mask"),
        },
    }


def audit(folder, include):
    workflow = read_source(folder, "droid", WORKFLOW)
    ref = re.findall(r"^  MB_REVISION: ([a-f0-9]{40})$", workflow, re.MULTILINE)
    require(
        ref == [SOURCES["droidspaces"]["commit"]]
        and "MB_REPO: https://github.com/ASEbrahim/MaliBridge.git" in workflow,
        "Different Droidspaces source revision",
    )
    return {
        "schema": 1,
        "scope": "synthetic selector replay on CPU, no allocation or driver",
        "hardware_tested": False,
        "fixture_sha256": file_sha(HERE / "fixture.c"),
        "reported_sha256": file_sha(HERE / "reported.json"),
        "sources_sha256": file_sha(HERE / "sources.json"),
        "client_types_columns": "server_index:client_flags:shared",
        "resource_order": list(RESOURCES[:4]),
        "replays": {v: inspect_version(folder, v, include) for v in VERSIONS},
    }


def verify(data):
    require(hashlib.sha256(json_text(data).encode()).hexdigest() == REFERENCE, "Unexpected selector result")
    for name, file in (("fixture", "fixture.c"), ("reported", "reported.json"), ("sources", "sources.json")):
        require(data[name + "_sha256"] == file_sha(HERE / file), "Changed " + file)


def verify_vkjson(stream):
    raw = stream.read(4 * 1024 * 1024 + 1)
    require(hashlib.sha256(raw).hexdigest() == VKJSON_5241, "只接受 #5241 中固定摘要的原始 vkjson 文件。")
    memory = json.loads(raw)["devices"][0]["memory"]
    types = memory["memoryTypes"]
    require(memory["memoryHeapCount"] == 2 and memory["memoryTypeCount"] == len(FLAGS), "堆或类型数量不符。")
    pairs = [(t["propertyFlags"], t["heapIndex"]) for t in types[: len(FLAGS)]]
    require(pairs == [(f, int(i == 21)) for i, f in enumerate(FLAGS)], "类型属性或堆号不符。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sources", type=Path, help="directory of checked local C and workflow files")
    mode.add_argument("--urls", action="store_true", help="print pinned source paths and URLs only")
    mode.add_argument("--verify", type=Path, help="check an existing record offline")
    mode.add_argument(
        "--vkjson-stdin", action="store_true", help="compare pinned #5241 memory fields from stdin"
    )
    parser.add_argument(
        "--include", type=Path, default=DEFAULT, help="directory containing vulkan/vulkan_core.h"
    )
    parser.add_argument("--output", type=Path, help="write a fresh record after the replay")
    args = parser.parse_args()
    if args.output and not args.sources:
        parser.error("--output requires --sources")
    if args.urls:
        for path, url in source_urls():
            print(path, url)
        return
    data = audit(args.sources, args.include) if args.sources else read_json(args.verify or SAVED)
    verify(data)
    if args.output:
        publish(args.output, json_text(data))
    if args.vkjson_stdin:
        verify_vkjson(sys.stdin.buffer)
        print("#5241 中首个 Vulkan 设备的 22 项内存属性及堆号吻合。机型及具体资源掩码未核实。")
    print("重新编译选择器并复核通过" if args.sources else "离线记录核对通过")
    print("5 份固定源码，160 次资源掩码转换。使用手机上报表和合成条件，未实测平板。")


if __name__ == "__main__":
    try:
        main()
    except (Problem, OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
