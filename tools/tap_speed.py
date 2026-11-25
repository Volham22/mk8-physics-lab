#!/usr/bin/env python3
"""Taps at speed: bracket each tap's press and release delay from the response (item 10).

Read-only. For each isolated steering tap of a capture (tools/tap_timing.py selection) the swapped
steering law v2 (frozen, models/mk8dx-4.0.0-steering.v2.json) is driven by the key log with a
press delay and a release delay, and both are scanned on a grid; the pair with the smallest
yaw-rate RMS is reported with the tap's position z, speed and the RMS at the single 22.5 ms
delay. Only the delays change.

Usage: tap_speed.py RUN LABEL...
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steering_law as sl  # noqa: E402
import steering_release as sr  # noqa: E402
import tap_timing as tt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
V2 = ROOT / "models/mk8dx-4.0.0-steering.v2.json"


def laws():
    p = json.loads(V2.read_text())["parameters"]
    out = {}
    for d, key in (("fwd", "forward"), ("rev", "reverse")):
        m = p[key]
        out[d] = sr.SwapLaw(
            m["a_on"],
            m["b_on"],
            m["a_off_intercept"],
            m["a_off_slope"],
            m["b_off_intercept"],
            m["b_off_slope"],
            np.array(m["knots"]),
            np.array(m["rate_limit"]),
        )
    return out


def inputs(tap, dp, dr):
    u = np.zeros(len(tap["t"]))
    on = (tap["t"] - dp >= tap["a"]) & (tap["t"] - dr < tap["b"])
    u[on] = 1.0 if tap["key"] == "Left" else -1.0
    return {"v": tap["v"], "r": tap["r"], "u": u}


def rms(law, tap, dp, dr):
    seg = inputs(tap, dp, dr)
    return float(np.sqrt(np.mean((law.yaw(seg) - seg["r"]) ** 2)))


def heading_err(law, tap, dp, dr):
    seg = inputs(tap, dp, dr)
    return float(np.sum(law.yaw(seg) - seg["r"]))


def cut(tap, starts):
    """End the window where the next steering key press could begin to act (press delay 20 ms) or
    one update before the first wall event (a speed drop of more than 0.25 in one update)."""
    nxt = [s for s in starts if s > tap["b"]]
    keep = np.ones(len(tap["t"]), bool)
    if nxt:
        keep &= tap["t"] < nxt[0] + 0.020
    drop = np.flatnonzero(np.diff(tap["v"]) < -0.25)
    if len(drop):
        keep[drop[0] :] = False
    return {**tap, **{k: tap[k][keep] for k in ("t", "v", "r")}}


def scan(run, label, L):
    data = sl.load(run, label)
    up = sl.updates(data)
    starts = [
        w[1] for w in sl.key_windows(run, label, data["origin_ns"]) if w[0] in ("Left", "Right")
    ]
    rows = []
    for tap in (cut(t, starts) for t in tt.taps(run, label)):
        k = int(np.searchsorted(up["t"], tap["a"]))
        z = float(up["pos"][k][2])
        law = L[tap["direction"]]
        base = rms(law, tap, 0.0225, 0.0225)
        best = min(
            (
                (rms(law, tap, p / 1000, r / 1000), p, r)
                for p in range(0, 161, 5)
                for r in range(-20, 241, 5)
            )
        )
        rows.append(
            (
                label,
                tap["key"],
                tap["hold_ms"],
                tap["direction"],
                tap["speed_at_press"],
                z,
                base,
                *best,
                heading_err(law, tap, 0.0225, 0.0225),
                heading_err(law, tap, best[1] / 1000, best[2] / 1000),
            )
        )
    return rows


def main():
    run = ROOT / sys.argv[1]
    L = laws()
    print("label key   hold dir  speed     z    rms@22.5  best  press  rel   dHead@22.5 dHead@best")
    allrows = []
    for label in sys.argv[2:]:
        for r in scan(run, label, L):
            allrows.append(r)
            print(
                f"{r[0]:5s} {r[1]:5s} {r[2]:5.0f} {r[3]}  {r[4]:6.2f} {r[5]:7.0f}  {r[6]:.4f}  {r[7]:.4f}  {r[8]:3d}  {r[9]:4d}   {r[10]:+7.2f}  {r[11]:+7.2f}"
            )
    sp = [r for r in allrows if abs(r[4]) > 2]
    if sp:
        print(
            f"at speed > 2: {len(sp)} taps, rms@22.5 mean {np.mean([r[6] for r in sp]):.4f}, best mean {np.mean([r[7] for r in sp]):.4f}"
        )


if __name__ == "__main__":
    main()
