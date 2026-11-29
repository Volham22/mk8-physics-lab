#!/usr/bin/env python3
"""Export the held-out wall events of item 37 as `wall_contact` scenarios for the fresh evaluation (TODO item 44).

The held-out split is taps-v1, late-v1, boost-v1, fresh-v1, paired-v2, drift-v4, drift-v5. These events were not used by any fit or by the
dev analysis. They are uncontrolled (the plans did not aim at a wall), and the wall law was frozen before this export was first run. The
responses come from the captures directly (equivalent to `wall_events.py --unseal-held-out`; the committed events file stays sealed).
Only wall events matched to a mesh wall within 20 units and seeded 10 updates before the contact are exported; events in drift or Mushroom
runs (drift-v4, drift-v5, boost-v1) are listed as not scored: a seed 10 updates before has no drift or boost state.

Usage: wall_heldout_scenarios.py --out experiments/mk8dx-4.0.0-wall-heldout-scenarios.v1.ndjson
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import course_geometry as cg  # noqa: E402
import frames_check as fc  # noqa: E402
import heldout_scenarios as hs  # noqa: E402
import steering_law as sl  # noqa: E402
import wall_analysis as wa  # noqa: E402
import wall_fit as wf  # noqa: E402
from model_scenarios import MAIN_BUILD_ID, unwrap_heading  # noqa: E402

EVENTS = hs.ROOT / "experiments/mk8dx-4.0.0-wall-events.v1.json"
NOT_SCORED_RUNS = ("drift-v4", "drift-v5", "boost-v1")
PRE, POST = 10, 45


def build(delay_ms):
    tris, normals, _, _ = cg.load()
    data = json.loads(EVENTS.read_text())
    held = set(data["split"]["held_out"])
    out, skipped = [], []
    for e in data["events"]:
        if e["split"] != "held_out" or e["class"] != "wall" or e["run"] not in held:
            continue
        tag = f"{e['run']}:{e['label']}:{e['update']}"
        if e["run"] in NOT_SCORED_RUNS:
            skipped.append((tag, "drift or Mushroom run: no drift or boost state in a seed"))
            continue
        run = hs.ROOT / "captures" / f"suyu-discovery-fw225-{e['run']}"
        i = e["update"]
        frames = fc.load(run, e["label"])
        w = wa.wall_normal(frames.P[i], tris, normals)
        if w is None:
            skipped.append((tag, "no mesh wall within 20 units"))
            continue
        obs = wf.observe(frames, i, w[1])
        if obs is None:
            skipped.append((tag, "approach too slow to observe"))
            continue
        d = sl.load(run, e["label"])
        u = sl.updates(d)
        if len(frames) != len(u["t"]):
            skipped.append((tag, "update counts differ"))
            continue
        s, end = i - PRE, min(i + POST + 1, len(u["t"]))
        if s < 1:
            skipped.append((tag, "seed before the start"))
            continue
        windows = {}
        for key, a, b in sl.key_windows(run, e["label"], d["origin_ns"]):
            windows.setdefault(key, []).append((a, b))
        rows = hs.inputs_for(windows, u["t"], delay_ms / 1000.0)
        hs.add_drift_inputs(rows, windows, u["t"], delay_ms / 1000.0)
        if any(r.get("drift") or r.get("item") for r in rows[s:end]):
            skipped.append((tag, "drift or item key inside the window"))
            continue
        sc = hs.scenario(f"{e['run']}-{e['label']}-{i}", "wall_contact", e["label"], s, end, u, frames, unwrap_heading(u["yaw"]), rows, delay_ms)
        sc["fit_status"] = {"steering": "held_out", "frames": "in_sample", "speed_laws": "in_sample", "wall": "held_out"}
        sc["contact"] = {"update": i - s, "normal": obs["normal"]}
        sc["direction"], sc["x"] = obs["direction"], round(obs["x"], 4)
        out.append(sc)
    return out, skipped


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    delay = json.loads((hs.ROOT / "models/mk8dx-4.0.0-input-path.v1.json").read_text())["parameters"]["delay_ms"]
    scenarios, skipped = build(delay)
    header = {"record": "header", "version": 1, "synthetic": False, "game": "Mario Kart 8 Deluxe", "game_version": "4.0.0", "main_build_id": MAIN_BUILD_ID,
              "derived_from": ["held-out wall events of experiments/mk8dx-4.0.0-wall-events.v1.json (taps-v1, late-v1, fresh-v1, paired-v2)"],
              "key_input": f"key delay of {delay} ms",
              "note": "Uncontrolled events; held out for the wall law (frozen at 3cf34d5). skipped: " + json.dumps(skipped), "scenarios": len(scenarios)}
    args.out.write_text("\n".join([json.dumps(header), *[json.dumps(s, separators=(",", ":")) for s in scenarios]]) + "\n")
    print(len(scenarios), "scenarios;", len(skipped), "skipped")
    for s in skipped:
        print("  ", s)


if __name__ == "__main__":
    main()
