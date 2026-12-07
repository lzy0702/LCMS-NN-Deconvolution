#!/bin/bash
# ps1.sh PRESET LABEL EST [psynth.py options...]: one psynth.py job through a lane, nice 10, 2 threads.
# Output out/synth/synth_PRESET_LABEL.json; log logs/synth_PRESET_LABEL.log
SP=$SP
LN=$SP/bench_build/lanes.sh; [ -n "$INLANE" ] && LN=   # INLANE=1: the caller (chain.sh) holds the lane
D=$SP/sw086/pre014; T=$D/tools; O=${OUTDIR:-$D/out/synth}; L=$D/logs
PY=/home/user/LCMS-NN-Deconvolution/.venv/bin/python
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 NUMEXPR_NUM_THREADS=2 NUMBA_NUM_THREADS=2
export NUMBA_CACHE_DIR=$D/numba
declare -A NET=( [gw5]=$SP/recipe4/eval_gpu5/models/ladder_gw5.onnx [gc5]=$SP/recipe4/eval_gpu5/models/ladder_gc5.onnx [comb]=comb )
preset=$1; label=$2; est=$3; shift 3
[ -n "${NET[$est]}" ] && est=${NET[$est]}
mkdir -p $O $L
free=$(df --output=avail -k $SP | tail -1)
if [ "$free" -lt $((1536 * 1024)) ]; then echo "$(date -u +%T) under 1.5 GB free on disk: not started"; exit 9; fi
t0=$(date +%s)
cd $T
$LN timeout ${TMO:-5400} nice -n 10 $PY -B -I $T/psynth.py --preset $preset \
    --est "$est" --label "$label" --out $O --threads 2 --configs $T/configs.json "$@" >> $L/synth_${preset}_${label}.log 2>&1
rc=$?
echo "$(date -u +%T) synth_${preset}_${label} rc=$rc $(( $(date +%s) - t0 ))s: $(tail -1 $L/synth_${preset}_${label}.log | cut -c1-200)"
exit $rc
