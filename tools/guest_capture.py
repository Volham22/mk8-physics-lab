#!/usr/bin/env python3
"""Record the bridge's per-frame telemetry (guest time, guest ticks, host monotonic time).

Read-only. Run beside tools/steering_capture.py with the same run directory: the host monotonic
clock is the one the key log and the steering capture use, so each key event can be placed on the
guest time stream (item 8 and 10: do late presses coincide with emulator frame pacing?).

Usage: guest_capture.py RUN LABEL --frames N
"""

import argparse
from pathlib import Path

from mk8lab.client import Client


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("label")
    ap.add_argument("--frames", type=int, required=True)
    args = ap.parse_args()
    with (
        Client((args.run / "socket-path").read_text(), timeout=60) as client,
        (args.run / f"{args.label}.guest.ndjson").open("xb") as out,
    ):
        for _ in client.subscribe(args.frames, ["guest_ticks", "guest_time_ns", "host_monotonic_ns"], record_to=out):
            pass


if __name__ == "__main__":
    main()
