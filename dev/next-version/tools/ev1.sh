#!/bin/bash
# ev1.sh RUNKEY: dx-class/tools/evid.py (unchanged) on out/class/reports.json -> out/class/RUNKEY_evid.json
SP=$SP
LN=$SP/bench_build/lanes.sh; [ -n "$INLANE" ] && LN=
D=$SP/sw086/pre014
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 NUMEXPR_NUM_THREADS=2 NUMBA_NUM_THREADS=2 NUMBA_CACHE_DIR=$D/numba MPLCONFIGDIR=$D/numba
. $D/tools/rawpaths.sh
rk=$1
cd $D/out/class
$LN timeout 1800 nice -n 10 /home/user/LCMS-NN-Deconvolution/.venv/bin/python -B -I \
  $SP/sw086/dx-class/tools/evid.py "${RAW[$rk]}" $rk --reports $D/out/class/reports.json --out $D/out/class > $D/logs/ev_$rk.log 2>&1
echo "$(date -u +%T) ev $rk rc=$? $(tail -1 $D/logs/ev_$rk.log | cut -c1-100)"
