#!/usr/bin/env python3
"""Score the frozen gravity law on flights of fresh captures (TODO item 13).

Read-only. Flights are found with looser rules than the fit (tools/gravity_fit.py uses band
-0.25..-0.05 and tolerance 0.02; here -0.30..-0.03 and 0.03) so the evaluation does not simply
re-select the fitted value. Still, a flight is by construction a run of near-constant vertical
acceleration, so this scores whether the frozen constant matches new flights and predicts their
height path; it does not score take-off or landing.

For each flight, the height is predicted from its first update: y[n] = y0 + n*M0 + g*n*(n+1)/2
(the position step equals the movement of the same update; the vertical movement changes by g per
update). Compared with zero gravity and with Rapier's default (9.81 per second squared).

Usage: flight_eval.py [--gravity-model FILE] RUN:LABEL...
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frames_check as fc  # noqa: E402
import gravity_fit as gf  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAPIER_DEFAULT = -9.81 / 3600.0


def predicted_height(y0, m0, g, n):
    return y0 + n * m0 + g * n * (n + 1) / 2.0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("specs", nargs="+")
    ap.add_argument(
        "--gravity-model", type=Path, default=ROOT / "models/mk8dx-4.0.0-gravity.v1.json"
    )
    ap.add_argument(
        "--exclude",
        nargs="*",
        default=[],
        help="LABEL:START of flights to leave out of the summary (listed, with the reason given by the caller)",
    )
    args = ap.parse_args()
    g = json.loads(args.gravity_model.read_text())["parameters"]["gravity_per_update"]
    gf.GRAVITY_BAND, gf.TOLERANCE = (-0.30, -0.03), 0.03
    print(f"frozen gravity {g:+.4f} per update squared ({g * 3600:+.1f} per second squared)")
    rows = []
    for spec in args.specs:
        run, label = spec.split(":")
        u = fc.load(ROOT / run, label)
        my, y = u.M[:, 1], u.P[:, 1]
        dd = np.diff(my)
        for a, b in gf.flights(u):
            n = np.arange(0, b - a + 1)
            observed = y[a : b + 1]
            errors = {}
            for name, gg in (("frozen", g), ("zero", 0.0), ("rapier", RAPIER_DEFAULT)):
                errors[name] = predicted_height(y[a], my[a], gg, n) - observed
            rows.append((label, a, b, errors, float(dd[a:b].mean()), float(observed.max() - y[a])))
            print(
                f"{label} {a}-{b} n={b - a + 1} observed dMy {dd[a:b].mean():+.4f}"
                f" apex rise {observed.max() - y[a]:.2f} | end-of-flight height error:"
                f" frozen {errors['frozen'][-1]:+.2f} zero {errors['zero'][-1]:+.2f}"
                f" rapier {errors['rapier'][-1]:+.2f}"
            )
    if not rows:
        print("no flights")
        return

    def summarize(title, chosen):
        print(f"\n{title}: {len(chosen)} flights")
        obs = np.array([r[4] for r in chosen])
        print(
            f"observed per-flight dMy: mean {obs.mean():+.4f} sd {obs.std():.4f};"
            f" frozen error {obs.mean() - g:+.4f} (mean)"
        )
        for name in ("frozen", "zero", "rapier"):
            flat = np.concatenate([r[3][name] for r in chosen])
            end = np.array([r[3][name][-1] for r in chosen])
            print(
                f"{name:7s} height error: rms {np.sqrt(np.mean(flat**2)):.3f}"
                f" max {np.abs(flat).max():.2f};"
                f" end-of-flight mean {end.mean():+.2f} rms {np.sqrt(np.mean(end**2)):.2f}"
            )

    summarize("all flights found", rows)
    kept = [r for r in rows if f"{r[0]}:{r[1]}" not in args.exclude]
    if len(kept) != len(rows):
        summarize(f"excluding {args.exclude}", kept)


if __name__ == "__main__":
    main()
