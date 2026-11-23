#!/usr/bin/env python3
"""Fit and check the steering law from steering captures (tools/steering_capture.py).

Model, per game update k, with u in {-1, 0, +1} (Left = +1) taken from the key log:

  stick   f[k] = f[k-1] + a_on  * (u[k] - f[k-1])           while a steering key is down
          f[k] = f[k-1] * (1 - a_off)                        after the key is released
  rate    r[k] = r[k-1] + b * (sign(v) * R(|v|) * f[k] - r[k-1])
              b = b_on while a key is down, b = b0 + b1 * |v| after release
  loss    m[k] = m[k-1] + c_on * (1 - m[k-1])  (key down)  or  m[k-1] * (1 - c_off)  (released)
          v[k] = v[k-1] + drive(v[k-1]) - C * v[k-1] * m[k]

r is the yaw increment in degrees per update (Left raises the heading when moving forward and
lowers it in reverse, which the sign(v) factor carries). R(|v|) is a piecewise-linear table.
drive is the measured throttle law `rate * (limit - v)` or the coast law `-drag * v`.

The update at which a key transition first shows in the response is read from the response
itself (the first update whose yaw rate changes by more than a threshold), because the press to
response lag varies from 2 to 5 updates between pulses. Segments are cut where the speed drops
by more than 0.25 in one update, or the yaw rate jumps by more than 0.25 degrees per update with
the key state unchanged, or the heading leaves +-45 degrees of the Stadium straight's axis (contact
with a wall), which are event criteria and not fit residuals.

Usage:
  steering_fit.py fit RUN --train a1 a2 a3 [--test a5 a4 a7 a8] [--out models/FILE.json]
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steering_law as sl  # noqa: E402

THROTTLE_RATE, LIMIT, COAST_DRAG = (
    0.0105,
    7.825,
    0.020005,
)  # models/mk8dx-4.0.0-longitudinal.v1.json
# models/mk8dx-4.0.0-reverse-brake.v1.json: while the brake is held, v += 0.014 * (-4.0 - v)
BRAKE_RATE, BRAKE_CAP = 0.014, 4.0
REVERSE_COAST_DRAG = 0.05
KNOTS_FWD = [0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.5, 3.4, 4.6, 5.6, 6.2, 6.8, 7.2, 7.5]
KNOTS_REV = [0.0, 0.5, 1.0, 2.0, 3.0, 4.0]
MAX_HEADING_DEG = 45.0  # heading error from the road axis beyond which the kart is at a wall
SPEED_LAG_S = 0.035  # key press to visible effect, about two updates
MIN_TAP_S = 0.03  # a key window shorter than two updates is not trusted to reach the game
WALL_DROP = 0.25  # one-update speed drop that marks a collision
WALL_YAW_JUMP = 0.25  # one-update yaw-rate jump with the key state unchanged: contact with a wall


def chains(windows, tmin):
    """Group steering key windows that touch into one chain, cut at the first very short tap."""
    wins = sorted(
        (w for w in windows if w[0] in sl.STEER and w[2] - w[1] < 2.0 and w[1] > tmin),
        key=lambda w: w[1],
    )
    grouped = []
    for w in wins:
        if grouped and w[1] - grouped[-1][-1][2] < 0.06:
            grouped[-1].append(w)
        else:
            grouped.append([w])
    out = []
    for chain in grouped:
        keep, cut = [], None
        for w in chain:
            if w[2] - w[1] < MIN_TAP_S:
                cut = w[1]
                break
            keep.append(w)
        if keep:
            out.append((keep, cut))
    return out


def response_index(t, r, v, when, onset):
    """First update near `when` whose yaw rate moves: a step for an onset, a decay for a release."""
    lo, hi = np.searchsorted(t, when - 0.03), np.searchsorted(t, when + 0.15)
    for j in range(max(lo, 1), min(hi, len(r))):
        if onset and abs(r[j] - r[j - 1]) > (0.15 if abs(v[j]) > 1 else 0.03):
            return j
        if not onset and abs(r[j - 1]) - abs(r[j]) > 0.04:
            return j
    return None


def segments(run, label, tmin=0.0, max_heading=MAX_HEADING_DEG):
    """Pulse segments of one capture: update arrays plus the key input read from the response."""
    data = sl.load(run, label)
    up = sl.updates(data)
    t, v = up["t"], up["speed"]
    r = np.r_[0.0, sl.wrap(np.diff(up["yaw"]))]
    axis_error = (up["yaw"] + 360.0) % 360.0 - 180.0  # zero when pointing down the -z straight
    windows = sl.key_windows(run, label, data["origin_ns"])
    chain_list = chains(windows, tmin)
    out = []
    for ci, (chain, cut_time) in enumerate(chain_list):
        events = [(w[1], 1 if w[0] == "Left" else -1) for w in chain] + [(chain[-1][2], 0)]
        index = [response_index(t, r, v, when, onset=(u != 0)) for when, u in events]
        if any(k is None for k in index):
            continue
        start = index[0] - 3
        stop = min(index[-1] + 30, len(r) - 1)
        if ci + 1 < len(chain_list):
            stop = min(stop, np.searchsorted(t, chain_list[ci + 1][0][0][1]) - 1)
        if cut_time is not None:
            stop = min(stop, int(np.searchsorted(t, cut_time)))
        u = np.zeros(len(r))
        for (_, level), k0, k1 in zip(events[:-1], index[:-1], index[1:], strict=True):
            u[k0:k1] = level
        window = slice(start, stop + 1)
        speed_drop = np.diff(v[window]) < -WALL_DROP
        jump = np.abs(np.diff(r[window])) > WALL_YAW_JUMP
        steady = np.r_[False, np.diff(u[window]) == 0][1:]
        # a transition shows in the response up to 3 updates after the input changed
        recent = np.zeros(len(steady), bool)
        for k in index:
            recent[max(k - start - 1, 0) : max(k - start + 3, 0)] = True
        off_axis = np.abs(axis_error[window][1:]) > max_heading
        drops = np.flatnonzero(speed_drop | (jump & steady & ~recent) | off_axis)
        if len(drops):
            stop = start + int(drops[0])
        if stop - index[0] < 15:
            continue  # contact came too soon after the onset to leave a usable response
        t0, t1 = chain[0][1], chain[-1][2]
        covering = {
            key: [w for w in windows if w[0] == key and w[1] <= t0 and w[2] >= t1] for key in "as"
        }
        mode = "throttle" if covering["a"] else "brake" if covering["s"] else "coast"
        held = "a" if mode == "throttle" else "s"
        # The drive law holds until the held key is released or the other one pressed. Later
        # updates are not scored for speed because the lag of that change is two to three updates.
        if mode == "coast":
            ends = [w[1] for w in windows if w[0] in ("a", "s") and w[1] > t0]
        else:
            ends = [w[2] for w in covering[held]]
            ends += [w[1] for w in windows if w[0] in ("a", "s") and w[0] != held and w[1] > t0]
        speed_end = min(ends, default=np.inf)
        tt, vv = t[start : stop + 1], v[start : stop + 1]
        moving = np.abs(vv) > 0.01
        gas_from = int(np.argmax(moving)) if not moving[0] and moving.any() else 0
        # a key released at the chain start still drives for the key-to-game lag
        released = [w for w in windows if w[0] in ("a", "s") and t0 - 0.06 <= w[2] <= t0 + 0.06]
        gas_until = (
            int(np.searchsorted(tt, released[0][2] + SPEED_LAG_S))
            if released and mode == "coast"
            else 0
        )
        until_mode = "throttle" if released and released[0][0] == "a" else "brake"
        out.append(
            {
                "label": label,
                "t0": t0,
                "t": t[start : stop + 1],
                "r": r[start : stop + 1],
                "v": v[start : stop + 1],
                "u": u[start : stop + 1],
                "mode": mode,
                "until_mode": until_mode,
                "n_speed": int(np.searchsorted(tt, speed_end)),
                "gas_from": gas_from,
                "gas_until": gas_until,
                "cut_by_wall": bool(len(drops)),
            }
        )
    return out


class Law:
    """Steering law with the parameters of one direction (forward or reverse)."""

    def __init__(self, a_on, b_on, a_off, b0, b1, knots, values):
        self.a_on, self.b_on, self.a_off, self.b0, self.b1 = a_on, b_on, a_off, b0, b1
        self.knots, self.values = np.asarray(knots, float), np.asarray(values, float)

    def rate_limit(self, speed):
        return float(np.interp(abs(speed), self.knots, self.values))

    def yaw(self, seg):
        """Predicted yaw rate for a segment, driven by the observed speed."""
        v, u = seg["v"], seg["u"]
        sign = 1.0 if np.mean(v) > 0 else -1.0
        r = seg["r"][0]
        f = r / (sign * max(self.rate_limit(v[0]), 0.3))
        out = np.zeros(len(u))
        for k in range(len(u)):
            if v[k] != 0:  # the turn direction follows the sign of the speed, also across zero
                sign = 1.0 if v[k] > 0 else -1.0
            if u[k] != 0:
                f += self.a_on * (u[k] - f)
                b = self.b_on
            else:
                f *= 1 - self.a_off
                b = self.b0 + self.b1 * abs(v[k])
            r += b * (sign * self.rate_limit(v[k]) * f - r)
            out[k] = r
        return out


def drive(v, mode):
    """Speed change from the drive law: throttle, brake or reverse, or coast (x0.98, x0.95 in reverse)."""
    if mode == "throttle":
        return THROTTLE_RATE * (LIMIT - v)
    if mode == "brake":
        return BRAKE_RATE * (-BRAKE_CAP - v)
    return -(COAST_DRAG if v >= 0 else REVERSE_COAST_DRAG) * v


def mode_at(seg, k):
    """The drive mode of update k: the held key from the first movement, else coast, except that
    a key released at the chain start drives for the key-to-game lag."""
    if seg["mode"] != "coast":
        return seg["mode"] if k >= seg["gas_from"] else "coast"
    return seg["until_mode"] if k < seg["gas_until"] else "coast"


def speed_one_step(seg, c_on, c_off, c):
    """One-step speed prediction from the observed previous speed, with the turn-drag state."""
    m, out = 0.0, np.zeros(seg["n_speed"])
    out[0] = seg["v"][0]
    for k in range(1, len(out)):
        m = m + c_on * (1 - m) if seg["u"][k] != 0 else m * (1 - c_off)
        vp = seg["v"][k - 1]
        out[k] = vp + drive(vp, mode_at(seg, k)) - c * vp * m
    return out


def speed_free(seg, c_on, c_off, c, v_law=None):
    """Free-run speed from the first observed speed alone."""
    m, v = 0.0, seg["v"][0]
    out = np.zeros(seg["n_speed"])
    out[0] = v
    for k in range(1, len(out)):
        m = m + c_on * (1 - m) if seg["u"][k] != 0 else m * (1 - c_off)
        v = v + drive(v, mode_at(seg, k)) - c * v * m
        out[k] = v
    return out


def joint_free_run(seg, law, turn):
    """Free-run speed and yaw rate together over the span where the drive law applies: the
    predicted speed drives the yaw law."""
    c_on, c_off, c = turn
    n = seg["n_speed"]
    pred = {key: (seg[key][:n] if key in ("v", "u", "r") else seg[key]) for key in seg}
    pred["v"] = speed_free(seg, c_on, c_off, c)
    return pred["v"], law.yaw(pred)


def nelder_mead(fun, x0, step, iters=20000, tol=1e-13):
    n = len(x0)
    pts = [np.array(x0, float)]
    for i in range(n):
        p = np.array(x0, float)
        p[i] += step[i]
        pts.append(p)
    vals = [fun(p) for p in pts]
    for _ in range(iters):
        order = np.argsort(vals)
        pts, vals = [pts[i] for i in order], [vals[i] for i in order]
        if abs(vals[-1] - vals[0]) < tol:
            break
        centre = np.mean(pts[:-1], axis=0)
        refl = centre + (centre - pts[-1])
        f_refl = fun(refl)
        if f_refl < vals[0]:
            expd = centre + 2 * (centre - pts[-1])
            f_expd = fun(expd)
            pts[-1], vals[-1] = (expd, f_expd) if f_expd < f_refl else (refl, f_refl)
        elif f_refl < vals[-2]:
            pts[-1], vals[-1] = refl, f_refl
        else:
            contr = centre + 0.5 * (pts[-1] - centre)
            f_contr = fun(contr)
            if f_contr < vals[-1]:
                pts[-1], vals[-1] = contr, f_contr
            else:
                for i in range(1, n + 1):
                    pts[i] = pts[0] + 0.5 * (pts[i] - pts[0])
                    vals[i] = fun(pts[i])
    best = int(np.argmin(vals))
    return pts[best], vals[best]


def fit_yaw(segs, knots, x0):
    """Fit a_on, b_on, a_off, b0, b1 and R at the knots after the first (R(0) is fixed at 0)."""

    def make(x):
        return Law(*x[:5], knots, np.r_[0.0, x[5:]])

    def cost(x):
        if not (0 < x[0] < 1.5 and 0 < x[1] < 1.5 and 0 < x[2] < 1.5 and 0 < x[3] < 1):
            return 1e6
        law = make(x)
        err = [(law.yaw(s) - s["r"]) ** 2 for s in segs]
        return float(np.concatenate(err).mean())

    x, c = nelder_mead(cost, x0, [0.02] * 3 + [0.01, 0.001] + [0.05] * (len(knots) - 1))
    x, c = nelder_mead(cost, x, [0.01] * 3 + [0.005, 0.0005] + [0.02] * (len(knots) - 1))
    return make(x), float(np.sqrt(c))


def fit_turn_drag(segs):
    """Fit c_on, c_off and C on the one-step speed prediction (throttle and coast segments)."""

    def cost(p):
        if not (0 < p[0] <= 1.2 and 0 < p[1] < 1):
            return 1e9
        err = [(speed_one_step(s, *p) - s["v"][: s["n_speed"]])[1:] ** 2 for s in segs]
        return float(np.concatenate(err).mean())

    p, c = nelder_mead(cost, [0.8, 0.3, 0.004], [0.05, 0.05, 0.0003], 6000)
    return p, float(np.sqrt(c))


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


def evaluate(segs, laws, turn):
    rows = []
    for s in segs:
        law = laws["fwd" if np.mean(s["v"]) > 0 else "rev"]
        yaw_obs = s["r"]
        yaw_pred = law.yaw(s)
        row = {
            "capture": s["label"],
            "direction": "forward" if np.mean(s["v"]) > 0 else "reverse",
            "t0": round(float(s["t0"]), 2),
            "speed_at_start": round(float(s["v"][3]), 2),
            "updates": len(yaw_obs),
            "cut_by_wall": s["cut_by_wall"],
            "yaw_rate_rms": rms(yaw_pred - yaw_obs),
            "yaw_rate_max": float(np.abs(yaw_pred - yaw_obs).max()),
            "heading_error_end_deg": float(np.sum(yaw_pred - yaw_obs)),
            "heading_change_deg": float(np.sum(yaw_obs)),
        }
        if np.mean(s["v"]) > 0:
            v_free, r_free = joint_free_run(s, law, turn)
            n = len(v_free)
            row["joint_updates"] = n
            row["joint_speed_max_err"] = float(np.abs(v_free - s["v"][:n]).max())
            row["joint_speed_rms"] = rms(v_free - s["v"][:n])
            row["joint_yaw_rate_rms"] = rms(r_free - yaw_obs[:n])
            row["joint_heading_error_end_deg"] = float(np.sum(r_free - yaw_obs[:n]))
            row["joint_heading_change_deg"] = float(np.sum(yaw_obs[:n]))
        rows.append(row)
    return rows


def initial_values(forward):
    if forward:
        return [0.9, 0.7, 0.71, 0.06, 0.017] + [
            0.4,
            0.75,
            0.95,
            1.0,
            1.02,
            1.0,
            0.96,
            0.88,
            0.8,
            0.74,
            0.68,
            0.65,
            0.62,
        ]
    return [0.9, 0.7, 0.68, 0.05, 0.018, 0.8, 1.0, 0.95, 0.88, 0.83]


def run_fit(run, train_labels, test_labels):
    """Fit the yaw and turn-drag laws on `train_labels`; score every segment of `test_labels`."""

    def collect(labels):
        return [s for lab in labels for s in segments(run, lab)]

    train, test = collect(train_labels), collect(test_labels)
    fwd = [s for s in train if np.mean(s["v"]) > 0]
    rev = [s for s in train if np.mean(s["v"]) < 0 and np.min(s["v"]) < -0.5]
    law_f, rms_f = fit_yaw(fwd, KNOTS_FWD, initial_values(True))
    law_r, rms_r = fit_yaw(rev, KNOTS_REV, initial_values(False))
    drag_segs = [s for s in train + test if np.mean(s["v"]) > 0 and s["n_speed"] > 20]
    turn, turn_rms = fit_turn_drag(drag_segs)
    laws = {"fwd": law_f, "rev": law_r}

    def block(law, rms_value, n):
        return {
            "a_on": law.a_on,
            "b_on": law.b_on,
            "a_off": law.a_off,
            "b_off_intercept": law.b0,
            "b_off_slope": law.b1,
            "knots": [float(x) for x in law.knots],
            "rate_limit": [float(x) for x in law.values],
            "fit_yaw_rate_rms_deg_per_update": rms_value,
            "fit_segments": n,
        }

    return {
        "forward": block(law_f, rms_f, len(fwd)),
        "reverse": block(law_r, rms_r, len(rev)),
        "turn_drag": {
            "c_on": float(turn[0]),
            "c_off": float(turn[1]),
            "C": float(turn[2]),
            "one_step_speed_rms": turn_rms,
            "fit_segments": len(drag_segs),
        },
        "train": evaluate(train, laws, turn),
        "test": evaluate(test, laws, turn),
    }


def summarize(rows):
    """Aggregate per-segment scores by direction."""
    out = {}
    for name in ("forward", "reverse"):
        sel = [r for r in rows if r["direction"] == name]
        if not sel:
            continue
        rms_all = np.array([r["yaw_rate_rms"] for r in sel])
        err = np.array([abs(r["heading_error_end_deg"]) for r in sel])
        change = np.array([abs(r["heading_change_deg"]) for r in sel])
        out[name] = {
            "segments": len(sel),
            "yaw_rate_rms_median": float(np.median(rms_all)),
            "yaw_rate_rms_max": float(rms_all.max()),
            "heading_error_end_max_deg": float(err.max()),
            "heading_error_over_change": float(err.sum() / change.sum()),
        }
        joint = [r for r in sel if "joint_speed_rms" in r]
        if joint:
            out[name]["joint_speed_rms_median"] = float(
                np.median([r["joint_speed_rms"] for r in joint])
            )
            out[name]["joint_speed_rms_max"] = float(max(r["joint_speed_rms"] for r in joint))
            out[name]["joint_speed_max_err_max"] = float(
                max(r["joint_speed_max_err"] for r in joint)
            )
            out[name]["joint_yaw_rate_rms_median"] = float(
                np.median([r["joint_yaw_rate_rms"] for r in joint])
            )
            out[name]["joint_heading_error_end_max_deg"] = float(
                max(abs(r["joint_heading_error_end_deg"]) for r in joint)
            )
    return out


METADATA = {
    "id": "mk8dx-4.0.0-steering-v1",
    "version": 1,
    "game": "Mario Kart 8 Deluxe",
    "game_version": "4.0.0",
    "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
    "synthetic": False,
    "scope": (
        "150cc Solo Time Trial at Mario Kart Stadium, Mario with the standard kart, tires and glider, "
        "zero coins, on the starting straight (road surface, no boost). Input is the keyboard mapped by "
        "Suyu to a digital stick at full deflection (+-1.0 on the x axis, analog emulation off). "
        "Speed is the signed forward speed in native units per update, yaw is in degrees per update."
    ),
    "step": {
        "update_rate_hz": 60,
        "source": "docs/mk8dx-memory-discovery.md#time-base-one-update-is-a-fixed-160-s-step",
    },
    "heading": (
        "heading = atan2(forward_x, forward_z) from the third row of the orientation basis. Yaw rate r is "
        "the change of heading per update. On the Stadium straight the kart points down -z, so the heading "
        "reads +-180 degrees there. Pushing Left raises the heading while moving forward and lowers it in reverse."
    ),
    "law": {
        "input": "u = +1 while Left is down, -1 while Right is down, 0 otherwise, as the game sees it. The "
        "key press reaches the game 2 to 5 updates after the host event, so u is aligned to updates by the response.",
        "stick": "f = f + a_on * (u - f) while a key is down; f = f * (1 - a_off) after release",
        "yaw_rate": "r = r + b * (sign(v) * R(|v|) * f - r); b = b_on while a key is down, b = b_off_intercept + "
        "b_off_slope * |v| after release",
        "turn_drag": "m = m + c_on * (1 - m) while a key is down, m = m * (1 - c_off) after release; "
        "v = v + drive(v) - C * v * m, where drive is the throttle law or the coast law of the longitudinal model",
        "stationary": "No yaw at rest: R(0) = 0 and the measured heading did not change with either key held for 60 updates",
    },
    "not_covered": [
        "Analog stick levels: the keyboard gives full deflection only, so the response to partial deflection is unmeasured",
        "Speed loss while turning in reverse: it needs the reverse and brake law (item 4)",
        "Steering while braking from forward speed, drifting, hopping and mini-turbo",
        "Other racers, bodies, tires, gliders and coin counts",
        "Off-road surfaces, slopes, banked road, boosts and wall contact",
        "Forward speeds from 7.5 to 7.83 (no clean pulse) and reverse speeds below 0.5 (one pulse from rest)",
        "The sub-update timing of a key edge: a few transitions show a one-update shift with a small first step",
        "Why the constants take these values and whether the two filter stages are stick processing or vehicle dynamics",
    ],
    "evidence": [
        "captures/suyu-discovery-fw225-steering-v1/a1 to a8 (a6 is a replay and excluded)",
        "tools/plans/steering-v1.json",
        "tools/steering_fit.py publish (this file)",
    ],
}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    fit = sub.add_parser("fit")
    fit.add_argument("run", type=Path)
    fit.add_argument("--train", nargs="+", required=True)
    fit.add_argument("--test", nargs="*", default=[])
    fit.add_argument("--out", type=Path)
    pub = sub.add_parser(
        "publish", help="held-out fit, final refit on every label, write the model"
    )
    pub.add_argument("run", type=Path)
    pub.add_argument("--train", nargs="+", required=True, help="labels for the held-out fit")
    pub.add_argument(
        "--test", nargs="+", required=True, help="held-out labels, also used in the refit"
    )
    pub.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.cmd == "fit":
        result = run_fit(args.run, args.train, args.test)
        text = json.dumps(result, indent=1)
        if args.out:
            args.out.write_text(text + "\n")
        print(text)
        return
    held = run_fit(args.run, args.train, args.test)
    final = run_fit(args.run, args.train + args.test, [])
    doc = {
        **METADATA,
        "parameters": {k: final[k] for k in ("forward", "reverse", "turn_drag")},
        "held_out": {
            "train_captures": args.train,
            "test_captures": args.test,
            "parameters": {k: held[k] for k in ("forward", "reverse", "turn_drag")},
            "test_summary": summarize(held["test"]),
            "train_summary": summarize(held["train"]),
            "test_segments": held["test"],
        },
        "refit": {
            "captures": args.train + args.test,
            "summary": summarize(final["train"]),
            "segments": final["train"],
        },
    }
    args.out.write_text(json.dumps(doc, indent=1) + "\n")
    print(
        json.dumps(
            {"held_out": doc["held_out"]["test_summary"], "refit": doc["refit"]["summary"]},
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
