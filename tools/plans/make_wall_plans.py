#!/usr/bin/env python3
"""Generate the dev wall plans of TODO item 42 (written to tools/plans/wall-v1.json). Training data when recorded.

Every plan starts at the grid (z 60, speed 0, heading -z), one restart per run. The approach angle comes from the length of a steering tap
toward a wall of the straight (measured so far, Left tap -> angle from the wall normal at the hit: 0.15 s 79, 0.3 s 73.5, 0.55 s 61,
1.0 s 39 degrees, the wall-v2 and wall-v3 sessions; 1.6 s and 2.2 s are extrapolations and are meant to reach 20 and 5 degrees).
The speed class sets how long the throttle is held before the tap and whether it is released after it. The low speed classes are throttle pulses after the tap
(first calibration run: coasting after the tap leaves the kart short of the wall); their lengths are guesses corrected by the `cal-*` runs. Each condition is run twice (suffix a, b).

Groups: ang-L-<tap>-<speed>-<a|b> (left wall), ang-R-... (right wall, mirror check), rev-<L|R>-<tap>-<a|b> (reverse hits with the brake held),
hold-into (steer into the wall after the tap), hold-away (steer away), scrape (steer into the wall, throttle held), drift-wall (a hop and drift toward the wall).
"""

import json
from pathlib import Path

# Speed classes: throttle pattern after the tap, (on, off) seconds repeated for 12 s; None = held. Coasting after a tap cannot work (the speed
# falls to 0.3 in 3 s and the kart never reaches the wall), so the low classes are throttle pulses. The pulse lengths are FIRST GUESSES, corrected by
# the calibration runs (cal-*) before the grid is recorded.
SPEEDS = {"s7": None, "s4.5": (0.6, 0.2), "s2": (0.2, 0.5)}
TAPS_FULL = [0.15, 0.3, 0.55, 1.0, 1.6]
TAPS_LOW = [0.3, 0.55, 1.0]
TAPS_MIRROR = [0.15, 0.55, 1.0]
TAPS_REV = [0.15, 0.3, 0.6]


def rest():
    return {"phase": "rest", "keys": [], "seconds": 1.0}


def approach(side, tap, speed):
    steer = "Left" if side == "L" else "Right"
    cut = SPEEDS[speed]
    ph = [rest()]
    if cut is None:
        ph += [{"phase": "go", "keys": ["a"], "seconds": 1.0}, {"phase": "tap", "keys": ["a", steer], "seconds": tap},
               {"phase": "run", "keys": ["a"], "seconds": 10.0}]
    else:
        on, off = cut
        ph += [{"phase": "go", "keys": ["a"], "seconds": 1.0}, {"phase": "tap", "keys": ["a", steer], "seconds": tap}]
        for k in range(int(12.0 / (on + off))):
            ph += [{"phase": f"on{k}", "keys": ["a"], "seconds": on}, {"phase": f"off{k}", "keys": [], "seconds": off}]
    return ph + [{"phase": "release", "keys": [], "seconds": 1.0}]


def reverse(side, tap):
    steer = "Left" if side == "L" else "Right"
    return [rest(), {"phase": "rev", "keys": ["s"], "seconds": 1.0}, {"phase": "tap", "keys": ["s", steer], "seconds": tap},
            {"phase": "run", "keys": ["s"], "seconds": 12.0}, {"phase": "release", "keys": [], "seconds": 1.0}]


def build():
    plans = {}
    for tap in (0.55,):  # calibration: speed at the hit for the two pulse patterns
        for sp in ("s4.5", "s2"):
            plans[f"cal-L-{tap}-{sp}-a"] = approach("L", tap, sp)
    for sp, taps in (("s7", TAPS_FULL), ("s4.5", TAPS_LOW), ("s2", TAPS_LOW)):
        for tap in taps:
            for rep in "ab":
                plans[f"ang-L-{tap}-{sp}-{rep}"] = approach("L", tap, sp)
    for tap in TAPS_MIRROR:
        for rep in "ab":
            plans[f"ang-R-{tap}-s7-{rep}"] = approach("R", tap, "s7")
    for side in "LR":
        for tap in TAPS_REV:
            for rep in "ab":
                plans[f"rev-{side}-{tap}-{rep}"] = reverse(side, tap)
    for name, key in (("hold-into", "Left"), ("hold-away", "Right")):
        for rep in "ab":
            plans[f"{name}-{rep}"] = [rest(), {"phase": "go", "keys": ["a"], "seconds": 1.0},
                                      {"phase": "tap", "keys": ["a", "Left"], "seconds": 0.3},
                                      {"phase": name, "keys": ["a", key], "seconds": 8.0},
                                      {"phase": "release", "keys": [], "seconds": 1.0}]
    for rep in "ab":  # one drift into the wall (the charge counter reset, item 29)
        plans[f"drift-wall-{rep}"] = [rest(), {"phase": "go", "keys": ["a"], "seconds": 2.5},
                                      {"phase": "entry", "keys": ["a", "Left", "h"], "seconds": 0.5},
                                      {"phase": "in", "keys": ["a", "Left", "h"], "seconds": 6.0},
                                      {"phase": "release", "keys": ["a"], "seconds": 2.0}, {"phase": "end", "keys": [], "seconds": 1.0}]
    return plans


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "wall-v1.json"
    plans = build()
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print(len(plans), "plans,", round(sum(sum(p["seconds"] for p in v) for v in plans.values()) / 60, 1), "minutes of plan time, written to", out)
