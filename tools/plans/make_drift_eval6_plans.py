#!/usr/bin/env python3
"""Generate the fresh plans for the evaluation of drift model v6 (written to drift-eval-v6.json).

Written and committed BEFORE any of them is recorded, with the model (`models/mk8dx-4.0.0-drift.v6.json`) frozen in the
commit of item 66. Every capture up to `drift-v8` is training data.

`h` let go in the hop (item 69, code only so far). Expected: no drift, a fold at the landing with a hold of 18:
  sA sA2  Right, `h` for 0.10 and 0.13 s, the stick held on
  sB      Left, `h` for 0.10 s
A stick reversed in the hop (item 69, code only so far). Expected: the sign of the stick sum at the landing decides:
  sC      Left 0.05 s, then Right: a drift to the Right
  sC2     Right 0.05 s, then Left: a drift to the Left
  sD      Right 0.17 s, then Left 0.4 s (across the landing), then Right: a drift to the Right
A late stick:
  sE      neutral 0.1 s, then Right
A plain hop, then steering (item 70). Expected: keep 0.98 for 2 updates, then 0.005 less per update:
  sF      `h` for 0.3 s, then Right 0.6 s
  sG      `h` for 0.08 s, neutral 0.4 s, then Left 0.5 s
Grass (item 66):
  sH      a Left drift held onto grass. Expected: it ends at the 12th update on grass, without a boost
  sI      a Left hop at the edge of the grass, so that it lands on grass. The counter at the landing is an open question
  sK      a Left drift past stage 1, released just before the grass. Expected: the boost is held at half its cap
The automatic drift past its 96th update (item 67). Expected: the rotation stops at 0.012 rad per update:
  sJ      Left, 4 s
  sJ2     Right, 4 s
The speed law in an ordinary drift (item 68), a new order of sticks:
  sL      Right: in 0.6 s, neutral 0.3 s, in 0.6 s

Pass criteria, fixed now. Rules: `drift_rules_check.py` all four rules, median difference below 1e-5,
on this session alone. Free runs: the tolerances of `drift_perception.py` as they are, on
scenarios made with `drift_scenarios.py --surface`. The expected outcomes above are read from the stored state.

Routes: run through model v6 over the course mesh from the recorded start of `qA` (drift-v8).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402
from make_drift_eval4_plans import A, L, R, h, plan  # noqa: E402

plans = {
    "sA": plan((A, 1.7), (h(R), 0.10), (R, 0.6), after_s=1.0),
    "sA2": plan((A, 2.4), (h(R), 0.13), (R, 0.5), after_s=1.0),
    "sB": plan((A, 2.1), (h(L), 0.10), (L, 0.5), after_s=0.8),
    "sC": plan((A, 1.7), (h(L), 0.05), (h(R), 1.0), after_s=0.8),
    "sC2": plan((A, 2.3), (h(R), 0.05), (h(L), 0.65), after_s=0.8),
    "sD": plan((A, 2.0), (h(R), 0.17), (h(L), 0.4), (h(R), 0.5), after_s=0.8),
    "sE": plan((A, 1.8), (h(A), 0.1), (h(R), 0.9), after_s=0.8),
    "sF": plan((A, 2.2), (h(A), 0.3), (R, 0.6), after_s=1.0),
    "sG": plan((A, 2.2), (h(A), 0.08), (A, 0.4), (L, 0.5), after_s=0.5),
    "sH": plan((A, 2.3), (h(L), 2.2), after_s=0.5),
    "sI": plan((A, 2.2), (L, 0.6), (A, 0.33), (h(L), 1.2), after_s=0.5),
    "sJ": plan((A, 1.2), (L, 4.0), after_s=0.5),
    "sJ2": plan((A, 0.9), (R, 4.0), after_s=0.5),
    "sK": plan((A, 2.2), (h(L), 1.1), after_s=1.0),
    "sL": plan((A, 2.2), (h(R), 0.6), (h(A), 0.3), (h(R), 0.6), after_s=0.8),
}

for phases in plans.values():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-eval-v6.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
