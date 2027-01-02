# SPDX-License-Identifier: GPL-3.0-or-later
"""Regression cases for exported caches versus live events and local-only output."""
import json
from pathlib import Path
import tempfile
import unittest
import warnings
import zipfile

from diagnose import analyze,summary
from report_zip import inspect,describe

HEADER="- GPU driver: preference AUTO, cached "
ROUTE="gpu-host: the display: delivered seq=42 swap=1 via "

class ExportTest(unittest.TestCase):
    def archive(self,entries):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path=Path(temp.name)/"case.zip"
        with zipfile.ZipFile(path,"w",zipfile.ZIP_DEFLATED) as z:
            for key,value in entries:z.writestr(key,value)
        return path

    def test_scopes(self):
        private="LAB_SHOULD_NEVER_BE_PRINTED"
        path=self.archive([("device.txt","- Device: "+private+"\n"+HEADER+"system (stamp matches)\n"),
                           ("gpu-probe.log","gpu-host: listening on "+private),
                           ("gpu-host.log","display policy: reader\n"+ROUTE+"direct AHB\n"+private),
                           ("gpu-host.lost.log","(rt-device-lost)"),
                           ("../ignored.log",private),("crash/other.txt",private)])
        result=inspect(path)
        self.assertEqual(result["device.txt"],dict(driver="system",preference="AUTO",state="matches",mode=None))
        self.assertEqual(result["gpu-probe.log"]["status"],"ready")
        self.assertEqual(result["gpu-host.log"]["delivery_seen"],["direct AHB"])
        self.assertEqual(result["gpu-host.log"]["display_preferences"],["reader"])
        self.assertFalse(result["gpu-host.log"]["loss_seen"])
        self.assertTrue(result["gpu-host.lost.log"]["loss_seen"])
        for s in [describe(result),json.dumps(result)]:self.assertNotIn(private,s)
        self.assertEqual([p.name for p in path.parent.iterdir()],["case.zip"])

    def test_routes(self):
        self.assertEqual(analyze(ROUTE+"AImageReader\n"+ROUTE+"direct AHB")["delivery_seen"],
                         ["AImageReader","direct AHB"])
        self.assertEqual(analyze(ROUTE+"AImageReaderOld")["delivery_seen"],[])
        self.assertEqual(analyze("note: no "+ROUTE+"direct AHB")["delivery_seen"],[])
        self.assertEqual(analyze("old display policy: auto")["display_preferences"],[])
        self.assertEqual(analyze("gpu-host: display policy: reader")["delivery_seen"],[])

    def test_header(self):
        stale=HEADER+"panvk/small (stale)"
        self.assertEqual(summary(stale),dict(driver="panvk",preference="AUTO",state="stale",mode="small"))
        self.assertEqual(summary(HEADER+"invalid")["state"],"invalid")
        self.assertEqual(summary(HEADER+"none")["state"],"none")
        self.assertIsNone(summary(stale+"\n"+stale))
        self.assertIsNone(summary(HEADER+"custom (stamp matches)"))
        self.assertIsNone(summary(HEADER+"system (stamp matches) extra"))

    def test_wrong_archive(self):
        with self.assertRaises(ValueError):inspect(self.archive([("sub/device.txt",HEADER+"none")]))
        with self.assertRaises(ValueError):inspect(self.archive([("device.txt","x"*(1+(1<<20)))]))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore",UserWarning)
            with self.assertRaises(ValueError):inspect(self.archive([("device.txt",""),("device.txt","")]))

if __name__=="__main__":unittest.main()
