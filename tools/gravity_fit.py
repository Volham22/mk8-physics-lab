#!/usr/bin/env python3
"""Find ballistic flights in per-update captures and fit the vertical acceleration (TODO item 13).

Read-only. A flight is a run of at least MIN_RUN consecutive updates whose change in the vertical
movement (the second difference of the height) stays within TOLERANCE of the run's own mean and
inside the band GRAVITY_BAND, so the height is a parabola. The first and last TRIM updates of a
run are dropped (take-off and landing contacts). No road normal is observed, so a long curved
surface could pass this test; the fit therefore also reports the dependence on the vertical
movement (a drag term) and the spread between flights.

Per flight: dMy = -g + c * My (My is the vertical movement before the update). Pooled over flights
by least squares on all updates. Nothing here reads a model file.

Usage: gravity_fit.py RUN:LABEL...            report
       gravity_fit.py --out FILE RUN:LABEL...   also write the versioned model file
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frames_check as fc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MIN_RUN = 8
TRIM = 1
TOLERANCE = 0.02
GRAVITY_BAND = (-0.25, -0.05)
MAX_GAP_S = 0.025  # a longer gap between observed updates may hide an update


def flights(u):
    my = u.M[:, 1]
    dd = np.diff(my)
    gap = np.diff(u.t) > MAX_GAP_S
    out = []
    k = 0
    while k < len(dd):
        if GRAVITY_BAND[0] < dd[k] < GRAVITY_BAND[1] and not gap[k]:
            j = k
            while (
                j + 1 < len(dd)
                and not gap[j + 1]
                and GRAVITY_BAND[0] < dd[j + 1] < GRAVITY_BAND[1]
                and abs(dd[j + 1] - dd[k : j + 1].mean()) < TOLERANCE
            ):
                j += 1
            if j - k + 1 >= MIN_RUN:
                out.append((k + TRIM, j - TRIM))
            k = j + 1
        else:
            k += 1
    return out


def fit(x, y):
    a = np.c_[np.ones_like(x), x]
    c, *_ = np.linalg.lstsq(a, y, rcond=None)
    return c, float(np.std(y - a @ c))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("specs", nargs="+")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    xs, ys, rows = [], [], []
    for spec in args.specs:
        run, label = spec.split(":")
        u = fc.load(ROOT / run, label)
        my, dd = u.M[:, 1], np.diff(u.M[:, 1])
        for a, b in flights(u):
            x, y = my[a : b + 1], dd[a : b + 1]
            xs.append(x)
            ys.append(y)
            rows.append((label, a, b, b - a + 1, float(y.mean()), float(y.std()), u.V[a]))
            print(
                f"{label} {a}-{b} n={b - a + 1} dMy mean {y.mean():+.4f} sd {y.std():.4f}"
                f" speed {u.V[a]:.2f} z {u.P[a, 2]:.0f} height {u.P[a, 1] - u.P[0, 1]:.1f}"
            )
    x, y = np.concatenate(xs), np.concatenate(ys)
    (g0, c), resid = fit(x, y)
    per_flight = np.array([r[4] for r in rows])
    print(
        f"\n{len(rows)} flights, {len(y)} updates\n"
        f"constant gravity: mean dMy {y.mean():+.4f} sd {y.std():.4f}; "
        f"per-flight means {per_flight.mean():+.4f} sd {per_flight.std():.4f}\n"
        f"with drag term: dMy = {g0:+.4f} + {c:+.5f} * My, residual sd {resid:.4f}"
    )
    if args.out:
        doc = {
            "id": "mk8dx-4.0.0-gravity-v1",
            "version": 1,
            "game": "Mario Kart 8 Deluxe",
            "game_version": "4.0.0",
            "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
            "synthetic": False,
            "scope": "Excitebike Arena Time Trial, 150cc, Mario, standard kart, zero coins, throttle held or released, no item. Vertical movement is in native units per update.",
            "law": "while the kart is off the road the vertical movement changes by gravity_per_update per update (My[n+1] = My[n] + gravity_per_update). The flights show a spread of about 5% between flights and a drift of 0.0008 per update within a flight that this constant does not reproduce. Hypothesis, not tested here: the horizontal movement follows the ground laws unchanged in flight.",
            "parameters": {
                "gravity_per_update": float(y.mean()),
                "gravity_per_second_squared": float(y.mean()) * 3600.0,
            },
            "measured": {
                "flights": len(rows),
                "updates": int(len(y)),
                "sd_per_update": float(y.std()),
                "per_flight_mean_sd": float(per_flight.std()),
                "drag_fit": {"intercept": float(g0), "coefficient_on_vertical_movement": float(c)},
                "criteria": {
                    "min_run": MIN_RUN,
                    "trim": TRIM,
                    "tolerance": TOLERANCE,
                    "band": list(GRAVITY_BAND),
                },
            },
            "fit_captures": list(args.specs),
        }
        args.out.write_text(json.dumps(doc, indent=1) + "\n")
        print("wrote", args.out)


if __name__ == "__main__":
    main()
