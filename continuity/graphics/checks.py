"""Exact replay accounting. A driver returning success is not sufficient."""

import re

from continuity.avd import fingerprint
from deploy.common import json_text, require

from .build import GSI, HERE, METAL, NDK_REV
from .scenes import BLOCK

PROFILES = ("host", "swiftshader", "lavapipe")
ENGINES = ("arcturus", "common")
MODES = ("local", "paired")
FRAMES = (("landscape", 3408, 2272), ("portrait", 2272, 3408))
PIXELS = 3408 * 2272
PANEL = ((4 * PIXELS + BLOCK - 1) // BLOCK) * BLOCK
WORDS = {
    "basic": {"fill-copy": 1024, "rgba-stride": 2368, "bgra-clear": 2368, "compute": 256},
    **{name: {f"panel-{w}x{h}": PIXELS} for name, w, h in FRAMES},
    "layers": {name: 16384 for name in ("mask", "blue", "idle", "green", "split")},
    "tiles": {f"tile-{i}": 16384 for i in range(1, 9)},
}
# near, far, incomparable SIMD group size, refused
CONTROLS = {
    "one-byte": ("basic", "fill-copy", (1, 0, 0, 0)),
    "one-word": ("basic", "fill-copy", (0, 1, 0, 0)),
    "other-lanes": ("basic", "fill-copy", (0, 0, 9999, 0)),
    "discard": ("layers", "split", (0, 6166, 0, 0)),
    "stale": ("tiles", "tile-8", (0, 2048, 0, 0)),
}
BUFFERS = ["texture", "blob-cpu", "blob-data", "blob-often", "blob-rare"]


def stock(code, output, sizes, matches):
    # AHardwareBuffer_allocate() returns its own status. In this source the
    # diagnostic uses strerror(errno). Only classify stages, never that text.
    rows = output.splitlines()
    require(
        code == 1 and rows.count("this phone's Vulkan driver cannot be used") == 1 and "scenes:" not in output,
        "stock --try no longer stops before replay, inspect separately",
    )
    shape = r"darwin-gpud: vulkan: (\d+) MB of a buffer of Android's( the processors seldom read)?: .+"
    pairs = [(int(m[1]), bool(m[2])) for line in rows if (m := re.fullmatch(shape, line))]
    require(pairs == [(n, flag) for n in sizes for flag in (False, True)], "unexpected buffer retries")
    fallback = r"darwin-gpud: vulkan: a file of memory: (.+) takes no memory by its address"
    labels = [m[1] for line in rows if (m := re.fullmatch(fallback, line))]
    require(len(labels) == len(sizes) and all(map(matches, labels)), "unexpected host allocation path")
    return list(sizes)


def buffers(code, output):
    result = {}
    for row in output.splitlines():
        m = re.fullmatch(r"buffer ([-a-z]+) ([01]) (-?\d+)", row)
        require(m is not None and m[1] not in result, "unexpected AHardwareBuffer report")
        result[m[1]] = [int(m[2]), int(m[3])]
    require(code == 0 and list(result) == BUFFERS, "incomplete AHardwareBuffer report")
    return result


def replay(case, mode, code, output, matches):
    group, affected, delta = CONTROLS.get(case, (case, None, None))
    expected = WORDS[group]
    require(mode in MODES and code == (2 if affected else 0), f"{mode}/{case} exit {code}")
    rows = {}
    labels = []
    copied = []
    for line in output.splitlines():
        if line.startswith("backend "):
            labels.append(line[8:])
        elif m := re.fullmatch(r"scene ([a-z0-9-]+) (\d+) (\d+) (\d+) (\d+) ([01])", line):
            name = m[1]
            values = tuple(map(int, m.groups()[1:]))
            require(name not in rows and name in expected, "duplicate or unknown scene")
            wanted = delta if name == affected else (0, 0, 0, 0)
            require(values[1:] == wanted, f"{mode}/{case}/{name} unexpected verdict {values}")
            rows[name] = values[0]
        elif m := re.fullmatch(r"paired (\d+) (\d+)", line):
            copied.append((int(m[1]), int(m[2])))
        else:
            require(
                case in ("one-word", "stale", "discard") and line.startswith("different "),
                "unrecognized probe output",
            )
    size = PANEL if group in ("landscape", "portrait") else BLOCK
    require(
        copied == ([(len(expected), 2 * len(expected) * size)] if mode == "paired" else []),
        "paired traffic does not match the number of submissions",
    )
    require(list(rows.items()) == list(expected.items()), f"{case} missing/incorrect word count")
    require(len(labels) == 1 and matches(labels[0]), "unexpected Vulkan renderer")
    return list(delta) if affected else [len(rows), sum(rows.values()), sum(pair[1] for pair in copied)]


def source_digests():
    return fingerprint(
        HERE,
        (
            "probe.cpp",
            "paired.hpp",
            "panel.vert",
            "panel.frag",
            "card.frag",
            "probe.comp",
            "scenes.py",
            "build.py",
            "checks.py",
            "__main__.py",
            "inputs.json",
            "metal.json",
        ),
    )


def reference(pages):
    """Independent acceptance counts for the pinned AVDs, with no host identifiers."""
    order = {
        "basic": [4, 6016, 8 * BLOCK],
        "landscape": [1, PIXELS, 2 * PANEL],
        "portrait": [1, PIXELS, 2 * PANEL],
        "layers": [5, 81920, 10 * BLOCK],
        "tiles": [8, 131072, 16 * BLOCK],
    }
    controls = {name: list(data[2]) for name, data in CONTROLS.items()}
    mode = {
        "local": {**{key: [v[0], v[1], 0] for key, v in order.items()}, **controls},
        "paired": {**order, **controls},
    }
    return {
        "schema": 2,
        "sources_sha256": source_digests(),
        "ndk": NDK_REV,
        "api": "37.2",
        "abi": "arm64-v8a",
        "device": "avd",
        "gsi": GSI["commit"],
        "metal": METAL["commit"],
        "runs": [
            {
                "renderer": driver,
                "page_bytes": page,
                "stock_rejected_mb": [384, 256, 192, 32],
                "buffers": {
                    key: [1, 0] if key in ("texture", "blob-cpu") else [0, -2147483648] for key in BUFFERS
                },
                "engines": {engine: mode for engine in ENGINES},
            }
            for page in pages
            for driver in PROFILES
        ],
    }


def verify(report, pages=(4096, 16384)):
    require(
        json_text(report) == json_text(reference(pages)), "graphics observations changed, inspect the live run"
    )
