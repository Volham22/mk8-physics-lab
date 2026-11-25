#!/usr/bin/env python3
"""Write the crawled road profile of the Excitebike Arena start lane as a versioned course file.

Read-only on the captures. The heights are the median ground contacts of the given captures
(tools/road_profile.py), binned by 1 unit of z; bins no contact reached are interpolated and are
listed as `interpolated_bins`. The file is measurement data from one lane (x = -462), not a map of
the course: the viewer extrudes it across the lane's width, which has not been checked.

Usage: export_lane_profile.py OUT.json RUN:LABEL...   (the crawl first; other captures fill its holes)
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import frames_check as fc  # noqa: E402
import road_profile as rp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def per_capture_median(caps):
    """Bin heights as the median over captures of each capture's own bin median, so that a slow
    capture that revisits a bin many times does not outvote the others."""
    per = {k: rp.ground_points(u) for k, u in caps.items()}
    lo = np.floor(min(z.min() for z, _ in per.values()))
    hi = np.ceil(max(z.max() for z, _ in per.values()))
    grid = np.arange(lo, hi + rp.BIN, rp.BIN)
    values = [[] for _ in grid]
    for z, h in per.values():
        idx = np.clip(((z - lo) / rp.BIN).astype(int), 0, len(grid) - 1)
        for i in np.unique(idx):
            values[i].append(np.median(h[idx == i]))
    cover = np.array([len(v) for v in values])
    y = np.array([np.median(v) if v else np.nan for v in values])
    ok = ~np.isnan(y)
    return grid, np.interp(grid, grid[ok], y[ok]), cover


def main():
    out, specs = sys.argv[1], sys.argv[2:]
    caps = rp.load(specs)
    grid, y, cover = per_capture_median(caps)
    doc = {
        "id": "mk8dx-4.0.0-excitebike-lane-profile-v1",
        "version": 1,
        "game": "Mario Kart 8 Deluxe",
        "game_version": "4.0.0",
        "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
        "synthetic": False,
        "scope": "Excitebike Arena, start lane x = -462 only. Height of the kart's position along z from the median of the ground contacts of the listed captures; interpolated where none touched.",
        "lane_x": rp.LANE_X,
        "bin_z": rp.BIN,
        "source_captures": specs,
        "z_first": float(grid[0]),
        "interpolated_bins": int((cover == 0).sum()),
        "heights": [round(float(v), 3) for v in y],
    }
    Path(out).write_text(json.dumps(doc) + "\n")
    print(f"{len(y)} bins, {doc['interpolated_bins']} interpolated, z {grid[0]:.0f}..{grid[-1]:.0f}")
    assert np.all(np.diff(grid) == rp.BIN)


if __name__ == "__main__":
    main()
