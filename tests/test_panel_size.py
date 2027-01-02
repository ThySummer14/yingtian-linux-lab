"""Guard against accidentally reporting a release fix or measuring the wrong display."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from continuity.panel_size import __main__ as panel
from deploy.common import Problem, read_json


class PanelSizeTests(unittest.TestCase):
    def test_offline_and_native_modes(self):
        data = read_json(panel.SAVED)
        with patch.object(panel, "run_version", side_effect=AssertionError):
            panel.verify(data)
        old, new = (data[key]["rows"] for key in ("v0.15.2", "merged"))
        self.assertEqual([row[0] for row in old], [row[0] for row in new])
        self.assertEqual(sum(row[1].split("@")[0] != row[2] for row in old), 10)
        self.assertTrue(all(row[1].split("@")[0] == row[2] for row in new))
        self.assertIn(["attached", "2272x3408@320", "2272x3408", 666667], new)

    def test_reject_overstated_or_incomplete_evidence(self):
        for path, value in (
            (("guest_booted",), True),
            (("physical_device",), True),
            (("archives", "merged", "sha256"), "0" * 64),
            (("v0.15.2", "orientation", "SettingsActivity"), "unspecified"),
            (("merged", "orientation", "MainActivity"), "portrait"),
            (("merged", "rows", 3, 2), "2560x1706"),
            (("merged", "rows", 5, 3), 1500000),
            (("v0.15.2", "rows", 3, 2), "3408x2272"),
            (("merged", "rows"), []),
        ):
            with self.subTest(path=path):
                data = read_json(panel.SAVED)
                item = data
                for part in path[:-1]:
                    item = item[part]
                item[path[-1]] = value
                with self.assertRaises(Problem):
                    panel.verify(data)

    def test_check_archive_before_compiling(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "other.tar.gz"
            archive.write_bytes(b"wrong release")
            with patch("subprocess.run", side_effect=AssertionError), self.assertRaises(Problem):
                panel.replay(archive, archive)
