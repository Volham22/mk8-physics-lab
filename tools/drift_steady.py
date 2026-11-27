#!/usr/bin/env python3
"""Steady drift state per condition of the 17.5 plans (`tools/plans/make_drift_steady_plans.py`).

Read-only analysis of the captures. For every plan label the `h` window is cut by `drift_law.cut`
and the steady state is the mean of the per-update quantities over the updates `A..B` after the
press (the slip, the yaw rate and the speed have settled by then in every run; this is checked in the
output by the slope of the slip over that window). Radius = speed / path rate (radians). The stick value
is that of the test stick: +1 inward (toward the drift), 0 neutral, -1 outward, +-0.5 with `d`.

Usage: drift_steady.py [--window 65:95] [--out experiments/mk8dx-4.0.0-drift-steady.v1.json]
Captures: `uA` is in captures/suyu-discovery-fw225-drift-v2 (the first condition of the two-condition
version of its plan), all others in captures/suyu-discovery-fw225-drift-v3.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drift_law as dl  # noqa: E402
import frames_check as fc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUNS = {"uA": "captures/suyu-discovery-fw225-drift-v2"}
V3 = "captures/suyu-discovery-fw225-drift-v3"
STICK = {"in": 1.0, "halfin": 0.5, "neutral": 0.0, "halfout": -0.5, "out": -1.0}
TESTS = ["in", "neutral", "out", "halfin", "halfout", "in", "neutral", "out"]
SPEED_B = {5, 6, 7}  # index of uF..uH (speed B), by position in "ABCDEFGH"


def conditions():
    out = []
    for side, prefix in (("fit", "u"), ("heldout", "v")):
        for i, letter in enumerate("ABCDEFGH"):
            out.append(
                {
                    "label": f"{prefix}{letter}",
                    "set": side,
                    "direction": "Left" if prefix == "u" else "Right",
                    "test_stick": TESTS[i],
                    "stick_value": STICK[TESTS[i]],
                    "speed_class": "B" if i in SPEED_B else "A",
                }
            )
    return out


def steady(cond, a, b):
    run = ROOT / RUNS.get(cond["label"], V3)
    u = fc.load(run, cond["label"])
    windows = dl.cut(str(run), cond["label"])
    if not windows:
        return None
    w = windows[0]
    sign = 1.0 if cond["direction"] == "Left" else -1.0  # mirror Right drifts to the Left frame
    q = dl.quantities(u)
    i0 = w["i_press"]
    hi = min(i0 + b, w["i_release"])
    lo = i0 + a
    if hi - lo < 8:
        return None
    sl = slice(lo, hi + 1)
    slip, yaw, path, v = (sign * q["slip"][sl], sign * q["yaw_rate"][sl], sign * q["path_rate"][sl], q["speed"][sl])
    ok = np.isfinite(slip) & np.isfinite(yaw) & np.isfinite(path)
    n = np.arange(len(slip))[ok]
    slope = float(np.polyfit(n, slip[ok], 1)[0]) if ok.sum() > 3 else None
    path_mean = float(np.mean(path[ok]))
    return {
        **cond,
        "i_press": i0,
        "window_updates": [a, hi - i0],
        "speed_at_press": round(w["speed_at_press"], 3),
        "x_at_press": round(w["x_at_press"], 1),
        "slip_deg": round(float(np.mean(slip[ok])), 2),
        "slip_slope_per_update": None if slope is None else round(slope, 4),
        "yaw_rate_deg": round(float(np.mean(yaw[ok])), 4),
        "path_rate_deg": round(path_mean, 4),
        "speed": round(float(np.mean(v)), 3),
        "radius": None if abs(path_mean) < 1e-3 else round(float(np.mean(v)) / np.radians(path_mean), 0),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--window", default="65:95")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    a, b = (int(x) for x in args.window.split(":"))
    rows = [r for r in (steady(c, a, b) for c in conditions()) if r]
    for r in rows:
        print(
            f"{r['label']} {r['set']:8s} {r['direction']:5s} speed {r['speed_class']} {r['test_stick']:8s} "
            f"v0 {r['speed_at_press']:5.2f} slip {r['slip_deg']:6.2f} (slope {r['slip_slope_per_update']}) "
            f"yaw {r['yaw_rate_deg']:6.3f} path {r['path_rate_deg']:6.3f} speed {r['speed']:5.2f} radius {r['radius']}"
        )
    if args.out:
        args.out.write_text(json.dumps({"window": args.window, "rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
