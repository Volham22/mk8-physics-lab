#!/usr/bin/env python3
"""Compare the game's collision query records (a GDB log of session wall-v1) with the extracted mesh (TODO item 38 b).

Input: the `wall.log` written by tools/gdb/wall-v1.gdb and wall-v1-records.gdb (lines `P idx record flags vx vy vz ... code | x z`
are the records the game reads in its query loop, module offset 0x18a444 of the main build 2c336a9b...). Read-only analysis.

For a random sample of `P` records it takes the nearest floor triangle of the mesh at the record's position and height and
checks (1) that the u16 at record+216 equals the mesh attribute, (2) that the direction of the vector at record+52..+60 equals
the mesh face normal. It also counts records whose vector is wall-like (|normal y| below 0.5) over the whole log. The result
is written into the `validation.game_query_records` key of courses/mk8dx-4.0.0-mario-kart-stadium.v1.json.

Usage: wall_records_check.py [LOG] [--samples 400]
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import course_geometry as cg  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "captures/suyu-discovery-fw225-wall-v1/wall.log"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log", nargs="?", type=Path, default=LOG)
    ap.add_argument("--samples", type=int, default=400)
    args = ap.parse_args()
    tris, normals, attr, _ = cg.load()
    rows = [line.split() for line in args.log.read_text().splitlines() if line.startswith("P ")]
    vec = np.array([[float(r[4]), float(r[5]), float(r[6])] for r in rows])
    length = np.linalg.norm(vec, axis=1)
    unit_y = np.where(length > 1e-6, vec[:, 1] / np.maximum(length, 1e-9), np.nan)
    pick = np.random.default_rng(0).choice(len(rows), min(args.samples, len(rows)), replace=False)
    same_code, dots, mismatches = 0, [], Counter()
    for i in pick:
        r = rows[i]
        point = np.array([float(r[12]), float(r[9]), float(r[13])])
        mask = (np.abs(normals[:, 1]) >= cg.STEEP) & (tris.min(1)[:, [0, 2]] - 5 < point[[0, 2]]).all(1) & (tris.max(1)[:, [0, 2]] + 5 > point[[0, 2]]).all(1)
        idx = np.where(mask)[0]
        k = idx[cg.distance(point, tris[idx]).argmin()]
        code = int(r[10], 16)
        same_code += int(attr[k]) == code
        if int(attr[k]) != code:
            mismatches[(code, int(attr[k]))] += 1
        dots.append(float(np.dot(vec[i] / length[i], normals[k])))
    result = {
        "source": "session wall-v1 (2026-11-29), GDB log of the records read at module offset 0x18a444, run w3 (the e2 plan after a restart) and the idle stretches around it; the `P` logging was added after w2",
        "records_logged": len(rows),
        "sample": int(len(pick)),
        "code_at_plus_216_equals_mesh_attribute": int(same_code),
        "code_mismatches": {f"{a}/{b}": n for (a, b), n in mismatches.items()},
        "vector_direction_vs_mesh_face_normal_dot": {"min": round(min(dots), 5), "median": round(float(np.median(dots)), 5)},
        "vector_length_range": [round(float(length.min()), 3), round(float(length.max()), 3)],
        "codes_seen": {str(k): v for k, v in Counter(int(r[10], 16) for r in rows).items()},
        "wall_like_records_in_whole_log": int((np.abs(unit_y) < 0.5).sum()),
    }
    course = ROOT / "courses/mk8dx-4.0.0-mario-kart-stadium.v1.json"
    doc = json.loads(course.read_text())
    doc["validation"]["game_query_records"] = result
    course.write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
