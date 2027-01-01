"""Check the read-only feature probe in new Android emulators. No device selector."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from continuity import vulkan
from continuity.avd import check_info
from continuity.graphics.build import NDK_REV, ROOT
from continuity.graphics.checks import PROFILES
from deploy.common import Problem, file_sha, json_text, publish, read_json, require
from deploy.lab.android import ephemeral_target, system_image

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "probe.cpp"
SAVED = HERE.parent / "evidence/features.json"
REMOTE = "/data/local/tmp/yingtian-features"


def expected(driver):
    capable = driver != "swiftshader"
    return {
        "shaderInt8": {"core12": capable, "single": capable, "KHR": True if capable else None},
        "shaderDrawParameters": {"core11": capable, "single": capable},
        "bresenhamLines": {"core14": None, "single": None, "KHR": True if capable else None, "EXT": True},
    }


def observations(data, key):
    """Flat comparison for the three pinned AVD vkjson reports only."""
    if isinstance(data, dict):
        for name, value in data.items():
            if name == key:
                require(value in (0, 1), "ambiguous feature entry")
                yield bool(value)
            else:
                yield from observations(value, key)


def probe_output(raw, device, page, driver):
    host, gpu = [json.loads(line) for line in raw.splitlines()]
    require(
        host["kind"] == "host" and host["page_size"] == page and host["device_count"] == 1,
        "unexpected page size or device count",
    )
    require(
        gpu["kind"] == "gpu"
        and gpu["index"] == 0
        and all(gpu[key] == device["properties"][key] for key in ("vendorID", "apiVersion", "driverVersion")),
        "different AVD device or driver",
    )
    wanted = expected(driver)
    readings = {key: gpu[key] for key in wanted}
    require(json_text(readings) == json_text(wanted), "unexpected direct readings, review AVD capabilities")
    for key, values in readings.items():
        active = {flag for flag in values.values() if flag is not None}
        require(
            len(active) == 1 and set(observations(device, key)) == active, "AVD vkjson and direct probe differ"
        )
    return {"renderer": driver, "page_bytes": page, "readings": readings}


def floor_sample(result):
    return {
        "observed": len(result["observed"]),
        **{key: result[key] for key in ("below", "relaxed", "unknown", "conflict")},
    }


def floor_reference(driver):
    limited = driver == "swiftshader"
    return {
        "observed": 72 if limited else 82,
        "unknown": [],
        "conflict": [],
        "relaxed": ["shaderOutputLayer"] if limited else [],
        "below": [
            "maxComputeWorkGroupInvocations",
            "maxComputeWorkGroupSize[0]",
            "maxComputeWorkGroupSize[1]",
            "shaderDrawParameters",
            "shaderImageGatherExtended",
            "shaderInt16",
            "shaderInt64",
            "shaderInt8",
            "shaderOutputLayer",
            "tessellationShader",
        ]
        if limited
        else [],
    }


def exercise(vm, exe, driver, image):
    page = 16384 if image else 4096
    with system_image(vm, image), vm.session(driver=driver, ram_mib=8192) as (call, info):
        target, guard, _ = ephemeral_target(call)
        check_info(info, page)
        guard()
        (device,) = json.loads(target.query("cmd gpu vkjson"))["devices"]
        require(vm.backend_matches(driver, device["properties"]["deviceName"]), "unexpected renderer")

        def guest(info):
            guard()
            require(info["emulator"] is True and info["abi"] == "arm64-v8a", "expected a disposable guest")

        (floor,) = vulkan.from_target(target, guest)
        guard()
        call(["push", str(exe), REMOTE])
        guard()
        _, raw = call(["shell", "timeout 20 " + REMOTE], limit=30)
        guard()
        row = probe_output(raw, device, page, driver)
        row["floor"] = floor_sample(floor)
        print(driver, page, "direct feature queries match the emulator report", flush=True)
        return row


def verify(report):
    expected_rows = [
        {"renderer": d, "page_bytes": p, "readings": expected(d), "floor": floor_reference(d)}
        for p in (4096, 16384)
        for d in PROFILES
    ]
    require(
        json_text(report)
        == json_text(
            {
                "schema": 2,
                "vkjson_sha256": file_sha(Path(vulkan.__file__)),
                "ndk": NDK_REV,
                "probe_sha256": file_sha(SOURCE),
                "scope": "arm64-v8a AVD 37.2",
                "runs": expected_rows,
            }
        ),
        "incomplete feature probe observations",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-16k", type=Path, help="run the full AVD matrix, including this 16 KiB image")
    parser.add_argument("--ndk", type=Path, default=ROOT / "idroid/.work/phase2/tools/android-ndk-r30")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.image_16k:
        if args.output:
            parser.error("--output requires a live run")
        verify(read_json(SAVED))
        print("offline: direct feature queries checked for six AVD configurations")
        return
    require(__debug__, "phase2 requires assertions")
    sys.path.insert(0, str(ROOT / "idroid/phase2"))
    import android_vm as vm

    ndk = args.ndk.resolve()
    require(
        "Pkg.Revision = " + NDK_REV in (ndk / "source.properties").read_text().splitlines(), "expected NDK r30"
    )
    folder = ROOT / ".work/results"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="features-", dir=folder) as scratch:
        binary = Path(scratch) / "probe"
        digest = file_sha(SOURCE)
        parser_digest = file_sha(Path(vulkan.__file__))
        subprocess.run(
            [
                ndk / "toolchains/llvm/prebuilt/darwin-x86_64/bin/clang++",
                "--target=aarch64-linux-android30",
                "-std=c++17",
                "-static-libstdc++",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                SOURCE,
                "-o",
                binary,
                "-lvulkan",
            ],
            cwd=scratch,
            check=True,
            timeout=90,
            env={"PATH": os.environ["PATH"], "TMPDIR": scratch, "LC_ALL": "C"},
        )
        runs = [exercise(vm, binary, d, image) for image in (None, args.image_16k) for d in PROFILES]
        report = {
            "schema": 2,
            "vkjson_sha256": parser_digest,
            "ndk": NDK_REV,
            "probe_sha256": digest,
            "scope": "arm64-v8a AVD 37.2",
            "runs": runs,
        }
        verify(report)
        if args.output:
            publish(args.output, json_text(report))


if __name__ == "__main__":
    try:
        main()
    except (Problem, OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
