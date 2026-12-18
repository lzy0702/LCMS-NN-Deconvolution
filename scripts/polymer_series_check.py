"""Check the polymer series analysis (``polymer``, :mod:`lcmsdeconv.features.polymer`) against
the truth of synthetic polymer runs (:mod:`lcmsdeconv.synth.polymer`).

Each run is processed with its bundled method and the polymer named (or none, for the scan); each
true series is matched to the reported series of its end group read with the method's charge
carrier, and its number- and weight-average masses (Mn, Mw) and chain-length range, or for a
copolymer its mean composition, are set against the truth. The settings:

    peg_nh4    PEG (Poisson, mean 20 EO) and mPEG (14 EO) carried by NH4+ (polymer_nh4_pos)
    peg_h      PEG of mean 30 EO carried by protons (polymer_pos)
    ps80_nh4   polysorbate-80-like: POE sorbitan, its monooleate and POE isosorbide monooleate,
               mean 20 EO, carried by NH4+ (polymer_nh4_pos, polysorbate80)
    poloxamer  EO/PO random copolymer oligomers (means 10 and 6) carried by NH4+
    plga       LA/GA oligomers (means 8 and 8) carried by protons (polymer_pos, plga)
    ppg_scan   PPG (mean 12 PO) carried by NH4+, no polymer named: the scan must find it

    python scripts/polymer_series_check.py --cases peg_nh4,peg_h,ps80_nh4,poloxamer,plga,ppg_scan --seeds 1-3

``--model PATH.onnx`` reads the charges with a trained network instead of the comb.

prints, per setting and series, the relative errors of Mn and Mw (mean and largest over the
seeds), the chain lengths found against the true ones, and the copolymers' composition error.
The amounts are the synthetic signal: the check measures what the analysis reads from the
species, not electrospray's unequal response, which the synthetic runs do not model.
"""

from __future__ import annotations

import argparse

import numpy as np

from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.core.method import Method
from lcmsdeconv.process import process_run
from lcmsdeconv.synth.polymer import (
    Chain,
    copolymer_counts,
    poisson_counts,
    render_polymer_run,
    single_counts,
)

EO, PO, LA, GA = "C2H4O", "C3H6O", "C3H4O2", "C2H2O2"


def _cases() -> dict:
    """setting -> (method, polymer named, chains, carriers, m/z range)"""
    nh4 = {"NH4": 0.85, "H": 0.15}
    return {
        "peg_nh4": ("polymer_nh4_pos", "peg", [
            Chain("PEG", "H2O", (EO,), single_counts(poisson_counts(20)), rt=2.0,
                  rt_per_unit=0.01),
            Chain("mPEG", "CH4O", (EO,), single_counts(poisson_counts(14)), amount=0.4, rt=2.5,
                  rt_per_unit=0.01)], nh4, (150, 2000)),
        "peg_h": ("polymer_pos", "peg", [
            Chain("PEG", "H2O", (EO,), single_counts(poisson_counts(30)), rt=2.0,
                  rt_per_unit=0.01)], {"H": 1.0}, (150, 2000)),
        "ps80_nh4": ("polymer_nh4_pos", "polysorbate80", [
            Chain("POE sorbitan", "C6H12O5", (EO,), single_counts(poisson_counts(20)), rt=1.5,
                  rt_per_unit=0.005),
            Chain("POE sorbitan monooleate", "C24H44O6", (EO,),
                  single_counts(poisson_counts(20)), amount=0.8, rt=3.0, rt_per_unit=0.005),
            Chain("POE isosorbide monooleate", "C24H42O5", (EO,),
                  single_counts(poisson_counts(20)), amount=0.3, rt=3.4, rt_per_unit=0.005)],
            nh4, (150, 2200)),
        "poloxamer": ("polymer_nh4_pos", "poloxamer", [
            Chain("poloxamer", "H2O", (EO, PO), copolymer_counts(10, 6), rt=2.0,
                  rt_per_unit=0.01)], nh4, (150, 2000)),
        "plga": ("polymer_pos", "plga", [
            Chain("PLGA", "H2O", (LA, GA), copolymer_counts(8, 8), rt=2.0, rt_per_unit=0.01)],
            {"H": 1.0}, (150, 2000)),
        "ppg_scan": ("polymer_nh4_pos", None, [
            Chain("PPG", "H2O", (PO,), single_counts(poisson_counts(12)), rt=2.0,
                  rt_per_unit=0.01)], nh4, (150, 2000)),
    }


def _seeds(text: str) -> list[int]:
    if "-" in text:
        a, b = text.split("-")
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in text.split(",")]


def _truth(olig: list[dict], name: str) -> dict:
    o = [x for x in olig if x["series"] == name]
    a = np.array([x["amount"] for x in o], float)
    m = np.array([x["average_mass"] for x in o], float)
    comp = np.array([x["composition"] for x in o], float)
    return {"mn": float((a * m).sum() / a.sum()), "mw": float((a * m * m).sum() / (a * m).sum()),
            "n": (int(min(x["n"] for x in o)), int(max(x["n"] for x in o))),
            "composition": list((comp * a[:, None]).sum(0) / a.sum())}


def check(case: str, seed: int, model_path: str | None = None) -> list[dict]:
    method_name, polymer, chains, carriers, mz_range = _cases()[case]
    m = Method.load(method_name)
    m.polymer.polymer = polymer
    run, olig = render_polymer_run(chains, m.instrument, np.random.default_rng(seed),
                                   carriers=carriers, mz_range=mz_range)
    res = process_run(run, m, model_path=model_path)
    series = (res.polymer or {}).get("series") or []
    out = []
    for ch in chains:
        t = _truth(olig, ch.name)
        want = Formula(ch.end)
        got = [s for s in series if s.get("end_group") and not s.get("ion_form")
               and Formula(s["end_group"]["formula"] or {}) == want]
        row = {"case": case, "seed": seed, "series": ch.name, "found": bool(got),
               "truth": t, "scan": bool((res.polymer or {}).get("scan")),
               "n_species": len(res.species)}
        if got:
            s = max(got, key=lambda s: s["amount"])
            row.update({"mn_err": s["mn"] / t["mn"] - 1, "mw_err": s["mw"] / t["mw"] - 1,
                        "n": (s.get("n_min"), s.get("n_max")),
                        "composition": s.get("mean_composition"),
                        "forms": len(s.get("forms") or [])})
        out.append(row)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cases", default=",".join(_cases()))
    ap.add_argument("--seeds", default="1-3")
    ap.add_argument("--model", default=None, help="a charge network (.onnx); default the comb")
    args = ap.parse_args()
    for case in args.cases.split(","):
        rows = [r for seed in _seeds(args.seeds) for r in check(case, seed, args.model)]
        for name in dict.fromkeys(r["series"] for r in rows):
            rs = [r for r in rows if r["series"] == name]
            ok = [r for r in rs if r["found"]]
            line = (f"{case:10s} {name:28s} found {len(ok)}/{len(rs)}"
                    f"  species/run {np.mean([r['n_species'] for r in rs]):.0f}")
            if ok:
                mn = [abs(r["mn_err"]) for r in ok]
                mw = [abs(r["mw_err"]) for r in ok]
                line += (f"  |Mn err| mean {100 * np.mean(mn):.2f} % max {100 * max(mn):.2f} %"
                         f"  |Mw err| mean {100 * np.mean(mw):.2f} % max {100 * max(mw):.2f} %")
                r0 = ok[0]
                line += f"  n {r0['n'][0]}-{r0['n'][1]} (true {r0['truth']['n'][0]}-{r0['truth']['n'][1]})"
                if r0.get("composition"):
                    err = np.max([np.abs(np.array(r["composition"])
                                         - np.array(r["truth"]["composition"])) for r in ok])
                    line += f"  composition err max {err:.2f} units"
                line += f"  ion-form series {sum(r['forms'] for r in ok)}"
            print(line, flush=True)


if __name__ == "__main__":
    main()
