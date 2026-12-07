"""item7sum.py: the item-4 line (RDa, 11 runs, out/rda_score/NAME.json) and the four-public-run line
(out/pub and out/pub7) of base, A, h and the item-7 variants, per network.   python -I -B item7sum.py"""
import json
from pathlib import Path

D = Path("$SP/sw086/pre014/out")
RUNS = ("HNC", "RNC", "RGA", "HGA")
# name, RDa score file per net, public source (dir, label per net, config key)
ROWS = [("base", "{n}_base_g8", ("pub", "{n}", "base")), ("A", "{n}_A", ("pub", "{n}", "A")), ("h", "{n}_h", ("pub", "{n}", "h")),
        ("second-choice rule at p >= 0.7 only (t0_70)", "{n}_t0_70", ("pub7", "{n}_t070", "t0_70")),
        ("A + fold r >= 0.90 (A@r90)", "{n}_A@r90", ("pub7", "{n}_Ar90", "A")),
        ("A + fold r >= 0.95 (A@r95)", "{n}_A@r95", ("pub7", "{n}_Ar95", "A"))]


def depur(name):
    p = D / f"rda_rows/{name}.json"
    if not p.exists():
        return "-"
    d = json.loads(p.read_text())["per_run"]
    out = []
    for k in ("6", "7"):
        nf = [x for x in d[k]["T_not_found"] if x.get("category") == "depurination" and 8128 < x["smi_mass"] < 8132]
        out.append(f"run {k} {'missed' if nf else 'found'}")
    return ", ".join(out)


print("| net | configuration | RDa: rows found | RDa: reports | not in the table (adduct / duplicate / unexplained) | strict F1 | 8130 Da row | "
      "public: reports | not confirmed (HNC/RNC/RGA/HGA) | paper / SI / traced |")
print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
COMB = [("base", "{n}_base_g8", ("pub", "{n}", "base")), ("base + fold r >= 0.90 (base@r90)", "{n}_base@r90", ("pub7", "{n}_r90", "base"))]
for n in ("gw5", "gc5", "comb"):
    for title, sc, (pdir, lab, cfg) in (COMB if n == "comb" else ROWS):
        p = D / f"rda_score/{sc.format(n=n)}.json"
        if p.exists():
            m = json.loads(p.read_text())["merged"]
            t = m["totals"]
            assert len(m["per_run"]) == 11
            a = f"{t['found']}/{t['T']} | {t['reports']} | {t['not_in_table']} ({t['adduct_reports']}/{t['duplicate_reports']}/{t['unexplained_reports']}) | {m['strict']['F1']:.3f}"
        else:
            a = "- | - | - | -"
        dn = depur(sc.format(n=n).replace("_base_g8", "_base"))
        recs = []
        for run in RUNS:
            q = D / f"{pdir}/{run}_{lab.format(n=n)}.json"
            recs.append(json.loads(q.read_text())["configs"].get(cfg) if q.exists() else None)
        if all(r is not None for r in recs):
            e = [r["off"] for r in recs]
            tg = [f is not None for x in e for f in x["targets"].values()]
            b = (f"{sum(x['n_reported'] for x in e)} | {sum(x['unconfirmed'] for x in e)} ({'/'.join(str(x['unconfirmed']) for x in e)}) | "
                 f"{sum(x['paper'][0] for x in e)}/{sum(x['paper'][1] for x in e)}, {sum(x['si'][0] for x in e)}/{sum(x['si'][1] for x in e)}, "
                 f"{sum(tg)}/{len(tg)}")
        else:
            b = f"- | - ({sum(r is not None for r in recs)} of 4 runs done) | -"
        print(f"| {n.upper()} | {title} | {a} | {dn} | {b} |")
