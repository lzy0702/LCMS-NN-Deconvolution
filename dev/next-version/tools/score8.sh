#!/bin/bash
# score8.sh: item 8, step 2 scoring of the five lines with U (out/rda/EST_CFG@u123): rdascore, rdarows, rows lost or
# gained against base and against A (rowdiff), reports added or gone against the same configuration without U (udiff)
D=$SP/sw086/pre014
PY=/home/user/LCMS-NN-Deconvolution/.venv/bin/python; cd $D
for x in "comb base" "gw5 base" "gw5 A" "gc5 base" "gc5 A"; do set -- $x
  n="$1_$2@u123"
  [ "$(ls out/rda/$n/run*/results.json 2>/dev/null | wc -l)" -eq 11 ] || { echo "$n: incomplete"; continue; }
  $PY -I -B tools/rdascore.py "$n" "out/rda/$n" $1 2>&1 | tail -1 | cut -c1-200
  $PY -I -B tools/rdarows.py "$n" "out/rda/$n" $1 > /dev/null 2>&1
done
{
for x in "comb base" "gw5 base" "gw5 A" "gc5 base" "gc5 A"; do set -- $x
  n="$1_$2@u123"; [ -f "out/rda_rows/$n.json" ] || continue
  for ref in "$1_base" "$1_A"; do
    [ -f "out/rda_rows/$ref.json" ] || continue
    echo "== rows: $n against $ref"
    $PY -I -B tools/rowdiff.py "$ref" "$n" 2>&1 | grep -E "LOST|GAINED" | cut -c1-230
  done
done
} > out/item8_rowdiff.txt
{
echo "| line | run | | mass, Da | rt, min | % | what the scorer makes of it |"
echo "| --- | --- | --- | --- | --- | --- | --- |"
for x in "comb base" "gw5 base" "gw5 A" "gc5 base" "gc5 A"; do set -- $x
  n="$1_$2@u123"; [ -f "out/rda_rows/$n.json" ] || continue
  $PY -I -B tools/udiff.py "$1_$2" "$n" --md "${1^^} $2 + U"
done
} > out/item8_udiff.md
cat out/item8_rowdiff.txt; cat out/item8_udiff.md | cut -c1-260
