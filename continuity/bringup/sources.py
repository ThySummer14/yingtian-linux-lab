"""Translate a pinned, declarative subset of MiCode's DDK descriptions into Linux Kbuild input."""

import ast
import hashlib
import re
from pathlib import Path

from deploy.common import regular, require


HERE = Path(__file__).resolve().parent
INPUTS = "c6b859c843af199385e44943eae107ea2ba8f38d15ae29b09ddee8227ad7bd29"
SERIAL = ("uart", "hwspinlock", "doze", "timestamp", "securelib", "vote_mng")
TARGETS = SERIAL + ("pm_comm", "reset", "clk")
CONFIG_DIR = "xring-configs/6.18/"
DRIVERS = "xring-modules/drivers/"
PRODUCT = CONFIG_DIR + "o3_yingtian/"
BASE = CONFIG_DIR + "o3_udp/"
INCLUDES = (
    "include",
    "include/soc/xring",
    "include/soc/xring/securelib",
    "include/dt-bindings/xring/platform-specific",
    "include/dt-bindings/xring/common/smc_id",
    "include/dt-bindings/xring/common/tsens",
    "include/dt-bindings/xring/platform-specific/tsens",
    "include/dt-bindings/xring/common/mntn",
    "include/dt-bindings/xring/platform-specific/mntn",
    "include/dt-bindings/xring/common/archit",
    "include/dt-bindings/xring/common/clk/include/xring_o3",
    "include/dt-bindings/xring/common/pmu/include/xring_o3",
    "include/dt-bindings/xring/common/ddr/include/xring_o3",
    "include/dt-bindings/xring",
    "drivers/clk/platform/xring_o3",
    "drivers/clk",
    "drivers/clk/dvfs",
    "drivers/clk/debug",
)


def load(root):
    root = root.resolve(strict=True)
    names = (HERE / "sources.txt").read_text().splitlines()
    require(names == sorted(set(names)), "MiCode 清单重复或乱序。")
    files = {}
    digest = hashlib.sha256()
    for name in names:
        src = root / name
        require(
            not Path(name).is_absolute() and ".." not in Path(name).parts and src.resolve() == src,
            "来源路径异常。",
        )
        require(regular(src) and src.stat().st_size <= 2**20, "缺少固定版文件 " + name)
        data = src.read_bytes()
        digest.update((hashlib.sha256(data).hexdigest() + "  " + name + "\n").encode())
        files[name] = data
    require(digest.hexdigest() == INPUTS, "源文件或配置偏离 MiCode 固定版本。")
    return files


def settings(files):
    # Follow the yingtian product's O3 base, then its overlay and the UART's own defconfig.
    settings = {}
    for name in (BASE + "ddk.defconfig", PRODUCT + "ddk.defconfig", DRIVERS + "uart/defconfig"):
        for line in files[name].decode().splitlines():
            disabled = re.fullmatch(r"# (CONFIG_XRING_\w+) is not set", line)
            enabled = re.fullmatch(r"(CONFIG_XRING_\w+)=(y|m|n|\d+)", line)
            if disabled:
                settings.pop(disabled[1], None)
            elif enabled:
                key, value = enabled.groups()
                if value == "n":
                    settings.pop(key, None)
                else:
                    settings[key] = value
    return settings


def directory(driver):
    return "secure/securelib" if driver == "securelib" else "drivers/" + driver


def modules(files, driver, flags):
    """Read lists and bool conditions only. No calls in BUILD.ddk are evaluated."""
    prefix = "xring-modules/" + directory(driver) + "/"
    ast_file = ast.parse(files[prefix + "BUILD.ddk"].decode())
    targets = {}
    for node in ast_file.body:
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        if getattr(node.value.func, "id", None) != "xring_ddk_module":
            continue
        args = {item.arg: item.value for item in node.value.keywords}
        name = ast.literal_eval(args["name"])
        srcs = args["srcs"]
        if isinstance(srcs, ast.Call):
            require(
                driver in ("uart", "hwspinlock", "timestamp", "securelib", "vote_mng", "pm_comm")
                and getattr(srcs.func, "id", None) == "glob"
                and len(srcs.args) == 1
                and not srcs.keywords
                and ast.literal_eval(srcs.args[0]) in (["*.c"], ["*.c", "*.h"]),
                "不识别的 DDK 文件选择器。",
            )
            chosen = [
                p[len(prefix) :] for p in files if p.startswith(prefix) and Path(p).parent == Path(prefix)
            ]
        else:
            chosen = ast.literal_eval(srcs)
        if "conditional_srcs" in args:
            for option, values in ast.literal_eval(args["conditional_srcs"]).items():
                require(set(values) == {True}, "不识别的 DDK 条件。")
                if option in flags:
                    chosen.extend(values[True])
        units = [s for s in chosen if s.endswith(".c")]
        require(units and len(units) == len(set(units)) and name not in targets, "编译单元缺失或重复。")
        for unit in units:
            require(
                re.fullmatch(r"[\w/-]+\.c", unit) and not unit.startswith("/") and prefix + unit in files,
                "缺少原始编译单元。",
            )
        targets[name] = units
    return targets


def root_build(drivers):
    return ("obj-m := " + " ".join(directory(d) + "/" for d in drivers) + "\n").encode()


def stage(files):
    flags = settings(files)
    groups = {driver: modules(files, driver, flags) for driver in TARGETS}
    products = {name for mapping in groups.values() for name in mapping}
    boot = files[BASE + "modules/vendor_boot.base.kolist"].decode().splitlines()
    require(all(name + ".ko" in boot for name in products), "与 O3 启动模块清单不符。")
    # Preserve vendor includes and the mappings of the common and O3 headers.
    vendor = {}
    for name, buf in files.items():
        if not name.endswith((".c", ".h")):
            continue
        if name.startswith("platform/O3/"):
            rel = name[len("platform/O3/") :]
            alias = "common/" if rel.startswith("common/") else "platform-specific/"
            name = "include/dt-bindings/xring/" + alias + rel.removeprefix("common/")
        else:
            name = name.removeprefix("xring-modules/")
        require(name not in vendor, "头文件映射冲突。")
        vendor[name] = buf
    consumed = set(
        re.findall(r"\bCONFIG_XRING_[A-Z0-9_]+\b", b"\n".join(vendor.values()).decode(errors="replace"))
    )
    consumed.update(
        re.findall(
            r"CONFIG_XRING_[A-Z0-9_]+",
            b"\n".join(
                data
                for name, data in files.items()
                if name.endswith("BUILD.ddk") or name.endswith("uart/defconfig")
            ).decode(),
        )
    )
    enabled = {key: flags[key] for key in sorted(flags.keys() & consumed)}
    lines = ["ccflags-y += -I$(srctree) -I$(src)"] + [
        "ccflags-y += -I$(src)/../../" + name for name in INCLUDES
    ]
    for key, value in enabled.items():
        if value == "m":
            key += "_MODULE"
        lines.append("ccflags-y += -D" + key + "=" + ("1" if value in ("y", "m") else value))
    for driver, mapping in groups.items():
        build = list(lines)
        for mod, units in mapping.items():
            build.append("obj-m += " + mod + ".o")
            if units != [mod + ".c"]:
                build.append(mod + "-y := " + " ".join(s[:-2] + ".o" for s in units))
        vendor[directory(driver) + "/Kbuild"] = ("\n".join(build) + "\n").encode()
    vendor["Kbuild"] = root_build(TARGETS)
    return vendor, {"groups": groups, "enabled": enabled, "inputs": len(files)}
