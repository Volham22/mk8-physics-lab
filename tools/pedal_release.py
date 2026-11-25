"""Bracket isolated road pedal releases from pedal pulses in a steering capture.

Print milliseconds from logged key-up to the updates either side of the
transition to coast. The interval includes read-timestamp uncertainty.
"""

import argparse
import json
import struct
from pathlib import Path


def releases(run, label):
    events = [json.loads(line) for line in (run / "keyboard.ndjson").read_text().splitlines()]
    updates = []
    previous = None
    with (run / f"{label}.steer.ndjson").open() as rows:
        next(rows)
        for line in rows:
            read = json.loads(line)["m"]
            if "hex" not in read:
                previous = None
                continue
            speed = struct.unpack("<f", bytes.fromhex(read["hex"])[-4:])[0]
            if previous and speed != previous[0]:
                updates.append((previous[1], read["a"], previous[0], speed))
            previous = speed, read["b"]

    for event in events:
        key = event["keys"]
        if event["pressed"] or key not in (["s"], ["a"]):
            continue
        t = event["host_ns"]
        if any(other is not event and abs(other["host_ns"] - t) < 100_000_000 for other in events):
            continue
        for prior, current in zip(updates, updates[1:]):
            lo, hi, before, after = current
            if not t < hi < t + 130_000_000 or abs(before) < 0.05:
                continue
            if prior[3] != before or hi - prior[0] > 23_000_000 or hi - lo > 5_000_000:
                continue
            factor = 0.98 if before > 0 else 0.95
            if abs(after - factor * before) < 0.0005 and abs(before - factor * prior[2]) > 0.005:
                yield key[0], before, (prior[0] - t) / 1e6, (hi - t) / 1e6
                break


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("label")
    args = parser.parse_args()
    print("key speed last_driven_lower_ms first_coast_upper_ms")
    for key, speed, lower, upper in releases(args.run, args.label):
        print(f"{key} {speed:.3f} {lower:.1f} {upper:.1f}")
