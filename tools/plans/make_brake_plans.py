#!/usr/bin/env python3
"""Generate the phase plans for the reverse and brake experiment (written to brake-v1.json).

b1  throttle and brake combinations: throttle while reversing, both keys at low and mid forward
    speed, brake from forward speed, and brake taps of three lengths.
b2  steering with the brake: reverse starts from rest with Left and Right held, steering in a
    reverse coast, and Left and Right pulses while braking from near full speed.
e1, e2  reverse with a small heading offset (Left or Right tap) and the brake held for 8 s, so the
    kart crosses the road laterally and the brake law can be read against the lateral position.
"""

import json
from pathlib import Path


def align(base, direction, seconds=0.8):
    return {
        "align": {
            "base": [base],
            "direction": direction,
            "tolerance_deg": 2.0,
            "max_seconds": seconds,
        }
    }


def emit(items):
    out = []
    for name, keys, seconds in items:
        if isinstance(keys, dict):
            out.append({"phase": name, **keys})
        elif seconds > 0:
            out.append({"phase": name, "keys": keys, "seconds": seconds})
    return out


def b1():
    return [
        ("rest", [], 1.0),
        ("rev_run", ["s"], 4.0),
        ("throttle_in_reverse", ["a"], 1.6),
        ("both_low_speed", ["a", "s"], 1.5),
        ("release1", [], 0.5),
        ("brake_low", ["s"], 1.5),
        ("idle1", [], 3.0),
        ("fwd_run", ["a"], 2.5),
        ("both_mid_speed", ["a", "s"], 1.0),
        ("release2", [], 0.4),
        ("tap_short", ["s"], 0.15),
        ("gap1", [], 0.6),
        ("tap_mid", ["s"], 0.3),
        ("gap2", [], 0.6),
        ("tap_long", ["s"], 0.6),
        ("gap3", [], 1.0),
        ("stop", ["s"], 1.5),
    ]


def b2():
    ph = [
        ("rest", [], 1.0),
        ("rev_start_left", ["s", "Left"], 0.5),
        ("rev_a", ["s"], 0.3),
        ("rev_start_right", ["s", "Right"], 0.5),
        ("rev_align", align("s", "reverse", 1.0), 0),
        ("rev_b", ["s"], 0.6),
        ("rev_left", ["s", "Left"], 0.3),
        ("rev_right", ["s", "Right"], 0.3),
        ("rev_align2", align("s", "reverse", 1.0), 0),
        ("rev_c", ["s"], 1.0),
        ("coast_left", ["Left"], 0.3),
        ("coast_right", ["Right"], 0.3),
        ("coast_idle", [], 4.0),
        ("fwd_run", ["a"], 4.5),
    ]
    for i, (first, second) in enumerate([("Left", "Right"), ("Right", "Left")]):
        ph += [
            (f"brake_{first.lower()}{i}", ["s", first], 0.3),
            (f"brake_{second.lower()}{i}", ["s", second], 0.3),
            (f"brake_align{i}", align("s", "forward", 0.8), 0),
            (f"brake_run{i}", ["s"], 0.3),
        ]
    return ph + [("stop", ["s"], 1.0)]


def edge(first):
    return [
        ("rest", [], 1.0),
        ("tilt", ["s", first], 0.12),
        ("rev_long", ["s"], 8.0),
        ("release", [], 1.0),
    ]


plans = {"b1": emit(b1()), "b2": emit(b2()), "e1": emit(edge("Left")), "e2": emit(edge("Right"))}
for name, phases in plans.items():
    print(
        name,
        round(sum(p.get("seconds", p.get("align", {}).get("max_seconds", 0)) for p in phases), 1),
        "s max",
    )
Path(__file__).with_name("brake-v1.json").write_text(json.dumps(plans, indent=1) + "\n")
