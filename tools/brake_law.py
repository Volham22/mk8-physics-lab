#!/usr/bin/env python3
"""Fit the reverse and brake law and its companions from per-update speed captures.

Read-only analysis of the steering and brake captures (`*.steer.ndjson`) and the older accel
captures (`*.position.ndjson`). Each distinct speed value is one game update. Findings:

  brake      while `s` is held: v += rate * (-cap - v)            (reverse from rest, braking from
             forward speed and through zero are one law)
  coast      no key: v *= 1 - 0.02 going forward, v *= 1 - 0.05 in reverse
  throttle   in reverse and `a` held: v += constant               (not the forward law)
  both keys  `a` and `s` held: the throttle and brake terms add (forward)

The brake fit shares one slope across windows and gives every window its own intercept, so the
different cap of an off-road surface shows up as a different intercept and not as a bad slope.

Usage: brake_law.py publish --out models/mk8dx-4.0.0-reverse-brake.v1.json
"""

import argparse
import json
import sys
from struct import error as struct_error
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steering_fit as sf  # noqa: E402
import steering_law as sl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CAPTURES = ROOT / "captures"
STEER = CAPTURES / "suyu-discovery-fw225-steering-v1"
BRAKE = CAPTURES / "suyu-discovery-fw225-brake-v1"
ACCEL = CAPTURES / "suyu-discovery-fw225-accel-v1"
COAST_FWD = 0.020005  # models/mk8dx-4.0.0-longitudinal.v1.json

# (run, label, phase, end cap in seconds or None). The brake is held and nothing else is pressed.
# The edge runs stop before the first wall contact. The accel captures use key-event windows.
RUNUPS = [
    (STEER, "a3", "reverse_runup", None),
    (STEER, "a4", "reverse_runup", None),
    (STEER, "a7", "reverse_runup", None),
    (BRAKE, "b1", "rev_run", None),
    (BRAKE, "e1", "rev_long", 6.7),
    (BRAKE, "e2", "rev_long", 7.1),
]
BRAKES = [  # braking from forward speed, the final stop of each steering run and b1's brake phases
    (STEER, "a1", "brake_stop"),
    (STEER, "a2", "brake_stop"),
    (STEER, "a3", "brake_stop"),
    (STEER, "a4", "brake_stop"),
    (STEER, "a5", "brake_stop"),
    (STEER, "a7", "brake_stop"),
    (STEER, "a8", "brake_stop"),
    (BRAKE, "b1", "brake_low"),
    (BRAKE, "b1", "tap_mid"),
]
ACCEL_RUNUPS = [(ACCEL, "mario-a", 3.44, 12.44), (ACCEL, "baby-a", 7.59, 16.59)]


def speed_updates(run, label):
    """(time since capture origin in s, speed) for each distinct speed value, plus the origin."""
    if (Path(run) / f"{label}.steer.ndjson").exists() or (
        Path(run) / f"{label}.reads.ndjson"
    ).exists():
        data = sl.load(run, label)
        t, v, origin = (data["t_v"] - data["origin_ns"]) / 1e9, data["v"], data["origin_ns"]
    else:
        rows = [json.loads(line) for line in open(Path(run) / f"{label}.position.ndjson")]
        rows = [r for r in rows if "speed" in r]
        origin = rows[0]["before_ns"]
        t = np.array([(r["before_ns"] + r["motion_after_ns"]) / 2 - origin for r in rows]) / 1e9
        v = np.array([r["speed"] for r in rows])
    keep = np.r_[True, v[1:] != v[:-1]]
    return t[keep], v[keep], origin


def phase_windows(run, label):
    """Start and end second of each phase in the controls log, keyed by phase name."""
    data = sl.load(run, label)
    origin = data["origin_ns"]
    rows = [json.loads(line) for line in open(Path(run) / f"{label}.controls.ndjson")]
    rows = [r for r in rows if not r.get("align")]
    begins = [(r["begin_ns"] - origin) / 1e9 for r in rows]
    ends = begins[1:] + [begins[-1] + float(rows[-1]["intended_s"])]
    return {r["phase"]: (b, e) for r, b, e in zip(rows, begins, ends, strict=True)}


def lagged(t, v, t0, t1, expected, skip=2):
    """Updates of [t0, t1) after the first one that departs from `expected(v)` (the key lag)."""
    a = int(np.searchsorted(t, t0))
    b = min(int(np.searchsorted(t, t1)), len(v) - 1)
    vp, dv = v[a - 1 : b - 1], np.diff(v[a - 1 : b])
    departed = np.flatnonzero(np.abs(dv - expected(vp)) > 0.012)
    if not len(departed):
        return None
    j = departed[0] + skip
    return vp[j:], dv[j:], int(departed[0])


def window_data(run, label, phase, cap=None):
    t, v, _ = speed_updates(run, label)
    t0, t1 = phase_windows(run, label)[phase]
    if cap is not None:
        t1 = min(t1, cap)
    return t, v, t0, t1


def shared_slope_fit(windows):
    """dv = c0[w] + c1 * v with one slope for every window. Returns c1, c0 per window, rms."""
    n = len(windows)
    rows, y = [], []
    for w, (vp, dv) in enumerate(windows):
        for a, b in zip(vp, dv, strict=True):
            x = np.zeros(n + 1)
            x[w], x[n] = 1.0, a
            rows.append(x)
            y.append(b)
    x, y = np.array(rows), np.array(y)
    sol = np.linalg.lstsq(x, y, rcond=None)[0]
    return float(sol[n]), [float(c) for c in sol[:n]], float((y - x @ sol).std()), len(y)


def brake_law(res):
    # reverse from rest, plain
    runup = []
    for run, label, phase, cap in RUNUPS:
        t, v, t0, t1 = window_data(run, label, phase, cap)
        got = lagged(t, v, t0, t1, lambda vp: np.zeros_like(vp))
        runup.append((label, phase, got))
    for run, label, t0, t1 in ACCEL_RUNUPS:
        t, v, origin = speed_updates(run, label)
        ok = np.diff(t) < 0.024
        a = int(np.searchsorted(t, t0 + 0.15))
        b = int(np.searchsorted(t, t1))
        vp, dv = v[a : b - 1], np.diff(v)[a : b - 1]
        keep = ok[a : b - 1]
        runup.append((label, "reverse_runup", (vp[keep], dv[keep], 0)))
    windows = [(g[0], g[1]) for _, _, g in runup]
    c1, c0, rms, n = shared_slope_fit(windows)
    res["reverse_runup"] = {
        "windows": [
            {
                "capture": lab,
                "phase": ph,
                "updates": len(g[0]),
                "intercept": c0[i],
                "cap": -c0[i] / c1,
                "first_update_lag": g[2],
            }
            for i, (lab, ph, g) in enumerate(runup)
        ],
        "slope": c1,
        "rate": -c1,
        "rms": rms,
        "updates": n,
    }
    # brake from forward speed, through zero
    fwd = []
    for run, label, phase in BRAKES:
        t, v, t0, t1 = window_data(run, label, phase)
        got = lagged(t, v, t0, t1, lambda vp: -COAST_FWD * vp, skip=1)
        if got is not None:
            fwd.append((label, phase, got))
    windows = [(g[0], g[1]) for _, _, g in fwd]
    c1b, c0b, rmsb, nb = shared_slope_fit(windows)
    res["brake_from_forward"] = {
        "windows": [
            {
                "capture": lab,
                "phase": ph,
                "updates": len(g[0]),
                "start_speed": float(g[0][0]),
                "intercept": c0b[i],
                "cap": -c0b[i] / c1b,
                "first_update_lag": g[2],
                "median_residual_vs_road_law": float(np.median(g[1] - (-0.056 - 0.014 * g[0]))),
            }
            for i, (lab, ph, g) in enumerate(fwd)
        ],
        "slope": c1b,
        "rate": -c1b,
        "rms": rmsb,
        "updates": nb,
    }


def coast_law(res):
    """Reverse coast after a brake release and forward coast, from b1 and the steering runs."""
    out = []
    for label, phases in (("b1", ["idle1", "gap2", "release1", "release2"]),):
        t, v, _ = speed_updates(BRAKE, label)
        wins = phase_windows(BRAKE, label)
        for ph in phases:
            t0, t1 = wins[ph]
            a, b = int(np.searchsorted(t, t0)) + 3, int(np.searchsorted(t, t1)) - 1
            vp, dv = v[a - 1 : b - 1], np.diff(v[a - 1 : b])
            if len(vp) < 8 or abs(vp).max() < 0.4:
                continue
            drag = -np.sum(dv * vp) / np.sum(vp * vp)
            out.append(
                {
                    "capture": label,
                    "phase": ph,
                    "start_speed": float(vp[0]),
                    "updates": len(vp),
                    "drag": float(drag),
                }
            )
    res["coast"] = out


def throttle_and_both(res):
    t, v, _ = speed_updates(BRAKE, "b1")
    wins = phase_windows(BRAKE, "b1")

    def seg(ph, skip=2):
        t0, t1 = wins[ph]
        a, b = int(np.searchsorted(t, t0)) + skip, int(np.searchsorted(t, t1)) - 1
        return v[a - 1 : b - 1], np.diff(v[a - 1 : b])

    vp, dv = seg("throttle_in_reverse")
    rev = vp < -0.05
    fwd = (vp > 0.1) & (vp < 2.5)
    x = np.c_[np.ones(rev.sum()), vp[rev]]
    sol = np.linalg.lstsq(x, dv[rev], rcond=None)[0]
    throttle_law = 0.0105 * (7.825 - vp)
    res["throttle_in_reverse"] = {
        "updates": int(rev.sum()),
        "speed_range": [float(vp[rev].min()), float(vp[rev].max())],
        "intercept": float(sol[0]),
        "slope": float(sol[1]),
        "mean": float(dv[rev].mean()),
        "forward_law_at_zero": 0.0105 * 7.825,
        "after_crossing_zero": {
            "updates": int(fwd.sum()),
            "speed_range": [float(vp[fwd].min()), float(vp[fwd].max())],
            "mean_below_forward_law": float(np.mean(dv[fwd] - throttle_law[fwd])),
        },
    }
    both = {}
    for ph in ("both_low_speed", "both_mid_speed"):
        vp, dv = seg(ph)
        pred = (-0.056 - 0.014 * vp) + 0.0105 * (7.825 - vp)
        both[ph] = {
            "updates": len(vp),
            "speed_range": [float(vp.min()), float(vp.max())],
            "mean_residual_vs_sum_of_laws": float(np.mean(dv - pred)),
            "sd": float(np.std(dv - pred)),
        }
    res["both_keys"] = both


HELDOUT = CAPTURES / "suyu-discovery-fw225-heldout-v1"
KEY_DELAY_S = 0.0225  # models/mk8dx-4.0.0-input-path.v1.json


def both_keys_reverse(res):
    """Both keys held while moving backwards, from held-out capture h1 (steady updates only).

    The sum of the brake law and the reverse throttle step is compared with the observed step.
    Updates within 4 of a key edge are left out so key timing does not enter the residual.
    """
    run, label = HELDOUT, "h1"
    t, v, origin = speed_updates(run, label)
    windows = {}
    for key, a, b in sl.key_windows(run, label, origin):
        windows.setdefault(key, []).append((a, b))

    def held(key):
        out = np.zeros(len(t) - 1, bool)
        for a, b in windows.get(key, []):
            out |= (t[1:] - KEY_DELAY_S >= a) & (t[1:] - KEY_DELAY_S < b)
        return out

    thr, brk = held("a"), held("s")
    both = thr & brk
    edge = np.zeros(len(both), bool)
    for k in np.where((thr[1:] != thr[:-1]) | (brk[1:] != brk[:-1]))[0]:
        edge[max(0, k - 3) : k + 5] = True
    vp, dv = v[:-1], np.diff(v)
    sel = both & ~edge & (vp < -0.1) & (v[1:] < 0)
    pred = -0.014 * (4.0 + vp) + 0.0795
    res["both_keys_reverse"] = {
        "capture": "h1",
        "updates": int(sel.sum()),
        "speed_range": [float(vp[sel].min()), float(vp[sel].max())],
        "mean_residual_vs_sum_of_laws": float(np.mean(dv[sel] - pred[sel])),
        "sd": float(np.std(dv[sel] - pred[sel])),
        "mean_residual_vs_brake_law_alone": float(np.mean(dv[sel] + 0.014 * (4.0 + vp[sel]))),
        "key_delay_ms": KEY_DELAY_S * 1000,
    }


def key_lag(res):
    """Updates between a brake press or release and its first visible effect."""
    rows = []
    for run, label in ((STEER, "a1"), (STEER, "a5"), (BRAKE, "b1")):
        data = sl.load(run, label)
        t, v, origin = speed_updates(run, label)
        for key, t0, t1 in sl.key_windows(run, label, origin):
            if key != "s" or t0 < 0 or t0 > t[-1]:
                continue
            a = int(np.searchsorted(t, t0))
            dv = np.diff(v[a - 1 : a + 12])
            if abs(v[a - 1]) > 0.05:
                expected = (
                    -COAST_FWD * v[a - 1 : a + 11] if v[a - 1] > 0 else 0.05 * -v[a - 1 : a + 11]
                )
                hit = np.flatnonzero(np.abs(dv - expected) > 0.012)
            else:
                hit = np.flatnonzero(np.abs(dv) > 0.012)
            if len(hit):
                rows.append(
                    {
                        "capture": label,
                        "press_s": round(float(t0), 2),
                        "held_s": round(float(t1 - t0), 2),
                        "speed": float(v[a - 1]),
                        "updates_before_effect": int(hit[0]),
                    }
                )
        del data
    res["brake_key_lag_updates"] = rows


def turn_drag(res):
    """Turn drag with the brake held, forward braking and reverse, and the steering law's score."""
    segs = []
    for run, labels in ((STEER, ["a1", "a2", "a5", "a8"]), (BRAKE, ["b2", "e1", "e2"])):
        for lab in labels:
            segs += [s for s in sf.segments(run, lab) if s["mode"] == "brake"]
    use = [s for s in segs if s["n_speed"] > 15 and np.abs(s["v"]).max() > 0.5]
    p, rms = sf.fit_turn_drag(use)
    free = []
    for s in use:
        v = sf.speed_free(s, *p)
        free.append(float(np.abs(v - s["v"][: len(v)]).max()))
    res["turn_drag_brake"] = {
        "c_on": float(p[0]),
        "c_off": float(p[1]),
        "C": float(p[2]),
        "one_step_speed_rms": rms,
        "segments": len(use),
        "free_run_speed_max_err_median": float(np.median(free)),
        "free_run_speed_max_err_worst": float(max(free)),
        "forward_throttle_C_for_comparison": 0.0040,
    }
    model = json.loads((ROOT / "models" / "mk8dx-4.0.0-steering.v1.json").read_text())["parameters"]

    def law(b):
        return sf.Law(
            b["a_on"],
            b["b_on"],
            b["a_off"],
            b["b_off_intercept"],
            b["b_off_slope"],
            b["knots"],
            b["rate_limit"],
        )

    lf, lr = law(model["forward"]), law(model["reverse"])
    held = []
    for lab in ("b2", "e1", "e2"):
        for s in sf.segments(BRAKE, lab):
            law_used = lf if np.mean(s["v"]) > 0 else lr
            o = law_used.yaw(s)
            held.append(
                {
                    "capture": lab,
                    "t0": round(float(s["t0"]), 2),
                    "mode": s["mode"],
                    "speed_at_start": round(float(s["v"][3]), 2),
                    "min_speed": round(float(s["v"].min()), 2),
                    "max_speed": round(float(s["v"].max()), 2),
                    "updates": len(o),
                    "yaw_rate_rms": sf.rms(o - s["r"]),
                    "heading_error_end_deg": float(np.sum(o - s["r"])),
                    "heading_change_deg": float(np.sum(s["r"])),
                    "cut_by_wall": s["cut_by_wall"],
                }
            )
    res["steering_law_on_brake_captures"] = held


def older_captures(res):
    """Median offset from the road brake law over every brake window of the older fast captures.

    Course comes from the capture's profile id (Stadium captures have none). Offsets near zero
    mean the road law holds. A steady positive offset means a smaller reverse cap.
    """
    rows = []
    for header_path in sorted(CAPTURES.glob("*/*.reads.ndjson")):
        run, label = header_path.parent, header_path.name.split(".")[0]
        if run in (STEER, BRAKE, ACCEL):
            continue
        try:
            data = sl.load(run, label)
            profile = json.loads(header_path.open().readline()).get("profile_id") or "stadium"
        except (OSError, KeyError, ValueError, struct_error):
            continue
        if len(data["t_v"]) < 100 or np.median(np.diff(data["t_v"])) / 1e6 > 8:
            continue
        t, v, origin = speed_updates(run, label)
        try:
            windows = sl.key_windows(run, label, origin)
        except OSError:
            continue
        for key, t0, t1 in windows:
            if key != "s" or t0 < 0 or t0 > t[-1] or t1 - t0 < 0.8:
                continue
            got = lagged(t, v, t0, t1, lambda vp: -COAST_FWD * vp, skip=3)
            if got is None or len(got[0]) < 10:
                continue
            vp, dv, _ = got
            keep = np.abs(vp) < 3.5
            if keep.sum() < 10:
                continue
            offset = float(np.median(dv[keep] - (-0.056 - 0.014 * vp[keep])))
            rows.append(
                {
                    "capture": run.name.replace("suyu-discovery-", "") + "/" + label,
                    "course": profile.replace("mk8dx-4.0.0-", "").replace("-candidate-v1", ""),
                    "press_s": round(float(t0), 2),
                    "start_speed": round(float(vp[0]), 2),
                    "updates": int(keep.sum()),
                    "median_offset": round(offset, 4),
                }
            )
    on_road = [r for r in rows if abs(r["median_offset"]) < 0.002]
    res["older_captures"] = {
        "windows": len(rows),
        "road_law_holds": len(on_road),
        "offsets": [r for r in rows if abs(r["median_offset"]) >= 0.002],
        "by_course": {
            c: {
                "windows": sum(r["course"] == c for r in rows),
                "road_law_holds": sum(r["course"] == c for r in on_road),
            }
            for c in sorted({r["course"] for r in rows})
        },
    }


def off_road_run(res):
    """The e1 run: the road law holds until a wall, then a steady offset in the region beyond it."""
    t, v, _ = speed_updates(BRAKE, "e1")
    data = sl.load(BRAKE, "e1")
    pos_t = (data["t_o"] - data["origin_ns"]) / 1e9
    x = np.interp(t, pos_t, data["pos"][:, 0])
    z = np.interp(t, pos_t, data["pos"][:, 2])
    dv = np.r_[0, np.diff(v)]
    resid = dv - (-0.056 - 0.014 * np.r_[v[0], v[:-1]])
    road = (t > 2.4) & (t < 6.7)
    beyond = (t > 7.95) & (t < 9.25)
    res["off_road_e1"] = {
        "on_road_updates": int(road.sum()),
        "on_road_max_abs_residual": float(np.abs(resid[road]).max()),
        "on_road_x_range": [float(x[road].min()), float(x[road].max())],
        "wall_contact_s": 6.76,
        "wall_contact_x": float(x[np.searchsorted(t, 6.76)]),
        "beyond_wall_updates": int(beyond.sum()),
        "beyond_wall_x_range": [float(x[beyond].min()), float(x[beyond].max())],
        "beyond_wall_z_range": [float(z[beyond].min()), float(z[beyond].max())],
        "beyond_wall_offset": float(np.median(resid[beyond])),
        "beyond_wall_speed": float(np.median(v[beyond])),
        "beyond_wall_cap": float((0.056 - np.median(resid[beyond])) / 0.014),
    }


METADATA = {
    "id": "mk8dx-4.0.0-reverse-brake-v1",
    "version": 1,
    "game": "Mario Kart 8 Deluxe",
    "game_version": "4.0.0",
    "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
    "synthetic": False,
    "scope": (
        "150cc Solo Time Trial at Mario Kart Stadium, Mario (and Baby Mario for the reverse run-up), standard kart, "
        "tires and glider, zero coins, keyboard keys `s` (brake and reverse) and `a` (throttle) as digital buttons. "
        "Speed is the signed forward speed in native units per update."
    ),
    "step": {
        "update_rate_hz": 60,
        "source": "docs/mk8dx-memory-discovery.md#time-base-one-update-is-a-fixed-160-s-step",
    },
    "parameters": {
        "brake_rate": 0.014,
        "brake_cap": 4.0,
        "coast_drag_forward": 0.02,
        "coast_drag_reverse": 0.05,
        "throttle_in_reverse_step": 0.0795,
        "off_road_brake_extra": 0.028,
        "source": (
            "The rounded values stated in `law`; the fitted values are under `measured` (brake rate 0.01396 and caps -3.997 to -4.003 over eight run-ups)."
        ),
    },
    "law": {
        "brake": "while s is held, v = v + 0.014 * (-4.0 - v), at any speed and through zero, with no pause at v = 0",
        "coast": "no key: v = v * (1 - 0.02) while v > 0, v = v * (1 - 0.05) while v < 0",
        "throttle_in_reverse": "a held while v < 0: v = v + 0.0795, not the forward law",
        "both_keys": "a and s held: the throttle and brake terms add, moving forward (throttle law) and in reverse (the constant reverse throttle step 0.0795)",
        "off_road": "an off-road surface adds +0.028 to the brake term, which halves the reverse cap to -2.0",
        "key_lag": "the first visible effect of a press or release comes about 20 to 25 ms after the host event; see models/mk8dx-4.0.0-input-path.v1.json",
    },
    "not_covered": [
        "Why the cap halves off-road, which surfaces do it, and where the Stadium road edge lies (it depends on z)",
        "The cause of the throttle term running 0.005 to 0.006 below the forward law just after a reversal",
        "Racers other than Mario and Baby Mario for the reverse law, other equipment, coins",
        "Analog brake input",
        "Brake against a wall and the bounce that follows",
        "Steering release decay below speed 0.5 and short taps from rest, which the steering model fits poorly",
    ],
    "evidence": [
        "captures/suyu-discovery-fw225-brake-v1/b1, b2, e1, e2",
        "captures/suyu-discovery-fw225-heldout-v1/h1 (both keys in reverse)",
        "captures/suyu-discovery-fw225-steering-v1/a1 to a8",
        "captures/suyu-discovery-fw225-accel-v1/mario-a, baby-a",
        "tools/plans/brake-v1.json",
        "tools/brake_law.py publish (this file)",
    ],
}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    pub = sub.add_parser("publish")
    pub.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    res = {}
    brake_law(res)
    coast_law(res)
    throttle_and_both(res)
    both_keys_reverse(res)
    key_lag(res)
    turn_drag(res)
    off_road_run(res)
    older_captures(res)
    doc = {**METADATA, "measured": res}
    args.out.write_text(json.dumps(doc, indent=1) + "\n")
    brief = {
        "reverse_runup": {k: res["reverse_runup"][k] for k in ("rate", "rms", "updates")},
        "brake_from_forward": {k: res["brake_from_forward"][k] for k in ("rate", "rms", "updates")},
        "turn_drag_brake": res["turn_drag_brake"],
    }
    print(json.dumps(brief, indent=1))


if __name__ == "__main__":
    main()
