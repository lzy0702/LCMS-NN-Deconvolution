"""Adduct types beyond a region's own evidence (``deconvolution.adducts.evidence_from_run``), the
coincident-adduct rule judged on the region's types and on elution
(``deconvolution.adducts.coincident_by_evidence``), the listing of adduct signal nothing reported
accounts for (``deconvolution.adducts.unattributed_check``) and the mark on species found from
mass traces alone (synthetic time-of-flight spectra of phosphorothioate oligonucleotides)."""

import numpy as np
import pytest

from lcmsdeconv.chem.adducts import ADDUCTS, AdductLibrary
from lcmsdeconv.chem.classes import class_isotope_pattern
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.core.method import Method
from lcmsdeconv.core.model import Component, Run, Species, Spectrum
from lcmsdeconv.deconv import pipeline as P
from lcmsdeconv.deconv.classical import make_predictor
from lcmsdeconv.deconv.coelution import FrameStack
from lcmsdeconv.deconv.refine import drop_coincident_adducts
from lcmsdeconv.features.adduct_check import unattributed_adduct_signal
from lcmsdeconv.features.regions import MASS_TRACE_ONLY_FLAG, Region
from lcmsdeconv.process import ProcessResult, mark_mass_trace_species

MP = 1.00727646688
TOF = InstrumentModel("tof", 14000.0, mz_ref=800.0, mz_exponent=0.8)
AXIS = np.arange(np.sqrt(500.0), np.sqrt(2000.0), 0.000371) ** 2
M = 11500.0
ZH = {8: 0.25, 9: 0.45, 10: 0.7, 11: 0.9, 12: 1.0, 13: 0.95, 14: 0.75, 15: 0.5, 16: 0.25}
TPAO = ADDUCTS["TPAO"].avg_mass
NA, K = ADDUCTS["Na"].avg_mass, ADDUCTS["K"].avg_mass
N_SCANS = 15


def _render(mass, heights, add=0.0, x=AXIS):
    pat = class_isotope_pattern(mass, "ps_rna")
    m = pat.masses - pat.average_mass + mass + add
    a = pat.abundances / pat.abundances.max()
    y = np.zeros_like(x)
    for z, h in heights.items():
        for c, v in zip((m - z * MP) / z, a):
            if v < 1e-3:
                continue
            s = float(TOF.fwhm(c)) / 2.3548
            lo, hi = np.searchsorted(x, [c - 5 * s, c + 5 * s])
            y[lo:hi] += h * v * np.exp(-0.5 * ((x[lo:hi] - c) / s) ** 2)
    return y


def _frames(species, n=N_SCANS, width=1.5, noise=True):
    """Scans of ``species`` [(mass, base height, {shift: fraction}, apex scan, charges)]."""
    rng = np.random.default_rng(3)
    shapes = []
    for mass, h, forms, apex, zh in species:
        y = _render(mass, {z: h * f for z, f in zh.items()})
        for d, fr in forms.items():
            y += _render(mass, {z: h * fr * f for z, f in zh.items()}, d)
        shapes.append((y, apex))
    scans = []
    for k in range(n):
        s = sum(y * np.exp(-0.5 * ((k - apex) / width) ** 2) for y, apex in shapes)
        if noise:
            s = s + np.abs(rng.normal(0.0, 30.0, AXIS.size))
            keep = s > 90.0
        else:
            keep = s > 0
        scans.append(Spectrum(AXIS[keep], s[keep], rt=10.0 + 0.02 * k, polarity=-1,
                              is_profile=True))
    return scans


def _params(include, **kw):
    return P.DeconvParams(compound_class="ps_rna", class_candidates=("ps_rna",),
                          mass_range=(1000.0, 60000.0), charge_range=(2, 40), adduct_mode="iprp",
                          adduct_include=tuple(include), adduct_max_total=3,
                          adduct_max_per_type=2, max_components=200, **kw)


@pytest.fixture(scope="module")
def spec():
    scans = _frames([(M, 1e5, {TPAO: 0.12, 2 * TPAO: 0.04}, 7.0, ZH)], n=8, width=1.5)
    return Run(scans).sum_frames(scans)


def test_the_first_pass_reads_the_evidence_and_the_second_reuses_it(spec):
    pred = make_predictor(None, z_max=40)
    plain = P.deconvolve_spectrum(spec, pred, _params(["TPAO"]), TOF)
    ev: dict = {}
    first = P.deconvolve_spectrum(spec, pred, _params(["TPAO"], adduct_evidence_only=True), TOF,
                                  evidence=ev)
    assert first.components == [] and "TPAO" in first.meta["adducts"]
    assert ev["names"] == first.meta["adducts"] and ev["candidates"]
    again = P.deconvolve_spectrum(spec, pred, _params(["TPAO"]), TOF, evidence=ev)
    assert [(c.mass, c.intensity) for c in again.components] == [
        (c.mass, c.intensity) for c in plain.components]


def test_types_another_region_evidenced_are_fitted_too(spec):
    pred = make_predictor(None, z_max=40)
    trace: list = []
    own = P.deconvolve_spectrum(spec, pred, _params(["TPAO"]), TOF)
    assert "K" not in own.meta["adducts"]
    more = P.deconvolve_spectrum(spec, pred, _params(["TPAO"], adduct_extra=("K", "TBAO")), TOF,
                                 trace=trace)
    assert "K" in more.meta["adducts"] and "TBAO" not in more.meta["adducts"]  # not in the list
    stage = next(t for t in trace if t.get("stage") == "adducts")
    assert stage["from_run"] == ["K"] and "K" not in stage["kept"]


def _pair_frames(weak_form_elutes_with):
    """A strong species eluting early (scan 4) and a weak one late (scan 10) whose +Na form lies
    on the strong one's +K form; the envelope there elutes with ``weak_form_elutes_with``."""
    strong_m = 8000.0
    weak_m = strong_m + K - NA
    zh = {6: 0.6, 7: 1.0, 8: 0.6}
    if weak_form_elutes_with == "weak":
        species = [(strong_m, 1e5, {}, 4.0, zh), (weak_m, 1e4, {NA: 0.5}, 10.0, zh)]
    else:
        species = [(strong_m, 1e5, {K: 0.05}, 4.0, zh), (weak_m, 1e4, {}, 10.0, zh)]
    scans = _frames(species, noise=False)
    strong = Component(strong_m, 2000.0, charges={6: 600.0, 7: 800.0, 8: 600.0},
                       adducts={"base": 2000.0},
                       columns={(6, ""): 600.0, (7, ""): 800.0, (8, ""): 600.0},
                       compound_class="ps_rna")
    weak = Component(weak_m, 300.0, charges={6: 100.0, 7: 100.0, 8: 100.0},
                     adducts={"base": 200.0, "+Na": 100.0},
                     columns={(6, ""): 60.0, (7, ""): 80.0, (8, ""): 60.0,
                              (7, "+Na"): 100.0}, compound_class="ps_rna")
    return FrameStack(scans), strong, weak


@pytest.mark.parametrize("elutes_with, kept", [("weak", True), ("strong", False)])
def test_a_coinciding_adduct_column_stays_where_its_ions_elute_with_its_own_species(
        elutes_with, kept):
    lib = AdductLibrary.from_mode("iprp", -1, exclude=("TEA", "DIPEA", "HFIP"))
    frames, strong, weak = _pair_frames(elutes_with)
    out = drop_coincident_adducts([strong, weak], lib)
    assert (7, "+Na") not in out[1].columns  # by masses alone it is the strong one's
    frames, strong, weak = _pair_frames(elutes_with)
    trace: list = []
    out = drop_coincident_adducts([strong, weak], lib, frames=frames, polarity=-1,
                                  resolution=14000.0, own_elution=0.5, trace=trace)
    assert ((7, "+Na") in out[1].columns) is kept
    assert any(t.get("outcome") == "coincident_own_elution" for t in trace) is kept


def test_only_the_states_of_the_types_fitted_count():
    """A state of a type the region does not fit is no reason to take a column away."""
    full = AdductLibrary.from_mode("iprp", -1, exclude=("TEA", "DIPEA", "HFIP"))
    fitted = AdductLibrary.from_mode("iprp", -1, exclude=("TEA", "DIPEA", "HFIP", "K"))
    _frames_, strong, weak = _pair_frames("weak")
    assert (7, "+Na") not in drop_coincident_adducts([strong, weak], full)[1].columns
    _frames_, strong, weak = _pair_frames("weak")
    assert (7, "+Na") in drop_coincident_adducts([strong, weak], fitted)[1].columns


def _species(sid, mass, scans, apex, charges, adducts=None):
    t = np.array([s.rt for s in scans])
    y = 1000.0 * np.exp(-0.5 * ((np.arange(t.size) - apex) / 1.5) ** 2)
    sp = Species(sid, mass, "average", -1, "ps_rna", t, y, charges=dict(charges))
    sp.mass_average = mass
    if adducts:
        sp.adduct_intensity = {"base": y, **{k: f * y for k, f in adducts.items()}}
    return sp


def test_adduct_signal_eluting_with_a_species_is_listed_unless_something_accounts_for_it():
    zh = {8: 0.5, 9: 1.0, 10: 0.5}
    scans = _frames([(M, 1e5, {TPAO: 0.2}, 7.0, zh)])
    run = Run(scans)
    libs = {-1: AdductLibrary.from_mode("iprp", -1, include=("TPAO",),
                                         exclude=("TEA", "DIPEA", "HFIP", "Na", "K"))}
    charges = {z: 1.0 for z in zh}
    recs = unattributed_adduct_signal([_species(1, M, scans, 7.0, charges)], run, TOF, libs)
    assert [r["adduct"] for r in recs] == ["+TPAO"]
    assert {x["z"] for x in recs[0]["states"]} == set(zh)
    assert 0.12 < recs[0]["share"] < 0.3 and min(x["r"] for x in recs[0]["states"]) > 0.9
    # fitted as a column of the species, or reported apart: nothing to list
    fitted = _species(1, M, scans, 7.0, charges, adducts={"+TPAO": 0.2})
    assert unattributed_adduct_signal([fitted], run, TOF, libs) == []
    apart = _species(2, M + TPAO, scans, 7.0, charges)
    assert unattributed_adduct_signal([_species(1, M, scans, 7.0, charges), apart], run, TOF,
                                      libs) == []
    # no such signal: nothing listed
    plain = Run(_frames([(M, 1e5, {}, 7.0, zh)]))
    assert unattributed_adduct_signal([_species(1, M, scans, 7.0, charges)], plain, TOF,
                                      libs) == []


def test_a_species_found_from_mass_traces_alone_is_marked():
    result = ProcessResult("r", Method.load("rda_iprp_neg_oligo"))
    result.regions = [Region(0, 9.0, 10.0, -1, [], "trace"),
                      Region(1, 12.0, 13.0, -1, [], "mass traces"),
                      Region(1, 12.0, 13.0, 1, [], "trace")]
    t = np.linspace(12.0, 13.0, 21)
    y = np.exp(-0.5 * ((t - 12.5) / 0.1) ** 2)
    by_tic = Species(1, 4000.0, "average", -1, "ps_rna", t, y, region_id=0)
    by_mass = Species(2, 4200.0, "average", -1, "ps_rna", t, y, region_id=1)
    other_polarity = Species(3, 4200.0, "average", 1, "ps_rna", t, y, region_id=1)
    assert mark_mass_trace_species([by_tic, by_mass, other_polarity], result) == 1
    assert MASS_TRACE_ONLY_FLAG in by_mass.flags
    assert MASS_TRACE_ONLY_FLAG not in by_tic.flags + other_polarity.flags
    # marked again: one flag, not two
    assert mark_mass_trace_species([by_mass], result) == 1
    assert by_mass.flags.count(MASS_TRACE_ONLY_FLAG) == 1


def test_the_settings_are_off_by_default_and_read_from_the_method():
    from lcmsdeconv.process import _deconv_params

    m = Method.load("rda_iprp_neg_oligo")
    a = m.deconvolution.adducts
    assert not (a.evidence_from_run or a.coincident_by_evidence or a.unattributed_check)
    assert _deconv_params(m).coincident_by_evidence is False
    a.coincident_by_evidence = True
    assert _deconv_params(m).coincident_by_evidence is True
    a.evidence_scope = "main"
    again = Method.from_dict(m.to_dict())
    assert again.deconvolution.adducts.coincident_by_evidence is True
    assert again.deconvolution.adducts.evidence_scope == "main"


def test_the_run_types_are_any_regions_or_the_main_regions():
    from lcmsdeconv.process import run_adduct_types

    regions = [(5.0, {"Na"}), (90.0, {"TPAO"}), (2.0, {"HFIP", "Na"})]
    assert run_adduct_types(regions) == {"Na", "TPAO", "HFIP"}
    assert run_adduct_types(regions, "main") == {"TPAO"}
    assert run_adduct_types([], "main") == set() and run_adduct_types([]) == set()
    assert run_adduct_types([(0.0, {"Na"})], "main") == set()
    with pytest.raises(ValueError):
        run_adduct_types(regions, "strongest")
