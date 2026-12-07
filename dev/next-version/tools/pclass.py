"""pclass.py: dx-class's classifier (sw086/dx-class/tools/classify.py: relations, raw_summary,
classify, imported unchanged) on the reports not confirmed of every configuration of pre014's
public runs. For configuration C the species pool is: comb and A1G5 as the measure stage ran them
(measure/out), GW5 and GC5 under C (out/pub, every species of 1000-10000 Da); the raw evidence is
out/class/RUN_evid.json (dx-class/tools/evid.py on out/class/reports.json).

    python -I -B pclass.py   -> out/class/classes.json, table on stdout
"""
import collections
import importlib.util
import json
from pathlib import Path

SP = Path("$SP")
D = SP / "sw086/pre014"
spec = importlib.util.spec_from_file_location("dxclassify", SP / "sw086/dx-class/tools/classify.py")
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)
RUNS = ("HNC", "RNC", "RGA", "HGA")
CFGS = ("base", "A", "h", "Abg50")
rep = json.loads((D / "out/class/reports.json").read_text())["reports"]
ev = {run: json.loads((D / f"out/class/{run}_evid.json").read_text()) for run in RUNS}
base_sp = {(run, m): json.loads((SP / f"sw086/measure/out/{run}_{m}.json").read_text())["species"]
           for run in RUNS for m in ("comb", "a1g5")}
pub = {(run, net): json.loads((D / f"out/pub/{run}_{net}.json").read_text())["configs"]
       for run in RUNS for net in ("gw5", "gc5")}


def species_of(run, net, cfg):
    rec = pub[(run, net)][cfg]
    if "species_sel" in rec:
        return [{"mass": m, "rt": t, "pct": p, "rt_range": [lo, hi] if lo is not None else None}
                for m, t, p, _form, lo, hi, _ns in rec["species_sel"]]
    return [{"mass": m, "rt": t, "pct": p} for m, t, p in rec["off"]["species"]]  # merged only (older output)


rows = []
for cfg in CFGS:
    species = dict(base_sp)
    for run in RUNS:
        for net in ("gw5", "gc5"):
            species[(run, net)] = species_of(run, net, cfg)
    for r in rep:
        net, c = r["method"].split(".", 1)
        if c != cfg:
            continue
        rec = dict(r, method=net)
        rel = C.relations(rec, species)
        e = ev[r["run"]].get(f"{r['method']}:{r['i']}")
        raw = C.raw_summary(rec, {f"{net}:{r['i']}": e} if e else {})
        cls, why = C.classify(rec, rel, raw)
        T = r["rt"]
        ctx = ("front" if T < 1.0 else "wash" if r["run"] in C.WASH and C.WASH[r["run"]][0] <= T <= C.WASH[r["run"]][1]
               else "gradient")
        rows.append({"run": r["run"], "net": net, "config": cfg, "mass": r["mass"], "rt": r["rt"], "pct": r["share_pct"],
                     "class": cls, "why": why[:2], "old": r["classification"]["primary"],
                     "network_only": r["network_only"], "context": ctx, "nosig": r.get("nosig")})
(D / "out/class/classes.json").write_text(json.dumps(rows, indent=0, default=float))
for only, title in ((False, "all reports not confirmed"), (True, "network-only")):
    tab = collections.Counter((r["net"], r["config"], r["class"]) for r in rows if r["network_only"] or not only)
    cols = [(n, c) for n in ("gw5", "gc5") for c in CFGS]
    print(f"\n{title}, by dx-class class:")
    print("| class | " + " | ".join(f"{n.upper()} {c}" for n, c in cols) + " |")
    print("| --- |" + " --- |" * len(cols))
    for k in C.CLASSES:
        print(f"| {k} | " + " | ".join(str(tab[(n, c, k)]) for n, c in cols) + " |")
    print("| total | " + " | ".join(str(sum(tab[(n, c, k)] for k in C.CLASSES)) for n, c in cols) + " |")
