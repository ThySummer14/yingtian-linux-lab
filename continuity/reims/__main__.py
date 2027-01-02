"""Offline by default. A live run starts a temporary ARM64 emulator for each configuration."""

import argparse
import json
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

from continuity.avd import check_arguments, check_info, pages_for
from continuity.graphics.checks import PROFILES
from deploy.common import Problem, json_text, publish, read_json, require
from deploy.lab.android import ephemeral_target, system_image

from . import checks, composition
from .build import HERE, LIB, ROOT, build

SAVED = HERE.parent / "evidence/reims.json"
REMOTE = "/data/local/tmp/yingtian-reims"


def exercise(vm, work, driver, image, compose=False):
    pages = 16384 if image else 4096
    with system_image(vm, image), vm.session(driver=driver, ram_mib=8192) as (call, info):
        target, guard, _ = ephemeral_target(call)
        check_info(info, pages)
        guard()
        data = json.loads(target.query("cmd gpu vkjson"))
        devices = data["devices"]
        require(
            len(devices) == 1 and vm.backend_matches(driver, devices[0]["properties"]["deviceName"]),
            "unexpected emulator Vulkan device",
        )
        guard()
        call(["shell", "mkdir " + REMOTE])
        for name in ("gpud-test", "check", LIB):
            guard()
            call(["push", str(work / name), f"{REMOTE}/{name}"])

        if compose:
            cases = composition.exercise(call, guard, work, REMOTE, driver, pages)
            return {"page_bytes": pages, "renderer": driver, "cases": cases}

        cases = {}
        modes = ("compact",) if driver == "swiftshader" else ("compact", "double", "small", "corrupt")
        for mode in modes:
            guard()
            option = "" if mode == "double" else mode
            command = f"cd {REMOTE} && env LD_LIBRARY_PATH=$PWD timeout 40 ./check {option}"
            outcome = call(["shell", command], limit=55, must=False)
            guard()
            cases[mode] = checks.result("swiftshader" if driver == "swiftshader" else mode, *outcome)
            print(driver, pages, mode, "verified", flush=True)
        return {"page_bytes": pages, "renderer": driver, "cases": cases}


def run(args):
    require(__debug__, "phase2 requires assertions")
    sys.path.insert(0, str(ROOT / "idroid/phase2"))
    import android_vm as vm

    folder = ROOT / ".work/results"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="reims-", dir=folder) as temp:
        work = Path(temp)
        digests = checks.source_digests()
        errors = build(args.sources, args.headers, args.apk, args.ndk, work, composition=args.compose)
        suite = composition if args.compose else checks
        report = suite.metadata(errors, digests)
        images = [None, args.image_16k] if args.image_16k else [None]
        report["runs"] = [
            exercise(vm, work, driver, image, args.compose) for image in images for driver in PROFILES
        ]
        suite.verify(report, pages_for(args))
        if args.output:
            publish(args.output, json_text(report))
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, help="directory with pinned gsi.tgz")
    parser.add_argument("--headers", type=Path, help="directory with pinned Reims and iDroid source archives")
    parser.add_argument("--apk", type=Path, help="official iDroid v0.15.2 APK as library source only")
    parser.add_argument("--ndk", type=Path, default=ROOT / "idroid/.work/phase2/tools/android-ndk-r30")
    parser.add_argument("--image-16k", type=Path, help="also test Android 37.2 google_apis_ps16k rev 8")
    parser.add_argument("--output", type=Path, help="write a new normalized JSON file after a live run")
    parser.add_argument("--verify", type=Path, help="verify a local result instead of the published one")
    parser.add_argument("--only-4k", action="store_true", help="check a 4 KiB-only report")
    parser.add_argument(
        "--compose", action="store_true", help="exercise original Metal shaders and Android display delivery"
    )
    args = parser.parse_args()
    check_arguments(parser, args)
    if len({bool(args.sources), bool(args.headers), bool(args.apk)}) != 1:
        parser.error("--sources, --headers and --apk must be used together")
    if args.sources:
        result = run(args)
    else:
        result = read_json(args.verify or (composition.SAVED if args.compose else SAVED))
        (composition if args.compose else checks).verify(result, pages_for(args))
    print("live" if args.sources else "offline", len(result["runs"]), "AVD configurations checked")
    if args.compose:
        print("Synthetic Metal, IOSurface, Reader and AHB checked without a guest OS or tablet.")
    print("Adapted ARM64 Reims lab. Host and lavapipe readbacks match. SwiftShader refused before HELLO.")


if __name__ == "__main__":
    try:
        main()
    except (
        Problem,
        OSError,
        subprocess.CalledProcessError,
        tarfile.TarError,
        zipfile.BadZipFile,
        ValueError,
    ) as exc:
        sys.exit(str(exc))
