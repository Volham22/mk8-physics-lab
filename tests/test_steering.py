"""Steering tools on synthetic data only: no game offsets and no reference measurements."""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:  # the analysis tools need numpy, the telemetry client does not
    np = None

TOOLS = Path(__file__).resolve().parent.parent / "tools"


def load_tool(name):
    sys.path.insert(0, str(TOOLS))
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class FollowPhaseTests(unittest.TestCase):
    """The waypoint follower of `steering_plan`, on made-up poses."""

    @classmethod
    def setUpClass(cls):
        cls.plan = load_tool("steering_plan")

    def keys(self, points, position, heading, speed=1.0, tapped=False, **spec):
        path = self.plan.Path2D(points)
        return self.plan.follow_keys(
            {"path": points, **spec}, path, position, heading, speed, tapped
        )

    def test_bearing_is_zero_toward_minus_z_and_positive_toward_minus_x(self):
        self.assertAlmostEqual(self.plan.bearing(0, -1), 0.0)
        self.assertAlmostEqual(self.plan.bearing(-1, 0), 90.0)
        self.assertAlmostEqual(self.plan.bearing(1, 0), -90.0)

    def test_steers_toward_the_path_and_halves_the_stick_when_close(self):
        ahead = [[0, 0], [0, -500]]
        self.assertEqual(self.keys(ahead, (0, 0), 0.0), {"a"})
        self.assertEqual(self.keys(ahead, (0, 0), 20.0), {"a", "Right"})
        self.assertEqual(self.keys(ahead, (0, 0), -5.0), {"a", "Left", "d"})

    def test_reverse_keeps_the_nose_back_and_flips_the_keys(self):
        back = [[0, 0], [0, 500]]
        self.assertEqual(self.keys(back, (0, 0), 0.0, reverse=True), {"s"})
        self.assertEqual(self.keys(back, (0, 0), 20.0, reverse=True), {"s", "Left"})

    def test_quiet_circle_holds_the_throttle_with_a_neutral_stick(self):
        ahead = [[0, 0], [0, -500]]
        spec = {"max_speed": 3.0, "quiet": [[0, 0, 50]]}
        self.assertEqual(self.keys(ahead, (0, -10), 30.0, speed=5.0, **spec), {"a"})
        self.assertEqual(self.keys(ahead, (0, -200), 0.0, speed=5.0, **spec), set())
        self.assertEqual(self.keys(ahead, (0, -200), 0.0, speed=5.0, tapped=True, **spec), {"a"})

    def test_drives_to_the_end_taps_once_and_stops(self):
        # a kart that moves 2 units per step down -z, and faster while the throttle is the only key
        state = {"z": 0.0, "speed": 2.0, "time": 0.0, "keys": set()}
        pressed = []

        def pose():
            return (0.0, state["z"]), 0.0, state["speed"]

        def switch(keys):
            state["keys"] = set(keys)
            pressed.append(set(keys))

        def sleep(seconds):
            state["time"] += 0.05
            state["speed"] = 0.0 if "s" in state["keys"] else state["speed"]
            state["z"] -= state["speed"]

        spec = {
            "path": [[0, 0], [0, -100]],
            "max_seconds": 60,
            "taps": [{"key": "q", "near": [0, -40], "within": 5}],
        }
        why = self.plan.run_follow(spec, pose, switch, clock=lambda: state["time"], sleep=sleep)[0]
        self.assertEqual(why, "arrived")
        taps = [i for i, keys in enumerate(pressed) if "q" in keys]
        self.assertEqual(taps, list(range(taps[0], taps[0] + len(taps))))
        self.assertLessEqual(len(taps), 4)

        state.update(z=0.0, speed=2.0, time=0.0)
        why, position = self.plan.run_follow(
            dict(spec, taps=[], stop=True), pose, switch, clock=lambda: state["time"], sleep=sleep
        )[:2]
        self.assertEqual(why, "stopped")
        self.assertLess(abs(position[1] + 70.0), 5.0)

    def test_a_plan_with_a_follow_phase_is_valid(self):
        self.plan.validate([{"phase": "p", "follow": {"path": [[0, 0], [1, 1]], "max_seconds": 5}}])
        with self.assertRaises(ValueError):
            self.plan.validate([{"phase": "p", "follow": {"path": [[0, 0]], "max_seconds": 5}}])


@unittest.skipIf(np is None, "numpy is not installed")
class SteeringModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.law_tool = load_tool("steering_law")
        cls.fit = load_tool("steering_fit")

    def law(self):
        return self.fit.Law(0.9, 0.7, 0.7, 0.05, 0.02, [0.0, 1.0, 8.0], [0.0, 1.0, 1.0])

    def segment(self, v, u):
        n = len(u)
        return {"v": np.full(n, float(v)), "u": np.array(u, float), "r": np.zeros(n)}

    def test_step_response_has_two_stages(self):
        # stick gain 0.9 then rate gain 0.7: 0.63, 0.882 of the limit, as measured from rest
        r = self.law().yaw(self.segment(5.0, [0, 0, 0] + [1] * 12))
        self.assertTrue(np.allclose(r[:3], 0.0))
        self.assertAlmostEqual(r[3], 0.63)
        self.assertAlmostEqual(r[4], 0.63 + 0.7 * (0.99 - 0.63))
        self.assertAlmostEqual(r[-1], 1.0, places=2)

    def test_reversal_is_linear_in_the_step(self):
        # Left to Right is the same filter driven by a step of two: 1 - 2 * 0.63 = -0.26
        r = self.law().yaw(self.segment(5.0, [1] * 12 + [-1] * 4))
        self.assertAlmostEqual(r[11], 1.0, places=2)
        self.assertAlmostEqual(r[12], 1 - 2 * 0.63, places=2)
        self.assertAlmostEqual(r[13], 1 - 2 * 0.882, places=2)

    def test_no_yaw_at_rest_with_a_key_held(self):
        r = self.law().yaw(self.segment(0.0, [1] * 30))
        self.assertTrue(np.allclose(r, 0.0))

    def test_reverse_flips_the_sign(self):
        forward = self.law().yaw(self.segment(3.0, [0, 0, 0] + [1] * 8))
        reverse = self.law().yaw(self.segment(-3.0, [0, 0, 0] + [1] * 8))
        self.assertTrue(np.allclose(forward, -reverse))

    def test_release_decays_at_the_speed_dependent_rate(self):
        seg = self.segment(5.0, [1] * 30 + [0] * 3)
        r = self.law().yaw(seg)
        b = 0.05 + 0.02 * 5.0
        f1 = 1.0 * (1 - 0.7)
        expected = r[29] + b * (f1 - r[29])
        self.assertAlmostEqual(r[30], expected)

    def test_turn_drag_uses_the_drive_mode(self):
        seg = {
            "v": np.full(6, 5.0),
            "u": np.array([0, 0, 1, 1, 1, 1], float),
            "mode": "throttle",
            "until_mode": "throttle",
            "n_speed": 6,
            "gas_from": 0,
            "gas_until": 0,
        }
        v = self.fit.speed_one_step(seg, 0.8, 0.3, 0.004)
        self.assertAlmostEqual(v[1], 5.0 + 0.0105 * (7.825 - 5.0))  # no steering yet
        m = 0.8
        self.assertAlmostEqual(v[2], 5.0 + 0.0105 * (7.825 - 5.0) - 0.004 * 5.0 * m)
        coast = dict(seg, mode="coast")
        self.assertAlmostEqual(
            self.fit.speed_one_step(coast, 0.8, 0.3, 0.004)[1], 5.0 - 0.020005 * 5.0
        )
        brake = dict(seg, mode="brake")
        self.assertAlmostEqual(
            self.fit.speed_one_step(brake, 0.8, 0.3, 0.004)[1], 5.0 + 0.014 * (-4.0 - 5.0)
        )

    def test_drive_laws(self):
        drive = self.fit.drive
        self.assertAlmostEqual(drive(-3.0, "brake"), 0.014 * (-4.0 + 3.0))  # approaches -4.0
        self.assertAlmostEqual(drive(-4.0, "brake"), 0.0)  # the cap
        self.assertAlmostEqual(drive(0.0, "brake"), -0.056)  # no pause at zero
        self.assertAlmostEqual(drive(4.0, "coast"), -0.020005 * 4.0)
        self.assertAlmostEqual(drive(-4.0, "coast"), 0.05 * 4.0)  # reverse coast is x0.95

    def test_turn_direction_follows_the_sign_of_the_speed(self):
        seg = {"v": np.array([-1.0] * 5 + [1.0] * 5), "u": np.ones(10), "r": np.zeros(10)}
        r = self.law().yaw(seg)
        self.assertLess(r[4], 0.0)  # reversing: Left lowers the heading
        self.assertGreater(r[9], 0.0)  # moving forward: Left raises it

    def test_response_index_finds_the_first_step(self):
        t = np.arange(20) * 0.0167
        r = np.r_[np.zeros(8), 0.5, 0.7, np.full(10, 0.79)]
        v = np.full(20, 5.0)
        self.assertEqual(self.fit.response_index(t, r, v, t[6], onset=True), 8)
        release = np.r_[np.full(8, 0.79), 0.7, 0.6, np.full(10, 0.5)]
        self.assertEqual(self.fit.response_index(t, release, v, t[6], onset=False), 8)
        self.assertIsNone(self.fit.response_index(t, np.zeros(20), v, t[6], onset=True))

    def test_key_windows_follow_changed_keys_only(self):
        with tempfile.TemporaryDirectory() as directory:
            events = [
                {"keys": ["a", "Left"], "pressed": True, "host_ns": 1_000_000_000},
                {"keys": ["Left"], "pressed": False, "host_ns": 1_500_000_000},
                {"keys": ["a"], "pressed": False, "host_ns": 2_000_000_000},
            ]
            Path(directory, "k.keyboard.ndjson").write_text(
                "\n".join(map(json.dumps, events)) + "\n"
            )
            windows = self.law_tool.key_windows(directory, "k", 0)
        self.assertEqual(sorted(windows), [("Left", 1.0, 1.5), ("a", 1.0, 2.0)])

    def test_chains_join_touching_windows_and_cut_at_a_short_tap(self):
        windows = [
            ("Left", 10.0, 10.3),
            ("Right", 10.3, 10.6),
            ("Left", 10.6, 10.61),
            ("Right", 12.0, 12.3),
        ]
        got = self.fit.chains(windows, 0.0)
        self.assertEqual([len(chain) for chain, _ in got], [2, 1])
        self.assertAlmostEqual(got[0][1], 10.6)  # the short tap marks where the chain ends
        self.assertIsNone(got[1][1])

    def test_wrap_crosses_the_heading_boundary(self):
        self.assertAlmostEqual(float(self.law_tool.wrap(np.array(-179.0) - np.array(179.0))), 2.0)

    def test_nelder_mead_finds_a_minimum(self):
        x, c = self.fit.nelder_mead(
            lambda p: (p[0] - 2.0) ** 2 + (p[1] + 1.0) ** 2, [0.0, 0.0], [0.5, 0.5]
        )
        self.assertTrue(np.allclose(x, [2.0, -1.0], atol=1e-4))
        self.assertLess(c, 1e-8)

    def test_shared_slope_fit_gives_each_window_its_own_intercept(self):
        brake = load_tool("brake_law")
        v1 = np.linspace(0, -3.5, 40)
        v2 = np.linspace(1.0, -1.0, 40)
        windows = [(v1, -0.056 - 0.014 * v1), (v2, -0.028 - 0.014 * v2)]  # road and a half cap
        slope, intercepts, rms, n = brake.shared_slope_fit(windows)
        self.assertAlmostEqual(slope, -0.014)
        self.assertAlmostEqual(intercepts[0], -0.056)
        self.assertAlmostEqual(intercepts[1], -0.028)
        self.assertAlmostEqual(-intercepts[1] / slope, -2.0)  # the cap of the second window
        self.assertLess(rms, 1e-12)
        self.assertEqual(n, 80)

    def test_reverse_brake_model_file(self):
        path = TOOLS.parent / "models" / "mk8dx-4.0.0-reverse-brake.v1.json"
        model = json.loads(path.read_text())
        self.assertEqual(model["main_build_id"], self.fit.METADATA["main_build_id"])
        self.assertAlmostEqual(model["measured"]["reverse_runup"]["rate"], 0.014, delta=0.0002)
        self.assertGreater(len(model["measured"]["reverse_runup"]["windows"]), 6)
        for window in model["measured"]["reverse_runup"]["windows"]:
            self.assertAlmostEqual(window["cap"], -4.0, delta=0.01)

    def test_model_file_matches_the_tool_metadata(self):
        path = TOOLS.parent / "models" / "mk8dx-4.0.0-steering.v1.json"
        model = json.loads(path.read_text())
        for key in ("id", "game_version", "main_build_id", "synthetic", "scope"):
            self.assertEqual(model[key], self.fit.METADATA[key])
        for direction in ("forward", "reverse"):
            block = model["parameters"][direction]
            self.assertEqual(len(block["knots"]), len(block["rate_limit"]))
            self.assertEqual(block["rate_limit"][0], 0.0)  # no yaw at rest


if __name__ == "__main__":
    unittest.main()
