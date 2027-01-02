"""Offline regression gates for the two known Portal versions and a complete pen trace."""

import hashlib
import json
import unittest

from continuity.portal_input.__main__ import HERE, parse, portal, wire


class PortalInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((HERE / "evidence.json").read_text())
        result = cls.report["per_revision"]
        lines = []
        axes = result["logical_xy"], result["pressure_eighths"], result["portal_button_masks"]
        if {len(axis) for axis in axes} != {7}:
            raise ValueError("Expected seven complete pen samples")
        for turn, session in enumerate(result["directions"]):
            points = zip(*axes)
            lines.extend(f"P {turn} {x} {y} {pressure} {buttons}" for (x, y), pressure, buttons in points)
            lines.append(f"S {turn} {session['portal_transform']} 11 4 6 3")
            if turn == 0:
                lines.extend("R " + name for name in result["terminal_resets"])
                lines.append(f"NO_GEOMETRY {result['rejected_geometry']}")
        cls.raw = ("\n".join(lines) + "\n").encode()

    def test_measured_trace_and_scope(self):
        self.assertFalse(self.report["hardware"] or self.report["installed"])
        self.assertEqual(self.report["scope"], "synthetic-signal-recorder")
        self.assertEqual(self.report["milin_sha256"], wire.PINS)
        self.assertEqual(
            self.report["portal_sha256"],
            {name: sha for name, sha in portal.PINS.items() if name.startswith(("old/", "new/"))},
        )
        self.assertEqual(
            self.report["portal_trace_sha256"],
            {commit: hashlib.sha256(self.raw).hexdigest() for commit, _ in portal.PORTAL.values()},
        )
        self.assertEqual(parse(self.raw), self.report["per_revision"])

    def test_missing_reset_wrong_pressure_or_transform_must_not_pass(self):
        for original, altered in (
            (b"R missing_frame\n", b""),
            (b"R no_distance\n", b""),
            (b"R portal_scroll", b"R disconnect"),
            (b"R wrong_tag_stop\n", b""),
            (b"P 3 10 3 3 24", b"P 3 10 3 0 24"),
            (b"P 0 3 3 2 8", b"P 0 3 3 2 4"),
            (b"S 1 3 11 4 6 3", b"S 1 1 11 4 6 3"),
            (b"S 0 0 11 4 6 3", b"S 0 0 12 3 6 3"),
        ):
            with self.subTest(original=original), self.assertRaises(ValueError):
                parse(self.raw.replace(original, altered))
