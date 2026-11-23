#!/usr/bin/env python3
"""Estimate the game update rate from recorded passes.

For each pass with a rendered race clock, integrates signed forward speed over race-clock time
and over host time across the acceleration leg. If speed is distance per game update and updates
are fixed steps of the race clock, distance / integral(speed dt) is the update rate and should
not depend on how fast the emulator runs. Read-only analysis of raw captures.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from asymptote_fit import load  # noqa: E402


def race_time(host, clock_host, clock_s, half_window=1.0):
    """Map host seconds to race seconds with a local robust linear fit of clock readings."""
    out = np.empty(len(host))
    for i, t in enumerate(host):
        m = np.abs(clock_host - t) < half_window
        if m.sum() < 8:
            out[i] = np.nan
            continue
        a = np.c_[clock_host[m] - t, np.ones(m.sum())]
        sol = np.linalg.lstsq(a, clock_s[m], rcond=None)[0]
        res = clock_s[m] - a @ sol
        keep = np.abs(res) < max(0.05, 2.5 * res.std())
        sol = np.linalg.lstsq(a[keep], clock_s[m][keep], rcond=None)[0]
        out[i] = sol[1]
    return out


def analyse(run, label, profile):
    raw = np.array(load(run, label, profile))
    rows = [json.loads(line) for line in open(f"{run}/{label}.reads.ndjson")][1:]
    del rows
    return raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("profile")
    ap.add_argument("labels", nargs="+")
    args = ap.parse_args()
    for label in args.labels:
        data = load_with_time(args.run, label, args.profile)
        t, z, v = data["t"], data["z"], data["v"]
        clock = [json.loads(line) for line in open(f"{args.run}/{label}.clock.v1.ndjson")][1:]
        clock = [c for c in clock if c.get("race_clock_ms") is not None]
        ch = np.array([c["host_received_ns"] for c in clock]) / 1e9
        cs = np.array([c["race_clock_ms"] for c in clock], float) / 1e3
        # forward leg: after the turnaround at the farthest z, from first positive speed to the peak
        top = int(np.argmax(z))
        moving = np.where(v[top:] > 0.5)[0]
        if len(moving) < 20:
            print(f"{label}: no forward motion")
            continue
        i0 = top + moving[0]
        i1 = i0 + int(np.argmax(v[i0:]))
        r = race_time(t[i0 : i1 + 1], ch, cs)
        ok = ~np.isnan(r)
        tt, rr, zz, vv = t[i0 : i1 + 1][ok], r[ok], z[i0 : i1 + 1][ok], v[i0 : i1 + 1][ok]
        dist = abs(zz[-1] - zz[0])
        i_host = np.trapezoid(np.abs(vv), tt)
        i_race = np.trapezoid(np.abs(vv), rr)
        print(
            f"{label}: n={len(tt)} host {tt[-1] - tt[0]:.2f}s race {rr[-1] - rr[0]:.2f}s "
            f"dist {dist:.1f} updates/host_s {dist / i_host:.3f} updates/race_s {dist / i_race:.3f}"
        )


def load_with_time(run, label, profile):
    import struct

    prof = json.load(open(profile))
    fields = prof.get("field_candidates") or prof["verified_fields"]
    addr = {k: int(v["address"], 16) for k, v in fields.items()}
    rows = [json.loads(line) for line in open(f"{run}/{label}.reads.ndjson")][1:]
    raw = open(f"{run}/{label}.reads.bin", "rb").read()
    by_page = {}
    for i, row in enumerate(rows):
        by_page.setdefault(int(row["page"], 16), []).append((i, row))
    t, z, v = [], [], []
    for k in range(min(len(x) for x in by_page.values())):
        if any(x[k][1]["error"] for x in by_page.values()):
            continue
        idx = {p: x[k][0] for p, x in by_page.items()}

        def get(a, fmt):
            p = a // 4096 * 4096
            o = idx[p] * 4096 + a - p
            return struct.unpack(fmt, raw[o : o + struct.calcsize(fmt)])

        t.append(
            np.mean([x[k][1]["before_ns"] + x[k][1]["after_ns"] for x in by_page.values()]) / 2e9
        )
        z.append(get(addr["position"] + 8, "<f")[0])
        v.append(get(addr["forward_speed"], "<f")[0])
    return {"t": np.array(t), "z": np.array(z), "v": np.array(v)}


if __name__ == "__main__":
    main()
