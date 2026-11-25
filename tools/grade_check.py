#!/usr/bin/env python3
"""Does the road grade change the speed laws? (TODO item 13, offline.)

Read-only. On the Toad Circuit captures (run-up bank and uphill, grade -25 to +26 degrees) the
grade of an update is the angle of its movement vector above the horizontal. Three tables:
the forward throttle-law residual, the coast residual, and the reverse-cap speed change, each
grouped by grade. Updates are selected by which law explains them (throttle within 0.03,
coast within 0.01), so a very large grade effect would be dropped from the first two tables;
the reverse table is not selected on the residual.

Usage: grade_check.py
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frames_check as fc  # noqa: E402

RATE = 0.0105
LIMITS = {"toad-circuit-baby-a": 7.70, "toad-circuit-baby-b": 7.70, "toad-circuit-one-a": 7.875}
BINS = [(-90, -5), (-5, -1), (-1, -0.3), (-0.3, 0.3), (0.3, 1), (1, 5), (5, 90)]


def main():
    reverse = {b: [] for b in BINS}
    for label in fc.TOAD_LABELS:
        u = fc.load(fc.TOAD_RUN, label)
        v, m = u.V, u.M
        grade = np.degrees(np.arctan2(m[:, 1], np.hypot(m[:, 0], m[:, 2])))[:-1]
        dv = np.diff(v)
        limit = LIMITS.get(label, 7.825)
        throttle_res = dv - RATE * (limit - v[:-1])
        coast_res = dv + 0.02 * v[:-1]
        fwd = v[:-1] > 1
        thr = fwd & (np.abs(throttle_res) < 0.03)
        coast = fwd & (np.abs(coast_res) < 0.01) & ~thr
        cap = v[:-1] < -3.9
        print(label, f"{len(v)} updates, grade {grade.min():.1f} to {grade.max():.1f} degrees")
        for name, mask, res in (("throttle", thr, throttle_res), ("coast", coast, coast_res)):
            for lo, hi in BINS:
                s = mask & (grade >= lo) & (grade < hi)
                if s.sum() > 3:
                    print(
                        f"  {name} grade [{lo:g},{hi:g}) n={s.sum()} mean residual {res[s].mean():+.4f}"
                    )
        for lo, hi in BINS:
            s = cap & (grade >= lo) & (grade < hi) & (np.abs(dv) < 0.05)
            reverse[(lo, hi)].extend(dv[s])
    print("Reverse cap (speed below -3.9, braking), speed change per update by grade, all passes")
    for (lo, hi), vals in reverse.items():
        if len(vals) > 3:
            print(
                f"  grade [{lo:g},{hi:g}) n={len(vals)} mean {np.mean(vals):+.4f} sd {np.std(vals):.4f}"
            )


if __name__ == "__main__":
    main()
