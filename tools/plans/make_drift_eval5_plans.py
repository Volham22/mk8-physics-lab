#!/usr/bin/env python3
"""Generate the plans for the evaluation of drift model v3 in a NEW session (written to drift-eval-v5.json).

Written and committed BEFORE the session exists; the model is the one frozen in 77b8c6c. The runs nA to nL were recorded in
`drift-v6`, the session v3 was fitted on, so they do not count as an independent evaluation (AGENTS.md). Every condition
here differs from all earlier plans in its order of sticks, its timing or its entry speed, except pM.

Drifts with `h`:
  pA  Right, stage 2: in 1.35 s, neutral 0.3 s, in 0.6 s
  pB  Right: in 0.35 s, out 0.3 s, in 0.6 s
  pC  Left, the throttle let go after 0.7 s
  pD  Right, the throttle let go in the hop, 0.1 s after the press (an ASSUMPTION of v3: it acts at the landing)
  pE  Left after 1.0 s of throttle: below the lowest drift speed, no drift
  pF  Left after 1.7 s of throttle: just above it
  pK  Right 0.7 s, gap 0.2 s, Right 0.6 s
The automatic drift, without `h` at first:
  pG  Left, 1.3 s
  pH  Right 1.1 s, then the other stick for 0.4 s
  pI  Right 0.5 s, neutral 0.2 s, Right 0.7 s (the stick sum decays in between)
  pL  Right 1.1 s, then `h` with the same stick for 0.7 s
A repeat, reported apart because its conditions were looked at:
  pM  the route of `oF`, stage 3

Export, windows and tolerances as for drift-eval-v4.json. Record the 2 KB memory block with every run.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402
from make_drift_eval4_plans import A, L, R, h, plan  # noqa: E402
from make_drift_stage3_repeat_plans import plans as repeats  # noqa: E402

plans = {
    "pA": plan((A, 1.2), (L, 0.3), (A, 0.4), (h(R), 1.35), (h(A), 0.3), (h(R), 0.6)),
    "pB": plan((A, 2.1), (h(R), 0.35), (h(L), 0.3), (h(R), 0.6)),
    "pC": plan((A, 1.8), (h(L), 0.7), (["Left", "h"], 0.5)),
    "pD": plan((A, 2.2), (h(R), 0.1), (["Right", "h"], 0.6)),
    "pE": plan((A, 1.0), (h(L), 0.6)),
    "pF": plan((A, 1.7), (h(L), 0.8)),
    "pG": plan((A, 1.4), (L, 1.3)),
    "pH": plan((A, 1.8), (R, 1.1), (L, 0.4)),
    "pI": plan((A, 1.8), (R, 0.5), (A, 0.2), (R, 0.7)),
    "pK": plan((A, 2.0), (h(R), 0.7), (A, 0.2), (h(R), 0.6)),
    "pL": plan((A, 1.7), (R, 1.1), (h(R), 0.7)),
    "pM": repeats["oF"],
}

for phases in plans.values():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-eval-v5.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
