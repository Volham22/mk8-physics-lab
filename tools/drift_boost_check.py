"""Checks the laws that drift model v3 added against the per-update values of the physics block (read-only).

    python3 tools/drift_boost_check.py boosts      # length, gain and cap of the mini-turbo of each stage
    python3 tools/drift_boost_check.py ends        # what ended the drifts of drift-v6 that `h` did not end
    python3 tools/drift_boost_check.py automatic   # the automatic drift: start, angle, extra rotation, fade

Everything it reads except `oE` and `oF` was used to write the model, so this is a consistency check, not an evaluation. A length is counted on the
game's own counter of updates on the ground, from the update of the release to the last one that is boosted; the end shows as the first
fall by 2% (above the throttle limit, or above half of it on grass).
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drift_law as dl  # noqa: E402
import drift_state as ds  # noqa: E402
import steering_law as sl  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUN = "captures/suyu-discovery-fw225-"
MODEL = json.loads((ROOT / "models/mk8dx-4.0.0-drift.v3.json").read_text())["parameters"]
STICK_SUM, GROUND_COUNT, SPEED_RATIO = 1780, 552, 896
BOOSTS = [("drift-v5", "fE", 0), ("drift-v6", "fE", 0), ("drift-v6", "jB", 0), ("drift-v6", "lD", 1), ("drift-v6", "lE", 1), ("drift-v6", "lA", 2), ("drift-v6", "oE", 2), ("drift-v6", "oF", 2)]
AUTOMATIC = [("drift-v6", x) for x in ("jA", "jB", "kA", "kB", "kB2", "mA")] + [("wall-dev-v1", x) for x in ("ang-L-1.0-s7-b", "ang-L-1.6-s7-a", "hold-away-a", "hold-into-a")] + [("wall-eval-v1", x) for x in ("ev-L-1.3-s7", "ev-R-1.3-s7")]


def rows(run, label):
    t, words, _ = ds.load(str(ROOT / (RUN + run)), label)
    ints = words.astype("<f4").view("<i4")
    return t, lambda offset: ds.field(words, offset), ints[:, (GROUND_COUNT + ds.KART) // 4]


def boosts():
    out = []
    for run, label, stage in BOOSTS:
        t, f, ground = rows(run, label)
        s, charge = f(ds.SPEED), f(ds.CHARGE)
        low, high = [*MODEL["charge"]["thresholds"], np.inf][stage : stage + 2]
        e = next(i for i in range(1, len(s)) if charge[i] == 0 and low <= charge[i - 1] < high) - 1
        ratio = f(SPEED_RATIO)
        limit = float(s[e] / ratio[e]) if ratio[e] else np.nan
        after = s[e : e + 240]
        ends = np.where(np.abs(after[1:] / np.maximum(after[:-1], 1e-9) - 0.98) < 1.5e-3)[0]
        length = int(ground[e + ends[0]] - ground[e]) + 1 if len(ends) else None
        gains = np.round(np.diff(after), 4)
        above = gains[(after[:-1] > 1.002 * limit) & (gains > 0.1)]
        out.append({"run": run, "label": label, "stage": stage + 1, "charge": float(charge[e]), "length_updates": length,
                    "gain_above_limit": float(np.median(above)) if len(above) else None, "top_speed": round(float(after.max()), 4)})
        print(out[-1])
    return out


def ends():
    out = []
    for label in ("iA", "iC", "iD", "lF", "lG"):
        t, f, _ = rows("drift-v6", label)
        run = str(ROOT / (RUN + "drift-v6"))
        keys = sl.key_windows(run, label, sl.load(run, label)["origin_ns"])
        press = dl.cut(run, label)[0]["press_s"]
        off = min(b for k, a, b in keys if k == "a" and a <= press <= b)
        angle, charge = f(ds.ANGLE), f(ds.CHARGE)
        i0 = int(np.searchsorted(t, press + dl.input_delay_s())) + 16
        e = next(i for i in range(i0, len(t)) if angle[i] == 0)
        s = f(ds.SPEED)
        out.append({"label": label, "throttle_up_to_end_updates": round((t[e] - off - dl.input_delay_s()) * 60, 1), "charge": float(charge[e]),
                    "speed_before": round(float(s[e - 1]), 3), "speed_10_updates_later": round(float(s[e + 10]), 3)})
        print(out[-1])
    return out


def automatic():
    a = MODEL["automatic"]
    out = []
    for run, label in AUTOMATIC:
        t, f, _ = rows(run, label)
        total, angle, yaw = f(STICK_SUM), f(ds.ANGLE), np.abs(f(ds.YAW)) - np.abs(f(ds.STICK_YAW))
        step = np.round(np.diff(t, prepend=t[0]) * 60)
        start = next(i for i in range(1, len(t)) if abs(total[i - 1]) >= a["stick_sum_start"] and angle[i] != 0)
        end = next(i for i in range(start, len(t)) if total[i] == 0)
        if not np.all(step[start - 1 : end + 27] == 1):
            print(label, "skipped: updates missing")
            continue
        n = end - start
        model, x = [], 0.0
        for _ in range(n + 1):
            left = a["angle"]["target"] - x
            x += min(max(a["angle"]["approach"] * left, a["angle"]["min_step"]), left)
            model.append(x)
        fade = abs(angle[end]) * (1 - np.sin(np.minimum(a["fade_step"] * np.arange(28), np.pi / 2)))
        k = np.arange(1, n + 1)
        out.append({"run": run, "label": label, "stick_sum": round(float(abs(total[start - 1])), 3), "updates": n + 1,
                    "angle_error": float(np.abs(np.abs(angle[start : end + 1]) - model).max()),
                    "fade_error": float(np.abs(np.abs(angle[end : end + 28]) - fade).max()),
                    "extra_yaw_per_update": round(float(np.median(yaw[start:end] / k)), 7)})
        print(out[-1])
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["boosts", "ends", "automatic"])
    {"boosts": boosts, "ends": ends, "automatic": automatic}[ap.parse_args().what]()
