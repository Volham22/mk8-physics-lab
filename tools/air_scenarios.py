#!/usr/bin/env python3
"""Scenario file of the clean Excitebike flights (see tools/air_flight_fit.py for the selection).

Each scenario free-runs from the last ground update before take-off to the last clean airborne
update, with the key log as input at the fixed delay. Per-update flags written into the rows:
  airborne   from the take-off update on (speed laws on the horizontal movement)
  path_hold  from path_freeze_delay_updates after take-off (path direction held); neither flag is
             set in --mode ground
  air_drag   once the update index since take-off reaches apex + apex_delay (models/..-air.v1.json),
             where the apex is the vertical movement at take-off divided by gravity per update.
Variants: --mode ground (no flags), --mode path (airborne only), --mode air (both, the default).

Usage: air_scenarios.py OUT.ndjson [--mode ground|path|air] [--captures LABEL,LABEL...] [--path-delay N] [--wide] [--eval]
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import air_flight_fit as af  # noqa: E402
import heldout_scenarios as h  # noqa: E402

AIR = json.loads((af.ROOT / "models/mk8dx-4.0.0-air.v1.json").read_text())["parameters"]


def build(mode="air", only=None, path_delay=None, lane_tolerance=1.5, captures=None):
    path_delay = AIR["path_freeze_delay_updates"] if path_delay is None else path_delay
    road = af.road_function()
    cases, seen = [], set()
    for run, label in captures or af.CAPTURES:
        if only and label not in only:
            continue
        frames, u, inputs, heading = af.load(run, label)
        for takeoff, last in af.clean_flights(frames, road, lane_tolerance):
            key = tuple(np.round(frames.M[takeoff : last + 1].ravel(), 3))
            if key in seen:
                continue
            seen.add(key)
            rows = [dict(r) for r in inputs]
            my0 = float(frames.M[takeoff - 1, 1])
            for n in range(takeoff, last + 1):
                rows[n]["airborne"] = mode != "ground"
                rows[n]["path_hold"] = mode != "ground" and (n - takeoff) >= path_delay
                active = (n - takeoff) >= af.apex_updates(my0) + AIR["apex_delay_updates"]
                rows[n]["air_drag"] = bool(mode == "air" and active)
            sid = f"{label}@{takeoff}"
            cases.append(
                h.scenario(
                    sid, "flight", label, takeoff - 1, last + 1, u, frames, heading, rows, 22.5
                )
            )
    return cases


def main():
    out = Path(sys.argv[1])
    mode = sys.argv[sys.argv.index("--mode") + 1] if "--mode" in sys.argv else "air"
    only = (
        sys.argv[sys.argv.index("--captures") + 1].split(",") if "--captures" in sys.argv else None
    )
    delay = (
        int(sys.argv[sys.argv.index("--path-delay") + 1]) if "--path-delay" in sys.argv else None
    )
    wide = (400.0 if "--eval" in sys.argv else 40.0) if "--wide" in sys.argv else 1.5
    cases = build(mode, only, delay, wide, af.EVAL_CAPTURES if "--eval" in sys.argv else None)
    out.write_text(
        "\n".join(map(json.dumps, [{"record": "header", "synthetic": False}, *cases])) + "\n"
    )
    print(len(cases), "scenarios,", sum(len(c["inputs"]) for c in cases), "updates ->", out)


if __name__ == "__main__":
    main()
