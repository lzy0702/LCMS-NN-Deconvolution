"""pubsum.py: tables of items 1 and 5 from out/pub/{RUN}_{comb,gw5,gc5}.json, beside the earlier
numbers (dx-decoder out: base and c_t0_top1_iso; dx-net out: Gh; measure out: comb).

    python -I -B pubsum.py  -> stdout (markdown), out/pubsum.json
"""
import collections
import json
from pathlib import Path

SP = Path("$SP")
D = SP / "sw086/pre014"
RUNS = ("HNC", "RNC", "RGA", "HGA")
CFGS = ("base", "A", "h", "Abg50")
MASS_TOL, RT_TOL = 1.0, 0.35


def load(run, est):
    p = D / f"out/pub/{run}_{est}.json"
    return json.loads(p.read_text())["configs"] if p.exists() else {}


pub = {(run, est): load(run, est) for run in RUNS for est in ("comb", "gw5", "gc5")}
out = {}


def cell(est, cfg, side="off"):
    """Totals over the four runs of one estimator and configuration."""
    recs = [pub[(run, est)].get(cfg) for run in RUNS]
    if any(r is None for r in recs):
        return None
    e = [r[side] for r in recs]
    o = [r["off"] for r in recs]
    tg = {f"{run}:{n}": f is not None for run, x in zip(RUNS, e) for n, f in x["targets"].items()}
    c = {"unc": sum(x["unconfirmed"] for x in e), "per_run": [x["unconfirmed"] for x in e],
         "reported": sum(x["n_reported"] for x in e),
         "paper": [sum(x["paper"][0] for x in e), sum(x["paper"][1] for x in e)],
         "si": [sum(x["si"][0] for x in e), sum(x["si"][1] for x in e)],
         "traced": [sum(tg.values()), len(tg)],
         "missed": [f"{run}:{n}" for run, x in zip(RUNS, e) for n in x["missed"]]
         + [k for k, f in tg.items() if not f and k not in
            [f"{run}:{n}" for run, x in zip(RUNS, e) for n in x["missed"]]],
         "eic_confirmed": sum(x["others_why"].get("EIC-confirmed", 0) for x in e)}
    if side == "off":
        c["net_only"] = sum(x["net_only"] for x in o)
        c["scb"] = sum(x["sc_bkg_netonly"] for x in o)
        c["scb_all"] = sum(x["sc_bkg_all"] for x in o)
        c["classes_net"] = dict(collections.Counter(q["primary"] for x in o for q in x["reports"] if q["network_only"]))
        c["classes_all"] = dict(collections.Counter(q["primary"] for x in o for q in x["reports"]))
        c["dropped"] = [dict(q, run=run) for run, x in zip(RUNS, o) for q in x["dropped"]]
        c["run_s"] = [r["run_s"] for r in recs]
    return c


print("## Item 1. Four public runs, merged scoring (pre014 runs, private src)\n")
print("| net | config | not confirmed (HNC/RNC/RGA/HGA) | network-only | singly charged background (network-only; all) | "
      "EIC-confirmed others | reported | paper | SI | traced | missed |")
print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
for est in ("gw5", "gc5", "comb"):
    for cfg in CFGS:
        c = cell(est, cfg)
        if c is None:
            continue
        out[f"{est}:{cfg}"] = c
        print(f"| {est.upper()} | {cfg} | **{c['unc']}** ({'/'.join(map(str, c['per_run']))}) | {c['net_only']} | "
              f"{c['scb']}; {c['scb_all']} | {c['eic_confirmed']} | {c['reported']} | {c['paper'][0]}/{c['paper'][1]} | "
              f"{c['si'][0]}/{c['si'][1]} | {c['traced'][0]}/{c['traced'][1]} | {', '.join(c['missed']) or '-'} |")

# ---- against the earlier numbers
print("\n### Against the earlier outputs (not confirmed per run HNC/RNC/RGA/HGA)\n")
print("| net | config | pre014 | earlier | source | same reports |")
print("| --- | --- | --- | --- | --- | --- |")


def same_reports(mine, theirs):
    """Both lists of (mass, rt): how many of mine have a partner within 0.01 Da / 0.01 min, and the sizes."""
    hit = sum(1 for m, t in mine if any(abs(m - a) <= 0.01 and abs(t - b) <= 0.01 for a, b in theirs))
    return f"{hit} of {len(mine)} / {len(theirs)}"


for est in ("gw5", "gc5", "comb"):
    for cfg, theirs in (("base", "base"), ("A", "c_t0_top1_iso"), ("Abg50", None), ("h", "Gh")):
        if f"{est}:{cfg}" not in out:
            continue
        mine_pr = out[f"{est}:{cfg}"]["per_run"]
        mine_reps = {run: [(q["mass"], q["rt"]) for q in pub[(run, est)][cfg]["off"]["reports"]] for run in RUNS}
        if theirs in ("base", "c_t0_top1_iso"):
            pr, same, src = [], [], "dx-decoder/out"
            for run in RUNS:
                p = SP / f"sw086/dx-decoder/out/{run}_{est}.json"
                d = json.loads(p.read_text())["configs"].get(theirs) if p.exists() else None
                if d is None:
                    pr.append("-")
                    continue
                pr.append(d["merged"]["unconfirmed"])
                same.append(same_reports(mine_reps[run], [(q["mass"], q["rt"]) for q in d["merged"]["reports"]]))
        elif theirs == "Gh" and est != "comb":
            pr, same, src = [], [], "dx-net/out (Gh)"
            for run in RUNS:
                d = json.loads((SP / f"sw086/dx-net/out/{run}_{est}_H.json").read_text())
                h = d["global"]["Gh"]
                pr.append(h["summary"]["unconfirmed"])
                kept = [tuple(x["as"]) for x in h["targets"].values() if x.get("status") == "kept" and x.get("as")]
                new = [(x["mass"], x["rt"]) for x in h["new"]]
                same.append(same_reports(mine_reps[run], kept + new))
        else:
            pr, same, src = ["-"], [], "not measured before"
        print(f"| {est.upper()} | {cfg} | {'/'.join(map(str, mine_pr))} = {sum(mine_pr)} | "
              f"{'/'.join(map(str, pr))}{' = ' + str(sum(pr)) if all(isinstance(x, int) for x in pr) else ''} | {src} | "
              f"{'; '.join(same) or '-'} |")

# ---- species lost against base, per configuration
print("\n### Truth species (paper, SI, traced) found under base and not under a configuration\n")
for est in ("gw5", "gc5", "comb"):
    for cfg in CFGS[1:]:
        if f"{est}:{cfg}" not in out:
            continue
        lost = []
        for run in RUNS:
            b, c = pub[(run, est)]["base"]["off"], pub[(run, est)][cfg]["off"]
            lost += [f"{run}:{n}" for n in c["missed"] if n not in b["missed"]]
            lost += [f"{run}:{n} (traced)" for n, f in c["targets"].items() if f is None and b["targets"].get(n) is not None]
        print(f"- {est.upper()} {cfg}: {', '.join(sorted(set(lost))) or 'none'}")

# ---- reports new / removed against base (network-only)
print("\n### Reports not confirmed against base (matched within 1 Da and 0.35 min)\n")
print("| net | config | removed (network-only / shared) | new (network-only / shared) |")
print("| --- | --- | --- | --- |")
for est in ("gw5", "gc5"):
    for cfg in CFGS[1:]:
        if f"{est}:{cfg}" not in out:
            continue
        rem, new = [0, 0], [0, 0]
        for run in RUNS:
            b, c = pub[(run, est)]["base"]["off"]["reports"], pub[(run, est)][cfg]["off"]["reports"]
            near = lambda q, L: any(abs(q["mass"] - x["mass"]) <= MASS_TOL and abs(q["rt"] - x["rt"]) <= RT_TOL for x in L)  # noqa: E731
            for q in b:
                if not near(q, c):
                    rem[0 if q["network_only"] else 1] += 1
            for q in c:
                if not near(q, b):
                    new[0 if q["network_only"] else 1] += 1
        print(f"| {est.upper()} | {cfg} | {rem[0]} / {rem[1]} | {new[0]} / {new[1]} |")

# ---- measure-stage classes of the network-only reports
print("\n### Network-only reports not confirmed by measure-stage class (mrun.classify_report)\n")
keys = sorted({k for c in out.values() for k in c["classes_net"]})
cols = [f"{e}:{c}" for e in ("gw5", "gc5") for c in CFGS if f"{e}:{c}" in out]
print("| class | " + " | ".join(k.replace(":", " ").upper().replace("ABG50", "A+bg50").replace(" BASE", " base").replace(" H", " h") for k in cols) + " |")
print("| --- |" + " --- |" * len(cols))
for k in keys:
    print(f"| {k} | " + " | ".join(str(out[c]["classes_net"].get(k, 0)) for c in cols) + " |")
print("| total | " + " | ".join(str(out[c]["net_only"]) for c in cols) + " |")

# ---- item 5
print("\n## Item 5. Zero-signal rule (a species whose main charge state has no scan with a point within 1.2/z Th "
      "in the +-0.25 min around its apex is dropped), four public runs\n")
print("| method | config | species removed (1000-10000 Da, merged) | of them not confirmed / EIC-confirmed / truth / other | "
      "not confirmed before -> after | paper / SI / traced after | truth species lost |")
print("| --- | --- | --- | --- | --- | --- | --- |")
for est in ("comb", "gw5", "gc5"):
    for cfg in CFGS:
        c = out.get(f"{est}:{cfg}")
        if c is None:
            continue
        on = cell(est, cfg, "on")
        dr = c["dropped"]
        kinds = collections.Counter("truth" if q["truth"] else "not confirmed" if q["why"] == "unconfirmed"
                                    else "EIC-confirmed" if q["why"] == "EIC-confirmed" else "other" for q in dr)
        lost = [m for m in on["missed"] if m not in c["missed"]]
        out[f"{est}:{cfg}"]["nosig"] = {"removed": len(dr), "kinds": dict(kinds), "unc_after": on["unc"],
                                        "per_run_after": on["per_run"], "lost": lost,
                                        "paper": on["paper"], "si": on["si"], "traced": on["traced"]}
        print(f"| {est.upper() if est != 'comb' else 'comb'} | {cfg} | {len(dr)} | {kinds['not confirmed']} / "
              f"{kinds['EIC-confirmed']} / {kinds['truth']} / {kinds['other']} | {c['unc']} -> {on['unc']} "
              f"({'/'.join(map(str, on['per_run']))}) | {on['paper'][0]}/{on['paper'][1]}, {on['si'][0]}/{on['si'][1]}, "
              f"{on['traced'][0]}/{on['traced'][1]} | {', '.join(lost) or 'none'} |")
print("\nRemoved species (run mass@rt share%, [main z, scans with signal, scans in +-0.25 min], scorer's verdict):")
for est in ("comb", "gw5", "gc5"):
    for cfg in CFGS:
        c = out.get(f"{est}:{cfg}")
        if c is None or not c["dropped"]:
            continue
        print(f"- {est} {cfg}: " + "; ".join(
            f"{q['run']} {q['mass']:.2f}@{q['rt']:.2f} {q['pct']:.4f}% {q['ns']} "
            f"{'TRUTH ' + q['truth'] if q['truth'] else q['why']}" for q in c["dropped"]))
(D / "out/pubsum.json").write_text(json.dumps(out, indent=1))
