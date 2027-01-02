"""Read the three already pinned compiler outputs, not arbitrary device memory or firmware."""

import struct
from collections import Counter

from deploy.common import require

MODEL = "XiaoMi Xring_o3 Q81A PAD"
COMPATIBLE = "XiaoMi,Xring_o3-q81a-pad"
TOUCH = "xiaomi-touch-yingtian"


def nodes(data):
    """Walk dtc v17 structure tokens once, preserving raw cells, string lists and empty properties."""
    magic, size, pos, strings, reserve, version, _, _, length, block = struct.unpack_from(">10I", data)
    require((magic, size, version) == (0xD00DFEED, len(data), 17), "设备树头不匹配。")
    require(struct.unpack_from(">QQ", data, reserve) == (0, 0), "需要额外处理独立保留表。")
    names = data[strings : strings + length]
    result, stack = {}, []
    end = pos + block
    while pos < end:
        (tag,) = struct.unpack_from(">I", data, pos)
        pos += 4
        if tag == 1:
            stop = data.index(b"\0", pos, end)
            name = data[pos:stop].decode()
            path = (stack[-1].rstrip("/") if stack else "") + "/" + name
            require(path not in result, "设备树路径重复。")
            result[path] = {}
            stack.append(path)
            pos = (stop + 4) & ~3
        elif tag == 2:
            stack.pop()
        elif tag == 3:
            count, offset = struct.unpack_from(">II", data, pos)
            pos += 8
            key = names[offset : names.index(b"\0", offset)].decode()
            props = result[stack[-1]]
            require(key not in props and pos + count <= end, "属性重复或越界。")
            props[key] = data[pos : pos + count]
            pos = (pos + count + 3) & ~3
        elif tag == 9:
            require(not stack and pos == end, "设备树未闭合。")
            return result
        else:
            require(tag == 4, "设备树标记异常。")
    require(False, "设备树缺少终止标记。")


def string(props, key):
    raw = props[key]
    require(raw.endswith(b"\0") and raw.count(b"\0") == 1, "需要单个字符串属性。")
    return raw[:-1].decode()


def cells(props, key):
    return [v for (v,) in struct.iter_unpack(">I", props[key])]


def regions(props):
    return [{"start": hex(a), "size": hex(s)} for a, s in struct.iter_unpack(">QQ", props["reg"])]


def available(props):
    return props.get("status", b"okay\0") in (b"okay\0", b"ok\0")


def matching(tree, name):
    return [path for path, p in tree.items() if name.encode() in p.get("compatible", b"").split(b"\0")]


def identity(tree):
    return {
        "model": string(tree["/"], "model"),
        "compatible": string(tree["/"], "compatible"),
        "touch_names": sorted(string(p, "touch,name") for p in tree.values() if "touch,name" in p),
    }


def q81a(tree):
    if not {"model", "compatible"} <= tree.get("/", {}).keys():
        return False
    markers = matching(tree, TOUCH)
    return (
        identity(tree) == {"model": MODEL, "compatible": COMPATIBLE, "touch_names": [TOUCH]}
        and len(markers) == 1
        and available(tree[markers[0]])
        and tree[markers[0]].get("touch,name") == TOUCH.encode() + b"\0"
    )


def reserved(tree):
    container = tree["/reserved-memory"]
    for parent in (tree["/"], container, tree["/soc"]):
        require(cells(parent, "#address-cells") == cells(parent, "#size-cells") == [2], "地址宽度不一致。")
    require(container["ranges"] == tree["/soc"]["ranges"] == b"", "总线地址需要单独转换。")
    rows = {}
    for name, p in tree.items():
        if name.startswith("/reserved-memory/") and name.count("/") == 2:
            row = {"no_map": "no-map" in p, "disabled": not available(p)}
            if "reg" in p:
                row["regions"] = regions(p)
            elif "size" in p:
                row["dynamic_size_cells"] = cells(p, "size")
            rows[name.split("/")[-1]] = row
    return rows


def memory(banks, rows, old, reference):
    """Count fixed ranges separately. Dynamic sizes do not identify locations."""
    require(banks, "缺少内存区间。")
    ram = [(int(b["start"], 16), int(b["size"], 16)) for b in banks]
    reserve = [
        (key, int(b["start"], 16), int(b["size"], 16))
        for key, row in rows.items()
        for b in row.get("regions", [])
    ]
    for positions in (ram, [(a, n) for _, a, n in reserve]):
        spans = sorted(positions)
        require(
            all(n > 0 for _, n in spans) and all(a + n <= b for (a, n), (b, _) in zip(spans, spans[1:])),
            "内存区间为空或重叠。",
        )
    require(
        all(any(b <= a and a + n <= b + size for b, size in ram) for _, a, n in reserve),
        "有固定保留区落在静态 RAM 之外。",
    )
    require(
        rows.keys() <= old.keys() and all(old[k] == row for k, row in rows.items()),
        "公开树和 OTA 摘要的共有保留项不一致。",
    )
    return {
        "banks": banks,
        "total_bytes": sum(n for _, n in ram),
        "span_bytes": max(a + n for a, n in ram) - min(a for a, _ in ram),
        "reserved_nodes": len(rows),
        "fixed_ranges": len(reserve),
        "fixed_no_map": sum(rows[k]["no_map"] for k, _, _ in reserve),
        "dynamic_nodes": sum("dynamic_size_cells" in r for r in rows.values()),
        "unsized_nodes": sorted(
            k for k, r in rows.items() if "regions" not in r and "dynamic_size_cells" not in r
        ),
        "o1_entry_overlaps": [k for k, a, n in reserve if a <= reference < a + n],
        "ota_only": {k: old[k] for k in sorted(old.keys() - rows.keys())},
    }


def resolve(tree, handles, props, key, count_key):
    values = cells(props, key)
    uses = []
    while values:
        require(values[0] in handles, "未找到被引用的节点。")
        node = handles[values[0]]
        require(available(tree[node]), "引用了未启用的提供节点。")
        (width,) = cells(tree[node], count_key)
        require(len(values) >= width + 1, "供应节点描述不完整。")
        uses.append((node, width))
        values = values[width + 1 :]
    return uses


def iommu_consumers(tree, ids, smmus):
    """Inspect all references. A status inherited from a disabled bus excludes its children."""
    active = 0
    used_extra = 0
    disabled = 0
    for node, props in tree.items():
        if "iommus" not in props:
            continue
        ((target, width),) = resolve(tree, ids, props, "iommus", "#iommu-cells")
        require(target in smmus and width == 3, "来源中的映射参数格式改变。")
        while node != "/" and available(tree[node]):
            node = node.rsplit("/", 1)[0] or "/"
        if node != "/" or not available(tree["/"]):
            disabled += 1
            continue
        active += 1
        used_extra += any(cells(props, "iommus")[2:])
    return {"active_by_status": active, "inactive": disabled, "active_with_nonzero_extra": used_extra}


def analyze(tree, comparison):
    require(q81a(tree), "机型、兼容字符串和触控标记未共同指向 Q81A。")
    old = comparison["devices"]["yingtian"]
    symbols = tree["/__symbols__"]
    handles = {p["phandle"]: path for path, p in tree.items() if "phandle" in p}
    require(len(handles) == sum("phandle" in p for p in tree.values()), "重复的设备树引用。")
    ids = {struct.unpack(">I", key)[0]: value for key, value in handles.items()}

    def path(key):
        return string(symbols, key)

    def props(key):
        return tree[path(key)]

    cpus = [n for n in tree if n.startswith("/cpus/cpu@")]
    clusters = {}
    for n, p in tree.items():
        if n.startswith("/cpus/cpu-map/") and "cpu" in p:
            clusters.setdefault(n.split("/")[3], []).append(handles[p["cpu"]])
    require(sorted(sum(clusters.values(), [])) == sorted(cpus), "CPU 拓扑没有覆盖全部 CPU。")
    require(all(string(tree[n], "enable-method") == "psci" for n in cpus), "CPU 启动方法与预期不同。")
    irq = cells(tree["/timer"], "interrupts")
    require(
        irq[::3] == [1] * 4 and handles[tree["/timer"]["interrupt-parent"]] == path("gic"),
        "定时器的中断拓扑与预期不同。",
    )
    smmus = matching(tree, "arm,smmu-v3")
    check = {
        "model": string(tree["/"], "model"),
        "psci_method": string(tree["/psci"], "method"),
        "cpu_reg": [hex(int.from_bytes(tree[n]["reg"], "big")) for n in cpus],
        "cluster_counts": list(map(len, clusters.values())),
        "timer_ppi": irq[1::3],
        "memory": regions(props("xring_o3_memory")),
        "smmu_v3_nodes": len(smmus),
        "touch_bus": cells(props("dw_spi15"), "bus-num")[0],
        "gpu_irq_names": [string(props("gpu0"), "interrupt-names")],
        "gpu_spi": cells(props("gpu0"), "interrupts")[1::3],
    }
    for role, label in (
        ("gic", "gic"),
        ("ufs", "ufs"),
        ("dwc3", "dwc3"),
        ("gpu", "gpu0"),
        ("dpu", "xring_dpu"),
    ):
        check[role] = regions(props(label))
    require(all(old[k] == value for k, value in check.items()), "公开源码与独立记录的选定属性出现差异。")
    layout = memory(
        check["memory"], reserved(tree), old["reservations"], int(comparison["violin_documented_entry"], 16)
    )

    devices = {
        label: path(label)
        for label in (
            "gic",
            "arch_timer",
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
    }
    devices.update(psci="/psci", touch=path("dw_spi15") + "/novatek@0")
    require(all(available(tree[node]) for node in devices.values()), "某个选定节点未启用。")
    compat = {role: string(tree[node], "compatible") for role, node in devices.items()}
    require(string(tree["/aliases"], "serial1") == path("serial1"), "serial1 别名不一致。")
    deps = {}
    for role, prop, width, provider in (
        ("serial1", "clocks", "#clock-cells", "xr_clk"),
        ("serial1", "resets", "#reset-cells", "peri_rst"),
        ("ufs", "clocks", "#clock-cells", "xr_clk"),
    ):
        links = resolve(tree, ids, props(role), prop, width)
        require(links and all(n == path(provider) for n, _ in links), "时钟或复位依赖改变。")
        deps[role + "_" + prop] = len(links)
    consumers = {}
    for label in ("ufs", "gpu0", "dwc3", "xring_dpu"):
        ((target, width),) = resolve(tree, ids, props(label), "iommus", "#iommu-cells")
        require(target in smmus, "选定设备的内存映射提供者不符。")
        consumers[label] = {"provider": target.rsplit("/", 1)[1].split("@")[0], "cells": width}
    widths = [cells(tree[n], "#iommu-cells")[0] for n in smmus]
    require(all(available(tree[n]) for n in smmus), "有 SMMU 节点未启用。")
    compat["smmu"] = string(tree[smmus[0]], "compatible")
    return {
        "ota_matching_fields": sorted(check),
        "memory": layout,
        "clusters": check["cluster_counts"],
        "psci": check["psci_method"],
        "timer_ppi": check["timer_ppi"],
        "compatible": compat,
        "dependencies": deps,
        "touch_bus": check["touch_bus"],
        "stdout_path": "stdout-path" in tree["/chosen"] or "linux,stdout-path" in tree["/chosen"],
        "smmu": {
            "consumers": consumers,
            "cell_counts": dict(Counter(map(str, widths))),
            "references": iommu_consumers(tree, ids, smmus),
        },
    }
