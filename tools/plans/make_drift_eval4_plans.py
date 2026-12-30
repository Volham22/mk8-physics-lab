#!/usr/bin/env python3
"""Generate the fresh plans for the evaluation of drift model v3 (written to drift-eval-v4.json).

Written and committed BEFORE any of them is recorded, with the model frozen in the commit of item 57. Every capture up to
`drift-v6` is training data. They test what v3 added; `g*` tested the rest for v2.

Boost stages (item 54):
  nA      Right, stage 2 on a route without the drop in the road at z = 790, in 2.15 s
  nB      Right, stage 2 with a neutral stick for 0.2 s after 1.6 s (a new order of sticks)
  nC nC2  the route of `lA`, stage 3. The conditions were looked at: they repeat the one run behind the 159 updates
Letting go of the throttle in a drift, with the throttle back 0.5 s later:
  nD      Right, neutral stick, after 0.9 s (no stage)
  nE      Right, in, after 1.3 s (past stage 1)
The lowest drift speed:
  nF      Left after 1.2 s of throttle: the model lands below 3.912 and starts no drift
  nG      Right after 1.6 s of throttle: the model lands just above it and drifts
The automatic drift (item 57), without `h` at first:
  nH      Right, 1.4 s
  nI      Left, half stick 0.5 s, then full 1.1 s
  nJ      Left, 1.0 s, then `h` with the same stick for 0.6 s
  nK      Right, 1.0 s, then `h` with the other stick for 0.8 s
An ordinary drift:
  nL      Left at 2.5 s of throttle: neutral 0.4 s, in 0.8 s (past stage 1)

Record the 2 KB memory block with every run. Score `h` drifts with drift_scenarios.py --cut-grass and drift_perception.py, and
runs without `h` with heldout_scenarios.py. Windows end at the first grass, wall or boost panel; the drop at z = 790 counts as an
event too, because the model has no height.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402
from make_drift_eval_plans import ph, runup  # noqa: E402

A, L, R = ["a"], ["a", "Left"], ["a", "Right"]


def plan(*phases, after_s=1.8):
    out = [*runup(), *(ph(f"n{i}", keys, seconds) for i, (keys, seconds) in enumerate(phases))]
    return [*out, ph("n_release", A, after_s), ph("end", ["s"], 1.5)]


def h(keys):
    return [*keys, "h"]


STAGE3 = [(A, 1.8), (R, 0.5), (A, 0.9), (L, 0.5), (A, 0.5), (h(L), 3.08)]
plans = {
    "nA": plan((A, 1.2), (L, 0.3), (A, 0.4), (h(R), 2.15)),
    "nB": plan((A, 1.2), (L, 0.3), (A, 0.4), (h(R), 1.6), (h(A), 0.2), (h(R), 0.45)),
    "nC": plan(*STAGE3, after_s=3.0),
    "nC2": plan(*STAGE3, after_s=3.0),
    "nD": plan((A, 2.2), (h(R), 0.35), (h(A), 0.55), (["h"], 0.5)),
    "nE": plan((A, 1.7), (h(R), 1.3), (["Right", "h"], 0.5)),
    "nF": plan((A, 1.2), (h(L), 0.9)),
    "nG": plan((A, 1.6), (h(R), 1.0)),
    "nH": plan((A, 2.0), (R, 1.4)),
    "nI": plan((A, 1.5), ([*L, "d"], 0.5), (L, 1.1)),
    "nJ": plan((A, 1.6), (L, 1.0), (h(L), 0.6)),
    "nK": plan((A, 1.8), (R, 1.0), (h(L), 0.8)),
    "nL": plan((A, 2.5), (h(L), 0.35), (h(A), 0.4), (h(L), 0.8)),
}

for phases in plans.values():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-eval-v4.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
