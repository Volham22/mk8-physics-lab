#!/usr/bin/env python3
"""Contact speed factor of the game's wall store against the approach angle (TODO item 41). Read-only analysis.

For each hit it takes the first write of the wall store (PC 0x8018cbe4) in the GDB log of the session (tools/gdb/wall-v2.gdb) and the speed
written just before it, so factor = new speed / previous speed, and the horizontal normal of the nearest steep mesh triangle
(tools/course_geometry.py) at the kart position of the update before the contact. It lists |d . n| (kart direction) and |m . n| (movement)
and fits factor = a + b |d . n| on the FORWARD hits only (the reverse hits are reported beside the fit, not in it).
Output: experiments/mk8dx-4.0.0-wall-contact-factors.v1.json (derived numbers only; the logs and captures stay in ignored folders).
Sessions: wall-v1 (reverse hits w2 and w3, no PC chain logged) and wall-v2 / wall-v3 (forward hits). Training data (watchpoints active).
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import course_geometry as cg  # noqa: E402
import frames_check as fc  # noqa: E402
import wall_events as we  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
# (session, label, label of the next run in the same log or None, update of the contact event or None = first candidate, direction, throttle at the contact)
CASES = [
    ("wall-v2", "f1", "f3", 314, "forward", "held"),
    ("wall-v2", "f3", "f4", 286, "forward", "held"),
    ("wall-v2", "f4", None, 276, "forward", "held"),
    ("wall-v3", "f2", "r1", 419, "forward", "held (grass speed)"),
    ("wall-v3", "r1", "r3", 326, "forward", "released about 8 updates before"),
    ("wall-v3", "r3", None, 319, "forward", "released about 8 updates after"),
    ("wall-v1", "w2", "w3", 430, "reverse", "brake held"),
    ("wall-v1", "w3", None, None, "reverse", "brake held"),
]
REG = {"80190e00", "80190fbc", "80189148", "801891a8"}


def first_write(base, label, nxt):
    raw = (base / "wall.log").read_text().splitlines()
    a = int((base / f"{label}.mark").read_text().split()[1])
    b = int((base / f"{nxt}.mark").read_text().split()[1]) if nxt else len(raw)
    seg = [line.split() for line in raw[a:b] if line.startswith("S ")]
    for k, tok in enumerate(seg):
        if tok[1] == "8018cbe4" and k > 0:
            return float(seg[k - 1][2]), float(tok[2]), np.array([float(tok[5]), float(tok[6])])
    return None


def main():
    tris, normals, _, _ = cg.load()
    rows = []
    for sess, label, nxt, upd, direction, throttle in CASES:
        base = ROOT / f"captures/suyu-discovery-fw225-{sess}"
        fw = first_write(base, label, nxt)
        fr = fc.load(base, label)
        u = upd or we.raw_events(fr)[0]
        _, w = cg.nearest(fr.P[u - 1].astype(float), tris, normals, True)
        n = np.array([normals[w][0], normals[w][2]])
        n /= np.linalg.norm(n)
        m = fr.M[u - 1][[0, 2]].astype(float)
        m /= np.linalg.norm(m)
        prev, new, d = fw
        d /= np.linalg.norm(d)
        rows.append({"session": sess, "run": label, "update": int(u), "direction": direction, "throttle": throttle,
                     "position": [round(float(x), 1) for x in fr.P[u - 1][[0, 2]]], "wall_normal_y": round(float(normals[w][1]), 3),
                     "speed_before_write": round(prev, 4), "speed_after_write": round(new, 4), "factor": round(new / prev, 4),
                     "abs_d_dot_n": round(abs(float(np.dot(d, n))), 4), "abs_m_dot_n": round(abs(float(np.dot(m, n))), 4)})
    fwd = [r for r in rows if r["direction"] == "forward"]
    x, y = np.array([r["abs_d_dot_n"] for r in fwd]), np.array([r["factor"] for r in fwd])
    b, a = np.polyfit(x, y, 1)
    fit = {"form": "factor = a + b * |d . n|", "a": round(float(a), 3), "b": round(float(b), 3), "n": len(fwd),
           "rms_residual": round(float(np.sqrt(np.mean((y - (a + b * x)) ** 2))), 3),
           "rms_of_0.99_minus_abs_d_dot_n": round(float(np.sqrt(np.mean((y - (0.99 - x)) ** 2))), 3),
           "note": "forward hits only, |d . n| from 0.19 to 0.78; the head-on reverse hits (|d . n| 0.97) have factor 0.46, the fit predicts 0.02"}
    out = {"schema": "mk8dx-wall-contact-factors/v1", "main_build_id": "2c336a9bcf79c3040ce506cdd391b57800000000000000000000000000000000",
           "store": "PC 0x8018cbe4 (after the store at 0x8018cbe0), callers 0x8018cbac, 0x8018d9a4, 0x80187158 (forward hits)",
           "constants_read_from_guest": {"0x80ed9000+2312": 0.3, "0x80ed9000+3948": 0.69, "0x80ed9000+2696": 0.9, "0x80ed9000+2400": 0.7},
           "status": "training data from live sessions wall-v1 to wall-v3 (watchpoints active); no model scored", "hits": rows, "fit": fit}
    path = ROOT / "experiments/mk8dx-4.0.0-wall-contact-factors.v1.json"
    path.write_text(json.dumps(out, indent=1) + "\n")
    for r in rows:
        print(r["run"], r["direction"], "factor %.3f |d.n| %.3f ny %.2f %s" % (r["factor"], r["abs_d_dot_n"], r["wall_normal_y"], r["throttle"]))
    print(fit)


if __name__ == "__main__":
    main()
