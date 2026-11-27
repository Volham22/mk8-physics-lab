"""Run a plan of timed key-set phases inside a long-lived key-injecting process.

A phase is {"phase": name, "keys": [...], "seconds": s}. At each boundary only the keys that
change are released or pressed, so a key shared by neighbouring phases (for example the brake
during a steering pulse) stays down without a gap. `press(keys, pressed)` is supplied by the
driver and logs every event with the monotonic host time. The phase log is written beside the
key log so the intended schedule and the actual events can be compared.

An alignment phase, {"phase": name, "align": {"base": [...], "direction": "forward"|"reverse",
"tolerance_deg": d, "max_seconds": s, "offset_deg": o}}, holds the base keys and steers back toward the start
heading (the road axis) using a read-only heading callable until the heading error is within the
tolerance or the time runs out. The steering keys it chooses are logged like any other event.
Which key turns which way is taken from the measured sign: Left raises the heading when moving
forward and lowers it in reverse.
"""

import json
import time
from pathlib import Path

# Keys the plans may use, as X keysym names (the driver passes them to XStringToKeysym). The map is
# read from the Suyu source (`suyu_cmd/sdl_config.cpp`), not tested in a race, except where noted.
# `h` (R, hop and drift) and `d` (stick modifier, scale 0.5) are the item 17 additions.
KEYS = {
    "a": "A: throttle",
    "s": "B: brake and reverse",
    "q": "ZL: Mushroom (works)",
    "f": "L (works in the menu with h)",
    "h": "R: hop and drift (to be confirmed in a race, item 17.2)",
    "w": "ZR (to be confirmed)",
    "d": "stick modifier, scales the arrow keys by 0.5 (to be confirmed, item 17.2)",
    "Left": "stick left",
    "Right": "stick right",
    "Up": "stick up",
    "Down": "stick down",
}


def validate(phases):
    """Raise ValueError for an unknown key, a bad duration, or a modifier with no stick key."""
    for item in phases:
        name = item.get("phase", "?")
        if "align" in item:
            keys, seconds = item["align"]["base"], item["align"]["max_seconds"]
            if set(keys) & {"Left", "Right"}:
                raise ValueError(f"{name}: alignment base keys must not steer")
        else:
            keys, seconds = item["keys"], item["seconds"]
        unknown = set(keys) - set(KEYS)
        if unknown:
            raise ValueError(f"{name}: unknown keys {sorted(unknown)}")
        if not seconds > 0 and "align" not in item:
            raise ValueError(f"{name}: duration must be positive")
        if "d" in keys and not set(keys) & {"Left", "Right", "Up", "Down"}:
            raise ValueError(f"{name}: modifier d held without a stick key")


def read_heading_factory(output, orientation=0x2163726BA0):
    """Open a read-only bridge client and return a function giving the heading error in degrees.

    The heading is atan2(forward_x, forward_z) from the basis's third row, measured from the
    -z axis (the Stadium straight), so zero means pointing straight down the road.
    """
    import math
    import struct

    from mk8lab.client import Client

    client = Client((Path(output) / "socket-path").read_text(), timeout=10)

    def heading():
        reply = client.request("memory.read", {"address": hex(orientation + 24), "size": 12})
        fx, _, fz = struct.unpack("<3f", bytes.fromhex(reply["data_hex"]))
        return (math.degrees(math.atan2(fx, fz)) + 360.0) % 360.0 - 180.0

    heading.client = client
    return heading


def run(output, label, phases, press, heading=None):
    """`heading()` returns the signed heading error in degrees relative to the start heading."""
    validate(phases)
    held = set()
    if heading is None and any("align" in item for item in phases):
        heading = read_heading_factory(output)

    def switch(keys):
        nonlocal held
        keys = set(keys)
        release, push = sorted(held - keys), sorted(keys - held)
        if release:
            press(release, False)
        if push:
            press(push, True)
        held = keys

    path = Path(output) / f"{label}.controls.ndjson"
    with path.open("x") as log:
        try:
            for item in phases:
                align = item.get("align")
                log.write(
                    json.dumps(
                        {
                            "phase": item["phase"],
                            "keys": item.get("keys", align["base"] if align else []),
                            "begin_ns": time.monotonic_ns(),
                            "intended_s": item.get("seconds", align["max_seconds"] if align else 0),
                            "align": align,
                        }
                    )
                    + "\n"
                )
                log.flush()
                if not align:
                    switch(item["keys"])
                    time.sleep(item["seconds"])
                    continue
                base = set(align["base"])
                lefts_up = align["direction"] == "forward"
                end = time.monotonic() + align["max_seconds"]
                offset = align.get("offset_deg", 0.0)  # steer to this heading error instead of the road axis
                while time.monotonic() < end:
                    error = heading() - offset
                    if abs(error) <= align["tolerance_deg"]:
                        switch(base)
                        break
                    # positive error: heading above the axis. Forward Left raises it, reverse Left lowers it.
                    key = (
                        ("Right" if error > 0 else "Left")
                        if lefts_up
                        else ("Left" if error > 0 else "Right")
                    )
                    switch(base | {key})
                    time.sleep(0.004)
                switch(base)
        finally:
            switch([])
            if heading is not None and hasattr(heading, "client"):
                heading.client.close()
