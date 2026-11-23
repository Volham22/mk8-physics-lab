#!/usr/bin/env python3
"""Analyse a fast-polling capture made with tools/time_base_capture.py --motion.

Reports, from raw reads only: how long position changes are spaced, whether the displacement of
one observed step depends on that spacing (per-update step versus time-scaled velocity), and the
update rate against the bridge's guest-time stream.
"""

import argparse
import collections
import json
from pathlib import Path

import numpy as np


def load(run, label):
    run = Path(run)
    samples = [
        json.loads(line)["sample"]
        for line in open(run / f"{label}.guest.ndjson")
        if '"telemetry.sample"' in line
    ]
    host = np.array([s["values"]["host_monotonic_ns"] for s in samples], float) / 1e9
    g0 = samples[0]["values"]["guest_time_ns"]
    guest = np.array([s["values"]["guest_time_ns"] - g0 for s in samples], float) / 1e9
    rows = [json.loads(line) for line in open(run / f"{label}.position.ndjson")]
    rows = [r for r in rows if "p" in r and "movement" in r]
    t = np.array([(r["before_ns"] + r["after_ns"]) / 2e9 for r in rows])
    return host, guest, t, np.array([r["p"] for r in rows]), np.array([r["movement"] for r in rows])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("label")
    args = ap.parse_args()
    host, guest, t, pos, mv = load(args.run, args.label)
    print(f"guest seconds per host second: {np.polyfit(host - host[0], guest, 1)[0]:.9f}")
    ch = np.where(np.any(pos[1:] != pos[:-1], axis=1))[0] + 1
    tc, dt = t[ch], np.diff(t[ch])
    d = np.linalg.norm(pos[ch][1:] - pos[ch][:-1], axis=1)
    step = (np.linalg.norm(mv[ch][:-1], axis=1) + np.linalg.norm(mv[ch][1:], axis=1)) / 2
    fast = step > 1.5
    ratio, gap = d[fast] / step[fast], dt[fast] * 1e3
    print("gap ms        n   steps per observed change: 1 | 2+     mean displacement / movement")
    for lo, hi in [(0, 14), (14, 16), (16, 17), (17, 18), (18, 22), (22, 26), (26, 31), (36, 80)]:
        m = (gap >= lo) & (gap < hi)
        if m.any():
            r = np.round(ratio[m]).astype(int)
            one = 100 * collections.Counter(np.minimum(r, 2))[1] / m.sum()
            print(
                f"{lo:3d}-{hi:3d} {m.sum():8d}   {one:5.1f}% | {100 - one:4.1f}%   {ratio[m].mean():.3f}"
            )
    m = (gap > 14) & (gap < 60)
    slope = np.polyfit(gap[m] / (1000 / 60), ratio[m], 1)
    print(
        f"slope of displacement/movement on gap/16.667 ms: {slope[0]:.3f} (0 per update, 1 time-scaled)"
    )
    steps = np.round(d / np.maximum(step, 1e-9)).astype(int)
    k = np.where(fast, np.maximum(steps, 1), np.maximum(1, np.round(dt * 60))).astype(int)
    index = np.r_[0, np.cumsum(k)].astype(float)
    tg = np.interp(tc, host, guest)
    span = tg[-1] - tg[0]
    print(f"updates {int(index[-1])} over {span:.3f} guest s = {index[-1] / span:.3f} per second")
    ok = np.abs(d[fast] / step[fast] - 1) < 0.1
    print(f"single-step displacement / movement magnitude: median {np.median(ratio[ok]):.5f}")


if __name__ == "__main__":
    main()
