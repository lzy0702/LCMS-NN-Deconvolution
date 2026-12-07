#!/bin/bash
# qrun.sh QUEUE [LOG]: a worker: takes the first line of QUEUE (under a lock) and runs it as a
# command, until the queue is empty. Start up to three workers; every command takes its own lane.
Q=$1; LOG=${2:-/dev/null}
while :; do
  cmd=$( flock "$Q.lock" bash -c 'l=$(head -1 "$0"); [ -n "$l" ] && sed -i 1d "$0"; echo "$l"' "$Q" )
  [ -n "$cmd" ] || break
  bash -c "$cmd" >> "$LOG" 2>&1
done
