"""smi2res.py SMI.TSV OUT.json: analyst peptide rows as a results.json-like species list
(mass_mono from M_mono, rt from the window midpoint, base_intensity from pct_in_window) so
pepscore.py can classify the analyst's masses with the same candidate list as the software's."""
import csv
import json
import sys

rows = list(csv.DictReader(open(sys.argv[1]), delimiter="\t"))
sp = []
for r in rows:
    try:
        m = float(r["M_mono"])
    except (ValueError, KeyError):
        continue
    a, _, b = r["rt_window"].partition("-")
    try:
        rt = (float(a) + float(b)) / 2
    except ValueError:
        rt = None
    try:
        pct = float(r.get("pct_in_window") or 0)
    except ValueError:
        pct = 0.0
    sp.append({"mass_mono": m, "mass_average": None, "rt_apex": rt, "base_intensity": pct,
               "charges": [], "note": r.get("assignment", "")})
json.dump({"species": sp}, open(sys.argv[2], "w"), indent=1)
print(len(sp), "species")
