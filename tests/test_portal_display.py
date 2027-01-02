"""Offline regression checks for the captured synthetic, two-revision display replay."""

import json
import unittest

from continuity.portal_display.__main__ import HERE, parse, portal, wire


class PortalDisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((HERE / "evidence.json").read_text(encoding="ascii"))
        result = cls.report["per_revision"]
        cls.sizes = [row[-2:] for row in cls.report["layouts"]]
        lines = [f"B {row[0]} {max(row[-2:])}" for row in cls.report["layouts"]]
        lines.extend(f"C {code} {fd}" for code, fd in result["direct_no_fd_status_and_milin_result"])
        for generation, n, slots in result["sessions"]:
            lines.extend(f"A {generation} {n} {frame} {slot}" for frame, slot in enumerate(slots, 1))
        lines.extend("M " + case for case in result["rejected_manifests"])
        lines.extend("F " + case for case in result["rejected_completions"])
        fd = result["fd_sets"]
        lines.append(f"FD {fd['last'] + 1} {fd['compared']} {fd['different']}")
        cls.raw = ("\n".join(lines) + "\n").encode("ascii")

    def test_pins_scope_and_exact_trace(self):
        self.assertFalse(
            any(self.report[key] for key in ("installable", "physical_gpu", "android_fences"))
        )
        self.assertEqual(self.report["milin_sha256"], wire.PINS)
        self.assertEqual(
            self.report["portal_sha256"],
            {
                key: portal.PINS[key]
                for key in ("old/" + portal.CPP, "new/" + portal.CPP, "new/" + portal.RUST)
            },
        )
        self.assertEqual(
            self.report["portal_receivers"], [commit for commit, _ in portal.PORTAL.values()]
        )
        self.assertEqual(self.report["size_control_revision"], portal.PORTAL["new"][0])
        self.assertEqual(
            self.report["entry_bytes"], {"milin": 100, "portal": 28, "required_zero_tail": 72}
        )
        self.assertEqual(parse(self.raw, self.sizes), self.report["per_revision"])

    def test_pitch_and_page_rounding_are_separate(self):
        for _, width, height, pitch, page, four in self.report["layouts"]:
            self.assertLessEqual(width * 4, pitch)
            self.assertEqual(page, ((height * pitch + 4095) // 4096) * 4096)
            self.assertEqual(four, ((height + 3) // 4) * 4 * pitch)
        with self.assertRaises(ValueError):
            parse(self.raw, self.sizes[:-1] + [[20480, 20480]])

    def test_missing_or_inconsistent_controls_are_fatal(self):
        for before, after in (
            (b"A 9 8 9 7", b"A 9 8 9 0"),
            (b"A 7 1 2 0\n", b""),
            (b"C 1 -1", b"C 1 0"),
            (b"M private_tail\n", b""),
            (b"M missing_row_padding\n", b""),
            (b"F skip_with_fence\n", b""),
            (b"F duplicate_signal\n", b""),
            (b"F alpha_changed\n", b""),
            (b"F no_draw\n", b""),
            (b"F shrunk\n", b""),
            (b"FD 256 52 0", b"FD 256 52 1"),
        ):
            with self.subTest(before=before), self.assertRaises(ValueError):
                parse(self.raw.replace(before, after), self.sizes)
