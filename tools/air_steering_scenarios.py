# Builds the flight windows of n2 (air-v2) and s1 to s3 (crest-restore-v1) with the per-update airborne flag.
# Usage: PYTHONPATH=. python3 tools/air_steering_scenarios.py OUT_DIR 1   (1 = flag set, 0 = flag clear; writes air.ndjson or noair.ndjson)
import sys, json
from pathlib import Path
import numpy as np

sys.path.insert(0, "tools")
import heldout_scenarios as h
import takeoff_eval as te

S = Path(sys.argv[1])
AIR = sys.argv[2] == "1"
cases = []
road = te.profile_function(h.fc.load(Path("captures/suyu-discovery-fw225-air-v1"), "crawl"))
run = Path("captures/suyu-discovery-fw225-crest-restore-v1")
for run, label in [
    (Path("captures/suyu-discovery-fw225-air-v2"), "n2"),
    *[(run, l) for l in ["s1", "s2", "s3"]],
]:
    frames = h.fc.load(run, label)
    data = h.sl.load(run, label)
    u = h.sl.updates(data)
    windows = {}
    for key, a, b in h.sl.key_windows(run, label, data["origin_ns"]):
        windows.setdefault(key, []).append((a, b))
    inputs = h.inputs_for(windows, u["t"], 0.0225)
    head = h.unwrap_heading(u["yaw"])
    air = (
        (frames.P[:, 1] - road(frames.P[:, 2]) > 3)
        & (frames.P[:, 2] < 940)
        & (frames.P[:, 2] > 600)
    )
    ivs = te.intervals(air, 4)
    print(label, "air intervals", ivs)
    st = [i for i, r in enumerate(inputs) if r["steer"] != 0]
    print(" steer updates", st[:1], st[-1:], len(st))
    s, e = max(ivs, key=lambda ab: ab[1] - ab[0])
    print(
        " flight",
        s,
        e,
        "steer in flight",
        sum(r["steer"] != 0 for r in inputs[s + 1 : e + 1]),
        "yaw range",
        round(float(np.ptp(head[s : e + 1])), 2),
        "dx range",
        round(float(np.ptp(frames.P[s : e + 1, 0])), 3),
        "maxgap",
        max(np.diff(u["t"][s : e + 1])),
    )
    [r.__setitem__("airborne", bool(air[i])) for i, r in enumerate(inputs)] if AIR else None
    cases.append(h.scenario(label, label, label, s, e + 1, u, frames, head, inputs, 22.5))
(S / ("air.ndjson" if AIR else "noair.ndjson")).write_text(
    "\n".join(map(json.dumps, [{"record": "header", "synthetic": False}, *cases])) + "\n"
)
