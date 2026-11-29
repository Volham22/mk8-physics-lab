"""Tests of tools/course_geometry.py on synthetic data (no game data needed)."""

import struct
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import course_geometry as cg  # noqa: E402


class CourseGeometry(unittest.TestCase):
    def test_yaz0_literals_and_a_back_reference(self):
        # flags 0b11110000: four literals 'abab' then four back references (distance 2, length 3) is cut at 10 bytes
        body = bytes([0b11110000]) + b"abab" + bytes([0x10, 0x01]) + bytes([0x10, 0x01]) + bytes([0x10, 0x01])
        data = b"Yaz0" + struct.pack(">I", 10) + bytes(8) + body
        self.assertEqual(cg.yaz0(data), b"abababababab"[:10])

    def test_prism_rule_rebuilds_a_right_triangle(self):
        # triangle P=(0,0,0), V2=(4,0,0), V3=(0,0,3) in the y = 0 plane, face normal +y
        p = np.array([[0.0, 0, 0]])
        fn = np.array([[0.0, 1, 0]])
        v2 = np.array([4.0, 0, 0])
        # edge normals of the Wii format: A on edge P-V3, B on edge P-V2 (outward), C on edge V2-V3, all in the plane
        a = np.array([[-1.0, 0, 0]])
        b = np.array([[0.0, 0, -1.0]])
        c = np.array([[3.0, 0, 4.0]]) / 5.0
        # height h satisfies V2 = P + (B x F) h / ((B x F) . C): solve for h from the known V2
        cb = np.cross(b[0], fn[0])
        height = float(np.linalg.norm(v2) * np.dot(cb, c[0]) / np.linalg.norm(cb))
        tri = cg.prism_triangles(np.array([height]), p, fn, a, b, c)
        np.testing.assert_allclose(tri[0, 1], v2, atol=1e-9)

    def test_distance_to_a_triangle(self):
        tri = np.array([[[0.0, 0, 0], [4, 0, 0], [0, 0, 3]]])
        self.assertAlmostEqual(float(cg.distance(np.array([1.0, 2.0, 1.0]), tri)[0]), 2.0)
        self.assertAlmostEqual(float(cg.distance(np.array([-3.0, 0.0, 0.0]), tri)[0]), 3.0)


if __name__ == "__main__":
    unittest.main()
