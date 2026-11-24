#!/usr/bin/env python3
"""Fit the Mushroom law from the development captures and publish the boost model.

Read-only on the captures. Only bA, bB, bC and bD (tools/plans/boost-v1.json) enter the fit. For each
single use the boost start is the first update whose step exceeds the road throttle law by 0.1; the
quantities are

  accel_extra      mean step above the road throttle law while the speed rises to the cap
  cap_scale        mean plateau speed over the base limit 7.825
  duration         updates from the boost start to the first fall below the plateau (90)
  decay            mean step while the speed falls from the cap to 8.15
  floor_scale      speed at the end of the fall over the base limit (the lowest speed before the
                   throttle law resumes)
  start_delay      input rows between the row where the logged `q` press reaches the game, at the
                   input-path delay, and the first boosted row (the model's convention)

Usage: boost_fit.py publish --out FILE
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boost_scan as bs  # noqa: E402
import steering_law as sl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUN = "captures/suyu-discovery-fw225-boost-v1"
DEV = ("bA", "bB", "bC", "bD")
LIMIT = bs.LIMIT


def input_delay_s():
    return json.loads((ROOT / "models/mk8dx-4.0.0-input-path.v1.json").read_text())["parameters"]["delay_ms"] / 1000.0


def measure():
    extra, plateau, decay, floor, durations, delays, second = [], [], [], [], [], [], None
    for lab in DEV:
        up, presses = bs.load(RUN, lab)
        t, v = up["t"], up["speed"]
        dv = np.diff(v)
        th = bs.RATE * (LIMIT - v[:-1])
        info = bs.analyse(RUN, lab)[0] if lab != "bD" else None
        if lab == "bD":
            k0 = next(k for k in range(int(np.searchsorted(t, presses[0])), len(dv)) if dv[k] - th[k] > 0.1)
            ke = next(k for k in range(int(np.searchsorted(t, presses[1])), len(dv)) if dv[k] < -0.1)
            second = {"press2_to_end_updates": ke - int(np.searchsorted(t, presses[1])), "press1_to_end_updates": ke - int(np.searchsorted(t, presses[0]))}
        else:
            k0, ke = info["start"], info["end"]
            durations.append(ke - k0)
        kp = next(k for k in range(k0, k0 + 60) if v[k] > 9.3)
        extra += list(dv[k0 : kp - 1] - th[k0 : kp - 1])
        plateau += list(v[kp + 3 : ke - 2])
        k = ke + 1
        while v[k] > 8.15:
            decay.append(dv[k])
            k += 1
        floor.append(v[next(k for k in range(ke, ke + 30) if dv[k] > 0 and v[k] < 7.7)])
        use_update = int(np.searchsorted(t, presses[0] + input_delay_s()))
        delays.append((k0 + 1) - use_update)  # k0 indexes the step k0 -> k0+1, which is input row k0+1
    return {
        "accel_extra": {"mean": float(np.mean(extra)), "sd": float(np.std(extra)), "updates": len(extra)},
        "cap_scale": {"mean": float(np.mean(plateau) / LIMIT), "plateau": float(np.mean(plateau)), "sd": float(np.std(plateau)), "updates": len(plateau)},
        "duration_updates": {"values": [int(d) for d in durations]},
        "decay_per_update": {"mean": float(-np.mean(decay)), "sd": float(np.std(decay)), "updates": len(decay)},
        "floor_scale": {"mean": float(np.mean(floor) / LIMIT), "floor": float(np.mean(floor)), "values": [float(x) for x in floor]},
        "start_delay_updates": {"values": [int(d) for d in delays], "median": float(np.median(delays))},
        "second_use": second,
    }


def publish(out):
    m = measure()
    road = json.loads((ROOT / "models/mk8dx-4.0.0-longitudinal.v1.json").read_text())
    doc = {
        "id": "mk8dx-4.0.0-boost-v1",
        "version": 1,
        "game": road["game"],
        "game_version": road["game_version"],
        "main_build_id": road["main_build_id"],
        "synthetic": False,
        "scope": "Mario Kart Stadium Time Trial, 150cc, Mario, standard kart, tires and glider, zero coins, road, throttle held, one or two Mushrooms (item key `q`). Speed is the signed forward speed in native units per update.",
        "step": {"update_rate_hz": 60},
        "law": {
            "start": "a use of the item at update u starts the boost start_delay_updates later",
            "rise": "while boosting: v = min(v + road_throttle_step + accel_extra, cap_scale * limit), the throttle step computed with the base limit",
            "duration": "the boost lasts duration_updates updates from its start; a second use while boosting restarts the timer (it ends duration_updates after the second start, not after the first)",
            "end": "after the boost: v = max(v - decay_per_update, floor_scale * limit) until the floor is reached, then the throttle law resumes (the real tail is a few small steps that the model does not reproduce)",
        },
        "parameters": {
            "accel_extra": m["accel_extra"]["mean"],
            "cap_scale": m["cap_scale"]["mean"],
            "duration_updates": 90,
            "decay_per_update": m["decay_per_update"]["mean"],
            "floor_scale": m["floor_scale"]["mean"],
            "start_delay_updates": int(round(m["start_delay_updates"]["median"])),
        },
        "measured": m,
        "not_covered": [
            "Start boost and boost pads (not recorded)",
            "A Mushroom with the throttle released, or with the brake, steering or on grass",
            "Other racers and equipment, other courses, and coin counts other than zero (the cap is assumed to scale with the limit: 9.45 at one coin from the older captures)",
            "Other items (Super Mushroom, Star, Bullet Bill) and stacking of more than two uses",
            "The exact tail of about four updates at the end of the boost (small steps near the limit)",
        ],
        "evidence": [f"{RUN}/{l} (tools/plans/boost-v1.json)" for l in DEV] + ["tools/boost_fit.py publish (this file)"],
    }
    Path(out).write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps({**doc["parameters"], "second_use": m["second_use"], "delays": m["start_delay_updates"]["values"]}, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["publish"])
    ap.add_argument("--out", type=Path, required=True)
    publish(ap.parse_args().out)


if __name__ == "__main__":
    main()
