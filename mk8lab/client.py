"""Synchronous single-connection client for the v1 emulator protocol."""

import itertools
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

from .protocol import (
    MAX_FRAMES,
    MAX_REQUEST_ID,
    MAX_U64,
    VERSION,
    Disconnected,
    Message,
    ProtocolError,
    RemoteError,
    VersionMismatch,
    encode,
    is_int,
    read_message,
    valid_channels,
)


class Client:
    def __init__(self, path: str | Path, timeout: float = 5):
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self._socket.settimeout(timeout)
            self._socket.connect(str(path))
            self._stream = self._socket.makefile("rb")
        except BaseException:
            self._socket.close()
            raise
        self._ids = itertools.count(1)
        self._streaming = False
        self._closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        if not self._closed:
            self._closed = True
            self._stream.close()
            self._socket.close()

    def _request(
        self, method: str, params: Message, record_to: BinaryIO | None = None
    ) -> tuple[int, Message]:
        if self._closed:
            raise Disconnected("client is closed")
        request_id = next(self._ids)
        if request_id > MAX_REQUEST_ID:
            raise ProtocolError("request identifiers exhausted")
        self._socket.sendall(
            encode({"version": VERSION, "id": request_id, "method": method, "params": params})
        )
        response = self._receive(request_id, record_to)
        if set(response) == {"version", "id", "error"}:
            error = response["error"]
            if (
                not isinstance(error, dict)
                or set(error) != {"code", "message"}
                or not all(isinstance(value, str) for value in error.values())
            ):
                raise ProtocolError("invalid error response")
            if error["code"] == "version_mismatch":
                raise VersionMismatch(error["message"])
            raise RemoteError(error["code"], error["message"])
        if set(response) != {"version", "id", "result"} or not isinstance(response["result"], dict):
            raise ProtocolError("invalid success response")
        return request_id, response["result"]

    def _receive(self, request_id: int, record_to: BinaryIO | None = None) -> Message:
        response = read_message(self._stream, record_to)
        if type(response.get("version")) is not int:
            raise ProtocolError("response has no integer protocol version")
        if response["version"] != VERSION:
            raise VersionMismatch(f"peer speaks version {response['version']}, expected {VERSION}")
        if not is_int(response.get("id"), 1, MAX_REQUEST_ID) or response["id"] != request_id:
            raise ProtocolError("unexpected response id")
        return response

    def request(self, method: str, params: Message | None = None) -> Message:
        if method == "telemetry.subscribe":
            raise ValueError("use Client.subscribe for a telemetry stream")
        if self._streaming:
            raise ProtocolError("finish the current subscription before sending another request")
        try:
            return self._request(method, {} if params is None else params)[1]
        except (OSError, ProtocolError):
            self.close()
            raise

    def subscribe(
        self, frames: int, channels: list[str], *, record_to: BinaryIO | None = None
    ) -> Iterator[Message]:
        """Yield sample events followed by the end event, checking the frame range."""
        if self._streaming:
            raise ProtocolError("a subscription is already in progress")
        if not is_int(frames, 1, MAX_FRAMES) or not valid_channels(channels):
            raise ValueError("expected frames in 1..10000 and unique channels")
        channels = list(channels)
        requested_channels = set(channels)
        self._streaming = True
        try:
            request_id, result = self._request(
                "telemetry.subscribe", {"frames": frames, "channels": channels}, record_to
            )
            first = result.get("first_frame")
            if (
                set(result) != {"first_frame", "frames"}
                or not is_int(first, 0, MAX_U64 - frames + 1)
                or not is_int(result["frames"], frames, frames)
            ):
                raise ProtocolError("invalid subscription acknowledgement")
            emitted = 0
            previous = first - 1
            previous_time = -1
            while True:
                response = self._receive(request_id, record_to)
                if response.get("event") == "telemetry.end":
                    self._validate_end(response, emitted, frames)
                    break
                previous, previous_time = self._validate_sample(
                    response, previous, previous_time, first + frames, requested_channels
                )
                emitted += 1
                yield response
        except RemoteError:
            raise
        except BaseException:
            self.close()
            raise
        finally:
            self._streaming = False
        yield response

    @staticmethod
    def _validate_end(response: Message, emitted: int, frames: int):
        if (
            set(response) != {"version", "id", "event", "emitted", "dropped"}
            or not is_int(response["emitted"], emitted, emitted)
            or not is_int(response["dropped"], frames - emitted, frames - emitted)
        ):
            raise ProtocolError("telemetry totals do not match the advertised frame range")

    @staticmethod
    def _validate_sample(
        response: Message, previous: int, previous_time: int, end: int, channels: set[str]
    ) -> tuple[int, int]:
        if response.get("event") != "telemetry.sample" or set(response) != {
            "version",
            "id",
            "event",
            "sample",
        }:
            raise ProtocolError("unexpected telemetry event")
        sample = response["sample"]
        if (
            not isinstance(sample, dict)
            or set(sample) != {"frame", "time_ns", "values"}
            or not is_int(sample["frame"], previous + 1, end - 1)
            or not is_int(sample["time_ns"], previous_time + 1)
            or not isinstance(sample["values"], dict)
            or set(sample["values"]) != channels
            or any(
                value is not None
                and type(value) is not float
                and not is_int(value, -MAX_U64, MAX_U64)
                for value in sample["values"].values()
            )
        ):
            raise ProtocolError("invalid telemetry sample")
        return sample["frame"], sample["time_ns"]
