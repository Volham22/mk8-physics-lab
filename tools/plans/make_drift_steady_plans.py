#!/usr/bin/env python3
"""Generate the steady-drift plans of TODO item 17.5 (written to drift-steady-v1.json and its split file).

Every run holds one condition: throttle to a speed, then `h` pressed together with the stick toward the
drift direction (a full-deflection entry that the 17.4 entry rule says always drifts), kept for
0.35 s (the entry window closes at the landing, about 0.26 s), then the test stick for the rest of
the hold, then a release and a brake.

Test stick during the drift (relative to the drift direction):
  in        keep the stick toward the drift (full)
  neutral   release the stick, keep `h`
  out       full stick away from the drift
  halfin    stick toward the drift with the `d` modifier (half deflection, confirmed in 17.2)
  halfout   stick away with `d`

Speeds: A is the speed limit (4.4 s of throttle, about 7.2 at the press), B a lower speed (1.6 s of
throttle, about 4.5 expected; the speed at the press is measured and is the covariate that counts).

Split (fixed here, before any recording): the FIT set is the Left drifts and the HELD-OUT set the Right
drifts of the same conditions. That tests the law's mirror symmetry as well as its fit. The model fitted on
the first set is frozen and committed before it is scored on the second.

Plans uA..uE are Left drifts at speed A for in, neutral, out, halfin, halfout; uF..uH are Left drifts at speed B for in,
neutral, out; vA..vH are the same conditions with Right drifts (the held-out set); eL and eR repeat the 17.4 entry edge
(the stick pressed 0.3 s after `h`) cleanly at speed A. One condition per run (see `single`).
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


def single(throttle_s, test, direction):
    """One condition per run. The first version chained a Left and a Right condition in one run and the second
    started at the wall (x = 9, speed 0.6): a realignment fixes the heading, not the position."""
    tag = direction[0]
    return (
        runup()
        + [ph("throttle", ["a"], throttle_s)]
        + [
            ph(f"{tag}_entry", ["a", direction, "h"], ENTRY_S),
            ph(f"{tag}_{test}", test_keys(test, direction), TEST_S[test]),
            ph(f"{tag}_rel", ["a"], 0.3),
            ph("end", ["s"], 2.0),
        ]
    )


def edge_run(delay, direction):
    """The 17.4 window edge at speed A: the stick pressed `delay` s after `h`."""
    t = direction[0]
    return (
        runup()
        + [ph("throttle", ["a"], 4.4)]
        + [ph(f"{t}_h", ["a", "h"], delay), ph(f"{t}_stick", ["a", "h", direction], 0.8), ph(f"{t}_rel", ["a"], 0.3), ph("end", ["s"], 2.0)]
    )


TESTS_A = ["in", "neutral", "out", "halfin", "halfout"]
TESTS_B = ["in", "neutral", "out"]
plans = {}
split = {"fit": [], "heldout": [], "other": []}
# Fit set: Left drifts, names uA..uH (uA was recorded as the first condition of the two-condition version of this plan).
for name, (speed, test) in zip("ABCDEFGH", [(4.4, t) for t in TESTS_A] + [(1.6, t) for t in TESTS_B], strict=True):
    plans[f"u{name}"] = single(speed, test, "Left")
    split["fit"].append(f"u{name}")
# Held-out set: the same conditions with Right drifts, names vA..vH.
for name, (speed, test) in zip("ABCDEFGH", [(4.4, t) for t in TESTS_A] + [(1.6, t) for t in TESTS_B], strict=True):
    plans[f"v{name}"] = single(speed, test, "Right")
    split["heldout"].append(f"v{name}")
plans["eL"] = edge_run(0.3, "Left")
plans["eR"] = edge_run(0.3, "Right")
split["other"] = ["eL", "eR"]
split["conditions"] = {f"{k}{n}": {"speed": "A (throttle 4.4 s)" if i < 5 else "B (throttle 1.6 s)", "test_stick": (TESTS_A + TESTS_B)[i]} for k in "uv" for i, n in enumerate("ABCDEFGH")}
split["note"] = "fit = Left drifts (u*), held_out = the mirrored Right drifts (v*). Frozen before recording. uA was recorded as the first condition of the earlier two-condition plan; its second condition (x = 9, speed 0.6, at the wall) is discarded."

for name, phases in plans.items():
    steering_plan.validate(phases)

if __name__ == "__main__":
    here = Path(__file__).parent
    (here / "drift-steady-v1.json").write_text(json.dumps(plans, indent=1) + "\n")
    (here / "drift-steady-v1.split.json").write_text(json.dumps(split, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", p.get("align", {}).get("max_seconds", 0)) for p in v), 1) for k, v in plans.items()})
