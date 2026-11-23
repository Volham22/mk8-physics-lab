#!/usr/bin/env python3
"""Fit the approach of signed forward speed to a limit on a flat, never-boosted pull.

Reads a recorded watch-page capture (<label>.reads.ndjson/.reads.bin) and the
session-local profile that located its fields. The model is
v(d) = V - A*exp(-k*d), where d is the distance travelled along -z from z0.
It reports V for a free limit and the residual for a limit fixed to the
candidate value. Read-only analysis of raw captures; nothing is rewritten.
"""

import argparse
import json
import struct

import numpy as np


def load(run, label, profile):
    prof = json.load(open(profile))
    fields = prof.get("field_candidates") or prof["verified_fields"]
    cands = [
        int(a, 16) for a in prof["hypotheses"]["normal_speed_limit"]["normalization_addresses"]
    ]
    addr = {k: int(v["address"], 16) for k, v in fields.items()}
    rows = [json.loads(line) for line in open(f"{run}/{label}.reads.ndjson")][1:]
    raw = open(f"{run}/{label}.reads.bin", "rb").read()
    by_page = {}
    for i, row in enumerate(rows):
        by_page.setdefault(int(row["page"], 16), []).append((i, row))
    out = []
    for k in range(min(len(v) for v in by_page.values())):
        if any(v[k][1]["error"] for v in by_page.values()):
            continue
        idx = {p: v[k][0] for p, v in by_page.items()}

        def get(a, fmt):
            p = a // 4096 * 4096
            o = idx[p] * 4096 + a - p
            return struct.unpack(fmt, raw[o : o + struct.calcsize(fmt)])

        x, y, z = get(addr["position"], "<3f")
        out.append((z, y, get(addr["forward_speed"], "<f")[0], get(cands[0], "<f")[0]))
    return np.array(out)


def fit_free(d, v):
    best = None
    for k in np.linspace(0.0003, 0.01, 600):
        X = np.c_[np.ones_like(d), -np.exp(-k * d)]
        sol = np.linalg.lstsq(X, v, rcond=None)[0]
        r = ((X @ sol - v) ** 2).sum()
        if best is None or r < best[0]:
            best = (r, k, sol)
    r, k, sol = best
    return sol[0], k, float(np.sqrt(r / len(d)))


def fit_fixed(d, v, limit):
    best = None
    for k in np.linspace(0.0003, 0.01, 600):
        e = np.exp(-k * d)
        a = ((limit - v) * e).sum() / (e * e).sum()
        r = ((limit - a * e - v) ** 2).sum()
        if best is None or r < best[0]:
            best = (r, k)
    return best[1], float(np.sqrt(best[0] / len(d)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("profile")
    ap.add_argument("labels", nargs="+")
    ap.add_argument("--z0", type=float, default=1550.0, help="start of the flat section")
    ap.add_argument("--z-end", type=float, nargs="+", default=[-50.0, -500.0, -1000.0])
    args = ap.parse_args()
    for label in args.labels:
        data = load(args.run, label, args.profile)
        z, y, v, cand = data.T
        start = int(np.argmax(z))
        z, y, v, cand = z[start:], y[start:], v[start:], cand[start:]
        limit = float(np.median(cand[:50]))
        sel = (z < 1500) & (z > 400) & (v > 5)
        y0 = float(np.median(y[sel]))
        for z_end in args.z_end:
            m = (
                (z < args.z0)
                & (z > z_end)
                & (v > 5)
                & (np.abs(y - y0) < 0.2 if z_end >= -50 else True)
            )
            d, vv = args.z0 - z[m], v[m]
            peak = int(np.argmax(vv))
            d, vv = d[: peak + 1], vv[: peak + 1]
            free, k, rms = fit_free(d, vv)
            kf, rmsf = fit_fixed(d, vv, limit)
            print(
                f"{label} to z={z_end:.0f}: candidate {limit:.3f} free V={free:.4f} "
                f"(diff {free - limit:+.4f}) k={k:.5f} rms={rms:.5f}; fixed rms={rmsf:.5f} n={len(d)}"
            )


if __name__ == "__main__":
    main()
