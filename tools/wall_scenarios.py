#!/usr/bin/env python3
"""Export wall contacts as scenarios for the Rust scorer (TODO item 43, scenario kind `wall_contact`).

One scenario per training contact of tools/wall_fit.py (dev wall events outside the drift runs and the `a` runs of wall-dev-v1): seeded
TAP_PRE updates before the contact update, run POST updates after it, inputs from the key log at the input-path delay. The scenario
carries `contact: {update, normal}`: the index of the input row whose step is the contact (the step from the last update before the
drop) and the horizontal wall normal on the road side from the mesh (tools/course_geometry.py). The scorer's `model` candidate ignores it
(that is the model before the law); the `wall_law` candidate applies kart_dynamics::WallLaw there.
Every scenario is labelled `in_sample` for the law: it is fitted on these events. Held-out events are never read.

Usage: wall_scenarios.py --out experiments/mk8dx-4.0.0-wall-dev-scenarios.v1.ndjson
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frames_check as fc  # noqa: E402
import heldout_scenarios as hs  # noqa: E402
import steering_law as sl  # noqa: E402
import wall_fit as wf  # noqa: E402
from model_scenarios import MAIN_BUILD_ID, unwrap_heading  # noqa: E402

PRE, POST = 10, 45


def build(delay_ms):
    out = []
    for r in wf.training():
        run = Path(r["run_dir"])
        label, i = r["label"], r["update"]
        data = sl.load(run, label)
        u = sl.updates(data)
        frames = fc.load(run, label)
        if len(frames) != len(u["t"]):
            print("skip", r["source"], "update counts differ")
            continue
        s, e = i - PRE, min(i + POST + 1, len(u["t"]))
        if s < 1 or e - s < 20:
            continue
        key_list = sl.key_windows(run, label, data["origin_ns"])
        windows = {}
        for key, a, b in key_list:
            windows.setdefault(key, []).append((a, b))
        rows = hs.inputs_for(windows, u["t"], delay_ms / 1000.0)
        hs.add_drift_inputs(rows, windows, u["t"], delay_ms / 1000.0)
        heading = unwrap_heading(u["yaw"])
        sc = hs.scenario(f"{r['source'].replace(':', '-')}", "wall_contact", label, s, e, u, frames, heading, rows, delay_ms)
        sc["fit_status"] = {"steering": "in_sample", "frames": "in_sample", "speed_laws": "in_sample", "wall": "in_sample"}
        sc["contact"] = {"update": i - s, "normal": r["normal"]}
        sc["direction"] = r["direction"]
        sc["x"] = round(r["x"], 4)
        out.append(sc)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--delay-ms", type=float)
    args = ap.parse_args()
    delay = args.delay_ms or json.loads((hs.ROOT / "models/mk8dx-4.0.0-input-path.v1.json").read_text())["parameters"]["delay_ms"]
    scenarios = build(delay)
    header = {"record": "header", "version": 1, "synthetic": False, "game": "Mario Kart 8 Deluxe", "game_version": "4.0.0",
              "main_build_id": MAIN_BUILD_ID, "derived_from": ["dev wall events of experiments/mk8dx-4.0.0-wall-events.v1.json (outside the drift runs)",
                                                             "captures/suyu-discovery-fw225-wall-dev-v1 (the `a` runs)"],
              "key_input": f"key delay of {delay} ms", "note": "Fit status: in_sample for the wall law (these are its training contacts). Normals from the Stadium mesh.",
              "scenarios": len(scenarios)}
    args.out.write_text("\n".join([json.dumps(header), *[json.dumps(s, separators=(",", ":")) for s in scenarios]]) + "\n")
    print(len(scenarios), "scenarios ->", args.out)


if __name__ == "__main__":
    main()
