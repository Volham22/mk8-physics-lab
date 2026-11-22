import io
import json
import socket
import socketserver
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path

from jsonschema import Draft202012Validator

from mk8lab.client import Client
from mk8lab.fake import FakeEmulatorServer
from mk8lab.protocol import (
    MAX_LINE_BYTES,
    Disconnected,
    ProtocolError,
    RemoteError,
    VersionMismatch,
    encode,
    read_message,
)

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "experiments/synthetic-baseline.v1.json"
GAPS = ROOT / "experiments/synthetic-gaps.v1.json"


def schema_validator(name):
    schema = json.loads((ROOT / "schemas" / f"{name}.v1.schema.json").read_bytes())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


@contextmanager
def serve(server):
    with server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()


def request(method, params=None, *, request_id=1, version=1):
    return {
        "version": version,
        "id": request_id,
        "method": method,
        "params": {} if params is None else params,
    }


class SocketTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory(prefix="mk8lab-"))
        self.path = Path(directory) / "emulator.sock"

    @contextmanager
    def peer(self, *replies):
        class ScriptedPeer(socketserver.StreamRequestHandler):
            def handle(self):
                read_message(self.rfile)
                for reply in replies:
                    self.wfile.write(reply)

        with serve(socketserver.UnixStreamServer(str(self.path), ScriptedPeer)):
            yield Client(self.path)

    def raw_socket(self):
        connection = self.enterContext(socket.socket(socket.AF_UNIX))
        connection.settimeout(2)
        connection.connect(str(self.path))
        return connection, self.enterContext(connection.makefile("rb"))

    def test_valid_wire_transcript_and_synthetic_memory(self):
        validator = schema_validator("protocol")
        with serve(FakeEmulatorServer(self.path)):
            connection, incoming = self.raw_socket()
            commands = [
                (request("system.info"), 1),
                (request("game.status"), 1),
                (request("memory.read", {"address": "0x100D", "size": 3}), 1),
                (request("capture.status"), 1),
                (request("capture.start"), 1),
                (request("telemetry.subscribe", {"frames": 2, "channels": ["test_signal"]}), 4),
                (request("capture.stop"), 1),
            ]
            results = []
            for outgoing, replies in commands:
                validator.validate(outgoing)
                connection.sendall(encode(outgoing))
                response = [read_message(incoming) for _ in range(replies)]
                for message in response:
                    validator.validate(message)
                results.append(response[0]["result"])
            self.assertEqual(results[0]["implementation"], "fake")
            self.assertEqual(results[1]["profile_id"], "synthetic-v1")
            self.assertEqual(results[2], {"address": "0x000000000000100d", "data_hex": "0d0e0f"})
            self.assertEqual(
                results[-1], {"capture_id": 1, "state": "stopped", "emitted": 2, "dropped": 0}
            )

    def test_invalid_and_unmapped_addresses(self):
        with serve(FakeEmulatorServer(self.path)), Client(self.path) as client:
            for address, size in [
                ("0xfff", 1),
                ("0x100f", 2),
                ("0x1010", 1),
                ("0xffffffffffffffff", 2),
                ("0x10000000000000000", 1),
                ("1000", 1),
                (4096, 1),
            ]:
                with self.subTest(address=address, size=size):
                    with self.assertRaises(RemoteError) as error:
                        client.request("memory.read", {"address": address, "size": size})
                    self.assertEqual(error.exception.code, "invalid_address")
            for size in (0, 4097, True):
                with self.assertRaises(RemoteError) as error:
                    client.request("memory.read", {"address": "0x1000", "size": size})
                self.assertEqual(error.exception.code, "invalid_params")
            self.assertEqual(client.request("system.info")["implementation"], "fake")

    def test_malformed_lines_are_rejected_and_framing_recovers(self):
        validator = schema_validator("protocol")
        with serve(FakeEmulatorServer(self.path)):
            connection, incoming = self.raw_socket()
            lines = [
                b"{\n",
                b"[]\n",
                b"\xff\n",
                b'{"id":1,"id":2}\n',
                b'{"value":NaN}\n',
                b'{"value":1e999}\n',
            ]
            connection.sendall(b"".join(lines) + encode(request("system.info", request_id=2)))
            for _ in lines:
                error = read_message(incoming)
                validator.validate(error)
                self.assertIsNone(error["id"])
                self.assertEqual(error["error"]["code"], "invalid_message")
            self.assertEqual(read_message(incoming)["id"], 2)

    def test_oversized_line_terminates_connection(self):
        with serve(FakeEmulatorServer(self.path)):
            connection, incoming = self.raw_socket()
            connection.sendall(b" " * MAX_LINE_BYTES + b"\n")
            self.assertEqual(read_message(incoming)["error"]["code"], "invalid_message")
            with self.assertRaises(Disconnected):
                read_message(incoming)

    def test_request_version_mismatch(self):
        with serve(FakeEmulatorServer(self.path)):
            connection, incoming = self.raw_socket()
            connection.sendall(encode(request("system.info", version=2)))
            response = read_message(incoming)
            self.assertEqual(response["version"], 1)
            self.assertEqual(response["id"], 1)
            self.assertEqual(response["error"]["code"], "version_mismatch")

    def test_client_rejects_incompatible_response_version(self):
        for response in [
            {"version": 2, "id": 1, "result": {}},
            {"version": 1, "id": 1, "error": {"code": "version_mismatch", "message": "upgrade"}},
        ]:
            with tempfile.TemporaryDirectory(prefix="mk8lab-") as directory:
                self.path = Path(directory) / "peer.sock"
                with self.peer(encode(response)) as client, client:
                    with self.assertRaises(VersionMismatch):
                        client.request("system.info")

    def test_client_rejects_malformed_response(self):
        with self.peer(b'{"version":true,"id":1,"result":{}}\n') as client, client:
            with self.assertRaises(ProtocolError):
                client.request("system.info")

    def test_disconnect_mid_message(self):
        with self.peer(b'{"version":1') as client, client:
            with self.assertRaises(Disconnected):
                client.request("system.info")

    def test_disconnect_mid_stream(self):
        ack = encode({"version": 1, "id": 1, "result": {"first_frame": 0, "frames": 2}})
        with self.peer(ack) as client, client:
            with self.assertRaises(Disconnected):
                list(client.subscribe(2, ["test_signal"]))

    def test_client_rejects_inconsistent_drop_totals(self):
        ack = encode({"version": 1, "id": 1, "result": {"first_frame": 0, "frames": 2}})
        end = encode({"version": 1, "id": 1, "event": "telemetry.end", "emitted": 0, "dropped": 1})
        with self.peer(ack, end) as client, client:
            with self.assertRaisesRegex(ProtocolError, "totals"):
                list(client.subscribe(2, ["test_signal"]))

    def test_dropped_frames_and_null_values(self):
        with serve(FakeEmulatorServer(self.path, {0, 2, 4})), Client(self.path) as client:
            events = list(client.subscribe(5, ["test_signal", "unavailable_signal"]))
            self.assertEqual([event["sample"]["frame"] for event in events[:-1]], [1, 3])
            self.assertEqual(
                events[0]["sample"]["values"], {"test_signal": 0, "unavailable_signal": None}
            )
            self.assertEqual((events[-1]["emitted"], events[-1]["dropped"]), (2, 3))
            self.assertEqual(list(client.subscribe(1, ["test_signal"]))[-1]["dropped"], 1)
            self.assertEqual(list(client.subscribe(2, ["test_signal"]))[0]["sample"]["frame"], 7)

    def test_records_original_wire_bytes(self):
        ack = b'{ "version":1,"id":1,"result":{"first_frame":4,"frames":1}}\n'
        sample = (
            b'{"version":1,"id":1,"event":"telemetry.sample","sample":'
            b'{"frame":4,"time_ns":4,"values":{"test_signal":0.000e+0}}}\n'
        )
        end = b'{"version":1,"id":1,"event":"telemetry.end","emitted":1,"dropped":0}\n'
        with self.peer(ack, sample, end) as client, client:
            output = io.BytesIO()
            list(client.subscribe(1, ["test_signal"], record_to=output))
            self.assertEqual(output.getvalue(), ack + sample + end)

    def test_capture_is_connection_local_and_can_restart(self):
        with (
            serve(FakeEmulatorServer(self.path)),
            Client(self.path) as first,
            Client(self.path) as second,
        ):
            self.assertEqual(first.request("capture.start")["capture_id"], 1)
            self.assertEqual(second.request("capture.status"), {"state": "idle"})
            with self.assertRaises(RemoteError) as error:
                first.request("capture.start")
            self.assertEqual(error.exception.code, "capture_active")
            list(first.subscribe(2, ["test_signal"]))
            self.assertEqual(first.request("capture.status")["emitted"], 2)
            self.assertEqual(first.request("capture.stop")["state"], "stopped")
            with self.assertRaises(RemoteError) as error:
                first.request("capture.stop")
            self.assertEqual(error.exception.code, "capture_not_active")
            self.assertEqual(first.request("capture.start")["capture_id"], 2)

    def test_does_not_replace_existing_socket_path(self):
        self.path.write_text("original", encoding="utf-8")
        with self.assertRaises(OSError):
            FakeEmulatorServer(self.path)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "original")

    def test_cli_capture_and_no_overwrite(self):
        def cli(experiment, path):
            return subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "mk8lab",
                    "--socket",
                    str(self.path),
                    "capture",
                    str(experiment),
                    str(path),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=5,
            )

        output = self.path.with_name("capture.ndjson")
        with serve(FakeEmulatorServer(self.path, {0, 3, 7})):
            self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
            completed = cli(GAPS, output)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            raw = output.read_bytes()
            header, ack, *samples, end, footer = map(json.loads, raw.splitlines())
            self.assertEqual(header["system"]["settings"]["drop_frames"], [0, 3, 7])
            self.assertEqual(header["game"]["game_build_id"], "synthetic-memory-v1")
            self.assertEqual(ack["result"], {"first_frame": 0, "frames": 8})
            self.assertEqual([item["sample"]["frame"] for item in samples], [1, 2, 4, 5, 6])
            self.assertEqual(end["dropped"], 3)
            self.assertEqual(footer["capture"], json.loads(completed.stdout))
            self.assertEqual(cli(BASELINE, output).returncode, 1)
            self.assertEqual(output.read_bytes(), raw)
        self.assertFalse(self.path.exists())


class ExperimentTests(unittest.TestCase):
    def test_examples_match_experiment_schema(self):
        validator = schema_validator("experiment")
        for definition in (BASELINE, GAPS):
            validator.validate(json.loads(definition.read_bytes()))
