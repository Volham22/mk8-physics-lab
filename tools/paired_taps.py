"""Score planned 120 ms taps in the paired Stadium runs (exclude alignment corrections)."""

import argparse
import json
from pathlib import Path

import numpy as np

import press_latency
import steering_law
import tap_speed


def measure(run, label, law):
    data = steering_law.load(run, label)
    origin = data["origin_ns"]
    updates = steering_law.updates(data)
    t = updates["t"]
    rates = np.r_[0.0, np.diff(np.degrees(np.unwrap(np.radians(updates["yaw"]))))]
    windows = steering_law.key_windows(run, label, origin)
    presses = press_latency.presses(run, label)
    phases = [
        json.loads(line) for line in (run / f"{label}.controls.ndjson").read_text().splitlines()
    ]
    if sum(phase["phase"].startswith("tap") for phase in phases) != 4:
        raise ValueError(f"{label}: incomplete four-tap plan")
    for phase in phases:
        if not phase["phase"].startswith("tap"):
            continue
        start = (phase["begin_ns"] - origin) / 1e9
        key, a, b = next(
            w for w in windows if w[0] in ("Left", "Right") and start <= w[1] < start + 0.020
        )
        # End before the next alignment phase and before the previously observed scrape region.
        take = (t > a - 0.065) & (t < b + 0.220) & (updates["pos"][:, 2] > -1300)
        tap = dict(t=t[take], r=rates[take], v=updates["speed"][take], key=key, a=a, b=b)
        press = next((p for p in presses if p["t"] == a), None)
        fixed = tap_speed.rms(law, tap, 0.0225, 0.0225)
        # In-sample timing diagnostic only.
        fitted = min(
            tap_speed.rms(law, tap, on / 1000, off / 1000)
            for on in range(0, 151, 5)
            for off in range(0, 101, 5)
        )
        yield phase["phase"], press["lat_ms"] if press else None, fixed, fitted


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("labels", nargs="+")
    args = parser.parse_args()
    law = tap_speed.laws()["fwd"]
    print("run phase response_ms fixed_yaw_rate_rms fitted_yaw_rate_rms")
    for label in args.labels:
        for phase, latency, fixed, fitted in measure(args.run, label, law):
            print(
                label,
                phase,
                "missing" if latency is None else f"{latency:.1f}",
                f"{fixed:.4f}",
                f"{fitted:.4f}",
            )
