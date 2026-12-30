#!/usr/bin/env python3
"""Offline fits behind the drift model changes of TODO items 23 and 24 (report section "Drift stick response and release").

MODEL v1 ONLY: does not apply to `models/mk8dx-4.0.0-drift.v2.json`, which `kart-dynamics` uses (report section "Drift model v2").

Reads `simulation-runner dump` of the fit scenarios (`u*` of `experiments/mk8dx-4.0.0-drift-scenarios.v1.ndjson`) and fits, on
the fit set only, each by a grid search that drives the law with the RECORDED other channels (open loop):

  path     pr' = pr + a (yaw + g (slip - target(x)) - pr), target(x) the steady slip by stick; grid over (a, g)
  yaw      r' = r + j (x - x_prev) + a (T(x) - r); grid over (j, a); T(x) the steady yaw table of the model
  release  yaw template (median over the fit windows with a neutral stick after the release)

It prints the best values and the held-out (`v*`) and `e*` errors; it does NOT write the model file (the values are copied by
hand into `models/mk8dx-4.0.0-drift.v1.json`, and the lateral persistence and boost ramp are scanned with the Rust scorer,
see the report). Needs `cargo build -p simulation-runner`. The superseded 17.8 fitter is `tools/drift_fit.py`.

Usage: drift_fit_23_24.py
"""

import json
import subprocess
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
FIT = "experiments/mk8dx-4.0.0-drift-scenarios.v1.ndjson"
EVAL = "experiments/mk8dx-4.0.0-drift-eval-scenarios.v1.ndjson"
SLIP_TARGET = ([-1, -0.5, 0, 0.5, 1], [45.2, 46.0, 47.85, 48.4, 50.5])  # fit-set steady slips by stick (17.5)
YAW_TARGET = ([-1, -0.5, 0, 0.5, 1], [0.3054, 0.4375, 0.8324, 0.9688, 1.3255])
wrap = lambda a: (a + 180) % 360 - 180  # noqa: E731


def load(scen, prefix):
    rows = [json.loads(line) for line in open(ROOT / scen)][1:]
    out = []
    for s in rows:
        if not s["id"].startswith(prefix):
            continue
        dump = subprocess.run([str(ROOT / "target/debug/simulation-runner"), "dump", str(ROOT / scen), s["id"]], capture_output=True, text=True, check=True).stdout.splitlines()[1:]
        d = np.array([[float(x) for x in line.split()] for line in dump])
        inp = s["inputs"]
        side = next((inp[k]["steer"] for k in range(5, 23) if inp[k]["steer"]), 0)
        x = np.array([i["steer"] * side * (0.5 if i.get("stick_scale") else 1) for i in inp])
        path = np.degrees(np.arctan2(d[:, 5], d[:, 6]))
        out.append({"id": s["id"], "x": x, "held": np.array([i["drift"] for i in inp]), "yaw": side * wrap(np.diff(d[:, 1])), "pr": side * wrap(np.diff(path)), "slip": side * wrap(d[:, 1] - path)})
    return out


def path_err(f, a, g, k0=22):
    e = np.where(f["held"])[0].max()
    slip, pr, err = f["slip"][k0], f["pr"][k0 - 1], []
    for k in range(k0, e):
        slip += f["yaw"][k]
        pr += a * (f["yaw"][k] + g * (slip - np.interp(f["x"][k], *SLIP_TARGET)) - pr)
        slip -= pr
        err.append(slip - f["slip"][k + 1])
    return np.array(err)


def yaw_err(f, j, a, k0=25):
    e = np.where(f["held"])[0].max()
    r, err = f["yaw"][k0 - 1], []
    for k in range(k0, e):
        r += j * (f["x"][k] - f["x"][k - 1]) + a * (np.interp(f["x"][k], *YAW_TARGET) - r)
        err.append(r - f["yaw"][k])
    return np.array(err)


def release_template(fs, length=30):
    rows = []
    for f in fs:
        e = np.where(f["held"])[0].max() + 1
        if e + 10 < len(f["yaw"]) and not f["x"][e:e + 10].any():
            y = np.full(length, np.nan)
            seg = f["yaw"][e:e + length]
            y[:len(seg)] = seg
            rows.append(y)
    return np.nanmedian(np.array(rows), axis=0)


def main():
    fit, held, ev = load(FIT, "u"), load(FIT, "v"), load(EVAL, "e")
    rms = lambda fs, fn, *p: float(np.sqrt(np.mean(np.concatenate([fn(f, *p) for f in fs]) ** 2)))  # noqa: E731
    best = min((rms(fit, path_err, a, g), a, g) for a in np.arange(0.12, 0.4, 0.02) for g in np.arange(0.04, 0.09, 0.005))
    print("path   best (rms, a, g)", best, "held out", rms(held, path_err, best[1], best[2]))
    yfit = lambda f, j, a: yaw_err(f, j, a)  # noqa: E731
    best_y = min((rms(fit, yfit, j, a), j, a) for j in np.arange(0, 1.01, 0.05) for a in np.arange(0.04, 0.2, 0.01))
    print("yaw    best (rms, j, a)", best_y, "held out", rms(held, yfit, best_y[1], best_y[2]), "e*", rms(ev, yfit, best_y[1], best_y[2]))
    print("release yaw template (drift frame):", np.round(release_template(fit), 3).tolist())


if __name__ == "__main__":
    main()
