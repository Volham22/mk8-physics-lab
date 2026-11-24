#!/usr/bin/env python3
"""Generate the Mushroom plans (written to boost-v1.json).

Item 12 (boosts). The item key is `q`. A time trial starts with three Mushrooms and a restart gives
three again. Each plan first reverses to about z = 1500 for a long runway (the Stadium straight
then offers about 3,400 units), stops, and drives forward with one planned use of the item.

dev plans (fitting):
  bA  Mushroom at about speed 4 (1.0 s of throttle)
  bB  Mushroom at about speed 6.5 (3.0 s of throttle)
  bC  Mushroom together with the first throttle, from rest
  bD  two Mushrooms 1.2 s apart (stacking while the first is active)
eval plans (not opened until the model is frozen and committed):
  bE1  Mushroom at about speed 2.3 (0.5 s of throttle), a speed no dev plan used
  bE2  Mushroom at the limit (4.4 s of throttle), a speed no dev plan used
"""

import json
from pathlib import Path


def ph(name, keys, seconds):
    return {"phase": name, "keys": keys, "seconds": round(seconds, 2)}


def runup():
    return [
        ph("rest", [], 0.8),
        ph("reverse_runup", ["s"], 8.5),
        ph("reverse_coast", [], 4.0),
        ph("pre_pull", [], 0.8),
    ]


def plan(throttle_before, after, second=None):
    out = runup()
    if throttle_before > 0:
        out.append(ph("throttle_before", ["a"], throttle_before))
    out.append(ph("mushroom", ["a", "q"], 0.16))
    if second is None:
        out.append(ph("after", ["a"], after))
    else:
        out += [ph("between", ["a"], second), ph("mushroom2", ["a", "q"], 0.16), ph("after", ["a"], after)]
    out += [ph("coast", [], 1.5)]
    return out


# The boost lasts about 1.7 s (bA, recorded with 5.0 s after the item), so the later plans stop earlier
# and stay clear of the coin row from about z = -1200.
plans = {
    "bA": plan(1.0, 5.0),
    "bB": plan(3.0, 3.6),
    "bC": plan(0.0, 3.6),
    "bD": plan(1.0, 3.6, second=1.2),
    "bE1": plan(0.5, 3.6),
    "bE2": plan(4.4, 2.4),
}
for name, phases in plans.items():
    print(name, len(phases), "phases,", round(sum(p["seconds"] for p in phases), 1), "s")
Path(__file__).with_name("boost-v1.json").write_text(json.dumps(plans, indent=1) + "\n")
