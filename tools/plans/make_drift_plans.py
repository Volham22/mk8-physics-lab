#!/usr/bin/env python3
"""Generate the drift plans of TODO items 17.2 and 17.3 (written to drift-v1.json).

Keys: `h` is R (hop, then drift), `d` is the stick modifier (half deflection, to be confirmed in
17.2), `a` the throttle, `Left`/`Right` the stick. Every plan starts like the Mushroom plans: a long
reverse run-up so the Stadium straight offers about 3,400 units, a coast to rest, then the drift
phases. Nothing here is a result: the speeds quoted for a throttle time are those of the boost
plans (0.5 s about 2.3, 1.0 s about 4, 3.0 s about 6.5, 4.4 s the limit) and the capture decides.

key checks (17.2)
  kA  at rest: one `h` tap, then `Left` with `d` (half) and `Left` alone (full) at rest and at speed 7
hops (17.3, no steering)
  hA  at rest: `h` taps of 0.1, 0.3 and 0.5 s
  hB  speed about 2: taps 0.1 and 0.5 s
  hC  speed about 4: taps 0.1 and 0.5 s, then `h` held for 1.0 s
  hD  speed about 6.5: tap 0.2 s
  hE  at the limit: taps 0.1 and 0.5 s
  hF  speed about 4: `h` held for 1.0 s (the hold of `hC` ran off the road in the live session)
scouting (17.3, entry unknown, so a guess to be replaced after 17.4)
  sL, sR  at the limit: a tap of `h` with the stick already held, then both held for 3 s
  sM      as sL but released after 1.3 s (before the wall of sL), to see the release and the sparks
  sN      as sL for 0.5 s, then the stick flipped outward (Right) for 2.5 s: does a counter-steer keep the kart on the road?
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402


def ph(name, keys, seconds):
    return {"phase": name, "keys": keys, "seconds": round(seconds, 2)}


def align(name, base):
    return {"phase": name, "align": {"base": base, "direction": "forward", "tolerance_deg": 2.0, "max_seconds": 1.0}}


def runup():
    return [
        ph("rest", [], 0.8),
        ph("reverse_runup", ["s"], 8.5),
        ph("reverse_coast", [], 4.0),
        ph("pre_pull", [], 0.8),
    ]


def hop(name, throttle, hold, gap=1.2):
    """A tap of `h` of `hold` seconds, with the throttle kept if asked, then a gap with the same keys."""
    base = ["a"] if throttle else []
    return [ph(f"{name}_hop", base + ["h"], hold), ph(f"{name}_after", base, gap)]


def to_speed(seconds):
    return [ph("throttle", ["a"], seconds)] if seconds else []


plans = {}

# --- 17.2 key checks -------------------------------------------------------------------------
plans["kA"] = (
    runup()
    + hop("rest", False, 0.2, 1.0)
    + [ph("stick_half_rest", ["Left", "d"], 0.6), ph("idle1", [], 0.5), ph("stick_full_rest", ["Left"], 0.6), ph("idle2", [], 0.5)]
    + to_speed(4.4)
    + [
        ph("half_left", ["a", "Left", "d"], 0.6),
        align("align1", ["a"]),
        ph("full_left", ["a", "Left"], 0.6),
        align("align2", ["a"]),
        ph("half_right", ["a", "Right", "d"], 0.6),
        align("align3", ["a"]),
        ph("full_right", ["a", "Right"], 0.6),
        ph("end", ["s"], 1.5),
    ]
)

# --- 17.3 hops -------------------------------------------------------------------------------
plans["hA"] = runup() + hop("t01", False, 0.1) + hop("t03", False, 0.3) + hop("t05", False, 0.5)
plans["hB"] = runup() + to_speed(0.5) + hop("t01", True, 0.1) + hop("t05", True, 0.5, 1.5) + [ph("end", ["s"], 1.5)]
plans["hC"] = (
    runup()
    + to_speed(1.0)
    + hop("t01", True, 0.1)
    + hop("t05", True, 0.5)
    + [ph("hold", ["a", "h"], 1.0), ph("after_hold", ["a"], 1.0), ph("end", ["s"], 1.5)]
)
plans["hD"] = runup() + to_speed(3.0) + hop("t02", True, 0.2, 1.5) + [ph("end", ["s"], 2.0)]
plans["hE"] = (
    runup()
    + to_speed(4.4)
    + hop("t01", True, 0.1, 0.8)
    + hop("t05", True, 0.5, 0.8)
    + [ph("end", ["s"], 2.5)]
)

plans["hF"] = runup() + to_speed(1.0) + [ph("hold", ["a", "h"], 1.0), ph("after_hold", ["a"], 1.0), ph("end", ["s"], 1.5)]

# --- 17.3 scouting ---------------------------------------------------------------------------
for side in ("Left", "Right"):
    plans[f"s{side[0]}"] = (
        runup()
        + to_speed(4.4)
        + [ph("stick", ["a", side], 0.3), ph("drift", ["a", side, "h"], 3.0), ph("release", ["a", side], 1.0), ph("end", ["s"], 2.0)]
    )

plans["sM"] = (
    runup()
    + to_speed(4.4)
    + [ph("stick", ["a", "Left"], 0.3), ph("drift", ["a", "Left", "h"], 1.3), ph("release", ["a", "Left"], 1.5), ph("end", ["s"], 2.0)]
)
plans["sN"] = (
    runup()
    + to_speed(4.4)
    + [
        ph("stick", ["a", "Left"], 0.3),
        ph("drift_in", ["a", "Left", "h"], 0.5),
        ph("drift_out", ["a", "Right", "h"], 2.5),
        ph("release", ["a", "Right"], 1.0),
        ph("end", ["s"], 2.0),
    ]
)

for name, phases in plans.items():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-v1.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print(out, {k: round(sum(p.get("seconds", p.get("align", {}).get("max_seconds", 0)) for p in v), 1) for k, v in plans.items()})
