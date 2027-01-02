#!/usr/bin/env python3
"""Plans for the controlled boost panel runs (TODO item 82): writes panel-v1.json beside this file.

The runs drive the follow phases of `tools/steering_plan.py`: the stick is neutral and the throttle down around the
panel. Points are x, z in native units; the panels are those of `tools/panel_map.py`.

North approach (one panel, and with a Mushroom): U-turn near the grid, then a long run-up to P1 toward +z (against the
race direction; the code tests only the surface code). South approach (two panels, and the fall after the boost on the
long straight): reverse into the near bend, drive over the panels in the race direction and back toward the grid.

Coins of the course (object 1018 of course_muunt) near the routes, x and z: (75, 1756), (310, 1504), (427, 1826),
(563, 1489), (509, 1162). The runs must finish with none. A ledge at z about 975 for x above 420 is a drop going -z.
"""

import json
import math
from pathlib import Path

# North: U-turn, then the run-up, left of the raised block (its face runs from (362, 1015) to (420, 1125), a wall
# from this side), and P1 crossed on its left end, heading 30 degrees toward +x.
TURN = [[186, 60], [186, -220], [115, -330], [95, -445], [150, -540], [250, -550], [320, -470], [325, -350], [300, -220]]
RUN_UP = [[300, -220], [285, 200], [310, 600], [324, 850], [340, 985], [382, 1095], [432, 1175]]
NORTH = RUN_UP + [[514, 1310], [582, 1420], [640, 1520], [590, 1700], [420, 1850]]
TO_REST = RUN_UP + [[464, 1229]]
FROM_REST = [TO_REST[-1]] + NORTH[len(RUN_UP):]
# The same with a Mushroom pressed early: the kart turns little at boost speed, so the line is wider round the
# corner of the block and turns earlier.
EARLY = RUN_UP[:3] + [[315, 850], [325, 985], [385, 1100], [455, 1185], [540, 1310], [615, 1420], [660, 1540], [600, 1720], [420, 1850]]
QUIET_P1 = [475, 1270, 130]  # neutral from about 12 updates before the first contact at full speed
PAST_COIN = [560, 1420, 125]  # neutral on past the coin at (563, 1489), which is to the left of the kart

# South: P1 crossed on its left part, heading 12 degrees toward -x, between the coins and the ledge.
CROSS = (498, 1311)
REVERSE = [[186, 60], [186, 1300], [180, 1600], [150, 1750], [60, 1840], [-150, 1850]]


def arc(degrees):
    """A point of the south approach: radius 400, heading 0 (toward -z) at 90 degrees, 12 more toward -x at 102."""
    a = math.radians(degrees)
    end = math.radians(102)
    return [round(CROSS[0] + 400 * (math.sin(a) - math.sin(end))), round(CROSS[1] + 400 * (math.cos(a) - math.cos(end)))]


SOUTH_EXIT = [[480, 1243], [445, 1181], [400, 1124], [350, 1040], [310, 930], [260, 700], [220, 350], [190, -200]]
SOUTH = [[-150, 1840], [20, 1830]] + [arc(d) for d in (15, 30, 45, 60, 75, 90)] + [list(CROSS)] + SOUTH_EXIT
QUIET_SOUTH = [505, 1360, 85]
# South, two panels: creep round the bend to a stop short of P2, already heading down the road, then over P2 and P1.
# C (427, 1826) is passed below, between it and P3 behind.
TO_P2 = [[-150, 1850], [150, 1848], [330, 1855], [430, 1878], [500, 1858], [530, 1810], [530, 1765]]
TWO = [TO_P2[-1], [528, 1675], [515, 1520], [507, 1400], [500, 1311]] + SOUTH_EXIT
# A Mushroom alone on the same road as the fall after the south panels, passing left of P2 and P1
CONTROL = [[-150, 1850], [100, 1850], [280, 1790], [380, 1680], [425, 1550], [440, 1350], [440, 1200]] + SOUTH_EXIT[2:]
QUIET_P2 = [522, 1672, 70]

def drive(name, path, quiet=(), **options):
    return {"phase": name, "follow": {"path": path, "quiet": list(quiet), "max_seconds": 30, **options}}


def pause(name, seconds):
    return {"phase": name, "keys": [], "seconds": seconds}


def plan(*phases, seconds):
    return {"capture_seconds": seconds, "phases": [*phases, pause("coast", 0.5)]}


def north(path, quiet=(QUIET_P1, PAST_COIN), seconds=30, **options):
    return plan(drive("turn", TURN, max_speed=2.5, lookahead=60), drive("cross", path, quiet, lookahead=120, **options),
                seconds=seconds)


def tap(x, z, within=25, **more):
    return [{"key": "q", "near": [x, z], "within": within, **more}]


def south(path, quiet, **options):
    return plan(drive("reverse", REVERSE, reverse=True, stop=True, brake_at=40, lookahead=120), pause("settle", 1.0),
                drive("cross", path, quiet, max_speed=5.0, **options), seconds=32)


PLANS = {
    # one panel from (near) rest, at a medium speed and near the speed limit
    "rest": plan(drive("turn", TURN, max_speed=2.5, lookahead=60),
                 drive("creep", TO_REST, max_speed=3.0, stop=True, brake_at=30), pause("stopped", 1.5),
                 drive("cross", FROM_REST, [QUIET_P1, PAST_COIN]), seconds=38),
    "medium": north(NORTH, max_speed=5.0, seconds=32),
    # a Mushroom at the start of the run-up: it is over long before the panel, and the kart arrives near the limit
    "limit": north(NORTH, taps=tap(300, -200, 40)),
    # a second panel before the first boost ends
    "two": plan(drive("reverse", REVERSE, reverse=True, stop=True, brake_at=40, lookahead=120), pause("settle", 1.0),
                drive("creep", TO_P2, max_speed=1.8, lookahead=50, stop=True, brake_at=15), pause("stopped", 1.0),
                drive("cross", TWO, [QUIET_P2, QUIET_SOUTH]), seconds=44),
    # a Mushroom just before the panel (the Mushroom should end last), earlier (the panel should end last),
    # and during the panel boost
    "mushroom_late": north(NORTH, max_speed=5.0, seconds=32, taps=tap(420, 1175, 30)),
    "mushroom_early": plan(drive("turn", TURN, max_speed=2.5, lookahead=60),
                           drive("cross", EARLY, [[505, 1270, 110], [590, 1420, 100]], lookahead=200, max_speed=5.0,
                                 taps=tap(318, 930, 30)), seconds=32),
    "mushroom_after": north(NORTH, max_speed=5.0, seconds=32, taps=tap(500, 1310, 35, delay_s=0.4)),
    "control": plan(drive("reverse", REVERSE, reverse=True, stop=True, brake_at=40, lookahead=120), pause("settle", 1.0),
                    drive("cross", CONTROL, taps=tap(425, 1550, 70)), seconds=32),
    # the fall with a neutral stick, on flat road: after a panel (entered from near rest on P2, so that it ends before the
    # drop) and after a Mushroom alone on the start straight
    "panel_fall": plan(drive("reverse", REVERSE, reverse=True, stop=True, brake_at=40, lookahead=120), pause("settle", 1.0),
                       drive("creep", TO_P2, max_speed=1.8, lookahead=50, stop=True, brake_at=15), pause("stopped", 1.0),
                       {"phase": "cross", "keys": ["a"], "seconds": 2.5}, seconds=44),
    "mushroom_fall": plan(drive("reverse", [[186, 60], [186, 900]], reverse=True, stop=True, brake_at=40, lookahead=120),
                          pause("settle", 1.0), {"phase": "go", "keys": ["a"], "seconds": 0.5},
                          {"phase": "use", "keys": ["a", "q"], "seconds": 0.15},
                          {"phase": "cross", "keys": ["a"], "seconds": 2.5}, seconds=20),
    # the race direction, for the fall on the long straight
    "south": south(SOUTH, [QUIET_SOUTH]),
}

if __name__ == "__main__":
    out = Path(__file__).with_name("panel-v1.json")
    out.write_text(json.dumps(PLANS, indent=1) + "\n")
    print(out, list(PLANS))
