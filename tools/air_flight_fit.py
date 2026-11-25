#!/usr/bin/env python3
"""Fit and score the horizontal law in flight (TODO item 19, item 1 of the closing list).

Read-only on the captures. Clean flights are taken from the Excitebike lane captures:

  take-off   the first update, inside a height-above-the-crawled-road run, whose vertical
             movement fell by more than 0.1 from the previous update (on a steep ramp the kart
             first rides the face for several updates with the vertical movement flat);
  end        the update before the first one whose vertical step is more than 0.5 away from
             gravity (a contact: landing, bump, or a merged read), so only airborne updates stay;
  kept       flights of at least 8 updates that stay within 1.5 units of the lane x = -462 (the
             scenario builder may widen this to keep the steering flights); flights
             that repeat an earlier one exactly (the same plan replayed on the same launch gives
             identical numbers) count once.

Horizontal law candidates are free-run from the last ground update, driven by the key log at the
fixed input delay, and scored on the horizontal movement |Mh| (native units per update) with
leave-one-capture-out (each capture's flights are predicted with parameters fitted on the others).
The winner is "the ground throttle/coast law until the apex of the flight plus C updates, then
a plain drag factor": the apex is My0 / |g| updates after take-off.

Usage: air_flight_fit.py [--write models/mk8dx-4.0.0-air.v1.json]
"""

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import heldout_scenarios as h  # noqa: E402
import takeoff_eval as te  # noqa: E402

GRAVITY = 0.1440741426201277
CAPTURES = [("captures/suyu-discovery-fw225-air-v1", x) for x in ("t1", "r1", "e1", "e2", "e3")]
CAPTURES += [("captures/suyu-discovery-fw225-air-v2", x) for x in ("n1", "n2", "n3")]
CAPTURES += [("captures/suyu-discovery-fw225-crest-restore-v1", x) for x in ("s1", "s2", "s3")]
# Captures used only to evaluate the frozen model (never fitted): the fresh session of the closing
# items of TODO 19, plans tools/plans/air-eval-v4.json frozen at the commit before they were recorded.
EVAL_CAPTURES = [
    ("captures/suyu-discovery-fw225-crest-restore-v1", x) for x in ("f1", "f2", "f3", "f4")
]
CRAWL = ("captures/suyu-discovery-fw225-air-v1", "crawl")
RATE, LIMIT = 0.0105, 7.825
# Updates after take-off during which the path still rotates toward the heading (ground frame law).
# Not fitted here: chosen on the position-x error of s1 and s3 (tools/air_scenarios.py --path-delay).
PATH_FREEZE_DELAY = 6


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


def road_function():
    return te.profile_function(h.fc.load(ROOT / CRAWL[0], CRAWL[1]))


def load(run, label):
    run = ROOT / run
    frames = h.fc.load(run, label)
    data = h.sl.load(run, label)
    u = h.sl.updates(data)
    windows = {}
    for key, a, b in h.sl.key_windows(run, label, data["origin_ns"]):
        windows.setdefault(key, []).append((a, b))
    return frames, u, h.inputs_for(windows, u["t"], 0.0225), h.unwrap_heading(u["yaw"])


def clean_flights(frames, road, lane_tolerance=1.5):
    """(takeoff, last_clean) update indices of the clean flights of one capture."""
    out = []
    M, P = frames.M, frames.P
    air = P[:, 1] - road(P[:, 2]) > 1.0
    for a, b in te.intervals(air, 12):
        takeoff = next((n for n in range(max(a, 1), b + 1) if M[n, 1] - M[n - 1, 1] < -0.1), None)
        if takeoff is None or np.ptp(P[takeoff - 1 : b + 1, 0]) > lane_tolerance:
            continue
        last = b
        for n in range(takeoff + 3, b + 1):
            if abs(M[n, 1] - M[n - 1, 1] + 0.145) > 0.5:
                last = n - 1
                break
        if last - takeoff + 1 >= 8:
            out.append((takeoff, last))
    return out


def collect():
    road = road_function()
    flights, seen = [], set()
    for run, label in CAPTURES:
        frames, u, inputs, heading = load(run, label)
        for takeoff, last in clean_flights(frames, road):
            key = tuple(np.round(frames.M[takeoff : takeoff + 6, 1], 3))
            if key in seen:
                continue
            seen.add(key)
            mh = np.hypot(frames.M[:, 0], frames.M[:, 2])
            flights.append(
                {
                    "capture": label,
                    "takeoff": takeoff,
                    "last": last,
                    "my0": float(frames.M[takeoff - 1, 1]),
                    "mh0": float(mh[takeoff - 1]),
                    "mh": mh[takeoff : last + 1],
                    "throttle": [bool(inputs[n]["throttle"]) for n in range(takeoff, last + 1)],
                }
            )
    return flights


def landing_ratios(min_grade_deg=10.0):
    """|M| a few updates after landing over the horizontal movement before it, for landings on an
    up-slope of at least min_grade_deg (the road rises along the movement). On flat ground the
    horizontal speed is kept (ratio 1.0); on a ramp face the 3D speed is kept instead."""
    road, seen, out = road_function(), set(), []
    for run, label in CAPTURES:
        frames, _u, _inputs, _heading = load(run, label)
        mh = np.hypot(frames.M[:, 0], frames.M[:, 2])
        for a, b in clean_flights(frames, road, 40.0):
            key = tuple(np.round(frames.M[a : b + 1].ravel(), 3))
            if key in seen:
                continue
            seen.add(key)
            z = frames.P[b + 1, 2]
            grade = np.degrees(np.arctan((road(z - 1) - road(z + 1)) / 2.0))
            n = next(
                (
                    n
                    for n in range(b + 2, b + 8)
                    if abs(frames.M[n, 1] - frames.M[n - 1, 1]) < 0.15
                    and abs(frames.M[n + 1, 1] - frames.M[n, 1]) < 0.15
                ),
                b + 3,
            )
            if grade >= min_grade_deg:
                out.append(float(np.linalg.norm(frames.M[n]) / mh[b]))
    return out


def apex_updates(my0):
    return max(my0, 0.0) / GRAVITY


def ground(m, thr):
    return m + RATE * (LIMIT - m) if thr else m * 0.98


def predict(flight, apex_delay, drag):
    m, out = flight["mh0"], []
    switch = apex_updates(flight["my0"]) + apex_delay
    for k, thr in enumerate(flight["throttle"]):
        m = ground(m, thr) if k < switch else m * drag
        out.append(m)
    return np.array(out) - flight["mh"]


def cost(params, flights):
    return rms(np.concatenate([predict(f, *params) for f in flights]))


def fit(flights):
    grid = [(c, d) for c in range(-5, 16) for d in np.arange(0.990, 1.0005, 0.0005)]
    return min(grid, key=lambda p: cost(p, flights))


def main():
    flights = collect()
    print(
        len(flights),
        "clean unique flights:",
        [(f["capture"], f["takeoff"], len(f["mh"])) for f in flights],
    )
    ground_only = rms(np.concatenate([predict(f, 1e9, 1.0) for f in flights]))
    best = fit(flights)
    held = []
    for cap in sorted({f["capture"] for f in flights}):
        train = [f for f in flights if f["capture"] != cap]
        test = [f for f in flights if f["capture"] == cap]
        p = fit(train)
        held.append(np.concatenate([predict(f, *p) for f in test]))
    held_rms = rms(np.concatenate(held))
    print(f"ground law only (current model): rms {ground_only:.3f}")
    print(
        f"apex + {best[0]} updates, then drag {best[1]:.4f}: in-sample rms {cost(best, flights):.3f}, leave-one-capture-out {held_rms:.3f}"
    )
    if "--write" in sys.argv:
        path = Path(sys.argv[sys.argv.index("--write") + 1])
        base = json.loads((ROOT / "models/mk8dx-4.0.0-gravity.v1.json").read_text())
        doc = {
            "id": "mk8dx-4.0.0-air-v1",
            "version": 1,
            "game": base["game"],
            "game_version": base["game_version"],
            "main_build_id": base["main_build_id"],
            "synthetic": False,
            "scope": "Excitebike Arena Time Trial, 150cc, Mario, standard kart, zero coins, lane x = -462, clean flights only (see tools/air_flight_fit.py).",
            "law": "While the kart is off the road the horizontal movement keeps its direction from path_freeze_delay_updates after take-off (steering turns the chassis only; before that the ground frame law still rotates the path) and its length follows the ground throttle and coast laws until apex_delay_updates after the apex of the flight (the apex is the vertical movement at take-off divided by gravity per update); from then on it is multiplied by drag_per_update every update and the throttle and coast laws do not act. Hypothesis: the physical cause (the remainder velocity damping of the game) is not established.",
            "parameters": {
                "apex_delay_updates": best[0],
                "drag_per_update": round(float(best[1]), 4),
                "path_freeze_delay_updates": PATH_FREEZE_DELAY,
                "landing_uphill_min_grade_deg": 10.0,
                "landing_uphill_speed_gain": 1.0,  # 1.071 offline (median), not adopted: see the report
            },
            "measured": {
                "flights": len(flights),
                "rms_horizontal_movement_ground_law_only": ground_only,
                "rms_horizontal_movement_in_sample": cost(best, flights),
                "rms_horizontal_movement_leave_one_capture_out": held_rms,
                "uphill_landings": len(landing_ratios()),
                "uphill_landing_ratio_median": float(np.median(landing_ratios())),
                "uphill_landing_ratio_range": [min(landing_ratios()), max(landing_ratios())],
            },
            "fit_captures": sorted(
                {f"{r}:{x}" for r, x in CAPTURES if x in {f["capture"] for f in flights}}
            ),
        }
        path.write_text(json.dumps(doc, indent=1) + "\n")
        print("wrote", path)


if __name__ == "__main__":
    main()
