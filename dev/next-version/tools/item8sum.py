"""item8sum.py: item 8, steps 2-4. The item-4 line (RDa, 11 runs) and the four-public-run line of comb base,
GW5 base, GW5 A, GC5 base, GC5 A without and with the prototypes (U = U1+U2+U3, PRE014_U=123), the synthetic
presets for the same lines, and the public lines of A's two parts.
    python -I -B item8sum.py lines | synth | parts"""
import json
import sys
from pathlib import Path

D = Path("$SP/sw086/pre014/out")
RUNS = ("HNC", "RNC", "RGA", "HGA")
LINES = (("comb", "base"), ("gw5", "base"), ("gw5", "A"), ("gc5", "base"), ("gc5", "A"))
TIERS = (">=10%", "1-10%", "0.1-1%", "0.01-0.1%")
PRESETS = ("oligo_orbitrap", "oligo_iprp", "oligo_iprp_centroid", "oligo_rda")


def rda(est, cfg, u):
    name = (f"{est}_{cfg}@u123" if u else (f"{est}_base_g8" if cfg == "base" else f"{est}_{cfg}"))
    p = D / f"rda_score/{name}.json"
    if not p.exists():
        return "- | - | - | -"
    m = json.loads(p.read_text())["merged"]
    t = m["totals"]
    assert len(m["per_run"]) == 11, name
    return (f"{t['found']}/{t['T']} | {t['reports']} | {t['not_in_table']} ({t['adduct_reports']}/{t['duplicate_reports']}/"
            f"{t['unexplained_reports']}) | {m['strict']['F1']:.3f}")


def pub(pdir, label, cfg):
    recs = []
    for run in RUNS:
        q = D / f"{pdir}/{run}_{label}.json"
        recs.append(json.loads(q.read_text())["configs"].get(cfg) if q.exists() else None)
    if any(r is None for r in recs):
        return f"- | - ({sum(r is not None for r in recs)} of 4 runs done) | -"
    e = [r["off"] for r in recs]
    tg = [f is not None for x in e for f in x["targets"].values()]
    return (f"{sum(x['n_reported'] for x in e)} | {sum(x['unconfirmed'] for x in e)} ({'/'.join(str(x['unconfirmed']) for x in e)}) | "
            f"{sum(x['paper'][0] for x in e)}/{sum(x['paper'][1] for x in e)}, {sum(x['si'][0] for x in e)}/{sum(x['si'][1] for x in e)}, "
            f"{sum(tg)}/{len(tg)}")


def pool(runs, name):
    P = M = 0
    det = {t: [0, 0] for t in TIERS}
    seeds = 0
    splits = []
    for seed, per in runs.items():
        r = per.get(name)
        if r is None:
            continue
        seeds += 1
        P += r["n_predicted"]
        M += r["n_matched"]
        for t in TIERS:
            x = r["tiers"].get(t)
            if x and x.get("recall_detectable") is not None:
                det[t][0] += round(x["recall_detectable"] * x["n_detectable"])
                det[t][1] += x["n_detectable"]
        splits += [dict(s, seed=seed) for s in r.get("decoder_splits", [])]
    return None if not seeds else {"seeds": seeds, "reports": P, "matched": M, "det": det, "splits": splits}


mode = sys.argv[1] if len(sys.argv) > 1 else "lines"
if mode == "lines":
    print("| predictor | configuration | RDa: rows found | RDa: reports | not in the table (adduct / duplicate / unexplained) | strict F1 | "
          "public: reports | not confirmed (HNC/RNC/RGA/HGA) | paper / SI / traced |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for est, cfg in LINES:
        print(f"| {est.upper()} | {cfg} | {rda(est, cfg, False)} | {pub('pub', est, cfg)} |")
        print(f"| {est.upper()} | {cfg} + U | {rda(est, cfg, True)} | {pub('pub8', est + '_u', cfg)} |")
elif mode == "synth":
    print("| preset | predictor | configuration | reports | matched | unmatched | precision | " + " | ".join(f"det. recall {t}" for t in TIERS)
          + " | splits on decoder evidence | of them true species | of them adduct forms reported apart |")
    print("| --- | --- | --- | --- | --- | --- | --- | " + " | ".join("---" for _ in TIERS) + " | --- | --- | --- |")
    for preset in PRESETS:
        for est, cfg in LINES:
            for u, sub in ((False, "synth"), (True, "synth8")):
                p = D / f"{sub}/synth_{preset}_{est}.json"
                a = pool(json.loads(p.read_text())["runs"], cfg) if p.exists() else None
                if a is None:
                    print(f"| {preset} | {est.upper()} | {cfg}{' + U' if u else ''} | - | | | | | | | | | | |")
                    continue
                sp = [s for s in a["splits"] if s["outcome"] == "split"]
                tr = sum(1 for s in sp if s["true_species"])
                print(f"| {preset} | {est.upper()} | {cfg}{' + U' if u else ''} | {a['reports']} | {a['matched']} | {a['reports'] - a['matched']} | "
                      f"{(a['matched'] / a['reports'] if a['reports'] else float('nan')):.3f} | "
                      + " | ".join(f"{a['det'][t][0]}/{a['det'][t][1]}" for t in TIERS)
                      + (f" | {len(sp)} | {tr} | {len(sp) - tr} |" if u else " | | | |")
                      + ("" if a["seeds"] == 4 else f" ({a['seeds']} seeds)"))
elif mode == "parts":
    print("| network | configuration | public: reports | not confirmed (HNC/RNC/RGA/HGA) | paper / SI / traced |")
    print("| --- | --- | --- | --- | --- |")
    for est in ("gw5", "gc5"):
        print(f"| {est.upper()} | base | {pub('pub', est, 'base')} |")
        print(f"| {est.upper()} | t0: `vote_top2_after_z1 = 0` alone | {pub('pub8', est + '_parts', 't0')} |")
        print(f"| {est.upper()} | s1: `state_min_top1` alone | {pub('pub8', est + '_parts', 's1')} |")
        print(f"| {est.upper()} | A (both, and the isotope veto \"any\") | {pub('pub', est, 'A')} |")
