#!/bin/bash
# rda1.sh K EST CFG: lcmsdeconv process (the private src of pre014, its CLI) on RDa run K of 保密项目1
# (K = position in sorted file-name order of SP/waters/raw/*.mzMLb; names are never written), as the
# 0.1.3 validation's primary line ran it (sw013/eval_windows/base_windowed/scripts/run_rda_win.sh
# --bundled-window): the bundled rda_iprp_neg_oligo with only regions.rt_window set to the frozen
# window [5.0, 22.0], --alias-file, --no-report, --quiet, --model. EST: gw5 | gc5 | comb. CFG: a key of
# tools/configs.json (base = no option); its options reach the decoder through PRE014_SETS
# (process._deconv_params of the private src), never for the comb.
# Output: out/rda/EST_CFG/runK/{results.json,log.txt,method_bundled_window.yaml}
SP=$SP
LN=$SP/bench_build/lanes.sh; [ -n "$INLANE" ] && LN=   # INLANE=1: the caller (chain.sh) holds the lane
D=$SP/sw086/pre014; T=$D/tools; TREE=$D
EW=$SP/sw013/eval_windows
K=$1; EST=$2; CFG=$3
# CFG may carry a fold correlation: "A@r90" = configuration A with PRE014_FOLD_R=0.90 (item 7)
# and/or a share for the state rule: "A@s05" = A with PRE014_S1_SHARE=0.05
# or the item-8 prototypes: "A@u12" = A with PRE014_U=12 (U1 and U2), "base@u1", "base@u2"
unset PRE014_FOLD_R PRE014_S1_SHARE PRE014_U
case "$CFG" in *@r*) export PRE014_FOLD_R=0.${CFG##*@r}; CKEY=${CFG%%@*};; *@s*) export PRE014_S1_SHARE=0.${CFG##*@s}; CKEY=${CFG%%@*};; *@u*) export PRE014_U=${CFG##*@u}; CKEY=${CFG%%@*};; *) CKEY=$CFG;; esac
OUT=$D/out/rda/${EST}_${CFG}/run$K
declare -A NET=( [gw5]=$SP/recipe4/eval_gpu5/models/ladder_gw5.onnx [gc5]=$SP/recipe4/eval_gpu5/models/ladder_gc5.onnx )
RAW=$(ls $SP/waters/raw/*.mzMLb | sort | sed -n "${K}p")
[ -n "$RAW" ] || { echo "no run $K"; exit 1; }
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 NUMBA_NUM_THREADS=2 ORT_INTRA_OP_NUM_THREADS=2 MPLBACKEND=Agg
export NUMBA_CACHE_DIR=$D/numba
umask 077
mkdir -p "$OUT"
PY=/home/user/LCMS-NN-Deconvolution/.venv/bin/python
free=$(df --output=avail -k $SP | tail -1)
if [ "$free" -lt $((1536 * 1024)) ]; then echo "$(date -u +%T) under 1.5 GB free on disk: not started"; exit 9; fi
METH="$OUT/method_bundled_window.yaml"
$PY -I -B - "$TREE" "$METH" "$K" "$EW/windows.json" "$EW/windows.sha256" <<'PYEOF' || exit 3
import hashlib, json, sys, yaml
tree, out, k, wfile, wsha = sys.argv[1:6]
raw = open(wfile, "rb").read()
if hashlib.sha256(raw).hexdigest() != open(wsha).read().split()[0]:
    sys.exit("windows.json is not the frozen file")
m = yaml.safe_load(open(tree + "/src/lcmsdeconv/configs/rda_iprp_neg_oligo.yaml"))
e = json.loads(raw)["data_sets"]["rda"][f"run {int(k)}"]
m["regions"]["rt_window"] = [float(e["window"][0]), float(e["window"][1])]
yaml.safe_dump(m, open(out, "w"), sort_keys=False)
PYEOF
ARGS=()
unset PRE014_SETS
if [ "$EST" != comb ]; then
  ARGS=(--model "${NET[$EST]}")
  SETS=$($PY -I -B -c "import json,sys; print(json.dumps(json.load(open('$T/configs.json'))['$CKEY']))") || exit 4
  [ "$SETS" != "{}" ] && export PRE014_SETS="$SETS"
fi
t0=$(date +%s)
$LN nice -n 10 $PY -I -B -c "
import sys; sys.path.insert(0, '$TREE/src'); import lcmsdeconv, lcmsdeconv.cli as c
assert lcmsdeconv.__file__.startswith('$TREE/src'), lcmsdeconv.__file__
sys.argv=['lcmsdeconv']+sys.argv[1:]; sys.exit(c.main())" process "$RAW" --method "$METH" \
  --alias-file $SP/alias_private/lcmsdeconv_aliases.txt --out "$OUT" --no-report --quiet "${ARGS[@]}" > "$OUT/log.txt" 2>&1
rc=$?
rm -f "$OUT"/*.csv
echo "$(date -u +%T) rda run $K $EST $CFG rc=$rc $(( $(date +%s) - t0 )) s sets=${PRE014_SETS:-none} fold_r=${PRE014_FOLD_R:-0.8} s1_share=${PRE014_S1_SHARE:-0} u=${PRE014_U:-none}" | tee -a "$OUT/log.txt"
exit $rc
