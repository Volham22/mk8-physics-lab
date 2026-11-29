#!/usr/bin/env python3
"""Export the fresh wall evaluation session (TODO item 44, live session wall-eval-v1) as `wall_contact` scenarios.

The law (item 43) and the plans were frozen in the commit before these runs existed; none of these runs was used to fit or tune anything.
One scenario per run: the first candidate contact event matched to a steep mesh triangle within 20 units (events without a wall are listed and
not scored). Plain hits are seeded 10 updates before the contact like the dev scenarios; a Mushroom hit is seeded 2 updates before the item key
so the boost state is simulated by the model; a drift hit is seeded 2 updates before the `h` press, so the hop and the drift run in the model
(the law does not end the drift at the wall: reported apart). Kinds: wall_contact, wall_contact_boost, wall_contact_drift.

Usage: wall_eval_scenarios.py --out experiments/mk8dx-4.0.0-wall-eval-scenarios.v1.ndjson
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
import wall_events as we  # noqa: E402
import wall_fit as wf  # noqa: E402
from model_scenarios import MAIN_BUILD_ID, unwrap_heading  # noqa: E402

RUN = hs.ROOT / "captures/suyu-discovery-fw225-wall-eval-v1"
PRE, POST = 10, 45


def build(delay_ms):
    tris, normals, _, _ = cg.load()
    out, skipped = [], []
    for p in sorted(RUN.glob("*.steer.ndjson")):
        label = p.name[: -len(".steer.ndjson")]
        data = sl.load(RUN, label)
        u = sl.updates(data)
        frames = fc.load(RUN, label)
        if len(frames) != len(u["t"]):
            skipped.append((label, "update counts differ"))
            continue
        hit = None
        for i in we.raw_events(frames):
            w = wa.wall_normal(frames.P[i], tris, normals)
            if w is not None:
                hit = (i, w[1])
                break
        if hit is None:
            skipped.append((label, "no event with a mesh wall within 20 units"))
            continue
        i, n3 = hit
        obs = wf.observe(frames, i, n3)
        if obs is None:
            skipped.append((label, "approach too slow to observe"))
            continue
        key_list = sl.key_windows(RUN, label, data["origin_ns"])
        windows = {}
        for key, a, b in key_list:
            windows.setdefault(key, []).append((a, b))
        rows = hs.inputs_for(windows, u["t"], delay_ms / 1000.0)
        hs.add_drift_inputs(rows, windows, u["t"], delay_ms / 1000.0)
        kind, s = "wall_contact", i - PRE
        for a_q, _ in windows.get("q", []):
            k_q = int(np.searchsorted(u["t"], a_q + delay_ms / 1000.0))
            if 0 < k_q < len(rows):
                rows[k_q]["item"] = True
                if label.startswith("ev-boost"):
                    kind, s = "wall_contact_boost", k_q - 2
        if label.startswith("ev-drift"):
            h_up = [k for k, r in enumerate(rows) if r.get("drift")]
            if h_up:
                kind, s = "wall_contact_drift", h_up[0] - 2
        e = min(i + POST + 1, len(u["t"]))
        if s < 1 or i - s < 3:
            skipped.append((label, "seed before the start"))
            continue
        heading = unwrap_heading(u["yaw"])
        sc = hs.scenario(f"wall-eval-v1-{label}-{i}", kind, label, s, e, u, frames, heading, rows, delay_ms)
        sc["fit_status"] = {"steering": "in_sample", "frames": "in_sample", "speed_laws": "in_sample", "wall": "fresh"}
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
              "derived_from": ["captures/suyu-discovery-fw225-wall-eval-v1 (plans frozen with the wall law at commit 3cf34d5)"],
              "key_input": f"key delay of {delay} ms",
              "note": "Fit status for the wall law: fresh (recorded after the law was committed). The steering, frame and speed laws saw other captures. skipped: " + json.dumps(skipped),
              "scenarios": len(scenarios)}
    args.out.write_text("\n".join([json.dumps(header), *[json.dumps(s, separators=(",", ":")) for s in scenarios]]) + "\n")
    print(len(scenarios), "scenarios; skipped:", skipped)


if __name__ == "__main__":
    main()
