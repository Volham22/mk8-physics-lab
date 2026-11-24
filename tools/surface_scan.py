#!/usr/bin/env python3
"""Scan per-update captures for steady deviations from the road laws, by input class and position.

Read-only. For every update with a steady key state (no key change within 4 updates, delay 22.5 ms)
the one-step speed residual of the checked-in longitudinal laws is computed. A steady offset that
depends on where the kart is, not on what it does, is a surface effect. Output: residual median and
spread per input class in coarse position cells.

Usage: surface_scan.py RUN:LABEL... [--cell 100]
"""

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import key_lag as kl  # noqa: E402
import steering_law as sl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def classes(v, thr, brk):
    fwd = v >= 0
    return np.where(
        thr & brk,
        np.where(fwd, "both_fwd", "both_rev"),
        np.where(brk, np.where(fwd, "brake_fwd", "brake_rev"), np.where(thr, np.where(fwd, "throttle_fwd", "throttle_rev"), np.where(fwd, "coast_fwd", "coast_rev"))),
    )


def scan(spec):
    run, label = spec.split(":")
    data = sl.load(ROOT / run, label)
    u = sl.updates(data)
    t, v, pos = u["t"], u["speed"], u["pos"]
    wins = {}
    for key, a, b in sl.key_windows(ROOT / run, label, data["origin_ns"]):
        wins.setdefault(key, []).append((a, b))
    times = t[1:] - 0.0225
    thr, brk = kl.held(wins, "a", times), kl.held(wins, "s", times)
    steer = kl.held(wins, "Left", times) | kl.held(wins, "Right", times)
    change = np.r_[False, (thr[1:] != thr[:-1]) | (brk[1:] != brk[:-1])]
    edge = np.zeros(len(thr), bool)
    for k in np.where(change)[0]:
        edge[max(0, k - 4) : k + 5] = True
    res = np.diff(v) - kl.predict(v[:-1], thr, brk)
    ok = ~edge & ~steer & (np.abs(v[:-1]) > 0.05)
    cls = classes(v[:-1], thr, brk)
    return label, pos[:-1], v[:-1], res, cls, ok


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("specs", nargs="+")
    ap.add_argument("--cell", type=float, default=100.0)
    ap.add_argument("--min", type=int, default=15)
    args = ap.parse_args()
    cells = {}
    for spec in args.specs:
        label, pos, v, res, cls, ok = scan(spec)
        for i in np.where(ok)[0]:
            key = (cls[i], int(pos[i, 0] // args.cell), int(pos[i, 2] // args.cell))
            cells.setdefault(key, []).append((res[i], v[i], label))
    print("class          x_cell z_cell     n  median_res   mad    mean_v  captures")
    for (cl, cx, cz), rows in sorted(cells.items()):
        if len(rows) < args.min:
            continue
        r = np.array([x[0] for x in rows])
        vv = np.mean([x[1] for x in rows])
        med = np.median(r)
        flag = "  <<" if abs(med) > 0.01 else ""
        print(f"{cl:13s} {cx*args.cell:7.0f} {cz*args.cell:6.0f} {len(rows):5d} {med:+.4f}  {np.median(np.abs(r-med)):.4f}  {vv:7.2f}  {','.join(sorted({x[2] for x in rows}))}{flag}")


if __name__ == "__main__":
    main()
