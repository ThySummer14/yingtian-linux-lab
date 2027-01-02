"""The assistant must distinguish samples, compact records and fresh measurements."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from deploy import assets, device, inspection, milin, pack, plan, report
from deploy.__main__ import parser, run
from deploy.common import Problem, json_text


def execute(*words):
    return run(parser().parse_args(list(map(str, words))))


def native(**extra):
    return json.dumps(
        {
            "devices": [
                dict(
                    properties={"deviceName": "PRIVATE", "limits": {"maxComputeWorkGroupInvocations": 1024}},
                    features={"shaderInt64": True},
                    **extra,
                )
            ]
        }
    )


class Local(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    def scan(self, raw):
        target = device.Device(Mock(), 2, "PRIVATE")
        target.same = Mock()
        target.properties = Mock(return_value=dict(plan.example("reference"), locked=False))
        target.package = Mock(return_value="absent")

        def reply(query):
            if "/vendor/lib64" in query:
                return "yes\nunknown\nyes\nyes\nyes"
            return {
                "cmd gpu vkjson": raw,
                "getprop ro.boot.verifiedbootstate": "green",
                "getprop ro.boot.vbmeta.device_state": "locked",
            }.get(query, "")

        target.query = Mock(side_effect=reply)
        with patch.object(device, "Bridge") as bridge:
            bridge.return_value.connect.return_value = target
            data = execute("scan", "--output", self.tmp / "live", "--cache", self.tmp)
        self.assertEqual(target.same.call_count, 2)
        self.assertEqual(sum(a.args[0] == "cmd gpu vkjson" for a in target.query.call_args_list), 1)
        self.assertNotIn("PRIVATE", json_text(data))
        return data

    def test_uncorroborated_unlock_stays_unknown_after_reopening(self):
        info = self.scan(native())
        self.assertIsNone(info["device"]["locked"])
        self.assertEqual(info["inspection"]["boot"]["state"], "conflict")
        self.assertIn("矛盾", info["inspection"]["boot_summary"])
        self.assertNotIn("记录显示 Bootloader 未锁定", json_text(info))
        self.assertIsNone(info["inspection"]["milin"]["host_files"]["gles"])
        self.assertTrue(info["inspection"]["milin"]["host_files"]["vulkan"])
        for path in (self.tmp / "live").iterdir():
            self.assertNotIn("PRIVATE", path.read_text(encoding="utf8"))
        old = execute("review", self.tmp / "live/device.json", "--cache", self.tmp)
        self.assertIsNone(old["device"]["locked"])
        self.assertIn("未知", old["inspection"]["boot_summary"])
        self.assertNotIn("记录显示 Bootloader 未锁定", json_text(old))
        self.assertEqual(old["inspection"]["milin"]["host_files"], {})

    def test_duplicate_json_disagrees_with_neither_summary(self):
        raw = native().replace('"shaderInt64": true', '"shaderInt64": false, "shaderInt64": true')
        self.assertEqual(device.gpu(raw), [])
        data = self.scan(raw)
        self.assertEqual(data["device"]["gpu"], [])
        self.assertEqual(data["inspection"]["gpu"]["source"], "unreadable")
        target = self.tmp / "live/device.json"
        self.assertEqual(plan.read_record(target)["device"]["gpu"], [])
        target.write_text(target.read_text().replace('"schema": 1', '"schema": 1,"schema":1'))
        with self.assertRaises(Problem):
            plan.read_record(target)

    def test_reject_model_or_source_mismatch(self):
        info = plan.example("reference")
        before = plan.record(info, "adb")
        for doc in (plan.record(info, "reference"), plan.record(dict(info, emulator=True), "adb")):
            with self.assertRaises(Problem):
                plan.build(doc, assets.status(self.tmp), before)
        for edit in ({"driver_id": 10}, {"driver_version": 1}, {"conflict": True}):
            broken = dict(info, gpu=[dict(info["gpu"][0], **edit)])
            target = self.tmp / "replay"
            target.write_text(json_text(plan.record(broken, "adb")))
            with self.assertRaises(Problem):
                plan.read_record(target)

    def test_driver_and_conditions_survive_brief_view(self):
        raw = native(
            driverProperties={"driverID": 9},
            core12={"properties": {"driverID": 12}},
            extensions=[{"extensionName": "VK_KHR_portability_subset"}],
            VK_KHR_portability_subset={"portabilitySubsetFeaturesKHR": {"imageViewFormatSwizzle": 0}},
        )
        output = self.scan(raw)
        detail = output["inspection"]["gpu"]
        for message in (inspection.describe(detail, short=True), report.render(output)):
            self.assertIn("附加条件1 项低于要求", message)
            self.assertIn("驱动字段冲突", message)
        replay = execute("gpu-check", "--scan", self.tmp / "live/device.json")
        self.assertIn("驱动字段冲突", inspection.describe(replay, short=True))
        self.assertNotIn("附加条件", inspection.describe(replay, short=True))

    @patch.object(device, "Bridge", side_effect=AssertionError("offline"))
    def test_public_and_compact_examples_are_explicit(self, _):
        sample = execute("gpu-check", "--example")
        row = sample["devices"][0]
        self.assertEqual((len(row["vulkan"]["observed"]), len(row["vulkan"]["conflict"])), (79, 3))
        self.assertEqual(row["conditional"]["conflict"], ["nullDescriptor"])
        target = self.tmp / "data"
        target.write_text(json_text(sample))
        with self.assertRaises(Problem) as err:
            execute("gpu-check", "--vkjson", target)
        self.assertNotIn("探针", str(err.exception))
        target.write_text('{"devices":[{}]}')
        with self.assertRaises(Problem):
            execute("gpu-check", "--vkjson", target)
        target.write_text(json_text(plan.record(plan.example("reference"), "reference")))
        partial = execute("gpu-check", "--scan", target)
        self.assertIn("示例记录", inspection.describe(partial))
        self.assertIn("2 项中", inspection.describe(partial))
        target.write_text(json_text(plan.record(dict(plan.example("reference"), emulator=True), "adb")))
        synthetic = execute("gpu-check", "--scan", target)
        self.assertTrue(synthetic["emulator"])
        self.assertIn("模拟器", inspection.describe(synthetic))
        for words in (
            ("--example", "--transport", "3"),
            ("--device", "--probe", target),
            ("--scan", target, "--probe", target),
        ):
            with self.assertRaises(Problem):
                execute("gpu-check", *words)

    def test_only_retail_scan_can_query_files(self):
        for changes in ({"maker": "other"}, {"device": "other"}, {"emulator": True}):
            info = dict(plan.example("reference"), **changes)
            obj = Mock()
            result = inspection.capture(obj, info, native(), {})
            self.assertEqual(result["host_files"], {})
            obj.query.assert_not_called()
            self.assertEqual(milin.assess(info)["status"], "stop")
        self.assertEqual(milin.assess(plan.example("limited"))["status"], "stop")
        self.assertEqual(
            milin.assess(plan.example("reference"), dict.fromkeys(milin.PROBES, True))["status"], "check"
        )
        self.assertEqual(milin.observe(Mock(query=Mock(return_value="yes"))), {})

    def test_joined_stream_sizes_and_symlinks(self):
        def sha(b):
            return hashlib.sha256(b).hexdigest()

        blobs = dict(zip(milin.FILES, (b"apk", b"support", b"abc", b"def")))
        manifest = {name: (len(blob), sha(blob)) for name, blob in blobs.items()}
        with patch.object(milin, "FILES", manifest), patch.object(milin, "ROOTFS", sha(b"abcdef")):
            self.assertFalse(milin.verify(self.tmp)["complete"])
            for name, content in blobs.items():
                (self.tmp / name).write_bytes(content)
            self.assertTrue(execute("milin", "--folder", self.tmp)["complete"])
            with patch.object(milin, "ROOTFS", sha(b"defabc")):
                self.assertFalse(milin.verify(self.tmp)["complete"])
            part = self.tmp / milin.PARTS[0]
            for change in (b"bac", b"abc!"):
                part.write_bytes(change)
                self.assertFalse(milin.verify(self.tmp)["rootfs_stream"])
            part.rename(self.tmp / "file")
            (self.tmp / "file").write_bytes(b"abc")
            part.symlink_to("file")
            self.assertFalse(milin.verify(self.tmp)["complete"])

    def test_isolated_bundle(self):
        path = self.tmp / "assistant.pyz"
        path.write_bytes(pack.build())

        def command(*args):
            output = subprocess.check_output([sys.executable, "-IB", path, *args, "--json"], cwd=self.tmp)
            return json.loads(output)

        self.assertEqual(command("gpu-check", "--example"), inspection.public_sample())
        self.assertEqual(command("milin"), milin.inventory())
        for case in inspection.CASES:
            self.assertEqual(command("display", case), inspection.symptom(case))
        self.assertIn("米粒", report.render(command("demo")))
        with patch("deploy.session_gpu.observe", return_value={"marker": 1}):
            self.assertEqual(execute("linux-session"), {"marker": 1})

    def test_compare_only_host_deliveries(self):
        reader = "gpu-host: the display: delivered seq=3 swap=1 via AImageReader\n"
        ahb = "the display: delivered seq=7 swap=2 via direct AHB\n"

        def archive(stem, delivery, preference="auto"):
            path = self.tmp / (stem + ".zip")
            with zipfile.ZipFile(path, "x") as z:
                z.writestr("device.txt", "- GPU driver: preference AUTO, cached none\nPRIVATE")
                z.writestr("gpu-host.lost.log", ahb + "(rt-device-lost)")
                z.writestr("gpu-probe.log", reader)
                if delivery is not None:
                    z.writestr("gpu-host.log", "display policy: " + preference + "\nPRIVATE\n" + delivery)
            return path

        one = archive("auto", reader)
        for i, (raw, policy, observed) in enumerate(
            (
                (reader, "reader", "same-path"),
                (ahb, "auto", "different-paths"),
                (ahb, "reader", "inconclusive"),
                (reader + ahb, "auto", "inconclusive"),
                (ahb + "(rt-device-lost)", "auto", "inconclusive"),
                ("", "auto", "inconclusive"),
                (None, "reader", "inconclusive"),
                ("note: no " + ahb, "auto", "inconclusive"),
                ("note: " + reader, "auto", "inconclusive"),
            )
        ):
            two = archive(str(i), raw, policy)
            result = execute("idroid-log", one, "--compare", two)
            self.assertEqual(result["delivery"]["state"], "reader")
            self.assertEqual(result["comparison"]["paths"], observed)
            self.assertNotIn("PRIVATE", json_text(result))
        with self.assertRaises(Problem):
            execute("idroid-log", one, "--compare", one)
        duplicate = self.tmp / "copy.zip"
        duplicate.write_bytes(one.read_bytes())
        with self.assertRaises(Problem):
            execute("idroid-log", one, "--compare", duplicate)
