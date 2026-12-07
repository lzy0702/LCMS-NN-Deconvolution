#!/bin/bash
# batch2.sh: three workers on logs/queue2.txt, each started when one stream of batch1 has ended
# (its last job's line in logs/batch1.txt), so that at most three jobs hold or wait for a lane.
SP=$SP
D=$SP/sw086/pre014; L=$D/logs
worker() {  # worker MARKER
  for i in $(seq 1 2000); do grep -q "$1" $L/batch1.txt 2>/dev/null && break; sleep 5; done
  $D/tools/qrun.sh $L/queue2.txt $L/batch2.txt
}
worker "synth_oligo_rda_comb rc=" &
worker "synth_oligo_rda_gw5 rc=" &
worker "synth_oligo_rda_gc5 rc=" &
wait
echo "$(date -u +%T) batch2 done" >> $L/batch2.txt
