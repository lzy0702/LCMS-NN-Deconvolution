#!/bin/bash
# cap1.sh real|lone: the capacity tools of recipe4/eval_gpu5/tools through tools/caprun.py (private
# src, rule estimators), one lane, nice 10, 2 threads.
#   real: real_env.py on the four public runs -> out/cap/real_env.json
#   lone: blindspot.py (lone envelopes 4512.8, 1884.5, 3206.4, 6011.5 Da) -> out/cap/blindspot.md
SP=$SP
LN=$SP/bench_build/lanes.sh; [ -n "$INLANE" ] && LN=   # INLANE=1: the caller (chain.sh) holds the lane
D=$SP/sw086/pre014; T=$D/tools; O=$D/out/cap; L=$D/logs; CT=$SP/recipe4/eval_gpu5/tools
PY=/home/user/LCMS-NN-Deconvolution/.venv/bin/python
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 NUMEXPR_NUM_THREADS=2 NUMBA_NUM_THREADS=2
export NUMBA_CACHE_DIR=$D/numba
. $T/rawpaths.sh
GW5=$SP/recipe4/eval_gpu5/models/ladder_gw5.onnx; GC5=$SP/recipe4/eval_gpu5/models/ladder_gc5.onnx
MODELS=(--model "iso reader=iso::$GW5" --model "GW5=$GW5" --model "GW5 A=A::$GW5" --model "GW5 h=h::$GW5"
        --model "GC5=$GC5" --model "GC5 A=A::$GC5" --model "GC5 h=h::$GC5")
mkdir -p $O $L
t0=$(date +%s)
case $1 in
  real) $LN timeout 5400 nice -n 10 $PY -I -B $T/caprun.py $CT/real_env.py --threads 2 "${MODELS[@]}" \
          --out $O/real_env.json "${RAW[RNC]}" "${RAW[HNC]}" "${RAW[RGA]}" "${RAW[HGA]}" > $L/cap_real.log 2>&1;;
  lone) (cd $L && $LN timeout 5400 nice -n 10 $PY -I -B $T/caprun.py $CT/blindspot.py \
          --mass 4512.8 1884.5 3206.4 6011.5 "${MODELS[@]}" > $O/blindspot.md 2> $L/cap_lone.log);;
esac
echo "$(date -u +%T) cap $1 rc=$? $(( $(date +%s) - t0 ))s"
