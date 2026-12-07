#!/bin/bash
# batch3.sh: three workers on logs/queue3.txt (chains: one lane held per group of jobs); the third
# starts when the job still running from batch1 (HNC gw5) has ended, so at most three of this
# directory's jobs hold or wait for a lane.
SP=$SP
D=$SP/sw086/pre014; L=$D/logs
$D/tools/qrun.sh $L/queue3.txt $L/batch3.txt &
$D/tools/qrun.sh $L/queue3.txt $L/batch3.txt &
( for i in $(seq 1 1000); do grep -q "HNC_gw5 rc=" $L/batch1.txt 2>/dev/null && break; sleep 5; done
  $D/tools/qrun.sh $L/queue3.txt $L/batch3.txt ) &
wait
echo "$(date -u +%T) batch3 done" >> $L/batch3.txt
