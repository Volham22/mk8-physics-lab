#!/usr/bin/env python3
"""Generate the second set of fresh plans for drift model v6 (written to drift-eval-v7.json).

Written and committed BEFORE any of them is recorded, with the model frozen in `ee7fb59`. All of `drift-v9` is training data
now: its run `sI` led to the change that this session tests.

A hop at the edge of the grass, like `sI` but with other timings:
  tA tB   Left, `h` 0.29 and 0.37 s after the turn
  tC      the same edge, a hop to the Right
  tD      Left, `h` 0.45 s after the turn: pressed at the edge or on the grass
The limit of the automatic rotation on the road (item 67), which `sJ` reached only on grass:
  tE tE2  Left for 3.2 s after 1.5 s of throttle, twice. The model reaches the limit 40 updates before the grass

Expected, fixed now: in tA to tD every drift with `h` held ends at the update where the stored counter reaches 1 (or by its
speed), and the counter of the model at the landing agrees with the stored one to 2 updates (0.18). In tE the stored
rotation stops at 0.012, and v6 has a smaller heading error than v5 at the end of the turn. The free runs are held to the
tolerances of `drift_perception.py` on scenarios made with `drift_scenarios.py --surface`.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402
from make_drift_eval4_plans import A, L, R, h, plan  # noqa: E402

EDGE = [(A, 2.2), (L, 0.6)]
TURN = [(A, 1.5), (L, 3.2)]
plans = {
    "tA": plan(*EDGE, (A, 0.29), (h(L), 1.2), after_s=0.5),
    "tB": plan(*EDGE, (A, 0.37), (h(L), 1.2), after_s=0.5),
    "tC": plan(*EDGE, (A, 0.33), (h(R), 1.2), after_s=0.5),
    "tD": plan(*EDGE, (A, 0.45), (h(L), 1.2), after_s=0.5),
    "tE": plan(*TURN, after_s=0.5),
    "tE2": plan(*TURN, after_s=0.5),
}

for phases in plans.values():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-eval-v7.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
