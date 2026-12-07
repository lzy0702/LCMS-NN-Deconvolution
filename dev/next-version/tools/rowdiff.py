"""rowdiff.py BASE CFG: rows of the reviewed table found under BASE and not under CFG, and the reverse
(out/rda_rows/*.json), with the matched report of the side that found it.  python -I -B rowdiff.py gw5_base gw5_A"""
import json
import sys
from pathlib import Path

D = Path("$SP/sw086/pre014/out/rda_rows")
a, b = (json.loads((D / f"{n}.json").read_text())["per_run"] for n in sys.argv[1:3])
for k in sorted(a, key=int):
    na = {x["smi_row"]: x for x in a[k]["T_not_found"]}
    nb = {x["smi_row"]: x for x in b[k]["T_not_found"]}
    pa = {x.get("smi_row"): x for x in a[k].get("pairs", []) if isinstance(x, dict)}
    pb = {x.get("smi_row"): x for x in b[k].get("pairs", []) if isinstance(x, dict)}
    for r in sorted(set(nb) - set(na)):
        x = nb[r]
        print(f"run {k} LOST under {sys.argv[2]}: row {r} {x['category']} {x['smi_pct']} % mass {x['smi_mass']} rt {x['smi_rt']} (tol {x['smi_rt_tol']}); "
              f"why: {x['why']}; nearest {x.get('nearest')}")
        print("    found under base as:", json.dumps(pa.get(r), ensure_ascii=False)[:500])
    for r in sorted(set(na) - set(nb)):
        x = na[r]
        print(f"run {k} GAINED under {sys.argv[2]}: row {r} {x['category']} {x['smi_pct']} % mass {x['smi_mass']} rt {x['smi_rt']}; base why: {x['why']}")
        print("    found as:", json.dumps(pb.get(r), ensure_ascii=False)[:500])
