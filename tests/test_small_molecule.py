"""Small molecules: constrained formula candidates, isotope element hints, ion grouping and the
transformation and group products of a formula target."""

from __future__ import annotations

import numpy as np
import pytest

from lcmsdeconv import judgements as J
from lcmsdeconv.chem import formula_search as fs
from lcmsdeconv.chem import small_molecule_library as L
from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.chem.isotopes import isotope_pattern
from lcmsdeconv.core.method import Method, SmallMoleculeSettings
from lcmsdeconv.features import small_molecule as sm
from lcmsdeconv.i18n import zh


def _observed(formula, anchor=0, floor=0.002):
    """The nominal pattern of ``formula`` as the reader reports it: offsets from the peak read
    as the monoisotopic one (``anchor`` clusters above the lightest), largest 1."""
    pat, _ = fs.nominal_pattern(Formula(formula))
    top = max(pat.values())
    return {k - anchor: v / top for k, v in pat.items() if v / top > floor}


# ----------------------------------------------------------------------------- formula search
@pytest.mark.parametrize("formula, extra", [
    ("C8H10N4O2", ()),             # caffeine
    ("C17H19ClN2S", ()),           # chlorpromazine
    ("C22H17BrN4O", ()),
    ("C27H30Cl2N4O4S", ()),
    ("C12H17BO2", ("B",)),         # a pinacol boronate
    ("C16H28O2Si", ("Si",)),       # a silyl ether
])
def test_the_true_formula_ranks_first_with_its_pattern(formula, extra):
    f = Formula(formula)
    top, total = fs.candidates(f.mono_mass, fs.element_set(extra=extra), 3.0,
                               observed=_observed(formula), max_results=5)
    assert total >= 1 and top[0].formula == fs.formula_text(f.counts)
    assert abs(top[0].ppm) < 1e-3 and top[0].isotope_match > 0.98
    assert top[0].anchor == 0 and top[0].to_dict()["formula"] == top[0].formula


def test_a_boronate_read_on_its_10B_peak_is_found_at_anchor_1():
    f = Formula("C12H17BO2")
    _, masses = fs.nominal_pattern(f)
    top, _ = fs.candidates(masses[-1], fs.element_set(extra=("B",)), 3.0,
                           observed=_observed(f, anchor=-1), max_results=5)
    assert top[0].formula == "C12H17BO2" and top[0].anchor == 1 and abs(top[0].ppm) < 0.5


def test_elements_rules_and_limits():
    assert fs.element_set() == ("C", "H", "N", "O", "P", "S", "F", "Cl", "Br", "I")
    els = fs.element_set(extra=("Pd", "B"), exclude=("I",))
    assert els[:4] == ("C", "H", "N", "O") and "Pd" in els and "B" in els and "I" not in els
    assert fs.rdbe({"C": 6, "H": 6}) == pytest.approx(4.0)
    assert fs.formula_text({"H": 6, "C": 2, "O": 1}) == "C2H6O"
    # an element count fixed by prior knowledge: every candidate carries exactly that count
    f = Formula("C17H19ClN2S")
    top, _ = fs.candidates(f.mono_mass, fs.element_set(), 10.0, fixed={"Cl": 1, "S": 1},
                           max_results=50)
    assert top and all(Formula(c.formula).counts.get("Cl") == 1
                       and Formula(c.formula).counts.get("S") == 1 for c in top)
    # a cap of zero on an element keeps it out
    top, _ = fs.candidates(f.mono_mass, fs.element_set(), 10.0, max_atoms={"Cl": 0},
                           max_results=50)
    assert all("Cl" not in Formula(c.formula).counts for c in top)


def test_parse_elements_and_limits():
    assert sm.parse_elements("C H N O, B; Si") == ["C", "H", "N", "O", "B", "Si"]
    caps, fixed = sm.parse_limits("Cl:2, B:1-1, Si: 0-3")
    assert caps == {"Cl": 2, "B": 1, "Si": 3} and fixed == {"B": [1], "Si": [0, 1, 2, 3]}
    with pytest.raises(ValueError):
        sm.parse_elements("C H Xx")
    with pytest.raises(ValueError):
        sm.parse_limits("Cl:two")


@pytest.mark.parametrize("formula, element, count", [
    ("C17H19ClN2S", "Cl", 1),
    ("C22H17BrN4O", "Br", 1),
    ("C27H30Cl2N4O4S", "Cl", 2),
    ("C12H17BO2", "B", 1),
    ("C16H28O2Si", "Si", 1),
])
def test_the_isotope_pattern_points_to_the_element(formula, element, count):
    f = Formula(formula)
    h = fs.element_hints(_observed(formula), f.mono_mass)
    assert h["hints"] and h["hints"][0]["element"] == element
    assert h["hints"][0]["count"] == count and h["hints"][0]["match"] >= fs.HINT_MIN_MATCH


def test_a_plain_chno_pattern_gives_no_hint():
    f = Formula("C20H25NO3")
    h = fs.element_hints(_observed("C20H25NO3"), f.mono_mass)
    assert h["hints"] == [] and h["chno_match"] > 0.95
    assert h["carbon_estimate"] == pytest.approx(20, abs=3)


def test_metals_are_hinted_only_when_named():
    f = Formula("C17H19ClN2S")
    h = fs.element_hints(_observed("C17H19ClN2S"), f.mono_mass)
    assert not [x for x in h["hints"] if x["element"] in fs.METALS]


# ----------------------------------------------------------------------------- library
def test_group_ids_and_products():
    ids, unknown = L.group_ids("Bpin, tbdms; foo boc")
    assert ids == ["Bpin", "TBS", "Boc"] and unknown == ["foo"]
    plain = L.products()
    assert {t["id"] for t in plain} == {t["id"] for t in L.TRANSFORMATIONS}
    named = L.products(["Boc"])
    extra = [x for x in named if x.get("group") == "Boc"]
    assert [L.delta_text(x["gain"], x["loss"]) for x in extra] == ["-C5H8O2", "-C4H8"]


# ----------------------------------------------------------------------------- end to end
def _small_molecule_run(monkeypatch, formulas, kind="orbitrap"):
    from lcmsdeconv.synth import charge as synth_charge
    from lcmsdeconv.synth import chromatography as chrom
    from lcmsdeconv.synth.charge import ChargeShape
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig
    from lcmsdeconv.synth.spec import Compound

    queue = list(formulas)

    def compound(rng, cls_config):
        f = Formula(queue.pop(0))
        pat = isotope_pattern(f, 1e-5)
        return Compound(float(pat.average_mass), "small_molecule", pat, name=str(f))

    monkeypatch.setattr(chrom, "sample_compound", compound)
    monkeypatch.setattr(chrom, "sample_impurities", lambda *a, **k: [])
    monkeypatch.setattr(synth_charge, "sample_charge_shape",
                        lambda mass, *a, **k: ChargeShape(1.0, 0.5, 0.0, None, single={1: 1.0}))
    cfg = SynthConfig(classes=[ClassConfig("small_molecule", (100.0, 2000.0))], mode="rplc",
                      polarity=1, instrument_kind=kind, resolution_range=(120000.0, 120000.0))
    run, _ = chrom.generate_run(cfg, np.random.default_rng(3), n_peaks=len(formulas),
                                rt_range=(0.5, 0.5 + len(formulas)), scan_rate_hz=1.0)
    return run


def _process(run, extra=""):
    from lcmsdeconv.process import process_run

    method = Method.load("small_molecule_switching")
    method.instrument = Method.load("orbitrap_topdown").instrument
    method.small_molecule.extra_elements = extra
    return process_run(run, method, model_path="comb")


def test_formulas_are_proposed_in_processing(monkeypatch):
    truth = ["C17H19ClN2S", "C12H17BO2", "C20H25NO3"]
    run = _small_molecule_run(monkeypatch, truth)

    plain = _process(run)
    rec = plain.small_molecule
    assert rec and rec["n_species"] >= 3 and "small_molecule_s" in plain.timings
    best = {e["best"] for e in rec["species"] if e.get("best")}
    assert {"C17H19ClN2S", "C20H25NO3"} <= best
    # boron is not searched by default: its pattern names it, and the run suggests adding it
    boron = next(e for e in rec["species"]
                 if e["mass_mono"] and abs(e["mass_mono"] - 204.132) < 0.01)
    assert "B" in (boron.get("not_searched") or []) and "B" in rec["suggested_elements"]
    codes = [j["code"] for j in J.species_judgements(
        next(s for s in plain.species if s.id == boron["id"]), plain)]
    assert "SM_ELEMENT_NOT_SEARCHED" in codes
    assert "RUN_SMALL_MOLECULE" in [j["code"] for j in J.run_judgements(plain)]

    with_b = _process(run, extra="B")
    best = {e["best"] for e in with_b.small_molecule["species"] if e.get("best")}
    assert set(truth) <= best
    chl = next(e for e in with_b.small_molecule["species"] if e.get("best") == "C17H19ClN2S")
    sp = next(s for s in with_b.species if s.id == chl["id"])
    j = next(x for x in J.species_judgements(sp, with_b) if x["code"] == "SM_FORMULA")
    assert "C17H19ClN2S" in zh.render(j["code"], j["params"])
    assert "C17H19ClN2S" in J.render_en(j["code"], j["params"])


def test_bad_element_settings_give_a_warning_not_an_error(monkeypatch):
    run = _small_molecule_run(monkeypatch, ["C20H25NO3"])
    r = _process(run, extra="Qq")
    assert r.small_molecule is not None and r.small_molecule["species"] == []
    assert any("small_molecule settings" in w for w in r.warnings)


def test_dimers_and_adduct_ions_are_paired():
    m = 318.09575
    entries = [
        {"id": 1, "polarity": 1, "mass_mono": m, "rt": 2.0, "charge": 1},
        {"id": 2, "polarity": 1, "mass_mono": 2 * m, "rt": 2.01, "charge": 1},
        {"id": 3, "polarity": 1, "mass_mono": m + 17.026549, "rt": 2.0, "charge": 1},
        {"id": 4, "polarity": 1, "mass_mono": m + 17.026549, "rt": 3.0, "charge": 1},
    ]
    dims = sm.dimers(entries)
    assert [(d["id"], d["of"], d["form"]) for d in dims] == [(2, 1, "[2M+H]+")]
    ions = sm.adduct_ions(entries)
    assert [(a["id"], a["of"], a["form"]) for a in ions] == [(3, 1, "[M+NH4]+")]


# ----------------------------------------------------------------------------- settings
def test_settings_round_trip(tmp_path):
    m = Method.load("small_molecule_switching")
    m.small_molecule.extra_elements = "B Si Pd"
    m.small_molecule.element_limits = "Pd:1-1"
    p = tmp_path / "m.yaml"
    m.to_yaml(p)
    back = Method.load(p)
    assert isinstance(back.small_molecule, SmallMoleculeSettings)
    assert back.small_molecule.extra_elements == "B Si Pd"
    assert back.small_molecule.element_limits == "Pd:1-1"
