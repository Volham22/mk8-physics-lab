#!/usr/bin/env python3
"""Generate the steady-drift plans of TODO item 17.5 (written to drift-steady-v1.json and its split file).

Every condition is: throttle to a speed, then `h` pressed together with the stick toward the
drift direction (a full-deflection entry that the 17.4 entry rule says always drifts), kept for
0.35 s (the entry window closes at the landing, about 0.26 s), then the test stick for the rest of
the hold, then a release, a closed-loop realignment and a recovery. Two conditions per run, the
first Left and the second Right (a Left drift pulls the kart toward the left wall, so the mirror
returns it to the road; 17.4 showed that the mirror is symmetric).

Test stick during the drift (relative to the drift direction):
  in        keep the stick toward the drift (full)
  neutral   release the stick, keep `h`
  out       full stick away from the drift
  halfin    stick toward the drift with the `d` modifier (half deflection, confirmed in 17.2)
  halfout   stick away with `d`

Speeds: A is the speed limit (4.4 s of throttle, about 7.2 at the press), B a lower speed (1.6 s of
throttle, about 4.5 expected; the speed at the press is measured and is the covariate that counts).

Split (fixed here, before any recording): the FIT set is every Left (first) condition and the HELD-OUT
set is every Right (second) condition of the same plans. That tests the law's mirror symmetry as well
as its fit; the second condition of a run starts from a different speed and position, which is also
a held-out change. The model fitted on the first set is frozen and committed before it is scored on
the second.

Plans uA..uE are speed A for in, neutral, out, halfin, halfout; uF..uH are speed B for in, neutral,
out; uI repeats the 17.4 entry edge (the stick pressed 0.3 s after `h`) cleanly at speed A.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402

ENTRY_S = 0.35
TEST_S = {"in": 0.95, "neutral": 1.35, "out": 1.35, "halfin": 1.3, "halfout": 1.35}
RECOVER_S = 1.6


def ph(name, keys, seconds):
    return {"phase": name, "keys": keys, "seconds": round(seconds, 2)}


def align(name):
    return {"phase": name, "align": {"base": ["a"], "direction": "forward", "tolerance_deg": 2.0, "max_seconds": 0.8}}


def runup():
    return [ph("rest", [], 0.8), ph("reverse_runup", ["s"], 9.5), ph("reverse_coast", [], 4.0), ph("pre_pull", [], 0.8)]


def test_keys(test, direction):
    away = "Right" if direction == "Left" else "Left"
    return {
        "in": ["a", direction, "h"],
        "neutral": ["a", "h"],
        "out": ["a", away, "h"],
        "halfin": ["a", direction, "h", "d"],
        "halfout": ["a", away, "h", "d"],
    }[test]


def condition(tag, direction, test, recover=RECOVER_S):
    return [
        ph(f"{tag}_entry", ["a", direction, "h"], ENTRY_S),
        ph(f"{tag}_{test}", test_keys(test, direction), TEST_S[test]),
        ph(f"{tag}_rel", ["a"], 0.3),
        align(f"{tag}_align"),
        ph(f"{tag}_recover", ["a"], recover),
    ]


def run(throttle_s, test):
    out = runup() + [ph("throttle", ["a"], throttle_s)]
    out += condition("L", "Left", test) + condition("R", "Right", test, recover=0.5)
    return out + [ph("end", ["s"], 2.0)]


def edge_run(delay):
    """The 17.4 window edge at speed A: the stick pressed `delay` s after `h` (first Left, then Right)."""
    out = runup() + [ph("throttle", ["a"], 4.4)]
    for direction in ("Left", "Right"):
        t = direction[0]
        out += [
            ph(f"{t}_h", ["a", "h"], delay),
            ph(f"{t}_stick", ["a", "h", direction], 0.8),
            ph(f"{t}_rel", ["a"], 0.3),
            align(f"{t}_align"),
            ph(f"{t}_recover", ["a"], RECOVER_S if t == "L" else 0.5),
        ]
    return out + [ph("end", ["s"], 2.0)]


plans = {
    "uA": run(4.4, "in"),
    "uB": run(4.4, "neutral"),
    "uC": run(4.4, "out"),
    "uD": run(4.4, "halfin"),
    "uE": run(4.4, "halfout"),
    "uF": run(1.6, "in"),
    "uG": run(1.6, "neutral"),
    "uH": run(1.6, "out"),
    "uI": edge_run(0.3),
}
split = {
    "fit": {name: ["L"] for name in plans},
    "heldout": {name: ["R"] for name in plans},
    "note": "fit = the first (Left) condition of every plan, held_out = the second (Right). Frozen before recording.",
}

for name, phases in plans.items():
    steering_plan.validate(phases)

if __name__ == "__main__":
    here = Path(__file__).parent
    (here / "drift-steady-v1.json").write_text(json.dumps(plans, indent=1) + "\n")
    (here / "drift-steady-v1.split.json").write_text(json.dumps(split, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", p.get("align", {}).get("max_seconds", 0)) for p in v), 1) for k, v in plans.items()})
