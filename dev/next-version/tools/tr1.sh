#!/bin/bash
# tr1.sh K EST CFG MASS...: tools/rtrace.py through a lane, nice 10, 2 threads; log logs/trace_runK_EST_CFG.log
SP=$SP
D=$SP/sw086/pre014
LN=$SP/bench_build/lanes.sh; [ -n "$INLANE" ] && LN=
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 NUMBA_NUM_THREADS=2 ORT_INTRA_OP_NUM_THREADS=2 NUMBA_CACHE_DIR=$D/numba
K=$1; EST=$2; CFG=$3; shift 3
$LN timeout 1800 nice -n 10 /home/user/LCMS-NN-Deconvolution/.venv/bin/python -I -B $D/tools/rtrace.py $K $EST $CFG --mass "$@" --rt 12.5 15.5 > $D/logs/trace_run${K}_${EST}_${CFG}.log 2>&1
rc=$?; echo "$(date -u +%T) trace run $K $EST $CFG rc=$rc"
