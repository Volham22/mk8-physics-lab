#!/usr/bin/env python3
"""Generate the plans for a boosted release with the stick kept toward the drift (TODO item 77, written to drift-hold-v1.json).

The operator, in `kart-racer` against real hardware: drift to one side at full speed, release with a boost, keep the stick on
that side; it is harder to steer than in the real game. Only `qC` has this so far (stage 1, slow entry, 45 updates).
Written BEFORE any of these runs is recorded, for drift model v6.

A Mushroom 1 s after the pull has ended before the drift, so the kart enters at 7.4 to 7.8 with no boost running. The Left runs go to the
right side of the start straight first. The stick stays full for 2.5 s after the release.
  yA yA2  Left, stick in, stage 1, stick kept Left
  yB      Right in the first corner, stage 1, stick kept Right (grass from about 73 updates after the release)
  yC yC2  Left, in, out, in, stage 2, stick kept Left
Controls:
  yD      as yA, but neutral stick after the release
  yE      no drift at all: a plain turn Left at full stick from the same place

Predictions of model v6, on a road without height, coins or walls. Turn since the last update with `h` (yE: since the stick goes
Left), positive toward the drift, in degrees after 15 / 30 / 45 / 60 / 90 updates. They change by at most 0.4 when the holds are 15% shorter, as
when the game runs below 60 Hz.
          nose                              path
  yA yA2   6.4  14.1  23.0  32.5  59.5      21.8  43.3  66.2  80.8 102.0
  yB       6.4  14.0  23.0  32.4  59.4      21.6  43.0  66.0  80.7 101.9
  yC yC2   6.7  14.3  23.3  32.8  52.3      21.5  46.3  68.4  81.4 101.5
  yD      -4.2  -6.4  -7.3  -7.6  -7.7      19.4  32.9  41.8  43.4  43.4
  yE       9.4  19.3  29.4  44.9  79.6       7.5  17.3  27.4  38.1  63.8
Pass criteria, fixed now, each up to the first contact, grass or boost panel after the release:
- nose and path are within 3 degrees of the prediction at 15, 30 and 45 updates, and within 6 at 60 and 90;
- the stored stick yaw per stick (`kart+936` / `kart+872`) in the boost follows the ground gain of the model within 0.01 degrees.
A run counts only if the boost has the planned stage. If the nose turns more in the game than predicted in yA, yB or yC, the report of
the operator is confirmed, and the stored term that leaves its rule is the one to correct. If all pass, the steering after a release
is not the cause; the camera and the drawing of the kart in `kart-racer` are the next suspects. Coins raise the speed limit, not the
steering, and are noted.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402
from make_drift_eval4_plans import A, L, R, h, plan  # noqa: E402
from make_drift_speed_plans import ITEM, limit  # noqa: E402

KEPT, AFTER = 2.5, 0.3


def from_the_right(seconds, right):
    """As `limit`, with `right` seconds of Right that end 1 s before the drift."""
    return [(A, 1.0), (ITEM, 0.2), (A, round(seconds - 2.2 - right, 2)), (R, right), (A, 1.0)]


STAGE1 = [*from_the_right(5.0, 0.3), (h(L), 1.4)]
STAGE2 = [*from_the_right(4.6, 0.4), (h(L), 0.35), (h(R), 0.6), (h(L), 1.9)]
plans = {
    "yA": plan(*STAGE1, (L, KEPT), after_s=AFTER),
    "yA2": plan(*STAGE1, (L, KEPT), after_s=AFTER),
    "yB": plan(*limit(7.6), (h(R), 1.4), (R, KEPT), after_s=AFTER),
    "yC": plan(*STAGE2, (L, KEPT), after_s=AFTER),
    "yC2": plan(*STAGE2, (L, KEPT), after_s=AFTER),
    "yD": plan(*STAGE1, (A, KEPT), after_s=AFTER),
    "yE": plan(*from_the_right(5.0, 0.3), (L, KEPT), after_s=AFTER),
}

for phases in plans.values():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-hold-v1.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
