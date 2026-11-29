#!/usr/bin/env python3
"""Census of contact events in every per-update capture (TODO item 37). Read-only.

An event is a one-update speed drop above 0.25 or a one-update horizontal movement jump above 0.8
(the exporter rules of tools/heldout_scenarios.py, without its off-axis rule), with events within
15 updates merged into the first. The classes below are fixed rules, written before the response of
any event was inspected; they use only the movement vector, the speed and the key log:

    W = updates i-3 .. i+4 around the event update i
    landing      the vertical movement changes by more than 0.3 in one update inside W, after a
                 flight (the vertical movement exceeded 0.5 in the 40 updates before i)
    hop_landing  the same, with `h` held within 2.5 s before (the hop of a drift, which the model has)
    wall         not a landing, the horizontal movement is at least 0.3 long before or after, and
                 it turns by 10 degrees or more between update i and update i+3, or its length
                 falls to half or less (a vertical kick without a flight before it is a wall)
    transient    not a landing or wall, and `h` was held within 2.5 s before the event, or `q`
                 within 2.0 s (drift charge, release boost, Mushroom), at the input-path delay
    lowspeed     both horizontal movements below 0.3 (a slide along a wall or a stop: the angle of a
                 near-zero vector is noise, so no turn is measured)
    surface      not any of the above, and the speed falls with the direction unchanged: a speed
                 step the contact rules above did not explain (grass edge, a barrier scrape at
                 constant direction)
    unknown      the movement is unavailable (a missing read) at update i or i+3

`obstacle` (plaza pipes) cannot be told from a wall without the course geometry (item 38), so such
events are classed `wall`; the `region` field gives the position for that later split.

Evaluation protocol. The events file freezes a dev/held-out split (the lists below). Responses of
held-out events (what happens after the event) are NOT written to the file: they are `null` and
`sealed: true` until `--unseal-held-out` is given (item 44 only). Class, update, time, position and
keys before the event are written for both sets because the exporters need them.

Usage: wall_events.py [--out experiments/mk8dx-4.0.0-wall-events.v1.json] [--unseal-held-out]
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
CAPTURES = ROOT / "captures"
DELAY_S = json.loads((ROOT / "models/mk8dx-4.0.0-input-path.v1.json").read_text())["parameters"]["delay_ms"] / 1000.0
MERGE = 15
DROP, JUMP = 0.25, 0.8
LAND_DY = 0.3
FLIGHT_VY = 0.5
MIN_MOVE = 0.3
TURN_DEG, KEEP_RATIO = 10.0, 0.5
DRIFT_RECENT_S, ITEM_RECENT_S = 2.5, 2.0
CHARGE_OFFSET = 1776

DEV = ["steering-v1", "brake-v1", "surface-v1", "heldout-v1", "drift-v1", "drift-v2", "drift-v3"]
HELD_OUT = ["taps-v1", "late-v1", "boost-v1", "fresh-v1", "paired-v2", "drift-v4", "drift-v5"]
EXCLUDED = {("steering-v1", "a6"): "the game's highlight replay, not a drive"}
EXCITEBIKE = {"air-v1", "air-v2", "crest-v1", "crest-restore-v1", "gdb-v1"}


def split_of(run):
    return "dev" if run in DEV else "held_out" if run in HELD_OUT else "unsplit"


def labels(dirpath):
    out = [p.name[: -len(".steer.ndjson")] for p in sorted(dirpath.glob("*.steer.ndjson"))]
    out += [p.name[: -len(".reads.ndjson")] for p in sorted(dirpath.glob("*.reads.ndjson"))]
    return out


def raw_events(frames, merge=True, speed=None):
    """Candidate update indices. `speed` replaces `frames.V` for the drop test: the exporters pass the speed of
    `steering_law.updates`, so their candidates are those of the legacy rule and only the classes change the cut."""
    v, m = (frames.V if speed is None else speed), frames.M
    drop = np.where(np.diff(v) < -DROP)[0]
    jump = np.where(np.linalg.norm(np.diff(m, axis=0)[:, [0, 2]], axis=1) > JUMP)[0]
    found = sorted({int(x) for x in (*drop, *jump)})
    if not merge:
        return found
    merged = []
    for i in found:
        if not merged or i - merged[-1] > MERGE:
            merged.append(i)
    return merged


# Classes at which an exporter ends a scenario: the model has no law for them. A hop landing and a transient (drift
# charge, release or Mushroom) are modelled and do not end it. A landing after a flight that no hop explains does, because
# the model has no terrain to leave the ground from (its first check: `h2` of heldout-v1 ends at 521 and not at 659).
CUT_CLASSES = ("wall", "lowspeed", "surface", "unknown", "landing")


def first_contact(frames, windows, origin_s, start=0, stop=None, classes=CUT_CLASSES, speed=None):
    """Update index of the first candidate in [start, stop) whose class is in `classes` (TODO item 37), else `stop`.

    Every candidate is classified (not only the first of a merged burst), so a drop that begins as a transient and
    ends in a wall is still cut at the wall. `windows` is the (key, press_s, release_s) list of the capture in
    seconds from `origin_s`, the host time of the capture origin in seconds (`frames.t` is absolute host time).
    """
    stop = len(frames) if stop is None else stop
    for i in raw_events(frames, merge=False, speed=speed):
        if i < start or i >= stop:
            continue
        ks = key_state_at(windows, float(frames.t[i]) - origin_s)
        if classify(frames, i, ks)[0] in classes:
            return i
    return stop


def angle_between(a, b):
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na < 1e-6 or nb < 1e-6:
        return None
    return float(np.degrees(np.arccos(np.clip(np.dot(a, b) / (na * nb), -1, 1))))


def classify(fr, i, key_state):
    """Return (class, reason) from the fixed rules."""
    n = len(fr)
    if i + 3 >= n or i < 3:
        return "unknown", "window outside the capture"
    lo, hi = max(i - 3, 0), min(i + 4, n - 1)
    dy = float(np.max(np.abs(np.diff(fr.M[lo : hi + 1, 1]))))
    flight = float(np.max(np.abs(fr.M[max(i - 40, 0) : i, 1]))) > FLIGHT_VY
    if dy > LAND_DY and flight:
        if key_state["h_recent"]:
            return "hop_landing", f"vertical movement step {dy:.2f} after a flight, `h` pressed shortly before (a modelled hop)"
        return "landing", f"vertical movement step {dy:.2f} after a flight"
    before, after = fr.M[i][[0, 2]], fr.M[i + 3][[0, 2]]
    if max(np.linalg.norm(before), np.linalg.norm(after)) < MIN_MOVE:
        return "lowspeed", "horizontal movement below 0.3 before and after"
    turn = angle_between(before, after)
    ratio = float(np.linalg.norm(after) / max(np.linalg.norm(before), 1e-9))
    if (turn is not None and turn >= TURN_DEG) or ratio <= KEEP_RATIO:
        return "wall", f"turn {turn if turn is None else round(turn, 1)} deg, length ratio {ratio:.2f}"
    if key_state["h_recent"] or key_state["q_recent"]:
        return "transient", "drift or Mushroom key shortly before"
    if fr.V[i + 1] < fr.V[i] - 0.05 or ratio < 0.95:
        return "surface", f"speed step with the direction unchanged (turn {turn if turn is None else round(turn, 1)} deg)"
    return "unknown", "no rule applies"


def key_state_at(windows, t):
    """Keys at the game at time `t` (the key log shifted by the input-path delay)."""
    te = t - DELAY_S
    held = sorted({k for k, a, b in windows if a <= te < b})

    def recent(key, span):
        return any(k == key and a <= te < b + span for k, a, b in windows)

    return {"held": held, "h_recent": recent("h", DRIFT_RECENT_S), "q_recent": recent("q", ITEM_RECENT_S)}


def load_charge(run, label, origin_ns):
    path = run / f"{label}.block.ndjson"
    if not path.exists():
        return None
    import charge_scan as cs

    header, t, raw = cs.load(run, label)
    n = raw.shape[1] // 4
    col = raw[:, :n * 4].copy().view("<f4")[:, CHARGE_OFFSET // 4]
    return (t - origin_ns) / 1e9, col


def missing_reads(run, label, t0, t1, origin_ns):
    path = run / f"{label}.steer.ndjson"
    if not path.exists():
        return None
    rows = [json.loads(line) for line in open(path)][1:]
    miss = 0
    for r in rows:
        if "b" not in r["o"] or "a" not in r["o"]:
            miss += 1  # a read with no time bracket is itself missing
            continue
        t = ((r["o"]["b"] + r["o"]["a"]) / 2 - origin_ns) / 1e9
        if t0 <= t <= t1 and ("hex" not in r["o"] or "hex" not in r["m"]):
            miss += 1
    return miss


def rnd(x, k=4):
    return [round(float(v), k) for v in x]


def load_frames(run, label):
    if (run / f"{label}.steer.ndjson").exists():
        return fc.load_steer(run, label)
    header = json.loads(open(run / f"{label}.reads.ndjson").readline())
    addresses = sl.COURSES.get(header.get("profile_id")) or sl.STADIUM
    return fc.load_pages(run, label, addresses)


def census(run, label, unseal):
    fr = load_frames(run, label)
    if len(fr) < 20:
        return [], None
    header_path = run / (f"{label}.steer.ndjson" if (run / f"{label}.steer.ndjson").exists() else f"{label}.reads.ndjson")
    origin = json.loads(open(header_path).readline())["time_origin_ns"]
    kb = run / f"{label}.keyboard.ndjson"
    try:
        windows = sl.key_windows(run, label, origin) if (kb.exists() or (run / "keyboard.ndjson").exists()) else []
    except Exception:  # a key log that cannot be read leaves the keys unknown
        windows = []
    keys_known = bool(windows)
    charge = load_charge(run, label, origin)
    sealed_split = split_of(run.name.replace("suyu-discovery-fw225-", "")) == "held_out"
    events = []
    for i in raw_events(fr):
        t = float(fr.t[i] - origin / 1e9)
        ks = key_state_at(windows, t) if keys_known else {"held": None, "h_recent": False, "q_recent": False}
        cls, reason = classify(fr, i, ks)
        ev = {
            "run": run.name.replace("suyu-discovery-fw225-", ""),
            "label": label,
            "update": i,
            "t_s": round(t, 4),
            "class": cls,
            "reason": reason,
            "position": rnd(fr.P[i], 2),
            "heading_deg": round(float(np.degrees(np.arctan2(fr.B[i][2][0], fr.B[i][2][2]))), 2),
            "speed_before": round(float(fr.V[i]), 4),
            "movement_before": rnd(fr.M[i]),
            "keys_held": ks["held"],
            "keys_known": keys_known,
        }
        if charge is not None:
            ct, cv = charge
            ev["charge_counter"] = round(float(cv[int(np.abs(ct - t).argmin())]), 2)
        else:
            ev["charge_counter"] = None
        ev["missing_reads_near"] = missing_reads(run, label, t - 0.2, t + 0.5, origin)
        if sealed_split and not unseal:
            ev.update(sealed=True, speed_after=None, movement_after=None, speed_min_next_10=None)
        else:
            nxt = fr.V[i + 1 : i + 11]
            ev.update(
                sealed=False,
                speed_after=round(float(fr.V[min(i + 1, len(fr) - 1)]), 4),
                movement_after=rnd(fr.M[min(i + 3, len(fr) - 1)]),
                speed_min_next_10=round(float(nxt.min()), 4) if len(nxt) else None,
            )
        events.append(ev)
    return events, len(fr)


def build(unseal, runs=None):
    events, captures, skipped = [], [], []
    for d in sorted(CAPTURES.glob("suyu-discovery-fw225-*")):
        short = d.name.replace("suyu-discovery-fw225-", "")
        if runs and short not in runs:
            continue
        for label in labels(d):
            if (short, label) in EXCLUDED:
                skipped.append({"run": short, "label": label, "reason": EXCLUDED[(short, label)]})
                continue
            try:
                ev, n = census(d, label, unseal)
            except Exception as exc:  # a capture that cannot be loaded is reported, not guessed
                skipped.append({"run": short, "label": label, "reason": f"{type(exc).__name__}: {exc}"})
                continue
            if n is None:
                skipped.append({"run": short, "label": label, "reason": "fewer than 20 updates"})
                continue
            course = "excitebike" if short in EXCITEBIKE else "not_excitebike"  # by run name, not measured
            for e in ev:
                e["split"] = split_of(short)
                e["course_by_run"] = course
            captures.append({"run": short, "label": label, "split": split_of(short), "course_by_run": course, "updates": n, "events": len(ev)})
            events.extend(ev)
    return events, captures, skipped


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "experiments/mk8dx-4.0.0-wall-events.v1.json")
    ap.add_argument("--unseal-held-out", action="store_true", help="write held-out responses (item 44 only)")
    ap.add_argument("--runs", help="comma-separated run names without the session prefix")
    args = ap.parse_args()
    events, captures, skipped = build(args.unseal_held_out, set(args.runs.split(",")) if args.runs else None)
    doc = {
        "schema": "mk8dx-wall-events/v1",
        "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
        "rules": {
            "drop": DROP, "jump": JUMP, "merge_updates": MERGE, "landing_dy": LAND_DY, "flight_vy": FLIGHT_VY, "min_move": MIN_MOVE,
            "wall_turn_deg": TURN_DEG, "wall_length_ratio": KEEP_RATIO,
            "drift_recent_s": DRIFT_RECENT_S, "item_recent_s": ITEM_RECENT_S, "key_delay_s": DELAY_S,
            "charge_offset": CHARGE_OFFSET,
        },
        "split": {"dev": DEV, "held_out": HELD_OUT, "unsplit": "every other run (Excitebike, page-read, gdb, paired-v1/v3, crest, cap-*)",
                  "held_out_sealed": not args.unseal_held_out},
        "skipped": skipped,
        "captures": captures,
        "events": events,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, indent=1) + "\n")
    from collections import Counter

    for split in ("dev", "held_out", "unsplit"):
        c = Counter(e["class"] for e in events if e["split"] == split)
        print(split, sum(c.values()), dict(c))
    print("captures", len(captures), "skipped", len(skipped))


if __name__ == "__main__":
    main()
