"""No browser, Android SDK or personal data is required to check the offline companion."""

import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy import inspection, kit
from deploy.common import Problem, parse_json
from deploy.lab import display


class DisplayCompanionTests(unittest.TestCase):
    def test_page_contains_only_verified_series_and_local_references(self):
        page = display.render().decode()
        self.assertNotIn("@@", page)
        self.assertNotIn("预览.html", page)
        self.assertNotRegex(page, r"https?:|file:|/Users/|/home/|fetch\(|XMLHttpRequest")
        self.assertIn("default-src 'none'", page)
        record = parse_json(re.search(r'<script type="application/json" id="record">(.*?)</script>', page)[1])
        self.assertEqual(record["controls"], {"swap": 12, "commit": 0, "plain": 12, "complete": 12})
        self.assertEqual(len(record["runs"]), 96)
        self.assertEqual(record["frames"], 512)
        self.assertEqual(record["split"]["frames"], 160)
        self.assertEqual(record["split"]["groups"], 40)
        self.assertEqual(record["split"]["stale"], 16)
        self.assertEqual(len(record["split"]["held"]), 16)
        for values in record["split"]["held"].values():
            self.assertEqual([row[0] for row in values], [6, 7, 8, 9])
            self.assertTrue(all(row[4] == 0 and row[8:] == [1, 1] for row in values))
        self.assertEqual(len(record["held"]), 32)
        for values in record["held"].values():
            self.assertEqual([record["degrees"][str(row[0])] for row in values], [90, 180, 270, 0])
            self.assertTrue(all(row[2] == 0 and row[8] == 1 for row in values))
        self.assertEqual(record["panel"]["native"], ["3408x2272", "2560x1706", "3408x2272"])
        self.assertEqual(record["runs"]["host/4096/wide/ndk/reader/original"][2][2], 99 * 67)
        self.assertEqual(record["runs"]["lavapipe/16384/tall/java/ahb/copy"][5][-2:], [4, 4])
        self.assertEqual(set(record["symptoms"]), set(inspection.CASES))
        self.assertEqual(record["pen"]["views"]["swap"], [3408, 2272, 1])
        self.assertEqual(record["pen"]["views"]["patch"], [2272, 3408, 0])
        self.assertEqual(record["pen"]["points"][0], [426, 2769])

    def test_check_kit_and_display_separately_and_never_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "tool"
            original = kit.make(dest, "tool", None, None)
            page = display.write(dest, None, False)
            self.assertIn('href="预览.html"', page.read_text(encoding="utf-8"))
            self.assertEqual(kit.verify(dest), original)
            self.assertEqual(display.write(dest, None, True), page)
            with self.assertRaises(Problem):
                display.write(dest, None, False)
            page.write_text("changed")
            with self.assertRaises(Problem):
                display.write(dest, None, True)
            (dest / "预览.html").write_text("changed")
            with patch.object(display, "render", side_effect=AssertionError), self.assertRaises(Problem):
                display.write(dest, None, False)

    def test_invalid_record_cannot_create_a_report(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "view.html"
            with patch.object(display, "read_json", return_value={}), self.assertRaises(Problem):
                display.write(None, target, False)
            self.assertFalse(target.exists())
