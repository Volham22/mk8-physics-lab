#!/usr/bin/env python3
"""Replay fast captures on the crawled road profile and score take-off and landing (TODO item 13).

Read-only. The road profile is the kart's height along the lane x = -462 from a slow capture
(tools/road_profile.py rules): at crawl speed the kart stays on the road, so the profile has few
holes. A fast capture is then replayed along z with its observed per-update z steps. The state
is the height y and vertical movement vy (the position step). Rules compared:

  gravity   leaves the road when the ballistic next height y + vy + g is above the road ahead
            (no threshold: a drop larger than |g| per update); lands when the ballistic height
            reaches the road; g is the frozen gravity model.
  gap0.5    the viewer's earlier rule: leaves when the straight-line height y + vy is more than
            0.5 above the road ahead; same gravity in the air.
  ground    never leaves the road.

Scored per capture: height error over the run, and the update at which each observed flight
starts and ends against the predicted one (a flight is observed when the kart is more than 1
unit above the crawled road for at least 4 updates). State is re-synchronised to the observation after a
gap in the reads.

The road profile is one lane (x = -462). `--lane-only` scores each capture only up to the first
update more than 1 unit off the lane, since beyond it the profile is not the road under the kart.

Usage: takeoff_eval.py [--threshold T] [--lane-only] CRAWL_RUN:LABEL FAST_RUN:LABEL...
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frames_check as fc  # noqa: E402
import gravity_fit as gf  # noqa: E402
import road_profile as rp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GAP0_5 = 0.5
LIFT = 1.0  # units above the road that count as off the road
MIN_FLIGHT = 4  # updates
THRESHOLD = 0.0  # extra drop of the road below the ballistic path before the kart leaves it


def profile_function(crawl):
    z, y = rp.ground_points(crawl)
    order = np.argsort(z)
    z, y = z[order], y[order]
    # one value per 1-unit bin (the crawl revisits positions as it pulses)
    bins = np.round(z).astype(int)
    keys = np.unique(bins)
    yy = np.array([np.median(y[bins == k]) for k in keys])
    return lambda q: np.interp(q, keys.astype(float), yy)


def simulate(u, road, g, rule):
    n = len(u)
    z, y = u.P[:, 2], u.P[:, 1]
    gap = np.r_[True, np.diff(u.t) > gf.MAX_GAP_S]
    pred = y.copy()
    air = np.zeros(n, bool)
    vy = 0.0
    state_air = False
    for k in range(1, n):
        if gap[k] or u.V[k - 1] < 0.3:
            pred[k] = y[k]
            vy = y[k] - y[k - 1]
            state_air = False
            continue
        ground_next = float(road(z[k]))
        if rule == "ground":
            pred[k], vy = ground_next, ground_next - pred[k - 1]
            continue
        ballistic = pred[k - 1] + vy + g
        if state_air:
            if ballistic <= ground_next:
                state_air = False
                pred[k], vy = ground_next, ground_next - pred[k - 1]
            else:
                pred[k], vy = ballistic, vy + g
        else:
            straight = pred[k - 1] + vy
            leave = (
                ballistic - ground_next > THRESHOLD
                if rule == "gravity"
                else straight - ground_next > GAP0_5
            )
            if leave:
                state_air = True
                pred[k], vy = ballistic, vy + g
            else:
                pred[k], vy = ground_next, ground_next - pred[k - 1]
        air[k] = state_air
    return pred, air


def intervals(mask, min_len):
    out, start = [], None
    for k, v in enumerate(mask):
        if v and start is None:
            start = k
        if not v and start is not None:
            if k - start >= min_len:
                out.append((start, k - 1))
            start = None
    if start is not None and len(mask) - start >= min_len:
        out.append((start, len(mask) - 1))
    return out


def main():
    global THRESHOLD
    args = sys.argv[1:]
    lane_only = "--lane-only" in args
    args = [a for a in args if a != "--lane-only"]
    if args[0] == "--threshold":
        THRESHOLD = float(args[1])
        args = args[2:]
    crawl_spec, *fast = args
    g = json.loads((ROOT / "models/mk8dx-4.0.0-gravity.v1.json").read_text())["parameters"][
        "gravity_per_update"
    ]
    run, label = crawl_spec.split(":")
    road = profile_function(fc.load(ROOT / run, label))
    for spec in fast:
        run, label = spec.split(":")
        u = fc.load(ROOT / run, label)
        if lane_only:
            off = np.flatnonzero(np.abs(u.P[:, 0] - rp.LANE_X) > rp.LANE_TOLERANCE)
            if len(off):
                for name in ("B", "M", "P", "V", "t"):
                    setattr(u, name, getattr(u, name)[: off[0]])
        # An observed flight: the kart is more than LIFT above the crawled road for at least
        # MIN_FLIGHT updates (the constant-acceleration runs of gravity_fit.py are shorter, since
        # read glitches split them).
        height_above = u.P[:, 1] - road(u.P[:, 2])
        observed = (height_above > LIFT) & (u.V > 0.3)
        print(f"\n{label}: {len(u)} updates")
        for rule in ("gravity", "gap0.5", "ground"):
            pred, air = simulate(u, road, g, rule)
            moving = u.V > 0.3
            err = (pred - u.P[:, 1])[moving]
            both = moving & (np.arange(len(u)) > 0)
            agree = np.mean(air[both] == observed[both])
            tp = int((air & observed & both).sum())
            fp = int((air & ~observed & both).sum())
            fn = int((~air & observed & both).sum())

            def edges(mask, rising):
                d = np.diff(mask.astype(int))
                return np.flatnonzero(d == (1 if rising else -1)) + 1

            def nearest(rising):
                obs_e, pred_e = edges(observed & moving, rising), edges(air & moving, rising)
                errs = []
                for e in obs_e:
                    if len(pred_e):
                        errs.append(int(pred_e[np.argmin(np.abs(pred_e - e))] - e))
                return np.array(errs), len(obs_e), len(pred_e)

            to, n_obs_to, n_pred_to = nearest(True)
            ld, n_obs_ld, n_pred_ld = nearest(False)

            def stat(x):
                if not len(x):
                    return "n/a"
                return f"median {np.median(x):+.0f}, within 3 updates {np.mean(np.abs(x) <= 3):.0%}"

            print(
                f"  {rule:8s} height rms {np.sqrt(np.mean(err**2)):6.2f} max {np.abs(err).max():5.1f}"
                f" | airborne per update: agree {agree:.1%}, caught {tp}, missed {fn}, false {fp}"
                f" | take-offs obs {n_obs_to} pred {n_pred_to}: {stat(to)}"
                f" | landings obs {n_obs_ld} pred {n_pred_ld}: {stat(ld)}"
            )


if __name__ == "__main__":
    main()
