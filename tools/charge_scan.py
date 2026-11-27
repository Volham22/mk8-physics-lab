#!/usr/bin/env python3
"""Look for a drift charge counter in a `tools/block_capture.py` record (read-only analysis, TODO 17.6).

A charge counter should sit at a baseline before the drift, rise while `h` is held in a drift, and fall back to the
baseline after the release. For every 4-byte word of the block (as int32 and as float32) the scan measures
the fraction of the update-to-update changes inside the drift window that are non-negative and the number of
distinct values, and keeps words that are mostly rising, end higher than they started, and were at their
baseline value before the press. It reports candidates; it does not decide what they are. The samples are
grouped by the host time of the capture against the key log's `h` press and release.

Usage: charge_scan.py RUN LABEL [--press S --release S] [--top 25]
Without --press and --release the first `h` window of the key log is used (tools/drift_law.py).
"""

import argparse
import json
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steering_law as sl  # noqa: E402


def load(run, label):
    rows = [json.loads(line) for line in open(Path(run) / f"{label}.block.ndjson")]
    header, rows = rows[0], rows[1:]
    ok = [r for r in rows if "hex" in r]
    t = np.array([(r["b"] + r["a"]) / 2 for r in ok])
    raw = np.frombuffer(b"".join(bytes.fromhex(r["hex"]) for r in ok), np.uint8).reshape(len(ok), header["size"])
    return header, t, raw


def words(raw, kind):
    n = raw.shape[1] // 4
    arr = raw[:, : n * 4].copy().view("<i4" if kind == "i" else "<f4")
    return arr


def scan(run, label, press=None, release=None, top=25):
    header, t, raw = load(run, label)
    origin = sl.load(run, label)["origin_ns"] if (Path(run) / f"{label}.steer.ndjson").exists() else header["time_origin_ns"]
    windows = [(a, b) for k, a, b in sl.key_windows(run, label, origin) if k == "h"]
    a, b = (press, release) if press is not None else windows[0]
    ts = (t - origin) / 1e9
    before = (ts > a - 2.0) & (ts < a - 0.1)
    during = (ts > a + 0.5) & (ts < b)
    after = (ts > b + 0.3) & (ts < b + 1.5)
    out = []
    for kind in ("i", "f"):
        w = words(raw, kind)
        for j in range(w.shape[1]):
            col = w[:, j].astype(np.float64)
            if not np.all(np.isfinite(col)):
                continue
            seg = col[during]
            if len(seg) < 20:
                continue
            steps = np.diff(seg)
            changing = steps != 0
            if changing.sum() < 5:
                continue
            rising = float((steps[changing] > 0).mean())
            base_b, base_a = float(np.median(col[before])), float(np.median(col[after])) if after.any() else np.nan
            rise = float(seg[-1] - seg[0])
            distinct = len(np.unique(seg))
            score = rising * (rise != 0) * (abs(rise) > 1e-3)
            out.append((score, kind, j * 4, base_b, base_a, float(seg[0]), float(seg[-1]), distinct, rising))
    out.sort(key=lambda r: -(r[0] * min(r[7], 60)))
    return out[:top], (a, b)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run")
    ap.add_argument("label")
    ap.add_argument("--press", type=float)
    ap.add_argument("--release", type=float)
    ap.add_argument("--top", type=int, default=25)
    args = ap.parse_args()
    out, window = scan(args.run, args.label, args.press, args.release, args.top)
    print("window", window)
    print("kind offset  before   after    start      end   distinct rising")
    for score, kind, off, bb, ba, s0, s1, d, r in out:
        print(f"{kind} {off:5d} {bb:9.4g} {ba:9.4g} {s0:9.4g} {s1:9.4g} {d:6d} {r:6.2f}")


if __name__ == "__main__":
    main()
