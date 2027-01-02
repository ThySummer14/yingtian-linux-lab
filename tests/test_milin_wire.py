"""Offline replay guards. The SDK, toolchains and physical hardware are not needed for CI."""

import io
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from continuity.milin_wire import verify


class MilinWireTests(unittest.TestCase):
    def test_three_milin_records_match_but_cannot_replace_original_anland(self):
        sample, upstream = verify.fixture(False), verify.fixture(True)
        self.assertEqual((len(sample), len(upstream)), (352, 204))
        # Same first 28 bytes in buf_info, then 72 private bytes and a separate 76-byte record.
        self.assertEqual(sample[56:84], upstream[56:84])
        self.assertEqual(sample[232:], upstream[84:])
        self.assertEqual(struct.unpack_from("<III", sample, 156), (1, 1, 2))
        self.assertEqual(
            [struct.unpack_from("<I", sample, i)[0] for i in range(232, 352, 20)], [1, 6, 13, 14, 15, 16]
        )
        with self.assertRaises(ValueError):
            verify.compare(sample, upstream)
        with self.assertRaises(ValueError):
            verify.compare(upstream, upstream)

    def test_wrong_field_cannot_pass_even_if_both_platforms_change(self):
        sample = verify.fixture(False)
        for start in (56, 92, 156, 248, 308):
            changed = bytearray(sample)
            changed[start] ^= 1
            with self.assertRaises(ValueError):
                verify.compare(changed, changed)

    def test_source_slices_keep_numbering_and_ignore_crlf(self):
        self.assertEqual(verify.lines(b"one\r\ntwo\n\nfour\r\n", (1, 1), (3, 4)), b"one\n\nfour\n")

    def test_incomplete_host_run_must_not_count_as_reproduction(self):
        prefix = "\n".join(verify.CONTROLS).encode()
        for bad in (
            b"",
            prefix,
            prefix + b"\n12 11 20 2 2",
            prefix + b"\n12 12 20 2 1",
            prefix + b"\nextra\n12 12 20 2 2",
        ):
            with self.assertRaises(ValueError):
                verify.controls(bad)

    @patch("continuity.milin_wire.verify.subprocess.run")
    def test_modified_source_stops_before_compilation_and_hides_file_paths(self, run):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "PRIVATE-FILENAME"
            path.write_bytes(b"wrong revision")
            err = io.StringIO()
            with redirect_stderr(err):
                rc = verify.main(
                    ["--sdk", str(path), "--upstream", str(path), "--release", tmp, "--toolchain", tmp]
                )
            self.assertEqual(rc, 2)
            self.assertNotIn("PRIVATE-FILENAME", err.getvalue())
            run.assert_not_called()

    def test_saved_results_are_bound_to_mock_controls_and_pins(self):
        report = json.loads((verify.HERE / "evidence.json").read_bytes())
        self.assertEqual(report["schema"], 1)
        self.assertEqual(report["source_sha256"], verify.PINS)
        self.assertEqual(set(report["fixtures"]), {*verify.ROLES, "upstream"})
        for key, digest in report["fixtures"].items():
            upstream = key == "upstream"
            raw = verify.fixture(upstream)
            self.assertEqual(verify.compare(raw, raw, upstream), digest)
        self.assertEqual(report["host_controls"], verify.CONTROLS)
        self.assertEqual(report["cross_compile"], "aarch64-linux-android30")
        self.assertEqual(
            report["synthetic"],
            {"frames": 12, "delayed_fences": 12, "touch_edges": 20, "pen_frames": 2, "pen_releases": 2},
        )
        self.assertIs(report["physical_gpu_tested"], False)
