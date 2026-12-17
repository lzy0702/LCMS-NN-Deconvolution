"""Quantify a co-eluting impurity two ways on synthetic runs: the processing chain's per-frame
template fit and an extracted-ion-chromatogram (XIC) integration, both against the truth.

Each run holds one peptide and one impurity of it, rendered as the synthesiser renders any run
(isotopologue sticks on a profile m/z axis of the method's analyser, Poisson and electronic
noise, the same charge distribution for both), with the impurity's apex ``--offsets`` minutes
after the main peak's and its amount ``--ratios`` of the main's. No adducts are rendered, so
that the only overlap is the two compounds' own isotope peaks.

The chain's share is the impurity's area over the sum of both species' areas (results.json
``impurities``, base form) where it reports the impurity as a species of its own; where the two
are reported as one species, the isotope-pattern share is the one-dalton-heavier form's share
that the species' isotope teeth give (results.json ``isotope_blends``,
:func:`lcmsdeconv.deconv.mono.plus1_blend`). The XIC share integrates, for each compound and charge state, the
signal within ``--xic-ppm`` of the m/z of its most abundant isotopologue over the whole run,
sums the charge states, and divides the same way: the usual extracted-ion quantitation of a
known impurity. Both are set against the true share (the rendered amounts).

    python scripts/coelution_quant.py --out docs/figures/coelution_quant.md
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np

from lcmsdeconv.chem.elements import PROTON_MASS
from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.chem.isotopes import isotope_pattern
from lcmsdeconv.core.method import Method
from lcmsdeconv.core.model import Run, Spectrum
from lcmsdeconv.process import process_run
from lcmsdeconv.synth.chromatography import RUN_GAIN, _threshold_profile, emg
from lcmsdeconv.synth.compounds import peptide_formula
from lcmsdeconv.synth.render import ComponentInstance, Scene, build_sticks, render_profile
from lcmsdeconv.synth.spec import Compound

#: the peptide: 19 residues, 2.2 kDa, with the Asn, Met and Gly the impurities need
SEQUENCE = "GLMNVEKTFGSQYRWLAHG"
#: impurity: (label, composition change)
IMPURITIES = {
    "deamidation (N->D, +0.984 Da)": ("O", "NH"),
    "oxidation (Met, +15.995 Da)": ("O", ""),
    "des-Gly (-57.021 Da)": ("", "C2H3NO"),
}
CHARGES = {2: 0.3, 3: 0.5, 4: 0.2}
METHOD = "qtof_rplc_pos_peptide"


def _formula(base: Formula, gain: str, loss: str) -> Formula:
    f = base
    if gain:
        f = f + Formula(gain)
    if loss:
        f = f - Formula(loss)
    return f


def _compound(f: Formula, name: str) -> Compound:
    pat = isotope_pattern(f, 1e-5)
    return Compound(float(pat.average_mass), "peptide", pat, name=name)


def render(main: Compound, imp: Compound, ratio: float, offset_min: float,
           instrument: InstrumentModel, rng: np.random.Generator, height: float = 2e6,
           sigma: float = 0.05, rate_hz: float = 2.0, rt: float = 2.0) -> Run:
    """One run: ``main`` at ``rt`` and ``imp`` ``offset_min`` later, ``ratio`` of its amount."""
    times = np.arange(rt - 1.0, rt + 1.0 + offset_min, 1.0 / (60.0 * rate_hz))
    prof_main = emg(times, rt, sigma, 0.0)
    prof_imp = emg(times, rt + offset_min, sigma, 0.0)
    mzs = [(c.mass + z * PROTON_MASS) / z for c in (main, imp) for z in CHARGES]
    axis = instrument.profile_axis(max(100.0, min(mzs) - 20.0), max(mzs) + 20.0)
    spectra = []
    for i, t in enumerate(times):
        comps = [ComponentInstance(main, height * float(prof_main[i]), dict(CHARGES), {}),
                 ComponentInstance(imp, height * ratio * float(prof_imp[i]), dict(CHARGES), {})]
        comps = [c for c in comps if c.intensity > 1e-3]
        if comps:
            prof = render_profile(build_sticks(Scene(comps, 1, None)), axis, instrument)
        else:
            prof = np.zeros(axis.size)
        prof = rng.poisson(np.clip(prof / RUN_GAIN, 0, None)).astype(np.float64) * RUN_GAIN
        prof += np.abs(rng.normal(0, 1.5, axis.size))
        mz, inten = _threshold_profile(axis, prof, 8.0)
        spectra.append(Spectrum(mz, inten.astype(np.float32), float(t), 1, 1, f"scan={i + 1}", i,
                                True))
    return Run(spectra, {}, name="coelution", source="synthetic",
               meta={"mode": "rplc", "esi_mode": "positive"})


def xic_area(run: Run, compound: Compound, tol_ppm: float) -> float:
    """The compound's most abundant isotopologue, extracted at each charge state within
    ``tol_ppm`` and summed over the run (trapezoids over time) and the charge states."""
    pat = compound.pattern
    top = float(np.asarray(pat.masses)[int(np.argmax(pat.abundances))])
    total = 0.0
    times = np.array([s.rt for s in run.spectra])
    for z in CHARGES:
        mz = (top + z * PROTON_MASS) / z
        lo, hi = mz * (1 - tol_ppm * 1e-6), mz * (1 + tol_ppm * 1e-6)
        trace = np.array([float(s.intensity[(s.mz >= lo) & (s.mz <= hi)].sum())
                          for s in run.spectra])
        total += float(np.trapezoid(trace, times * 60.0))
    return total


def blend_share(result, main: Compound, tol_ppm: float = 20.0):
    """The one-dalton-heavier share the chain reports on the species at the main's
    monoisotopic mass (``isotope_blends``), or None."""
    for row in result.isotope_blends or []:
        m = row.get("mass_mono") or row.get("mass_read")
        if m is not None and abs(float(m) - main.mono_mass) / main.mono_mass * 1e6 <= tol_ppm:
            return float(row["share"])
    return None


def chain_areas(result, main: Compound, imp: Compound, tol_ppm: float = 20.0):
    """The areas of the chain's species at the two compounds' monoisotopic masses (base form),
    or None for one the chain did not report."""
    def area(c: Compound):
        best = None
        for row in result.impurities or []:
            m = row.get("mass_mono") or row.get("mass")
            if m is None or row.get("area") is None:
                continue
            ppm = abs(float(m) - c.mono_mass) / c.mono_mass * 1e6
            if ppm <= tol_ppm and (best is None or ppm < best[0]):
                best = (ppm, float(row["area"]))
        return None if best is None else best[1]
    return area(main), area(imp)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ratios", default="0.01,0.05,0.2")
    ap.add_argument("--offsets", default="0,0.1", help="impurity apex after the main's, min")
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--xic-ppm", type=float, default=10.0)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    ratios = [float(x) for x in args.ratios.split(",")]
    offsets = [float(x) for x in args.offsets.split(",")]

    method = Method.load(METHOD)
    instrument = method.instrument
    base = peptide_formula(SEQUENCE)
    main_c = _compound(base, SEQUENCE)
    rows = []
    t0 = time.time()
    for label, (gain, loss) in IMPURITIES.items():
        imp_c = _compound(_formula(base, gain, loss), label)
        for off in offsets:
            for ratio in ratios:
                true = 100.0 * ratio / (1.0 + ratio)
                chain, blend, xic, missed = [], [], [], 0
                for seed in range(args.seeds):
                    rng = np.random.default_rng(1000 * seed + int(ratio * 1e4))
                    run = render(main_c, imp_c, ratio, off, instrument, rng)
                    res = process_run(run, method, model_path="comb")
                    a_main, a_imp = chain_areas(res, main_c, imp_c)
                    if a_main and a_imp:
                        chain.append(100.0 * a_imp / (a_main + a_imp))
                    else:
                        missed += 1
                    b = blend_share(res, main_c)
                    if b is not None:
                        blend.append(100.0 * b)
                    x_main = xic_area(run, main_c, args.xic_ppm)
                    x_imp = xic_area(run, imp_c, args.xic_ppm)
                    xic.append(100.0 * x_imp / (x_main + x_imp))
                rows.append({"impurity": label, "offset": off, "true": true,
                             "chain": chain, "missed": missed, "blend": blend, "xic": xic})
                print(f"{label:32s} dt={off:4.2f} true={true:5.2f}% "
                      f"chain={np.mean(chain) if chain else float('nan'):6.2f}% "
                      f"(missed {missed}) blend={np.mean(blend) if blend else float('nan'):6.2f}% "
                      f"({len(blend)} runs) xic={np.mean(xic):6.2f}%", flush=True)
    text = markdown(rows, args, instrument, time.time() - t0)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)


def _cell(values: list[float], none: str = "not reported") -> str:
    if not values:
        return none
    if len(values) == 1:
        return f"{values[0]:.2f}"
    return f"{np.mean(values):.2f} ± {np.std(values, ddof=1):.2f}"


def markdown(rows: list[dict], args, instrument: InstrumentModel, seconds: float) -> str:
    out = [f"Peptide {SEQUENCE} ({peptide_formula(SEQUENCE)}), charges "
           f"{', '.join(f'{z}+ {f:.0%}' for z, f in CHARGES.items())}; {instrument.kind} "
           f"R {instrument.resolution:.0f}; method `{METHOD}`; {args.seeds} seeds per row; XIC of "
           f"the most abundant isotopologue, ±{args.xic_ppm:g} ppm, charge states summed. "
           f"Shares in % of main + impurity (mean ± s.d.).", "",
           "| impurity | apex after main (min) | true | template fit (separate species) "
           "| runs without it | isotope pattern (+1 Da share) | XIC |",
           "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        blend = _cell(r["blend"], "-")
        if r["blend"] and len(r["blend"]) < args.seeds:
            blend += f" ({len(r['blend'])} of {args.seeds} runs)"
        out.append(f"| {r['impurity']} | {r['offset']:g} | {r['true']:.2f} | {_cell(r['chain'])} "
                   f"| {r['missed']} | {blend} | {_cell(r['xic'])} |")
    out += ["", f"({seconds:.0f} s)"]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    main()
