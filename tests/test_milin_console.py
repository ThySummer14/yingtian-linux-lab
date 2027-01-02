"""The static comparison must never turn missing inputs or a changed signer into success."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from continuity.milin_console import __main__ as console
from continuity.milin_console import build
from deploy.common import Problem, read_json


class ConsoleAuditTests(unittest.TestCase):
    def test_offline_record_does_not_start_tools(self):
        with patch("subprocess.run", side_effect=AssertionError("unexpected tool")):
            console.verify(read_json(console.SAVED))

    def test_only_the_release_catalog_can_be_absent(self):
        raw = b"dex\n038\x00" + bytes(104)
        files = {"classes.dex": raw, "AndroidManifest.xml": b"manifest"}
        official = {**files, build.EXTRA: b"catalog"}
        self.assertEqual(build.compare(files, official)["matching"], 2)
        with self.assertRaises(Problem):
            build.compare(official, official)
        with self.assertRaises(Problem):
            build.compare({"classes.dex": raw}, official)
        result = build.compare({**files, "AndroidManifest.xml": b"changed"}, official)
        self.assertEqual(result["different"], ["AndroidManifest.xml"])

    def test_signature_checks_are_not_a_digest_only_test(self):
        text = (
            "Number of signers: 1\n"
            f"V3.0 Signer: certificate SHA-256 digest: {build.SIGNER}\n"
            "Verified using v2 scheme (APK Signature Scheme v2): true\n"
            "Verified using v3 scheme (APK Signature Scheme v3): true\n"
        )
        self.assertTrue(build.certificate(text)["v3"])
        for bad in (
            text.replace("true", "false", 1),
            text.replace(build.SIGNER, "0" * 64),
            text.replace("signers: 1", "signers: 2"),
            text + text,
        ):
            with self.assertRaises(Problem):
                build.certificate(bad)

    def test_wrong_code_permission_or_signer_stops_audit(self):
        saved = read_json(console.SAVED)
        for path in [
            ("runs", "match", "dex_sha256"),
            ("previous", "certificate_sha256"),
            ("signed", "permissions"),
            ("javac", 1),
            ("official_entries", "assets/session-update.sh"),
        ]:
            record = deepcopy(saved)
            node = record
            for name in path[:-1]:
                node = node[name]
            node[path[-1]] = "different"
            with self.subTest(path=path), self.assertRaises(Problem):
                console.verify(record)

    def test_bad_archive_rejected_before_compilation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / build.ARCHIVE
            path.write_bytes(b"wrong revision")
            with self.assertRaises(Problem):
                build.checked(path, build.ARCHIVE)
