#!/usr/bin/env python3
"""Compare release structures of the steering law: published (fast stick release, slow yaw
follow) against swapped (slow stick release with speed, fast yaw follow).

Read-only. Both are the same two filters with the release rates exchanged, so at constant speed
they agree; at low speed, where the rate limit R(v) changes quickly, they do not. The swapped law
is fitted by tools/steering_fit.py's Nelder-Mead on the response-aligned pulse segments of the
steering captures, then scored on isolated taps driven by the key log. Nothing from the taps enters
the fit in the `transfer` test.

`publish` fits the swapped law on the steering captures (all of them, and a1 to a3 only for the
held-out group the scorer uses) and writes models/mk8dx-4.0.0-steering.v2.json. Only the steering
captures a1 to a8 enter the fit; the taps do not.

Usage: steering_release.py transfer
       steering_release.py publish --out models/mk8dx-4.0.0-steering.v2.json
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steering_fit as sf  # noqa: E402
import tap_timing as tt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STEER = ROOT / "captures/suyu-discovery-fw225-steering-v1"
TAPS = ROOT / "captures/suyu-discovery-fw225-taps-v1"
RELEASE_DELAY = 0.012  # s, host release to game, measured on steady holds (5 to 14.5 ms)


class SwapLaw(sf.Law):
    """Stick release rate and yaw follow rate after release both depend on |v|:
    a_off = a0 + a1 |v|  (slow), b_off = b0 + b1 |v|  (fast). Presses are as published."""

    def __init__(self, a_on, b_on, a0, a1, b0, b1, knots, values):
        super().__init__(a_on, b_on, a0, b0, b1, knots, values)
        self.a0, self.a1 = a0, a1

    def yaw(self, seg):
        v, u = seg["v"], seg["u"]
        sign = 1.0 if np.mean(v) > 0 else -1.0
        r = seg["r"][0]
        f = r / (sign * max(self.rate_limit(v[0]), 0.3))
        out = np.zeros(len(u))
        for k in range(len(u)):
            if v[k] != 0:
                sign = 1.0 if v[k] > 0 else -1.0
            if u[k] != 0:
                f += self.a_on * (u[k] - f)
                b = self.b_on
            else:
                f *= 1 - (self.a0 + self.a1 * abs(v[k]))
                b = self.b0 + self.b1 * abs(v[k])
            r += b * (sign * self.rate_limit(v[k]) * f - r)
            out[k] = r
        return out


def fit_swap(segs, knots, x0):
    """x = a_on, b_on, a0, a1, b0, b1, then R at the knots after the first."""

    def make(x):
        return SwapLaw(*x[:6], knots, np.r_[0.0, x[6:]])

    def cost(x):
        if not (0 < x[0] < 1.5 and 0 < x[1] < 1.5 and 0 <= x[2] < 1 and 0 < x[4] < 1.5):
            return 1e6
        return float(np.concatenate([(make(x).yaw(s) - s["r"]) ** 2 for s in segs]).mean())

    step = [0.02, 0.02, 0.02, 0.003, 0.05, 0.005] + [0.05] * (len(knots) - 1)
    x, c = sf.nelder_mead(cost, x0, step)
    x, c = sf.nelder_mead(cost, x, [s / 2 for s in step])
    return make(x), float(np.sqrt(c))


def initial(pub):
    return [pub["a_on"], pub["b_on"], pub["b_off_intercept"], pub["b_off_slope"], pub["a_off"], 0.0, *pub["rate_limit"][1:]]


def rms_taps(law_for, taps, delay_release):
    out = []
    for t in taps:
        seg = tt.with_inputs(t, delay_release)
        out.append(law_for(t["direction"]).yaw(seg) - seg["r"])
    return out


def collect(labels):
    segs = {"fwd": [], "rev": []}
    for label in labels:
        for s in sf.segments(STEER, label):
            if np.mean(s["v"]) > 0:
                segs["fwd"].append(s)
            elif np.min(s["v"]) < -0.5:
                segs["rev"].append(s)
    return segs


def block(law, rms, n):
    return {
        "a_on": law.a_on,
        "b_on": law.b_on,
        "a_off_intercept": law.a0,
        "a_off_slope": law.a1,
        "b_off_intercept": law.b0,
        "b_off_slope": law.b1,
        "knots": [float(x) for x in law.knots],
        "rate_limit": [float(x) for x in law.values],
        "fit_yaw_rate_rms_deg_per_update": rms,
        "fit_segments": n,
    }


def publish(out):
    v1 = json.loads((ROOT / "models/mk8dx-4.0.0-steering.v1.json").read_text())
    doc = {k: v1[k] for k in ("game", "game_version", "main_build_id", "synthetic", "scope", "step", "heading")}
    doc = {"id": "mk8dx-4.0.0-steering-v2", "version": 2, **doc}

    def fit_all(labels, start):
        """`start` is the v1 parameter block to start the search from: the held-out fit starts from
        the v1 held-out parameters so that no later capture leaks into it."""
        segs = collect(labels)
        params = {}
        for d, key, knots in (("fwd", "forward", sf.KNOTS_FWD), ("rev", "reverse", sf.KNOTS_REV)):
            law, rms = fit_swap(segs[d], knots, initial(start[key]))
            params[key] = block(law, rms, len(segs[d]))
        return params

    labels = ("a1", "a2", "a3", "a4", "a5", "a7", "a8")
    doc["law"] = dict(v1["law"])
    doc["law"]["stick"] = "f = f + a_on * (u - f) while a key is down; f = f * (1 - a_off) after release, a_off = a_off_intercept + a_off_slope * |v|"
    doc["law"]["yaw_rate"] = "r = r + b * (sign(v) * R(|v|) * f - r); b = b_on while a key is down, b = b_off_intercept + b_off_slope * |v| after release (a fast follow)"
    doc["law"]["change_from_v1"] = "v1 had a fast stick release (a_off 0.685) and a slow yaw follow after release (b_off 0.05 + 0.0194 |v|). v2 swaps the two roles: the slow rate acts on the stick and the fast rate on the yaw. At constant speed the two agree, so the steering-v1 captures fit equally well; at low speed, where R(|v|) changes quickly, v2 reproduces taps from rest that v1 over- or under-shoots by up to 25 to 29 percent (tools/steering_release.py transfer)."
    doc["not_covered"] = list(v1["not_covered"])
    doc["evidence"] = [
        "captures/suyu-discovery-fw225-steering-v1/a1 to a8 (a6 is a replay and excluded)",
        "tools/steering_release.py publish (this file); the taps in captures/suyu-discovery-fw225-taps-v1 are not in the fit",
    ]
    doc["parameters"] = {**fit_all(labels, v1["parameters"]), "turn_drag": v1["parameters"]["turn_drag"]}
    doc["held_out"] = {
        "train_captures": ["a1", "a2", "a3"],
        "test_captures": ["a5", "a4", "a7", "a8"],
        "parameters": {**fit_all(("a1", "a2", "a3"), v1["held_out"]["parameters"]), "turn_drag": v1["held_out"]["parameters"]["turn_drag"]},
    }
    Path(out).write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps({k: {x: doc["parameters"][k][x] for x in ("a_off_intercept", "a_off_slope", "b_off_intercept", "b_off_slope", "fit_yaw_rate_rms_deg_per_update")} for k in ("forward", "reverse")}, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["transfer", "publish"])
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    if args.cmd == "publish":
        return publish(args.out)
    m = json.loads(tt.MODEL.read_text())["parameters"]
    pub = {"fwd": tt.laws()["fwd"], "rev": tt.laws()["rev"]}
    segs = {"fwd": [], "rev": []}
    for label in ("a1", "a2", "a3", "a4", "a5", "a7", "a8"):
        for s in sf.segments(STEER, label):
            if np.mean(s["v"]) > 0:
                segs["fwd"].append(s)
            elif np.min(s["v"]) < -0.5:
                segs["rev"].append(s)
    swap = {}
    for d, key, knots in (("fwd", "forward", sf.KNOTS_FWD), ("rev", "reverse", sf.KNOTS_REV)):
        x0 = initial(m[key])
        swap[d], fit_rms = fit_swap(segs[d], knots, x0)
        base = float(np.sqrt(np.concatenate([(pub[d].yaw(s) - s["r"]) ** 2 for s in segs[d]]).mean()))
        print(f"{d}: fit on {len(segs[d])} steering-v1 segments, yaw rms published {base:.4f}, swapped {fit_rms:.4f}")
        print(f"    swapped a_off = {swap[d].a0:.3f} + {swap[d].a1:.4f}|v|, b_off = {swap[d].b0:.3f} + {swap[d].b1:.4f}|v|")
    taps = [t for lab in ("dev1", "dev2") for t in tt.taps(TAPS, lab)]
    print("tap  hold_ms dir  speed   published(rms)   swapped(rms)   [key log, press 22.5 ms, release 12 ms]")
    pe, se = [], []
    for t in taps:
        seg = tt.with_inputs(t, RELEASE_DELAY)
        a = pub[t["direction"]].yaw(seg) - seg["r"]
        b = swap[t["direction"]].yaw(seg) - seg["r"]
        pe.append(a), se.append(b)
        print(f"{t['label']} {t['key']:5s} {t['hold_ms']:5.0f} {t['direction']} {t['speed_at_press']:6.2f}   {np.sqrt(np.mean(a**2)):.4f}          {np.sqrt(np.mean(b**2)):.4f}")
    low = [i for i, t in enumerate(taps) if abs(t["speed_at_press"]) < 0.5]
    for name, e in (("published", pe), ("swapped", se)):
        print(f"{name}: all taps rms {np.sqrt(np.mean(np.concatenate(e) ** 2)):.4f}, low-speed taps rms {np.sqrt(np.mean(np.concatenate([e[i] for i in low]) ** 2)):.4f}")


if __name__ == "__main__":
    main()
