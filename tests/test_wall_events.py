"""Tests of tools/wall_events.py: the fixed classification rules and the committed census."""

import json
import unittest
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import wall_events as we  # noqa: E402

EVENTS = ROOT / "experiments/mk8dx-4.0.0-wall-events.v1.json"
NOKEYS = {"held": [], "h_recent": False, "q_recent": False}

class Fr:
    def __init__(self, M, V):
        self.M, self.V = np.array(M, float), np.array(V, float)

    def __len__(self):
        return len(self.V)

def frames(before, after, vy=None, n=60, i=30):
    M = [[*before[:1], 0.0, *before[1:]]] * n
    for k in range(i + 1, n):
        M[k] = [after[0], 0.0, after[1]]
    M = np.array(M, float)
    if vy:
        M[i - 10 : i, 1] = vy
        M[i + 1 :, 1] = 0.0
    V = np.linalg.norm(M[:, [0, 2]], axis=1)
    return Fr(M, V)

def events(run, label):
    doc = json.loads(EVENTS.read_text())
    return [e for e in doc["events"] if e["run"] == run and e["label"] == label]

def near(evs, update, cls, tol=3):
    return any(abs(e["update"] - update) <= tol and e["class"] == cls for e in evs)

class WallEvents(unittest.TestCase):
    def test_head_on_hit_is_a_wall(self):
        self.assertEqual(we.classify(frames((0, 4), (0, 0.5)), 30, NOKEYS)[0], "wall")

    def test_turned_movement_is_a_wall(self):
        self.assertEqual(we.classify(frames((0, 4), (3, 3)), 30, NOKEYS)[0], "wall")

    def test_vertical_step_after_a_flight_is_a_landing(self):
        self.assertEqual(we.classify(frames((0, 4), (0, 3.2), vy=-1.0), 30, NOKEYS)[0], "landing")

    def test_a_landing_after_a_hop_does_not_cut(self):
        fr = frames((0, 4), (0, 3.2), vy=-1.0)
        self.assertEqual(we.classify(fr, 30, {**NOKEYS, "h_recent": True})[0], "hop_landing")
        self.assertIn("landing", we.CUT_CLASSES)
        self.assertNotIn("hop_landing", we.CUT_CLASSES)

    def test_slow_slide_has_no_turn_measured(self):
        self.assertEqual(we.classify(frames((0.1, 0.1), (-0.1, 0.1)), 30, NOKEYS)[0], "lowspeed")

    def test_speed_step_without_turn_is_surface_or_transient(self):
        fr = frames((0, 5), (0, 4.4))
        self.assertEqual(we.classify(fr, 30, NOKEYS)[0], "surface")
        self.assertEqual(we.classify(fr, 30, {**NOKEYS, "h_recent": True})[0], "transient")

    def test_known_events_of_the_census(self):
        self.assertTrue(near(events("steering-v1", "a8"), 272, "wall"))  # reverse hit
        self.assertTrue(near(events("steering-v1", "a8"), 806, "wall"))  # forward hit
        e1 = [e for e in events("brake-v1", "e1") if e["class"] == "wall" and abs(e["position"][0] + 46.1) < 0.5]
        self.assertTrue(e1, "the reverse hit at x = -46.1")
        for update in (612, 1223, 1663):  # the grass-edge barrier contacts of geval
            self.assertTrue(near(events("surface-v1", "geval"), update, "wall"))
        self.assertTrue(near(events("air-v1", "e1"), 347, "landing"))  # an Excitebike landing

    def test_split_is_frozen_and_held_out_is_sealed(self):
        doc = json.loads(EVENTS.read_text())
        assert doc["split"]["dev"] == we.DEV and doc["split"]["held_out"] == we.HELD_OUT
        assert not set(we.DEV) & set(we.HELD_OUT)
        held = [e for e in doc["events"] if e["split"] == "held_out"]
        assert held and all(e["sealed"] and e["speed_after"] is None for e in held)
        assert all(not e["sealed"] for e in doc["events"] if e["split"] != "held_out")
        assert "steering-v1" in we.DEV and ("steering-v1", "a6") in we.EXCLUDED

if __name__ == "__main__":
    unittest.main()
