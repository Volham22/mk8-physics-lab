"""Parameter-table reader on a synthetic file only: no game data and no reference measurements."""

import importlib.util
import struct
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"


def load_tool(name):
    sys.path.insert(0, str(TOOLS))
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


gp = load_tool("game_params")


def section(tag, rows, values, kind):
    body = struct.pack(f"<{len(values)}{kind}", *values)
    return tag[::-1].encode() + struct.pack("<HH", rows, 1) + bytes(8) + body


def mush(sections):
    header = 0x10 + 4 * len(sections)
    offsets, blob = [], b""
    for sec in sections:
        offsets.append(len(blob))
        blob += sec
    head = b"SYNT" + struct.pack("<IHH", header + len(blob), len(sections), header) + bytes(4)
    return head + struct.pack(f"<{len(sections)}I", *offsets) + blob


def synthetic():
    levels = 21
    speed = [v for i in range(levels) for v in (1.0 + 0.1 * i, 2.0 + 0.1 * i)]
    accel = [v for i in range(levels) for v in (0.5, 0.001 * i)]
    weight = [v for i in range(levels) for v in (float(i), 0.0, 0.0)]
    width = len(gp.POINT_COLUMNS)
    parts = []
    for tag in ("PTDV", "PTBD", "PTTR", "PTWG"):
        rows = [[0] * width, [1] * width]
        parts.append(section(tag, 2, [v for r in rows for v in r], "i"))
    return mush(
        [
            section("PRWG", levels, weight, "f"),
            section("PRAC", levels, accel, "f"),
            section("PRSL", levels, speed, "f"),
        ]
        + parts
    )


class GameParamsTest(unittest.TestCase):
    def test_parse_sections(self):
        sections = gp.parse(synthetic())
        self.assertEqual(list(sections), ["PRWG", "PRAC", "PRSL", "PTDV", "PTBD", "PTTR", "PTWG"])
        self.assertEqual(sections["PRSL"].width, 2)
        self.assertEqual(sections["PTDV"].row(1, "i"), [1] * len(gp.POINT_COLUMNS))

    def test_combo_sums_points_and_applies_offset(self):
        sections = gp.parse(synthetic())
        parts = {"driver": 1, "body": 1, "tire": 1, "glider": 0}
        self.assertEqual(gp.points(sections, parts)["speed_land"], 3)
        got = gp.combo(sections, parts, -1)
        self.assertEqual(got["speed_land"][0], 3)
        self.assertAlmostEqual(got["speed_land"][1], 1.2, places=6)
        self.assertAlmostEqual(got["accel"][1], 0.002, places=6)
        self.assertEqual(got["weight"][1], 2.0)

    def test_level_is_clamped_to_table(self):
        sections = gp.parse(synthetic())
        self.assertAlmostEqual(gp.stat(sections, "speed_land", -3), 1.0, places=6)
        self.assertAlmostEqual(gp.stat(sections, "speed_land", 99), 3.0, places=6)


if __name__ == "__main__":
    unittest.main()
