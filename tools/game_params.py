#!/usr/bin/env python3
"""Read the game's parameter tables (/Common/Mush/*.bin) from a local extraction (TODO items 14, 17, 19).

Read-only, standard library. The tables are game data: they stay in the ignored decomp/ folder and
nothing here writes them into the repository. Values read from them are hypotheses for a model
until a fresh capture confirms them (AGENTS.md, Validation).

File layout (observed on 4.0.0, main build 2c336a9b...): a 4-byte magic, u32 file size, u16 section
count, u16 header size, then at 0x10 one u32 offset per section, relative to the header size. A
section starts with a 4-character tag stored reversed, a u16 row count, a u16 version and 8 zero
bytes, then its rows. Row width is the section length divided by the row count.

Usage: game_params.py sections [FILE]
       game_params.py table TAG [--int] [--file FILE]
       game_params.py combo --driver N --body N --tire N --glider N [--file FILE]
       game_params.py check [--file FILE]
FILE defaults to decomp/romfs/Mush/Performance.bin.
"""

import argparse
import json
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FILE = ROOT / "decomp/romfs/Mush/Performance.bin"
LONGITUDINAL = ROOT / "models/mk8dx-4.0.0-longitudinal.v1.json"
SECTION_HEADER = 16

# Part-point columns, as far as they are known. Columns 5-8 are equal for every driver and so are
# 9-12, which places the four speeds and the four turnings; the other names are hypotheses.
POINT_COLUMNS = [
    "weight",
    "accel",
    "on_road",
    "off_road",
    "mini_turbo?",
    "speed_land",
    "speed_water",
    "speed_air",
    "speed_antigravity",
    "turn_land",
    "turn_water",
    "turn_air",
    "turn_antigravity",
    "unknown_13",
]
# Stat table read for each point column, with the column of the table that matched a measurement.
STAT_TABLE = {"speed_land": ("PRSL", 0), "accel": ("PRAC", 1), "weight": ("PRWG", 0)}
PART_TABLES = {"driver": "PTDV", "body": "PTBD", "tire": "PTTR", "glider": "PTWG"}
# Rows assumed for the measured setup; identification is by stat-class pattern, not verified.
MARIO, STANDARD_PARTS = 0, {"body": 0, "tire": 0, "glider": 0}
BABY_MARIO_CANDIDATES = (17, 18, 19, 20)


@dataclass
class Section:
    tag: str
    rows: int
    version: int
    data: bytes

    @property
    def width(self):
        return len(self.data) // 4 // self.rows if self.rows else 0

    def row(self, index, kind="f"):
        width = self.width
        return list(struct.unpack_from(f"<{width}{kind}", self.data, index * width * 4))


def parse(blob):
    """Split a Mush file into its sections, keyed by tag in reading order."""
    count, header = struct.unpack_from("<HH", blob, 8)
    starts = [header + o for o in struct.unpack_from(f"<{count}I", blob, 0x10)]
    ends = starts[1:] + [len(blob)]
    out = {}
    for start, end in zip(starts, ends):
        tag = blob[start : start + 4][::-1].decode("ascii")
        rows, version = struct.unpack_from("<HH", blob, start + 4)
        out[tag] = Section(tag, rows, version, blob[start + SECTION_HEADER : end])
    return out


def load(path):
    path = Path(path)
    if not path.exists():
        sys.exit(
            f"{path} is missing; extract /Common/Mush first (docs/mk8dx-memory-discovery.md#game-parameter-tables-commonmush-400)"
        )
    return parse(path.read_bytes())


def points(sections, parts):
    """Sum the part points of one combination, column by column."""
    total = [0] * len(POINT_COLUMNS)
    for part, index in parts.items():
        row = sections[PART_TABLES[part]].row(index, "i")
        total = [a + b for a, b in zip(total, row)]
    return dict(zip(POINT_COLUMNS, total))


def stat(sections, name, level):
    tag, column = STAT_TABLE[name]
    table = sections[tag]
    return table.row(max(0, min(level, table.rows - 1)))[column]


def combo(sections, parts, offset):
    """Stat values for a combination with level = point sum + offset (offset -1 fits the measurements)."""
    sums = points(sections, parts)
    return {name: (sums[name], stat(sections, name, sums[name] + offset)) for name in STAT_TABLE}


def check(sections, model):
    """Compare table predictions with the measured longitudinal model for both level rules."""
    measured = model["parameters"]
    rows = []
    cases = [("mario", MARIO)] + [("baby_mario", d) for d in BABY_MARIO_CANDIDATES]
    for racer, driver in cases:
        parts = {"driver": driver, **STANDARD_PARTS}
        for offset in (0, -1):
            got = combo(sections, parts, offset)
            rows.append(
                {
                    "racer": racer,
                    "driver_row": driver,
                    "level_offset": offset,
                    "limit": (got["speed_land"][1], measured[racer]["limit_zero_coins"]),
                    "rate": (got["accel"][1], measured[racer]["rate"]),
                }
            )
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sections")
    s.add_argument("file", nargs="?", default=DEFAULT_FILE)
    t = sub.add_parser("table")
    t.add_argument("tag")
    t.add_argument("--int", action="store_true")
    t.add_argument("--file", default=DEFAULT_FILE)
    c = sub.add_parser("combo")
    c.add_argument("--file", default=DEFAULT_FILE)
    c.add_argument(
        "--offset",
        type=int,
        default=-1,
        help="level = point sum + offset (default -1, a hypothesis)",
    )
    for part in PART_TABLES:
        c.add_argument(f"--{part}", type=int, default=0)
    k = sub.add_parser("check")
    k.add_argument("--file", default=DEFAULT_FILE)
    args = ap.parse_args(argv)

    if args.cmd == "sections":
        for sec in load(args.file).values():
            print(f"{sec.tag}  rows {sec.rows:4d}  version {sec.version:3d}  width {sec.width}")
    elif args.cmd == "table":
        sec = load(args.file)[args.tag]
        for i in range(sec.rows):
            row = sec.row(i, "i" if args.int else "f")
            print(f"{i:3d} " + " ".join(f"{v:d}" if args.int else f"{v:.6g}" for v in row))
    elif args.cmd == "combo":
        sections = load(args.file)
        parts = {p: getattr(args, p) for p in PART_TABLES}
        print("points:", json.dumps(points(sections, parts)))
        for name, (total, value) in combo(sections, parts, args.offset).items():
            print(f"{name}: points {total}, level {total + args.offset}, value {value:.6g}")
    elif args.cmd == "check":
        model = json.loads(LONGITUDINAL.read_text())
        for r in check(load(args.file), model):
            lim, rate = r["limit"], r["rate"]
            ok = abs(lim[0] - lim[1]) < 1e-4 and abs(rate[0] - rate[1]) < 1e-6
            print(
                f"{r['racer']:10s} driver row {r['driver_row']:2d} offset {r['level_offset']:+d}: "
                f"limit {lim[0]:.4f} (model {lim[1]}), rate {rate[0]:.5f} (model {rate[1]})"
                f"  {'match' if ok else 'no match'}"
            )


if __name__ == "__main__":
    main()
