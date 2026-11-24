#!/usr/bin/env python3
"""Generate the held-out validation plans (written to heldout-v1.json).

The plans are never used to fit a law. Durations and key orders are drawn from a fixed seed so they
differ from steering-v1.json and brake-v1.json, and the model is scored on the resulting captures
without refitting.

h1  throttle from rest, coast, brake, reverse and throttle in reverse, with random hold lengths.
h2  steering pulses (Left or Right, random lengths) at several speeds, with throttle and coast.
h3  brake from near full speed with steering pulses under the brake (extra segments for the
    turn-drag state constants under the brake), then a reverse run with steering.
Each plan starts from the race start (z = 60, speed 0) and re-aligns to the road axis before long
straights so the kart stays on the Stadium road.
"""

import json
import random
from pathlib import Path

rng = random.Random(20261124)


def hold(name, keys, lo, hi):
    return {"phase": name, "keys": keys, "seconds": round(rng.uniform(lo, hi), 2)}


def align(name, base, direction):
    return {
        "phase": name,
        "align": {"base": base, "direction": direction, "tolerance_deg": 2.0, "max_seconds": 0.8},
    }


def h1():
    ph = [{"phase": "rest", "keys": [], "seconds": 1.0}]
    ph += [hold("throttle0", ["a"], 1.3, 2.2), hold("coast0", [], 0.8, 1.6)]
    ph += [hold("throttle1", ["a"], 2.0, 3.0), hold("brake0", ["s"], 0.25, 0.9)]
    ph += [hold("throttle2", ["a"], 1.0, 1.8), hold("coast1", [], 0.3, 0.7)]
    ph += [hold("brake1", ["s"], 1.6, 2.4), hold("idle0", [], 0.6, 1.2)]
    ph += [hold("reverse0", ["s"], 2.0, 3.2), hold("rthrottle", ["a"], 0.8, 1.4)]
    ph += [hold("rbrake", ["s"], 0.6, 1.2), hold("both", ["a", "s"], 0.5, 1.0)]
    return ph + [hold("stop", ["s"], 1.2, 1.8)]


def h2():
    ph = [{"phase": "rest", "keys": [], "seconds": 1.0}]
    ph += [hold("throttle0", ["a"], 1.0, 1.5)]
    for i in range(3):
        side = ["Left", "Right"][rng.randrange(2)]
        other = "Right" if side == "Left" else "Left"
        ph += [hold(f"pulse{i}", ["a", side], 0.15, 0.45), hold(f"counter{i}", ["a", other], 0.15, 0.35)]
        ph += [align(f"align{i}", ["a"], "forward"), hold(f"run{i}", ["a"], 0.6, 1.2)]
    ph += [hold("coast", [], 0.2, 0.4)]
    for i in range(2):
        side = ["Left", "Right"][rng.randrange(2)]
        ph += [hold(f"cpulse{i}", [side], 0.2, 0.5), align(f"calign{i}", [], "forward")]
    ph += [hold("rest_run", ["a"], 0.8, 1.2)]
    return ph + [hold("stop", ["s"], 1.5, 2.0)]


def h3():
    ph = [{"phase": "rest", "keys": [], "seconds": 1.0}, hold("run", ["a"], 4.2, 4.8)]
    for i in range(3):
        side = ["Left", "Right"][rng.randrange(2)]
        ph += [hold(f"bturn{i}", ["s", side], 0.2, 0.5), align(f"balign{i}", ["s"], "forward")]
        ph += [hold(f"brun{i}", ["s"], 0.2, 0.4)]
    ph += [hold("release", [], 1.0, 1.5), hold("rev_a", ["s"], 0.6, 1.0)]
    side = ["Left", "Right"][rng.randrange(2)]
    ph += [hold("rev_turn", ["s", side], 0.3, 0.6), align("ralign", ["s"], "reverse")]
    return ph + [hold("rev_b", ["s"], 0.6, 1.0), hold("stop", [], 1.0, 1.0)]


plans = {"h1": h1(), "h2": h2(), "h3": h3()}
for name, phases in plans.items():
    total = sum(p.get("seconds", p.get("align", {}).get("max_seconds", 0)) for p in phases)
    print(name, len(phases), "phases,", round(total, 1), "s max")
Path(__file__).with_name("heldout-v1.json").write_text(json.dumps(plans, indent=1) + "\n")
