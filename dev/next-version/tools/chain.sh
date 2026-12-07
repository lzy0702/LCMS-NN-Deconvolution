#!/bin/bash
# chain.sh GROUP.sh: run the commands of one group file, one after the other, while holding ONE lane
# of bench_build (the jobs inside see INLANE=1 and take no lane themselves).
# The lane is taken with a blocking flock on one lane file ($LANEFILE, default heavy.lock; lanes.sh's
# header: "`flock heavy.lock CMD` still counts as lane 1"), not with lanes.sh's 2-second polling:
# other sessions' drivers started their next job the moment the previous one ended, and a polling
# waiter never got a lane (three waiters of this directory: none in 19 min, 21:46-22:05 UTC).
# After a group the worker (qrun.sh) pauses 8 s before it queues again, so pollers get the lane.
SP=$SP
LF=${LANEFILE:-$SP/bench_build/heavy.lock}
t0=$(date +%s)
echo "$(date -u +%T) chain $(basename $1) waits for lane $(basename $LF)"
flock "$LF" env INLANE=1 bash -c 'echo "$(date -u +%T) chain $(basename $0) has a lane"; . "$0"' "$1"
echo "$(date -u +%T) chain $(basename $1) end $(( $(date +%s) - t0 ))s"
sleep 8
