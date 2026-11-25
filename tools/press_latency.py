#!/usr/bin/env python3
"""Response latency of every clean steering press (item 10), and what the late ones have in common.

Read-only. A clean press is a Left or Right key-down at speed above 1.5 with no yaw-rate (|r| < 0.1
degrees per update, no other steering key down). The latency is the host time of the first update
whose yaw rate has moved by more than 0.25 degrees per update from its value before the press,
minus the key-down time of the key log. Reported with the speed, the time since the previous
steering event, the time since the previous event of any key, and the phase that began it.

Usage: press_latency.py RUN LABEL...
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steering_law as sl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def events(run, label, origin):
    path = Path(run) / f"{label}.keyboard.ndjson"
    if not path.exists():
        path = Path(run) / "keyboard.ndjson"
    rows = [json.loads(line) for line in open(path)]
    return [((r["host_ns"] - origin) / 1e9, r["keys"], r["pressed"]) for r in rows]


def presses(run, label):
    d = sl.load(run, label)
    up = sl.updates(d)
    yaw = np.unwrap(np.radians(up["yaw"]))
    r = np.r_[0.0, np.degrees(np.diff(yaw))]
    ev = events(run, label, d["origin_ns"])
    out = []
    for i, (t, keys, down) in enumerate(ev):
        if not down or len(keys) != 1 or keys[0] not in ("Left", "Right"):
            continue
        if t < up["t"][0] or t > up["t"][-1] - 0.3:
            continue
        k = int(np.searchsorted(up["t"], t))
        if k < 3 or k + 12 >= len(r) or up["speed"][k] < 1.5 or abs(r[k - 1]) > 0.1:
            continue
        base = r[k - 1]
        on = next((j for j in range(k - 1, k + 12) if abs(r[j] - base) > 0.25), None)
        prev_any = t - ev[i - 1][0] if i else float("nan")
        prev_steer = next(
            (t - e[0] for e in reversed(ev[:i]) if any(x in ("Left", "Right") for x in e[1])),
            float("nan"),
        )
        # time since the preceding key-up of the same key
        out.append(
            dict(
                label=label,
                key=keys[0],
                t=t,
                z=float(up["pos"][k][2]),
                v=float(up["speed"][k]),
                lat_ms=None if on is None else 1000 * (up["t"][on] - t),
                prev_any=prev_any,
                prev_steer=prev_steer,
                tail=(float("nan") if i + 1 >= len(ev) else ev[i + 1][0] - t),
            )
        )
    return out


def main():
    run = ROOT / sys.argv[1]
    print("label   key    t      z     v    latency_ms  since_prev_any  since_prev_steer  hold_s")
    rows = []
    for label in sys.argv[2:]:
        for p in presses(run, label):
            rows.append(p)
            lat = "none" if p["lat_ms"] is None else f"{p['lat_ms']:6.1f}"
            print(
                f"{p['label']:6s} {p['key']:5s} {p['t']:7.2f} {p['z']:6.0f} {p['v']:5.2f}  {lat:>8s}   {p['prev_any']:8.3f}   {p['prev_steer']:8.3f}  {p['tail']:6.3f}"
            )
    L = np.array([p["lat_ms"] for p in rows if p["lat_ms"] is not None])
    print(
        f"{len(L)} presses: median {np.median(L):.1f} ms, <=30 ms: {(L <= 30).sum()}, 30-45: {((L > 30) & (L <= 45)).sum()}, >45: {(L > 45).sum()}"
    )


if __name__ == "__main__":
    main()
