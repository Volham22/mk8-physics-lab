#!/usr/bin/env python3
"""Routes that replace those of make_drift_hold_plans.py (TODO item 77, written to drift-hold-v2.json).

`yA`, the only run recorded with `drift-hold-v1.json`, touched a wall at x 369, z 70 during the hop, 10 updates after the press: its
route had been checked against grass, not walls. It holds no boosted release and is not scored. These routes are checked against
the walls of the course mesh too (the check puts the contact of `yA` at x 350, z 37). Model v6, the question and the pass criteria are
unchanged. Written before any of these runs is recorded.

  zA zA2  Left on the start straight, stage 1, stick kept Left (wall 46 to 58 updates after the release)
  zB zB2  Right in the first corner, stage 1, stick kept Right (grass 102 to 122 updates after it)
  zC zC2  Right, out along the straight, in for the corner, stage 2, stick kept Right (grass about 34 updates after it)
Controls:
  zD      as zB, but neutral stick after the release
  zE      no drift: a plain turn Right at full stick from the same place

Predictions of model v6, in degrees toward the drift after 15 / 30 / 45 / 60 / 90 updates, as in make_drift_hold_plans.py:
          nose                              path
  zA zA2   6.4  14.1  23.0                  21.8  43.3  66.2
  zB zB2   6.4  14.0  23.0  32.4  59.5      21.6  43.0  66.0  80.6 101.8
  zC zC2   6.7  14.3                        21.5  46.3
  zD      -4.2  -6.4  -7.3  -7.6  -7.7      19.4  32.9  41.8  43.4  43.4
  zE       9.4  19.3  29.4  44.9  79.6       7.5  17.3  27.4  38.1  63.8
The first corner is banked and has coins, the model has neither.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402
from make_drift_eval4_plans import A, L, R, h, plan  # noqa: E402
from make_drift_speed_plans import ITEM, limit  # noqa: E402

KEPT, AFTER = 2.5, 0.3


def tapped(seconds, side, tap):
    """As `limit`, with a tap to `side` that ends 1 s before the drift."""
    return [(A, 1.0), (ITEM, 0.2), (A, round(seconds - 2.2 - tap, 2)), (side, tap), (A, 1.0)]


LEFT = [*tapped(4.8, R, 0.2), (h(L), 1.35)]
CORNER = [*tapped(7.8, L, 0.1), (h(R), 1.35)]
STAGE2 = [*limit(6.0), (h(R), 0.35), (h(L), 2.5), (h(R), 1.3)]
plans = {
    "zA": plan(*LEFT, (L, KEPT), after_s=AFTER),
    "zA2": plan(*LEFT, (L, KEPT), after_s=AFTER),
    "zB": plan(*CORNER, (R, KEPT), after_s=AFTER),
    "zB2": plan(*CORNER, (R, KEPT), after_s=AFTER),
    "zC": plan(*STAGE2, (R, KEPT), after_s=AFTER),
    "zC2": plan(*STAGE2, (R, KEPT), after_s=AFTER),
    "zD": plan(*CORNER, (A, KEPT), after_s=AFTER),
    "zE": plan(*tapped(7.8, L, 0.1), (R, KEPT), after_s=AFTER),
}

for phases in plans.values():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-hold-v2.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
