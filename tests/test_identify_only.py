"""Identify-only adduct states (``deconvolution.adducts.identify_only``): the forms of a +177.16 Da
unit of unknown composition that a tripropylamine-HFIP mobile phase can put on a species
(+177.16, +177.16+H2O, +TPAO+177.16, +2×177.16), never fitted as adduct columns, identified at the
run level only, only where the run evidences TPAO and only up to an amount bound (synthetic
time-of-flight spectra of phosphorothioate oligonucleotides and synthetic species lists)."""

import numpy as np
import pytest

from lcmsdeconv.chem.adducts import ADDUCTS, UNIT_177, AdductLibrary, AdductState
from lcmsdeconv.chem.classes import class_isotope_pattern
from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.core.method import Method, bundled_methods
from lcmsdeconv.core.model import Run, Species, Spectrum
from lcmsdeconv.deconv import pipeline as P
from lcmsdeconv.deconv.classical import make_predictor
from lcmsdeconv.features.annotate import mark_adduct_forms
from lcmsdeconv.features.identify import R_MAX_UNIT
from lcmsdeconv.features.link import fold_adduct_forms

MP = 1.00727646688
TOF = InstrumentModel("tof", 14000.0, mz_ref=800.0, mz_exponent=0.8)
AXIS = np.arange(np.sqrt(500.0), np.sqrt(2000.0), 0.000371) ** 2
M = 11500.0
ZH = {8: 0.25, 9: 0.45, 10: 0.7, 11: 0.9, 12: 1.0, 13: 0.95, 14: 0.75, 15: 0.5, 16: 0.25}
TPAO = ADDUCTS["TPAO"].avg_mass
UNIT = ADDUCTS[UNIT_177].avg_mass
#: a conjugate one unit above its parent (+177.22 Da on average masses): a real species
CONJ = 177.22
STATES = ["+177.16", "+177.16+H2O", "+TPAO+177.16", "+2×177.16"]
#: a species' forms as fractions of its base form: N-oxide ladder, the unit, both, two units
FORMS = {TPAO: 0.12, 2 * TPAO: 0.04, UNIT: 0.08, TPAO + UNIT: 0.02, 2 * UNIT: 0.01}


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


def _scans(species):
    """Eight scans of ``species`` [(mass, base height, {shift: fraction}, apex scan)], summed."""
    rng = np.random.default_rng(3)
    shapes = []
    for mass, h, forms, apex in species:
        y = _render(mass, {z: h * f for z, f in ZH.items()})
        for d, fr in forms.items():
            y += _render(mass, {z: h * fr * f for z, f in ZH.items()}, d)
        shapes.append((y, apex))
    scans = []
    for k in range(8):
        s = sum(y * np.exp(-0.5 * ((k - apex) / 1.5) ** 2) for y, apex in shapes)
        s = s + np.abs(rng.normal(0.0, 30.0, AXIS.size))
        keep = s > 90.0
        scans.append(Spectrum(AXIS[keep], s[keep], rt=10.0 + 0.02 * k, polarity=-1,
                              is_profile=True))
    return Run(scans).sum_frames(scans)


def _params(include):
    return P.DeconvParams(compound_class="ps_rna", class_candidates=("ps_rna",),
                          mass_range=(1000.0, 60000.0), charge_range=(2, 40), adduct_mode="iprp",
                          adduct_include=tuple(include), adduct_max_total=3,
                          adduct_max_per_type=2, max_components=200)


def test_the_unit_is_known_by_its_mass_and_only_the_rda_method_lists_its_states():
    unit = ADDUCTS[UNIT_177]
    assert unit.formula is None and not unit.composition_known
    assert unit.mass == pytest.approx(177.159) and unit.avg_mass == pytest.approx(177.31)
    assert unit.avg_shift_sd == pytest.approx(0.05) and unit.requires == ("TPAO",)
    names = AdductLibrary.from_mode("iprp", -1, include=["TPAO"]).names()
    st = AdductState.from_label("+TPAO+2×177.16", names)
    assert st.as_dict() == {"TPAO": 1, UNIT_177: 2} and st.label == "+TPAO+2×177.16"
    assert AdductState.from_label(st.label, names) == st
    assert AdductState.from_label("+2x177.16") == AdductState.from_label("+2×177.16")
    assert st.avg_mass == pytest.approx(TPAO + 2 * UNIT)
    assert AdductState.from_label("+177.16+H2O").avg_mass == pytest.approx(
        UNIT + Formula("H2O").avg_mass)
    rda = Method.load("rda_iprp_neg_oligo").deconvolution.adducts
    assert rda.include == ["TPAO"] and rda.identify_only == STATES
    for name in bundled_methods():  # no other bundled method uses tripropylamine
        if name != "rda_iprp_neg_oligo":
            other = Method.load(name).deconvolution.adducts
            assert "TPAO" not in other.include
            tbao = ("orbitrap_iprp_neg_oligo", "orbitrap_rna_digest_map")
            assert other.identify_only == (["+TBAO"] if name in tbao else [])


def test_as_a_region_adduct_the_unit_is_a_column_and_left_out_a_species_of_its_own():
    """What listing the unit in ``include`` would do to one species alone (it works as a region
    adduct); the method lists its states in ``identify_only`` instead, for the neighbours' sake
    (next test)."""
    spec = _scans([(M, 1e5, FORMS, 3.5)])
    fr = P.deconvolve_spectrum(spec, make_predictor(None, z_max=40),
                               _params(["TPAO", UNIT_177]), TOF)
    main = max(fr.components, key=lambda c: c.intensity)
    assert UNIT_177 in fr.meta["adducts"] and abs(main.mass - M) < 0.3
    unit = sum(v for k, v in main.adduct_fractions().items() if UNIT_177 in k)
    assert 0.06 < unit < 0.14  # 0.11 of the forms rendered
    for d in (UNIT, TPAO + UNIT, 2 * UNIT):
        assert not any(abs(c.mass - M - d) < 1.0 for c in fr.components)
    # not listed, the unit's form is a species of its own, 177.3 Da above
    fr = P.deconvolve_spectrum(spec, make_predictor(None, z_max=40), _params(["TPAO"]), TOF)
    assert any(abs(c.mass - M - UNIT) < 1.0 for c in fr.components)


def test_as_a_region_adduct_a_conjugate_one_unit_above_a_more_adducted_parent_is_merged():
    """Why the unit is identify-only: the region fit merges a component one library adduct above
    another into it when the other has the larger fitted amount over all its forms. An unreacted
    parent carrying a heavy adduct load (base 0.34 of its forms) outweighs its conjugate (base
    0.62) although the conjugate's base form is the stronger, and a conjugate 177.22 Da above it
    would become its +177.16 form."""
    from lcmsdeconv.core.model import Component
    from lcmsdeconv.deconv.refine import _merge_adduct_components

    def comps():
        parent = Component(7300.0, 1.0e6, charges={10: 1.0e6},
                           adducts={"base": 0.34e6, "+TPAO": 0.36e6, "+2Na": 0.30e6},
                           compound_class="ps_dna", columns={(10, ""): 0.34e6})
        conj = Component(7300.0 + CONJ, 0.9e6, charges={10: 0.9e6},
                         adducts={"base": 0.56e6, "+TPAO": 0.34e6}, compound_class="ps_dna",
                         columns={(10, ""): 0.56e6})
        return [parent, conj]

    listed = comps()
    _merge_adduct_components(listed, AdductLibrary.from_mode("iprp", -1,
                                                             include=["TPAO", UNIT_177]))
    assert len(listed) == 1 and "+177.16" in listed[0].adducts
    kept = comps()
    _merge_adduct_components(kept, AdductLibrary.from_mode("iprp", -1, include=["TPAO"]))
    assert len(kept) == 2


T = np.linspace(12.5, 13.5, 61)


def _sp(i, mass, height, apex=13.0, width=0.06, forms=None, region=4, cls="ps_dna"):
    y = height * np.exp(-0.5 * ((T - apex) / width) ** 2)
    total = sum((forms or {"base": 1.0}).values())
    adducts = {k: v / total * y for k, v in (forms or {"base": 1.0}).items()}
    return Species(i, mass, "average", -1, cls, T.copy(), y, adducts, {9: height},
                   region_id=region)


def _fold_lib():
    return AdductLibrary.from_mode("iprp", -1, include=("TPAO",),
                                   exclude=("TEA", "DIPEA", "HFIP"), max_per_type=2, max_total=3)


def _states():
    names = AdductLibrary.from_mode("iprp", -1, include=("TPAO",)).names()
    return [AdductState.from_label(s, names) for s in STATES]


def test_a_unit_form_reported_apart_is_identified_with_its_own_columns():
    """A region that fitted no unit columns reports the unit's form as a species, read up to
    0.6 Da off (a blend with its neighbours' envelopes); the run-level fold counts it with its
    parent, its own N-oxide column under the combined label; the marking marks a form two units
    above its parent."""
    main = _sp(0, 7500.0, 100.0, forms={"base": 0.8, "+TPAO": 0.2})
    form = _sp(1, 7500.0 + UNIT + 0.55, 18.0, apex=13.0167, forms={"base": 0.7, "+TPAO": 0.3})
    out = fold_adduct_forms([main, form], _fold_lib(), tolerance_da=0.6, tolerance_ppm=166.7,
                            read_apart_states=_states())
    assert [s.id for s in out] == [0]
    assert {"+177.16", "+TPAO+177.16"} <= set(out[0].adduct_intensity)
    rec = out[0].folded_forms[0]
    assert (rec.adduct, rec.read_apart, rec.id) == ("+177.16", True, 1)
    assert rec.amount_base == pytest.approx(0.7 * form.total_intensity)
    main, two = _sp(0, 7500.0, 100.0), _sp(1, 7500.0 + 2 * UNIT + 0.4, 4.0)
    mark_adduct_forms([main, two], _fold_lib(), read_apart_states=_states(),
                      read_apart_tolerance=(0.6, 166.7))
    assert (two.adduct_form, two.adduct_form_of) == ("+2×177.16", 0)
    assert two.form_match["read_apart"]
    assert two.form_match["tolerance_da"] == pytest.approx(1.25, abs=1e-3)


def test_a_stronger_conjugate_one_unit_above_its_parent_stays_a_species():
    """A conjugate (+177.22 Da) eluting 0.15 min before its unreacted parent: stronger than
    the parent it is no adduct form of it, and the parent is no adduct form of it either."""
    parent = _sp(0, 7300.0, 40.0, apex=13.0)
    conj = _sp(1, 7300.0 + CONJ, 90.0, apex=12.85)
    out = fold_adduct_forms([parent, conj], _fold_lib(), tolerance_da=0.6, tolerance_ppm=166.7,
                            read_apart_states=_states())
    assert sorted(s.id for s in out) == [0, 1]
    mark_adduct_forms([parent, conj], _fold_lib(), read_apart_states=_states(),
                      read_apart_tolerance=(0.6, 166.7))
    assert conj.adduct_form_of is None and parent.adduct_form_of is None


def test_a_conjugate_partly_fitted_as_a_column_of_its_parent_is_still_too_strong():
    """A conjugate (+195.23 Da) co-eluting with its parent lies two daltons below the parent's
    +K+TPAO position (+197.36 Da), well within one isotope-envelope sigma: the region fit puts
    part of it in that column, and what is reported apart is a fraction of it (0.2-0.5 of the
    parent's base form for conjugates of 0.87-0.92 on synthetic RDa runs). The bound counts with
    it the parent's columns there that the parent's own ladder does not explain (a +K+TPAO column
    without a +K column): the conjugate stays a species, flagged. Where a +K column explains the
    parent's +K+TPAO, a species of 0.3 of its base form at +177.16+H2O is identified."""
    for k_step, identified in ((0.0, False), (0.3, True)):
        forms = {"base": 1.0, "+TPAO": 0.5, "+K+TPAO": 0.15 if k_step else 0.7}
        if k_step:
            forms["+K"] = k_step
        total = sum(forms.values())
        for step in ("fold", "mark"):
            parent = _sp(0, 9000.0, 100.0, forms=forms)
            conj = _sp(1, 9000.0 + 195.23, 30.0 / total)
            assert conj.base_intensity == pytest.approx(0.3 * parent.base_intensity)
            if step == "fold":
                out = fold_adduct_forms([parent, conj], _fold_lib(), tolerance_da=0.6,
                                        tolerance_ppm=166.7, read_apart_states=_states())
                assert (len(out) == 1) is identified
                if identified:
                    assert parent.folded_forms[0].adduct == "+177.16+H2O"
            else:
                mark_adduct_forms([parent, conj], _fold_lib(), read_apart_states=_states(),
                                  read_apart_tolerance=(0.6, 166.7))
                assert (conj.adduct_form_of == 0) is identified
            if not identified:
                assert any(f.startswith("at the +177.16+H2O position of 9000.00 Da (1.")
                           and f.endswith("of its base form, counting the parent's +K+TPAO "
                                          "beyond its ladder): too strong for an adduct form")
                           for f in conj.flags), conj.flags


def test_identify_only_is_read_from_the_method_and_checked():
    m = Method.load("rda_iprp_neg_oligo")
    m.deconvolution.adducts.identify_only = ["+177.16"]
    again = Method.from_dict(m.to_dict())
    assert again.deconvolution.adducts.identify_only == ["+177.16"]
    assert Method.load("iprp_neg_oligo").deconvolution.adducts.identify_only == []
    assert Method().deconvolution.adducts.identify_only == []
    d = m.to_dict()
    for bad in ("+177.16", [177.16], ["+Nonesuch"], ["base"]):
        d["deconvolution"]["adducts"]["identify_only"] = bad
        with pytest.raises(ValueError):
            Method.from_dict(d)


def test_a_saturating_unit_form_is_marked_within_the_tolerance_of_a_form_read_apart():
    """A unit form that co-elutes with its parent but saturates where the parent is concentrated
    (its ratio to the parent three times lower at the top than on the flanks) is still marked;
    its average mass is read from blended envelopes (0.16 Da off here), so an identify-only state
    is compared within the fold's tolerance, other adducts within the delta tolerance."""
    main = _sp(0, 7700.0, 100.0)
    g = np.exp(-0.5 * ((T - 13.0) / 0.06) ** 2)
    flat = 3.0 * g / (1.0 + g / 0.3)
    form = Species(1, 7700.0 + UNIT - 0.16, "average", -1, "ps_dna", T.copy(), flat,
                   {"base": flat}, {9: 3.0}, region_id=4)
    sodium = _sp(2, 7700.0 + Formula("Na").avg_mass - Formula("H").avg_mass + 0.4, 2.0)
    lib = _fold_lib()
    mark_adduct_forms([main, form, sodium], lib)
    assert form.adduct_form_of is None  # no identify-only state given: not a library adduct
    mark_adduct_forms([main, form, sodium], lib, read_apart_states=_states(),
                      read_apart_tolerance=(0.6, 166.7))
    assert form.adduct_form == "+177.16" and form.adduct_form_of == 0
    assert sodium.adduct_form_of is None  # a listed adduct keeps the delta tolerance


def _process(monkeypatch, species, method, evidence=("TPAO",)):
    """process_run on a run whose one region evidences ``evidence`` and links nothing, with
    ``species`` entering the cross-region steps."""
    from lcmsdeconv import process
    from lcmsdeconv.core.model import FrameResult
    from lcmsdeconv.features.regions import Region

    real = getattr(process.fold_adduct_forms, "_real", process.fold_adduct_forms)
    tic = 1e4 * np.exp(-0.5 * ((T - 13.0) / 0.06) ** 2) + 10.0
    run = Run([Spectrum(np.array([1000.0]), np.array([y]), rt=float(t), polarity=-1)
               for t, y in zip(T, tic)], name="units")
    region = Region(0, 12.5, 13.5, -1, run.frames(-1))
    monkeypatch.setattr(process, "find_regions", lambda *a, **k: [region])
    monkeypatch.setattr(process, "deconvolve_spectrum", lambda spec, *a, **k: FrameResult(
        spec.rt, spec.polarity, [], meta={"adducts": list(evidence)}))
    def fold(sp, *a, **k):
        return real(list(species), *a, **k)

    fold._real = real
    monkeypatch.setattr(process, "fold_adduct_forms", fold)
    method.acquisition.lock_mass_mz = None
    return process.process_run(run, method, predictor=object())


def test_only_the_listed_states_where_tpao_is_evidenced_and_up_to_the_bound(monkeypatch):
    method = Method.load("rda_iprp_neg_oligo")
    na = Formula("Na").avg_mass - Formula("H").avg_mass
    # a species at parent + Na + unit (+199.29): no listed state, it stays a species
    res = _process(monkeypatch, [_sp(0, 7500.0, 100.0), _sp(1, 7500.0 + na + UNIT, 10.0)],
                   method)
    assert res.identify_only_active == STATES
    assert len(res.species) == 2 and not res.species[0].folded_forms
    # TPAO not evidenced by any region: the states are not used, a +177.3 species stays
    res = _process(monkeypatch, [_sp(0, 7500.0, 100.0), _sp(1, 7500.0 + UNIT, 10.0)],
                   Method.load("rda_iprp_neg_oligo"), evidence=())
    assert res.identify_only_active == [] and len(res.species) == 2
    assert res.summary()["adduct_forms"]["identify_only_active"] == []
    # evidenced: a +177.3 species at 0.4 of its parent's base form is its form, at 0.6 it is too
    # strong and stays a species, flagged
    res = _process(monkeypatch, [_sp(0, 7500.0, 100.0), _sp(1, 7500.0 + UNIT, 40.0)],
                   Method.load("rda_iprp_neg_oligo"))
    assert [s.id for s in res.species] == [0]
    assert res.species[0].folded_forms[0].adduct == "+177.16"
    assert any(f["how"] == "folded" and f["adduct"] == "+177.16" for f in res.adduct_forms)
    assert 0.4 < R_MAX_UNIT < 0.6
    res = _process(monkeypatch, [_sp(0, 7500.0, 100.0), _sp(1, 7500.0 + UNIT, 60.0)],
                   Method.load("rda_iprp_neg_oligo"))
    assert sorted(s.id for s in res.species) == [0, 1]
    strong = next(s for s in res.species if s.id == 1)
    assert ("at the +177.16 position of 7500.00 Da (0.60 of its base form): too strong for an "
            "adduct form") in strong.flags and strong.adduct_form_of is None
    # a combination is bound by the parent's own steps: +TPAO+177.16 at 3 x 0.2 x 0.08 of the
    # base form is within, at ten times that it is not
    for share, identified in ((0.03, True), (0.5, False)):
        parent = _sp(0, 7500.0, 100.0, forms={"base": 1.0, "+TPAO": 0.2})
        one = _sp(1, 7500.0 + UNIT, 8.0)
        both = _sp(2, 7500.0 + TPAO + UNIT, 100.0 * share)
        res = _process(monkeypatch, [parent, one, both], Method.load("rda_iprp_neg_oligo"))
        assert (2 not in {s.id for s in res.species}) is identified


def test_the_orbitrap_ip_rp_method_identifies_the_amine_n_oxide_form_up_to_the_bound(monkeypatch):
    """orbitrap_iprp_neg_oligo lists +TBAO (201.35 Da: tributylamine N-oxide by its mass) as an
    identify-only state that requires nothing: a species at parent + TBAO co-eluting with its
    parent is identified as its form in a run whose regions fitted no adduct, up to half the
    parent's base form; stronger, it stays a species."""
    tbao = ADDUCTS["TBAO"]
    assert tbao.requires == () and tbao.composition_known
    assert tbao.avg_mass == pytest.approx(Formula("C12H27NO").avg_mass)
    assert tbao.avg_mass == pytest.approx(201.35, abs=0.01)
    method = Method.load("orbitrap_iprp_neg_oligo")
    assert method.deconvolution.adducts.identify_only == ["+TBAO"]
    res = _process(monkeypatch, [_sp(0, 7500.0, 100.0), _sp(1, 7500.0 + tbao.avg_mass, 20.0)],
                   method, evidence=())
    assert res.identify_only_active == ["+TBAO"]
    assert [s.id for s in res.species] == [0]
    assert res.species[0].folded_forms[0].adduct == "+TBAO"
    res = _process(monkeypatch, [_sp(0, 7500.0, 100.0), _sp(1, 7500.0 + tbao.avg_mass, 60.0)],
                   Method.load("orbitrap_iprp_neg_oligo"), evidence=())
    assert sorted(s.id for s in res.species) == [0, 1]
    assert next(s for s in res.species if s.id == 1).adduct_form_of is None
    # the other IP-RP methods list no identify-only state: the form stays a species
    res = _process(monkeypatch, [_sp(0, 7500.0, 100.0), _sp(1, 7500.0 + tbao.avg_mass, 20.0)],
                   Method.load("iprp_neg_oligo"), evidence=())
    assert res.identify_only_active == [] and sorted(s.id for s in res.species) == [0, 1]


def test_under_ps_rna_a_tpao_unit_form_is_ambiguous_with_a_2_ome_n_plus_1(monkeypatch):
    """+TPAO+177.16 (336.58 Da on average masses) lies within the tolerance of a form read apart
    of two 2'-OMe phosphorothioate n+1 impurities (336.26, 335.27): under ps_rna such a species
    stays a species, flagged ambiguous; under ps_dna it is identified."""
    for cls, identified in (("ps_rna", False), ("ps_dna", True)):
        parent = _sp(0, 7500.0, 100.0, cls=cls, forms={"base": 1.0, "+TPAO": 0.3})
        one = _sp(1, 7500.0 + UNIT, 8.0, cls=cls)
        both = _sp(2, 7500.0 + TPAO + UNIT, 2.0, cls=cls)
        res = _process(monkeypatch, [parent, one, both], Method.load("rda_iprp_neg_oligo"))
        ids = {s.id for s in res.species}
        assert (2 not in ids) is identified
        if not identified:
            s = next(s for s in res.species if s.id == 2)
            assert any(f.startswith("ambiguous: +TPAO+177.16 form of 7500.00 Da or n+1 (2'-OMe")
                       for f in s.flags)
