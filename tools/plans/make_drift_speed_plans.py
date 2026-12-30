#!/usr/bin/env python3
"""Generate the plans for drifts entered at the speed limit and above (TODO item 73, written to drift-speed-v1.json).

The operator compared the viewer with real hardware (150cc, Mario, standard kart and wheels, stick held fully): close at
low speed, but at higher speed the model turns too much. No recorded drift with `h` was entered above 7.15, and 115 of 126
windows start below 6.5. Written BEFORE any of these runs is recorded, for drift model v6.

A Mushroom right after the pull ends before z = 900 and leaves the kart at 7.70 to 7.80 (seen in `bA` of boost-v1), so the
drift starts at the limit with no boost running. The drifts lie on the start straight (z 750 to -500, flat within about 3 units).

At the limit, after an early Mushroom:
  xA xA2  Left, stick in, 1.25 s, twice
  xB      Right, stick in, 1.25 s
  xC xD   Left and Right, neutral stick after the entry
  xE      Right, stick out after the entry
  xF      Left, stick in, further down the straight
No Mushroom at all, the control for xA and xB:
  xG xH   Left and Right, stick in
Mushroom still running at the press (exploratory: a scenario seed holds no Mushroom state, so no pass or fail):
  xI xJ   Left and Right, stick in
The first corner (z -1100 to -1850), at the limit, no boost running. No recorded drift is there, and its road is banked, up to
about 9 degrees in the course mesh, while the model is flat:
  xK xK2  Right, stick in, 1.6 s, twice
  xL      Right, in, then neutral 0.8 s, then in 0.6 s

Predictions of model v6 (speed at the press; turn of the chassis between updates 19 and 75 after it; movement at update 75),
from the recorded start of `qA`, on a road without height:
  xA xA2  7.71   61 degrees   7.10
  xB      7.71   61           7.10
  xC xD   7.72   32           7.67
  xE      7.72    4           7.68
  xF      7.76   61           7.11
  xG xH   7.51   61           7.03
  xK xK2  7.79   62
  xL      7.79   36
  xI xJ   9.17   61           7.13  (the model drops the boost of the Mushroom at the hop)
Pass criteria, fixed now, for xA to xH and xK to xL:
- the turn between updates 19 and 75 after the press is within 8 degrees of the prediction above;
- the free runs pass the tolerances of `drift_perception.py` as they are;
- `drift_rules_check.py` has median differences below 1e-5 on this session alone.
If the turn is too small in xA, xB and xF but the stored yaw terms (`drift_state.py check`) follow the rules, the error is in
the path or the speed. If a stored term leaves its rule, that term is the one to correct. If xA to xH pass and xK, xK2 or xL turn less, the bank (or
the slope) of the corner is the cause. If all pass, speed alone is not
the cause of what the operator saw. Coins (these runs have none) and the ground leaving the kart are then the next suspects.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402
from make_drift_eval4_plans import A, L, R, h, plan  # noqa: E402

ITEM = ["a", "q"]


def limit(seconds):
    """A Mushroom 1 s after the pull, then throttle: `seconds` from the pull to the press of `h`."""
    return [(A, 1.0), (ITEM, 0.2), (A, round(seconds - 1.2, 2))]


BOOSTED = [(A, 3.4), (ITEM, 0.2), (A, 0.7)]
IN, ENTRY, TEST, AFTER = 1.25, 0.35, 1.4, 0.3
plans = {
    "xA": plan(*limit(3.6), (h(L), IN), after_s=AFTER),
    "xA2": plan(*limit(3.6), (h(L), IN), after_s=AFTER),
    "xB": plan(*limit(3.6), (h(R), IN), after_s=AFTER),
    "xC": plan(*limit(3.8), (h(L), ENTRY), (h(A), TEST), after_s=AFTER),
    "xD": plan(*limit(3.8), (h(R), ENTRY), (h(A), TEST), after_s=AFTER),
    "xE": plan(*limit(3.8), (h(R), ENTRY), (h(L), TEST), after_s=AFTER),
    "xF": plan(*limit(4.8), (h(L), IN), after_s=AFTER),
    "xG": plan((A, 5.2), (h(L), IN), after_s=AFTER),
    "xH": plan((A, 5.2), (h(R), IN), after_s=AFTER),
    "xI": plan(*BOOSTED, (h(L), IN), after_s=AFTER),
    "xJ": plan(*BOOSTED, (h(R), IN), after_s=AFTER),
    "xK": plan(*limit(7.7), (h(R), 1.6), after_s=0.4),
    "xK2": plan(*limit(7.7), (h(R), 1.6), after_s=0.4),
    "xL": plan(*limit(7.5), (h(R), ENTRY), (h(A), 0.8), (h(R), 0.6), after_s=0.4),
}

for phases in plans.values():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-speed-v1.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
