#!/usr/bin/env python3
"""The game's own drift variables in the physics block, and the rules they follow (TODO items 35 and 48).

Read-only. The kart object starts at byte 104 of the 2 KB block of `tools/block_capture.py` (checked: its position is the
grid position and its movement is the movement of the steering capture, bit for bit). One sample is kept per game update: the
longest run of identical block reads, so a block read in the middle of an update is not used. It is paired with the
chassis matrix that the steering capture holds for the same movement value.

`check` replays each recurrence below from the stored previous value and reports the largest difference; every rule is an
OBSERVATION on the runs given, not a proof of what the code does. `scan` lists the words that correlate with the drift
angle, which is how the fields were found. Offsets are from the kart object; angles in radians, negative for Left.

`drifts` lists every drift of the sessions with block captures (item 51): the airborne updates of the hop (exact, from the
stored angle step) against the count that a 0.95 take-off and the measured gravity give over the recorded ground line, the
charge steps against the rule, and whether the drift ended before `h` went up, with the mesh surface code under the kart
(needs the local `decomp/` mesh; 6 is grass). `lean` relates the heading offset to the roll of the chassis: the offset as a
one-state filter of the roll, fitted on the r*, c*, m* runs and run free on e* and f*.

Usage: drift_state.py check|scan [--run RUN] [LABEL ...]
       drift_state.py drifts|lean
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
BLOCK_RUNS = [f"captures/suyu-discovery-fw225-drift-v{k}" for k in (3, 4, 5)]
GRAVITY = 0.1502
KART = 104
POSITION, STICK = 44, 872
DIRECTION, UP, LATERAL_A, LATERAL_B, SPEED = 764, 800, 848, 860, 892
YAW, KEEP, HOLD, MOVEMENT = 940, 960, 972, 1364
STICK_YAW, ANGLE_STEP, ANGLE, BASE, RAMP = 936, 1592, 1596, 1616, 1620
SWING, COUNTER, COUNTER_SUM, CHARGE = 1632, 1644, 1648, 1672


def wrap(a):
    return (a + 180) % 360 - 180


def load(run, label, basis=False):
    """One row per update: time, block words (float32) and the chassis heading in degrees (or its 3 x 3 basis)."""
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
            b = np.frombuffer(bytes.fromhex(Counter(near).most_common(1)[0][0]), "<f4")
            rows.append(k)
            heading.append(b.reshape(3, 3) if basis else np.degrees(np.arctan2(b[6], b[8])))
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
    charge = field(w, CHARGE)
    rule("charge += 5 with the stick fully in, else 2", drift & (charge > 0), charge - np.where(first, 0, prev(charge)), charge_steps(w))
    return label, out


def charge_steps(w):
    """The step of the charge by the rule. The stick received at each update is undone from the 0.9 filter."""
    q = field(w, STICK) * np.sign(field(w, ANGLE))
    last = np.r_[0, field(w, STICK)[:-1]] * np.sign(field(w, ANGLE))
    return np.where(last + (q - last) / 0.9 > 0.99, 5.0, 2.0)


def block_labels():
    return [(run, p.name.split(".")[0]) for run in BLOCK_RUNS for p in sorted(Path(run).glob("*.block.ndjson"))]


def drifts(spec):
    """One row per drift that followed a hop."""
    import course_geometry as cg

    run, label = spec
    t, w, _ = load(run, label)
    tris, normals, attr, _ = cg.load()
    origin = sl.load(run, label)["origin_ns"]
    ups = [b for k, _, b in sl.key_windows(run, label, origin) if k == "h"]
    angle, step, ramp = np.abs(field(w, ANGLE)), np.abs(field(w, ANGLE_STEP)), field(w, RAMP)
    y, vy, charge, want = field(w, POSITION, 3)[:, 1], field(w, MOVEMENT, 3)[:, 1], field(w, CHARGE), charge_steps(w)
    code = lambda k: int(attr[cg.nearest(field(w, POSITION, 3)[k], tris, normals, False)[1]])  # noqa: E731
    out = []
    for i in np.where((ramp[1:] > 0) & (ramp[:-1] == 0))[0] + 1:
        end = next((k for k in range(i, len(t)) if angle[k] == 0), len(t) - 1)
        on = np.arange(i, end)
        on = on[charge[on] > charge[on - 1]]
        air = 1 + np.log(step[i - 1] / 0.04) / np.log(0.95)  # not a whole number if the step was changed in the hop
        row = {"label": label, "t": round(float(t[i]), 2), "air": round(float(air)) if abs(air - round(air)) < 0.01 else None}
        a = i - (row["air"] or 0)  # first airborne update (rows are updates in a hop)
        if row["air"] and vy[a] - vy[a - 1] > 0.3:
            n, h, v = 0, 0.0, vy[a]
            while h > (y[i] - y[a - 1]) * n / (row["air"] + 1) or n == 0:
                n, h, v = n + 1, h + v, v - GRAVITY
            row["air_ballistic"] = n
        row |= {
            "drift_updates": int(end - i),
            "charge_steps": len(on),
            "charge_by_rule": int(np.sum(np.abs(charge[on] - charge[on - 1] - want[on]) < 0.01)),
            "ended_before_h_up": bool(min(abs(t[end] - dl.input_delay_s() - b) for b in ups) > 0.06),
            "code_at_end": code(end),
            "grass_updates": int(sum(code(k) == 6 for k in range(max(i - (row["air"] or 0), 0), end))),
        }
        out.append(row)
    return out


def lean(spec):
    """(heading offset toward the drift in degrees, roll of the chassis toward it) for each run of drift updates."""
    run, label = spec
    t, w, basis = load(run, label, basis=True)
    d, up, angle = field(w, DIRECTION, 3), field(w, UP, 3), field(w, ANGLE)
    if len(basis) == 0:
        return label, []
    heading = np.degrees(np.arctan2(basis[:, 2, 0], basis[:, 2, 2]))
    travel = np.degrees(np.arctan2(d[:, 0], d[:, 2])) - np.degrees(angle)
    side = -np.sign(angle)
    offset = wrap(heading - np.r_[travel[:1], travel[:-1]]) * side
    roll = np.sum(basis[:, 0] * up, axis=1) / np.linalg.norm(up, axis=1) * side
    ok = np.r_[False, np.round(np.diff(t) * 60) == 1] & (field(w, RAMP) > 0) & (angle != 0) & (np.abs(offset) < 3)
    cuts = np.where(np.diff(np.r_[False, ok, False].astype(int)))[0].reshape(-1, 2)
    return label, [np.c_[offset[a + 1 : b], roll[a + 1 : b]] for a, b in cuts if b - a > 10]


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
    ap.add_argument("mode", choices=["check", "scan", "drifts", "lean"])
    ap.add_argument("labels", nargs="*", default=LABELS)
    ap.add_argument("--run", default=RUN)
    args = ap.parse_args()
    if args.mode == "drifts":
        with ProcessPoolExecutor(8) as pool:
            rows = [r for out in pool.map(drifts, block_labels()) for r in out]
        for r in rows:
            print(json.dumps(r))
        print("airborne updates (stored, ballistic):", dict(Counter((r["air"], r["air_ballistic"]) for r in rows if "air_ballistic" in r)))
        print("charge steps by the rule:", sum(r["charge_by_rule"] for r in rows), "of", sum(r["charge_steps"] for r in rows))
        return
    if args.mode == "lean":
        with ProcessPoolExecutor(8) as pool:
            data = list(pool.map(lean, block_labels()))
        fit = np.vstack([np.c_[s[1:, 0], s[:-1, 0], s[1:, 1], np.ones(len(s) - 1)] for label, out in data if label[0] in "rcm" for s in out])
        coef, *_ = np.linalg.lstsq(fit[:, 1:], fit[:, 0], rcond=None)
        print("offset' = {:.4f} offset + {:.4f} roll + {:.4f}".format(*coef))
        for name, labels in (("r*, c*, m* (fit)", "rcm"), ("e*, f*", "ef")):
            pairs = []
            for s in (s for label, out in data if label[0] in labels for s in out):
                x = s[0, 0]
                for want, roll in s[1:]:
                    x = coef @ [x, roll, 1]
                    pairs.append((want, x))
            a = np.array(pairs)
            print(f"{name}: offset rms {np.sqrt(np.mean(a[:, 0] ** 2)):.2f}, left after the filter {np.sqrt(np.mean((a[:, 0] - a[:, 1]) ** 2)):.2f} degrees, largest offset {np.abs(a[:, 0]).max():.1f}")
        return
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
