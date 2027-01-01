#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the same matrix on extracted Java policy methods and compare with the full Gradle class trees."""
import argparse
import hashlib
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "experiments"))
from host import app_sources, checked, compile_classes, run, tool
from policy import block, java_policy
from sources import PINS

VENDOR = HERE / "vendor" / "jvm"
FILES = ("Gpu.java", "Device.java", "DeviceTier.java")
TIER = "f363fa7d5221926cbaaac290300f3f48ef45d904269e3948ab802edc17115490"
HASHES = {
    "base": ("0b88f97e3b3934fba09320f41d0a0921b7b5c0ecba11e58d7fc05e4a3f273fdf",
             "5063abffe4d7b99529a10278193db8318641077748fe4b54542e59cd71236a0f", TIER),
    "t15": ("f9458c453b3da757968a5dfa1efd70659687e33d80f3033e0c9b60a011d8acdd",
            "770c517649857580e0a0d3ac0d5c554378f5a10103efbbd296ac4ed46eade3e6", TIER),
}


def fixture(name):
    folder, package = app_sources(name)
    assert package == "dev.idroid.panel"
    raw = [(folder / f).read_bytes() for f in FILES]
    assert tuple(hashlib.sha256(x).hexdigest() for x in raw) == HASHES[name], name
    gpu, device, tier = (v.decode("utf-8") for v in raw)
    parts, _, _, has_reader = java_policy(gpu, device)
    assert has_reader == (name == "t15")
    for signature in (
        r"static boolean supportsRenderBoxGpu\(",
        r"static boolean preferTurnip\(File home, List<String>",
        r"static String driverStamp\(",
        r"private static boolean says\(",
        r"static boolean capsAutoRefreshTo60\(Device device,",
    ):
        parts.append(block(gpu, signature))
    parts.append("}\nfinal class DeviceTier {\n")
    for constant in ("LOW_RAM_BYTES", "LOW_SHORT_SIDE_PX"):
        matches = re.findall(r"^    static final (?:long|int) " + constant + r" = [^;\n]+;", tier, re.M)
        assert len(matches) == 1
        parts.append(matches[0] + "\n")
    parts.extend([block(tier, r"static boolean preferLightDisplay\("), "}\n"])
    pin = PINS[name]
    header = (
        "// SPDX-License-Identifier: GPL-3.0-or-later\n"
        "// Copyright (C) 2026 the iDroid authors. See vendor/README.md and phase2/LICENSE.\n"
        f"// Derived from {pin['repo']} at {pin['sha']} by replay_matrix.py on 2027-01-01.\n"
        "// Extracted method bodies, reduced declarations, no Android resources or host launch.\n"
        "package dev.idroid.panel;\nimport java.io.*;\n"
    )
    return header + "".join(parts)


def replay(name, source):
    with tempfile.TemporaryDirectory(prefix="idroid-") as tmp:
        work = Path(tmp)
        checked(compile_classes(work, [source, HERE / "DriverMatrix.java"]), name + " compile")
        result = run([tool("java"), "-ea", "-Xmx160m", "-Djava.io.tmpdir=" + tmp,
                      "-Duser.home=" + tmp, "-cp", tmp, "dev.idroid.panel.DriverMatrix", tmp, name], work)
        lines = checked(result, name + " test").splitlines()
    expected = (HERE / "reports" / f"matrix-{name}.csv").read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(expected) == 2881, (name, len(lines), len(expected))
    for number, (actual, saved) in enumerate(zip(lines, expected), 1):
        if actual != saved:
            raise AssertionError(f"{name} CSV line {number} differs from the Gradle result")
    print(f"{name} · {len(lines)-1:,} 组结果与完整应用类的输出逐行相同")


def main():
    parser = argparse.ArgumentParser(description="只编译和执行本地 Java 策略测试，不启动 Android。")
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--check-sources", action="store_true", help="核对已缓存的上游源码和仓内 Java 文件")
    flags.add_argument("--extract", action="store_true", help="维护用，从已核对的缓存重写仓内 Java 文件")
    args = parser.parse_args()
    if not __debug__:
        parser.error("需要普通 Python 模式，不能使用 -O。")
    if not tool("javac") or not tool("java"):
        parser.error("需要 JDK 21，请将 java 和 javac 加入 PATH。")
    for name in HASHES:
        path = VENDOR / name / "Gpu.java"
        if args.extract:
            text = fixture(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        elif args.check_sources:
            assert path.read_text(encoding="utf-8") == fixture(name), name
        replay(name, path)


if __name__ == "__main__":
    main()
