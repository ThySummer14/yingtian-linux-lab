"""Verify the saved MilinConsole comparison offline or rebuild from pinned local inputs."""

import argparse
import re
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

from deploy.common import Problem, json_text, publish, read_json, require

from .build import DEX, audit, digest

SAVED = Path(__file__).with_name("observed.json")
REFERENCE = "d0e02a403fe6a49e4eef2cac43cf08b63c44cceac3575c75c0558753f0d003df"
TOOLS = SAVED.parents[2] / "idroid/.work/phase2/tools"


def verify(report):
    saved = read_json(SAVED)
    require(digest(json_text(saved).encode()) == REFERENCE, "The bundled comparison changed")
    require(isinstance(report, dict), "Expected a console comparison record")
    versions = report.get("javac")
    require(
        isinstance(versions, list)
        and len(versions) == 2
        and versions[0] == "javac 17.0.2"
        and isinstance(versions[1], str)
        and re.fullmatch(r"javac 21(?:\.\d+){1,3}", versions[1]),
        "Unexpected compiler versions",
    )
    # Allow a JDK 21 maintenance update only when it produced the same DEX and resources.
    require(
        json_text(report) == json_text(dict(saved, javac=versions))
        and saved["runs"]["match"]["dex_sha256"] == saved["official_entries"]["classes.dex"] == DEX,
        "Comparison changed, review the input files and all three toolchains",
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--inputs", type=Path, help="rebuild from five local, hash-checked files")
    mode.add_argument("--verify", type=Path, help="check a saved record without running build tools")
    parser.add_argument("--sdk", type=Path, default=TOOLS / "android")
    parser.add_argument("--jdk21", type=Path, default=TOOLS / "jdk21")
    parser.add_argument("--jdk17", type=Path, help="OpenJDK 17.0.2 home directory")
    parser.add_argument("--output", type=Path, help="save a new JSON record after a successful rebuild")
    args = parser.parse_args(argv)
    if args.inputs and not args.jdk17:
        parser.error("--inputs requires --jdk17")
    if args.output and not args.inputs:
        parser.error("--output requires --inputs")
    if args.inputs:
        data = audit(args.inputs, args.sdk, args.jdk17, args.jdk21)
    else:
        data = read_json(args.verify or SAVED)
    verify(data)
    if args.output:
        publish(args.output, json_text(data))
    print("重新编译核对完成" if args.inputs else "本地实验记录核对完成，未重新编译或验证 APK 签名")
    print("1.0.1 控制台中 10 个条目可按字节复现，源码包不含发布清单 milin-release.json。")


if __name__ == "__main__":
    try:
        main()
    except (
        Problem,
        OSError,
        ValueError,
        subprocess.SubprocessError,
        tarfile.TarError,
        zipfile.BadZipFile,
    ) as e:
        sys.exit(str(e))
