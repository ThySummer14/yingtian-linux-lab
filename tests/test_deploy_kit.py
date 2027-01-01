"""Checks that travel with the tool. No SDK, ADB, download or host GPU required."""

import copy
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from deploy import assets, backup, bundle, graphics, guide, kit, pack
from deploy.__main__ import main
from deploy.common import Problem
from deploy.lab import collect, release, verify


class Temp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)


class PortableTests(Temp):
    def test_relocated_tool_validates_itself_and_preserves_user_files(self):
        dest = self.root / "工具 A"
        with patch("urllib.request.build_opener", side_effect=AssertionError):
            summary = kit.make(dest, "tool", None, None)
        self.assertEqual(summary["files"], 4)
        self.assertEqual((dest / "yingtian.pyz").read_bytes(), pack.build())
        self.assertTrue(os.access(dest / kit.START, os.X_OK))
        self.assertIn("python3 yingtian.pyz", (dest / "预览.html").read_text())
        self.assertNotIn("python3 -m deploy", (dest / "预览.html").read_text())
        new = self.root / "副本"
        dest.rename(new)
        (new / "personal").write_text("unrelated")
        run = subprocess.run(
            [sys.executable, "-IB", "yingtian.pyz", "check-kit", ".", "--json"],
            cwd=new,
            text=True,
            capture_output=True,
            timeout=15,
            check=True,
        )
        self.assertEqual(json.loads(run.stdout), summary)
        self.assertEqual((new / "personal").read_text(), "unrelated")
        self.assertNotIn("personal", (new / "manifest.json").read_text())
        with self.assertRaises(Problem):
            kit.make(new, "tool", None, None)

    def test_forged_manifest_cannot_replace_launcher(self):
        dest = self.root / "kit"
        kit.make(dest, "tool", None, None)
        (dest / kit.START).write_bytes(b"bad")
        meta = dest / "manifest.json"
        data = json.loads(meta.read_text())
        data["files"][kit.START] = {"bytes": 3, "sha256": hashlib.sha256(b"bad").hexdigest()}
        meta.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        with self.assertRaises(Problem):
            kit.verify(dest)

    def test_app_pack_requires_exact_upstream_material(self):
        dest = self.root / "kit"
        with self.assertRaises(Problem):
            kit.make(dest, "apps", self.root, self.root)
        self.assertFalse(dest.exists())

    def test_backup_avoids_home_and_hidden_roots(self):
        root = self.root
        (root / "work.txt").write_text("x")
        hidden = root / ".hidden"
        hidden.mkdir()
        (hidden / "sample.txt").write_text("data")
        with patch.object(Path, "home", return_value=root):
            for source in (root, hidden, Path("/")):
                with (
                    self.assertRaises(Problem),
                    patch.object(backup, "local_index", side_effect=AssertionError),
                ):
                    backup.backup_local(source, root / "test")

    def test_no_write_or_network_flag_abbreviations(self):
        with patch("deploy.device.Bridge", side_effect=AssertionError), redirect_stderr(io.StringIO()):
            for args in (
                ("install", "switcher", "--appl"),
                ("restore", "x", "--to-device", "--app"),
                ("prepare", "--fet"),
                ("linux-cache", "--fetc"),
            ):
                with self.assertRaises(SystemExit) as raised:
                    main(args)
                self.assertEqual(raised.exception.code, 2)

    def test_guide_rejects_piped_commands(self):
        with patch("sys.stdin", io.StringIO("7\n1\n安装 idroid\n")), redirect_stderr(io.StringIO()):
            self.assertEqual(main(["guide"]), 2)

    def test_guide_cancels_without_explicit_consent(self):
        with (
            patch("builtins.input", side_effect=["1", "yes"]),
            patch("deploy.device.Bridge") as bridge,
            patch("deploy.install.install", return_value={"state": "preview"}) as action,
            redirect_stdout(io.StringIO()),
        ):
            guide.ask_install()
            action.assert_called_once_with(
                bridge.return_value.connect.return_value, assets.DEFAULT_CACHE, "idroid"
            )

    def test_guide_rechecks_same_target(self):
        with (
            patch("builtins.input", side_effect=["1", "安装 idroid"]),
            patch("deploy.device.Bridge") as bridge,
            patch("deploy.install.install", return_value={"state": "preview"}) as action,
            redirect_stdout(io.StringIO()),
        ):
            bridge.return_value.connect.return_value.same.side_effect = Problem("disconnected")
            with self.assertRaises(Problem):
                guide.ask_install()
            self.assertEqual(action.call_count, 1)


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.data = b"abcdEFGHijklM"
        self.item = dict(
            assets.CATALOG["idroid"], size=len(self.data), sha256=hashlib.sha256(self.data).hexdigest()
        )

    def stream(self, request, timeout):
        value = request.get_header("Range")
        start, end = [int(x) for x in value.split("=")[1].split("-")]
        out = io.BytesIO(self.data[start : end + 1])
        out.status = 206
        out.headers = {"Content-Range": f"bytes {start}-{end}/{len(self.data)}"}
        return out

    @patch("deploy.assets.BLOCK", 4)
    def test_partial_network_retry_and_final_checksum(self):
        attempts = []

        def reply(request, timeout):
            key = request.get_header("Range")
            attempts.append(key)
            if key == "bytes=4-7" and attempts.count(key) == 1:
                raise TimeoutError
            return self.stream(request, timeout)

        with patch("urllib.request.build_opener") as openers:
            openers.return_value.open.side_effect = reply
            self.assertEqual(assets.download(self.item), self.data)
            self.assertEqual(attempts.count("bytes=4-7"), 2)
            self.assertEqual(attempts.count("bytes=8-11"), 1)
            with self.assertRaises(Problem):
                assets.download(dict(self.item, sha256="0" * 64))

    @patch("deploy.assets.BLOCK", 4)
    def test_wrong_range_header_or_length_fails(self):
        for mode in ("range", "size"):

            def reply(request, timeout, mode=mode):
                response = self.stream(request, timeout)
                if mode == "range":
                    response.headers["Content-Range"] = "bytes 1-4/13"
                else:
                    response.truncate(1)
                return response

            with patch("urllib.request.build_opener") as openers:
                openers.return_value.open.side_effect = reply
                with self.assertRaises(Problem):
                    assets.download(self.item)

    def test_fallback_full_response_is_verified(self):
        response = io.BytesIO(self.data)
        response.status = 200
        with patch("urllib.request.build_opener") as openers, patch("deploy.assets.BLOCK", 4):
            openers.return_value.open.return_value = response
            self.assertEqual(assets.download(self.item), self.data)
            self.assertEqual(openers.return_value.open.call_count, 1)


class ProbeTests(Temp):
    def test_database_without_executing_pacman(self):
        local = self.root / "local"
        local.mkdir()
        (local / "ALPM_DB_VERSION").write_text("9")
        for name in ("pacman", "filesystem", "git", "private-demo"):
            folder = local / (name + "-1-1")
            folder.mkdir()
            (folder / "desc").write_text(f"%NAME%\n{name}\n\n%VERSION%\n1-1\n")
        with patch("subprocess.run", side_effect=AssertionError):
            groups = bundle.installed(self.root)
            self.assertNotIn("git", groups["extras"]["missing"])
            self.assertNotIn("private-demo", str(groups))
        (local / "bad").symlink_to(local / "pacman-1-1")
        with self.assertRaises(Problem):
            bundle.installed(self.root)

    def test_cpu_behind_bridge_does_not_count_as_acceleration(self):
        raw = """GPU0:
 deviceType = PHYSICAL_DEVICE_TYPE_CPU
 deviceName = UNDISCLOSED
 driverName = venus
GPU1:
 deviceName = Mali
 driverName = panvk
GPU2:
 deviceName = Virtio-GPU Venus (llvmpipe)
"""
        self.assertEqual(graphics.vulkan_summary(raw), ["software", "arm-gpu", "software"])
        self.assertEqual(graphics.driver("zink Vulkan 1.4 (Virtio-GPU Venus)"), "bridge")
        self.assertEqual(graphics.driver("unknown renderer"), "unknown")

    def test_readback_errors_are_not_a_pass(self):
        with (
            patch("sys.platform", "linux"),
            patch("os.geteuid", return_value=1000),
            patch("shutil.which", return_value=None),
            redirect_stdout(io.StringIO()),
        ):
            for value in (
                {"renderer": "software", "mismatches": [0, 1, 0]},
                {"renderer": "secret", "mismatches": [0, 0, 0]},
                {"renderer": "software", "mismatches": [0, False, 0]},
                [],
            ):
                with patch("deploy.graphics.probe", return_value=("ok", json.dumps(value))):
                    self.assertEqual(main(["linux-graphics"]), 3)

    def test_damaged_linux_evidence_is_rejected(self):
        stored = json.loads((verify.EVIDENCE / "linux.json").read_text())
        record = dict(bundle.LOCK, base_inventory=stored["base_inventory"], userspace=stored["userspace"])
        self.assertEqual(verify.linux(record), stored)
        for block in ("userspace", "names", "packages", "signature", "base_inventory"):
            data = copy.deepcopy(record)
            data[block] = {}
            with self.assertRaises(Problem):
                verify.linux(data)
        data = copy.deepcopy(record)
        data["userspace"]["probes"]["edit_run_stage"]["exit"] = False
        with self.assertRaises(Problem):
            verify.linux(data)

    def test_changed_certificate_or_incorrect_gpu_comparison_is_rejected(self):
        record = json.loads((verify.EVIDENCE / "idroid-release.json").read_text())
        release.check(record)
        with self.assertRaises(Problem):
            release.check({**record, "certificate": "a" * 64})
        record["libraries"]["libvulkan_panfrost.so"]["same_as_0151"] = False
        with self.assertRaises(Problem):
            release.check(record)

    def test_collection_rejects_stale_builds_and_mislabeled_pages(self):
        folder = self.root / "deploy-android-sample"
        folder.mkdir()
        trial = (verify.EVIDENCE / "android-host-macos.json").read_bytes()
        (folder / "android.json").write_bytes(trial)
        (folder / "yingtian.pyz").write_bytes(b"older build")
        out = self.root / "out"
        with self.assertRaisesRegex(Problem, "found 0"):
            collect.collect(self.root, None, out)
        self.assertFalse(out.exists())
        data = json.loads(trial)
        with self.assertRaises(Problem):
            verify.android(data, "host", "macOS", 16384)
        with self.assertRaises(Problem):
            collect.checked_record("android", {**data, "device": {**data["device"], "page_bytes": 8192}})

    def test_android_or_desktop_evidence_needs_controls(self):
        record = json.loads((verify.EVIDENCE / "android-host-macos.json").read_text())
        record["packages"]["switcher"]["replace_refused"] = False
        with self.assertRaises(Problem):
            verify.android(record, "host", "macOS")
        record = json.loads((verify.EVIDENCE / "desktop-stable.json").read_text())
        record["terminal"]["counter_delta"]["success"] = 1
        with self.assertRaises(Problem):
            verify.desktop(record, "stable")


class WelcomeTests(unittest.TestCase):
    def test_release_prompt_needs_own_title_and_buttons(self):
        from deploy.lab.android import release_dialog

        current = assets.CATALOG["idroid"]["tag"].lstrip("v")
        text = f"iDroid 0.19.1 is available (this is {current})"
        self.assertTrue(release_dialog([text, "Notes", "Download", "Skip this version"]))
        self.assertTrue(release_dialog([text, "Later", "Download", "Skip this version"]))
        self.assertFalse(release_dialog([text, "Download", "Confirm"]))
        self.assertFalse(release_dialog(["Other app", "Download", "Later"]))
        self.assertFalse(release_dialog([text + "!", "Download", "Later"]))
        self.assertFalse(release_dialog(["Welcome to iDroid", text, "Download", "Later"]))

    def test_checked_row_must_contain_the_requested_label(self):
        from deploy.lab.android import selected

        tree = [
            {"text": "macOS 27.2.1", "bounds": "[3,25][20,36]"},
            {"text": "iPadOS 27.2.1", "bounds": "[3,3][20,15]"},
            {"bounds": "[2,2][30,20]", "checked": "true"},
        ]
        self.assertTrue(selected(tree, "iPadOS"))
        self.assertFalse(selected(tree, "macOS"))
        self.assertFalse(selected(tree + tree, "iPadOS"))

    def test_transient_welcome_and_truncated_label_are_not_tapped(self):
        from deploy.lab.android import welcome_data

        partial = ["Welcome to iDroid", "Start", "iPadOS 27.2.1", "macOS 27.2.1"]
        self.assertIsNone(welcome_data(partial, "macOS"))
        self.assertEqual(welcome_data([*partial, "MacBook Air · 13.7 GB to download"], "macOS"), "13.7 GB")


class LinkageTests(Temp):
    def metadata(self, path, tag, major):
        # Minimal non-runnable metadata only. No code or program headers.
        import struct

        from deploy import linkage

        header = bytearray(64)
        header[:7] = b"\x7fELF\x02\x01\x01"
        struct.pack_into("<HH", header, 16, 3, 183)
        struct.pack_into("<Q", header, 40, 64)
        struct.pack_into("<HH", header, 58, linkage.SECTION.size, 3)
        strings = b"\0libdisplay-info.so." + str(major).encode() + b"\0"
        table = linkage.DYNAMIC.pack(tag, 1) + bytes(linkage.DYNAMIC.size)
        section = linkage.SECTION
        start = len(header) + 3 * section.size
        dynamic = section.pack(0, 6, 0, 0, start, len(table), 2, 0, 8, 16)
        names = section.pack(0, 3, 0, 0, start + len(table), len(strings), 0, 0, 1, 0)
        path.write_bytes(header + bytes(section.size) + dynamic + names + table + strings)

    def test_library_name_does_not_substitute_for_version(self):
        from deploy import linkage

        self.metadata(self.root / linkage.CLIENT, linkage.NEEDED, 3)
        newer = self.root / "libdisplay-info.so.4"
        older = self.root / "libdisplay-info.so.3"
        self.metadata(newer, linkage.SONAME, 4)
        self.assertEqual(linkage.scan(self.root), {"state": "missing", "requires": 3, "available": [4]})
        older.symlink_to(newer.name)
        self.assertEqual(linkage.scan(self.root)["state"], "different")
        self.metadata(self.root / linkage.CLIENT, linkage.NEEDED, 4)
        self.assertEqual(linkage.scan(self.root)["state"], "matched")
        self.metadata(self.root / linkage.CLIENT, linkage.SONAME, 3)
        self.assertEqual(linkage.scan(self.root)["state"], "not-needed")

    def test_missing_inputs_and_partial_record(self):
        from deploy import linkage

        self.assertEqual(linkage.scan(self.root)["state"], "no-client")
        path = self.root / linkage.CLIENT
        path.write_bytes(b"libdisplay-info.so.3\0")
        self.assertEqual(linkage.scan(self.root)["state"], "unknown")
        self.metadata(path, linkage.NEEDED, 3)
        path.write_bytes(path.read_bytes()[:-1])
        self.assertEqual(linkage.scan(self.root)["state"], "unknown")

    def test_library_outside_selected_folder_is_not_examined(self):
        from deploy import linkage

        directory = self.root / "lib"
        directory.mkdir()
        self.metadata(directory / linkage.CLIENT, linkage.NEEDED, 4)
        self.metadata(self.root / "unrelated", linkage.SONAME, 4)
        (directory / "libdisplay-info.so.4").symlink_to("../unrelated")
        self.assertEqual(linkage.scan(directory)["state"], "unknown")
