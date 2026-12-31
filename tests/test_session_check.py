"""The portable metadata check must narrow its match and avoid false positives."""
import unittest

from session_check import NAME, PREFIX, classify


class ClassificationTests(unittest.TestCase):
    def test_exact_panel(self):
        self.assertEqual(classify(NAME, PREFIX + "e0001-e0,1", {"ID_INPUT_TOUCHSCREEN=1"}), "panel")

    def test_mismatched_bus_or_product(self):
        for alias in ("input:b0003v06C2p0050", "input:b0000v06C2p0051"):
            with self.subTest(alias=alias):
                self.assertEqual(classify(NAME, alias, {"ID_INPUT_TOUCHSCREEN=1"}), "different")

    def test_similar_name(self):
        self.assertEqual(classify(NAME + "_1", PREFIX, {"ID_INPUT_TOUCHSCREEN=1"}), "different")

    def test_hybrids_are_excluded(self):
        for other in ("ID_INPUT_TABLET=1", "ID_INPUT_KEYBOARD=1"):
            with self.subTest(extra_tag=other):
                self.assertEqual(classify(NAME, PREFIX, {other, "ID_INPUT_TOUCHSCREEN=1"}), "excluded")

    def test_missing_metadata_is_inconclusive(self):
        self.assertEqual(classify(NAME, PREFIX, None), "unknown")
        self.assertEqual(classify(NAME, PREFIX, set()), "excluded")
