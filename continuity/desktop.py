"""Edit and save a real Python file in a virtual Wayland session after s2idle."""

import argparse
import tempfile
from pathlib import Path

from deploy import bundle
from deploy.common import file_sha, json_text, publish, read_json
from mobile import checks

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TRACKS = ("stable", "edge")
SCOPE = "arm64 QEMU, Linux s2idle, CPU rendering only"
BASELINE = ROOT / "comparison/results/comparison.json"


def terminal():
    packages = bundle.inventory("packages")
    (name,) = [n for n in packages if n.startswith("alacritty-")]
    return name, packages[name][1]


def selected_inputs(track):
    if track not in TRACKS:
        raise ValueError("Unknown track")
    packages = (
        read_json(ROOT / "comparison/inputs.json")["stable"]
        if track == "stable"
        else read_json(ROOT / "mobile/inputs.json")["omarchy"]
    )
    scripts = read_json(BASELINE)["archive"]["guest_sources"]
    name, digest = terminal()
    return {
        "extra/" + name: digest,
        "guest/combined.py": file_sha(HERE / "guest/edit.py"),
        "guest/work.vim": file_sha(HERE / "guest/work.vim"),
        "guest/lock_fixture.c": file_sha(ROOT / "touch/lock_fixture.c"),
        "guest/sleep_trial.py": file_sha(ROOT / "mobile/sleep_trial.py"),
        "boom/o3-drm-session": scripts["o3-drm-session"],
        "boom/build-rootfs-inner.sh": scripts["build-rootfs-inner.sh"],
        "omarchy.tar.gz": checks.CONFIG["omarchy"]["sha256"],
        **{
            "mobile/omarchy/" + name: digest
            for name, digest in packages.items()
            if name.startswith(("mesa-venus-", "vulkan-virtio-"))
        },
    }


def verify(report, track):
    # Reuse the desktop contract, with three wakes per editor and a fresh observer for each.
    wanted = checks.combined()
    del wanted["window"], wanted["panel_readable"]
    levels = {"mid": 2048, "max": 4095, "low": 128}
    modes = ("venus", "foot")
    cycle = wanted["cycles"]["mid"]
    wanted.update(
        cycles={
            case + "-" + level: dict(cycle, saved=n, restored=n)
            for case in modes
            for level, n in levels.items()
        },
        counter_delta={"success": 6, "fail": 0},
        observers={case: ["subscribed"] + ["locked", "unlocked"] * 3 for case in modes},
        checks=wanted["checks"] * 3,
        signals=wanted["signals"] * 3,
        protocol=wanted["protocol"] * 3,
        no_server_after_save=True,
    )

    def edited(digits, wakes):
        return {
            "editor_uid": 65534,
            "edits": digits,
            "visible_frames": len(digits),
            "wake_redraws": wakes,
            "same_editor": True,
            "same_window": True,
            "locked_edits_rejected": wakes * 2,
            "unsaved_until_exit": True,
            "staged": f"print(6*{digits[-1]})\n",
            "output": str(6 * digits[-1]),
            "exit": 0,
        }

    # Local Mesa on stable reports a different LLVM from the CPU behind Venus.
    local_renderer = read_json(BASELINE)["tracks"][track]["desktop"]["local"]["renderer"]
    wanted["terminals"] = {
        "default": {"renderer": checks.ZINK, "wayland": True, "attach_error": True, "exit": 1},
        "venus": dict(edited([0, 9, 1, 3, 5, 7], 3), renderer=checks.ZINK, wayland=True, attach_error=False),
        "foot": edited([7, 9, 1, 3, 5, 8], 3),
        "reopen": dict(edited([8], 0), renderer=local_renderer, wayland=True, attach_error=False),
    }
    checks.equal(
        "workbench",
        report,
        {"track": track, "scope": SCOPE, "inputs": selected_inputs(track), "session": wanted},
    )


def run(track, pool):
    from comparison import study

    study.artifacts(False)
    base = study.WORK / "results"
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=base, prefix="workbench-"))
    print("Run directory", folder, flush=True)
    sources = folder / "selected"
    study.release(sources)

    def add_workload(add):
        name, digest = terminal()
        add(pool / name, "extra/" + name, digest)
        add(HERE / "guest/edit.py", "guest/combined.py")
        add(HERE / "guest/work.vim", "guest/work.vim")

    result = study.desktop(folder / track, sources, track, False, harness=add_workload)
    manifest = read_json(folder / track / "manifest.json")["inputs"]
    inputs = {name: manifest[name] for name in selected_inputs(track)}
    report = {"track": track, "scope": SCOPE, "inputs": inputs, "session": result}
    verify(report, track)
    path = folder / ("desktop-" + track + ".json")
    publish(path, json_text(report))
    print("Verified", path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track", choices=TRACKS)
    parser.add_argument(
        "--pool", type=Path, help="Run one guest with the pinned Alacritty archive in this directory"
    )
    args = parser.parse_args()
    if args.pool is not None:
        if not args.track:
            parser.error("--pool needs --track")
        run(args.track, args.pool)
    else:
        for track in (args.track,) if args.track else TRACKS:
            verify(read_json(HERE / "evidence" / ("desktop-" + track + ".json")), track)
            print("Verified saved workbench", track)


if __name__ == "__main__":
    main()
