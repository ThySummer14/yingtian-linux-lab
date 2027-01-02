"""Build the pinned Anland window and Mutter slices in a temporary directory."""
import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

from continuity.milin_wire.verify import lines
from continuity.portal import __main__ as portal
from continuity.portal_input import __main__ as pen
from deploy.common import regular, require

HERE = Path(__file__).resolve().parent
BASE = "6f2af3c2ee21c4ab08139e09f86830f571fe5b60"
GNOME = "e82680ff0bdaa26f3780369db493b6ed45c80449"
MUTTER = "543cedba4129f9ecaf3ab605f981cd6993fdd57d"
M = "debian/patches/anland/"
P = "patches/mutter/anland-48.7/"
CONSUMER = "src/android/anland/consumer.rs"
# Only pinned files are read. No upstream command, patch tool or build script runs.
FILES = {
    "parent": (BASE, CONSUMER, "ab261039b020138a915e3d8a9a0b065106b57ccf22206c937b91d19dae912a91"),
    "gnome": (GNOME, CONSUMER, "bd0026fa380c16d01e318484cce41afe980af2552c56148169e68393b954b36e"),
    "distro": (GNOME, "src/core/distro.rs", "278ebee4bbd9280329e941fac55bfb47cb90bb0ced3f37ce55a61512a4a6f048"),
    "protocol": (GNOME, portal.RUST, portal.PINS["new/" + portal.RUST]),
    "stylus": (GNOME, portal.PEN, portal.PINS["new/" + portal.PEN]),
    "header": (
        MUTTER, M + "0001-backends-anland-Add-current-Anland-transport.patch",
        "7e84fcfeff500eae01c13672b3f4e631f362d63b3e43176eb23daf1cef5595ba",
    ),
    "finite": (
        MUTTER, M + "0005-backends-anland-Handle-input-and-runtime-refresh.patch",
        "09c25a10a94a7e407f3a3302e061da08dd79c99a9c53985f455db64677780ba7",
    ),
    "map": (
        MUTTER, M + "0009-backends-anland-Map-input-to-logical-output-coordinates.patch",
        "63d78eca148c3471f65fc213cf1449fcd497c8cd98b5cf2267b5aaaebb3370f8",
    ),
    "events": (
        BASE, P + "0001-anland-paint-at-the-display-s-ticks-only-when-and-wh.patch",
        "4d8fd6a6d717e95497f2186e722efa02baa3e97ea17a4882ec1b21411bc31577",
    ),
    "device": (
        BASE, P + "0003-native-pen-and-pinch-for-virtual-devices.patch",
        "d904ddee245e76106a9dc6a0f57f97bf6213fa868173db4497ad7dfe8b18361e",
    ),
    "input": (
        BASE, P + "0004-anland-touchpad-scrolling-pinch-pen-event-times-poin.patch",
        "c25ef73e95d61b9ab8005d74100f76adca4e9fb5fb78184e73b7d68c9f4c086d",
    ),
}


def paths():
    for name, (ref, path, digest) in FILES.items():
        project = "lfdevs/mutter" if ref == MUTTER else "Retrorerr/Portal"
        key = ("mutter" if ref == MUTTER else ref[:7]) + "/" + path
        yield name, key, f"https://raw.githubusercontent.com/{project}/{ref}/{path}", digest


def prepare(work, inputs):
    raw = {}
    for name, key, _, digest in paths():
        src = inputs / key
        require(regular(src) and src.stat().st_size <= 1 << 20, "缺少原文件 " + key)
        raw[name] = src.read_bytes()
        require(hashlib.sha256(raw[name]).hexdigest() == digest, "源码摘要不符 " + key)

    def patch(name, *spans):
        rows = lines(raw[name], *spans).splitlines(keepends=True)
        require(all(row[:1] in (b"+", b" ") for row in rows), "补丁范围不符")
        return b"".join(row[1:] for row in rows)

    (work / "events.inc").write_bytes(
        patch("header", (85, 85), (99, 101), (106, 145))
        + patch("events", (1066, 1092))
        + patch("header", (146, 168))
        + patch("events", (1029, 1033), (1040, 1044))
        + patch("device", (432, 445))
    )
    (work / "handlers.inc").write_bytes(
        patch("finite", (67, 72)) + patch("map", (39, 76))
        + patch("input", (41, 50), (202, 213), (220, 260))
    )
    (work / "dispatch.inc").write_bytes(patch("input", (284, 292), (302, 312)))
    (work / "touch.inc").write_bytes(patch("map", (130, 134)))
    for name in ("protocol", "stylus"):
        (work / (name + ".rs")).write_bytes(raw[name])
    (work / "gnome.inc").write_bytes(lines(raw["distro"], (256, 260)))
    (work / "main.rs").write_bytes(
        (pen.HERE / "encode.rs").read_bytes() + b"\n" + (HERE / "window.rs").read_bytes()
    )
    return raw


def replay(inputs, cases, observe):
    results = {}
    with tempfile.TemporaryDirectory(prefix="portal-turn-") as tmp:
        work = Path(tmp).resolve()
        env = dict(os.environ, TMPDIR=str(work), CLANG_MODULE_CACHE_PATH=str(work / "clang"))

        def run(*command, stdin=b""):
            return subprocess.run(
                command, cwd=work, env=env, input=stdin, check=True, timeout=45,
                stdout=subprocess.PIPE,
            ).stdout

        raw = prepare(work, inputs)
        run("clang", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I.", HERE / "mutter.c", "-lm", "-o", "mutter")
        for version, delta in (("parent", 0), ("gnome", 4)):
            (work / "consumer.inc").write_bytes(lines(
                raw[version], (242, 256), (552, 641 + delta),
                (2252 + delta, 2259 + delta), (2272 + delta, 2316 + delta),
            ))
            run("rustc", "--edition=2021", "main.rs", "-o", "window")
            shell = work / "rootfs/usr/bin/gnome-shell"
            choice = work / "rootfs/var/lib/localdesktop/desktop-shell"
            for item in (shell, choice):
                item.parent.mkdir(parents=True, exist_ok=True)
            results[version] = {}
            for case, (args, desktop, tuning, *_) in cases.items():
                choice.write_text("plasma" if desktop == "plasma" else "gnome\n")
                if desktop == "missing":
                    shell.unlink(missing_ok=True)
                else:
                    shell.touch()
                (work / "anland-tuning").write_text("" if tuning is None else f"prerotate={tuning}\n")
                xy = stroke(*args[:2])
                vector = [v for sample in xy for v in sample]
                geometry, sep, events = run("./window", *map(str, [*args, *vector])).partition(b"\n")
                require(sep, "缺少窗口结果")
                row = list(map(int, geometry.split()))
                samples = run("./mutter", *map(str, row[3:5]), stdin=events)
                results[version][case] = observe(row, samples, xy)
    return results


def stroke(w, h):
    return [[x * w // 16, y * h // 16, b] for (x, y), b in zip(pen.POINTS, pen.BUTTONS)]
