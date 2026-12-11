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


# ---- the bound on adduct columns (deconvolution.adduct_ratio_bound) --------------------------

def _component(mass, columns, **kw):
    charges: dict = {}
    adducts: dict = {}
    for (z, lab), v in columns.items():
        charges[z] = charges.get(z, 0.0) + v
        adducts[lab or "base"] = adducts.get(lab or "base", 0.0) + v
    return Component(mass, float(sum(columns.values())), charges=charges, adducts=adducts,
                     columns=dict(columns), **kw)


def _bound_case(weak_nh4=58.0, main_nh4=5.0, na_nh4=12.0):
    """A main peptide with a light ammonium load and, in its region, a weak component whose
    ammonium column outweighs its base form: a species 17 Da above its own loss of ammonia."""
    lib = AdductLibrary.from_mode("rplc", 1)
    nh4 = lib.state_of("+NH4").avg_mass
    main = _component(PEPTIDE, {(3, ""): 500.0, (4, ""): 500.0, (4, "+NH4"): main_nh4,
                                (4, "+Na"): 20.0}, id=0)
    weak = _component(PEPTIDE - 74.0, {(3, ""): 3.0, (4, ""): 4.0, (3, "+NH4"): weak_nh4 / 2,
                                       (4, "+NH4"): weak_nh4 / 2, (4, "+Na+NH4"): na_nh4,
                                       (4, "+Na"): 2.0, (4, "+2NH4"): 5.0}, id=1)
    return lib, nh4, main, weak


def test_an_adduct_column_above_the_regions_ratio_is_a_species_of_its_own():
    from lcmsdeconv.core.model import ADDUCT_BOUND_FLAG
    from lcmsdeconv.deconv.refine import bound_adduct_columns

    lib, nh4, main, weak = _bound_case()
    dropped: list = []
    out = bound_adduct_columns([main, weak], lib, 10.0, dropped=dropped)
    assert len(out) == 3 and out[0] is main and out[1] is weak
    new = out[2]
    # the ammonium columns are the new species' base form, the states holding an ammonium follow
    # under what is left of them, and the component keeps its base form and its sodium form
    assert new.mass == pytest.approx(weak.mass + nh4) and new.template_shift == 0.0
    assert new.columns == {(3, ""): 29.0, (4, ""): 29.0, (4, "+Na"): 12.0, (4, "+NH4"): 5.0}
    assert new.adducts == {"base": 58.0, "+Na": 12.0, "+NH4": 5.0}
    assert new.intensity == pytest.approx(75.0) and new.id == 2
    assert weak.columns == {(3, ""): 3.0, (4, ""): 4.0, (4, "+Na"): 2.0}
    assert weak.adducts == {"base": 7.0, "+Na": 2.0} and weak.intensity == pytest.approx(9.0)
    assert ADDUCT_BOUND_FLAG in weak.flags
    assert new.flags == [f"{ADDUCT_BOUND_FLAG}: +NH4 of {weak.mass:.2f} Da"]
    # the strongest species keeps every column: it is the measure
    assert main.columns[(4, "+NH4")] == 5.0 and not main.flags
    (rec,) = dropped
    assert rec["step"] == "adduct_bound" and rec["component"] is weak and not rec["whole"]
    assert rec["attributed_to"] == [new] and sum(rec["columns"].values()) == pytest.approx(75.0)


def test_the_bound_follows_the_strongest_species_and_never_falls_under_the_floor():
    from lcmsdeconv.deconv.refine import bound_adduct_columns

    # off: nothing changes
    lib, _nh4, main, weak = _bound_case()
    assert bound_adduct_columns([main, weak], lib, 0.0) == [main, weak]
    assert weak.adducts["+NH4"] == 58.0
    # an ammonium form below the component's own base form is an adduct form whatever the
    # main species shows (floor 1)
    lib, _nh4, main, weak = _bound_case(weak_nh4=6.0, na_nh4=3.0)
    assert len(bound_adduct_columns([main, weak], lib, 10.0)) == 2
    assert weak.adducts["+NH4"] == 6.0
    # a main species under a heavy ammonium load (0.9 of its base form): ten times that ratio
    # lets the weak component's ammonium form stand at 8.3 times its base form
    lib, _nh4, main, weak = _bound_case(main_nh4=900.0, na_nh4=3.0)
    assert len(bound_adduct_columns([main, weak], lib, 10.0)) == 2
    # and a higher floor keeps it under a light load
    lib, _nh4, main, weak = _bound_case()
    assert len(bound_adduct_columns([main, weak], lib, 10.0, floor=9.0)) == 2


def test_columns_over_the_bound_at_another_species_place_are_counted_with_it():
    from lcmsdeconv.deconv.refine import bound_adduct_columns

    lib, nh4, main, weak = _bound_case()
    other = _component(weak.mass + nh4 + 0.2, {(3, ""): 30.0, (4, ""): 10.0}, id=2)
    parts: dict = {}
    out = bound_adduct_columns([main, weak, other], lib, 10.0, parts=parts)
    assert out == [main, weak, other]
    assert other.columns == {(3, ""): 59.0, (4, ""): 39.0, (4, "+Na"): 12.0, (4, "+NH4"): 5.0}
    assert other.intensity == pytest.approx(115.0)
    # each column still where its own fit placed it: the species' own part and the part taken
    # from the weak component, at that component's templates under its labels
    _c, rows = parts[id(other)]
    assert [tm for tm, _cols in rows] == [pytest.approx(other.mass), pytest.approx(weak.mass)]
    assert sorted(rows[1][1]) == [(3, "+NH4", (3, ""), 29.0), (4, "+2NH4", (4, "+NH4"), 5.0),
                                  (4, "+NH4", (4, ""), 29.0), (4, "+Na+NH4", (4, "+Na"), 12.0)]


def test_a_component_with_no_base_form_becomes_the_species_of_its_strongest_form():
    from lcmsdeconv.deconv.refine import bound_adduct_columns

    lib, nh4, main, weak = _bound_case()
    weak = _component(weak.mass, {(3, "+NH4"): 20.0, (4, "+NH4"): 20.0, (4, "+Na+NH4"): 5.0},
                      id=1)
    dropped: list = []
    out = bound_adduct_columns([main, weak], lib, 10.0, dropped=dropped)
    assert len(out) == 2 and out[0] is main and out[1] is not weak
    assert out[1].mass == pytest.approx(weak.mass + nh4)
    assert out[1].adducts == {"base": 40.0, "+Na": 5.0}
    assert dropped[0]["whole"]


def _bound_case_at(offset, main=500.0, na_nh4=12.0):
    """The weak component placed so that its ammonium form lies ``offset`` Da above the main
    species' base form: no component stands there, but the main species' envelope does."""
    lib = AdductLibrary.from_mode("rplc", 1)
    nh4 = lib.state_of("+NH4").avg_mass
    strong = _component(PEPTIDE, {(3, ""): main, (4, ""): main, (4, "+NH4"): main / 100,
                                  (4, "+Na"): main / 25}, id=0)
    weak = _component(PEPTIDE - nh4 + offset,
                      {(3, ""): 3.0, (4, ""): 4.0, (3, "+NH4"): 29.0, (4, "+NH4"): 29.0,
                       (4, "+Na+NH4"): na_nh4, (4, "+Na"): 2.0, (4, "+2NH4"): 5.0}, id=1)
    return lib, strong, weak


def test_columns_over_the_bound_on_a_stronger_species_envelope_are_left_out():
    from lcmsdeconv.deconv.decode import envelope_geometry
    from lcmsdeconv.deconv.refine import bound_adduct_columns

    sigma, _off = envelope_geometry(PEPTIDE, "peptide")
    # one envelope sigma above the main species: its ammonium columns hold the main species'
    # base form, its sodium-ammonium column the main species' sodium form
    lib, main, weak = _bound_case_at(sigma)
    dropped: list = []
    out = bound_adduct_columns([main, weak], lib, 10.0, dropped=dropped, polarity=1)
    assert out == [main, weak]
    assert weak.columns == {(3, ""): 3.0, (4, ""): 4.0, (4, "+Na"): 2.0, (4, "+2NH4"): 5.0}
    assert weak.intensity == pytest.approx(14.0) and weak.flags == [SHARED_ADDUCTS_FLAG]
    assert main.intensity == pytest.approx(1025.0) and not main.flags
    assert [(r["step"], r["whole"], r["attributed_to"]) for r in dropped] \
        == [("adduct_bound", False, [main])] * 2
    assert [sum(r["columns"].values()) for r in dropped] == [58.0, 12.0]
    # three sigmas above: outside the envelope proper, on its flank while the main species'
    # column holds ten times the column or more ...
    lib, main, weak = _bound_case_at(3 * sigma, na_nh4=1.5)
    assert bound_adduct_columns([main, weak], lib, 10.0, polarity=1) == [main, weak]
    assert "+NH4" not in weak.adducts
    # ... and a species of its own when it holds more than a flank can
    lib, main, weak = _bound_case_at(3 * sigma, main=200.0, na_nh4=1.5)
    out = bound_adduct_columns([main, weak], lib, 10.0, polarity=1)
    assert len(out) == 3 and out[2].adducts["base"] == 58.0
    # a component with nothing but such columns is dropped
    lib, main, weak = _bound_case_at(sigma)
    weak = _component(weak.mass, {(3, "+NH4"): 29.0, (4, "+NH4"): 29.0}, id=1)
    dropped = []
    assert bound_adduct_columns([main, weak], lib, 10.0, dropped=dropped, polarity=1) == [main]
    assert dropped[0]["whole"] and dropped[0]["attributed_to"] == [main]


def test_a_form_over_the_bound_at_one_charge_state_makes_no_species():
    from lcmsdeconv.deconv.refine import bound_adduct_columns

    lib, _nh4, main, weak = _bound_case()
    weak = _component(weak.mass, {(3, ""): 3.0, (4, ""): 4.0, (4, "+NH4"): 30.0,
                                  (4, "+Na+NH4"): 12.0}, id=1)
    dropped: list = []
    # one charge state is no species; the columns stand on nobody's envelope and stay
    assert bound_adduct_columns([main, weak], lib, 10.0, dropped=dropped, polarity=1) \
        == [main, weak]
    assert weak.adducts == {"base": 7.0, "+NH4": 30.0, "+Na+NH4": 12.0}
    assert not weak.flags and not dropped


def test_the_bound_makes_no_species_where_isotope_peaks_are_not_resolved():
    from lcmsdeconv.deconv.refine import bound_adduct_columns

    # at a resolving power of 3000 the isotope peaks of charges 3 and 4 are not resolved: a
    # mass in the adduct pattern cannot be told from an envelope's flank, the columns stay
    lib, _nh4, main, weak = _bound_case()
    before = dict(weak.columns)
    dropped: list = []
    assert bound_adduct_columns([main, weak], lib, 10.0, dropped=dropped, polarity=1,
                                resolution=3000.0) == [main, weak]
    assert weak.columns == before and not weak.flags and not dropped
    # resolved, the same columns are a species
    lib, _nh4, main, weak = _bound_case()
    assert len(bound_adduct_columns([main, weak], lib, 10.0, polarity=1,
                                    resolution=30000.0)) == 3


def test_a_species_made_by_the_bound_takes_no_column_on_a_stronger_species_envelope():
    from lcmsdeconv.core.model import ADDUCT_BOUND_FLAG
    from lcmsdeconv.deconv.decode import envelope_geometry
    from lcmsdeconv.deconv.refine import bound_adduct_columns

    sigma, _off = envelope_geometry(PEPTIDE, "peptide")
    lib = AdductLibrary.from_mode("rplc", 1)
    nh4 = lib.state_of("+NH4").avg_mass
    main = _component(PEPTIDE, {(3, ""): 500.0, (4, ""): 500.0, (4, "+NH4"): 5.0}, id=0)
    # the weak component's ammonium form stands free at charges 2 and 3; at charge 5 it falls
    # on the main species' charge 4 (a fifth of its envelope above it in m/z terms)
    mz4 = (PEPTIDE + 4 * 1.00728) / 4
    mass = 5 * (mz4 + sigma / 8) - 5 * 1.00728 - nh4
    weak = _component(mass, {(2, ""): 3.0, (3, ""): 4.0, (2, "+NH4"): 20.0, (3, "+NH4"): 25.0,
                             (5, "+NH4"): 40.0}, id=1)
    dropped: list = []
    out = bound_adduct_columns([main, weak], lib, 10.0, dropped=dropped, polarity=1)
    assert len(out) == 3
    assert out[2].columns == {(2, ""): 20.0, (3, ""): 25.0}
    assert weak.columns == {(2, ""): 3.0, (3, ""): 4.0}
    assert weak.flags == [SHARED_ADDUCTS_FLAG, ADDUCT_BOUND_FLAG]
    assert [(r["attributed_to"], sum(r["columns"].values())) for r in dropped] \
        == [([main], 40.0), ([out[2]], 45.0)]


def test_the_bound_and_the_per_scan_limit_are_method_settings_off_by_default():
    from lcmsdeconv.core.model import ADDUCT_BOUND_FLAG

    m = Method()
    assert m.deconvolution.adduct_ratio_bound == 0.0
    assert m.deconvolution.adduct_ratio_floor == 1.0
    assert m.deconvolution.quantify_max_components == 20
    m = Method.from_dict({"deconvolution": {"adduct_ratio_bound": 10, "adduct_ratio_floor": 2,
                                            "quantify_max_components": 200}})
    assert (m.deconvolution.adduct_ratio_bound, m.deconvolution.adduct_ratio_floor,
            m.deconvolution.quantify_max_components) == (10.0, 2.0, 200)
    for bad in ({"adduct_ratio_bound": -1}, {"adduct_ratio_bound": True},
                {"adduct_ratio_floor": 0}, {"quantify_max_components": 0},
                {"quantify_max_components": 2.5}):
        with pytest.raises(ValueError):
            Method.from_dict({"deconvolution": bad})
    # the flag of the region's fit reaches the linked species
    flag = f"{ADDUCT_BOUND_FLAG}: +NH4 of 2615.24 Da"
    frames = [FrameResult(0.1 * i, 1, [Component(2632.0, 10.0 + i, charges={3: 5.0, 4: 5.0},
                                                 adducts={"base": 10.0 + i}, id=0,
                                                 flags=[flag])], 0.1, 0.0) for i in range(4)]
    (sp,) = link_species(frames, flat_test=False)
    assert flag in sp.flags


# --- a column on a stronger species' envelope whose ions elute apart from that species ------

T = np.arange(24)
EARLY = np.exp(-0.5 * ((T - 6.0) / 2.0) ** 2)
LATE = np.exp(-0.5 * ((T - 17.0) / 2.0) ** 2)


def _stick_scans(sticks):
    """Scans of sticks: ``sticks`` = [(m/z, height, time profile over the scans)]."""
    from lcmsdeconv.core.model import Spectrum
    from lcmsdeconv.deconv.coelution import FrameStack

    order = sorted(sticks, key=lambda s: s[0])
    mz = np.array([s[0] for s in order])
    return FrameStack([Spectrum(mz, np.array([h * prof[k] for _mz, h, prof in order]),
                                10.0 + 0.05 * k, -1) for k in T])


def test_the_share_of_a_window_that_does_not_elute_with_the_reference():
    from lcmsdeconv.deconv.refine import own_elution_share

    # the reference's species puts 100 into the window too; 150 more elute earlier
    frames = _stick_scans([(1000.0, 1000.0, LATE), (1010.0, 100.0, LATE),
                           (1010.2, 150.0, EARLY)])
    assert own_elution_share(frames, (1010.1, 0.5), [(1000.0, 0.5)]) == pytest.approx(0.6, abs=0.01)
    # all of it elutes with the reference: nothing of its own
    frames = _stick_scans([(1000.0, 1000.0, LATE), (1010.0, 100.0, LATE)])
    assert own_elution_share(frames, (1010.1, 0.5), [(1000.0, 0.5)]) == pytest.approx(0.0, abs=1e-9)
    # one scan above the co-eluting trace is no profile
    spike = np.where(T == 4, 1.0, 0.0)
    frames = _stick_scans([(1000.0, 1000.0, LATE), (1010.0, 100.0, LATE),
                           (1010.2, 500.0, spike)])
    assert own_elution_share(frames, (1010.1, 0.5), [(1000.0, 0.5)]) == 0.0
    # a second species that holds the window accounts for what the first does not
    frames = _stick_scans([(1000.0, 1000.0, LATE), (1010.0, 100.0, LATE),
                           (1010.2, 150.0, EARLY), (1020.0, 900.0, EARLY)])
    assert own_elution_share(frames, (1010.1, 0.5), [(1000.0, 0.5)]) == pytest.approx(0.6, abs=0.01)
    assert own_elution_share(frames, (1010.1, 0.5),
                             [(1000.0, 0.5), (1020.0, 0.5)]) == pytest.approx(0.0, abs=1e-6)
    # a trace that peaks with the reference and differs from it in shape (the reference
    # flattened at its top, as a saturated species' is): much is left of it in the fit, and it
    # is still the reference's signal, because what is left peaks within the reference's band
    flat = np.minimum(LATE, 0.4) / 0.4
    frames = _stick_scans([(1000.0, 1000.0, flat), (1010.0, 300.0, LATE)])
    assert own_elution_share(frames, (1010.0, 0.5), [(1000.0, 0.5)]) == 0.0
    # the same shape of reference with the window's signal eluting apart: its own
    frames = _stick_scans([(1000.0, 1000.0, flat), (1010.2, 150.0, EARLY)])
    assert own_elution_share(frames, (1010.2, 0.5), [(1000.0, 0.5)]) == pytest.approx(1.0, abs=0.01)
    # a band on the reference's flank, where the reference still stands at a tenth of its apex
    # (0.135 at two sigma): it cannot be told from an ion form of the reference
    frames = _stick_scans([(1000.0, 1000.0, LATE),
                           (1010.2, 150.0, np.exp(-0.5 * ((T - 13.0) / 1.0) ** 2))])
    assert own_elution_share(frames, (1010.2, 0.5), [(1000.0, 0.5)]) == 0.0
    # a bump on a background that lasts: its foot is many times as wide as its top
    bump = 0.3 * ((T > 1) & (T < 12)) + np.exp(-0.5 * ((T - 6.0) / 1.0) ** 2)
    frames = _stick_scans([(1000.0, 1000.0, LATE), (1010.2, 150.0, bump)])
    assert own_elution_share(frames, (1010.2, 0.5), [(1000.0, 0.5)]) == 0.0
    # no profile in the reference, or no signal in the window: not judged
    frames = _stick_scans([(1000.0, 1000.0, np.where(T < 2, 1.0, 0.0)), (1010.2, 150.0, EARLY)])
    assert own_elution_share(frames, (1010.1, 0.5), [(1000.0, 0.5)]) is None
    assert own_elution_share(frames, (1500.0, 0.5), [(1010.2, 0.5)]) is None
    assert own_elution_share(frames, (1010.1, 0.5), []) is None


def _on_an_adduct_envelope(own_profile, second_profile=None):
    """A strong species with a weak adduct form, and a species 2 Da above that form: within
    its envelope at both charge states, and fitted below it. ``second_profile`` is the elution
    of its ions at the second charge state where that differs from the first."""
    mp = 1.00727646688
    strong = Component(NEIGHBOUR, 2100.0, charges={9: 1050.0, 10: 1050.0},
                       adducts={"base": 2000.0, STATE.label: 100.0},
                       columns={(9, ""): 1000.0, (10, ""): 1000.0,
                                (9, STATE.label): 50.0, (10, STATE.label): 50.0})
    mass = NEIGHBOUR + STATE.mass + 2.0
    weak = Component(mass, 80.0, charges={9: 40.0, 10: 40.0}, adducts={"base": 80.0},
                     columns={(9, ""): 40.0, (10, ""): 40.0})
    sticks = []
    for z in (9, 10):
        sticks.append(((NEIGHBOUR - z * mp) / z, 1000.0, LATE))
        sticks.append(((NEIGHBOUR + STATE.mass - z * mp) / z, 50.0, LATE))
        own = second_profile if z == 10 and second_profile is not None else own_profile
        sticks.append(((mass - z * mp) / z, 75.0, own))
    return strong, weak, sticks


def test_a_species_on_a_stronger_envelope_stays_when_its_ions_elute_apart():
    strong, weak, sticks = _on_an_adduct_envelope(EARLY)
    frames = _stick_scans(sticks)
    # as it was: both of its envelopes lie on the stronger species' adduct envelopes
    assert drop_shared_evidence([strong, weak], LIB, -1) == [strong]
    assert drop_shared_evidence([strong, weak], LIB, -1, frames=frames) == [strong]
    assert drop_shared_evidence([strong, weak], LIB, -1, own_elution=0.5) == [strong]

    trace: list = []
    dropped: list = []
    out = drop_shared_evidence([strong, weak], LIB, -1, frames=frames, own_elution=0.5,
                               trace=trace, dropped=dropped)
    assert out == [strong, weak] and dropped == []
    # kept whole, as fitted
    assert weak.columns == {(9, ""): 40.0, (10, ""): 40.0} and weak.flags == []
    (record,) = trace
    assert record["outcome"] == "own_elution" and record["mass"] == weak.mass
    assert [(z, lab) for z, lab, _share in record["columns"]] == [(9, "base"), (10, "base")]
    assert all(share == pytest.approx(0.6, abs=0.01) for _z, _lab, share in record["columns"])


def test_a_reading_of_the_stronger_species_ions_elutes_with_it_and_is_dropped():
    strong, weak, sticks = _on_an_adduct_envelope(LATE)
    frames = _stick_scans(sticks)
    dropped: list = []
    out = drop_shared_evidence([strong, weak], LIB, -1, frames=frames, own_elution=0.5,
                               dropped=dropped)
    assert out == [strong]
    (record,) = dropped
    assert record["step"] == "shared_evidence" and record["attributed_to"] == [strong]


def test_columns_with_different_bands_do_not_add_up():
    # the ions of one species elute together: two columns that each elute apart from the
    # stronger species, and apart from one another, count one at a time
    mp = 1.00727646688
    for second, kept in ((EARLY, True), (np.exp(-0.5 * ((T - 11.0) / 2.0) ** 2), False)):
        strong, weak, sticks = _on_an_adduct_envelope(EARLY, second_profile=second)
        # most of the weak component's fit lies on a third envelope that elutes with the
        # stronger species: both of the others must be its own for it to stay
        strong.columns[(8, STATE.label)] = 200.0
        weak.columns = {(8, ""): 150.0, (9, ""): 25.0, (10, ""): 25.0}
        sticks.append(((NEIGHBOUR - 8 * mp) / 8, 1000.0, LATE))
        sticks.append(((weak.mass - 8 * mp) / 8, 200.0, LATE))
        out = drop_shared_evidence([strong, weak], LIB, -1, frames=_stick_scans(sticks),
                                   own_elution=0.5)
        assert out == ([strong, weak] if kept else [strong])


def test_every_stronger_component_is_a_reference_by_its_strongest_base_column():
    # a kept species that elutes early has small columns where the weak component sits (the
    # stronger species' adduct columns hold the weak one's fit), and its strongest column is
    # an adduct column on a late-eluting species: its base column shows where it elutes, and
    # the weak component's ions are its ions
    mp = 1.00727646688
    strong, weak, sticks = _on_an_adduct_envelope(EARLY)
    twin = Component(weak.mass + 0.3, 1100.0, charges={8: 1040.0, 9: 30.0, 10: 30.0},
                     adducts={"base": 500.0, STATE.label: 600.0},
                     columns={(8, ""): 440.0, (8, STATE.label): 600.0, (9, ""): 30.0,
                              (10, ""): 30.0})
    sticks.append(((twin.mass - 8 * mp) / 8, 440.0, EARLY))
    sticks.append(((twin.mass + STATE.mass - 8 * mp) / 8, 600.0, LATE))
    frames = _stick_scans(sticks)
    out = drop_shared_evidence([strong, twin, weak], LIB, -1, frames=frames, own_elution=0.5)
    assert out == [strong, twin]
    # without the twin, the weak one's ions are its own
    assert drop_shared_evidence([strong, weak], LIB, -1, frames=frames,
                                own_elution=0.5) == [strong, weak]


def test_the_elution_setting_reaches_the_decoder_and_the_summary():
    from lcmsdeconv.process import _deconv_params

    m = Method()
    assert m.deconvolution.shared_evidence_elution is True  # on by default
    assert _deconv_params(m).shared_evidence_own_elution == 0.5
    assert Method.from_dict({}).deconvolution.shared_evidence_elution is True
    m.deconvolution.shared_evidence_elution = False
    assert _deconv_params(m).shared_evidence_own_elution == 0.0
    assert Method.from_dict(m.to_dict()).deconvolution.shared_evidence_elution is False
    with pytest.raises(ValueError, match="shared_evidence_elution"):
        Method.from_dict({"deconvolution": {"shared_evidence_elution": 1}})
