"""Drift preparation tools (TODO 17.1) on synthetic data only."""

import importlib.util
import json
import sys
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:
    np = None

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"


def load_tool(name, folder=TOOLS):
    sys.path.insert(0, str(TOOLS))
    spec = importlib.util.spec_from_file_location(name, folder / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class PlanTests(unittest.TestCase):
    def test_validate_accepts_hop_and_modifier_and_rejects_bad_keys(self):
        plan = load_tool("steering_plan")
        plan.validate([{"phase": "ok", "keys": ["a", "Left", "d", "h"], "seconds": 0.5}])
        with self.assertRaises(ValueError):
            plan.validate([{"phase": "bad", "keys": ["z"], "seconds": 1}])
        with self.assertRaises(ValueError):
            plan.validate([{"phase": "mod", "keys": ["a", "d"], "seconds": 1}])

    def test_generated_drift_plans_are_current_and_valid(self):
        plan = load_tool("steering_plan")
        plans = json.loads((ROOT / "tools/plans/drift-v1.json").read_text())
        self.assertIn("kA", plans)
        for phases in plans.values():
            plan.validate(phases)
            self.assertTrue(any("h" in p.get("keys", []) for p in phases))


class SteadyPlanTests(unittest.TestCase):
    def test_steady_plans_and_split_are_current(self):
        plan = load_tool("steering_plan")
        plans = json.loads((ROOT / "tools/plans/drift-steady-v1.json").read_text())
        split = json.loads((ROOT / "tools/plans/drift-steady-v1.split.json").read_text())
        self.assertEqual(set(split["fit"]) | set(split["heldout"]) | set(split["other"]), set(plans))
        self.assertFalse(set(split["fit"]) & set(split["heldout"]))
        for name, phases in plans.items():
            plan.validate(phases)
            self.assertTrue(any("h" in p.get("keys", []) for p in phases))
        # held-out plans mirror the fit plans: uC drifts Left with the stick out (Right), vC drifts Right with it out (Left)
        self.assertIn("Right", next(p for p in plans["uC"] if p["phase"] == "L_out")["keys"])
        self.assertIn("Left", next(p for p in plans["vC"] if p["phase"] == "R_out")["keys"])


@unittest.skipIf(np is None, "numpy is not installed")
class ExporterTests(unittest.TestCase):
    def test_drift_input_follows_the_delay_and_only_when_used(self):
        tool = load_tool("heldout_scenarios")
        t = np.arange(0, 1, 1 / 60)
        rows = [{"throttle": True, "brake": False, "steer": 1} for _ in t]
        tool.add_drift_inputs(rows, {"h": [(0.2, 0.5)], "d": [(0.0, 1.0)]}, t, 0.0225)
        held = [k for k, r in enumerate(rows) if r["drift"]]
        self.assertEqual(held[0], int(np.ceil((0.2 + 0.0225) * 60 - 1e-9)))
        self.assertTrue(all(r["stick_scale"] == 0.5 for r in rows[2:]))
        plain = [{"throttle": True, "brake": False, "steer": 1} for _ in t]
        tool.add_drift_inputs(plain, {"a": [(0.0, 1.0)]}, t, 0.0225)
        self.assertTrue(all(set(r) == {"throttle", "brake", "steer"} for r in plain))


@unittest.skipIf(np is None, "numpy is not installed")
class ChainAndLateKeyTests(unittest.TestCase):
    def test_a_window_seeded_in_a_release_joins_the_drift_before_it(self):
        tool = load_tool("drift_scenarios")
        w = lambda press, release: {"i_press": press, "i_release": release}  # noqa: E731
        end = 100 + tool.RELEASE_UPDATES
        windows = [w(50, 100), w(end + tool.PRE - 1, 200), w(200 + 9, 260), w(260 + tool.RELEASE_UPDATES + tool.PRE, 500)]
        self.assertEqual([len(g) for g in tool.chains(windows)], [3, 1])

    def test_the_received_stick_is_read_back_from_the_filtered_one(self):
        tool = load_tool("drift_scenarios")
        p = json.loads((ROOT / "models/mk8dx-4.0.0-drift.v5.json").read_text())["parameters"]
        keys = [1.0] * 15 + [1.0, 0.5, 0.5, -0.5, 0.0, -1.0, 1.0]
        value = {1.0: 1, 0.5: p["yaw"]["half_stick_in"], 0.0: 0, -0.5: p["yaw"]["half_stick_out"], -1.0: -1}
        speed, q, last = 6.0, [], 0.9
        rate = p["hop"]["stick_rate_const"] + p["hop"]["stick_rate_per_speed"] * speed
        for k, x in enumerate(keys):
            last += rate * (p["hop"]["stick_scale"] * x - last) if k < 15 else p["yaw"]["stick_filter"] * (value[x] - last)
            q.append(last)
        ramp = np.array([0.0] * 15 + [0.05 * (k + 1) for k in range(len(keys) - 15)])
        for side in (1, -1):  # Right, Left
            n = len(keys)
            got = tool.stick_received(side * np.array(q), np.full(n, speed), side * np.full(n, 0.3), ramp)
            self.assertEqual(got[1:].tolist(), keys[1:])

    def test_only_a_lag_of_three_updates_is_late(self):
        tool = load_tool("drift_scenarios")
        got = np.array([0, 0, 0, 0, 0, 0, 0, 1, 1])
        self.assertEqual(tool.first_match(got, 1, 5), 2)
        self.assertIsNone(tool.first_match(got, 0.5, 5))
        self.assertFalse(tool.is_late([{"lag": 2}, {"lag": -1}, {"lag": None}]))
        self.assertTrue(tool.is_late([{"lag": 0}, {"lag": 3}]))


@unittest.skipIf(np is None, "numpy is not installed")
class DriftLawTests(unittest.TestCase):
    def test_slip_is_heading_minus_path(self):
        law = load_tool("drift_law")
        fc = sys.modules["frames_check"]
        n = 5
        yaw = np.radians(10.0)
        basis = np.tile(np.eye(3), (n, 1, 1))
        basis[:, 2] = [np.sin(yaw), 0.0, np.cos(yaw)]
        path = np.radians(4.0)
        move = np.tile([np.sin(path), 0.0, np.cos(path)], (n, 1))
        u = fc.Updates(np.arange(n) / 60, basis, np.zeros((n, 3)), move, np.ones(n))
        q = law.quantities(u)
        self.assertTrue(np.allclose(q["slip"], 6.0))
        self.assertFalse(q["air"].any())


@unittest.skipIf(np is None, "numpy is not installed")
class SparkTests(unittest.TestCase):
    def test_classification_by_hue(self):
        spark = load_tool("spark_reference")
        for colour, rgb in (("blue", (40, 200, 255)), ("orange", (255, 140, 20)), ("purple", (200, 60, 255))):
            roi = np.zeros((40, 40, 3), np.uint8)
            roi[:] = rgb
            self.assertEqual(spark.classify(roi)[0], colour)
        self.assertIsNone(spark.classify(np.full((40, 40, 3), 90, np.uint8))[0])

    def test_runs_merge_consecutive_frames(self):
        spark = load_tool("spark_reference")
        rows = [{"colour": c, "frame": i, "t_s": i / 60, "update": i} for i, c in enumerate([None, "blue", "blue", "orange"])]
        self.assertEqual([r[0] for r in spark.runs(rows)], [None, "blue", "orange"])


    def test_flicker_gaps_are_bridged(self):
        spark = load_tool("spark_reference")
        cols = [None, "blue", None, None, "blue", None, None, None, None, None, None, None, "blue"]
        rows = [{"colour": c, "frame": i, "t_s": i / 60, "update": i} for i, c in enumerate(cols)]
        self.assertEqual([r[0] for r in spark.runs(rows, gap=2)], [None, "blue", None, "blue"])
        self.assertEqual([r[0] for r in spark.runs(rows, gap=8)], [None, "blue"])


class EvalPlanTests(unittest.TestCase):
    def test_eval_plans_are_valid_and_do_not_reuse_the_fit_conditions(self):
        plan = load_tool("steering_plan")
        plans = json.loads((ROOT / "tools/plans/drift-eval-v1.json").read_text())
        fit = json.loads((ROOT / "tools/plans/drift-steady-v1.split.json").read_text())["fit"]
        self.assertFalse(set(plans) & set(fit))
        for phases in plans.values():
            plan.validate(phases)
            self.assertTrue(any("h" in p.get("keys", []) for p in phases))


def stick_order(phases):
    """The sticks of the `h` phases in order, toward the first stick, "|" for a gap without `h`."""
    out, first = [], None
    for p in phases:
        keys = set(p.get("keys", []))
        stick = keys & {"Left", "Right"}
        first = first or (stick if stick and "h" in keys else None)
        size = 0.5 if "d" in keys else 1.0
        now = "|" if "h" not in keys else (size if stick == first else -size) if stick else 0.0
        if now != "|" or out:
            out += [now] if not out or out[-1] != now else []
    return tuple(out[:-1]) if out and out[-1] == "|" else tuple(out)


class EvalPlan3Tests(unittest.TestCase):
    """The plans of item 52, for the fresh evaluation of drift model v2."""

    folder = ROOT / "tools/plans"

    def test_the_file_is_what_the_generator_writes(self):
        sys.path.insert(0, str(self.folder))
        for name, plans in (("make_drift_eval3_plans", "drift-eval-v3.json"), ("make_drift_stage_plans", "drift-stage-v1.json"), ("make_drift_eval4_plans", "drift-eval-v4.json"), ("make_drift_eval5_plans", "drift-eval-v5.json"), ("make_drift_stage3_repeat_plans", "drift-stage3-repeat-v1.json"), ("make_drift_steer_plans", "drift-steer-v1.json")):
            tool = load_tool(name, self.folder)
            self.assertEqual(json.loads((self.folder / plans).read_text()), tool.plans, name)

    def test_the_conditions_are_new(self):
        plans = json.loads((self.folder / "drift-eval-v3.json").read_text())
        names = ("drift-v1", "drift-steady-v1", "drift-charge-v1", "drift-eval-v1", "drift-eval-v2")
        old = {stick_order(p) for n in names for p in json.loads((self.folder / f"{n}.json").read_text()).values()}
        self.assertIn((1.0, -0.5, 1.0), old)  # fA
        for name in ("gA", "gB", "gC", "gD", "gE", "gF"):
            self.assertNotIn(stick_order(plans[name]), old, name)
        stick_s = {n: next(p["seconds"] for p in plans[n] if "h" in p["keys"]) for n in ("gG", "gH", "gI")}
        self.assertTrue(all(s < 0.25 for s in stick_s.values()), "the change falls in the hop")
        repeats = json.loads((self.folder / "drift-eval-v2.json").read_text())
        self.assertTrue(all(plans[f"{n}{k}"] == repeats[n] for n in ("fA", "fC") for k in (2, 3, 4)))


class PredictionTests(unittest.TestCase):
    def test_committed_predictions_are_rate_free_and_consistent(self):
        data = json.loads((ROOT / "experiments/mk8dx-4.0.0-drift-predictions.v1.json").read_text())
        self.assertIn("before any drift recording", data["status"])
        free = data["stages"]["rate_free"]
        t = data["stages"]["thresholds"]
        self.assertAlmostEqual(free["t2_over_t1"], t[1] / t[0], places=3)
        row = data["hop"]["table"][0]
        self.assertAlmostEqual(row["apex_height"], abs(data["hop"]["gravity_per_update"]) * row["airtime_updates"] ** 2 / 8, places=3)


if __name__ == "__main__":
    unittest.main()
