#!/usr/bin/env python3
"""Coordinate search of the drift path and yaw parameters on the FIT scenarios only (TODO 17.8).

MODEL v1 ONLY: does not apply to `models/mk8dx-4.0.0-drift.v2.json`, which `kart-dynamics` uses (report section "Drift model v2").
It refuses to run: the v1 file is no longer compiled in, so no trial value would change a score.

Runs `simulation-runner score` on a fit-only scenario file for each trial value of one parameter of
`models/mk8dx-4.0.0-drift.v1.json` (the checked-in file is rewritten at the end; the model is compiled in, so every
trial rebuilds). The objective is the mean of the fit group's heading, movement_x and movement_z RMSE, each divided by its value at the start. The held-out
scenarios are never opened here.

Usage: drift_tune.py --scenarios FIT.ndjson [--passes 2]
"""

import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "models/mk8dx-4.0.0-drift.v1.json"
PARAMS = [("path", "gain"), ("path", "approach"), ("yaw", "approach"), ("yaw", "jump_per_stick")]


def score(scen):
    subprocess.run(["cargo", "build", "-q", "-p", "simulation-runner"], cwd=ROOT, check=True)
    out = subprocess.run([str(ROOT / "target/debug/simulation-runner"), "score", scen, "/tmp/drift-tune.json"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    vals = {}
    for line in out.splitlines():
        m = re.match(r"\s+model\s+(\w+)\s+\S+\s+(\S+)", line)
        if m:
            vals[m.group(1)] = float(m.group(2))
    return vals


def main():
    raise SystemExit("drift_tune.py belongs to drift model v1, which kart-dynamics no longer compiles in")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scenarios", required=True)
    ap.add_argument("--passes", type=int, default=2)
    args = ap.parse_args()
    doc = json.loads(MODEL.read_text())
    base = score(args.scenarios)
    keys = ("heading_deg", "movement_x", "movement_z")

    def obj(v):
        return sum(v[k] / base[k] for k in keys) / len(keys)

    best = obj(base)
    print("start", {k: round(base[k], 4) for k in keys})
    for _ in range(args.passes):
        for sect, name in PARAMS:
            cur = doc["parameters"][sect][name]
            for f in (0.7, 0.85, 1.15, 1.3):
                trial = cur * f if abs(cur) > 1e-9 else f
                doc["parameters"][sect][name] = trial
                MODEL.write_text(json.dumps(doc, indent=1) + "\n")
                v = score(args.scenarios)
                o = obj(v)
                if o < best - 1e-4:
                    best, cur = o, trial
                    print(f"  {sect}.{name} = {trial:.4f}  objective {o:.4f}  heading {v['heading_deg']:.3f} mx {v['movement_x']:.3f}")
            doc["parameters"][sect][name] = cur
            MODEL.write_text(json.dumps(doc, indent=1) + "\n")
    print("final objective", round(best, 4))


if __name__ == "__main__":
    main()
