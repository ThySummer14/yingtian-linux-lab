"""Require every private-copy interleaving and fail closed on a changed feature word."""

import hashlib
import json
import unittest

from continuity.order.__main__ import HERE, parse


class PrivateSurfaceTests(unittest.TestCase):
    def test_each_scenario_and_release(self):
        result = json.loads((HERE / "evidence.json").read_text())
        self.assertEqual(
            result["fixture_sha256"], hashlib.sha256((HERE / "replay.mm").read_bytes()).hexdigest()
        )
        for name in ("pr6343", "parent"):
            source = result[name]
            lines = ["OBS " + k + " " + " ".join(map(str, v)) for k, v in source["records"].items()]
            trace = "\n".join(
                ["OFFER " + str(source["all_optional_inputs"]), *(lines * source["trials_each"]), "DONE"]
            )
            self.assertEqual(parse(trace, name == "pr6343")["records"], source["records"])
            for broken in (
                trace.replace("DONE", ""),
                trace.replace(lines[0], "", 1),
                trace.replace("17 84 152", "84 84 152", 1),
                trace.replace("OFFER 86100530", f"OFFER {1 << 36}"),
            ):
                with self.assertRaises(ValueError):
                    parse(broken, name == "pr6343")

    def test_a_callback_does_not_imply_a_new_frame(self):
        result = json.loads((HERE / "evidence.json").read_text())
        pr = result["pr6343"]["records"]
        self.assertEqual(pr["stock"], result["parent"]["records"]["stock"])
        self.assertEqual(pr["simulated"][4:6], [84, 84])
        self.assertEqual(pr["deny_write"][4:6], [17, 17])
        self.assertEqual(pr["deny_read"][4:6], [17, 84])
