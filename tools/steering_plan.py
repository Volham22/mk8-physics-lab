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
import math
import struct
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


def wrap(degrees):
    return (degrees + 180.0) % 360.0 - 180.0


def bearing(dx, dz):
    """Heading of a direction, in the sign of `read_heading_factory`: 0 toward -z, positive toward -x."""
    return (math.degrees(math.atan2(dx, dz)) + 360.0) % 360.0 - 180.0


class Path2D:
    """A polyline with a progress that only moves forward."""

    def __init__(self, points):
        self.points = [tuple(map(float, q)) for q in points]
        self.lengths = [math.dist(a, b) for a, b in zip(self.points, self.points[1:])]
        if len(self.points) < 2 or min(self.lengths) <= 0:
            raise ValueError("a path needs two or more distinct points")
        self.total = sum(self.lengths)
        self.segment, self.progress = 0, 0.0

    def advance(self, position):
        """Progress of `position` along the path: its projection on the current segment or the next two."""
        best = None
        for k in range(self.segment, min(self.segment + 3, len(self.lengths))):
            (ax, az), (bx, bz) = self.points[k], self.points[k + 1]
            u = ((position[0] - ax) * (bx - ax) + (position[1] - az) * (bz - az)) / self.lengths[k] ** 2
            # the last segment goes on past its end, so the progress can reach and pass the total
            u = max(u, 0.0) if k == len(self.lengths) - 1 else min(max(u, 0.0), 1.0)
            d = math.dist(position, (ax + u * (bx - ax), az + u * (bz - az)))
            if best is None or d < best[0]:
                best = (d, k, sum(self.lengths[:k]) + u * self.lengths[k])
        _, self.segment, reached = best
        self.progress = max(self.progress, reached)
        return self.progress

    def at(self, s):
        """The point `s` units along the path; past the end it goes on straight."""
        k = 0
        while k < len(self.lengths) - 1 and s > self.lengths[k]:
            s -= self.lengths[k]
            k += 1
        (ax, az), (bx, bz) = self.points[k], self.points[k + 1]
        u = s / self.lengths[k]
        return ax + u * (bx - ax), az + u * (bz - az)


def follow_keys(spec, path, position, heading, speed, tapped):
    """The keys of one step of a follow phase (without taps). `position` is (x, z)."""
    reverse = spec.get("reverse", False)
    tx, tz = path.at(path.advance(position) + spec.get("lookahead", 100.0))
    dx, dz = tx - position[0], tz - position[1]
    error = wrap((bearing(-dx, -dz) if reverse else bearing(dx, dz)) - heading)
    quiet = any(math.dist(position, (x, z)) <= r for x, z, r in spec.get("quiet", []))
    keys = {"s" if reverse else "a"}
    limit = spec.get("max_speed")
    if limit is not None and not quiet and not tapped and abs(speed) > limit:
        keys = set()
    if not quiet and abs(error) > 2.0:
        # forward, Left raises the heading; in reverse it lowers it
        keys.add("Left" if (error > 0) != reverse else "Right")
        if abs(error) < 8.0:
            keys.add("d")
    return keys


def read_pose_factory(output):
    """Open a read-only bridge client and return a function giving (x, z), heading and speed."""
    from mk8lab.client import Client

    fields = json.loads((Path(output) / "profile.json").read_text())["verified_fields"]
    orientation = int(fields["orientation"]["address"], 16)
    speed_address = int(fields["forward_speed"]["address"], 16)
    client = Client((Path(output) / "socket-path").read_text(), timeout=10)

    def read(address, count):
        reply = client.request("memory.read", {"address": hex(address), "size": 4 * count})
        return struct.unpack(f"<{count}f", bytes.fromhex(reply["data_hex"]))

    def pose():
        basis = read(orientation, 12)  # three basis rows, then the position
        return (basis[9], basis[11]), bearing(basis[6], basis[8]), read(speed_address, 1)[0]

    pose.client = client
    return pose


def run_follow(spec, pose, switch, clock=time.monotonic, sleep=time.sleep):
    """Drive one follow phase. Returns why it ended and the last pose."""
    path = Path2D(spec["path"])
    taps = [dict(t, at=None, done=False) for t in spec.get("taps", [])]
    end = clock() + spec["max_seconds"]
    position, heading, speed = pose()
    while clock() < end:
        position, heading, speed = pose()
        now = clock()
        keys = follow_keys(spec, path, position, heading, speed, any(t["at"] is not None for t in taps))
        for tap in taps:
            if tap["at"] is None and math.dist(position, tap["near"]) <= tap["within"]:
                tap["at"] = now + tap.get("delay_s", 0.0)
            if tap["at"] is not None and not tap["done"] and now >= tap["at"]:
                keys.add(tap["key"])
                tap["done"] = now >= tap["at"] + 0.12
        if spec.get("stop") and path.total - path.progress <= spec.get("brake_at", 30.0):
            while clock() < end and abs(speed) > 0.5:
                switch({"a" if spec.get("reverse") else "s"})
                sleep(0.004)
                position, heading, speed = pose()
            switch(set())
            return "stopped", position, heading, speed
        if not spec.get("stop") and path.progress >= path.total:
            return "arrived", position, heading, speed
        switch(keys)
        sleep(0.004)
    return "timeout", position, heading, speed


def validate(phases):
    """Raise ValueError for an unknown key, a bad duration, or a modifier with no stick key."""
    for item in phases:
        name = item.get("phase", "?")
        if "follow" in item:
            spec = item["follow"]
            Path2D(spec["path"])
            keys = [t["key"] for t in spec.get("taps", [])]
            seconds = spec["max_seconds"]
        elif "align" in item:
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
                follow = item.get("follow")
                if follow:
                    begin = time.monotonic_ns()
                    pose = read_pose_factory(output)
                    try:
                        why, position, direction, speed = run_follow(follow, pose, switch)
                    finally:
                        pose.client.close()
                    # the keys stay as they are, so the next phase changes only what differs
                    # one line per phase, as for the others, written when it ends
                    log.write(json.dumps({"phase": item["phase"], "keys": [], "begin_ns": begin,
                                          "intended_s": follow["max_seconds"], "follow": follow, "ended": why,
                                          "end": {"position": position, "heading": direction, "speed": speed}}) + "\n")
                    log.flush()
                    if why == "timeout":
                        break
                    continue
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
