#!/usr/bin/env python3
"""Export the boosts of a session as scenarios for the Rust kart model (TODO items 84 and 85). Read-only.

One scenario per boost of a run (the boost object's flag in the memory blocks; boosts less than MERGE updates apart are
one), seeded from the observed state PRE updates before it and run to TAIL updates after it, or to the first hit (a speed
drop above HIT in one update), whichever comes first. The inputs come from the key log at the input-path delay. The
surface of an update is "boost_panel" when the kart is on the ground and its footprint (the panel model) meets a panel of
the local collision mesh at the recorded position, else "off_road" when the game's stored surface factor (kart+1084) is
below 1, else "road". A run with no boost gives nothing.

Usage: panel_scenarios.py --run DIR --labels a,b,c --status in_sample|held_out --out FILE
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drift_scenarios as ds_out  # noqa: E402
import frames_check as fc  # noqa: E402
import heldout_scenarios as hs  # noqa: E402
import panel_contacts as pc  # noqa: E402
import panel_fit as pf  # noqa: E402
import steering_law as sl  # noqa: E402
from model_scenarios import MAIN_BUILD_ID, unwrap_heading  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PRE, TAIL, MERGE, MIN_UPDATES = 30, 40, 90, 60
HIT = 0.6  # a fall after a boost is at most 0.4 per update (with grass); a hit takes more


def build(run, label, status, triangles, delay_ms):
    data = sl.load(run, label)
    u = sl.updates(data)
    frames = fc.load(run, label)
    if len(frames) != len(u["t"]):
        raise SystemExit(f"{label}: update counts differ")
    block = pc.load(label, run)
    if block["object"] is None:
        raise SystemExit(f"{label}: the run has no record of the boost object")
    heading = unwrap_heading(u["yaw"])
    windows = {}
    for key, a, b in sl.key_windows(run, label, data["origin_ns"]):
        windows.setdefault(key, []).append((a, b))
    rows = hs.inputs_for(windows, u["t"], delay_ms / 1000.0)
    for a_q, _ in windows.get("q", []):
        k = int(np.searchsorted(u["t"], a_q + delay_ms / 1000.0))
        if 0 < k < len(rows):
            rows[k]["item"] = True

    # The block row nearest in time to each update, for the ground flag.
    near = np.clip(np.searchsorted(block["t"], u["t"]), 1, len(block["t"]) - 1)
    near -= u["t"] - block["t"][near - 1] < block["t"][near] - u["t"]
    h = np.radians(heading)
    forward = np.stack([np.sin(h), np.cos(h)], 1)
    law = json.loads(pf.MODEL.read_text())["parameters"]
    on = pf.footprint(u["pos"][:, [0, 2]], forward, law["footprint_half_length"], law["footprint_half_width"], triangles)
    on &= block["ground"][near]
    factor = ds_out.surface_labels(run, label, u["t"] + data["origin_ns"] / 1e9)
    for k in range(1, len(rows)):
        # inputs[k] drives the update that ends at k
        rows[k]["surface"] = "boost_panel" if on[k] else factor[k]

    boosts = []
    for a, b in pc.runs_of(block["object"]["active"] == 1):
        first, last = (int(np.searchsorted(u["t"], block["t"][i])) for i in (a, b))
        if boosts and first - boosts[-1][1] < MERGE:
            boosts[-1][1] = last
        else:
            boosts.append([first, last])
    out = []
    for n, (first, last) in enumerate(boosts):
        s = max(first - PRE, 1)
        e = min(last + TAIL, len(u["t"]) - 1)
        hit = np.flatnonzero(np.diff(u["speed"][s:e]) < -HIT)
        if len(hit):
            e = s + int(hit[0]) + 1
        if e - s < MIN_UPDATES:
            continue
        panel = any(r["surface"] == "boost_panel" for r in rows[s + 1 : e])
        item = any(r.get("item") for r in rows[s + 1 : e])
        # neither: a boost the model does not have (a coin gives a small one), reported apart
        kind = "boost_" + ("panel_and_mushroom" if panel and item else "panel" if panel else "mushroom" if item else "other")
        sc = hs.scenario(f"{label}-boost{n + 1}", kind, label, s, e, u, frames, heading, rows, delay_ms)
        sc["fit_status"] = {"steering": status, "boost": status}
        sc["surface"] = "road"
        sc["cut_by_hit"] = bool(len(hit))
        out.append(sc)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", required=True)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--status", required=True, choices=["in_sample", "held_out"])
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    delay = json.loads((ROOT / "models/mk8dx-4.0.0-input-path.v1.json").read_text())["parameters"]["delay_ms"]
    triangles = pf.panel_triangles()
    scenarios = [sc for label in args.labels.split(",") for sc in build(args.run, label, args.status, triangles, delay)]
    header = {"record": "header", "schema": "mk8lab-model-scenarios-v1", "synthetic": False, "game_version": "4.0.0",
              "main_build_id": MAIN_BUILD_ID, "run": Path(args.run).name, "labels": args.labels.split(",")}
    args.out.write_text("".join(json.dumps(x) + "\n" for x in [header] + scenarios))
    for sc in scenarios:
        on_panel = sum(r["surface"] == "boost_panel" for r in sc["inputs"])
        print(f"{sc['id']} {sc['kind']} updates {len(sc['inputs'])} on a panel {on_panel} cut by a hit {int(sc['cut_by_hit'])}")


if __name__ == "__main__":
    main()
