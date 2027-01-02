#!/usr/bin/env python3
"""Plans for the evaluation of the boost panel model (TODO item 85): writes panel-eval-v1.json beside this file.

Written and committed with the model frozen, before the session. Entry speeds, lines over the panels and one panel (P3)
differ from the runs the model was built from (`make_panel_plans.py`), whose driving helpers are reused.
"""

import json
from pathlib import Path

from make_panel_plans import (QUIET_P2, QUIET_SOUTH, REVERSE, RUN_UP, SOUTH, TO_P2, TWO, drive,
                              north, pause, plan, south, tap)

LEAD = RUN_UP[:6]  # up to (382, 1095)
# P1 nearly along +z by its left edge (which runs from (487, 1287) to (500, 1359)): a graze
GRAZE = LEAD + [[445, 1185], [480, 1258], [491, 1320], [500, 1390], [530, 1500], [560, 1620], [520, 1750], [420, 1850]]
# The first graze run crossed P1 squarely (the follower cuts inside its path), so two more runs with the line moved to
# the left by 28 and 40 units, added after the runs and before anything was scored.
def graze(left):
    return LEAD + [[x - left if 1150 < z < 1450 else x, z] for x, z in GRAZE[len(LEAD):]]


# P1 at about 60 degrees toward +x instead of 30
ANGLE = LEAD + [[425, 1190], [470, 1260], [535, 1305], [600, 1345], [650, 1420], [650, 1600], [560, 1740], [420, 1850]]
# P2 from further back than any fit run: a stop before the bend
BACK = TO_P2[:3] + [[430, 1878], [455, 1872]]
FROM_BACK = [BACK[-1], [505, 1845], [530, 1790], [530, 1730]] + TWO[1:]
# P3 in the race direction, from where the reverse ends
OVER_P3 = [[-150, 1850], [0, 1880], [140, 1935], [260, 1945], [380, 1935], [470, 1880], [530, 1780], [540, 1650]]
BACK_UP = drive("reverse", REVERSE, reverse=True, stop=True, brake_at=40, lookahead=120)

PLANS = {
    "slow": north(RUN_UP + [[514, 1310], [582, 1420], [640, 1520], [590, 1700], [420, 1850]], max_speed=3.0, seconds=40),
    "fast": north(RUN_UP + [[514, 1310], [582, 1420], [640, 1520], [590, 1700], [420, 1850]], max_speed=6.5, seconds=30),
    "graze": north(GRAZE, max_speed=4.3, seconds=34),
    "graze_left": north(graze(28), max_speed=4.3, seconds=34),
    "graze_far": north(graze(40), max_speed=4.3, seconds=34),
    "angle": north(ANGLE, max_speed=4.3, seconds=34),
    "two_back": plan(BACK_UP, pause("settle", 1.0), drive("creep", BACK, max_speed=2.5, lookahead=60, stop=True, brake_at=20),
                     pause("stopped", 1.0), drive("cross", FROM_BACK, [QUIET_P2, QUIET_SOUTH], lookahead=50, max_speed=4.0), seconds=46),
    "two_item": plan(BACK_UP, pause("settle", 1.0), drive("creep", TO_P2, max_speed=1.8, lookahead=50, stop=True, brake_at=15),
                     pause("stopped", 1.0), drive("cross", TWO, [QUIET_P2, QUIET_SOUTH], taps=tap(507, 1450, 45)), seconds=44),
    "third": plan(BACK_UP, pause("settle", 1.0), drive("cross", OVER_P3, [[275, 1945, 90]], max_speed=4.0, lookahead=70), seconds=32),
    "south": south(SOUTH, [QUIET_SOUTH]),
    "item_before": north(RUN_UP + [[514, 1310], [582, 1420], [640, 1520], [590, 1700], [420, 1850]], max_speed=4.3, seconds=34,
                         taps=tap(390, 1110, 30)),
    "item_alone": plan(drive("reverse", [[186, 60], [186, 1100]], reverse=True, stop=True, brake_at=40, lookahead=120),
                       pause("settle", 1.0), {"phase": "go", "keys": ["a"], "seconds": 1.2},
                       {"phase": "use", "keys": ["a", "q"], "seconds": 0.15}, {"phase": "cross", "keys": ["a"], "seconds": 2.6},
                       seconds=24),
}

if __name__ == "__main__":
    out = Path(__file__).with_name("panel-eval-v1.json")
    out.write_text(json.dumps(PLANS, indent=1) + "\n")
    print(out, list(PLANS))
