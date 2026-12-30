"""Checks the laws that drift model v3 added against the per-update values of the physics block (read-only).

    python3 tools/drift_boost_check.py boosts      # length, gain and cap of the mini-turbo of each stage
    python3 tools/drift_boost_check.py ends        # what ended the drifts of drift-v6 that `h` did not end

Everything it reads was used to write the model, so this is a consistency check, not an evaluation. A length is counted on the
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
GROUND_COUNT, SPEED_RATIO = 552, 896
BOOSTS = [("drift-v5", "fE", 0), ("drift-v6", "fE", 0), ("drift-v6", "lD", 1), ("drift-v6", "lE", 1), ("drift-v6", "lA", 2)]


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


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["boosts", "ends"])
    {"boosts": boosts, "ends": ends}[ap.parse_args().what]()
