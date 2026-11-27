#!/usr/bin/env python3
"""Record a crop of the Suyu window as raw RGB frames stamped with the host monotonic clock.

Read-only (an `ffmpeg` x11grab of the window; no input is sent). Output beside the capture:
`LABEL.video.rgb` (8-bit RGB frames) and `LABEL.video.ndjson` (a header with width and height, then
`{"frame", "host_received_ns"}` per frame, the stamp taken when the frame arrives, so it is later
than the render time by an unknown latency). This is the file pair that `tools/spark_reference.py`
and the old minimap and clock scripts read. The window is found by its title ("suyu |").

Usage: screen_video.py RUN LABEL --seconds N [--crop W:H:X:Y] [--fps 30]
The default crop is the kart and its surroundings in a 1280x720 window (the spark region).
"""

import argparse
import json
import os
import re
import subprocess
import time
from pathlib import Path


def find_window():
    ids = re.findall(r"0x[0-9a-f]+", subprocess.run(["xprop", "-root", "_NET_CLIENT_LIST"], capture_output=True, text=True).stdout)
    for window in ids:
        name = subprocess.run(["xprop", "-id", window, "WM_NAME"], capture_output=True, text=True).stdout
        if re.search(r'"suyu\s*\|', name):
            return window
    raise SystemExit("Suyu window not found")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", type=Path)
    ap.add_argument("label")
    ap.add_argument("--seconds", type=float, required=True)
    ap.add_argument("--crop", default="480:300:400:380")
    ap.add_argument("--fps", type=int, default=30)
    args = ap.parse_args()
    width, height, x, y = (int(v) for v in args.crop.split(":"))
    window = find_window()
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-f", "x11grab", "-framerate", str(args.fps),
        "-window_id", str(int(window, 16)), "-draw_mouse", "0", "-i", os.environ["DISPLAY"],
        "-vf", f"crop={width}:{height}:{x}:{y}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-threads", "1", "-",
    ]
    size = width * height * 3
    end = time.monotonic() + args.seconds
    with (
        (args.run / f"{args.label}.video.rgb").open("xb") as raw,
        (args.run / f"{args.label}.video.ndjson").open("x") as timing,
        (args.run / f"{args.label}.video.log").open("xb") as log,
        subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=log) as source,
    ):
        timing.write(json.dumps({"record": "header", "width": width, "height": height, "format": "rgb24", "crop": args.crop, "fps": args.fps}) + "\n")
        try:
            i = 0
            while time.monotonic() < end:
                pixels = source.stdout.read(size)
                stamp = time.monotonic_ns()
                if len(pixels) != size:
                    break
                raw.write(pixels)
                timing.write(json.dumps({"frame": i, "host_received_ns": stamp}) + "\n")
                i += 1
        finally:
            source.terminate()
    print(i, "frames")


if __name__ == "__main__":
    main()
