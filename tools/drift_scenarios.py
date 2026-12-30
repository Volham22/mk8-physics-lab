#!/usr/bin/env python3
"""Export drift windows as scenarios for the Rust kart model (TODO 17.8 to 17.10).

Read-only. One scenario per `h` window of a capture: seeded from the observed state 6 updates before the press and run to
the release plus TAIL updates or to the first wall event (a speed drop above 0.25 in one update or a movement jump above 0.8),
whichever comes first. The input of every update comes from the key log at the 22.5 ms input-path delay (`drift` is
`h` held, `stick_scale` 0.5 for the `d` modifier). `--no-drift` writes the same windows with the drift flags removed: the
ground model alone, which is the baseline the drift model has to beat. The reference values are copied from the capture.

Chains and late keys (TODO item 32):
- A window whose seed would fall in the release of the drift before it (RELEASE_UPDATES) cannot be seeded: the seed holds
  no release state. It is merged into the scenario of that drift, which runs on through both. `windows` lists the presses
  and releases inside a scenario. `--chains split` gives the old one scenario per press (the files made before item 32).
- `key_lags` compares the update at which the game shows each key with the update the delay model expects: the take-off for
  `h`, and for the stick the filtered stick of a memory block, if the run has one. A lag of LATE or more sets `late_keys`:
  such a window tests the key path of the session, not the drift model, and is reported apart. The inputs are never moved.
- `--surface` labels every update "road" or "off_road" from the surface factor that the game stores (kart+1084, a memory
  block is needed). Without it the model has the kart on the road everywhere.
- `--turns RUN:LABELS` takes the steering presses of 0.7 s or more instead of the `h` windows: runs with an automatic drift.
- `--cut-grass` also ends a scenario at the first update on grass (surface code 6 of the local course mesh).

Usage: drift_scenarios.py --out FILE --set fit|heldout|all|none [--extra RUN:LABELS] [--no-drift] [--tail 45] [--cut-grass]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drift_law as dl  # noqa: E402
import frames_check as fc  # noqa: E402
import heldout_scenarios as hs  # noqa: E402
import wall_events as we  # noqa: E402
import steering_law as sl  # noqa: E402
from model_scenarios import MAIN_BUILD_ID, unwrap_heading  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SETS = {
    "fit": [("captures/suyu-discovery-fw225-drift-v2", ["uA"]), ("captures/suyu-discovery-fw225-drift-v3", ["uB", "uC", "uD", "uE", "uF", "uG", "uH"])],
    "heldout": [("captures/suyu-discovery-fw225-drift-v3", [f"v{c}" for c in "ABCDEFGH"])],
}
PRE = 6
RELEASE_UPDATES = 66  # the grip of drift model v2 is back after 20 + (0.98 - 0.75) / 0.005 updates
LATE = 3  # updates; the undisturbed keys of drift-v3 to -v5 lie between -2 and 2
TAKEOFF_AFTER = 1  # updates from a press to the take-off
GRASS = 6
STEER_KEYS, TURN_S = ("Left", "Right"), 0.7
KART, SURFACE_SCALE = 104, 1084  # the kart object in a memory block, and the factor of the surface on the limits


def wall_event(u, frames, start, stop, key_list=(), origin_s=0.0):
    """First contact in [start, stop): by the classes of tools/wall_events.py (a hop landing or a charge or boost
    transient does not end a window), or the legacy first speed drop above 0.25 or movement jump above 0.8."""
    if hs.CUT_RULE == "classes":
        return we.first_contact(frames, key_list, origin_s, start, stop, speed=u["speed"])
    v = u["speed"]
    drop = np.where(np.diff(v[start:stop]) < -0.25)[0]
    jump = np.where(np.linalg.norm(np.diff(frames.M[start:stop], axis=0)[:, [0, 2]], axis=1) > 0.8)[0]
    cands = [int(x[0]) + start for x in (drop, jump) if len(x)]
    return min(cands) if cands else stop


def chains(windows, pre=PRE, release=RELEASE_UPDATES):
    """Groups consecutive `h` windows (i_press, i_release): one starts a new group if its seed is past the last release."""
    groups = []
    for w in windows:
        if groups and w["i_press"] - pre < groups[-1][-1]["i_release"] + release:
            groups[-1].append(w)
        else:
            groups.append([w])
    return groups


def stick_received(q, speed, angle, ramp):
    """The stick toward the drift that the game received at each update of a drift, in key units (1, 0.5, 0, -0.5, -1), from
    the filtered stick: undoes the filters of the drift model. NaN outside a drift and where no key value fits."""
    p = json.loads((ROOT / "models/mk8dx-4.0.0-drift.v6.json").read_text())["parameters"]
    side, last = np.sign(angle), np.r_[0, q[:-1]]
    hop = (ramp == 0) & (angle != 0) & np.r_[False, angle[:-1] != 0]
    on = (ramp > 0) & (angle != 0)
    rate = p["hop"]["stick_rate_const"] + p["hop"]["stick_rate_per_speed"] * np.r_[speed[:1], speed[:-1]]
    x = np.where(hop, (last + (q - last) / rate) / p["hop"]["stick_scale"], last + (q - last) / p["yaw"]["stick_filter"]) * side
    out = np.full(len(q), np.nan)
    for key, value in ((1, 1), (0.5, p["yaw"]["half_stick_in"]), (0, 0), (-0.5, p["yaw"]["half_stick_out"]), (-1, -1)):
        out[on & (np.abs(x - value) < 0.05)] = key
        out[hop & (np.abs(x - key) < 0.12)] = key
    return out


def surface_labels(run, label, times):
    """The surface at each update, from the block read nearest in time after it (the value lasts for a whole update)."""
    import charge_scan as cs

    _, t, raw = cs.load(run, label)
    scale = raw[:, KART + SURFACE_SCALE : KART + SURFACE_SCALE + 4].copy().view("<f4")[:, 0]
    i = np.clip(np.searchsorted(t / 1e9, times), 0, len(t) - 1)
    return ["off_road" if x < 1 else "road" for x in scale[i]]


def first_match(got, want, expected, search=20):
    """Updates from `expected` to the first update from 3 before it on where `got` equals `want`, or None."""
    start = max(expected - 3, 0)
    hit = np.where(got[start : expected + search] == want)[0]
    return int(hit[0]) + start - expected if len(hit) else None


def key_lags(run, label, windows, vy, key_list, delay_s):
    """One row per `h` press and per stick change in the drifts of `windows`: the lag in updates against the delay model."""
    rows = []
    for w in windows:
        i = w["i_press"]
        jump = np.diff(vy, prepend=vy[0]) > 0.5
        rows.append({"key": "h", "press_s": w["press_s"], "lag": first_match(jump, True, i + TAKEOFF_AFTER)})
    if not (Path(run) / f"{label}.block.ndjson").exists():
        return rows
    import drift_state as state

    bt, words, _ = state.load(run, label)
    angle = state.field(words, state.ANGLE)
    got = stick_received(state.field(words, state.STICK), state.field(words, state.SPEED), angle, state.field(words, state.RAMP))
    held = lambda key, s: any(k == key and a <= s < b for k, a, b in key_list)  # noqa: E731
    for w in windows:
        previous = None
        for s in sorted({x for k, a, b in key_list if k in ("Left", "Right", "d") for x in (a, b) if w["press_s"] + 0.01 < x < w["release_s"] - 0.03}):
            i = int(np.searchsorted(bt, s + delay_s))
            now = s + 0.003  # the keys of one plan step go down and up within this time
            stick = (held("Right", now) - held("Left", now)) * (0.5 if held("d", now) else 1.0)
            if i >= len(bt) or angle[i] == 0 or stick == previous:
                continue
            previous = stick
            rows.append({"key": "stick", "press_s": round(s, 4), "toward": float(stick * np.sign(angle[i])), "lag": first_match(got, stick * np.sign(angle[i]), i)})
    return rows


def is_late(lags):
    return any(r["lag"] is not None and r["lag"] >= LATE for r in lags)


def first_grass(positions, start, stop):
    import course_geometry as cg

    tris, normals, attr, _ = cg.load()
    on = lambda i: attr[cg.nearest(positions[i], tris, normals, False)[1]] == GRASS  # noqa: E731
    return next((i for i in range(start, stop) if on(i)), stop)


def build(run, label, kind, tail, drift, merge=True, cut_grass=False, surface=False, turns=False):
    data = sl.load(run, label)
    u = sl.updates(data)
    frames = fc.load(run, label)
    if len(frames) != len(u["t"]):
        return []
    heading = unwrap_heading(u["yaw"])
    key_list = sl.key_windows(run, label, data["origin_ns"])
    origin_s = data["origin_ns"] / 1e9
    windows = {}
    for key, a, b in key_list:
        windows.setdefault(key, []).append((a, b))
    delay = json.loads((ROOT / "models/mk8dx-4.0.0-input-path.v1.json").read_text())["parameters"]["delay_ms"]
    rows = hs.inputs_for(windows, u["t"], delay / 1000.0)
    if drift:
        hs.add_drift_inputs(rows, windows, u["t"], delay / 1000.0)
    if surface:
        for row, name in zip(rows, surface_labels(run, label, u["t"] + origin_s)):
            row["surface"] = name
    out = []
    if turns:
        presses = [(a, b) for k, a, b in key_list if k in STEER_KEYS and b - a >= TURN_S]
        at = [[int(np.searchsorted(u["t"], x + delay / 1000.0)) for x in press] for press in presses]
        windows_h = [{"i_press": i, "i_release": j, "press_s": a, "release_s": b, "n": n} for n, ((i, j), (a, b)) in enumerate(zip(at, presses))]
    else:
        windows_h = [w | {"n": n} for n, w in enumerate(dl.cut(str(run), label))]
    for group in chains(windows_h) if merge else [[w] for w in windows_h]:
        w, n = group[0], group[0]["n"]
        s = max(w["i_press"] - PRE, 1)
        stop = min(group[-1]["i_release"] + tail, len(u["t"]) - 1)
        if cut_grass:
            stop = first_grass(frames.P, w["i_press"], stop)
        e = wall_event(u, frames, w["i_press"], stop, key_list, origin_s) + 1
        if e - s < 40:
            continue
        name = "turn" if turns else "drift"
        sc = hs.scenario(f"{label}-{name}" if n == 0 else f"{label}-{name}{n + 1}", kind, label, s, e, u, frames, heading, rows, delay)
        sc["fit_status"] = {"steering": hs.STATUS, "frames": hs.STATUS, "speed_laws": hs.STATUS, "drift": kind.split("_")[-1]}
        if merge and not turns:
            inside = [g for g in group if g["i_press"] < e - 1]
            sc["windows"] = [{"n": g["n"], "press": g["i_press"] - s - 1, "release": g["i_release"] - s - 1} for g in inside]
            sc["key_lags"] = key_lags(run, label, inside, frames.M[:, 1], key_list, delay / 1000.0)
            sc["late_keys"] = is_late(sc["key_lags"])
        out.append(sc)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--set", default="all", choices=["fit", "heldout", "all", "none"])
    ap.add_argument("--extra", action="append", default=[], help="RUN:LABEL,LABEL of further captures, kind 'drift_other'")
    ap.add_argument("--turns", action="append", default=[], help="RUN:LABEL,LABEL, see above")
    ap.add_argument("--no-drift", action="store_true")
    ap.add_argument("--tail", type=int, default=45)
    ap.add_argument("--status", default="held_out")
    ap.add_argument("--cut-rule", choices=["classes", "legacy"], default="classes")
    ap.add_argument("--chains", choices=["merge", "split"], default="merge")
    ap.add_argument("--cut-grass", action="store_true")
    ap.add_argument("--surface", action="store_true")
    args = ap.parse_args()
    options = {"merge": args.chains == "merge", "cut_grass": args.cut_grass, "surface": args.surface}
    hs.CUT_RULE = args.cut_rule
    scenarios = []
    for name in ("fit", "heldout") if args.set == "all" else (() if args.set == "none" else (args.set,)):
        hs.STATUS = "in_sample" if name == "fit" else "held_out"
        for run, labels in SETS[name]:
            for label in labels:
                scenarios += build(ROOT / run, label, f"drift_{name}", args.tail, not args.no_drift, **options)
    for spec in args.extra:
        run, labels = spec.split(":")
        hs.STATUS = args.status
        for label in labels.split(","):
            scenarios += build(ROOT / run, label, "drift_other", args.tail, not args.no_drift, **options)
    for spec in args.turns:
        run, labels = spec.split(":")
        hs.STATUS = args.status
        for label in labels.split(","):
            scenarios += build(ROOT / run, label, "turn_other", args.tail, not args.no_drift, turns=True, **options)
    header = {
        "record": "header", "version": 1, "synthetic": False, "game": "Mario Kart 8 Deluxe", "game_version": "4.0.0",
        "main_build_id": MAIN_BUILD_ID, "derived_from": ["drift captures (see the report sections of items 17.5 to 17.9)"],
        "key_input": "key delay from models/mk8dx-4.0.0-input-path.v1.json",
        "note": "Drift windows seeded 6 updates before the h press. Left drifts u* are the fit set (in sample), Right drifts v* the held-out set. " + ("Drift flags removed (ground model only)." if args.no_drift else ""),
        "scenarios": len(scenarios),
    }
    with args.out.open("w") as f:
        f.write(json.dumps(header) + "\n")
        for sc in scenarios:
            f.write(json.dumps(sc, separators=(",", ":")) + "\n")
    print("scenarios", len(scenarios), [s["id"] + ":" + str(len(s["inputs"])) for s in scenarios][:20])


if __name__ == "__main__":
    main()
