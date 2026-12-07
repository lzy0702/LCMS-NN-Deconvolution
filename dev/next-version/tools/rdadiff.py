"""rdadiff.py NAME_BASE NAME_CFG: rows of the reviewed table missed under one scoring and not under the
other (out/rda_score/*.json, merged basis), by run index. The kept records hold only the row's
percent in the reviewed table, so the comparison is of the multisets of those percents.
    python -I -B rdadiff.py gw5_base_g8 gw5_A"""
import collections
import json
import sys
from pathlib import Path

D = Path("$SP/sw086/pre014/out/rda_score")
a, b = (json.loads((D / f"{n}.json").read_text())["merged"]["per_run"] for n in sys.argv[1:3])
tl, tg = [], []
for k in sorted(a, key=int):
    if k not in b:
        continue
    ma = collections.Counter(x.get("smi_pct") for x in a[k]["missed_rows"])
    mb = collections.Counter(x.get("smi_pct") for x in b[k]["missed_rows"])
    lost, won = sorted((mb - ma).elements()), sorted((ma - mb).elements())
    tl += lost
    tg += won
    if lost or won:
        print(f"run {k}: rows lost under {sys.argv[2]} (percent in the reviewed table): {lost}; gained: {won}")
print(f"{sys.argv[2]} against {sys.argv[1]}: {len(tl)} rows lost {tl}, {len(tg)} gained {tg}")
