#!/bin/bash
# batch4.sh: three workers on logs/queue4.txt, one per lane file (see chain.sh).
SP=$SP
D=$SP/sw086/pre014; L=$D/logs; B=$SP/bench_build
for f in heavy heavy2 heavy3; do LANEFILE=$B/$f.lock $D/tools/qrun.sh $L/queue4.txt $L/batch4.txt & done
wait
echo "$(date -u +%T) batch4 done" >> $L/batch4.txt
