"""No Vulkan driver needed to check the evidence gate."""

import hashlib
import json
import unittest

from continuity.allocation import report
from continuity.allocation.build import HERE


def disjoint_trace():
    # Synthetic parser fixture. Test names and frames mirror the stages, never performance data.
    rows = [
        "device pr5409 disjoint llvmpipe 4211051 1",
        *(["query 1 1 0 2 0 40960 64"] * 2),
        "fit unsupported ok 40960 64",
        "reject unaligned",
        "reject past_end",
        *(["source HeapOwn", "bound pool 40960"] * 2),
        "memory 131072 0 67108864 81920 1",
    ]
    phases = (*report.PRE, *report.POST, report.CONTROL)
    tokens = "12345231272"
    if len(phases) != len(tokens):
        raise ValueError("Mismatched synthetic trace")
    for phase, token in zip(phases, tokens):
        if phase == "replacement":
            rows.extend(("source HeapOwn", "bound pool 40960"))
        if phase == report.CONTROL:
            rows.append("transfer 901120")
        alpha = "6272 80 3888" if token in "24" else "0 0 10240"
        rows.append(f"pixels {phase} 0 0 {alpha} {token * 64}")
    rows.extend(
        ("control 6352 6352", "released 0 67108864 40960", "settled 0 0 0", "teardown 0 0 0 0 0", "done")
    )
    return "".join(f"LAB {r}\n" for r in rows)


class AllocationTests(unittest.TestCase):
    def test_release_lag_and_incomplete_readback(self):
        trace = disjoint_trace()
        _, data, frames, immediate, settled = report.parse(trace, "pr5409", "disjoint")
        self.assertEqual(data["binds"], 3)
        self.assertEqual(len(frames), 11)
        self.assertEqual((immediate[-1], settled[-1]), (40960, 0))
        for old, new in [
            ("4211051 1", "4211051 0"),
            ("bound pool", "bound in_block"),
            ("held_again 0 0", "held_again 0 1"),
            ("held_white 0 0", "held_white 1 0"),
            ("held 0 0 6272 80 3888 2", "held 0 0 6272 80 3888 7"),
            ("control 6352 6352", "control 0 0"),
            ("teardown 0 0 0 0 0", "teardown 0 0 0 0 1"),
            ("LAB done\n", ""),
            ("LAB done\n", "LAB done\nunexpected diagnostics\n"),
        ]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                report.parse(trace.replace(old, new, 1), "pr5409", "disjoint")

    def test_rejection_cannot_count_as_a_scene(self):
        rejected = (
            "LAB device v0.15.2 dedicated llvmpipe 4211051 1\n"
            + "LAB query 1 1 0 1 1 40960 64\n" * 2
            + "LAB fit unsupported unsupported 0 0\nLAB teardown 0 0 0 0 0\nLAB done\n"
        )
        _, data, frames, _, _ = report.parse(rejected, "v0.15.2", "dedicated")
        self.assertEqual(data["guest"], "unsupported")
        self.assertNotIn("binds", data)
        self.assertFalse(frames)
        with self.assertRaises(ValueError):
            report.parse(rejected.replace("v0.15.2", "pr5409"), "pr5409", "dedicated")

    def test_saved_input_identity_and_control_counts(self):
        result = json.loads((HERE / "evidence.json").read_text())
        for name in ("lab.rs", "observed.rs", "overlay.metal"):
            self.assertEqual(
                hashlib.sha256((HERE / name).read_bytes()).hexdigest(),
                result["source"]["probe_sha256"][name],
            )
        cases = result["cases"]
        clear, edge, _ = result["shared_readbacks"]["first"]["alpha"]
        self.assertEqual(cases["pr5409"]["disjoint"]["control_differences"], [clear + edge] * 2)
        self.assertEqual(result["normal_readbacks"], result["successful_scenes"] * 10)
        self.assertEqual(result["rejected_queries"] + result["successful_scenes"], 12 * result["repeats"])
