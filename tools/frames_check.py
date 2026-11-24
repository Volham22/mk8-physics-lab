#!/usr/bin/env python3
"""Frames and turns: how signed speed, movement, position and the orientation basis relate.

Read-only analysis of existing captures. Two formats are read:

* `<label>.steer.ndjson` from `tools/steering_capture.py` (Stadium, 2 ms polling): the 48-byte
  orientation+position block and the 36-byte movement block, read back to back.
* `<label>.reads.ndjson` + `.reads.bin` page captures (Toad Circuit): the orientation page and the
  movement/speed page, read one after the other in a sweep. Addresses come from
  `tools/steering_law.py`'s course table.

A distinct orientation basis is one game update (see the time-base section of the discovery report).
The last read of each update gives the position, movement and speed that belong to it. The
movement block is the movement vector (three floats), three zeros, its norm, a fourth value that
is not used here, and the signed forward speed in its last four bytes.

Measured frame model, per game update (see the "Frames and turns" section of the report):

  basis rows        row 0 = kart left, row 1 = up, row 2 = chassis forward; right-handed
  ground forward    F' = cos(a) * F + sin(a) * U,  a = 1.4668 degrees, about the left axis
  signed speed      v  = M . F'  (the movement vector projected on the ground forward axis)
  movement          M[n] = v[n] * F'[n] + (1 - g) * (M[n-1] - (M[n-1] . F'[n]) * F'[n]);
                    the part of the movement across F' decays by 1 - g per update, g = 0.255,
                    the same at every speed from 0.3 to 8 and in both directions
  position          the position step equals the movement vector of the same update

Usage:
  frames_check.py report RUN LABEL [LABEL ...]       metrics per capture
  frames_check.py fit [--out models/FILE.json]       fit on the recorded captures and write the model
"""

import argparse
import json
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steering_law as sl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PAGE = 4096
MOVING = 1.5  # |v| above which a sample counts as moving
EVENT_DV = 0.3  # one-update speed change that marks contact (the brake alone gives up to 0.17)
STEER_RUN = ROOT / "captures/suyu-discovery-fw225-steering-v1"
TOAD_RUN = ROOT / "captures/suyu-discovery-fw225-cap-never-boosted-v1"
STADIUM_LABELS = ["a1", "a2", "a3", "a4", "a5", "a7", "a8"]  # a6 is the game's highlight replay
TOAD_LABELS = [
    "toad-circuit-zero-a",
    "toad-circuit-zero-b",
    "toad-circuit-baby-a",
    "toad-circuit-baby-b",
    "toad-circuit-one-a",
]
TOAD = sl.COURSES["mk8dx-4.0.0-toad-circuit-candidate-v1"]
MOVEMENT_BEFORE_SPEED = 0x20  # movement vector address = speed address - 0x20 (Stadium profile)


class Updates:
    """Per-update arrays: basis `B` (n,3,3), position `P`, movement `M`, signed speed `V`, time `t`."""

    def __init__(self, t, B, P, M, V, label=""):
        self.t, self.B, self.P, self.M, self.V, self.label = t, B, P, M, V, label

    def __len__(self):
        return len(self.V)


def group_updates(t, B, P, M, V, label=""):
    """Keep the last read of every run of reads that share one basis."""
    flat = B.reshape(len(B), 9)
    change = np.flatnonzero(np.any(flat[1:] != flat[:-1], axis=1)) + 1
    last = np.r_[change - 1, len(B) - 1]
    return Updates(t[last], B[last], P[last], M[last], V[last], label)


def load_steer(run, label):
    rows = [json.loads(line) for line in open(Path(run) / f"{label}.steer.ndjson")][1:]
    t, B, P, M, V = [], [], [], [], []
    for r in rows:
        if "hex" not in r["o"] or "hex" not in r["m"]:
            continue  # a missing read is a missing observation
        o, m = bytes.fromhex(r["o"]["hex"]), bytes.fromhex(r["m"]["hex"])
        t.append((r["o"]["b"] + r["o"]["a"]) / 2e9)
        B.append(np.frombuffer(o[:36], "<f4").reshape(3, 3))
        P.append(np.frombuffer(o[36:48], "<f4"))
        M.append(np.frombuffer(m[:12], "<f4"))
        V.append(struct.unpack_from("<f", m, len(m) - 4)[0])
    return group_updates(
        np.array(t), np.array(B, float), np.array(P, float), np.array(M, float), np.array(V), label
    )


def load_pages(run, label, addresses=TOAD):
    """Orientation and movement pages of one sweep become one row when both reads succeeded."""
    rows = [json.loads(line) for line in open(Path(run) / f"{label}.reads.ndjson")][1:]
    raw = (Path(run) / f"{label}.reads.bin").read_bytes()
    orient, position, speed = addresses
    movement = speed - MOVEMENT_BEFORE_SPEED
    got = {}
    for i, r in enumerate(rows):
        if r["error"]:
            continue
        page = int(r["page"], 16)
        base = i * PAGE - page
        t = (r["before_ns"] + r["after_ns"]) / 2e9
        entry = got.setdefault(r["sweep"], {})
        if page == orient // PAGE * PAGE:
            entry["o"] = (
                t,
                np.array(struct.unpack_from("<9f", raw, base + orient)).reshape(3, 3),
                np.array(struct.unpack_from("<3f", raw, base + position)),
            )
        if page == speed // PAGE * PAGE:
            entry["m"] = (
                np.array(struct.unpack_from("<3f", raw, base + movement)),
                struct.unpack_from("<f", raw, base + speed)[0],
            )
    full = [got[k] for k in sorted(got) if "o" in got[k] and "m" in got[k]]
    return group_updates(
        np.array([e["o"][0] for e in full]),
        np.array([e["o"][1] for e in full]),
        np.array([e["o"][2] for e in full]),
        np.array([e["m"][0] for e in full]),
        np.array([e["m"][1] for e in full]),
        label,
    )


def load(run, label):
    if (Path(run) / f"{label}.steer.ndjson").exists():
        return load_steer(run, label)
    return load_pages(run, label)


# ---- the frame model --------------------------------------------------------------------------

EVENT_DM = 0.3  # a one-update change of the movement vector above this is contact, not the model
SETTLE = 2  # updates at the start of a segment that only seed the recursion


def ground_forward(B, alpha_deg):
    """The chassis forward axis raised by `alpha_deg` about the left axis: the ground-frame axis."""
    a = np.radians(alpha_deg)
    return np.cos(a) * B[:, 2] + np.sin(a) * B[:, 1]


def fit_alpha(u):
    """Tilt of the chassis forward axis below the path on flat ground, in degrees.

    On a flat stretch the movement has no vertical component, so the ground forward axis is
    horizontal: cos(a) F.y + sin(a) U.y = 0, hence tan(a) = -F.y / U.y.
    """
    flat = (np.abs(u.V) > MOVING) & (np.abs(u.M[:, 1]) < 1e-4)
    return float(np.degrees(np.arctan(np.median(-u.B[flat, 2, 1] / u.B[flat, 1, 1]))))


def segments(u):
    """Runs of updates without a jump of the movement vector or the speed (wall contact, edges)."""
    jump = (np.linalg.norm(np.diff(u.M, axis=0), axis=1) > EVENT_DM) | (
        np.abs(np.diff(u.V)) > EVENT_DV
    )
    cuts = np.r_[0, np.flatnonzero(jump) + 1, len(u)]
    return [(a, b) for a, b in zip(cuts[:-1], cuts[1:]) if b - a > SETTLE + 3]


def predict_movement(u, alpha_deg, gain, start, stop):
    """Free-run the movement recursion over one segment, seeded with the observed movement.

        M[n] = V[n] * F'[n] + (1 - g) * (M[n-1] - (M[n-1] . F'[n]) * F'[n])

    The component along the ground forward axis is the signed speed. What is left of the
    previous movement across that axis decays by the factor 1 - g per update.
    """
    Fp = ground_forward(u.B[start:stop], alpha_deg)
    out = np.empty((stop - start, 3))
    w = u.M[start].copy()
    out[0] = w
    for n in range(1, stop - start):
        f = Fp[n]
        w = u.V[start + n] * f + (1 - gain) * (w - (w @ f) * f)
        out[n] = w
    return out


def residuals(u, alpha_deg, gain):
    """Per-update movement error vectors and speeds over all segments, settle updates dropped."""
    err, speed = [], []
    for a, b in segments(u):
        pred = predict_movement(u, alpha_deg, gain, a, b)
        err.append((pred - u.M[a:b])[SETTLE:])
        speed.append(u.V[a + SETTLE : b])
    if not err:
        return np.zeros((0, 3)), np.zeros(0)
    return np.vstack(err), np.concatenate(speed)


def fit_gain(sets, alpha_deg):
    """Gain of the lateral decay that minimises the horizontal movement error."""
    grid = np.arange(0.10, 0.45, 0.005)
    cost = np.zeros(len(grid))
    n = 0
    for k, g in enumerate(grid):
        for u in sets:
            e, v = residuals(u, alpha_deg, g)
            cost[k] += np.sum(e[:, [0, 2]] ** 2)
            n += len(v) if k == 0 else 0
    return float(grid[np.argmin(cost)]), float(np.sqrt(cost.min() / n))


def speed_residuals(u, alpha_deg):
    keep = np.zeros(len(u), bool)
    for a, b in segments(u):
        keep[a:b] = True
    mask = keep & (np.abs(u.V) > MOVING)
    Fp = ground_forward(u.B, alpha_deg)
    out = {}
    for name, proj in (
        ("norm", np.linalg.norm(u.M, axis=1) * np.sign(u.V)),
        ("chassis_forward", np.einsum("ij,ij->i", u.M, u.B[:, 2])),
        ("ground_forward", np.einsum("ij,ij->i", u.M, Fp)),
    ):
        r = (u.V - proj)[mask]
        out[name] = {
            "rms": float(np.sqrt(np.mean(r**2))),
            "p95": float(np.percentile(np.abs(r), 95)),
        }
    return out


def metrics(u, alpha_deg, gain):
    e, v = residuals(u, alpha_deg, gain)
    base = np.concatenate(
        [
            (u.V[a:b, None] * ground_forward(u.B[a:b], alpha_deg) - u.M[a:b])[SETTLE:]
            for a, b in segments(u)
        ]
    )
    fast = np.abs(v) > MOVING

    def rms(x):
        return float(np.sqrt(np.mean(x**2))) if len(x) else None

    step = np.diff(u.P, axis=0)
    ok = np.zeros(len(u) - 1, bool)
    for a, b in segments(u):
        ok[a : b - 1] = True
    mov = ok & (np.abs(u.V[1:]) > MOVING)
    return {
        "updates": int(len(u)),
        "segment_updates": int(len(v)),
        "excluded_updates": int(len(u) - sum(b - a for a, b in segments(u))),
        "speed": speed_residuals(u, alpha_deg),
        # root mean square of the error vector length, native units per update, speed above 1.5
        "movement_horizontal_rms": {
            "v_times_ground_forward": rms(np.linalg.norm(base[fast][:, [0, 2]], axis=1)),
            "model": rms(np.linalg.norm(e[fast][:, [0, 2]], axis=1)),
        },
        "movement_vertical_rms": {
            "v_times_ground_forward": rms(base[fast][:, 1]),
            "model": rms(e[fast][:, 1]),
        },
        "position_step_minus_movement_median": float(
            np.median(np.linalg.norm(step - u.M[1:], axis=1)[mov])
        )
        if mov.any()
        else None,
    }


def collect(labels_run):
    out = []
    for run, labels in labels_run:
        for lab in labels:
            if (Path(run) / f"{lab}.steer.ndjson").exists() or (
                Path(run) / f"{lab}.reads.ndjson"
            ).exists():
                out.append(load(run, lab))
    return out


def model_params(path):
    model = json.loads(Path(path).read_text())
    return model["ground_forward_tilt_deg"], model["lateral_decay"]["gain_per_update"]


def cmd_report(args):
    alpha, gain = model_params(args.model)
    for lab in args.labels:
        u = load(args.run, lab)
        print(lab, json.dumps(metrics(u, alpha, gain)))


TRAIN = ("a1", "a2", "a5")  # clean steering pulses at rising speed in both directions


def cmd_fit(args):
    stad = collect([(STEER_RUN, STADIUM_LABELS)])
    toad = collect([(TOAD_RUN, TOAD_LABELS)])
    if not stad:
        raise SystemExit("no steering captures found")
    alphas = {u.label: fit_alpha(u) for u in stad + toad}
    alpha = float(np.median(list(alphas.values())))
    train = [u for u in stad if u.label in TRAIN]
    gain, gain_rms = fit_gain(train, alpha)
    held = [u for u in stad if u.label not in TRAIN] + toad
    model = {
        "id": "mk8dx-4.0.0-frames-v1",
        "version": 1,
        "game": "Mario Kart 8 Deluxe",
        "game_version": "4.0.0",
        "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
        "synthetic": False,
        "scope": "150cc Solo Time Trial, Mario Kart Stadium (steering captures) and Toad Circuit (never-boosted passes), Mario and Baby Mario, standard equipment, keyboard input.",
        "step": {"update_rate_hz": 60},
        "basis": {
            "row0": "kart left",
            "row1": "up",
            "row2": "chassis forward",
            "handedness": "right-handed, row0 x row1 = row2, determinant +1",
        },
        "ground_forward_tilt_deg": alpha,
        "tilt_per_capture_deg": alphas,
        "ground_forward": "F' = cos(a) * F + sin(a) * U with a = ground_forward_tilt_deg",
        "recursion": "M[n] = V[n] * F'[n] + (1 - g) * (M[n-1] - (M[n-1] . F'[n]) * F'[n])",
        "lateral_decay": {
            "gain_per_update": gain,
            "persistence_per_update": 1 - gain,
            "fit_captures": list(TRAIN),
            "fit_rms_horizontal": gain_rms,
            "loss": "horizontal movement error of a free run per segment seeded with the observed movement",
            "note": "One-step estimates of the persistence in clean runs were 0.745 to 0.750 in every speed bin from 0.3 to 8, forward and reverse. Wall-contact windows (a8) persist at 0.97 to 0.99 below speed 2 and are excluded as events.",
        },
        "segment_rules": {
            "event_movement_jump": EVENT_DM,
            "event_speed_jump": EVENT_DV,
            "settle_updates": SETTLE,
        },
        "relations": {
            "signed_speed": "v = M . F' (the movement vector projected on the ground forward axis)",
            "position": "the position step of an update equals the movement vector of the same update",
        },
        "metrics": {u.label: metrics(u, alpha, gain) for u in train + held},
        "held_out": [u.label for u in held],
        "not_covered": [
            "The position's reference point on the kart: the position integrates the movement vector exactly, so kinematics alone cannot give an offset from the chassis",
            "Roll against banks and walls: the road normal is not observed",
            "The vertical movement on slopes: the recursion uses the chassis axes, while the path follows the road facets, so the vertical error is larger than the horizontal one",
            "Wall contact and sliding along a wall (excluded as events)",
            "Whether the gain depends on racer, equipment, surface or steering input",
        ],
        "evidence": [
            "captures/suyu-discovery-fw225-steering-v1/a1, a2, a3, a4, a5, a7, a8",
            "captures/suyu-discovery-fw225-cap-never-boosted-v1/toad-circuit-zero-a, zero-b, baby-a, baby-b, one-a",
        ],
    }
    text = json.dumps(model, indent=1) + "\n"
    if args.out:
        Path(args.out).write_text(text)
    print(text)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("report")
    r.add_argument("run")
    r.add_argument("labels", nargs="+")
    r.add_argument("--model", default=str(ROOT / "models/mk8dx-4.0.0-frames.v1.json"))
    r.set_defaults(fn=cmd_report)
    f = sub.add_parser("fit")
    f.add_argument("--out")
    f.set_defaults(fn=cmd_fit)
    a = ap.parse_args()
    a.fn(a)
