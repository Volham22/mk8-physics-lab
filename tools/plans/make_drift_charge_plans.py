#!/usr/bin/env python3
"""Generate the charge and mini-turbo plans of TODO items 17.6 and 17.7 (written to drift-charge-v1.json).

One drift per run (the race restarts in between). A run is: reverse run-up, throttle to about 4.7
(2.5 s, enough speed for a clean entry; the steady drift does not depend on it, 17.5), a closed-loop
steer to a heading offset (so that a long drift curves back across the road instead of into the wall:
a Left drift turns the path by +0.3 degrees per update with the stick outward, so the kart starts
pointing about 30 degrees toward the right wall), `h` with the stick toward the drift for the 0.35 s
entry, the test stick until the release, then the release: `h` and the stick up at the same time with the
throttle kept, for the boost, then a brake. Charge stages (17.6) are read from the video and from a block
of the kart's physics object; the boost (17.7) from the speed after the release.

  cS  scouting, outward stick, held 4.5 s
Other plans are written after the scouting, from the stage times it shows.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402

ENTRY_S = 0.35


def ph(name, keys, seconds):
    return {"phase": name, "keys": keys, "seconds": round(seconds, 2)}


def runup():
    return [ph("rest", [], 0.8), ph("reverse_runup", ["s"], 9.5), ph("reverse_coast", [], 4.0), ph("pre_pull", [], 0.8)]


def aim(offset_deg, max_s=1.2):
    return {"phase": "aim", "align": {"base": ["a"], "direction": "forward", "tolerance_deg": 2.0, "max_seconds": max_s, "offset_deg": offset_deg}}


def test_keys(test, direction="Left"):
    away = "Right" if direction == "Left" else "Left"
    return {"in": ["a", direction, "h"], "neutral": ["a", "h"], "out": ["a", away, "h"], "halfin": ["a", direction, "h", "d"], "halfout": ["a", away, "h", "d"]}[test]


def charge_run(test, hold_s, offset_deg=-30.0, direction="Left", after_s=2.0, throttle_s=2.5):
    """`hold_s` is the time from the `h` press to the release (the entry included)."""
    offset = offset_deg if direction == "Left" else -offset_deg
    return (
        runup()
        + [ph("throttle", ["a"], throttle_s), aim(offset)]
        + [ph("entry", ["a", direction, "h"], ENTRY_S), ph(f"drift_{test}", test_keys(test, direction), hold_s - ENTRY_S)]
        + [ph("released", ["a"], after_s), ph("end", ["s"], 2.0)]
    )


plans = {"cS": charge_run("out", 4.5)}
# Scouting showed the start area is wide (x about -225 to 700): full inward circles fit there, so these run without an aim offset.
plans["cR1"] = charge_run("in", 2.4, offset_deg=0.0, direction="Right")  # hit the right wall at x = 697 after 1.5 s
plans["cL1"] = charge_run("in", 3.6, offset_deg=0.0, direction="Left")  # hit a wall at z = 1190: 2.5 s of throttle carried the kart too far forward
plans["cL2"] = charge_run("in", 3.6, offset_deg=0.0, direction="Left", throttle_s=1.3)

def circle_run(hold_s, side_offset_deg=60.0, travel_s=0.9, direction="Right", test="in", after_s=2.0):
    """Drive toward the far side of the plaza first so that a long inward drift fits (stage 3 needs about 3 s of
    inward drift, a circle of diameter 400 to 500 units): an aim at `side_offset_deg`, `travel_s` of throttle, an aim back to
    the road axis, then the drift."""
    return (
        runup()
        + [ph("throttle", ["a"], 1.2), aim(side_offset_deg, 1.4), ph("travel", ["a"], travel_s), aim(0.0, 1.4)]
        + [ph("entry", ["a", direction, "h"], ENTRY_S), ph(f"drift_{test}", test_keys(test, direction), hold_s - ENTRY_S)]
        + [ph("released", ["a"], after_s), ph("end", ["s"], 2.0)]
    )


plans["cT1"] = circle_run(3.6)  # too far left (x = -428 at the press)
plans["cT2"] = circle_run(3.6, 45.0, 0.5)  # still ended at the left wall with a slip of only -25: the realign left the kart too slow


def turned_run(hold_s, offset_deg=60.0, direction="Right", test="in", throttle_s=1.5, after_s=2.0):
    """Aim `offset_deg` toward the far wall and start the drift from there: the circle then reaches less far to the side."""
    return (
        runup()
        + [ph("throttle", ["a"], throttle_s), aim(offset_deg, 1.6)]
        + [ph("entry", ["a", direction, "h"], ENTRY_S), ph(f"drift_{test}", test_keys(test, direction), hold_s - ENTRY_S)]
        + [ph("released", ["a"], after_s), ph("end", ["s"], 2.0)]
    )


plans["cU1"] = turned_run(3.6)  # hit the left wall at x = -202
plans["cU2"] = turned_run(3.6, 40.0)  # ended at counter 285
plans["cL3"] = charge_run("in", 3.6, offset_deg=0.0, direction="Left", throttle_s=2.0)

# Release series (17.7): Right inward drifts from the grid side (cR1 lasted 2.4 s before the wall at x = 697), released at 0.8 s (before stage 1),
# 1.6 s (stage 1 reached at about 1.1 s) and 2.2 s (stage 2 reached at about 2.0 s).
for tag, hold in (("0", 0.8), ("1", 1.6), ("2", 2.2)):
    plans[f"mR{tag}"] = charge_run("in", hold, offset_deg=0.0, direction="Right", after_s=2.5)

# mR2 touched the right wall at the release: aim 15 degrees toward the left first and release a little earlier.
plans["mR3"] = charge_run("in", 2.1, offset_deg=-15.0, direction="Right", after_s=2.5)

# mR1 ran into the right wall 29 updates after the release: aim toward the left so that the boost has room.
plans["mR4"] = charge_run("in", 1.3, offset_deg=-40.0, direction="Right", after_s=2.5)
plans["mR5"] = charge_run("in", 1.3, offset_deg=-60.0, direction="Right", after_s=2.5)

# Rate runs: the 17.5 conditions (Left drifts at speed A and B, test sticks in, neutral, out, halfin, halfout) re-run with the block capture on.
import make_drift_steady_plans as steady  # noqa: E402

for name, (throttle, test) in zip("ABCDEFGH", [(4.4, t) for t in steady.TESTS_A] + [(1.6, t) for t in steady.TESTS_B], strict=True):
    plans[f"r{name}"] = steady.single(throttle, test, "Left")

for name, phases in plans.items():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-charge-v1.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", p.get("align", {}).get("max_seconds", 0)) for p in v), 1) for k, v in plans.items()})
