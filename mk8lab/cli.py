"""Command-line entry point for emulator telemetry experiments."""

import argparse
import json
import sys
from pathlib import Path

from . import candidates, discovery
from .client import Client
from .fake import FakeEmulatorServer
from .protocol import (
    MAX_FRAMES,
    VERSION,
    ProtocolError,
    RemoteError,
    decode_object,
    encode,
    is_int,
    valid_channels,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mk8lab")
    parser.add_argument("--socket", type=Path, help="Unix socket path for live commands")
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="serve a synthetic emulator fixture")
    serve.add_argument("--drop-frame", action="append", type=int, default=[], metavar="INDEX")
    commands.add_parser("info", help="query the endpoint build and capabilities")
    commands.add_parser("status", help="query the game profile and build")
    read = commands.add_parser("read", help="read a byte range from the endpoint")
    read.add_argument("address")
    read.add_argument("size", type=int)
    regions = commands.add_parser("regions", help="report the endpoint's guest memory mappings")
    regions.add_argument("address", nargs="?")
    subscribe = commands.add_parser("subscribe", help="print a finite telemetry stream")
    subscribe.add_argument("frames", type=int)
    subscribe.add_argument("channels", nargs="+")
    capture = commands.add_parser("capture", help="record a telemetry experiment to a new file")
    capture.add_argument("experiment", type=Path)
    capture.add_argument("output", type=Path)
    inventory = commands.add_parser("discover-inventory", help="record launch and mapping metadata")
    inventory.add_argument("log", type=Path, help="startup log from this Suyu launch")
    inventory.add_argument("output", type=Path)
    scan = commands.add_parser("discover-capture", help="record phased read-only memory sweeps")
    scan.add_argument("log", type=Path, help="startup log from this Suyu launch")
    scan.add_argument("plan", type=Path)
    scan.add_argument("output", type=Path)
    analysis = commands.add_parser("discover-analyze", help="rank hypotheses from memory captures")
    analysis.add_argument("output", type=Path)
    analysis.add_argument("captures", type=Path, nargs="+")
    analysis.add_argument(
        "--reference", type=Path, action="append", help="one per capture, in order"
    )
    analysis.add_argument("--limit", type=int, default=30, help="ranked hits per hypothesis")
    analysis.add_argument("--epsilon", type=float, default=0.0001, help="value change threshold")
    analysis.add_argument("--max-abs", type=float, default=1_000_000, help="plausibility ceiling")
    analysis.add_argument("--reference-tolerance-ms", type=float, default=10)
    analysis.add_argument("--min-coverage", type=float, default=0.6)
    return parser


def _capture(client: Client, experiment: Path, output: Path):
    definition = decode_object(experiment.read_bytes())
    if (
        set(definition) != {"version", "name", "profile", "frames", "channels"}
        or not is_int(definition["version"], VERSION, VERSION)
        or not is_int(definition["frames"], 1, MAX_FRAMES)
        or not isinstance(definition["name"], str)
        or not definition["name"]
        or not isinstance(definition["profile"], str)
        or not definition["profile"]
        or not valid_channels(definition["channels"])
    ):
        raise ValueError("invalid v1 experiment definition")

    system = client.request("system.info")
    game = client.request("game.status")
    if game.get("profile_id") != definition["profile"]:
        raise ValueError("experiment profile does not match the endpoint's game profile")
    with output.open("xb") as stream:
        started = client.request("capture.start")
        capture_id = started.get("capture_id")
        if not is_int(capture_id, 1) or started != {
            "capture_id": capture_id,
            "state": "active",
            "emitted": 0,
            "dropped": 0,
        }:
            raise ProtocolError("invalid capture start response")
        stream.write(
            encode(
                {
                    "capture_format": VERSION,
                    "record": "capture.header",
                    "experiment": definition,
                    "system": system,
                    "game": game,
                    "capture": started,
                }
            )
        )
        for event in client.subscribe(
            definition["frames"], definition["channels"], record_to=stream
        ):
            pass
        stopped = client.request("capture.stop")
        if stopped != {
            "capture_id": capture_id,
            "state": "stopped",
            "emitted": event["emitted"],
            "dropped": event["dropped"],
        }:
            raise ProtocolError("capture totals do not match the telemetry stream")
        stream.write(
            encode({"capture_format": VERSION, "record": "capture.footer", "capture": stopped})
        )
    print(json.dumps(stopped))


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "discover-analyze":
            candidates.analyze(
                args.captures,
                args.reference,
                args.output,
                args.limit,
                args.epsilon,
                args.max_abs,
                args.reference_tolerance_ms,
                args.min_coverage,
            )
            return 0
        if args.socket is None:
            parser.error("--socket is required for live commands")
        if args.command == "serve":
            if any(not 0 <= index < MAX_FRAMES for index in args.drop_frame):
                parser.error("--drop-frame must be in 0..9999")
            with FakeEmulatorServer(args.socket, set(args.drop_frame)) as server:
                server.serve_forever()
            return 0
        with Client(args.socket) as client:
            if args.command == "info":
                print(json.dumps(client.request("system.info")))
            elif args.command == "status":
                print(json.dumps(client.request("game.status")))
            elif args.command == "read":
                print(
                    json.dumps(
                        client.request("memory.read", {"address": args.address, "size": args.size})
                    )
                )
            elif args.command == "regions":
                params = {} if args.address is None else {"address": args.address}
                print(json.dumps(client.request("memory.regions", params)))
            elif args.command == "subscribe":
                for event in client.subscribe(args.frames, args.channels):
                    print(json.dumps(event))
            elif args.command == "capture":
                _capture(client, args.experiment, args.output)
            elif args.command == "discover-inventory":
                discovery.inventory(client, args.log, args.output)
            elif args.command == "discover-capture":
                discovery.capture(client, args.log, args.plan, args.output)
    except KeyboardInterrupt:
        return 130
    except (OSError, ProtocolError, RemoteError, ValueError) as exc:
        print(f"mk8lab: {exc}", file=sys.stderr)
        return 1
    return 0
