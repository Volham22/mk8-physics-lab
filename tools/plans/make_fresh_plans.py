#!/usr/bin/env python3
"""Generate the fresh evaluation plans f1 to f3 (written to fresh-v1.json).

These plans are for scoring only, after the both-keys-in-reverse rule and the key delay were fixed
on h1 to h3. A different seed and different orders and hold lengths from heldout-v1.json. Throttle runs
stay under about 5 s so the kart brakes before the end of the Stadium straight (z about -1900).

f1  stop and go: throttle, coast and brake bursts, then reverse with throttle, both keys and brake.
f2  steering pulses at several speeds with closed-loop re-alignment, short enough to stay on the road.
f3  a long throttle run toward the speed limit, brake turns, then a reverse run with a turn.
"""

import json
import random
from pathlib import Path

rng = random.Random(20261125)


def hold(name, keys, lo, hi):
    return {"phase": name, "keys": keys, "seconds": round(rng.uniform(lo, hi), 2)}


def align(name, base, direction):
    return {
        "phase": name,
        "align": {"base": base, "direction": direction, "tolerance_deg": 2.0, "max_seconds": 0.8},
    }


def side():
    return ["Left", "Right"][rng.randrange(2)]


def f1():
    ph = [{"phase": "rest", "keys": [], "seconds": 1.0}]
    ph += [hold("throttle0", ["a"], 0.9, 1.6), hold("brake0", ["s"], 0.3, 0.7)]
    ph += [hold("throttle1", ["a"], 1.5, 2.4), hold("coast0", [], 0.4, 1.0)]
    ph += [hold("throttle2", ["a"], 0.8, 1.4), hold("both0", ["a", "s"], 0.4, 0.9)]
    ph += [hold("brake1", ["s"], 1.8, 2.6), hold("idle0", [], 0.5, 1.0)]
    ph += [hold("reverse0", ["s"], 1.2, 2.0), hold("both_rev", ["a", "s"], 0.8, 1.6)]
    ph += [hold("rev_coast", [], 0.4, 0.9), hold("reverse1", ["s"], 0.8, 1.4)]
    ph += [hold("rthrottle", ["a"], 0.7, 1.3), hold("tap_s", ["s"], 0.12, 0.3)]
    return ph + [hold("stop", ["s"], 1.0, 1.6)]


def f2():
    ph = [{"phase": "rest", "keys": [], "seconds": 1.0}, hold("throttle0", ["a"], 0.9, 1.3)]
    for i in range(3):
        first = side()
        second = "Right" if first == "Left" else "Left"
        ph += [hold(f"pulse{i}", ["a", first], 0.12, 0.5), hold(f"counter{i}", ["a", second], 0.12, 0.4)]
        ph += [align(f"align{i}", ["a"], "forward"), hold(f"run{i}", ["a"], 0.3, 0.7)]
    ph += [hold("coast", [], 0.2, 0.4), hold("cpulse", [side()], 0.2, 0.5), align("calign", [], "forward")]
    return ph + [hold("stop", ["s"], 1.6, 2.0)]


def f3():
    ph = [{"phase": "rest", "keys": [], "seconds": 1.0}, hold("run", ["a"], 4.4, 4.9)]
    for i in range(2):
        ph += [hold(f"bturn{i}", ["s", side()], 0.2, 0.5), align(f"balign{i}", ["s"], "forward")]
        ph += [hold(f"brun{i}", ["s"], 0.2, 0.4)]
    ph += [hold("release", [], 0.8, 1.3), hold("rev_a", ["s"], 0.7, 1.1)]
    ph += [hold("rev_turn", ["s", side()], 0.3, 0.6), align("ralign", ["s"], "reverse")]
    return ph + [hold("rev_b", ["s"], 0.5, 0.9), hold("stop", [], 1.0, 1.0)]


plans = {"f1": f1(), "f2": f2(), "f3": f3()}
for name, phases in plans.items():
    total = sum(p.get("seconds", p.get("align", {}).get("max_seconds", 0)) for p in phases)
    print(name, len(phases), "phases,", round(total, 1), "s max")
Path(__file__).with_name("fresh-v1.json").write_text(json.dumps(plans, indent=1) + "\n")
