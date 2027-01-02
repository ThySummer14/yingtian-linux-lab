"""Test a local GNOME-only swap guard, separately from the upstream evidence."""
import argparse
import os
import subprocess
import sys
import tempfile
from itertools import product
from pathlib import Path

from deploy.common import Problem, file_sha, json_text, publish, read_json, require

from . import __main__ as original
from .replay import GNOME, HERE, lines, prepare, stroke

SAVED = HERE / "candidate.json"
DIFF = HERE / "gnome-window.diff"
DIFF_SHA = "62c1a84263f8ac986dc05c13102ced60b4e64a79f29eac45d56b4b2c499c7fae"
SWAPS = ("swap_90", "swap_270", "swap_late", "swap_cached")


def baseline():
    data = read_json(original.SAVED)
    original.verify(data)
    return data["results"]["gnome"]


def metadata():
    require(file_sha(DIFF) == DIFF_SHA, "待验证变体已改变。")
    return {
        "scope": "local-candidate-only",
        "hardware": False,
        "upstream": GNOME,
        "unmodified_report_sha256": file_sha(original.SAVED),
        "candidate_sha256": DIFF_SHA,
        "probe_sha256": file_sha(Path(__file__)),
    }


def verify(data):
    reference = baseline()
    wanted = {
        **metadata(),
        "changes": {
            name: {"before": reference[name], "after": reference["swap_off"]} for name in SWAPS
        },
        "unchanged": sorted(set(reference) - set(SWAPS)),
        "exact_swap_pairs": {"gnome_default_corrected": 32, "other_settings_identical": 256},
    }
    require(json_text(data) == json_text(wanted), "GNOME 变体或其他桌面的对照结果已变化。")


def replay(inputs):
    reference = baseline()
    result = {**metadata(), "changes": {}, "unchanged": []}
    with tempfile.TemporaryDirectory(prefix="gnome-guard-") as tmp:
        work = Path(tmp).resolve()
        env = dict(os.environ, TMPDIR=str(work), CLANG_MODULE_CACHE_PATH=str(work / "clang"))

        def run(*args, stdin=b""):
            return subprocess.run(
                args, cwd=work, env=env, check=True, timeout=45, input=stdin, stdout=subprocess.PIPE
            ).stdout

        src = prepare(work, inputs)["gnome"]
        hunk = DIFF.read_bytes().splitlines(keepends=True)[3:]
        before = b"".join(s[1:] for s in hunk if not s.startswith(b"+"))
        after = b"".join(s[1:] for s in hunk if not s.startswith(b"-"))
        require(before == lines(src, (569, 575)), "候选补丁不再匹配上游。")
        selected = lines(src, (242, 256), (552, 645), (2256, 2263), (2276, 2320))
        require(selected.count(before) == 1, "候选补丁位置不唯一。")
        for binary, body in (("original", selected), ("candidate", selected.replace(before, after))):
            (work / "consumer.inc").write_bytes(body)
            run("rustc", "--edition=2021", "main.rs", "-o", binary)
        run("clang", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I.", HERE / "mutter.c", "-lm", "-o", "mutter")
        shell = work / "rootfs/usr/bin/gnome-shell"
        choice = work / "rootfs/var/lib/localdesktop/desktop-shell"
        for path in (shell, choice):
            path.parent.mkdir(parents=True, exist_ok=True)

        def compare(args, desktop, tuning):
            choice.write_text("plasma" if desktop == "plasma" else "gnome\n")
            if desktop == "missing":
                shell.unlink(missing_ok=True)
            else:
                shell.touch()
            (work / "anland-tuning").write_text("" if tuning is None else f"prerotate={tuning}\n")
            points = stroke(*args[:2])
            vector = [*args, *(v for point in points for v in point)]
            outputs = [run("./" + binary, *map(str, vector)) for binary in ("original", "candidate")]
            rows = []
            for raw in outputs:
                geometry, _, packets = raw.partition(b"\n")
                row = list(map(int, geometry.split()))
                samples = run("./mutter", *map(str, row[3:5]), stdin=packets)
                rows.append(original.observe(row, samples, points))
            if rows[0] == rows[1]:
                require(outputs[0] == outputs[1], "几何或输入包出现非预期差异。")
            return rows

        for name, (args, desktop, tuning, *_) in original.CASES.items():
            old, new = compare(args, desktop, tuning)
            require(old == reference[name], "原版重放与保存结果不符。")
            if old != new:
                result["changes"][name] = {"before": old, "after": new}
            else:
                result["unchanged"].append(name)
        result["unchanged"].sort()

        # Include late hints. With prerotate=2 a stale 0 still needs the original swap guess.
        corrected = identical = 0
        hints = (0, 4, 3, 7)
        for desktop, mode in product(("gnome", "plasma", "missing"), (None, 0, 2)):
            for first, fresh, cached in product(hints, hints, (4, 7)):
                args = (*original.PORTRAIT, first, fresh, *original.LANDSCAPE, cached)
                old, new = compare(args, desktop, mode)
                if desktop == "gnome" and mode is None:
                    require(old[-1] == 1 and new == reference["swap_off"], "默认 GNOME 转屏未恢复正向。")
                    corrected += 1
                else:
                    require(old == new, "其他桌面或显式设置的行为变化。")
                    identical += 1
        result["exact_swap_pairs"] = {
            "gnome_default_corrected": corrected, "other_settings_identical": identical,
        }
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", type=Path)
    mode.add_argument("--run", type=Path, metavar="INPUTS")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if bool(args.run) != bool(args.output):
        parser.error("--run 和 --output 需要同时指定。")
    data = replay(args.run) if args.run else read_json(args.verify or SAVED)
    verify(data)
    if args.run:
        publish(args.output, json_text(data))
    print("本地候选版仅做离线验证。32 组 GNOME 交换恢复正向，另外 256 组保持一致。")


if __name__ == "__main__":
    try:
        main()
    except (Problem, OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
