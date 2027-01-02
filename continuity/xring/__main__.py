"""Audit UniXNU-XRING records, replay the original probe and compile two host interfaces."""

import argparse
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

from continuity.avd import fingerprint
from continuity.uefi.__main__ import FIRMWARE
from deploy.common import Problem, json_text, publish, read_json, require

from . import firmware, inputs, interfaces

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SAVED = HERE / "observed.json"
PROGRAMS = (
    "__main__.py",
    "firmware.py",
    "inputs.py",
    "interfaces.py",
    "roundtrip.c",
    "suite.zig",
    "../uefi/__main__.py",
)

# These digests bind the three independent observations. They exclude timings and paths.
OBSERVATIONS = {
    "catalog": "596a0173daa4d757e69056458357ae08f17a247c78c8d3084fdf100f9f71c82f",
    "firmware": "d1e658c72e2333db0230b0861de845f746c6c8b6990472a2bccfe582cb02b256",
    "interfaces": "283ce700f192358f20f6e5f95f65878bf1897b523c43691edc872e5ceab586f8",
}


def metadata():
    return {"sources_sha256": fingerprint(HERE, PROGRAMS), "revisions": inputs.REVISIONS}


def check(name, result):
    digest = hashlib.sha256(json_text(result).encode()).hexdigest()
    require(digest == OBSERVATIONS[name], f"{name} 与独立复跑记录不一致。")


def verify(record):
    require(isinstance(record, dict), "缺少 UniXNU-XRING 记录。")
    for name in OBSERVATIONS:
        check(name, record.get(name))
    require(
        record["catalog"]["2A_probe"] == record["firmware"]["images"]["probe"],
        "本地编译的 EFI 探针对不上原始版本。",
    )
    current = {k: v for k, v in record.items() if k not in OBSERVATIONS}
    require(json_text(current) == json_text(metadata()), "来源、输入版本或实验范围有变化。")


def run(args):
    source = (args.inputs or ROOT / ".work/xring").resolve()
    qemu = (args.qemu_root or ROOT / ".work/tools/runtime").resolve()
    bios = (args.firmware or ROOT / ".work/uefi" / FIRMWARE).resolve()
    catalog = inputs.catalog(source / "xring")
    check("catalog", catalog)
    with tempfile.TemporaryDirectory(prefix="yingtian-xring-") as tmp:
        folder = Path(tmp)
        host, guest = folder / "host", folder / "guest"
        host.mkdir()
        guest.mkdir()
        return {
            **metadata(),
            "catalog": catalog,
            "interfaces": interfaces.run(host, source),
            "firmware": firmware.run(guest, source, qemu, bios, args.compare_menu),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="build and exercise the Mac and QEMU fixtures")
    mode.add_argument("--verify", type=Path, help="verify a previous run against the pinned observations")
    mode.add_argument("--audit", type=Path, help="read only the 172ccb2 UniXNU-XRING source tree")
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--qemu-root", type=Path)
    parser.add_argument("--firmware", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--compare-menu", action="store_true", help="also replay with the default EDK II wait"
    )
    args = parser.parse_args()
    if not args.run and any((args.inputs, args.qemu_root, args.firmware, args.compare_menu, args.output)):
        parser.error("build inputs, comparison and output require --run")
    if args.output:
        require(not args.output.is_symlink() and not args.output.exists(), "请选择新的输出文件名。")
    if args.audit:
        check("catalog", inputs.catalog(args.audit))
        print("已核对 237 份阶段文件和 1 份 EFI 记录。上游 63 个阶段目录中，2M、2N、2O 未写入索引。")
        return
    record = run(args) if args.run else read_json(args.verify or SAVED)
    verify(record)
    if args.output:
        publish(args.output, json_text(record))
    print(("实跑" if args.run else "离线核对") + "通过。4 次 QEMU 启动、32 次 EFI 诊断、12 次配置表还原。")
    print("两套 Mac SDK 的用户态接口实验通过。未编译或启动 XNU，未接入平板。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, Problem, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
