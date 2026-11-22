"""Command-line entry point for emulator telemetry experiments."""

import argparse
import json
import sys
from pathlib import Path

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
    parser.add_argument("--socket", type=Path, required=True, help="Unix socket path")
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
    except KeyboardInterrupt:
        return 130
    except (OSError, ProtocolError, RemoteError, ValueError) as exc:
        print(f"mk8lab: {exc}", file=sys.stderr)
        return 1
    return 0
