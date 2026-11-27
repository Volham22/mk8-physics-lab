#!/usr/bin/env python3
"""Record a raw block of guest memory at a fixed poll interval (read-only), for a scan.

One bounded `memory.read` of SIZE bytes at BASE per sample. The raw hex is kept untouched with the host
monotonic times before and after the read (the clock of the key log). A failed read is kept as a missing
observation with its error code. Used by the charge-counter scan (TODO 17.6): the block is the kart's
physics object, and `tools/charge_scan.py` looks for words that behave like a drift charge.

Usage: block_capture.py RUN LABEL --base 0x216372CE00 --size 2048 --seconds N [--interval-ms 4]
The run directory must contain the bridge `socket-path` file.
"""

import argparse
import json
import time
from pathlib import Path

from mk8lab.client import Client
from mk8lab.protocol import RemoteError


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", type=Path)
    ap.add_argument("label")
    ap.add_argument("--base", required=True)
    ap.add_argument("--size", type=int, required=True)
    ap.add_argument("--seconds", type=float, required=True)
    ap.add_argument("--interval-ms", type=float, default=4.0)
    args = ap.parse_args()
    base = int(args.base, 16)
    origin = time.monotonic_ns()
    interval = args.interval_ms / 1000
    with Client((args.run / "socket-path").read_text()) as client, (args.run / f"{args.label}.block.ndjson").open("x") as out:
        out.write(json.dumps({"record": "header", "time_origin_ns": origin, "base": hex(base), "size": args.size, "interval_ms": args.interval_ms}) + "\n")
        end = time.monotonic() + args.seconds
        while time.monotonic() < end:
            tick = time.monotonic()
            before = time.monotonic_ns()
            try:
                data = client.request("memory.read", {"address": hex(base), "size": args.size})
                record = {"b": before, "a": time.monotonic_ns(), "hex": data["data_hex"]}
            except RemoteError as exc:
                record = {"b": before, "error": exc.code}
            out.write(json.dumps(record, separators=(",", ":")) + "\n")
            time.sleep(max(0.0, interval - (time.monotonic() - tick)))


if __name__ == "__main__":
    main()
