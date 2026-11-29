#!/usr/bin/env python3
"""Read the collision mesh of a course from the user's own romfs dump (TODO item 38). Read-only.

Source (extracted, 2026-11-29): `Course/Gu_FirstCircuit/course_kcl.szs` of the base program NCA plus the 4.0.0
update, extracted with `nstool` to the ignored folder decomp/course/ (the same keys and commands as the
parameter tables in docs/mk8dx-memory-discovery.md). The file is Yaz0-compressed. The triangles are game data:
they stay in decomp/ and are never committed. The versioned file `courses/mk8dx-4.0.0-mario-kart-stadium.v1.json`
holds only the source, the format findings, the validation against our captures, and fitted numbers.

File format (a HYPOTHESIS that the checks below support; no public spec was used, the layout was read from the
bytes). Little endian.
  0x00  u32 0x202 (version), u32 0x38, u32 0x78, u32 12 (section count), 6 floats of bounding box, 4 more words
  0x78  12 u32 offsets, one per section, each a Wii-style prism collision model (a "KCL"):
        section header: u32 positions, normals, prisms, blocks (offsets from the section start), f32 thickness
        (30.0), f32 x3 area minimum, 3 masks, 3 shifts, f32 sphere radius; then the arrays.
        positions: 3 f32. normals: 3 f32, unit length. prisms: 20 bytes = f32 height, u16 position index,
        u16 face-normal index, 3 u16 edge-normal indices, u16 attribute, u32 (a running number, meaning unknown).
  Triangle from a prism (the Wii rule): A, B, C = edge normals 1..3, F = face normal, P = position,
        V1 = P, V2 = P + (B x F) * h / ((B x F) . C), V3 = P + (A x F) * h / ((A x F) . C).
The octree blocks after the prisms are not read (the queries here are brute force). The attribute u16 is a
candidate surface or collision code; its meaning is not decided (compare with the u16 at +216 of the game's
query records, item 38 b). The 12 sections are not named; they are merged for the queries below.

Usage:
  course_geometry.py build   writes decomp/course/Gu_FirstCircuit.tris.npz (local) and the versioned course file
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
KCL_SZS = ROOT / "decomp/course/Gu_FirstCircuit/course_kcl.szs"
CACHE = ROOT / "decomp/course/Gu_FirstCircuit.tris.npz"
COURSE_FILE = ROOT / "courses/mk8dx-4.0.0-mario-kart-stadium.v1.json"
PRISM = np.dtype([("h", "<f4"), ("p", "<u2"), ("f", "<u2"), ("a", "<u2"), ("b", "<u2"), ("c", "<u2"), ("attr", "<u2"), ("x", "<u4")])
STEEP = 0.5  # |normal y| below this is a wall candidate


def yaz0(data):
    if data[:4] != b"Yaz0":
        raise ValueError("not a Yaz0 stream")
    size = struct.unpack(">I", data[4:8])[0]
    out, i = bytearray(), 16
    while len(out) < size:
        flags = data[i]
        i += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if flags & (0x80 >> bit):
                out.append(data[i])
                i += 1
            else:
                b1, b2 = data[i], data[i + 1]
                i += 2
                dist, cnt = ((b1 & 15) << 8 | b2) + 1, b1 >> 4
                if cnt == 0:
                    cnt = data[i] + 18
                    i += 1
                else:
                    cnt += 2
                for _ in range(cnt):
                    out.append(out[-dist])
    return bytes(out)


def prism_triangles(h, p, fn, a, b, c):
    """Wii prism rule: vertices (n, 3, 3) from heights and the position and normals of each prism."""
    cross_a, cross_b = np.cross(a, fn), np.cross(b, fn)
    with np.errstate(divide="ignore", invalid="ignore"):
        v2 = p + cross_b * (h / np.einsum("ij,ij->i", cross_b, c))[:, None]
        v3 = p + cross_a * (h / np.einsum("ij,ij->i", cross_a, c))[:, None]
    return np.stack([p, v2, v3], 1)


def parse(data):
    """All sections of a decompressed course KCL: triangles, face normals, attributes, section index, and checks."""
    version, _, table, count = struct.unpack_from("<4I", data, 0)
    offsets = struct.unpack_from(f"<{count}I", data, table)
    tris, normals, attrs, sections, checks = [], [], [], [], []
    for k, o in enumerate(offsets):
        pos_o, nrm_o, pri_o, blk_o = struct.unpack_from("<4I", data, o)
        pos = np.frombuffer(data, "<f4", (nrm_o - pos_o) // 4, o + pos_o).reshape(-1, 3).astype(float)
        nrm = np.frombuffer(data, "<f4", (pri_o - nrm_o) // 4, o + nrm_o).reshape(-1, 3).astype(float)
        rec = np.frombuffer(data, PRISM, (blk_o - pri_o) // PRISM.itemsize, o + pri_o)
        fn = nrm[rec["f"]]
        v = prism_triangles(rec["h"].astype(float), pos[rec["p"]], fn, nrm[rec["a"]], nrm[rec["b"]], nrm[rec["c"]])
        e = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
        with np.errstate(invalid="ignore", divide="ignore"):
            par = np.abs(np.einsum("ij,ij->i", e / np.linalg.norm(e, axis=1)[:, None], fn))
        checks.append({"section": k, "prisms": int(len(rec)), "positions": int(len(pos)), "normals": int(len(nrm)),
                       "unit_normals_fraction": float(np.mean(np.abs(np.linalg.norm(nrm, axis=1) - 1) < 1e-3)),
                       "triangle_normal_parallel_to_face_normal": float(np.mean(par > 0.99))})
        tris.append(v), normals.append(fn), attrs.append(rec["attr"]), sections.append(np.full(len(rec), k))
    return version, np.concatenate(tris), np.concatenate(normals), np.concatenate(attrs), np.concatenate(sections), checks


def distance(point, tris):
    """Distance from `point` to each triangle (plane distance when the projection falls inside, else to the edges)."""
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    ab, ac, ap = b - a, c - a, point - a
    n = np.cross(ab, ac)
    nn = (n * n).sum(1)
    t = (ap * n).sum(1) / nn
    w = ap - t[:, None] * n
    d00, d01, d11 = (ab * ab).sum(1), (ab * ac).sum(1), (ac * ac).sum(1)
    d20, d21 = (w * ab).sum(1), (w * ac).sum(1)
    den = d00 * d11 - d01 * d01
    v, ww = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
    inside = (v >= 0) & (ww >= 0) & (v + ww <= 1)

    def edge(p0, p1):
        e = p1 - p0
        s = np.clip(((point - p0) * e).sum(1) / np.maximum((e * e).sum(1), 1e-12), 0, 1)
        return np.linalg.norm(point - (p0 + s[:, None] * e), axis=1)

    return np.where(inside, np.abs(t) * np.sqrt(nn), np.minimum(np.minimum(edge(a, b), edge(b, c)), edge(c, a)))


def load():
    z = np.load(CACHE)
    return z["tris"], z["normals"], z["attr"], z["section"]


def nearest(point, tris, normals, want_steep):
    """(distance, index) of the nearest steep (wall) or flat-ish (floor) triangle, using a bounding-box prefilter."""
    mask = (np.abs(normals[:, 1]) < STEEP) if want_steep else (np.abs(normals[:, 1]) >= STEEP)
    near = mask & (tris.min(1)[:, [0, 2]] - 150 < point[[0, 2]]).all(1) & (tris.max(1)[:, [0, 2]] + 150 > point[[0, 2]]).all(1)
    idx = np.where(near)[0]
    if not len(idx):
        return None, None
    d = distance(np.asarray(point, float), tris[idx])
    k = int(d.argmin())
    return float(d[k]), int(idx[k])


def build():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raw = yaz0(KCL_SZS.read_bytes())
    version, tris, normals, attr, section, checks = parse(raw)
    np.savez_compressed(CACHE, tris=tris, normals=normals, attr=attr, section=section)
    events = json.loads((ROOT / "experiments/mk8dx-4.0.0-wall-events.v1.json").read_text())["events"]
    all_dev = [e for e in events if e["split"] == "dev" and e["class"] == "wall"]
    dev = [e for e in all_dev if not e["run"].startswith("drift")]
    drift_events = [e for e in all_dev if e["run"].startswith("drift")]

    def match(group):
        found, missed = [], []
        for e in group:
            point = np.array(e["position"], float)
            dw, i = nearest(point, tris, normals, True)
            row = {"run": e["run"], "label": e["label"], "update": e["update"], "position": e["position"],
                   "speed_before": e["speed_before"], "wall_distance": None if dw is None else round(dw, 2)}
            if dw is not None and dw < 20:
                row.update(wall_normal=[round(float(x), 3) for x in normals[i]], attribute=int(attr[i]), section=int(section[i]))
                found.append(row)
            else:
                if i is not None:
                    row["nearest_wall_y_range"] = [round(float(tris[i][:, 1].min()), 1), round(float(tris[i][:, 1].max()), 1)]
                missed.append(row)
        return found, missed

    walls, misses = match(dev)
    drift_walls, drift_misses = match(drift_events)

    def stats(rows):
        d = np.array([r["wall_distance"] for r in rows])
        return {"n": len(rows), "median": round(float(np.median(d)), 2) if len(d) else None,
                "p10_p90": [round(float(x), 2) for x in np.percentile(d, [10, 90])] if len(d) else None}

    from collections import Counter

    dist = np.array([w["wall_distance"] for w in walls])
    forward = [w for w in walls if w["speed_before"] > 0]
    reverse = [w for w in walls if w["speed_before"] < 0]
    # floor offset: kart position above the nearest floor triangle on ground updates of dev captures
    import frames_check as fc

    floor = []
    for run, label in (("steering-v1", "a1"), ("steering-v1", "a2"), ("heldout-v1", "h1"), ("brake-v1", "b1")):
        fr = fc.load(ROOT / f"captures/suyu-discovery-fw225-{run}", label)
        for i in range(0, len(fr), 40):
            if abs(fr.M[i, 1]) < 0.05:
                d, _ = nearest(fr.P[i].astype(float), tris, normals, False)
                if d is not None:
                    floor.append(d)
    floor = np.array(floor)
    doc = {
        "schema": "mk8dx-course-geometry/v1",
        "course": "Mario Kart Stadium (romfs folder Course/Gu_FirstCircuit)",
        "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
        "source": {"kind": "extracted", "file": "Course/Gu_FirstCircuit/course_kcl.szs", "container": "Yaz0",
                   "decompressed_bytes": len(raw), "sha256_decompressed": hashlib.sha256(raw).hexdigest(),
                   "extracted_with": "nstool 1.9.2, base program NCA 818ae1eb... plus update NCA e1ace524...",
                   "local_only": "triangles are game data and stay in the ignored decomp/ folder"},
        "format_status": "hypothesis supported by the checks below (layout in the tools/course_geometry.py header)",
        "version_word": version,
        "sections": checks,
        "triangles": int(len(tris)),
        "frame": "same coordinates as the game positions (no transform); y up",
        "validation": {
            "floor": {"samples": int(len(floor)), "kart_position_above_floor_median": round(float(np.median(floor)), 2),
                      "p10_p90": [round(float(x), 2) for x in np.percentile(floor, [10, 90])],
                      "note": "ground updates of steering-v1 a1/a2, heldout-v1 h1, brake-v1 b1, every 40th update"},
            "wall_contacts": {"events_tested": len(dev), "within_20_units": len(walls), "no_wall_within_20": misses,
                              "distance_median": round(float(np.median(dist)), 2),
                              "distance_p10_p90": [round(float(x), 2) for x in np.percentile(dist, [10, 90])],
                              "forward": stats(forward), "reverse": stats(reverse),
                              "attributes_of_matched_walls": dict(Counter(w["attribute"] for w in walls)),
                              "list": walls},
            "drift_run_contacts": {"note": "wall events of drift-v1 to drift-v3 (plaza walls and pipes), same rule",
                                   "events_tested": len(drift_events), "matched_within_20": stats(drift_walls),
                                   "no_wall_within_20": drift_misses,
                                   "attributes_of_matched_walls": dict(Counter(w["attribute"] for w in drift_walls))},
        },
        "fitted": {"kart_contact_distance_to_wall": round(float(np.median(dist)), 2),
                   "note": "median distance of the kart position to the nearest steep triangle at the wall events of the dev set (not drift runs); "
                           "a size of the contact shape plus the position reference offset, not separated"},
    }
    COURSE_FILE.parent.mkdir(exist_ok=True)
    COURSE_FILE.write_text(json.dumps(doc, indent=1) + "\n")
    print("triangles", len(tris), "floor median", doc["validation"]["floor"]["kart_position_above_floor_median"],
          "wall events matched", len(walls), "of", len(dev), "median distance", doc["fitted"]["kart_contact_distance_to_wall"])
    print("no wall within 20:", [(m["run"], m["label"], m["update"], m["wall_distance"]) for m in misses])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["build"])
    ap.parse_args()
    build()
