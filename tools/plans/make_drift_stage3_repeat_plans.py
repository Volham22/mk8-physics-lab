#!/usr/bin/env python3
"""Generate repeats of the stage 3 run `lA` (written to drift-stage3-repeat-v1.json).

Written AFTER the evaluation runs nA to nL were recorded and scored: `nC` and `nC2` crossed the drop at z = 790 some 18 to 27
units to the right of `lA` and hit a wall there. These plans steer right for a little less time before the drift. They serve
one question, whether the stage 3 boost of 159 updates at 0.1235 repeats, and are not part of the evaluation.
  oA oB oC oD   Right for 0.48, 0.46, 0.47 and 0.45 s instead of 0.50 s. All reached stage 3 and then a boost panel, 86 to 142
                updates after the release, so they do not show the end of the boost
  oE oF oG      written after those: a short steer to the right 0.5 s after the release, to pass beside the panel
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402
from make_drift_eval4_plans import A, L, R, h, plan  # noqa: E402

RIGHT_S = {"oA": 0.48, "oB": 0.46, "oC": 0.47, "oD": 0.45}
plans = {name: plan((A, 1.8), (R, right), (A, 0.9), (L, 0.5), (A, 0.5), (h(L), 3.08), after_s=3.0) for name, right in RIGHT_S.items()}
BESIDE = {"oE": (0.47, 0.1), "oF": (0.47, 0.2), "oG": (0.48, 0.2)}
plans |= {name: plan((A, 1.8), (R, right), (A, 0.9), (L, 0.5), (A, 0.5), (h(L), 3.08), (A, 0.5), (R, tap), after_s=2.6) for name, (right, tap) in BESIDE.items()}

for phases in plans.values():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-stage3-repeat-v1.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
