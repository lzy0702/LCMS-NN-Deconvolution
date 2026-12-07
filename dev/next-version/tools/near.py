"""near.py MASS TOL RESULTS...: species and adduct forms within TOL Da of MASS in results.json files
(mass, rt, percent of the impurity table, form of which parent).   python -I -B near.py 8130.1 4 out/rda/gw5_A/run7/results.json"""
import json
import sys

M, tol = float(sys.argv[1]), float(sys.argv[2])
for f in sys.argv[3:]:
    try:
        d = json.load(open(f))
    except FileNotFoundError:
        print(f.split("/out/")[-1], "missing")
        continue
    imp = {x.get("id"): x for x in d.get("impurities") or []}
    rows = []
    for s in d["species"]:
        m = s.get("mass_average") or s["mass"]
        if abs(m - M) <= tol:
            x = imp.get(s["id"], {})
            rows.append(f"id {s['id']} {m:.2f}@{s['rt_apex']:.2f} region {s.get('region_id')} score {s['score']:.0f} pct {x.get('percent')} "
                        f"z {sorted(int(z) for z, v in s['charges'].items() if v > 0)} form_of {s.get('adduct_form_of')} {s.get('adduct_form') or ''} flags {[q[:60] for q in s.get('flags') or []]}")
    forms = [f"form {a.get('form') or a.get('adduct')} of {a.get('parent_id', a.get('species_id'))} mass {a.get('mass')}" for a in d.get("adduct_forms") or []
             if isinstance(a, dict) and a.get("mass") and abs(float(a["mass"]) - M) <= tol]
    print(f.split("/out/")[-1].replace("/results.json", ""), "n_species", d["n_species"], "|", "; ".join(rows) or "no species", "|", "; ".join(forms))
