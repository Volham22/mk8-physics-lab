#!/usr/bin/env python3
"""Generate the FRESH wall evaluation plans of TODO item 44 (written to tools/plans/wall-eval-v1.json).

Frozen in a commit together with the wall law (models/mk8dx-4.0.0-wall.v1.json, item 43) BEFORE any of them is recorded.
Conditions are between the dev grid of make_wall_plans.py (taps 0.15 to 1.6 s, speed classes 2, 4.5, 7), on the other side of the straight
(the right wall, with taps the dev set did not use), a hit during a Mushroom boost, a hit in a drift and reverse hits at taps between the dev ones.
No plaza wall (it needs a drive to the plaza; item 45). One run per condition (the game is deterministic: a repeat of the same plan gives
the same hit to the update, as the dev `a` and `b` runs showed). Run with tools/run_wall_plan.sh and PLANS=tools/plans/wall-eval-v1.json.
"""

import json
from pathlib import Path

PULSES = {"s7": None, "s5.5": (0.8, 0.15), "s3.5": (0.4, 0.3), "s1.5": (0.15, 0.55)}  # (on, off) seconds; the new patterns are between the dev ones


def rest():
    return {"phase": "rest", "keys": [], "seconds": 1.0}


def approach(side, tap, speed, mushroom=False):
    steer = "Left" if side == "L" else "Right"
    pulses = PULSES[speed]
    ph = [rest(), {"phase": "go", "keys": ["a"], "seconds": 1.0}]
    if mushroom:
        ph.append({"phase": "mushroom", "keys": ["a", "q"], "seconds": 0.16})
        ph.append({"phase": "boost_go", "keys": ["a"], "seconds": 0.6})
    ph.append({"phase": "tap", "keys": ["a", steer], "seconds": tap})
    if pulses is None:
        ph.append({"phase": "run", "keys": ["a"], "seconds": 10.0})
    else:
        on, off = pulses
        for k in range(int(12.0 / (on + off))):
            ph += [{"phase": f"on{k}", "keys": ["a"], "seconds": on}, {"phase": f"off{k}", "keys": [], "seconds": off}]
    return ph + [{"phase": "release", "keys": [], "seconds": 1.0}]


def reverse(side, tap):
    steer = "Left" if side == "L" else "Right"
    return [rest(), {"phase": "rev", "keys": ["s"], "seconds": 1.0}, {"phase": "tap", "keys": ["s", steer], "seconds": tap},
            {"phase": "run", "keys": ["s"], "seconds": 12.0}, {"phase": "release", "keys": [], "seconds": 1.0}]


def build():
    plans = {}
    for tap, sp in ((0.2, "s7"), (0.42, "s7"), (0.8, "s7"), (1.3, "s7"), (0.42, "s5.5"), (0.8, "s3.5"), (0.8, "s1.5"), (1.3, "s5.5")):
        plans[f"ev-L-{tap}-{sp}"] = approach("L", tap, sp)
    for tap, sp in ((0.3, "s7"), (0.8, "s7"), (1.3, "s7"), (0.8, "s5.5"), (0.42, "s3.5")):
        plans[f"ev-R-{tap}-{sp}"] = approach("R", tap, sp)
    for side, tap in (("L", 0.45), ("R", 0.45), ("L", 0.9), ("R", 0.2)):
        plans[f"ev-rev-{side}-{tap}"] = reverse(side, tap)
    for tap in (0.42, 0.8):
        plans[f"ev-boost-L-{tap}"] = approach("L", tap, "s7", mushroom=True)
    plans["ev-drift-wall-L"] = [rest(), {"phase": "go", "keys": ["a"], "seconds": 2.5}, {"phase": "entry", "keys": ["a", "Left", "h"], "seconds": 0.5},
                                {"phase": "in", "keys": ["a", "Left", "h"], "seconds": 6.0}, {"phase": "release", "keys": ["a"], "seconds": 2.0},
                                {"phase": "end", "keys": [], "seconds": 1.0}]
    plans["ev-drift-wall-R"] = [rest(), {"phase": "go", "keys": ["a"], "seconds": 2.5}, {"phase": "entry", "keys": ["a", "Right", "h"], "seconds": 0.5},
                                {"phase": "in", "keys": ["a", "Right", "h"], "seconds": 6.0}, {"phase": "release", "keys": ["a"], "seconds": 2.0},
                                {"phase": "end", "keys": [], "seconds": 1.0}]
    return plans


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "wall-eval-v1.json"
    plans = build()
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print(len(plans), "plans,", round(sum(sum(p["seconds"] for p in v) for v in plans.values()) / 60, 1), "minutes, written to", out)
