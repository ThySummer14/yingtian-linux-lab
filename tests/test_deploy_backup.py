"""Incomplete backups, ambiguous device readings and accidental overwrites must stop here."""

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from comparison import witness
from deploy import backup, diagnostics
from deploy.common import Problem, publish


class BackupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "导出"
        self.target = self.root / "new"
        self.result = self.root / "已恢复"
        self.source.mkdir()
        (self.source / "空目录").mkdir()
        (self.source / "文件 单引号'带空格").write_bytes(b"\x00hello-world\n")
        (self.source / "a").write_bytes(b"")

    def test_roundtrip(self):
        info = backup.backup_local(self.source, self.target)
        self.assertEqual(info, {"files": 2, "bytes": 13})
        self.assertEqual(info, backup.restore_local(self.target, self.result))
        self.assertEqual(
            backup.describe(backup.local_index(self.source)), backup.describe(backup.local_index(self.result))
        )

    def test_existing_directories_never_overwritten(self):
        backup.backup_local(self.source, self.target)
        self.result.mkdir()
        marker = self.result / "a"
        marker.write_bytes(b"existing")
        with self.assertRaises(Problem):
            backup.restore_local(self.target, self.result)
        with self.assertRaises(Problem):
            backup.backup_local(self.source, self.target)
        self.assertEqual(marker.read_bytes(), b"existing")

    def test_tamper_fails_before_restore(self):
        backup.backup_local(self.source, self.target)
        (self.target / "files/a").write_bytes(b"changed")
        with self.assertRaises(Problem):
            backup.restore_local(self.target, self.result)
        self.assertFalse(self.result.exists())

    def test_altered_inventory_is_detected(self):
        backup.backup_local(self.source, self.target)
        (self.target / "manifest.json").write_text('{"entries":[]}')
        with self.assertRaises(Problem):
            backup.check_backup(self.target)

    def test_unexpected_file_or_symlink_rejected(self):
        backup.backup_local(self.source, self.target)
        (self.target / "files" / "additional").symlink_to(self.source / "a")
        with self.assertRaises(Problem):
            backup.restore_local(self.target, self.result)
        self.assertFalse(self.result.exists())

    def test_hidden_or_key_material_is_not_backed_up(self):
        for name in (".env", "local.key", "id_rsa", "secrets.p12", "token.json"):
            with self.assertRaises(Problem):
                backup.relative(name)

    def test_nested_backup_and_symlink_are_rejected(self):
        with self.assertRaises(Problem):
            backup.backup_local(self.source, self.source / "b")
        (self.source / "link").symlink_to(self.source / "a")
        with self.assertRaises(Problem):
            backup.backup_local(self.source, self.target)
        self.assertFalse(self.target.exists())

    def test_finder_metadata_is_not_a_changed_export(self):
        backup.backup_local(self.source, self.target)
        for name in (".DS_Store", "files/.DS_Store"):
            (self.target / name).write_bytes(b"finder")
        backup.restore_local(self.target, self.result)
        self.assertFalse((self.result / ".DS_Store").exists())
        (self.target / "files/.other").write_bytes(b"unsafe")
        with self.assertRaises(Problem):
            backup.check_backup(self.target)

    def test_too_little_room_stops_before_copy(self):
        with patch.object(backup.shutil, "disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaises(Problem):
                backup.backup_local(self.source, self.target)
        self.assertFalse(self.target.exists())

    def test_interrupted_copy_is_not_restorable(self):
        with (
            patch.object(backup, "transfer_local", side_effect=OSError("write interrupted")),
            self.assertRaises(OSError),
        ):
            backup.backup_local(self.source, self.target)
        self.assertFalse((self.target / "manifest.sha256").exists())
        with self.assertRaises(Problem):
            backup.restore_local(self.target, self.result)

    def test_fallback_on_drives_without_hard_links(self):
        import errno

        with patch("os.link", side_effect=OSError(errno.ENOTSUP, "no hard links")):
            backup.backup_local(self.source, self.target)
            backup.restore_local(self.target, self.result)
            self.assertEqual(
                backup.describe(backup.local_index(self.source)),
                backup.describe(backup.local_index(self.result)),
            )
            with self.assertRaises(Problem):
                publish(self.target / "manifest.json", b"changed")
            backup.check_backup(self.target)

    def test_published_output_exclusive(self):
        file = self.root / "brand-new"
        publish(file, b"keep")
        with self.assertRaises(Problem):
            publish(file, b"bad")
        self.assertEqual(file.read_bytes(), b"keep")

    def test_device_paths_are_confined(self):
        self.assertTrue(backup.safe_folder("Documents/测试 A").endswith("/0/Documents/测试 A"))
        for item in (
            "Documents",
            "Android/data",
            "Pictures/../secrets",
            "Documents//shared",
            "/sdcard/Pictures/x",
            "Documents/a\nb",
            "Pictures/./child",
            "Documents/evil\\x",
            "Download/.hidden",
        ):
            with self.assertRaises(Problem):
                backup.safe_folder(item)

    def test_case_and_unicode_collision(self):
        with self.assertRaises(Problem):
            backup.validate_tree({"A": ("file", 1), "a": ("file", 2)})
        tree = {}
        backup.register(tree, "é", "file", 1)
        with self.assertRaises(Problem):
            backup.register(tree, "e\u0301", "file", 2)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.sample = self.folder / "test.json"

    def test_missing_is_not_zero(self):
        a = witness.snapshot(self.folder)
        self.sample.write_text(json.dumps({"before": a, "after": a}))
        summary = diagnostics.review_linux(self.sample)
        self.assertEqual(summary["suspend"], "unknown")
        self.assertIn("gpu_max", summary["power_unknown"])

    def test_failed_resume_and_bad_summary(self):
        before = witness.snapshot(self.folder)
        after = witness.snapshot(self.folder)
        before["suspend"] = {"success": 1, "fail": 0}
        after["suspend"] = {"success": 2, "fail": 1}
        obj = {"before": before, "after": after}
        self.sample.write_text(json.dumps(obj))
        self.assertEqual(diagnostics.review_linux(self.sample)["suspend"], "some-failed")
        self.sample.write_text(json.dumps({**obj, "comparison": {"suspend": "recorded"}}))
        with self.assertRaises(Problem):
            diagnostics.review_linux(self.sample)

    def test_zipped_log_does_not_echo_a_private_name(self):
        path = self.folder / "test.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("device.txt", "PRIVATE_FIXTURE")
            z.writestr("ignored.txt", "PRIVATE_FIXTURE")
        self.assertNotIn("PRIVATE_FIXTURE", str(diagnostics.idroid_zip(path)))

    def test_unrelated_zip_rejected(self):
        path = self.folder / "test.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("../outside", "bad")
        with self.assertRaises(Problem):
            diagnostics.idroid_zip(path)
        self.assertFalse((self.folder / "outside").exists())
