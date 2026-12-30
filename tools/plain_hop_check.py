#!/usr/bin/env python3
"""Slip after a hop without a stick (TODO item 70): the captures against one or two builds of simulation-runner.

Read-only. Takes the `h` windows whose first steering key comes 15 updates or more after the press, runs the model from the
observed state 6 updates before the press (tools/drift_scenarios.py) and compares the slip, the angle from the direction of
travel to the chassis, from the landing to 60 updates later.

Usage: plain_hop_check.py --runner PATH [--runner PATH] captures/DIR:LABEL,LABEL ...
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drift_scenarios as ds  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HEADER = ROOT / "experiments/mk8dx-4.0.0-drift-stage-scenarios.v1.ndjson"
LANDING, SPAN = 14, 60


def dump(runner, path, name):
    out = subprocess.run([runner, "dump", path, name], capture_output=True, text=True, check=True).stdout
    return np.array([[float(x) for x in line.split()] for line in out.splitlines()[1:]])


def slip(d, heading, x, z):
    return (d[:, heading] - np.degrees(np.arctan2(d[:, x], d[:, z])) + 180) % 360 - 180


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runner", action="append", required=True)
    ap.add_argument("captures", nargs="+")
    args = ap.parse_args()
    head = HEADER.open().readline()
    for spec in args.captures:
        run, labels = spec.split(":")
        for label in labels.split(","):
            for s in ds.build(ROOT / run, label, "drift_other", 60, True):
                rows, press = s["inputs"], s["windows"][0]["press"]
                stick = next((k - press for k in range(press, len(rows)) if rows[k]["steer"]), None)
                if stick is None or stick <= LANDING:
                    continue
                with tempfile.NamedTemporaryFile("w", suffix=".ndjson") as f:
                    f.write(head + json.dumps(s) + "\n")
                    f.flush()
                    runs = [dump(r, f.name, s["id"]) for r in args.runner]
                part = slice(press + LANDING, press + LANDING + SPAN)
                game = slip(runs[0], 1, 5, 6)[part]
                print(f"{s['id']}: first stick {stick} updates after h, speed {runs[0][press, 3]:.2f}")
                print("   game  ", np.round(game[::5], 1))
                for r, d in zip(args.runner, runs):
                    model = slip(d, 2, 7, 8)[part]
                    print("   model ", np.round(model[::5], 1), f"slip RMSE {np.sqrt(np.mean((model - game) ** 2)):.2f}  {Path(r).name}")


if __name__ == "__main__":
    main()
