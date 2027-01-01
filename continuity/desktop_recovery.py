"""Drop a synthetic guest's Venus service while Vim has unsaved edits."""

import argparse
import tempfile
from pathlib import Path

from continuity.desktop import HERE, SCOPE, TRACKS, selected_inputs
from deploy import bundle
from deploy.common import file_sha, json_text, publish, read_json
from mobile import checks

PAYLOAD = {
    "combined.py": "recovery.py",
    "edit.py": "edit.py",
    "work.vim": "work.vim",
    "recovery.vim": "recovery.vim",
}


def extra_packages():
    for name, (_, digest, _) in bundle.inventory("packages").items():
        if name.startswith(("alacritty-", "tmux-", "libutempter-")):
            yield name, digest


def inputs(track):
    items = selected_inputs(track)
    items.update({"extra/" + name: digest for name, digest in extra_packages()})
    items.update({"guest/" + key: file_sha(HERE / "guest" / name) for key, name in PAYLOAD.items()})
    return items


def verify(report, track):
    def trial(case):
        swap = case in ("ordinary", "swap", "preserve")
        fast = case == "swap"
        disk = "print(6*5)" if case == "saved" else "print(6*0)"
        row = {
            "policy": {
                "swapfile": swap,
                "updatecount": 1 if fast else 200 if swap else 0,
                "updatetime_ms": 250 if fast else 4000,
            },
            "disk_before": disk,
            "disk_after": disk,
            "draft": {"modified": True, "line": "print(6*7)"},
            "swap_before": swap,
            "swap_after": swap,
            "closed_by_lab": False,
            "exit": -6,
            "renderer": checks.ZINK,
            "editor_running": case == "tmux",
            "proxy_stopped": True,
        }
        if swap:
            row.update(
                prior_snapshot={"exit": 1, "code": None, "missing_block": True}
                if case == "ordinary"
                else {"exit": 0, "code": "print(6*7)", "missing_block": False},
                recovery={"exit": 0, "code": "print(6*7)", "missing_block": False},
                original_unchanged=True,
                output="42",
            )
        if case == "tmux":
            row.update(same_editor=True, foot_exit=0, continued="print(6*8)", output="48")
        return row

    ref = checks.combined()
    cases = ("volatile", "saved", "ordinary", "preserve", "swap", "tmux")
    expected = {
        "desktops": ref["desktops"],
        "cases": {mode: trial(mode) for mode in cases},
        "checks": ref["checks"][:2],
        "signals": ["true", "false"],
        "protocol": ref["protocol"][:2],
        "observers": {"reattached": ["subscribed", "locked", "unlocked"]},
        "wake": ref["cycles"]["mid"],
    }
    checks.equal(
        "recovery", report, {"track": track, "scope": SCOPE, "inputs": inputs(track), "session": expected}
    )


def run(track, pool):
    from comparison import study

    study.artifacts(False)
    base = study.WORK / "results"
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=base, prefix="workbench-recovery-"))
    print("Run directory", folder, flush=True)
    sources = folder / "selected"
    study.release(sources)

    def add_recovery(add):
        for name, digest in extra_packages():
            add(pool / name, "extra/" + name, digest)
        for key, name in PAYLOAD.items():
            add(HERE / "guest" / name, "guest/" + key)

    result = study.desktop(folder / track, sources, track, False, harness=add_recovery)
    manifest = read_json(folder / track / "manifest.json")["inputs"]
    report = {
        "track": track,
        "scope": SCOPE,
        "session": result,
        "inputs": {k: manifest[k] for k in inputs(track)},
    }
    verify(report, track)
    path = folder / ("desktop-recovery-" + track + ".json")
    publish(path, json_text(report))
    print("Verified", path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track", choices=TRACKS)
    parser.add_argument("--pool", type=Path, help="Run with pinned Alacritty, tmux and libutempter archives")
    args = parser.parse_args()
    if args.pool is not None:
        if not args.track:
            parser.error("--pool needs --track")
        run(args.track, args.pool)
    else:
        for track in (args.track,) if args.track else TRACKS:
            verify(read_json(HERE / "evidence" / ("desktop-recovery-" + track + ".json")), track)
            print("Verified saved recovery", track)


if __name__ == "__main__":
    main()
