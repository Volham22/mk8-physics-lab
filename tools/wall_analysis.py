#!/usr/bin/env python3
"""Offline analysis of the dev wall events (TODO item 40). Read-only; fits nothing.

Events: `experiments/mk8dx-4.0.0-wall-events.v1.json`, split `dev`, class `wall`, matched to a steep triangle of the Stadium mesh within
MATCH units (`tools/course_geometry.py`). The held-out events are never read (their responses are sealed in the file; this tool also
refuses any run of the held-out list). Event update `i` is the last update before the one-update drop, so `V[i]` and `M[i]` are before the
contact; `n` is the horizontal part of the mesh normal on the kart side.

Per event it writes: direction, approach speed, approach angle (0 = head on), x = -m.n / |m| (the quantity of the hypotheses of item 39),
the speed ratio at the first update with a visible drop (within 3 updates), the normal and tangential parts of the movement before and after
(restitution, tangent ratio), the heading kick over 6 updates, the contact duration (updates until the movement along the wall normal points
away) and the slide persistence below speed 2. Then it scores the hypotheses of the report section "Static reading of the wall response code":

  H1  speed factor at a contact write: grounded 0.9 (1 - x), airborne-flag branch 0.3 + 0.69 sqrt(1 - x^2) (x clamped to 0..1), and the
      earlier fit 0.99 - x, each against the measured ratio; forward and reverse apart. The 8 GDB-measured first writes of wall-v1 to wall-v3 are
      scored beside (exact factors; they chose the branch assignment, so they are in-sample for it).
  H2  rebound impulse: outward normal movement after the contact against 0.3 clamp(|v.n|, 2, 6) and the gate x < 0.7.
  H3  cooldown: an event within 34 updates after another in the same capture.
  H4  contact blocks: words of the 2 KB block of drift-v3 that change at wall events and rarely elsewhere (candidates only).

Usage: wall_analysis.py [--out experiments/mk8dx-4.0.0-wall-dev-analysis.v1.json]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import course_geometry as cg  # noqa: E402
import frames_check as fc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EVENTS = ROOT / "experiments/mk8dx-4.0.0-wall-events.v1.json"
FACTORS = ROOT / "experiments/mk8dx-4.0.0-wall-contact-factors.v1.json"
MATCH = 20.0
COOLDOWN_UPDATES = 34  # 1.0 falling by 0.03 per update (constants of the report section)
ANGLE_BINS = [0, 15, 30, 60, 90]
SPEED_BINS = [0, 2, 4.5, 7, 99]


def factor_grounded(x):
    return 0.9 * (1.0 - x)


def factor_airborne(x):
    return min(max(0.3 + 0.69 * np.sqrt(max(0.0, 1.0 - x * x)), 0.0), 1.0)


def factor_fit(x):
    return 0.99 - x


FORMS = {"grounded_0.9(1-x)": factor_grounded, "sine_0.3+0.69sqrt(1-x^2)": factor_airborne, "fit_0.99-x": factor_fit}


def wall_normal(pos, tris, normals):
    dist, w = cg.nearest(np.asarray(pos, float), tris, normals, True)
    if dist is None or dist > MATCH:
        return None
    n3 = normals[w].astype(float)
    if np.dot(n3[[0, 2]], np.asarray(pos)[[0, 2]] - tris[w].mean(0)[[0, 2]]) < 0:
        n3 = -n3
    return dist, n3


def x_of(m3, n3):
    """x = c - m^.n with c = -0.5 n.up for an upward-leaning normal, else 0 (the code's form, 'up' taken as +y)."""
    s = np.linalg.norm(m3)
    if s < 1e-6:
        return None
    c = -0.5 * n3[1] if n3[1] > 0 else 0.0
    return float(np.clip(c - np.dot(m3 / s, n3), 0.0, 1.0))


def first_drop_ratio(V, i):
    v0 = abs(V[i])
    for k in (1, 2, 3):
        if i + k < len(V) and abs(V[i + k]) < 0.97 * v0:
            return k, float(abs(V[i + k]) / v0)
    return None, None


def measure(fr, i, n3):
    n = n3[[0, 2]] / np.linalg.norm(n3[[0, 2]])
    t = np.array([-n[1], n[0]])
    m0 = fr.M[i].astype(float)
    mh = m0[[0, 2]]
    sp = float(np.linalg.norm(mh))
    out = {"update": int(i), "direction": "forward" if fr.V[i] > 0 else "reverse", "speed": round(abs(float(fr.V[i])), 3),
           "wall_normal_y": round(float(n3[1]), 3)}
    if sp < 0.3:
        return out
    nb, tb = float(np.dot(mh, -n)), float(np.dot(mh, t))
    out["angle_deg"] = round(float(np.degrees(np.arccos(np.clip(nb / sp, -1, 1)))), 1)
    out["x"] = round(x_of(m0, n3), 4)
    out["normal_before"], out["tangent_before"] = round(nb, 3), round(tb, 3)
    k, r = first_drop_ratio(fr.V, i)
    out["drop_update"], out["speed_ratio"] = k, None if r is None else round(r, 4)
    head = np.degrees(np.arctan2(fr.B[:, 2, 0], fr.B[:, 2, 2]))
    after = {}
    for j in (1, 2, 3, 6):
        if i + j < len(fr):
            m = fr.M[i + j][[0, 2]].astype(float)
            after[j] = {"speed": round(abs(float(fr.V[i + j])), 3), "normal": round(float(np.dot(m, -n)), 3),
                        "tangent": round(float(np.dot(m, t)), 3),
                        "heading_change_deg": round(float((head[i + j] - head[i] + 180) % 360 - 180), 2)}
    out["after"] = after
    # outward normal movement (along +n) in the next 6 updates: rebound
    outward = [float(np.dot(fr.M[i + j][[0, 2]], n)) for j in range(1, 7) if i + j < len(fr)]
    out["rebound_max"] = round(max(outward + [0.0]), 3)
    dur = next((j for j in range(1, 30) if i + j < len(fr) and np.dot(fr.M[i + j][[0, 2]], -n) <= 0), None)
    out["updates_to_leave"] = dur
    # slide persistence: updates with speed < 2 after the contact, ratio of consecutive movement lengths
    sl = [float(np.linalg.norm(fr.M[j + 1][[0, 2]]) / np.linalg.norm(fr.M[j][[0, 2]])) for j in range(i + 3, min(i + 14, len(fr) - 1))
          if np.linalg.norm(fr.M[j][[0, 2]]) < 2.0 and np.linalg.norm(fr.M[j][[0, 2]]) > 0.05]
    out["slide_ratio_median"] = round(float(np.median(sl)), 4) if len(sl) >= 3 else None
    out["slide_updates"] = len(sl)
    # return to the throttle law: first update after the contact with three speed rises in a row
    rise = next((j for j in range(2, 40) if i + j + 3 < len(fr)
                 and all(abs(fr.V[i + j + q + 1]) > abs(fr.V[i + j + q]) + 1e-4 for q in range(3))), None)
    out["updates_to_rise"] = rise
    return out


def load_frames(run, label):
    return fc.load(ROOT / "captures" / f"suyu-discovery-fw225-{run}", label)


def summarize_h1(rows):
    res = {}
    for d in ("forward", "reverse"):
        sel = [r for r in rows if r["direction"] == d and r.get("speed_ratio") is not None and r.get("x") is not None]
        entry = {"n": len(sel)}
        for name, f in FORMS.items():
            err = np.array([f(r["x"]) - r["speed_ratio"] for r in sel])
            entry[name] = {"rms": round(float(np.sqrt((err**2).mean())), 3), "bias": round(float(err.mean()), 3)} if len(err) else None
        res[d] = entry
    return res


def implied_writes(rows):
    """Number of writes n with pred^n = measured ratio, per form (telemetry holds the product of all writes before the read).
    A form that is right gives values near integers (1, 2, 3); chance puts half of them within 0.25 of an integer."""
    out = {}
    for name, f in list(FORMS.items())[:2]:
        for group, sel in (("all", rows), ("no_drift_runs", [r for r in rows if not r["run"].startswith("drift")])):
            ns = []
            for r in sel:
                if r.get("speed_ratio") is None or r.get("x") is None or not (0.01 < r["speed_ratio"] < 0.95):
                    continue
                p = f(r["x"])
                if 0.02 < p < 0.98:
                    ns.append(float(np.log(r["speed_ratio"]) / np.log(p)))
            ns = np.array(ns)
            out[f"{name}/{group}"] = {"n": len(ns), "median": round(float(np.median(ns)), 2) if len(ns) else None,
                                      "within_0.25_of_integer": round(float((np.abs(ns - np.round(ns)) < 0.25).mean()), 2) if len(ns) else None,
                                      "n_between_0.75_and_4.25": int(((ns > 0.75) & (ns < 4.25)).sum())}
    return out


def push_scores(rows):
    """H2b: rebound against the position push-out of the report (clamp(|m.n| k, 0.2, 2), k in 0.5, 1, 1.5)."""
    sel = [r for r in rows if r.get("normal_before") is not None and r["normal_before"] > 0.5]
    out = {"n": len(sel)}
    for k in (0.5, 1.0, 1.5):
        pred = np.array([min(max(r["normal_before"] * k, 0.2), 2.0) for r in sel])
        obs = np.array([r["rebound_max"] for r in sel])
        out[f"k={k}"] = {"rms": round(float(np.sqrt(((pred - obs) ** 2).mean())), 3), "corr": round(float(np.corrcoef(pred, obs)[0, 1]), 3)}
    obs = np.array([r["rebound_max"] for r in sel])
    out["constant_mean_rms"] = round(float(obs.std()), 3)
    return out


def gdb_hits():
    out = []
    for h in json.loads(FACTORS.read_text())["hits"]:
        x = h["abs_m_dot_n"]
        out.append({"run": h["run"], "direction": h["direction"], "x": x, "measured": h["factor"],
                    **{name: round(f(x), 3) for name, f in FORMS.items()}})
    return out


def h4_blocks(events):
    """Words of the 2 KB block of drift-v3 changing at wall events (within 0.1 s) and rarely elsewhere."""
    base = ROOT / "captures/suyu-discovery-fw225-drift-v3"
    cands = {}
    runs = sorted({e["label"] for e in events if e["run"] == "drift-v3"})
    for label in runs:
        p = base / f"{label}.block.ndjson"
        if not p.exists():
            continue
        rows = [json.loads(line) for line in open(p)]
        header, rows = rows[0], [r for r in rows[1:] if "hex" in r]
        if len(rows) < 50:
            continue
        t = np.array([(r["b"] + r["a"]) / 2 for r in rows]) / 1e9 - header["time_origin_ns"] / 1e9
        raw = np.frombuffer(b"".join(bytes.fromhex(r["hex"]) for r in rows), np.uint8).reshape(len(rows), header["size"])
        ev_t = [e["t_s"] for e in events if e["run"] == "drift-v3" and e["label"] == label]
        if not ev_t:
            continue
        near = np.zeros(len(t) - 1, bool)
        for te in ev_t:
            near |= np.abs(t[1:] - te) < 0.1
        for kind, dt in (("i", "<i4"), ("f", "<f4")):
            w = raw[:, : header["size"] // 4 * 4].copy().view(dt)
            for j in range(w.shape[1]):
                col = w[:, j]
                if kind == "f" and not np.all(np.isfinite(col)):
                    continue
                ch = col[1:] != col[:-1]
                inside, outside = int((ch & near).sum()), int((ch & ~near).sum())
                hit_events = sum(1 for te in ev_t if ch[np.abs(t[1:] - te) < 0.1].any())
                key = (j * 4, kind)
                c = cands.setdefault(key, {"events": 0, "events_hit": 0, "outside": 0, "samples": 0, "inside": 0})
                c["events"] += len(ev_t)
                c["events_hit"] += hit_events
                c["outside"] += outside
                c["inside"] += inside
                c["samples"] += len(t) - 1
    keep = []
    for (off, kind), c in cands.items():
        rate_in = c["events_hit"] / max(c["events"], 1)
        # a candidate changes at nearly every event but in few of the other 4 ms samples (a field that changes every update is not one)
        if rate_in >= 0.8 and c["outside"] / max(c["samples"], 1) < 0.02:
            keep.append({"offset": off, "kind": kind, **c, "event_rate": round(rate_in, 2),
                         "outside_rate": round(c["outside"] / max(c["samples"], 1), 4)})
    keep.sort(key=lambda c: c["outside_rate"])
    return keep[:25], len(cands)


def coverage(rows):
    grid = {}
    for r in rows:
        if r.get("angle_deg") is None:
            continue
        a = next(i for i in range(len(ANGLE_BINS) - 1) if r["angle_deg"] < ANGLE_BINS[i + 1] or i == len(ANGLE_BINS) - 2)
        s = next(i for i in range(len(SPEED_BINS) - 1) if r["speed"] < SPEED_BINS[i + 1] or i == len(SPEED_BINS) - 2)
        grid[(r["direction"], a, s)] = grid.get((r["direction"], a, s), 0) + 1
    table = {}
    for d in ("forward", "reverse"):
        table[d] = {f"{ANGLE_BINS[a]}-{ANGLE_BINS[a+1]} deg": {f"{SPEED_BINS[s]}-{SPEED_BINS[s+1]}": grid.get((d, a, s), 0)
                                                               for s in range(len(SPEED_BINS) - 1)} for a in range(len(ANGLE_BINS) - 1)}
    return table


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "experiments/mk8dx-4.0.0-wall-dev-analysis.v1.json")
    args = ap.parse_args()
    data = json.loads(EVENTS.read_text())
    dev = set(data["split"]["dev"])
    events = [e for e in data["events"] if e["split"] == "dev" and e["class"] == "wall" and e["run"] in dev]
    assert not any(e["sealed"] for e in events)
    tris, normals, _, _ = cg.load()
    rows, unmatched, prev = [], [], {}
    for e in sorted(events, key=lambda e: (e["run"], e["label"], e["update"])):
        fr = load_frames(e["run"], e["label"])
        i = e["update"]
        hit = wall_normal(fr.P[i], tris, normals)
        if hit is None:
            unmatched.append({"run": e["run"], "label": e["label"], "update": i, "position": e["position"]})
            continue
        dist, n3 = hit
        r = {"run": e["run"], "label": e["label"], "wall_distance": round(dist, 2), "keys": e["keys_held"],
             "charge_counter": e["charge_counter"], **measure(fr, i, n3)}
        last = prev.get((e["run"], e["label"]))
        r["since_previous_event"] = None if last is None else i - last
        prev[(e["run"], e["label"])] = i
        rows.append(r)
    summary = {"events_dev_wall": len(events), "matched": len(rows), "unmatched": unmatched}
    summary["h1_dev"] = summarize_h1(rows)
    summary["h1_gdb_hits"] = gdb_hits()
    summary["h1_implied_writes"] = implied_writes(rows)
    summary["h2_push"] = push_scores(rows)
    h2 = [r for r in rows if r.get("x") is not None and r.get("normal_before") is not None]
    pairs = [(0.3 * min(max(abs(r["normal_before"]), 2.0), 6.0), r["rebound_max"], r["x"], r["direction"]) for r in h2]
    summary["h2"] = {"n": len(pairs),
                     "gate_x_below_0.7": {"rebound_mean": round(float(np.mean([p[1] for p in pairs if p[2] < 0.7] or [np.nan])), 3),
                                          "n": sum(1 for p in pairs if p[2] < 0.7)},
                     "gate_x_at_least_0.7": {"rebound_mean": round(float(np.mean([p[1] for p in pairs if p[2] >= 0.7] or [np.nan])), 3),
                                             "n": sum(1 for p in pairs if p[2] >= 0.7)},
                     "corr_rebound_vs_impulse": round(float(np.corrcoef([p[0] for p in pairs], [p[1] for p in pairs])[0, 1]), 3)}
    rep = [r for r in rows if r["since_previous_event"] is not None]
    summary["h3"] = {"events_within_cooldown": [{"run": r["run"], "label": r["label"], "update": r["update"], "since": r["since_previous_event"],
                                                 "rebound_max": r.get("rebound_max")} for r in rep if r["since_previous_event"] <= COOLDOWN_UPDATES],
                     "events_after_cooldown_rebound_mean": round(float(np.mean([r["rebound_max"] for r in rep if r["since_previous_event"] > COOLDOWN_UPDATES
                                                                              and r.get("rebound_max") is not None] or [np.nan])), 3)}
    summary["h4_block_candidates"], summary["h4_words_scanned"] = h4_blocks([{**e} for e in events if e["run"] == "drift-v3"])
    summary["coverage"] = coverage(rows)
    for d in ("forward", "reverse"):
        sel = [r for r in rows if r["direction"] == d and r.get("speed_ratio") is not None]
        if sel:
            summary[f"{d}_medians"] = {
                "speed_ratio": round(float(np.median([r["speed_ratio"] for r in sel])), 3),
                "restitution_k3": round(float(np.median([-r["after"][3]["normal"] / r["normal_before"] for r in sel
                                                        if 3 in r["after"] and r["normal_before"] > 0.3] or [np.nan])), 3),
                "tangent_ratio_k3": round(float(np.median([r["after"][3]["tangent"] / r["tangent_before"] for r in sel
                                                          if 3 in r["after"] and abs(r["tangent_before"]) > 0.5] or [np.nan])), 3),
                "heading_change_k6_abs": round(float(np.median([abs(r["after"][6]["heading_change_deg"]) for r in sel if 6 in r["after"]])), 2),
                "updates_to_leave": float(np.median([r["updates_to_leave"] for r in sel if r["updates_to_leave"] is not None] or [np.nan])),
                "slide_ratio": round(float(np.median([r["slide_ratio_median"] for r in sel if r["slide_ratio_median"] is not None] or [np.nan])), 3)}
    out = {"schema": "mk8dx-wall-dev-analysis/v1", "main_build_id": data["main_build_id"], "course": "mario-kart-stadium (mesh of item 38)",
           "status": "derived numbers of the dev events only; no model fitted, held-out events not read", "summary": summary, "events": rows}
    args.out.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
