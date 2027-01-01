# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
import json
from driver_profile import VERSION,INFO
from vk_report import report,describe

def sample():
    return dict(properties=dict(driverVersion=float(VERSION)),driverProperties=dict(driverID=9.0,driverInfo=INFO))

class VkTest(unittest.TestCase):
    def test_floats(self):
        row=sample()
        self.assertEqual(report({"devices":[row]})[0]["state"],"match")
        row["properties"]["driverVersion"]+=0.25
        self.assertEqual(report({"devices":[row]})[0]["state"],"unknown")

    def test_headers(self):
        for other in [{"core12":{"properties":sample()["driverProperties"]}},
                      {"VK_KHR_driver_properties":{"driverPropertiesKHR":sample()["driverProperties"]}}]:
            row=sample()
            del row["driverProperties"]
            self.assertEqual(report({"devices":[dict(row,**other)]})[0]["state"],"match")

    def test_no_cross_device_join(self):
        row=sample()
        second={"driverProperties":row.pop("driverProperties")}
        self.assertEqual([x["state"] for x in report({"devices":[row,second]})],["unknown","unknown"])

    def test_mixed_properties(self):
        row=sample()
        row.update(core12={"properties":{"driverID":15,"driverInfo":"PRIVATE_SENTINEL"}})
        results=report({"devices":[row]})
        self.assertTrue(results[0]["conflict"])
        self.assertEqual(results[0]["state"],"unknown")
        for text in [json.dumps(results),describe(results)]:self.assertNotIn("PRIVATE_SENTINEL",text)

    def test_bad_json_shape(self):
        for data in [None,{},{"devices":[]},{"devices":[1]},{"devices":[{}]*65}]:
            with self.assertRaises(ValueError):report(data)

if __name__=="__main__":unittest.main()
