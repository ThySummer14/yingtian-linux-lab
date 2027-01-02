"""Exercise isolated Portal/Aquamarine and MilinOS transfer paths offline."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path

from continuity.milin_wire import verify as wire

HERE = Path(__file__).resolve().parent
PORTAL = {
    "old": ("6d30af524a2e46c4ea2dcfb30134e4eebc47b717", 15),
    "new": ("638ecea323189b2ed322d6ad7e5391c19e4124db", 16),
}
CPP = "patches/aquamarine/Anland.cpp"
RUST = "src/android/anland/protocol.rs"
PEN = "src/core/stylus.rs"
PINS = {
    "old/" + CPP: "ae9197baa76befe92ae8cf4c7b0344310b8c1defda6fb7f20f324db31b055b8a",
    "old/" + RUST: "6dae6becc255b127b93f6a8a69ca7b8f69acb3d5acc9e0fffcfb8e9f1b2099ce",
    "old/" + PEN: "fd0c56572422490a9c490b23e6484a495bcdb5a53e03863b61a87be185d070cc",
    "new/" + CPP: "5e4eb9e3948fcda6685465b278ee7407994b41dde10c60c3ad87bb1d7c9a220f",
    "new/" + RUST: "f3b65fb46c9d19d480b7f7be29addd4ceb15331df423b7fbdb7e6a9f4828752f",
    "new/" + PEN: "a6c8655335191f8bf3d870a0f2bdc8b6f1ef21316f840e7e24107266f0135310",
    "legacy/common/protocol.h": "4d478389de349c8b17056ee4ebcb05b09f3932cbf601d5ec6f8893a658a8c6db",
    "upstream/common/protocol.h": "4ceb555d3d1c8179ada5e37b3c1fc7636fdda578bfac7bd0de4e27c38e688d58",
}
HEADERS = {
    "legacy": "NEURAX-FX/anland/d0e2769f4ba2f3f6b382de0b9ee6cde60c2e678b",
    "upstream": "SuperTurtleDev/anland/37638a307b64c85ae3d6e53b182e160efb570e3e",
}
# Header/FD reader, orientation, pen methods, selected detach statements, completion sender.
SPANS = {
    "old": {
        "wire": [(42, 59), (61, 78), (252, 283)],
        "size": [(461, 463)],
        "pen": [(369, 417)],
        "detach": [(620, 621), (624, 624), (626, 626)],
        "done": [(777, 794)],
    },
    "new": {
        "wire": [(44, 61), (70, 87), (400, 431)],
        "size": [(614, 616)],
        "pen": [(517, 565)],
        "detach": [(793, 793), (804, 804), (807, 807), (809, 809)],
        "done": [(1023, 1040)],
    },
}


def sources(inputs):
    data = {}
    for key, digest in PINS.items():
        path = inputs / key
        info = path.lstat()
        wire.require(stat.S_ISREG(info.st_mode) and info.st_size <= 1 << 20, "Invalid input " + key)
        content = path.read_bytes()
        wire.require(hashlib.sha256(content).hexdigest() == digest, "Wrong digest for " + key)
        data[key] = content
    return data


def parse(trace):
    lines = trace.decode("ascii").splitlines()
    rows = []
    for n in (1, 2, 8):
        for sender in (0, 1):
            for receiver in (0, 1):
                accepted = int(sender == receiver)
                pending = 0 if accepted else n * (100 if sender else 28)
                rows.append([n, sender, receiver, accepted, pending])
    expected = ["M " + " ".join(map(str, row)) for row in rows]
    wire.require(lines == expected + ["F 0 1", "F 0 0", "F 1 0", "OK 5 2 2"], "Unexpected transfer")
    return {
        "manifest_columns": ["slots", "milin_sender", "milin_receiver", "accepted", "unread_bytes"],
        "manifest": rows,
        "status_and_received_fd": [[0, 1], [0, 0], [1, 0]],
        "control_fds": 5,
        "orientation_codes": [0, 3, 0, 1],
        "touch_records": 6,
        "rejected_as_fresh_pen": [13, 14, 15, 16],
        "detached_contacts": [7, 11],
        "tip_and_button_released": True,
    }


def experiment(work, inputs):
    env = dict(os.environ, TMPDIR=str(work), CLANG_MODULE_CACHE_PATH=str(work / "clang"))
    data = sources(inputs)

    def run(*args, stdin=b""):
        return subprocess.run(
            args, cwd=work, env=env, timeout=45, input=stdin, stdout=subprocess.PIPE, check=True
        ).stdout

    for label in HEADERS:
        (work / "reference.h").write_bytes(data[label + "/common/protocol.h"])
        run(
            "clang",
            "-x",
            "c",
            "-std=c11",
            "-fsyntax-only",
            "-",
            stdin=b"""
            #include "reference.h"
            _Static_assert(sizeof(struct buf_info)==28 && sizeof(struct InputEvent)==20, "layout");
            _Static_assert(INPUT_TYPE_TABLET_TOOL==13 && INPUT_TYPE_TABLET_POSITION==14 &&
                           INPUT_TYPE_TABLET_TILT==15 && INPUT_TYPE_TABLET_FRAME==16, "pen");
        """,
        )
    context, sep, _ = (wire.HERE / "relay.c").read_bytes().partition(b"static unsigned checked,")
    wire.require(sep and b'#include "transport.inc"' in context, "Unexpected Milin context")
    (work / "context.inc").write_bytes(context)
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
    trials = {}
    for label, (commit, count) in PORTAL.items():
        prefix = label + "/"
        for name, spans in SPANS[label].items():
            (work / (name + ".inc")).write_bytes(wire.lines(data[prefix + CPP], *spans))
        for path in (RUST, PEN):
            (work / Path(path).name).write_bytes(data[prefix + path])
        (work / "vectors.rs").write_bytes((HERE / "vectors.rs").read_bytes())
        compiler = ["rustc", "--edition=2021", "vectors.rs"]
        run(*compiler, "--test", "-o", "tests")
        tests = run("./tests", "--test-threads=1").decode()
        wire.require(
            re.search(rf"ok\. {count} passed; 0 failed; 0 ignored;", tests), "Rust control failed"
        )
        run(*compiler, "-o", "vectors")
        vectors = run("./vectors")
        run("clang++", "-std=c++20", "-I.", HERE / "cross.cpp", "milin.o", "-o", "cross")
        observed = parse(run("./cross", stdin=vectors))
        trials[commit] = {"rust_tests": count, "vectors_sha256": hashlib.sha256(vectors).hexdigest()}
    wire.require(len({r["vectors_sha256"] for r in trials.values()}) == 1, "Different Portal fixtures")
    return {
        "portal": trials,
        "each_revision": observed,
        "release": "MilinOS v1.0",
        "source_sha256": PINS,
        "milin_wire_sha256": wire.PINS,
        "reference_headers_only": HEADERS,
        "full_handshake": False,
        "device_tested": False,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--urls", action="store_true")
    for key in ("inputs", "sdk", "upstream", "release"):
        p.add_argument("--" + key, type=Path)
    args = p.parse_args()
    if args.urls:
        repos = {k: "Retrorerr/Portal/" + v[0] for k, v in PORTAL.items()} | HEADERS
        for name in PINS:
            key, path = name.split("/", 1)
            print(name, f"https://raw.githubusercontent.com/{repos[key]}/{path}")
        return
    if not (args.inputs and args.sdk and args.upstream and args.release):
        p.error("Supply --inputs --sdk --upstream --release")
    with tempfile.TemporaryDirectory(prefix="portal-") as tmp:
        work = Path(tmp).resolve()
        wire.prepare(work, args.sdk, args.upstream, args.release)
        print(json.dumps(experiment(work, args.inputs), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
