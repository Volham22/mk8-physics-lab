#!/usr/bin/env python3
"""Export drift windows as scenarios for the Rust kart model (TODO 17.8 to 17.10).

Read-only. One scenario per `h` window of a capture: seeded from the observed state 6 updates before the press and run to
the release plus TAIL updates or to the first wall event (a speed drop above 0.25 in one update or a movement jump above 0.8),
whichever comes first. The input of every update comes from the key log at the 22.5 ms input-path delay (`drift` is
`h` held, `stick_scale` 0.5 for the `d` modifier). `--no-drift` writes the same windows with the drift flags removed: the
ground model alone, which is the baseline the drift model has to beat. The reference values are copied from the capture.

Usage: drift_scenarios.py --out FILE --set fit|heldout|charge|all [--no-drift] [--tail 45]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drift_law as dl  # noqa: E402
import frames_check as fc  # noqa: E402
import heldout_scenarios as hs  # noqa: E402
import wall_events as we  # noqa: E402
import steering_law as sl  # noqa: E402
from model_scenarios import MAIN_BUILD_ID, unwrap_heading  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SETS = {
    "fit": [("captures/suyu-discovery-fw225-drift-v2", ["uA"]), ("captures/suyu-discovery-fw225-drift-v3", ["uB", "uC", "uD", "uE", "uF", "uG", "uH"])],
    "heldout": [("captures/suyu-discovery-fw225-drift-v3", [f"v{c}" for c in "ABCDEFGH"])],
}
PRE = 6


def wall_event(u, frames, start, stop, key_list=(), origin_s=0.0):
    """First contact in [start, stop): by the classes of tools/wall_events.py (a hop landing or a charge or boost
    transient does not end a window), or the legacy first speed drop above 0.25 or movement jump above 0.8."""
    if hs.CUT_RULE == "classes":
        return we.first_contact(frames, key_list, origin_s, start, stop, speed=u["speed"])
    v = u["speed"]
    drop = np.where(np.diff(v[start:stop]) < -0.25)[0]
    jump = np.where(np.linalg.norm(np.diff(frames.M[start:stop], axis=0)[:, [0, 2]], axis=1) > 0.8)[0]
    cands = [int(x[0]) + start for x in (drop, jump) if len(x)]
    return min(cands) if cands else stop


def build(run, label, kind, tail, drift):
    data = sl.load(run, label)
    u = sl.updates(data)
    frames = fc.load(run, label)
    if len(frames) != len(u["t"]):
        return []
    heading = unwrap_heading(u["yaw"])
    key_list = sl.key_windows(run, label, data["origin_ns"])
    origin_s = data["origin_ns"] / 1e9
    windows = {}
    for key, a, b in key_list:
        windows.setdefault(key, []).append((a, b))
    delay = json.loads((ROOT / "models/mk8dx-4.0.0-input-path.v1.json").read_text())["parameters"]["delay_ms"]
    rows = hs.inputs_for(windows, u["t"], delay / 1000.0)
    if drift:
        hs.add_drift_inputs(rows, windows, u["t"], delay / 1000.0)
    out = []
    for n, w in enumerate(dl.cut(str(run), label)):
        s = max(w["i_press"] - PRE, 1)
        e = wall_event(u, frames, w["i_press"], min(w["i_release"] + tail, len(u["t"]) - 1), key_list, origin_s) + 1
        if e - s < 40:
            continue
        sc = hs.scenario(f"{label}-drift" if n == 0 else f"{label}-drift{n + 1}", kind, label, s, e, u, frames, heading, rows, delay)
        sc["fit_status"] = {"steering": hs.STATUS, "frames": hs.STATUS, "speed_laws": hs.STATUS, "drift": kind.split("_")[-1]}
        out.append(sc)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--set", default="all", choices=["fit", "heldout", "all", "none"])
    ap.add_argument("--extra", action="append", default=[], help="RUN:LABEL,LABEL of further captures, kind 'drift_other'")
    ap.add_argument("--no-drift", action="store_true")
    ap.add_argument("--tail", type=int, default=45)
    ap.add_argument("--status", default="held_out")
    ap.add_argument("--cut-rule", choices=["classes", "legacy"], default="classes")
    args = ap.parse_args()
    hs.CUT_RULE = args.cut_rule
    scenarios = []
    for name in ("fit", "heldout") if args.set == "all" else (() if args.set == "none" else (args.set,)):
        hs.STATUS = "in_sample" if name == "fit" else "held_out"
        for run, labels in SETS[name]:
            for label in labels:
                scenarios += build(ROOT / run, label, f"drift_{name}", args.tail, not args.no_drift)
    for spec in args.extra:
        run, labels = spec.split(":")
        hs.STATUS = args.status
        for label in labels.split(","):
            scenarios += build(ROOT / run, label, "drift_other", args.tail, not args.no_drift)
    header = {
        "record": "header", "version": 1, "synthetic": False, "game": "Mario Kart 8 Deluxe", "game_version": "4.0.0",
        "main_build_id": MAIN_BUILD_ID, "derived_from": ["drift captures (see the report sections of items 17.5 to 17.9)"],
        "key_input": "key delay from models/mk8dx-4.0.0-input-path.v1.json",
        "note": "Drift windows seeded 6 updates before the h press. Left drifts u* are the fit set (in sample), Right drifts v* the held-out set. " + ("Drift flags removed (ground model only)." if args.no_drift else ""),
        "scenarios": len(scenarios),
    }
    with args.out.open("w") as f:
        f.write(json.dumps(header) + "\n")
        for sc in scenarios:
            f.write(json.dumps(sc, separators=(",", ":")) + "\n")
    print("scenarios", len(scenarios), [s["id"] + ":" + str(len(s["inputs"])) for s in scenarios][:20])


if __name__ == "__main__":
    main()
