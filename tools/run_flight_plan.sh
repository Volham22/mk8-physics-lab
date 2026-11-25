#!/bin/sh
# Start the read-only captures for one plan of tools/plans/flight-v1.json, then queue the plan.
# Usage: [PLANS=tools/plans/flight-v2.json] run_flight_plan.sh RUN LABEL COMMAND_NUMBER   (run from the repository root)
set -e
RUN=$1; LABEL=$2; N=$3; PLANS=${PLANS:-tools/plans/flight-v1.json}; export PLANS
SECONDS_PLAN=$(python3 -c "import json,sys;print(sum(p['seconds'] for p in json.load(open('$PLANS'))['$LABEL']))")
CAP=$(python3 -c "print($SECONDS_PLAN+4)")
FRAMES=$(python3 -c "print(int(($SECONDS_PLAN+4)*60))")
PYTHONPATH=. nohup python3 tools/steering_capture.py "$RUN" "$RUN/profile.json" "$LABEL" --seconds "$CAP" >/dev/null 2>&1 &
PYTHONPATH=. nohup python3 tools/guest_capture.py "$RUN" "$LABEL" --frames "$FRAMES" >/dev/null 2>&1 &
sleep 1.2
python3 - <<PY
import json
plan = json.load(open("$PLANS"))["$LABEL"]
json.dump([{"phases": plan, "label": "$LABEL"}, "screen"], open("$RUN/commands/$N.json", "w"))
PY
until [ -e "$RUN/commands/$N.done" ]; do sleep 1; done
sleep 4
