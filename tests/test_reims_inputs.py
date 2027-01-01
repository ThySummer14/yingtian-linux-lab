"""Check the source-only replay without requiring a download, APK, or Android device."""

import hashlib
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from continuity.reims import inputs
from deploy.common import Problem, read_json


def archive(path, entries):
    with tarfile.open(path, "w:gz") as tar:
        for name, data in entries.items():
            info = tarfile.TarInfo("test-abc/" + name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return {
        "repository": "example/test",
        "commit": "abc",
        "size": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def fixture(folder):
    diff = b"""diff --git a/target.h b/target.h
--- a/target.h
+++ b/target.h
@@ -1 +1 @@
-before
+after
diff --git a/unrelated b/unrelated
new file mode 100644
--- /dev/null
+++ b/unrelated
@@ -0,0 +1 @@
+excluded
"""
    return {
        "archives": {
            "reims-vgpu.tar.gz": archive(
                folder / "reims-vgpu.tar.gz", {"target.h": b"before\n", "unused": b""}
            ),
            "idroid.tar.gz": archive(
                folder / "idroid.tar.gz",
                {inputs.PATCHES + "series": b"skip.patch\nuse.patch\n", inputs.PATCHES + "use.patch": diff},
            ),
        },
        "series": {"total": 2, "apply": [2]},
        "files": {"target.h": hashlib.sha256(b"after\n").hexdigest()},
    }


class InputReplay(unittest.TestCase):
    def test_manifest_and_previous_comparison(self):
        pins = inputs.HEADERS
        phase2 = Path(__file__).resolve().parents[1] / "idroid/phase2/reports/gpu-sources.json"
        previous = read_json(phase2)["upstream"]["reims-vgpu"]
        reims = pins["archives"]["reims-vgpu.tar.gz"]
        self.assertEqual((reims["sha256"], reims["commit"]), (previous["sha256"], previous["revision"]))
        self.assertEqual(len(pins["files"]), 15)
        self.assertEqual(len(pins["series"]["apply"]), 12)
        self.assertEqual(pins["different_sha256"]["base"], {})
        self.assertEqual(set(pins["different_sha256"]["t15"]), {"guest/kext/src/RgfxUserClientABI.hpp"})
        for changes in pins["different_sha256"].values():
            for key, value in changes.items():
                self.assertNotEqual(value, pins["files"][key])

    def test_only_the_selected_patch_and_header_are_applied(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            dest = folder / "out"
            with patch.object(inputs, "HEADERS", fixture(folder)):
                inputs.prepare(folder, dest)
                self.assertEqual(list(dest.iterdir()), [dest / "target.h"])
                self.assertEqual((dest / "target.h").read_bytes(), b"after\n")
                with self.assertRaises(Problem):
                    inputs.prepare(folder, dest)

    def test_reject_archive_and_output_drift_before_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            dest = folder / "out"
            pins = fixture(folder)
            with patch.object(inputs, "HEADERS", pins):
                pins["files"]["target.h"] = "0" * 64
                with self.assertRaisesRegex(Problem, "Patched"):
                    inputs.prepare(folder, dest)
                self.assertFalse(dest.exists())
                pins["archives"]["idroid.tar.gz"]["sha256"] = "0" * 64
                with self.assertRaisesRegex(Problem, "Archive"):
                    inputs.prepare(folder, dest)
                self.assertFalse(dest.exists())
