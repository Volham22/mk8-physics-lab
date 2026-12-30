#!/usr/bin/env python3
"""Generate the fresh drift plans of TODO item 52 (written to drift-eval-v3.json), for the evaluation of drift model v2.

Written and committed BEFORE any of them is recorded, with the model frozen in the commit of item 50. Every drift capture up
to `drift-v5` is training data. Each plan differs from all of those in the order of its sticks, or in when the stick changes,
or in its entry speed; `tests/test_drift_tools.py` checks the order. The nearest earlier run is named where there is one.

Other stick pairs (after the 0.35 s entry with the stick in):
  gA  Right at speed A: half out 0.5 s, neutral 0.5 s
  gB  Left at speed A:  out 0.5 s, half out 0.5 s
  gC  Right at speed A: neutral 0.3 s, half in 0.3 s, in 0.3 s                 (three rising steps)
  gD  Left at speed A:  half in 0.4 s, out 0.5 s
Entry with a half stick (item 33; the model starts a drift like any other):
  gE  Right at speed A: half in from the press, 1.15 s
  gF  Left at speed A:  half in 0.35 s, then in 0.6 s
A stick change in the hop, 7 updates after the press (item 33; the model keeps the direction of the first stick):
  gG  Right at speed A: in 0.12 s, then neutral 1.0 s
  gH  Left at speed A:  in 0.12 s, then out 1.0 s
  gI  Right at speed A: `h` alone 0.12 s, then in 0.8 s                         (`dA`: Left, speed 7.1, used for the entry rule only)
Other entry speeds (recorded so far: 2.8 to 6 and 7.1), both past stage 1 by the charge rule, so with a boost:
  gJ  Right after 1.0 s of throttle (speed about 1.9): in, 1.25 s
  gK  Right after 3.4 s of throttle (speed about 6.5): in, 1.2 s
Chains:
  gL  Right 0.6 s, gap 0.25 s, Left 0.6 s                                       (`fG`: Left first, longer, gap 0.15 s)
  gM  Left 0.55 s, gap 0.2 s, Left 0.55 s                                       (same direction twice in one release)
Repeats of the two late-key runs, three each, the same phases as in drift-eval-v2.json. Report them apart: their conditions
were looked at. They show whether a late key repeats, and what the model does when the key is on time.
  fA2 fA3 fA4, fC2 fC3 fC4

Speed A here is 2.5 s of throttle, about 5.5 at the press. Room: each plan was run through the frozen model over the course
mesh, from the recorded approach of `rA`, with the press where it was, 100 units earlier on the straight, and 100 and 240
later (recorded presses of the same plan timing lie up to 240 apart). At the first place every plan has at least 26 updates
between the last release and a wall or grass. At the others the least is 7 (`gM`), except `gJ`: 100 units earlier puts it at a
wall during the hop. Export with `--cut-grass`. Stages 2 and 3 are not covered (item 54).

Record the 2 KB memory block with every run: it shows when the game received each stick change (`key_lags`).
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402
from make_drift_eval_plans import ENTRY_S, drift, keys, ph, runup  # noqa: E402

HOP_S = 0.12  # the stick changes after 7 updates, half way through the hop


def entry(direction, parts, segments, throttle_s=2.5):
    """A drift whose entry is not 0.35 s of full stick: `parts` and `segments` are lists of (test stick, seconds)."""
    out = runup() + [ph("throttle", ["a"], throttle_s)]
    out += [ph(f"g_entry{i}_{test}", keys(test, direction), seconds) for i, (test, seconds) in enumerate(parts)]
    out += [ph(f"g_{i}_{test}", keys(test, direction), seconds) for i, (test, seconds) in enumerate(segments)]
    return out + [ph("g_release", ["a"], 1.5), ph("end", ["s"], 2.0)]


def chain(parts, throttle_s=2.5):
    """`parts` is a list of (direction, hold with the stick in, gap after it or 0), seconds."""
    out = runup() + [ph("throttle", ["a"], throttle_s)]
    for i, (direction, hold, gap) in enumerate(parts):
        out += [ph(f"g{i}_entry", ["a", direction, "h"], ENTRY_S), ph(f"g{i}_in", keys("in", direction), hold - ENTRY_S)] + ([ph(f"g{i}_gap", ["a"], gap)] if gap else [])
    return out + [ph("g_release", ["a"], 1.0), ph("end", ["s"], 2.0)]


plans = {
    "gA": drift("Right", [("halfout", 0.5), ("neutral", 0.5)], tag="g"),
    "gB": drift("Left", [("out", 0.5), ("halfout", 0.5)], tag="g"),
    "gC": drift("Right", [("neutral", 0.3), ("halfin", 0.3), ("in", 0.3)], tag="g"),
    "gD": drift("Left", [("halfin", 0.4), ("out", 0.5)], tag="g"),
    "gE": entry("Right", [("halfin", ENTRY_S)], [("halfin", 0.8)]),
    "gF": entry("Left", [("halfin", ENTRY_S)], [("in", 0.6)]),
    "gG": entry("Right", [("in", HOP_S)], [("neutral", 1.0)]),
    "gH": entry("Left", [("in", HOP_S)], [("out", 1.0)]),
    "gI": entry("Right", [("neutral", HOP_S)], [("in", 0.8)]),
    "gJ": drift("Right", [("in", 0.9)], throttle_s=1.0, tag="g"),
    "gK": drift("Right", [("in", 0.85)], throttle_s=3.4, tag="g"),
    "gL": chain([("Right", 0.6, 0.25), ("Left", 0.6, 0.0)]),
    "gM": chain([("Left", 0.55, 0.2), ("Left", 0.55, 0.0)]),
}
late = json.loads(Path(__file__).with_name("drift-eval-v2.json").read_text())
plans |= {f"{name}{k}": late[name] for name in ("fA", "fC") for k in (2, 3, 4)}

for name, phases in plans.items():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-eval-v3.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
