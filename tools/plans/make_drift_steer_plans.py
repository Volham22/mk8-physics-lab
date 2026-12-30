#!/usr/bin/env python3
"""Generate plans that steer during a release boost, and hold the stick against a drift (written to drift-steer-v1.json).

Why: every clean boosted release recorded so far has a neutral stick for about its first 30 updates, and the longest
recorded hold of the stick against a drift is 83 updates. Write and commit these BEFORE the session exists. The model to
score is v4 (`models/mk8dx-4.0.0-drift.v4.json`), frozen before this file was committed.

Stage 1, the route of `fE` (Right: in 0.35 s, neutral 0.5 s, in 0.6 s), then from the release:
  qA  neutral (control)
  qB  Left, against the drift, 0.8 s
  qC  Right, with the drift, 0.8 s
  qD  neutral 0.25 s, then Left 0.6 s
No stage (Right: in 0.35 s, neutral 0.9 s), so no boost:
  qE  Left 0.8 s
Stage 2, the route of `nA`:
  qF  neutral (control)
  qG  Left 0.7 s
Stage 1, mirrored, the approach of `gK`:
  qH  Left drift, then Right 0.6 s
The stick against the drift for 2.6 s (156 updates) after the 0.35 s entry:
  qI  Right drift
  qJ  Left drift
A Mushroom instead of a drift boost:
  qK  Mushroom, then Right 0.5 s

Room: each route was run through model v4 over the course mesh from a recorded press state, and 100 units earlier and later.
Clear updates after the release, at the recorded place: qA to qD at least 49, qE 72, qF 46, qG 40, qH 31. A press 100
units early brings qA to qD to a boost panel after 34, and puts qF and qG on grass in the drift: repeat such a run.
qI and qJ stay clear for the whole hold. Record the 2 KB memory block with every run.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402
from make_drift_eval4_plans import A, L, R, h, plan  # noqa: E402

STAGE1 = [(A, 1.6), (h(R), 0.35), (h(A), 0.5), (h(R), 0.6)]
STAGE2 = [(A, 1.2), (L, 0.3), (A, 0.4), (h(R), 2.15)]
plans = {
    "qA": plan(*STAGE1, after_s=1.2),
    "qB": plan(*STAGE1, (L, 0.8), after_s=0.4),
    "qC": plan(*STAGE1, (R, 0.8), after_s=0.4),
    "qD": plan(*STAGE1, (A, 0.25), (L, 0.6), after_s=0.35),
    "qE": plan((A, 1.6), (h(R), 0.35), (h(A), 0.9), (L, 0.8), after_s=0.4),
    "qF": plan(*STAGE2, after_s=1.0),
    "qG": plan(*STAGE2, (L, 0.7), after_s=0.3),
    "qH": plan((A, 3.4), (h(L), 0.35), (h(A), 0.4), (h(L), 0.6), (R, 0.6), after_s=0.4),
    "qI": plan((A, 2.5), (h(R), 0.35), (h(L), 2.6), after_s=0.5),
    "qJ": plan((A, 2.5), (h(L), 0.35), (h(R), 2.6), after_s=0.5),
    "qK": plan((A, 1.6), (["a", "q"], 0.15), (R, 0.5), after_s=0.5),
}

for phases in plans.values():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-steer-v1.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
