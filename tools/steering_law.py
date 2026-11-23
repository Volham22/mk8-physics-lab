#!/usr/bin/env python3
"""Per-update yaw and speed from a page-read capture, and the steering windows within it.

Read-only analysis of raw captures made with the bridge's page reads (`<label>.reads.ndjson` and
`<label>.reads.bin`) and the matching `<label>.keyboard.ndjson`. The orientation basis is nine
binary32 values; its third row is the forward axis, so heading is atan2(forward_x, forward_z).
Each distinct basis value is one game update (see the time-base section of the discovery report),
so the yaw increment between two consecutive distinct values is a yaw rate in degrees per update.

Usage:
  steering_law.py windows RUN LABEL            list the steering key windows with summary numbers
  steering_law.py series RUN LABEL T0 T1       print per-update rows between two capture seconds
"""

import argparse
import json
import struct
from pathlib import Path

import numpy as np

# Orientation, position and signed forward speed, as absolute guest addresses per course. The
# Stadium addresses are the versioned profile's. The others are the session-local relocations
# recorded beside their captures (`*-candidate-profile.v1.json`).
COURSES = {
    "mk8dx-4.0.0-time-trial-v1": (0x2163726BA0, 0x2163726BC4, 0x216372D3DC),
    "mk8dx-4.0.0-toad-circuit-candidate-v1": (0x21637DB560, 0x21637DB584, 0x21637E1D9C),
    "mk8dx-4.0.0-excitebike-candidate-v1": (0x216310D5A0, 0x216310D5C4, 0x2163113DDC),
    "mk8dx-4.0.0-turnpike-candidate-v1": (0x21635430A0, 0x21635430C4, 0x21635498DC),
}
STADIUM = COURSES["mk8dx-4.0.0-time-trial-v1"]
PAGE = 4096
STEER = {"Left": +1, "Right": -1}  # sign of the expected yaw increment is checked, not assumed


def load_steer(run, label):
    """Read a `tools/steering_capture.py` record: raw orientation/position and movement/speed."""
    rows = [json.loads(line) for line in open(Path(run) / f"{label}.steer.ndjson")]
    header, rows = rows[0], rows[1:]
    t_o, basis, pos, t_v, vel = [], [], [], [], []
    for row in rows:
        if "hex" in row["o"]:
            raw = bytes.fromhex(row["o"]["hex"])
            t_o.append((row["o"]["b"] + row["o"]["a"]) / 2)
            basis.append(struct.unpack_from("<9f", raw, 0))
            pos.append(struct.unpack_from("<3f", raw, 36))
        if "hex" in row["m"]:
            raw = bytes.fromhex(row["m"]["hex"])
            t_v.append((row["m"]["b"] + row["m"]["a"]) / 2)
            vel.append(struct.unpack_from("<f", raw, len(raw) - 4)[0])
    return {
        "origin_ns": header["time_origin_ns"],
        "t_o": np.array(t_o),
        "basis": np.array(basis),
        "pos": np.array(pos),
        "t_v": np.array(t_v),
        "v": np.array(vel),
    }


def load(run, label, addresses=None):
    """Return per-read arrays: orientation reads, position, and speed reads, in host ns."""
    if (Path(run) / f"{label}.steer.ndjson").exists():
        return load_steer(run, label)
    rows = [json.loads(line) for line in open(Path(run) / f"{label}.reads.ndjson")]
    header, rows = rows[0], rows[1:]
    raw = (Path(run) / f"{label}.reads.bin").read_bytes()
    orient, position, speed = addresses or COURSES.get(header.get("profile_id")) or STADIUM
    t_o, basis, pos, t_v, vel = [], [], [], [], []
    for i, row in enumerate(rows):
        if row["error"]:
            continue
        page = int(row["page"], 16)
        t = (row["before_ns"] + row["after_ns"]) / 2
        base = i * PAGE - page
        if page == orient // PAGE * PAGE:
            t_o.append(t)
            basis.append(struct.unpack_from("<9f", raw, base + orient))
            pos.append(struct.unpack_from("<3f", raw, base + position))
        if page == speed // PAGE * PAGE:
            t_v.append(t)
            vel.append(struct.unpack_from("<f", raw, base + speed)[0])
    return {
        "origin_ns": header["time_origin_ns"],
        "t_o": np.array(t_o),
        "basis": np.array(basis),
        "pos": np.array(pos),
        "t_v": np.array(t_v),
        "v": np.array(vel),
    }


def updates(data):
    """One row per distinct orientation value: time (s since origin), yaw (deg), speed, position."""
    basis = data["basis"]
    changed = np.r_[True, np.any(basis[1:] != basis[:-1], axis=1)]
    t = data["t_o"][changed]
    yaw = np.degrees(np.arctan2(basis[changed, 6], basis[changed, 8]))
    speed = np.interp(t, data["t_v"], data["v"])
    return {
        "t": (t - data["origin_ns"]) / 1e9,
        "t_ns": t,
        "yaw": yaw,
        "speed": speed,
        "pos": data["pos"][changed],
    }


def wrap(delta):
    return (delta + 180.0) % 360.0 - 180.0


def key_windows(run, label, origin_ns):
    """(key, press_s, release_s) for every key, from the logged press and release events.

    Each event lists only the keys that changed. A key still down at the end is closed at the last
    event time.
    """
    down = {}
    out = []
    last = 0.0
    path = Path(run) / f"{label}.keyboard.ndjson"
    if not path.exists():  # sessions that log one key file for every capture in the run
        path = Path(run) / "keyboard.ndjson"
    for line in open(path):
        event = json.loads(line)
        t = (event["host_ns"] - origin_ns) / 1e9
        last = t
        for key in event["keys"]:
            if event["pressed"]:
                down.setdefault(key, t)
            elif key in down:
                out.append((key, down.pop(key), t))
    out.extend((key, t0, last) for key, t0 in down.items())
    return out


def summarize(run, label):
    data = load(run, label)
    up = updates(data)
    windows = key_windows(run, label, data["origin_ns"])
    steer = [w for w in windows if w[0] in STEER]
    rows = []
    for key, t0, t1 in steer:
        sel = (up["t"] >= t0 - 0.05) & (up["t"] < t1 + 0.6)
        idx = np.flatnonzero(sel)
        if len(idx) < 4:
            continue
        i0 = idx[0]
        yaw = np.unwrap(np.radians(up["yaw"][i0 : idx[-1] + 1]))
        rate = np.degrees(np.diff(yaw))
        t_rate = up["t"][i0 + 1 : idx[-1] + 1]
        down = (t_rate >= t0) & (t_rate < t1)
        gas = [w for w in windows if w[0] == "a" and w[1] <= t0 + 0.05 and w[2] >= t1 - 0.05]
        brake = [w for w in windows if w[0] == "s" and w[1] <= t0 + 0.05 and w[2] >= t1 - 0.05]
        rows.append(
            {
                "label": label,
                "key": key,
                "t0": t0,
                "t1": t1,
                "throttle": bool(gas),
                "brake": bool(brake),
                "n_down": int(down.sum()),
                "speed_at_press": float(np.interp(t0, up["t"], up["speed"])),
                "rate_peak": float(rate[down][np.argmax(np.abs(rate[down]))])
                if down.any()
                else None,
                "rate_end": float(rate[down][-1]) if down.any() else None,
            }
        )
    return rows


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("windows")
    w.add_argument("run")
    w.add_argument("label")
    s = sub.add_parser("series")
    s.add_argument("run")
    s.add_argument("label")
    s.add_argument("t0", type=float)
    s.add_argument("t1", type=float)
    args = ap.parse_args()
    if args.cmd == "windows":
        for row in summarize(args.run, args.label):
            print(json.dumps(row))
        return
    data = load(args.run, args.label)
    up = updates(data)
    dyaw = np.r_[0.0, wrap(np.diff(up["yaw"]))]
    for i in range(len(up["t"])):
        if args.t0 <= up["t"][i] < args.t1:
            print(
                f"{up['t'][i]:.3f} yaw={up['yaw'][i]:.4f} d={dyaw[i]:+.4f} v={up['speed'][i]:.4f}"
            )


if __name__ == "__main__":
    main()
