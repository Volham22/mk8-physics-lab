#!/usr/bin/env python3
"""Per-run summary of the drift charge counter (the float at block offset 1776, see TODO 17.6).

Read-only. From a `tools/block_capture.py` record and the key log: the first value and time of the counter, the value
steps (the rate per update, by the stick), the update at which each of the three thresholds stored beside it (block
offsets 1780, 1784 and 1788: 244, 518 and 792 for Mario's standard combination) is crossed, the maximum and
the release, and the speed after the release.

Usage: charge_report.py RUN LABEL [--counter 1776] [--press S --release S]
"""

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import charge_scan as cs  # noqa: E402
import drift_law as dl  # noqa: E402
import frames_check as fc  # noqa: E402
import steering_law as sl  # noqa: E402


def report(run, label, counter=1776, which=0):
    w = dl.cut(run, label)[which]
    origin = sl.load(run, label)["origin_ns"]
    header, t, raw = cs.load(run, label)
    ts = (t - origin) / 1e9
    wf = cs.words(raw, "f")
    f = wf[:, counter // 4]
    thr = [float(np.median(wf[:, (counter + 4 * k) // 4])) for k in (1, 2, 3)]
    seq, last = [], None
    for k in range(len(ts)):
        if f[k] != last:
            seq.append((ts[k], float(f[k])))
            last = f[k]
    seq = [s for s in seq if w["press_s"] - 0.1 < s[0] < w["release_s"] + 0.6]
    vals = [v for _, v in seq]
    steps = np.diff(vals)
    uniq, cnt = np.unique(np.round(steps[steps > 0], 2), return_counts=True)
    out = {
        "label": label,
        "press_s": w["press_s"],
        "release_s": w["release_s"],
        "thresholds": thr,
        "first": seq[0] if seq else None,
        "rate_steps": dict(zip(map(float, uniq), map(int, cnt))),
        "max": max(vals) if vals else None,
    }
    for th in thr:
        k = next((i for i, (_, v) in enumerate(seq) if v >= th), None)
        out[f"cross_{int(th)}"] = None if k is None else {"t": round(seq[k][0], 4), "updates_after_press": round((seq[k][0] - w["press_s"]) * 60, 1)}
    u = fc.load(run, label)
    ut = u.t - origin / 1e9
    rel = w["release_s"] + 0.0225
    out["speed_after_release"] = {round(dt, 2): round(float(u.V[int(np.argmin(abs(ut - (rel + dt))))]), 3) for dt in (-0.1, 0.05, 0.1, 0.2, 0.3, 0.5, 0.8, 1.2)}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run")
    ap.add_argument("label")
    ap.add_argument("--which", type=int, default=0)
    args = ap.parse_args()
    import json

    print(json.dumps(report(args.run, args.label, which=args.which), indent=1))


if __name__ == "__main__":
    main()
