"""Synthetic emulator fixture. Memory reads are restricted to packaged bytes."""

import itertools
import json
import os
import re
import socketserver
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from .protocol import (
    MAX_FRAMES,
    MAX_READ_BYTES,
    MAX_REQUEST_ID,
    VERSION,
    Disconnected,
    FrameTooLarge,
    Message,
    ProtocolError,
    encode,
    is_int,
    read_message,
    valid_channels,
)

FAKE_BUILD = "mk8lab-fake/0.1.0"
CAPABILITIES = [
    "system.info",
    "game.status",
    "memory.read",
    "telemetry.subscribe",
    "capture.start",
    "capture.status",
    "capture.stop",
]


class RequestError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class Capture:
    capture_id: int
    emitted: int = 0
    dropped: int = 0

    def summary(self, active: bool) -> Message:
        return {
            "capture_id": self.capture_id,
            "state": "active" if active else "stopped",
            "emitted": self.emitted,
            "dropped": self.dropped,
        }


class FakeEmulatorServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path: str | Path, drop_frames: set[int] | None = None):
        self.drop_frames = frozenset(drop_frames or ())
        self.profile = json.loads(
            files("mk8lab").joinpath("profiles/synthetic-v1.json").read_text(encoding="utf-8")
        )
        self.base = int(self.profile["memory"]["base"], 16)
        self.memory = bytes.fromhex(self.profile["memory"]["hex"])
        self.socket_identity = None
        super().__init__(os.fspath(path), FakeEmulatorHandler)

    def server_bind(self):
        super().server_bind()
        path = Path(self.server_address)
        stat = path.lstat()
        self.socket_identity = (stat.st_dev, stat.st_ino)
        path.chmod(0o600)

    def server_close(self):
        super().server_close()
        if self.socket_identity is None:
            return
        path = Path(self.server_address)
        try:
            stat = path.lstat()
            if (stat.st_dev, stat.st_ino) == self.socket_identity:
                path.unlink()
        except FileNotFoundError:
            pass


class FakeEmulatorHandler(socketserver.StreamRequestHandler):
    server: FakeEmulatorServer

    def handle(self):
        self.capture: Capture | None = None
        self.capture_ids = itertools.count(1)
        self.next_frame = 0
        try:
            self._serve_requests()
        except (Disconnected, ConnectionError):
            return

    def _serve_requests(self):
        while True:
            try:
                request = read_message(self.rfile)
            except FrameTooLarge:
                self._error(None, "invalid_message", "line is too long")
                return
            except ProtocolError as exc:
                self._error(None, "invalid_message", str(exc))
                continue

            request_id = request.get("id")
            if not is_int(request_id, 1, MAX_REQUEST_ID):
                self._error(None, "invalid_request", "invalid request id")
                continue
            try:
                self._dispatch(request_id, request)
            except RequestError as exc:
                self._error(request_id, exc.code, str(exc))

    def _send(self, **message):
        self.wfile.write(encode({"version": VERSION, **message}))

    def _error(self, request_id: int | None, code: str, message: str):
        self._send(id=request_id, error={"code": code, "message": message})

    def _dispatch(self, request_id: int, request: Message):
        if type(request.get("version")) is not int:
            raise RequestError("invalid_request", "version must be an integer")
        if request["version"] != VERSION:
            raise RequestError("version_mismatch", "supported protocol version is 1")
        if set(request) != {"version", "id", "method", "params"}:
            raise RequestError("invalid_request", "invalid request fields")
        method, params = request["method"], request["params"]
        if not isinstance(method, str) or not isinstance(params, dict):
            raise RequestError("invalid_request", "method and params have invalid types")
        if method not in CAPABILITIES:
            raise RequestError("method_not_found", "unknown method")
        if method == "telemetry.subscribe":
            self._subscribe(request_id, params)
            return
        if method == "memory.read":
            result = self._read_memory(params)
        else:
            if params:
                raise RequestError("invalid_params", "method expects empty params")
            result = self._execute(method)
        self._send(id=request_id, result=result)

    def _execute(self, method: str) -> Message:
        if method == "system.info":
            return {
                "implementation": "fake",
                "build": FAKE_BUILD,
                "capabilities": CAPABILITIES,
                "settings": {"drop_frames": sorted(self.server.drop_frames)},
            }
        if method == "game.status":
            profile = self.server.profile
            return {
                "state": "running",
                "synthetic": True,
                "game": profile["game"],
                "game_version": profile["game_version"],
                "game_build_id": profile["game_build_id"],
                "profile_id": profile["id"],
                "profile_version": profile["version"],
                "channels": list(profile["channel_offsets"]),
            }
        if method == "capture.status":
            return self.capture.summary(active=True) if self.capture else {"state": "idle"}
        if method == "capture.start":
            if self.capture:
                raise RequestError("capture_active", "a capture is already active")
            self.capture = Capture(next(self.capture_ids))
            return self.capture.summary(active=True)
        if self.capture is None:
            raise RequestError("capture_not_active", "no capture is active")
        result = self.capture.summary(active=False)
        self.capture = None
        return result

    def _read_memory(self, params: Message) -> Message:
        if set(params) != {"address", "size"} or not is_int(params.get("size"), 1, MAX_READ_BYTES):
            raise RequestError("invalid_params", "expected address and size in 1..4096")
        address = params["address"]
        if not isinstance(address, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,16}", address):
            raise RequestError("invalid_address", "address must be a hexadecimal u64 string")
        offset = int(address, 16) - self.server.base
        end = offset + params["size"]
        if offset < 0 or end > len(self.server.memory):
            raise RequestError("invalid_address", "range is outside synthetic memory")
        return {
            "address": f"0x{int(address, 16):016x}",
            "data_hex": self.server.memory[offset:end].hex(),
        }

    def _subscribe(self, request_id: int, params: Message):
        if (
            set(params) != {"frames", "channels"}
            or not is_int(params.get("frames"), 1, MAX_FRAMES)
            or not valid_channels(params.get("channels"))
        ):
            raise RequestError("invalid_params", "expected frames in 1..10000 and unique channels")
        offsets = self.server.profile["channel_offsets"]
        if any(channel not in offsets for channel in params["channels"]):
            raise RequestError("invalid_params", "unknown telemetry channel")
        first, frames = self.next_frame, params["frames"]
        self.next_frame += frames
        self._send(id=request_id, result={"first_frame": first, "frames": frames})
        values = {
            channel: self.server.memory[offsets[channel]] if offsets[channel] is not None else None
            for channel in params["channels"]
        }
        period = self.server.profile["frame_period_ns"]
        emitted = 0
        for index in range(frames):
            if index in self.server.drop_frames:
                continue
            frame = first + index
            sample = {"frame": frame, "time_ns": frame * period, "values": values}
            self._send(id=request_id, event="telemetry.sample", sample=sample)
            emitted += 1
        dropped = frames - emitted
        if self.capture:
            self.capture.emitted += emitted
            self.capture.dropped += dropped
        self._send(id=request_id, event="telemetry.end", emitted=emitted, dropped=dropped)
