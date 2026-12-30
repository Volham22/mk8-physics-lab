#!/usr/bin/env python3
"""Generate the drift plans of TODO item 54 (written to drift-stage-v1.json): stages 2 and 3 of the charge and their boosts.

These runs are for MEASURING the boosts, so they are training data from the start. The changed model needs fresh plans.

The Stadium has room for stage 3, which item 26 had thought impossible: a drift of 3 to 4 s goes around on the paved plaza
(x 0 to 600, z 1300 to 2050) and the release leaves along a road. Routes were searched with the frozen model v2 over the
course mesh.

First set, recorded in `drift-v6`: slow drifts with a pulsed throttle, because the charge does not depend on the speed. THEY
FAILED, and showed why: letting go of the throttle ends the drift. Kept because the runs exist and show this rule.
  iA iB  Right, meant for stage 3; iC iD Right and iE Left, meant for stage 2; iF Right, meant for stage 1
  iG     Left, throttle held: lands below the lowest drift speed (3.91), so no drift starts

Second set, throttle held all the time; reversing and turning before the drift puts the kart where the room is:
  jA jB jC  Right, stage 3, held 4.0, 3.5 and 3.7 s          jD  Left, stage 3, held 3.3 s
  jE jF jG  Left, stage 2, held 2.2, 2.2 and 2.3 s            jH  Right, stage 2, held 2.2 s
THESE ROUTES WERE WRONG TOO: the first 50 updates of a launch cross grass (z above 2060) which the search did not know, so
the kart arrives slower than planned. jA and jB land below 3.91 and hit a wall; jD to jH were never recorded.

Third set, searched from the measured state 72 updates after the throttle key:
  kA kB     Right, stage 3, held 3.7 s. Recorded while the route search loaded the computer: the game ran slower than real
            time, the reverse run-up ended 75 units short and the drift ended on grass. kA2 and kB2 are the same plans again.
  kC kD     Left, stage 2, held 2.2 and 2.6 s
kA2 touches a boost panel (surface 10 of the course mesh) after charge 640, kC and kD before the drift.

Fourth set, searched with 30 units to every boost panel and at most 4 updates of grass:
  lA lB lC  Left, stage 3, charge 840
  lD lE     Left, stage 2, charge 580, the second with the stick away from the drift first
  lF lG     Left, `h` and the stick stay in but the throttle is let go after 1.1 s (below stage 1) and 1.5 s (above it)

Fifth set, the automatic drift (item 57: a long turn without `h`), all Left from 1.9 s of throttle:
  mA        throttle let go 0.35 s after the drift should start; mB  half stick held for 1.6 s, then the full stick
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import steering_plan  # noqa: E402
from make_drift_eval_plans import ph, runup  # noqa: E402


def pulsed(test, direction, seconds, on, off, tag):
    """Phases of a drift with the stick `test` for `seconds`, the throttle on for `on` and off for `off` seconds in turn."""
    away = "Right" if direction == "Left" else "Left"
    stick = {"in": [direction], "neutral": [], "out": [away], "halfin": [direction, "d"], "halfout": [away, "d"]}[test]
    out, t = [], 0.0
    while t < seconds - 1e-6:
        for throttle, length in ((["a"], on), ([], off)):
            length = round(min(length, seconds - t), 2)
            if length > 0:
                out.append(ph(f"{tag}{len(out)}_{test}{'' if throttle else '_off'}", [*throttle, *stick, "h"], length))
                t += length
    return out


def stage(direction, throttle_s, segments, on, off, after_s=3.0):
    """`segments` is a list of (test stick, seconds); the first starts with the press of `h`."""
    out = [*runup(), ph("throttle", ["a"], throttle_s)]
    for i, (test, seconds) in enumerate(segments):
        out += pulsed(test, direction, seconds, on, off, f"i{i}_")
    return [*out, ph("i_release", ["a"], after_s), ph("end", ["s"], 1.5)]


plans = {
    "iA": stage("Right", 1.8, [("in", 3.2)], 0.4, 0.2),
    "iB": stage("Right", 2.0, [("in", 3.2)], 0.3, 0.3),
    "iC": stage("Right", 2.3, [("in", 2.6)], 0.4, 0.2),
    "iD": stage("Right", 1.6, [("in", 2.6)], 0.3, 0.3),
    "iE": stage("Left", 1.0, [("in", 2.1)], 0.4, 0.2),
    "iF": stage("Right", 1.8, [("in", 1.5)], 0.4, 0.2),
    "iG": stage("Left", 1.4, [("in", 1.25)], 9.0, 0.0),
}


def held(moves, direction, seconds, after_s=3.0):
    """`moves` is a list of (keys, seconds) between the run-up and the press of `h`; the stick stays in, the throttle on."""
    out = [*runup(), *(ph(f"j_move{i}", keys, s) for i, (keys, s) in enumerate(moves))]
    # the first 0.35 s apart, as in the other drift plans
    out += [ph("j_entry", ["a", direction, "h"], 0.35), ph("j_in", ["a", direction, "h"], seconds - 0.35)]
    return [*out, ph("j_release", ["a"], after_s), ph("end", ["s"], 1.5)]


A, S, AL, AR, SL, SR = ["a"], ["s"], ["a", "Left"], ["a", "Right"], ["s", "Left"], ["s", "Right"]
plans |= {
    "jA": held([(SR, 0.4), (A, 1.6)], "Right", 4.0),
    "jB": held([(SL, 0.5), (A, 0.6), (AL, 0.7), (A, 0.7)], "Right", 3.5),
    "jC": held([(A, 0.8), (AL, 0.2), (A, 0.5)], "Right", 3.7),
    "jD": held([(SL, 2.4), (S, 1.0), (A, 1.0), (AL, 0.6), (A, 0.4)], "Left", 3.3),
    "jE": held([(SL, 2.9), (S, 1.9), (A, 0.7), (AL, 0.8), (A, 0.7)], "Left", 2.2),
    "jF": held([(SL, 2.5), (S, 1.9), (A, 1.2), (AL, 1.2), (A, 1.0)], "Left", 2.2),
    "jG": held([(SL, 2.7), (S, 2.0), (A, 1.1), (AL, 0.8), (A, 0.7)], "Left", 2.3),
    "jH": held([(S, 0.8), (A, 0.6), (AL, 0.4), (A, 0.6)], "Right", 2.2),
}


def launch(moves, direction, seconds):
    """1.2 s of throttle (the measured start of the route search), then `held`."""
    return held([(A, 1.2), *moves], direction, seconds)


plans |= {
    "kA": launch([(A, 0.2), (AL, 0.2), (A, 0.5)], "Right", 3.7),
    "kB": launch([(A, 0.4), (AL, 0.2), (A, 0.4)], "Right", 3.7),
    "kC": launch([(AR, 0.7), (A, 0.5)], "Left", 2.2),
    "kD": launch([(A, 0.1), (AR, 0.7), (A, 0.5)], "Left", 2.6),
}


def mixed(moves, direction, segments, after_s=3.0):
    """Like `launch`, but the drift is a list of (test stick, seconds): `in`, `neutral` or `out`."""
    other = {"Left": "Right", "Right": "Left"}[direction]
    sticks = {"in": [direction], "neutral": [], "out": [other]}
    out = [*runup(), *(ph(f"j_move{i}", keys, s) for i, (keys, s) in enumerate([(A, 1.2), *moves]))]
    out += [ph(f"l_{i}_{test}", ["a", *sticks[test], "h"], s) for i, (test, s) in enumerate(segments)]
    return [*out, ph("l_release", ["a"], after_s), ph("end", ["s"], 1.5)]


plans |= {
    "lA": mixed([(A, 0.6), (AR, 0.5), (A, 0.9), (AL, 0.5), (A, 0.5)], "Left", [("in", 3.08)]),
    "lB": mixed([(A, 1.1), (AR, 0.4), (A, 0.8)], "Left", [("in", 0.5), ("neutral", 0.8), ("in", 2.27)]),
    "lC": mixed([(A, 0.8), (AR, 0.3), (A, 1.2)], "Left", [("in", 0.5), ("neutral", 0.9), ("in", 2.23)]),
    "lD": mixed([(A, 1.1), (AR, 0.5), (A, 0.6)], "Left", [("in", 2.22)]),
    "lE": mixed([(A, 0.5), (AR, 0.3), (A, 0.5)], "Left", [("in", 0.5), ("out", 1.1), ("in", 1.28)]),
}
for label, seconds in (("lF", 1.1), ("lG", 1.5)):
    out = mixed([(A, 1.1), (AR, 0.5), (A, 0.6)], "Left", [("in", seconds)])
    out[-2:] = [ph("l_throttle_off", ["Left", "h"], 0.8), ph("l_release", ["a"], 1.5), ph("end", ["s"], 1.5)]
    plans[label] = out
plans |= {
    "mA": [*runup(), ph("m_a", A, 1.9), ph("m_in", AL, 1.05), ph("m_throttle_off", ["Left"], 0.7), ph("m_release", A, 1.0), ph("end", S, 1.5)],
    "mB": [*runup(), ph("m_a", A, 1.9), ph("m_half", [*AL, "d"], 1.6), ph("m_in", AL, 0.5), ph("m_release", A, 1.0), ph("end", S, 1.5)],
}
plans |= {"kA2": plans["kA"], "kB2": plans["kB"]}

for phases in plans.values():
    steering_plan.validate(phases)

if __name__ == "__main__":
    out = Path(__file__).with_name("drift-stage-v1.json")
    out.write_text(json.dumps(plans, indent=1) + "\n")
    print({k: round(sum(p.get("seconds", 0) for p in v), 1) for k, v in plans.items()})
