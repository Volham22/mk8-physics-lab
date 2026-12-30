#!/usr/bin/env python3
"""Fit the drift laws of `models/mk8dx-4.0.0-drift.v1.json` on the FIT set only (TODO 17.8).

MODEL v1 ONLY: does not apply to `models/mk8dx-4.0.0-drift.v2.json`, which `kart-dynamics` uses (report section "Drift model v2").

SUPERSEDED for the path, yaw and release laws by items 23 and 24 (`tools/drift_fit_23_24.py`, report section "Drift stick
response and release"): `--out` would write the old schema (one slip offset, no jump, no release template) that the
Rust model no longer reads, so it is refused. The printed fit values remain the 17.8 results.

The fit set is the Left drifts `uA`..`uH` of the 17.5 plans (the split file `tools/plans/drift-steady-v1.split.json`),
cut from the press to the release. Quantities are per update in the Left frame (Right drifts are mirrored by
the sign), from `tools/drift_law.py`. Laws fitted by least squares:

  yaw       r' = b_r (r_target(x) - r) for the updates after the hop; r_target(x) is the steady yaw rate at the signed stick x
            (the table of `drift_steady.py`), b_r from the transient after the stick change
  kick      the yaw rate during the hop (updates 0..15 after the press), a table, mean over the fit runs
  path      theta' = theta'_prev + b_p (a (s - s0) - theta'_prev), with s the slip angle
  speed     v' = v + rate (L - v) - d(x), d the drift drag, linear in the stick: d0 + d1 x

Usage: drift_fit.py [--out models/mk8dx-4.0.0-drift.v1.json]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drift_law as dl  # noqa: E402
import drift_steady as ds  # noqa: E402
import frames_check as fc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RATE, LIMIT = 0.0105, 7.825
HOP = 15  # updates from the press to the landing
ENTRY = 24  # updates after the press that share the entry stick in every fit run (the test stick changes at 21 plus the input delay)


def fit_runs():
    out = []
    for c in ds.conditions():
        if c["set"] != "fit":
            continue
        run = ROOT / ds.RUNS.get(c["label"], ds.V3)
        u = fc.load(run, c["label"])
        w = dl.cut(str(run), c["label"])
        if not w:
            continue
        w = w[0]
        q = dl.quantities(u)
        i0, i1 = w["i_press"], w["i_release"]
        m = np.hypot(u.M[:, 0], u.M[:, 2])
        qq = {k: q[k][i0 : i1 + 1] for k in ("slip", "yaw_rate", "path_rate", "speed", "heading", "path")}
        qq["w"] = m[i0 : i1 + 1]  # the path speed |movement|: the forward speed is w cos(slip)
        out.append({"cond": c, "q": qq, "n": i1 - i0 + 1})
    return out


def stick_value(cond, k):
    """Signed stick toward the drift at update k after the press: the entry stick (+1) for the first 21 updates, then the test stick."""
    return 1.0 if k < 22 else cond["stick_value"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    runs = fit_runs()
    # yaw target table from the steady means of the fit set
    steady = {}
    for r in runs:
        c = r["cond"]
        sl = slice(65, min(95, r["n"]))
        if sl.stop - sl.start < 8:
            continue
        steady.setdefault(c["stick_value"], []).append(float(np.nanmean(r["q"]["yaw_rate"][sl])))
    table = {x: float(np.mean(v)) for x, v in sorted(steady.items())}
    # kick: mean yaw rate for k = 0..HOP over all fit runs
    kick = [float(np.nanmean([r["q"]["yaw_rate"][k] for r in runs])) for k in range(ENTRY + 1)]
    # hop: the path speed follows the throttle law; the residual per update beyond it, updates 1..HOP
    hd = [r["q"]["w"][k + 1] - r["q"]["w"][k] - RATE * (LIMIT - r["q"]["w"][k]) for r in runs for k in range(1, HOP)]
    hop_extra = float(np.mean(hd))
    # yaw approach factor b_r: after k = 30, regress r[k+1]-r[k] on (target - r)
    xs, ys = [], []
    for r in runs:
        for k in range(30, min(r["n"] - 1, 95)):
            t = np.interp(r["cond"]["stick_value"], list(table), list(table.values()))
            xs.append(t - r["q"]["yaw_rate"][k])
            ys.append(r["q"]["yaw_rate"][k + 1] - r["q"]["yaw_rate"][k])
    xs, ys = np.array(xs), np.array(ys)
    b_r = float(xs @ ys / (xs @ xs))
    # path: regress theta'_{k+1} - theta'_k on (s_k - s0) and theta'_k, from the landing on
    A, Y = [], []
    for r in runs:
        for k in range(HOP + 2, min(r["n"] - 1, 95)):
            p, s = r["q"]["path_rate"][k], r["q"]["slip"][k]
            pn = r["q"]["path_rate"][k + 1]
            if np.isfinite([p, s, pn]).all() and abs(pn - p) < 1.5:
                A.append([s, -p, 1.0])
                Y.append(pn - p)
    coef, *_ = np.linalg.lstsq(np.array(A), np.array(Y), rcond=None)
    # delta = b_p a s - b_p theta' + b_p a (-s0): coef = [b_p a, b_p, -b_p a s0]
    b_p = float(coef[1])
    a = float(coef[0] / b_p)
    s0 = float(-coef[2] / coef[0])
    # drift: the path speed follows the throttle law plus e0 + e1 x (x the stick toward the drift), from the landing on
    A, Y = [], []
    for r in runs:
        for k in range(HOP + 1, min(r["n"] - 1, 95)):
            w = r["q"]["w"]
            A.append([1.0, stick_value(r["cond"], k)])
            Y.append(w[k + 1] - w[k] - RATE * (LIMIT - w[k]))
    cs, *_ = np.linalg.lstsq(np.array(A), np.array(Y), rcond=None)
    result = {
        "yaw_target_by_stick": {str(k): round(v, 4) for k, v in table.items()},
        "hop_yaw_kick": [round(x, 4) for x in kick],
        "yaw_approach": round(b_r, 4),
        "hop_extra": round(hop_extra, 4),
        "path": {"gain": round(a, 4), "slip_offset_deg": round(s0, 3), "approach": round(b_p, 4)},
        "speed": {"extra_const": round(float(cs[0]), 4), "extra_per_stick": round(float(cs[1]), 4)},
        "fit_runs": [r["cond"]["label"] for r in runs],
    }
    print(json.dumps(result, indent=1))
    if args.out:
        raise SystemExit("--out refused: the checked-in model has the item 23/24 schema; see tools/drift_fit_23_24.py")
    if False:
        model = {
            "id": "mk8dx-4.0.0-drift-v1",
            "version": 1,
            "game": "Mario Kart 8 Deluxe",
            "game_version": "4.0.0",
            "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
            "synthetic": False,
            "scope": "Mario Kart Stadium Time Trial, 150cc, Mario, standard kart, tires and glider, zero coins, flat road, keyboard (full and, with the d modifier, half stick). Drift: hop, entry, steady drift, charge, release. Left frame: the drift direction is +1 for Left, the stick is signed toward the drift.",
            "step": {"update_rate_hz": 60},
            "fit": {"set": "fit", "captures": result["fit_runs"], "note": "yaw, path and speed laws fitted on the Left drifts uA..uH only; the Right drifts vA..vH are held out"},
            "parameters": {
                "hop": {"updates_to_landing": HOP, "direction_window_updates": 17, "min_speed": 1.0, "yaw_kick": result["hop_yaw_kick"], "extra": result["hop_extra"]},
                "yaw": {"target_by_stick": result["yaw_target_by_stick"], "approach": result["yaw_approach"]},
                "path": result["path"],
                "speed": result["speed"],
                "charge": {"initial_updates": 6, "initial_step": 5.0, "step_full_stick_in": 5.0, "step_other": 2.0, "thresholds": [244.0, 518.0, 792.0]},
                "release": {"yaw_template": [], "lateral_keep": 0.973, "end_slip_deg": 2.0, "friction": 0.0, "note": "from mR0 and mR1 (17.7), not in the fit set; friction is the path speed loss per update beyond the throttle law after a release (mR0 mean -0.045)"},
                "boost": {
                    "tested": [True, False, False],
                    "ramp_start": 0.056, "ramp_per_update": 0.0072,
                    "stages": [
                        {"duration_updates": 33, "cap_scale": 1.115, "accel_extra": 0.149, "note": "stage 1: total extra (path speed gain beyond the throttle law plus the release friction) ramps from 0.056 by 0.0072 per update to 0.145 (mR1, 29 updates); duration and cap from PRMT group A, untested"},
                        {"duration_updates": 96, "cap_scale": 1.115, "accel_extra": 0.1235, "note": "PRMT group B, untested"},
                        {"duration_updates": 28, "cap_scale": 1.365, "accel_extra": 0.207, "note": "PRMT group C, untested"},
                    ],
                },
            },
        }
        args.out.write_text(json.dumps(model, indent=1) + "\n")


if __name__ == "__main__":
    main()
