#!/bin/bash
# p1.sh RUNKEY LABEL EST [prun.py options...]: one prun.py job on one public run through a lane
# (bench_build/lanes.sh), nice 10, 2 threads, 1.5 GB disk check. EST: comb, gw5, gc5.
# Output: $OUTDIR (default out/pub)/RUNKEY_LABEL.json; log: logs/pub_RUNKEY_LABEL.log.
SP=$SP
LN=$SP/bench_build/lanes.sh; [ -n "$INLANE" ] && LN=   # INLANE=1: the caller (chain.sh) holds the lane
D=$SP/sw086/pre014; T=$D/tools; O=${OUTDIR:-$D/out/pub}; L=$D/logs
M=$SP/sw086/measure/out
PY=/home/user/LCMS-NN-Deconvolution/.venv/bin/python
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 NUMEXPR_NUM_THREADS=2 NUMBA_NUM_THREADS=2
export NUMBA_CACHE_DIR=$D/numba
. $T/rawpaths.sh
declare -A NET=( [gw5]=$SP/recipe4/eval_gpu5/models/ladder_gw5.onnx [gc5]=$SP/recipe4/eval_gpu5/models/ladder_gc5.onnx [comb]=comb )
rk=$1; label=$2; est=$3; shift 3
[ -n "${RAW[$rk]}" ] || { echo "unknown run $rk"; exit 2; }
[ -n "${NET[$est]}" ] && est=${NET[$est]}
mkdir -p $O $L
free=$(df --output=avail -k $SP | tail -1)
if [ "$free" -lt $((1536 * 1024)) ]; then echo "$(date -u +%T) under 1.5 GB free on disk: not started"; exit 9; fi
t0=$(date +%s)
$LN timeout ${TMO:-5400} nice -n 10 $PY -B -I $T/prun.py "${RAW[$rk]}" \
    --est "$est" --label "$label" --targets "${TGT[$rk]}" --out $O --threads 2 --comb-ref $M/${rk}_comb.json "$@" \
    >> $L/pub_${rk}_${label}.log 2>&1
rc=$?
echo "$(date -u +%T) ${rk}_${label} rc=$rc $(( $(date +%s) - t0 ))s: $(tail -1 $L/pub_${rk}_${label}.log | cut -c1-300)"
exit $rc
