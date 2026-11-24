"""Frame tools on synthetic data only: no game offsets and no reference measurements."""

import importlib.util
import sys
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


TILT = 1.4669
GAIN = 0.25


def synthetic(n=600, tilt=TILT, gain=GAIN, speed=6.0):
    """A kart turning left and right at constant speed on flat ground, built from the model."""
    fc = load_tool("frames_check")
    yaw = np.radians(np.where((np.arange(n) // 100) % 2 == 0, 1.0, -1.0) * (np.arange(n) > 50))
    heading = np.cumsum(yaw) + np.pi
    a = np.radians(tilt)
    B = np.zeros((n, 3, 3))
    for i, h in enumerate(heading):
        fwd = np.array([np.sin(h), 0.0, np.cos(h)])  # heading = atan2(x, z)
        left = np.array([np.cos(h), 0.0, -np.sin(h)])
        up = np.array([0.0, 1.0, 0.0])
        # chassis axes: the ground forward axis tilted down by `tilt` about the left axis
        B[i, 0] = left
        B[i, 1] = np.cos(a) * up + np.sin(a) * fwd
        B[i, 2] = np.cos(a) * fwd - np.sin(a) * up
    V = np.full(n, speed)
    Fp = fc.ground_forward(B, tilt)
    M = np.zeros((n, 3))
    M[0] = V[0] * Fp[0]
    for i in range(1, n):
        f = Fp[i]
        M[i] = V[i] * f + (1 - gain) * (M[i - 1] - (M[i - 1] @ f) * f)
    P = np.cumsum(M, axis=0)
    return fc, fc.Updates(np.arange(n) / 60.0, B, P, M, V, "synthetic")


@unittest.skipIf(np is None, "numpy is not installed")
class FrameTests(unittest.TestCase):
    def test_tilt_is_recovered_on_flat_ground(self):
        fc, u = synthetic()
        self.assertAlmostEqual(fc.fit_alpha(u), TILT, places=3)

    def test_gain_is_recovered(self):
        fc, u = synthetic()
        gain, rms = fc.fit_gain([u], TILT)
        self.assertAlmostEqual(gain, GAIN, delta=0.006)
        self.assertLess(rms, 1e-3)

    def test_speed_is_the_ground_forward_projection(self):
        fc, u = synthetic()
        res = fc.speed_residuals(u, TILT)
        self.assertLess(res["ground_forward"]["rms"], 1e-5)
        self.assertGreater(res["chassis_forward"]["rms"], 1e-3)

    def test_model_beats_speed_times_axis_in_turns(self):
        fc, u = synthetic()
        m = fc.metrics(u, TILT, GAIN)
        self.assertLess(
            m["movement_horizontal_rms"]["model"],
            0.05 * m["movement_horizontal_rms"]["v_times_ground_forward"],
        )

    def test_segments_cut_at_a_jump_in_movement(self):
        fc, u = synthetic()
        u.M[300:] += np.array([2.0, 0.0, 0.0])  # a wall hit
        cuts = fc.segments(u)
        self.assertEqual(len(cuts), 2)
        self.assertEqual(cuts[0][1], 300)

    def test_group_updates_keeps_the_last_read_of_each_basis(self):
        fc = load_tool("frames_check")
        eye = np.eye(3)
        turned = np.array([[0.0, 0, 1], [0, 1, 0], [-1, 0, 0]])
        B = np.array([eye, eye, turned])
        t = np.array([0.0, 1.0, 2.0])
        P = np.array([[0.0, 0, 0], [1.0, 0, 0], [2.0, 0, 0]])
        M = P.copy()
        V = np.array([5.0, 6.0, 7.0])
        u = fc.group_updates(t, B, P, M, V)
        self.assertEqual(len(u), 2)
        self.assertEqual(u.V.tolist(), [6.0, 7.0])


if __name__ == "__main__":
    unittest.main()
