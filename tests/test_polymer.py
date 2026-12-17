"""Polymer series: the library of units and end groups, the series analysis and its place in a
processed run (settings rows, judgements, the bundle and the report)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from lcmsdeconv.chem import polymer_library as PL
from lcmsdeconv.chem.adducts import carrier_mass
from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.core.method import Method, PolymerSettings, polymer_settings_check
from lcmsdeconv.features.polymer import analyze

EO = Formula("C2H4O")
#: one charge carried by a proton in place of an ammonium ion: the neutral mass read shifts so
H_FOR_NH4 = carrier_mass(1, "H") - carrier_mass(1, "NH4")


def _sp(out: list, end: str, counts: dict, amount: float, carrier: str = "NH4",
        shift: float = 0.0, mono: bool = True, rt: float = 2.0) -> None:
    f = Formula(end)
    for unit, n in counts.items():
        f = f + Formula(unit) * n
    out.append({"id": len(out), "mass_average": f.avg_mass + shift,
                "mass_mono": (f.mono_mass + shift) if mono else None,
                "total_intensity": amount, "rt_apex": rt, "charge_carrier": carrier})


def _gauss(n, centre, width2):
    return math.exp(-(n - centre) ** 2 / width2)


def _averages(pairs):
    a = np.array([w for _, w in pairs])
    m = np.array([x for x, _ in pairs])
    return float((a * m).sum() / a.sum()), float((a * m * m).sum() / (a * m).sum())


@pytest.fixture
def peg_species():
    """A dihydroxy PEG and an mPEG carried by NH4+, the PEG's proton-carried form beside it, and
    unrelated species."""
    rng = np.random.default_rng(1)
    sp: list = []
    for n in range(10, 45):
        w = _gauss(n, 25, 50)
        _sp(sp, "H2O", {"C2H4O": n}, w * 1e6, rt=2 + 0.02 * n)
        _sp(sp, "H2O", {"C2H4O": n}, w * 2e5, shift=H_FOR_NH4, rt=2 + 0.02 * n)
        _sp(sp, "CH4O", {"C2H4O": n}, w * 3e5, rt=2.5 + 0.02 * n)
    for _ in range(40):
        sp.append({"id": len(sp), "mass_average": float(rng.uniform(300, 3000)),
                   "mass_mono": None, "total_intensity": float(rng.uniform(1e4, 1e6)),
                   "rt_apex": 3.0, "charge_carrier": "NH4"})
    return sp


# ------------------------------------------------------------------ the library
def test_library_names_units_end_groups_and_polymers():
    assert PL.polymer("PEG") is PL.POLYMERS["peg"] and PL.polymer("Tween80").id == "polysorbate80"
    assert PL.polymer(None) is None and PL.polymer("nylon") is None
    assert PL.unit_formula("EO") == Formula("C2H4O") and PL.unit_formula("C3H6O") == Formula("C3H6O")
    assert PL.unit_label("C2H4O") == "C2H4O" and PL.unit_label("EO") == "EO"
    # an end group by formula, with a part taken away, or by mass
    assert PL.end_masses(PL.end_group("CH4O"))[0] == pytest.approx(32.026215, abs=1e-5)
    mono, _ = PL.end_masses(PL.end_group("H2O-HPO3"))
    assert mono == pytest.approx(18.010565 - 79.966331, abs=1e-5)
    assert PL.end_masses(PL.end_group("31.5")) == (31.5, 31.5)
    with pytest.raises(ValueError):
        PL.end_group("Qq")
    # polysorbate 80: POE sorbitan and its monooleate first, every core with no ester up to all
    # its hydroxyls
    ends = PL.POLYMERS["polysorbate80"].ends
    usual = {e.id: e for e in ends if e.rank == 0}
    assert set(usual) == {"sorbitan", "sorbitan+C18:1"}
    assert Formula(usual["sorbitan+C18:1"].formula) == Formula("C24H44O6")
    assert {"sorbitan", "isosorbide", "sorbitol", "peg"} <= {e.id for e in ends}
    assert "sorbitol+" + "+".join(["C18:1"] * 6) in {e.id for e in ends}


def test_settings_check_refuses_what_the_library_cannot_read():
    polymer_settings_check(PolymerSettings(polymer="peg", units="EO", end_groups="CH4O 31.0"))
    for bad in (PolymerSettings(polymer="nylon"), PolymerSettings(units="EO PO VP"),
                PolymerSettings(units="Xx"), PolymerSettings(end_groups="Qq")):
        with pytest.raises(ValueError):
            polymer_settings_check(bad)


# ------------------------------------------------------------------ the analysis
def test_named_peg_reads_each_series_its_end_and_its_averages(peg_species):
    r = analyze(peg_species, PolymerSettings(polymer="peg"))
    assert r["polymer"] == "peg" and not r["scan"]
    by = {(s["end_group"]["id"], s.get("ion_form")): s for s in r["series"]}
    diol, mpeg, hform = by[("HO/H", None)], by[("MeO/H", None)], by[("HO/H", "H")]
    truth = _averages([((Formula("H2O") + EO * n).avg_mass, _gauss(n, 25, 50))
                       for n in range(10, 45)])
    assert (diol["mn"], diol["mw"]) == pytest.approx(truth, rel=1e-9)
    assert (diol["n_min"], diol["n_max"], diol["n_peak"]) == (10, 44, 25)
    assert diol["dpn"] == pytest.approx(25.0, abs=0.05) and diol["gaps"] == 0
    assert mpeg["n_min"] == 10 and mpeg["end_group"]["formula"] == "CH4O"
    # the proton-carried ladder is the diol's form, counted into it by chain length
    assert hform["form_of"] == diol["id"] and diol["forms"] == [hform["id"]]
    assert hform["ion_form_shift"] == pytest.approx(-17.02655, abs=1e-4)
    assert diol["with_forms"]["amount"] == pytest.approx(diol["amount"] + hform["amount"])
    assert diol["with_forms"]["mn"] == pytest.approx(diol["mn"], rel=1e-9)
    # strongest first; the shares add up to the series' part of the signal
    assert [s["id"] for s in r["series"]] == list(range(len(r["series"])))
    assert r["series"][0] is diol
    assert diol["rt_slope"] == pytest.approx(0.02, abs=1e-6)
    # the Kendrick mass defect: a series' members share one
    pts = [p for p in r["kmd"]["points"] if p[4] == diol["id"]]
    assert len(pts) == 35 and np.ptp([p[2] for p in pts]) < 0.01


def test_scan_finds_a_polymer_nobody_named_and_nothing_in_noise(peg_species):
    r = analyze(peg_species, PolymerSettings())
    assert r["scan"] and r["polymer"] is None
    assert {s["end_group"]["id"] for s in r["series"]} == {"HO/H", "MeO/H"}
    assert analyze(peg_species, PolymerSettings(scan=False)) is None
    noise = [s for s in peg_species if s["mass_mono"] is None]
    assert analyze(noise, PolymerSettings()) is None


def test_an_end_group_the_library_lacks_is_reported_by_its_remainder():
    sp: list = []
    vp = Formula("C6H9NO")
    for n in range(8, 20):  # povidone with an end group of C4H9 + H (an initiator's)
        f = Formula("C4H10") + vp * n
        sp.append({"id": len(sp), "mass_average": f.avg_mass, "mass_mono": f.mono_mass,
                   "total_intensity": 1e5 * _gauss(n, 13, 8), "rt_apex": 2.0})
    r = analyze(sp, PolymerSettings(polymer="pvp"))
    (s,) = r["series"]
    assert "end_group" not in s and s.get("n_min") is None
    assert s["end_mass_mod_unit"] == pytest.approx(Formula("C4H10").avg_mass, abs=0.01)
    r = analyze(sp, PolymerSettings(polymer="pvp", end_groups="C4H10"))
    (s,) = r["series"]
    assert s["end_group"]["formula"] == "C4H10" and (s["n_min"], s["n_max"]) == (8, 19)


def test_a_copolymer_is_read_species_by_species():
    sp: list = []
    truth = []
    for a in range(2, 14):
        for b in range(2, 14):
            w = _gauss(a, 7, 12) * _gauss(b, 6, 12)
            if w > 0.05:
                _sp(sp, "H2O", {"C3H4O2": a, "C2H2O2": b}, w * 1e6, carrier="H")
                truth.append((a, b, w))
    r = analyze(sp, PolymerSettings(polymer="plga"))
    (s,) = r["series"]
    t = np.array(truth)
    want = (t[:, :2] * t[:, 2:]).sum(0) / t[:, 2].sum()
    assert s["mean_composition"] == pytest.approx(list(want), abs=1e-9)
    assert len(s["members"]) == len(truth) and not s["ambiguous"]
    assert s["units"] == ["LA", "GA"] and 0 < s["unit1_weight_fraction"] < 1


def test_a_substituted_cyclodextrin_counts_its_substituents():
    sp: list = []
    for n in range(1, 13):
        _sp(sp, "C42H70O35", {"C3H6O": n}, 1e6 * _gauss(n, 6.5, 4), carrier="H")
    (s,) = analyze(sp, PolymerSettings(polymer="hp_beta_cd"))["series"]
    assert s["end_group"]["id"] == "beta-CD" and s["dpn"] == pytest.approx(6.5, abs=0.01)


# ------------------------------------------------------------------ a processed run
@pytest.fixture(scope="module")
def processed_peg():
    from lcmsdeconv.process import process_run
    from lcmsdeconv.synth.polymer import Chain, poisson_counts, render_polymer_run, single_counts

    m = Method.load("polymer_nh4_pos")
    m.polymer.polymer = "peg"
    chains = [Chain("PEG", "H2O", ("C2H4O",), single_counts(poisson_counts(20)), rt=2.0,
                    rt_per_unit=0.01),
              Chain("mPEG", "CH4O", ("C2H4O",), single_counts(poisson_counts(14)), amount=0.4,
                    rt=2.5, rt_per_unit=0.01)]
    run, olig = render_polymer_run(chains, m.instrument, np.random.default_rng(7),
                                   mz_range=(150, 2000))
    return run, olig, process_run(run, m)


def test_a_processed_run_reads_its_polymer(processed_peg):
    _run, olig, res = processed_peg
    series = {(s["end_group"]["id"], s.get("ion_form")): s for s in res.polymer["series"]}
    peg = series[("HO/H", None)]
    truth = _averages([(o["average_mass"], o["amount"]) for o in olig if o["series"] == "PEG"])
    assert peg["mn"] == pytest.approx(truth[0], rel=0.01)
    assert peg["mw"] == pytest.approx(truth[1], rel=0.01)
    assert ("MeO/H", None) in series
    assert series[("HO/H", "H")]["form_of"] == peg["id"]
    # the shorter oligomers are not in-source fragments of the longer ones
    members = {sid for s in res.polymer["series"] for r in s["members"] for sid in r["species"]}
    for c in (res.insource_candidates or {}).get("candidates") or []:
        assert not (c["id"] in members and c["parent"] in members)
    assert "polymer" in res.summary() and res.timings["polymer_s"] >= 0


def test_the_run_says_so_in_judgements_bundle_and_report(processed_peg):
    from lcmsdeconv.report.document import build_document, render_html
    from lcmsdeconv.report.final import final_results
    from lcmsdeconv.web.bundle import build_bundle

    run, _olig, res = processed_peg
    b = build_bundle(res, run)
    assert b["polymer"]["polymer"] == "peg"
    assert "RUN_POLYMER" in {j["code"] for j in b["run_judgements"]}
    sid = res.polymer["series"][0]["members"][3]["species"][0]
    codes = {j["code"] for j in b["species"][str(sid)]["judgements"]}
    assert "POLYMER_MEMBER" in codes and "INSOURCE_CANDIDATE" not in codes
    html = render_html(build_document(b, None, {"figures": False}, final=final_results(b, None)))
    assert "聚合物系列：聚乙二醇" in html and "HO–/–H（两端羟基）" in html


def test_settings_rows_of_the_polymer_group():
    from lcmsdeconv import settings_meta as S

    rows = {r["key"]: r for r in S.rows() if r["group"] == "polymer"}
    assert rows["polymer.polymer"]["value"] is None
    assert {c["value"] for c in rows["polymer.polymer"]["choices"]} >= {None, "peg", "plga"}
    d = S.apply_overrides("polymer_nh4_pos", {"polymer.polymer": "poloxamer"})
    assert d["polymer"]["polymer"] == "poloxamer"
    with pytest.raises(S.SettingsError):
        S.apply_overrides("polymer_nh4_pos", {"polymer.units": "EO PO VP"})
