"""Shared v1 JSON Lines framing and envelope primitives."""

import json
import math
from typing import Any, BinaryIO

VERSION = 1
MAX_LINE_BYTES = 65_536
MAX_FRAMES = 10_000
MAX_READ_BYTES = 4_096
MAX_REQUEST_ID = (1 << 53) - 1
MAX_U64 = (1 << 64) - 1
Message = dict[str, Any]


class ProtocolError(Exception):
    """The peer sent an invalid protocol message."""


class FrameTooLarge(ProtocolError):
    """A line exceeded the wire limit."""


class Disconnected(ConnectionError):
    """The connection closed before the operation finished."""


class VersionMismatch(ProtocolError):
    """The peer and client use incompatible protocol versions."""


class RemoteError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


def is_int(value: Any, minimum: int = 0, maximum: int = MAX_U64) -> bool:
    return type(value) is int and minimum <= value <= maximum


def valid_channels(value: Any) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(channel, str) and channel for channel in value)
        and len(set(value)) == len(value)
    )


def _unique_object(pairs: list[tuple[str, Any]]) -> Message:
    result: Message = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate object key")
        result[key] = value
    return result


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("nonfinite JSON number")
    return value


def decode_object(data: bytes) -> Message:
    try:
        value = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_float=_finite_float,
            parse_constant=_finite_float,
        )
    except (ValueError, RecursionError) as exc:
        raise ProtocolError("invalid UTF-8 or JSON object") from exc
    if not isinstance(value, dict):
        raise ProtocolError("JSON line must contain an object")
    return value


def read_message(stream: BinaryIO, record_to: BinaryIO | None = None) -> Message:
    line = stream.readline(MAX_LINE_BYTES + 1)
    if len(line) > MAX_LINE_BYTES:
        raise FrameTooLarge("JSON line exceeds the byte limit")
    if not line:
        raise Disconnected("peer closed the connection")
    if not line.endswith(b"\n"):
        raise Disconnected("peer closed during a JSON line")
    value = decode_object(line)
    if record_to is not None:
        record_to.write(line)
    return value


def encode(message: Message) -> bytes:
    line = (json.dumps(message, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(line) > MAX_LINE_BYTES:
        raise FrameTooLarge("JSON line exceeds the byte limit")
    return line
