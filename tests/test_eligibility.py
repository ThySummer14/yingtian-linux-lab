"""HXNU release checks are offline and separate from the pinned source constraint."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from continuity import __main__ as overview
from continuity import eligibility
from deploy import plan


def review(**fields):
    return eligibility.review(plan.record(dict(plan.example("reference"), **fields), "adb"))


class EligibilityTests(unittest.TestCase):
    @patch("deploy.device.Bridge", side_effect=AssertionError("offline mode cannot connect"))
    def test_saved_report_entry_point_has_no_device_side_effects(self, _):
        for args, expected, forbidden in [
            ([], "已离线核对", "刷机成功"),
            (["--demo"], "演示数据", "进入部署"),
            (["--demo", "wrong-device"], "暂停设备判断", "已知修正规则"),
        ]:
            out = io.StringIO()
            with redirect_stdout(out):
                overview.main(args)
            self.assertIn(expected, out.getvalue())
            self.assertNotIn(forbidden, out.getvalue())

    def test_a_proposed_default_cannot_be_reported_as_a_released_one(self):
        routes = json.loads((overview.HERE / "route/result.json").read_text())
        heaps = json.loads((overview.HERE / "heap/evidence.json").read_text())
        routes["results"]["release"]["reader_defaults"] = ["mac"]
        with self.assertRaises(overview.Problem):
            overview.verify_policies(routes, heaps)
        routes["results"]["release"]["reader_defaults"] = []
        heaps["variants"]["pr5409"]["guest"]["no_reply"] = [False, False, 1]
        with self.assertRaises(overview.Problem):
            overview.verify_policies(routes, heaps)

    def test_missing_lock_never_looks_unlocked(self):
        for locked, group in ((True, "unmet"), (None, "confirm"), (False, "observed")):
            result = review(locked=locked)
            self.assertIn("Bootloader", "".join(result[group]))
            self.assertNotIn("ready", result)
        for lse in (True, False, None):
            result = review(locked=False, lse=lse)
            self.assertEqual(result["unmet"], [])
            for text in ("ARMv8.2-A", "5.13", "24 GB", "DSU"):
                self.assertIn(text, "".join(result["confirm"]))

    def test_android_version_and_space_thresholds(self):
        for api, group in ((30, "unmet"), (31, "observed"), (None, "confirm")):
            self.assertIn("API" if api else "版本未知", "".join(review(api=api)[group]))
        gb = (27_000_000_000 + 1023) // 1024
        gib = 27 * 1024 * 1024
        for free, group in (
            (None, "confirm"),
            (0, "unmet"),
            (gb - 1, "unmet"),
            (gb, "confirm"),
            (gib - 1, "confirm"),
            (gib, "observed"),
        ):
            result = review(free_kib=free)
            self.assertIn("/data", "".join(result[group]))
            if free in (gb, gib - 1):
                self.assertIn("容量单位", "".join(result[group]))

    def test_page_check_is_source_only(self):
        for size, expected in ((4096, "符合"), (16384, "退出"), (65536, "退出"), (None, "未知"), (0, "异常")):
            result = review(locked=False, page_size=size)
            self.assertEqual(result["unmet"], [])
            self.assertIn(expected, result["fixed_source"])
            self.assertIn("无法据此判断预编译包", result["fixed_source"])

    def test_other_machine_is_not_evidence_for_this_tablet(self):
        self.assertIn("机型不符", review(maker="other")["scope"])
        self.assertIn("模拟器", review(emulator=True)["scope"])
        self.assertIn("不足", review(device=None)["scope"])
        self.assertIn("ARM64", "".join(review(abi="other")["confirm"]))

    @patch("deploy.device.Bridge", side_effect=AssertionError("must not contact adb"))
    def test_read_only_cli_preserves_demo_origin_and_rejects_invalid_records(self, _):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "device.json"
            case = "wrong-device"
            record = plan.record(plan.example(case), case)
            data = json.dumps(record)
            path.write_text(data)
            for options in ([str(path)], ["--demo", case]):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    self.assertEqual(eligibility.main([*options, "--json"]), 0)
                result = json.loads(buf.getvalue())
                self.assertIn("演示", result["source"])
                self.assertIn("机型不符", result["scope"])
            self.assertEqual(path.read_text(), data)
            self.assertEqual(list(Path(folder).iterdir()), [path])
            record["device"]["locked"] = "private-marker"
            path.write_text(json.dumps(record))
            buf = io.StringIO()
            with redirect_stderr(buf), redirect_stdout(buf):
                self.assertEqual(eligibility.main([str(path)]), 2)
            self.assertNotIn("private-marker", buf.getvalue())
