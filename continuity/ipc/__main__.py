"""Compare the same synthetic Android display sequence across a process boundary."""

import argparse
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

from continuity.avd import check_arguments, fingerprint, pages_for
from continuity.window import __main__ as window
from deploy.common import Problem, file_sha, json_text, publish, read_json, require

from . import build, live

SAVED = build.HERE / "observed.json"
INPUTS = (*build.APP, "wire.hpp", "render.cpp", "host.inc", "viewer.inc", "build.py", "live.py", "__main__.py")


def metadata():
    parent = window.metadata()
    for column in ("control_steps", "control_callback_seconds", "control_producer"):
        del parent[column]
    return {
        **parent,
        "scope": "Two processes of a private Android test app. Synthetic frames, no Apple guest or tablet.",
        "ipc_sources_sha256": fingerprint(build.HERE, INPUTS),
        "api": "ASurfaceTransaction_setBufferWithRelease",
        "link": "app-private Binder bootstrap, two SOCK_SEQPACKET pairs",
        "release_wait": "send callback fd, confirm producer receipt, wait on local fd",
        "turn_control": "pause producer, resend release 1 while holding 2, rotate, resume",
        "counters": live.COUNTERS,
    }


def verify(data, pages=(4096, 16384)):
    expected = [(page, driver) for page in pages for driver in live.DRIVERS]
    require(
        isinstance(data, dict) and isinstance(data.get("runs"), list) and len(data["runs"]) == len(expected),
        "Missing cross-process trials",
    )
    runs = []
    for entry, (page, driver) in zip(data["runs"], expected):
        require(isinstance(entry, dict) and isinstance(entry.get("cases"), dict), "Missing case list")
        cases = {}
        for size, route, mode in live.trials():
            name = f"{size}/{route}/{mode}"
            case = entry["cases"].get(name)
            live.check_case(case, size, route, mode)
            cases[name] = case
        runs.append({"page_bytes": page, "renderer": driver, "cases": cases})
    require(
        file_sha(window.VM_FILE) == window.VM and json_text(data) == json_text({**metadata(), "runs": runs}),
        "Changed cross-process evidence or inputs",
    )


def compare(baseline, observed):
    """Match route, API and orientation. Retry counts may differ between runs."""
    require(
        baseline["window_sources_sha256"] == observed["window_sources_sha256"]
        and baseline["apk_sha256"] == observed["apk_sha256"],
        "IPC and single-process inputs differ",
    )
    indexed = {(run["page_bytes"], run["renderer"]): run["cases"] for run in baseline["runs"]}
    for run in observed["runs"]:
        reference = indexed.get((run["page_bytes"], run["renderer"]), {})
        for key, case in run["cases"].items():
            before = reference.get(key.replace("/", "/ndk/", 1))
            require(before and len(before) == len(case["rows"]), "Missing equivalent single-process frame")
            for a, b in zip(before, case["rows"]):
                left, right = a.split(","), b.split(",")
                require(left[:6] + left[8:] == right[:6] + right[8:], "Different frame, signal or border")


def run(args):
    require(__debug__ and file_sha(window.VM_FILE) == window.VM, "Expected guarded emulator launcher")
    sys.path.insert(0, str(window.VM_FILE.parent))
    import android_vm as vm

    folder = window.ROOT / ".work/results"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ipc-", dir=folder) as tmp:
        data = metadata()
        app = build.build(args.sources, args.headers, args.apk, args.ndk.resolve(), Path(tmp))
        images = [None, args.image_16k] if args.image_16k else [None]
        data["runs"] = [live.exercise(vm, app, driver, image) for image in images for driver in live.DRIVERS]
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, help="pinned gsi.tgz directory")
    parser.add_argument("--headers", type=Path, help="pinned Reims and iDroid source directory")
    parser.add_argument("--apk", type=Path, help="v0.15.2 library input only")
    parser.add_argument("--ndk", type=Path, default=window.ROOT / "idroid/.work/phase2/tools/android-ndk-r30")
    parser.add_argument("--image-16k", type=Path, help="also run the pinned 16 KiB AVD")
    parser.add_argument("--output", type=Path, help="write new normalized results")
    parser.add_argument("--verify", type=Path, help="verify saved results")
    parser.add_argument("--only-4k", action="store_true", help="verify only the 4 KiB environments")
    args = parser.parse_args()
    check_arguments(parser, args)
    if len({bool(args.sources), bool(args.headers), bool(args.apk)}) != 1:
        parser.error("--sources, --headers and --apk must be used together")
    if args.output:
        require(not args.output.exists() and not args.output.is_symlink(), "Output already exists")
    reference = read_json(window.SAVED)
    window.verify(reference)
    data = run(args) if args.sources else read_json(args.verify or SAVED)
    verify(data, pages_for(args))
    compare(reference, data)
    if args.output:
        publish(args.output, json_text(data))
    cases = [v["counts"] for group in data["runs"] for v in group["cases"].values()]
    totals = dict(zip(live.COUNTERS, map(sum, zip(*cases))))
    print(
        ("实跑" if args.sources else "离线核对") + f"通过。{len(cases)} 组跨进程测试，"
        f"{totals['release_fences']} 帧及回收信号，{totals['stale_acks']} 次重复旧通知。"
    )
    print("单进程和双进程的窗口内容、边框与回收数一致。没有测试平板或启动 Apple 系统。")


if __name__ == "__main__":
    try:
        main()
    except (
        Problem,
        OSError,
        subprocess.SubprocessError,
        tarfile.TarError,
        zipfile.BadZipFile,
        ValueError,
    ) as exc:
        sys.exit(str(exc))
