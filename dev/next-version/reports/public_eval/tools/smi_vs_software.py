"""smi_vs_software.py SMI.tsv RESULTS.json [--tol-ppm 15] [--tol-da 1.0] [--rt-margin 1.0]

Agreement between the analyst's rows and the software's species list, truth aside:
how many of the analyst's masses the software also reports at the same time, and how many
of the software's species the analyst never wrote down.
"""
import argparse
import csv
import json

ap = argparse.ArgumentParser()
ap.add_argument("tsv")
ap.add_argument("results")
ap.add_argument("--tol-ppm", type=float, default=15.0)
ap.add_argument("--tol-da", type=float, default=1.0)
ap.add_argument("--rt-margin", type=float, default=1.0)
ap.add_argument("--list-missing", action="store_true")
ap.add_argument("--avg-ratio", default=None,
                help="estimate an average mass for analyst rows that carry only a monoisotopic one: "
                     "avg = mono * (1 + ratio), the ratio taken from the target's own masses")
ap.add_argument("--any-rt", action="store_true",
                help="match on mass alone: is the analyst's mass in the list at all")
ap.add_argument("--forms", action="store_true",
                help="an analyst row that is the +Na/+K/+2Na/+Na+K form of a species the "
                     "software reports counts as agreement (the software folds its own "
                     "adduct forms into the base species)")
a = ap.parse_args()

with open(a.tsv) as f:
    lines = [ln for ln in f if not ln.startswith("#")]
rows = []
for r in csv.DictReader(lines, delimiter="\t"):
    def num(k):
        v = (r.get(k) or "").strip()
        try:
            return float(v)
        except ValueError:
            return None
    rts = []
    for part in (r.get("rt") or r.get("rt_window") or "").replace("(", " ").replace(")", " ").split():
        for piece in part.split("-"):
            try:
                rts.append(float(piece))
            except ValueError:
                pass
    rows.append({"mono": num("mono") if num("mono") is not None else num("M_mono"),
                 "avg": num("avg"), "rts": rts,
                 "name": (r.get("name") or r.get("assignment") or "").strip()})

OFFSETS = [0.0] + ([21.981944, 37.955882, 43.963888, 59.937826] if a.forms else [])
if a.avg_ratio is not None:
    if a.avg_ratio.startswith("auto"):
        # the file's own rows that carry both masses give the ratio; else the fallback after ':'
        both = [(r["mono"], r["avg"]) for r in rows if r["mono"] and r["avg"]]
        fallback = float(a.avg_ratio.split(":")[1]) if ":" in a.avg_ratio else 4.6e-4
        ratio = sum(v / m - 1.0 for m, v in both) / len(both) if both else fallback
    else:
        ratio = float(a.avg_ratio)
    for r in rows:
        if r["avg"] is None and r["mono"]:
            r["avg"] = r["mono"] * (1.0 + ratio)
sp = json.load(open(a.results))["species"]
hit_sp = set()
found = 0
missing = []
for r in rows:
    ok = None
    for i, s in enumerate(sp):
        if not a.any_rt and r["rts"] and s.get("rt_apex") is not None:
            if min(abs(x - s["rt_apex"]) for x in r["rts"]) > a.rt_margin:
                continue
        for d in OFFSETS:
            m = s.get("mass_mono")
            if r["mono"] and m and abs(r["mono"] - d - m) / m * 1e6 <= a.tol_ppm:
                ok = i
                break
            v = s.get("mass_average")
            if r["avg"] and v and abs(r["avg"] - d - v) <= a.tol_da:
                ok = i
                break
        if ok is not None:
            break
    if ok is not None:
        found += 1
        hit_sp.add(ok)
    else:
        missing.append(r)
print(f"analyst rows also reported by the software: {found}/{len(rows)}; "
      f"software species the analyst did not write down: {len(sp) - len(hit_sp)}/{len(sp)}")
if a.list_missing:
    for r in missing:
        m = r["mono"] or r["avg"]
        print(f"   analyst only: {m} @ {r['rts']} {r['name'][:60]}")
