#!/bin/bash
# mkreport.sh: assemble REPORT.md from the hand-written parts (tools/report/*.md) and the tables the
# summary tools wrote (out/pubsum.md, out/class/pclass.md, out/synsum.md, out/cap/capsum.md,
# out/rdasum.md) and tools/timesum.py; then the Item 7 section (tools/mkitem7.sh) is appended.
D=$SP/sw086/pre014
R=$D/tools/report; PY=/home/user/LCMS-NN-Deconvolution/.venv/bin/python
{
  cat $R/00_head.md
  echo "In the tables A+bg50 is written Abg50; HNC, RNC, RGA, HGA are IPHILIC_NC, IPRPLC_NC, IPRPLC_GalNAc, IPHILIC_GalNAc."
  echo
  sed -n '/^## Item 1/,/^## Item 5/p' $D/out/pubsum.md | sed '$d'
  cat $R/01_item1.md
  cat $D/out/class/pclass.md
  cat $R/01b_item1.md
  cat $R/02_item2.md
  sed -n '/^## Item 2/,/^## Item 5/p' $D/out/synsum.md | sed '1d;$d'
  cat $R/02b_item2.md
  cat $R/03_item3.md
  cat $D/out/cap/capsum.md
  cat $R/03b_item3.md
  cat $R/04_item4.md
  cat $D/out/rdasum.md
  cat $R/04b_item4.md
  sed -n '/^## Item 5/,$p' $D/out/pubsum.md
  echo
  sed -n '/^## Item 5/,$p' $D/out/synsum.md | sed 's/^## Item 5 (synthetic)\./### Synthetic runs./'
  cat $R/05_item5.md
  cat $R/06_item6.md
  $PY -I -B $D/tools/timesum.py
  cat $R/06b_item6.md
  cat $R/07_recommend.md
  cat $R/08_notmeasured.md
  cat $R/09_commands.md
} | awk '/^\|/ && prev != "" && prev !~ /^\|/ {print ""} {print; prev = $0}' > $D/REPORT.md
# item 7 (follow-up), appended after the delivered report
$D/tools/mkitem7.sh > /dev/null && cat $D/out/item7.md >> $D/REPORT.md
wc -l -c $D/REPORT.md
