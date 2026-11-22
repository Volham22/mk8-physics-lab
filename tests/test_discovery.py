"""Synthetic discovery data tests, with no game offsets or reference measurements."""

import json
import struct
import tempfile
import unittest
from pathlib import Path

from mk8lab import candidates
from mk8lab.discovery import identity, write_record
from mk8lab.protocol import ProtocolError

SCENARIOS = {
    "stationary": (0, 3, 1, 0),
    "accelerating": (1, 4, 1, 1),
    "cruise": (4, 8, 1, 4),
    "coasting": (3, 12, 1, -1),
    "left": (2, 15, 2, -2),
    "right": (2, 18, -2, 2),
}


def fixture(path: Path, base: int, session: str, start: int, *, missing: bool = False):
    phases = [{"scenario": name, "samples": 4} for name in SCENARIOS]
    metadata = {
        "main_build_id": None,
        "system": {"build": "fixture"},
        "game": {"synthetic": True},
        "layout": {"session": session},
        "modules": [
            {"name": "fixture", "base": hex(base), "end": hex(base + 32), "build_id": "fixture"}
        ],
    }
    with path.open("x") as stream:
        write_record(
            stream,
            {
                "record": "discovery.header",
                "version": 1,
                "start_ns": start,
                **metadata,
                "plan": {"condition": "synthetic fixture", "interval_ms": 20, "phases": phases},
            },
        )
        reference = []
        for phase, (name, values) in enumerate(SCENARIOS.items()):
            speed, position, heading, velocity = values
            for step in range(4):
                sample = phase * 4 + step
                due = start + sample * 20_000_000
                if name == "accelerating":
                    speed += 1
                    velocity += 1
                if name == "coasting":
                    speed -= 1
                    velocity += 0.5
                if name in ("left", "right"):
                    heading += -1 if name == "left" else 1
                if name != "stationary":
                    position += 1
                row = {
                    "record": "discovery.read",
                    "sample": sample,
                    "phase": phase,
                    "due_ns": due,
                    "before_ns": due + 50,
                    "after_ns": due + 150,
                    "address": hex(base),
                    "size": 32,
                }
                if missing and name == "accelerating" and step == 2:
                    row["error"] = "memory_unavailable"
                elif missing and name == "accelerating" and step == 0:
                    row["after_ns"] = due + 21_000_000
                    row["data_hex"] = bytes(32).hex()
                else:
                    row["data_hex"] = struct.pack(
                        "<5fId",
                        speed,
                        18.5,
                        position,
                        heading,
                        velocity,
                        0x7FC00000,
                        0.0,
                    ).hex()
                write_record(stream, row)
                reference.append([due + 100, speed])
        write_record(stream, {"record": "discovery.footer", "samples": 24})
    ref_path = path.with_suffix(".json")
    with ref_path.open("x") as stream:
        write_record(
            stream,
            {"forward_speed": {"source": "synthetic independent fixture", "points": reference}},
        )
    return ref_path


class DiscoveryTests(unittest.TestCase):
    def test_temporal_scoring_and_module_relative_repeats(self):
        with tempfile.TemporaryDirectory() as root:
            paths = [Path(root) / name for name in ("a.ndjson", "b.ndjson", "c.ndjson")]
            refs = [
                fixture(paths[0], 0x1000, "one", 1),
                fixture(paths[1], 0x3000, "two", 5),
                fixture(paths[2], 0x5000, "three", 7, missing=True),
            ]
            output = Path(root) / "report.json"
            candidates.analyze(paths, refs, output, 30, 0.0001, 1_000_000, 10, 0.6)
            report = json.loads(output.read_text())
            self.assertTrue(report["synthetic"])
            self.assertEqual(report["verified_fields"], [])
            for field, offset in zip(candidates.FIELDS, range(0, 20, 4), strict=True):
                hits = report["unresolved_candidates"][field]["ranked"]
                hit = next(
                    h for h in hits if h["location"]["offset"] == hex(offset) and h["type"] == "f32"
                )
                self.assertEqual(hit["repeat_runs"], 2)
                self.assertEqual(
                    [x["address"] for x in hit["observations"]],
                    [hex(0x1000 + offset), hex(0x3000 + offset)],
                )
                if field == "forward_speed":
                    self.assertAlmostEqual(hit["observations"][0]["correlation"], 1)
            with self.assertRaises(FileExistsError):
                candidates.analyze(paths, refs, output, 30, 0.0001, 1_000_000, 10, 0.6)

    def test_session_marker_guards_loader_metadata(self):
        class Endpoint:
            def request(self, method):
                if method == "memory.layout":
                    return {
                        "session": "test",
                        "byte_order": "little",
                        "module_bases": [{"name": "main", "base": "0x1000"}],
                    }
                if method == "game.status":
                    return {"synthetic": True, "game_build_id": "sdk"}
                return {}

        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "emulator.log"
            build_id = "9" * 64
            record = f"mk8lab NSO name=main base=0x1000 end=0x2000 build_id={build_id}\n"
            path.write_text(record + "mk8lab session=previous\n")
            with self.assertRaises(ValueError):
                identity(Endpoint(), path)
            path.write_text(record + "mk8lab session=test\n")
            self.assertEqual(identity(Endpoint(), path)["main_build_id"], build_id)

    def test_truncated_capture_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "a.ndjson"
            fixture(path, 0x1000, "one", 1)
            path.write_bytes(path.read_bytes().rsplit(b"\n", 2)[0] + b"\n")
            with self.assertRaisesRegex((ValueError, ProtocolError), "incomplete"):
                candidates.analyze([path], [], Path(root) / "out.json", 10, 0.01, 100, 10, 0.6)
