#!/bin/sh
# A stand-in for a person's planner: reads again and again whether the account's unattended starts are held, as its
# listing says without porelod, and writes each answer, with the time, to a log outside the person's home, so a purge
# that removes the home keeps what was seen. 75 is a standing hold, 2 none, 1 a listing that could not be read.
log=/var/lib/porelo-starts-probe/$(id -un).log
while :; do
    code=$(porelo task list --json 2>/dev/null | python3 -I -c '
import json, sys
held = json.load(sys.stdin).get("startsHeld")
print(1 if not isinstance(held, list) else 75 if held else 2)
' 2>/dev/null) || code=1
    echo "$(date +%s.%N) ${code:-1}" >>"$log"
    sleep 0.5
done
