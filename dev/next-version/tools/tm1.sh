#!/bin/bash
# tm1.sh EST RUNKEY [RUNKEY...]: item 6 timing, alone. Takes ALL three lanes of bench_build
# (blocking flock on heavy.lock, heavy2.lock, heavy3.lock in that order, so no other lane job runs
# while it measures), then runs ptime.py once per run key, one after the other, nice 10, 2 threads.
# Load averages before and after each measurement go to the log (logs/time_EST.log).
SP=$SP
D=$SP/sw086/pre014; T=$D/tools; L=$D/logs; B=$SP/bench_build
PY=/home/user/LCMS-NN-Deconvolution/.venv/bin/python
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 NUMEXPR_NUM_THREADS=2 NUMBA_NUM_THREADS=2
export NUMBA_CACHE_DIR=$D/numba
. $T/rawpaths.sh
declare -A NET=( [gw5]=$SP/recipe4/eval_gpu5/models/ladder_gw5.onnx [gc5]=$SP/recipe4/eval_gpu5/models/ladder_gc5.onnx )
est=$1; shift
log=$L/time_${est}.log
mkdir -p $D/out/time
free=$(df --output=avail -k $SP | tail -1)
if [ "$free" -lt $((1536 * 1024)) ]; then echo "under 1.5 GB free: not started" >> $log; exit 9; fi
echo "$(date -u +%T) waiting for the three lanes" >> $log
exec 7>>$B/heavy.lock 8>>$B/heavy2.lock 9>>$B/heavy3.lock
flock 7; flock 8; flock 9
echo "$(date -u +%T) all three lanes held; load $(cut -d' ' -f1-4 /proc/loadavg)" >> $log
sleep 15
for rk in "$@"; do
  echo "$(date -u +%T) $rk $est start; load $(cut -d' ' -f1-4 /proc/loadavg)" >> $log
  timeout ${TMO:-3000} nice -n 10 $PY -I -B $T/ptime.py "${RAW[$rk]}" --est ${NET[$est]} --label $est \
      --out $D/out/time --reps ${REPS:-3} --threads 2 >> $log 2>&1
  echo "$(date -u +%T) $rk $est rc=$?; load $(cut -d' ' -f1-4 /proc/loadavg)" >> $log
done
