"""Offline checks. No third-party downloads, external source tree, compiler or device required."""

import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from continuity.memory_types import __main__ as audit
from continuity.memory_types import replay
from deploy.common import Problem, read_json


class MemoryTypeTests(unittest.TestCase):
    def setUp(self):
        self.data = read_json(audit.SAVED)
        self.rows = self.data["replays"]

    def masks(self, version, key="client_mask"):
        resources = self.rows[version]["resources"]
        return [resources[k][key] for k in self.data["resource_order"]]

    def test_reference_rejects_changed_results_and_device_claims(self):
        with patch("subprocess.run", side_effect=AssertionError):
            audit.verify(self.data)
            self.assertFalse(self.data["hardware_tested"])
            self.data["hardware_tested"] = True
            with self.assertRaises(Problem):
                audit.verify(self.data)
            self.data["hardware_tested"] = False
            self.rows["droidspaces"]["resources"]["upload"]["client_mask"] = 2
            with self.assertRaises(Problem):
                audit.verify(self.data)

    def test_fixed_driver_masks_reproduce_report_and_isolate_change(self):
        self.assertEqual(len(replay.FLAGS), 22)
        self.assertEqual(replay.MASKS[:4], (0x1040, 0x4100, 3, 0x1040))
        self.assertEqual(self.masks("v0.5"), [1, 0x200, 0, 1])
        self.assertEqual(self.masks("v0.5.2"), [1, 0x804, 2, 1])
        self.assertEqual(self.rows["v0.5.2"]["selected_driver_mask"], 0x141)
        self.assertEqual(self.rows["v0.5.2"]["client_types"][11], "14:0xf:1")
        for version in ("v0.5.3", "droidspaces", "head"):
            self.assertEqual(self.masks(version), [1, 0x804, 0x802, 0x801])
            self.assertEqual(self.masks(version, "visible_client_mask"), [0, 0x800, 0x800, 0x800])
            self.assertEqual(self.masks(version, "extra_driver_mask"), [0, 0, 0x4000, 0x4000])
        self.assertEqual(self.rows["droidspaces"]["selector_sha256"], self.rows["head"]["selector_sha256"])

    def test_sharing_permission_and_cpu_coherence_are_separate(self):
        controls = self.rows["droidspaces"]["controls"]
        self.assertEqual(controls["denied_sharing_masks"], [2, 1])
        self.assertEqual(controls["without_strategy"], [1, 4, 2, 1])
        self.assertEqual(controls["lazy_and_empty_masks"], [8, 0])
        self.assertEqual(controls["without_coherence_promotion"], self.masks("droidspaces"))
        self.assertEqual(controls["without_promotion_local_visible_coherent"], [0, 0, 0, 0])
        self.assertTrue(all(row["controls"]["type1_as_0x7_is_identical"] for row in self.rows.values()))

    def test_upstream_model_changed_even_though_type_properties_match(self):
        old = self.rows["v0.5.2"]["upstream_synthetic_model"]
        model = self.rows["head"]["upstream_synthetic_model"]
        self.assertTrue(old["table_matches_22_flags"] and model["table_matches_22_flags"])
        self.assertEqual([old["image"], old["with_handle"]["indirect"]], [0x41C0, 0x43])
        self.assertEqual([model["image"], model["with_handle"]["indirect"]], [0x1040, 0x1040])
        self.assertEqual(model["without_handle"]["indirect"], 0x4100)
        self.assertEqual(model["with_handle"]["indirect_dst"], 0x4100)
        self.assertEqual(model["with_handle"]["src"], 3)
        self.assertEqual(model, self.rows["droidspaces"]["upstream_synthetic_model"])

    def test_unknown_sources_and_out_of_table_bits_rejected(self):
        urls = dict(replay.source_urls())
        self.assertEqual(len(urls), 15)
        self.assertTrue(
            urls["droid/" + replay.WORKFLOW].endswith("?ref=" + replay.SOURCES["droid"]["commit"])
        )
        with tempfile.TemporaryDirectory() as root, patch("subprocess.run", side_effect=AssertionError):
            source = Path(root) / "head/client/physdev.c"
            source.parent.mkdir(parents=True)
            source.write_text("wrong revision")
            with self.assertRaises(Problem):
                replay.compile_version(Path(root), "head", None)
        with self.assertRaises(Problem):
            replay.function("static int f()\n{\n}\n" * 2, "f")
        with self.assertRaises(Problem):
            audit.candidates([[0, 1, 0]], 1, 2)
        with self.assertRaises(Problem):
            audit.candidates([[22, 1, 0]], 1, 1)
        with self.assertRaises(Problem):
            audit.parse("model 1 2", True)

    def test_public_table_check_rejects_other_payloads_or_heap_order(self):
        types = [{"propertyFlags": float(f), "heapIndex": float(i == 21)} for i, f in enumerate(replay.FLAGS)]
        memory = {"memoryTypeCount": 22.0, "memoryHeapCount": 2.0, "memoryTypes": types}
        for heap in (1, 0):
            types[-1]["heapIndex"] = heap
            raw = json.dumps({"devices": [{"memory": memory}]}).encode()
            with self.assertRaises(Problem):
                audit.verify_vkjson(io.BytesIO(raw))
            with patch.object(audit, "VKJSON_5241", hashlib.sha256(raw).hexdigest()):
                if heap:
                    audit.verify_vkjson(io.BytesIO(raw))
                else:
                    with self.assertRaises(Problem):
                        audit.verify_vkjson(io.BytesIO(raw))
