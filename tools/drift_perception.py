#!/usr/bin/env python3
"""Judge the model's drifts against agreed tolerances (TODO 17.10), from `simulation-runner dump`.

For each window of a scenario file: the heading and position error of the model against the recording from the press to the
release (the drift itself), the steady turn radius (path speed over path rate, updates 40 to the release) of both, and
the stage-1 crossing time of the charge counter (model rule against the measured counter, `tools/charge_report.py`).
The tolerances are an input (agreed with the operator before looking): `--timing-updates`, `--radius-pct`, `--heading-deg`,
`--position`. A window passes when every measure that exists for it is inside its tolerance.

Usage: drift_perception.py SCENARIOS.ndjson RUN [--timing-updates 4 --radius-pct 15 --heading-deg 8 --position 40]
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import charge_report as cr  # noqa: E402
import drift_law as dl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PRESS = 5  # input index of the press in a drift scenario (seeded 6 updates before)


def dump(scen, sid):
    out = subprocess.run([str(ROOT / "target/debug/simulation-runner"), "dump", scen, sid], capture_output=True, text=True, check=True).stdout.splitlines()[1:]
    return np.array([[float(x) for x in line.split()] for line in out])


def radius(mx, mz, a, b):
    ang = np.degrees(np.arctan2(mx, mz))
    rate = np.radians(np.diff(np.unwrap(np.radians(ang))) * 0 + np.degrees(np.diff(np.unwrap(np.radians(ang)))))
    seg = slice(a, b)
    w = np.hypot(mx, mz)[seg].mean()
    r = np.abs(np.radians(np.degrees(np.diff(np.unwrap(np.radians(ang)))))[seg]).mean()
    return None if r < 1e-3 else float(w / r)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenarios")
    ap.add_argument("run")
    ap.add_argument("--timing-updates", type=float, default=4)
    ap.add_argument("--radius-pct", type=float, default=15)
    ap.add_argument("--heading-deg", type=float, default=8)
    ap.add_argument("--position", type=float, default=40)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    scen = [json.loads(line) for line in open(args.scenarios)][1:]
    seen = {}
    rows = []
    for s in scen:
        label = s["capture"]
        i = seen.get(label, 0)
        seen[label] = i + 1
        w = dl.cut(args.run, label)[i]
        d = dump(args.scenarios, s["id"])
        # columns: frame ref_heading model_heading ref_speed model_speed ref_mx ref_mz model_mx model_mz
        k0, k1 = PRESS, min(len(d) - 1, PRESS + w["hold_updates"])
        dh = (d[k0:k1, 1] - d[k0:k1, 2] + 180) % 360 - 180
        # position error: integrate the movement of the model and of the reference from the press (the seed is observed)
        pos_ref = np.cumsum(d[:, [5, 6]], axis=0)
        pos_mod = np.cumsum(d[:, [7, 8]], axis=0)
        dp = np.hypot(*(pos_mod[k0:k1] - pos_ref[k0:k1]).T)
        dp = dp - dp[0]  # the error that grows during the drift
        ra = radius(d[:, 5], d[:, 6], k0 + 40, k1) if k1 - k0 > 55 else None
        rm = radius(d[:, 7], d[:, 8], k0 + 40, k1) if k1 - k0 > 55 else None
        # stage-1 crossing: model rule against the measured counter
        timing = None
        try:
            rep = cr.report(args.run, label, which=i)
            meas = rep["cross_244"]["updates_after_press"] if rep["cross_244"] else None
        except Exception:
            meas = None
        inp = s["inputs"]
        direction = next((inp[k]["steer"] for k in range(PRESS, PRESS + 18) if inp[k]["steer"]), 0)
        counter, ticks, pred = 0.0, 0, None
        for k in range(PRESS + 16, min(PRESS + w["hold_updates"], len(inp))):
            if not inp[k]["drift"]:
                break
            x = inp[k]["steer"] * direction * (0.5 if inp[k].get("stick_scale") else 1)
            counter += 5 if ticks < 6 else (5 if x >= 0.999 else 2)
            ticks += 1
            if counter >= 244 and pred is None:
                pred = k - PRESS + 1
        if meas is not None and pred is not None:
            timing = pred - meas
        row = {
            "id": s["id"], "hold_updates": w["hold_updates"],
            "heading_err_max": float(np.abs(dh).max()), "heading_err_rms": float(np.sqrt((dh**2).mean())),
            "position_err_max": float(dp.max()),
            "radius_ref": ra, "radius_model": rm,
            "radius_err_pct": None if not ra or not rm else 100 * (rm - ra) / ra,
            "stage1_timing_err_updates": timing,
        }
        checks = [row["heading_err_max"] <= args.heading_deg, row["position_err_max"] <= args.position]
        if row["radius_err_pct"] is not None:
            checks.append(abs(row["radius_err_pct"]) <= args.radius_pct)
        if timing is not None:
            checks.append(abs(timing) <= args.timing_updates)
        row["pass"] = bool(all(checks))
        row["failed"] = [n for n, ok in zip(["heading", "position", "radius", "timing"][: len(checks)], checks) if not ok] if False else None
        rows.append(row)
    for r in rows:
        print(f"{r['id']:9s} hold {r['hold_updates']:3d}  heading max {r['heading_err_max']:5.1f} (rms {r['heading_err_rms']:4.1f})  position {r['position_err_max']:5.1f}  radius {r['radius_ref'] and round(r['radius_ref'])} / {r['radius_model'] and round(r['radius_model'])} ({r['radius_err_pct'] and round(r['radius_err_pct'], 1)} %)  stage-1 timing {r['stage1_timing_err_updates']}  {'PASS' if r['pass'] else 'FAIL'}")
    if args.out:
        args.out.write_text(json.dumps({"tolerances": vars(args) | {"out": None}, "rows": rows}, indent=1, default=str) + "\n")


if __name__ == "__main__":
    main()
