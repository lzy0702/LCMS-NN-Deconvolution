"""Real species isobaric with an adduct form of another, told apart by elution profile
(lcmsdeconv.features.isobaric), on synthetic traces and synthetic time-of-flight spectra."""

import functools
import json

import numpy as np
import pytest

from lcmsdeconv.chem.adducts import ADDUCTS, AdductLibrary, AdductState
from lcmsdeconv.chem.classes import class_isotope_pattern
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.core._compat import trapezoid
from lcmsdeconv.core.method import Method
from lcmsdeconv.core.model import AdductFormRecord, Component, Run, Species, Spectrum
from lcmsdeconv.features import isobaric as iso
from lcmsdeconv.features.annotate import mark_adduct_forms
from lcmsdeconv.features.quantify import TemplateBank
from lcmsdeconv.nn.grid import LogMzGrid

T = 10.0 + np.arange(60) / 60.0  # one scan per second
NA = ADDUCTS["Na"].avg_mass


def _band(apex_s, fwhm_s=9.0, n=60):
    y = np.exp(-0.5 * ((np.arange(n) - apex_s) / (fwhm_s / 2.3548)) ** 2)
    return y / y.max()


def _noisy(y, rng, g=4.0, c=0.05, floor=600.0):
    s = np.sqrt(y + floor ** 2)  # the template fit's shot-noise error, as it reports it
    return np.clip(y + np.sqrt(g * s ** 2 + (c * y) ** 2) * rng.normal(size=y.size), 0, None), s


def _noisy_ar(y, rng, rho, g=4.0, c=0.05, floor=600.0):
    """:func:`_noisy` with scan-to-scan noise correlated at ``rho`` (first-order autoregressive)."""
    s = np.sqrt(y + floor ** 2)
    n = rng.normal(size=y.size)
    e = np.empty(y.size)
    e[0] = n[0]
    for i in range(1, y.size):
        e[i] = rho * e[i - 1] + np.sqrt(1.0 - rho ** 2) * n[i]
    return np.clip(y + np.sqrt(g * s ** 2 + (c * y) ** 2) * e, 0, None), s


def _parent(rng, share=0.25, drop=0.0, extra=None, top=3e5, mass=8100.0, sid=0, label="+Na",
            flank=1.0, noisy=_noisy):
    """A parent whose ``label`` form is a share of it falling ``drop + 1`` times at its top (and
    ``flank`` times higher on its back flank than on its front at a quarter of its height), with
    ``extra`` (a trace) added to the form: what an isobaric species puts in the column."""
    h = _band(30)
    base = top * h
    form = share / (1.0 + drop * h) * base
    if flank != 1.0:
        q = (flank - 1.0) / (flank + 1.0) / 0.75
        form = form * np.clip(1.0 + q * (1.0 - h) * np.sign(np.arange(60) - 30), 0.0, None)
    form = form + (0 if extra is None else extra)
    b, sb = noisy(base, rng)
    f, sf = noisy(form, rng)
    return Species(sid, mass, "average", -1, "ps_dna", T.copy(), b + f, {"base": b, label: f},
                   {10: 1.0}, region_id=1, adduct_sigma={"base": sb, label: sf})


def _quiet(rng, n=30, **kw):
    """Other pure species of the run (masses far apart): the run's noise is pooled over them."""
    return [_parent(rng, share=rng.uniform(0.05, 0.4), drop=rng.choice([0.0, 2.0]),
                    top=10 ** rng.uniform(4.5, 5.5), mass=3000.0 + 700.0 * i, sid=100 + i, **kw)
            for i in range(n)]


def _late(fraction, apex_s=48):
    """An isobaric species' trace ``fraction`` times a 0.25-share form of a 3e5 parent, peaking
    at scan ``apex_s``."""
    amount = 0.25 * 3e5 * trapezoid(_band(30), T) * fraction
    return amount * _band(apex_s) / trapezoid(_band(apex_s), T)


def test_the_template_fit_reports_each_column_error_as_the_scatter_it_shows():
    """TemplateBank.quantify's per-scan error of a column (the weighted fit's covariance) is the
    scatter of the column's amount over noise realisations (shot noise, gain 1)."""
    tof = InstrumentModel("tof", 15000.0, mz_ref=800.0, mz_exponent=0.0)
    axis = np.arange(600.0, 1500.0, 1000.0 / 15000.0 / 5.0)

    def render(mass, height, add=0.0):
        pat = class_isotope_pattern(mass, "ps_dna")
        m = pat.masses - pat.average_mass + mass + add
        a = pat.abundances / pat.abundances.max()
        y = np.zeros_like(axis)
        for z, w in {6: 0.3, 7: 0.7, 8: 1.0, 9: 0.9, 10: 0.6, 11: 0.3}.items():
            for cz, v in zip((m - z * 1.00727646688) / z, a):
                if v < 1e-3:
                    continue
                s = float(tof.fwhm(cz)) / 2.3548
                lo, hi = np.searchsorted(axis, [cz - 5 * s, cz + 5 * s])
                y[lo:hi] += height * w * v * np.exp(-0.5 * ((axis[lo:hi] - cz) / s) ** 2)
        return y

    tpao = ADDUCTS["TPAO"]
    y = render(8100.0, 2e4) + render(8100.0, 6e3, tpao.mass)
    comp = Component(8100.0, 1.0, charges={6: 0.3, 7: 0.7, 8: 1.0, 9: 0.9, 10: 0.6, 11: 0.3},
                     adducts={"base": 0.77, "+TPAO": 0.23}, compound_class="ps_dna")
    lib = AdductLibrary.from_mode("iprp", -1, include=["TPAO"], exclude=("TEA", "DIPEA", "HFIP"))
    bank = TemplateBank([comp], LogMzGrid(500.0, 2000.0, 2e-5, -1), tof, lib, compound_class="ps_dna")
    rng = np.random.default_rng(5)
    xs, ss = {}, {}
    for _ in range(60):
        obs = np.clip(y + rng.normal(size=y.size) * np.sqrt(y + 40.0 ** 2), 0, None)
        fr = bank.quantify(Spectrum(axis, obs.astype(np.float32), 10.0, -1, 1, "", -1, True, {}))
        c = fr.components[0]
        for lab in ("base", "+TPAO"):
            xs.setdefault(lab, []).append(c.adducts[lab])
            ss.setdefault(lab, []).append(c.adduct_sigma[lab])
    for lab in ("base", "+TPAO"):
        ratio = np.std(xs[lab], ddof=1) / np.median(ss[lab])
        assert 0.5 < ratio < 1.6, (lab, ratio)


def test_the_fit_s_solution_does_not_change_with_its_gram_matrix():
    from lcmsdeconv.deconv.nnls_solve import weighted_nnls

    rng = np.random.default_rng(2)
    A = np.abs(rng.normal(size=(400, 12)))
    b = A @ np.abs(rng.normal(size=12)) + rng.normal(size=400)
    w = 1.0 / np.sqrt(np.abs(b) + 1.0)
    x = weighted_nnls(A, b, w)
    x2, gram = weighted_nnls(A, b, w, return_gram=True)
    assert np.array_equal(x, x2)
    assert np.allclose(gram, (A * w[:, None]).T @ (A * w[:, None]))


def test_the_noise_model_reads_gain_and_jitter_from_the_scans():
    rng = np.random.default_rng(1)
    e_all, s2_all, m_all = [], [], []
    for _ in range(40):
        p = _parent(rng, share=rng.uniform(0.1, 0.4), top=10 ** rng.uniform(4.5, 5.5))
        f, b = p.adduct_intensity["+Na"], p.adduct_intensity["base"]
        band = iso.parent_band(b, p.adduct_sigma["base"])
        e, s2, m, _i = iso.second_differences(f, b, p.adduct_sigma["+Na"], p.adduct_sigma["base"], band)
        e_all.append(e)
        s2_all.append(s2)
        m_all.append(m)
    g, c = iso.noise_model(np.concatenate(e_all), np.concatenate(s2_all), np.concatenate(m_all),
                           factor=1.5)
    # gain 4 and jitter 0.05 on form and base alike (sqrt 2 x 0.05 on their difference)
    assert 2.5 < g < 6.0 and 0.03 < c < 0.12


@pytest.mark.parametrize("drop", [0.0, 2.0])
def test_pure_adduct_forms_are_not_split(drop):
    """A flat share (an amine ladder) or one three times lower at the parent's top: symmetric
    about the apex, nothing split off, in 5 runs of 31 forms."""
    rng = np.random.default_rng(11 if drop else 12)
    for _ in range(5):
        species = _quiet(rng) + [_parent(rng, drop=drop)]
        log = []
        out = iso.split_isobaric_forms(species, log=log)
        assert len(out) == len(species)
        assert not [r for r in log if r.get("outcome") in ("split", "candidate")]


def test_an_isobaric_species_eluting_apart_is_split_from_the_form():
    """A species 2 FWHM later than its parent, at the mass of its +Na form, 0.4 times the form:
    split off, at the form's mass, with most of its amount, never marked as that form again."""
    rng = np.random.default_rng(3)
    late = _late(0.4)
    p = _parent(rng, extra=late)
    species = _quiet(rng) + [p]
    log = []
    out = iso.split_isobaric_forms(species, log=log)
    new = [s for s in out if s.isobaric_with is not None]
    assert len(new) == 1
    s = new[0]
    assert s.isobaric_with == (p.id, "+Na")
    assert abs(s.mass - (p.mass + NA)) < 1e-6
    assert abs(s.rt_apex - T[48]) < 0.05
    assert 0.6 < s.base_intensity / trapezoid(late, T) < 1.3
    assert any(f.startswith(iso.ISOBARIC_FLAG) for f in s.flags)
    assert any(f.startswith(iso.SPLIT_FLAG) for f in p.flags)
    rec = s.isobaric_record
    assert rec["form_amount_before"] > rec["form_amount_after"] > 0
    assert abs(rec["form_amount_before"] - rec["form_amount_after"] - s.total_intensity) < (
        1e-6 * rec["form_amount_before"])
    assert rec["ratio"] >= iso.MIN_EXCESS_RATIO and rec["confirm"] is None  # no reader
    assert s.to_dict()["isobaric_with"] == {
        "species": p.id, "adduct_form": "+Na", "form_amount_before": rec["form_amount_before"],
        "form_amount_after": rec["form_amount_after"]}
    lib = AdductLibrary.from_mode("iprp", -1, exclude=("TEA", "DIPEA", "HFIP"))
    mark_adduct_forms(out, lib, max_apex_min=1.0)
    assert s.adduct_form_of is None
    # a species without a split writes no isobaric_with
    assert "isobaric_with" not in p.to_dict()


def test_the_ratio_guard_keeps_a_flank_drift_and_splits_a_species():
    """A strong pure form whose share is 1.3 times higher on its back flank than on its front at
    a quarter of its parent's height (pure forms on real runs differ by up to that much): an
    excess of many standard errors, but within 1.5 times what the parent's share predicts over
    it, so not split ("below_ratio"; without the guard the same excess passes the statistics);
    a species 1 FWHM from its parent, as large as the form, is split."""
    def run(**kw):
        rng = np.random.default_rng(24)
        species = _quiet(rng) + [_parent(rng, flank=1.3, top=3e6)]
        log = []
        iso.split_isobaric_forms(species, log=log, **kw)
        return next(r for r in log if r.get("parent") is species[-1])

    rec = run()
    assert rec["z"] >= iso.MIN_EXCESS_Z and rec["outcome"] == "below_ratio" and rec["ratio"] < 1.3
    assert run(min_ratio=1.0).get("passed")
    rng = np.random.default_rng(21)
    p = _parent(rng, extra=_late(1.0, apex_s=39))
    log = []
    out = iso.split_isobaric_forms(_quiet(rng) + [p], log=log)
    assert [s.isobaric_with for s in out if s.isobaric_with is not None] == [(p.id, "+Na")]
    rec = next(r for r in log if r.get("parent") is p)
    assert rec["ratio"] >= iso.MIN_EXCESS_RATIO


def test_an_excess_following_a_neighbour_is_its_ions_not_a_species():
    """The excess in a parent's +Na column follows a co-eluting species 4 Da away (its
    envelope's flank read in the column): explained, flagged, nothing split."""
    rng = np.random.default_rng(4)
    q_trace = 4e5 * _band(42)
    leak = 0.08 * q_trace
    p = _parent(rng, extra=leak)
    qb, qs = _noisy(q_trace, rng)
    q = Species(7, p.mass + NA - 4.0, "average", -1, "ps_dna", T.copy(), qb,
                {"base": qb}, {10: 1.0}, region_id=1, adduct_sigma={"base": qs})
    species = _quiet(rng) + [p, q]
    log = []
    out = iso.split_isobaric_forms(species, log=log)
    assert not [s for s in out if s.isobaric_with is not None]
    rec = next(r for r in log if r.get("parent") is p)
    assert rec["outcome"] == "explained" and rec["by"] is q
    assert any(f.startswith(iso.EXPLAINED_FLAG) for f in p.flags)
    row = next(c for c in iso.checks(log) if c["parent"] == p.id)
    assert row["outcome"] == "explained" and row["sources"][0]["species"] == q.id


def test_the_adduct_form_of_a_split_species_joins_it():
    """An impurity on the parent's +TPAO column carries its own +TPAO form on the parent's
    +2TPAO column: one species split off, with that form, not two."""
    rng = np.random.default_rng(6)
    h = _band(30)
    base = 3e5 * h
    imp = 0.25 * 3e5 * _band(20)
    cols = {"+TPAO": 0.3 * base + imp, "+2TPAO": 0.09 * base + 0.3 * imp}
    b, sb = _noisy(base, rng)
    forms, sig = {"base": b}, {"base": sb}
    for lab, y in cols.items():
        forms[lab], sig[lab] = _noisy(y, rng)
    p = Species(0, 8000.0, "average", -1, "ps_dna", T.copy(), sum(forms.values()), forms,
                {10: 1.0}, region_id=1, adduct_sigma=sig)
    names = AdductLibrary.from_mode("iprp", -1, include=["TPAO"]).names()
    out = iso.split_isobaric_forms(_quiet(rng) + [p], names=names)
    new = [s for s in out if s.isobaric_with is not None]
    assert len(new) == 1 and new[0].isobaric_with == (0, "+TPAO")
    assert "+TPAO" in new[0].adduct_intensity
    assert 0.2 < new[0].adduct_fractions()["+TPAO"] < 0.35


def test_a_split_species_takes_its_own_form_below_the_discovery_bar():
    """Refinement 7d: the split species' form in the parent's +Na+TPAO column, which its own
    test does not take (too weak, or its excess at the edge of the form's scans), joins it where
    its profile's part there stands 2 standard errors; without the joint fit it stays in the
    parent's column."""
    def make(seed):
        rng = np.random.default_rng(seed)
        base = 3e5 * _band(30)
        imp = 0.25 * 3e5 * _band(46)
        cols = {"+TPAO": 0.3 * base + imp, "+Na+TPAO": 0.05 * base + 0.04 * imp}
        b, sb = _noisy(base, rng)
        forms, sig = {"base": b}, {"base": sb}
        for lab, y in cols.items():
            forms[lab], sig[lab] = _noisy(y, rng)
        p = Species(0, 8000.0, "average", -1, "ps_dna", T.copy(), sum(forms.values()), forms,
                    {10: 1.0}, region_id=1, adduct_sigma=sig)
        return _quiet(rng) + [p], p

    names = AdductLibrary.from_mode("iprp", -1, include=["TPAO"]).names()
    species, p = make(8)
    log = []
    out = iso.split_isobaric_forms(species, names=names, log=log)
    first = next(r for r in log if r.get("parent") is p and r.get("form") == "+Na+TPAO")
    assert first["outcome"] in ("below", "below_ratio", "edge", "short")  # not taken by its test
    new = next(s for s in out if s.isobaric_with is not None)
    joined = next(r for r in log if r.get("by_profile"))
    assert joined["outcome"] == "joined" and joined["species"] is new and joined["z"] >= iso.JOIN_Z
    assert "+Na" in new.adduct_intensity
    assert new.isobaric_record["forms_joined"][0]["form"] == "+Na"
    species, p = make(8)
    out = iso.split_isobaric_forms(species, names=names, join_forms=False)
    new = next(s for s in out if s.isobaric_with is not None)
    assert "+Na" not in new.adduct_intensity


def test_a_reader_that_finds_a_stronger_lighter_envelope_keeps_the_excess_unsplit():
    """Where the excess band shows an envelope one adduct lighter and taller (the excess is that
    unlisted species' adduct form), nothing is split and the parent's flags say what the column
    holds."""
    rng = np.random.default_rng(3)
    p = _parent(rng, extra=_late(0.4))

    def reader(parent, mass, band, listed=(), **_kw):
        return {"mass": mass, "lighter": ("+K", mass - ADDUCTS["K"].avg_mass, 4.0)}

    log = []
    out = iso.split_isobaric_forms(_quiet(rng) + [p], reader=reader, log=log)
    assert not [s for s in out if s.isobaric_with is not None]
    assert any(r.get("outcome") == "form_of_unlisted" for r in log)
    assert any(f.startswith(iso.UNLISTED_FLAG) for f in p.flags)


def test_an_excess_with_ions_on_one_charge_state_is_a_candidate():
    """The confirmation: an excess shaped as a species whose ions stand above the form on one
    charge state only (another envelope overlapping the form), or on two (that and a chance
    reading on another), stays in the form, a candidate named in the parent's flags and the
    checks; on three charge states it is split - unless the form itself stands out on six states
    and the ions on only three of them (two thirds needed)."""
    def run(charges, expected=()):
        rng = np.random.default_rng(3)
        p = _parent(rng, extra=_late(0.4))

        def reader(parent, mass, band, listed=(), share=None):
            return {"mass": mass + 0.3, "lighter": None,
                    "confirm": {"charges": list(charges), "n": len(charges),
                                "expected": list(expected),
                                "level": {z: 3.0 if z in charges else 0.4 for z in range(6, 12)}}}

        log = []
        out = iso.split_isobaric_forms(_quiet(rng) + [p], reader=reader, log=log)
        return p, out, log

    assert iso.CONFIRM_STATES == 3
    for n in (1, 2):
        p, out, log = run([9, 10, 8][:n])
        assert not [s for s in out if s.isobaric_with is not None]
        rec = next(r for r in log if r.get("outcome") == "candidate")
        assert f"on {n} charge state" in rec["candidate_reason"]
        flag = next(f for f in p.flags if f.startswith(iso.CANDIDATE_FLAG))
        assert "+Na form" in flag and "candidate" in flag
        row = next(c for c in iso.checks(log) if c["outcome"] == "candidate")
        assert row["confirmation"]["n"] == n and row["mass"] == pytest.approx(rec["mass"])
        assert row["confirmation"]["level"]["9"] == 3.0 and row["confirmation"]["expected"] == []
        assert row["parent"] == p.id and row["percent_of_run"] > 0
    p, out, log = run([9, 10, 8])
    new = [s for s in out if s.isobaric_with is not None]
    assert len(new) == 1 and new[0].mass == pytest.approx(p.mass + NA + 0.3)
    assert new[0].isobaric_record["confirm"]["n"] == 3
    p, out, log = run([9, 10, 8], expected=range(6, 12))
    assert not [s for s in out if s.isobaric_with is not None]
    rec = next(r for r in log if r.get("outcome") == "candidate")
    assert "on 3 of the 6 charge states the form itself stands out on" in rec["candidate_reason"]
    row = next(c for c in iso.checks(log) if c["outcome"] == "candidate")
    assert row["confirmation"]["expected"] == list(range(6, 12))
    p, out, log = run([6, 7, 8, 9], expected=range(6, 12))
    assert len([s for s in out if s.isobaric_with is not None]) == 1


def test_the_decoder_s_own_finding_confirms_an_excess_the_reader_counts_short():
    """An excess shaped as a species whose ions the reader finds above the form on one charge
    state stays a candidate - unless the decoder itself found an envelope at that mass on three
    charge states or more: a candidate of its own that the fit took as this form of the parent
    (in a region holding the excess apex, the same adduct state and polarity), or a species it
    found that was folded into the form. Asked for with ``decoder_walks`` (a list, empty or not);
    None keeps the reader's count alone."""
    def run(walks, folded=None):
        rng = np.random.default_rng(3)
        p = _parent(rng, extra=_late(0.4))
        if folded is not None:
            col = float(trapezoid(p.adduct_intensity["+Na"], T))
            p.folded_forms = [AdductFormRecord(parent=p.id, adduct="+Na", how="folded", id=55,
                                               mass=p.mass + NA + 0.3, rt_apex=10.8, amount=col,
                                               amount_base=col, labels={"+Na": col},
                                               charges=folded)]

        def reader(parent, mass, band, listed=(), share=None):
            return {"mass": mass + 0.3, "lighter": None,
                    "confirm": {"charges": [9], "n": 1, "expected": [],
                                "level": {z: 3.0 if z == 9 else 0.4 for z in range(6, 12)}}}

        log = []
        out = iso.split_isobaric_forms(_quiet(rng) + [p], reader=reader, log=log,
                                       decoder_walks=walks)
        return p, [s for s in out if s.isobaric_with is not None], log

    walk = {"region": 1, "start": 10.0, "end": 11.0, "polarity": -1, "from": 8100.0 + NA + 0.3,
            "to": 8100.1, "state": {"Na": 1}, "voted": [8, 9, 10], "score": 1.0, "pass": 0}
    for walks in (None, []):
        p, new, log = run(walks)
        assert not new and "on 1 charge state" in next(
            r for r in log if r.get("outcome") == "candidate")["candidate_reason"]
    p, new, log = run([walk])
    assert len(new) == 1 and new[0].mass == pytest.approx(p.mass + NA + 0.3)
    ev = new[0].isobaric_record["decoder"]
    assert ev["source"] == "fitted candidate" and ev["n_charges"] == 3 and ev["region"] == 1
    assert "charge states from the decoder" in new[0].flags[0]
    row = next(c for c in iso.checks(log) if c["outcome"] == "split")
    assert row["decoder_evidence"]["mass"] == pytest.approx(walk["from"])
    assert row["confirmation"]["n"] == 1  # the reader's count stays as read
    # not a walk on two voted states, of another adduct state, onto another mass, of the other
    # polarity, or in a region that does not hold the excess apex
    for change in ({"voted": [9, 10]}, {"state": {"K": 1}}, {"state": {"Na": 2}},
                   {"to": 8101.5}, {"polarity": 1}, {"start": 10.0, "end": 10.5}):
        p, new, log = run([dict(walk, **change)])
        assert not new, change
    # a species the decoder found on three charge states, folded into the form
    p, new, log = run([], folded={8: 1.0, 9: 2.0, 10: 1.0})
    assert len(new) == 1
    assert new[0].isobaric_record["decoder"]["source"] == "folded species"
    assert new[0].isobaric_record["decoder"]["form_id"] == 55
    p, new, log = run([], folded={9: 2.0, 10: 1.0})
    assert not new


def test_a_split_below_the_run_or_form_floor_is_a_candidate():
    """The candidate floors: a confirmed split below ``min_percent`` % of the run's listed base
    forms, or below 10 % of its form, is a candidate (no species, a flag on the parent, outcome
    "candidate" in the checks); above both it is a species."""
    def run(**kw):
        rng = np.random.default_rng(3)
        p = _parent(rng, extra=_late(0.4))
        log = []
        out = iso.split_isobaric_forms(_quiet(rng) + [p], log=log, **kw)
        return p, out, next(r for r in log if r.get("parent") is p and r.get("passed"))

    _p, out, rec = run(min_percent=0.0)
    pct, share = rec["percent_of_run"], rec["share_of_form"]
    assert rec["outcome"] == "split" and 0 < pct and 0.1 < share < 1.0
    p, out, rec = run(min_percent=pct * 1.5)
    assert rec["outcome"] == "candidate" and "of the run" in rec["candidate_reason"]
    assert not [s for s in out if s.isobaric_with is not None]
    assert any(f.startswith(iso.CANDIDATE_FLAG) for f in p.flags)
    _p, out, rec = run(min_percent=pct * 0.5)
    assert rec["outcome"] == "split"
    _p, out, rec = run(min_percent=0.0, min_form_share=share * 1.5)
    assert rec["outcome"] == "candidate" and "of the form" in rec["candidate_reason"]
    # the form's floor is a setting: at 0 the run's share alone decides
    _p, out, rec = run(min_percent=0.0, min_form_share=0.0)
    assert rec["outcome"] == "split"


def test_a_split_from_a_folded_form_s_column_takes_its_share_of_the_record():
    """A column a folded form brought (an adduct form reported apart and counted with its
    parent): the split takes its amount from the form's record, which names it."""
    rng = np.random.default_rng(3)
    p = _parent(rng, extra=_late(0.4))
    col = float(trapezoid(p.adduct_intensity["+Na"], T))
    p.folded_forms = [AdductFormRecord(parent=p.id, adduct="+Na", how="folded", id=55,
                                       amount=col, amount_base=col, labels={"+Na": col})]
    out = iso.split_isobaric_forms(_quiet(rng) + [p])
    new = next(s for s in out if s.isobaric_with is not None)
    r = p.folded_forms[0]
    assert r.split_off and r.split_off[0]["species"] == new.id
    assert r.amount == pytest.approx(col - r.split_off[0]["amount"])
    assert r.amount == pytest.approx(float(trapezoid(p.adduct_intensity["+Na"], T)), rel=1e-6)
    assert r.to_dict()["split_off"] == r.split_off


def test_ladder_steps_are_recorded_with_neutral_wording_not_flagged():
    """+2Na at 1.7 times +Na with +Na at 0.12 of the base is recorded as a ladder step that
    departs from independent attachment, a Poisson sodium ladder is not; the record names no
    factor where the step below lies within its noise, and no species is flagged."""
    h = _band(30)
    base = 3e5 * h
    sig = {lab: np.sqrt(np.full(60, 3e5 * 0.01)) for lab in ("base", "+Na", "+2Na")}
    good = Species(0, 8000.0, "average", -1, "ps_dna", T.copy(), base * 1.13,
                   {"base": base, "+Na": 0.12 * base, "+2Na": 0.0072 * base}, {9: 1.0},
                   adduct_sigma=sig)
    bad = Species(1, 9000.0, "average", -1, "ps_dna", T.copy(), base * 1.32,
                  {"base": base, "+Na": 0.12 * base, "+2Na": 0.2 * base}, {9: 1.0},
                  adduct_sigma=sig)
    assert iso.ladder_steps(good) == []
    v = iso.ladder_steps(bad)
    assert [x["form"] for x in v] == ["+2Na"] and v[0]["factor"] > 10
    assert v[0]["text"].startswith(iso.LADDER_TEXT) and "x the +Na step" in v[0]["text"]
    faint = Species(2, 10000.0, "average", -1, "ps_dna", T.copy(), base * 1.2,
                    {"base": base, "+Na": 1e-4 * base, "+2Na": 0.2 * base}, {9: 1.0},
                    adduct_sigma=sig)
    w = iso.ladder_steps(faint)
    assert w and w[0]["factor"] is None and " x " not in w[0]["text"]
    log = []
    iso.split_isobaric_forms([good, bad, faint], log=log)
    rows = [c for c in iso.checks(log) if c["outcome"] == "ladder"]
    assert {r["parent"] for r in rows} == {1, 2}
    assert not any(iso.LADDER_TEXT in f for s in (good, bad, faint) for f in s.flags)


def test_the_split_is_a_linking_setting_on_for_the_rda_method_only():
    assert Method().linking.split_isobaric_forms is False
    assert Method().linking.isobaric_min_percent == 0.5
    rda = Method.load("rda_iprp_neg_oligo")
    assert rda.linking.split_isobaric_forms is True and rda.linking.isobaric_min_percent == 0.5
    from lcmsdeconv.core.method import bundled_methods

    for name in bundled_methods():
        if name != "rda_iprp_neg_oligo":
            assert Method.load(name).linking.split_isobaric_forms is False
    m = Method.load("iprp_neg_oligo")
    m.linking.split_isobaric_forms = True
    m.linking.isobaric_min_percent = 0.2
    again = Method.from_dict(m.to_dict())
    assert again.linking.split_isobaric_forms is True and again.linking.isobaric_min_percent == 0.2
    assert Method().linking.isobaric_min_form_percent == 10.0
    assert rda.linking.isobaric_min_form_percent == 10.0
    m.linking.isobaric_min_form_percent = 0.0
    assert Method.from_dict(m.to_dict()).linking.isobaric_min_form_percent == 0.0
    for bad in ({"split_isobaric_forms": "yes"}, {"isobaric_min_percent": -1},
                {"isobaric_min_percent": float("nan")}, {"isobaric_min_form_percent": -1},
                {"isobaric_min_form_percent": 101}, {"isobaric_min_form_percent": True}):
        d = m.to_dict()
        d["linking"].update(bad)
        with pytest.raises(ValueError):
            Method.from_dict(d)


# -- the processing: a run rendered at time-of-flight resolving power 15 000

MP = 1.00727646688
AXIS = np.arange(600.0, 1500.0, 1000.0 / 15000.0 / 4.0)
TOF = InstrumentModel("tof", 15000.0, mz_ref=800.0, mz_exponent=0.0)
ZH = {6: 0.4, 7: 0.75, 8: 1.0, 9: 0.9, 10: 0.6, 11: 0.35}
TR = 12.0 + np.arange(80) / 60.0
M0 = 8000.0
TPAO = ADDUCTS["TPAO"].avg_mass


def _envelope(mass, charges=ZH):
    pat = class_isotope_pattern(mass, "ps_dna")
    m = pat.masses - pat.average_mass + mass
    a = pat.abundances / pat.abundances.max()
    y = np.zeros(AXIS.size)
    for z, w in charges.items():
        for cz, v in zip((m - z * MP) / z, a):
            if v < 1e-3:
                continue
            s = float(TOF.fwhm(cz)) / 2.3548
            lo, hi = np.searchsorted(AXIS, [cz - 5 * s, cz + 5 * s])
            y[lo:hi] += w * v * np.exp(-0.5 * ((AXIS[lo:hi] - cz) / s) ** 2)
    return y


def _rendered(isobaric_charges=ZH, isobaric=0.5, neighbour=None):
    """Scans of a parent (8 kDa) with a flat +TPAO share of 0.25, and an impurity 1.6 Da above
    the +TPAO form, ``isobaric`` times the form, peaking 15 scans before the parent, its ions on
    ``isobaric_charges``; and the parent as the region's linking would give it, its +TPAO column
    holding the impurity's ions, per-scan errors as the template fit reports them. With
    ``neighbour`` ((mass, charges, height over the impurity's)), a species co-eluting with the
    impurity, rendered and listed (id 7)."""
    rng = np.random.default_rng(17)
    hp, hi = _band(45, 10, 80), _band(30, 10, 80)
    top = 2.0e4
    imp_scale = isobaric * 0.25 * trapezoid(hp, TR) / trapezoid(hi, TR)
    shapes = (_envelope(M0), _envelope(M0 + TPAO), _envelope(M0 + TPAO + 1.6, isobaric_charges))
    near = None if neighbour is None else neighbour[2] * _envelope(neighbour[0], neighbour[1])
    scans = []
    for k, t in enumerate(TR):
        y = top * (hp[k] * shapes[0] + 0.25 * hp[k] * shapes[1] + imp_scale * hi[k] * shapes[2])
        if near is not None:
            y = y + top * imp_scale * hi[k] * near
        y = y + np.abs(rng.normal(0.0, 15.0, AXIS.size))
        scans.append(Spectrum(AXIS.copy(), y.astype(np.float32), rt=float(t), polarity=-1,
                              is_profile=True))
    run = Run(scans, name="isobaric")
    amount = 6.0e5
    b, sb = _noisy(amount * hp, rng, g=2.0, c=0.03, floor=300.0)
    f, sf = _noisy(amount * (0.25 * hp + imp_scale * hi), rng, g=2.0, c=0.03, floor=300.0)
    na, sn = _noisy(amount * 0.08 * hp, rng, g=2.0, c=0.03, floor=300.0)
    p = Species(0, M0, "average", -1, "ps_dna", TR.copy(), b + f + na,
                {"base": b, "+TPAO": f, "+Na": na}, dict(ZH), region_id=0,
                adduct_sigma={"base": sb, "+TPAO": sf, "+Na": sn})
    others = []
    for i in range(6):  # other species of the run, far in mass: the noise is pooled over them
        hb = amount * rng.uniform(0.3, 1.0) * _band(45, 10, 80)
        ob, osb = _noisy(hb, rng, g=2.0, c=0.03, floor=300.0)
        of, osf = _noisy(0.2 * hb, rng, g=2.0, c=0.03, floor=300.0)
        others.append(Species(1 + i, 3000.0 + 500.0 * i, "average", -1, "ps_dna", TR.copy(),
                              ob + of, {"base": ob, "+Na": of}, dict(ZH), region_id=0,
                              adduct_sigma={"base": osb, "+Na": osf}))
    if neighbour is not None:
        y, sy = _noisy(amount * imp_scale * neighbour[2] * hi, rng, g=2.0, c=0.03, floor=300.0)
        others.append(Species(7, neighbour[0], "average", -1, "ps_dna", TR.copy(), y,
                              {"base": y}, dict(neighbour[1]), region_id=0,
                              adduct_sigma={"base": sy}))
    return run, [p] + others


def _scene(columns, impurity, column, amount, apex=30, extra=(), charges=ZH, seed=17):
    """Scans of a parent (8 kDa) and its adduct forms (``columns``: label -> a flat share of its
    base form, each form's ions rendered), an impurity of mass ``impurity`` (``amount`` times the
    parent's base amount, peaking at scan ``apex``, its ions on ``charges``) and ``extra``
    envelopes ((mass, height over the impurity's)) following the impurity that no species holds;
    and the parent as the region's linking gives it (the impurity's ions in its ``column``
    column) with the run's other species, far in mass."""
    rng = np.random.default_rng(seed)
    hp, hi = _band(45, 10, 80), _band(apex, 10, 80)
    scale = amount * trapezoid(hp, TR) / trapezoid(hi, TR)
    shapes = [(_envelope(M0), hp)]
    shapes += [(_envelope(M0 + AdductState.from_label(lab).avg_mass), share * hp)
               for lab, share in columns.items()]
    shapes += [(_envelope(impurity, charges), scale * hi)]
    shapes += [(_envelope(m), r * scale * hi) for m, r in extra]
    scans = []
    for k, t in enumerate(TR):
        y = 2.0e4 * sum(tr[k] * sh for sh, tr in shapes)
        y = y + np.abs(rng.normal(0.0, 15.0, AXIS.size))
        scans.append(Spectrum(AXIS.copy(), y.astype(np.float32), rt=float(t), polarity=-1,
                              is_profile=True))
    total = 6.0e5
    cols = {"base": total * hp} | {lab: total * share * hp for lab, share in columns.items()}
    cols[column] = cols[column] + total * scale * hi
    forms, sig = {}, {}
    for lab, y in cols.items():
        forms[lab], sig[lab] = _noisy(y, rng, g=2.0, c=0.03, floor=300.0)
    p = Species(0, M0, "average", -1, "ps_dna", TR.copy(), sum(forms.values()), forms, dict(ZH),
                region_id=0, adduct_sigma=sig)
    others = []
    for i in range(6):
        hb = total * rng.uniform(0.3, 1.0) * hp
        ob, osb = _noisy(hb, rng, g=2.0, c=0.03, floor=300.0)
        of, osf = _noisy(0.2 * hb, rng, g=2.0, c=0.03, floor=300.0)
        others.append(Species(1 + i, 3000.0 + 500.0 * i, "average", -1, "ps_dna", TR.copy(),
                              ob + of, {"base": ob, "+Na": of}, dict(ZH), region_id=0,
                              adduct_sigma={"base": osb, "+Na": osf}))
    return Run(scans, name="isobaric"), [p] + others


def _process(monkeypatch, species, run, method=None, runner=None, **kw):
    """process_run (``runner``: the function to call, default the module's) with one region that
    evidences TPAO and links nothing, ``species`` entering the cross-region steps as the regions'
    linked species would."""
    from lcmsdeconv import process
    from lcmsdeconv.core.model import FrameResult
    from lcmsdeconv.features.regions import Region

    real = getattr(process.fold_adduct_forms, "_real", process.fold_adduct_forms)
    region = Region(0, float(TR[0]), float(TR[-1]), -1, run.frames(-1))
    monkeypatch.setattr(process, "find_regions", lambda *a, **k: [region])
    monkeypatch.setattr(process, "deconvolve_spectrum", lambda spec, *a, **k: FrameResult(
        spec.rt, spec.polarity, [], meta={"adducts": ["TPAO"]}))

    def fold(sp, *a, **k):
        return real(list(species), *a, **k)

    fold._real = real
    monkeypatch.setattr(process, "fold_adduct_forms", fold)
    method = method or Method.load("rda_iprp_neg_oligo")
    method.acquisition.lock_mass_mz = None
    return (runner or process.process_run)(run, method, predictor=object(), **kw)


def test_the_processing_splits_an_impurity_on_its_parent_s_adduct_column(monkeypatch, tmp_path):
    """process_run (rda method): the impurity's excess in the parent's +TPAO column is split
    into a species, its mass read again on the scans where it dominates, confirmed on several
    charge states; results.json carries isobaric_with with the form's amounts, the checks, the
    run's noise and the setting; merging adduct forms keeps the split species a row."""
    from lcmsdeconv.io.results import write_outputs

    run, species = _rendered()
    res = _process(monkeypatch, species, run)
    new = [s for s in res.species if s.isobaric_with is not None]
    assert len(new) == 1
    s = new[0]
    assert s.isobaric_with == (0, "+TPAO")
    assert abs(s.mass - (M0 + TPAO + 1.6)) < 0.6
    assert s.mass_average == s.mass and s.mass_mono is None
    assert "split from an adduct form" in s.mass_mono_reason
    assert abs(s.rt_apex - TR[30]) < 0.06
    assert s.isobaric_record["confirm"]["n"] >= 4
    d = json.loads(json.dumps(res.summary(), default=float))
    keys = list(d)
    assert keys.index("adduct_forms") < keys.index("adduct_profile_checks") < keys.index("noise") \
        < keys.index("isobaric_split") < keys.index("purity")
    assert d["isobaric_split"]["on"] is True and d["isobaric_split"]["set_by"] == "method"
    assert d["isobaric_split"]["n_split"] == 1
    assert d["software"]["settings"]["split_isobaric_forms"] is True
    row = next(c for c in d["adduct_profile_checks"] if c["outcome"] == "split")
    assert row["parent"] == 0 and row["form"] == "+TPAO" and row["species"] == s.id
    assert len(row["confirmation"]["charge_states"]) >= 4
    assert d["noise"]["gain"] >= 1.0 and d["noise"]["n_forms"] >= 3
    sp = next(x for x in d["species"] if x["id"] == s.id)
    iw = sp["isobaric_with"]
    assert iw["species"] == 0 and iw["adduct_form"] == "+TPAO"
    assert iw["form_amount_before"] > iw["form_amount_after"] > 0
    imp = next(r for r in d["impurities"] if r["id"] == s.id)
    assert imp["isobaric_with"]["adduct_form"] == "+TPAO"
    assert all("isobaric_with" in r for r in d["impurities"])
    # the split species is no adduct form: listed in neither reading's forms
    assert not [f for f in d["adduct_forms"]["forms"] if f.get("id") == s.id]
    write_outputs(res, tmp_path, report=True, plots=False)
    csv = (tmp_path / "species.csv").read_text()
    assert "isobaric_with" in csv.splitlines()[0] and "+TPAO form of species 0" in csv
    import csv as csv_module

    with open(tmp_path / "species.csv", newline="") as fh:
        table = list(csv_module.DictReader(fh))
    head = list(table[0])
    at = head.index("isobaric_with")
    assert head[at + 1:at + 3] == ["isobaric_form_amount_before", "isobaric_form_amount_after"]
    row_s = next(r for r in table if int(r["id"]) == s.id)
    assert float(row_s["isobaric_form_amount_before"]) == pytest.approx(iw["form_amount_before"])
    assert float(row_s["isobaric_form_amount_after"]) == pytest.approx(iw["form_amount_after"])
    assert all(r["isobaric_form_amount_before"] == "" for r in table if int(r["id"]) != s.id)
    html = (tmp_path / "report.html").read_text()
    assert "Species isobaric with an adduct form" in html and "+TPAO form of" in html
    # merging adduct forms changes no split
    run, species = _rendered()
    merged = _process(monkeypatch, species, run, merge_adduct_forms=True)
    assert [x.isobaric_with for x in merged.species if x.isobaric_with] == [(0, "+TPAO")]
    assert any(r["id"] == s.id for r in merged.impurities)


def test_no_isobaric_split_overrides_the_method_and_is_recorded(monkeypatch):
    run, species = _rendered()
    res = _process(monkeypatch, species, run, split_isobaric_forms=False)
    assert not [s for s in res.species if s.isobaric_with is not None]
    d = res.summary()
    assert d["isobaric_split"] == {"on": False, "set_by": "option", "min_percent": 0.5,
                                   "min_form_percent": 10.0, "view": "split"}
    assert "adduct_profile_checks" not in d and "noise" not in d
    assert d["software"]["settings"]["split_isobaric_forms"] is False
    # a method that does not split writes none of the three keys
    run, species = _rendered()
    method = Method.load("rda_iprp_neg_oligo")
    method.linking.split_isobaric_forms = False
    d = _process(monkeypatch, species, run, method=method).summary()
    assert not {"adduct_profile_checks", "noise", "isobaric_split"} & set(d)


def test_the_processing_leaves_an_impurity_seen_on_one_charge_state_a_candidate(monkeypatch):
    """The same excess, its ions rendered on one charge state only: the reader's confirmation
    fails and it stays in the parent's +TPAO form, a candidate."""
    run, species = _rendered(isobaric_charges={9: 1.0}, isobaric=0.5)
    res = _process(monkeypatch, species, run)
    assert not [s for s in res.species if s.isobaric_with is not None]
    row = next(c for c in res.adduct_profile_checks if c["outcome"] == "candidate")
    assert row["form"] == "+TPAO" and row["confirmation"]["n"] < iso.CONFIRM_STATES
    assert any(f.startswith(iso.CANDIDATE_FLAG) for f in res.species[0].flags)


def test_the_split_view_shows_split_species_as_their_parent_s_form(monkeypatch):
    """set_split_view: split species shown as part of their parent's form (the desktop
    application's box) without reprocessing, and back; recorded with what set it."""
    from lcmsdeconv.process import set_split_view

    run, species = _rendered()
    res = _process(monkeypatch, species, run)
    s = next(x for x in res.species if x.isobaric_with is not None)
    rows = {r["id"]: dict(r) for r in res.impurities}
    set_split_view(res, True, "desktop application")
    assert res.isobaric_split["view"] == "as forms"
    assert res.isobaric_split["view_set_by"] == "desktop application"
    assert s.id not in {r["id"] for r in res.impurities}
    parent = next(r for r in res.impurities if r["id"] == 0)
    assert parent["area_all_forms"] == pytest.approx(rows[0]["area_all_forms"]
                                                     + s.total_intensity, rel=1e-9)
    set_split_view(res, False, "desktop application")
    assert res.isobaric_split["view"] == "split"
    assert {r["id"]: r["percent"] for r in res.impurities} == {
        k: v["percent"] for k, v in rows.items()}


def test_the_provenance_records_the_profile_tests_and_the_split(monkeypatch, tmp_path):
    """With provenance, each species carries its profile tests as the parent (per scan: the
    form's reading, the share model, the residual and the error) and its per-scan errors; the
    split species how it was split, and the parent a merge record naming the split."""
    run, species = _rendered()
    res = _process(monkeypatch, species, run, provenance=True)
    s = next(x for x in res.species if x.isobaric_with is not None)
    recs = {r["id"]: r for r in res.provenance.species}
    parent = recs[0]
    test = next(t for t in parent["profile_tests"] if t["form"] == "+TPAO")
    assert test["outcome"] == "split" and test["species"] == s.id
    ps = test["per_scan"]
    assert len(ps["rt"]) == len(ps["form"]) == len(ps["share_model"]) == len(ps["sigma"])
    assert np.allclose(np.asarray(ps["form"]) - np.asarray(ps["share_model"]), ps["residual"])
    assert set(parent["eic"]["sigma"]) >= {"base", "+TPAO"}
    merge = next(m for m in parent["merges"] if m["step"] == "isobaric_split")
    assert merge["joined"]["species_id"] == s.id and merge["counted"] is False
    assert merge["adduct_form"] == "+TPAO"
    split = recs[s.id]
    assert split["isobaric_with"]["species"] == 0 and split["isobaric_with"]["ratio"] >= 1.5
    assert "split from that form" in split["mass_from"]["how"]
    from lcmsdeconv.io.results import write_outputs

    write_outputs(res, tmp_path, report=True, plots=False, provenance=True)
    prov = json.loads((tmp_path / "provenance.json").read_text(encoding="utf-8"))
    assert any(m["step"] == "isobaric_split" for r in prov["species"] for m in r["merges"])
    assert (tmp_path / "provenance.html").exists()


def test_the_command_line_turns_the_split_off_for_a_run(monkeypatch, tmp_path):
    """`lcmsdeconv process --no-isobaric-split` processes the run without the split and says so;
    without it the method's setting splits and the console counts the splits and candidates."""
    from click.testing import CliRunner

    import lcmsdeconv.process
    from lcmsdeconv.cli import main
    from lcmsdeconv.io.mzml_writer import write_mzml

    real = lcmsdeconv.process.process_run
    rendered, species = _rendered()

    def patched(run, method, **kw):
        return _process(monkeypatch, species, rendered, method=method, runner=real,
                        split_isobaric_forms=kw.get("split_isobaric_forms"))

    path = write_mzml(Run([Spectrum(np.array([1000.0, 1001.0]), np.array([5.0, 4.0]),
                                    rt=float(t), polarity=-1) for t in TR], name="r"),
                      tmp_path / "r.mzML")
    monkeypatch.setattr(lcmsdeconv.process, "process_run", patched)
    runner = CliRunner()
    res = runner.invoke(main, ["process", str(path), "-m", "rda_iprp_neg_oligo", "-o",
                               str(tmp_path / "a"), "--no-report", "--no-isobaric-split"])
    assert res.exit_code == 0, res.output
    assert "not split from it (--no-isobaric-split)" in res.output
    s = json.loads((tmp_path / "a" / "results.json").read_text(encoding="utf-8"))
    assert s["isobaric_split"]["on"] is False and s["isobaric_split"]["set_by"] == "option"
    assert not any(x.get("isobaric_with") for x in s["species"])
    rendered, species[:] = _rendered()
    res = runner.invoke(main, ["process", str(path), "-m", "rda_iprp_neg_oligo", "-o",
                               str(tmp_path / "b"), "--no-report"])
    assert res.exit_code == 0, res.output
    assert "1 split from it by their elution profile" in res.output
    s = json.loads((tmp_path / "b" / "results.json").read_text(encoding="utf-8"))
    assert s["isobaric_split"]["set_by"] == "method"
    assert sum(1 for x in s["species"] if x.get("isobaric_with")) == 1
    assert real is not lcmsdeconv.process.process_run

# -- the confirmation's chance level, the band reader's lighter walk and the floors on rendered
# scans; the noise and the sources on traces


def test_the_confirmation_s_chance_level_passes_noise_on_about_one_state_in_1000():
    """The chance level of a charge state (1.3 times the 99th percentile of the reader's height
    statistic at positions off the parent's envelopes) on pure-noise spectra, the noise summed
    over 1-9 scans, windows of 6-36 points: about one window in 1000 passes it on another stretch
    of the spectrum. Positions whose surroundings reach an avoided interval are left out."""
    from lcmsdeconv.process import _height_null

    rng = np.random.default_rng(2)
    a = AXIS < 1050.0
    none = np.empty((0, 2))
    fails = tot = 0
    for n_scans, half in ((1, 0.05), (4, 0.15), (9, 0.3)):
        for _ in range(5):
            y = np.abs(rng.normal(0.0, 15.0, (n_scans, AXIS.size))).sum(0)
            null = _height_null(AXIS[a], y[a], half, none)
            assert null.size >= 600
            level = iso.CONFIRM_FACTOR * np.quantile(null, iso.CONFIRM_QUANTILE)
            ev = _height_null(AXIS[~a], y[~a], half, none, max_positions=10 ** 6)
            fails += int(np.sum(ev >= level))
            tot += ev.size
    assert 1e-4 < fails / tot < 2.5e-3
    y = np.abs(rng.normal(0.0, 15.0, AXIS.size))
    y[(AXIS > 1000.0) & (AXIS < 1000.2)] += 1e5
    every = 10 ** 6  # every position, none skipped by the stride
    assert _height_null(AXIS, y, 0.1, none, max_positions=every).max() > 5e4
    assert _height_null(AXIS, y, 0.1, np.array([[999.9, 1000.3]]), max_positions=every).max() < 500.0


def test_the_reader_s_confirmation_needs_the_chance_level_and_half_the_form_s_prediction():
    """The band reader read directly on rendered scans of a parent and its +TPAO form (a quarter
    of its base form): where no ions are and the form is predicted to hold none there, the noise
    reads above the prediction on every charge state and below its chance level, so none passes;
    at the form's own ions predicted a quarter low, every state reads far above its chance level
    and none passes either (the reading must stand half the prediction above it), while
    predicted at less than half its height, every state passes."""
    from lcmsdeconv.process import _band_reader

    run, species = _scene({"+TPAO": 0.25}, M0, "+TPAO", 0.0)
    read = _band_reader(run, TOF, {})
    p, band = species[0], (float(TR[0]), float(TR[-1]))
    empty = read(p, M0 + 600.0, band, share=0.0)["confirm"]
    assert empty["n"] == 0 and len(empty["level"]) == len(ZH)
    assert all(0.0 < v < 1.0 for v in empty["level"].values())
    low = read(p, M0 + TPAO, band, share=0.25 / 1.3)["confirm"]
    assert low["n"] == 0 and min(low["level"].values()) > 3.0
    assert sorted(read(p, M0 + TPAO, band, share=0.1)["confirm"]["charges"]) == sorted(ZH)


def test_the_form_standing_out_on_six_states_needs_the_ions_on_four(monkeypatch):
    """Rendered scans: an impurity in the parent's +TPAO column whose ions stand on three charge
    states while the parent's form stands out on all six in its band stays a candidate; on all
    six it is split."""
    run, species = _scene({"+TPAO": 0.25}, M0 + TPAO + 1.0, "+TPAO", 0.15, apex=38,
                          charges={8: 1.0, 9: 0.9, 10: 0.6})
    res = _process(monkeypatch, species, run)
    assert not [s for s in res.species if s.isobaric_with is not None]
    row = next(c for c in res.adduct_profile_checks if c["outcome"] == "candidate")
    assert len(row["confirmation"]["expected"]) >= 5 and row["confirmation"]["n"] >= 3
    assert "charge states the form itself stands out on" in row["candidate_reason"]
    run, species = _scene({"+TPAO": 0.25}, M0 + TPAO + 1.0, "+TPAO", 0.15, apex=38)
    res = _process(monkeypatch, species, run)
    assert [s.isobaric_with for s in res.species if s.isobaric_with] == [(0, "+TPAO")]


def test_the_lighter_walk_knows_the_parent_s_own_forms(monkeypatch):
    """The band reader's lighter-envelope walk: an excess one sodium above the parent's own,
    taller +Na form is no unlisted species' form (the parent's columns are listed); an excess
    whose envelope one sodium lighter is taller on all its charge states and held by no species
    is that unlisted species' +Na form, flagged and not split."""
    run, species = _scene({"+Na": 0.6, "+2Na": 0.03}, M0 + 2 * NA + 1.0, "+2Na", 0.08,
                          apex=38)
    res = _process(monkeypatch, species, run)
    rows = [c for c in res.adduct_profile_checks if c["form"] == "+2Na"]
    assert rows and not [c for c in rows if c["outcome"] == "form_of_unlisted"]
    assert [c["outcome"] for c in rows if c.get("mass") is not None] in (["split"], ["candidate"])
    run, species = _scene({"+TPAO": 0.25}, M0 + TPAO + 1.0, "+TPAO", 0.15,
                          extra=[(M0 + TPAO + 1.0 - NA, 3.0)])
    res = _process(monkeypatch, species, run)
    assert not [s for s in res.species if s.isobaric_with is not None]
    row = next(c for c in res.adduct_profile_checks if c["form"] == "+TPAO")
    assert row["outcome"] == "form_of_unlisted" and row["lighter"]["form"] == "+Na"
    assert abs(row["lighter"]["mass"] - (M0 + TPAO + 1.0 - NA)) < 1.0
    assert any(f.startswith(iso.UNLISTED_FLAG) for f in res.species[0].flags)


def test_a_species_at_the_split_species_sodium_form_is_marked_its_form(monkeypatch):
    """After a split the forms are marked again: a co-eluting species one sodium above the split
    species becomes its +Na form, not an impurity."""
    run, species = _rendered()
    first = _process(monkeypatch, species, run)
    s = next(x for x in first.species if x.isobaric_with is not None)
    run, species = _rendered()
    amount = 0.3 * s.total_intensity / trapezoid(_band(30, 10, 80), TR)
    y, sy = _noisy(amount * _band(30, 10, 80), np.random.default_rng(5), g=2.0, c=0.03,
                   floor=300.0)
    q = Species(20, s.mass + NA, "average", -1, "ps_dna", TR.copy(), y, {"base": y}, dict(ZH),
                region_id=0, adduct_sigma={"base": sy})
    res = _process(monkeypatch, species + [q], run)
    new = next(x for x in res.species if x.isobaric_with is not None)
    assert new.mass == pytest.approx(s.mass)
    q = next(x for x in res.species if x.id == 20)
    assert q.adduct_form_of == new.id and q.adduct_form == "+Na"
    assert 20 not in {r["id"] for r in res.impurities}


def test_the_method_s_run_floor_makes_a_small_split_a_candidate(monkeypatch):
    """linking.isobaric_min_percent: at 5 % the rendered impurity (a few percent of the run)
    stays a candidate, "below 5 % of the run"."""
    run, species = _rendered()
    method = Method.load("rda_iprp_neg_oligo")
    method.linking.isobaric_min_percent = 5.0
    res = _process(monkeypatch, species, run, method=method)
    assert not [s for s in res.species if s.isobaric_with is not None]
    row = next(c for c in res.adduct_profile_checks if c["outcome"] == "candidate")
    assert "below 5 % of the run" in row["candidate_reason"] and 0.5 < row["percent_of_run"] < 5
    assert res.summary()["isobaric_split"]["min_percent"] == 5.0


def test_the_method_s_form_floor_makes_a_small_split_a_candidate(monkeypatch):
    """linking.isobaric_min_form_percent: the rendered impurity is split at the default and at 0,
    and stays a candidate ("below 99 % of the form") where the floor is set above its share."""
    for floor, split in ((10.0, True), (0.0, True), (99.0, False)):
        run, species = _rendered()
        method = Method.load("rda_iprp_neg_oligo")
        method.linking.isobaric_min_form_percent = floor
        res = _process(monkeypatch, species, run, method=method)
        assert bool([s for s in res.species if s.isobaric_with is not None]) is split
        assert res.summary()["isobaric_split"]["min_form_percent"] == floor
        assert res.summary()["software"]["settings"]["isobaric_min_form_percent"] == floor
        if not split:
            row = next(c for c in res.adduct_profile_checks if c["outcome"] == "candidate")
            assert "below 99 % of the form" in row["candidate_reason"]


def test_the_split_needs_the_frames_quantified(monkeypatch):
    """With deconvolution.quantify_frames off there are no per-scan errors to test with: nothing
    is tested or split, a warning says so and no checks are written."""
    run, species = _rendered()
    method = Method.load("rda_iprp_neg_oligo")
    method.deconvolution.quantify_frames = False
    res = _process(monkeypatch, species, run, method=method)
    assert any("needs deconvolution.quantify_frames" in w for w in res.warnings)
    assert not [s for s in res.species if s.isobaric_with is not None]
    d = res.summary()
    assert "adduct_profile_checks" not in d and "noise" not in d


def test_an_excess_short_of_the_statistic_s_bar_stays_in_the_form():
    """Excesses of 5.5 to 6.5 standard errors stay in the form ("below"); from 6.5 on they are
    tested further (the bar the split must meet)."""
    seen = []
    for frac in np.linspace(0.02, 0.2, 37):
        rng = np.random.default_rng(3)
        p = _parent(rng, extra=_late(frac))
        log = []
        iso.split_isobaric_forms(_quiet(rng) + [p], log=log)
        rec = next(r for r in log if r.get("parent") is p)
        seen.append((rec["z"], rec["outcome"]))
    near = [o for z, o in seen if 5.5 <= z < 6.5]
    assert near and set(near) == {"below"}
    above = [o for z, o in seen if z >= 6.5]
    assert above and "below" not in above


#: the excess (times a 0.25-share form) of the scan-correlation test, and what is left of the
#: excess after its source in the ratio test (times a 0.25-share form of a 3e5 parent)
FRAC_AR = 0.08
LEFT_RATIO = 0.4


def test_the_scans_correlation_is_read_and_widens_the_errors(monkeypatch):
    """Forms whose scan-to-scan noise correlates at 0.3 (first-order autoregressive): the run's
    noise reads a correlation well above what the same run with independent scans reads, and
    results.json's noise block carries it; an excess that the statistic takes with the scans
    independent, or with their correlation ignored, stays below the bar. (The second differences
    read these Gaussian bands' correlation high - about 0.25 for independent scans, 0.7 at 0.3 -
    which widens the errors further.)"""

    def run(rho):
        noisy = functools.partial(_noisy_ar, rho=rho)
        rng = np.random.default_rng(5)
        p = _parent(rng, extra=_late(FRAC_AR), noisy=noisy)
        log = []
        iso.split_isobaric_forms(_quiet(rng, noisy=noisy) + [p], log=log)
        return (next(r for r in log if r.get("outcome") == "noise"),
                next(r for r in log if r.get("parent") is p))

    noise, rec = run(0.3)
    noise_ind, rec_ind = run(0.0)
    assert noise["rho"] >= noise_ind["rho"] + 0.3
    assert iso.noise_block([noise])["scan_correlation"] == pytest.approx(noise["rho"])
    assert rec["outcome"] == "below" and rec_ind["outcome"] != "below"
    monkeypatch.setattr(iso, "scan_correlation_each", lambda series: 0.0)
    _noise, rec0 = run(0.3)
    assert rec0["z"] > rec["z"] and rec0["outcome"] != "below"


def test_a_source_explaining_most_of_the_excess_leaves_a_remainder_below_the_ratio():
    """The ratio guard again after attribution: a co-eluting neighbour's ions explain most of an
    excess in the parent's +Na column; what is left stands out but is within 1.5 times what the
    parent's share predicts over its band ("below_ratio"), so nothing is split."""
    rng = np.random.default_rng(4)
    q_trace = 4e5 * _band(42)
    p = _parent(rng, extra=0.08 * q_trace + _late(LEFT_RATIO, apex_s=38), top=3e6)
    qb, qs = _noisy(q_trace, rng)
    q = Species(7, p.mass + NA - 4.0, "average", -1, "ps_dna", T.copy(), qb,
                {"base": qb}, {10: 1.0}, region_id=1, adduct_sigma={"base": qs})
    log = []
    out = iso.split_isobaric_forms(_quiet(rng) + [p, q], log=log)
    assert not [s for s in out if s.isobaric_with is not None]
    rec = next(r for r in log if r.get("parent") is p)
    assert rec["outcome"] == "below_ratio" and rec["by"] is q
    assert rec["z_remainder"] >= iso.MIN_EXCESS_Z and rec["ratio"] < iso.MIN_EXCESS_RATIO


def test_a_species_split_from_one_parent_explains_its_ions_in_another_s_column():
    """One impurity's ions in two parents' columns (the stronger parent's +Na, the weaker's
    +TPAO at the same mass): split once, from the stronger parent; in the weaker parent's column
    the excess follows the species just split, explained by it, not split again."""
    rng = np.random.default_rng(3)
    imp = _late(0.4)
    a = _parent(rng, extra=imp, sid=0)
    b = _parent(rng, extra=0.6 * imp, top=2e5, mass=8100.0 + NA - TPAO, sid=1, label="+TPAO")
    names = AdductLibrary.from_mode("iprp", -1, include=["TPAO"]).names()
    log = []
    out = iso.split_isobaric_forms(_quiet(rng) + [a, b], log=log, names=names)
    new = [s for s in out if s.isobaric_with is not None]
    assert len(new) == 1 and new[0].isobaric_with == (0, "+Na")
    rec = next(r for r in log if r.get("parent") is b and r.get("form") == "+TPAO")
    assert rec["outcome"] == "explained" and rec["by"] is new[0]


def test_an_excess_at_the_edge_of_the_form_s_scans_is_left_as_a_neighbour_s_tail():
    """An excess whose apex lies at the last scans of the form (a neighbour's tail, its own apex
    unseen) is "edge" before any source is fitted to it: not split, and the parent's flags name
    no source."""
    rng = np.random.default_rng(6)
    q_trace = 4e5 * _band(64, fwhm_s=30.0)
    p = _parent(rng, extra=0.1 * q_trace)
    qb, qs = _noisy(q_trace, rng)
    q = Species(7, p.mass + NA - 4.0, "average", -1, "ps_dna", T.copy(), qb,
                {"base": qb}, {10: 1.0}, region_id=1, adduct_sigma={"base": qs})
    log = []
    out = iso.split_isobaric_forms(_quiet(rng) + [p, q], log=log)
    assert not [s for s in out if s.isobaric_with is not None]
    rec = next(r for r in log if r.get("parent") is p)
    assert rec["outcome"] == "edge" and rec["excess_apex"] >= T[-3] and "sources" not in rec
    assert not [f for f in p.flags if f.startswith(iso.EXPLAINED_FLAG)]


# -- the envelopes the species list holds where the excess is read: no evidence for it


def _co_eluting(neighbours=(), seed=23):
    """Scans of a parent (8 kDa) with a flat +TPAO share of 0.25 and ``neighbours`` ((mass,
    charges, height over the parent's base form)) co-eluting with it; and the parent."""
    rng = np.random.default_rng(seed)
    hp = _band(45, 10, 80)
    shape = _envelope(M0) + 0.25 * _envelope(M0 + TPAO)
    for mass, charges, height in neighbours:
        shape = shape + height * _envelope(mass, charges)
    scans = [Spectrum(AXIS.copy(), (2.0e4 * hp[k] * shape
                                    + np.abs(rng.normal(0.0, 15.0, AXIS.size))).astype(np.float32),
                      rt=float(t), polarity=-1, is_profile=True) for k, t in enumerate(TR)]
    amount = 6.0e5 * hp
    p = Species(0, M0, "average", -1, "ps_dna", TR.copy(), 1.25 * amount,
                {"base": amount, "+TPAO": 0.25 * amount}, dict(ZH), region_id=0)
    return Run(scans, name="co-eluting"), p


def test_a_listed_co_eluting_envelope_neither_confirms_a_state_nor_raises_the_level():
    """The band reader read directly at the parent's +TPAO form. A co-eluting species' envelope
    on the window of one of its charge states confirms that state where no list holds it (the
    form itself, predicted right, confirms none); listed, that state is not counted
    ("overlapped") and the others read as before. A co-eluting species with two adduct forms on
    five charge states clear of the windows raises every state's chance level some fifty times
    where no list holds it, so that the form predicted at less than half its height confirms on
    none; listed, the levels stay within a tenth of those without it, and every state confirms."""
    from lcmsdeconv.process import _band_reader

    m, band = M0 + TPAO, (float(TR[0]), float(TR[-1]))
    mq = 7 * ((m - 9 * MP) / 9 + MP)  # its seventh charge state on the form's ninth
    run, p = _co_eluting([(mq, {7: 1.0}, 0.3)])
    read = _band_reader(run, TOF, {})
    bare = read(p, m, band, share=0.25)["confirm"]
    assert bare["charges"] == [9] and bare["level"][9] > 10.0 and bare["overlapped"] == []
    listed = read(p, m, band, [(mq, (7,), 5)], share=0.25)["confirm"]
    assert listed["overlapped"] == [9] and listed["charges"] == [] and 9 not in listed["level"]
    assert {z: pytest.approx(v, rel=0.05, abs=0.05) for z, v in bare["level"].items()
            if z != 9} == listed["level"]
    qz = {4: 0.6, 5: 1.0, 6: 0.9, 7: 0.6, 8: 0.4}
    q = [(5130.0, qz, 0.3), (5130.0 + NA, qz, 0.12), (5130.0 + TPAO, qz, 0.09)]
    run, p = _co_eluting()
    alone = _band_reader(run, TOF, {})(p, m, band, share=0.1)["confirm"]
    run, p = _co_eluting(q)
    read = _band_reader(run, TOF, {})
    bare = read(p, m, band, share=0.1)["confirm"]
    listed = read(p, m, band, [(x, tuple(qz), 5) for x, _z, _h in q], share=0.1)["confirm"]
    assert sorted(alone["charges"]) == sorted(ZH) == sorted(listed["charges"])
    assert bare["charges"] == [] and listed["overlapped"] == []
    for z, v in alone["level"].items():
        assert bare["level"][z] < v / 20.0
        assert listed["level"][z] == pytest.approx(v, rel=0.1)


def test_the_parent_s_listed_envelopes_and_those_at_the_mass_read_are_the_test_s_own():
    """The band reader read directly at the parent's +TPAO form, an unlisted envelope on its
    ninth charge state's window as above. Listed under the parent's own id, or as a co-eluting
    species' envelope within three envelope sigmas of the mass read, an envelope is no
    co-eluting species' to read off: the parent's envelopes are read off already, and the ions
    at the mass read are what the test weighs. The confirmation is the one without it. Asked
    5 Da light, the reader reads the form's envelope: envelopes 6 Da above the mass read and 6
    Da below the mass asked (11 Da from the other) are the test's own too."""
    from lcmsdeconv.process import _band_reader

    m, band = M0 + TPAO, (float(TR[0]), float(TR[-1]))
    mq = 7 * ((m - 9 * MP) / 9 + MP)
    run, p = _co_eluting([(mq, {7: 1.0}, 0.3)])
    read = _band_reader(run, TOF, {})
    bare = read(p, m, band, share=0.25)["confirm"]
    assert bare["charges"] == [9] and bare["overlapped"] == []
    assert read(p, m, band, [(mq, (7,), p.id)], share=0.25)["confirm"] == bare
    assert read(p, m, band, [(m + 1.0, tuple(ZH), 5)], share=0.25)["confirm"] == bare
    low = read(p, m - 5.0, band, share=0.25)
    assert low["mass"] == pytest.approx(m, abs=1.0)
    for listed in ([(low["mass"] + 6.0, tuple(ZH), 5)], [(m - 11.0, tuple(ZH), 5)]):
        assert read(p, m - 5.0, band, listed, share=0.25)["confirm"] == low["confirm"]


def test_a_listed_neighbour_s_ions_on_the_form_s_charge_states_do_not_confirm_it(monkeypatch):
    """Through process_run: an impurity in the parent's +TPAO column whose ions stand on one
    charge state stays a candidate where a species listed beside it (half the form's mass, its
    charge states 3, 4 and 5 on the form's 6, 8 and 10) puts its own ions on three more of the
    form's states: those three are not counted (read off the parent's envelopes alone, the four
    states split it). The run's listed envelopes are those of the species eluting at the
    excess's apex, of their adduct columns holding an amount and of the species marked as their
    forms."""
    neighbour = ((M0 + TPAO + 1.6) / 2.0, {3: 1.0, 4: 1.0, 5: 1.0}, 1.0)
    run, species = _rendered(isobaric_charges={9: 1.0}, neighbour=neighbour)
    res = _process(monkeypatch, species, run)
    assert not [s for s in res.species if s.isobaric_with is not None]
    row = next(c for c in res.adduct_profile_checks if c["outcome"] == "candidate")
    conf = row["confirmation"]
    assert row["form"] == "+TPAO" and sorted(conf["overlapped"]) == [6, 8, 10]
    assert conf["charge_states"] == [9] and not {6, 8, 10} & set(conf["level"])
    run, species = _rendered(isobaric_charges={9: 1.0}, neighbour=neighbour)
    p, q = species[0], species[-1]
    marked = Species(9, p.mass + NA, "average", -1, "ps_dna", TR[50:].copy(), np.ones(30),
                     {"base": np.ones(30)}, {7: 1.0}, region_id=0)
    marked.adduct_form_of = p.id
    late = Species(10, 3333.0, "average", -1, "ps_dna", TR[60:].copy(), np.ones(20),
                   {"base": np.ones(20)}, {4: 1.0}, region_id=0)
    p.adduct_intensity["+2Na"] = np.zeros(TR.size)
    envs = iso._listed_envelopes(species + [marked, late], float(TR[30]))
    assert (q.mass, (3, 4, 5), 7) in envs and (p.mass + NA, (7,), 9) in envs
    assert (p.mass + TPAO, tuple(sorted(ZH)), 0) in [(pytest.approx(a), b, c) for a, b, c in envs]
    assert not [e for e in envs if e[2] == 10] and len([e for e in envs if e[2] == 0]) == 3


# -- a fitted form's reading that does not follow its species, taken out (trim_untracked_forms)


def test_pure_adduct_forms_are_not_trimmed():
    """Pure forms (a flat share, or one three times lower at the parent's top): nothing taken
    out of any column, in 5 runs of 31 forms each; every column tested is recorded, and what
    lies above the bound is a few percent of a form at most."""
    for drop, seed in ((0.0, 31), (2.0, 32)):
        rng = np.random.default_rng(seed)
        for _ in range(5):
            species = _quiet(rng) + [_parent(rng, drop=drop)]
            before = [s.adduct_intensity["+Na"].copy() for s in species]
            recs = iso.trim_untracked_forms(species)
            assert recs[0]["outcome"] == "noise"
            assert len([r for r in recs if r.get("form") is not None]) == len(species)
            assert not [r for r in recs if r.get("outcome") == "trimmed"]
            assert max(r["amount_above"] / r["amount_before"] for r in recs
                       if "amount_above" in r) < 0.05
            assert all(np.array_equal(s.adduct_intensity["+Na"], b)
                       for s, b in zip(species, before))
            assert not [f for s in species for f in s.flags if f.startswith(iso.TRIM_FLAG)]


def test_a_neighbour_s_tail_in_a_form_is_taken_out_and_attributed_to_no_species():
    """A stronger species' ions peaking 18 scans before the parent, read in its +Na column (half
    the form's amount): taken out of the column and the species' trace, the form left close to
    its share of the parent, the parent's flags saying how much; no species is made."""
    rng = np.random.default_rng(5)
    leak = _late(0.5, apex_s=12)
    p = _parent(rng, extra=leak)
    pure = 0.25 * 3e5 * _band(30)
    total0, base0 = p.total_intensity, p.base_intensity
    species = _quiet(rng) + [p]
    recs = iso.trim_untracked_forms(species)
    rec = next(r for r in recs if r.get("parent") is p)
    assert rec["outcome"] == "trimmed" and rec["bands"]
    assert rec["share"] == pytest.approx(0.25, rel=0.15)
    assert 0.7 < rec["amount_removed"] / trapezoid(leak, T) < 1.3
    left = trapezoid(p.adduct_intensity["+Na"], T)
    assert abs(left / trapezoid(pure, T) - 1.0) < 0.15
    assert rec["amount_before"] - rec["amount_removed"] == pytest.approx(left, rel=1e-6)
    assert p.total_intensity == pytest.approx(total0 - rec["amount_removed"], rel=1e-6)
    assert p.base_intensity == base0
    assert len(species) == 31 and not [s for s in species if s.isobaric_with is not None]
    flag = next(f for f in p.flags if f.startswith(iso.TRIM_FLAG))
    assert "+Na" in flag and "%" in flag


def test_a_tail_at_the_edge_of_the_form_s_scans_is_taken_out_unlike_the_split():
    """A neighbour's tail entering the window at its last scans: the split leaves it ("edge"),
    the trim takes it out."""
    def make():
        rng = np.random.default_rng(6)
        q_trace = 4e5 * _band(64, fwhm_s=30.0)
        return rng, _parent(rng, extra=0.1 * q_trace)

    rng, p = make()
    log = []
    iso.split_isobaric_forms(_quiet(rng) + [p], log=log)
    assert next(r for r in log if r.get("parent") is p)["outcome"] == "edge"
    rng, p = make()
    before = trapezoid(p.adduct_intensity["+Na"], T)
    rec = next(r for r in iso.trim_untracked_forms(_quiet(rng) + [p]) if r.get("parent") is p)
    assert rec["outcome"] == "trimmed"
    assert rec["bands"][0]["end"] == pytest.approx(T[-1])
    assert trapezoid(p.adduct_intensity["+Na"], T) < before


def test_a_column_a_folded_form_brought_is_not_trimmed():
    """A column a folded form brought amount to (the fold judged that form co-eluting): left
    as it is, recorded as "folded"."""
    rng = np.random.default_rng(5)
    p = _parent(rng, extra=_late(0.5, apex_s=12))
    col = float(trapezoid(p.adduct_intensity["+Na"], T))
    p.folded_forms = [AdductFormRecord(parent=p.id, adduct="+Na", how="folded", id=55,
                                       amount=col, amount_base=col, labels={"+Na": col})]
    before = p.adduct_intensity["+Na"].copy()
    rec = next(r for r in iso.trim_untracked_forms(_quiet(rng) + [p]) if r.get("parent") is p)
    assert rec["outcome"] == "folded"
    assert np.array_equal(p.adduct_intensity["+Na"], before)


def test_the_trim_is_a_linking_setting_off_in_every_bundled_method():
    from lcmsdeconv.core.method import bundled_methods

    for name in bundled_methods():
        assert Method.load(name).linking.trim_untracked_forms is False
    m = Method.load("orbitrap_iprp_neg_oligo")
    m.linking.trim_untracked_forms = True
    assert Method.from_dict(m.to_dict()).linking.trim_untracked_forms is True
    d = m.to_dict()
    d["linking"]["trim_untracked_forms"] = "yes"
    with pytest.raises(ValueError, match="trim_untracked_forms"):
        Method.from_dict(d)


def test_the_processing_trims_a_form_and_records_it(monkeypatch):
    """With the split off and the trim on, the impurity's ions in the parent's +TPAO column are
    taken out of it: results.json records the column ("form_trim") and the setting; with the
    setting off (every bundled method) neither the key nor a trimmed form appears."""
    run, species = _rendered()
    method = Method.load("rda_iprp_neg_oligo")
    method.linking.split_isobaric_forms = False
    method.linking.trim_untracked_forms = True
    res = _process(monkeypatch, species, run, method=method)
    d = res.summary()
    assert d["software"]["settings"]["trim_untracked_forms"] is True
    ft = d["form_trim"]
    assert ft["n_trimmed"] >= 1 and ft["n_tested"] >= ft["n_trimmed"]
    row = next(r for r in ft["forms"] if r["form"] == "+TPAO")
    assert row["species"] == 0 and 0 < row["amount_removed"] < row["amount_before"]
    p = next(s for s in res.species if s.id == 0)
    assert any(f.startswith(iso.TRIM_FLAG + "+TPAO") for f in p.flags)
    json.dumps(d)
    run, species = _rendered()
    method = Method.load("rda_iprp_neg_oligo")
    method.linking.split_isobaric_forms = False
    d = _process(monkeypatch, species, run, method=method).summary()
    assert "form_trim" not in d and d["software"]["settings"]["trim_untracked_forms"] is False


def test_the_trim_needs_the_frames_quantified(monkeypatch):
    run, species = _rendered()
    method = Method.load("rda_iprp_neg_oligo")
    method.deconvolution.quantify_frames = False
    method.linking.trim_untracked_forms = True
    res = _process(monkeypatch, species, run, method=method)
    assert any("trim_untracked_forms needs deconvolution.quantify_frames" in w
               for w in res.warnings)
    assert "form_trim" not in res.summary()
