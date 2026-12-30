#!/usr/bin/env python3
"""The game's own drift variables in the physics block, and the rules they follow (TODO items 35 and 48).

Read-only. The kart object starts at byte 104 of the 2 KB block of `tools/block_capture.py` (checked: its position is the
grid position and its movement is the movement of the steering capture, bit for bit). One sample is kept per game update: the
longest run of identical block reads, so a block read in the middle of an update is not used. It is paired with the
chassis matrix that the steering capture holds for the same movement value.

`check` replays each recurrence below from the stored previous value and reports the largest difference; every rule is an
OBSERVATION on the runs given, not a proof of what the code does. `scan` lists the words that correlate with the drift
angle, which is how the fields were found. Offsets are from the kart object; angles in radians, negative for Left.

Usage: drift_state.py check|scan [--run RUN] [LABEL ...]
"""

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import charge_scan as cs  # noqa: E402
import drift_law as dl  # noqa: E402
import steering_law as sl  # noqa: E402

RUN = "captures/suyu-discovery-fw225-drift-v5"
LABELS = ["fA", "fB", "fC", "fE", "fF", "fG", "fH"]  # fD hits an obstacle during the drift
KART = 104
DIRECTION, UP, LATERAL_A, LATERAL_B, SPEED = 764, 800, 848, 860, 892
YAW, KEEP, HOLD, MOVEMENT = 940, 960, 972, 1364
STICK_YAW, ANGLE_STEP, ANGLE, BASE, RAMP = 936, 1592, 1596, 1616, 1620
SWING, COUNTER, COUNTER_SUM, CHARGE = 1632, 1644, 1648, 1672


def wrap(a):
    return (a + 180) % 360 - 180


def load(run, label):
    """One row per update: time, block words (float32) and the chassis heading in degrees."""
    header, t, raw = cs.load(run, label)
    words = raw.view("<f4").reshape(len(raw), -1)
    same = np.all(raw[1:] == raw[:-1], axis=1)
    movement = words[:, (KART + MOVEMENT) // 4 :][:, :3]
    best = []
    k = 0
    while k < len(raw):
        j = k
        while j < len(same) and same[j]:
            j += 1
        key = movement[k].tobytes()
        if best and best[-1][0] == key:
            if j - k > best[-1][2]:
                best[-1] = (key, k, j - k)
        else:
            best.append((key, k, j - k))
        k = j + 1
    chassis = {}
    for line in open(Path(run) / f"{label}.steer.ndjson").readlines()[1:]:
        r = json.loads(line)
        if "hex" in r["o"] and "hex" in r["m"]:
            chassis.setdefault(bytes.fromhex(r["m"]["hex"])[:12], []).append((r["o"]["b"], r["o"]["hex"][:72]))
    rows, heading = [], []
    for key, k, _ in best:
        near = [h for b, h in chassis.get(key, []) if abs(b - t[k]) < 40e6]
        if near:
            basis = np.frombuffer(bytes.fromhex(Counter(near).most_common(1)[0][0]), "<f4")
            rows.append(k)
            heading.append(np.degrees(np.arctan2(basis[6], basis[8])))
    origin = sl.load(run, label)["origin_ns"]
    return (t[rows] - origin) / 1e9, words[rows].astype(float), np.array(heading)


def field(w, offset, n=1):
    i = (KART + offset) // 4
    return w[:, i] if n == 1 else w[:, i : i + n]


def check(run, label):
    t, w, heading = load(run, label)
    angle = np.abs(field(w, ANGLE))
    ramp, counter, total = field(w, RAMP), np.abs(field(w, COUNTER)), np.abs(field(w, COUNTER_SUM))
    one = np.r_[False, np.round(np.diff(t) * 60) == 1]  # the previous row is the previous update
    drift = one & (ramp > 0) & np.r_[False, angle[:-1] > 0] & (angle > 0)
    first = drift & (ramp < 0.05)
    hop = one & (ramp == 0) & (angle > 0) & np.r_[False, angle[:-1] > 0]
    release = one & (angle == 0) & np.r_[False, angle[:-1] > 0]
    prev = lambda x: np.r_[x[:1], x[:-1]]  # noqa: E731
    out = {}

    def rule(name, mask, got, want):
        if mask.any():
            out[name] = (int(mask.sum()), float(np.max(np.abs(got[mask] - want[mask]))))

    step = np.abs(field(w, ANGLE_STEP))
    rule("hop angle step = 0.95 x last", hop, step, 0.95 * prev(step))
    left = 0.8 - prev(angle)
    rule("drift angle += max(0.1 x (0.8 - angle), 0.001)", drift, angle, prev(angle) + np.minimum(np.maximum(0.1 * left, 0.001), left))
    rule("ramp += 0.7 / 15 up to 1", drift & ~first, ramp, np.minimum(prev(ramp) + 0.7 / 15, 1))
    rule("base yaw = 0.015 x ramp^2", drift, np.abs(field(w, BASE)), 0.015 * ramp**2)
    before = np.where(first, 0, prev(total))
    rule("counter = max(0.07 x (0.53 - sum), 0.001)", drift & (counter > 0), counter, np.maximum(0.07 * (0.53 - before), 0.001))
    side = np.sign(field(w, ANGLE))
    # raw signs: Left has a negative angle and a positive yaw
    rule("yaw = stick yaw + base - counter + swing", drift, field(w, YAW), field(w, STICK_YAW) - side * (0.015 * ramp**2 - counter) - field(w, SWING))
    rule("release swing = 0.012 x angle", release, np.abs(field(w, SWING)), 0.012 * prev(angle))
    swing = np.abs(field(w, SWING))
    rule("swing = 0.94 x last", one & ~release & (prev(swing) > 0) & (swing > 0), swing, 0.94 * prev(swing))
    d = field(w, DIRECTION, 3)
    s = field(w, SPEED)[:, None]
    lateral = field(w, LATERAL_A, 3) + field(w, LATERAL_B, 3)
    up = field(w, UP, 3)
    before_turn = np.vstack([lateral[:1], lateral[:-1]]) + np.r_[s[:1], s[:-1]] * (np.vstack([d[:1], d[:-1]]) - d)
    before_turn -= np.sum(before_turn * up, axis=1)[:, None] * up
    keep = field(w, KEEP) + np.where(ramp > 0, 0.04, 0)
    later = (hop | drift) & ~first
    rule("lateral = keep x (lateral + s x (last d - d))", later, np.abs(lateral - keep[:, None] * before_turn).max(axis=1), np.zeros(len(t)))
    travel = np.degrees(np.arctan2(d[:, 0], d[:, 2])) - np.degrees(field(w, ANGLE))
    rule("chassis heading = d + angle, last update (deg)", (hop | drift) & ~first, wrap(heading - prev(travel)), np.zeros(len(t)))
    return label, out


def scan(run, label, top=8):
    t, w, heading = load(run, label)
    d = field(w, DIRECTION, 3)
    slip = wrap(heading - np.degrees(np.arctan2(d[:, 0], d[:, 2])))
    win = dl.cut(run, label)[0]
    m = (t > win["press_s"] + 0.05) & (t < win["release_s"])
    ok = np.all(np.isfinite(w[m]), axis=0) & (np.abs(w[m]).max(axis=0) < 1e8) & (w[m].std(axis=0) > 1e-7)
    r = np.array([np.corrcoef(w[m, j], slip[m])[0, 1] if ok[j] else 0 for j in range(w.shape[1])])
    return label, [(int(4 * j - KART), round(float(r[j]), 4)) for j in np.argsort(-np.abs(r))[:top]]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["check", "scan"])
    ap.add_argument("labels", nargs="*", default=LABELS)
    ap.add_argument("--run", default=RUN)
    args = ap.parse_args()
    with ProcessPoolExecutor(4) as pool:
        results = list(pool.map(partial(check if args.mode == "check" else scan, args.run), args.labels))
    if args.mode == "scan":
        for label, found in results:
            print(label, " ".join(f"{o:+d}:{r}" for o, r in found))
        return
    for name in results[0][1]:
        cells = [r[name] for _, r in results if name in r]
        print(f"{name:52s} {sum(n for n, _ in cells):4d} updates, largest difference by run: " + " ".join(f"{e:.2g}" for _, e in cells))


if __name__ == "__main__":
    main()
