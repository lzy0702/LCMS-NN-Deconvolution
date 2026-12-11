"""iso_reading.py KIND DIR: tabulate the strength reading of tested charge states against what is known of
the species. KIND real: DIR holds bench JSONs (scores, eic_cache). KIND pep: DIR holds run folders
(results.json, score.json)."""
import collections
import json
import sys
from pathlib import Path

import numpy as np

TAUS = (0.0, 3.0, 4.6)


def group(st):
    s, r = st.get("status"), st.get("reason", "")
    if s == "confirmed":
        return "confirmed"
    if s != "not confirmed":
        return None
    if "60 %" in r:
        return "share"
    if "heights" in r:
        return "heights"
    if "no signal" in r:
        return "no signal"
    if "trace" in r:
        return "trace"
    return "other"


def real(root):
    for f in sorted(Path(root).glob("*.json")):
        d = json.loads(f.read_text())
        lit = {r["species_index"] for r in d["scores"]["windowed"]["rows"] if r.get("found")}
        eic = d.get("eic_cache", {})
        for i, s in enumerate(d["species"]):
            key = f"{s['mass']}|{s['rt_apex']}"
            if i in lit:
                cls = "literature"
            elif s.get("adduct_form_of") is not None:
                cls = "adduct form"
            elif key in eic:
                cls = "EIC confirmed" if eic[key] else "EIC not confirmed"
            else:
                cls = "not scored"
            yield f.stem, cls, s


def pep(root):
    for d in sorted(Path(root).iterdir()):
        if not (d / "score.json").exists():
            continue
        sc = json.loads((d / "score.json").read_text())
        rows = {(round(r["mass_average"], 3), round(r["rt"], 4)): r for r in sc["rows"]}
        for s in json.loads((d / "results.json").read_text())["species"]:
            r = rows.get((round(s.get("mass_average") or s["mass"], 3), round(s["rt_apex"], 4)))
            if r is None:
                cls = "not scored"
            elif r["class"] == "unexplained":
                cls = "unexplained"
            elif r["class"] == "target":
                cls = "target"
            else:
                cls = "explained"
            yield sc["number"], cls, s


def main():
    kind, root = sys.argv[1], sys.argv[2]
    tab = collections.defaultdict(list)
    n_sp = collections.Counter()
    one = collections.Counter()
    for _run, cls, s in (real if kind == "real" else pep)(root):
        cc = s.get("charge_check") or {}
        if cc.get("method") != "isotope peaks" or cc.get("status") != "tested":
            continue
        n_sp[cls] += 1
        sts = cc["states"]
        conf = [z for z, st in sts.items() if st.get("status") in ("confirmed", "reference")]
        for _z, st in sts.items():
            g = group(st)
            if g is None or "evidence" not in st:
                if g is not None:
                    tab[(cls, g + " (no reading)")].append(None)
                continue
            follows = bool(st.get("apex")) and (st.get("trace_r") or 0) >= 0.7
            tab[(cls, g)].append((st["evidence"], st["sure_missing"], st["strength"], follows,
                                  st.get("found"), st.get("expected_found"), len(conf)))
    print(f"species tested by isotope peaks: {dict(n_sp)}\n")
    print("| class | verdict now | states | evidence q25 / median / q75 | with a sure peak missing | "
          + " | ".join(f"reading passes at {t:g}" for t in TAUS) + " | trace follows, passes at 3 |")
    print("| --- | --- | --- | --- | --- |" + " --- |" * (len(TAUS) + 1))
    order = ["confirmed", "share", "heights", "trace", "no signal", "other"]
    for cls in sorted({k[0] for k in tab}):
        for g in order:
            v = [x for x in tab.get((cls, g), []) if x is not None]
            if not v:
                continue
            ev = np.array([x[0] for x in v])
            sm = np.array([x[1] for x in v])
            fo = np.array([x[3] for x in v])
            q = np.percentile(ev, [25, 50, 75])
            passes = [int(((ev >= t) & (sm == 0)).sum()) for t in TAUS]
            print(f"| {cls} | {g} | {len(v)} | {q[0]:.1f} / {q[1]:.1f} / {q[2]:.1f} | {int((sm > 0).sum())} | "
                  + " | ".join(str(p) for p in passes)
                  + f" | {int(((ev >= 3) & (sm == 0) & fo).sum())} of {int(fo.sum())} |")
        for g in order:
            k = (cls, g + " (no reading)")
            if k in tab:
                print(f"| {cls} | {g}, no reading | {len(tab[k])} | | | | | | |")
    # strength bands: found against expected_found
    print("\n| strength (tallest expected peak / floor) | states | share of strong peaks found, mean | expected, mean | confirmed now |")
    print("| --- | --- | --- | --- | --- |")
    allv = [(x, g) for (c, g), v in tab.items() for x in v if x is not None]
    bands = [(0, 1), (1, 2), (2, 4), (4, 10), (10, 100), (100, 1e12)]
    for lo, hi in bands:
        v = [(x, g) for x, g in allv if lo <= x[2] < hi and x[4] is not None]
        if v:
            print(f"| {lo:g} to {hi:g} | {len(v)} | {np.mean([x[4] for x, _ in v]):.2f} | "
                  f"{np.mean([x[5] for x, _ in v]):.2f} | {sum(g == 'confirmed' for _, g in v)} |")


main()
