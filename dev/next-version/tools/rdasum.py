"""rdasum.py: item 4's table from out/rda_score/*.json (rdascore.py): species of the reviewed
table found and reports not in the table, by run (index) and pooled, merged basis.

    python -I -B rdasum.py
"""
import json
from pathlib import Path

D = Path("$SP/sw086/pre014")
names = [("comb", "comb_base_g8"), ("GW5 base", "gw5_base_g8"), ("GW5 A", "gw5_A"), ("GW5 h", "gw5_h"),
         ("GC5 base", "gc5_base_g8"), ("GC5 A", "gc5_A"), ("GC5 h", "gc5_h")]
S = {}
for lab, n in names:
    p = D / f"out/rda_score/{n}.json"
    if p.exists():
        S[lab] = json.loads(p.read_text())
cols = list(S)
print("| run | rows | " + " | ".join(cols) + " |")
print("| --- | --- |" + " --- |" * len(cols))
runs = sorted({int(k) for s in S.values() for k in s["merged"]["per_run"]})
for k in runs:
    T = next(s["merged"]["per_run"][str(k)]["T"] for s in S.values() if str(k) in s["merged"]["per_run"])
    cells = []
    for c in cols:
        r = S[c]["merged"]["per_run"].get(str(k))
        cells.append("-" if r is None else f"{r['found']}; {r['not_in_table']} ({r['adduct']}/{r['duplicate']}/{r['unexplained']})")
    print(f"| {k} | {T} | " + " | ".join(cells) + " |")
cells = []
for c in cols:
    t = S[c]["merged"]["totals"]
    cells.append(f"**{t['found']}/{t['T']}; {t['not_in_table']}** ({t['adduct_reports']}/{t['duplicate_reports']}/{t['unexplained_reports']})"
                 f" [{len(S[c]['runs'])} runs]")
print("| pooled | | " + " | ".join(cells) + " |")
print("| strict F1 (P, R) | | " + " | ".join(
    f"{S[c]['merged']['strict']['F1']:.3f} ({S[c]['merged']['strict']['P']:.3f}, {S[c]['merged']['strict']['R']:.3f})" for c in cols) + " |")
print("| reports | | " + " | ".join(str(S[c]["merged"]["totals"]["reports"]) for c in cols) + " |")
print("\ncell: rows of the reviewed table found; reports not in the table (identified adduct forms / duplicates / unexplained)")
