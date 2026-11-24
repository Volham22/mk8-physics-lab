#!/usr/bin/env python3
"""Export the held-out validation captures (h1 to h3) as scenarios for the Rust kart model.

Read-only. None of these captures was used to fit any law. The input of every update comes from the
logged key events, not from the response, which tests the input path as well as the laws:

    input of update k = keys held at (observation time of update k) - LAG / 60 s

LAG is fixed before scoring (default 1, the one-update key lag assumed so far) and is not tuned on
these captures. The sweep `--lag 0` and `--lag 2` only reports sensitivity.

Scenario kinds:
* `heldout_free`: the whole road part of a capture from rest, seeded at update 0, so the model
  runs open loop on the key log alone.
* `heldout_window`: windows of WINDOW updates seeded from the observed state, which limits how
  far an early error carries (the existing scenarios are of this kind).

Each capture is cut at the first event criterion of tools/steering_fit.py that applies: a wall hit
(a speed drop above 0.25 in one update, or a movement jump above 0.8 with the key state unchanged)
or a heading more than 45 degrees from the road axis. These are fixed event rules, not chosen from
residuals. Coins are taken as zero (see the note in the header).

Usage: heldout_scenarios.py --out experiments/mk8dx-4.0.0-heldout-scenarios.v1.ndjson [--lag 1]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frames_check as fc  # noqa: E402
import steering_law as sl  # noqa: E402
from model_scenarios import MAIN_BUILD_ID, reference_rows, unwrap_heading  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "captures/suyu-discovery-fw225-heldout-v1"
LABELS = ("h1", "h2", "h3")
WINDOW = 120
MIN_UPDATES = 20
STEER = {"Left": 1, "Right": -1}


def cut_index(u, frames):
    """Update index of the first wall or off-axis event, or the capture length."""
    v = u["speed"]
    drop = np.where(np.diff(v) < -0.25)[0]
    jump = np.where(np.linalg.norm(np.diff(frames.M, axis=0)[:, [0, 2]], axis=1) > 0.8)[0]
    dev = np.where(np.abs(sl.wrap(u["yaw"] - 180.0)) > 45.0)[0]
    firsts = [int(x[0]) for x in (drop, jump, dev) if len(x)]
    return min([len(v), *firsts])


def inputs_for(windows, t, lag):
    times = t - lag / 60.0
    held = lambda key: np.zeros(len(t), bool) if key not in windows else np.logical_or.reduce(
        [(times >= a) & (times < b) for a, b in windows[key]]
    )
    thr, brk = held("a"), held("s")
    steer = held("Left").astype(int) - held("Right").astype(int)
    return [
        {"throttle": bool(thr[k]), "brake": bool(brk[k]), "steer": int(steer[k])}
        for k in range(len(t))
    ]


def both_in_reverse(rows, speed, a, b):
    """True if both keys are held while the kart moves backwards in updates a..b (an input regime)."""
    return any(
        rows[k]["throttle"] and rows[k]["brake"] and speed[k] < -0.05 for k in range(a, min(b, len(rows)))
    )


def scenario(sid, kind, label, s, e, u, frames, heading, rows, lag):
    pos, mov = frames.P[s:e], frames.M[s:e]
    yaw_rate = float(sl.wrap(heading[s] - heading[s - 1])) if s > 0 else 0.0
    return {
        "id": sid,
        "kind": kind,
        "capture": label,
        "racer": "mario",
        "coins": 0,
        "surface": "road",
        "cut_by_wall": False,
        "key_lag_updates": lag,
        "fit_status": {"steering": "held_out", "frames": "held_out", "speed_laws": "held_out"},
        "steering_fit": "refit",
        "seed": {
            "speed": float(u["speed"][s]),
            "yaw_rate": yaw_rate,
            "heading_deg": float(heading[s]),
            "movement": [float(x) for x in mov[0]],
        },
        "inputs": rows[s + 1 : e],
        "reference": reference_rows(u["speed"][s:e], heading[s:e], pos, mov),
    }


def build(lag, kinds):
    out = []
    for label in LABELS:
        data = sl.load(RUN, label)
        u = sl.updates(data)
        frames = fc.load(RUN, label)
        if len(frames) != len(u["t"]):
            raise SystemExit(f"{label}: update counts differ")
        end = cut_index(u, frames)
        heading = unwrap_heading(u["yaw"])
        windows = {}
        for key, a, b in sl.key_windows(RUN, label, data["origin_ns"]):
            windows.setdefault(key, []).append((a, b))
        rows = inputs_for(windows, u["t"], lag)
        suffix = "" if lag == 1 else f"-lag{lag}"
        if "free" in kinds:
            out.append(
                scenario(f"{label}-free{suffix}", "heldout_free" + suffix.replace("-", "_"), label,
                         0, end, u, frames, heading, rows, lag)
            )
        if "window" in kinds:
            first = next((k for k, r in enumerate(rows) if r["throttle"] or r["brake"]), 0)
            # A free run cut at the first update with both keys held in reverse, an input-regime
            # rule declared before scoring (the model assumes the brake law alone there).
            pre = next((k for k in range(end - 1) if both_in_reverse(rows, u["speed"], k, k + 1)), end)
            if lag == 1 and pre < end:
                out.append(scenario(f"{label}-free-pre-both", "heldout_free_pre_both", label, 0, pre,
                                    u, frames, heading, rows, lag))
            for s in range(max(first - 1, 1), end - MIN_UPDATES, WINDOW):
                e = min(s + WINDOW + 1, end)
                if e - s > MIN_UPDATES:
                    kind = "heldout_window" + suffix.replace("-", "_")
                    if both_in_reverse(rows, u["speed"], s, e):
                        kind += "_both_keys_reverse"
                    out.append(scenario(f"{label}-w{s}{suffix}", kind, label, s, e, u, frames, heading, rows, lag))
        print(label, "updates", len(u["t"]), "cut at", end, "z", round(float(u["pos"][min(end, len(u["t"])) - 1, 2])))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--lag", type=int, default=1)
    ap.add_argument("--sweep", action="store_true", help="also add free runs at lag 0 and 2")
    args = ap.parse_args()
    scenarios = build(args.lag, ("free", "window"))
    if args.sweep:
        for lag in (0, 2):
            scenarios += build(lag, ("free",))
    header = {
        "record": "header",
        "version": 1,
        "synthetic": False,
        "game": "Mario Kart 8 Deluxe",
        "game_version": "4.0.0",
        "main_build_id": MAIN_BUILD_ID,
        "derived_from": ["captures/suyu-discovery-fw225-heldout-v1 (h1, h2, h3)"],
        "note": "Held-out captures: no law was fitted on them. Inputs come from the key log with a fixed lag, not from the response. Coins are taken as 0 although the HUD showed 1 coin at the end of h1 and h3 (pickup time unknown), which changes the throttle limit by 0.05 at most. Reference values are copied from the raw captures.",
        "scenarios": len(scenarios),
    }
    with args.out.open("w") as f:
        f.write(json.dumps(header) + "\n")
        for s in scenarios:
            f.write(json.dumps(s, separators=(",", ":")) + "\n")
    print("scenarios", len(scenarios))


if __name__ == "__main__":
    main()
