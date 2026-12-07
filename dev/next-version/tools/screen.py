"""screen.py: is the 8130 Da row reported (a species within 2.5 Da of 8130.4 at 13.6-14.3 min that is not an
identified adduct form) on run 7 (GW5) and run 6 (GC5), per configuration; and the run's species count.
    python -I -B screen.py"""
import json
from pathlib import Path

D = Path("$SP/sw086/pre014/out")
print("| config | GW5 run 7 | GW5 run 6 | GC5 run 6 | GC5 run 7 |")
print("| --- | --- | --- | --- | --- |")
cfgs = ["base", "t0", "s1", "A", "h", "t0_50", "t0_70", "t0_90", "A50", "A70", "A90", "A@s02", "A@s05", "A@s10", "A@r90", "A@r95", "base@r90"]
for c in cfgs:
    cells = []
    for est, k in (("gw5", 7), ("gw5", 6), ("gc5", 6), ("gc5", 7)):
        p = (D / f"rda_ref/{est}/run{k}/results.json") if c == "base" else (D / f"rda/{est}_{c}/run{k}/results.json")
        if not p.exists():
            cells.append("-")
            continue
        d = json.loads(p.read_text())
        hit = [s for s in d["species"] if abs((s.get("mass_average") or s["mass"]) - 8130.4) <= 2.5 and 13.6 <= s["rt_apex"] <= 14.3
               and s.get("adduct_form_of") is None]
        par = [s for s in d["species"] if abs(s["mass"] - 8086.75) <= 1.0 and 13.8 <= s["rt_apex"] <= 14.3]
        folded = any("reported apart counted with it: +2Na" in f for s in par for f in s.get("flags") or [])
        cells.append((f"reported {hit[0].get('mass_average') or hit[0]['mass']:.2f}@{hit[0]['rt_apex']:.2f}" if hit else
                      "folded as +2Na of 8086.7" if folded else "not reported") + f" ({d['n_species']} sp.)")
    print(f"| {c} | " + " | ".join(cells) + " |")
