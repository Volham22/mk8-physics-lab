#!/usr/bin/env python3
"""Fit the per-update speed law from a fast-polling capture (tools/time_base_capture.py --motion).

Each distinct speed value is one game update. For the stretches the caller labels as throttle or
coast, the increment dv is regressed on the current speed v:
  throttle: dv = a * (V - v)         (exponential approach to a limit V at rate a per update)
  coast:    dv = -d * v + c          (drag d per update, offset c)
Read-only analysis of raw captures.
"""

import argparse
import json
from pathlib import Path

import numpy as np


def speed_updates(run, label):
    rows = [json.loads(line) for line in open(Path(run) / f"{label}.position.ndjson")]
    rows = [r for r in rows if "speed" in r]
    t = np.array([(r["before_ns"] + r["motion_after_ns"]) / 2e9 for r in rows])
    v = np.array([r["speed"] for r in rows])
    keep = np.r_[True, v[1:] != v[:-1]]
    return t[keep], v[keep]


def single_steps(t, v, lo, hi):
    """Increments between consecutive observed updates inside [lo, hi), single-update gaps only."""
    m = (t >= lo) & (t < hi)
    ts, vs = t[m], v[m]
    dt = np.diff(ts)
    ok = (dt > 0.010) & (dt < 0.024)
    return vs[:-1][ok], np.diff(vs)[ok]


def fit_line(x, y):
    a = np.c_[x, np.ones_like(x)]
    sol = np.linalg.lstsq(a, y, rcond=None)[0]
    return sol, float((y - a @ sol).std())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("label")
    ap.add_argument(
        "--window",
        nargs=3,
        action="append",
        metavar=("KIND", "START_S", "END_S"),
        help="KIND throttle|coast, seconds since the first read",
    )
    args = ap.parse_args()
    rows = [json.loads(line) for line in open(Path(args.run) / f"{args.label}.position.ndjson")]
    origin = rows[0]["before_ns"] / 1e9
    t, v = speed_updates(args.run, args.label)
    t = t - origin
    for kind, start, end in args.window:
        x, dv = single_steps(t, v, float(start), float(end))
        sol, rms = fit_line(x, dv)
        if kind == "throttle":
            print(
                f"{kind} {start}-{end}s: n={len(x)} a={-sol[0]:.6f} V={-sol[1] / sol[0]:.4f} rms={rms:.5f}"
            )
        else:
            print(
                f"{kind} {start}-{end}s: n={len(x)} drag={-sol[0]:.6f} offset={sol[1]:+.6f} rms={rms:.5f}"
            )


if __name__ == "__main__":
    main()
