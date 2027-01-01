# SPDX-License-Identifier: GPL-3.0-or-later
"""Focused checks for fallback logs, stale records, and accidental personal data output."""
import json
import unittest
from diagnose import analyze,explain,cached

class DiagnoseTest(unittest.TestCase):
    def test_mixed(self):
        d=analyze("the device is below the runtime floor: it lacks VkPhysicalDeviceFeatures.shaderInt64\n"
                  "gpu-host: listening on lab\n")
        self.assertEqual(d["status"],"mixed")
        self.assertEqual(d["missing_hints"],["shaderInt64"])
    def test_lost_after_success(self):
        d=analyze("gpu-host: listening on lab\nsome failure (rt-device-lost)")
        self.assertEqual(d["status"],"lost")
        self.assertTrue(d["listening_seen"])
        self.assertEqual(analyze("degradation counts: rt-device-lost 0")["status"],"unknown")
    def test_record_is_not_current_driver(self):
        d=analyze("gpu-host: display policy: reader\n","system\n10 FAKE_BUILD AUTO\nadapt\n")
        self.assertEqual(d["status"],"unknown")
        self.assertEqual(d["display_preferences"],["reader"])
        self.assertEqual(d["cache"],dict(driver="system",choice="AUTO",mode="adapt"))
        for s in ["system","system\n \n","system\nstamp\njunk", "fake\nstamp\n",
                  "panvk\nstamp\nadapt\nmore\n"]:
            self.assertIsNone(cached(s))
    def test_untrusted_log(self):
        sentinel="DONT_ECHO_8493"
        d=analyze("gpu-host: listening on "+sentinel+"\ngpu-host: display policy: "+sentinel+
                  "\n the device is below the runtime's floor: it lacks "+sentinel,
                  "panvk\n123 "+sentinel+"\nsmall")
        for out in [explain(d),json.dumps(d)]:self.assertNotIn(sentinel,out)
    def test_empty(self):
        self.assertEqual(analyze("")["status"],"unknown")
    def test_device_and_floor(self):
        self.assertEqual(analyze("gpu-host: no graphics device (status 5)")["status"],"no_device")
        self.assertEqual(analyze("the device is below the runtime's floor: it lacks "
                                 "support for descriptor set 1's layout (vkGetDescriptorSetLayoutSupport)")["missing_hints"],
                         ["vkGetDescriptorSetLayoutSupport"])

if __name__=="__main__":unittest.main()
