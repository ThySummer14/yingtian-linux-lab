"""Offline controls for direct Vulkan evidence. No Android tools, GPU, or raw logs."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from continuity import vulkan
from deploy import plan
from deploy.common import Problem


def read(*devices):
    return vulkan.from_vkjson(json.dumps({"devices": devices}).encode())


class VulkanChecks(unittest.TestCase):
    @patch("deploy.device.Bridge")
    def test_explicit_device_read_is_guarded_and_never_prints_raw_identity(self, bridge):
        target = bridge.return_value.connect.return_value
        target.properties.return_value = plan.example("reference")
        target.query.return_value = json.dumps({"devices": [{"properties": {"deviceName": "TEST_IDENTIFIER"}}]})
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(vulkan.main(["--device", "--transport", "4", "--json"]), 0)
        bridge.return_value.connect.assert_called_once_with(4)
        target.query.assert_called_once_with("cmd gpu vkjson")
        self.assertEqual(target.same.call_count, 2)
        self.assertNotIn("TEST_IDENTIFIER", out.getvalue())
        target.query.reset_mock()
        target.properties.return_value = plan.example("wrong-device")
        with self.assertRaises(Problem):
            vulkan.from_target(target)
        target.query.assert_not_called()
        target.properties.return_value = plan.example("reference")
        target.same.side_effect = [None, Problem("TEST_IDENTIFIER")]
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(vulkan.main(["--device"]), 2)
        self.assertNotIn("TEST_IDENTIFIER", err.getvalue())

    def test_scan_only_knows_two_conditions(self):
        for count, relaxed in ((383, False), (384, True), (1023, True), (1024, False)):
            row = vulkan.classify({"shader_int64": False, "max_compute_invocations": count})
            self.assertEqual(("maxComputeWorkGroupInvocations" in row["relaxed"]), relaxed)
            self.assertIn("shaderInt64", row["below"])
            self.assertNotIn("shaderInt64", row["relaxed"])
            self.assertIn("remainingVkJsonFields", row["unknown"])
            self.assertNotIn("ready", row)

    def test_separate_devices_and_keep_missing_fields_unknown(self):
        a, b = read(
            {"features": {"shaderInt64": 1.0}, "properties": {"apiVersion": 4206592.0}},
            {"features": {"shaderInt64": 0.0}, "properties": {"apiVersion": 4202496.0}},
        )
        for key in ("shaderInt64", "device.Vulkan1.3"):
            self.assertIn(key, a["observed"])
            self.assertIn(key, b["below"])
        self.assertIn("bufferDeviceAddress", a["unknown"])
        self.assertIn("VK_EXT_line_rasterization", b["unknown"])
        self.assertEqual(sum(len(a[k]) for k in ("observed", "unknown", "below", "conflict")), 82)

    def test_public_report_alias_conflicts_are_neither_pass_nor_failure(self):
        (row,) = read(
            {
                "core11": {"features": {"shaderDrawParameters": 1}},
                "shaderDrawParameterFeatures": {"shaderDrawParameters": 0},
                "core12": {"features": {"shaderInt8": True}},
                "VK_KHR_shader_float16_int8": {"shaderFloat16Int8FeaturesKHR": {"shaderInt8": 0}},
                "core14": {"features": {"bresenhamLines": 1}},
                "VK_EXT_line_rasterization": {"lineRasterizationFeaturesEXT": {"bresenhamLines": 0}},
                "extensions": [
                    {"extensionName": name}
                    for name in ("VK_KHR_shader_float16_int8", "VK_EXT_line_rasterization")
                ],
            }
        )
        self.assertEqual(row["conflict"], ["bresenhamLines", "shaderDrawParameters", "shaderInt8"])
        self.assertFalse(set(row["conflict"]).intersection(row["observed"] + row["below"]))
        self.assertIn("VK_KHR_swapchain", row["below"])

    def test_first_eligible_queue_memory_flags_and_limits(self):
        (row,) = read(
            {
                "queues": [{"queueFlags": 3, "timestampValidBits": bits} for bits in (35, 64)],
                "memory": {"memoryTypeCount": 2, "memoryTypes": [{"propertyFlags": 1}, {"propertyFlags": 10}]},
                "properties": {"limits": {"maxComputeWorkGroupSize": [384.0, 383, 63]}},
                "core12": {
                    "features": {"shaderOutputLayer": 0},
                    "properties": {
                        "maxPerStageDescriptorUpdateAfterBindSampledImages": 196607,
                        "maxDescriptorSetUpdateAfterBindSamplers": 24000,
                        "maxUpdateAfterBindDescriptorsInAllPools": 417216,
                    },
                },
            }
        )
        self.assertIn("graphicsComputeQueue.timestampValidBits", row["below"])
        self.assertIn("memory.shared", row["observed"])
        self.assertIn("memory.ring", row["below"])
        self.assertIn("maxPerStageDescriptorUpdateAfterBindSampledImages", row["below"])
        self.assertIn("maxDescriptorSetUpdateAfterBindSamplers", row["observed"])
        self.assertIn("maxUpdateAfterBindDescriptorsInAllPools", row["unknown"])
        self.assertEqual(row["relaxed"], ["maxComputeWorkGroupSize[0]", "shaderOutputLayer"])

    @patch("deploy.device.Bridge", side_effect=AssertionError("must not contact adb"))
    def test_private_fields_not_in_output_and_demo_marked(self, _):
        marker = "PRIVATE-DEVICE"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / marker
            for option, data in (
                ("--scan", plan.record(plan.example("reference"), "reference")),
                ("--vkjson", {"devices": [{"properties": {"deviceName": marker}, "serial": marker}]}),
                ("--vkjson", {"devices": marker}),
            ):
                text = json.dumps(data)
                path.write_text(text)
                out = io.StringIO()
                with redirect_stderr(out), redirect_stdout(out):
                    rc = vulkan.main([option, str(path), "--json"])
                self.assertEqual(rc, 2 if data.get("devices") == marker else 0)
                if option == "--scan":
                    self.assertIn("演示", out.getvalue())
                self.assertNotIn(marker, out.getvalue())
                self.assertEqual(path.read_text(), text)

    def test_duplicate_and_invalid_values(self):
        with self.assertRaises(Problem):
            vulkan.from_vkjson(b'{"devices":[{"features":{"shaderInt64":1,"shaderInt64":0}}]}')
        (row,) = read({"features": {"shaderInt64": 2}, "properties": {"apiVersion": 1.5}})
        self.assertIn("shaderInt64", row["unknown"])
        self.assertIn("device.Vulkan1.3", row["unknown"])
