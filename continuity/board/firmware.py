"""Compare public O3 DTS with bounded, independently checked OTA tree data. Offline by default."""

import argparse
import http.client
import lzma
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from continuity.avd import fingerprint
from continuity.stock import ota
from deploy.common import Problem, file_sha, json_text, publish, read_json, regular, require

from . import build, tree

HERE = Path(__file__).resolve().parent
SAVED = HERE / "firmware.json"
REFERENCE = "4e12385c6526febcea5ebcde91b95d0e73211dba9830c928e10e1696e352d57f"
XRING_BOARD = "9e02de5dba8eafbc3dc1db9173ea642cfaade7d769aee89c6999ac16c5891509"
# Exact ZIP ranges for three independent REPLACE_XZ operations. No image or partition extraction.
PARTS = {
    ("dtbo", 0): (36982734, 91216),
    ("dtbo", 1): (37073950, 110880),
    ("vendor_boot", 32): (10234197988, 539408),
}
BLOCKS = 512
SIZE = BLOCKS * ota.BLOCK
Q81A = 0x19040000
FDT = 0xD00DFEED


def read_operations(directory=None, *, fetch=False):
    require((directory is None) == fetch, "请选择离线文件或显式允许获取固定范围。")
    header = ota.read_span("header", directory)
    manifest = ota.manifest(header, ota.read_span("properties", directory))
    specs = {}
    for part in ota.fields(manifest, 13):
        name = ota.one(part, 1).decode("ascii")
        if name not in ("vendor_boot", "dtbo"):
            continue
        for index, op in enumerate(ota.fields(part, 8)):
            key = (name, index)
            if key in PARTS:
                ext = ota.one(op, 6)
                span = (len(header) + ota.one(op, 2), ota.one(op, 3))
                require(
                    key not in specs and ota.one(op, 1) == 8 and span == PARTS[key], "OTA 操作范围不一致。"
                )
                require((ota.one(ext, 1), ota.one(ext, 2)) == (index * BLOCKS, BLOCKS), "目标块与清单不符。")
                specs[key] = ota.one(op, 8).hex()
    require(specs.keys() == PARTS.keys(), "缺少所需的三个操作。")
    chunks = {}
    for key, (start, size) in PARTS.items():
        if directory is None:
            data = ota.get_range(start, size)
        else:
            path = directory / f"{key[0]}{key[1]}.src"
            require(regular(path) and path.stat().st_size == size, "缺少固定范围的私有输入。")
            data = path.read_bytes()
        require(len(data) == size and ota.digest(data) == specs[key], "操作数据与清单摘要不符。")
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=128 << 20)
        raw = decoder.decompress(data, max_length=SIZE + 1)
        require(decoder.eof and not decoder.unused_data and len(raw) == SIZE, "解压长度偏离固定范围。")
        chunks[key] = raw
    return chunks[("vendor_boot", 32)], chunks[("dtbo", 0)] + chunks[("dtbo", 1)]


def base_slice(data, expected):
    # The operation index is a hint. Find the complete FDT header locally before checking the upstream offset.
    found = []
    for hit in re.finditer(struct.pack(">I", FDT), data):
        start = hit.start()
        if start + 40 > len(data):
            continue
        (size,) = struct.unpack_from(">I", data, start + 4)
        if 40 <= size <= len(data) - start:
            found.append((start, size))
    require(len(found) == 1, "选定范围内找不到唯一完整的基础树。")
    start, size = found[0]
    blob = data[start : start + size]
    require(
        (32 * SIZE + start, size, ota.digest(blob))
        == (expected["dtb_offset"], expected["dtb_bytes"], expected["dtb_sha256"]),
        "基础设备树与独立记录不符。",
    )
    return blob


def overlay_slice(data, expected):
    magic, total, header, stride, count, first, page, version = struct.unpack_from(">8I", data)
    require(
        (magic, header, stride, count, first, page, version) == (0xD7B7AB1E, 32, 32, 11, 32, 2048, 0),
        "DTBO 目录格式不符。",
    )
    require(first + stride * count <= len(data) <= total, "DTBO 目录范围错误。")
    selected = []
    previous = first + stride * count
    for n in range(count):
        size, start, uid, rev = struct.unpack_from(">4I", data, first + stride * n)
        require(previous <= start and size >= 40 and start + size <= total, "DTBO 条目重叠或越界。")
        previous = start + size
        if uid == Q81A:
            selected.append((n, start, size, rev))
    require(len(selected) == 1, "Q81A 条目缺失或重复。")
    index, start, size, rev = selected[0]
    require(index == expected["selected"] and start + size <= len(data), "所选条目未完整落在已读范围。")
    blob = data[start : start + size]
    row = expected["entries"][index]
    require(
        (size, start, rev, hex(Q81A), ota.digest(blob))
        == (row["size"], row["offset"], row["rev"], row["id"], row["sha256"]),
        "Q81A 叠加层不符。",
    )
    require(struct.unpack_from(">II", blob) == (FDT, size), "叠加层头部错误。")
    return blob


def merge(base, overlay, tools):
    env = os.environ.copy()
    exe = "fdtoverlay"
    if tools:
        exe = str(tools.resolve() / "bin/fdtoverlay")
        env["DYLD_LIBRARY_PATH"] = str(tools.resolve() / "lib")
    with tempfile.TemporaryDirectory(prefix="q81a-compare-") as tmp:
        root = Path(tmp)
        (root / "base.dtb").write_bytes(base)
        (root / "pad.dtbo").write_bytes(overlay)
        subprocess.run(
            [exe, "-i", "base.dtb", "-o", "result.dtb", "pad.dtbo"],
            cwd=root,
            env=env,
            timeout=90,
            check=True,
            capture_output=True,
        )
        return (root / "result.dtb").read_bytes()


# Never map arbitrary integer cells to phandles. Resolve the references in the compared bindings only.
VARIABLE = {
    "iommus": "#iommu-cells",
    "resets": "#reset-cells",
    "clocks": "#clock-cells",
    "msi-parent": "#msi-cells",
    "phys": "#phy-cells",
    "novatek,lcd_id-gpio": "#gpio-cells",
    "novatek,irq-gpio": "#gpio-cells",
}
LINKS = {
    "interrupt-parent",
    "memory-region",
    "extcon",
    "ssusb_redriver",
    "operating-points-v2",
    "components",
    "dsi-ctrls",
    "dsi-obuf",
    "dsi-panel",
    "dsi-phys",
    "dsi-tmgs",
}


def handles(nodes):
    return {tree.cells(props, "phandle")[0]: name for name, props in nodes.items() if "phandle" in props}


def normalize(nodes, refs, props, key):
    if not (
        key in VARIABLE
        or key in LINKS
        or key.endswith(("-supply", "-syscon"))
        or re.fullmatch(r"pinctrl-\d+", key)
    ):
        return props[key]
    values = tree.cells(props, key)
    resolved = []
    while values:
        require(values[0] in refs, "引用指向未知节点。")
        name = refs[values[0]]
        width = tree.cells(nodes[name], VARIABLE[key])[0] if key in VARIABLE else 0
        require(len(values) >= width + 1, "引用的参数数量不足。")
        resolved.append((name, values[1 : 1 + width]))
        values = values[1 + width :]
    return resolved


def wiring(public, stock):
    """Compare by paths and argument values. Only emit aggregate counts and selected public names."""
    old, new = handles(public), handles(stock)
    require(public.keys() <= stock.keys(), "有路径从 OTA 样本中消失。")
    selected = (
        "serial1",
        "xr_clk",
        "peri_rst",
        "ufs",
        "usb",
        "dwc3",
        "gpu0",
        "xring_dpu",
        "xring_dsi_display",
        "dw_spi15",
    )
    paths = {name: tree.string(public["/__symbols__"], name) for name in selected}
    require(
        all(tree.string(stock["/__symbols__"], k) == v for k, v in paths.items()), "外设标签指向不同路径。"
    )
    paths["touch"] = paths["dw_spi15"] + "/novatek@0"
    paths["chosen"] = "/chosen"
    paths["aliases"] = "/aliases"
    for path in tree.matching(public, "arm,smmu-v3"):
        paths[path.rsplit("/", 1)[1].split("@")[0]] = path
    renumbered = {}
    for role, path in paths.items():
        a, b = public[path], stock[path]
        require(a.keys() == b.keys(), "选定节点的属性列表变化。")
        keys = set(a) - {"phandle", "linux,phandle"}
        require(
            all(normalize(public, old, a, k) == normalize(stock, new, b, k) for k in keys),
            "选定节点的属性或引用目标不同。",
        )
        renumbered[role] = sum(a[k] != b[k] for k in keys)
    totals = {}

    def links(nodes, category):
        return {
            (path, key)
            for path, props in nodes.items()
            for key in props
            if (key == "iommus" if category == "iommu" else key.endswith("-supply"))
        }

    for category in ("iommu", "supply"):
        shared, all_links = links(public, category), links(stock, category)
        require(shared <= all_links, "缺少原有的设备依赖。")
        raw_changed = 0
        count = 0
        for path, key in shared:
            a, b = public[path], stock[path]
            raw_changed += a[key] != b[key]
            targets = normalize(public, old, a, key)
            require(targets == normalize(stock, new, b, key), "共有节点供电或映射参数变化。")
            count += len(targets)
        extra = all_links - shared
        totals[category] = {
            "shared_properties": len(shared),
            "shared_references": count,
            "raw_changes": raw_changed,
            "extra_properties": len(extra),
            "extra_references": sum(len(normalize(stock, new, stock[p], k)) for p, k in extra),
            "extra_nodes": sorted({tree.string(stock[p], "compatible") for p, _ in extra}),
        }
    return {"raw_changes_resolved_to_same_target": renumbered, "links": totals}


def compare_trees(public, stock, original, updated, comparison):
    pub = tree.analyze(public, comparison)
    ota_board = tree.analyze(stock, comparison)
    public_res, stock_res = tree.reserved(public), tree.reserved(stock)
    require(
        tree.reserved(original) == public_res and tree.reserved(updated) == stock_res,
        "叠加层改变了保留节点，请逐项核对。",
    )
    require(not ota_board["memory"]["ota_only"], "官方样本和对应的上游记录不一致。")
    require(pub["compatible"] == ota_board["compatible"], "选定板级兼容标记不同。")
    same = (
        "reg",
        "compatible",
        "interrupts",
        "interrupt-names",
        "clock-names",
        "clock-frequency",
        "regulator-name",
        "regulator-min-microvolt",
        "regulator-max-microvolt",
    )
    require(
        all(p in stock and all(public[p].get(k) == stock[p].get(k) for k in same) for p in public),
        "共有路径存在需要进一步核对的属性。",
    )
    added = set(stock) - set(public)
    base_added = set(updated) - set(original)
    require(base_added <= added and added - base_added == {"/input_boost"}, "叠加层新增路径与记录不同。")
    changed_status = [p for p in public if public[p].get("status") != stock[p].get("status")]
    require(
        all(public[p]["status"] == b"disabled\0" and "status" not in stock[p] for p in changed_status),
        "设备状态字段的差异改变。",
    )
    same_reg = {}
    for node in ("/soc/auto_dpu@D0000000", "/soc/auto_displayport@CC100000"):
        require(node in added, "没有找到新增的显示描述。")
        (match,) = [v for v in public.values() if v.get("reg") == stock[node]["reg"]]
        same_reg[tree.string(stock[node], "compatible")] = tree.string(match, "compatible")
    return {
        "public_paths": len(public),
        "ota_paths": len(stock),
        "added_on_base": len(base_added),
        "added_after_overlay": sorted(added - base_added),
        "removed_disabled_marker": sorted(changed_status),
        "same_fields_on_shared_paths": list(same),
        "added_display_nodes_with_same_reg": same_reg,
        "input_boost_ms": tree.cells(stock["/input_boost"], "input-boost-ms")[0],
        "wiring": wiring(public, stock),
        "chosen": {"stdout_path": ota_board["stdout_path"], "bootargs_and_extension_equal": True},
        "reservations": {
            "added": sorted(stock_res.keys() - public_res.keys()),
            "identical_before_overlay": True,
        },
        "boards": {
            key: {
                "reserved": obj["memory"]["reserved_nodes"],
                "fixed": obj["memory"]["fixed_ranges"],
                "no_map": obj["memory"]["fixed_no_map"],
                "dynamic": obj["memory"]["dynamic_nodes"],
                "smmu_cells": obj["smmu"]["cell_counts"],
                **obj["smmu"]["references"],
            }
            for key, obj in (("micode", pub), ("ota", ota_board))
        },
    }


def facts():
    return {
        "scope": "OS4.0.100.3.XBMCNXM-static-trees",
        "hardware_tested": False,
        "complete_partitions_read": False,
        "ota_signature_checked": False,
        "vendor_boot_header_read": False,
        "blob_outputs": False,
        "scripts": fingerprint(HERE, ("firmware.py", "build.py", "tree.py", "../stock/ota.py")),
        "metadata_sha256": ota.METADATA,
        "micode": build.MICODE,
        "xring": build.XRING,
        "operation_bytes": sum(size for _, size in PARTS.values()),
        "manifest_and_properties_bytes": sum(v[1] for v in ota.SPANS.values()),
    }


def verify(data):
    require(isinstance(data, dict) and "observations" in data, "缺少设备树对照。")
    rows = data["observations"]
    require(ota.digest(json_text(rows).encode()) == REFERENCE, "合并或属性对照结果改变。")
    require(json_text(data) == json_text({**facts(), "observations": rows}), "版本或验证范围改变。")


def observe(args):
    source = args.xring / "research"
    require(
        file_sha(source / "board.json") == XRING_BOARD
        and file_sha(source / "comparison.json") == build.COMPARISON,
        "需要固定版本的上游设备树摘要。",
    )
    reference = read_json(source / "board.json")
    public = {}
    for key in ("basic", "pad-merged"):
        path = args.dtbs / (key + ".dtb")
        require(file_sha(path) == build.TREES[key], "需要独立编译的两份 MiCode 设备树。")
        public[key] = tree.nodes(path.read_bytes())
    vendor, directory = read_operations(args.chunks, fetch=args.fetch)
    base = base_slice(vendor, reference["vendor_boot"])
    overlay = overlay_slice(directory, reference["dtbo"])
    combined = merge(base, overlay, args.tools)
    require(ota.digest(combined) == reference["merged"]["sha256"], "合并结果与公开摘要不符。")
    result = compare_trees(
        public["pad-merged"],
        tree.nodes(combined),
        public["basic"],
        tree.nodes(base),
        read_json(source / "comparison.json"),
    )
    result["sha256"] = {
        "base": ota.digest(base),
        "overlay": ota.digest(overlay),
        "merged": ota.digest(combined),
    }
    return {**facts(), "observations": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--verify", type=Path)
    choose = parser.add_mutually_exclusive_group()
    choose.add_argument(
        "--fetch", action="store_true", help="read only five pinned ranges from the public OTA"
    )
    choose.add_argument(
        "--chunks", type=Path, help="directory containing exactly the needed private input spans"
    )
    parser.add_argument("--dtbs", type=Path, help="local outputs of continuity.board --save-dtbs")
    parser.add_argument("--xring", type=Path)
    parser.add_argument("--tools", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.run:
        if not (args.dtbs and args.xring and (args.chunks or args.fetch)):
            parser.error("--run needs --dtbs, --xring and either --chunks or --fetch")
        require(not args.output or not os.path.lexists(args.output), "请使用全新的报告文件。")
        data = observe(args)
    else:
        if any((args.fetch, args.chunks, args.dtbs, args.xring, args.tools, args.output)):
            parser.error("inputs, network and output all require --run")
        data = read_json(args.verify or SAVED)
    verify(data)
    if args.output:
        publish(args.output, json_text(data))
    print(("实跑" if args.run else "离线核对") + "通过。公开树有 30 个固定保留区，OTA 树有 31 个。")
    print("两份树均有 8 个三参数 SMMU 节点。共有的 45 组映射与 60 个供电引用解析后一致。")
    print("仅对照静态样本，未验证完整固件、驱动或真机。")


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        ValueError,
        Problem,
        lzma.LZMAError,
        struct.error,
        http.client.HTTPException,
        subprocess.SubprocessError,
    ) as exc:
        sys.exit(str(exc))
