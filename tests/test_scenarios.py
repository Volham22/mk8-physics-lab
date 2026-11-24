"""Scenario export helpers on synthetic data only."""

import importlib.util
import sys
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:
    np = None

TOOLS = Path(__file__).resolve().parent.parent / "tools"


def load_tool(name):
    sys.path.insert(0, str(TOOLS))
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@unittest.skipIf(np is None, "numpy is not installed")
class ScenarioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool("model_scenarios")

    def test_heading_is_unwrapped_across_the_branch_cut(self):
        yaw = np.array([178.0, 179.5, -179.0, -177.5])
        unwrapped = self.tool.unwrap_heading(yaw)
        self.assertTrue(np.allclose(np.diff(unwrapped), 1.5))

    def test_reference_starts_after_the_seed_and_is_relative(self):
        speed = np.array([1.0, 2.0, 3.0])
        heading = np.array([10.0, 11.0, 12.0])
        position = np.array([[100.0, 0, 50.0], [101.0, 0, 52.0], [103.0, 0, 55.0]])
        movement = np.zeros((3, 3))
        rows = self.tool.reference_rows(speed, heading, position, movement)
        self.assertEqual([r["frame"] for r in rows], [1, 2])
        self.assertEqual(rows[1]["values"]["position_x"], 3.0)
        self.assertEqual(rows[1]["values"]["position_z"], 5.0)


if __name__ == "__main__":
    unittest.main()
