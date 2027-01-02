"""Check comparison design and validation without running a guest or fixing a speed target."""

import itertools
import unittest
from collections import Counter
from unittest.mock import patch

from continuity.boot import bench
from deploy.common import Problem, read_json


class BootBenchTests(unittest.TestCase):
    def test_every_order_and_its_reverse_balance_positions_and_neighbors(self):
        for items in (tuple(bench.MODES), bench.WORKERS):
            rows = list(bench.balanced(items, 1))
            for column in zip(*rows):
                self.assertEqual(Counter(column), Counter(items * 2))
            adjacent = Counter(pair for row in rows for pair in zip(row, row[1:]))
            self.assertEqual(adjacent, Counter({p: 2 for p in itertools.permutations(items, 2)}))
        self.assertEqual(Counter(bench.boots()), Counter({mode: 24 for mode in bench.MODES}))
        self.assertEqual(Counter(i for i, _ in bench.checks()), {0: 42, 1: 42})

    def test_times_may_change_but_evidence_and_order_must_match(self):
        data = read_json(bench.SAVED)
        bench.verify(data)
        data["hash_ns"][0][0] *= 4
        data["boots"][0][-1] *= 8
        bench.verify(data)
        data["boots"][1], data["boots"][0] = data["boots"][0], data["boots"][1]
        with self.assertRaises(Problem):
            bench.verify(data)

    def test_dropped_tails_invalid_clocks_and_changed_frames_are_rejected(self):
        for action in ("drop", "clock", "bool", "frame"):
            data = read_json(bench.SAVED)
            if action == "drop":
                data["hash_ns"].pop()
            elif action == "clock":
                data["boots"][1][2] = data["boots"][1][1]
            elif action == "bool":
                data["hash_ns"][-1][-1] = True
            else:
                data["setup"]["frame_hashes"][1]["ppm_sha256"] = "other"
            with self.subTest(action=action), self.assertRaises(Problem):
                bench.verify(data)

    def test_percentile_is_nearest_rank_including_the_slowest_observation(self):
        self.assertEqual(bench.stats([i * 1_000_000 for i in range(24, 0, -1)]), (12.5, 23, 24))

    @patch.object(bench.screen, "raster", return_value="different")
    def test_a_faster_wrong_image_is_not_a_sample(self, _):
        with self.assertRaises(Problem):
            bench.raster(bench.disk.HERE, bench.screen.frames(bench.CASE))
