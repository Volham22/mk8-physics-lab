#!/usr/bin/env python3
"""Generate the fresh drift evaluation plans of TODO item 17.9 (written to drift-eval-v1.json).

Written and committed BEFORE any of them is recorded, after the drift model v1 was frozen and committed (item 17.8).
None of these conditions was in the fit set (uA..uH) or in the 17.7 release runs. They mix what the model has only seen
one at a time. Every plan is one run from the grid: reverse run-up, throttle, `h` with the stick for the 0.35 s entry, the
segments below, the release (`h` and the stick up, throttle kept) and a brake. The stage-2 and stage-3 conditions of the
TODO cannot be covered: the Stadium plaza allows about 2.4 s of drift (17.6), so every plan stays inside stage 1.

  eA  Right at speed A: in 0.35 s (entry), neutral 0.5 s, in 0.5 s, out 0.45 s, release at 1.8 s (stage 1 reached, boost)
  eB  chained short drifts at speed A: Right 0.7 s, straight 0.4 s, Left 0.7 s, straight 0.4 s, Right 0.9 s
  eC  Left at 2.0 s of throttle (speed 4.7), in for 1.3 s, release (stage 1 boost)
  eD  Right at speed B (throttle 1.6 s): entry, half out 0.5 s, in 0.6 s, release at 1.5 s
  eE  Right at speed A: entry, out 1.0 s, in 0.6 s, release at 2.0 s
  eF  Right at speed A: entry, half in 0.5 s, half out 0.5 s, release at 1.6 s
  eG  Left at speed A: entry, in 0.4 s, neutral 0.4 s, release at 1.4 s (stage 1 reached at 1.07 s, boost)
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


def keys(test, direction):
    away = "Right" if direction == "Left" else "Left"
    return {
        "in": ["a", direction, "h"],
        "neutral": ["a", "h"],
        "out": ["a", away, "h"],
        "halfin": ["a", direction, "h", "d"],
        "halfout": ["a", away, "h", "d"],
    }[test]


def drift(direction, segments, throttle_s=2.5, tag="d"):
    """`segments` is a list of (test stick, seconds) after the entry."""
    out = runup() + [ph("throttle", ["a"], throttle_s), ph(f"{tag}_entry", ["a", direction, "h"], ENTRY_S)]
    for i, (test, seconds) in enumerate(segments):
        out.append(ph(f"{tag}_{i}_{test}", keys(test, direction), seconds))
    return out + [ph(f"{tag}_release", ["a"], 2.0), ph("end", ["s"], 2.0)]


def chained():
    out = runup() + [ph("throttle", ["a"], 2.5)]
    for i, (direction, hold) in enumerate((("Right", 0.7), ("Left", 0.7), ("Right", 0.9))):
        out += [ph(f"c{i}_entry", ["a", direction, "h"], ENTRY_S), ph(f"c{i}_in", keys("in", direction), hold - ENTRY_S), ph(f"c{i}_rel", ["a"], 0.4)]
    return out + [ph("end_coast", ["a"], 1.0), ph("end", ["s"], 2.0)]


plans = {
    "eA": drift("Right", [("neutral", 0.5), ("in", 0.5), ("out", 0.45)]),
    "eB": chained(),
    "eC": drift("Left", [("in", 0.95)], throttle_s=2.0),
    "eD": drift("Right", [("halfout", 0.5), ("in", 0.65)], throttle_s=1.6),
    "eE": drift("Right", [("out", 1.0), ("in", 0.65)]),
    "eF": drift("Right", [("halfin", 0.5), ("halfout", 0.75)]),
    "eG": drift("Left", [("in", 0.4), ("neutral", 0.65)]),
}

for name, phases in plans.items():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-eval-v1.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
