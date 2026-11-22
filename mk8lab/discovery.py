"""Read-only metadata and phase-labelled memory collection for Suyu."""

import json
import math
import re
import sys
import time
from pathlib import Path

from .client import Client
from .protocol import MAX_READ_BYTES, ProtocolError, RemoteError, decode_object

PHASES = {"stationary", "accelerating", "cruise", "coasting", "left", "right"}
REQUIRED_PHASES = {"stationary", "accelerating", "coasting", "left", "right"}
NSO_LOG = re.compile(
    r"mk8lab NSO name=(\S+) base=(0x[0-9a-f]+) end=(0x[0-9a-f]+) build_id=([0-9a-f]{64})",
    re.IGNORECASE,
)


def address(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,16}", value):
        raise ValueError("expected a hexadecimal guest address")
    return int(value, 16)


def document(path: Path) -> dict:
    return decode_object(path.read_bytes())


def write_record(stream, record):
    stream.write(json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n")


def identity(client: Client, log: Path) -> dict:
    system = client.request("system.info")
    game = client.request("game.status")
    layout = client.request("memory.layout")
    if layout["byte_order"] != "little":
        raise ValueError("discovery currently supports little-endian guests")
    modules = {}
    marker = f"mk8lab session={layout['session']}"
    # Only loader records before the matching bridge's startup marker apply.
    matched_session = False
    with log.open(errors="replace") as stream:
        for line in stream:
            if f"{marker}\n" in line or f"{marker}\x1b" in line:
                matched_session = True
                break
            if "mk8lab session=" in line:
                modules.clear()
            match = NSO_LOG.search(line)
            if match:
                name, base, end, build = match.groups()
                key = (name, address(base))
                modules[key] = {
                    "name": name,
                    "base": base,
                    "end": end,
                    "build_id": build.lower(),
                }
    if not matched_session:
        raise ValueError("startup log has no marker matching the current bridge session")
    loaded = [(item["name"], address(item["base"])) for item in layout["module_bases"]]
    if set(loaded) != set(modules):
        raise ValueError("loader log and bridge module bases disagree")
    ordered = [modules[key] for key in sorted(loaded, key=lambda key: key[1])]
    previous_end = 0
    for module in ordered:
        base, end = address(module["base"]), address(module["end"])
        if not previous_end <= base < end:
            raise ValueError("invalid static module layout")
        previous_end = end
    main = next((module["build_id"] for module in ordered if module["name"] == "main"), None)
    return {
        "system": system,
        "game": game,
        "layout": layout,
        "modules": ordered,
        "main_build_id": main,
        "emulator_log": str(log.resolve()),
    }


def inventory(client: Client, log: Path, output: Path):
    """Retain mapped runs and the scanned bounds without retaining empty windows."""
    metadata = identity(client, log)
    bounds = metadata["layout"]["regions"]["address_space"]
    start = address(bounds["address"])
    end = start + bounds["size"]
    with output.open("x", encoding="utf-8") as stream:
        write_record(stream, {"record": "inventory.header", "version": 1, **metadata})
        cursor = start
        while cursor < end:
            before = time.monotonic_ns()
            response = client.request("memory.regions", {"address": hex(cursor), "pages": 16384})
            after = time.monotonic_ns()
            next_cursor = address(response["end"])
            if address(response["start"]) != cursor or not cursor < next_cursor:
                raise ProtocolError("non-contiguous memory region scan")
            if response["next_address"] is None and next_cursor < end:
                raise ProtocolError("memory region scan ended before the address-space boundary")
            if (
                response["next_address"] is not None
                and address(response["next_address"]) != next_cursor
            ):
                raise ProtocolError("invalid memory region cursor")
            if response["regions"]:
                write_record(
                    stream,
                    {
                        "record": "inventory.window",
                        "before_ns": before,
                        "after_ns": after,
                        **response,
                    },
                )
            cursor = next_cursor
        write_record(stream, {"record": "inventory.footer", "start": hex(start), "end": hex(end)})


def _number(value, lower: float, upper: float) -> bool:
    return type(value) in (float, int) and lower <= value <= upper and math.isfinite(value)


def _plan(path: Path, metadata: dict) -> tuple[dict, list[tuple[int, int]]]:
    plan = document(path)
    if (
        plan.get("version") != 1
        or type(plan.get("synthetic")) is not bool
        or plan["synthetic"] != metadata["game"]["synthetic"]
        or not isinstance(plan.get("condition"), str)
        or not plan["condition"].strip()
        or not _number(plan.get("interval_ms"), 1, 60_000)
    ):
        raise ValueError(
            "plan requires version 1, matching synthetic flag, condition and interval_ms"
        )
    if not plan["synthetic"] and (
        metadata["main_build_id"] is None
        or plan.get("main_build_id") != metadata["main_build_id"]
        or plan.get("program_id") != metadata["game"]["program_id"]
    ):
        raise ValueError("plan program_id and main_build_id must match the loaded title")
    if not isinstance(plan.get("phases"), list) or not isinstance(plan.get("ranges"), list):
        raise ValueError("plan requires phases and ranges arrays")
    labels = set()
    for phase in plan["phases"]:
        if (
            not isinstance(phase, dict)
            or not isinstance(phase.get("scenario"), str)
            or phase["scenario"] not in PHASES
            or type(phase.get("samples")) is not int
            or not 3 <= phase["samples"] <= 10_000
            or not _number(phase.get("lead_in_ms", 0), 0, 60_000)
        ):
            raise ValueError("invalid discovery phase")
        labels.add(phase["scenario"])
    if not REQUIRED_PHASES <= labels:
        raise ValueError("a run requires stationary, accelerating, coasting, left and right phases")

    ranges = []
    bounds = metadata["layout"]["regions"]["address_space"]
    guest_start = address(bounds["address"])
    guest_end = guest_start + bounds["size"]
    for region in plan["ranges"]:
        if not isinstance(region, dict):
            raise ValueError("invalid discovery range")
        start, size = address(region.get("address")), region.get("size")
        if (
            type(size) is not int
            or size < 8
            or start % 8
            or size % 8
            or not guest_start <= start < start + size <= guest_end
        ):
            raise ValueError("ranges must be 8-byte aligned and inside the guest address space")
        ranges.append((start, start + size))
    ranges.sort()
    if not ranges or any(a[1] > b[0] for a, b in zip(ranges, ranges[1:])):
        raise ValueError("use at least one range and no overlapping ranges")

    chunks = []
    for start, end in ranges:
        while start < end:
            size = min(end - start, MAX_READ_BYTES - start % MAX_READ_BYTES)
            chunks.append((start, size))
            start += size
    return plan, chunks


def capture(client: Client, log: Path, plan_path: Path, output: Path):
    metadata = identity(client, log)
    plan, chunks = _plan(plan_path, metadata)
    with output.open("x", encoding="utf-8") as stream:
        write_record(
            stream,
            {
                "record": "discovery.header",
                "version": 1,
                "plan": plan,
                "start_ns": time.monotonic_ns(),
                **metadata,
            },
        )
        sequence = 0
        period = round(plan["interval_ms"] * 1_000_000)
        for phase_index, phase in enumerate(plan["phases"]):
            print(f"Phase {phase_index + 1}: {phase['scenario']}", file=sys.stderr, flush=True)
            cue = time.monotonic_ns()
            start = cue + round(phase.get("lead_in_ms", 0) * 1_000_000)
            write_record(stream, {"record": "discovery.cue", "phase": phase_index, "host_ns": cue})
            for sample in range(phase["samples"]):
                due = start + sample * period
                now = time.monotonic_ns()
                # An overrun consumes a slot. Never backfill it with a later observation.
                if now >= due + period:
                    write_record(
                        stream,
                        {
                            "record": "discovery.missed",
                            "sample": sequence,
                            "phase": phase_index,
                            "due_ns": due,
                            "host_ns": now,
                        },
                    )
                else:
                    if now < due:
                        time.sleep((due - now) / 1_000_000_000)
                    for base, size in chunks:
                        record = {
                            "record": "discovery.read",
                            "sample": sequence,
                            "phase": phase_index,
                            "address": hex(base),
                            "size": size,
                            "due_ns": due,
                            "before_ns": time.monotonic_ns(),
                        }
                        try:
                            result = client.request(
                                "memory.read", {"address": hex(base), "size": size}
                            )
                        except RemoteError as error:
                            if error.code not in {"memory_unavailable", "invalid_address"}:
                                raise
                            record["error"] = error.code
                        else:
                            if address(result.get("address")) != base or not re.fullmatch(
                                rf"[0-9a-f]{{{2 * size}}}", result.get("data_hex", "")
                            ):
                                raise ProtocolError("invalid memory read reply")
                            record["data_hex"] = result["data_hex"]
                        record["after_ns"] = time.monotonic_ns()
                        write_record(stream, record)
                sequence += 1
            stream.flush()
        write_record(stream, {"record": "discovery.footer", "samples": sequence})
