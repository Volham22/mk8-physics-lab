#!/usr/bin/env python3
"""Boost panel contacts in the captures that have per-update physics blocks (TODO item 78). Read-only.

These runs were driven for other questions (drifts, boost stages), so what they show is a prediction to test, not an
evaluation. One sample per game update (`drift_state.load`). The game's own fields, offsets from the kart object:
the surface code of the ground under the kart (+564, kept while airborne), the ground flag (+524), the boost gain of
this update (+908), the base limit (+1068), the boosted limit (+1076, 0 without a boost) and the speed (+892). The
surface code of the local course mesh at the kart position is read too, to compare the two (needs decomp/).

A contact is a run of updates with the ground flag set and surface code 10. A panel boost is a run of updates with the
boosted limit at 1.2 times the base one. For each the tool counts the updates from the last contact update to the
last boosted one, both included, by the clock and by rows (they differ by one where two reads fall in one update or
one is missing).

Usage: panel_contacts.py [--trace LABEL]   (without --trace: one summary line per boost of every capture)
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drift_state as ds  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUN = "captures/suyu-discovery-fw225-drift-v"
# The captures that item 78 names. `sJ2` is the only one of session drift-v9.
CAPTURES = {label: 6 for label in ("kA2", "kC", "kD", "jB", "nK", "oA", "oB", "oC", "oD", "oG", "gJ")} | {"sJ2": 9}
SURFACE, GROUND, GAIN, LIMIT, BOOSTED, SPEED = 564, 524, 908, 1068, 1076, 892
PANEL = 10
THROTTLE_RATE = json.loads((ROOT / "models/mk8dx-4.0.0-longitudinal.v1.json").read_text())["parameters"]["mario"]["rate"]
PANEL_CAP = 1.2  # times the base limit; a mini-turbo that overlaps has a lower one (1.115 on Mario's standard kart)


def load(label):
    t, w, _ = ds.load(str(ROOT / f"{RUN}{CAPTURES[label]}"), label)
    words = w.astype("<f4").view("<u4")
    word = lambda offset: words[:, (ds.KART + offset) // 4]  # noqa: E731
    byte = lambda offset: (word(offset - offset % 4) >> (8 * (offset % 4))) & 0xFF  # noqa: E731
    return {
        "t": t,
        "update": np.round((t - t[0]) * 60).astype(int),
        "speed": ds.field(w, SPEED),
        "gain": ds.field(w, GAIN),
        "limit": ds.field(w, LIMIT),
        "boosted": ds.field(w, BOOSTED),
        "surface": word(SURFACE),
        "ground": byte(GROUND) != 0,
        "position": ds.field(w, ds.POSITION, 3),
        "drift": ds.field(w, ds.RAMP) > 0,
    }


def runs_of(mask):
    """(first, last) row of each run of True."""
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False].astype(int)))
    return [(int(a), int(b) - 1) for a, b in edges.reshape(-1, 2)]


def mesh_codes(position):
    import course_geometry as cg

    tris, normals, attr, _ = cg.load()
    out = []
    for p in position:
        _, i = cg.nearest(p, tris, normals, False)
        out.append(-1 if i is None else int(attr[i]))
    return np.array(out)


def boosts(d):
    """One row per boost: the panel contacts in it and how long it went on after the last one."""
    contact = d["ground"] & (d["surface"] == PANEL)
    out = []
    ratio = d["boosted"] / d["limit"]
    for a, b in runs_of(np.abs(ratio - PANEL_CAP) < 1e-3):
        inside = [(c, e) for c, e in runs_of(contact) if c <= b and e >= a]
        if not inside:
            continue
        last = inside[-1][1]
        # Rows are updates unless a read is missing: count by the clock and report what is missing.
        span = d["update"][b] - d["update"][last] + 1
        after = d["speed"][b + 1] - d["speed"][b] if b + 1 < len(d["speed"]) else None
        out.append({
            "first": a,
            "last": b,
            "contacts": inside,
            "boosted_updates": int(d["update"][b] - d["update"][a] + 1),
            "from_last_contact": int(span),
            "rows_from_last_contact": int(b - last + 1),
            "boost_after_it": bool(b + 1 < len(ratio) and d["boosted"][b + 1] > 0),
            "starts_on_contact": bool(inside[0][0] == a),
            "gain": sorted({round(float(x), 4) for x in d["gain"][a : b + 1]}),
            "cap": sorted({round(float(x), 4) for x in d["boosted"][a : b + 1] / d["limit"][a : b + 1]}),
            "entry_speed": float(d["speed"][a - 1]),
            "first_step": float(d["speed"][a] - d["speed"][a - 1]),
            # what is left of the first step after the gain and the throttle law; not meaningful at the cap
            "residual": float(d["speed"][a] - d["speed"][a - 1] - d["gain"][a] - THROTTLE_RATE * (d["limit"][a] - d["speed"][a - 1])),
            "top_speed": float(d["speed"][a : b + 1].max()),
            "first_fall": None if after is None else float(after),
            "drift_at_end": bool(d["drift"][b]),
            "ground_at_end": bool(d["ground"][b]),
        })
    return out


def lead(d):
    """Rows by which the game's code changes to 10 before the mesh code under the position does, per contact."""
    out = []
    for a, _ in runs_of(d["ground"] & (d["surface"] == PANEL)):
        first = max(a - 3, 0)
        mesh = mesh_codes(d["position"][first : a + 6]) % 32 == PANEL
        out.append(None if not mesh.any() else first + int(np.argmax(mesh)) - a)
    return out


def trace(label):
    d = load(label)
    mesh = mesh_codes(d["position"])
    found = boosts(d)
    if not found:
        print(label, "no panel boost")
        return
    for boost in found:
        for k in range(max(boost["first"] - 3, 0), min(boost["last"] + 6, len(d["t"]))):
            print(f"{label} {d['update'][k] - d['update'][boost['first']]:4d} s {d['speed'][k]:.4f} gain {d['gain'][k]:.4f} "
                  f"limit {d['limit'][k]:.4f} boosted {d['boosted'][k]:.4f} code {d['surface'][k]:3d} mesh {mesh[k]:3d} "
                  f"ground {int(d['ground'][k])} drift {int(d['drift'][k])}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--trace", choices=sorted(CAPTURES))
    args = ap.parse_args()
    if args.trace:
        trace(args.trace)
        return
    for label in CAPTURES:
        d = load(label)
        found = boosts(d)
        if not found:
            print(f"{label}: no panel boost (rows with ground code 10: {int((d['ground'] & (d['surface'] == PANEL)).sum())})")
        for b in found:
            fall = "none" if b["first_fall"] is None else f"{b['first_fall']:+.4f}"
            print(f"{label}: contacts {[(int(d['update'][c]), int(d['update'][e])) for c, e in b['contacts']]} "
                  f"boost {int(d['update'][b['first']])}-{int(d['update'][b['last']])} ({b['boosted_updates']} updates), "
                  f"from last contact {b['from_last_contact']} (rows {b['rows_from_last_contact']}), entry {b['entry_speed']:.4f} "
                  f"first step {b['first_step']:.4f} (residual {b['residual']:+.4f}) top {b['top_speed']:.4f} gain {b['gain']} cap {b['cap']} fall {fall} "
                  f"another boost after {int(b['boost_after_it'])} drift {int(b['drift_at_end'])} ground {int(b['ground_at_end'])} starts on contact {int(b['starts_on_contact'])}")
        print(f"{label}: code 10 leads the mesh under the position by {lead(d)} rows")


if __name__ == "__main__":
    main()
