#!/bin/bash
# rawev1.sh K: tools/rawev.py through a lane, nice 10; log logs/rawev_runK.log
SP=$SP
D=$SP/sw086/pre014
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 NUMBA_NUM_THREADS=2 NUMBA_CACHE_DIR=$D/numba
$SP/bench_build/lanes.sh timeout 900 nice -n 10 /home/user/LCMS-NN-Deconvolution/.venv/bin/python -I -B $D/tools/rawev.py $1 > $D/logs/rawev_run$1.log 2>&1
rc=$?; echo "$(date -u +%T) rawev run $1 rc=$rc"
