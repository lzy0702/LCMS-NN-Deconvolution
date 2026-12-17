"""smi_zenodo.py SMI.tsv RUN [--tol-da 1.0] [--rt-margin 0.6]

Score an SMI TSV of a Zenodo 2D-LC run against the species table of the paper's
Figure (the same rows the software is checked on).
Average masses; rows recorded with a monoisotopic mass only get an average
estimated from the mono/avg ratio of the file's other rows.
"""
import argparse
import csv

T = {"ASO": [("I N-1", 1, 13.6, 6448.71), ("II FLP", 1, 14.2, 6793.98),
             ("II PO", 1, 14.2, 6777.92), ("II -GalNAc+H2O", 1, 14.7, 6590.26),
             ("III N+1", 1, 15.3, 7139.25), ("-GalNAc+H2O", 2, 30.2, 6590.27),
             ("IV DA", 2, 30.9, 6794.96), ("V FLP", 2, 31.2, 6793.98),
             ("VI PO", 2, 31.7, 6777.92)],
     "siRNA_AS": [("VII AS-PO-oG-fG-oA", 1, 16.0, 6533.25), ("VIII AS-PO-oG-fG", 1, 16.4, 6876.49),
                  ("IX AS-PO-oG", 1, 17.0, 7223.69), ("X AS", 1, 18.8, 7662.90),
                  ("XI AS", 1, 19.4, 7662.90), ("XII", 2, 34.7, 7852.28),
                  ("XIII", 2, 35.7, 7932.25), ("XIV AS-PO", 2, 36.0, 7582.92),
                  ("XV AS", 2, 36.8, 7662.90)]}


def smi_rows(path):
    with open(path) as f:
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
        for part in (r.get("rt") or "").replace("(", " ").replace(")", " ").split():
            for piece in part.split("-"):
                try:
                    rts.append(float(piece))
                except ValueError:
                    pass
        rows.append({"mono": num("mono"), "avg": num("avg"), "rts": rts,
                     "name": (r.get("name") or "").strip()})
    both = [(r["mono"], r["avg"]) for r in rows if r["mono"] and r["avg"]]
    k = sum((v - m) / m for m, v in both) / len(both) if both else 0.0
    for r in rows:
        if r["avg"] is None and r["mono"]:
            r["avg"] = r["mono"] * (1.0 + k)
            r["name"] += " [avg estimated]"
    return rows


ap = argparse.ArgumentParser()
ap.add_argument("tsv")
ap.add_argument("run")
ap.add_argument("--tol-da", type=float, default=1.0)
ap.add_argument("--rt-margin", type=float, default=0.6)
ap.add_argument("--quiet", action="store_true")
a = ap.parse_args()
rows = smi_rows(a.tsv)
hits = 0
for name, dim, rt, ref in T[a.run]:
    cand = [r for r in rows if r["avg"] and abs(r["avg"] - ref) <= a.tol_da
            and r["rts"] and min(abs(x - rt) for x in r["rts"]) <= a.rt_margin]
    cand.sort(key=lambda r: abs(r["avg"] - ref))
    hits += bool(cand)
    if not a.quiet:
        tag = (f"found  {cand[0]['avg']:.2f} ({cand[0]['avg'] - ref:+.2f}) {cand[0]['name'][:46]}"
               if cand else "missed")
        print(f"   {name[:22]:22s} D{dim} rt {rt:5.1f} ref {ref:8.2f} -> {tag}")
print(f"{a.run}: SMI reached {hits}/{len(T[a.run])} paper species ({len(rows)} SMI rows)")
