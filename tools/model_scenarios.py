#!/usr/bin/env python3
"""Export recorded runs as scenarios for scoring the Rust kart model.

Read-only. Each scenario is one stretch of a recorded capture in which the input is known:

* `steering`: a pulse segment of a steering capture (steering_fit.segments). The key input per
  update comes from the response, as in the steering fit. Seed: speed, yaw rate, heading, movement
  and position of the first update. Reference: speed, heading, position and movement.
* `throttle_start`: a held throttle from a near standstill, seeded at the update before the first
  response (the key reaches the game 0 to 2 updates after the host event).
* `reverse_runup` and `brake`: the brake held from rest or from forward speed (brake_law windows).
  Windows that belong to an off-road surface (the brake law's extra +0.028) are labelled
  `off_road`, which the model does not cover.

Scoring starts at the first update after the seed. Heading is unwrapped. Positions are relative to
the seed. The output is NDJSON: a header line, then one scenario per line. The raw captures
are not changed.

Usage: model_scenarios.py --out experiments/mk8dx-4.0.0-model-scenarios.v1.ndjson
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brake_law as bl  # noqa: E402
import frames_check as fc  # noqa: E402
import steering_fit as sf  # noqa: E402
import steering_law as sl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STEER_RUN = ROOT / "captures/suyu-discovery-fw225-steering-v1"
STEER_LABELS = ["a1", "a2", "a3", "a4", "a5", "a7", "a8"]
STEER_TEST = ("a5", "a4", "a7", "a8")  # held out of the steering fit that the model's HeldOut uses
FRAMES_TRAIN = ("a1", "a2", "a5")  # the lateral decay was fitted on these
MIN_UPDATES = 20
MAIN_BUILD_ID = "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000"


def unwrap_heading(yaw):
    return yaw[0] + np.r_[0.0, np.cumsum(sl.wrap(np.diff(yaw)))]


def reference_rows(speed, heading, position, movement):
    """Reference channels for updates 1.. relative to the seed (update 0)."""
    rows = []
    for k in range(1, len(speed)):
        rows.append(
            {
                "frame": k,
                "values": {
                    "speed": float(speed[k]),
                    "heading_deg": float(heading[k]),
                    "position_x": float(position[k, 0] - position[0, 0]),
                    "position_z": float(position[k, 2] - position[0, 2]),
                    "movement_x": float(movement[k, 0]),
                    "movement_z": float(movement[k, 2]),
                },
            }
        )
    return rows


def steering_scenarios():
    out = []
    for label in STEER_LABELS:
        data = sl.load(STEER_RUN, label)
        up = sl.updates(data)
        frames = fc.load(STEER_RUN, label)
        if len(frames) != len(up["t"]):
            raise SystemExit(f"{label}: update counts differ ({len(frames)} and {len(up['t'])})")
        heading_all = unwrap_heading(up["yaw"])
        for seg in sf.segments(STEER_RUN, label):
            n = int(seg["n_speed"])
            if n < MIN_UPDATES:
                continue
            start = int(np.searchsorted(up["t"], seg["t"][0]))
            if not np.isclose(up["t"][start], seg["t"][0]):
                raise SystemExit(f"{label}: segment start not found")
            sel = slice(start, start + n)
            inputs = []
            for k in range(n):
                mode = sf.mode_at(seg, k)
                inputs.append(
                    {
                        "throttle": mode == "throttle",
                        "brake": mode == "brake",
                        "steer": int(seg["u"][k]),
                    }
                )
            speed, heading = seg["v"][:n], heading_all[sel]
            pos, mov = frames.P[sel], frames.M[sel]
            out.append(
                {
                    "id": f"{label}-t{seg['t0']:.2f}",
                    "kind": "steering",
                    "capture": label,
                    "racer": "mario",
                    "coins": 0,
                    "surface": "road",
                    "cut_by_wall": bool(seg["cut_by_wall"]),
                    "fit_status": {
                        "steering": "held_out" if label in STEER_TEST else "in_sample",
                        "frames": "in_sample" if label in FRAMES_TRAIN else "held_out",
                        "speed_laws": "in_sample",
                    },
                    "steering_fit": "held_out" if label in STEER_TEST else "refit",
                    "seed": {
                        "speed": float(speed[0]),
                        "yaw_rate": float(seg["r"][0]),
                        "heading_deg": float(heading[0]),
                        "movement": [float(x) for x in mov[0]],
                    },
                    "inputs": inputs[1:],
                    "reference": reference_rows(speed, heading, pos, mov),
                }
            )
    return out


def window_updates(t, v, t0, t1, expected, skip_first=0):
    """Index range [a, b) of updates in the window and the seed index before the first response."""
    a = int(np.searchsorted(t, t0))
    b = min(int(np.searchsorted(t, t1)), len(v) - 1)
    for j in range(a, b):
        if abs(v[j] - v[j - 1] - expected(v[j - 1])) > 0.012:
            return j - 1, b
    return None


def speed_only(sid, kind, capture, racer, surface, v, throttle, brake, status):
    seed = float(v[0])
    return {
        "id": sid,
        "kind": kind,
        "capture": capture,
        "racer": racer,
        "coins": 0,
        "surface": surface,
        "cut_by_wall": False,
        "fit_status": status,
        "steering_fit": "refit",
        "seed": {"speed": seed, "yaw_rate": 0.0, "heading_deg": 0.0, "movement": [0.0, 0.0, 0.0]},
        "inputs": [{"throttle": throttle, "brake": brake, "steer": 0} for _ in range(len(v) - 1)],
        "reference": [{"frame": k, "values": {"speed": float(v[k])}} for k in range(1, len(v))],
    }


def longitudinal_scenarios():
    out = []
    status = {"speed_laws": "in_sample"}
    # held throttle from a near standstill
    for label, racer, wins in (
        ("mario-a", "mario", [(15.44, 23.94), (26.45, 28.05)]),
        ("baby-a", "baby_mario", [(3.48, 5.08), (19.60, 28.10)]),
    ):
        t, v, _ = bl.speed_updates(bl.ACCEL, label)
        for t0, t1 in wins:
            r = window_updates(t, v, t0, t1, lambda x: -(0.02 if x >= 0 else 0.05) * x)
            if r is None:
                continue
            seed, b = r
            vv = v[seed:b]
            # The window ends where the response leaves the throttle law: the key was released a
            # little before its logged time. This is an event cut, not a fit residual.
            rate, limit = (0.0105, 7.825) if racer == "mario" else (0.012, 7.7)
            for k in range(2, len(vv)):
                if abs(vv[k] - vv[k - 1] - rate * (limit - vv[k - 1])) > 0.012:
                    vv = vv[:k]
                    break
            if len(vv) >= MIN_UPDATES:
                out.append(
                    speed_only(
                        f"{label}-throttle-{t0:.2f}",
                        "throttle_start",
                        label,
                        racer,
                        "road",
                        vv,
                        True,
                        False,
                        status,
                    )
                )
    # brake held from rest (reverse run-ups) and from forward speed
    brake_status = {"speed_laws": "in_sample"}
    for run, label, phase, cap in bl.RUNUPS:
        t, v, t0, t1 = bl.window_data(run, label, phase, cap)
        r = window_updates(t, v, t0, t1, lambda x: -(0.02 if x >= 0 else 0.05) * x)
        if r is None:
            continue
        seed, b = r
        out.append(
            speed_only(
                f"{label}-{phase}",
                "reverse_runup",
                label,
                "mario",
                "road",
                v[seed:b],
                False,
                True,
                brake_status,
            )
        )
    for run, label, phase in bl.BRAKES:
        t, v, t0, t1 = bl.window_data(run, label, phase)
        r = window_updates(t, v, t0, t1, lambda x: -(0.02 if x >= 0 else 0.05) * x)
        if r is None:
            continue
        seed, b = r
        vv = v[seed:b]
        if len(vv) < MIN_UPDATES:
            continue
        out.append(
            speed_only(
                f"{label}-{phase}-{t0:.1f}",
                "brake",
                label,
                "mario",
                "unknown",
                vv,
                False,
                True,
                brake_status,
            )
        )
    return out


def label_surfaces(scenarios):
    """Mark brake windows the measured model assigns to an off-road surface."""
    model = json.loads((ROOT / "models/mk8dx-4.0.0-reverse-brake.v1.json").read_text())
    off = {
        (w["capture"], w["phase"])
        for w in model["measured"]["brake_from_forward"]["windows"]
        if abs(w.get("median_residual_vs_road_law", 0.0)) > 0.01
    }
    for s in scenarios:
        if s["kind"] == "brake":
            s["surface"] = (
                "off_road" if any(s["id"].startswith(f"{c}-{p}-") for c, p in off) else "road"
            )
            if s["surface"] == "off_road":  # the surface input of the model, per update
                for row in s["inputs"]:
                    row["surface"] = "off_road"


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    scenarios = steering_scenarios() + longitudinal_scenarios()
    label_surfaces(scenarios)
    header = {
        "record": "header",
        "version": 1,
        "synthetic": False,
        "game": "Mario Kart 8 Deluxe",
        "game_version": "4.0.0",
        "main_build_id": MAIN_BUILD_ID,
        "derived_from": [
            "captures/suyu-discovery-fw225-steering-v1 (a1 to a8)",
            "captures/suyu-discovery-fw225-brake-v1 (b1, e1, e2)",
            "captures/suyu-discovery-fw225-accel-v1 (mario-a, baby-a)",
        ],
        "note": "Reference values are copied from the raw captures; nothing is smoothed or adjusted. Scenario inputs come from key windows and response timing as in tools/steering_fit.py and tools/brake_law.py.",
        "scenarios": len(scenarios),
    }
    with args.out.open("w") as f:
        f.write(json.dumps(header) + "\n")
        for s in scenarios:
            f.write(json.dumps(s, separators=(",", ":")) + "\n")
    kinds = {}
    for s in scenarios:
        kinds[(s["kind"], s["surface"])] = kinds.get((s["kind"], s["surface"]), 0) + 1
    print(json.dumps({f"{k}/{s}": n for (k, s), n in kinds.items()}, indent=1))
    print("bytes", args.out.stat().st_size)


if __name__ == "__main__":
    main()
