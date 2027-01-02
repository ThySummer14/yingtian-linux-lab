"""Reject incomplete displays or a handshake that hides a manifest or completion mismatch."""

import json
import unittest

from continuity.portal.__main__ import HEADERS, HERE, PINS, PORTAL, parse, wire


class PortalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((HERE / "evidence.json").read_text())
        cls.trial = cls.report["each_revision"]
        matrix = ["M " + " ".join(map(str, row)) for row in cls.trial["manifest"]]
        frames = ["F " + " ".join(map(str, row)) for row in cls.trial["status_and_received_fd"]]
        cls.trace = "\n".join(matrix + frames + ["OK 5 2 2"]).encode()

    def test_both_source_revisions_and_no_hardware_claim(self):
        self.assertEqual(self.report["source_sha256"], PINS)
        self.assertEqual(self.report["milin_wire_sha256"], wire.PINS)
        self.assertEqual(self.report["reference_headers_only"], HEADERS)
        self.assertFalse(self.report["device_tested"])
        self.assertFalse(self.report["full_handshake"])
        seen = self.report["portal"]
        self.assertEqual({rev: r["rust_tests"] for rev, r in seen.items()}, dict(PORTAL.values()))
        self.assertEqual(len({r["vectors_sha256"] for r in seen.values()}), 1)
        self.assertEqual(parse(self.trace), self.trial)

    def test_acceptance_or_consumption_of_foreign_body_must_fail(self):
        for source, replacement in (
            (b"M 1 0 1 0 28", b"M 1 0 1 1 0"),
            (b"M 8 1 0 0 800", b"M 8 1 0 0 0"),
            (b"M 2 1 1 1 0", b"M 2 1 1 0 200"),
            (b"F 1 0", b"F 0 0"),
            (b"F 0 1", b"F 0 0"),
            (b"OK 5 2 2", b"OK 5 1 2"),
        ):
            with self.subTest(source=source), self.assertRaises(ValueError):
                parse(self.trace.replace(source, replacement))
