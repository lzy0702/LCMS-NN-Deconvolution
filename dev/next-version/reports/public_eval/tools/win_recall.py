"""win_recall.py SCOREDIR --windows A-B ... [--rt-margin 0.5] [--tiers A,B]

Recompute a score.py run's recall over the truth rows that elute in given RT windows,
grouped by monoisotopic mass exactly as smi_vs_truth.py groups them, so the software's
in-window number is like-for-like with the analyst's.
"""
import argparse
import csv
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("scoredir")
ap.add_argument("--windows", nargs="*", default=[])
ap.add_argument("--rt-margin", type=float, default=0.5)
ap.add_argument("--tiers", default="A,B")
ap.add_argument("--keys", default=None, help="write the reached truth keys to this file")
a = ap.parse_args()
wins = [tuple(float(x) for x in w.split("-")) for w in a.windows]
tiers = set(a.tiers.split(","))
d = Path(a.scoredir)


def rows(name, found):
    out = []
    p = d / name
    if not p.exists():
        return out
    with open(p) as f:
        for r in csv.DictReader(f):
            if r.get("tier") and r["tier"] not in tiers:
                continue
            try:
                lo, hi = float(r["rt_min"]), float(r["rt_max"])
            except (TypeError, ValueError):
                lo = hi = None
            if wins and lo is not None and not any(lo - a.rt_margin <= b and hi + a.rt_margin >= x
                                                   for x, b in wins):
                continue
            key = round(float(r["truth_mono"]), 3) if r.get("truth_mono") else r["truth_id"]
            out.append((key, found, r))
    return out


all_rows = rows("matches.csv", True) + rows("missed_truth.csv", False)
groups = {}
for key, found, r in all_rows:
    groups.setdefault(key, []).append(found)
hit = sum(1 for v in groups.values() if any(v))
if a.keys:
    with open(a.keys, "w") as f:
        for k, v in groups.items():
            if any(v):
                f.write(f"{k}\n")
print(f"{d}: software reached {hit}/{len(groups)} truth compositions in the windows "
      f"({len(all_rows)} truth rows)")
