"""Check the signal decoy false discovery estimate (``deconvolution.decoy_fdr``) against the truth
of synthetic runs.

Each run is processed with the decoy estimate on, its species are matched one-to-one to the
truth (within 1.5 Da or 100 ppm, 0.5 min: a species read a little off its true mass is a mass
error, not a false species), and the run's estimate is set against its true proportion of
unmatched species. Four realistic settings, each with its bundled method at the method's
resolving power:

    protein   proteins of 12-40 kDa (rplc_pos_protein)
    peptide   resin-made peptides of 0.8-6 kDa with the impurities of their synthesis, the synth
              command's peptide preset (qtof_rplc_pos_peptide)
    dna       DNA of 4-12 kDa charged as in real ion-pairing runs (iprp_neg_oligo)
    rna       phosphorothioate RNA of 4-12 kDa, likewise (iprp_neg_oligo)

    python scripts/decoy_fdr_check.py --cases protein,peptide,dna,rna --seeds 1-8

prints, per setting, the species, the false species and the decoys over all runs, the pooled true
proportion and estimate, the mean per-run absolute difference, and the true proportion among the
species whose q-value is at most 0.05 and 0.2.
"""

from __future__ import annotations

import argparse
import statistics

import numpy as np

from lcmsdeconv.core.method import Method
from lcmsdeconv.diagnostics import match_species, reported_species, truth_components
from lcmsdeconv.process import process_run
from lcmsdeconv.synth.chromatography import generate_run
from lcmsdeconv.synth.compounds import ClassConfig
from lcmsdeconv.synth.config import SynthConfig

#: setting -> (class, mode, polarity, method, chromatographic peaks, SynthConfig settings)
CASES = {
    "protein": (ClassConfig("peptide", (12000.0, 40000.0)), "rplc", 1, "rplc_pos_protein", 2, {}),
    "peptide": (ClassConfig("peptide", (800.0, 6000.0), extra={"synthesis": "spps"}), "rplc", 1,
                "qtof_rplc_pos_peptide", 3,
                {"instrument_kind": "tof", "resolution_range": (40000.0, 50000.0)}),
    "dna": (ClassConfig("dna", (4000.0, 12000.0)), "iprp", -1, "iprp_neg_oligo", 3,
            {"oligo_real_like_prob": 1.0}),
    "rna": (ClassConfig("ps_rna", (4000.0, 12000.0)), "iprp", -1, "iprp_neg_oligo", 3,
            {"oligo_real_like_prob": 1.0}),
}
#: a species within this much of a true mass is that species (a mass error at worst)
MATCH_DA = 1.5


def one_run(case: str, seed: int) -> dict:
    cls, mode, pol, method_name, n_peaks, extra = CASES[case]
    method = Method.load(method_name)
    res = float(method.instrument.resolution)
    settings = {"resolution_range": (res, res)} | extra
    cfg = SynthConfig(classes=[cls], mode=mode, polarity=pol, **settings)
    run, truth = generate_run(cfg, np.random.default_rng(seed), n_peaks=n_peaks,
                              rt_range=(0.5, 1.3 + 0.3 * n_peaks), scan_rate_hz=1.0)
    for k in method.integration:
        method.integration[k].slope_sensitivity = 1.0
    method.deconvolution.decoy_fdr = True
    result = process_run(run, method, model_path="comb")
    species = reported_species(result.species)
    rows = [{"mass": float(s.mass), "mass_average": s.mass_average,
             "rt_apex": float(s.time[int(np.argmax(s.intensity))]) if len(s.time) else 0.0}
            for s in species]
    matched = {m.species_index for m in match_species(rows, truth_components(truth.to_dict()),
                                                      tol_da=MATCH_DA)}
    rec = result.decoy_fdr or {"n_decoys": 0, "q_values": {}}
    qs = rec.get("q_values") or {}
    return {"n": len(species), "false": len(species) - len(matched),
            "decoys": int(rec.get("n_decoys") or 0),
            "q": [(float(qs.get(str(int(s.id)), 1.0)), i in matched)
                  for i, s in enumerate(species)]}


def seeds_of(text: str) -> list[int]:
    out: list[int] = []
    for part in text.split(","):
        a, _, b = part.partition("-")
        out.extend(range(int(a), int(b or a) + 1))
    return out


def _at(runs: list[dict], qmax: float) -> str:
    """The true proportion of false species among those at q <= ``qmax``, and their number."""
    sel = [ok for r in runs for q, ok in r["q"] if q <= qmax]
    return f"{sum(1 for ok in sel if not ok) / len(sel):.2f} ({len(sel)})" if sel else "-"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cases", default="protein,peptide,dna,rna")
    ap.add_argument("--seeds", default="1-8")
    args = ap.parse_args(argv)
    print("| setting | runs | species | false | decoys | true proportion | estimate | "
          "mean per-run difference | true proportion at q <= 0.05 | at q <= 0.2 |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for case in args.cases.split(","):
        runs = [one_run(case, s) for s in seeds_of(args.seeds)]
        n = sum(r["n"] for r in runs)
        f = sum(r["false"] for r in runs)
        d = sum(r["decoys"] for r in runs)
        diff = statistics.mean(abs(min(1.0, r["decoys"] / r["n"]) - r["false"] / r["n"])
                               for r in runs if r["n"])

        print(f"| {case} | {len(runs)} | {n} | {f} | {d} | {f / max(n, 1):.2f} | "
              f"{min(1.0, d / max(n, 1)):.2f} | {diff:.2f} | {_at(runs, 0.05)} | "
              f"{_at(runs, 0.2)} |", flush=True)


if __name__ == "__main__":
    main()
