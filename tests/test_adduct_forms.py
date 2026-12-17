"""Adduct forms identified and shown, merged on request (0.1.3): every adduct form a run
identifies is listed with its parent (fitted with it, reported apart and folded into it, or
listed apart and marked); every species carries its base-form and its merged amount; guards keep
doubtful forms out of the merged amount (contested columns, ambiguous states); forms read one
isotope off are identified; the merge choice only chooses the primary percent (synthetic
species lists and runs)."""

import csv
import json

import numpy as np
import pytest

from lcmsdeconv.chem.adducts import ADDUCTS, AdductLibrary
from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.core.method import Method, bundled_methods
from lcmsdeconv.core.model import Run, Species, Spectrum
from lcmsdeconv.features.annotate import (
    KEPT_OUT_FLAG,
    ambiguous_states,
    envelope_sigma,
    form_accounts,
    identified_adduct_forms,
    impurity_table,
    mark_adduct_forms,
    merged_amount_guards,
)
from lcmsdeconv.features.identify import READ_OFF_FLAG
from lcmsdeconv.features.link import (
    FOLD_FLAG,
    _absorb,
    fold_adduct_forms,
    merge_species_across_polarity,
)
from lcmsdeconv.quant.purity import ms_purity

T = np.linspace(9.0, 11.0, 81)
NA, K = ADDUCTS["Na"].avg_mass, ADDUCTS["K"].avg_mass
NH4, TPAO, TEA = ADDUCTS["NH4"].avg_mass, ADDUCTS["TPAO"].avg_mass, ADDUCTS["TEA"].avg_mass
OXIDATION = Formula("O").avg_mass


def _sp(i, mass, height, apex=10.0, width=0.08, cls="ps_dna", region=3, forms=None, polarity=-1,
        t=T):
    """A species whose trace is the sum of its forms' (``forms``: each form's amount relative to
    the others, base included), as a region's fit gives it."""
    y = height * np.exp(-0.5 * ((t - apex) / width) ** 2)
    total = sum((forms or {}).values()) or 1.0
    adducts = {k: v / total * y for k, v in (forms or {}).items()}
    return Species(i, mass, "average", polarity, cls, t.copy(), y, adducts, {6: height},
                   region_id=region)


def _cations(polarity=-1):
    return AdductLibrary.from_mode("iprp", polarity, exclude=("TEA", "DIPEA", "HFIP"))


def _run_species():
    """A main species with a fitted sodium column, its potassium form reported apart (folded),
    its form two TPAO above listed apart (marked) and a shortmer."""
    main = _sp(0, 7500.0, 100.0, forms={"base": 0.85, "+Na": 0.15})
    k_form = _sp(1, 7500.0 + K + 0.2, 8.0)
    tpao2 = _sp(2, 7500.0 + 2 * TPAO + 0.05, 4.0)
    short = _sp(3, 7500.0 - 329.2, 6.0, apex=9.7, region=2)
    species = fold_adduct_forms([main, k_form, tpao2, short], _cations(), tolerance_da=0.6,
                                tolerance_ppm=100.0)
    mark_adduct_forms(species, AdductLibrary.from_mode("iprp", 0, include=("TPAO",)))
    return species, main, k_form, tpao2, short


def test_every_identified_form_is_listed_with_its_parent_and_both_amounts():
    k_total = _sp(1, 7500.0 + K + 0.2, 8.0).total_intensity
    species, main, k_form, tpao2, short = _run_species()
    assert sorted(s.id for s in species) == [0, 2, 3]  # the potassium form folded into its parent
    assert any(f.startswith(FOLD_FLAG) and "+K" in f for f in main.flags)
    accounts = merged_amount_guards(species)
    forms = identified_adduct_forms(species, accounts)
    mine = {(f["how"], f["adduct"]): f for f in forms if f["parent"] == 0}
    assert set(mine) == {("fitted", "+Na"), ("folded", "+K"), ("marked", "+2TPAO")}
    assert mine[("folded", "+K")]["id"] == 1 and mine[("marked", "+2TPAO")]["id"] == 2
    assert mine[("folded", "+K")]["amount"] == pytest.approx(k_total)
    assert mine[("marked", "+2TPAO")]["amount"] == pytest.approx(tpao2.total_intensity)
    assert mine[("fitted", "+Na")]["id"] is None
    rows = {r["id"]: r for r in impurity_table(species, floor_pct=0.0, accounts=accounts)}
    assert set(rows) == {0, 3}  # the marked form has no row
    # the base form and the fitted, folded and marked forms make up the all-forms amount
    parts = main.base_intensity + sum(f["amount"] for f in mine.values())
    assert parts == pytest.approx(rows[0]["area_all_forms"], rel=1e-9)
    assert rows[0]["n_adduct_forms"] == 2 and rows[0]["n_forms_kept_out"] == 0
    # percent_base is 0.1.2's percent, percent_merged the all-forms share (nothing kept out)
    base_total = main.base_intensity + short.base_intensity
    all_total = rows[0]["area_all_forms"] + rows[3]["area_all_forms"]
    for i, s in ((0, main), (3, short)):
        assert rows[i]["percent"] == rows[i]["percent_base"]
        assert rows[i]["percent_base"] == pytest.approx(100.0 * s.base_intensity / base_total)
        assert rows[i]["percent_merged"] == pytest.approx(
            100.0 * rows[i]["area_all_forms"] / all_total)
        assert rows[i]["area_merged"] == pytest.approx(rows[i]["area_all_forms"])
    for key in ("percent_base", "percent_merged"):
        assert sum(r[key] for r in rows.values()) == pytest.approx(100.0)
    share = sum(f["share_of_parent"] for f in mine.values())
    assert share == pytest.approx(1.0 - main.base_intensity / rows[0]["area_all_forms"])
    assert sum(f["percent_merged"] for f in mine.values()) == pytest.approx(
        rows[0]["percent_merged"] - 100.0 * main.base_intensity / all_total)


def test_with_merging_off_every_0_1_2_key_keeps_its_value_and_place():
    species, main, *_rest = _run_species()
    rows = impurity_table(species, floor_pct=0.0)
    assert list(rows[0])[:13] == ["id", "name", "mass", "delta_vs_main", "rt", "area",
                                  "area_all_forms", "percent", "annotation", "adducts",
                                  "charges", "mass_spread_ppm", "flags"]
    assert list(rows[0])[13:] == ["mass_type", "mass_average", "mass_mono", "mass_mono_reason",
                                  "delta_type", "area_merged", "percent_base", "percent_merged",
                                  "n_adduct_forms", "n_forms_kept_out", "charges_unconfirmed",
                                  "unconfirmed_charge_share", "charge_check"]
    merged = impurity_table(species, floor_pct=0.0, merged=True)
    for a, b in zip(rows, merged):
        assert {k: v for k, v in a.items() if k != "percent"} == {
            k: v for k, v in b.items() if k != "percent"}
        assert b["percent"] == b["percent_merged"]
    ms = ms_purity(species)
    assert ms["main_percent"] == ms["main_percent_base"] and ms["basis"] == "base form"
    msm = ms_purity(species, merged=True)
    assert msm["main_percent"] == msm["main_percent_merged"] and msm["basis"] == "all forms"
    assert ms["main_percent_merged"] == pytest.approx(rows[0]["percent_merged"])


def test_pieces_join_their_folded_forms_and_the_other_polarity_keeps_its_own():
    """Two region pieces of one band, each with a sodium form folded in: joined, one record with
    both amounts and both form ids, the stronger piece's id and mass; a polarity-switching run's
    other reading is left out with its forms."""
    ta, tb = np.linspace(9.0, 10.0, 41), np.linspace(10.0, 11.0, 41)
    lib = AdductLibrary.from_mode("rplc", -1)
    a, fa = _sp(0, 3000.0, 100.0, apex=9.9, t=ta), _sp(10, 3000.0 + NA, 10.0, apex=9.9, t=ta)
    b, fb = (_sp(1, 3000.1, 60.0, apex=10.1, t=tb),
             _sp(11, 3000.1 + NA + 0.1, 8.0, apex=10.1, t=tb))
    assert fold_adduct_forms([a, fa], lib) == [a] and fold_adduct_forms([b, fb], lib) == [b]
    ra, rb = a.folded_forms[0], b.folded_forms[0]
    amounts = (ra.amount, rb.amount)
    _absorb(a, b)
    assert len(a.folded_forms) == 1
    rec = a.folded_forms[0]
    assert rec.adduct == "+Na" and rec.parent == 0 and rec.pieces == [10, 11]
    assert rec.id == 10 and rec.mass == pytest.approx(3000.0 + NA)
    assert rec.amount == pytest.approx(sum(amounts))
    assert sum(1 for f in a.flags if f.startswith(FOLD_FLAG)) == 1
    # the other polarity's reading of the same molecule: named in the flags, not counted, and so
    # neither are its forms
    pos = _sp(5, 500.0, 100.0, polarity=1, cls="small_molecule")
    neg = _sp(6, 500.0, 50.0, polarity=-1, cls="small_molecule")
    neg_form = _sp(7, 500.0 + NA, 5.0, polarity=-1, cls="small_molecule")
    assert fold_adduct_forms([neg, neg_form], lib) == [neg] and neg.folded_forms
    out = merge_species_across_polarity([pos, neg])
    assert out == [pos] and pos.folded_forms == []


_PROCESS_RUN = None


def _process_with(monkeypatch, method, species, **kw):
    """process_run with no region deconvolved and ``species`` entering the cross-region steps
    (folded there as the regions' linked species would be)."""
    from lcmsdeconv import process
    from lcmsdeconv.core.model import FrameResult

    global _PROCESS_RUN
    if _PROCESS_RUN is None:
        _PROCESS_RUN = process.process_run
    real = getattr(process.fold_adduct_forms, "_real", process.fold_adduct_forms)
    monkeypatch.setattr(process, "find_regions", lambda *a, **k: [])
    monkeypatch.setattr(process, "deconvolve_spectrum",
                        lambda spec, *a, **k: FrameResult(spec.rt, spec.polarity, []))
    def fold(sp, *a, **k):
        return real(list(species), *a, **k)

    fold._real = real
    monkeypatch.setattr(process, "fold_adduct_forms", fold)
    tic = 1e4 * np.exp(-0.5 * ((T - 10.0) / 0.08) ** 2) + 10.0
    run = Run([Spectrum(np.array([1000.0]), np.array([y]), rt=float(t), polarity=-1)
               for t, y in zip(T, tic)], name="forms")
    return _PROCESS_RUN(run, method, predictor=object(), **kw)


def _method(merge=False):
    method = Method.load("iprp_neg_oligo")
    # no region evidences an amine here: the marking takes the mode's library (TEA, DIPEA, ...)
    method.linking.mark_evidenced_only = False
    method.quant.merge_adduct_forms = merge
    return method


def _species_for_run():
    main = _sp(0, 6000.0, 100.0, forms={"base": 0.8, "+Na": 0.2})
    k_form = _sp(1, 6000.0 + K + 0.1, 9.0)
    tea = _sp(2, 6000.0 + TEA + 0.05, 6.0, apex=10.02)
    short = _sp(3, 5671.0, 8.0, apex=9.6, region=2)
    return [main, k_form, tea, short]


def test_the_merge_choice_sets_the_primary_percent_and_records_who_set_it(monkeypatch):
    from lcmsdeconv.process import MERGE_HINT, set_primary_basis

    res = _process_with(monkeypatch, _method(), _species_for_run())
    block = res.summary()["adduct_forms"]
    assert (block["merged"], block["set_by"], block["basis"]) == (False, "method", "base form")
    assert {(f["how"], f["adduct"]) for f in block["forms"]} == {
        ("fitted", "+Na"), ("folded", "+K"), ("marked", "+TEA")}
    assert all(r["percent"] == r["percent_base"] for r in res.impurities)
    ms = res.purity["ms"]
    assert ms["main_percent"] == ms["main_percent_base"] and ms["basis"] == "base form"
    hint = [w for w in res.warnings if MERGE_HINT in w]
    assert len(hint) == 1 and hint[0].startswith("3 adduct forms identified")
    assert "--merge-adduct-forms" in hint[0] and "quant.merge_adduct_forms: true" in hint[0]
    rows = [(r["id"], r["percent_base"], r["percent_merged"]) for r in res.impurities]

    for method_merge, option, set_by in ((True, None, "method"), (False, True, "option"),
                                         (True, False, "option")):
        again = _process_with(monkeypatch, _method(method_merge), _species_for_run(),
                              merge_adduct_forms=option)
        merged = option if option is not None else method_merge
        block = again.summary()["adduct_forms"]
        assert (block["merged"], block["set_by"]) == (merged, set_by)
        assert again.summary()["software"]["settings"]["merge_adduct_forms"] is merged
        # the rows, their two readings and the main species are the same either way
        assert [r["id"] for r in again.impurities] == [r[0] for r in rows]
        assert [(r["percent_base"], r["percent_merged"]) for r in again.impurities] == [
            pytest.approx(r[1:]) for r in rows]
        key = "percent_merged" if merged else "percent_base"
        assert all(r["percent"] == r[key] for r in again.impurities)
        ms = again.purity["ms"]
        assert ms["main_percent"] == ms["main_percent_merged" if merged else "main_percent_base"]
        assert bool([w for w in again.warnings if MERGE_HINT in w]) is not merged
    # switched afterwards, without reprocessing
    set_primary_basis(res, True, "desktop application")
    assert res.adduct_forms_merged and res.adduct_forms_merge_from == "desktop application"
    assert res.summary()["software"]["settings"]["merge_adduct_forms"] is True
    assert all(r["percent"] == r["percent_merged"] for r in res.impurities)
    assert res.purity["ms"]["basis"] == "all forms"
    assert not [w for w in res.warnings if MERGE_HINT in w]
    set_primary_basis(res, False)
    assert res.summary()["software"]["settings"]["merge_adduct_forms"] is False
    assert len([w for w in res.warnings if MERGE_HINT in w]) == 1


def test_marking_with_the_evidenced_adducts_only_is_an_option(monkeypatch):
    """linking.mark_evidenced_only (off in every bundled method): set, a species at an adduct no
    region evidenced (an amine the mobile phase may not hold) is not marked and stays a species;
    the fold still counts the cation form."""
    method = _method()
    assert Method.load("iprp_neg_oligo").linking.mark_evidenced_only is False
    method.linking.mark_evidenced_only = True
    res = _process_with(monkeypatch, method, _species_for_run())
    block = res.summary()["adduct_forms"]
    assert {(f["how"], f["adduct"]) for f in block["forms"]} == {("fitted", "+Na"),
                                                                 ("folded", "+K")}
    tea = next(s for s in res.species if s.id == 2)
    assert tea.adduct_form_of is None and any(r["id"] == 2 for r in res.impurities)
    assert res.summary()["software"]["settings"]["mark_evidenced_only"] is True


def test_species_csv_adduct_forms_csv_and_the_report_show_both_readings(monkeypatch, tmp_path):
    from lcmsdeconv.io.results import ADDUCT_FORMS_CSV, write_outputs

    res = _process_with(monkeypatch, _method(), _species_for_run())
    written = write_outputs(res, tmp_path, report=True, plots=False)
    assert tmp_path / "adduct_forms.csv" in written
    with open(tmp_path / "species.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0])[-9:] == ["area_merged", "percent_base", "percent_merged",
                                  "n_adduct_forms", "n_forms_kept_out", "amount_basis",
                                  "charges_unconfirmed", "unconfirmed_charge_share",
                                  "charge_check"]
    assert {r["amount_basis"] for r in rows} == {"base form"}
    with open(tmp_path / "adduct_forms.csv", newline="", encoding="utf-8") as f:
        forms = list(csv.DictReader(f))
    assert tuple(forms[0]) == ADDUCT_FORMS_CSV
    assert {(r["how"], r["adduct"]) for r in forms} == {("fitted", "+Na"), ("folded", "+K"),
                                                         ("marked", "+TEA")}
    assert next(r for r in forms if r["how"] == "folded")["form_id"] == "1"
    assert next(r for r in forms if r["how"] == "fitted")["form_id"] == ""
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "% (base form, primary)" in html and "% (all forms)" in html
    # the merged amount the all-forms percent is computed from, beside the two areas of 0.1.2
    assert ("<th>Area (base form)</th><th>Area (all forms)</th><th>Area (merged)</th>"
            "<th>% (base form, primary)</th>") in html
    assert "Adduct forms are listed, not merged" in html and "<h2>Adduct forms</h2>" in html
    assert "reported apart, counted with it" in html and "listed apart" in html
    summary = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    keys = list(summary)
    assert keys.index("adduct_forms") == keys.index("impurities") + 1
    # merged: the CSV says so on every row, the report's primary column is all forms'
    from lcmsdeconv.process import set_primary_basis

    set_primary_basis(res, True)
    write_outputs(res, tmp_path / "m", report=True, plots=False)
    with open(tmp_path / "m" / "species.csv", newline="", encoding="utf-8") as f:
        assert {r["amount_basis"] for r in csv.DictReader(f)} == {"all forms"}
    html = (tmp_path / "m" / "report.html").read_text(encoding="utf-8")
    assert "% (all forms, primary)" in html and "Adduct forms are merged" in html


def test_the_command_line_merges_on_request(monkeypatch, tmp_path):
    from click.testing import CliRunner

    import lcmsdeconv.process
    from lcmsdeconv.cli import main
    from lcmsdeconv.io.mzml_writer import write_mzml

    global _PROCESS_RUN
    if _PROCESS_RUN is None:
        _PROCESS_RUN = lcmsdeconv.process.process_run
    real = lcmsdeconv.process.process_run
    species = _species_for_run

    def patched(run, method, **kw):
        method.linking.mark_evidenced_only = False
        return _process_with(monkeypatch, method, species(),
                             merge_adduct_forms=kw.get("merge_adduct_forms"))

    path = write_mzml(Run([Spectrum(np.array([1000.0, 1001.0]), np.array([5.0, 4.0]),
                                    rt=float(t), polarity=-1) for t in T], name="r"),
                      tmp_path / "r.mzML")
    monkeypatch.setattr(lcmsdeconv.process, "process_run", patched)
    runner = CliRunner()
    res = runner.invoke(main, ["process", str(path), "-m", "iprp_neg_oligo", "-o",
                               str(tmp_path / "a"), "--no-report"])
    assert res.exit_code == 0, res.output
    assert "adduct forms: 3 identified, listed beside their parents (not merged)" in res.output
    assert "WARNING: 3 adduct forms identified and listed beside their parents" in res.output
    s = json.loads((tmp_path / "a" / "results.json").read_text(encoding="utf-8"))
    assert (s["adduct_forms"]["merged"], s["adduct_forms"]["set_by"]) == (False, "method")
    res = runner.invoke(main, ["process", str(path), "-m", "iprp_neg_oligo", "-o",
                               str(tmp_path / "b"), "--no-report", "--merge-adduct-forms"])
    assert res.exit_code == 0, res.output
    assert "merged into their parents (--merge-adduct-forms)" in res.output
    assert "WARNING: 3 adduct forms" not in res.output
    s = json.loads((tmp_path / "b" / "results.json").read_text(encoding="utf-8"))
    assert (s["adduct_forms"]["merged"], s["adduct_forms"]["set_by"]) == (True, "option")
    assert all(r["percent"] == r["percent_merged"] for r in s["impurities"])
    assert real is not lcmsdeconv.process.process_run


def test_scorers_count_a_marked_form_with_its_parent():
    from lcmsdeconv.diagnostics import reported_species
    from lcmsdeconv.evaluate import score_species

    truth = {"peaks": [{"rt": 10.0, "members": [
        {"mass": 7500.0, "rel": 0.9, "name": "main", "kind": "main"},
        {"mass": 7170.8, "rel": 0.1, "name": "n-1", "kind": "impurity"}]}]}
    species = [{"mass": 7500.1, "rt_apex": 10.0, "adduct_form_of": None},
               {"mass": 7818.6, "rt_apex": 10.0, "adduct_form_of": 0},
               {"mass": 7170.9, "rt_apex": 10.0, "adduct_form_of": None}]
    merged = score_species(species, truth)
    separate = score_species(species, truth, forms="separate")
    assert (merged["n_predicted"], merged["n_matched"], merged["precision"]) == (2, 2, 1.0)
    assert (separate["n_predicted"], separate["n_matched"]) == (3, 2)
    assert separate["precision"] == pytest.approx(2 / 3)
    assert len(reported_species(species)) == 2 and len(reported_species(species, "separate")) == 3
    with pytest.raises(ValueError):
        reported_species(species, "both")


def _ladder_species(nak):
    return _sp(0, 7500.0, 100.0, forms={"base": 1.0, "+Na": 0.10, "+K": 0.05, "+Na+K": nak})


def test_a_column_beyond_its_ladder_or_on_a_stronger_envelope_is_contested():
    # independent attachment predicts +Na+K at 0.10 x 0.05 = 0.005 of the base form: at 0.01
    # (2 x) it counts in the merged amount, at 0.125 (25 x) it is contested
    for nak, contested in ((0.01, False), (0.125, True)):
        s = _ladder_species(nak)
        acc = merged_amount_guards([s])[id(s)]
        rec = next(r for r in acc.records if r.adduct == "+Na+K")
        assert (rec.contested is not None) is contested
        assert acc.all_forms == pytest.approx(s.total_intensity)
        if contested:
            assert rec.contested.startswith("beyond its ladder (+Na+K 25.0 x")
            assert acc.merged == pytest.approx(s.total_intensity - rec.amount)
            assert any(f == KEPT_OUT_FLAG + "+Na+K (contested)" for f in s.flags)
        else:
            assert acc.merged == pytest.approx(acc.all_forms)
            assert not any(f.startswith(KEPT_OUT_FLAG) for f in s.flags)
    # a column whose single step was not fitted is contested
    s = _sp(0, 7500.0, 100.0, forms={"base": 1.0, "+Na": 0.1, "+Na+K": 0.01})
    rec = next(r for r in merged_amount_guards([s])[id(s)].records if r.adduct == "+Na+K")
    assert rec.contested == "beyond its ladder (+Na+K without a +K column)"
    # a weak species' sodium column 1.5 envelope sigmas from a stronger co-eluting species' base
    # form is contested, 4 sigmas away it is not; the all-forms amount stays as it was
    sigma = envelope_sigma(7500.0, "ps_dna")
    assert 2.0 < sigma < 3.5
    for n_sigma, contested in ((1.5, True), (4.0, False)):
        strong = _sp(0, 7500.0, 100.0)
        weak = _sp(1, 7500.0 - NA + n_sigma * sigma, 5.0, apex=10.03,
                   forms={"base": 0.9, "+Na": 0.1})
        accounts = merged_amount_guards([strong, weak])
        rec = next(r for r in accounts[id(weak)].records if r.adduct == "+Na")
        assert (rec.contested is not None) is contested
        assert accounts[id(weak)].all_forms == pytest.approx(weak.total_intensity)
        if contested:
            assert rec.contested.startswith("on the envelope of 0 (7500.00 Da, 1.5 envelope")


def test_an_adduct_state_that_is_also_a_modification_is_ambiguous():
    # a peptide's ammonium column: +17.03 Da, an oxidation (+15.999) read one isotope heavy lies
    # 0.03 Da from it; it is left out of the merged amount and flagged
    pep = _sp(0, 3000.0, 100.0, cls="peptide", forms={"base": 0.9, "+NH4": 0.1})
    acc = merged_amount_guards([pep])[id(pep)]
    rec = next(r for r in acc.records if r.adduct == "+NH4")
    assert rec.ambiguous == "+NH4 form or oxidation impurity read one isotope off"
    assert acc.merged == pytest.approx(acc.all_forms - rec.amount)
    assert KEPT_OUT_FLAG + "+NH4 (ambiguous)" in pep.flags
    # an oxidised impurity reported apart is not taken for the ammonium form read one isotope off
    lib = AdductLibrary.from_mode("rplc", 1)
    main = _sp(0, 3000.0, 100.0, cls="peptide", polarity=1)
    ox = _sp(1, 3000.0 + OXIDATION, 4.0, cls="peptide", polarity=1)
    out = fold_adduct_forms([main, ox], lib, read_off=True)
    assert len(out) == 2 and not main.folded_forms
    assert ("ambiguous: +NH4 form of 3000.00 Da read one isotope off, or its oxidation impurity"
            in ox.flags)
    mark_adduct_forms(out, lib, read_off=True)
    assert ox.adduct_form_of is None
    # an ammonium form read as it is (k = 0) is folded as 0.1.2 folds it, recorded as ambiguous
    # and left out of the merged amount
    main = _sp(0, 3000.0, 100.0, cls="peptide", polarity=1)
    nh4 = _sp(1, 3000.0 + NH4 + 0.05, 6.0, cls="peptide", polarity=1)
    out = fold_adduct_forms([main, nh4], lib, read_off=True)
    assert out == [main]
    rec = main.folded_forms[0]
    assert rec.adduct == "+NH4" and rec.ambiguous.startswith("+NH4 form or oxidation impurity")
    acc = merged_amount_guards(out)[id(main)]
    assert acc.merged == pytest.approx(acc.all_forms - rec.amount)
    # the ambiguous states of every bundled method, pinned
    table = {name: sorted((e["class"], e["state"], e["as"], e["modification"], e["k"])
                          for e in ambiguous_states(Method.load(name)))
             for name in bundled_methods()}
    assert table["rda_iprp_neg_oligo"] == [
        ("ps_rna", "+2HFIP+K", "fitted", "n+1 (2'-OMe G, PS)", -1),
        ("ps_rna", "+TPAO+177.16", "read apart", "n+1 (2'-OMe U, PS)", 0)]
    for name in ("iprp_neg_oligo", "orbitrap_iprp_neg_oligo"):
        assert table[name] == [("ps_rna", "+2HFIP+K", "fitted", "n+1 (2'-OMe G, PS)", -1)]
    # the by-products of a peptide synthesis name two states of their own (+K+2NH4, +Na+2K) and
    # are the closest cause of a third (+K+NH4, a tBu left on rather than two formyl groups)
    assert table["rplc_pos_protein"] == [
        ("peg", "+2Na", "fitted", "+PEG unit", 0),
        ("peptide", "+2Na", "fitted", "carbamylation", 1),
        ("peptide", "+K+2NH4", "fitted", "+Acm (not removed)", 1),
        ("peptide", "+K+NH4", "fitted", "+tBu / OtBu (not removed)", -1),
        ("peptide", "+NH4", "fitted", "oxidation", 1),
        ("peptide", "+Na+2K", "fitted", "insertion (Val)", -1),
        ("peptide", "+Na+2NH4", "fitted", "2x formylation", 0)]
    assert table["small_molecule_switching"] == [
        ("peptide", "+K+NH4", "fitted", "+tBu / OtBu (not removed)", -1),
        ("peptide", "+NH4", "fitted", "oxidation", 1),
        ("small_molecule", "+NH4", "fitted", "oxidation", 1)]
    assert table["polymer_pos"] == [("peg", "+2Na", "fitted", "+PEG unit", 0)]
    assert len(table["orbitrap_topdown"]) == 4 and len(table["hilic_glycan"]) == 8
    assert len(table["sec_native"]) == 18


def test_a_form_read_one_isotope_off_is_identified():
    lib = AdductLibrary.from_mode("rplc", 1)
    # a sodium form read 1.05 Da light beside a 3 kDa parent (tolerance 0.6 Da)
    main = _sp(0, 3000.0, 100.0, cls="peptide", polarity=1)
    na = _sp(1, 3000.0 + NA - 1.05, 6.0, cls="peptide", polarity=1)
    assert fold_adduct_forms([main, na], lib, read_off=False) == [main, na]  # as 0.1.2
    main = _sp(0, 3000.0, 100.0, cls="peptide", polarity=1)
    na = _sp(1, 3000.0 + NA - 1.05, 6.0, cls="peptide", polarity=1)
    out = fold_adduct_forms([main, na], lib, read_off=True)
    assert out == [main]
    rec = main.folded_forms[0]
    assert (rec.adduct, rec.read_off) == ("+Na", "-1.00 Da")
    assert f"{READ_OFF_FLAG} (-1.00 Da)" in rec.flags
    assert any(f.startswith("adduct forms identified one isotope off") for f in main.flags)
    # 0.4 Da off: within the tolerance as read, no flag
    main = _sp(0, 3000.0, 100.0, cls="peptide", polarity=1)
    na = _sp(1, 3000.0 + NA - 0.4, 6.0, cls="peptide", polarity=1)
    assert fold_adduct_forms([main, na], lib, read_off=True) == [main]
    assert main.folded_forms[0].read_off is None
    # a deamidated co-eluting species (+0.984 Da) listed with its own sodium form: the form is the
    # deamidated species' as read, not the main species' one isotope off
    main = _sp(0, 3000.0, 100.0, cls="peptide", polarity=1)
    deam = _sp(1, 3000.0 + 0.984, 30.0, cls="peptide", polarity=1)
    form = _sp(2, 3000.0 + 0.984 + NA, 5.0, cls="peptide", polarity=1)
    out = fold_adduct_forms([main, deam, form], lib, read_off=True)
    assert [s.id for s in out] == [0, 1]
    assert not main.folded_forms and deam.folded_forms[0].read_off is None
    # the marking, for a form listed apart: within its 0.15 Da one isotope off
    main = _sp(0, 3000.0, 100.0, cls="peptide", polarity=1)
    k = _sp(1, 3000.0 + 2 * K + 1.0, 3.0, cls="peptide", polarity=1)
    mark_adduct_forms([main, k], lib)
    assert k.adduct_form_of is None
    mark_adduct_forms([main, k], lib, read_off=True)
    assert (k.adduct_form_of, k.adduct_form) == (0, "+2K")
    assert k.form_match["read_off"] == "+1.00 Da" and f"{READ_OFF_FLAG} (+1.00 Da)" in k.flags
    assert any("read +1.00 Da" in f for f in main.flags)
    # marked again: the same, its flags once
    mark_adduct_forms([main, k], lib, read_off=True)
    assert k.flags.count(f"{READ_OFF_FLAG} (+1.00 Da)") == 1


def test_merged_percents_sum_to_100_and_a_contested_form_adds_nothing():
    s = _ladder_species(0.125)
    other = _sp(1, 7170.8, 20.0, apex=9.6, region=2)
    accounts = merged_amount_guards([s, other])
    rows = impurity_table([s, other], floor_pct=0.0, accounts=accounts)
    assert sum(r["percent_merged"] for r in rows) == pytest.approx(100.0)
    assert sum(r["percent_base"] for r in rows) == pytest.approx(100.0)
    row = next(r for r in rows if r["id"] == 0)
    assert row["n_forms_kept_out"] == 1 and row["n_adduct_forms"] == 0
    assert row["area_merged"] == pytest.approx(row["area_all_forms"] - next(
        r.amount for r in accounts[id(s)].records if r.adduct == "+Na+K"))
    forms = identified_adduct_forms([s, other], accounts)
    nak = next(f for f in forms if f["adduct"] == "+Na+K")
    assert nak["percent_merged"] == 0.0 and nak["kept_out"].startswith("contested: beyond")
    na = next(f for f in forms if f["adduct"] == "+Na")
    assert na["percent_merged"] > 0 and na["kept_out"] == ""
    total = sum(a.merged for a in form_accounts([s, other]).values())
    assert sum(f["percent_merged"] for f in forms) == pytest.approx(
        row["percent_merged"] - 100.0 * s.base_intensity / total)
