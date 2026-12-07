"""synsum.py: the synthetic tables of items 2 and 5 from out/synth/synth_{PRESET}_{EST}.json
(psynth.py), pooled over the seeds as scripts/benchmark_synth.py pools them (precision = matched /
reports; detectable recall per abundance tier = found / detectable), beside the earlier numbers:
dx-decoder/out_synth (base, c_t0_top1_iso; the three time-of-flight presets) and dx-verify/out
(syn_orb_*: oligo_orbitrap, base and its own rule A).

    python -I -B synsum.py  -> stdout (markdown), out/synsum.json
"""
import json
from pathlib import Path

SP = Path("$SP")
D = SP / "sw086/pre014"
TIERS = (">=10%", "1-10%", "0.1-1%", "0.01-0.1%")
PRESETS = ("oligo_orbitrap", "oligo_iprp", "oligo_iprp_centroid", "oligo_rda")
CFGS = ("base", "A", "h", "Abg50")


def pool(runs, name):
    P = M = 0
    det = {t: [0, 0] for t in TIERS}
    seeds = 0
    ns = {"nosig0": [0, 0], "nosig3": [0, 0]}
    secs = 0.0
    for per in runs.values():
        r = per.get(name)
        if r is None:
            continue
        seeds += 1
        P += r["n_predicted"]
        M += r["n_matched"]
        secs += r.get("seconds", 0.0)
        for t in TIERS:
            x = r["tiers"].get(t)
            if x and x.get("recall_detectable") is not None:
                det[t][0] += round(x["recall_detectable"] * x["n_detectable"])
                det[t][1] += x["n_detectable"]
        for k in ns:
            if k in r:
                ns[k][0] += r[k]["dropped"]
                ns[k][1] += r[k]["matched_lost"]
    return None if not seeds else {"seeds": seeds, "reports": P, "matched": M, "det": det, "nosig": ns, "seconds": round(secs, 1)}


def fmt(a):
    if a is None:
        return None
    return (f"{a['reports']} | {a['matched']} | {a['reports'] - a['matched']} | "
            f"{(a['matched'] / a['reports'] if a['reports'] else float('nan')):.3f} | "
            + " | ".join(f"{a['det'][t][0]}/{a['det'][t][1]}" for t in TIERS))


out = {}
print("## Item 2. Synthetic runs, seeds 1000-1003 pooled (merged scoring)\n")
print("| preset | est | config | reports | matched | unmatched | precision | "
      + " | ".join(f"det. recall {t}" for t in TIERS) + " | earlier (reports, matched; det. recall) | agrees |")
print("| --- | --- | --- | --- | --- | --- | --- | " + " | ".join("---" for _ in TIERS) + " | --- | --- |")
for preset in PRESETS:
    for est in ("gw5", "gc5", "comb"):
        p = D / f"out/synth/synth_{preset}_{est}.json"
        if not p.exists():
            continue
        runs = json.loads(p.read_text())["runs"]
        for cfg in CFGS:
            a = pool(runs, cfg)
            if a is None:
                continue
            out[f"{preset}:{est}:{cfg}"] = a
            # the earlier number
            earlier, agrees = "-", "-"
            e = None
            if cfg in ("base", "A"):
                q = SP / f"sw086/dx-decoder/out_synth/synth_{preset}_{est}.json"
                if q.exists():
                    e = pool(json.loads(q.read_text())["runs"], "base" if cfg == "base" else "c_t0_top1_iso")
                    src = "dx-decoder"
                v = SP / f"sw086/dx-verify/out/syn_orb_{est}_{'base' if cfg == 'base' else 'A'}.json"
                if e is None and preset == "oligo_orbitrap" and v.exists():
                    pl = json.loads(v.read_text())["pooled"]["oligo_orbitrap"]
                    e = {"seeds": 4, "reports": pl["n_predicted"], "matched": pl["n_matched"],
                         "det": {t: [pl["tiers"][t]["det_found"], pl["tiers"][t]["n_det"]] for t in TIERS}}
                    src = "dx-verify"
            if e is not None:
                earlier = (f"{src}: {e['reports']}, {e['matched']}; "
                           + " ".join(f"{e['det'][t][0]}/{e['det'][t][1]}" for t in TIERS))
                agrees = "yes" if (e["reports"], e["matched"], e["det"]) == (a["reports"], a["matched"], a["det"]) else "NO"
            print(f"| {preset} | {est} | {cfg} | {fmt(a)} | {earlier} | {agrees} |")
print("\n## Item 5 (synthetic). Zero-signal rule on the same runs: reports dropped and matched true species lost "
      "(rule at any point > 0 / at a point above 3 sigma of the scan's noise estimate)\n")
print("| preset | est | config | reports | dropped, any point | true species lost | dropped, 3 sigma | true species lost |")
print("| --- | --- | --- | --- | --- | --- | --- | --- |")
for k, a in out.items():
    preset, est, cfg = k.split(":")
    if cfg not in ("base", "A"):
        continue
    n = a["nosig"]
    print(f"| {preset} | {est} | {cfg} | {a['reports']} | {n['nosig0'][0]} | {n['nosig0'][1]} | {n['nosig3'][0]} | {n['nosig3'][1]} |")
(D / "out/synsum.json").write_text(json.dumps(out, indent=1))
