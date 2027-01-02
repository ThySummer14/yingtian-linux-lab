"""Display regressions must not pass with just a final success line."""

import json
import unittest

from continuity.reims import composition as c
from deploy.common import Problem


class DisplayTests(unittest.TestCase):
    def test_route_size_backing_and_release(self):
        for route in c.PANELS:
            for panel in ("panel", "panel-wide"):
                name = route + "/" + panel
                raw = "\n".join(c.expected(name))
                self.assertEqual(c.result(name, 0, raw), c.expected(name))
                for damaged in (
                    raw.replace("panel verified 4 3 3", "panel verified 4 2 3"),
                    raw.replace("panel verified 4 3 3", "panel verified 4 3 2"),
                    raw.replace("display 4\n", ""),
                    raw.replace("display 0", "display 5"),
                    raw.replace(route, "ahb" if route == "reader" else "reader"),
                    raw.replace("layer display-fetch 0", "layer display-fetch 1"),
                    raw + "\nrt-device-lost",
                    raw + "\nrt-refused-limit",
                    raw + "\nsuccess 1",
                ):
                    with self.assertRaises(Problem):
                        c.result(name, 0, damaged)

    def test_failed_controls_must_fail_for_the_specific_reason(self):
        zero = "\n".join(c.expected("zero"))
        self.assertEqual(c.result("zero", 2, zero), "zero-swizzle-rejected-6736")
        air = "\n".join(c.expected("air")) + "\nrt-refused-translation Container(BadMagic)"
        self.assertEqual(c.result("air", 2, air), "raw-air-rejected")
        for name, code, text in (
            ("zero", 0, zero),
            ("zero", 2, zero.replace("6736", "0")),
            ("air", 2, air.replace("Container(BadMagic)", "other")),
            ("air", 0, air),
        ):
            with self.assertRaises(Problem):
                c.result(name, code, text)

    def test_recording_requires_live_positive_and_negative_controls(self):
        doc = json.loads(c.SAVED.read_bytes())
        c.verify(doc)
        self.assertEqual(len(doc["runs"]), 6)
        for case in ("mixed/metal-red", "ahb/metal", "reader/metal"):
            edited = json.loads(c.SAVED.read_bytes())
            entry = next(r for r in edited["runs"] if r["renderer"] == "host")
            entry["cases"][case]["red"] ^= 2
            with self.assertRaises(Problem):
                c.verify(edited)
        doc["runs"].pop()
        with self.assertRaises(Problem):
            c.verify(doc)
