#!/usr/bin/env python3
"""Fit the off-road (grass) laws from the development capture and publish the surface model.

Read-only on the capture. Updates are taken from phases of the grass plan (tools/plans/surface-v1.json)
that were run on the grass, away from key edges (0.15 s after a phase starts and the steady-update
rule of surface_scan), and compared with the checked-in road laws:

  throttle      dv = rate * (scale * limit - v)           scale fitted with the road rate fixed
  brake         dv = brake_rate * (-cap - v) + extra      extra is the median offset from the road law
  coast         dv = -(1 - (1 - drag_road) * f) * v       f fitted per direction, pooled to one value
  reverse step  dv = brake law + step                     both keys in reverse
  overspeed     dv = -k * v while throttle is held and v is above the grass limit (the kart came
                from the road at speed); fitted on the updates of the entry crossing

Only the development capture `gdev` enters the fit. Usage: surface_fit.py publish --out FILE
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steering_law as sl  # noqa: E402
import surface_scan as ss  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "captures/suyu-discovery-fw225-surface-v1"
RATE, LIMIT, BRAKE_RATE, CAP, DRAG_F, DRAG_R = 0.0105, 7.825, 0.014, 4.0, 0.02, 0.05
PHASES = {
    "throttle": {"g_throttle_from_rest", "g_throttle2", "g_throttle3", "g_run1"},
    "brake_rev": {"g_reverse", "g_reverse2"},
    "brake_fwd": {"g_brake_forward"},
    "coast_fwd": {"g_coast"},
    "coast_rev": {"g_reverse_coast", "g_rest2", "g_rest3"},
    "both_rev": {"g_both_in_reverse"},
}


def overspeed(label="gdev"):
    """Throttle updates above the grass limit right after the crossing: dv = -k v."""
    _, pos, v, res, cls, ok = ss.scan(f"{RUN.relative_to(ROOT)}:{label}")
    up = sl.updates(sl.load(RUN, label))
    dv = np.diff(up["speed"])
    limit = 0.4955 * LIMIT
    m = ok & (cls == "throttle_fwd") & (v > limit + 0.05) & (res < -0.06)
    k = float(-(v[m] * dv[m]).sum() / (v[m] ** 2).sum())
    return {"updates": int(m.sum()), "decay": k, "rms": float(np.sqrt(np.mean((dv[m] + k * v[m]) ** 2))), "speed_range": [float(v[m].min()), float(v[m].max())]}


def selected(label="gdev"):
    _, pos, v, res, cls, ok = ss.scan(f"{RUN.relative_to(ROOT)}:{label}")
    data = sl.load(RUN, label)
    up = sl.updates(data)
    t = up["t"][:-1]
    dv = np.diff(up["speed"])
    phases = [json.loads(line) for line in open(RUN / f"{label}.controls.ndjson")]
    out = {}
    for name, names in PHASES.items():
        m = np.zeros(len(t), bool)
        for q in phases:
            if q["phase"] in names:
                t0 = (q["begin_ns"] - data["origin_ns"]) / 1e9
                m |= (t >= t0 + 0.15) & (t < t0 + q["intended_s"])
        out[name] = (v[m & ok], dv[m & ok])
    return out


def fit(label="gdev"):
    d = selected(label)
    x, y = d["throttle"]
    limit_fixed_rate = float(np.mean(y / RATE + x))
    scale = limit_fixed_rate / LIMIT
    extras, n_brake = [], 0
    for key in ("brake_rev", "brake_fwd"):
        x, y = d[key]
        extras.append(y - BRAKE_RATE * (-CAP - x))
        n_brake += len(x)
    extra = float(np.median(np.concatenate(extras)))
    factors = {}
    for key, drag in (("coast_fwd", DRAG_F), ("coast_rev", DRAG_R)):
        x, y = d[key]
        sel = np.abs(x) > 0.05
        k = float(-(x[sel] * y[sel]).sum() / (x[sel] ** 2).sum())  # total off-road drag
        factors[key] = {"drag": k, "factor": (1 - k) / (1 - drag), "updates": int(sel.sum())}
    x, y = d["both_rev"]
    step = y - (BRAKE_RATE * (-CAP - x) + extra)
    return {
        "throttle": {
            "updates": int(len(d["throttle"][0])),
            "limit_fixed_rate": limit_fixed_rate,
            "limit_scale": scale,
            "residual_rms_at_fitted_scale": float(np.sqrt(np.mean((d["throttle"][1] - RATE * (limit_fixed_rate - d["throttle"][0])) ** 2))),
        },
        "brake": {"updates": n_brake, "extra": extra, "cap": CAP - extra / BRAKE_RATE},
        "coast": factors,
        "reverse_throttle_step": {"updates": int(len(x)), "mean": float(step.mean()), "sd": float(step.std())},
        "overspeed": overspeed(label),
    }


def publish(out):
    m = fit()
    road = json.loads((ROOT / "models/mk8dx-4.0.0-longitudinal.v1.json").read_text())
    coast_factor = float(np.mean([m["coast"]["coast_fwd"]["factor"], m["coast"]["coast_rev"]["factor"]]))
    doc = {
        "id": "mk8dx-4.0.0-surface-v1",
        "version": 1,
        "game": road["game"],
        "game_version": road["game_version"],
        "main_build_id": road["main_build_id"],
        "synthetic": False,
        "scope": "Mario Kart Stadium Time Trial, 150cc, Mario, standard kart, tires and glider, zero coins, grass (the infield beside the straight), keyboard keys. The model gives the change of the road laws on grass; the game world decides which surface the kart is on.",
        "step": {"update_rate_hz": 60},
        "law": {
            "throttle": "forward throttle on grass: v = v + rate * (limit_scale * limit - v), the road rate and a limit multiplied by limit_scale (about one half)",
            "brake": "while s is held on grass: v = v + brake_rate * (-cap - v) + brake_extra, which gives a cap of about -2.0",
            "coast": "no key on grass: the road coast factor (1 - drag) is multiplied by coast_factor each update (forward drag 0.0396, reverse 0.0692)",
            "overspeed": "throttle held on grass while v is above the grass limit: v = v - overspeed_decay * v (about the road coast drag), not the throttle law",
            "reverse_throttle": "a held while v < 0 on grass: v = v + reverse_throttle_step; with both keys the brake term is added",
            "steering": "unchanged: the steering law, the turn drag and the lateral persistence of the road were assumed on grass (peak yaw rate ratio 1.00 in two taps)",
        },
        "parameters": {
            "throttle_limit_scale": m["throttle"]["limit_scale"],
            "brake_extra": m["brake"]["extra"],
            "coast_factor": coast_factor,
            "reverse_throttle_step": m["reverse_throttle_step"]["mean"],
            "overspeed_decay": m["overspeed"]["decay"],
        },
        "measured": m,
        "not_covered": [
            "Surfaces other than the Stadium grass (dirt, sand, snow, water, boost pads and other courses)",
            "Forward throttle with the brake held on grass (assumed additive)",
            "Baby Mario and other racers and equipment (the limit scale is measured for Mario only)",
            "The reverse throttle step on grass alone (derived from both keys in reverse, 38 updates)",
            "Steering, turn drag and lateral persistence on grass beyond two taps at speed 2 to 5",
            "How the speed changes at the road edge beyond the observed instant switch of the laws",
        ],
        "evidence": [
            "captures/suyu-discovery-fw225-surface-v1/gdev (phases of tools/plans/surface-v1.json)",
            "tools/surface_fit.py publish (this file)",
        ],
    }
    Path(out).write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps({**doc["parameters"], "coast": m["coast"]}, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["publish"])
    ap.add_argument("--out", type=Path, required=True)
    publish(ap.parse_args().out)


if __name__ == "__main__":
    main()
