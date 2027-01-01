"""The offline gate must reject missed frames even when upstream would tolerate them."""

import io
import tarfile
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from continuity.features import avd_lab
from continuity.graphics import checks, scenes
from continuity.graphics.__main__ import SAVED
from continuity.graphics.build import stage
from deploy.common import Problem, read_json
from idroid.experiments.sources import blob_id


def backend(label):
    return label == "synthetic"


class VulkanReplayTests(unittest.TestCase):
    def test_ordinary_is_stricter_than_the_upstream_exit_code(self):
        header = "backend synthetic\n"
        fill = "scene fill-copy 1024 0 0 0 0\n"
        rest = "scene rgba-stride 2368 0 0 0 0\nscene bgra-clear 2368 0 0 0 0\nscene compute 256 0 0 0 0\n"
        self.assertEqual(checks.replay("basic", "local", 0, header + fill + rest, backend), [4, 6016, 0])
        for bad in (
            "",
            fill + fill,
            fill.replace("1024", "0"),
            fill.replace("1024", "1023"),
            "scene fill-copy 1024 1 0 0 0\n",
            "scene fill-copy 1024 0 1 0 0\n",
            "scene fill-copy 1024 0 0 32 0\n",
            "scene fill-copy 1024 0 0 0 1\n",
        ):
            with self.subTest(output=bad), self.assertRaises(Problem):
                checks.replay("basic", "local", 0, header + bad + rest, backend)

    def test_stale_last_frame_and_paired_copy_count(self):
        sequence = "backend synthetic\n" + "".join(f"scene tile-{n} 16384 0 0 0 0\n" for n in range(1, 9))
        summary = "paired 8 1048576\n"
        self.assertEqual(checks.replay("tiles", "paired", 0, sequence + summary, backend), [8, 131072, 1048576])
        stale = sequence.replace("tile-8 16384 0 0", "tile-8 16384 0 2048") + summary
        self.assertEqual(checks.replay("stale", "paired", 2, stale, backend), [0, 2048, 0, 0])
        for bad in (
            stale,
            sequence,
            sequence + summary * 2,
            sequence + "paired 7 1048576\n",
            sequence + "paired 8 1048575\n",
            sequence.replace("synthetic", "unknown") + summary,
        ):
            with self.subTest(tail=bad[-42:]), self.assertRaises(Problem):
                checks.replay("tiles", "paired", 0, bad, backend)

    def test_premultiplied_card_and_two_pass_loss(self):
        mask = scenes.card_pixels((0, 0, 0, 0))
        blue = scenes.card_pixels((0, 0, 1, 1))
        self.assertEqual(mask[:4], bytes(4))
        self.assertEqual(blue[:4], b"\xff\x00\x00\xff")
        center = 4 * (128 * 64 + 64)
        self.assertEqual(mask[center : center + 4], bytes((0, 0, 128, 128)))
        self.assertEqual(blue[center : center + 4], bytes((127, 0, 128, 255)))
        self.assertEqual(mask.count(bytes((0, 0, 128, 128))), 2 * 6166)
        self.assertEqual(checks.CONTROLS["discard"][2], (0, 6166, 0, 0))

    def test_direct_features_keep_absent_extensions_distinct_from_false(self):
        saved = read_json(avd_lab.SAVED)
        avd_lab.verify(saved)
        host, swift = saved["runs"][:2]
        self.assertIs(host["readings"]["shaderInt8"]["KHR"], True)
        self.assertIs(swift["readings"]["shaderInt8"]["core12"], False)
        self.assertIsNone(swift["readings"]["shaderInt8"]["KHR"])
        swift["readings"]["shaderInt8"]["KHR"] = False
        with self.assertRaises(Problem):
            avd_lab.verify(saved)

    def test_known_failure_requires_its_complete_signature(self):
        out = (
            "darwin-gpud: vulkan: 32 MB of a buffer of Android's: error\n"
            "darwin-gpud: vulkan: 32 MB of a buffer of Android's the processors seldom read: error\n"
            "darwin-gpud: vulkan: a file of memory: synthetic takes no memory by its address\n"
            "this phone's Vulkan driver cannot be used\n"
        )
        self.assertEqual(checks.stock(1, out, (32,), backend), [32])
        for code, report in (
            (124, out),
            (1, ""),
            (1, out.replace("synthetic", "unknown")),
            (1, out + "5 scenes: 1 wrong"),
            (1, out.replace("32 MB", "16 MB")),
        ):
            with self.subTest(code=code), self.assertRaises(Problem):
                checks.stock(code, report, (32,), backend)

    def test_missing_page_group_or_corrupt_control_rejected(self):
        saved = read_json(SAVED)
        checks.verify(saved)
        with self.assertRaises(Problem):
            checks.verify(dict(saved, runs=saved["runs"][:3]))
        checks.verify(dict(saved, runs=saved["runs"][:3]), (4096,))
        changed = deepcopy(saved)
        changed["sources_sha256"]["paired.hpp"] = "0" * 64
        with self.assertRaises(Problem):
            checks.verify(changed)
        for key in ("landscape", "one-byte", "other-lanes", "stale", "layers", "discard"):
            changed = deepcopy(saved)
            changed["runs"][-1]["engines"]["common"]["paired"][key][-1] += 1
            with self.subTest(key=key), self.assertRaises(Problem):
                checks.verify(changed)

    def test_only_selected_verified_source_is_staged(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "tiny.tgz"
            pin = {"repository": "org/study", "commit": "abc", "files": {"gpu/draw.cpp": blob_id(b"data")}}
            with tarfile.open(archive, "w:gz") as pack:
                for name in ("gpu/draw.cpp", "not-needed", "../outside"):
                    item = tarfile.TarInfo("study-abc/" + name)
                    item.size = 4
                    pack.addfile(item, io.BytesIO(b"data"))
            stage(archive, pin, root / "ok")
            self.assertEqual((root / "ok/gpu/draw.cpp").read_bytes(), b"data")
            self.assertFalse((root / "outside").exists())
            self.assertFalse((root / "ok/not-needed").exists())
            pin["files"]["gpu/draw.cpp"] = blob_id(b"else")
            with self.assertRaises(Problem):
                stage(archive, pin, root / "bad")
