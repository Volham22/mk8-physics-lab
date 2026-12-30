#!/usr/bin/env python3
"""The drift rules read in the code of main, checked update by update on the memory block captures (TODO items 66 to 70).

Read-only. Each rule predicts a stored variable from the stored values of the update before (one step, no free run) and the
difference to the stored value is reported. Offsets are from the kart object, `D` is the drift object inside it. Updates
that follow a missed one are left out. Constants come from `models/mk8dx-4.0.0-drift.v6.json`, never from a fit here.

  speed       the speed along the direction of motion, by drift state (item 68)
  automatic   the extra rotation of an automatic drift and its limit (item 67)
  hop         the stick sum, the angle, and what the landing makes of them (item 69)
  grass       the off-road counter and the end of a drift by it, the grip and the kept lateral velocity (items 66 and 70)

Usage: drift_rules_check.py RULE [--runs GLOB ...] [--labels L ...]
"""

import argparse
import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import charge_scan as cs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MODEL = json.loads((ROOT / "models/mk8dx-4.0.0-drift.v6.json").read_text())["parameters"]
RUNS = [f"captures/suyu-discovery-fw225-drift-v{k}" for k in range(3, 9)]
KART, D = 104, 1560
HOP, DRIFT, AUTOMATIC = (2,), (4, 5), (6, 7)  # values of the state at D+16 (even: Left)
GROUND_RATE = 0.0105  # models/mk8dx-4.0.0-longitudinal.v1.json, Mario


class Run:
    """One row per game update: the longest run of identical block reads for each position and movement."""

    def __init__(self, run, label):
        self.name = f"{Path(run).name[-2:]}/{label}"
        _, t, raw = cs.load(run, label)
        same = np.all(raw[1:] == raw[:-1], axis=1)
        cuts = np.r_[0, np.where(~same)[0] + 1, len(raw)]
        best = []
        for a, b in zip(cuts[:-1], cuts[1:]):
            key = raw[a, KART + 1364 : KART + 1376].tobytes() + raw[a, KART + 44 : KART + 56].tobytes()
            if best and best[-1][0] == key:
                if b - a > best[-1][2]:
                    best[-1] = (key, a, b - a)
            else:
                best.append((key, a, b - a))
        rows = [k for _, k, _ in best]
        self.t, self.raw = t[rows] / 1e9, raw[rows].copy()
        self.one = np.r_[False, np.abs(np.diff(self.t) * 60 - 1) < 0.5]  # the row before is the update before
        self.state = self.i(D + 16)

    def f(self, offset, n=1):
        a = self.raw[:, KART + offset : KART + offset + 4 * n].copy().view("<f4").astype(float)
        return a[:, 0] if n == 1 else a

    def i(self, offset):
        return self.raw[:, KART + offset : KART + offset + 4].copy().view("<i4")[:, 0]

    def b(self, offset):
        return self.raw[:, KART + offset].astype(int)


def last(x):
    return np.concatenate([x[:1], x[:-1]])


def speed_errors(r):
    """Speed of the rule minus the stored speed, with the mask of the updates the rule is meant for."""
    p = MODEL["speed"]
    s, q, limit, boost, cap = r.f(892), r.f(872), r.f(1068), r.f(908), r.f(1076)
    surface, keep = r.f(1084), r.f(1092)
    manual, automatic = np.isin(r.state, DRIFT), np.isin(r.state, AUTOMATIC)
    toward = q * np.where(r.state % 2 == 1, 1, -1) > 0
    v = last(s)
    q2 = q * q
    drag = np.where(manual | automatic, p["turn_drag"] * np.clip(v * q2 / r.f(1056), 0, 1), 0.004 * q2)
    drag = np.where((manual & ~toward) | (boost > 0), 0, drag)
    v = v * (1 - drag)
    v = np.where(v > np.maximum(limit, cap), MODEL["boost"]["overspeed_keep"] * v, v)
    velocity = v[:, None] * r.f(764, 3) + r.f(848, 3) + r.f(860, 3)
    length = np.linalg.norm(velocity, axis=1)
    cosine = np.abs(np.sum(velocity * r.f(32, 3), axis=1)) / np.maximum(length, 1e-9)
    rate = np.where(manual, p["drift_throttle_rate"], GROUND_RATE)
    gain = np.minimum(rate * (limit * surface - v), p["max_gain"]) * np.clip(cosine, p["min_alignment"], 1) * keep
    v = np.where(v < limit * surface, v + gain, v * keep)
    v = np.where(boost > 0, np.minimum(v + boost * keep, np.where(cap > 0, cap, limit) * surface), v)
    throttle, ended = r.b(D + 22), np.isin(last(r.state), (2, 4, 5)) & (r.state == 0)
    ok = r.one & (throttle == 1) & (last(throttle) == 1) & (last(s) > 0.5) & (r.b(512) > 0) & ~ended & (last(surface) == surface)
    return v - s, ok


def speed(r):
    error, ok = speed_errors(r)
    kind = np.select([np.isin(r.state, DRIFT), np.isin(r.state, AUTOMATIC), np.isin(r.state, HOP)], ["drift", "automatic", "hop"], "ground")
    out = {}
    for name in ("drift", "automatic", "hop", "ground"):
        for ground, on in (("road", r.f(1084) == 1), ("grass", r.f(1084) < 1)):
            out[f"{name}, {ground}"] = np.abs(error[ok & (kind == name) & on]).tolist()
    return out


def automatic(r):
    p = MODEL["automatic"]
    own, on = np.abs(r.f(D + 56)), np.isin(r.state, AUTOMATIC) & (last(r.state) == r.state) & r.one
    free = last(own) + p["yaw_step"]
    capped = np.minimum(free, p["yaw_max"])
    past = on & (free > p["yaw_max"] + 1e-6)
    # the rotation of the kart: the stored yaw less the stick's part and the swing (Left turns are positive)
    side = np.where(r.state % 2 == 1, 1, -1)
    turned = np.abs(r.f(940) - r.f(936) + r.f(D + 72) + side * capped)
    return {
        "growth and limit": np.abs(own - capped)[on].tolist(),
        "past the limit, with it": np.abs(own - capped)[past].tolist(),
        "past the limit, without it": np.abs(own - free)[past].tolist(),
        "yaw = stick + rotation - swing": turned[on].tolist(),
    }


def hop(r):
    p, a = MODEL["hop"], MODEL["hop"]["angle"]
    total, angle, slow = r.f(D + 108), r.f(D + 36), np.minimum(r.f(896) / MODEL["speeds"]["reference_scale"], 1)
    first = (r.state == 2) & (last(r.state) != 2) & r.one
    on = (r.state == 2) & (last(r.state) == 2) & r.one
    raw = np.sign(np.round(total - last(total)))
    most = a["max_target"] * (a["slow_scale"] + (1 - a["slow_scale"]) * slow)
    step = a["approach"] * (np.clip(a["per_stick_sum"] * total, -most, most) - last(angle))
    lands = (last(r.state) == 2) & (r.state != 2) & r.one
    drift, folds = lands & np.isin(r.state, DRIFT), lands & (r.state == 0)
    return {
        "sum at the press (0 or 4.5)": np.minimum(np.abs(total), np.abs(np.abs(total) - p["stick_sum_press"]))[first].tolist(),
        "sum per update (0 or 1)": np.abs(total - last(total) - p["stick_sum_step"] * raw)[on].tolist(),
        "angle": np.abs(np.clip(last(angle) + step, -9, 9) - angle)[on].tolist(),
        "direction = sign of the sum": (np.where(r.state % 2 == 1, 1, -1) != np.sign(last(total)))[drift].astype(float).tolist(),
        "folded landing, keep 0.98": np.abs(r.f(960) - (MODEL["path"]["lateral_keep"] + MODEL["release"]["keep_gain"]))[folds & (total != 0)].tolist(),
    }


def grass(r):
    p, path = MODEL["off_road"], MODEL["path"]
    scale, factor, counter, keep, hold = r.f(1084), r.f(1092), r.f(556), r.f(960), r.i(972)
    off, was, down = scale < 1, last(scale) < 1, (r.b(512) > 0) & (last(r.b(512)) > 0)
    folds = np.isin(last(r.state), (2, 4, 5)) & (r.state == 0)
    on = r.one & down & ~folds & (r.f(892) > 1)
    base = np.where(off, p["lateral_keep"], path["lateral_keep"])
    step, before = MODEL["release"]["keep_step"], last(keep)
    moved = np.where(before > base, np.maximum(before - step, base), np.minimum(before + step, base))
    keep_error = np.abs(np.where(last(hold) > 0, before, moved) - keep)
    lateral, d, up, s = r.f(848, 3) + r.f(860, 3), r.f(764, 3), r.f(800, 3), r.f(892)
    raw = np.vstack([lateral[:1], lateral[:-1]]) + last(s)[:, None] * (np.vstack([d[:1], d[:-1]]) - d)
    raw -= (raw * up).sum(1)[:, None] * up
    part = np.minimum(keep + r.f(964), path["max_keep"]) * factor
    lateral_error = np.abs(lateral - part[:, None] * raw).max(1)
    slides = on & (np.abs(raw).max(1) > 0.02)
    manual = np.isin(r.state, DRIFT) & np.isin(last(r.state), DRIFT)
    # a drift held with `h` and the throttle that ends on grass
    ends = np.isin(last(r.state), DRIFT) & (r.state == 0) & off & (r.b(D + 20) > 0) & (r.b(D + 22) > 0) & r.one
    return {
        "factors on grass (0.5 and 0.98)": (np.abs(scale - p["limit_scale"]) + np.abs(factor - p["speed_keep"]))[off].tolist(),
        "counter, drift on grass": np.abs(np.minimum(last(counter) + p["count_step"], p["count_end"]) - counter)[on & off & was & manual].tolist(),
        "counter in a drift that goes on < 1": (counter >= p["count_end"])[manual].astype(float).tolist(),
        "counter at an end on grass, h held": np.abs(counter - p["count_end"])[ends].tolist(),
        "grip, road": keep_error[on & ~off].tolist(),
        "grip, grass": keep_error[on & off].tolist(),
        "kept lateral velocity, road": lateral_error[slides & ~off].tolist(),
        "kept lateral velocity, grass": lateral_error[slides & off].tolist(),
    }


RULES = {"speed": speed, "automatic": automatic, "hop": hop, "grass": grass}


def work(args):
    rule, run, label = args
    return RULES[rule](Run(run, label))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rule", choices=list(RULES))
    ap.add_argument("--runs", nargs="+", default=RUNS)
    ap.add_argument("--labels", nargs="+")
    args = ap.parse_args()
    jobs = [(args.rule, run, p.name.split(".")[0]) for run in args.runs for p in sorted((ROOT / run).glob("*.block.ndjson"))]
    jobs = [j for j in jobs if not args.labels or j[2] in args.labels]
    total = defaultdict(list)
    with ProcessPoolExecutor(6) as pool:
        for out in pool.map(work, jobs):
            for key, values in out.items():
                total[key] += values
    print(f"{args.rule}: {len(jobs)} runs; absolute differences to the stored values")
    for key, values in total.items():
        if values:
            print(f"  {key:34s} {len(values):6d}  median {np.median(values):.2g}  90% {np.percentile(values, 90):.2g}  99% {np.percentile(values, 99):.2g}")


if __name__ == "__main__":
    main()
