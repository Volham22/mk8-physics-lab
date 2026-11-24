#!/usr/bin/env python3
"""Generate the grass plans (written to surface-v1.json).

Item 11 (surface signal and traction). The Stadium straight has grass on both sides. A plan drives
onto the grass with one steering pulse, coasts to a stop there, and then repeats on the grass the
same input tests the road laws were measured with: throttle from rest and from speed, coast,
brake, reverse, both keys, brake from forward speed and steering taps. The road captures are the
control; nothing here is a road run.

gdev   drives onto the grass on the right (x increasing); development plan.
geval  drives onto the grass on the left (x decreasing) with different lengths and order;
       its capture is not to be looked at until the surface model is frozen and committed.

In both, the entry pulse turns the kart about 12 degrees, so it crosses the road edge after about
one second and stays on the infield.
"""

import json
from pathlib import Path


def ph(name, keys, seconds):
    return {"phase": name, "keys": keys, "seconds": round(seconds, 2)}


def gdev():
    return [
        ph("rest", [], 0.8),
        ph("road_throttle", ["a"], 1.5),
        ph("entry_pulse", ["a", "Right"], 0.22),
        ph("entry_throttle", ["a"], 1.9),
        ph("entry_coast", [], 2.6),
        ph("rest_on_grass", [], 0.8),
        ph("g_throttle_from_rest", ["a"], 3.2),
        ph("g_coast", [], 2.2),
        ph("g_reverse", ["s"], 2.4),
        ph("g_reverse_coast", [], 1.2),
        ph("g_reverse2", ["s"], 1.5),
        ph("g_both_in_reverse", ["a", "s"], 0.8),
        ph("g_rest2", [], 1.0),
        ph("g_throttle2", ["a"], 1.5),
        ph("g_brake_forward", ["s"], 1.5),
        ph("g_rest3", [], 0.8),
        ph("g_throttle3", ["a"], 1.2),
        ph("g_tap_left_200", ["a", "Left"], 0.2),
        ph("g_run1", ["a"], 0.9),
        ph("g_tap_right_300", ["a", "Right"], 0.3),
        ph("g_run2", ["a"], 1.0),
        ph("g_final_coast", [], 2.0),
    ]


def geval():
    return [
        ph("rest", [], 0.8),
        ph("road_throttle", ["a"], 1.4),
        ph("entry_pulse", ["a", "Left"], 0.24),
        ph("entry_throttle", ["a"], 1.7),
        ph("entry_coast", [], 2.8),
        ph("rest_on_grass", [], 0.8),
        ph("g_throttle2", ["a"], 1.3),
        ph("g_brake_forward", ["s"], 1.7),
        ph("g_rest", [], 0.8),
        ph("g_reverse", ["s"], 2.0),
        ph("g_both_in_reverse", ["a", "s"], 1.0),
        ph("g_reverse_coast", [], 1.4),
        ph("g_rest2", [], 0.8),
        ph("g_throttle_from_rest", ["a"], 2.9),
        ph("g_coast", [], 2.4),
        ph("g_rest3", [], 0.6),
        ph("g_throttle3", ["a"], 1.1),
        ph("g_tap_right_150", ["a", "Right"], 0.15),
        ph("g_run1", ["a"], 1.0),
        ph("g_tap_left_250", ["a", "Left"], 0.25),
        ph("g_run2", ["a"], 1.0),
        ph("g_final_coast", [], 2.0),
    ]


plans = {"gdev": gdev(), "geval": geval()}
for name, phases in plans.items():
    print(name, len(phases), "phases,", round(sum(p["seconds"] for p in phases), 1), "s")
Path(__file__).with_name("surface-v1.json").write_text(json.dumps(plans, indent=1) + "\n")
