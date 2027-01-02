"""Discriminate public board identities and keep Linux registration separate from driver behavior."""

import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from continuity.board import __main__ as board
from continuity.board import drivers, tree
from deploy.common import Problem, read_json


class BoardTests(unittest.TestCase):
    def test_primary_marker_and_independent_touch_compatible_are_both_required(self):
        key = tree.TOUCH.encode() + b"\0"
        root = {"model": tree.MODEL.encode() + b"\0", "compatible": tree.COMPATIBLE.encode() + b"\0"}
        touch = {"touch,name": key, "compatible": key}
        sample = {"/": root, "/touch": touch}
        self.assertTrue(tree.q81a(sample))
        for data in (
            {"/": {}},
            {"/": root},
            {**sample, "/": {**root, "compatible": b"XiaoMi,Xring_o3-q18-phone\0"}},
            {**sample, "/touch": {**touch, "touch,name": b"xiaomi-touch-lhasa\0"}},
            {**sample, "/touch": {**touch, "status": b"disabled\0"}},
            {**sample, "/second": touch},
        ):
            with self.subTest(data=data):
                self.assertFalse(tree.q81a(data))
                with self.assertRaises(Problem):
                    tree.analyze(data, {})

    def test_capacity_does_not_include_holes_or_imply_dynamic_reservations_are_placed(self):
        banks = [{"start": "0x0", "size": "0x20"}, {"start": "0x40", "size": "0x20"}]
        fixed = {"regions": [{"start": "0x10", "size": "0x10"}], "no_map": True}
        rows = {"one": fixed, "dynamic": {"dynamic_size_cells": [0, 5]}, "future": {}}
        data = tree.memory(banks, rows, {**rows, "extra": {}}, 0x10)
        self.assertEqual((data["total_bytes"], data["span_bytes"]), (64, 96))
        self.assertEqual((data["fixed_ranges"], data["dynamic_nodes"]), (1, 1))
        self.assertEqual(data["unsized_nodes"], ["future"])
        self.assertEqual(data["o1_entry_overlaps"], ["one"])
        self.assertEqual(tree.memory(banks, rows, rows, 0x20)["o1_entry_overlaps"], [])
        for bad in ([], banks + [banks[0]], [{"start": "0x0", "size": "0x1f"}]):
            with self.subTest(banks=bad), self.assertRaises(Problem):
                tree.memory(bad, rows, rows, 0)
        with self.assertRaises(Problem):
            tree.memory(banks, rows, {**rows, "one": {**fixed, "no_map": False}}, 0)

    def test_iommu_width_and_ancestor_availability(self):
        props = {"iommus": struct.pack(">4I", 9, 3, 1, 0)}
        nodes = {
            "/": {},
            "/engine": props,
            "/bus": {"status": b"disabled\0"},
            "/bus/child": props,
            "/smmu": {"#iommu-cells": struct.pack(">I", 3)},
        }
        refs = {9: "/smmu"}
        result = tree.iommu_consumers(nodes, refs, ["/smmu"])
        self.assertEqual(result, {"active_by_status": 1, "inactive": 1, "active_with_nonzero_extra": 1})
        for raw in (struct.pack(">I", 9), struct.pack(">I", 12)):
            with self.subTest(raw=raw), self.assertRaises(Problem):
                tree.iommu_consumers({**nodes, "/engine": {"iommus": raw}}, refs, ["/smmu"])

    def test_literal_without_a_consuming_driver_is_not_a_registration(self):
        table = 'const struct of_device_id a[] = {\n { .compatible = "example,test" },\n};'
        driver = ".of_match_table = of_match_ptr(a),"
        self.assertEqual(drivers.of_match("example,test", table, driver)["id_table"], "a")
        for source, user in ((table, ".of_match_table = abc,"), ('"example,test"', driver)):
            with self.subTest(user=user), self.assertRaises(Problem):
                drivers.of_match("example,test", source, user)

    @patch("subprocess.run", side_effect=AssertionError("offline"))
    def test_offline_integrity_and_unrecognized_driver_source(self, _):
        data = read_json(board.SAVED)
        board.verify(data)
        for flag in ("tablet", "hardware_drivers_tested", "os_booted", "firmware_or_runtime_memory_verified"):
            with self.subTest(flag=flag), self.assertRaises(Problem):
                board.verify({**data, flag: True})
        results = data["observations"]
        self.assertFalse(results["identities"]["phone-merged"]["q81a"])
        self.assertFalse(results["identities"]["basic"]["q81a"])
        self.assertEqual(results["q81a"]["smmu"]["cell_counts"], {"3": 8})
        controls = results["drivers"]["smmu_controls"]
        self.assertEqual(controls["linux"]["cases"]["3"]["dt_probe"], "EINVAL")
        self.assertEqual(controls["micode"]["cases"]["3"]["arguments_copied_to_stub"], 3)
        controls["linux"]["cases"]["3"]["dt_probe"] = "ok"
        with self.assertRaises(Problem):
            board.verify(data)
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(Problem):
            drivers.probe(Path(folder), "unexpected source", False, 3)

    @patch("continuity.board.__main__.observe", side_effect=AssertionError("no build expected"))
    def test_existing_board_outputs_are_not_overwritten(self, _):
        with tempfile.TemporaryDirectory() as folder:
            args = ["board", "--run", "--micode", folder, "--linux", folder, "--xring", folder]
            for option in ("--save-dtbs", "--output"):
                with patch("sys.argv", args + [option, folder]), self.assertRaises(Problem):
                    board.main()

    def test_a_failed_phone_control_prevents_reporting_even_after_the_tablet_scan(self):
        def compile_tree(work, tools, name):
            if name == "phone":
                raise Problem("Q18 unavailable")
            return name, name, {}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "research").mkdir()
            (root / "research/comparison.json").write_text('{"physical_devices_tested":[]}')
            args = [
                "board",
                "--run",
                "--micode",
                tmp,
                "--linux",
                tmp,
                "--xring",
                tmp,
                "--output",
                str(root / "report"),
                "--save-dtbs",
                str(root / "trees"),
            ]
            inputs = patch.multiple(board.build, stage=lambda *_: 195, compile_tree=compile_tree)
            reader = patch.multiple(
                tree,
                nodes=lambda v: v,
                identity=lambda _: {},
                q81a=lambda v: v == "pad",
                analyze=lambda *_: {},
            )
            with inputs, reader, patch.object(board, "file_sha", return_value=board.build.COMPARISON):
                with patch.object(drivers, "compare", return_value={}) as scan, patch("sys.argv", args):
                    with self.assertRaisesRegex(Problem, "Q18 unavailable"):
                        board.main()
                    scan.assert_called_once()
            self.assertFalse((root / "report").exists() or (root / "trees").exists())
