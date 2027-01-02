#!/usr/bin/env python3
"""The boost panel law against the controlled runs of session `panel-v1` (TODO item 83).

The constants come from the code (gain, cap, length of the timer); the runs check them and fix the part the code reading
left open: which point about the kart meets the panel. Read-only; needs the captures and the local collision mesh.

Usage:
  panel_fit.py [--run DIR] [publish]    print the measures; `publish` writes the model file
  panel_fit.py --run DIR --labels a,b   the same measures for other runs (the evaluation, item 85)
"""

import argparse
import json

import numpy as np

import course_geometry as cg
import drift_state as ds
import panel_contacts as pc

MODEL = pc.ROOT / "models/mk8dx-4.0.0-boost-panel.v1.json"
LONGITUDINAL = pc.ROOT / "models/mk8dx-4.0.0-longitudinal.v1.json"
SESSION = "captures/suyu-discovery-fw225-panel-v1"
# The footprint was chosen on the first set; the second set is the check. Both have been looked at: training data.
FIT = "restA medA limitD twoC mlateA mearlyB mafterA fallP".split()
CHECK = "restB medB limitB limitC limitE twoB mearlyC mearlyF".split()
GAIN, CAP_SCALE, DURATION = 0.35, 1.2, 60
HALF_LENGTH, HALF_WIDTH = 2.0, 2.0
PANEL_CODE = 10  # the surface code of the mesh and of the kart's ground record


def panel_triangles():
    """The (x, z) corners of the panels of the Stadium (game data: read from decomp/, never written out)."""
    triangles, _, attributes, _ = cg.load()
    return triangles[attributes % 32 == PANEL_CODE][:, :, [0, 2]]


def over(points, triangles):
    """Which (x, z) points lie on a triangle."""
    a = triangles[:, 0]
    u, v = triangles[:, 1] - a, triangles[:, 2] - a
    det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    d = points[:, None, :] - a[None]
    s = (d[..., 0] * v[:, 1] - d[..., 1] * v[:, 0]) / det
    t = (u[:, 0] * d[..., 1] - u[:, 1] * d[..., 0]) / det
    return ((s >= -1e-6) & (t >= -1e-6) & (s + t <= 1 + 1e-6)).any(1)


def footprint(position, forward, half_length, half_width, triangles):
    """Whether a rectangle about the kart (3 by 3 points: ends, sides and middle) meets a panel."""
    side = np.stack([-forward[:, 1], forward[:, 0]], 1)
    hit = np.zeros(len(position), bool)
    for ahead in (-half_length, 0.0, half_length):
        for across in (-half_width, 0.0, half_width):
            hit |= over(position + ahead * forward + across * side, triangles)
    return hit


def measure(label, run, rate, triangles):
    d = pc.load(label, run)
    _, _, basis = ds.load(run, label, basis=True)
    forward = basis[:, 2][:, [0, 2]]
    forward = forward / np.linalg.norm(forward, axis=1)[:, None]
    position = d["position"][:, [0, 2]]
    speed, limit, o = d["speed"], d["limit"], d["object"]
    contact = d["ground"] & (d["surface"] == PANEL_CODE)
    # Rows from the game's first row on a panel to the model's: the footprint at the recorded position.
    mine = footprint(position, forward, HALF_LENGTH, HALF_WIDTH, triangles) & d["ground"]
    start_rows = []
    for a, b in pc.runs_of(contact):
        near = [x for x, y in pc.runs_of(mine) if x <= b + 3 and y >= a - 3]
        start_rows.append(int(near[0] - a) if near else None)
    rows = set()
    for a, b in pc.runs_of(contact):
        rows.update(range(max(a - 4, 0), min(b + 5, len(speed))))
    rows = np.array([k for k in sorted(rows) if d["ground"][k]], dtype=int)
    wrong = {}
    for name, size in (("point", (0.0, 0.0)), ("square", (HALF_LENGTH, HALF_WIDTH))):
        hit = footprint(position[rows], forward[rows], *size, triangles)
        wrong[name] = int((hit != contact[rows]).sum())
    boosts = pc.boosts(d)
    # The rise: every step under the cap of a boost that came from a panel, on the ground, up to the first drop of speed
    # of the boost (a hit or a bounce; walls are not part of this law).
    steps, ends = [], []
    for b in boosts:
        contacts = [(c, e) for c, e in pc.runs_of(contact) if c <= b["last"] and e >= b["first"]]
        # In rows, one per update: the timer shows that no update was lost where the host clock jumps.
        end = contacts[-1][1] + DURATION - 1
        # The row before the boost can hold the Mushroom's full timer: it is asked for one update before it acts.
        low = max(b["first"] - 1, 0)
        used = np.flatnonzero(o["timer_mushroom"][low : b["last"] + 1] == pc.MUSHROOM_UPDATES) + low
        ends.append(int(b["last"] - max([end] + [k + pc.MUSHROOM_UPDATES for k in used])))
        for k in range(b["first"], b["last"] + 1):
            cap = CAP_SCALE * limit[k]
            if k > b["first"] and speed[k] < speed[k - 1] - 0.05:
                break
            if not d["ground"][k] or speed[k] >= cap - 1e-3 or d["update"][k] - d["update"][k - 1] != 1:
                continue
            if o["timer_mushroom"][max(k - 1, 0)] or speed[k] < speed[k - 1]:
                continue  # the Mushroom's own rise, or a drop
            want = min(speed[k - 1] + max(0.0, rate * (limit[k] - speed[k - 1])) + GAIN, cap)
            steps.append((float(speed[k] - want), bool(speed[k - 1] > limit[k])))
    return {
        "rows": len(rows), "wrong": wrong, "steps": steps,
        "end_minus_rule": ends, "start_rows": start_rows,
        "start": [int(o["active"][c] == 1) for c, _ in pc.runs_of(contact)],
        "top": [float(speed[b["first"] : b["last"] + 1].max() / b["limit"]) for b in boosts if not b["coins"]],
        "timer_on_contact": sorted({int(v) for v in o["timer_panel"][contact]}),
    }


def summary(labels, run, rate, triangles):
    all_ = [measure(label, run, rate, triangles) for label in labels]

    def join(key):
        return [v for m in all_ for v in m[key]]

    steps = join("steps")
    residual = np.array([s for s, _ in steps])
    return {
        "runs": labels,
        "contacts": len(join("start")),
        "active_on_first_contact_update": sum(join("start")),
        "timer_read_on_contact_updates": sorted({v for m in all_ for v in m["timer_on_contact"]}),
        "end_minus_rule_rows": {str(v): join("end_minus_rule").count(v) for v in sorted(set(join("end_minus_rule")))},
        "rise_steps": len(steps),
        "rise_steps_above_limit": sum(above for _, above in steps),
        "rise_max_abs_residual": float(np.abs(residual).max()) if len(residual) else None,
        "top_speed_over_limit_mean": float(np.mean(join("top"))) if join("top") else None,
        "model_start_minus_game_rows": {str(v): join("start_rows").count(v) for v in set(join("start_rows"))},
        "ground_rows_about_contacts": sum(m["rows"] for m in all_),
        "rows_wrong_with_point": sum(m["wrong"]["point"] for m in all_),
        "rows_wrong_with_square": sum(m["wrong"]["square"] for m in all_),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--run", default=str(pc.ROOT / SESSION))
    parser.add_argument("--labels", help="summarise these runs instead of the fit and check sets")
    parser.add_argument("command", nargs="?", choices=["publish"])
    args = parser.parse_args()
    rate = json.loads(LONGITUDINAL.read_text())["parameters"]["mario"]["rate"]
    triangles = panel_triangles()
    if args.labels:
        if args.command:
            parser.error("the model is not written from other runs")
        print(json.dumps(summary(args.labels.split(","), args.run, rate, triangles), indent=1))
        return
    measured = {"fit": summary(FIT, args.run, rate, triangles), "check": summary(CHECK, args.run, rate, triangles)}
    print(json.dumps(measured, indent=1))
    if args.command != "publish":
        return
    model = {
        "id": "mk8dx-4.0.0-boost-panel-v1",
        "version": 1,
        "game": "Mario Kart 8 Deluxe",
        "game_version": "4.0.0",
        "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
        "synthetic": False,
        "scope": "Boost panels of Mario Kart Stadium, 150cc Time Trial, Mario, standard kart, tires and glider, zero "
                 "coins, throttle held. Speed is the signed forward speed in native units per update.",
        "step": {"update_rate_hz": 60},
        "law": {
            "start": "the first update on which the kart is on the ground and on a panel is boosted; no delay",
            "rise": "while boosting: v = min(v + max(0, road_throttle_step) + accel_extra, cap_scale * limit), the "
                    "throttle step computed with the base limit (the same step as the Mushroom's)",
            "duration": "every update on a panel sets the panel timer to duration_updates, that update included: the "
                        "last boosted update is duration_updates - 1 after the last one on a panel; a second panel "
                        "restarts the timer",
            "with_mushroom": "the boost lasts while either the panel timer or the Mushroom runs; the step and the cap "
                             "do not add",
            "end": "the fall of the Mushroom model (parameters decay_per_update and floor_scale of the boost model)",
            "footprint": "the panel is met by a small rectangle about the kart's position (half_length along the "
                         "heading, half_width across), not by the point under it",
        },
        "parameters": {
            "accel_extra": GAIN,
            "cap_scale": CAP_SCALE,
            "duration_updates": DURATION,
            "start_delay_updates": 0,
            "footprint_half_length": HALF_LENGTH,
            "footprint_half_width": HALF_WIDTH,
        },
        "sources": {
            "accel_extra": "code (0x8017e694), checked by the runs",
            "cap_scale": "code (the constructor of the boost object, 0x8017e144), checked by the runs and read live",
            "duration_updates": "code (type 0x20, 0x8017ea40), checked by the runs with the timer read live",
            "footprint": "fitted to the ground code of the fit runs; a half width of 2 to 4 cannot be told apart",
        },
        "measured": measured,
        "in_sample": [f"{SESSION}/{label}" for label in FIT + CHECK],
        "evidence": [
            f"{SESSION} (tools/plans/panel-v1.json)",
            "docs/mk8dx-memory-discovery.md, items 80 to 83",
            "tools/panel_fit.py publish (this file)",
        ],
        "not_covered": [
            "Speed classes other than 150cc (the code sets a cap of 1.1 in one class)",
            "Panels met in the air, in a hop or in a drift (two panel boosts of older captures began in a drift and "
            "ended by the same rule; the drift's own speed law with a panel is not measured)",
            "A boost on grass after a hit or a bounce: on ground code 6 some runs keep the full step (as the code reading "
            "of the surface factors says) and others lose 0.02 v per update, as on grass without a boost; cause unknown",
            "Throttle released or brake held during the boost, coins, other racers and equipment, other courses",
        ],
    }
    MODEL.write_text(json.dumps(model, indent=1) + "\n")
    print(f"wrote {MODEL}")


if __name__ == "__main__":
    main()
