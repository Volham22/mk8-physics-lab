#!/usr/bin/env python3
"""Generate the phase plans for the steering experiment (written to steering-v1.json).

Every plan starts at rest on the Mario Kart Stadium grid with no throttle, then:
  1. stationary control: Left, then Right, with no throttle or brake,
  2. reverse run-up with brake held and short Left/Right pulse pairs at rising reverse speed,
  3. idle until the kart has coasted nearly to rest,
  4. forward at full throttle from rest with Left/Right pulse pairs at rising forward speed.
Pulses are paired (one direction then the other) so the heading change nets out and the kart
stays on the road. Plans differ in which direction comes first, in the long holds, and in the
coast pulses at the end of the third plan.
"""

import json
from pathlib import Path


def base_key(base):
    return {"reverse": "s", "forward": "a"}[base]


def pairs(base, first, second, pres, pulse, tail, align_s=1.0):
    """Epochs of a Left/Right (or Right/Left) pulse pair at rising speed, each followed by a
    closed-loop realignment with the road axis so the kart stays on the straight."""
    out = []
    for i, pre in enumerate(pres):
        key = base_key(base)
        out.append((f"{base}_run{i}", [key], pre))
        out.append((f"{base}_{first.lower()}{i}", [key, first], pulse))
        out.append((f"{base}_{second.lower()}{i}", [key, second], pulse))
        out.append(
            (
                f"{base}_align{i}",
                {
                    "align": {
                        "base": [key],
                        "direction": base,
                        "tolerance_deg": 2.0,
                        "max_seconds": align_s,
                    }
                },
                0,
            )
        )
    out.append((f"{base}_end", [base_key(base)], tail))
    return out


def stationary(first, second):
    return [
        ("rest", [], 1.5),
        (f"stationary_{first.lower()}", [first], 1.0),
        ("stationary_idle1", [], 0.5),
        (f"stationary_{second.lower()}", [second], 1.0),
        ("stationary_idle2", [], 0.5),
    ]


def build(first, second):
    ph = stationary(first, second)
    ph += pairs("reverse", first, second, [0.5, 1.0, 1.4], 0.3, 0.3)
    ph += [("coast_to_rest", [], 4.0)]
    # forward: the first pulses begin as the throttle goes down (v near 0)
    ph += [
        ("forward_start_" + first.lower(), ["a", first], 0.4),
        ("forward_start_" + second.lower(), ["a", second], 0.4),
        (
            "forward_start_align",
            {
                "align": {
                    "base": ["a"],
                    "direction": "forward",
                    "tolerance_deg": 2.0,
                    "max_seconds": 0.8,
                }
            },
            0,
        ),
    ]
    ph += pairs("forward", first, second, [0.4, 0.5, 0.5, 0.5], 0.3, 0.3, 0.8)
    ph += [("release", [], 0.8), ("brake_stop", ["s"], 1.5)]
    return ph


def runup(first, second, tail):
    ph = stationary(first, second)
    ph += [("reverse_runup", ["s"], 6.0), ("coast_to_rest", [], 4.0), ("forward_runup", ["a"], 5.5)]
    return ph + tail


def emit(items):
    out = []
    for name, keys, seconds in items:
        if isinstance(keys, dict):
            out.append({"phase": name, **keys})
        elif seconds > 0:
            out.append({"phase": name, "keys": keys, "seconds": seconds})
    return out


def align(base, direction, seconds=0.8):
    return {
        "align": {
            "base": [base],
            "direction": direction,
            "tolerance_deg": 2.0,
            "max_seconds": seconds,
        }
    }


def val1():
    """Held-out validation: pulse lengths and gaps unlike the fitted runs, and a reverse start from
    rest with steering held, which the fitted runs do not contain."""
    ph = [
        ("rest", [], 1.0),
        ("rev_start_left", ["s", "Left"], 0.5),
        ("rev_a", ["s"], 0.3),
        ("rev_right_short", ["s", "Right"], 0.15),
        ("rev_b", ["s"], 0.5),
        ("rev_left_long", ["s", "Left"], 0.8),
        ("rev_c", ["s"], 0.3),
        ("rev_right_long", ["s", "Right"], 0.8),
        ("rev_align", align("s", "reverse", 1.2), 0),
        ("rev_d", ["s"], 0.6),
        ("rev_left_s", ["s", "Left"], 0.2),
        ("rev_right_s", ["s", "Right"], 0.2),
        ("rev_align2", align("s", "reverse", 1.0), 0),
        ("rev_end", ["s"], 0.4),
        ("coast_to_rest", [], 4.0),
        ("fwd_start_right", ["a", "Right"], 0.6),
        ("fwd_a", ["a"], 0.3),
        ("fwd_left_short", ["a", "Left"], 0.15),
        ("fwd_b", ["a"], 0.4),
        ("fwd_right_long", ["a", "Right"], 0.7),
        ("fwd_left_long", ["a", "Left"], 0.7),
        ("fwd_align", align("a", "forward", 1.0), 0),
        ("fwd_c", ["a"], 0.5),
        ("fwd_left_med", ["a", "Left"], 0.45),
        ("fwd_align2", align("a", "forward", 0.8), 0),
        ("fwd_d", ["a"], 0.4),
        ("fwd_right_s", ["a", "Right"], 0.2),
        ("fwd_left_s", ["a", "Left"], 0.2),
        ("fwd_align3", align("a", "forward", 0.8), 0),
        ("fwd_e", ["a"], 0.4),
        ("release", [], 0.8),
        ("brake_stop", ["s"], 1.5),
    ]
    return ph


def hi1():
    """Pulses near the forward speed limit, which the fitted runs reach only briefly."""
    ph = [
        ("rest", [], 1.0),
        ("reverse_runup", ["s"], 6.0),
        ("coast_to_rest", [], 4.0),
        ("forward_runup", ["a"], 5.0),
    ]
    for i, (first, second) in enumerate([("Left", "Right"), ("Right", "Left")]):
        ph += [
            (f"hi_{first.lower()}{i}", ["a", first], 0.3),
            (f"hi_{second.lower()}{i}", ["a", second], 0.3),
            (f"hi_align{i}", align("a", "forward", 0.8), 0),
            (f"hi_run{i}", ["a"], 0.5),
        ]
    return ph + [("release", [], 0.5), ("brake_stop", ["s"], 1.5)]


plans = {
    "run1": build("Left", "Right"),
    "run2": build("Right", "Left"),
    "run3": runup(
        "Left",
        "Right",
        [
            ("hold_left", ["a", "Left"], 1.0),
            ("hold_after", ["a"], 0.5),
            ("hold_right", ["a", "Right"], 1.0),
            ("hold_after2", ["a"], 0.4),
            ("brake_stop", ["s"], 1.5),
        ],
    ),
    "run4": runup(
        "Right",
        "Left",
        [
            ("coast_left", [], 0.0),
            ("coast_left_pulse", ["Left"], 0.3),
            ("coast_right_pulse", ["Right"], 0.3),
            ("coast_idle", [], 1.0),
            ("brake_stop", ["s"], 1.0),
        ],
    ),
}
plans["val1"] = val1()
plans["hi1"] = hi1()
plans = {k: emit(v) for k, v in plans.items()}
for name, phases in plans.items():
    print(
        name,
        round(sum(p.get("seconds", p.get("align", {}).get("max_seconds", 0)) for p in phases), 1),
        "s max",
    )
Path(__file__).with_name("steering-v1.json").write_text(json.dumps(plans, indent=1) + "\n")
