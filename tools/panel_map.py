#!/usr/bin/env python3
"""The boost panels of Mario Kart Stadium, from the local collision mesh (TODO item 79). Read-only.

Needs `decomp/course/` (see tools/course_geometry.py). Triangles are game data and stay there; this prints only
positions and sizes. A panel is a connected group of triangles whose attribute has surface code 10 (low 5 bits).

Per panel: the centre and extent, the rectangle around it in the ground plane (its two sides and their headings) and
the straight runs through its centre on which the floor stays road or panel (code 0 or 10). Headings are in degrees,
0 toward -z (the way the kart looks on the grid) and 90 toward +x.

Usage: panel_map.py [--margin M]   (M: how far the floor on both sides of a run must be road too, default 30)
"""

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import course_geometry as cg  # noqa: E402

PANEL, ROAD = 10, 0
CELL = 4.0  # units per raster cell
GRID_START = (185.6, 60.0)  # x, z of the kart on the grid
FLAT = 0.5  # |normal y| from this up is floor


def connected(tris):
    """Groups of triangle indices that share a vertex (to 2 units)."""
    parent = list(range(len(tris)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen = {}
    for k, tri in enumerate(tris):
        for v in tri:
            key = tuple(np.round(v / 2).astype(int))
            if key in seen:
                parent[find(k)] = find(seen[key])
            else:
                seen[key] = k
    groups = {}
    for k in range(len(tris)):
        groups.setdefault(find(k), []).append(k)
    return list(groups.values())


def rectangle(points):
    """Smallest rectangle around 2-D points: (centre, (side, side), (axis, axis)), the longer side first."""
    best = None
    for angle in np.radians(np.arange(0, 90, 0.25)):
        axes = np.array([[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]])
        q = points @ axes.T
        lo, hi = q.min(0), q.max(0)
        area = np.prod(hi - lo)
        if best is None or area < best[0]:
            best = (area, (lo + hi) / 2 @ axes, hi - lo, axes)
    _, centre, sides, axes = best
    order = np.argsort(-sides)
    return centre, sides[order], axes[order]


def heading(direction):
    """Heading of a direction (x, z): 0 toward -z, 90 toward +x."""
    return float(np.degrees(np.arctan2(direction[0], -direction[1]))) % 360


def unit(degrees):
    a = np.radians(degrees)
    return np.array([np.sin(a), -np.cos(a)])


def road_cells(tris, normals, attr, near_y, low, high):
    """Cells of the ground plane between `low` and `high` where the floor near height `near_y` is road or panel."""
    code = attr % 32
    floor = (np.abs(normals[:, 1]) >= FLAT) & (np.abs(tris[:, :, 1].mean(1) - near_y) < 250)
    shape = tuple(((high - low) / CELL).astype(int) + 1)
    good, bad = np.zeros(shape, bool), np.zeros(shape, bool)
    for i in np.flatnonzero(floor):
        t = tris[i][:, [0, 2]]
        a, b = np.maximum(((t.min(0) - low) // CELL).astype(int), 0), np.minimum(((t.max(0) - low) // CELL).astype(int) + 1, shape)
        if np.any(a >= b):
            continue
        xz = np.stack(np.meshgrid(*(low[k] + (np.arange(a[k], b[k]) + 0.5) * CELL for k in (0, 1)), indexing="ij"), -1)
        u, v = t[1] - t[0], t[2] - t[0]
        det = u[0] * v[1] - u[1] * v[0]
        if abs(det) < 1e-9:
            continue
        d = xz - t[0]
        s = (d[..., 0] * v[1] - d[..., 1] * v[0]) / det
        r = (u[0] * d[..., 1] - u[1] * d[..., 0]) / det
        inside = (s >= -1e-3) & (r >= -1e-3) & (s + r <= 1.001)
        target = good if code[i] in (ROAD, PANEL) else bad
        target[a[0] : b[0], a[1] : b[1]] |= inside
    return good & ~bad


def reach(cells, low, start, direction, margin, limit=4000.0):
    """How far from `start` along `direction` the floor stays road, also `margin` units to both sides."""
    side = np.array([-direction[1], direction[0]])
    for s in np.arange(0.0, limit, CELL):
        for offset in (-margin, 0.0, margin):
            i = ((start + s * direction + offset * side - low) // CELL).astype(int)
            if np.any(i < 0) or i[0] >= cells.shape[0] or i[1] >= cells.shape[1] or not cells[i[0], i[1]]:
                return float(s)
    return limit


def panels():
    tris, normals, attr, _ = cg.load()
    index = np.flatnonzero(attr % 32 == PANEL)
    out = []
    for group in connected(tris[index]):
        members = index[group]
        vertices = tris[members].reshape(-1, 3)
        centre, sides, axes = rectangle(vertices[:, [0, 2]])
        out.append({"triangles": len(members), "attributes": sorted({int(a) for a in attr[members]}), "centre": centre,
                    "y": (float(vertices[:, 1].min()), float(vertices[:, 1].max())), "low": vertices.min(0), "high": vertices.max(0),
                    "sides": sides, "axes": axes})
    return sorted(out, key=lambda p: float(np.linalg.norm(p["centre"] - GRID_START))), (tris, normals, attr)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--margin", type=float, default=30.0)
    args = ap.parse_args()
    found, (tris, normals, attr) = panels()
    for n, p in enumerate(found, 1):
        print(f"P{n}: centre x {p['centre'][0]:.0f} z {p['centre'][1]:.0f}, x {p['low'][0]:.0f} to {p['high'][0]:.0f}, z {p['low'][2]:.0f} "
              f"to {p['high'][2]:.0f}, y {p['y'][0]:.0f} to {p['y'][1]:.0f}, {p['triangles']} triangles, attributes {p['attributes']}")
        print(f"    rectangle {p['sides'][0]:.0f} x {p['sides'][1]:.0f}, long side along heading "
              f"{heading(p['axes'][0]) % 180:.0f}, short side along {heading(p['axes'][1]) % 180:.0f}")
        centre = p["centre"]
        cells = road_cells(tris, normals, attr, np.mean(p["y"]), centre - 4500, centre + 4500)
        low = centre - 4500
        # straight runs through the centre: a heading, how far back the road goes and how far ahead
        runs = [(h, reach(cells, low, centre, -unit(h), args.margin), reach(cells, low, centre, unit(h), args.margin)) for h in range(360)]
        longest = max(runs, key=lambda r: r[1] + r[2])
        # the best run-up that keeps at least 300 units ahead
        run_up = max((r for r in runs if r[2] >= 300), key=lambda r: (r[1], r[2]), default=None)
        for name, r in (("longest line", longest), ("longest run-up with 300 ahead", run_up)):
            if r is not None:
                print(f"    {name}: heading {r[0]}, {r[1]:.0f} before the centre, {r[2]:.0f} after")


if __name__ == "__main__":
    main()
