#!/usr/bin/env python3
"""Record fast position reads beside the bridge's guest-time telemetry for one run.

Polls the position triple as fast as the bridge answers and, on a second connection, subscribes
to guest time. Counting distinct position values during sustained motion gives the number of
game updates, and the guest-time stream gives the elapsed emulated time. Read-only.
"""

import argparse
import json
import struct
import threading
import time
from pathlib import Path

from mk8lab.client import Client
from mk8lab.protocol import RemoteError


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("profile", type=Path)
    ap.add_argument("label")
    ap.add_argument("--frames", type=int, default=1000)
    ap.add_argument("--motion", action="store_true", help="also read movement and speed")
    args = ap.parse_args()
    profile = json.loads(args.profile.read_text())
    fields = profile.get("field_candidates") or profile["verified_fields"]
    address = int(fields["position"]["address"], 16)
    move = int(fields["movement"]["address"], 16)
    speed = int(fields["forward_speed"]["address"], 16)
    block = speed + 4 - move
    socket_path = (args.run / "socket-path").read_text()
    stop = threading.Event()
    started = threading.Event()

    def telemetry():
        with (
            Client(socket_path, timeout=30) as client,
            (args.run / f"{args.label}.guest.ndjson").open("xb") as out,
        ):
            started.set()
            for _ in client.subscribe(
                args.frames, ["guest_ticks", "guest_time_ns", "host_monotonic_ns"], record_to=out
            ):
                pass
        stop.set()

    thread = threading.Thread(target=telemetry)
    thread.start()
    started.wait(5)
    with (
        Client(socket_path) as client,
        (args.run / f"{args.label}.position.ndjson").open("x") as out,
    ):
        while not stop.is_set():
            before = time.monotonic_ns()
            try:
                data = client.request("memory.read", {"address": hex(address), "size": 12})
            except RemoteError as exc:
                out.write(json.dumps({"before_ns": before, "error": exc.code}) + "\n")
                continue
            after = time.monotonic_ns()
            x, y, z = struct.unpack("<3f", bytes.fromhex(data["data_hex"]))
            record = {"before_ns": before, "after_ns": after, "p": [x, y, z]}
            if args.motion:
                try:
                    extra = client.request("memory.read", {"address": hex(move), "size": block})
                    values = struct.unpack(f"<{block // 4}f", bytes.fromhex(extra["data_hex"]))
                    record["movement"] = list(values[:3])
                    record["speed"] = values[-1]
                    record["motion_after_ns"] = time.monotonic_ns()
                except RemoteError as exc:
                    record["motion_error"] = exc.code
            out.write(json.dumps(record) + "\n")
    thread.join()


if __name__ == "__main__":
    main()
