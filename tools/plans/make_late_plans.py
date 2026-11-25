#!/usr/bin/env python3
"""Generate the plans of the late-press session (item 10), written to late-v1.json.

l1..l4  steering taps at speed on the first half of the straight, with no closed-loop alignment and
        only the throttle held in between: Left and Right alternate with equal lengths, so the
        heading stays near the axis and the wall (z about -1800) is not reached.
l5      reverse taps from rest and forward taps from rest (as dev1 and eval1, other lengths), to
        bracket releases at low speed.
"""

import json
from pathlib import Path


def phase(name, keys, seconds):
    return {"phase": name, "keys": keys, "seconds": round(seconds, 2)}


def align(name, base, direction):
    return {"phase": name, "align": {"base": base, "direction": direction, "tolerance_deg": 2.0, "max_seconds": 1.0}}


def speed_taps(tag, lengths, first, gap=0.5, runup=1.6):
    other = {"Left": "Right", "Right": "Left"}
    ph = [phase(f"{tag}rest", [], 0.8), phase(f"{tag}runup", ["a"], runup)]
    for i, length in enumerate(lengths):
        side = first if i % 2 == 0 else other[first]
        ph += [phase(f"{tag}tap{i}_{int(length * 1000)}ms_{side}", ["a", side], length), phase(f"{tag}gap{i}", ["a"], gap)]
    return ph + [phase(f"{tag}stop", ["s"], 1.6)]


def reverse_taps(lengths, sides, tag):
    ph = []
    for i, (length, side) in enumerate(zip(lengths, sides, strict=True)):
        ph += [
            phase(f"{tag}rest{i}", [], 0.8),
            phase(f"{tag}rtap{i}_{int(length * 1000)}ms_{side}", ["s", side], length),
            phase(f"{tag}rrun{i}", ["s"], 1.4),
            align(f"{tag}ralign{i}", ["s"], "reverse"),
            phase(f"{tag}rcoast{i}", [], 1.6),
        ]
    return ph


def forward_taps_from_rest(lengths, sides, tag):
    ph = []
    for i, (length, side) in enumerate(zip(lengths, sides, strict=True)):
        ph += [
            phase(f"{tag}frest{i}", [], 0.8),
            phase(f"{tag}ftap{i}_{int(length * 1000)}ms_{side}", ["a", side], length),
            phase(f"{tag}frun{i}", ["a"], 1.1),
            align(f"{tag}falign{i}", ["a"], "forward"),
            phase(f"{tag}fcoast{i}", [], 2.2),
        ]
    return ph


L, R = "Left", "Right"
plans = {
    "l1": speed_taps("l1", [0.06, 0.06, 0.12, 0.12, 0.20, 0.20], L),
    "l2": speed_taps("l2", [0.09, 0.09, 0.16, 0.16, 0.25, 0.25], R),
    "l3": speed_taps("l3", [0.05, 0.05, 0.10, 0.10, 0.15, 0.15], L, gap=0.6),
    "l4": speed_taps("l4", [0.07, 0.07, 0.14, 0.14, 0.22, 0.22], R, gap=0.6),
    "l5": reverse_taps([0.06, 0.10, 0.15, 0.22], [R, L, R, L], "l5") + forward_taps_from_rest([0.07, 0.13, 0.22], [L, R, L], "l5"),
}
for name, phases in plans.items():
    total = sum(p.get("seconds", p.get("align", {}).get("max_seconds", 0)) for p in phases)
    print(name, len(phases), "phases,", round(total, 1), "s max")
Path(__file__).with_name("late-v1.json").write_text(json.dumps(plans, indent=1) + "\n")
