"""Background ions left out of the TIC (``regions.tic_exclude``, :mod:`lcmsdeconv.chrom.tic`).

The suggested additive ions are checked against m/z worked out here by hand from monoisotopic
element masses; the windows, the checks and the traces on small hand-made scans; the setting's
round trip through the method file and the settings rows; and processing on a synthetic protein
run with a strong constant background (triethylamine, siloxanes, phthalates), where the small
impurity's region is missed on the TIC of every ion and found with the background ions left
out. An empty list changes nothing (tests/test_native_unchanged.py holds the outputs).
"""

from __future__ import annotations

import json
import math

import numpy as np
import pytest
import yaml

from lcmsdeconv.chrom import tic as T
from lcmsdeconv.core.method import Method, RegionSettings
from lcmsdeconv.core.model import Run, Spectrum

# ------------------------------------------------------------------ hand masses
#: monoisotopic masses of the elements (IUPAC/NIST), typed here for the hand calculation
MONO = {"C": 12.0, "H": 1.00782503223, "N": 14.00307400443, "O": 15.99491461957,
        "F": 18.99840316273, "Si": 27.97692653465, "Na": 22.9897692820}
ELECTRON = 0.000548579909
#: the heavier isotopes that make a siloxane's M+4 peak: 30Si (the lightest step per mass unit)
#: and 13C (the heaviest that matters)
SI30, C13 = 29.973770136, 13.00335483507

#: each suggested ion's composition (the ion, not the neutral) and charge, worked out by hand
HAND = {
    "tea": ({"C": 6, "H": 16, "N": 1}, 1),            # C6H15N + H+
    "tea_dimer": ({"C": 12, "H": 31, "N": 2}, 1),     # 2 C6H15N + H+
    "dipea": ({"C": 8, "H": 20, "N": 1}, 1),
    "tba": ({"C": 12, "H": 28, "N": 1}, 1),
    "tpa": ({"C": 9, "H": 22, "N": 1}, 1),            # C9H21N + H+ (also DBMA)
    "dmcha": ({"C": 8, "H": 18, "N": 1}, 1),
    "dhma": ({"C": 13, "H": 30, "N": 1}, 1),
    "d5": ({"C": 10, "H": 31, "O": 5, "Si": 5}, 1),
    "d6": ({"C": 12, "H": 37, "O": 6, "Si": 6}, 1),
    "d7": ({"C": 14, "H": 43, "O": 7, "Si": 7}, 1),
    "d8": ({"C": 16, "H": 49, "O": 8, "Si": 8}, 1),
    "dbp": ({"C": 16, "H": 23, "O": 4}, 1),
    "dehp": ({"C": 24, "H": 39, "O": 4}, 1),
    "dehp_na": ({"C": 24, "H": 38, "O": 4, "Na": 1}, 1),
    "hfip": ({"C": 3, "H": 1, "F": 6, "O": 1}, -1),   # C3H2F6O - H+
    "hfip2": ({"C": 6, "H": 3, "F": 12, "O": 2}, -1),
    "hfip3": ({"C": 9, "H": 5, "F": 18, "O": 3}, -1),
    "tfa": ({"C": 2, "F": 3, "O": 2}, -1),
    "tfa2": ({"C": 4, "H": 1, "F": 6, "O": 4}, -1),
    "formate": ({"C": 1, "H": 1, "O": 2}, -1),
    "formate2": ({"C": 2, "H": 3, "O": 4}, -1),
    "acetate": ({"C": 2, "H": 3, "O": 2}, -1),
    "acetate2": ({"C": 4, "H": 7, "O": 4}, -1),
}

#: m/z as background-ion lists print them (four decimals)
PRINTED = {"tea": 102.1277, "d5": 371.1012, "d6": 445.1200, "dbp": 279.1591, "dehp": 391.2843,
           "dehp_na": 413.2662, "hfip": 166.9937, "tfa": 112.9856, "formate": 44.9982,
           "acetate": 59.0139}


def _hand_mz(comp: dict[str, int], z: int) -> float:
    mass = sum(n * MONO[el] for el, n in comp.items())
    return (mass - z * ELECTRON) / abs(z)


def test_suggested_ions_match_a_hand_calculation():
    ions = T.additive_ions()
    assert [a["key"] for a in ions] == list(HAND)
    for a in ions:
        comp, z = HAND[a["key"]]
        want = _hand_mz(comp, z)
        assert a["mz"] == pytest.approx(want, abs=1e-7), a["key"]
        assert a["charge"] == z
        assert a["polarity"] == ("positive" if z > 0 else "negative")
        assert a["entry"]["mz"] == round(want, 5)
        assert a["entry"]["charge"] == 1 and a["entry"]["label"] == a["label"]
        assert a["entry"]["tol"] == T.SUGGESTED_TOL and a["entry"]["tol_unit"] == "Da"
        assert 0 <= a["isotopes"] <= T.MAX_ISOTOPES
        assert a["entry"]["isotopes"] == a["isotopes"]
        assert a["name"] and a["name_zh"]
        # the composition the table gives agrees with the hand one
        assert a["ion_formula"] == "".join(
            f"{el}{'' if comp[el] == 1 else comp[el]}"
            for el in sorted(comp, key=lambda e: (e != "C", e != "H", e)))
    for key, mz in PRINTED.items():
        assert round(_hand_mz(*HAND[key]), 4) == pytest.approx(mz, abs=1.5e-4), key
    # each entry is a valid setting; the five-decimal m/z stays within 5e-6 Da of the ion's
    entries = [a["entry"] for a in ions]
    assert T.tic_exclude_setting(entries)
    assert max(abs(a["entry"]["mz"] - a["mz"]) for a in ions) <= 5e-6
    # siloxanes carry their Si isotope peaks, small amines one isotope peak
    by = {a["key"]: a for a in ions}
    assert by["d5"]["isotopes"] == 3 and by["tea"]["isotopes"] == 1
    # every ion's entries: the first is `entry`; the siloxanes' 29Si/30Si peaks reach past M+3
    # (M+4 2-8 %, M+5 of D7 and D8 above 1 %), so they get a second entry at their M+4 peak
    for a in ions:
        assert a["entries"][0] == a["entry"]
        assert len(a["entries"]) == (2 if a["key"] in ("d5", "d6", "d7", "d8") else 1), a["key"]
        assert T.tic_exclude_setting(a["entries"]) == a["entries"]
    assert [by[k]["peaks"] for k in ("d5", "d6", "d7", "d8")] == [4, 4, 5, 5]
    for key in ("d5", "d6", "d7", "d8"):
        e = by[key]["entries"][1]
        assert e["label"] == by[key]["label"] + " M+4" and e["isotopes"] == by[key]["peaks"] - 4
        # by hand: the M+4 peak lies between two 30Si (the lightest +4) and four 13C
        lo = by[key]["mz"] + 2 * (SI30 - MONO["Si"])
        hi = by[key]["mz"] + 4 * (C13 - MONO["C"])
        assert lo <= e["mz"] <= hi, (key, e["mz"], lo, hi)
    # each ion's isotope peaks that reach 1 % of the monoisotopic one lie inside its windows,
    # 0.03 Da or more from their ends (the 13C spacing the entries use is off the Si peaks)
    from lcmsdeconv.chem.isotopes import isotope_pattern

    for a, ion in zip(ions, T.ADDITIVE_IONS):
        pat = isotope_pattern(ion._ion())
        ab = np.asarray(pat.abundances) / pat.abundances[0]
        wins = T.windows(a["entries"])
        for m, r in zip(pat.masses, ab):
            if r < 0.01:
                continue
            x = a["mz"] + (m - pat.masses[0]) / abs(a["charge"])
            assert any(lo + 0.03 <= x <= hi - 0.03 for lo, hi in wins), (a["key"], x, r)
    # the JSON form is plain JSON
    assert json.loads(json.dumps(ions)) == ions


def test_documentation_lists_the_computed_entries():
    """The Chinese documentation page (web/app/docs/tic_exclude.md): its preset table gives each
    ion's computed m/z, and its blocks of entries to copy are the presets' entries, as JSON."""
    import re
    from pathlib import Path

    page = Path(__file__).resolve().parents[1] / "web" / "app" / "docs" / "tic_exclude.md"
    if not page.is_file():
        pytest.skip("no web documentation")
    text = page.read_text(encoding="utf-8")
    ions = T.additive_ions()
    rows = {r.split("|")[1].strip(): r.split("|")[6].strip()
            for r in text.splitlines() if r.startswith("| ") and r.count("|") == 8}
    for a in ions:
        assert rows[a["label"]] == f"{a['mz']:.5f}", a["key"]
    blocks = re.findall(r"```json\n(.*?)```", text, flags=re.S)
    parsed = [json.loads("[" + b.strip().rstrip(",") + "]") if not b.lstrip().startswith("[")
              else json.loads(b) for b in blocks]
    by_pol = {pol: [e for a in ions if a["polarity"] == pol for e in a["entries"]]
              for pol in ("positive", "negative")}
    assert by_pol["positive"] in parsed and by_pol["negative"] in parsed
    for entries in parsed:
        assert T.tic_exclude_setting(entries)


def test_no_bundled_method_lists_ions():
    from lcmsdeconv.core.method import bundled_methods

    names = bundled_methods()
    assert names
    for name in names:
        m = Method.load(name)
        assert m.regions.tic_exclude == []
        assert "tic_exclude" not in m.to_dict()["regions"]
        assert "tic_exclude" not in m.to_yaml()


# ------------------------------------------------------------------ windows
def test_point_entry_windows():
    w = T.windows([{"mz": 500.0, "tol": 10}])
    assert w == [(500.0 - 500.0 * 10 * 1e-6, 500.0 + 500.0 * 10 * 1e-6)]
    w = T.windows([{"mz": 100.0, "tol": 0.05, "tol_unit": "Da"}])
    assert w == [(100.0 - 0.05, 100.0 + 0.05)]
    # isotope peaks at k * 1.0033548378 / charge, each +/- its own ppm
    w = T.windows([{"mz": 500.0, "tol": 10, "charge": 2, "isotopes": 2}])
    assert len(w) == 3
    for k, (lo, hi) in enumerate(w):
        c = 500.0 + k * 1.0033548378 / 2
        assert lo == pytest.approx(c - c * 1e-5, abs=1e-12)
        assert hi == pytest.approx(c + c * 1e-5, abs=1e-12)
    assert T.ISOTOPE_SPACING == 1.0033548378


def test_range_polarity_and_merging():
    entries = [{"mz": 166.9937, "tol": 10, "isotopes": 1, "polarity": "negative"},
               {"mz_min": 100.0, "mz_max": 101.0},
               {"mz_min": 100.5, "mz_max": 102.0, "polarity": "positive"},
               {"mz_min": 102.0, "mz_max": 102.5, "polarity": "Positive"}]
    neg = T.windows(entries, -1)
    assert neg[0] == (100.0, 101.0)
    assert len(neg) == 3 and neg[1][0] < 166.9937 < neg[1][1]
    pos = T.windows(entries, 1)
    assert pos == [(100.0, 102.5)]  # overlapping and touching windows merged
    every = T.windows(entries)
    assert every[0] == (100.0, 102.5) and len(every) == 3
    assert T.windows_json(entries, 1) == [{"lo": 100.0, "hi": 102.5}]
    assert T.windows([], 1) == [] and T.windows(None) == []


def test_entries_are_completed():
    out = T.tic_exclude_setting([{"mz": 102, "label": "  TEA "}, {"mz_min": 1, "mz_max": 2},
                                 {"mz": 50, "tol_unit": "da", "tol": 0.1, "label": ""}])
    assert out[0] == {"mz": 102.0, "tol": 10.0, "tol_unit": "ppm", "polarity": "both",
                      "charge": 1, "isotopes": 0, "label": "TEA"}
    assert out[1] == {"mz_min": 1.0, "mz_max": 2.0, "polarity": "both"}
    assert out[2]["tol_unit"] == "Da" and "label" not in out[2]
    assert T.tic_exclude_setting(None) == []


@pytest.mark.parametrize("value, en, zh", [
    ("102.1", "must be a list", "须为条目列表"),
    ([102.1], "must be a mapping", "须为"),
    ([{"mz": -1}], "mz must be an m/z above 0", "mz 须为大于 0 的 m/z"),
    ([{"mz": float("nan")}], "mz must be an m/z above 0", "mz 须为大于 0"),
    ([{"mz": True}], "mz must be an m/z above 0", "mz 须为大于 0"),
    ([{"mz": 100, "tol": 0}], "tol must be a tolerance above 0", "tol 须为大于 0 的容差"),
    ([{"mz": 100, "tol": 2000}], "above the limit of 1000 ppm", "超过上限 1000 ppm"),
    ([{"mz": 100, "tol": 6, "tol_unit": "Da"}], "above the limit of 5 Da", "超过上限 5 Da"),
    ([{"mz": 100, "tol_unit": "mDa"}], "tol_unit must be ppm or Da", "tol_unit 须为 ppm 或 Da"),
    ([{"mz": 100, "isotopes": 4}], "isotopes must be a whole number from 0 to 3", "0 到 3"),
    ([{"mz": 100, "isotopes": 1.5}], "isotopes must be", "isotopes 须为"),
    ([{"mz": 100, "charge": 0}], "charge must be a whole number from 1 to 10", "1 到 10"),
    ([{"mz": 100, "charge": 11}], "charge must be", "charge 须为"),
    ([{"mz": 100, "polarity": "neutral"}], "polarity must be both", "polarity 须为"),
    ([{"mz": 100, "colour": "red"}], "unknown keys colour", "未知的键 colour"),
    ([{"mz_min": 5, "mz_max": 2}], "mz_min (5) must be below mz_max (2)",
     "mz_min（5）须小于 mz_max（2）"),
    ([{"mz_min": 5}], "mz_max must be an m/z above 0", "mz_max 须为"),
    ([{"mz_min": 1, "mz_max": 2, "tol": 3}], "is a range", "是范围"),
    ([{"mz": 100, "label": "x" * 81}], "label must be a text", "label 须为"),
    ([{"mz": 100}] * 201, "at most 200", "最多 200 条"),
])
def test_bad_entries_are_refused(value, en, zh):
    errors = T.entry_errors(value)
    assert errors
    assert any(en in e[1] for e in errors), errors
    assert any(zh in e[2] for e in errors), errors
    with pytest.raises(ValueError, match=r"^regions\.tic_exclude: "):
        T.tic_exclude_setting(value)


# ------------------------------------------------------------------ method file
def test_method_file_round_trip():
    m = Method.load("rplc_pos_protein")
    base = m.to_dict()
    assert "tic_exclude" not in base["regions"]
    entries = [a["entry"] for a in T.additive_ions()[:3]] + [{"mz_min": 40.0, "mz_max": 45.5}]
    d = m.to_dict()
    d["regions"]["tic_exclude"] = entries
    m2 = Method.from_dict(d)
    assert m2.regions.tic_exclude == T.tic_exclude_setting(entries)
    back = Method.from_dict(yaml.safe_load(m2.to_yaml()))
    assert back.regions.tic_exclude == m2.regions.tic_exclude
    assert back.to_dict() == m2.to_dict()
    # everything but the setting is as it was
    d2 = back.to_dict()
    d2["regions"].pop("tic_exclude")
    assert d2 == base
    d["regions"]["tic_exclude"] = [{"mz": -1}]
    with pytest.raises(ValueError, match="regions.tic_exclude: entry 1: mz"):
        Method.from_dict(d)
    assert RegionSettings().tic_exclude == []


def test_settings_row_and_overrides():
    from lcmsdeconv import settings_meta as S

    rows = {r["key"]: r for r in S.rows("rplc_pos_protein")}
    row = rows[T.KEY]
    assert row["value"] == [] and row["default"] == [] and row["type"] == "json"
    assert row["label_zh"] and row["help_zh"] and row["editor"] == "tic_exclude"
    assert [f["key"] for f in row["item_fields"]] == list(T.POINT_KEYS)
    assert [f["key"] for f in row["range_fields"]] == list(T.RANGE_KEYS)
    assert row["max_items"] == T.MAX_ENTRIES and row["tol_max"] == T.MAX_TOL
    assert [p["key"] for p in row["presets"]] == list(HAND)
    base = Method.load("rplc_pos_protein").to_dict()
    # an empty list leaves the method file as it was
    assert S.apply_overrides("rplc_pos_protein", {T.KEY: []}) == base
    entry = {"mz": 102.12773, "tol": 0.05, "tol_unit": "Da", "label": "TEA"}
    out = S.apply_overrides("rplc_pos_protein", {T.KEY: [entry]})
    assert out["regions"]["tic_exclude"][0]["mz"] == 102.12773
    assert Method.from_dict(out).regions.tic_exclude == T.tic_exclude_setting([entry])
    out = S.apply_overrides("rplc_pos_protein", {T.KEY: json.dumps([entry])})
    assert Method.from_dict(out).regions.tic_exclude[0]["label"] == "TEA"
    with pytest.raises(S.SettingsError) as exc:
        S.apply_overrides("rplc_pos_protein", {T.KEY: [entry, {"mz_min": 5, "mz_max": 2}]})
    err = exc.value.errors[0]
    assert err["key"] == T.KEY
    assert "第 2 条" in err["message_zh"] and "须小于" in err["message_zh"]
    # a method that lists ions shows them in its row
    rows = {r["key"]: r for r in S.rows(Method.from_dict(out))}
    assert rows[T.KEY]["value"][0]["label"] == "TEA"


def test_run_warning_reads_in_chinese():
    from lcmsdeconv.i18n.zh import warning_known, warning_zh

    text = T.removed_warning(0.857, 1)
    assert text.startswith("regions.tic_exclude leaves out 85.7 % of the positive ion current")
    assert warning_known(text)
    zh = warning_zh(text)
    assert "正离子" in zh and "85.7 %" in zh and "请确认" in zh
    assert "负离子" in warning_zh(T.removed_warning(0.6, -1))


# ------------------------------------------------------------------ traces
def _scan(mz, y, rt, pol=1):
    return Spectrum(np.asarray(mz, float), np.asarray(y, np.float32), rt, pol)


def test_traces_leave_the_windows_out():
    frames = [_scan([100.0, 100.02, 150.0, 200.0], [5, 7, 3, 11], 0.1),
              _scan([99.0, 150.0, 300.0], [1, 2, 4], 0.2),
              _scan([], [], 0.3),
              _scan([100.05, 150.0], [9, 1], 0.4)]
    wins = T.windows([{"mz": 100.0, "tol": 0.05, "tol_unit": "Da"},
                      {"mz_min": 199.0, "mz_max": 201.0}], 1)
    tr = T.excluded_traces(frames, wins, 1, bpc=True)
    assert tr.tic_all.tolist() == [26.0, 7.0, 0.0, 10.0]
    # 100.05 lies on the window's end: both ends are included
    assert tr.tic.tolist() == [3.0, 7.0, 0.0, 1.0]
    assert tr.bpc.tolist() == [3.0, 4.0, 0.0, 1.0]
    assert tr.removed_share == pytest.approx(1 - 11 / 43)
    run = Run(frames)
    assert np.array_equal(tr.tic_all, run.tic(1).intensity)
    assert np.array_equal(tr.all_ions().intensity, run.tic(1).intensity)
    ch = tr.chromatogram("tic")
    assert ch.name == "TIC" and ch.kind == "tic"
    assert ch.meta["tic_exclude"]["windows"] == 2
    assert tr.all_ions().meta == {"all_ions": True}
    assert tr.chromatogram("bpc").name == "BPC"
    # no window: the run's own TIC and BPC, to the bit
    none = T.excluded_traces(frames, [], 1, bpc=True)
    assert np.array_equal(none.tic, run.tic(1).intensity)
    assert np.array_equal(none.bpc, run.bpc(1).intensity)
    # an m/z range of the scans, the windows left out
    eic = T.range_trace(frames, 99.5, 160.0, wins)
    assert eic.intensity.tolist() == [3.0, 2.0, 0.0, 1.0]


def test_windows_by_polarity_and_the_run_read_through_them():
    frames = [_scan([100.0, 200.0], [5, 1], 0.1, 1), _scan([100.0, 200.0], [5, 1], 0.1, -1),
              _scan([100.0, 200.0], [6, 2], 0.2, 1), _scan([100.0, 200.0], [6, 2], 0.2, -1)]
    entries = [{"mz": 100.0, "tol": 10, "polarity": "negative"}]
    by_pol = {1: T.windows(entries, 1), -1: T.windows(entries, -1)}
    assert by_pol[1] == []
    run = Run(frames)
    view = T.TicRun(run, by_pol)
    assert np.array_equal(view.tic(1).intensity, run.tic(1).intensity)
    assert view.tic(-1).intensity.tolist() == [1.0, 2.0]
    assert view.bpc(-1).intensity.tolist() == [1.0, 2.0]
    assert view.tic(None).intensity.tolist() == [6.0, 1.0, 8.0, 2.0]
    assert view.spectra is run.spectra
    rec = T.record(entries, {1: T.excluded_traces(run.frames(1), by_pol[1], 1),
                             -1: T.excluded_traces(run.frames(-1), by_pol[-1], -1)})
    assert list(rec["polarities"]) == ["+", "-"]
    assert rec["polarities"]["+"] == {"windows": 0, "removed_share": 0.0}
    assert rec["polarities"]["-"] == {"windows": 1, "removed_share": round(11 / 14, 6)}
    assert T.all_ions_key("TIC-") == "TIC- (all ions)"


# ------------------------------------------------------------------ processing
def _ion_profile(mz0, formula, charge, resolution):
    """Profile points of an ion's isotope peaks: Gaussian, 5 points per FWHM."""
    from lcmsdeconv.chem.isotopes import isotope_pattern

    pat = isotope_pattern(formula)
    ab = np.asarray(pat.abundances) / np.max(pat.abundances)
    shift = np.asarray(pat.masses) - pat.masses[0]
    xs, ys = [], []
    for dm, a in zip(shift, ab):
        if a < 0.01:
            continue
        c = mz0 + dm / abs(charge)
        fwhm = c / resolution
        sd = fwhm / 2.3548
        x = np.arange(c - 4 * sd, c + 4 * sd, fwhm / 5)
        xs.append(x)
        ys.append(a * np.exp(-0.5 * ((x - c) / sd) ** 2))
    return np.concatenate(xs), np.concatenate(ys)


#: the background: triethylamine, siloxanes D5-D7, two phthalates, by their share of it
BACKGROUND = {"tea": 0.35, "d5": 0.15, "d6": 0.20, "d7": 0.10, "dbp": 0.08, "dehp": 0.12}


def _with_background(run, total, seed=7, wobble=0.02, resolution=20000.0, gain=20.0):
    """``run`` with the background ions added to every scan, ``total`` their summed current per
    scan, with a common and an own 2 % scan-to-scan wobble and shot noise."""
    rng = np.random.default_rng(seed)
    by = {a.key: a for a in T.ADDITIVE_IONS}
    shapes = []
    for key, share in BACKGROUND.items():
        a = by[key]
        x, y = _ion_profile(a.mz, a._ion(), a.charge, resolution)
        shapes.append((x, y / y.sum() * total * share))
    out = []
    for s in run.spectra:
        common = 1.0 + wobble * rng.standard_normal()
        mzs, ys = [np.asarray(s.mz, float)], [np.asarray(s.intensity, float)]
        for x, y in shapes:
            yy = y * common * (1.0 + wobble * rng.standard_normal())
            mzs.append(x)
            ys.append(rng.poisson(np.clip(yy / gain, 0, None)) * gain)
        mz, yy = np.concatenate(mzs), np.concatenate(ys)
        o = np.argsort(mz, kind="stable")
        out.append(Spectrum(mz[o], yy[o].astype(np.float32), s.rt, s.polarity, s.ms_level,
                            s.scan_id, s.index, s.is_profile, dict(s.meta), s.polarity_tagged))
    return Run(out, dict(run.chromatograms), run.name, run.source, dict(run.meta))


def _protein_run(seed=144):
    """Two proteins: the main one at 3.8 min and a small one (1 % of the TIC) at 1.2 min."""
    from lcmsdeconv.synth.chromatography import generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    cfg = SynthConfig(classes=[ClassConfig("peptide", (8000.0, 150000.0))], mode="rplc",
                      polarity=1)
    return generate_run(cfg, np.random.default_rng(seed), n_peaks=2, rt_range=(0.5, 4.5),
                        scan_rate_hz=1.0)


def _noise(y):
    from lcmsdeconv.features.regions import _trace_noise

    return _trace_noise(np.asarray(y, float))


def _found(result, mass):
    return any(abs(s.mass - mass) / mass < 2e-4 for s in result.species)


@pytest.fixture(scope="module")
def background_case():
    from lcmsdeconv.process import process_run

    run, truth = _protein_run()
    masses = sorted((p.compound.mass for p in truth.peaks), key=lambda m: -m)
    bg = _with_background(run, total=0.5 * float(run.tic(1).intensity.max()))
    m0 = Method.load("rplc_pos_protein")
    d = m0.to_dict()
    # every entry of each background ion, as adding a suggested ion adds them
    entries = [e for a in T.additive_ions() if a["key"] in BACKGROUND for e in a["entries"]]
    d["regions"]["tic_exclude"] = entries
    m1 = Method.from_dict(d)
    return {"run": bg, "masses": masses, "entries": entries, "dict": d,
            "plain": process_run(bg, m0), "excluded": process_run(bg, m1)}


def test_background_hides_the_impurity_and_leaving_it_out_finds_it(background_case):
    main, small = background_case["masses"]
    plain, excl = background_case["plain"], background_case["excluded"]
    # without the list: one region, the small protein missed
    assert _found(plain, main) and not _found(plain, small)
    assert len(plain.regions) == 1
    # with it: the small protein's own region, and found
    assert _found(excl, main) and _found(excl, small)
    assert len(excl.regions) == 2
    # the TIC's noise and baseline drop by more than ten times
    y0, y1 = plain.chromatograms["TIC+"].intensity, excl.chromatograms["TIC+"].intensity
    assert _noise(y1) < _noise(y0) / 10
    assert np.median(y1) < np.median(y0) / 10


def test_processing_records_the_exclusion(background_case):
    run, plain, excl = background_case["run"], background_case["plain"], background_case["excluded"]
    assert plain.tic_exclude is None
    assert "TIC+ (all ions)" not in plain.chromatograms
    assert "tic_exclude" not in plain.summary()
    all_ions = excl.chromatograms["TIC+ (all ions)"]
    assert all_ions.meta.get("all_ions") is True
    assert np.array_equal(all_ions.intensity, run.tic(1).intensity)
    assert np.array_equal(plain.chromatograms["TIC+"].intensity, all_ions.intensity)
    assert excl.chromatograms["TIC+"].meta["tic_exclude"]["windows"] > 0
    rec = excl.tic_exclude
    assert rec["entries"] == T.tic_exclude_setting(background_case["entries"])
    share = rec["polarities"]["+"]["removed_share"]
    assert 0.5 < share < 1.0 and list(rec["polarities"]) == ["+"]
    assert excl.summary()["tic_exclude"] == rec
    keys = list(excl.summary())
    assert keys.index("tic_exclude") == keys.index("species") - 1
    warn = [w for w in excl.warnings if w.startswith(T.KEY)]
    assert warn == [T.removed_warning(share, 1)]
    assert not any(w.startswith(T.KEY) for w in plain.warnings)
    # the TIC peak table reads the excluded trace
    assert len(excl.peak_tables["TIC+"].peaks) != len(plain.peak_tables["TIC+"].peaks)
    # the excluded TIC in the form of the run's traces, for a page to list beside them
    ex = T.excluded_chromatograms(excl)
    assert [c["key"] for c in ex] == ["tic_excluded:1"]
    c = ex[0]
    assert c["kind"] == "tic" and c["polarity"] == 1 and c["excluded"] is True
    assert c["name"] == "TIC+ (background left out)" and c["name_zh"] == "TIC+（已排除背景离子）"
    assert np.array_equal(c["y"], excl.chromatograms["TIC+"].intensity)
    assert np.array_equal(c["t"], run.tic(1).time) and c["y"].dtype == np.float64
    assert c["tic_exclude"] == rec["polarities"]["+"]
    assert T.excluded_chromatograms(plain) == []


def test_base_peak_regions_read_outside_the_windows(background_case):
    """regions.source bpc: the base peak outside the windows. The siloxanes' M+4 entries matter
    here: a base peak left in their M+4 would stand in for the background."""
    from lcmsdeconv.process import process_run

    d = json.loads(json.dumps(background_case["dict"]))
    d["regions"]["source"] = "bpc"
    r = process_run(background_case["run"], Method.from_dict(d))
    small = background_case["masses"][1]
    assert _found(r, small) and len(r.regions) == 2
    wins = T.windows(background_case["entries"], 1)
    tr = T.excluded_traces(background_case["run"].frames(1), wins, 1, bpc=True)
    every = background_case["run"].bpc(1).intensity
    assert np.median(tr.bpc) < np.median(every) / 100


def test_report_states_the_exclusion(background_case, tmp_path):
    from lcmsdeconv.report.html import build_report

    html = build_report(background_case["excluded"], tmp_path / "x.html", plots=True)
    text = html.read_text(encoding="utf-8")
    assert "Background ions left out of the TIC." in text
    assert "siloxane D5" in text and "TIC+:" in text
    html = build_report(background_case["plain"], tmp_path / "y.html", plots=False)
    assert "Background ions left out" not in html.read_text(encoding="utf-8")


def test_other_polarity_entries_change_nothing():
    """Entries of the negative ions only, on a positive run: the same regions, species and TIC
    peaks as without them; the record says nothing was left out."""
    from lcmsdeconv.process import process_run

    run, _ = _protein_run(seed=3)
    m0 = Method.load("rplc_pos_protein")
    d = m0.to_dict()
    d["regions"]["tic_exclude"] = [a["entry"] for a in T.additive_ions()
                                   if a["polarity"] == "negative"]
    r0, r1 = process_run(run, m0), process_run(run, Method.from_dict(d))
    assert [(r.start, r.end) for r in r0.regions] == [(r.start, r.end) for r in r1.regions]
    assert r0.species and [s.to_dict() for s in r0.species] == [s.to_dict() for s in r1.species]
    assert [p.area for p in r0.peak_tables["TIC+"].peaks] == \
        [p.area for p in r1.peak_tables["TIC+"].peaks]
    assert np.array_equal(r0.chromatograms["TIC+"].intensity,
                          r1.chromatograms["TIC+"].intensity)
    assert r1.tic_exclude["polarities"] == {"+": {"windows": 0, "removed_share": 0.0}}
    assert not any(w.startswith(T.KEY) for w in r1.warnings)


def test_web_session_processes_with_the_setting(background_case, tmp_path):
    from lcmsdeconv.io.mzml_writer import write_mzml
    from lcmsdeconv.web.api import Session

    path = write_mzml(background_case["run"], tmp_path / "bg.mzML")
    s = Session()
    s.open_run(str(path))
    yaml_text = next(m for m in s.methods() if m["name"] == "rplc_pos_protein")["yaml"]
    rows = {r["key"]: r for r in s.settings(yaml_text)}
    assert rows[T.KEY]["value"] == [] and len(rows[T.KEY]["presets"]) == len(HAND)
    assert rows[T.KEY]["nullable"] is True
    assert all(p["entries"][0] == p["entry"] for p in rows[T.KEY]["presets"])
    entries = background_case["entries"]
    b = s.process(yaml_text, overrides={T.KEY: entries})
    res = json.loads(b["files"]["results.json"])
    assert res["tic_exclude"]["entries"] == T.tic_exclude_setting(entries)
    assert res["tic_exclude"]["polarities"]["+"]["removed_share"] > 0.5
    assert "tic_exclude" in b["method"]["yaml"]
    assert any(w.startswith(T.KEY) for w in b["warnings"])
    assert any("去除了正离子总离子流" in w for w in b["warnings_zh"])
    small = background_case["masses"][1]
    assert any(abs(sp["mass"] - small) / small < 2e-4 for sp in b["species"].values())
    keys = {c["key"] for c in b["chromatograms"]}
    assert {"tic:1", "bpc:1"} <= keys
    # the bundle's tic:1 is the TIC of every ion (computed from the scans)
    tic = next(c for c in b["chromatograms"] if c["key"] == "tic:1")
    assert max(tic["y"]) == pytest.approx(
        float(background_case["run"].tic(1).intensity.max()), rel=1e-6)
    assert math.isfinite(res["tic_exclude"]["polarities"]["+"]["removed_share"])
    ex = T.excluded_chromatograms(s.result)
    assert [c["key"] for c in ex] == ["tic_excluded:1"]
    listed = [c for c in b["chromatograms"] if c["key"].startswith("tic_excluded:")]
    if listed:  # where the bundle lists the excluded TIC beside the TIC of every ion
        assert [c["key"] for c in listed] == ["tic_excluded:1"] and listed[0]["kind"] == "tic"
    # an empty value (the field cleared) is no entry at all
    b0 = s.process(yaml_text, overrides={T.KEY: None})
    assert "tic_exclude" not in json.loads(b0["files"]["results.json"])
    assert "tic_exclude" not in b0["method"]["yaml"]
