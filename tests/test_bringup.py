"""Regression checks for isolated compilation claims and the O3 DDK adapter."""

import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from continuity.bringup import __main__ as bringup
from continuity.bringup import bindings, evidence, runner, sources, syscore
from deploy.common import Problem, read_json


class BringupTests(unittest.TestCase):
    @patch("subprocess.run", side_effect=AssertionError("offline"))
    def test_saved_report_stays_below_runtime_claims(self, _):
        data = read_json(bringup.SAVED)
        bringup.verify(data)
        for flag in (
            "tablet_booted",
            "vendor_modules_loaded",
            "clock_or_reset_exercised",
            "all_modules_linked",
        ):
            with self.subTest(flag=flag), self.assertRaises(Problem):
                bringup.verify({**data, flag: True})
        observed = data["observations"]
        self.assertEqual(observed["serial1"]["driver_line"], 1)
        self.assertEqual(observed["serial1"]["clock_ids"]["XR_CLK_UART5"], 148)
        self.assertEqual(len(observed["original_objects"]), 9)
        self.assertEqual(len(observed["adapted_object_imports"]), 11)
        self.assertEqual(len(observed["serial_modules"]["original"]), 6)
        observed["adapted_modpost_failures"]["references"] = 0
        with self.assertRaises(Problem):
            bringup.verify(data)

    def test_input_is_pinned_before_ddk_interpretation(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(Problem):
                sources.load(Path(temp))
        with self.assertRaises(Problem):
            bindings.serial(b"wrong board", {})

    def test_ddk_condition_selects_o3_and_rejects_executable_sources(self):
        prefix = sources.DRIVERS + "reset/"
        files = {
            prefix + "one.c": b"",
            prefix + "three.c": b"",
            prefix + "common.c": b"",
            prefix + "BUILD.ddk": (
                b'xring_ddk_module(name="sample",srcs=["common.c"],conditional_srcs={'
                b'"CONFIG_XRING_RESET_O1": {True:["one.c"]},'
                b'"CONFIG_XRING_RESET_O3": {True:["three.c"]}})'
            ),
        }
        self.assertEqual(
            sources.modules(files, "reset", {"CONFIG_XRING_RESET_O3": "y"}),
            {"sample": ["common.c", "three.c"]},
        )
        files[prefix + "BUILD.ddk"] = b'xring_ddk_module(name="sample", srcs=custom_rule())'
        with self.assertRaises(Problem):
            sources.modules(files, "reset", {})

    def test_modpost_requires_all_references_including_duplicates_across_providers(self):
        rows = {name: {"missing": ["shared"]} for name in ("reset", "clk")}
        errors = [f'ERROR: modpost: "shared" [drivers/{name}.ko] undefined!' for name in rows]
        check = evidence.cross_check(rows, "\n".join(errors))
        self.assertEqual(check, {"references": 2, "unique_symbols": 1})
        for cases in (errors[:1], errors + errors[:1], errors + ["WARNING: modpost: suppressed 1"]):
            with self.subTest(cases=cases), self.assertRaises(Problem):
                evidence.cross_check(rows, "\n".join(cases))

    def test_doze_dependency_cannot_silently_disappear(self):
        logs = {
            "raw.xr_doze.o.header": "Class: ELF64\nMachine: AArch64\nType: REL (Relocatable file)\n",
            "raw.xr_doze.o.nm": "                 U xr_timestamp_gettime\n",
        }
        graph = evidence.symbols(logs, "raw", set(), ["xr_doze"])
        self.assertEqual(graph["xr_doze"]["missing"], ["xr_timestamp_gettime"])
        logs["raw.xr_doze.o.nm"] = ""
        with self.assertRaises(Problem):
            evidence.symbols(logs, "raw", set(), ["xr_doze"])

    def test_compatibility_change_keeps_old_s2idle_entry_points(self):
        code = (
            b"static struct syscore_ops o3_clk_syscore_ops = {\n"
            b".suspend = o3_clk_suspend,\n.resume = o3_clk_resume,\n};\n"
            b"static struct x_s2idle_ops clk_s2idle_ops = {\n"
            b".suspend = o3_clk_suspend,\n.resume = o3_clk_resume,\n};\n"
            b"register_syscore_ops(&o3_clk_syscore_ops);\n\txr_debug_clk_unregister();"
        )
        result = syscore.adapt(code, True)
        self.assertIn(b"return o3_clk_suspend();", result)
        self.assertIn(b"o3_clk_resume();", result)
        self.assertIn(b".suspend = o3_clk_suspend,\n.resume = o3_clk_resume,", result)
        self.assertIn(b"unregister_syscore(&o3_clk_syscore);", result)
        with self.assertRaises(Problem):
            syscore.adapt(result, True)

    def test_guest_archive_only_accepts_text_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "logs.tar"
            for name in ("./xr_uart.ko", "../outside.log", "./dir/test.log"):
                with tarfile.open(path, "w") as archive:
                    entry = tarfile.TarInfo(name)
                    entry.size = 1
                    archive.addfile(entry, io.BytesIO(b"x"))
                with self.subTest(name=name), self.assertRaises(Problem):
                    runner.read_logs(path)


if __name__ == "__main__":
    unittest.main()
