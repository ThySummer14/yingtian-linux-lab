"""Run the synthetic Milin-to-Portal input prototype. No device or desktop is opened."""

import argparse
import hashlib
import io
import json
import os
import subprocess
import tarfile
import tempfile
from pathlib import Path

from continuity.milin_wire import verify as wire
from continuity.portal import __main__ as portal

HERE = Path(__file__).resolve().parent
DECODE = {
    "old": [(639, 668), (707, 715)],
    "new": [(823, 910), (952, 960)],
}
RESETS = """
no_pressure no_tilt no_distance wrong_tool wrong_device missing_tilt nan outside
pressure_range tilt_range distance_range unknown_button time_reversed tip_outside_proximity
touch_between_axes disconnect tool_only missing_axes missing_frame rotation unknown_source
unstamped_rotation resize second_tool duplicate_touch orphan_move unknown_touch_action
unframed_touch portal_scroll wrong_tag_scroll portal_stop wrong_tag_stop
""".split()
POINTS = [(3, 13), (3, 3), (10, 3), (12, 5), (12, 7), (10, 9), (3, 9)]
BUTTONS = [0, 8, 24, 16, 0, 0, 0]


def grid(path):
    """Trace the observed integer points on a 16x16 logical grid, without using GPU pixels."""
    rows = [["."] * 16 for _ in range(16)]
    for (x, y), (u, v) in zip(path, path[1:]):
        length = max(abs(u - x), abs(v - y))
        for step in range(length + 1):
            rows[round(y + (v - y) * step / length)][round(x + (u - x) * step / length)] = "#"
    return ["".join(row) for row in rows]


def parse(raw):
    records = iter(raw.decode("ascii").splitlines())
    trials = []
    for turn, transform in enumerate((0, 3, 0, 1)):
        points = []
        for index, ((x, y), buttons) in enumerate(zip(POINTS, BUTTONS), 1):
            row = next(records, "").split()
            wire.require(
                row[:1] == ["P"] and list(map(int, row[1:])) == [turn, x, y, index, buttons],
                "Point, pressure or buttons changed",
            )
            points.append(tuple(map(int, row[2:4])))
        wire.require(next(records, "") == f"S {turn} {transform} 11 4 6 3", "Incomplete stroke")
        trials.append({"hint_degrees": turn * 90, "portal_transform": transform, "points": points})
        if not turn:
            for name in RESETS:
                wire.require(next(records, "") == "R " + name, "Missing reset " + name)
            wire.require(next(records, "") == "NO_GEOMETRY 2", "Geometry gate changed")
    wire.require(not list(records), "Extra output")
    return {
        "directions": [
            {"hint_degrees": r["hint_degrees"], "portal_transform": r["portal_transform"]} for r in trials
        ],
        "logical_xy": [list(point) for point in trials[0]["points"]],
        "grid": grid(trials[0]["points"]),
        "pressure_eighths": list(range(1, 8)),
        "portal_button_masks": BUTTONS,
        "each_direction": {
            "source_samples": 12,
            "axis_events": 11,
            "tip_edges": 4,
            "button_edges": 6,
            "touch_frames_including_cancel": 3,
        },
        "terminal_resets": RESETS,
        "rejected_geometry": 2,
    }


def prepare(work, args):
    wire.prepare(work, args.sdk, args.upstream, args.release)
    context, sep, _ = (wire.HERE / "relay.c").read_bytes().partition(b"static unsigned checked,")
    wire.require(sep and b'#include "transport.inc"' in context, "Missing transport context")
    (work / "context.inc").write_bytes(context)
    archive, prefix, _ = wire.ROLES["consumer"]
    base = prefix + "android_consumer/app/src/main/"
    java = base + "java/com/anland/consumer/"
    with tarfile.open(fileobj=io.BytesIO(wire.pinned(args.release / archive, archive))) as t:
        (work / "TabletInput.java").write_bytes(wire.member(t, java + "TabletInput.java"))
        convert = wire.lines(wire.member(t, java + "MainActivity.java"), (3665, 3675))
        (work / "Trace.java").write_bytes(
            (HERE / "Trace.java").read_bytes().replace(b"// COORDINATES", convert)
        )
        native = wire.member(t, base + "jni/native_consumer.c")
        (work / "senders.inc").write_bytes(wire.lines(native, (192, 198), (1735, 1760), (1837, 1907)))


def replay(work, args):
    data = portal.sources(args.inputs)
    prepare(work, args)
    env = dict(os.environ, TMPDIR=str(work), CLANG_MODULE_CACHE_PATH=str(work / "clang"))

    def run(*command, stdin=b""):
        return subprocess.run(
            command, cwd=work, env=env, check=True, timeout=60, input=stdin, stdout=subprocess.PIPE
        ).stdout

    run(
        "javac",
        "-J-XX:-UsePerfData",
        "-J-Xmx128m",
        "-proc:none",
        "-encoding",
        "UTF-8",
        "-d",
        ".",
        "Trace.java",
        "TabletInput.java",
    )
    trace = run("java", "-XX:-UsePerfData", "-Xmx64m", "-classpath", ".", "com.anland.consumer.Trace")
    wire.require(len(trace.splitlines()) == 48, "Incomplete Android fixture")
    include = ["-I.", "-Iproducer/common", "-Iproducer/libdisplay_producer"]
    run("clang", "-std=c11", *include, "-c", HERE / "native.c", "-o", "native.o")
    (work / "encode.rs").write_bytes((HERE / "encode.rs").read_bytes())
    signatures = {}
    for tag, (revision, _) in portal.PORTAL.items():
        prefix = tag + "/"
        cpp = data[prefix + portal.CPP]
        for name in ("wire", "size", "pen", "detach", "decode"):
            spans = DECODE[tag] if name == "decode" else portal.SPANS[tag][name]
            (work / (name + ".inc")).write_bytes(wire.lines(cpp, *spans))
        for path in (portal.RUST, portal.PEN):
            (work / Path(path).name).write_bytes(data[prefix + path])
        run(
            "rustc",
            "--edition=2021",
            "--crate-type=staticlib",
            "-Cpanic=abort",
            "-Ccodegen-units=1",
            "encode.rs",
            "-o",
            "libencode.a",
        )
        run(
            "clang++",
            "-std=c++20",
            *include,
            HERE / "check.cpp",
            "native.o",
            "libencode.a",
            "-o",
            "check",
        )
        captured = run("./check", stdin=trace)
        observed = parse(captured)
        signatures[revision] = hashlib.sha256(captured).hexdigest()
    wire.require(len(set(signatures.values())) == 1, "Portal results differ")
    return {
        "scope": "synthetic-signal-recorder",
        "hardware": False,
        "installed": False,
        "portal_trace_sha256": signatures,
        "per_revision": observed,
        "release": "MilinOS v1.0",
        "milin_sha256": wire.PINS,
        "portal_sha256": {k: v for k, v in portal.PINS.items() if k.split("/")[0] in portal.PORTAL},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("inputs", "sdk", "upstream", "release"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="pen-") as directory:
        result = replay(Path(directory).resolve(), args)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
