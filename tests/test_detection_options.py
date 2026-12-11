"""Two optional rules for weak species beside a strong neighbour: a fitted species kept on its
own base envelopes (``deconvolution.shared_evidence_own_columns``), and the settings of both
(the candidate gate's ``deconvolution.coelution_subset`` is tested in ``test_coelution.py``)."""

import numpy as np
import pytest

from lcmsdeconv.chem.adducts import AdductLibrary
from lcmsdeconv.core.method import Method
from lcmsdeconv.core.model import Component, FrameResult
from lcmsdeconv.deconv.refine import SHARED_ADDUCTS_FLAG, drop_shared_evidence
from lcmsdeconv.features.link import link_species

LIB = AdductLibrary.from_mode("iprp", -1, exclude=("TEA", "DIPEA", "HFIP"))
STATE = next(s for s in LIB.states() if s.label)
NEIGHBOUR = 8104.8


def _pair(measured=(9, 10), base=(7.0, 7.0)):
    """A strong species, and a weak one whose adduct form ``STATE`` has the strong one's mass:
    86 % of the weak one's fitted intensity lies on the strong one's base envelopes."""
    strong = Component(NEIGHBOUR, 2000.0, charges={9: 1000.0, 10: 1000.0},
                       adducts={"base": 2000.0}, columns={(9, ""): 1000.0, (10, ""): 1000.0})
    cols = {(9, ""): base[0], (10, ""): base[1], (9, STATE.label): 40.0, (10, STATE.label): 46.0}
    weak = Component(NEIGHBOUR - STATE.mass, sum(cols.values()),
                     charges={9: base[0] + 40.0, 10: base[1] + 46.0},
                     adducts={"base": sum(base), STATE.label: 86.0}, columns=cols,
                     confirmed_charges=None if measured is None else set(measured))
    return strong, weak


def test_a_species_with_base_envelopes_of_its_own_at_two_charge_states_can_stay():
    strong, weak = _pair()
    assert drop_shared_evidence([strong, weak], LIB, -1) == [strong]

    strong, weak = _pair()
    dropped: list = []
    out = drop_shared_evidence([strong, weak], LIB, -1, own_states=2, dropped=dropped)
    assert out == [strong, weak]
    # the adduct envelopes on the neighbour's are taken from it, and it says so
    assert weak.columns == {(9, ""): 7.0, (10, ""): 7.0} and weak.intensity == 14.0
    assert weak.adducts == {"base": 14.0} and weak.charges == {9: 7.0, 10: 7.0}
    assert SHARED_ADDUCTS_FLAG in weak.flags
    (record,) = dropped
    assert record["step"] == "shared_evidence" and record["whole"] is False
    assert set(record["columns"]) == {(9, STATE.label), (10, STATE.label)}
    assert record["attributed_to"] == [strong]


def test_the_flag_of_a_kept_component_reaches_the_linked_species():
    frames = []
    for t in np.linspace(1.0, 2.0, 9):
        h = float(np.exp(-0.5 * ((t - 1.5) / 0.15) ** 2))
        comps = [Component(mass=5000.0, intensity=10.0 * h, compound_class="ps_rna", id=0,
                           charges={3: 6.0 * h, 4: 4.0 * h}, adducts={"base": 10.0 * h}),
                 Component(mass=4000.0, intensity=5.0 * h, compound_class="ps_rna", id=1,
                           charges={2: 3.0 * h, 3: 2.0 * h}, adducts={"base": 5.0 * h},
                           flags=[SHARED_ADDUCTS_FLAG] if 1.3 < t < 1.7 else [])]
        frames.append(FrameResult(rt=float(t), polarity=-1, components=comps,
                                  residual_fraction=0.0))
    by_mass = {round(s.mass): s for s in link_species(frames)}
    assert SHARED_ADDUCTS_FLAG in by_mass[4000].flags
    assert SHARED_ADDUCTS_FLAG not in by_mass[5000].flags


def test_own_base_envelopes_count_only_at_measured_charge_states():
    # one of the two base envelopes is a fitted state the decoder's gate did not measure
    strong, weak = _pair(measured=(9,))
    assert drop_shared_evidence([strong, weak], LIB, -1, own_states=2) == [strong]
    # without a gate record every fitted state counts
    strong, weak = _pair(measured=None)
    assert drop_shared_evidence([strong, weak], LIB, -1, own_states=2) == [strong, weak]


def test_a_charge_misreading_is_dropped_whatever_the_setting():
    # every envelope of the weaker reading, base envelopes included, is the stronger species'
    strong = Component(NEIGHBOUR, 2000.0, charges={9: 1000.0, 10: 1000.0},
                       adducts={"base": 2000.0}, columns={(9, ""): 1000.0, (10, ""): 1000.0})
    reading = Component(NEIGHBOUR, 20.0, charges={9: 10.0, 10: 10.0}, adducts={"base": 20.0},
                        columns={(9, ""): 10.0, (10, ""): 10.0}, confirmed_charges={9, 10})
    assert drop_shared_evidence([strong, reading], LIB, -1, own_states=2) == [strong]


def test_the_two_settings_reach_the_decoder_and_the_summary():
    from lcmsdeconv.process import _deconv_params

    m = Method()
    p = _deconv_params(m)
    assert (p.shared_evidence_own_states, p.coelution_subset) == (0, False)
    m.deconvolution.shared_evidence_own_columns = True
    m.deconvolution.coelution_subset = True
    p = _deconv_params(m)
    assert (p.shared_evidence_own_states, p.coelution_subset) == (2, True)
    again = Method.from_dict(m.to_dict())
    assert again.deconvolution.shared_evidence_own_columns is True
    assert again.deconvolution.coelution_subset is True
    for name in ("shared_evidence_own_columns", "coelution_subset"):
        with pytest.raises(ValueError, match=name):
            Method.from_dict({"deconvolution": {name: "yes"}})


# --- a candidate that passed the gate only by a relaxed test (Candidate.relaxed) ---------------

NH4 = 17.030525
PEPTIDE = 2689.10


def test_a_candidate_of_a_relaxed_test_is_not_the_base_form_of_an_ordinary_one():
    from lcmsdeconv.deconv.decode import Candidate, dedupe_adduct_candidates

    def pair(light_relaxed, heavy_relaxed, light_score=4000.0, heavy_score=32000.0):
        light = Candidate(PEPTIDE - 2 * NH4, light_score, {3, 4}, relaxed=light_relaxed)
        heavy = Candidate(PEPTIDE - NH4, heavy_score, {3, 4, 5}, relaxed=heavy_relaxed)
        return sorted(dedupe_adduct_candidates([light, heavy], {"NH4": NH4}),
                      key=lambda c: c.mass)

    # two ordinary candidates an ammonium apart: the lighter is the base form of both
    (one,) = pair(False, False)
    assert abs(one.mass - (PEPTIDE - 2 * NH4)) < 1e-9 and one.score == 32000.0
    # the lighter passed on a relaxed test only: the heavier is no form of it, whichever is
    # the stronger
    for scores in ((4000.0, 32000.0), (32000.0, 4000.0)):
        light, heavy = pair(True, False, *scores)
        assert abs(heavy.mass - (PEPTIDE - NH4)) < 1e-9 and not heavy.relaxed
        assert light.relaxed and light.charges == {3, 4}
    # the heavier one did: it is the ordinary one's adduct form, as any candidate is
    for scores in ((4000.0, 32000.0), (32000.0, 4000.0)):
        (one,) = pair(False, True, *scores)
        assert abs(one.mass - (PEPTIDE - 2 * NH4)) < 1e-9 and not one.relaxed
    # both did: as two ordinary candidates, and the one kept is marked
    (one,) = pair(True, True)
    assert abs(one.mass - (PEPTIDE - 2 * NH4)) < 1e-9 and one.relaxed


def _peptide_pair(relaxed, shift_main=0.27, shift_weak=-0.26):
    """A peptide and a weak component two ammonia below it, each measured off where its
    templates sit: the weak one's +2NH4 column lies 0.54 Da from the peptide by the masses and
    0.01 Da by the templates."""
    lib = AdductLibrary.from_mode("rplc", 1)
    main = Component(PEPTIDE + shift_main, 1000.0, charges={3: 500.0, 4: 500.0},
                     adducts={"base": 1000.0}, columns={(3, ""): 500.0, (4, ""): 500.0},
                     template_shift=float(np.log(PEPTIDE / (PEPTIDE + shift_main))))
    low = PEPTIDE - 2 * NH4 - 0.01
    weak = Component(low + shift_weak, 60.0, charges={3: 30.0, 4: 30.0},
                     adducts={"base": 10.0, "+2NH4": 50.0},
                     columns={(3, ""): 5.0, (4, ""): 5.0, (3, "+2NH4"): 25.0, (4, "+2NH4"): 25.0},
                     template_shift=float(np.log(low / (low + shift_weak))), relaxed=relaxed)
    return lib, main, weak


def test_a_relaxed_components_adduct_columns_are_compared_where_the_templates_sit():
    from lcmsdeconv.deconv.refine import drop_coincident_adducts

    lib, main, weak = _peptide_pair(relaxed=False)
    assert drop_coincident_adducts([main, weak], lib) == [main, weak]
    assert weak.adducts == {"base": 10.0, "+2NH4": 50.0}  # 0.54 Da by the masses: kept

    lib, main, weak = _peptide_pair(relaxed=True)
    dropped: list = []
    assert drop_coincident_adducts([main, weak], lib, dropped=dropped) == [main, weak]
    assert weak.adducts == {"base": 10.0} and weak.intensity == 10.0
    assert weak.columns == {(3, ""): 5.0, (4, ""): 5.0}
    (d,) = dropped
    assert d["step"] == "coincident_adducts" and not d["whole"] and d["attributed_to"] == [main]
    assert set(d["columns"]) == {(3, "+2NH4"), (4, "+2NH4")}
    assert main.columns == {(3, ""): 500.0, (4, ""): 500.0}


def test_a_relaxed_component_holds_no_ordinary_components_base_form_however_strong():
    from lcmsdeconv.deconv.refine import drop_coincident_adducts

    # the fit gave the peptide's signal to the weak component's column: it is the stronger
    lib, main, weak = _peptide_pair(relaxed=True, shift_main=0.0, shift_weak=0.0)
    main.columns = {(3, ""): 20.0, (4, ""): 20.0}
    main.adducts, main.charges, main.intensity = {"base": 40.0}, {3: 20.0, 4: 20.0}, 40.0
    out = drop_coincident_adducts([main, weak], lib)
    assert out == [weak, main] and weak.adducts == {"base": 10.0}
    # without the mark the stronger component keeps its columns, as before
    lib, main, weak = _peptide_pair(relaxed=False, shift_main=0.0, shift_weak=0.0)
    main.columns = {(3, ""): 20.0, (4, ""): 20.0}
    main.adducts, main.charges, main.intensity = {"base": 40.0}, {3: 20.0, 4: 20.0}, 40.0
    drop_coincident_adducts([main, weak], lib)
    assert weak.adducts == {"base": 10.0, "+2NH4": 50.0}


def test_a_relaxed_component_without_a_base_form_is_no_species():
    from lcmsdeconv.deconv.refine import RELAXED_MIN_BASE, drop_coincident_adducts

    lib = AdductLibrary.from_mode("rplc", 1)

    def pair(relaxed, base):
        main = Component(PEPTIDE, 1000.0, charges={3: 1000.0}, adducts={"base": 1000.0},
                         columns={(3, ""): 1000.0})
        # its sodium form lies on nothing of the peptide's
        weak = Component(PEPTIDE - 100.0, base + 100.0, charges={3: base + 100.0},
                         adducts={"base": base, "+Na": 100.0},
                         columns={(3, ""): base, (3, "+Na"): 100.0}, relaxed=relaxed)
        return main, weak

    trace: list = []
    dropped: list = []
    main, weak = pair(True, 0.5 * RELAXED_MIN_BASE * 100.0)
    assert drop_coincident_adducts([main, weak], lib, trace=trace, dropped=dropped) == [main]
    assert trace[-1]["outcome"] == "relaxed_no_base"
    assert dropped[-1]["step"] == "relaxed_no_base" and dropped[-1]["whole"]
    # with a base form above the share, or without the mark, it stays as fitted
    for relaxed, base in ((True, 3.0 * RELAXED_MIN_BASE * 100.0), (False, 0.0)):
        main, weak = pair(relaxed, base)
        assert drop_coincident_adducts([main, weak], lib) == [main, weak]
        assert weak.adducts == {"base": base, "+Na": 100.0}


def test_an_ordinary_component_is_not_merged_into_a_relaxed_one_as_its_adduct_form():
    from lcmsdeconv.deconv.refine import _merge_adduct_components

    lib = AdductLibrary.from_mode("rplc", 1)

    def pair(relaxed):
        low = Component(PEPTIDE - NH4, 100.0, charges={3: 100.0}, adducts={"base": 100.0},
                        columns={(3, ""): 100.0}, relaxed=relaxed)
        high = Component(PEPTIDE, 60.0, charges={3: 60.0}, adducts={"base": 60.0},
                         columns={(3, ""): 60.0})
        comps = [low, high]
        _merge_adduct_components(comps, lib)
        return comps

    (one,) = pair(False)
    assert one.adducts == {"base": 100.0, "+NH4": 60.0}
    assert [c.mass for c in pair(True)] == [PEPTIDE - NH4, PEPTIDE]


def test_candidates_of_relaxed_tests_are_fitted_after_the_others():
    """A species and, an ammonium below it, a weak one admitted on a relaxed test with the
    higher score: fitted first, the weak one's ammonium column takes the species."""
    from lcmsdeconv.chem.instrument import InstrumentModel
    from lcmsdeconv.deconv.decode import Candidate
    from lcmsdeconv.deconv.refine import refine_frame
    from lcmsdeconv.deconv.templates import build_template
    from lcmsdeconv.nn.grid import LogMzGrid

    inst = InstrumentModel("tof", 45000.0)
    grid = LogMzGrid(400.0, 2000.0, 1e-5, 1)
    observed = np.zeros(grid.size)
    light = PEPTIDE - NH4
    for mass, height in ((PEPTIDE, 1e6), (light, 3e4)):
        for z in (2, 3, 4):
            t = build_template(mass, z, grid, inst, "peptide")
            observed[t.bins] += height * t.values
    x = grid.bin_to_mz(np.arange(grid.size))
    lib = AdductLibrary.from_mode("rplc", 1, exclude=("Na", "K"))

    def fit(relaxed):
        cands = [Candidate(light, 20.0, {2, 3, 4}, gate_charges={2, 3, 4}, gate_failed=set(),
                           relaxed=relaxed),
                 Candidate(PEPTIDE, 10.0, {2, 3, 4}, gate_charges={2, 3, 4}, gate_failed=set())]
        trace: list = []
        comps, _frac, _res = refine_frame(cands, grid, observed, 10.0, inst, "peptide", lib,
                                          raw_mz=x, raw_int=observed, trace=trace)
        order = [round(s["candidate"], 2) for s in trace if s["stage"] == "fit"]
        return order, {round(c.mass, 1): c for c in comps}

    order, comps = fit(relaxed=True)
    assert order == [round(PEPTIDE, 2), round(light, 2)]
    species = comps[round(PEPTIDE, 1)]
    assert species.adducts.get("base", 0.0) > 0.9 * species.intensity and not species.relaxed
    weak = comps[round(light, 1)]
    assert weak.relaxed and weak.intensity < 0.1 * species.intensity
    # by scores alone the lighter candidate is fitted first
    order, _comps = fit(relaxed=False)
    assert order[0] == round(light, 2)
