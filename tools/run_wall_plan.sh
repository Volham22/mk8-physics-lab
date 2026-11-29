#!/bin/sh
# One wall plan of tools/plans/wall-v1.json: read-only captures (per-update steering, guest, the 2 KB kart block, video), then the plan.
# Usage: run_wall_plan.sh RUN LABEL COMMAND_NUMBER   (from the repository root; the kart object block is 0x216372CE00 in the Stadium launches so far)
set -e
RUN=$1; LABEL=$2; N=$3; PLANS=${PLANS:-tools/plans/wall-v1.json}; export PLANS
SECONDS_PLAN=$(python3 -c "import json;print(sum(p['seconds'] for p in json.load(open('$PLANS'))['$LABEL']))")
CAP=$(python3 -c "print($SECONDS_PLAN+4)")
FRAMES=$(python3 -c "print(int(($SECONDS_PLAN+4)*60))")
PYTHONPATH=. nohup python3 tools/steering_capture.py "$RUN" "$RUN/profile.json" "$LABEL" --seconds "$CAP" >/dev/null 2>&1 &
PYTHONPATH=. nohup python3 tools/guest_capture.py "$RUN" "$LABEL" --frames "$FRAMES" >/dev/null 2>&1 &
PYTHONPATH=. nohup python3 tools/block_capture.py "$RUN" "$LABEL" --base 0x216372CE00 --size 2048 --seconds "$CAP" >/dev/null 2>&1 &
nohup python3 tools/screen_video.py "$RUN" "$LABEL" --seconds "$CAP" >/dev/null 2>&1 &
sleep 1.5
python3 - <<PY
import json
plan = json.load(open("$PLANS"))["$LABEL"]
json.dump([{"phases": plan, "label": "$LABEL"}, "screen"], open("$RUN/commands/$N.json", "w"))
PY
until [ -e "$RUN/commands/$N.done" ]; do sleep 1; done
sleep 4
