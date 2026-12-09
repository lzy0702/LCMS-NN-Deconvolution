"""Species below 1.2 kDa, seen within m/z 400-2500 only as singly and doubly charged ions."""

import numpy as np

from lcmsdeconv.chem.classes import class_isotope_pattern
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.core.model import Spectrum
from lcmsdeconv.deconv.decode import singly_charged_contradicted

MP = 1.00727646688
ORBI = InstrumentModel("orbitrap", 140000.0, mz_ref=200.0)
TRIMER, NC = 915.80, 5162.25
SINGLE = 1802.5  # an ion seen at z = 1 alone


def _profile(envelopes, lo=400.0, hi=2500.0, step=0.001, noise=0.0, seed=0):
    """Resolved isotopologue envelopes [(mass, z, height)] on one profile axis."""
    x = np.arange(lo, hi, step)
    y = np.abs(np.random.default_rng(seed).normal(0.0, noise, x.size)) if noise else np.zeros_like(x)
    for mass, z, h in envelopes:
        pat = class_isotope_pattern(mass, "ps_rna")
        mz = (pat.masses - pat.average_mass + mass - z * MP) / z
        sig = ORBI.fwhm(float(mz.mean())) / 2.3548
        for c, v in zip(mz, pat.abundances / pat.abundances.max()):
            if v > 1e-4:
                a, b = np.searchsorted(x, [c - 5 * sig, c + 5 * sig])
                y[a:b] += h * v * np.exp(-0.5 * ((x[a:b] - c) / sig) ** 2)
    return x, y


def test_an_envelope_of_higher_charge_is_not_singly_charged():
    """Every envelope has an isotopologue each 1.0034 Th, so it fills a singly charged comb;
    only a singly charged one has nothing between those positions. NC's non-covalent dimer
    [2M-5H]5- of the IP-RPLC NC run, read at z = 1, was a 2065 Da species at 0.8 % of NC."""
    for mass, z, contradicted in ((TRIMER, 1, False), (2240.3, 1, False), (4128.6, 2, True),
                                  (6193.3, 3, True), (2 * NC, 5, True)):
        centre = (mass - z * MP) / z
        x, y = _profile([(mass, z, 1e6)], lo=centre - 5.0, hi=centre + 5.0)
        assert singly_charged_contradicted(centre, 1.5, x, y, 1e3, float(y.max())) == contradicted


def _params(**kw):
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.process import _deconv_params

    params = _deconv_params(Method.load("orbitrap_iprp_neg_oligo"))
    for k, v in kw.items():
        setattr(params, k, v)
    return params


def _deconvolve(spectrum, params):
    from lcmsdeconv.deconv.classical import make_predictor
    from lcmsdeconv.deconv.pipeline import deconvolve_spectrum

    pred = make_predictor(None, z_max=40, instrument=ORBI)
    return [c.mass for c in deconvolve_spectrum(spectrum, pred, params, ORBI).components]


def test_a_trimer_is_found_on_its_singly_and_doubly_charged_ions():
    """The oligonucleotide method reaches down to 800 Da: below 1.2 kDa a species' z = 3 falls
    below m/z 400, and z = 1 counts as one of its two charge states (the IP-RPLC and IP-HILIC
    NC runs hold a 915 Da trimer at 0.4 and 1.1 % of NC)."""
    x, y = _profile([(TRIMER, 1, 2e6), (TRIMER, 2, 2e6)], noise=300.0)
    keep = y > 1500.0
    spec = Spectrum(x[keep], y[keep], rt=2.48, polarity=-1, is_profile=True)
    params = _params()
    assert params.mass_range[0] <= 800.0 and params.charge_range[0] == 1
    assert params.singly_charged_species is False
    assert any(abs(m - TRIMER) < 0.3 for m in _deconvolve(spec, params))
    # the method before: from 1 kDa, at charges 2 and up
    old = _params(mass_range=(1000.0, 60000.0), charge_range=(2, 40))
    assert not any(abs(m - TRIMER) < 2.0 for m in _deconvolve(spec, old))


def test_singly_charged_ions_alone_are_no_oligonucleotide(monkeypatch):
    """A species of the oligonucleotide method needs two charge states, z = 1 among them only
    where its envelope is singly charged: a singly charged ion alone, or a higher charge read
    at z = 1 (NC's dimer [2M-5H]5- at m/z 2064, beside NC's own z = 5 read at z = 2), is no
    species."""
    from lcmsdeconv.deconv import decode

    x, y = _profile([(SINGLE, 1, 2e6), (NC, 3, 4e6), (NC, 4, 5e6), (NC, 5, 1e6),
                     (2 * NC, 5, 6e5), (2 * NC, 6, 2e5), (2 * NC, 7, 1e5)], noise=300.0)
    keep = y > 1500.0
    spec = Spectrum(x[keep], y[keep], rt=18.2, polarity=-1, is_profile=True)

    def dimer_read_at_z1(found):
        return any(2060.0 < m < 2070.0 for m in found)

    def single(found):
        return any(abs(m - SINGLE) < 2.0 for m in found)

    from lcmsdeconv.deconv import pipeline

    found = _deconvolve(spec, _params())
    assert any(abs(m - NC) < 0.3 for m in found)
    assert not single(found) and not dimer_read_at_z1(found)
    # where singly charged species count, the ion alone is one (read 0.8 Da light); the dimer's
    # z = 5 read at z = 1 is a harmonic reading, whose ions show the isotope ladder of z = 5
    # (refine.drop_harmonic_readings)
    old = _deconvolve(spec, _params(singly_charged_species=True))
    assert single(old) and not dimer_read_at_z1(old)
    # without that test it is a species too
    monkeypatch.setattr(pipeline, "drop_harmonic_readings", lambda components, *a, **k: components)
    old = _deconvolve(spec, _params(singly_charged_species=True))
    assert single(old) and dimer_read_at_z1(old)
    # and so it is, beside NC's z = 5 read at z = 2, without the test of what lies between the
    # isotopologues of a z = 1 state
    monkeypatch.setattr(decode, "singly_charged_contradicted", lambda *a, **k: False)
    assert dimer_read_at_z1(_deconvolve(spec, _params()))


def test_a_mass_voted_for_by_z1_alone_is_picked_only_where_singly_charged_species_count():
    """The mass histogram's peak that z = 1 alone voted for is no candidate of the
    oligonucleotide method; beside z = 2 it is."""
    from lcmsdeconv.deconv.decode import ChargeSupport, pick_candidates

    lm = np.log(800.0) + np.arange(40000) * 5e-6
    hist = np.zeros(lm.size)
    p = 20000
    hist[p - 3:p + 4] = [1.0, 3.0, 6.0, 10.0, 6.0, 3.0, 1.0]

    def picked(zs, ok):
        support = ChargeSupport(np.full(len(zs), p), np.array(zs, dtype=np.int32), lm.size)
        return [sorted(c.charges) for c in pick_candidates(lm, hist, support,
                                                           singly_charged_ok=ok)]

    assert picked([1], False) == [] and picked([1], True) == [[1]]
    assert picked([1, 2], False) == [[1, 2]]
    assert picked([2], True) == []  # one charge state of two or more is no candidate either way


def test_the_gate_takes_z1_alone_only_where_singly_charged_species_count():
    """A candidate whose only envelope is its z = 1 is unsupported in the oligonucleotide method,
    like one seen at any other single charge state."""
    from lcmsdeconv.deconv.decode import Candidate, refine_candidate_masses

    x, y = _profile([(TRIMER, 1, 2e6)])
    for ok in (False, True):
        out = refine_candidate_masses([Candidate(TRIMER, 1.0, {1})], x, y, -1, noise_sigma=100.0,
                                      compound_class="ps_rna", resolution=140000.0,
                                      instrument=ORBI, profile=True, singly_charged_ok=ok)
        assert [sorted(c.charges) for c in out] == ([[1]] if ok else [])


def _z1_window(envelopes):
    """The arguments ``singly_charged_contradicted`` gets for the trimer's z = 1 window."""
    x, y = _profile(envelopes)
    centre = TRIMER - MP
    lo, hi = np.searchsorted(x, [centre - 1.5, centre + 1.5])
    return centre, 1.5, x, y, 3e3, float(y[lo:hi].max())


def test_z1_joins_a_species_only_where_its_envelope_is_singly_charged():
    """``observed_charges`` grows a species' charge states from its z = 2 down to z = 1 where an
    envelope sits there; without singly charged species that envelope must have no peaks between
    its isotopologues. A dimer's z = 2 on the trimer's z = 1 position is no z = 1 of the
    trimer."""
    from lcmsdeconv.deconv.refine import observed_charges

    def grown(envelopes, ok):
        x, y = _profile(envelopes)
        return observed_charges(TRIMER, {2}, x, y, 3e3, -1, "ps_rna", 140000.0, (400.0, 2500.0),
                                instrument=ORBI, singly_charged_ok=ok)

    own = [(TRIMER, 2, 2e6), (TRIMER, 1, 2e6)]
    dimer = [(TRIMER, 2, 2e6), (2 * TRIMER, 2, 2e6)]  # the dimer's z = 2 on m/z 914.8
    assert singly_charged_contradicted(*_z1_window(dimer)) is True
    assert singly_charged_contradicted(*_z1_window(own)) is False
    assert grown(own, False) == {1, 2} and grown(own, True) == {1, 2}
    assert grown(dimer, False) == {2}
    assert grown(dimer, True) == {1, 2}  # any envelope fills a z = 1 comb


def test_the_fit_needs_more_than_z1_unless_singly_charged_species_count():
    """A candidate whose fit holds z = 1 alone (its z = 2 explains nothing) is no species of the
    oligonucleotide method; where singly charged species count it is one."""
    from lcmsdeconv.chem.adducts import AdductLibrary
    from lcmsdeconv.deconv.decode import Candidate
    from lcmsdeconv.deconv.refine import refine_frame
    from lcmsdeconv.deconv.templates import build_template
    from lcmsdeconv.nn.grid import LogMzGrid

    grid = LogMzGrid(400.0, 2500.0, 2e-5, -1)
    spectrum = np.zeros(grid.size)
    t = build_template(TRIMER, 1, grid, ORBI, "ps_rna")
    spectrum[t.bins] += 1e6 * t.values
    lib = AdductLibrary.from_mode("iprp", -1, exclude=("TEA", "DIPEA", "HFIP", "K", "Na"),
                                  max_per_type=2, max_total=2)
    for ok, outcome in ((False, "charge_support"), (True, "accepted")):
        trace = []
        cand = Candidate(TRIMER, 1.0, {1, 2}, gate_charges={1, 2}, gate_failed=set())
        comps, _f, _r = refine_frame([cand], grid, spectrum.copy(), 100.0, ORBI, "ps_rna", lib,
                                     singly_charged_ok=ok, trace=trace)
        assert [r["outcome"] for r in trace if r.get("stage") == "fit"] == [outcome]
        assert [sorted(c.charges) for c in comps] == ([[1]] if ok else [])


def _votes(top1, top2, iso_z=None, top2_after_z1=None, mz=(1500.0, 1500.5)):
    """The vote accumulation on a grid with signal on two bins, the estimator's first and second
    choices given per bin as (z, p): {bin index: charges voted for}."""
    from lcmsdeconv.deconv.decode import accumulate_mass_histogram
    from lcmsdeconv.nn.grid import LogMzGrid
    from lcmsdeconv.nn.infer import ChargePrediction

    grid = LogMzGrid(mz_min=400.0, mz_max=2500.0, step=2e-5, polarity=-1)
    y = np.zeros(grid.size)
    at = [int(round((float(grid.mz_to_u(m)) - grid.u_min) / grid.step)) for m in mz]
    y[at] = 1e4
    z1, p1, z2, p2 = (np.zeros(grid.size, dtype=t) for t in (np.int16, np.float32) * 2)
    for i, (a, b) in zip(at, zip(top1, top2)):
        z1[i], p1[i] = a
        z2[i], p2[i] = b
    pred = ChargePrediction(z1, p1, z2, p2, np.zeros(grid.size, dtype=np.float32), 1.0)
    reader = None
    if iso_z is not None:
        reader = np.zeros(grid.size, dtype=np.int16)
        reader[at] = iso_z
    lm, hist, support = accumulate_mass_histogram(
        grid, y, pred, 1.0, mass_min=800.0, mass_max=20000.0, top2_after_z1=top2_after_z1,
        iso_z=reader)
    return lm, hist, support


def test_no_second_choice_vote_behind_a_first_choice_of_z1():
    """A network's restraint: a bin whose first choice is z = 1 casts no second-choice vote (the
    z = 4 a singly charged background ion would otherwise add to some heavier mass); a bin whose
    first choice is another charge keeps its second choice. Off by default."""
    top1, top2 = [(1, 0.6), (3, 0.6)], [(4, 0.3), (6, 0.3)]
    _lm, _h, free = _votes(top1, top2)
    assert sorted(free.charges.tolist()) == [1, 3, 4, 6]
    _lm, _h, held = _votes(top1, top2, top2_after_z1=0.0)
    assert sorted(held.charges.tolist()) == [1, 3, 6]
    # only behind a z = 1 first choice of at least the given probability
    _lm, _h, held = _votes(top1, top2, top2_after_z1=0.7)
    assert sorted(held.charges.tolist()) == [1, 3, 4, 6]


def test_no_vote_against_the_isotope_reader_s_charge():
    """Where the isotope reader reads a charge from resolved spacing, only votes for that charge
    count; a bin it does not read (0) keeps both choices."""
    top1, top2 = [(5, 0.6), (3, 0.6)], [(4, 0.3), (6, 0.3)]
    _lm, _h, s = _votes(top1, top2, iso_z=[4, 0])
    assert sorted(s.charges.tolist()) == [3, 4, 6]
    _lm, _h, s = _votes(top1, top2, iso_z=[2, 3])
    assert sorted(s.charges.tolist()) == [3]


def test_a_state_counts_only_where_a_first_choice_vote_names_it():
    """With ``min_top1`` a charge that only second-choice votes name is none of a candidate's
    states: two charges voted first make a candidate, one voted first and one voted second do
    not."""
    from lcmsdeconv.deconv.decode import ChargeSupport, pick_candidates

    lm = np.log(800.0) + np.arange(40000) * 5e-6
    hist = np.zeros(lm.size)
    p = 20000
    hist[p - 3:p + 4] = [1.0, 3.0, 6.0, 10.0, 6.0, 3.0, 1.0]

    def picked(first, min_top1):
        zs = np.array([2, 3, 3], dtype=np.int32)
        support = ChargeSupport(np.full(3, p), zs, lm.size, np.array([5.0, 1.0, 4.0]),
                                np.array(first))
        assert support.charges_in(p - 2, p + 3) == {2, 3}
        return [sorted(c.charges) for c in pick_candidates(lm, hist, support,
                                                           min_state_top1=min_top1)]

    assert picked([True, False, False], 0.0) == [[2, 3]]
    assert picked([True, False, False], 1e-9) == []
    assert picked([True, True, False], 1e-9) == [[2, 3]]
    # a share of the charge's own vote weight: z = 3 has 1 of 5 from first-choice votes
    assert picked([True, True, False], 0.5) == []
    # votes without weights (a support built by hand) are counted as before
    plain = ChargeSupport(np.full(2, p), np.array([2, 3], dtype=np.int32), lm.size)
    assert plain.charges_in(p - 2, p + 3, 1e-9) == {2, 3}


def test_the_vote_restraints_are_a_method_setting_for_networks_only(monkeypatch):
    """``deconvolution.restrain_network_votes`` sets the three restraints on the decoder of a run
    whose charge estimator is a network, never on the comb estimator's; results.json records the
    setting; anything but true or false is refused."""
    import pytest

    from lcmsdeconv import process
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.core.model import FrameResult, Run
    from lcmsdeconv.deconv.classical import CombPredictor
    from lcmsdeconv.nn.infer import ChargePredictor

    x = np.linspace(500.0, 2000.0, 4000)
    rng = np.random.default_rng(0)
    scans = [Spectrum(x, 50.0 + 5.0 * rng.random(x.size), rt=1.0 + 0.01 * k, polarity=-1,
                      is_profile=True) for k in range(30)]
    seen = []

    def fake(spec, predictor, params, *a, **k):
        seen.append(params)
        return FrameResult(spec.rt, spec.polarity, [], meta={})

    monkeypatch.setattr(process, "deconvolve_spectrum", fake)
    network = object.__new__(ChargePredictor)  # no model is run: the decoder is replaced

    def params_of(setting, predictor):
        del seen[:]
        method = Method.load("orbitrap_iprp_neg_oligo")
        method.deconvolution.restrain_network_votes = setting
        method.regions.rt_window = None
        result = process.process_run(Run(scans, name="votes"), method, predictor=predictor)
        assert result.summary()["software"]["settings"]["restrain_network_votes"] is setting
        return seen[0] if seen else None

    for setting, predictor, restrained in ((True, network, True), (False, network, False),
                                           (True, CombPredictor(z_max=20), False)):
        p = params_of(setting, predictor)
        if p is None:
            pytest.skip("the flat test run made no region")
        assert (p.vote_top2_after_z1 == 0.0) is restrained
        assert (p.state_min_top1 > 0) is restrained and p.vote_iso_veto is restrained
    with pytest.raises(ValueError, match="restrain_network_votes"):
        Method.from_dict({"deconvolution": {"restrain_network_votes": "yes"}})
    with pytest.raises(ValueError, match="isobaric_decoder_evidence"):
        Method.from_dict({"linking": {"isobaric_decoder_evidence": 1}})
