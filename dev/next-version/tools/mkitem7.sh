#!/bin/bash
# mkitem7.sh: the "Item 7" section (hand-written parts tools/report/10_item7_*.md and the tables of
# tools/item7tab.py, tools/screen.py, tools/item7sum.py) -> out/item7.md
D=$SP/sw086/pre014
R=$D/tools/report; PY=/home/user/LCMS-NN-Deconvolution/.venv/bin/python
$PY -I -B $D/tools/item7tab.py > $D/out/item7_tables.md || exit 1
$PY -I -B $D/tools/screen.py > $D/out/item7_screen.md || exit 1
$PY -I -B $D/tools/item7sum.py > $D/out/item7_lines.md || exit 1
{
  cat $R/10_item7_a.md
  sed -n '1,/^<!-- fold -->/p' $D/out/item7_tables.md | sed '$d'
  cat $R/10_item7_b.md
  cat $D/out/item7_screen.md
  cat $R/10_item7_c.md
  sed -n '/^<!-- fold -->/,/^<!-- raw -->/p' $D/out/item7_tables.md | sed '1d;$d'
  cat $R/10_item7_d.md
  sed -n '/^<!-- raw -->/,$p' $D/out/item7_tables.md | sed '1d'
  cat $R/10_item7_e.md
  cat $D/out/item7_lines.md
  cat $R/10_item7_f.md
  cat $R/10_item7_g.md
} | awk '/^\|/ && prev != "" && prev !~ /^\|/ {print ""} {print; prev = $0}' > $D/out/item7.md
wc -l $D/out/item7.md
