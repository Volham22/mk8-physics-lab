#!/usr/bin/env python3
"""Written predictions for the drift experiments (TODO 17.1d), made BEFORE any recording.

Every number is a consequence of an existing measurement or of a table reading, combined under a
stated hypothesis. None is a result. Each entry names the measurement that will confirm or reject
it (17.3 hop, 17.6 stages, 17.7 boost). Commit the output before the first drift capture, and
score it afterwards without editing it; a wrong prediction is reported as wrong.

Sources: `models/mk8dx-4.0.0-gravity.v1.json`, `models/mk8dx-4.0.0-boost.v1.json`,
`models/mk8dx-4.0.0-longitudinal.v1.json` and the `PRMT` table of the local parameter files
(`tools/game_params.py`, ignored `decomp/` folder). The output keeps values, not table bytes.

Usage: drift_predictions.py [--out experiments/mk8dx-4.0.0-drift-predictions.v1.json]
"""

import argparse
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_params as gp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MARIO_STANDARD = {"driver": gp.MARIO, **gp.STANDARD_PARTS}
LEVEL_OFFSET = -1  # the `sum - 1` rule of item 14: fits Mario, not confirmed for the mini-turbo column
RATES_PER_UPDATE = [0.5, 1, 2, 3, 4, 5, 6, 8, 10]  # candidate charge rates, spanning stage-1 times of 0.4 to 8 s
HOP_AIRTIMES = [10, 15, 20, 25, 30]


def load_model(name):
    return json.loads((ROOT / f"models/mk8dx-4.0.0-{name}.v1.json").read_text())


def prmt_row(sections, level):
    """PRMT row as (int, multiplier, factor) x 3 groups, then three thresholds."""
    words = sections["PRMT"].row(level, "i")

    def f(w):
        return struct.unpack("<f", struct.pack("<i", w))[0]

    groups = [{"int": words[3 * g], "multiplier": f(words[3 * g + 1]), "factor": f(words[3 * g + 2])} for g in range(3)]
    return groups, [f(w) for w in words[9:12]]


def hop(gravity):
    """A hop is a flight under the measured gravity: apex height and airtime are tied together."""
    g = abs(gravity)
    return {
        "hypothesis": "the hop is a ballistic flight (the measured gravity, no path rotation in the air); its take-off vertical movement is not predicted",
        "relation": "apex_height = |g| * T^2 / 8 and T = 2 * vy0 / |g|, with T the airtime in updates (continuous form, about one update of error)",
        "gravity_per_update": gravity,
        "table": [{"airtime_updates": t, "airtime_s": round(t / 60, 3), "apex_height": round(g * t * t / 8, 3), "take_off_vy": round(g * t / 2, 3)} for t in HOP_AIRTIMES],
        "rejects_if": "apex and airtime of the measured hops differ from the relation by more than 10 percent, or the gravity in the hop is not -0.1441 (item 17.3)",
    }


def stages(thresholds):
    t1, t2, t3 = thresholds
    return {
        "hypothesis": "the PRMT thresholds are the charge needed for the three spark stages, and the charge grows by a constant rate per update while the drift is held",
        "thresholds": thresholds,
        "rate_free": {
            "t2_over_t1": round(t2 / t1, 4),
            "t3_over_t1": round(t3 / t1, 4),
            "gap_2_over_gap_1": round((t3 - t2) / (t2 - t1), 4),
            "statement": "whatever the rate, the colour changes happen at times in the ratio 244 : 518 : 792 (level 12), counted from the start of charging; the gap between stage 2 and 3 equals the gap between 1 and 2 (274 units of charge)",
        },
        "candidates": [
            {
                "rate_per_update": c,
                "stage_updates": [round(t / c, 1) for t in thresholds],
                "stage_seconds": [round(t / c / 60, 2) for t in thresholds],
            }
            for c in RATES_PER_UPDATE
        ],
        "rejects_if": "the stage times are not in the ratio 244 : 518 : 792 within 5 percent (item 17.6), or no value rises, resets and crosses the thresholds at the colour changes",
        "not_predicted": "the rate itself, its dependence on the stick, and the offset between the start of the drift and the start of charging",
    }


def boost(groups, mushroom, limit):
    m = mushroom["parameters"]
    return {
        "hypothesis": "a mini-turbo follows the Mushroom law of models/mk8dx-4.0.0-boost.v1.json (rise by the throttle step plus an extra, cap, fixed duration, fall) with the duration and cap of one PRMT group (int = duration in updates, multiplier = cap in units of the speed limit)",
        "limit": limit,
        "mushroom_template": {"accel_extra": m["accel_extra"], "cap_scale": m["cap_scale"], "duration_updates": m["duration_updates"], "decay_per_update": m["decay_per_update"]},
        "groups": [
            {
                "group": g,
                "duration_updates": gr["int"],
                "duration_s": round(gr["int"] / 60, 3),
                "cap_scale": round(gr["multiplier"], 4),
                "cap_speed": round(gr["multiplier"] * limit, 3),
                "factor": round(gr["factor"], 4),
            }
            for g, gr in enumerate(groups)
        ],
        "known_weakness": "the same reading applied to the default row (row 20: 1.1 / 1.1 / 1.35) gives a Mushroom cap of 1.1 or 1.35 times the limit, and the measured Mushroom cap is 1.19988; only the 90 of its second integer matches (the measured duration). The reading of the multipliers is therefore doubtful, and the group to stage mapping is not known",
        "rejects_if": "no mini-turbo has a duration equal to one of the integers or a cap equal to one of the multipliers within 2 updates and 0.02 respectively (item 17.7)",
        "not_predicted": "which group belongs to which spark stage, the rise (the Mushroom extra of 0.3504 is only a template), the delay between the release and the start of the boost",
    }


def build():
    sections = gp.load(gp.DEFAULT_FILE)
    sums = gp.points(sections, MARIO_STANDARD)
    level = sums["mini_turbo?"] + LEVEL_OFFSET
    groups, thresholds = prmt_row(sections, level)
    limit = load_model("longitudinal")["parameters"]["mario"]["limit_zero_coins"]
    return {
        "id": "mk8dx-4.0.0-drift-predictions-v1",
        "game": "Mario Kart 8 Deluxe",
        "game_version": "4.0.0",
        "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
        "synthetic": False,
        "status": "predictions written before any drift recording; not results",
        "setup": "Mario, standard kart, tires and glider, 150cc, zero coins",
        "mini_turbo_points": sums["mini_turbo?"],
        "level_rule": f"level = points {LEVEL_OFFSET:+d}; the column name 'mini_turbo?' and the rule are unconfirmed (item 14)",
        "prmt_level": level,
        "hop": hop(load_model("gravity")["parameters"]["gravity_per_update"]),
        "stages": stages(thresholds),
        "boost": boost(groups, load_model("boost"), limit),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "experiments/mk8dx-4.0.0-drift-predictions.v1.json")
    args = ap.parse_args()
    args.out.write_text(json.dumps(build(), indent=1) + "\n")
    print(args.out)


if __name__ == "__main__":
    main()
