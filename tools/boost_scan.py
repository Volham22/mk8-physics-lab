#!/usr/bin/env python3
"""Per-update view of a Mushroom capture: item press, boost rise, plateau, end and recovery.

Read-only. Reports, for each Mushroom phase of the capture's phase log, the update where the speed
first leaves the throttle law (the boost start), the speed rise per update, the plateau, the update
where the speed leaves the plateau, and the update-by-update decay after it.

Usage: boost_scan.py RUN LABEL [--detail]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steering_law as sl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RATE, LIMIT = 0.0105, 7.825


def load(run, label):
    data = sl.load(ROOT / run, label)
    up = sl.updates(data)
    phases = [json.loads(line) for line in open(ROOT / run / f"{label}.controls.ndjson")]
    presses = [(p["begin_ns"] - data["origin_ns"]) / 1e9 for p in phases if p["phase"].startswith("mushroom")]
    return up, presses


def analyse(run, label, detail=False):
    up, presses = load(run, label)
    t, v = up["t"], up["speed"]
    dv = np.diff(v)
    th = RATE * (LIMIT - v[:-1])  # road throttle law step
    out = []
    for n, tq in enumerate(presses):
        kq = int(np.searchsorted(t, tq))
        # boost start: first update after the press whose step exceeds the throttle law by 0.1
        k0 = next(k for k in range(kq, kq + 30) if dv[k] - th[k] > 0.1)
        # plateau: speed within 0.002 of its maximum for the rest of the rise
        kmax = k0 + int(np.argmax(v[k0 : k0 + 400]))
        plateau = v[kmax]
        kp = next(k for k in range(k0, kmax + 1) if v[k] > plateau - 0.002)
        # end: first update after the plateau where the speed falls by more than 0.02
        ke = next(k for k in range(kp, len(dv)) if dv[k] < -0.02)
        out.append({"press_update": kq, "start": k0, "delay_updates": k0 - kq, "plateau_reached": kp, "plateau": float(plateau),
                    "end": ke, "boost_updates": ke - k0, "rise_updates": kp - k0, "v_at_start": float(v[k0])})
        print(f"{label} item{n+1}: press k={kq} v={v[kq]:.3f}; boost starts k={k0} (+{k0-kq} updates) at v={v[k0]:.3f}; "
              f"plateau {plateau:.4f} reached k={kp} (+{kp-k0}); leaves plateau k={ke} (boost {ke-k0} updates = {(ke-k0)/60:.2f} s)")
        if detail:
            for k in range(k0 - 1, kp + 3):
                print(f"   rise k={k} v={v[k]:.4f} dv={dv[k]:+.4f} (road throttle {th[k]:+.4f}, extra {dv[k]-th[k]:+.4f})")
            for k in range(ke - 3, ke + 40):
                print(f"   end  k={k} v={v[k]:.4f} dv={dv[k]:+.4f} ({dv[k]/v[k]:+.4f} of v)")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run")
    ap.add_argument("label")
    ap.add_argument("--detail", action="store_true")
    args = ap.parse_args()
    analyse(args.run, args.label, args.detail)


if __name__ == "__main__":
    main()
