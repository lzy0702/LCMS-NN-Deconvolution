#!/bin/bash
# batch1.sh: three streams of jobs (each job takes a lane through lanes.sh): the public runs
# (items 1 and 5) and the synthetic presets (items 2 and 5).
SP=$SP
T=$SP/sw086/pre014/tools; L=$SP/sw086/pre014/logs
C=$T/configs.json
s1() {
  for rk in RGA HNC RNC; do $T/p1.sh $rk gw5 gw5 --configs $C; done
  for ps in oligo_orbitrap oligo_iprp oligo_iprp_centroid oligo_rda; do $T/ps1.sh $ps gw5 gw5; done
}
s2() {
  for rk in HGA RGA HNC RNC; do $T/p1.sh $rk gc5 gc5 --configs $C; done
  for ps in oligo_orbitrap oligo_iprp oligo_iprp_centroid oligo_rda; do $T/ps1.sh $ps gc5 gc5; done
}
s3() {
  for rk in HGA RGA HNC RNC; do $T/p1.sh $rk comb comb --configs $C --only base,A; done
  for ps in oligo_orbitrap oligo_iprp oligo_iprp_centroid oligo_rda; do $T/ps1.sh $ps comb comb --only base,A; done
}
echo "$(date -u +%T) batch1 start"
s1 >> $L/batch1.txt 2>&1 &
s2 >> $L/batch1.txt 2>&1 &
s3 >> $L/batch1.txt 2>&1 &
wait
echo "$(date -u +%T) batch1 done" >> $L/batch1.txt
