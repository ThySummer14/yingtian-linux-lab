"""Cross-check the compiled serial1 alias, provider IDs and the selected O3 provider tables."""

import hashlib
import re

from continuity.board import build, tree
from deploy.common import require

from .sources import DRIVERS


def number(header, name):
    matches = re.findall(r"^#define\s+" + name + r"[ \t]+(\d+)[ \t]*$", header, re.M)
    require(len(matches) == 1, "需要唯一的 O3 设备树编号。")
    return int(matches[0])


def serial(dtb, files):
    require(hashlib.sha256(dtb).hexdigest() == build.TREES["pad-merged"], "需要公开版 Q81A 合并树。")
    nodes = tree.nodes(dtb)
    require(tree.q81a(nodes), "板型不匹配。")
    path = tree.string(nodes["/aliases"], "serial1")
    props = nodes[path]
    require(tree.available(props) and tree.string(props, "compatible") == "xring,dw-apb-uart", "串口不符。")
    handles = {tree.cells(v, "phandle")[0]: p for p, v in nodes.items() if "phandle" in v}
    ids = {}
    for key, cells, label in (("clocks", "#clock-cells", "xr_clk"), ("resets", "#reset-cells", "peri_rst")):
        links = tree.resolve(nodes, handles, props, key, cells)
        target = tree.string(nodes["/__symbols__"], label)
        require(links and all(n == target and width == 1 for n, width in links), "提供节点或参数数量不符。")
        ids[key] = tree.cells(props, key)[1::2]
    clock = files["xring-modules/include/dt-bindings/xring/xr-o3-clock.h"].decode()
    reset = files["platform/O3/xr_reset_resource.h"].decode()
    symbols = ["XR_PCLK_UART5_ABRG_MST", "XR_CLK_UART5"]
    rst = "XR_PERI_RST_UART5"
    require(ids["clocks"] == [number(clock, k) for k in symbols], "时钟编号或顺序有变化。")
    require(ids["resets"] == [number(reset, rst)], "复位编号有变化。")
    clock_source = files[DRIVERS + "clk/platform/xring_o3/clk-xring-cfg.c"].decode()
    reset_source = files[DRIVERS + "reset/xr_o3_reset.c"].decode()
    pattern = r'g_hws\[(XR_\w+)\]\s*=\s*devm_xr_clk_hw_\w+\(dev,\s*"(\w+)",\s*"(\w+)"'
    entries = re.findall(pattern, clock_source)
    rows = {key: (name, parent) for key, name, parent in entries}
    require(all(k in rows for k in symbols) and "[" + rst + "]" in reset_source, "缺少 O3 提供节点的实现。")
    parents = {name: parent for _, name, parent in entries}
    chain = [rows[symbols[0]][0]]
    while chain[-1] in parents:
        following = parents[chain[-1]]
        require(following not in chain, "时钟依赖形成环。")
        chain.append(following)
    require(chain[1] == rows[symbols[1]][0] and chain[-1] == "clkin_sys", "时钟来源不明。")
    uart = files[DRIVERS + "uart/xring_uart.c"].decode()
    require(
        'of_alias_get_id(pdev->dev.of_node, "serial")' in uart
        and re.search(r"if \(line == 1\) \{\s*sys_state_doz2nor_vote\(VOTER_DOZAP_UART6\);", uart)
        and "hwspin_lock_request_specific(AP_LPIS_SPIN_LOCK_ID_1_1)" in uart,
        "串口号或硬件锁调用有变化。",
    )
    return {
        "device_tree_path": path,
        "alias": "serial1",
        "clock_names": props["clock-names"].decode().rstrip("\0").split("\0"),
        "clock_frequency": tree.cells(props, "clock-frequency")[0],
        "clock_ids": dict(zip(symbols, ids["clocks"])),
        "reset_ids": {rst: ids["resets"][0]},
        "provider_chain": chain,
        "driver_line": 1,
        "doze_vote_label": "VOTER_DOZAP_UART6",
        "hardware_lock": "AP_LPIS_SPIN_LOCK_ID_1_1",
        "requested_dma": {d: "uart-" + d + "-dma-enable" in props for d in ("rx", "tx")},
        "chosen_stdout_set": "stdout-path" in nodes.get("/chosen", {}),
    }
