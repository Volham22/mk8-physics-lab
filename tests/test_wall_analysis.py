"""Tests of tools/wall_analysis.py: the hypothesis forms of the wall response and the committed dev analysis."""

import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import wall_analysis as wa  # noqa: E402

OUT = ROOT / "experiments/mk8dx-4.0.0-wall-dev-analysis.v1.json"


class Forms(unittest.TestCase):
    def test_constants_of_the_forms(self):
        self.assertAlmostEqual(wa.factor_grounded(0.0), 0.9)
        self.assertAlmostEqual(wa.factor_grounded(1.0), 0.0)
        self.assertAlmostEqual(wa.factor_airborne(0.0), 0.99)
        self.assertAlmostEqual(wa.factor_airborne(1.0), 0.3)

    def test_x_of_head_on_and_grazing(self):
        n = np.array([1.0, 0.0, 0.0])
        self.assertAlmostEqual(wa.x_of(np.array([-3.0, 0.0, 0.0]), n), 1.0)
        self.assertAlmostEqual(wa.x_of(np.array([0.0, 0.0, 3.0]), n), 0.0)
        self.assertEqual(wa.x_of(np.array([3.0, 0.0, 0.0]), n), 0.0)  # moving away is clamped to 0
        self.assertIsNone(wa.x_of(np.zeros(3), n))

    def test_leaning_normal_lowers_x(self):
        n = np.array([0.958, 0.287, 0.0])
        n = n / np.linalg.norm(n)
        flat = wa.x_of(np.array([-1.0, 0.0, 0.0]), np.array([1.0, 0.0, 0.0]))
        lean = wa.x_of(np.array([-1.0, 0.0, 0.0]), n)
        self.assertLess(lean, flat)


class Committed(unittest.TestCase):
    def test_only_dev_events_without_sealed_responses(self):
        d = json.loads(OUT.read_text())
        dev = set(json.loads((ROOT / "experiments/mk8dx-4.0.0-wall-events.v1.json").read_text())["split"]["dev"])
        self.assertTrue(all(e["run"] in dev for e in d["events"]))
        self.assertEqual(d["summary"]["matched"], len(d["events"]))

    def test_known_events(self):
        d = json.loads(OUT.read_text())
        ev = {(e["run"], e["label"], e["update"]): e for e in d["events"]}
        a8 = ev[("steering-v1", "a8", 272)]
        self.assertEqual(a8["direction"], "reverse")
        self.assertAlmostEqual(a8["speed"], 3.15, places=2)


if __name__ == "__main__":
    unittest.main()
