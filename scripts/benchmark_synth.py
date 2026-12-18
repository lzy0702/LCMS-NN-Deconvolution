"""Benchmark the full chain on synthetic runs with known truth.

Each run is scored one-to-one against its truth, every missed true species is traced to the
stage where it was lost, and every unmatched reported species is classified (charge harmonic,
adduct-shifted copy, mass error, unexplained). Results are pooled per preset and written as
Markdown and, optionally, JSON.

The charge assignment can be swapped to measure the rest of the chain in isolation:

    --predictor comb            deterministic estimator (the default without a model)
    --predictor comb-ladder     the estimator without resolved-isotope charge evidence
    --predictor oracle          perfect per-bin charges: the ceiling of everything downstream
    --predictor confused:0.9    oracle with 10 % of charge envelopes relabelled 2z, z/2, z+/-1
    --predictor model.onnx      a trained network

and the generator can be switched between its default (realistic adduct load, impurities
sharing their parent's charge envelope), ``legacy`` (per-charge adduct propensity up to 0.15
and independent impurity envelopes, as earlier versions generated) and ``heavy`` (a per-ion
adduct load up to 1.0 of every type, as a stress test).

Two validation presets are built by generators of their own (:func:`make_run`; neither is in the
default preset list):

* ``oligo_iprp_centroid``: the ``oligo_iprp`` run of the same seed with every scan centroided
  (local maxima of each profile scan, ``chem.instrument.centroid_profile``): the centroided input
  that resolved-isotope readings must also handle.
* ``oligo_rda``: phosphorothioate DNA on a flat time-of-flight analyser (R 15 000), the
  ``rda_iprp_neg_oligo`` method with its lock mass off (:func:`make_oligo_rda_run`): TPAO ladders;
  a family of adduct forms one, two or a combination of a +177.16 Da unit of unknown composition
  above each parent (+177.16, +177.16+H2O, +TPAO+177.16, 2 x 177.16) whose share of the parent's
  base form is U-shaped in the parent's height (the one-unit form 0.03-0.3 at the top, up to 3 x on
  the flanks; the other states scaled from it, every state at most 0.3 at the top);
  real species 177.22 and 195.23 Da above a parent (0.02-1.0 x the parent, one of the two at
  0.5-1.0 x in every run; 0-1.5 elution widths apart); real species isobaric with a parent's +TPAO,
  +2Na and +177.16 columns (0-2 elution widths apart); and a UV trace in absorbance units (20 Hz,
  1e-5 AU point noise) with a void, a column-wash hump, a broad or narrow main elution, a lumpy
  single-species band and an impurity with UV but weak ions. ``RunTruth.to_dict()["oligo_rda"]``
  lists every rendered form, related species and UV peak, so that identification, splits and the UV
  purity can be checked against it; the truth object also keeps each UV peak's noise-free trace
  (``uv_traces``). The generator's own settings (``--generator``) do not apply to it.

Five more presets (none a default) hold spectra unlike those the charge networks were trained
on, to measure a network against the comb outside its training:

* ``long_rna``: a guide-RNA-sized RNA (28-36 kDa) and its impurities on a time-of-flight
  instrument, the ``iprp_neg_long_rna`` method.
* ``mab_tof``: an intact antibody (145-150 kDa, denatured) whose co-eluting forms are its Fc
  glycoform pairs and its C-terminal lysine variant (:data:`MAB_FORMS`), the
  ``rplc_pos_protein`` method.
* ``adc_tof``: the same antibody carrying 0-8 payloads of one mass (a lysine-linked
  conjugate: the drug-to-antibody ratio Poisson, truncated at 8), each with the three main
  glycoform pairs (:data:`ADC_FORMS`).
* ``mab_native``: ``mab_tof``'s antibody sprayed native (low charges, high m/z), the
  ``sec_native`` method.
* ``peptide_unit``: ``peptide_qtof``'s resin-made peptides at unit resolution (resolving power
  1 200-2 000, the regime of a triple quadrupole's or an ion trap's full scan), the peptide
  method told so.

The antibody presets replace the generator's random impurities by these forms
(:func:`antibody_forms`): their masses and amounts are relative to the main form, which is the
antibody mass the class range draws (for the conjugate, its most abundant drug load).
"""

from __future__ import annotations

import argparse
import inspect
import json
import math
import time
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from unittest import mock

import numpy as np

from lcmsdeconv.chem.adducts import ADDUCTS, Adduct, AdductLibrary, AdductState, register_adduct
from lcmsdeconv.chem.classes import class_isotope_pattern, get_class
from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.core._compat import trapezoid
from lcmsdeconv.core.method import Method
from lcmsdeconv.diagnostics import (
    attribute_losses,
    classify_false_species,
    confused_oracle_predictor,
    match_species,
    oracle_predictor,
    summarize_losses,
    truth_components,
)
from lcmsdeconv.evaluate import DETECTABLE_COUNTS, TIERS, score_species
from lcmsdeconv.process import process_run
from lcmsdeconv.synth.chromatography import RunTruth, emg, generate_run
from lcmsdeconv.synth.compounds import ClassConfig
from lcmsdeconv.synth.config import SynthConfig
from lcmsdeconv.synth.spec import Compound

_OLIGO_IPRP = (dict(classes=[ClassConfig("ps_rna", (5000.0, 20000.0))], mode="iprp",
                    polarity=-1, instrument_kind="tof",
                    resolution_range=(20000.0, 40000.0)), "iprp_neg_oligo")
PRESETS = {
    "protein_tof": (dict(classes=[ClassConfig("peptide", (8000.0, 80000.0))], mode="rplc",
                         polarity=1, instrument_kind="tof",
                         resolution_range=(20000.0, 40000.0)), "rplc_pos_protein"),
    # resin-made peptides (C-terminal amides, the impurities of their synthesis) at a Q-TOF's
    # resolving power; not in the default preset list
    "peptide_qtof": (dict(classes=[ClassConfig("peptide", (800.0, 6000.0),
                                               extra={"synthesis": "spps"})], mode="rplc",
                          polarity=1, instrument_kind="tof",
                          resolution_range=(40000.0, 50000.0)), "qtof_rplc_pos_peptide"),
    "oligo_iprp": _OLIGO_IPRP,
    "polymer": (dict(classes=[ClassConfig("peg", (1500.0, 12000.0))], mode="polymer",
                     polarity=1, instrument_kind="tof",
                     resolution_range=(20000.0, 40000.0)), "polymer_pos"),
    # resolved isotopes at the resolving power of the real Orbitrap runs (140 000 at m/z 200,
    # the reference m/z of InstrumentModel for Orbitraps), which the decoding method assumes;
    # "_lowres" keeps the 30 000-63 000 this preset first rendered. Neither is in the default
    # preset list
    "oligo_orbitrap": (dict(classes=[ClassConfig("ps_rna", (3000.0, 9000.0))], mode="iprp",
                            polarity=-1, instrument_kind="orbitrap",
                            resolution_range=(120000.0, 160000.0)), "orbitrap_iprp_neg_oligo"),
    "oligo_orbitrap_lowres": (dict(classes=[ClassConfig("ps_rna", (3000.0, 9000.0))], mode="iprp",
                                   polarity=-1, instrument_kind="orbitrap",
                                   resolution_range=(30000.0, 63000.0)), "orbitrap_iprp_neg_oligo"),
    # validation presets with generators of their own (make_run, PRESET_BUILDS); not defaults.
    # oligo_iprp_centroid is the oligo_iprp run centroided: the same entry, and make_run builds it
    # from its base preset's
    "oligo_iprp_centroid": _OLIGO_IPRP,
    # spectra unlike the charge networks' training (see the module docstring); not defaults
    "long_rna": (dict(classes=[ClassConfig("rna", (28000.0, 36000.0),
                                           extra={"lengths_in_range": True})],
                      mode="iprp", polarity=-1,
                      instrument_kind="tof", resolution_range=(20000.0, 40000.0)),
                 "iprp_neg_long_rna"),
    "mab_tof": (dict(classes=[ClassConfig("peptide", (145000.0, 150000.0))], mode="rplc",
                     polarity=1, instrument_kind="tof", resolution_range=(20000.0, 40000.0)),
                "rplc_pos_protein"),
    "adc_tof": (dict(classes=[ClassConfig("peptide", (145000.0, 150000.0))], mode="rplc",
                     polarity=1, instrument_kind="tof", resolution_range=(20000.0, 40000.0)),
                "rplc_pos_protein"),
    "mab_native": (dict(classes=[ClassConfig("peptide", (145000.0, 150000.0))], mode="native",
                        esi_mode="native", polarity=1, instrument_kind="tof",
                        resolution_range=(15000.0, 25000.0)), "sec_native"),
    "peptide_unit": (dict(classes=[ClassConfig("peptide", (800.0, 6000.0),
                                               extra={"synthesis": "spps"})], mode="rplc",
                          polarity=1, instrument_kind="tof",
                          resolution_range=(1200.0, 2000.0)), "qtof_rplc_pos_peptide"),
    "oligo_rda": (dict(classes=[ClassConfig("ps_dna", (6000.0, 10000.0))], mode="iprp", polarity=-1,
                       instrument_kind="tof", resolution_range=(15000.0, 15000.0)),
                  "rda_iprp_neg_oligo"),
}
DEFAULT_PRESETS = ("protein_tof", "oligo_iprp", "polymer")

#: what the validation presets' own generators draw (plain data, so that a benchmark harness can
#: fingerprint it): ``centroid`` the centroiding of every scan of the base preset's run;
#: ``rda`` the layout and ranges of :func:`make_oligo_rda_run`. MS times in minutes; the UV
#: trace is ``rda["uv"]["delay_min"]`` earlier than the ions (a detector before the source).
PRESET_BUILDS: dict[str, dict] = {
    "oligo_iprp_centroid": {"centroid": {"base_preset": "oligo_iprp", "min_snr": 3.0}},
    "oligo_rda": {"rda": {
        "rt_range": (0.5, 12.0), "scan_rate_hz": 1.0, "resolution": 15000.0, "mz_ref": 800.0,
        "class": "ps_dna", "mass_range": (6000.0, 10000.0),
        # group apexes (MS, min) before a jitter of +-rt_jitter, in elution order: the weak-ion
        # impurity inside the sample's elution (between two species groups), the wash hump
        # (uv.wash) after the last group and wholly inside the run; amounts relative to the main
        "apex": {"lumpy": 2.0, "main": 3.8, "conjugates": 5.6, "weak_ions": 6.5, "isobaric": 7.4},
        "rt_jitter": 0.15, "main_height": (5e5, 3e6),
        "amount": {"lumpy": (0.05, 0.2), "conjugates": (0.2, 0.5), "isobaric": (0.2, 0.5),
                   "weak_ions": (0.01, 0.03)},
        "weak_ion_efficiency": (0.02, 0.05), "max_impurities": 6,
        "impurity_abundance": (1e-3, 5e-2),
        "narrow_fwhm": (0.08, 0.12), "broad_fwhm": (0.3, 1.0), "broad_main_prob": 0.5,
        "tail": (0.0, 0.5),
        # a band of n narrow sub-peaks, drawn again (at most max_draws times) until no single
        # Gaussian fits it within min_misfit of its height
        "lumpy": {"n": 16, "sub_fwhm": 0.06, "spread_sd": (0.04, 0.06), "min_misfit": 0.08,
                  "max_draws": 50},
        # mean adducts per ion at the envelope's mean charge (TPAO ladders, a little Na and K)
        "load": {"TPAO": (0.3, 1.2), "Na": (0.05, 0.3), "K": (0.0, 0.1)},
        "unit_shift": 177.159,  # the +177.16 unit (composition unknown), as a mass shift
        # share of the base form at the parent's top: the one-unit form drawn in form_top, the
        # others scaled from it (+H2O by form_water_ratio, +TPAO by the parent's TPAO step times
        # form_tpao_ratio, two units by its square times form_double_ratio), each at most
        # form_top_cap; up to form_flank times higher on the flanks
        "form_top": (0.03, 0.3), "form_flank": (1.0, 3.0), "form_top_cap": 0.3,
        "form_water_ratio": (0.1, 0.4), "form_tpao_ratio": (0.5, 1.5),
        "form_double_ratio": (0.5, 1.5),
        # real species above the conjugates parent: one strong, one weak per run (the first strong
        # on even seeds, the second on odd seeds), each ratio log-uniform in its range
        "conjugates": (177.22, 195.23),
        "conjugate_ratio": {"strong": (0.5, 1.0), "weak": (0.02, 0.5)}, "conjugate_sep": (0.0, 1.5),
        "isobaric": (("+TPAO", (0.0, 2.0)), ("+2Na", (-0.5, 0.5)), ("+177.16", (-0.5, 0.5))),
        "isobaric_sep": (0.0, 2.0), "isobaric_vs_form": (0.2, 1.0),
        "uv": {"rate_hz": 20.0, "noise_au": 1e-5, "main_height_au": (0.1, 0.4),
               "delay_min": (-0.2, -0.1), "void": {"rt": 0.9, "height_au": (0.2, 0.6),
                                                    "fwhm": (0.1, 0.25)},
               "wash": {"rt": 10.0, "height_au": (0.005, 0.03), "fwhm": (1.0, 1.5)}},
    }},
    # the antibody presets' co-eluting forms (antibody_forms): MAB_FORMS, or for the conjugate
    # ADC_FORMS at every drug load whose share of the most abundant load's is min_share or more
    "mab_tof": {"antibody": {"forms": "mab", "min_share": 1e-3}},
    "mab_native": {"antibody": {"forms": "mab", "min_share": 1e-3}},
    "adc_tof": {"antibody": {"forms": "adc", "payload_da": (950.0, 1350.0),
                             "dar_mean": (2.5, 4.5), "max_dar": 8, "min_share": 1e-3}},
}

#: an IgG1's forms beside G0F/G0F: (name, average mass shift in Da, amount relative to G0F/G0F
#: drawn log-uniform in the range). Hex 162.14, fucose 146.14, Man5 against G0F -228.25 (HexNAc2Hex5
#: against HexNAc4Hex3Fuc), a heavy chain's C-terminal lysine 128.17
MAB_FORMS = (("G0F/G1F", 162.14, (0.6, 1.1)), ("G1F/G1F", 324.28, (0.25, 0.6)),
             ("G1F/G2F", 486.42, (0.05, 0.2)), ("G2F/G2F", 648.56, (0.01, 0.06)),
             ("G0/G0F", -146.14, (0.03, 0.12)), ("Man5/G0F", -228.25, (0.01, 0.05)),
             ("+K", 128.17, (0.03, 0.3)))
#: the glycoform pairs every drug load of the conjugate carries (G0F/G0F at 1)
ADC_FORMS = (("G0F/G0F", 0.0, (1.0, 1.0)), ("G0F/G1F", 162.14, (0.6, 1.1)),
             ("G1F/G1F", 324.28, (0.25, 0.6)))

#: method settings a preset changes after ``Method.load`` (dotted paths)
PRESET_METHOD: dict[str, dict] = {"oligo_rda": {"acquisition.lock_mass_mz": None},
                                  # the regime the run was rendered in
                                  "peptide_unit": {"instrument.resolution": 1500.0}}

GENERATORS = {
    "default": {},
    "legacy": {"adduct_max_lambda": 0.15, "impurity_charge_from_parent": False},
    "heavy": {"adduct_max_per_ion": 1.0},
}


def make_predictor(spec: str, truth, polarity: int, seed: int):
    """(predictor, model_path) for ``process_run``."""
    if spec == "comb-ladder":  # charge-ladder comb only, without resolved-isotope evidence
        from lcmsdeconv.deconv.classical import CombPredictor

        return CombPredictor(z_max=60), None
    if spec == "oracle":
        return oracle_predictor(truth, polarity), None
    if spec.startswith("confused:"):
        return confused_oracle_predictor(truth, polarity, float(spec.split(":", 1)[1]), seed=seed), None
    return None, spec


def preset_method(preset: str) -> Method:
    """The preset's method: ``Method.load`` of its name with :data:`PRESET_METHOD`'s settings."""
    method = Method.load(PRESETS[preset][1])
    for path, value in PRESET_METHOD.get(preset, {}).items():
        obj = method
        *parents, leaf = path.split(".")
        for p in parents:
            obj = getattr(obj, p)
        setattr(obj, leaf, value)
    return method


def make_run(preset: str, seed: int, n_peaks: int = 2, rt_range: tuple[float, float] = (0.5, 3.5),
             scan_rate_hz: float = 1.0, generator: str = "default"):
    """``(run, truth, method, cfg)`` of one synthetic run of ``preset``.

    Presets without an entry in :data:`PRESET_BUILDS` are ``generate_run`` of their settings with
    the seed's generator, exactly as this script always built them. ``oligo_iprp_centroid`` is the
    run of its base preset (the base's settings and method, the same seed and run shape) with every
    scan centroided; ``oligo_rda`` has a layout and an adduct model of its own
    (:func:`make_oligo_rda_run`; ``n_peaks``, ``rt_range`` and ``scan_rate_hz`` do not apply, and a
    generator other than the default is refused)."""
    build = PRESET_BUILDS.get(preset, {})
    base = build["centroid"]["base_preset"] if "centroid" in build else preset
    kw, _method_name = PRESETS[base]
    method = preset_method(base)
    if "rda" in build and generator != "default":
        raise ValueError(f"{preset} has a generator of its own: --generator {generator} does not apply")
    cfg = SynthConfig(**kw, **GENERATORS[generator])
    rng = np.random.default_rng(seed)
    if "rda" in build:
        # one of the two conjugate-like species is strong in every run, the first on even seeds
        run, truth = make_oligo_rda_run(cfg, rng, build["rda"], strong_conjugate=int(seed) % 2)
    elif "antibody" in build:
        # the generator's impurity sampler replaced by the antibody's forms for this run only
        import lcmsdeconv.synth.chromatography as chromatography

        with mock.patch.object(chromatography, "sample_impurities",
                               antibody_forms(build["antibody"])):
            run, truth = generate_run(cfg, rng, n_peaks=n_peaks, rt_range=rt_range,
                                      scan_rate_hz=scan_rate_hz)
    else:
        run, truth = generate_run(cfg, rng, n_peaks=n_peaks, rt_range=rt_range,
                                  scan_rate_hz=scan_rate_hz)
        if "centroid" in build:
            run = centroided(run, float(build["centroid"]["min_snr"]))
    return run, truth, method, cfg


def antibody_forms(spec: dict):
    """A stand-in for the generator's impurity sampler (``sample_impurities``, same arguments)
    that returns an antibody's co-eluting forms, ``(Compound, amount relative to the main
    form)``, each form's mass the main form's plus its shift (average masses, as the generator
    draws them). ``spec["forms"]``: ``"mab"`` gives :data:`MAB_FORMS`; ``"adc"`` gives
    :data:`ADC_FORMS` at every drug load 0..max_dar, the load Poisson with a mean drawn in
    ``dar_mean`` and the payload's mass drawn in ``payload_da``, the main form being the most
    abundant load's G0F/G0F. Forms below ``min_share`` of the main are left out."""

    def forms(rng, parent, parent_id, max_impurities=0, abundance_range=(0.0, 0.0)):
        def amount(lohi):
            lo, hi = lohi
            return float(lo) if lo == hi else float(np.exp(rng.uniform(np.log(lo), np.log(hi))))

        if spec["forms"] == "mab":
            shifts = [(name, dm, amount(r)) for name, dm, r in MAB_FORMS]
        else:
            payload = float(rng.uniform(*spec["payload_da"]))
            lam = float(rng.uniform(*spec["dar_mean"]))
            loads = range(int(spec["max_dar"]) + 1)
            p = np.array([math.exp(k * math.log(lam) - lam - math.lgamma(k + 1)) for k in loads])
            main = int(np.argmax(p))
            glyco = [(name, dm, amount(r)) for name, dm, r in ADC_FORMS]
            shifts = [(f"DAR {k} {name}", (k - main) * payload + dm, float(p[k] / p[main]) * g)
                      for k in loads for name, dm, g in glyco if not (k == main and dm == 0.0)]
        out = []
        for name, dm, share in shifts:
            if share < spec["min_share"]:
                continue
            mass = parent.mass + dm
            pat = class_isotope_pattern(mass, parent.compound_class)
            pat = pat.shifted(mass - pat.average_mass)
            out.append((Compound(mass, parent.compound_class, pat, name=f"{parent.name} [{name}]",
                                 parent_id=parent_id, kind="impurity", meta={"delta": dm}),
                        share))
        return out

    return forms


def centroided(run, min_snr: float = 3.0):
    """The run with every profile scan replaced by its centroids (local maxima with parabolic apex
    interpolation, apex heights as intensities, ``is_profile`` False); an empty scan keeps two
    zero points, as the generator writes empty frames. The generator keeps only the profile points
    near signal, so each contiguous stretch of a scan is centroided on its own (a maximum at the
    edge of a stretch is not interpolated across the gap), with the noise level of the whole
    scan."""
    from lcmsdeconv.chem.instrument import centroid_profile, estimate_noise_sigma

    spectra = []
    for s in run.spectra:
        x, y = np.asarray(s.mz, dtype=float), np.asarray(s.intensity, dtype=float)
        mz, height = np.zeros(0), np.zeros(0)
        if x.size >= 3:
            sigma = estimate_noise_sigma(y)
            step = np.diff(np.log(x))
            cut = np.flatnonzero(step > 2.5 * np.median(step)) + 1
            parts = [centroid_profile(xs, ys, sigma, min_snr)[:2]
                     for xs, ys in zip(np.split(x, cut), np.split(y, cut)) if xs.size >= 3]
            if parts:
                mz = np.concatenate([p[0] for p in parts])
                height = np.concatenate([p[1] for p in parts])
        if mz.size == 0:
            mz, height = s.mz[:2].copy(), np.zeros(min(2, s.mz.size))
        # every other field of the scan as it is
        spectra.append(replace(s, mz=np.asarray(mz, dtype=float),
                               intensity=np.asarray(height, dtype=np.float32), is_profile=False,
                               meta=dict(s.meta)))
    return replace(run, spectra=spectra, meta=dict(run.meta))


def _reports(species: list[dict], forms: str) -> list[dict]:
    """The species a reading scores: "merged", every species but those marked as another's
    adduct form (they count with their parent); "separate", all of them (0.1.2's reading)."""
    if forms == "separate":
        return list(species)
    return [s for s in species if s.get("adduct_form_of") is None]


def _score(species: list[dict], truth: dict, forms: str) -> dict:
    """score_species on the species the reading ``forms`` scores (lcmsdeconv before 0.1.3 takes
    no forms argument and scores what it is given)."""
    kw = {"forms": forms} if "forms" in inspect.signature(score_species).parameters else {}
    return score_species(_reports(species, forms), truth, **kw)


def run_one(preset: str, seed: int, args) -> dict:
    run, truth, method, cfg = make_run(preset, seed, n_peaks=args.peaks,
                                       rt_range=(0.5, 0.5 + args.minutes), scan_rate_hz=args.rate,
                                       generator=args.generator)
    if args.single_charge != "auto":
        method.deconvolution.single_charge = args.single_charge == "on"
    predictor, model_path = make_predictor(args.predictor, truth, cfg.polarity, seed)
    trace: list = []
    t0 = time.perf_counter()
    result = process_run(run, method, predictor=predictor, model_path=model_path, trace=trace)
    elapsed = time.perf_counter() - t0
    truth_d = truth.to_dict()
    listed = [s.to_dict() for s in result.species]
    # scored as 0.1.3 scores: a species marked as another's adduct form is no report (counted
    # with its parent); 0.1.2's reading (every species a report) beside it
    species = _reports(listed, "merged")
    scores = _score(listed, truth_d, "merged")
    separate = _score(listed, truth_d, "separate")
    truths = truth_components(truth_d)
    matched = {m.species_index for m in match_species(species, truths)}
    # the method's own adduct library (its mode's adducts with its include and exclude)
    ad = method.deconvolution.adducts
    library = AdductLibrary.from_mode(ad.mode, cfg.polarity, include=ad.include, exclude=ad.exclude)
    false = classify_false_species(species, truths, matched, library.deltas())
    losses = attribute_losses(trace, truth_d, species)
    return {"preset": preset, "seed": seed, "seconds": elapsed, "n_species": len(listed),
            **scores, "false_species": dict(Counter(f["kind"] for f in false)),
            "losses": losses,
            "forms_separate": {"n_predicted": separate.get("n_predicted", 0),
                               "n_matched": separate.get("n_matched", 0)}}


# ------------------------------------------------------------------------------- oligo_rda
#: registry name of the +177.16 Da unit of the oligo_rda preset: a mass shift without a
#: composition (the unit's composition is unknown), registered only while a run is rendered
#: (:func:`make_oligo_rda_run`)
UNIT = "_bench_unit177"


@dataclass(frozen=True)
class _MassShift(Adduct):
    """An adduct known only by its mass shift (the renderer places each adduct state at the
    parent's isotope pattern moved by the state's mass, as it does for every adduct)."""

    shift: float = 0.0

    @property
    def mass(self) -> float:
        return self.shift

    @property
    def avg_mass(self) -> float:
        return self.shift


def _unit(shift: float) -> AdductState:
    """The unit's one-unit state, with ``shift`` registered under :data:`UNIT` (built by keyword:
    the shift is the dataclass's last field, after every field of :class:`Adduct`)."""
    register_adduct(_MassShift(name=UNIT, formula=Formula("C"), category="other", polarity=-1,
                               shift=float(shift)))
    state = AdductState(((UNIT, 1),))
    if abs(state.mass - float(shift)) > 1e-9:
        raise RuntimeError(f"the {UNIT} unit renders at {state.mass} Da, not at {float(shift)}")
    return state


def _gauss(t: np.ndarray, centre: float, fwhm: float) -> np.ndarray:
    return np.exp(-0.5 * ((t - centre) / (fwhm / 2.354820045)) ** 2)


def single_gaussian_misfit(t: np.ndarray, y: np.ndarray) -> float:
    """Largest deviation of the best single Gaussian from the band ``y(t)``, relative to the
    band's height: centres over ``t`` without its first and last 0.1 min, FWHM 0.05-0.3 min,
    height by least squares. The lumpy band's test (a window of +-0.3 min around it)."""
    t, y = np.asarray(t, dtype=float), np.asarray(y, dtype=float)
    top = float(y.max()) if y.size else 0.0
    if top <= 0.0:
        return 0.0
    centres = np.linspace(t[0] + 0.1, t[-1] - 0.1, 61)
    best = np.inf
    for w in np.linspace(0.05, 0.3, 26):
        g = np.exp(-0.5 * ((t[None, :] - centres[:, None]) / (w / 2.354820045)) ** 2)
        amp = (g @ y) / np.einsum("ij,ij->i", g, g)
        best = min(best, float(np.min(np.max(np.abs(y[None, :] - amp[:, None] * g), axis=1))))
    return best / top


def half_height_width(t: np.ndarray, y: np.ndarray) -> float:
    """Time from the first to the last point at or above half the trace's height."""
    idx = np.flatnonzero(np.asarray(y) >= 0.5 * float(np.max(y)))
    return float(t[idx[-1]] - t[idx[0]]) if idx.size else 0.0


@dataclass
class _Elution:
    """A unit-apex elution profile: an exponentially modified Gaussian, or a lumpy band (a sum of
    narrow sub-peaks)."""

    centre: float
    fwhm: float
    tau: float = 0.0
    subs: tuple = ()  # ((offset, weight), ...) of a lumpy band
    sub_fwhm: float = 0.0
    _norm: float = 1.0

    def __post_init__(self):
        reach = 3.0 * self.fwhm + 1.0
        grid = np.linspace(self.centre - reach, self.centre + reach, 4001)
        self._norm = float(self._raw(grid).max()) or 1.0

    def _raw(self, t):
        if self.subs:
            return sum(w * _gauss(t, self.centre + d, self.sub_fwhm) for d, w in self.subs)
        return emg(t, self.centre, self.fwhm / 2.354820045, self.tau)

    def __call__(self, t) -> np.ndarray:
        return self._raw(np.atleast_1d(np.asarray(t, dtype=float))) / self._norm

    def shifted(self, dt: float) -> _Elution:
        return _Elution(self.centre + dt, self.fwhm, self.tau, self.subs, self.sub_fwhm)


def _u(rng: np.random.Generator, lohi) -> float:
    return float(rng.uniform(float(lohi[0]), float(lohi[1])))


def _lumpy_band(rng: np.random.Generator, lp: dict, rate_hz: float):
    """``(subs, spread_sd, misfit, draws)`` of a lumpy band: ``lp["n"]`` sub-peaks of FWHM
    ``lp["sub_fwhm"]`` at offsets N(0, sd), weights 0.5-1.5. A band that a single Gaussian fits
    within ``lp["min_misfit"]`` of its height (:func:`single_gaussian_misfit`, on the UV's time
    step) is drawn again, at most ``lp["max_draws"]`` times; the lumpiest draw is kept."""
    t = np.arange(-0.3, 0.3 + 1e-9, 1.0 / (60.0 * rate_hz))
    best = None
    draws = 0
    while draws < int(lp["max_draws"]):
        draws += 1
        sd = _u(rng, lp["spread_sd"])
        subs = tuple((float(rng.normal(0.0, sd)), _u(rng, (0.5, 1.5)))
                     for _ in range(int(lp["n"])))
        band = sum(w * _gauss(t, d, float(lp["sub_fwhm"])) for d, w in subs)
        misfit = single_gaussian_misfit(t, band)
        if best is None or misfit > best[2]:
            best = (subs, sd, misfit)
        if misfit >= float(lp["min_misfit"]):
            break
    return best[0], best[1], best[2], draws


def _related(parent: Compound, delta: float, label: str, parent_id: int) -> Compound:
    """A real species ``delta`` Da (average mass) from ``parent``, of the parent's class."""
    mass = parent.mass + delta
    pat = class_isotope_pattern(mass, parent.compound_class)
    return Compound(mass, parent.compound_class, pat.shifted(mass - pat.average_mass),
                    name=f"{parent.name} [{label}]", parent_id=parent_id, kind="impurity",
                    meta={"delta": delta})


class RdaRunTruth(RunTruth):
    """:class:`RunTruth` with the oligo_rda preset's own record (``to_dict()["oligo_rda"]``) and,
    not serialised, every UV peak's noise-free trace: ``uv_traces = {"time": t, "peaks": {key:
    trace}}``, keyed as the record's UV peaks (their group, else their kind: void, wash)."""

    def __init__(self, *args, extra: dict | None = None, uv_traces: dict | None = None, **kw):
        super().__init__(*args, **kw)
        self.extra = extra or {}
        self.uv_traces = uv_traces or {}

    def to_dict(self) -> dict:
        out = super().to_dict()
        out["oligo_rda"] = self.extra
        return out


def make_oligo_rda_run(cfg: SynthConfig, rng: np.random.Generator, spec: dict,
                       strong_conjugate: int = 0):
    """``(run, truth)`` of the oligo_rda preset (``PRESET_BUILDS["oligo_rda"]["rda"]``).

    Five chromatographic groups, each a phosphorothioate DNA main compound of the class's mass
    range with its own adduct ladder (``spec["load"]``, the package's per-ion load model):
    ``lumpy`` (a single species whose band is 16 narrow sub-peaks), ``main`` (the strongest,
    with the generator's co-eluting impurities; its elution narrow or broad), ``conjugates``
    (with real species 177.22 and 195.23 Da above it; the one ``strong_conjugate`` indexes at
    0.5-1.0 x the parent, the other at 0.02-0.5 x), ``isobaric`` (with real species on its
    +TPAO, +2Na and +177.16 columns) and ``weak_ions`` (UV as its amount gives, ions at 2-5 %).
    The main, conjugates and isobaric parents carry the +177.16 family as adduct states whose
    share of the base form follows ``top * (1 + (flank - 1) * (1 - h))`` in the parent's
    relative height h. The UV trace (its own 20 Hz time axis, ``delay_min`` before the ions)
    holds every species' elution in proportion to its amount, a void and a wash hump.

    The +177.16 unit is registered in the package's adduct registry only while the run is
    rendered (the truth's forms carry their deltas and masses): building this run leaves the
    registry as it found it."""
    before = ADDUCTS.get(UNIT)
    try:
        return _render_oligo_rda(cfg, rng, spec, _unit(float(spec["unit_shift"])),
                                 int(strong_conjugate))
    finally:
        if before is None:
            ADDUCTS.pop(UNIT, None)
        else:
            ADDUCTS[UNIT] = before


def _render_oligo_rda(cfg: SynthConfig, rng: np.random.Generator, spec: dict, unit: AdductState,
                      strong_conjugate: int):
    """The body of :func:`make_oligo_rda_run`, with the unit's one-unit state registered."""
    from lcmsdeconv.chem.instrument import InstrumentModel
    from lcmsdeconv.core.model import Chromatogram, Run, Spectrum
    from lcmsdeconv.synth.adduct_sampler import (
        adduct_fractions_by_charge,
        propensities_for_component,
    )
    from lcmsdeconv.synth.charge import distribution_from_shape, related_shape, sample_charge_shape
    from lcmsdeconv.synth.chromatography import RUN_GAIN, PeakTruth, _threshold_profile
    from lcmsdeconv.synth.impurities import sample_impurities
    from lcmsdeconv.synth.render import ComponentInstance, Scene, build_sticks, render_profile

    t0, t1 = (float(x) for x in spec["rt_range"])
    inst = InstrumentModel("tof", float(spec["resolution"]), mz_ref=float(spec["mz_ref"]),
                           mz_exponent=0.0, shape="gaussian")
    names = ("TPAO", "Na", "K")
    library = AdductLibrary([ADDUCTS[n] for n in names], max_per_type=3, max_total=4)
    load = {n: _u(rng, spec["load"][n]) for n in names}
    water, tpao = AdductState((("H2O", 1),)), AdductState((("TPAO", 1),))
    form_states = {"+177.16": unit, "+177.16+H2O": unit.plus(water),
                   "+TPAO+177.16": tpao.plus(unit), "2x177.16": AdductState(((UNIT, 2),))}
    cls = str(spec["class"])
    residue = get_class(cls).unit_avg_mass
    lo, hi = (float(x) for x in spec["mass_range"])
    n_lo, n_hi = int(np.ceil((lo - 18.0) / residue)), int((hi - 18.0) // residue)
    lengths = rng.choice(np.arange(n_lo, n_hi + 1), size=5, replace=False)  # distinct masses

    def envelope(comp, parent=None):
        """(charge shape, charge distribution, {z: {state: fraction}}) of a compound; ``parent``
        (shape, mass): its charges follow the parent's envelope, as the generator draws
        impurities."""
        if parent is not None:
            shape = related_shape(parent[0], parent[1], comp.mass, comp.compound_class, rng)
        else:
            shape = sample_charge_shape(comp.mass, comp.compound_class, cfg.esi_mode, rng)
        cd = distribution_from_shape(shape, cfg.z_max)
        props = propensities_for_component(load, cd)
        return shape, cd, adduct_fractions_by_charge(cd, props, library)

    def state_fraction(cd, ladder, st):
        return float(sum(fz * ladder[z].get(st, 0.0) for z, fz in cd.items()))

    # ------------------------------------------------------------------ groups and their members
    main_height = float(np.exp(_u(rng, np.log(spec["main_height"]))))
    jitter = float(spec["rt_jitter"])
    groups: dict[str, dict] = {}
    for g, n in zip(("lumpy", "main", "conjugates", "isobaric", "weak_ions"), lengths):
        apex = float(spec["apex"][g]) + _u(rng, (-jitter, jitter))
        pat = class_isotope_pattern(int(n) * residue + 18.0, cls)
        comp = Compound(pat.average_mass, cls, pat, name=f"{g} {cls} {int(n)}mer", kind="main",
                        meta={"n": int(n)})
        if g == "main":
            broad = bool(rng.random() < float(spec["broad_main_prob"]))
            fwhm = _u(rng, spec["broad_fwhm"] if broad else spec["narrow_fwhm"])
        else:
            broad, fwhm = False, _u(rng, spec["narrow_fwhm"])
        tau = _u(rng, spec["tail"]) * fwhm / 2.354820045
        if g == "lumpy":
            lp = spec["lumpy"]
            subs, sd, misfit, draws = _lumpy_band(rng, lp, float(spec["uv"]["rate_hz"]))
            elution = _Elution(apex, fwhm, 0.0, subs, float(lp["sub_fwhm"]))
            lumpy = {"n": len(subs), "sub_fwhm": float(lp["sub_fwhm"]), "spread_sd": sd,
                     "single_gaussian_misfit": misfit, "draws": draws}
        else:
            elution, lumpy = _Elution(apex, fwhm, tau), None
        amount = 1.0 if g == "main" else _u(rng, spec["amount"][g])
        efficiency = _u(rng, spec["weak_ion_efficiency"]) if g == "weak_ions" else 1.0
        shape, cd, ladder = envelope(comp)
        members = [{"comp": comp, "rel": 1.0, "cd": cd, "ladder": ladder, "elution": elution,
                    "role": "parent"}]
        if g == "main":
            for imp, rel in sample_impurities(rng, comp, 0, int(spec["max_impurities"]),
                                              tuple(spec["impurity_abundance"])):
                _s, icd, iladder = envelope(imp, (shape, comp.mass))
                members.append({"comp": imp, "rel": rel, "cd": icd, "ladder": iladder,
                                "elution": elution, "role": "impurity"})
        groups[g] = {"apex": apex, "fwhm": fwhm, "broad": broad, "amount": amount, "lumpy": lumpy,
                     "efficiency": efficiency, "members": members, "shape": shape}

    # +177.16 family on the main, conjugates and isobaric parents
    forms = []
    cap = float(spec["form_top_cap"])
    for g in ("main", "conjugates", "isobaric"):
        par = groups[g]["members"][0]
        top = _u(rng, spec["form_top"])
        flank = _u(rng, spec["form_flank"])
        # the parent's +TPAO step (its +TPAO / base ratio; the forms do not change it)
        r_tpao = state_fraction(par["cd"], par["ladder"], tpao) / max(
            state_fraction(par["cd"], par["ladder"], AdductState()), 1e-12)
        tops = {"+177.16": top, "+177.16+H2O": top * _u(rng, spec["form_water_ratio"]),
                "+TPAO+177.16": top * r_tpao * _u(rng, spec["form_tpao_ratio"]),
                "2x177.16": top * top * _u(rng, spec["form_double_ratio"])}
        tops = {lab: min(v, cap) for lab, v in tops.items()}
        par["forms"] = {"flank": flank, "tops": tops}
        for label, st in form_states.items():
            forms.append({"group": g, "parent": par["comp"].name, "parent_mass": par["comp"].mass,
                          "state": label, "delta": st.mass, "mass": par["comp"].mass + st.mass,
                          "share_top": tops[label], "flank": flank, "tpao_step": r_tpao})

    # real species 177.22 / 195.23 Da above the conjugates parent: one strong, one weak
    conj = []
    gpar = groups["conjugates"]
    for k, delta in enumerate(spec["conjugates"]):
        strong = k == strong_conjugate
        ratio_range = spec["conjugate_ratio"]["strong" if strong else "weak"]
        ratio = float(np.exp(_u(rng, np.log(ratio_range))))
        sep = _u(rng, spec["conjugate_sep"]) * (1.0 if rng.random() < 0.5 else -1.0)
        par = gpar["members"][0]
        comp = _related(par["comp"], float(delta), f"+{delta:.2f} species", 0)
        _s, cd, ladder = envelope(comp, (gpar["shape"], par["comp"].mass))
        gpar["members"].append({"comp": comp, "rel": ratio, "cd": cd, "ladder": ladder,
                                "elution": par["elution"].shifted(sep * gpar["fwhm"]),
                                "role": "conjugate"})
        conj.append({"parent": par["comp"].name, "parent_mass": par["comp"].mass,
                     "delta": float(delta), "mass": comp.mass, "ratio": ratio, "strong": strong,
                     "separation_fwhm": sep, "rt": gpar["apex"] + sep * gpar["fwhm"],
                     "name": comp.name})

    # real species isobaric with the isobaric parent's +TPAO, +2Na and +177.16 columns
    iso = []
    gpar = groups["isobaric"]
    par = gpar["members"][0]
    base_frac = state_fraction(par["cd"], par["ladder"], AdductState())
    for label, off_range in spec["isobaric"]:
        st = form_states["+177.16"] if label == "+177.16" else AdductState.from_label(label)
        form_frac = (base_frac * par["forms"]["tops"]["+177.16"] if label == "+177.16"
                     else state_fraction(par["cd"], par["ladder"], st))
        vs_form = _u(rng, spec["isobaric_vs_form"])
        sep = _u(rng, spec["isobaric_sep"]) * (1.0 if rng.random() < 0.5 else -1.0)
        offset = _u(rng, off_range)
        comp = _related(par["comp"], st.mass + offset, f"isobaric with {label}", 0)
        _s, cd, ladder = envelope(comp, (gpar["shape"], par["comp"].mass))
        rel = vs_form * form_frac
        gpar["members"].append({"comp": comp, "rel": rel, "cd": cd, "ladder": ladder,
                                "elution": par["elution"].shifted(sep * gpar["fwhm"]),
                                "role": "isobaric"})
        iso.append({"parent": par["comp"].name, "parent_mass": par["comp"].mass, "column": label,
                    "column_delta": st.mass, "offset": offset, "mass": comp.mass, "rel": rel,
                    "vs_form": vs_form, "separation_fwhm": sep,
                    "rt": gpar["apex"] + sep * gpar["fwhm"], "name": comp.name})

    # ------------------------------------------------------------------ MS scans
    n_frames = int((t1 - t0) * 60.0 * float(spec["scan_rate_hz"]))
    times = np.linspace(t0, t1, n_frames)
    heights = {g: main_height * gr["amount"] * gr["efficiency"] for g, gr in groups.items()}
    all_mz = []
    for gr in groups.values():
        for m in gr["members"]:
            for z in m["cd"]:
                # the heaviest adduct states lie below +830 Da
                all_mz += [(m["comp"].mass - z * 1.007) / z,
                           (m["comp"].mass + 830.0 - z * 1.007) / z]
    axis = inst.profile_axis(max(100.0, min(all_mz) - 20.0),
                             min(cfg.grid_mz_max, max(all_mz) + 20.0))
    form_amount = {(f["group"], f["state"]): 0.0 for f in forms}
    base_amount = {g: 0.0 for g in groups}
    profiles = {}
    for g, gr in groups.items():
        for i, m in enumerate(gr["members"]):
            profiles[(g, i)] = m["elution"](times)
    spectra = []
    for fi, t in enumerate(times):
        comps = []
        for g, gr in groups.items():
            for i, m in enumerate(gr["members"]):
                h = float(profiles[(g, i)][fi])
                if h < 1e-4:
                    continue
                inten = heights[g] * m["rel"] * h
                adducts = m["ladder"]
                if "forms" in m:
                    f = m["forms"]
                    w = {lab: top * (1.0 + (f["flank"] - 1.0) * (1.0 - h))
                         for lab, top in f["tops"].items()}
                    adducts = {}
                    for z, states in m["ladder"].items():
                        b = states.get(AdductState(), 0.0)
                        d = dict(states)
                        for lab, st in form_states.items():
                            d[st] = b * w[lab]
                        s = sum(d.values())
                        adducts[z] = {k: float(v / s) for k, v in d.items()}
                    for lab, st in form_states.items():
                        form_amount[(g, lab)] += inten * sum(fz * adducts[z][st]
                                                             for z, fz in m["cd"].items())
                    base_amount[g] += inten * sum(fz * adducts[z][AdductState()]
                                                  for z, fz in m["cd"].items())
                comps.append(ComponentInstance(m["comp"], float(inten), m["cd"], adducts))
        if not comps:
            spectra.append(Spectrum(axis[:2].copy(), np.zeros(2, np.float32), float(t),
                                    cfg.polarity, 1, f"scan={fi + 1}", fi, True))
            continue
        prof = render_profile(build_sticks(Scene(comps, cfg.polarity, library)), axis, inst)
        lam = np.clip(prof / RUN_GAIN, 0, None)
        prof = rng.poisson(lam).astype(np.float64) * RUN_GAIN
        prof += np.abs(rng.normal(0, 1.5, axis.size))
        mz_out, int_out = _threshold_profile(axis, prof, 8.0)
        spectra.append(Spectrum(mz_out, int_out.astype(np.float32), float(t), cfg.polarity, 1,
                                f"scan={fi + 1}", fi, True))

    # ------------------------------------------------------------------ truth
    area_per_height = np.sqrt(2.0 * np.pi) * inst.points_per_fwhm / 2.354820045
    peaks = []
    for g, gr in groups.items():
        counts = {}
        for i, m in enumerate(gr["members"]):
            per_z = sorted(m["cd"].values(), reverse=True)
            frames_sum = float(np.sum(profiles[(g, i)]))
            scale = heights[g] * m["rel"] * area_per_height * frames_sum / RUN_GAIN
            peak = per_z[0] * scale if per_z else 0.0
            support = per_z[1] * scale if len(per_z) > 1 else (peak if set(m["cd"]) == {1} else 0.0)
            counts[i] = {"peak_counts": float(peak), "support_counts": float(support)}
        pk = PeakTruth(gr["members"][0]["comp"], gr["apex"], heights[g],
                       gr["fwhm"] / 2.354820045, 0.0,
                       [(m["comp"], m["rel"]) for m in gr["members"]],
                       {i: m["cd"] for i, m in enumerate(gr["members"])})
        pk._adducts = {i: m["ladder"] for i, m in enumerate(gr["members"])}
        pk._counts = counts
        peaks.append(pk)
    for f in forms:
        base = base_amount[f["group"]]
        f["amount"] = form_amount[(f["group"], f["state"])]
        f["ratio_to_base"] = f["amount"] / base if base > 0 else 0.0
        par = groups[f["group"]]["members"][0]
        per_z = sorted(par["cd"].values(), reverse=True)
        second = per_z[1] if len(per_z) > 1 else 0.0
        f["support_counts"] = second * f["amount"] * area_per_height / RUN_GAIN
        f["rt"] = groups[f["group"]]["apex"]

    # ------------------------------------------------------------------ UV (AU)
    uvs = spec["uv"]
    delay = _u(rng, uvs["delay_min"])
    t_uv = np.arange(t0, t1, 1.0 / (60.0 * float(uvs["rate_hz"])))
    main_amount = sum(m["rel"] for m in groups["main"]["members"])
    kappa = _u(rng, uvs["main_height_au"]) / main_amount
    uv = np.zeros(t_uv.size)
    uv_peaks = []
    traces = {}  # each UV peak's noise-free trace (RdaRunTruth.uv_traces)
    for g, gr in groups.items():
        y = np.zeros(t_uv.size)
        for m in gr["members"]:
            y += kappa * gr["amount"] * m["rel"] * m["elution"](t_uv - delay)
        uv += y
        traces[g] = y
        kind = g if g in ("lumpy", "weak_ions") else "species"
        uv_peaks.append({"kind": kind, "group": g, "rt": gr["apex"] + delay, "fwhm": gr["fwhm"],
                         "half_height_width": half_height_width(t_uv, y),
                         "broad": gr["broad"], "area": float(trapezoid(y, t_uv)),
                         "height": float(y.max()), "sample": True})
    for kind in ("void", "wash"):
        p = uvs[kind]
        h, w = _u(rng, p["height_au"]), _u(rng, p["fwhm"])
        y = h * _gauss(t_uv, float(p["rt"]), w)
        uv += y
        traces[kind] = y
        uv_peaks.append({"kind": kind, "group": None, "rt": float(p["rt"]), "fwhm": w,
                         "half_height_width": half_height_width(t_uv, y),
                         "broad": kind == "wash", "area": float(trapezoid(y, t_uv)),
                         "height": h, "sample": False})
    uv_noisy = uv + rng.normal(0.0, float(uvs["noise_au"]), t_uv.size)
    sample_area = sum(p["area"] for p in uv_peaks if p["sample"])
    main_area = next(p["area"] for p in uv_peaks if p["group"] == "main")
    all_area = sum(p["area"] for p in uv_peaks)
    chroms = {"TUV 260": Chromatogram(t_uv, uv_noisy, "TUV 260", "uv", "AU")}
    run = Run(spectra, chroms, name="synthetic", source="synthetic",
              meta={"mode": cfg.mode, "esi_mode": cfg.esi_mode})
    extra = {"main": groups["main"]["members"][0]["comp"].name,
             "groups": {g: {"parent": gr["members"][0]["comp"].name,
                            "mass": gr["members"][0]["comp"].mass,
                            "apex": gr["apex"], "fwhm": gr["fwhm"], "broad": gr["broad"],
                            "amount": gr["amount"], "ion_efficiency": gr["efficiency"],
                            "lumpy": gr["lumpy"]}
                        for g, gr in groups.items()},
             "adduct_load": load, "unit_shift": float(spec["unit_shift"]),
             "forms": forms, "conjugates": conj, "isobaric": iso,
             "uv": {"delay_min": delay, "rate_hz": float(uvs["rate_hz"]),
                    "noise_au": float(uvs["noise_au"]),
                    "peaks": uv_peaks, "main_percent_sample": 100.0 * main_area / sample_area,
                    "main_percent_all": 100.0 * main_area / all_area}}
    truth = RdaRunTruth(peaks, [cfg.polarity] * n_frames, cfg.mode, cfg.esi_mode, extra=extra,
                        uv_traces={"time": t_uv, "peaks": traces})
    return run, truth


def pool(rows: list[dict]) -> dict:
    """Pool counts over runs (recall per tier, precision, false-species kinds, loss stages)."""
    tiers: dict[str, dict[str, int]] = {}
    for r in rows:
        for name, t in r.get("tiers", {}).items():
            d = tiers.setdefault(name, {"n_true": 0, "found": 0, "n_det": 0, "det_found": 0})
            d["n_true"] += t["n_true"]
            d["found"] += round(t["recall"] * t["n_true"])
            d["n_det"] += t["n_detectable"]
            if t["recall_detectable"] is not None:
                d["det_found"] += round(t["recall_detectable"] * t["n_detectable"])
    n_pred = sum(r.get("n_predicted", 0) for r in rows)
    n_match = sum(r.get("n_matched", 0) for r in rows)
    sep_pred = sum(r.get("forms_separate", {}).get("n_predicted", 0) for r in rows)
    sep_match = sum(r.get("forms_separate", {}).get("n_matched", 0) for r in rows)
    false: Counter = Counter()
    for r in rows:
        false.update(r.get("false_species", {}))
    losses = [rec for r in rows for rec in r["losses"]]
    ppm = [r["median_abs_ppm"] for r in rows if r.get("median_abs_ppm") is not None]
    return {"tiers": tiers, "n_predicted": n_pred, "n_matched": n_match,
            "precision": n_match / n_pred if n_pred else 0.0,
            "forms_separate": {"n_predicted": sep_pred, "n_matched": sep_match,
                               "precision": sep_match / sep_pred if sep_pred else 0.0},
            "median_of_median_ppm": float(np.median(ppm)) if ppm else None,
            "false_species": dict(false),
            "losses_detectable": summarize_losses(losses, DETECTABLE_COUNTS),
            "seconds": sum(r["seconds"] for r in rows)}


def _pct(a: int, b: int) -> str:
    return f"{100.0 * a / b:.0f} % ({a}/{b})" if b else "-"


def markdown(pooled: dict[str, dict], rows: list[dict], args) -> str:
    lines = ["# Synthetic benchmark", "",
             f"`scripts/benchmark_synth.py --runs {args.runs} --predictor {args.predictor} "
             f"--generator {args.generator}`: {args.runs} runs per preset, {args.peaks} "
             f"chromatographic peaks per run, each a compound with its impurities.", "",
             "A reported species matches a true one when its mass agrees within 100 ppm or "
             "0.5 Da, whichever is larger, and its retention time within half a minute; pairing "
             "is one-to-one. *Detectable* species are those whose second-strongest charge state "
             f"carries at least {DETECTABLE_COUNTS:.0f} expected ion counts over the "
             "chromatographic peak; below that, two charge states cannot be confirmed above "
             "shot noise by any method.", "",
             "A species the run identifies as another's adduct form (marked as its form) is no "
             "report: it counts with its parent. The precision with every species a report, as "
             "0.1.2 scored it, is beside it.", "",
             "## Pooled over runs", "",
             "| Preset | Precision | Precision (forms as reports) | Main (>=10 %) | 1-10 % | 0.1-1 % | 0.01-0.1 % | Median ppm | Seconds |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for preset, p in pooled.items():
        cells = []
        for name, _, _ in TIERS:
            t = p["tiers"].get(name)
            cells.append(_pct(t["det_found"], t["n_det"]) if t else "-")
        ppm = p["median_of_median_ppm"]
        sep = p.get("forms_separate", {})
        lines.append(f"| {preset} | {_pct(p['n_matched'], p['n_predicted'])} | "
                     f"{_pct(sep.get('n_matched', 0), sep.get('n_predicted', 0))} | "
                     + " | ".join(cells)
                     + f" | {'-' if ppm is None else f'{ppm:.1f}'} | {p['seconds']:.0f} |")
    lines += ["", "Recall columns count detectable species only; all true species, including "
              "undetectable ones:", "",
              "| Preset | Main (>=10 %) | 1-10 % | 0.1-1 % | 0.01-0.1 % |",
              "| --- | --- | --- | --- | --- |"]
    for preset, p in pooled.items():
        cells = []
        for name, _, _ in TIERS:
            t = p["tiers"].get(name)
            cells.append(_pct(t["found"], t["n_true"]) if t else "-")
        lines.append(f"| {preset} | " + " | ".join(cells) + " |")
    lines += ["", "## What the unmatched reported species are", "",
              "| Preset | Harmonic | Adduct-shifted | Mass error | Unexplained |",
              "| --- | --- | --- | --- | --- |"]
    for preset, p in pooled.items():
        f = p["false_species"]
        lines.append(f"| {preset} | {f.get('harmonic', 0)} | {f.get('adduct', 0)} | "
                     f"{f.get('mass_error', 0)} | {f.get('unexplained', 0)} |")
    lines += ["", "## Where detectable species were lost", "",
              "Stage at which each missed detectable species left the chain "
              "(`lcmsdeconv.diagnostics.attribute_losses`).", "",
              "| Preset | Tier | Outcome counts |", "| --- | --- | --- |"]
    for preset, p in pooled.items():
        for tier, counts in sorted(p["losses_detectable"].items()):
            text = ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1]))
            lines.append(f"| {preset} | {tier} | {text} |")
    lines += ["", "## Per run", "",
              "| Preset | Seed | Reported | Matched | Precision | Seconds |",
              "| --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        lines.append(f"| {r['preset']} | {r['seed']} | {r['n_species']} | {r.get('n_matched', 0)} | "
                     f"{100 * r.get('precision', 0):.0f} % | {r['seconds']:.1f} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--runs", type=int, default=3, help="runs per preset")
    ap.add_argument("--seed0", type=int, default=1000, help="seed of the first run")
    ap.add_argument("--peaks", type=int, default=2)
    ap.add_argument("--minutes", type=float, default=3.0)
    ap.add_argument("--rate", type=float, default=1.0)
    ap.add_argument("--predictor", default="comb",
                    help="comb | oracle | confused:<accuracy> | path to an ONNX model")
    ap.add_argument("--model", default=None, help="alias for --predictor <path>")
    ap.add_argument("--generator", default="default", choices=sorted(GENERATORS))
    ap.add_argument("--presets", default=",".join(DEFAULT_PRESETS),
                    help=f"comma-separated, from {', '.join(PRESETS)}")
    ap.add_argument("--single-charge", default="auto", choices=("auto", "on", "off"),
                    help="accept species seen at one charge state with resolved isotopes "
                         "(auto: the method's setting)")
    ap.add_argument("--out", default=None, type=Path, help="Markdown report")
    ap.add_argument("--json", default=None, type=Path, help="full per-run results")
    args = ap.parse_args()
    if args.model:
        args.predictor = args.model

    rows = []
    pooled = {}
    for preset in args.presets.split(","):
        prow = []
        for i in range(args.runs):
            r = run_one(preset, args.seed0 + i, args)
            prow.append(r)
            brief = {k: r.get(k) for k in ("preset", "seed", "n_species", "n_matched", "precision")}
            brief["recall_detectable"] = {k: v["recall_detectable"] for k, v in r.get("tiers", {}).items()}
            brief["false_species"] = r["false_species"]
            print(json.dumps(brief, default=float), flush=True)
        rows += prow
        pooled[preset] = pool(prow)

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(markdown(pooled, rows, args), encoding="utf-8")
        print(f"wrote {args.out}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({"pooled": pooled, "rows": rows}, default=float))


if __name__ == "__main__":
    main()
