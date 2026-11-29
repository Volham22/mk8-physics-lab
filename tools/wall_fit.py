#!/usr/bin/env python3
"""Fit the first wall contact law (TODO item 43) and write models/mk8dx-4.0.0-wall.v1.json.

Training data (all in-sample for this law): the dev wall events of item 37 outside the drift runs (steering-v1, brake-v1, surface-v1, heldout-v1)
matched to a mesh wall within 20 units, plus the first contact of each `a` run of the live session wall-dev-v1 (the `b` runs repeat the
`a` runs to the update, so they add nothing; the hold-* and drift-wall runs are not used: steering held into the wall and a drift are
other regimes). Held-out events (item 37) and the later `wall-eval-v1` session are not read.

The law acts once at the contact update, on the result of the ground step. With x = clamp(-m^ . n, 0, 1) from the movement before the contact
(tools/wall_analysis.py), direction forward or reverse (the sign of the speed):
  speed'      = speed x clamp(s0 + s1 x, -1, 1)                   (the speed settled 3 updates after the contact; rebound when negative)
  movement'   : the part along the wall normal is turned back with factor `restitution` (it points away from the wall), the part along the wall
                is multiplied by `tangent_keep` (both measured one update after the contact)
  heading'    : turned toward the wall direction by `yaw_fraction` of the angle between them when x < `yaw_x_max` (0.7 is the gate of the code reading
                of the report; a hypothesis), spread by the model's own yaw-rate decay.
Output parameters are per direction. Usage: wall_fit.py [--write]
"""

import argparse
import glob
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import course_geometry as cg  # noqa: E402
import frames_check as fc  # noqa: E402
import wall_analysis as wa  # noqa: E402
import wall_events as we  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LIVE = ROOT / "captures/suyu-discovery-fw225-wall-dev-v1"
EVENTS = ROOT / "experiments/mk8dx-4.0.0-wall-events.v1.json"
OUT = ROOT / "models/mk8dx-4.0.0-wall.v1.json"
YAW_X_MAX = 0.7


def observe(fr, i, n3):
    n = n3[[0, 2]] / np.linalg.norm(n3[[0, 2]])
    t = np.array([-n[1], n[0]])
    m0 = fr.M[i][[0, 2]].astype(float)
    sp = float(np.hypot(*m0))
    if sp < 0.5 or i + 11 >= len(fr) or abs(fr.V[i]) < 0.5:
        return None
    nb, tb = float(np.dot(m0, -n)), float(np.dot(m0, t))
    x = wa.x_of(fr.M[i], n3)
    m1 = fr.M[i + 3][[0, 2]].astype(float)  # three updates after: the movement settles (one update after it still mixes the contact and the ground step)
    head = np.degrees(np.arctan2(fr.B[:, 2, 0], fr.B[:, 2, 2]))
    sgn = 1.0 if fr.V[i] > 0 else -1.0
    travel = head[i] if sgn > 0 else head[i] + 180.0
    tang = t if np.dot(t, np.array([np.sin(np.radians(travel)), np.cos(np.radians(travel))])) >= 0 else -t
    a0 = float((np.degrees(np.arctan2(tang[0], tang[1])) - travel + 180) % 360 - 180)  # angle from the travel direction to the wall direction
    dy = float((head[i + 10] - head[i] + 180) % 360 - 180)
    return {"normal": [float(n[0]), float(n[1])], "direction": "forward" if fr.V[i] > 0 else "reverse", "x": x, "s3": float(fr.V[i + 3] / fr.V[i]),
            "e1": float(-np.dot(m1, -n) / nb) if nb > 0.3 else None, "t1": float(np.dot(m1, t) / tb) if abs(tb) > 0.5 else None,
            "kappa": float(dy / a0) if abs(a0) > 3 else None, "speed": abs(float(fr.V[i]))}


def training():
    tris, normals, _, _ = cg.load()
    data = json.loads(EVENTS.read_text())
    dev = set(data["split"]["dev"])
    rows = []
    for e in data["events"]:
        if e["split"] != "dev" or e["class"] != "wall" or e["run"] not in dev or e["run"].startswith("drift") or e["sealed"]:
            continue
        fr = fc.load(ROOT / "captures" / f"suyu-discovery-fw225-{e['run']}", e["label"])
        hit = wa.wall_normal(fr.P[e["update"]], tris, normals)
        o = hit and observe(fr, e["update"], hit[1])
        if o:
            rows.append({"source": f"{e['run']}:{e['label']}:{e['update']}", "run_dir": str(ROOT / "captures" / f"suyu-discovery-fw225-{e['run']}"), "label": e["label"], "update": e["update"], **o})
    for p in sorted(glob.glob(str(LIVE / "*.steer.ndjson"))):
        label = os.path.basename(p)[: -len(".steer.ndjson")]
        if not label.endswith("-a") or label.startswith(("cal", "hold", "drift")):
            continue
        fr = fc.load(LIVE, label)
        ev = we.raw_events(fr)
        hit = ev and wa.wall_normal(fr.P[ev[0]], tris, normals)
        o = hit and observe(fr, ev[0], hit[1])
        if o:
            rows.append({"source": f"wall-dev-v1:{label}:{ev[0]}", "run_dir": str(LIVE), "label": label, "update": int(ev[0]), **o})
    return rows


def fit(rows):
    out = {}
    for d in ("forward", "reverse"):
        sel = [r for r in rows if r["direction"] == d]
        x = np.array([r["x"] for r in sel])
        s = np.array([r["s3"] for r in sel])
        A = np.c_[np.ones_like(x), x]
        coef, *_ = np.linalg.lstsq(A, s, rcond=None)
        res = s - A @ coef
        e = [r["e1"] for r in sel if r["e1"] is not None]
        t = [r["t1"] for r in sel if r["t1"] is not None]
        k = [r["kappa"] for r in sel if r["kappa"] is not None and r["x"] < YAW_X_MAX]
        out[d] = {"speed_intercept": round(float(coef[0]), 4), "speed_slope": round(float(coef[1]), 4),
                  "restitution": round(float(np.median(e)), 3), "tangent_keep": round(float(np.median(t)), 3),
                  "yaw_fraction": round(float(np.median(k)), 3) if k else 0.0,
                  "_n": len(sel), "_speed_rms": round(float(np.sqrt((res**2).mean())), 3),
                  "_speed_rms_constant": round(float(s.std()), 3)}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    rows = training()
    params = fit(rows)
    print(len(rows), "training events")
    print(json.dumps(params, indent=1))
    if args.write:
        doc = {"id": "mk8dx-4.0.0-wall-v1", "version": 1, "game": "Mario Kart 8 Deluxe", "game_version": "4.0.0",
               "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000", "synthetic": False,
               "scope": "Mario Kart Stadium straight walls, Time Trial 150cc, Mario, standard kart, zero coins, flat vertical walls, one contact. Fitted on dev wall events and the `a` runs of wall-dev-v1 (tools/wall_fit.py).",
               "law": "Once at the contact update: speed x clamp(intercept + slope x, -1, 1) with x = clamp(-m.n, 0, 1) from the movement before; the movement along the wall normal is turned back (restitution) and the part along the wall scaled (tangent_keep); the heading turns toward the wall direction by yaw_fraction of the angle between them when x < yaw_x_max. Empirical fit of the state three updates after the contact; the game applies its speed factor at every update in contact (report section on the contact handler), which this law does not model.",
               "parameters": {"yaw_x_max": YAW_X_MAX, **{d: {k: v for k, v in p.items() if not k.startswith("_")} for d, p in params.items()}},
               "measured": {d: {k[1:]: v for k, v in p.items() if k.startswith("_")} for d, p in params.items()},
               "fit_status": "in_sample for every training event listed in training_events",
               "training_events": [r["source"] for r in rows]}
        OUT.write_text(json.dumps(doc, indent=1) + "\n")
        print("wrote", OUT)


if __name__ == "__main__":
    main()
