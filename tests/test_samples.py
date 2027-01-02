"""Validate the portable fixtures without Blender, Krita, or the network."""

import hashlib
import json
import math
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree

from deploy import pack, samples
from deploy.common import Problem


def scanlines(png):
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack_from(">IIBBBBB", png, 16) == (960, 640, 8, 6, 0, 0, 0)
    at = 8
    chunks = []
    while at < len(png):
        size, tag = struct.unpack_from(">I4s", png, at)
        start = at + 8
        data = png[start : start + size]
        assert zlib.crc32(tag + data) == struct.unpack_from(">I", png, start + size)[0]
        chunks.append((tag, data))
        at = start + size + 4
    assert at == len(png) and [tag for tag, _ in chunks] == [b"IHDR", b"IDAT", b"IEND"]
    raw = zlib.decompress(chunks[1][1])
    assert len(raw) == 640 * 3841 and not any(raw[::3841])
    return b"".join(raw[i + 1 : i + 3841] for i in range(0, len(raw), 3841))


class Inputs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.dest = base / "样例"
        tool = base / "yingtian.pyz"
        tool.write_bytes(pack.build())
        self.summary = json.loads(
            subprocess.check_output(
                [sys.executable, "-IB", tool, "samples", "--dest", self.dest, "--json"], cwd=base
            )
        )

    def test_cannot_replace_input_or_output(self):
        self.assertEqual(
            set(self.summary["sha256"]),
            {"screen.html", "layers.ora", "reference.png", "studio.mtl", "studio.obj", "使用说明.txt"},
        )
        with self.assertRaises(Problem):
            samples.generate(self.dest)
        for name, expected in self.summary["sha256"].items():
            self.assertEqual(hashlib.sha256((self.dest / name).read_bytes()).hexdigest(), expected)
        html = (self.dest / "screen.html").read_text(encoding="utf8")
        self.assertIn("default-src 'none'", html)
        for key in (
            "fetch(",
            "sendBeacon",
            "localStorage",
            "sessionStorage",
            "XMLHttpRequest",
            "WebSocket",
            "http://",
            "https://",
        ):
            self.assertNotIn(key, html)

    def test_openraster_layers_compose_to_the_reference(self):
        with zipfile.ZipFile(self.dest / "layers.ora") as archive:
            self.assertEqual(archive.namelist()[0], "mimetype")
            self.assertEqual(archive.read("mimetype"), b"image/openraster")
            stack = ElementTree.fromstring(archive.read("stack.xml"))
            rings, base = [scanlines(archive.read(layer.attrib["src"])) for layer in stack.findall(".//layer")]
            merged = archive.read("mergedimage.png")
        self.assertEqual(merged, (self.dest / "reference.png").read_bytes())
        self.assertEqual(set(base[3::4]), {255})
        self.assertEqual(set(rings[3::4]), {0, 255})
        reference = bytearray(base)
        for k, alpha in enumerate(rings[3::4]):
            if alpha:
                reference[k * 4 : k * 4 + 4] = rings[k * 4 : k * 4 + 4]
        self.assertEqual(reference, scanlines(merged))

    def test_model_has_six_materials_and_consistent_faces(self):
        model = (self.dest / "studio.obj").read_text().splitlines()
        self.assertEqual(model[0], "mtllib studio.mtl")
        positions = []
        faces = objects = 0
        used = set()
        for line in model[1:]:
            key, *values = line.split()
            self.assertIn(key, {"o", "usemtl", "s", "v", "f"})
            if key == "v":
                positions.append(tuple(map(float, values)))
            elif key == "o":
                objects += 1
            elif key == "usemtl":
                used.update(values)
            elif key == "f":
                indices = list(map(int, values))
                self.assertTrue(1 <= min(indices) <= max(indices) <= len(positions))
                self.assertEqual(len(indices), len(set(indices)))
                a, b, c = (positions[k - 1] for k in indices[:3])
                sides = sorted((math.dist(a, b), math.dist(b, c), math.dist(c, a)))
                self.assertGreater(sides[0] + sides[1], sides[2])
                faces += 1
        self.assertEqual((len(positions), faces, objects), (32042, 33920, 61))
        declared = {
            l.split()[1] for l in (self.dest / "studio.mtl").read_text().splitlines() if l.startswith("newmtl ")
        }
        self.assertEqual(used, declared)
        self.assertEqual(len(used), 6)
