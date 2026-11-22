"""Validate the actual Suyu CLI bridge with the lab's original AArch64 fixture."""

import argparse
import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from mk8lab.client import Client
from mk8lab.discovery import capture as discover_capture
from mk8lab.protocol import RemoteError, encode, read_message

HERE = Path(__file__).resolve().parent
PROFILE = json.loads((HERE / "smoke-profile.v1.json").read_text())
CHANNELS = ["guest_time_ns", "guest_ticks", "host_monotonic_ns"]


def read_at(client: Client, entry: int, offset: int, size: int) -> bytes:
    result = client.request("memory.read", {"address": hex(entry + offset), "size": size})
    return bytes.fromhex(result["data_hex"])


def expect_error(client: Client, method: str, params: dict, code: str):
    try:
        client.request(method, params)
    except RemoteError as error:
        assert error.code == code, error
    else:
        raise AssertionError(f"{method} should have returned {code}")


def verify_framing(socket_path: Path):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(5)
        sock.connect(str(socket_path))
        with sock.makefile("rb") as stream:
            sock.sendall(b'{"id":1,"id":2}\n')
            assert read_message(stream)["error"]["code"] == "invalid_message"
            request = {"id": 2, "version": 2, "method": "system.info", "params": {}}
            sock.sendall(encode(request))
            error = read_message(stream)
            assert error["id"] == 2 and error["error"]["code"] == "version_mismatch"
            request.update(id=3, version=1)
            sock.sendall(encode(request))
            assert read_message(stream)["result"]["implementation"] == "suyu-mk8lab"
            sock.sendall(b" " * 65_536 + b"\n")
            assert read_message(stream)["error"]["code"] == "frame_too_large"
            try:
                assert stream.read() == b""
            except ConnectionResetError:
                # Linux can reset a socket when it closes with unread input.
                pass


def verify(socket_path: Path, output: Path) -> dict:
    assert stat.S_IMODE(socket_path.stat().st_mode) == 0o600
    verify_framing(socket_path)
    with Client(socket_path) as client:
        info = client.request("system.info")
        game = client.request("game.status")
        for key in ("synthetic", "game", "game_version", "game_build_id"):
            assert game[key] == PROFILE[key], game
        assert game["profile_id"] == PROFILE["id"]
        assert {"memory.layout", "memory.regions", "memory.read", "telemetry.subscribe"} <= set(
            info["capabilities"]
        )
        layout = client.request("memory.layout")
        assert layout["architecture"] == "aarch64"
        assert layout["pointer_bits"] == 64 and layout["byte_order"] == "little"
        assert layout["module_bases"] == []
        regions = client.request("memory.regions")
        assert regions["entry_address"] == layout["entry_address"]
        entry = int(regions["entry_address"], 16)
        following = client.request("memory.regions", {"address": regions["next_address"]})
        assert following["start"] == regions["end"]
        assert following["entry_address"] == regions["entry_address"]
        wider = client.request("memory.regions", {"address": regions["start"], "pages": 512})
        assert wider["start"] == regions["start"]
        assert int(wider["end"], 16) > int(regions["end"], 16)
        expect_error(client, "memory.regions", {"pages": 512}, "invalid_params")
        marker = PROFILE["entry_relative"]["marker"]
        counter = PROFILE["entry_relative"]["counter"]
        expected = bytes.fromhex(marker["hex"])
        assert read_at(client, entry, marker["offset"], len(expected)) == expected
        assert read_at(client, entry, marker["offset"] - 2, len(expected) + 2) == b"\0\0" + expected
        for field in (marker, counter):
            address = entry + field["offset"]
            assert any(
                region["kind"] == "ordinary"
                and int(region["address"], 16)
                <= address
                < int(region["address"], 16) + region["size"]
                for region in regions["regions"]
            )
        expect_error(
            client, "memory.read", {"address": "0xffffffffffffffff", "size": 2}, "invalid_address"
        )
        expect_error(client, "memory.read", {"address": "0x0", "size": 4}, "invalid_address")
        expect_error(client, "memory.read", {"address": hex(entry), "size": 4097}, "invalid_params")
        expect_error(client, "memory.write", {}, "method_not_found")

        def read_counter():
            data = read_at(client, entry, counter["offset"], counter["size"])
            return int.from_bytes(data, counter["byte_order"])

        start = read_counter()
        subprocess.run(
            [
                sys.executable,
                "-m",
                "mk8lab",
                "--socket",
                str(socket_path),
                "capture",
                str(HERE / "smoke-experiment.v1.json"),
                str(output / "ordinary.ndjson"),
            ],
            check=True,
        )
        ordinary = [
            json.loads(line) for line in (output / "ordinary.ndjson").read_text().splitlines()
        ]
        samples = [
            record["sample"] for record in ordinary if record.get("event") == "telemetry.sample"
        ]
        assert len(samples) == 12
        assert ordinary[-1]["capture"]["dropped"] == 0
        assert all(sample["values"]["unavailable_signal"] is None for sample in samples)
        assert (
            len({sample["values"]["host_monotonic_ns"] - sample["time_ns"] for sample in samples})
            == 1
        )
        for previous, sample in zip(samples, samples[1:]):
            assert all(
                sample["values"][channel] > previous["values"][channel] for channel in CHANNELS
            )
        normal_progress = read_counter() - start
        assert normal_progress > 0

        idle_before = read_counter()
        idle_start = time.monotonic()
        time.sleep(1)
        idle_elapsed = time.monotonic() - idle_start
        idle_delta = read_counter() - idle_before
        assert idle_delta > 0

        with Client(socket_path) as slow, (output / "backpressure.ndjson").open("xb") as transcript:
            events = slow.subscribe(220, [*CHANNELS, "unknown_" + "x" * 4096], record_to=transcript)
            first = next(events)["sample"]["frame"]
            before = read_counter()
            # Fill the socket and overrun the 64-slot ring while another client keeps reading.
            pressure_start = time.monotonic()
            time.sleep(2.6)
            pressure_elapsed = time.monotonic() - pressure_start
            after = read_counter()
            assert after > before, (before, after)
            rest = list(events)
            assert rest[-1]["dropped"] > 0, rest[-1]
            assert any(
                event["sample"]["frame"] != first + index
                for index, event in enumerate(rest[:-1], start=1)
            )
        plan = output / "discovery-plan.v1.json"
        with plan.open("x") as stream:
            json.dump(
                {
                    "version": 1,
                    "synthetic": True,
                    "condition": "AArch64 fixture counter, exercising capture scheduling",
                    "interval_ms": 40,
                    "ranges": [
                        {"address": hex(entry + counter["offset"]), "size": counter["size"]}
                    ],
                    "phases": [
                        {"scenario": scenario, "samples": 4}
                        for scenario in ("stationary", "accelerating", "coasting", "left", "right")
                    ],
                },
                stream,
            )
        raw_sweeps = output / "discovery.ndjson"
        discover_capture(client, output / "emulator.log", plan, raw_sweeps)
        observations = [json.loads(line) for line in raw_sweeps.read_text().splitlines()]
        assert observations[0]["game"]["synthetic"]
        assert observations[-1] == {"record": "discovery.footer", "samples": 20}
        reads = [record for record in observations if "data_hex" in record]
        counts = [
            int.from_bytes(bytes.fromhex(record["data_hex"]), counter["byte_order"])
            for record in reads
        ]
        assert len(counts) >= 15 and counts[-1] > counts[0], counts
    return {
        "emulator_build": info["build"],
        "synthetic": game["synthetic"],
        "ordinary": {"emitted": len(samples), "dropped": 0, "counter_delta": normal_progress},
        "discovery_fixture_reads": len(reads),
        "counter_updates_per_host_second_idle": round(idle_delta / idle_elapsed),
        "backpressure": {
            **rest[-1],
            "counter_delta_during_unread_interval": after - before,
            "counter_updates_per_host_second": round((after - before) / pressure_elapsed),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("emulator", type=Path)
    parser.add_argument("guest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="mk8suyu-", dir="/tmp") as directory:
        temp = Path(directory)
        socket_path = temp / "lab.sock"
        config = temp / "config.ini"
        config.write_text("[Renderer]\nbackend=2\nbackend\\default=false\n")
        env = {
            **os.environ,
            "XDG_DATA_HOME": str(temp / "data"),
            "XDG_CONFIG_HOME": str(temp / "config"),
            "XDG_CACHE_HOME": str(temp / "cache"),
            "SDL_VIDEODRIVER": "dummy",
            "SDL_AUDIODRIVER": "dummy",
            "MK8LAB_SOCKET": str(socket_path),
            "MK8LAB_SYNTHETIC": "1",
        }
        with (args.output / "emulator.log").open("xb") as log:
            emulator = subprocess.Popen(
                [str(args.emulator.resolve()), "-c", str(config), str(args.guest.resolve())],
                cwd=temp,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            active = None
            try:
                deadline = time.monotonic() + 20
                while not socket_path.exists():
                    if emulator.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError(
                            f"bridge did not start; see {args.output / 'emulator.log'}"
                        )
                    time.sleep(0.02)
                result = verify(socket_path, args.output)
                active = Client(socket_path)
                unfinished_stream = active.subscribe(10_000, CHANNELS)
                next(unfinished_stream)
            finally:
                if emulator.poll() is None:
                    emulator.terminate()
                try:
                    emulator.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    emulator.kill()
                    emulator.wait()
                    raise
                finally:
                    if active is not None:
                        active.close()
        assert emulator.returncode == 0, emulator.returncode
        assert not socket_path.exists()
        result["socket_removed"] = True
    (args.output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
