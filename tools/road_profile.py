#!/usr/bin/env python3
"""Road height along the start lane of Excitebike Arena from the ground contacts of captures.

Read-only. The kart drives the lane x = -462 and its position follows the road wherever it is on
the ground, so the ground updates trace the road's height as a function of z. Updates inside a
flight (tools/gravity_fit.py rules, widened) and updates whose reads are missing are left out;
what remains is binned by z. Where no capture touched the road (under every flight) the profile
is interpolated, and `coverage` says how many captures contributed to each bin.

Usage: road_profile.py RUN:LABEL...      print coverage and the spread between captures
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frames_check as fc  # noqa: E402
import gravity_fit as gf  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LANE_X = -462.0
LANE_TOLERANCE = 1.0
BIN = 1.0  # native units of z
FLIGHT_MARGIN = 1  # updates dropped on each side of a detected flight


def ground_points(u):
    """(z, y) of the updates that are on the road, in the lane, with observed reads."""
    n = len(u)
    off = np.zeros(n, bool)
    saved = gf.GRAVITY_BAND, gf.TOLERANCE
    gf.GRAVITY_BAND, gf.TOLERANCE = (-0.30, -0.03), 0.03
    for a, b in gf.flights(u):
        off[max(0, a - FLIGHT_MARGIN - 1) : b + FLIGHT_MARGIN + 2] = True
    gf.GRAVITY_BAND, gf.TOLERANCE = saved
    in_lane = np.abs(u.P[:, 0] - LANE_X) < LANE_TOLERANCE
    observed = np.ones(n, bool)
    gap = np.r_[False, np.diff(u.t) > gf.MAX_GAP_S]
    observed &= ~gap
    zero_filled = (
        (u.M == 0).all(axis=1) & (u.V == 0) & (np.abs(np.r_[0.0, np.diff(u.P[:, 2])]) > 0.05)
    )
    keep = in_lane & ~off & observed & ~zero_filled
    return u.P[keep, 2], u.P[keep, 1]


def load(specs):
    out = {}
    for spec in specs:
        run, label = spec.split(":")
        out[label] = fc.load(ROOT / run, label)
    return out


def build(captures, exclude=()):
    """Return (z_grid, y_grid, coverage) from the captures not in `exclude`."""
    pts = [ground_points(u) for label, u in captures.items() if label not in exclude]
    z_all = np.concatenate([p[0] for p in pts])
    y_all = np.concatenate([p[1] for p in pts])
    lo, hi = np.floor(z_all.min()), np.ceil(z_all.max())
    grid = np.arange(lo, hi + BIN, BIN)
    idx = np.clip(((z_all - lo) / BIN).astype(int), 0, len(grid) - 1)
    y = np.full(len(grid), np.nan)
    cover = np.zeros(len(grid), int)
    for i in np.unique(idx):
        sel = idx == i
        y[i] = np.median(y_all[sel])
        cover[i] = sel.sum()
    ok = ~np.isnan(y)
    y = np.interp(grid, grid[ok], y[ok])
    return grid, y, cover


def main():
    caps = load(sys.argv[1:])
    grid, y, cover = build(caps)
    print(
        f"z {grid[0]:.0f}..{grid[-1]:.0f}, bins {len(grid)}, with ground points {(cover > 0).sum()}"
    )
    gaps, start = [], None
    for i, c in enumerate(cover):
        if c == 0 and start is None:
            start = i
        if c > 0 and start is not None:
            gaps.append((grid[start], grid[i - 1]))
            start = None
    print(
        "bins without any ground point (z ranges):",
        [(round(a), round(b)) for a, b in gaps if b - a >= 3],
    )
    # Spread between captures where two or more touched the road.
    per = {k: ground_points(u) for k, u in caps.items()}
    spread = []
    for z0 in np.arange(grid[0], grid[-1], BIN):
        ys = []
        for k, (z, yy) in per.items():
            sel = (z >= z0) & (z < z0 + BIN)
            if sel.any():
                ys.append(np.median(yy[sel]))
        if len(ys) >= 2:
            spread.append(max(ys) - min(ys))
    spread = np.array(spread)
    print(
        f"bins touched by 2+ captures: {len(spread)}; between-capture height spread median {np.median(spread):.3f} p95 {np.percentile(spread, 95):.3f} max {spread.max():.3f}"
    )


if __name__ == "__main__":
    main()
