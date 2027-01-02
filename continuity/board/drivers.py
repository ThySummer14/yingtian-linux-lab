"""Check selected driver registrations, then run the actual OF width checks on the host."""

import hashlib
import lzma
import re
import subprocess
import tarfile
from collections import Counter

from deploy.common import file_sha, require

from .build import HERE

LINUX = "d11c81147c62c5e79497a5b21c53e157cc76ffca768b677f52d8433664896536"
SMMU = "drivers/iommu/arm/arm-smmu-v3/arm-smmu-v3.c"
GENERIC = {
    "psci": ("drivers/firmware/psci/psci.c", r'\.compatible\s*=\s*"@"[^\n]*\.data\s*=\s*psci_1_0_init'),
    "arch_timer": (
        "drivers/clocksource/arm_arch_timer.c",
        r'TIMER_OF_DECLARE\(\w+,\s*"@",\s*arch_timer_of_init\)',
    ),
    "gic": ("drivers/irqchip/irq-gic-v3.c", r'IRQCHIP_DECLARE\(\w+,\s*"@",\s*gic_of_init\)'),
    "smmu": (SMMU, r'\.compatible\s*=\s*"@"'),
}
VENDOR = {
    "serial1": "uart/xring_uart.c",
    "xr_clk": "clk/platform/xring_o3/clk-xring-cfg.c",
    "peri_rst": "reset/xr_o3_reset.c",
    "ufs": "ufs/xring-ufs/ufs-xring.c",
    "usb": "usb/xr-usb-core.c",
    "dw_spi15": "spi/spi-xr-mmio.c",
    "xring_dpu": "display/dpu/dpu_drv.c",
    "xring_dsi_display": "display/dpu/dsi/dsi_display.c",
    "smmu": "xr_mem/smmu_o3/xring_smmuv3.c",
    "touch": "xiaomi-modules/touch_driver/q81a/nt36xxx.c",
}


def line(text, pos):
    return 1 + text.count("\n", 0, pos)


def of_match(key, source, driver):
    """Require the device ID to be inside the table referenced by the specified driver."""
    for table in re.finditer(r"struct of_device_id\s+(\w+)\[\]\s*=\s*\{(.*?)\n\};", source, re.S):
        item = re.search(r'\.compatible\s*=\s*"' + re.escape(key) + '"', table[2])
        if not item:
            continue
        use = re.search(r"\.of_match_table\s*=\s*(?:of_match_ptr\()?" + table[1] + r"\b", driver)
        if use:
            return {
                "id_table": table[1],
                "id_line": line(source, table.start(2) + item.start()),
                "consumer_line": line(driver, use.start()),
            }
    require(False, "没有找到对应的匹配表和使用者。")


def linux_files(archive_path, compatible):
    require(file_sha(archive_path) == LINUX, "需要 kernel/inputs.json 固定的 Linux 6.18.71 源码包。")
    names = {value.encode(): key for key, value in compatible.items()}
    literal = re.compile(b'"(' + b"|".join(map(re.escape, names)) + b')"')
    counts = Counter()
    selected = {}
    scanned = 0
    with lzma.open(archive_path) as raw, tarfile.open(fileobj=raw, mode="r|", bufsize=512 * 1024) as archive:
        for member in archive:
            archive.members.clear()  # Only read regular files, never resolve links or extract the tree.
            path = member.name.removeprefix("linux-6.18.71/")
            if not member.isfile() or not path.endswith((".c", ".h")):
                continue
            if not path.startswith(("drivers/", "arch/arm64/", "include/")):
                continue
            scanned += 1
            data = archive.extractfile(member).read()
            counts.update(names[match[1]] for match in literal.finditer(data))
            if any(path == item[0] for item in GENERIC.values()):
                selected[path] = data.decode("utf-8")
    rows = {}
    for key, (path, pattern) in GENERIC.items():
        text = selected[path]
        match = re.search(pattern.replace("@", re.escape(compatible[key])), text)
        require(match, "未找到通用内核的对应注册点。")
        rows[key] = {"path": path, "line": line(text, match.start())}
    rows["smmu"].update(of_match(compatible["smmu"], selected[SMMU], selected[SMMU]))
    return {
        "files": scanned,
        "literal_hits": {k: counts[k] for k in compatible},
        "selected_registrations": rows,
    }, selected[SMMU]


def vendor_files(work, compatible):
    rows = {}
    for key, name in VENDOR.items():
        path = name if key == "touch" else "xring-modules/drivers/" + name
        ids = (
            "xring-modules/drivers/display/dpu/dksm/dpu_dts_desc.c"
            if key in ("xring_dpu", "xring_dsi_display")
            else path
        )
        source = (work / ids).read_text()
        rows[key] = {
            "source": ids,
            "consumer": path,
            **of_match(compatible[key], source, (work / path).read_text()),
        }
    return rows, (work / rows["smmu"]["source"]).read_text()


def probe(work, source, vendor, width):
    expected = (
        "4c66166f045d3103d8a0247fba7e0a1fa1c6b0e06ac482195706bf74ba0b54a0"
        if vendor
        else "81495a2bfa040f8097379cae84922528f0fb23f236f2b2b3f666247594526d63"
    )
    require(hashlib.sha256(source.encode()).hexdigest() == expected, "拒绝编译未知的驱动片段。")
    require(width == 3, "当前探针只覆盖固定的 O3 声明。")
    dt = source.index("static int arm_smmu_device_dt_probe(")
    xlate = source.index("static int arm_smmu_of_xlate(")
    if vendor:
        xlate = source.rindex("#if ", 0, xlate)
    parts = [source[pos : source.index("\n}", pos) + 2] for pos in (dt, xlate)]
    (work / "selected.h").write_text("\n".join(parts) + "\n")
    exe = work / ("o3" if vendor else "linux")
    subprocess.run(
        [
            "clang",
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-DQ81A_WIDTH=" + str(width),
            "-I",
            work,
            HERE / "probe.c",
            "-o",
            exe,
        ],
        timeout=30,
        check=True,
    )
    out = subprocess.run([exe], capture_output=True, check=True, timeout=5, text=True).stdout
    accepted = width if vendor else 1
    cases = [f"{n} ok {n}" if n == accepted else f"{n} EINVAL 0" for n in (1, width)]
    require(out.splitlines() == cases, "SMMU 参数个数对照与预期不符。")
    rows = {}
    for row in out.splitlines():
        n, result, count = row.split()
        rows[n] = {"dt_probe": result, "arguments_copied_to_stub": int(count)}
    return {"dt_line": line(source, dt), "xlate_line": line(source, xlate), "cases": rows}


def compare(work, linux, board):
    compatible = board["compatible"]
    widths = board["smmu"]["cell_counts"]
    require(widths == {"3": 8}, "O3 的 SMMU 提供者声明有变化。")
    width = int(next(iter(widths)))
    kernel, reference = linux_files(linux, compatible)
    vendor, o3 = vendor_files(work, compatible)
    return {
        "linux": kernel,
        "micode": vendor,
        "smmu_controls": {
            "linux": probe(work, reference, False, width),
            "micode": probe(work, o3, True, width),
        },
    }
