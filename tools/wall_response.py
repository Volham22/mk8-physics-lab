#!/usr/bin/env python3
"""Measure the response of a kart to a wall contact from a per-update capture and the Stadium mesh (TODO items 40 and 41).

For each (capture, update) the tool takes the nearest steep mesh triangle to the kart position as the wall (tools/course_geometry.py),
its horizontal normal `n` (pointing into the road), and reports from the movement vector `m` (horizontal) and the speed:
the approach angle between -n and the movement before the contact, speed before and after, and the movement split into the part
along -n (normal) and along the wall (tangent) before and after, plus the heading change. `before` is update i-1, `after` is i+k.
Observation only: it fits nothing. Usage: wall_response.py RUN LABEL UPDATE [UPDATE ...] [--k 1 3 6]
"""

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import course_geometry as cg  # noqa: E402
import frames_check as fc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def measure(fr, i, tris, normals, ks=(1, 3, 6, 10)):
    pos = fr.P[i - 1].astype(float)
    dist, w = cg.nearest(pos, tris, normals, True)
    n3 = normals[w]
    n = np.array([n3[0], n3[2]])
    n = n / np.linalg.norm(n)
    if np.dot(n, fr.P[i - 1][[0, 2]] - tris[w].mean(0)[[0, 2]]) < 0:
        n = -n  # the normal that points to the kart side
    m0 = fr.M[i - 1][[0, 2]].astype(float)
    t = np.array([-n[1], n[0]])

    def split(m):
        return float(np.dot(m, -n)), float(np.dot(m, t))

    s0 = float(np.hypot(*m0))
    out = {"update": int(i), "position": [round(float(x), 1) for x in fr.P[i - 1][[0, 2]]], "wall_distance": round(dist, 2),
           "wall_normal_xz": [round(float(x), 3) for x in n], "wall_normal_y": round(float(n3[1]), 3),
           "speed_before": round(float(fr.V[i - 1]), 3), "move_len_before": round(s0, 3)}
    a = np.degrees(np.arccos(np.clip(np.dot(m0 / s0, -n), -1, 1))) if s0 > 1e-6 else None
    out["approach_angle_deg"] = None if a is None else round(float(a), 1)
    nb, tb = split(m0)
    out["normal_tangent_before"] = [round(nb, 3), round(tb, 3)]
    heading = np.degrees(np.arctan2(fr.B[:, 2, 0], fr.B[:, 2, 2]))
    out["after"] = {}
    for k in ks:
        if i + k < len(fr):
            m = fr.M[i + k][[0, 2]].astype(float)
            na, ta = split(m)
            out["after"][k] = {"speed": round(float(fr.V[i + k]), 3), "move_len": round(float(np.hypot(*m)), 3),
                               "normal_tangent": [round(na, 3), round(ta, 3)],
                               "heading_change_deg": round(float((heading[i + k] - heading[i - 1] + 180) % 360 - 180), 2)}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", type=Path)
    ap.add_argument("label")
    ap.add_argument("updates", type=int, nargs="+")
    ap.add_argument("--k", type=int, nargs="+", default=[1, 3, 6, 10])
    args = ap.parse_args()
    tris, normals, _, _ = cg.load()
    fr = fc.load(ROOT / args.run if not args.run.is_absolute() else args.run, args.label)
    for i in args.updates:
        r = measure(fr, i, tris, normals, tuple(args.k))
        print(args.label, r)


if __name__ == "__main__":
    main()
