#!/usr/bin/env python3
"""Lane replay cases: whole drives down the Excitebike start lane for `simulation-runner lane-replay`.

A case starts at rest on the start line (the last update before the position first changes), is
driven by the key log at the fixed input delay, and carries the observed position per update up to
the first update more than 1.5 units off the lane x = -462 (the road profile and the course mesh are
that lane only) or `--max-updates`. Reference rows: update index since the seed, position (x, y, z)
and whether the kart is observed in flight (clean-flight rule of tools/air_flight_fit.py).

Usage: lane_replays.py OUT.ndjson [--captures r1,n1,...] [--max-updates N] [--segments] [--eval]

--segments writes one case per clean flight instead (seeded 8 updates before take-off, scored to
40 updates after landing), the metric the closing items of TODO 19 use: a whole drive diverges
after one missed landing and says little about any single law.
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import air_flight_fit as af  # noqa: E402

DEFAULT = ["r1", "e1", "e2", "e3", "n1", "n2", "n3", "s1", "s2", "s3"]


def case(run, label, max_updates):
    frames, u, inputs, heading = af.load(run, label)
    P = frames.P
    moved = np.flatnonzero(np.linalg.norm(P - P[0], axis=1) > 1e-3)
    seed = int(moved[0]) - 1
    end = len(P) - 1
    off = np.flatnonzero(np.abs(P[seed:, 0] + 462.0) > 1.5)
    if len(off):
        end = seed + int(off[0]) - 1
    end = min(end, seed + max_updates)
    road = af.road_function()
    air = np.zeros(len(P), bool)
    for a, b in af.clean_flights(frames, road, 40.0):
        air[a : b + 1] = True
    rows = [
        {"throttle": bool(r["throttle"]), "brake": bool(r["brake"]), "steer": int(r["steer"])}
        for r in inputs[seed + 1 : end + 1]
    ]
    ref = [
        {"update": i - seed, "position": [float(x) for x in P[i]], "air": bool(air[i])}
        for i in range(seed + 1, end + 1)
    ]
    return {
        "id": f"{label}",
        "capture": f"{run}:{label}",
        "seed": {"position": [float(x) for x in P[seed]], "heading_deg": float(heading[seed])},
        "inputs": rows,
        "reference": ref,
    }


def segments(run, label, lead=8, tail=40):
    """One case per clean flight: seeded from the observation `lead` updates before take-off and
    scored to `tail` updates after the landing (shorter if another take-off comes first)."""
    frames, u, inputs, heading = af.load(run, label)
    road = af.road_function()
    flights = af.clean_flights(frames, road, 1.5)
    air = np.zeros(len(frames.P), bool)
    for a, b in af.clean_flights(frames, road, 40.0):
        air[a : b + 1] = True
    takeoffs = [a for a, _ in af.clean_flights(frames, road, 40.0)]
    out = []
    for a, b in flights:
        seed = a - lead
        later = [t for t in takeoffs if t > b]
        end = min(b + 1 + tail, (later[0] - 2) if later else len(frames.P) - 1, len(frames.P) - 1)
        if seed < 1 or air[seed] or float(frames.V[seed]) < 0.5 or end <= b + 1:
            continue
        yaw_rate = float(
            np.degrees(np.angle(np.exp(1j * np.radians(heading[seed] - heading[seed - 1]))))
        )
        out.append(
            {
                "id": f"{label}@{a}",
                "capture": f"{run}:{label}",
                "seed": {
                    "position": [float(x) for x in frames.P[seed]],
                    "heading_deg": float(heading[seed]),
                    "speed": float(frames.V[seed]),
                    "yaw_rate": yaw_rate,
                    "movement": [float(x) for x in frames.M[seed]],
                },
                "inputs": [
                    {
                        "throttle": bool(r["throttle"]),
                        "brake": bool(r["brake"]),
                        "steer": int(r["steer"]),
                    }
                    for r in inputs[seed + 1 : end + 1]
                ],
                "reference": [
                    {
                        "update": i - seed,
                        "position": [float(x) for x in frames.P[i]],
                        "air": bool(air[i]),
                    }
                    for i in range(seed + 1, end + 1)
                ],
            }
        )
    return out


def main():
    out = Path(sys.argv[1])
    labels = (
        sys.argv[sys.argv.index("--captures") + 1].split(",")
        if "--captures" in sys.argv
        else (["f1", "f2", "f3", "f4"] if "--eval" in sys.argv else DEFAULT)
    )
    maxu = (
        int(sys.argv[sys.argv.index("--max-updates") + 1])
        if "--max-updates" in sys.argv
        else 10_000
    )
    runs = {x: r for r, x in (af.EVAL_CAPTURES if "--eval" in sys.argv else af.CAPTURES)}
    if "--segments" in sys.argv:
        cases, seen = [], set()
        for x in labels:
            for c in segments(runs[x], x):
                key = tuple(np.round(np.ravel([r["position"] for r in c["reference"]]), 2))
                if key not in seen:
                    seen.add(key)
                    cases.append(c)
    else:
        cases = [case(runs[x], x, maxu) for x in labels if x in runs]
    out.write_text(
        "\n".join(map(json.dumps, [{"record": "header", "synthetic": False}, *cases])) + "\n"
    )
    print(len(cases), "cases:", [(c["id"], len(c["inputs"])) for c in cases], "->", out)


if __name__ == "__main__":
    main()
