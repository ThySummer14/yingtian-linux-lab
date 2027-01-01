"""Offline by default. The live experiment can only target its own temporary emulator."""

import argparse
import sys
import tarfile
import tempfile
from pathlib import Path

from continuity.avd import check_arguments, check_info, pages_for
from deploy.common import Problem, json_text, publish, read_json, require
from deploy.lab.android import ephemeral_target, system_image

from . import checks, scenes
from .build import GSI, HERE, METAL, NDK_REV, ROOT, build

SAVED = HERE.parent / "evidence/graphics.json"
REMOTE = "/data/local/tmp/yingtian-hxnu"


def fixtures(work):
    module, vertex, fragment, card = [
        (work / (name + ".spv")).read_bytes()
        for name in ("probe.comp", "panel.vert", "panel.frag", "card.frag")
    ]
    for name in [*checks.WORDS, *checks.CONTROLS]:
        kind = checks.CONTROLS[name][0] if name in checks.CONTROLS else name
        if kind == "basic":
            data, counts = scenes.batch(module, name if name != "basic" else "clean")
        elif kind == "layers":
            data, counts = scenes.layers(vertex, card, name == "discard")
        elif kind == "tiles":
            data, counts = scenes.tiles(vertex, fragment, name == "stale")
        else:
            ((width, height),) = [(w, h) for key, w, h in checks.FRAMES if key == name]
            data, counts = scenes.panel(vertex, fragment, width, height)
        require(counts == checks.WORDS[kind], "incomplete test fixture")
        (work / (name + ".arv")).write_bytes(data)


def exercise(vm, work, driver, image):
    pages = 16384 if image else 4096
    with system_image(vm, image), vm.session(driver=driver, ram_mib=8192) as (call, info):
        _, guard, _ = ephemeral_target(call)
        check_info(info, pages)

        def matches(label):
            return vm.backend_matches(driver, label)

        def invoke(command):
            guard()
            result = call(["shell", f"cd {REMOTE} && timeout 40 {command}"], limit=55, must=False)
            guard()
            return result

        guard()
        call(["shell", "mkdir " + REMOTE])
        for name in ("stock", *checks.ENGINES, *sorted(path.name for path in work.glob("*.arv"))):
            guard()
            call(["push", str(work / name), f"{REMOTE}/{name}"])

        tried = []
        for prefix, sizes in [("", (384, 256, 192)), ("env DARWIN_VULKAN_REGION_MB=32 ", (32,))]:
            result = invoke(prefix + "./stock --try basic.arv")
            tried += checks.stock(*result, sizes, matches)

        buffer_report = checks.buffers(*invoke("./arcturus buffers"))
        engines = {}
        for engine in checks.ENGINES:
            engines[engine] = {}
            for mode in checks.MODES:
                reports = {}
                for case in (*checks.WORDS, *checks.CONTROLS):
                    action = "panel" if mode == "paired" and case in ("landscape", "portrait") else mode
                    result = invoke(f"./{engine} {action} {case}.arv")
                    reports[case] = checks.replay(case, mode, *result, matches)
                engines[engine][mode] = reports
                print(
                    driver,
                    pages,
                    engine,
                    mode,
                    f"{len(checks.WORDS)} positive batches, {len(checks.CONTROLS)} controls",
                    flush=True,
                )
        return {
            "renderer": driver,
            "page_bytes": pages,
            "stock_rejected_mb": tried,
            "buffers": buffer_report,
            "engines": engines,
        }


def run(args):
    require(__debug__, "phase2 requires assertions")
    sys.path.insert(0, str(ROOT / "idroid/phase2"))
    import android_vm as vm

    folder = ROOT / ".work/results"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hxnu-", dir=folder) as temp:
        work = Path(temp)
        digests = checks.source_digests()
        build(args.sources, args.ndk, work)
        fixtures(work)
        images = [None, args.image_16k] if args.image_16k else [None]
        runs = [exercise(vm, work, profile, image) for image in images for profile in checks.PROFILES]
        report = {
            "schema": 2,
            "sources_sha256": digests,
            "ndk": NDK_REV,
            "api": "37.2",
            "abi": "arm64-v8a",
            "device": "avd",
            "gsi": GSI["commit"],
            "metal": METAL["commit"],
            "runs": runs,
        }
        checks.verify(report, pages_for(args))
        if args.output:
            publish(args.output, json_text(report))
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, help="rebuild and run from local gsi.tgz and metal.tgz")
    parser.add_argument("--ndk", type=Path, default=ROOT / "idroid/.work/phase2/tools/android-ndk-r30")
    parser.add_argument("--image-16k", type=Path, help="also exercise Android 37.2 google_apis_ps16k rev 8")
    parser.add_argument("--output", type=Path, help="new normalized JSON file after a live run")
    parser.add_argument("--verify", type=Path, help="check a local result instead of the published one")
    parser.add_argument(
        "--only-4k", action="store_true", help="verify an explicit report from a 4 KiB-only run"
    )
    args = parser.parse_args()
    check_arguments(parser, args)
    if args.sources:
        result = run(args)
    else:
        result = read_json(args.verify or SAVED)
        checks.verify(result, pages_for(args))
    print("live" if args.sources else "offline", len(result["runs"]), "AVD configurations checked")
    print("stock --try blocked before drawing. Lab-only single process and copied-memory replay verified.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, Problem, tarfile.TarError) as exc:
        sys.exit(str(exc))
