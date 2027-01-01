"""Offline safety controls. No live ADB server or lab cache is needed."""

import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from deploy import assets, bundle, device, install, pack, plan, report
from deploy.__main__ import main
from deploy.common import Problem, json_text, publish


class DeviceTests(unittest.TestCase):
    def test_status_fields_are_strict(self):
        self.assertEqual(device.display_size("Physical size: 3408x2272\nOverride size: 900x1440"), "900x1440")
        self.assertIsNone(device.display_size("Physical size: 3408x2272\nsource: private"))
        self.assertEqual(device.battery_temperature("316"), 316)
        self.assertIsNone(device.battery_temperature("unknown"))
        self.assertIsNone(device.battery_temperature("56000"))

    def test_wifi_state_does_not_stand_in_for_input_or_connectivity(self):
        before = plan.example("reference")
        after = dict(before, input_service=False, wifi_enabled=False, battery_percent=77, battery_deci_c=318)
        delta = plan.compare(before, after)
        self.assertFalse(delta["services"])
        self.assertEqual(delta["changed"], ["input_service", "wifi_enabled"])
        self.assertEqual(delta["battery_points"], -5)
        self.assertEqual(delta["temperature_deci_c"], 2)
        self.assertIn("Wi-Fi 开关", report.delta(delta))
        self.assertIsNone(plan.compare(before, dict(before, battery_percent=None))["battery_points"])

    def test_transport_is_required_for_multiple_devices(self):
        state = device.connections(
            "List of devices attached\nPERSONAL device model:NotPublic transport_id:3\n"
            "OTHER unauthorized transport_id:8"
        )
        with self.assertRaises(Problem) as exc:
            device.select(state)
        self.assertNotIn("PERSONAL", str(exc.exception))
        self.assertEqual(device.select(state, 3), (3, "PERSONAL"))
        for key in (2, 8):
            with self.assertRaises(Problem):
                device.select(state, key)

    def test_unready_unknown_and_duplicate_ids(self):
        for state in ({}, {1: ("bad", "offline")}, {3: ("not-ready", "recovery")}):
            with self.assertRaises(Problem):
                device.select(state)
        for text in (
            "not-a-server",
            "List of devices attached\na device\n",
            "List of devices attached\na device transport_id:1\nb device transport_id:1",
        ):
            with self.assertRaises(Problem):
                device.connections(text)

    def test_transport_reuse_never_retargets(self):
        bridge = Mock()
        d = device.Device(bridge, 2, "private")
        bridge.devices.return_value = {2: ("other", "device")}
        with self.assertRaises(Problem):
            d.same()
        self.assertEqual(d.args("true"), ["-t", "2", "shell", "-T", "true"])

    def test_only_specific_fields_survive(self):
        props = {k: "unrelated-identifying-data" for k in device.PROPS}
        props.update(
            codename="YINGTIAN",
            maker="xiaomi",
            abi="arm64-v8a",
            user="0",
            api="37",
            build=plan.FIRMWARE_NOTE,
            hyperos="OS4.0.22.0.XBMCNXM",
            emulator="1",
        )
        out = device.identity(props)
        self.assertNotIn("identifying", json_text(out))
        self.assertEqual(out["device"], "yingtian")
        self.assertIsNone(out["firmware"])
        self.assertTrue(out["emulator"])
        self.assertTrue(install.restrictions(out))

    def test_capacity_and_lse(self):
        self.assertEqual(device.free_space("header\n/disk 100 70 30 70% /data/user/0"), 30)
        self.assertIsNone(device.free_space("header\n/disk 100 70 30 70% /system"))
        self.assertEqual(device.memory("MemTotal:    2048 kB"), 2048)
        self.assertIsNone(device.memory("MemTotal: -3 kB"))
        self.assertTrue(device.atomics("Features : crc32 atomics"))
        self.assertFalse(device.atomics("Features : atomics\nFeatures : crc32"))
        self.assertIsNone(device.atomics("permission denied"))

    def test_gpu_summary_drops_noncapability_fields(self):
        v = {
            "devices": [
                {
                    "features": {"shaderInt64": True},
                    "properties": {"deviceName": "private", "limits": {"maxComputeWorkGroupInvocations": 1024}},
                }
            ]
        }
        summary = device.gpu(json.dumps(v))
        self.assertEqual(summary[0]["max_compute_invocations"], 1024)
        self.assertNotIn("private", str(summary))
        self.assertEqual(device.gpu("{}"), [])
        self.assertEqual(device.gpu("broken"), [])

    def test_unknown_package_result_is_not_absence(self):
        d = device.Device(Mock(), 1, "local")
        d.shell = Mock(
            side_effect=[(1, ""), (0, "unknown"), (0, "package:dev.idroid.panel versionCode:2"), (0, "")]
        )
        for state in ("unknown", "unknown", "different", "absent"):
            self.assertEqual(d.package("idroid"), state)

    def test_same_version_path_and_digest_checked(self):
        d = device.Device(Mock(), 1, "local")
        code = assets.CATALOG["idroid"]["version_code"]
        d.shell = Mock(return_value=(0, f"package:dev.idroid.panel versionCode:{code}"))
        d.query = Mock(
            side_effect=[
                "package:/data/app/base;bad/base.apk",
                "package:/data/app/ok/base.apk",
                "0" * 64,
                "package:/data/app/ok/base.apk",
                assets.CATALOG["idroid"]["sha256"],
            ]
        )
        for state in ("unknown", "different", "exact"):
            self.assertEqual(d.package("idroid"), state)
        self.assertTrue(all(";" not in a.args[0] for a in d.query.call_args_list))


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.info = plan.example("reference")
        self.dev = Mock()
        self.dev.scan.return_value = self.info
        self.dev.properties.return_value = self.info
        self.dev.shell.return_value = (0, "Success")
        self.payload = patch.object(assets, "read", return_value=b"checked")
        self.mock_read = self.payload.start()
        self.addCleanup(self.payload.stop)

    def test_dry_run_performs_no_write(self):
        self.assertEqual(install.install(self.dev, None, "idroid")["state"], "preview")
        self.dev.shell.assert_not_called()

    def test_wrong_device_and_unready_block_before_loading(self):
        for key, value in (
            ("device", "other"),
            ("maker", None),
            ("abi", "other"),
            ("owner", False),
            ("surface", None),
            ("booted", False),
            ("zygote", False),
            ("api", 24),
            ("emulator", True),
            ("free_kib", 1),
        ):
            self.dev.scan.return_value = {**self.info, key: value}
            with self.assertRaises(Problem):
                install.install(self.dev, None, "idroid", True)
        self.mock_read.assert_not_called()
        self.dev.shell.assert_not_called()

    def test_existing_package_never_overwritten(self):
        for value in ("unknown", "different"):
            self.info["packages"]["idroid"] = value
            with self.assertRaises(Problem):
                install.install(self.dev, None, "idroid", True)
        self.info["packages"]["idroid"] = "exact"
        self.assertEqual(install.install(self.dev, None, "idroid", True)["state"], "already-installed")
        self.dev.shell.assert_not_called()

    def test_check_fresh_identity_and_package_before_writing(self):
        self.dev.properties.return_value = {**self.info, "firmware": None}
        with self.assertRaises(Problem):
            install.install(self.dev, None, "switcher", True)
        self.dev.properties.return_value = self.info
        self.dev.package.return_value = "different"
        with self.assertRaises(Problem):
            install.install(self.dev, None, "switcher", True)
        self.dev.shell.assert_not_called()

    def test_failed_install_returns_no_raw_response(self):
        self.dev.package.return_value = "absent"
        self.dev.shell.return_value = (1, "[INSTALL_FAILED_USER_RESTRICTED] secret-response")
        with self.assertRaises(Problem) as exc:
            install.install(self.dev, None, "idroid", True)
        self.assertNotIn("secret-response", str(exc.exception))
        self.assertIn("INSTALL_FAILED", str(exc.exception))

    def test_success_requires_independent_readback(self):
        self.dev.package.return_value = "absent"
        with self.assertRaises(Problem):
            install.install(self.dev, None, "idroid", True)
        self.dev.package.side_effect = ["absent", "exact"]
        self.assertEqual(install.install(self.dev, None, "idroid", True)["state"], "verified")
        self.assertEqual(self.dev.shell.call_args.args, ("cmd package install -R --user 0 -S 7",))
        self.assertEqual(self.dev.shell.call_args.kwargs["payload"], b"checked")


class LocalCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "cache"

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(v) for v in args])
        return code, out.getvalue(), err.getvalue()


class ReleaseChecks(LocalCase):
    def test_matches_existing_inputs(self):
        base = Path(__file__).resolve().parents[1]
        apple = json.loads((base / "deploy/evidence/idroid-release.json").read_text())
        self.assertEqual(assets.CATALOG["idroid"]["version_code"], int(apple["app"]["versionCode"]))
        self.assertEqual(assets.CATALOG["idroid"]["certificate"], apple["certificate"])
        linux = json.loads((base / "comparison/inputs.json").read_text())
        for k, source in (
            ("idroid", apple),
            ("linux", linux["archives"]["release.zip"]),
            ("switcher", linux["apk"]),
        ):
            meta = assets.CATALOG[k]
            self.assertEqual(assets.urls(meta)[0], source["url"])
            self.assertEqual(meta["sha256"], source["sha256"])
            self.assertEqual(meta["asset"], source["asset_id"])

    def test_wrong_cache_is_not_replaced_or_contacted(self):
        path = self.cache / assets.CATALOG["idroid"]["name"]
        publish(path, b"wrong APK")
        with patch("urllib.request.build_opener") as net:
            with self.assertRaises(Problem):
                assets.read(self.cache, "idroid", True)
            net.assert_not_called()
        self.assertEqual(path.read_bytes(), b"wrong APK")
        self.assertEqual(assets.status(self.cache)["idroid"], "invalid")

    def test_missing_cached_assets_are_not_downloaded(self):
        with patch("urllib.request.build_opener") as net:
            self.assertEqual(self.invoke("prepare", "--cache", self.cache)[0], 2)
            self.assertEqual(self.invoke("linux-cache", "--dest", self.cache, "--json")[0], 3)
            net.assert_not_called()
        self.assertFalse(self.cache.exists())

    def test_unsafe_member(self):
        for name in ("../escape", "/absolute", "scripts/../../bad", "a\\x", "./bad"):
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as z:
                z.writestr(assets.CATALOG["linux"]["name"][:-4] + "/" + name, b"bad")
            with zipfile.ZipFile(data) as z, self.assertRaises(Problem):
                next(assets.release_files(z))

    def test_staged_files_must_match_original(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            for p in ("o3-native", "o3-drm-session", "install.sh", "build-rootfs.sh", "update-o3.sh"):
                z.writestr(assets.CATALOG["linux"]["name"][:-4] + "/scripts/" + p, b"content")
        target = self.root / "stage"

        def raw(cache, key):
            return data.getvalue() if key == "linux" else b"fixture"

        fixture = {**assets.CATALOG["switcher"], "sha256": hashlib.sha256(b"fixture").hexdigest()}
        with patch.object(assets, "read", raw), patch.dict(assets.CATALOG, {"switcher": fixture}):
            self.assertEqual(assets.stage_linux(self.cache, target)["files"], 6)
            with self.assertRaises(Problem):
                assets.stage_linux(self.cache, target)
            path = target / "scripts/install.sh"
            path.write_bytes(b"changed")
            listing = target / "yingtian-files.json"
            obj = json.loads(listing.read_text())
            obj["scripts/install.sh"] = hashlib.sha256(path.read_bytes()).hexdigest()
            listing.write_text(json_text(obj))
            with self.assertRaises(Problem):
                assets.check_stage(self.cache, target)

    def test_signature_fingerprint_matters(self):
        item = assets.CATALOG["idroid"]
        with patch("subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess(
                [], 0, b"Signer #1 certificate SHA-256 digest: " + b"0" * 64
            )
            with self.assertRaises(Problem):
                assets.certificate(b"data", item, "apksigner")
            run.return_value.stdout = (
                b"V3.0 Signer: certificate SHA-256 digest: " + item["certificate"].encode()
            )
            self.assertEqual(assets.certificate(b"data", item, "apksigner"), item["certificate"])

    def test_package_manifest_consistency(self):
        packages = bundle.inventory("packages")
        stats = bundle.LOCK["resolve"]["combined"]
        self.assertEqual(len(packages), stats["count"])
        self.assertEqual(sum(p[0] for p in packages.values()), stats["download_bytes"])
        self.assertEqual(len(bundle.inventory("all")), 625)
        self.assertTrue(all(url.startswith("https://") for _, _, urls in packages.values() for url in urls))

    def test_bounded_download_detects_aborted_or_long_input(self):
        path = self.root / "one.pkg"
        good = b"expected"
        sha = hashlib.sha256(good).hexdigest()
        for bad in (b"too", b"mismatch", good + b"trailing"):
            self.assertFalse(bundle.transfer(io.BytesIO(bad), path, len(good), sha))
            self.assertFalse(path.exists())
        self.assertTrue(bundle.transfer(io.BytesIO(good), path, len(good), sha))
        self.assertEqual(path.read_bytes(), good)

    def test_offline_audit_stops_on_existing_corruption(self):
        self.cache.mkdir()
        name = next(iter(bundle.ARCH))
        path = self.cache / name
        path.write_bytes(b"existing")
        self.assertEqual(bundle.audit(self.cache, "base")["failures"][name], "invalid")
        self.assertEqual(path.read_bytes(), b"existing")

    def test_untrusted_redirect(self):
        for obj in (assets.ReleaseRedirect(), bundle.MirrorRedirect()):
            for url in ("http://github.com/edit", "https://example.net/", "https://user@github.com/"):
                with self.assertRaises(Problem):
                    obj.redirect_request(None, None, 302, "", {}, url)


class ReportTests(LocalCase):
    def test_demo_never_uses_adb(self):
        with (
            patch("deploy.device.Bridge", side_effect=AssertionError("device")),
            patch("socket.getaddrinfo", side_effect=AssertionError("network")),
        ):
            for name in plan.CASES:
                path = self.root / name
                code, _, err = self.invoke("demo", "--case", name, "--cache", self.cache, "--output", path)
                self.assertEqual(code, 0, err)
                data = json.loads((path / "plan.json").read_text())
                self.assertEqual([r["slug"] for r in data["routes"]], ["linux", "macos", "ipados"])
                self.assertNotIn("ok", {r["status"] for r in data["routes"]})
                html = (path / "index.html").read_text()
                self.assertIn("示例数据", html)
                self.assertNotIn("@@", html)
                self.assertNotIn("--apply", html)
                self.assertNotIn("http://", html)
                self.assertNotIn("https://", html)
                self.assertEqual(html.count('role="tabpanel"'), 3)
                self.assertNotIn("fetch(", html)

    def test_visible_pages_and_storage_match_the_same_scan(self):
        for value, shown in [(4096, "4 KiB"), (16384, "16 KiB"), (None, "未知")]:
            info = {**plan.example("reference"), "page_size": value}
            data = plan.build(plan.record(info, "adb"), assets.status(self.cache))
            page = report.render(data)
            self.assertIn("内存页大小", page)
            self.assertEqual(report.pages(info), shown)
            self.assertIn(shown, page)
            # Once in the device column and once in each of the three routes.
            self.assertEqual(page.count("137.4 GB"), 4)

    def test_route_requirements_are_distinct(self):
        info = plan.example("reference")
        info["free_kib"] = 55 * plan.GIB
        data = plan.build(plan.record(info, "adb"), assets.status(self.cache))
        self.assertEqual([r["status"] for r in data["routes"]], ["check", "stop", "check"])
        self.assertEqual(plan.graphics(info)["level"], "note")
        info["gpu"] = []
        self.assertEqual(plan.graphics(info)["level"], "check")

    def test_bad_device_suppresses_route_commands(self):
        for name in ("wrong-device", "return-failed", "limited"):
            data = plan.build(plan.record(plan.example(name), name), assets.status(self.cache))
            self.assertTrue(all(r["status"] == "stop" and not r["commands"] for r in data["routes"]))

    def test_readonly_replay_and_comparison(self):
        one = plan.example("reference")
        after = {**one, "firmware": "OS4.0.22.0.XBMCNXM", "surface": None, "gpu": []}
        first, second = self.root / "a", self.root / "b"
        publish(first, json_text(plan.record(one, "adb")))
        publish(second, json_text(plan.record(after, "adb")))
        code, out, _ = self.invoke("review", second, "--cache", self.cache, "--before", first, "--json")
        self.assertEqual(code, 0)
        result = json.loads(out)
        self.assertTrue(result["replay"])
        self.assertEqual(result["comparison"]["changed"], ["firmware"])
        self.assertFalse(result["comparison"]["services"])
        self.assertEqual(set(result["comparison"]["unknown"]), {"surface", "gpu"})
        self.assertEqual(self.invoke("demo", "--before", second, "--cache", self.cache)[0], 2)

    def test_private_fields_and_markup_in_snapshots_rejected(self):
        path = self.root / "bad"
        for extra in (
            {"serial": "private"},
            {"firmware": "<script>test()</script>"},
            {"api": True},
            {"packages": {"switcher": "absent"}},
            {"gpu": [{"state": "match"}]},
        ):
            path.write_text(json_text(plan.record({**plan.example("reference"), **extra}, "adb")))
            self.assertEqual(self.invoke("review", path, "--cache", self.cache)[0], 2)

    def test_html_escaping(self):
        data = plan.build(plan.record(plan.example("reference"), "adb"), assets.status(self.cache))
        data["device"]["firmware"] = "</dd><script>run()</script>"
        page = report.render(data)
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>run()", page)

    def test_standalone(self):
        archive = pack.build()
        self.assertEqual(archive, pack.build())
        exe = self.root / "yingtian.pyz"
        exe.write_bytes(archive)
        with zipfile.ZipFile(exe) as source:
            self.assertFalse(any(path.endswith((".apk", ".key", ".pem", ".img")) for path in source.namelist()))
        p = subprocess.run(
            [sys.executable, "-I", exe, "demo", "--output", "preview"],
            capture_output=True,
            cwd=self.root,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        html = (self.root / "preview/index.html").read_text()
        self.assertIn("python3 yingtian.pyz", html)
        self.assertNotIn(str(self.root), html)
