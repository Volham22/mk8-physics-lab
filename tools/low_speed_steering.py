#!/usr/bin/env python3
"""Refit the reverse steering table with finer knots at low speed and compare variants.

Read-only on the captures. Each variant is fitted by tools/steering_fit.py's own fitter
(`fit_yaw`) on the reverse segments of the training captures; the score is leave-one-capture-out
yaw-rate RMS and end-of-segment heading error over the held-out capture's reverse segments, so no
segment is scored by a fit that saw its own capture. The published model is the reference.

Usage: low_speed_steering.py cv
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steering_fit as sf  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUNS = {
    "steering-v1": ("captures/suyu-discovery-fw225-steering-v1", ("a1", "a2", "a3", "a4", "a5", "a7", "a8")),
    "brake-v1": ("captures/suyu-discovery-fw225-brake-v1", ("b2", "e1", "e2")),
    "heldout-v1": ("captures/suyu-discovery-fw225-heldout-v1", ("h2", "h3")),
}
MODEL = ROOT / "models/mk8dx-4.0.0-steering.v1.json"
VARIANTS = {
    "published knots": [0.0, 0.5, 1.0, 2.0, 3.0, 4.0],
    "+0.25": [0.0, 0.25, 0.5, 1.0, 2.0, 3.0, 4.0],
    "+0.25 +0.75": [0.0, 0.25, 0.5, 0.75, 1.0, 2.0, 3.0, 4.0],
}


def load_segments(runs=RUNS):
    out = []
    for run, labels in runs.values():
        for label in labels:
            for s in sf.segments(ROOT / run, label):
                s["label"] = label
                out.append(s)
    return out


def published_reverse():
    p = json.loads(MODEL.read_text())["parameters"]["reverse"]
    return p


def initial(knots, p):
    values = np.interp(knots, p["knots"], p["rate_limit"])
    return [p["a_on"], p["b_on"], p["a_off"], p["b_off_intercept"], p["b_off_slope"], *values[1:]]


def is_reverse(s):
    return np.mean(s["v"]) < 0


def score(law, segs):
    rows = []
    for s in segs:
        e = law.yaw(s) - s["r"]
        rows.append((float(np.sqrt(np.mean(e**2))), float(e.sum()), float(s["r"].sum()), float(np.min(np.abs(s["v"])))))
    return rows


def cv(segs):
    rev = [s for s in segs if is_reverse(s)]
    pub = published_reverse()
    captures = sorted({s["label"] for s in rev})
    print(f"{len(rev)} reverse segments in {len(captures)} captures: {', '.join(captures)}")
    table = {}
    for name, knots in VARIANTS.items():
        rows = []
        for held in captures:
            train = [s for s in rev if s["label"] != held and np.min(s["v"]) < -0.5]
            test = [s for s in rev if s["label"] == held]
            law, _ = sf.fit_yaw(train, knots, initial(knots, pub))
            rows += score(law, test)
        table[name] = rows
    base = score(
        sf.Law(pub["a_on"], pub["b_on"], pub["a_off"], pub["b_off_intercept"], pub["b_off_slope"], pub["knots"], pub["rate_limit"]),
        rev,
    )
    table["published (fitted on a1-a8, all in-sample for a)"] = base
    print(f"{'variant':52s} {'all rms':>8s} {'low-speed rms':>14s} {'low |heading err|/change':>26s}")
    for name, rows in table.items():
        a = np.array(rows)
        low = a[:, 3] < 0.6
        print(
            f"{name:52s} {np.sqrt(np.mean(a[:, 0] ** 2)):8.4f} {np.sqrt(np.mean(a[low, 0] ** 2)):14.4f} "
            f"{np.sum(np.abs(a[low, 1])) / np.sum(np.abs(a[low, 2])):26.3f}   n_low={low.sum()}"
        )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["cv"])
    ap.parse_args()
    cv(load_segments())


if __name__ == "__main__":
    main()
