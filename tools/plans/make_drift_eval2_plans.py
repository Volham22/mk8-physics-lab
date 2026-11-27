#!/usr/bin/env python3
"""Generate the fresh drift plans of TODO items 23 to 25 (written to drift-eval-v2.json).

Written and committed BEFORE any of them is recorded, after the drift model of items 23 and 24 (path law with a slip target
per stick, yaw jump on stick changes, release template and persistence) was frozen and committed. The e* windows, the u* and
v* runs were all looked at while that model was built (e* for the structure, v* as checks), so none of them can evaluate it.
These plans differ from every earlier one: one stick change after the entry per run unless stated, in both directions (the
earlier data has mostly falling changes), each run at a stick pair not recorded before, plus a chained pair with a short
gap (a press during the release) and ordinary steering right after a release. Left drifts stay under 1.6 s (the plaza
obstacle at about 1.5 s, 17.9), Right drifts under 2.4 s. Stage 2 and 3 are not covered (item 26 needs a larger place).

  fA  Left at speed A:  entry, half out 0.45 s, in 0.7 s, release                       (rise of 1.5)
  fB  Right at speed A: entry, neutral 0.5 s, half out 0.5 s, release                    (small falls, release at half out)
  fC  Left at speed A:  entry, out 0.6 s, half in 0.6 s, release                         (rise of 1.5)
  fD  Right at speed A: entry, half in 0.5 s, neutral 0.5 s, out 0.5 s, release           (three small steps)
  fE  Right at speed B (throttle 1.6 s): entry, neutral 0.5 s, in 0.6 s, release         (rise of 1, low speed)
  fF  Left at speed A:  entry, out 0.9 s, release                                        (release after the outward stick)
  fG  Left 0.9 s, gap 0.15 s, Right 0.9 s at speed A                                     (a press during the release)
  fH  Right at speed A: entry, in 0.65 s, release, then Left 0.5 s ordinary steering     (steering after a release)
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402
from make_drift_eval_plans import ENTRY_S, drift, keys, ph, runup  # noqa: E402

plans = {
    "fA": drift("Left", [("halfout", 0.45), ("in", 0.7)], tag="f"),
    "fB": drift("Right", [("neutral", 0.5), ("halfout", 0.5)], tag="f"),
    "fC": drift("Left", [("out", 0.6), ("halfin", 0.6)], tag="f"),
    "fD": drift("Right", [("halfin", 0.5), ("neutral", 0.5), ("out", 0.5)], tag="f"),
    "fE": drift("Right", [("neutral", 0.5), ("in", 0.6)], throttle_s=1.6, tag="f"),
    "fF": drift("Left", [("out", 0.9)], tag="f"),
}
chain = runup() + [ph("throttle", ["a"], 2.5)]
for i, (direction, hold) in enumerate((("Left", 0.9), ("Right", 0.9))):
    chain += [ph(f"g{i}_entry", ["a", direction, "h"], ENTRY_S), ph(f"g{i}_in", keys("in", direction), hold - ENTRY_S)]
    chain += [ph(f"g{i}_gap", ["a"], 0.15)] if i == 0 else []
plans["fG"] = chain + [ph("g_release", ["a"], 1.0), ph("end", ["s"], 2.0)]
plans["fH"] = (
    runup()
    + [ph("throttle", ["a"], 2.5), ph("h_entry", ["a", "Right", "h"], ENTRY_S), ph("h_in", keys("in", "Right"), 0.65)]
    + [ph("h_release", ["a"], 0.2), ph("h_steer", ["a", "Left"], 0.5), ph("h_end", ["a"], 1.0), ph("end", ["s"], 2.0)]
)

for name, phases in plans.items():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-eval-v2.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
