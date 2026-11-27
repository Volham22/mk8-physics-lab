#!/usr/bin/env python3
"""Spark colour per video frame around the kart, timestamped against guest updates (TODO 17.1c).

A reference for the charge stages that does not depend on any memory field: the drift sparks are
rendered, so their colour at each frame is a stage observation. Read-only. Input is the capture's
raw video (`LABEL.video.rgb`, 8-bit RGB frames, with `LABEL.video.ndjson`: a header with width and
height, then one `{"frame", "host_received_ns"}` line per frame, the format of the minimap and race
clock tools). `host_received_ns` is the monotonic clock of the key log and of `steering_capture.py`
(`time_origin_ns` in its header), so a frame maps to the last update observed before it. The
receive time is later than the render time by an unknown latency (the clock tools did not measure
it for this video path), which is carried as a constant offset, `--latency-ms`, default 0, and has
to be calibrated before a stage time is read at update precision.

Colour classes are hue ranges of bright, saturated pixels inside a region of interest. The ranges
below were calibrated for blue and orange on the 17.3 videos (see the constants); purple is a
guess. `hist` prints the hue histogram of bright pixels so the ranges and the region can be
set from the first real drift video; set them with `--roi x,y,w,h` and `--ranges`.

Usage:
  spark_reference.py hist RUN LABEL --frames A:B --roi x,y,w,h
  spark_reference.py colours RUN LABEL --roi x,y,w,h [--ranges blue=190:250,orange=15:45,purple=265:330]
                     [--steer-label L] [--latency-ms 0]    write LABEL.sparks.v1.ndjson
  spark_reference.py stages RUN LABEL [--gap 5]   list the colour runs of the written file
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Calibrated on the live videos `sM` and `sN` (item 17.3, 480x300 crop around the kart, bright
# saturated pixels only): the blue spark is hue 180-215 (about 380 pixels per frame, none before the
# drift) and the orange flame after a release is hue 10-35 (about 4,600 pixels; the kart's own gold
# wheels and red paint give about 350 at most). The orange spark of stage 2 and the purple of stage 3
# have not been seen yet: their ranges and counts are guesses.
RANGES = {"blue": (180.0, 215.0), "orange": (10.0, 35.0), "purple": (265.0, 330.0)}  # degrees
MIN_VALUE, MIN_SATURATION = 0.9, 0.4  # bright and saturated: a spark, not the road or the kart paint
MIN_PIXELS = {"blue": 80, "orange": 1000, "purple": 80}  # pixels per frame; fewer than this is "none"


def hue_sat_val(rgb):
    """Hue (degrees), saturation and value of an (..., 3) uint8 array, without any image library."""
    x = rgb.astype(np.float32) / 255.0
    mx, mn = x.max(axis=-1), x.min(axis=-1)
    d = mx - mn
    r, g, b = x[..., 0], x[..., 1], x[..., 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        h = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60.0
    h = np.where(d == 0, 0.0, h)
    s = np.where(mx == 0, 0.0, d / np.where(mx == 0, 1, mx))
    return h, s, mx


def bright(rgb):
    h, s, v = hue_sat_val(rgb)
    return h, (v >= MIN_VALUE) & (s >= MIN_SATURATION)


def classify(roi_rgb, ranges=None):
    """(colour or None, {colour: pixel count}) for one region of interest."""
    ranges = ranges or RANGES
    h, ok = bright(roi_rgb)
    counts = {name: int((ok & (h >= lo) & (h < hi)).sum()) for name, (lo, hi) in ranges.items()}
    found = {name: n / MIN_PIXELS[name] for name, n in counts.items() if n >= MIN_PIXELS[name]}
    return (max(found, key=found.get) if found else None), counts


def load_video(run, label):
    with (Path(run) / f"{label}.video.ndjson").open() as stream:
        header = json.loads(next(stream))
        frames = [json.loads(line) for line in stream]
    video = np.memmap(
        Path(run) / f"{label}.video.rgb", dtype=np.uint8, mode="r", shape=(len(frames), header["height"], header["width"], 3)
    )
    return frames, video


def parse_roi(text):
    x, y, w, h = (int(v) for v in text.split(","))
    return x, y, w, h


def parse_ranges(text):
    out = {}
    for item in text.split(","):
        name, span = item.split("=")
        lo, hi = span.split(":")
        out[name] = (float(lo), float(hi))
    return out


def cmd_hist(args):
    frames, video = load_video(args.run, args.label)
    a, b = (int(v) for v in args.frames.split(":"))
    x, y, w, h = parse_roi(args.roi)
    hist = np.zeros(36, int)
    for frame in video[a:b]:
        hue, ok = bright(frame[y : y + h, x : x + w])
        hist += np.histogram(hue[ok], bins=36, range=(0, 360))[0]
    for i, n in enumerate(hist):
        print(f"{i * 10:3d}-{i * 10 + 10:3d} {n:7d} {'#' * min(60, n // max(1, hist.max() // 60))}")


def update_index(host_ns, steer_run, steer_label, latency_ms):
    """Index of the last update observed at or before each frame time (minus the latency)."""
    import steering_law as sl

    data = sl.load(steer_run, steer_label)
    up = sl.updates(data)
    t_ns = up["t_ns"]
    return np.searchsorted(t_ns, np.asarray(host_ns) - latency_ms * 1e6, side="right") - 1, data["origin_ns"]


def cmd_colours(args):
    frames, video = load_video(args.run, args.label)
    x, y, w, h = parse_roi(args.roi)
    ranges = parse_ranges(args.ranges) if args.ranges else RANGES
    host = [f["host_received_ns"] for f in frames]
    idx, origin = update_index(host, args.run, args.steer_label or args.label, args.latency_ms)
    out = Path(args.run) / f"{args.label}.sparks.v1.ndjson"
    with out.open("x") as stream:
        stream.write(
            json.dumps(
                {
                    "source": "rendered spark colour",
                    "clock": "host_received_ns",
                    "roi": [x, y, w, h],
                    "hue_ranges_deg": ranges,
                    "min_value": MIN_VALUE,
                    "min_saturation": MIN_SATURATION,
                    "min_pixels": MIN_PIXELS,
                    "latency_ms": args.latency_ms,
                    "note": "blue and orange calibrated on one session (sM, sN); purple is a guess",
                }
            )
            + "\n"
        )
        for f, frame, i in zip(frames, video, idx, strict=True):
            colour, counts = classify(frame[y : y + h, x : x + w], ranges)
            stream.write(
                json.dumps(
                    {
                        "frame": f["frame"],
                        "host_ns": f["host_received_ns"],
                        "t_s": (f["host_received_ns"] - origin) / 1e9,
                        "update": int(i) if i >= 0 else None,
                        "colour": colour,
                        "counts": counts,
                    }
                )
                + "\n"
            )
    print(out)


def fill_gaps(rows, gap):
    """Sparks flicker: a run of at most `gap` frames without a colour between two frames of the
    same colour takes that colour."""
    colours = [r["colour"] for r in rows]
    i = 0
    while i < len(colours):
        if colours[i] is None:
            j = i
            while j < len(colours) and colours[j] is None:
                j += 1
            if 0 < i and j < len(colours) and j - i <= gap and colours[i - 1] == colours[j]:
                colours[i:j] = [colours[j]] * (j - i)
            i = j
        else:
            i += 1
    return [{**r, "colour": c} for r, c in zip(rows, colours, strict=True)]


def runs(rows, gap=0):
    """Consecutive frames of one colour as (colour, first_frame, last_frame, t0_s, t1_s, first_update)."""
    out = []
    for r in fill_gaps(rows, gap) if gap else rows:
        if out and out[-1][0] == r["colour"]:
            out[-1][2], out[-1][4] = r["frame"], r["t_s"]
        else:
            out.append([r["colour"], r["frame"], r["frame"], r["t_s"], r["t_s"], r["update"]])
    return out


def cmd_stages(args):
    rows = [json.loads(line) for line in open(Path(args.run) / f"{args.label}.sparks.v1.ndjson")][1:]
    for colour, f0, f1, t0, t1, u0 in runs(rows, args.gap):
        if colour is None and args.skip_none:
            continue
        print(f"{colour or 'none':7s} frames {f0}-{f1}  t {t0:.3f}-{t1:.3f} s  first update {u0}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("hist", "colours", "stages"):
        p = sub.add_parser(name)
        p.add_argument("run")
        p.add_argument("label")
        if name != "stages":
            p.add_argument("--roi", required=True)
        if name == "hist":
            p.add_argument("--frames", required=True)
        if name == "stages":
            p.add_argument("--gap", type=int, default=5, help="frames without a colour bridged inside one colour")
            p.add_argument("--skip-none", action="store_true")
        if name == "colours":
            p.add_argument("--ranges")
            p.add_argument("--steer-label")
            p.add_argument("--latency-ms", type=float, default=0.0)
    args = ap.parse_args()
    {"hist": cmd_hist, "colours": cmd_colours, "stages": cmd_stages}[args.cmd](args)


if __name__ == "__main__":
    main()
