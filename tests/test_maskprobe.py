"""Resource eligibility and record checks only. No Vulkan runtime or device."""

import copy
import io
import json
import unittest
from contextlib import redirect_stdout

from continuity.maskprobe import __main__ as probe
from deploy.common import Problem, read_json


def ndjson(*rows, readback=True):
    head = {"schema": 1, "page_bytes": 4096, "readback": readback, "devices": len(rows)}
    return "\n".join(json.dumps(item) for item in (head, *rows)).encode()


class MaskProbeTests(unittest.TestCase):
    def setUp(self):
        self.saved = read_json(probe.SAVED)
        self.row = self.saved["runs"][0]["device"]

    def test_six_runs_and_changed_alignment(self):
        probe.verify(self.saved)
        self.row["resources"]["image"]["alignment"] = 4096
        with self.assertRaises(Problem):
            probe.verify(self.saved)

    def test_flag_intersection_never_invents_the_shared_candidate(self):
        phone = read_json(probe.HERE.parent / "memory_types/reported.json")
        for name, visible, coherent in (("upload", 0x3, 1), ("indirect", 0x1040, 0x40)):
            masks = probe.candidates(phone["driver_flags"], phone["driver_masks"][name])
            self.assertEqual((masks["visible"], masks["local_coherent_visible"]), (visible, coherent))
            self.assertFalse(masks["visible"] & (1 << 14))

    def test_forbidden_types_and_bit_31(self):
        masks = probe.candidates([0x21, 0x11, 0x47, 0xF] + [1] * 27 + [0xB], 0x8000000F)
        self.assertEqual(masks["local"], 0x80000008)
        self.assertEqual(masks["coherent_visible"], 8)
        for flags, bits in (([1, 15], 4), ([1], 0), ([1], True), ([False], 1), ([7] * 33, 1)):
            with self.assertRaises(Problem):
                probe.candidates(flags, bits)

    def test_binding_outside_own_mask_even_if_flags_satisfy(self):
        self.row["propertyFlags"] = [15, 15]
        self.row["resources"]["upload"]["bound"] = 0
        with self.assertRaises(Problem):
            probe.parse(ndjson(self.row))

    def test_skipped_cpu_path_must_not_claim_zero_differences(self):
        self.row["resources"]["indirect"].update(memoryTypeBits=1, bound=None)
        with self.assertRaises(Problem):
            probe.parse(ndjson(self.row))
        self.row["different_bytes"]["indirect_cpu"] = None
        _, _, (masks,) = probe.parse(ndjson(self.row))
        self.assertEqual(masks["indirect"]["visible"], 0)
        self.assertEqual(masks["indirect_dst"]["visible"], 2)

    def test_noncoherent_and_dedicated_fields_remain_distinct(self):
        self.row["propertyFlags"][1] = 0xB
        self.row["resources"]["image"]["requiresDedicated"] = True
        _, (gpu,), (masks,) = probe.parse(ndjson(self.row))
        self.assertTrue(gpu["resources"]["image"]["requiresDedicated"])
        self.assertEqual(masks["upload"]["visible"], 2)
        self.assertEqual(masks["upload"]["coherent_visible"], 0)
        # This checks the record only. No memory is mapped by these Python tests.
        self.row["resources"]["image"]["requiresDedicated"] = 1
        with self.assertRaises(Problem):
            probe.parse(ndjson(self.row))

    def test_upload_without_host_candidate_skips_both_gpu_paths(self):
        self.row["resources"]["upload"]["memoryTypeBits"] = 1
        for name in ("upload", "image", "download", "indirect_dst"):
            self.row["resources"][name]["bound"] = None
        with self.assertRaises(Problem):
            probe.parse(ndjson(self.row))
        self.row["different_bytes"].update(image_to_download=None, image_to_indirect_dst=None)
        _, (gpu,), (masks,) = probe.parse(ndjson(self.row))
        self.assertEqual(masks["upload"]["visible"], 0)
        self.assertEqual(gpu["different_bytes"]["indirect_cpu"], 0)

    def test_recorded_readback_vs_query_and_separate_adapters(self):
        with self.assertRaises(Problem):
            probe.parse(ndjson(self.row, readback=False))
        for entry in self.row["resources"].values():
            entry["bound"] = None
        self.row["different_bytes"] = dict.fromkeys(probe.DIFF)
        other = copy.deepcopy(self.row)
        other.update(index=1, propertyFlags=[15, 1])
        _, _, (first, second) = probe.parse(ndjson(self.row, other, readback=False))
        self.assertEqual((first["upload"]["visible"], second["upload"]["visible"]), (2, 0))
        with self.assertRaises(Problem):
            probe.parse(ndjson(self.row, self.row, readback=False))

    def test_mismatch_and_untrusted_input(self):
        self.row["different_bytes"]["image_to_download"] = 1
        text = io.StringIO()
        with redirect_stdout(text):
            self.assertEqual(probe.describe(ndjson(self.row)), 3)
        self.assertIn("1 字节不一致", text.getvalue())
        raw = ndjson(self.row)
        for bad in (raw.replace(b'"index": 0', b'"index": 0, "index": 0'),
                    ndjson(dict(self.row, deviceName="private")), raw.splitlines()[0],
                    raw.replace(b'"bound": 1', b'"bound": true'), b" " * (256 * 1024 + 1)):
            with self.assertRaises(Problem) as caught:
                probe.parse(bad)
            self.assertNotIn("private", str(caught.exception))
