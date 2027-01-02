"""Synthetic records only. No ADB, physical device, raw reports, or network."""

import copy
import json
import unittest
from unittest.mock import patch

from continuity.crosscheck import PROBE_LIMIT, crosscheck
from continuity.vulkan import from_vkjson
from deploy.common import Problem

LOADER = 4210688
API = 4206592
STAGE = "maxPerStageUpdateAfterBindResources"
POOL = "maxUpdateAfterBindDescriptorsInAllPools"


def records(vendor=712903, supported=True):
    meta = {"vendorID": vendor, "apiVersion": API, "driverVersion": 759012345}
    vk = {
        "properties": {**meta, "limits": {"maxColorAttachments": 8}},
        "core11": {"features": {"shaderDrawParameters": int(supported)}},
        "core12": {"properties": {"driverID": 29.0}, "features": {"shaderInt8": float(supported)}},
        "VK_EXT_line_rasterization": {"lineRasterizationFeaturesEXT": {"bresenhamLines": 1.0}},
        "extensions": [{"extensionName": "VK_EXT_line_rasterization"}],
    }
    gpu = {
        "kind": "gpu",
        **meta,
        "driverID": 29,
        "shaderInt8": {"core12": supported, "single": supported, "KHR": None},
        "shaderDrawParameters": {"core11": supported, "single": supported},
        "bresenhamLines": {"core14": None, "single": None, "KHR": None, "EXT": True},
    }
    return vk, gpu


def document(*rows):
    return json.dumps({"apiVersion": float(LOADER), "devices": rows})


def probe(*gpus, **extra):
    host = {"kind": "host", "loaderVersion": LOADER, "page_size": 4096, "device_count": len(gpus), **extra}
    lines = [host, *(dict(index=i, **gpu) for i, gpu in enumerate(gpus))]
    return "\n".join(map(json.dumps, lines)) + "\n"


def compare(row, gpu, **extra):
    return crosscheck(document(row), probe(gpu, **extra))["devices"][0]


def robust(row, tag, value):
    ext = f"VK_{tag}_robustness2"
    row["extensions"].append({"extensionName": ext})
    row[ext] = {f"robustness2Features{tag}": {"nullDescriptor": value}}


class CrosscheckTests(unittest.TestCase):
    @patch("deploy.device.Bridge", side_effect=AssertionError("offline only"))
    def test_no_identifiers_no_io_and_unavailable_alias_is_not_negative(self, _):
        row, gpu = records()
        row["properties"]["deviceName"] = "PRIVATE_ID"
        row["driverProperties"] = {"driverInfo": "PRIVATE_ID", "driverID": 29}
        row["properties"]["apiVersion"] = float(API)
        gpu["shaderInt8"]["PRIVATE_ID"] = True
        raw = document(row).encode()
        result = crosscheck(raw, probe(gpu, page_size=16384, extra="PRIVATE_ID").encode())
        self.assertEqual((result["schema"], result["paired"], result["page_size"]), (1, 1, 16384))
        for token in ("PRIVATE_ID", "vendorID", "driverID", "driverVersion", "712903", "759012345"):
            self.assertNotIn(token, json.dumps(result))
        device = result["devices"][0]
        self.assertEqual(device["vulkan"], from_vkjson(raw)[0])
        for check in device["checks"].values():
            self.assertEqual(
                (check["vkjson"], check["probe"], check["agreement"]), ("observed", "observed", "agree")
            )
        self.assertIsNone(device["checks"]["bresenhamLines"]["readings"]["core14"])

    def test_same_versions_and_reversed_order_require_vendor_match(self):
        a, first = records()
        b, second = records(712904, False)
        result = crosscheck(document(a, b), probe(second, first))
        self.assertEqual(result["paired"], 2)
        checks = [d["checks"]["shaderInt8"] for d in result["devices"]]
        self.assertEqual([c["probe"] for c in checks], ["observed", "below"])
        self.assertTrue(all(c["agreement"] == "agree" for c in checks))
        self.assertEqual(compare(a, second)["pairing"], "metadata_mismatch")

    def test_non_unique_or_compatible_incomplete_peer_cannot_force_a_match(self):
        a, first = records()
        b, second = records(712904)
        for rows, gpus in (
            ((a, a), (first, second)),
            ((a, b), (first, first)),
            ((a, b), (first, dict(second, vendorID=None))),
        ):
            result = crosscheck(document(*rows), probe(*gpus))
            self.assertEqual(result["paired"], 0)
            self.assertEqual(result["devices"][0]["pairing"], "ambiguous")
            self.assertEqual(result["devices"][0]["checks"]["shaderInt8"]["readings"], {})

    def test_each_driver_field_and_loader_are_exact(self):
        row, gpu = records()
        for field in ("apiVersion", "driverVersion", "driverID", "vendorID"):
            with self.subTest(field=field):
                altered = dict(gpu, **{field: gpu[field] + 1})
                self.assertEqual(compare(row, altered)["pairing"], "metadata_mismatch")
                self.assertEqual(compare(row, dict(gpu, **{field: None}))["pairing"], "metadata_missing")
        self.assertEqual(compare(row, gpu, loaderVersion=LOADER + 1)["pairing"], "loader_mismatch")
        row["driverProperties"] = {"driverID": 9}
        self.assertEqual(compare(row, gpu)["pairing"], "metadata_conflict")
        del row["driverProperties"]
        row["properties"]["driverVersion"] = True
        self.assertEqual(compare(row, gpu)["pairing"], "metadata_missing")

    def test_missing_or_different_counts_do_not_use_partial_records(self):
        row, gpu = records()
        for ndjson, reason in (
            (probe(device_count=None), "probe_incomplete"),
            (probe(gpu, device_count=2), "probe_incomplete"),
            (probe(gpu, gpu), "count_mismatch"),
            (probe(), "count_mismatch"),
        ):
            state = crosscheck(document(row), ndjson)["devices"][0]
            self.assertEqual(state["pairing"], reason)
            self.assertEqual(state["checks"]["shaderInt8"]["agreement"], "unpaired")
            self.assertEqual(state["vulkan"], from_vkjson(document(row))[0])
        self.assertIsNone(crosscheck(document(row), probe(gpu, page_size=777))["page_size"])

    def test_no_majority_vote_or_replacement_of_system_conflicts(self):
        row, gpu = records()
        row["core14"] = {"features": {"bresenhamLines": 0.0}}
        row["shaderDrawParameterFeatures"] = {"shaderDrawParameters": 0}
        row["shaderFloat16Int8Features"] = {"shaderInt8": False}
        before = copy.deepcopy(row)
        state = compare(row, gpu)
        self.assertEqual(len(state["vulkan"]["conflict"]), 3)
        for record in state["checks"].values():
            self.assertEqual(
                (record["vkjson"], record["probe"], record["agreement"]), ("conflict", "observed", "conflict")
            )
        self.assertEqual(row, before)

    def test_probe_internal_conflict_disagreement_unknown_and_missing(self):
        row, gpu = records()
        gpu["shaderInt8"]["single"] = False
        gpu["shaderDrawParameters"] = {"single": False, "core11": False}
        gpu["bresenhamLines"]["EXT"] = None
        c = compare(row, gpu)["checks"]
        self.assertEqual(c["shaderInt8"]["probe"], "conflict")
        self.assertEqual(c["shaderDrawParameters"]["agreement"], "disagree")
        self.assertEqual(c["bresenhamLines"]["probe"], "unknown")
        del gpu["shaderInt8"]
        del row["core11"]["features"]["shaderDrawParameters"]
        c = compare(row, gpu)["checks"]
        self.assertEqual(c["shaderInt8"]["probe"], "unknown")
        self.assertEqual(c["shaderDrawParameters"]["agreement"], "unknown")

    def test_unsupported_non_null_and_advertised_but_unread_alias(self):
        row, gpu = records()
        gpu["bresenhamLines"]["core14"] = True
        row["extensions"].append({"extensionName": "VK_KHR_shader_float16_int8"})
        c = compare(row, gpu)["checks"]
        self.assertEqual(c["bresenhamLines"]["probe"], "conflict")
        self.assertEqual(c["shaderInt8"]["probe"], "unknown")

    def test_exact_descriptor_edges_and_conditional_portability(self):
        row, gpu = records()
        row["core12"]["properties"].update({STAGE: 393224, POOL: 417216})
        self.assertEqual(compare(row, gpu)["conditional"]["below"], [STAGE, POOL])
        robust(row, "KHR", True)
        self.assertEqual(compare(row, gpu)["conditional"]["below"], [STAGE, POOL])
        robust(row, "EXT", True)
        self.assertEqual(compare(row, gpu)["conditional"]["observed"], [STAGE, POOL])
        name = "VK_KHR_portability_subset"
        row["extensions"].append({"extensionName": name})
        self.assertEqual(len(compare(row, gpu)["conditional"]["unknown"]), 5)
        row[name] = {"portabilitySubsetFeaturesKHR": {"imageViewFormatSwizzle": False}}
        self.assertEqual(compare(row, gpu)["conditional"]["below"], ["imageViewFormatSwizzle"])

    def test_null_descriptor_conflict_only_matters_at_the_edges(self):
        row, gpu = records()
        robust(row, "EXT", False)
        robust(row, "KHR", True)
        row["core12"]["properties"].update({STAGE: 393224, POOL: 417216})
        c = compare(row, gpu)["conditional"]
        self.assertEqual((c["conflict"], c["unknown"]), (["nullDescriptor"], [STAGE, POOL]))
        row["core12"]["properties"].update({STAGE: 8388608, POOL: 4294967295})
        state = compare(row, gpu)
        self.assertTrue({STAGE, POOL}.issubset(state["vulkan"]["observed"]))
        self.assertEqual(
            state["conditional"], {"conflict": ["nullDescriptor"], "unknown": [], "below": [], "observed": []}
        )

    def test_bad_records_are_rejected_without_private_text(self):
        row, gpu = records()
        raw, ndjson = document(row), probe(gpu)
        for left, right in (
            (b"\xff", ndjson),
            (raw, "PRIVATE_ID"),
            (raw, b" " * (PROBE_LIMIT + 1)),
            (" " * (4 * 1024 * 1024 + 1), ndjson),
            ('{"devices":[{}],"devices":[{}]}', ndjson),
            (raw, ndjson.replace('"EXT": true', '"EXT": true, "EXT": true')),
            (raw, ndjson.replace('"EXT": true', '"EXT": 1')),
            (raw, ndjson.replace('"index": 0', '"index": false')),
            (raw, probe(gpu, gpu).replace('"index": 1', '"index": 0')),
            (raw, probe(dict(gpu, driverID=29.0))),
            ('{"devices":[{"driverInfo":NaN}]}', ndjson),
        ):
            with self.assertRaises(Problem) as caught:
                crosscheck(left, right)
            self.assertNotIn("PRIVATE_ID", str(caught.exception))
