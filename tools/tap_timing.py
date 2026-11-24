#!/usr/bin/env python3
"""Per-tap key timing: which release delay does each steering tap need?

Read-only. A tap is a Left or Right key window of the key log with no other steering key within
LEAD s before and TAIL s after it. The published steering law is driven by the key state at
(observation time - DELAY_PRESS) for the press and (observation time - delay_release) for the
release, and the release delay that minimises the yaw-rate RMS over the window is reported with the
hold length and the speed. Only the delay changes; the law's parameters are the checked-in ones.

Usage: tap_timing.py scan RUN LABEL...
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steering_fit as sf  # noqa: E402
import steering_law as sl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "models/mk8dx-4.0.0-steering.v1.json"
DELAY_PRESS = 0.0225
LEAD, TAIL = 0.25, 0.9
PRE, POST = 4, 45  # updates kept before the press and after the release


def law(p):
    return sf.Law(p["a_on"], p["b_on"], p["a_off"], p["b_off_intercept"], p["b_off_slope"], p["knots"], p["rate_limit"])


def laws():
    m = json.loads(MODEL.read_text())["parameters"]
    return {"fwd": law(m["forward"]), "rev": law(m["reverse"])}


def taps(run, label):
    """Yield dicts with the update arrays around each isolated steering tap."""
    data = sl.load(run, label)
    up = sl.updates(data)
    t, v = up["t"], up["speed"]
    yaw = np.degrees(np.unwrap(np.radians(up["yaw"])))
    r = np.r_[0.0, np.diff(yaw)]
    wins = [w for w in sl.key_windows(run, label, data["origin_ns"]) if w[0] in ("Left", "Right")]
    for i, (key, a, b) in enumerate(wins):
        others = [w for j, w in enumerate(wins) if j != i]
        if any(o[2] > a - LEAD and o[1] < b + TAIL for o in others):
            continue
        k_press = int(np.searchsorted(t, a))
        k_rel = int(np.searchsorted(t, b))
        lo, hi = k_press - PRE, k_rel + POST
        if lo < 1 or hi >= len(t):
            continue
        sel = slice(lo, hi)
        if np.min(np.abs(v[sel])) < 0 or abs(v[k_press]) < 0.0:
            continue
        yield {
            "label": label,
            "key": key,
            "press_s": a,
            "hold_ms": (b - a) * 1000,
            "t": t[sel],
            "v": v[sel],
            "r": r[sel],
            "speed_at_press": float(v[k_press + 3]) if k_press + 3 < len(v) else float(v[k_press]),
            "direction": "rev" if np.mean(v[k_press : k_press + 12]) < -0.02 else "fwd",
            "a": a,
            "b": b,
        }


def with_inputs(tap, delay_release):
    u = np.zeros(len(tap["t"]))
    level = 1.0 if tap["key"] == "Left" else -1.0
    on = (tap["t"] - DELAY_PRESS >= tap["a"]) & (tap["t"] - delay_release < tap["b"])
    u[on] = level
    return {"v": tap["v"], "r": tap["r"], "u": u}


def best_release(tap, laws_, grid=range(-20, 141, 5)):
    lw = laws_[tap["direction"]]
    best = None
    for d in grid:
        seg = with_inputs(tap, d / 1000.0)
        e = lw.yaw(seg) - seg["r"]
        rms = float(np.sqrt(np.mean(e**2)))
        if best is None or rms < best[0]:
            best = (rms, d)
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["scan"])
    ap.add_argument("run")
    ap.add_argument("labels", nargs="+")
    args = ap.parse_args()
    L = laws()
    print("label key   hold_ms  dir  speed@press  best release delay (ms)  rms   rms at 22.5ms")
    for label in args.labels:
        for tap in taps(ROOT / args.run, label):
            rms, d = best_release(tap, L)
            seg = with_inputs(tap, DELAY_PRESS)
            base = float(np.sqrt(np.mean((L[tap["direction"]].yaw(seg) - seg["r"]) ** 2)))
            print(f"{label:5s} {tap['key']:5s} {tap['hold_ms']:6.0f}  {tap['direction']}  {tap['speed_at_press']:6.2f}   {d:5d}   {rms:.4f}   {base:.4f}")


if __name__ == "__main__":
    main()
