#!/usr/bin/env python3
"""Cut a capture into hop, drift, charge and release windows and list per-update drift quantities.

Read-only analysis of a `tools/steering_capture.py` record (`LABEL.steer.ndjson`) and the driver's
key log. Nothing here is a law: the windows follow the keys, and the quantities are definitions.
Every distinct orientation basis is one game update (see the time-base section of the discovery
report). Per update:

  heading   chassis yaw, atan2(forward_x, forward_z) in degrees (frames_check basis row 3)
  path      direction of the movement vector, atan2(move_x, move_z) in degrees
  slip      heading minus path, wrapped to +-180 (zero when the kart goes where it points)
  yaw_rate  heading change per update, degrees
  path_rate path change per update, degrees (curvature times speed)
  speed     signed forward speed (native units per update)
  height    position y minus the ground height before the press
  vy        vertical movement
  air       height above 0.02 or a vertical movement beyond +-0.05 (a hop; a first guess to be
            checked against the gravity model in 17.3)

A window starts at the update where an `h` press reaches the game (press time plus the input-path
delay of `models/mk8dx-4.0.0-input-path.v1.json`) and ends at the release as it reaches the game.
Inside it the first landing (air goes false) splits the hop from what follows. A tail follows the
window for the release boost. `d` and the steering keys held at the press and at the release are
listed with it. Entry, charge and release are not defined here: they are what 17.4 to 17.7 measure.

Usage:
  drift_law.py windows RUN LABEL [--tail S]      one JSON row per `h` window
  drift_law.py hops RUN LABEL...                  one row per hop: take-off, gravity, airtime, apex
  drift_law.py series RUN LABEL T0 T1             per-update rows between two capture seconds
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frames_check as fc  # noqa: E402
import steering_law as sl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
AIR_HEIGHT, AIR_VY = 0.02, 0.05  # flags in quantities(); `windows` uses the slope-relative rule below
TAKEOFF_VY, LANDING_VY = 0.3, 0.15  # vertical movement above / back near the ground slope, per update
DELAY_MODEL = ROOT / "models/mk8dx-4.0.0-input-path.v1.json"


def input_delay_s():
    return json.loads(DELAY_MODEL.read_text())["parameters"]["delay_ms"] / 1000.0


def deg(x, z):
    return np.degrees(np.arctan2(x, z))


def quantities(u, ground=None):
    """Per-update arrays from `frames_check.Updates`; `ground` is the height of the road, default the first update."""
    heading = deg(u.B[:, 2, 0], u.B[:, 2, 2])
    path = deg(u.M[:, 0], u.M[:, 2])
    moving = np.hypot(u.M[:, 0], u.M[:, 2]) > 0.05  # the path direction is undefined at rest
    slip = np.where(moving, sl.wrap(heading - path), np.nan)
    yaw_rate = np.r_[np.nan, sl.wrap(np.diff(heading))]
    path_rate = np.r_[np.nan, sl.wrap(np.diff(path))]
    path_rate[~moving | ~np.r_[False, moving[:-1]]] = np.nan
    y0 = u.P[0, 1] if ground is None else ground
    height = u.P[:, 1] - y0
    air = (height > AIR_HEIGHT) | (np.abs(u.M[:, 1]) > AIR_VY)
    return {
        "heading": heading,
        "path": path,
        "slip": slip,
        "yaw_rate": yaw_rate,
        "path_rate": path_rate,
        "speed": u.V,
        "height": height,
        "vy": u.M[:, 1],
        "air": air,
    }


def held_windows(run, label, origin_ns, key):
    return [(a, b) for k, a, b in sl.key_windows(run, label, origin_ns) if k == key]


def active(windows, a, b):
    """Keys of `windows` (list of (key, t0, t1)) held at any time within [a, b)."""
    return sorted({k for k, t0, t1 in windows if t0 < b and t1 > a})


def cut(run, label, tail=3.0):
    """One dict per `h` window: update indices, hop and landing, and the steering state."""
    data = sl.load(run, label)
    u = fc.load(run, label)
    t = u.t - data["origin_ns"] / 1e9
    delay = input_delay_s()
    q = quantities(u)
    keys = sl.key_windows(run, label, data["origin_ns"])
    rows = []
    for a, b in held_windows(run, label, data["origin_ns"], "h"):
        i0 = int(np.searchsorted(t, a + delay))
        i1 = int(np.searchsorted(t, b + delay))
        iend = int(np.searchsorted(t, b + delay + tail))
        if i0 < 2 or i1 >= len(t):
            continue  # starts before the first update or ends past the capture: a missing observation
        # Ground slope: the vertical movement before the press. A hop is a jump of the vertical
        # movement above it (take-off) and a return to it (landing), so a slope or a sagging road is
        # not a flight. Height is measured above the ground line extrapolated at that slope.
        vy0 = float(np.median(u.M[max(0, i0 - 8) : i0, 1]))
        h = u.P[:, 1] - (u.P[i0, 1] + vy0 * (np.arange(len(t)) - i0))
        rel = u.M[:, 1] - vy0
        takeoff = next((i for i in range(i0, i1 + 1) if rel[i] > TAKEOFF_VY), None)
        landing = None
        if takeoff is not None:
            landing = next(
                (i for i in range(takeoff + 3, len(t)) if abs(rel[i]) < LANDING_VY and rel[i - 1] < -TAKEOFF_VY / 2), None
            )
        steer = active([k for k in keys if k[0] in ("Left", "Right")], t[i0] - delay, t[min(i1, len(t) - 1)] - delay)
        rows.append(
            {
                "label": label,
                "press_s": round(a, 4),
                "release_s": round(b, 4),
                "hold_updates": i1 - i0,
                "i_press": i0,
                "i_release": i1,
                "i_end": min(iend, len(t) - 1),
                "i_takeoff": takeoff,
                "i_landing": landing,
                "airtime_updates": None if landing is None or takeoff is None else landing - takeoff,
                "peak_height": float(h[i0 : (landing or i1) + 1].max()),
                "speed_at_press": float(u.V[i0]),
                "speed_at_release": float(u.V[i1]),
                "speed_max_tail": float(u.V[i1 : min(iend, len(t) - 1) + 1].max()),
                "stick": steer,
                "modifier_d": bool(active([k for k in keys if k[0] == "d"], t[i0] - delay, t[i1] - delay)),
                "throttle": bool(active([k for k in keys if k[0] == "a"], t[i0] - delay, t[i1] - delay)),
                "slip_after_press": _after_press(q["slip"], i0, i1),
                "yaw_after_press": _after_press(q["yaw_rate"], i0, i1),
                "speed_after_press": _after_press(q["speed"], i0, i1),
                "slip_after_landing": _slip_after(q["slip"], landing, i1),
                "yaw_rate_after_landing": _slip_after(q["yaw_rate"], landing, i1),
                "slip_max_held": None if not np.isfinite(q["slip"][i0 : i1 + 1]).any() else float(np.nanmax(np.abs(q["slip"][i0 : i1 + 1]))),
                "x_at_press": float(u.P[i0, 0]),
                "mean_yaw_rate_held": _mean(q["yaw_rate"][(landing or i0) + 1 : i1 + 1]),
                "mean_slip_held": _mean(q["slip"][(landing or i0) + 1 : i1 + 1]),
            }
        )
    return rows


def hops(run, label, gravity=None):
    """One row per hop with a detected take-off and landing: take-off vertical movement above the
    ground slope, the gravity fitted inside the flight (second difference of the vertical
    movement), the airtime, the apex above the slope line and the frozen prediction |g| T^2 / 8
    (`experiments/mk8dx-4.0.0-drift-predictions.v1.json`), and the horizontal speed change."""
    if gravity is None:
        gravity = abs(json.loads((ROOT / "models/mk8dx-4.0.0-gravity.v1.json").read_text())["parameters"]["gravity_per_update"])
    u = fc.load(run, label)
    out = []
    for w in cut(run, label, tail=0.5):
        a, b = w["i_takeoff"], w["i_landing"]
        if a is None or b is None:
            continue
        i0 = w["i_press"]
        vy0 = float(np.median(u.M[max(0, i0 - 8) : i0, 1]))
        rel = u.M[:, 1] - vy0
        flight = rel[a + 1 : b - 1]
        g = float(np.mean(np.diff(flight))) if len(flight) > 2 else None
        t_air = b - a
        out.append(
            {
                "label": label,
                "i_press": i0,
                "hold_updates": w["hold_updates"],
                "speed_at_press": round(w["speed_at_press"], 3),
                "takeoff_vy": round(float(rel[a]), 3),
                "gravity_in_flight": None if g is None else round(g, 4),
                "airtime_updates": t_air,
                "apex": round(w["peak_height"], 3),
                "apex_predicted": round(gravity * t_air * t_air / 8, 3),
                "speed_change_over_hop": round(float(u.V[b] - u.V[a - 1]), 4),
            }
        )
    return out


def _slip_after(series, landing, release, offsets=(10, 20, 30, 45, 60)):
    """The series at fixed numbers of updates after the landing (None past the release or the end)."""
    if landing is None:
        return None
    return {k: (round(float(series[landing + k]), 3) if landing + k <= release and landing + k < len(series) and np.isfinite(series[landing + k]) else None) for k in offsets}


def _after_press(series, press, release, offsets=(15, 30, 45, 60, 75, 90)):
    """The series at fixed numbers of updates after the `h` press (None past the release or the end).
    Unlike the landing-based numbers it does not need a detected landing, which fails on sloped ground."""
    return {k: (round(float(series[press + k]), 3) if press + k <= release and press + k < len(series) and np.isfinite(series[press + k]) else None) for k in offsets}


def _mean(x):
    x = x[np.isfinite(x)]
    return float(x.mean()) if len(x) else None


def series(run, label, t0, t1):
    data = sl.load(run, label)
    u = fc.load(run, label)
    t = u.t - data["origin_ns"] / 1e9
    q = quantities(u)
    for i in range(len(t)):
        if t0 <= t[i] < t1:
            print(
                f"{i} {t[i]:.3f} head={q['heading'][i]:+.3f} yaw={q['yaw_rate'][i]:+.3f} "
                f"path={q['path'][i]:+.3f} dpath={q['path_rate'][i]:+.3f} slip={q['slip'][i]:+.3f} "
                f"v={q['speed'][i]:.4f} h={q['height'][i]:+.3f} vy={q['vy'][i]:+.3f} air={int(q['air'][i])}"
            )


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("windows")
    w.add_argument("run")
    w.add_argument("label")
    w.add_argument("--tail", type=float, default=3.0)
    h = sub.add_parser("hops")
    h.add_argument("run")
    h.add_argument("labels", nargs="+")
    s = sub.add_parser("series")
    s.add_argument("run")
    s.add_argument("label")
    s.add_argument("t0", type=float)
    s.add_argument("t1", type=float)
    args = ap.parse_args()
    if args.cmd == "windows":
        for row in cut(args.run, args.label, args.tail):
            print(json.dumps(row))
    elif args.cmd == "hops":
        for label in args.labels:
            for row in hops(args.run, label):
                print(json.dumps(row))
    else:
        series(args.run, args.label, args.t0, args.t1)


if __name__ == "__main__":
    main()
