"""screen8.py: item 8, step 1. On runs 6 and 7, per method and per prototype (none, U1, U2, U1+U2): is the
8130 Da row reported (a species within 2.5 Da of 8130.4 at 13.6-14.3 min that is not an identified adduct form),
how (decoder species kept apart / profile split by the reader / profile split on decoder evidence U1 or U2), and
the PO row (within 2.5 Da of 8247.9 at 13.6-14.2 min); the run's species count; every split the run makes on
decoder evidence.    python -I -B screen8.py [--splits]"""
import json
import sys
from pathlib import Path

D = Path("$SP/sw086/pre014/out")
METHODS = (("comb", "base"), ("gw5", "base"), ("gw5", "A"), ("gc5", "base"), ("gc5", "A"), ("gc5", "h"))
VARS = (("none", ""), ("U1", "@u1"), ("U2", "@u2"), ("U1+U2", "@u12"), ("U1+U2+U3", "@u123"))


def path(est, cfg, suf, k):
    if not suf and cfg == "base":
        return D / f"rda_ref/{est}/run{k}/results.json"
    return D / f"rda/{est}_{cfg}{suf}/run{k}/results.json"


def how(d, s):
    if s.get("isobaric_with") is None:
        return "decoder species"
    for o in d.get("adduct_profile_checks", []):
        if o.get("species") == s["id"] and o.get("outcome") == "split":
            ev = o.get("decoder_evidence")
            return f"split, {ev['rule']}" if ev else "split, reader"
    return "split"


def cell(d, m0, lo, hi):
    hit = [s for s in d["species"] if abs((s.get("mass_average") or s["mass"]) - m0) <= 2.5 and lo <= s["rt_apex"] <= hi
           and s.get("adduct_form_of") is None]
    if not hit:
        return "**no**"
    return "; ".join(f"{s.get('mass_average') or s['mass']:.2f}@{s['rt_apex']:.2f} ({how(d, s)})" for s in hit)


splits = "--splits" in sys.argv
if not splits:
    print("| method | prototype | run 6: 8130 Da row | run 6: PO row (8247.85 Da) | run 6 species | run 7: 8130 Da row | run 7: PO row (8246.49 Da) | run 7 species |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
for est, cfg in METHODS:
    for lab, suf in VARS:
        cells = []
        for k in (6, 7):
            p = path(est, cfg, suf, k)
            if not p.exists():
                cells += ["-", "-", "-"]
                continue
            d = json.loads(p.read_text())
            if splits:
                for o in d.get("adduct_profile_checks", []):
                    if o.get("decoder_evidence"):
                        ev = o["decoder_evidence"]
                        print(f"| {est.upper()} {cfg} | {lab} | {k} | {o['parent_mass']:.2f} Da {o['form']} | {o['outcome']} | {o.get('mass', 0):.2f} Da at "
                              f"{o.get('excess_apex', 0):.2f} min | {o.get('percent_of_run', 0):.2f} | {100 * o.get('share_of_form', 0):.0f} | {o.get('z_remainder', 0):.1f} | "
                              f"{o.get('ratio', 0):.1f} | {(o.get('confirmation') or {}).get('n')} | {ev['rule']}: {ev['mass']:.2f} Da, {ev['n_charges']} charge states | "
                              f"{o.get('candidate_reason', '')} |")
                continue
            cells += [cell(d, 8130.4, 13.6, 14.3), cell(d, 8247.9, 13.6, 14.2), str(d["n_species"])]
        if not splits:
            print(f"| {est.upper()} {cfg} | {lab} | " + " | ".join(cells) + " |")
