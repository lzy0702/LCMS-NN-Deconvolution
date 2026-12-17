"""The items of 0.1.3 together on one synthetic run, processed end to end with the comb and the
rda_iprp_neg_oligo method (its lock mass off): phosphorothioate DNA on a time-of-flight analyser
resolving 15 000 at every m/z. The main species carries a TPAO ladder, a sodium form and a
+177.16 Da form (one of the method's identify-only states) eluting with it; a weaker species at
the form's mass elutes 1.25 elution widths later; a real species 177.22 Da above a second parent
elutes with it at 0.6 times its amount; the comb also reads the species' ions at other charges;
no scan carries a polarity tag (the run is stated negative); and the UV trace holds the species'
bands and an unretained peak. Checked: what each item makes of the run, results.json's keys and
species.csv's columns in their order, merging the adduct forms on request, and the desktop
application's species and purity tables (offscreen, where PySide6 and pytest-qt are installed).
Run once more with the later species 2 elution widths after the main species, where it elutes in
a region of its own: it stays a species, and readings at multiples of its mass are still reported
(a known issue of the heavy-reading rule, held as a strict xfail)."""

import copy
import csv
import json
import os

import numpy as np
import pytest

from lcmsdeconv.chem.adducts import ADDUCTS
from lcmsdeconv.chem.classes import class_isotope_pattern
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.core.method import Method
from lcmsdeconv.core.model import Chromatogram, Run, Spectrum

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

MP = 1.00727646688
#: the analyser the rda method models: 15 000 at every m/z
TOF = InstrumentModel("tof", 15000.0, mz_ref=800.0, mz_exponent=0.0)
AXIS = np.arange(600.0, 1500.0, 1000.0 / 15000.0 / 4.0)
#: the charge states of every species (heights)
ZH = {6: 0.4, 7: 0.75, 8: 1.0, 9: 0.9, 10: 0.6, 11: 0.35}
TPAO = ADDUCTS["TPAO"].avg_mass
NA = ADDUCTS["Na"].avg_mass
#: the +177.16 Da unit (the method's identify-only states; composition unknown)
UNIT = 177.159
#: a real species this far above its parent (average masses)
CONJ = 177.22
#: the main species and the second parent, their apexes (min) and their elution width (FWHM, min)
M1, M2 = 8000.0, 6500.0
A1, A2 = 1.6, 3.0
FWHM = 0.15
#: the later species' delay after the main species, in elution widths
LATE = 1.25
#: the UV detector's lead on the ions (min)
LAG = 0.12
#: the MS scans' times (min): one a second
TIMES = np.arange(0.8, 3.8, 1.0 / 60.0)
N_SCANS = TIMES.size

#: results.json's keys in their order where every item writes its own (no UV blank, no aliases)
RESULTS_KEYS = ["run", "method", "software", "n_species", "n_regions", "rt_window", "lock_mass",
                "polarity", "species", "impurities", "adduct_forms", "adduct_profile_checks",
                "noise", "isobaric_split", "charge_check", "no_second_charge_state",
                "insource_candidates", "spectrum_coverage", "review", "purity", "potency",
                "saturation", "peak_tables", "warnings", "timings"]
#: species.csv's columns: those of 0.1.2 in their places, then both masses, both amounts and the
#: forms counted in each with the primary percent's basis, then the split from an adduct form
SPECIES_COLUMNS = ["id", "name", "mass", "delta_vs_main", "rt", "area", "area_all_forms",
                   "percent", "annotation", "charges", "mass_spread_ppm", "adducts", "flags",
                   "mass_type", "mass_average", "mass_mono", "mass_mono_reason", "delta_type",
                   "area_merged", "percent_base", "percent_merged", "n_adduct_forms",
                   "n_forms_kept_out", "amount_basis",
                   "charges_unconfirmed", "unconfirmed_charge_share", "charge_check",
                   "isobaric_with", "isobaric_form_amount_before", "isobaric_form_amount_after"]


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


def _band(t, apex, fwhm=FWHM):
    return np.exp(-0.5 * ((t - apex) / (fwhm / 2.3548)) ** 2)


def _run(seed=7, delay=LATE):
    """The run: one scan a second from 0.8 to 3.8 min, none with a polarity tag, and a UV trace
    (20 Hz, 1e-5 AU noise) whose bands lead the ions by LAG; the later species ``delay`` elution
    widths after the main species. At 1.25 widths its split hangs on the noise draw: seeds 5, 6
    and 7 split it (z 17-31), seed 8 does not (z 5.8, under MIN_EXCESS_Z); seed 7 is used."""
    rng = np.random.default_rng(seed)
    late = A1 + delay * FWHM
    parts = [  # (envelope, apex, height relative to the main species' base form)
        (_envelope(M1), A1, 1.0), (_envelope(M1 + TPAO), A1, 0.3),
        (_envelope(M1 + 2 * TPAO), A1, 0.08), (_envelope(M1 + NA), A1, 0.06),
        (_envelope(M1 + UNIT), A1, 0.15),  # the main species' +177.16 form
        (_envelope(M1 + UNIT), late, 0.15),  # a species at the form's mass, eluting later
        (_envelope(M2), A2, 0.8), (_envelope(M2 + TPAO), A2, 0.25),
        (_envelope(M2 + CONJ), A2, 0.48),  # a real species, 0.6 times the second parent
        (_envelope(M2 + CONJ + TPAO), A2, 0.15),
    ]
    scans = []
    for t in TIMES:
        y = 2.0e4 * sum(h * _band(t, apex) * env for env, apex, h in parts)
        y = y + np.abs(rng.normal(0.0, 15.0, AXIS.size))
        scans.append(Spectrum(AXIS.copy(), y.astype(np.float32), rt=float(t), polarity=1,
                              is_profile=True, polarity_tagged=False))
    run = Run(scans, name="v013_items")
    tu = np.arange(0.8, 3.8, 1.0 / 1200.0)
    u = 0.02 + rng.normal(0.0, 1e-5, tu.size)
    u += 0.3 * _band(tu + LAG, A1) + 0.3 * 0.15 * _band(tu + LAG, late)
    u += 0.3 * 0.8 * _band(tu + LAG, A2) + 0.3 * 0.48 * _band(tu + LAG, A2)
    u += 0.4 * _band(tu, 0.95, 0.08)  # an unretained peak
    run.chromatograms = {"UV 260": Chromatogram(tu, u, "UV 260", "uv", "AU")}
    return run


def _method():
    method = Method.load("rda_iprp_neg_oligo")
    method.acquisition.lock_mass_mz = None
    method.deconvolution.max_components = 12
    method.deconvolution.compound_class, method.deconvolution.class_candidates = "ps_dna", ["ps_dna"]
    method.report.plots = False
    return method


@pytest.fixture(scope="module")
def processed():
    """``{merged: (result, trace)}``: the run processed as the method says (adduct forms listed)
    and with them merged on request (the command line's --merge-adduct-forms)."""
    from lcmsdeconv.process import process_run

    run = _run()
    out = {}
    for merged in (False, True):
        trace: list = []
        res = process_run(run, _method(), model_path="comb", assume_polarity="negative",
                          merge_adduct_forms=True if merged else None, trace=trace)
        out[merged] = (res, trace)
    return out


def _main(res):
    return min((s for s in res.species if s.adduct_form_of is None),
               key=lambda s: abs(s.mass - M1) + abs(s.rt_apex - A1))


@pytest.fixture(scope="module")
def apart():
    """The run with the later species 2 elution widths after the main species: it elutes in a
    region of its own."""
    from lcmsdeconv.process import process_run

    return process_run(_run(delay=2.0), _method(), model_path="comb", assume_polarity="negative")


def test_a_species_eluting_on_its_own_stays_a_species(apart):
    late = next(s for s in apart.species if abs(s.mass - (M1 + UNIT)) < 0.3
                and abs(s.rt_apex - (A1 + 2.0 * FWHM)) < 0.05)
    assert late.adduct_form_of is None and late.isobaric_with is None


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="known issue (refine.drop_harmonic_readings): a reading at a multiple of "
                   "the mass of a species alone in its region is kept: its fit on the charges "
                   "between that species' ions, where it has none, counts as its own")
def test_no_heavy_reading_where_the_later_species_elutes_on_its_own(apart):
    assert max(s.mass for s in apart.species) < 1.25 * _main(apart).mass


def test_each_item_reads_its_part_of_the_run(processed):
    res, trace = processed[False]
    main = _main(res)
    assert abs(main.mass - M1) < 0.3 and abs(main.rt_apex - A1) < 0.05
    # the +177.16 form, eluting with the main species, is identified as its form and listed with
    # it, not merged: each species' primary percent is its base form's
    form = next(f for f in res.adduct_forms if f["parent"] == main.id and f["adduct"] == "+177.16")
    assert form["how"] in ("folded", "marked") and abs(form["mass"] - (M1 + UNIT)) < 0.3
    assert res.adduct_forms_merged is False and res.adduct_forms_merge_from == "method"
    assert all(r["percent"] == r["percent_base"] for r in res.impurities)
    # the species at the form's mass eluting later is split from the form by its elution profile
    split = [s for s in res.species if s.isobaric_with is not None]
    assert len(split) == 1
    late = split[0]
    assert late.isobaric_with == (main.id, "+177.16")
    assert abs(late.mass - (M1 + UNIT)) < 0.3 and abs(late.rt_apex - (A1 + LATE * FWHM)) < 0.05
    row = next(r for r in res.impurities if r["id"] == late.id)
    assert row["isobaric_with"]["species"] == main.id
    assert row["isobaric_with"]["adduct_form"] == "+177.16"
    # the real species 177.22 Da above the second parent, at 0.6 times it, is above the unit's
    # amount bound: it stays a species, flagged
    conj = next(s for s in res.species if abs(s.mass - (M2 + CONJ)) < 0.3)
    assert conj.adduct_form_of is None and conj.isobaric_with is None
    assert any("too strong for an adduct form" in f for f in conj.flags)
    assert conj.id in {r["id"] for r in res.impurities}
    # the comb's readings of the species' ions at other charges go, none is reported: one as a
    # harmonic reading; the others, which that rule keeps (with its comb test or without), as
    # flat traces after linking (process._drop_flat_species)
    dropped = [r for reg in trace for r in reg["stages"]
               if isinstance(r, dict) and r.get("outcome") == "harmonic_reading"]
    assert dropped
    assert max(s.mass for s in res.species) < 1.25 * main.mass
    # every UV purity row says whether, and in which readings, it is counted: the unretained peak
    # is not counted in the primary (sample) reading, the main species' band is
    pur = res.purity
    assert pur["scope"]["primary"] == "sample"
    assert all("counted" in r and "counted_in" in r for r in pur["rows"])
    void = min(pur["rows"], key=lambda r: abs(r["rt"] - 0.95))
    assert abs(void["rt"] - 0.95) < 0.05 and "sample" not in void["counted_in"]
    band = min(pur["rows"], key=lambda r: abs(r["rt"] - (A1 - LAG)))
    assert band["counted"] and set(band["counted_in"]) == {"all", "sample", "ms"}
    # the untagged scans are read as stated; both masses on every species
    assert res.polarity["untagged"] == N_SCANS and res.polarity["stated"] == "option"
    for s in res.species:  # the monoisotopic mass where it is read, else why not
        d = s.to_dict()
        assert d["mass_type"] == "average" and d["mass_average"] == pytest.approx(d["mass"])
        assert d["mass_mono"] is not None or d["mass_mono_reason"]


def test_results_json_keys_and_species_csv_columns_hold_every_item(processed, tmp_path):
    import lcmsdeconv
    from lcmsdeconv.io.results import ADDUCT_FORMS_CSV, write_outputs

    res, _ = processed[False]
    write_outputs(res, tmp_path, report=True, plots=False)
    d = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert list(d) == RESULTS_KEYS
    sw = d["software"]
    assert sw["lcmsdeconv"] == lcmsdeconv.__version__
    assert sw["settings"]["merge_adduct_forms"] is False
    assert sw["settings"]["split_isobaric_forms"] is True
    assert sw["settings"]["assume_polarity"] == "negative"
    assert sw["settings"]["uv_purity_scope"] == "sample"
    assert sw["settings"]["identify_only"]
    late = next(s for s in d["species"] if s.get("isobaric_with"))
    assert late["isobaric_with"]["adduct_form"] == "+177.16"
    assert all("mass_average" in s and "mass_mono" in s for s in d["species"])
    assert d["adduct_forms"]["basis"] == "base form" and d["adduct_forms"]["n_forms"] >= 4
    assert d["isobaric_split"]["n_split"] == 1
    assert all("counted_in" in r for r in d["purity"]["rows"])
    with open(tmp_path / "species.csv", newline="", encoding="utf-8") as fh:
        table = list(csv.DictReader(fh))
    assert list(table[0]) == SPECIES_COLUMNS
    assert {r["amount_basis"] for r in table} == {"base form"}
    row = next(r for r in table if r["isobaric_with"])
    assert row["isobaric_with"].startswith("+177.16 form of species ")
    assert float(row["isobaric_form_amount_before"]) > float(row["isobaric_form_amount_after"])
    with open(tmp_path / "adduct_forms.csv", newline="", encoding="utf-8") as fh:
        assert tuple(next(csv.reader(fh))) == ADDUCT_FORMS_CSV
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    for text in ("% (base form, primary)", "Monoisotopic (Da)", "<h2>Adduct forms</h2>",
                 "Species isobaric with an adduct form", "Counted", "<b>Polarity</b>"):
        assert text in html, text


def test_merging_the_adduct_forms_changes_only_the_primary_percent(processed, tmp_path):
    """--merge-adduct-forms: species.csv the same but ``percent`` (now the all-forms share) and
    ``amount_basis``; results.json the same but those percents, the merge record and its
    effective setting, the MS purity's primary reading and the warning that forms are listed."""
    from lcmsdeconv.io.results import write_outputs
    from lcmsdeconv.process import MERGE_HINT

    tables, docs = {}, {}
    for merged in (False, True):
        res, _ = processed[merged]
        out = tmp_path / str(merged)
        write_outputs(res, out, report=False)
        with open(out / "species.csv", newline="", encoding="utf-8") as fh:
            tables[merged] = list(csv.DictReader(fh))
        docs[merged] = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert [list(r) for r in tables[False]] == [list(r) for r in tables[True]]
    differ = 0
    for a, b in zip(tables[False], tables[True], strict=True):
        assert {k: v for k, v in a.items() if k not in ("percent", "amount_basis")} == {
            k: v for k, v in b.items() if k not in ("percent", "amount_basis")}
        assert (a["amount_basis"], b["amount_basis"]) == ("base form", "all forms")
        assert a["percent"] == a["percent_base"] and b["percent"] == b["percent_merged"]
        differ += a["percent"] != b["percent"]
    assert differ  # the main species' forms make the two bases differ
    on = docs[True]
    assert on["adduct_forms"]["merged"] is True and on["adduct_forms"]["set_by"] == "option"
    assert on["software"]["settings"]["merge_adduct_forms"] is True
    assert not any(MERGE_HINT in w for w in on["warnings"])

    def rest(d):
        d = copy.deepcopy(d)
        for r in d["impurities"]:
            del r["percent"]
        for k in ("merged", "set_by", "basis"):
            del d["adduct_forms"][k]
        del d["software"]["settings"]["merge_adduct_forms"]
        for k in ("main_percent", "basis"):
            (d["purity"].get("ms") or {}).pop(k, None)
        d["warnings"] = [w for w in d["warnings"] if MERGE_HINT not in w]
        del d["timings"]
        return d

    assert rest(docs[False]) == rest(on)


def test_the_desktop_application_shows_the_items_together(processed, request):
    """The species table's two mass columns, both percents with the primary marked, the form rows
    under their parent and the "Isobaric with" column; the merge box; the purity's "Counted"
    column."""
    pytest.importorskip("PySide6")
    pytest.importorskip("pyqtgraph")
    try:
        qtbot = request.getfixturevalue("qtbot")
    except pytest.FixtureLookupError:
        pytest.skip("pytest-qt is not installed")
    from PySide6.QtCore import Qt

    from lcmsdeconv.chem.adducts import adduct_label_text
    from lcmsdeconv.gui.app import MainWindow

    result = copy.deepcopy(processed[False][0])
    main = _main(result)
    late = next(s for s in result.species if s.isobaric_with is not None)
    win = MainWindow()
    qtbot.addWidget(win)
    win.on_processed(result)
    model = win.species_model

    def headers():
        return [model.headerData(c, Qt.Horizontal) for c in range(model.columnCount())]

    def rows():
        return [model.row_dict(i) for i in range(model.rowCount())]

    heads = headers()
    assert heads[:3] == ["Species", "Average mass (Da)", "Monoisotopic (Da)"]
    assert heads.index("% (base form, primary)") < heads.index("% (all forms)")
    assert heads.index("Area (all forms)") + 1 == heads.index("Area (merged)")
    assert heads[-2:] == ["Isobaric with", "Annotation"]
    i = next(k for k, r in enumerate(rows()) if r.get("id") == late.id and not r.get("form_row"))
    unit = adduct_label_text("+177.16")  # the unit's label says its composition is unknown
    assert model.data(model.index(i, heads.index("Isobaric with"))) == (
        f"{unit} form of {main.mass:,.2f}")
    assert any(r.get("form_row") and r["name"].strip() == f"{unit} form of {main.mass:,.2f}"
               for r in rows())
    assert win.split_box.isEnabled()
    win.merge_box.setChecked(True)
    assert result.adduct_forms_merged and result.adduct_forms_merge_from == "desktop application"
    assert result.software["settings"]["merge_adduct_forms"] is True
    heads = headers()
    assert heads.index("% (all forms, primary)") < heads.index("% (base form)")
    assert not any(r.get("form_row") for r in rows())
    assert late.id in {r.get("id") for r in rows()} and "Isobaric with" in heads
    win.merge_box.setChecked(False)
    assert result.software["settings"]["merge_adduct_forms"] is False
    win.signal_box.setCurrentText(result.purity["signal"])
    peaks = win.peaks_model
    pheads = [peaks.headerData(c, Qt.Horizontal) for c in range(peaks.columnCount())]
    assert pheads[-3:] == ["% (sample)", "Counted", "Note"]
    counted = [peaks.row_dict(k)["counted"] for k in range(peaks.rowCount())]
    assert "yes" in counted and any(c.startswith("no: ") for c in counted)
