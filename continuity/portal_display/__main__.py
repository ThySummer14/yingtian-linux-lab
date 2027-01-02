"""Replay two pinned Aquamarine receivers over a synthetic MilinOS file pool."""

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
SPANS = {
    "old": {"buffer": (306, 316), "attach": (561, 571), "render": (762, 802)},
    "new": {"buffer": (454, 464), "attach": (733, 743), "render": (1008, 1048)},
}
LAYOUTS = [(7, 61, 17, 256), (8, 17, 61, 256), (9, 1021, 5, 4096)]
MANIFEST = """source unknown_layout unknown_alpha unknown_color zero_slots excess_slots same_backing
fd_metadata private_count private_tail offset modifier hdr rgbx shape width_range pitch short
missing_row_padding transparent""".split()
COMPLETION = """slot_range invalid_index fallback stale_generation reselect skip skip_with_fence
queued_status no_fence late_epoch changed_slot lost_signal duplicate_signal disconnect foreign_fence
duplicate unknown_status extra_fence no_draw shrunk alpha_changed""".split()


def parse(trace, sizes):
    wire.require(sizes == [[8192, 5120], [16384, 16384], [20480, 32768]], "unexpected Rust size control")
    expected = [f"B {layout[0]} {max(limits)}" for layout, limits in zip(LAYOUTS, sizes)]
    expected += ["C 0 -1", "C 1 -1"]
    sessions = []
    frames = 0
    for n in (1, 2, 8):
        for epoch, _, _, _ in LAYOUTS:
            slots = list(reversed(range(n))) * 2
            sessions.append([epoch, n, slots])
            frames += len(slots)
            expected.extend(f"A {epoch} {n} {k} {slot}" for k, slot in enumerate(slots, 1))
    expected.extend("M " + name for name in MANIFEST)
    expected.extend("F " + name for name in COMPLETION)
    checks = len(sessions) + len(MANIFEST) + len(COMPLETION) + 2
    expected.append(f"FD 256 {checks} 0")
    wire.require(trace == ("\n".join(expected) + "\n").encode("ascii"), "incomplete display replay")
    return {
        "trace_sha256": hashlib.sha256(trace).hexdigest(),
        "frames_read_back": frames,
        "session_columns": ["generation", "slot_count", "selected_slots"],
        "sessions": sessions,
        "direct_no_fd_status_and_milin_result": [[0, -1], [1, -1]],
        "rejected_manifests": MANIFEST,
        "rejected_completions": COMPLETION,
        "fd_sets": {"first": 0, "last": 255, "compared": checks, "different": 0},
    }


def prepare(work, args):
    data = portal.sources(args.inputs)
    wire.prepare(work, args.sdk, args.upstream, args.release)
    context, sep, _ = (wire.HERE / "relay.c").read_bytes().partition(b"static unsigned checked,")
    wire.require(
        sep and context.count(b"} display_ctx;") == 1 and b'#include "transport.inc"' in context,
        "unexpected Milin context",
    )
    (work / "context.inc").write_bytes(
        context.replace(b"} display_ctx;", b"uint32_t *shm_ptr; int buf_ready_efd; } display_ctx;")
    )
    for role, path, name, span in (
        ("producer", "anland_format.h", "format", (14, 35)),
        ("consumer", "libdisplay_consumer/display_consumer.c", "select", (398, 414)),
    ):
        archive, prefix, _ = wire.ROLES[role]
        with tarfile.open(fileobj=io.BytesIO(wire.pinned(args.release / archive, archive))) as source:
            (work / (name + ".inc")).write_bytes(wire.lines(wire.member(source, prefix + path), span))
    for tag, spans in SPANS.items():
        dest = work / tag
        dest.mkdir()
        source = data[tag + "/" + portal.CPP]
        (dest / "wire.inc").write_bytes(wire.lines(source, *portal.SPANS[tag]["wire"][1:]))
        for name, span in spans.items():
            (dest / (name + ".inc")).write_bytes(wire.lines(source, span))
    (work / "protocol.rs").write_bytes(data["new/" + portal.RUST])
    rows = ", ".join(f"({height},{pitch // 4})" for _, _, height, pitch in LAYOUTS)
    (work / "sizes.rs").write_text(
        """
#![allow(dead_code)]
mod protocol;
fn main() {
    for (height,pitch_px) in [ROWS] {
        println!("{} {}", protocol::linear_rgba8888_min_size(height,pitch_px).unwrap(),
            protocol::mesa_linear_rgba8888_size(height,pitch_px).unwrap());
    }
}
""".replace("ROWS", rows),
        encoding="ascii",
    )


def replay(work, args):
    prepare(work, args)
    env = dict(os.environ, TMPDIR=str(work), CLANG_MODULE_CACHE_PATH=str(work / "clang"))

    def run(*command):
        return subprocess.run(
            command,
            cwd=work,
            env=env,
            timeout=45,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            check=True,
        ).stdout

    run("rustc", "--edition=2021", "sizes.rs", "-o", "sizes")
    sizes = [list(map(int, line.split())) for line in run("./sizes").splitlines()]
    run(
        "clang",
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-I.",
        "-Iproducer/common",
        "-Iproducer/libdisplay_producer",
        "-c",
        HERE / "milin.c",
        "-o",
        "milin.o",
    )
    results = []
    for tag in SPANS:
        run(
            "clang++",
            "-std=c++20",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-I" + tag,
            "-I.",
            "-Iproducer/common",
            HERE / "check.cpp",
            "milin.o",
            "-o",
            tag + "/display",
        )
        results.append(parse(run("./" + tag + "/display"), sizes))
    wire.require(results[0] == results[1], "receiver results differ")
    return {
        "scope": "unlinked regular files, private socketpairs, pipes and CPU writes",
        "installable": False,
        "physical_gpu": False,
        "android_fences": False,
        "milin": "v1.0",
        "milin_sha256": wire.PINS,
        "portal_sha256": {
            key: portal.PINS[key]
            for key in ("old/" + portal.CPP, "new/" + portal.CPP, "new/" + portal.RUST)
        },
        "portal_receivers": [portal.PORTAL[tag][0] for tag in SPANS],
        "entry_bytes": {"milin": 100, "portal": 28, "required_zero_tail": 72},
        "size_control_revision": portal.PORTAL["new"][0],
        "layout_columns": [
            "generation",
            "width",
            "height",
            "pitch_bytes",
            "page_bytes",
            "four_rows_bytes",
        ],
        "layouts": [list(layout) + limits for layout, limits in zip(LAYOUTS, sizes)],
        "per_revision": results[0],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("inputs", "release", "sdk", "upstream"):
        parser.add_argument("--" + option, required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="portal-display-") as tmp:
        print(json.dumps(replay(Path(tmp).resolve(), args), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
