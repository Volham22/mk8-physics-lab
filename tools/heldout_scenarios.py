#!/usr/bin/env python3
"""Export the held-out validation captures (h1 to h3) as scenarios for the Rust kart model.

Read-only. None of these captures was used to fit any law. The input of every update comes from the
logged key events, not from the response, which tests the input path as well as the laws:

    input of update k = keys held at (observation time of update k) - DELAY

DELAY is read from models/mk8dx-4.0.0-input-path.v1.json (a delay in ms) or given with --delay-ms;
it is never tuned on the captures being scored. `--lag N` is the older integer lag of N updates
(N / 60 s), kept to score the model before this change. The sweeps only report sensitivity.

Scenario kinds:
* `heldout_free`: the whole road part of a capture from rest, seeded at update 0, so the model
  runs open loop on the key log alone.
* `heldout_window`: windows of WINDOW updates seeded from the observed state, which limits how
  far an early error carries (the existing scenarios are of this kind).

Each capture is cut at the first event criterion of tools/steering_fit.py that applies: a wall hit
(a speed drop above 0.25 in one update, or a movement jump above 0.8 with the key state unchanged)
or a heading more than 45 degrees from the road axis. These are fixed event rules, not chosen from
residuals. Coins are taken as zero (see the note in the header).

Usage with another session: --run captures/DIR --labels f1,f2,f3

Usage: heldout_scenarios.py --out experiments/mk8dx-4.0.0-heldout-scenarios.v1.ndjson [--lag 1]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frames_check as fc  # noqa: E402
import steering_law as sl  # noqa: E402
import wall_events as we  # noqa: E402
from model_scenarios import MAIN_BUILD_ID, reference_rows, unwrap_heading  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "captures/suyu-discovery-fw225-heldout-v1"
LABELS = ("h1", "h2", "h3")
WINDOW = 120
STATUS = "held_out"
STEER_DELAY_MS = None
STEER_RELEASE_MS = None
SURFACE_LABELS = False
SPLIT = False
TAP_PRE, TAP_POST = 4, 45
MIN_UPDATES = 20
DRIFT_BUSY = 150  # updates after an R press that cannot seed a window (a placeholder until 17.7 measures the boost)
STEER = {"Left": 1, "Right": -1}


CUT_RULE = "classes"  # "classes": cut at a classified contact (tools/wall_events.py); "legacy": the first speed drop or jump


def contact_indices(u, frames, windows, origin_s):
    """Update indices that end a scenario by the contact rule: every candidate of a cutting class (item 37), or under
    the legacy rule every one-update speed drop above 0.25 or movement jump above 0.8."""
    if CUT_RULE == "classes":
        return [i for i in we.raw_events(frames, merge=False, speed=u["speed"]) if we.classify(frames, i, we.key_state_at(windows, float(frames.t[i]) - origin_s))[0] in we.CUT_CLASSES]
    v = u["speed"]
    drop = np.where(np.diff(v) < -0.25)[0]
    jump = np.where(np.linalg.norm(np.diff(frames.M, axis=0)[:, [0, 2]], axis=1) > 0.8)[0]
    return sorted({int(x) for x in (*drop, *jump)})


def cut_index(u, frames, windows=(), origin_s=0.0):
    """Update index of the first contact or off-axis event, or the capture length."""
    dev = np.where(np.abs(sl.wrap(u["yaw"] - 180.0)) > 45.0)[0]
    firsts = [*contact_indices(u, frames, windows, origin_s)[:1], *[int(x[0]) for x in (dev,) if len(x)]]
    return min([len(u["speed"]), *firsts])


def event_indices(u, frames, windows=(), origin_s=0.0, gap=15):
    """Update indices of every contact or off-axis event, with events closer than `gap` merged."""
    dev = np.where(np.abs(sl.wrap(u["yaw"] - 180.0)) > 45.0)[0]
    out = []
    for i in sorted({*contact_indices(u, frames, windows, origin_s), *(int(x) for x in dev)}):
        if not out or i - out[-1] > gap:
            out.append(i)
    return out


def segments_between_events(u, frames, windows=(), origin_s=0.0, skip=8, min_len=60):
    """Stretches between wall contacts: (start, end) update indices, each starting `skip` updates
    after an event, which is where a free stretch can be seeded from the observed state."""
    events = event_indices(u, frames, windows, origin_s)
    bounds = [0, *[e + skip for e in events]]
    ends = [*events, len(u["t"])]
    return [(a0, b0) for a0, b0 in zip(bounds, ends, strict=True) if b0 - a0 >= min_len]


def inputs_for(windows, t, delay_s, steer_delay_s=None, steer_release_delay_s=None):
    times = t - delay_s
    steer_times = t - (delay_s if steer_delay_s is None else steer_delay_s)
    held = lambda key: np.zeros(len(t), bool) if key not in windows else np.logical_or.reduce(
        [(times >= a) & (times < b) for a, b in windows[key]]
    )
    thr, brk = held("a"), held("s")
    release_times = t - (steer_release_delay_s if steer_release_delay_s is not None else (delay_s if steer_delay_s is None else steer_delay_s))
    held_s = lambda key: np.zeros(len(t), bool) if key not in windows else np.logical_or.reduce(
        [(steer_times >= a) & (release_times < b) for a, b in windows[key]]
    )
    steer = held_s("Left").astype(int) - held_s("Right").astype(int)
    return [
        {"throttle": bool(thr[k]), "brake": bool(brk[k]), "steer": int(steer[k])}
        for k in range(len(t))
    ]


def add_drift_inputs(rows, windows, t, delay_s):
    """Add `drift` (R held, as it reaches the game) and `stick_scale` (0.5 while the stick modifier
    `d` is held with a steering key) to the rows. Nothing is added to a capture that uses neither
    key, so the existing scenario files are unchanged. The scale is a hypothesis until TODO item
    17.2 confirms that the game receives half deflection. Both keys reach the game after the
    same input-path delay as the other keys (the delay of `item`). The Rust scorer ignores both
    fields until a drift model exists."""
    times = t - delay_s
    held = lambda key: np.logical_or.reduce([(times >= a) & (times < b) for a, b in windows.get(key, [])] or [np.zeros(len(t), bool)])
    drift, half = held("h"), held("d")
    if drift.any():
        for k, row in enumerate(rows):
            row["drift"] = bool(drift[k])
    if half.any():
        for k, row in enumerate(rows):
            if half[k] and row["steer"]:
                row["stick_scale"] = 0.5


def surface_labels(spec):
    """Per-update surface from the signatures of the road-law residual (tools/surface_scan.py).

    A throttle update whose residual is within 0.012 of -0.041, a brake update within 0.012 of
    +0.028, or a coast update above speed 0.5 within 0.006 of -0.0196 * v, is off-road; a throttle or brake update within 0.012 of 0 is road. Other updates (coast,
    both keys, taps) take the nearest classified update in time, and the result is smoothed with a
    median over 9 updates. Returns an array with one entry per transition i -> i+1.
    """
    import surface_scan as ss

    _, _, v, res, cls, ok = ss.scan(spec)
    state = np.full(len(res), np.nan)
    for i in np.where(ok)[0]:
        if cls[i] == "throttle_fwd":
            over = -0.0201 * v[i] - 0.0105 * (7.825 - v[i])  # residual while decaying above the grass limit
            if abs(res[i] + 0.041) < 0.012 or (v[i] > 3.95 and abs(res[i] - over) < 0.012):
                state[i] = 1.0
            else:
                state[i] = 0.0 if abs(res[i]) < 0.012 else np.nan
        elif cls[i] in ("coast_fwd", "coast_rev") and abs(v[i]) > 0.5:
            # extra coast drag off-road: residual of about -0.0196 * v against the road law
            state[i] = 1.0 if abs(res[i] + 0.0196 * v[i]) < 0.006 else (0.0 if abs(res[i]) < 0.006 else np.nan)
        elif cls[i] in ("brake_fwd", "brake_rev"):
            state[i] = 1.0 if abs(res[i] - 0.028) < 0.012 else (0.0 if abs(res[i]) < 0.012 else np.nan)
    known = np.where(~np.isnan(state))[0]
    if len(known) == 0:
        return np.zeros(len(res))
    nearest = known[np.abs(np.arange(len(res))[:, None] - known[None, :]).argmin(axis=1)]
    filled = state[nearest]
    pad = np.r_[np.full(4, filled[0]), filled, np.full(4, filled[-1])]
    return np.array([np.median(pad[i : i + 9]) for i in range(len(res))])


def both_in_reverse(rows, speed, a, b):
    """True if both keys are held while the kart moves backwards in updates a..b (an input regime)."""
    return any(
        rows[k]["throttle"] and rows[k]["brake"] and speed[k] < -0.05 for k in range(a, min(b, len(rows)))
    )


def scenario(sid, kind, label, s, e, u, frames, heading, rows, delay_ms):
    pos, mov = frames.P[s:e], frames.M[s:e]
    yaw_rate = float(sl.wrap(heading[s] - heading[s - 1])) if s > 0 else 0.0
    return {
        "id": sid,
        "kind": kind,
        "capture": label,
        "racer": "mario",
        "coins": 0,
        "surface": "off_road" if np.mean([r.get("surface") == "off_road" for r in rows[s + 1 : e]] or [0]) > 0.5 else "road",
        "cut_by_wall": False,
        "key_delay_ms": delay_ms,
        "fit_status": {"steering": STATUS, "frames": STATUS, "speed_laws": STATUS},
        "steering_fit": "refit",
        "seed": {
            "speed": float(u["speed"][s]),
            "yaw_rate": yaw_rate,
            "heading_deg": float(heading[s]),
            "movement": [float(x) for x in mov[0]],
        },
        "inputs": rows[s + 1 : e],
        "reference": reference_rows(u["speed"][s:e], heading[s:e], pos, mov),
    }


def tap_class(tap):
    low = abs(tap["speed_at_press"]) < 0.5
    return f"tap_{'low' if low else 'speed'}_{tap['direction']}"


def build_taps(delay_ms):
    import tap_timing as tt

    out = []
    for label in LABELS:
        data = sl.load(RUN, label)
        u = sl.updates(data)
        frames = fc.load(RUN, label)
        heading = unwrap_heading(u["yaw"])
        key_list = sl.key_windows(RUN, label, data["origin_ns"])
        origin_s = data["origin_ns"] / 1e9
        windows = {}
        for key, a, b in key_list:
            windows.setdefault(key, []).append((a, b))
        rows = inputs_for(windows, u["t"], delay_ms / 1000.0, None, STEER_RELEASE_MS and STEER_RELEASE_MS / 1000.0)
        add_drift_inputs(rows, windows, u["t"], delay_ms / 1000.0)
        planned = []
        for line in open(RUN / f"{label}.controls.ndjson"):
            ph = json.loads(line)
            if "tap" in ph.get("phase", ""):
                planned.append(((ph["begin_ns"] - data["origin_ns"]) / 1e9, ph["intended_s"]))
        end = cut_index(u, frames, key_list, origin_s)  # the same wall and off-axis rule as for the free runs
        for tap in tt.taps(RUN, label):
            if not any(b - 0.1 <= tap["press_s"] <= b + 0.3 for b, _ in planned):
                continue  # a closed-loop alignment press, not a planned tap
            s = int(np.searchsorted(u["t"], tap["t"][0]))
            e = s + len(tap["t"])
            if e > end:
                continue  # the window reaches a wall contact
            out.append(
                scenario(f"{label}-{tap['key']}-{tap['hold_ms']:.0f}ms-t{tap['press_s']:.1f}", tap_class(tap), label, s, e, u, frames, heading, rows, delay_ms)
            )
    return out


def build(delay_ms, tag, kinds):
    out = []
    for label in LABELS:
        data = sl.load(RUN, label)
        u = sl.updates(data)
        frames = fc.load(RUN, label)
        if len(frames) != len(u["t"]):
            raise SystemExit(f"{label}: update counts differ")
        key_list = sl.key_windows(RUN, label, data["origin_ns"])
        origin_s = data["origin_ns"] / 1e9
        end = cut_index(u, frames, key_list, origin_s)
        heading = unwrap_heading(u["yaw"])
        windows = {}
        for key, a, b in key_list:
            windows.setdefault(key, []).append((a, b))
        rows = inputs_for(windows, u["t"], delay_ms / 1000.0, STEER_DELAY_MS and STEER_DELAY_MS / 1000.0, STEER_RELEASE_MS and STEER_RELEASE_MS / 1000.0)
        add_drift_inputs(rows, windows, u["t"], delay_ms / 1000.0)
        suffix = tag
        for a_q, _ in windows.get("q", []):  # the Mushroom key: one use event at the row where it reaches the game
            k_q = int(np.searchsorted(u["t"], a_q + delay_ms / 1000.0))
            if 0 < k_q < len(rows):
                rows[k_q]["item"] = True
        if SURFACE_LABELS:
            lab = surface_labels(f"{RUN.relative_to(ROOT)}:{label}")
            for k in range(1, len(rows)):
                rows[k]["surface"] = "off_road" if lab[k - 1] > 0.5 else "road"
        if "free" in kinds:
            out.append(
                scenario(f"{label}-free{suffix}", "heldout_free" + suffix.replace("-", "_"), label,
                         0, end, u, frames, heading, rows, delay_ms)
            )
        if "window" in kinds:
            first = next((k for k, r in enumerate(rows) if r["throttle"] or r["brake"]), 0)
            # A free run cut at the first update with both keys held in reverse, an input-regime
            # rule declared before scoring (the model assumes the brake law alone there).
            pre = next((k for k in range(end - 1) if both_in_reverse(rows, u["speed"], k, k + 1)), end)
            if not tag and pre < end:
                out.append(scenario(f"{label}-free-pre-both", "heldout_free_pre_both", label, 0, pre,
                                    u, frames, heading, rows, delay_ms))
            # A window seeded from the observed state cannot know that a Mushroom is running, so
            # windows do not start between a use of the item and the end of its decay (110 rows).
            busy = np.zeros(len(rows), bool)
            for k_item in [k for k, r in enumerate(rows) if r.get("item")]:
                busy[k_item : k_item + 110] = True
            # The same for R: a window cannot be seeded while a hop, drift or mini-turbo may be running
            # (the drift state is not in the seed). Held for DRIFT_BUSY updates after its release.
            for k_h in [k for k, r in enumerate(rows) if r.get("drift")]:
                busy[k_h : k_h + DRIFT_BUSY] = True
            for s in range(max(first - 1, 1), end - MIN_UPDATES, WINDOW):
                e = min(s + WINDOW + 1, end)
                if busy[s]:
                    continue
                if e - s > MIN_UPDATES:
                    kind = "heldout_window" + suffix.replace("-", "_")
                    if both_in_reverse(rows, u["speed"], s, e):
                        kind += "_both_keys_reverse"
                    out.append(scenario(f"{label}-w{s}{suffix}", kind, label, s, e, u, frames, heading, rows, delay_ms))
        if SPLIT:
            for a0, b0 in segments_between_events(u, frames, key_list, origin_s):
                out.append(scenario(f"{label}-seg{a0}", "stretch_free", label, max(a0, 1), b0, u, frames, heading, rows, delay_ms))
                for s in range(max(a0, 1), b0 - MIN_UPDATES, WINDOW):
                    e = min(s + WINDOW + 1, b0)
                    if e - s > MIN_UPDATES:
                        out.append(scenario(f"{label}-seg{a0}-w{s}", "stretch_window", label, s, e, u, frames, heading, rows, delay_ms))
            print(label, "stretches between wall contacts:", segments_between_events(u, frames, key_list, origin_s))
        print(label, "updates", len(u["t"]), "cut at", end, "z", round(float(u["pos"][min(end, len(u["t"])) - 1, 2])))
    return out


def main():
    global CUT_RULE, RUN, LABELS, STATUS, STEER_DELAY_MS, STEER_RELEASE_MS, SURFACE_LABELS, SPLIT
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--delay-ms", type=float, help="default: models/mk8dx-4.0.0-input-path.v1.json")
    ap.add_argument("--steer-delay-ms", type=float, help="delay of the steering keys if it differs")
    ap.add_argument("--steer-release-delay-ms", type=float, help="delay of a steering key release if it differs from the press")
    ap.add_argument("--taps", action="store_true", help="export one scenario per isolated steering tap instead of free runs and windows")
    ap.add_argument("--surface-labels", action="store_true", help="label each update road or off_road from the residual signatures")
    ap.add_argument("--split-at-events", action="store_true", help="also score the free stretches between wall contacts, each seeded from the observed state")
    ap.add_argument("--cut-rule", choices=["classes", "legacy"], default="classes",
                    help="where a scenario ends at a contact: the classes of tools/wall_events.py, or the first speed drop or jump")
    ap.add_argument("--lag", type=int, help="integer lag in updates (N/60 s) instead of a delay")
    ap.add_argument("--sweep", action="store_true", help="also add free runs at other delays")
    ap.add_argument("--labels", default=",".join(LABELS), help="captures to export")
    ap.add_argument("--status", choices=["held_out", "in_sample"], default="held_out",
                    help="whether any law or the key delay was fitted on these captures")
    ap.add_argument("--run", type=Path, default=RUN, help="capture directory")
    args = ap.parse_args()
    CUT_RULE = args.cut_rule
    STEER_DELAY_MS = args.steer_delay_ms
    STEER_RELEASE_MS = args.steer_release_delay_ms
    SURFACE_LABELS = args.surface_labels
    SPLIT = args.split_at_events
    RUN, LABELS, STATUS = args.run, tuple(args.labels.split(",")), args.status
    if args.lag is not None:
        delay = args.lag * 1000.0 / 60.0
        what = f"integer key lag of {args.lag} update(s)"
    else:
        delay = args.delay_ms
        if delay is None:
            delay = json.loads((ROOT / "models/mk8dx-4.0.0-input-path.v1.json").read_text())[
                "parameters"
            ]["delay_ms"]
        what = f"key delay of {delay} ms"
    scenarios = build_taps(delay) if args.taps else build(delay, "", ("free", "window"))
    if args.sweep and not args.taps:
        for other in (0.0, 16.7, 33.3):
            scenarios += build(other, f"-delay{other:g}ms", ("free",))
    header = {
        "record": "header",
        "version": 1,
        "synthetic": False,
        "game": "Mario Kart 8 Deluxe",
        "game_version": "4.0.0",
        "main_build_id": MAIN_BUILD_ID,
        "derived_from": [f"{args.run.relative_to(ROOT)} ({', '.join(LABELS)})"],
        "key_input": what,
        "note": f"Fit status of these captures: {STATUS}. Inputs come from the key log with a fixed delay, not from the response. Coins are taken as 0 although the HUD showed 1 coin at the end of h1 and h3 (pickup time unknown), which changes the throttle limit by 0.05 at most. Reference values are copied from the raw captures.",
        "scenarios": len(scenarios),
    }
    with args.out.open("w") as f:
        f.write(json.dumps(header) + "\n")
        for s in scenarios:
            f.write(json.dumps(s, separators=(",", ":")) + "\n")
    print("scenarios", len(scenarios))


if __name__ == "__main__":
    main()
