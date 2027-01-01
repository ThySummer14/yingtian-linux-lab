"""A successful process exit is insufficient for the Reims adapter experiment."""

import unittest
from copy import deepcopy

from continuity.reims import checks
from continuity.reims.__main__ import SAVED
from deploy.common import Problem, read_json


class ReimsLabTests(unittest.TestCase):
    def test_second_client_must_redraw_without_reusing_the_previous_image(self):
        sample = read_json(SAVED)["runs"][0]["cases"]["compact"]
        lines = "\n".join(sample)
        self.assertEqual(checks.result("compact", 0, lines), sample)
        for damaged in (
            lines.replace("00000000", "80402010"),
            lines.replace("3408 2272 13824 14080", "3408 2272 13824 13824"),
            lines.replace("closed 2", "closed 1"),
            lines.replace("3 65024 512", "3 65024 511"),
            lines + "\nsuccess 2",
            lines + "\nreims-test: render stride",
            lines + "\nrt-refused-limit",
        ):
            with self.assertRaises(Problem):
                checks.result("compact", 0, damaged)

    def test_expected_refusals_cannot_hide_an_unrelated_failure(self):
        for mode, reason in (
            (
                "swiftshader",
                checks.BELOW
                + " rt-refused-no-device "
                + " ".join("feature." + item for item in checks.MISSING),
            ),
            ("small", checks.LIMIT + " rt-refused-limit"),
        ):
            log = "\n".join(checks.expected(mode))
            self.assertTrue(checks.result(mode, 2, log + "\n" + reason))
            for code, extra in (
                (2, ""),
                (124, reason),
                (2, reason.replace("67108864", "32768").replace("shaderInt8", "other")),
            ):
                with self.assertRaises(Problem):
                    checks.result(mode, code, log + "\n" + extra)

    def test_only_the_expected_late_pixel_error_counts(self):
        log = "\n".join(checks.expected("corrupt"))
        self.assertEqual(checks.result("corrupt", 2, log), checks.CORRUPT)
        for bad in (
            log.replace("texture pixel", "completion"),
            log.splitlines()[-1],
            log.replace("80402010", "ffffffff"),
        ):
            with self.assertRaises(Problem):
                checks.result("corrupt", 2, bad)

    def test_report_checks_the_exact_source_pair_and_every_backend(self):
        report = read_json(SAVED)
        checks.verify(report)
        for key in ("library_sha256", "inputs", "stock_compile_diagnostics", "sources_sha256"):
            with self.assertRaises(Problem):
                checks.verify({**report, key: None})
        shortened = {**report, "runs": report["runs"][:3]}
        checks.verify(shortened, (4096,))
        with self.assertRaises(Problem):
            checks.verify(shortened)
        damaged = deepcopy(report)
        damaged["runs"][-1]["cases"]["small"] = checks.REFUSED
        with self.assertRaises(Problem):
            checks.verify(damaged)
