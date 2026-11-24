#!/usr/bin/env python3
"""Fit the delay between a logged key event and the game's reaction, per capture.

Read-only. The input of update k is the keys held at (observation time of update k) - D. D is a
continuous delay in milliseconds, not a whole number of updates. For each D the one-step speed
residual of the known laws (throttle, coast, brake, reverse, both keys) is computed over every
update, and D is chosen by the smallest RMS over the fitting captures. The laws are the checked-in
ones; only D varies, so nothing here is fitted to the laws themselves.

Clean presses are the evidence: a throttle or brake press at speed 0, or a steering press while moving
with no yaw rate, starts a response of a known size, so the first update that shows it brackets the delay. With a delay D the update k is the
first to show the key when t[k-1] - t_press < D <= t[k] - t_press. The delay consistent with the most
presses is published to models/mk8dx-4.0.0-input-path.v1.json, with the presses that disagree listed.

Usage: key_lag.py fit RUN:LABEL...      grid fit, per capture and pooled
       key_lag.py publish --out FILE RUN:LABEL...   delay from presses from rest
       key_lag.py score RUN:LABEL... --delay-ms D   residual RMS at a fixed delay
"""

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steering_law as sl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RATE, LIMIT = 0.0105, 7.825
BRAKE_RATE, BRAKE_CAP, REV_STEP = 0.014, 4.0, 0.0795


def predict(v, thr, brk):
    fwd = v >= 0
    t = np.where(fwd, RATE * (LIMIT - v), REV_STEP)
    b = BRAKE_RATE * (-BRAKE_CAP - v)
    coast = np.where(fwd, -0.02, -0.05) * v
    return np.where(
        thr & brk, np.where(fwd, t + b, t + b), np.where(brk, b, np.where(thr, t, coast))
    )


def held(windows, key, times):
    out = np.zeros(len(times), bool)
    for a, b in windows.get(key, []):
        out |= (times >= a) & (times < b)
    return out


def load(spec):
    run, label = spec.split(":")
    run = ROOT / run
    data = sl.load(run, label)
    u = sl.updates(data)
    windows = {}
    for key, a, b in sl.key_windows(run, label, data["origin_ns"]):
        windows.setdefault(key, []).append((a, b))
    return u, windows


def residuals(u, windows, delay_ms):
    v = u["speed"]
    times = u["t"][1:] - delay_ms / 1000.0
    thr, brk = held(windows, "a", times), held(windows, "s", times)
    res = v[1:] - v[:-1] - predict(v[:-1], thr, brk)
    ok = np.abs(v[:-1]) > 0.05
    ok |= thr | brk
    return res[ok]


def presses_from_rest(spec):
    """(label, key, lo_ms, hi_ms): the delay lies in (lo, hi] for each clean press, by its response.

    Clean presses: throttle or brake from rest (speed step of known sign), and Left or Right while
    moving above speed 1.5 with the yaw rate near zero (first yaw-rate step above 0.25 degrees).
    """
    run, label = spec.split(":")
    data = sl.load(ROOT / run, label)
    u = sl.updates(data)
    t, v = u["t"], u["speed"]
    dv = np.diff(v)
    yaw = np.degrees(np.unwrap(np.radians(u["yaw"])))
    r = np.diff(yaw)
    out = []
    for key, a, _ in sl.key_windows(ROOT / run, label, data["origin_ns"]):
        k0 = int(np.searchsorted(t, a))
        if k0 < 4 or k0 >= len(t) - 8:
            continue
        if key in ("a", "s"):
            if abs(v[k0 - 2]) > 0.01:
                continue
            want = 1 if key == "a" else -1
            hit = lambda k: abs(dv[k]) > 0.02 and np.sign(dv[k]) == want  # noqa: E731
        elif key in ("Left", "Right"):
            if abs(v[k0]) < 1.5 or np.abs(r[k0 - 3 : k0]).max() > 0.12:
                continue
            want = np.sign(r[k0 : k0 + 6][np.argmax(np.abs(r[k0 : k0 + 6]))])
            hit = lambda k: abs(r[k]) > 0.25 and np.sign(r[k]) == want  # noqa: E731
        else:
            continue
        for k in range(k0 - 1, min(k0 + 8, len(dv))):
            if hit(k):
                out.append((label, key, float((t[k] - a) * 1000), float((t[k + 1] - a) * 1000)))
                break
    return out


def publish(args):
    import json

    events = [e for s in args.specs for e in presses_from_rest(s)]
    lo = np.array([e[2] for e in events])
    hi = np.array([e[3] for e in events])
    grid = np.arange(0.0, 80.0, 0.5)
    count = np.array([np.sum((lo < d) & (d <= hi)) for d in grid])
    best = grid[count == count.max()]
    delay = float((best[0] + best[-1]) / 2)
    off = [
        {"capture": e[0], "key": e[1], "delay_range_ms": [round(e[2], 1), round(e[3], 1)]}
        for e in events
        if not (e[2] < delay <= e[3])
    ]
    doc = {
        "id": "mk8dx-4.0.0-input-path-v1",
        "version": 1,
        "game": "Mario Kart 8 Deluxe",
        "game_version": "4.0.0",
        "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
        "synthetic": False,
        "scope": "Keyboard keys injected through the Suyu driver at 150cc Solo Time Trial, Mario Kart Stadium. Host times are the driver's key log and the monotonic observation times of the telemetry reads.",
        "law": "The input of an update is the key state at (observation time of the update) minus delay_ms. One delay fits the throttle, brake and steering presses alike; the presses that disagree (the late_fraction) arrive one to three updates late and are not predictable from the host log.",
        "parameters": {"delay_ms": delay, "delay_consistent_range_ms": [float(best[0]), float(best[-1])]},
        "measured": {
            "clean_presses": len(events),
            "throttle_or_brake_from_rest": sum(e[1] in ("a", "s") for e in events),
            "steering_while_moving": sum(e[1] in ("Left", "Right") for e in events),
            "consistent_with_delay": int(count.max()),
            "late_fraction": round(1 - float(count.max()) / len(events), 3),
            "disagreeing_presses": off,
            "update_interval_ms": 16.5,
        },
        "not_covered": [
            "Releases: the delay was measured on presses; the one-step speed fit over moving captures favours 20 to 28 ms for both",
            "Whether the late presses depend on load or on the frame phase",
            "Other machines and emulator builds",
        ],
        "evidence": [f"captures/{s.replace(':', '/')}" for s in args.specs] + ["tools/key_lag.py publish"],
    }
    args.out.write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps({"delay_ms": delay, "range": [float(best[0]), float(best[-1])], "presses": len(events), "consistent": int(count.max()), "disagree": off}, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["fit", "score", "publish"])
    ap.add_argument("--out", type=Path)
    ap.add_argument("specs", nargs="+")
    ap.add_argument("--delay-ms", type=float)
    ap.add_argument("--max-ms", type=float, default=70.0)
    args = ap.parse_args()
    if args.cmd == "publish":
        return publish(args)
    caps = {s: load(s) for s in args.specs}
    if args.cmd == "score":
        pooled = np.concatenate([residuals(u, w, args.delay_ms) for u, w in caps.values()])
        for s, (u, w) in caps.items():
            r = residuals(u, w, args.delay_ms)
            print(f"{s:60s} n={len(r):5d} rms {np.sqrt((r**2).mean()):.4f}")
        print(f"pooled n={len(pooled)} rms {np.sqrt((pooled**2).mean()):.4f}")
        return
    grid = np.arange(0.0, args.max_ms + 0.1, 1.0)
    table = {s: [np.sqrt((residuals(u, w, d) ** 2).mean()) for d in grid] for s, (u, w) in caps.items()}
    for s, vals in table.items():
        i = int(np.argmin(vals))
        print(f"{s:60s} best {grid[i]:4.0f} ms rms {vals[i]:.4f} (at 17 ms {vals[17]:.4f}, at 33 ms {vals[33]:.4f})")
    pooled = [
        np.sqrt(np.mean(np.concatenate([residuals(u, w, d) for u, w in caps.values()]) ** 2)) for d in grid
    ]
    i = int(np.argmin(pooled))
    print(f"pooled best {grid[i]:.0f} ms rms {pooled[i]:.4f}")
    print("pooled curve", " ".join(f"{int(d)}:{p:.4f}" for d, p in zip(grid[::4], pooled[::4])))


if __name__ == "__main__":
    main()
