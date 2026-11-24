#!/usr/bin/env python3
"""Generate steering-tap plans (written to taps-v1.json).

Item 9 (low-speed reverse steering) found that short taps from rest are mis-timed by the model: the
yaw rate keeps rising for about three updates after the logged release. These plans tap Left or
Right for different lengths so the release timing can be measured against hold length and speed.

dev1, dev2  development plans: reverse taps from rest, forward taps from rest and at two speeds.
eval1, eval2  evaluation plans with different tap lengths, sides and order. Their captures are not
              to be looked at until the model change is frozen and committed.

Each tap is followed by at least 1 s of the same drive keys without steering so the decay is
observed, and by a closed-loop heading alignment before the next tap.
"""

import json
from pathlib import Path


def phase(name, keys, seconds):
    return {"phase": name, "keys": keys, "seconds": round(seconds, 2)}


def align(name, base, direction):
    return {
        "phase": name,
        "align": {"base": base, "direction": direction, "tolerance_deg": 2.0, "max_seconds": 1.0},
    }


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


def forward_taps_at_speed(runup, lengths, sides, tag):
    ph = [phase(f"{tag}rest", [], 0.8), phase(f"{tag}runup", ["a"], runup)]
    for i, (length, side) in enumerate(zip(lengths, sides, strict=True)):
        ph += [
            phase(f"{tag}stap{i}_{int(length * 1000)}ms_{side}", ["a", side], length),
            phase(f"{tag}srun{i}", ["a"], 0.9),
            align(f"{tag}salign{i}", ["a"], "forward"),
            phase(f"{tag}sgo{i}", ["a"], 0.4),
        ]
    return ph + [phase(f"{tag}stop", ["s"], 1.6)]


L, R = "Left", "Right"
plans = {
    "dev1": reverse_taps([0.05, 0.09, 0.14, 0.20, 0.30], [L, R, L, R, L], "d1")
    + forward_taps_from_rest([0.06, 0.12, 0.20], [R, L, R], "d1"),
    "dev2": forward_taps_at_speed(1.6, [0.06, 0.12, 0.20, 0.30], [L, R, R, L], "d2"),
    "eval1": reverse_taps([0.07, 0.11, 0.17, 0.25, 0.40], [R, L, R, L, R], "e1")
    + forward_taps_from_rest([0.08, 0.15, 0.28], [L, R, L], "e1"),
    "eval2": forward_taps_at_speed(1.6, [0.08, 0.15, 0.25, 0.40], [R, L, L, R], "e2"),
}
for name, phases in plans.items():
    total = sum(p.get("seconds", p.get("align", {}).get("max_seconds", 0)) for p in phases)
    print(name, len(phases), "phases,", round(total, 1), "s max")
Path(__file__).with_name("taps-v1.json").write_text(json.dumps(plans, indent=1) + "\n")
