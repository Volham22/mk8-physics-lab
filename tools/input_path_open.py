#!/usr/bin/env python3
"""Offline checks of the open longitudinal input-path questions (TODO item 8).

Read-only. Inputs come from the key log at the fixed delay (models/mk8dx-4.0.0-input-path.v1.json).
Three tables: the throttle step in reverse by speed, the forward throttle residual by updates
since the speed turned positive, and the speed multiplier by updates since a
pedal release. Updates with unavailable reads, off-road laws or steering above 0.3 degrees per
update are not excluded here: the tables list the raw one-step values so outliers are visible.

Usage: input_path_open.py RUN:LABEL...
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import key_lag as kl  # noqa: E402

DELAY_MS = 22.5


def series(spec):
    u, windows = kl.load(spec)
    v, t = u["speed"], u["t"]
    times = t[1:] - DELAY_MS / 1000.0
    thr, brk = kl.held(windows, "a", times), kl.held(windows, "s", times)
    gap = np.diff(t) > 0.025  # a missing observation between two updates
    return v, thr, brk, gap


def summarize(name, values):
    values = np.asarray(values, float)
    if len(values):
        print(
            f"  {name}: n={len(values)} mean={values.mean():.4f} sd={values.std():.4f}"
            f" median={np.median(values):.4f}"
        )


def main(specs):
    rev_bins = [(-0.02, 0.0), (-0.05, -0.02), (-0.2, -0.05), (-0.5, -0.2), (-1.5, -0.5), (-4, -1.5)]
    rev = {b: [] for b in rev_bins}
    since_sign = {}
    release = {"fwd": {}, "rev": {}}
    for spec in specs:
        v, thr, brk, gap = series(spec)
        d = np.diff(v)
        last_sign_change = None
        last_driven = None
        for k in range(len(d)):
            if gap[k]:
                last_sign_change = last_driven = None
                continue
            if k and v[k - 1] >= 0 > v[k] or k and v[k - 1] < 0 <= v[k]:
                last_sign_change = k
            if thr[k] and not brk[k] and v[k] < 0:
                for lo, hi in rev_bins:
                    if lo <= v[k] < hi:
                        rev[(lo, hi)].append(d[k])
            if thr[k] and not brk[k] and v[k] >= 0 and last_sign_change is not None:
                n = k - last_sign_change
                if n <= 12 and v[last_sign_change] > 0 > v[last_sign_change - 1]:
                    since_sign.setdefault(n, []).append(d[k] - kl.RATE * (kl.LIMIT - v[k]))
            driven = brk[k] or thr[k]
            if driven:
                last_driven = k
            elif last_driven is not None and abs(v[k]) > 0.3:
                side = "fwd" if v[k] > 0 else "rev"
                n = k - last_driven
                if n <= 6:
                    release[side].setdefault(n, []).append(v[k + 1] / v[k])
    print("Throttle alone in reverse: speed change per update by speed bin (model 0.0795)")
    for b, vals in rev.items():
        summarize(f"{b}", vals)
    print(
        "Forward throttle alone: residual of the forward law by updates since the speed turned positive"
    )
    for n in sorted(since_sign):
        summarize(f"{n}", since_sign[n])
    for side, expect in (("fwd", 0.98), ("rev", 0.95)):
        print(f"Speed ratio by updates since last driven update, {side} (coast {expect})")
        for n in sorted(release[side]):
            summarize(f"{n}", release[side][n])


if __name__ == "__main__":
    main(sys.argv[1:])
