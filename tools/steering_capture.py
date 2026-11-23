#!/usr/bin/env python3
"""Record raw orientation, position, movement and speed bytes at a fixed poll interval.

Read-only. Each record keeps the raw hex of two bounded reads so nothing is decoded or filtered
at capture time: the 48-byte block holding the orientation basis (36 bytes) and the position
(12 bytes), and the 36-byte block holding the movement vector and the signed forward speed. Host
times use the monotonic clock shared with the key-event log written by the driver. Reads that
fail are kept as missing observations with their error code.

Usage: steering_capture.py RUN PROFILE LABEL --seconds N [--interval-ms 2]
The run directory must contain the bridge `socket-path` file.
"""

import argparse
import json
import time
from pathlib import Path

from mk8lab.client import Client
from mk8lab.protocol import RemoteError


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("profile", type=Path)
    ap.add_argument("label")
    ap.add_argument("--seconds", type=float, required=True)
    ap.add_argument("--interval-ms", type=float, default=2.0)
    args = ap.parse_args()
    profile = json.loads(args.profile.read_text())
    fields = profile["verified_fields"]
    orientation = int(fields["orientation"]["address"], 16)
    movement = int(fields["movement"]["address"], 16)
    speed = int(fields["forward_speed"]["address"], 16)
    position = int(fields["position"]["address"], 16)
    if position != orientation + 36:
        raise SystemExit("position does not follow the orientation basis; read them separately")
    block_o = (orientation, 48)
    block_m = (movement, speed + 4 - movement)
    socket_path = (args.run / "socket-path").read_text()
    origin = time.monotonic_ns()
    interval = args.interval_ms / 1000
    with (
        Client(socket_path) as client,
        (args.run / f"{args.label}.steer.ndjson").open("x") as out,
    ):
        out.write(
            json.dumps(
                {
                    "record": "header",
                    "time_origin_ns": origin,
                    "orientation_block": [hex(block_o[0]), block_o[1]],
                    "movement_block": [hex(block_m[0]), block_m[1]],
                    "profile_id": profile["id"],
                    "main_build_id": profile["main_build_id"],
                    "interval_ms": args.interval_ms,
                }
            )
            + "\n"
        )
        end = time.monotonic() + args.seconds
        while time.monotonic() < end:
            tick = time.monotonic()
            record = {}
            for key, (address, size) in (("o", block_o), ("m", block_m)):
                before = time.monotonic_ns()
                try:
                    data = client.request("memory.read", {"address": hex(address), "size": size})
                except RemoteError as exc:
                    record[key] = {"b": before, "error": exc.code}
                    continue
                record[key] = {"b": before, "a": time.monotonic_ns(), "hex": data["data_hex"]}
            out.write(json.dumps(record, separators=(",", ":")) + "\n")
            time.sleep(max(0.0, interval - (time.monotonic() - tick)))


if __name__ == "__main__":
    main()
