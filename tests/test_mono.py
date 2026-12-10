"""Monoisotopic masses where the isotopes are resolved: the reading (deconv.mono), the species'
consensus over its pieces, both masses in the outputs and the primary mass (mass_type)."""

import numpy as np
import pytest

from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.chem.isotopes import isotope_pattern
from lcmsdeconv.core.method import Method, bundled_methods
from lcmsdeconv.core.model import Component, Species
from lcmsdeconv.deconv.mono import RULE, combine, read_components, resolved_charges
from lcmsdeconv.features.annotate import annotate_species, like_masses, mark_adduct_forms
from lcmsdeconv.nn.grid import LogMzGrid
from lcmsdeconv.process import AUTO_WARNING, MONO_FLAG, apply_mass_type

ORBI = InstrumentModel("orbitrap", 120000.0, mz_ref=200.0)
TOF15 = InstrumentModel("tof", 15000.0, mz_ref=800.0, mz_exponent=0.0)
#: a 31-residue peptide (2.8 kDa), a fully phosphorothioated 16-mer DNA (5.2 kDa) and its
#: phosphodiester twin
PEPTIDE = Formula("C125H200N36O40S2")
PS_DNA = Formula("C155H197N55O80P15S15")
PO_DNA = Formula("C155H197N55O95P15")
DEAMIDATED = Formula("O") - Formula("NH")


def _render(formulas, zs, polarity, instrument, grid, heights=(1e6,), noise=0.0, seed=0):
    """A grid view of the formulas' own isotope patterns at charges ``zs`` (Gaussian peaks)."""
    carrier = 1.00727646688 * polarity
    y = np.zeros(grid.size)
    u = grid.u_min + np.arange(grid.size) * grid.step
    pats = []
    for formula, height in zip(formulas, heights):
        pat = isotope_pattern(formula, 1e-6)
        pats.append(pat)
        for z in zs:
            mz = (pat.masses + z * carrier) / z
            sig = instrument.sigma_ln(mz)
            for m, a, s in zip(mz, pat.abundances / pat.abundances.max(), sig):
                uc = np.log(m - carrier)
                lo, hi = np.searchsorted(u, [uc - 6 * s, uc + 6 * s])
                y[lo:hi] += height * a * np.exp(-0.5 * ((u[lo:hi] - uc) / s) ** 2)
    if noise:
        y += np.abs(np.random.default_rng(seed).normal(0.0, noise, grid.size))
    return y, pats


def _component(mass, zs, cls, shift=0.0):
    return Component(mass=mass, intensity=1.0, charges={z: 1.0 for z in zs}, compound_class=cls,
                     columns={(z, ""): 1e-9 for z in zs}, template_shift=shift)


def _raw(formulas, zs, polarity, instrument, heights=(1e6,), lo=80.0, hi=3000.0):
    """The same as a profile spectrum (m/z, intensity), 10 points per peak width."""
    carrier = 1.00727646688 * polarity
    peaks = []
    for formula, height in zip(formulas, heights):
        pat = isotope_pattern(formula, 1e-6)
        for z in zs:
            for m, a in zip((pat.masses + z * carrier) / z, pat.abundances / pat.abundances.max()):
                peaks.append((m, height * a, float(instrument.sigma_mz(m))))
    mz = np.concatenate([np.arange(m - 6 * s_, m + 6 * s_, 2.355 * s_ / 10.0) for m, _h, s_ in peaks])
    mz = np.unique(mz)
    y = np.zeros(mz.size)
    for m, h, s_ in peaks:
        a, b = np.searchsorted(mz, [m - 6 * s_, m + 6 * s_])
        y[a:b] += h * np.exp(-0.5 * ((mz[a:b] - m) / s_) ** 2)
    return mz, y


def _read(formulas, zs, polarity, instrument, cls, mass_offset=0.0, noise=0.0, heights=(1e6,),
          mass=None, data_instrument=None, raw=False, lo=300.0):
    """Render ``formulas`` at ``data_instrument`` (default: ``instrument``) and read them with
    ``instrument``'s model, from the grid view (and the profile points with ``raw``)."""
    data = data_instrument or instrument
    grid = LogMzGrid(lo, 3000.0, 2e-5, polarity)
    y, pats = _render(formulas, zs, polarity, data, grid, heights=heights, noise=noise)
    c = _component((pats[0].average_mass if mass is None else mass) + mass_offset, zs, cls)
    read_components([c], y, grid, instrument, noise_sigma=max(noise, 1.0),
                    raw=_raw(formulas, zs, polarity, data, heights) if raw else None)
    return c.mono, pats[0]


def test_resolved_charges_follow_the_spacing_in_peak_widths():
    # time of flight: spacing / FWHM = 1.0034 R / M at every charge (8 kDa at R 15 000: 1.88)
    assert resolved_charges(8000.0, {6: 1.0, 7: 1.0}, TOF15, -1, 2.0) == []
    assert resolved_charges(8000.0, {6: 1.0, 7: 1.0}, TOF15, -1, 1.5) == [6, 7]
    # Orbitrap: the higher charge state of one mass is the better resolved
    orbi140 = InstrumentModel("orbitrap", 140000.0, mz_ref=200.0)
    assert resolved_charges(30000.0, {10: 1.0, 40: 1.0}, orbi140, 1, 2.0) == [40]
    # a charge state without a fitted intensity is not read
    assert resolved_charges(3000.0, {2: 0.0, 3: 1.0}, ORBI, 1, 2.0) == [3]


def test_a_resolved_peptide_reads_its_monoisotopic_mass():
    r, pat = _read([PEPTIDE], (2, 3, 4), 1, ORBI, "peptide")
    assert r["decision"] == "mono"
    assert abs(r["mass"] - pat.mono_mass) < 2e-6 * pat.mono_mass
    # an average mass read 0.45 Da off still names the monoisotopic peak
    r2, _ = _read([PEPTIDE], (2, 3, 4), 1, ORBI, "peptide", mass_offset=0.45)
    assert r2["decision"] == "mono" and abs(r2["mass"] - pat.mono_mass) < 0.01


def test_a_phosphorothioate_oligonucleotide_reads_with_its_class():
    r, pat = _read([PS_DNA], (4, 5, 6), -1, ORBI, "ps_rna")
    assert r["decision"] == "mono"
    assert abs(r["mass"] - pat.mono_mass) < 2e-6 * pat.mono_mass


def test_a_class_that_does_not_describe_the_molecule_gives_no_wrong_tooth():
    # a phosphodiester DNA (no sulfur) read with the phosphorothioate class: the class's
    # average-minus-monoisotopic offset is 1.2 Da larger, so the template's own monoisotopic tooth
    # lies one tooth light, on an empty tooth: refused, never reported a tooth off
    r, pat = _read([PO_DNA], (4, 5, 6), -1, ORBI, "ps_rna")
    assert r["mass"] is None or abs(r["mass"] - pat.mono_mass) < 0.01
    assert r["decision"] in ("absent", "mono")
    # read with its own class, the template's own tooth is the right one
    r2, _ = _read([PO_DNA], (4, 5, 6), -1, ORBI, "dna")
    assert r2["decision"] == "mono" and r2["n"] == 0
    assert abs(r2["mass"] - pat.mono_mass) < 2e-6 * pat.mono_mass


def test_two_species_a_dalton_apart_in_one_component_give_none():
    # a small peptide and its deamidated form (+0.984 Da) at equal height read as one: the
    # lighter one's monoisotopic peak sits one tooth below the heavier one's comb
    small = Formula("C40H62N10O13S")
    mix = [small + DEAMIDATED, small]
    avg = 0.5 * sum(isotope_pattern(f).average_mass for f in mix)
    r, _ = _read(mix, (1, 2, 3), 1, ORBI, "peptide", heights=(1e6, 1e6), mass=avg)
    assert r["decision"] != "mono" and r["mass"] is None
    # the first two teeth stand in four times the class's ratio
    assert r["ratio01"] > 2.0


def test_unresolved_small_share_and_weak_readings_keep_the_average():
    r, _ = _read([Formula("C520H820N140O150S6")], (12, 13), 1, TOF15, "peptide")  # 11.7 kDa
    assert r["decision"] == "unresolved" and r["mass"] is None
    big = Formula("C890H1400N240O265S8")  # 20 kDa: the monoisotopic peak is 0.01 % of the apex
    r, _ = _read([big], (20, 21, 22), 1, ORBI, "peptide")
    assert r["decision"] == "share"
    r, _ = _read([PEPTIDE], (2, 3), 1, ORBI, "peptide", noise=2e5, heights=(2e5,))
    assert r["decision"] != "mono"


def _reading(**kw):
    base = {"mass": 1.0, "share": 0.5, "mono_snr": 50.0, "n_states": 3, "margin": 100.0,
            "overlap": 0.0, "agree": 1.0, "present": 1.0, "ratio01": 1.0, "below_rel": 0.0,
            "lowest": 0, "n": 0, "below2": 0.0, "below2_snr": 0.0, "coherence": 0.9,
            "width": 1.0}
    return base | kw


def test_the_guards_in_order():
    from lcmsdeconv.deconv.mono import _verdict

    assert _verdict(_reading(), RULE) == "mono"
    assert _verdict(_reading(share=0.005), RULE) == "share"
    assert _verdict(_reading(mono_snr=2.0), RULE) == "weak"
    assert _verdict(_reading(width=1.6), RULE) == "resolution"
    assert _verdict(_reading(width=None), RULE) == "mono"  # centroided data: not measured
    assert _verdict(_reading(coherence=0.15), RULE) == "incoherent"
    assert _verdict(_reading(n_states=1, share=0.3), RULE) == "one_state"
    assert _verdict(_reading(n_states=1, share=0.9), RULE) == "mono"
    assert _verdict(_reading(margin=1.0), RULE) == "ambiguous"
    # charge states that disagree before the offset they name
    assert _verdict(_reading(n=2, agree=0.2), RULE) == "disagree"
    assert _verdict(_reading(n=2), RULE) == "offset"
    assert _verdict(_reading(n=-3), RULE) == "offset"
    assert _verdict(_reading(n=-1), RULE) == "mono"
    assert _verdict(_reading(n=1), RULE) == "mono"
    # under the phosphorothioates, no oligonucleotide is a whole tooth heavier in isotopes
    assert _verdict(_reading(n=-1, **{"class": "ps_rna"}), RULE) == "offset"
    assert _verdict(_reading(n=-1, **{"class": "dna"}), RULE) == "mono"
    assert _verdict(_reading(overlap=3.0), RULE) == "overlap"
    assert _verdict(_reading(agree=0.5), RULE) == "disagree"
    assert _verdict(_reading(present=0.3), RULE) == "absent"
    assert _verdict(_reading(present=2.5), RULE) == "absent"
    assert _verdict(_reading(ratio01=3.0), RULE) == "ratio"
    assert _verdict(_reading(ratio01=None), RULE) == "mono"
    assert _verdict(_reading(below_rel=0.7), RULE) == "below"
    assert _verdict(_reading(below2=0.4, below2_snr=8.0), RULE) == "below2"
    assert _verdict(_reading(below2=0.4, below2_snr=3.0), RULE) == "mono"


def test_a_species_combines_its_pieces_readings():
    a = {"decision": "mono", "mass": 5158.580}
    b = {"decision": "mono", "mass": 5158.584}
    c = {"decision": "mono", "mass": 5159.583}  # a tooth heavier
    refused = {"decision": "overlap", "mass": None, "mass_read": 5158.58}
    assert combine([(a, 3.0), (b, 1.0)])["mass"] == pytest.approx(5158.581)
    assert combine([(a, 3.0), (c, 1.0)])["decision"] == "pieces_disagree"
    # a weak piece that names another tooth counts neither against a strong one nor in its mean
    r = combine([(a, 30.0), (c, 1.0)])
    assert r["decision"] == "mono" and r["mass"] == pytest.approx(5158.580)
    # the strongest piece refused, a weaker one names the tooth its reading agrees with
    assert combine([(refused, 3.0), (a, 1.0)])["mass"] == pytest.approx(5158.580)
    # ... but not one under a tenth of it
    assert combine([(refused, 30.0), (a, 1.0)])["decision"] == "overlap"
    assert combine([(refused, 3.0)])["decision"] == "overlap"
    assert combine([]) is None
    # one tooth read 20 ppm apart: the strongest piece's mass, flagged
    d = {"decision": "mono", "mass": 5158.580 + 20e-6 * 5158.58}
    r = combine([(a, 3.0), (d, 1.0)])
    assert r["mass"] == pytest.approx(5158.580) and "20 ppm apart" in r["flag"]
    # amounts of two polarities are not compared: a negative-mode piece of 1/30 the positive one's
    # amount is the strongest of its polarity, and it names another tooth
    assert combine([(a, 30.0, 1), (c, 1.0, -1)])["decision"] == "pieces_disagree"


def _species(i, mass, mono, decision="mono", cls="ps_rna", height=100.0):
    t = np.linspace(0.0, 1.0, 5)
    s = Species(i, mass, "average", -1, cls, t, height * np.array([0, 1, 2, 1, 0.0]),
                charges={4: 1.0}, region_id=0)
    s.mono_readings = [({"decision": decision, "mass": mono if decision == "mono" else None,
                         "mass_read": mono}, 1.0)]
    return s


@pytest.mark.parametrize("mass_type", ["average", "auto", "mono"])
def test_both_masses_and_the_primary_one(mass_type):
    a = _species(0, 5162.25, 5158.58)
    b = _species(1, 5146.21, 5142.60, decision="below", height=10.0)
    warnings = []
    apply_mass_type([a, b], mass_type, warnings)
    assert (a.mass_average, b.mass_average) == (5162.25, 5146.21)
    assert (a.mass_mono, b.mass_mono) == (5158.58, None)
    assert a.mass_mono_reason is None and "below" in b.mass_mono_reason
    if mass_type == "mono":
        assert (a.mass, a.mass_type) == (5158.58, "mono")
    else:  # average, and auto as before 0.1.3 (b2)
        assert (a.mass, a.mass_type) == (5162.25, "average")
    assert (b.mass, b.mass_type) == (5146.21, "average")
    assert any(f.startswith(MONO_FLAG) for f in b.flags) == (mass_type == "mono")
    assert (AUTO_WARNING in warnings) == (mass_type == "auto")
    d = a.to_dict()
    assert {"mass", "mass_type", "mass_average", "mass_mono", "mass_mono_reason"} <= set(d)


def test_an_unknown_mass_type_is_read_as_average_with_a_warning():
    a = _species(0, 5162.25, 5158.58)
    warnings = []
    apply_mass_type([a], "monoisotopic", warnings)
    assert (a.mass, a.mass_type, a.mass_mono) == (5162.25, "average", 5158.58)
    assert any("'monoisotopic' is not average, mono or auto" in w for w in warnings)


def test_a_monoisotopic_mass_its_average_mass_contradicts_is_refused():
    # heavier than the species' own average mass, and 3 Da below it (the class puts it 3.3 Da
    # below at 5.2 kDa ps_rna; a right reading lies within 0.9 Da of that)
    for mono in (5163.0, 5155.0):
        s = _species(0, 5162.25, mono)
        apply_mass_type([s], "mono")
        assert s.mass_mono is None and s.mass_type == "average"
        assert s.mono["decision"] == "inconsistent"
        assert "disagree" in s.mass_mono_reason


def test_differences_compare_like_with_like():
    # PS -> PO: -15.977 Da monoisotopic, -16.07 Da on average masses
    main, po = _species(0, 5162.25, 5158.58), _species(1, 5146.18, 5142.603, height=10.0)
    apply_mass_type([main, po], "mono")
    assert like_masses(po, main)[2] == "mono"
    annotate_species([main, po])
    assert any("PS -> PO" in a for a in po.annotations)
    # one of the two without a monoisotopic mass: both average masses, never one of each
    main2, po2 = _species(0, 5162.25, 5158.58), _species(1, 5146.18, None, "weak", height=10.0)
    apply_mass_type([main2, po2], "mono")
    ms, mm, mt = like_masses(po2, main2)
    assert (mt, round(ms - mm, 2)) == ("average", -16.07)
    annotate_species([main2, po2])
    assert any("PS -> PO" in a for a in po2.annotations)


def test_an_adduct_form_of_another_mass_type_is_compared_on_average_masses():
    from lcmsdeconv.chem.adducts import AdductLibrary

    lib = AdductLibrary.from_mode("iprp", -1)
    na = lib.adducts[[a.name for a in lib.adducts].index("Na")]
    parent = _species(0, 5162.25, 5158.58)
    form = _species(1, 5162.25 + na.avg_mass, None, "weak", height=10.0)
    apply_mass_type([parent, form], "mono")
    assert parent.mass_type == "mono" and form.mass_type == "average"
    mark_adduct_forms([parent, form], lib)
    assert form.adduct_form_of == parent.id


def test_every_bundled_method_keeps_the_average_as_its_primary_mass():
    for name in bundled_methods():
        assert Method.load(name).deconvolution.mass_type == "average", name


def test_monoisotopic_differences_keep_their_own_tolerance():
    # the average masses' charge-state spread (30 ppm each) widens an average difference's
    # tolerance, not a monoisotopic one: 0.08 Da off deamidation's +0.984 is no deamidation
    main, s = _species(0, 5162.25, 5158.58), _species(1, 5163.24, 5158.58 + 0.984 + 0.08,
                                                       height=10.0)
    main.mass_spread_ppm = s.mass_spread_ppm = 30.0
    apply_mass_type([main, s], "mono")
    annotate_species([main, s])
    assert not any("deamid" in a.lower() for a in s.annotations)


#: small molecules whose patterns the CHNOPS classes do not describe (small_molecule_switching's
#: ToF 30 000)
TOF30 = InstrumentModel("tof", 30000.0, mz_ref=1000.0, mz_exponent=0.0)


@pytest.mark.parametrize("formula", ["C12H6Cl4O2", "C12H8Br2N2O2", "C13H9BrClN3O"])
def test_a_pattern_rising_in_two_dalton_steps_gives_no_monoisotopic_mass(formula):
    # Cl4, Br2, BrCl: the M+2 isotopologue is the tallest; read on it, every one-tooth guard passes
    for zs in ((1,), (1, 2)):
        r, _ = _read([Formula(formula)], zs, 1, TOF30, "small_molecule", lo=80.0)
        assert r["decision"] != "mono" and r["mass"] is None, (formula, zs, r["decision"])


@pytest.mark.parametrize("formula", ["C14H11Cl2NO2", "C14H10BrN3O"])
def test_one_or_two_halogens_still_read(formula):
    r, pat = _read([Formula(formula)], (1, 2), 1, TOF30, "small_molecule", lo=80.0)
    assert r["decision"] == "mono"
    assert abs(r["mass"] - pat.mono_mass) < 2e-6 * pat.mono_mass


def test_the_monoisotopic_mass_is_iupacs():
    # the most abundant isotope of each element (Formula.mono_mass): 56Fe, not the lighter 54Fe
    f = Formula("C12H12FeO2")
    r, pat = _read([f], (1, 2), 1, TOF30, "small_molecule", lo=80.0)
    assert r["decision"] == "mono" and abs(r["mass"] - f.mono_mass) < 2e-6 * f.mono_mass
    assert f.mono_mass - pat.masses[0] == pytest.approx(1.995, abs=0.01)


def test_a_wrong_charge_is_incoherent():
    # a 3.9 kDa peptide's z = 5 envelope taken for z = 1: its peaks lie 0.2 apart, not 1.003
    # (with noise, every other guard passes it)
    pep = Formula("C170H270N48O52S2")
    grid = LogMzGrid(300.0, 3000.0, 2e-5, 1)
    y, (pat,) = _render([pep], (5,), 1, ORBI, grid, noise=2e3)
    mz5 = (pat.average_mass + 5 * 1.00727646688) / 5
    c = _component(mz5 - 1.00727646688, (1,), "peptide")
    read_components([c], y, grid, ORBI, noise_sigma=2e3)
    assert c.mono["decision"] == "incoherent" and c.mono["coherence"] < 0.2
    # read at its own charge, it is coherent
    c5 = _component(pat.average_mass, (5,), "peptide")
    read_components([c5], y, grid, ORBI, noise_sigma=2e3)
    assert c5.mono["coherence"] > 0.8


def test_a_profile_sampled_for_a_lower_resolving_power_reads_wide():
    # Orbitrap data at 15 000 (at m/z 200) read with a 120 000 model: the profile's points lie
    # about a model peak width apart, too few for the window; the width is read on them
    orbi15 = InstrumentModel("orbitrap", 15000.0, mz_ref=200.0)
    r, _ = _read([PEPTIDE], (2, 3, 4), 1, ORBI, "peptide", data_instrument=orbi15, raw=True)
    assert r["decision"] != "mono" and r["width"] is not None and r["width"] > 1.4


def test_a_resolving_power_the_method_overstates_gives_none():
    # ToF data at R 10 000 read with a 15 000 model: 1.5 times as wide as the model says
    tof10 = InstrumentModel("tof", 10000.0, mz_ref=800.0, mz_exponent=0.0)
    r, _ = _read([PS_DNA], (4, 5, 6), -1, TOF15, "ps_rna", data_instrument=tof10, raw=True)
    assert r["decision"] == "resolution" and r["width"] > 1.4
    # at the model's own resolving power the width reads about 1
    r, pat = _read([PS_DNA], (4, 5, 6), -1, TOF15, "ps_rna", raw=True)
    assert r["decision"] == "mono" and 0.9 < r["width"] < 1.1
    assert abs(r["mass"] - pat.mono_mass) < 3e-6 * pat.mono_mass


def test_species_csv_keeps_the_0_1_2_columns_in_their_places(tmp_path):
    import csv
    from types import SimpleNamespace

    from lcmsdeconv.features.annotate import impurity_table
    from lcmsdeconv.io.results import write_csvs

    main, po = _species(0, 5162.25, 5158.58), _species(1, 5146.18, 5142.603, height=10.0)
    apply_mass_type([main, po], "average")
    rows = impurity_table([main, po])
    write_csvs(SimpleNamespace(impurities=rows, peak_tables={}), tmp_path)
    with open(tmp_path / "species.csv", newline="") as f:
        header = next(csv.reader(f))
    assert header[:13] == ["id", "name", "mass", "delta_vs_main", "rt", "area", "area_all_forms",
                           "percent", "annotation", "charges", "mass_spread_ppm", "adducts",
                           "flags"]
    # then the masses, then the amounts (both amounts, the forms counted, the primary basis)
    assert header[13:] == ["mass_type", "mass_average", "mass_mono", "mass_mono_reason",
                           "delta_type", "area_merged", "percent_base", "percent_merged",
                           "n_adduct_forms", "n_forms_kept_out", "amount_basis",
                           "charges_unconfirmed", "unconfirmed_charge_share", "charge_check"]


def test_a_run_whose_peaks_are_wider_than_the_model_reports_no_monoisotopic_mass():
    # the median of the species' width ratios, each species once: above 1.4 every reading of the
    # run is refused, a reading whose own width passed included
    sp = [_species(i, 5162.25 + 20 * i, 5158.58 + 20 * i, height=100.0 / (i + 1)) for i in range(3)]
    for s, w in zip(sp, (1.2, 1.6, 1.7)):
        s.mono_readings[0][0]["width"] = w
    run_width = apply_mass_type(sp, "mono", [])
    assert run_width == pytest.approx(1.6)
    assert all(s.mass_mono is None for s in sp) and sp[0].mono["decision"] == "resolution"
    # one wide (saturated) main species does not refuse the run
    sp = [_species(i, 5162.25 + 20 * i, 5158.58 + 20 * i, height=1000.0 if i == 0 else 10.0)
          for i in range(3)]
    for s, w in zip(sp, (1.7, 1.0, 1.0)):
        s.mono_readings[0][0]["width"] = w
    assert apply_mass_type(sp, "mono", []) == pytest.approx(1.0)
    assert sp[1].mass_mono is not None


# ---------------------------------------------------------------- data less resolved than the model
def test_data_less_resolved_than_the_model_are_refused():
    """A method written for 140 000 reading Orbitrap data acquired at 17 500: a 2.8 kDa peptide
    with a deamidated form 0.984 Da heavier at 30 %, read from the grid and the profile. Its
    peaks are about eight times as wide as the model says: refused (`resolution`), never read off
    the blend; at the model's own resolving power the peptide alone reads within 2 ppm."""
    orbi140 = InstrumentModel("orbitrap", 140000.0, mz_ref=200.0)
    orbi17 = InstrumentModel("orbitrap", 17500.0, mz_ref=200.0)
    r, _ = _read([PEPTIDE, PEPTIDE + DEAMIDATED], (2, 3, 4), 1, orbi140, "peptide",
                 heights=(1e5, 3e4), noise=3e3, data_instrument=orbi17, raw=True)
    assert r["decision"] == "resolution" and r["mass"] is None and r["width"] > 1.4
    r, pat = _read([PEPTIDE], (2, 3, 4), 1, orbi140, "peptide", noise=300.0, raw=True)
    assert r["decision"] == "mono" and 0.8 < r["width"] < 1.2
    assert abs(r["mass"] - pat.mono_mass) < 2e-6 * pat.mono_mass


# ---------------------------------------------------------------- isotope families
def _co_eluting(i, mono, height=100.0, rt=1.0, avg_offset=0.6, adducts=None):
    """A small molecule of this monoisotopic reading, its average mass ``avg_offset`` above it
    (consistent with the small_molecule class), apex at ``rt``; ``adducts`` its forms' shares."""
    t = np.linspace(rt - 0.2, rt + 0.2, 5)
    y = height * np.array([0, 1, 2, 1, 0.0])
    s = Species(i, mono + avg_offset, "average", 1, "small_molecule", t, y, charges={1: 1.0},
                region_id=0)
    if adducts:
        s.adduct_intensity = {"base": y.copy()} | {lab: f * y for lab, f in adducts.items()}
        s.intensity = y * (1.0 + sum(adducts.values()))
    s.mono_readings = [({"decision": "mono", "mass": mono}, height)]
    return s


def test_a_molecule_split_into_its_isotopologues_gets_no_monoisotopic_mass():
    """Where the class (a CHNOPS average) does not describe a molecule's isotopes, the fit reports
    its heavier isotopologues as species of their own (37Cl, 2 x 37Cl), each reading its own
    lowest peak: none of the family's readings stands, whichever is the stronger."""
    cl3 = 396.0146
    sp = [_co_eluting(0, cl3), _co_eluting(1, cl3 + 1.99705, 95.0),
          _co_eluting(2, cl3 + 2 * 1.99705, 30.0)]
    apply_mass_type(sp, "average")
    assert [s.mass_mono for s in sp] == [None, None, None]
    assert {s.mono["decision"] for s in sp} == {"isotope_family"}
    assert all("isotope pattern is split" in s.mass_mono_reason for s in sp)
    assert sp[1].mono["family"]["steps"] == 1 or sp[1].mono["family"]["steps"] == 2
    # a lighter isotopologue (6Li, 10B, 54Fe, 78Se lie below the monoisotopic peak) as well
    se = [_co_eluting(0, 196.9955), _co_eluting(1, 196.9955 - 1.99948, 50.0)]
    apply_mass_type(se, "average")
    assert [s.mass_mono for s in se] == [None, None]


def test_species_a_dalton_or_two_apart_by_their_chemistry_keep_their_readings():
    main = 445.1212
    near = {"reduction (+H2)": 2.01565, "deamidation": 0.98402, "two hydrogens less": -2.01565}
    for name, d in near.items():
        sp = [_co_eluting(0, main), _co_eluting(1, main + d, 40.0)]
        apply_mass_type(sp, "average")
        assert [s.mass_mono for s in sp] == [main, main + d], name
    # an isotope step apart, but eluting apart: two molecules
    sp = [_co_eluting(0, main), _co_eluting(1, main + 1.99705, 40.0, rt=1.5)]
    apply_mass_type(sp, "average")
    assert sp[1].mass_mono is not None and sp[0].mass_mono is not None


def test_a_weak_isotopologue_does_not_take_the_strong_ones_reading():
    """A family member under FAMILY_FLOOR of a species' amount does not refuse its reading (the
    weak one is refused: the strong one counts against it)."""
    from lcmsdeconv.deconv.mono import FAMILY_FLOOR

    main = 128.0450  # 7Li, the monoisotopic peak; 6Li a dalton lower at 8 %
    sp = [_co_eluting(0, main, 100.0), _co_eluting(1, main - 1.00088, 0.5 * FAMILY_FLOOR * 100)]
    apply_mass_type(sp, "average")
    assert sp[0].mass_mono == main and sp[1].mass_mono is None
    assert sp[1].mono["family"]["species_id"] == 0


def test_an_isotopologue_of_an_adduct_form_is_found_on_the_parent_s_form():
    """A species two daltons below a co-eluting species' +K form (its 54Fe isotopologue, say):
    the form was fitted as a column of its parent, so only the parent's reading plus the form's
    shift shows where it lies."""
    from lcmsdeconv.chem.adducts import AdductState

    main = 244.0187
    k = AdductState.from_label("+K").mass
    sp = [_co_eluting(0, main, adducts={"+K": 0.3}), _co_eluting(1, main + k - 1.99533, 10.0)]
    apply_mass_type(sp, "average")
    assert sp[0].mass_mono == main and sp[1].mass_mono is None
    assert sp[1].mono["family"]["state"] == "+K"


# ---------------------------------------------------------------- the readings travel with the pieces
def test_merges_carry_the_pieces_readings_and_the_adduct_fold_does_not():
    from lcmsdeconv.chem.adducts import AdductLibrary
    from lcmsdeconv.features.link import (
        fold_adduct_forms,
        merge_adjacent_species,
        merge_species_across_polarity,
    )

    def piece(i, mass, t0, height, pol=-1, mono=5158.580,
              shape=(0.1, 0.5, 1.0, 1.0, 0.5, 0.1)):
        t = t0 + np.arange(6) * 0.01
        s = Species(i, mass, "average", pol, "ps_rna", t, height * np.array(shape),
                    charges={4: 1.0})
        s.mono_readings = [({"decision": "mono", "mass": mono}, height, pol)]
        return s

    # the front and the tail of one band, in neighbouring regions: one species, both readings
    a = piece(0, 5162.25, 1.00, 100.0, shape=(0.1, 0.3, 0.6, 0.9, 1.0, 1.0))
    b = piece(1, 5162.26, 1.06, 90.0, mono=5158.581, shape=(1.0, 0.8, 0.6, 0.3, 0.1, 0.05))
    (m,) = merge_adjacent_species([a, b])
    assert len(m.mono_readings) == 2
    # the same molecule in both polarities: both polarities' readings
    pos = piece(2, 5162.25, 1.00, 80.0, pol=1)
    (x,) = merge_species_across_polarity([piece(3, 5162.25, 1.00, 100.0), pos])
    assert sorted(p for _r, _w, p in x.mono_readings) == [-1, 1]
    # an adduct form folded into its parent is another molecule: its reading does not count
    lib = AdductLibrary.from_mode("iprp", -1)
    na = lib.adducts[[ad.name for ad in lib.adducts].index("Na")]
    parent, form = piece(4, 5162.25, 1.00, 100.0), piece(5, 5162.25 + na.avg_mass, 1.00, 20.0,
                                                        mono=5180.56)
    (p,) = fold_adduct_forms([parent, form], lib)
    assert [r["mass"] for r, *_ in p.mono_readings] == [5158.580]


# ---------------------------------------------------------------- whole runs
PEPTIDES = ["C125H200N36O40S2", "C78H124N22O24S", "C46H71N13O15"]


def _peptide_run(monkeypatch, seed=7):
    """Three peptides of known composition (0.9-2.8 kDa, one with a deamidated form at 20 %) on
    an Orbitrap at 120 000, z 1-4."""
    from lcmsdeconv.synth import charge as synth_charge
    from lcmsdeconv.synth import chromatography as chrom
    from lcmsdeconv.synth.charge import ChargeShape
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig
    from lcmsdeconv.synth.spec import Compound

    queue = list(PEPTIDES)

    def compound(rng, cls_config):
        f = Formula(queue.pop(0))
        pat = isotope_pattern(f, 1e-5)
        return Compound(float(pat.average_mass), "peptide", pat, name=str(f),
                        meta={"formula": str(f)})

    def impurities(rng, parent, parent_id, *_args):
        if parent.name != PEPTIDES[1]:
            return []
        f = Formula(PEPTIDES[1]) + DEAMIDATED
        pat = isotope_pattern(f, 1e-5)
        return [(Compound(float(pat.average_mass), "peptide", pat, name=str(f),
                          parent_id=parent_id, kind="impurity"), 0.2)]

    def charges(mass, cls, mode, rng, real_like=False):
        zs = np.arange(1, 5)
        g = np.exp(-0.5 * ((zs - min(max(mass / 800.0, 1.0), 4.0)) / 0.6) ** 2)
        keep = g / g.sum() >= 0.02
        return ChargeShape(float(mass / 800.0), 0.6, 0.0, None,
                           single={int(z): float(v) for z, v in zip(zs[keep], g[keep] / g[keep].sum())})

    monkeypatch.setattr(chrom, "sample_compound", compound)
    monkeypatch.setattr(chrom, "sample_impurities", impurities)
    monkeypatch.setattr(synth_charge, "sample_charge_shape", charges)
    cfg = SynthConfig(classes=[ClassConfig("peptide", (600.0, 6000.0))], mode="rplc", polarity=1,
                      instrument_kind="orbitrap", resolution_range=(120000.0, 120000.0),
                      adduct_max_lambda=0.05)
    run, truth = chrom.generate_run(cfg, np.random.default_rng(seed), n_peaks=3,
                                    rt_range=(0.5, 3.5), scan_rate_hz=1.0)
    return run, truth


def _peptide_method(mass_type="average"):
    m = Method.load("rplc_pos_protein")
    m.instrument = Method.load("orbitrap_topdown").instrument
    d = m.deconvolution
    d.mass_range, d.charge_range = [400.0, 12000.0], [1, 12]
    d.compound_class, d.class_candidates = "peptide", ["peptide"]
    d.model, d.mass_type = "comb", mass_type
    return m


def test_a_peptide_run_reports_both_masses(monkeypatch, tmp_path):
    import csv
    import json

    from lcmsdeconv.io.results import write_outputs
    from lcmsdeconv.process import process_run

    run, truth = _peptide_run(monkeypatch)
    result = process_run(run, _peptide_method(), provenance=True)
    monos = {round(c.pattern.average_mass, 1): c.pattern.mono_mass
             for p in truth.peaks for c, _rel in p.members}
    read = 0
    for s in result.species:
        assert s.mass_type == "average" and s.mass == s.mass_average
        assert (s.mass_mono is None) == (s.mass_mono_reason is not None)
        hit = next((m for a, m in monos.items() if abs(a - s.mass_average) < 0.5), None)
        if hit is not None and s.mass_mono is not None:
            assert abs(s.mass_mono - hit) < 3e-6 * hit, (s.mass_average, s.mass_mono, hit)
            read += 1
    assert read >= 3  # the three peptides' monoisotopic masses at least
    write_outputs(result, tmp_path, report=True, plots=False, provenance=True)
    summary = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert {"mass_average", "mass_mono", "mass_mono_reason"} <= set(summary["species"][0])
    with open(tmp_path / "species.csv", newline="") as f:
        header = next(csv.reader(f))
    assert header[13:18] == ["mass_type", "mass_average", "mass_mono", "mass_mono_reason",
                             "delta_type"]
    # provenance: both masses and the readings per species, the reading per component, and the
    # monoisotopic peak read per charge state
    prov = json.loads((tmp_path / "provenance.json").read_text(encoding="utf-8"))
    sp = next(s for s in prov["species"] if s["mass_mono"] is not None)
    assert sp["mono"]["reading"]["decision"] == "mono" and sp["mono"]["pieces"]
    assert any(t["tooth"] == 0 for t in sp["mono"]["teeth"])
    comp = sp["pieces"][0]["evidence"]["components"][0]
    assert comp["mono"]["decision"] == "mono"
    assert any(cs["mz_mono_read"] is not None for cs in comp["charge_states"])
    page = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "Average mass (Da)" in page and "Monoisotopic (Da)" in page
    assert "Monoisotopic (Da)" in (tmp_path / "provenance.html").read_text(encoding="utf-8")


def test_mono_makes_the_monoisotopic_mass_primary_and_differences_follow(monkeypatch):
    from lcmsdeconv.process import process_run

    run, _truth = _peptide_run(monkeypatch)
    avg = process_run(run, _peptide_method())
    mono = process_run(run, _peptide_method("mono"))
    assert [s.mass_average for s in mono.species] == [s.mass_average for s in avg.species]
    for s in mono.species:
        if s.mass_mono is not None:
            assert (s.mass, s.mass_type) == (s.mass_mono, "mono")
        else:
            assert s.mass_type == "average" and any(f.startswith(MONO_FLAG) for f in s.flags)
    # differences to the main species compare monoisotopic masses where both report one
    main = next(r for r in mono.impurities if "main component" in r["annotation"])
    assert main["mass_type"] == "mono"
    for r in mono.impurities:
        assert r["delta_type"] == r["mass_type"]
        mm = main["mass"] if r["delta_type"] == "mono" else main["mass_average"]
        assert r["delta_vs_main"] == pytest.approx(
            (r["mass"] if r["delta_type"] == "mono" else r["mass_average"]) - mm)


#: small molecules whose isotopes the class does not describe, and a control
SMALL = ["C12H8Br2N2O2", "C12H19Cl3O8", "C8H10N4O2"]


def test_a_small_molecule_run_reads_no_mass_off_its_ions(monkeypatch):
    """The gate for small molecules, in brief: a dibromo and a trichloro compound and a CHNO
    control through the whole pipeline (Orbitrap, the small-molecule method's settings). The fit
    reports the halogen compounds' heavier isotopologues as species of their own; no reported
    monoisotopic mass lies off a true ion's (the molecules', their impurities' and their adduct
    forms'), and the control reads."""
    from lcmsdeconv.process import process_run
    from lcmsdeconv.synth import charge as synth_charge
    from lcmsdeconv.synth import chromatography as chrom
    from lcmsdeconv.synth.charge import ChargeShape
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig
    from lcmsdeconv.synth.spec import Compound

    queue = list(SMALL)

    def compound(rng, cls_config):
        f = Formula(queue.pop(0))
        pat = isotope_pattern(f, 1e-5)
        return Compound(float(pat.average_mass), "small_molecule", pat, name=str(f))

    monkeypatch.setattr(chrom, "sample_compound", compound)
    monkeypatch.setattr(chrom, "sample_impurities", lambda *a, **k: [])
    monkeypatch.setattr(synth_charge, "sample_charge_shape",
                        lambda mass, *a, **k: ChargeShape(1.0, 0.5, 0.0, None, single={1: 1.0}))
    cfg = SynthConfig(classes=[ClassConfig("small_molecule", (100.0, 2000.0))], mode="rplc",
                      polarity=1, instrument_kind="orbitrap",
                      resolution_range=(120000.0, 120000.0))
    run, truth = chrom.generate_run(cfg, np.random.default_rng(3), n_peaks=3,
                                    rt_range=(0.5, 3.5), scan_rate_hz=1.0)
    method = Method.load("small_molecule_switching")
    method.instrument = Method.load("orbitrap_topdown").instrument
    result = process_run(run, method, model_path="comb")
    ions = []
    for p in truth.peaks:
        for idx, (c, _rel) in enumerate(p.members):
            mono = Formula(c.name).mono_mass
            states = {st.mass for d in (p._adducts.get(idx) or {}).values() for st in d}
            ions += [mono + shift for shift in states | {0.0}]
    read = [s.mass_mono for s in result.species if s.mass_mono is not None]
    assert read and all(min(abs(m - i) for i in ions) < 0.02 for m in read), read
    assert any(abs(m - Formula(SMALL[2]).mono_mass) < 0.002 for m in read)
    # the halogen compounds' isotopologues were reported, and refused as a family
    assert any((s.mono or {}).get("decision") == "isotope_family" for s in result.species)


def test_a_charge_state_with_a_sliver_of_the_amount_is_not_read(monkeypatch):
    """The fit gives every charge it is offered some of a full-profile spectrum's floor, and
    where such a charge would put the species another one's isotopes may stand. Its window is
    not read: a state with under 2 % of the strongest one's amount says nothing the strong ones
    do not."""
    from lcmsdeconv.deconv import mono

    grid = LogMzGrid(150.0, 3000.0, 2e-5, 1)
    y, pats = _render([PEPTIDE], (2, 3), 1, ORBI, grid)
    # other signal where charges 7 to 9 would put the peptide: the same comb, two teeth higher
    other, _ = _render([PEPTIDE], (7, 8, 9), 1, ORBI, grid, heights=(3e4,))
    y = y + np.roll(other, int(round(np.log1p(2 * 1.00336 / pats[0].average_mass) / grid.step)))

    def read(share):
        monkeypatch.setattr(mono, "MIN_STATE_SHARE", share)
        c = _component(pats[0].average_mass, (2, 3), "peptide")
        for z in (7, 8, 9):
            c.charges[z] = 0.004
            c.columns[(z, "")] = 1e-9
        read_components([c], y, grid, ORBI, noise_sigma=1.0)
        return c.mono

    share = mono.MIN_STATE_SHARE
    assert read(0.0)["decision"] != "mono"  # read with the others, the slivers spoil the reading
    r = read(share)
    assert r["decision"] == "mono" and abs(r["mass"] - pats[0].mono_mass) < 2e-6 * pats[0].mono_mass
    assert r["states"] == [2, 3]
