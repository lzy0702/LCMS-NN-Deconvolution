"""Polarity tags, untagged scans and the polarity a run is processed with (lcmsdeconv 0.1.3).

The polarity of every MS scan must be tagged in the file or stated: a run with untagged scans and
no polarity stated for them is refused (PolarityError; the command line exits with code 3),
whatever the method's polarity. Synthetic data only: small mzML and mzMLb files written with
psims, in-memory runs, and a small synthetic oligonucleotide run."""

import dataclasses
import json
import warnings

import numpy as np
import pytest

from lcmsdeconv.core.method import Method, PolaritySettingError
from lcmsdeconv.core.model import Run, Spectrum
from lcmsdeconv.core.polarity import PolarityError, select_polarities
from lcmsdeconv.io.mzml import read_mzml
from lcmsdeconv.io.thermo import _polarity_tag, filter_polarity, word_polarity

FULL, LOCK = (400.0, 2000.0), (549.0, 560.0)
NEG, POS = "negative scan", "positive scan"


# ------------------------------------------------------------------ Thermo filters and words
@pytest.mark.parametrize("text, sign", [
    ("FTMS - p NSI Full ms [400.0000-2000.0000]", -1),
    ("FTMS + p NSI Full ms [400.0000-2000.0000]", 1),
    ("ITMS + c ESI Full ms [150.00-2000.00]", 1),
    ("ITMS - c ESI Full ms [150.00-2000.00]", -1),
    ("FTMS + p APCI corona Full ms [100.00-1000.00]", 1),
    ("ITMS - c APCI corona Full ms [100.00-1000.00]", -1),
    ("+ c ESI Full ms [ 150.00-2000.00]", 1),       # no analyzer (LCQ)
    ("- c ESI Full ms [ 150.00-2000.00]", -1),      # read +1 before 0.1.3
    ("- p NSI Full ms [400.00-2000.00]", -1),       # read +1 before 0.1.3
    ("FTMS {1,1}  - p ESI Full ms [400.0000-2500.0000]", -1),
    ("FTMS + p NSI SIM ms [500.00 - 600.00]", 1),   # the range's minus: read -1 before 0.1.3
    ("FTMS + p ESI sid=-20.00 Full ms [400.0000-2500.0000]", 1),
    ("FTMS - c ESI d Full ms2 1000.00@hcd30.00 [100.00-2000.00]", -1),
    ("FTMS p ESI Full ms [400.0000-2000.0000]", None),  # no sign: untagged (was +1)
    ("", None),
    (None, None),
])
def test_a_thermo_filter_states_its_sign(text, sign):
    assert filter_polarity(text) == sign


@pytest.mark.parametrize("value, sign", [("+", 1), ("-", -1), ("positive", 1), ("Negative", -1),
                                         ("pos", 1), ("neg", -1), (1, 1), (-1, -1), (0, None),
                                         ("any", None), ("", None), (None, None), (True, None)])
def test_a_polarity_word(value, sign):
    assert word_polarity(value) == sign


def test_thermo_metadata_first_then_the_filter():
    assert _polarity_tag({"polarity": "-", "filter_string": "FTMS + p ESI Full ms"}) == -1
    assert _polarity_tag({"polarity": "+"}) == 1
    assert _polarity_tag({"polarity": None, "filter_string": "FTMS - p ESI Full ms"}) == -1
    assert _polarity_tag({"filter_string": "FTMS p ESI Full ms"}) is None
    assert _polarity_tag({}) is None


# ------------------------------------------------------------------ mzML and mzMLb readers
def _write(path, specs):
    """An mzML or (by its suffix) mzMLb file; each spec: id, rt, polarity (a term or None for no
    polarity parameter), and optional level, params, scan_params, window."""
    from psims.mzml import MzMLWriter
    from psims.mzmlb.writer import MzMLbWriter

    rng = np.random.default_rng(1)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        writer = (MzMLbWriter(str(path), close=True) if path.suffix.lower() == ".mzmlb"
                  else MzMLWriter(open(path, "wb"), close=True))
        with writer as out:
            out.controlled_vocabularies()
            out.file_description(file_contents=["MS1 spectrum"])
            out.software_list([{"id": "psims", "params": ["custom unreleased software tool"]}])
            with out.run(id="run"):
                with out.spectrum_list(count=len(specs)):
                    for s in specs:
                        level = s.get("level", 1)
                        span = s.get("window", FULL)
                        mz = np.linspace(*span, 80)
                        it = (rng.random(80) * 50 + 1000).astype(np.float32)
                        kw = {"scan_window_list": [span]}
                        if s.get("scan_params"):
                            kw["scan_params"] = s["scan_params"]
                        prec = ({"mz": 1200.0, "intensity": 1.0, "charge": 2, "scan_id": "scan=1"}
                                if level > 1 else None)
                        out.write_spectrum(
                            mz, it, id=s["id"], polarity=s["polarity"], centroided=False,
                            scan_start_time=s["rt"], precursor_information=prec,
                            params=[("MS1 spectrum" if level == 1 else "MSn spectrum"),
                                    {"ms level": level}] + list(s.get("params", [])), **kw)
    return path


def _ms1(pols, **extra):
    return [dict(id=f"scan={k + 1}", rt=0.05 * (k + 1), polarity=p, **extra)
            for k, p in enumerate(pols)]


CASES = {
    # name: (specs, polarities of the scans read, untagged)
    "tagged": (_ms1([NEG] * 6), [-1] * 6, 0),
    "untagged": (_ms1([None] * 6), [1] * 6, 6),
    "partly": (_ms1([NEG, None] * 3), [-1, 1] * 3, 3),
    "switching": (_ms1([NEG, POS] * 3), [-1, 1] * 3, 0),
    "in the scan element": (_ms1([None] * 4, scan_params=[NEG]), [-1] * 4, 0),
    "scan polarity valued": (_ms1([None] * 4, params=[{"name": "scan polarity",
                                                       "value": "negative"}]), [-1] * 4, 0),
    "obsolete polarity -": (_ms1([None] * 4, params=[{"name": "polarity", "value": "-",
                                                      "type": "xsd:string"}]), [-1] * 4, 0),
    "thermo filter only": (_ms1([None] * 4, scan_params=[
        {"name": "filter string", "value": "FTMS - p ESI Full ms [400.0000-2000.0000]"}]),
        [-1] * 4, 0),
}


@pytest.mark.parametrize("suffix", [".mzML", ".mzMLb"])
@pytest.mark.parametrize("name", list(CASES))
def test_the_readers_tell_untagged_scans_apart(tmp_path, name, suffix):
    specs, signs, untagged = CASES[name]
    run = read_mzml(_write(tmp_path / f"run{suffix}", specs))
    assert [s.polarity for s in run.spectra] == signs  # untagged scans still read +1
    assert run.polarity_tags()["untagged"] == untagged
    # the scans written without any polarity are the untagged ones, unless the scan element, a
    # valued parameter or a filter string states it
    bare = [s["polarity"] is None and not s.get("params") and not s.get("scan_params")
            for s in specs]
    assert [not s.polarity_tagged for s in run.spectra] == bare
    assert run.meta == {}  # nothing about tags in the run's metadata


@pytest.mark.parametrize("suffix", [".mzML", ".mzMLb"])
def test_only_the_scans_read_are_counted(tmp_path, suffix):
    """MS2 scans and a Waters lockspray function are not the run's scans: their tags, or their
    lack of one, change nothing."""
    ms2 = []
    for k in range(4):
        ms2 += [dict(id=f"scan={k + 1}", rt=0.1 * k, polarity=NEG),
                dict(id=f"scan={k + 101}", rt=0.1 * k + 0.01, polarity=None, level=2)]
    run = read_mzml(_write(tmp_path / f"ms2{suffix}", ms2))
    assert run.polarities == [-1] and run.polarity_tags() == {"positive": 0, "negative": 4,
                                                              "untagged": 0}
    waters = []
    for k in range(6):
        waters.append(dict(id=f"function=1 process=0 scan={k + 1}", rt=0.1 * k, polarity=NEG))
        if k % 2:
            waters.append(dict(id=f"function=2 process=0 scan={k}", rt=0.1 * k + 0.02,
                               polarity=None, window=LOCK))
    run = read_mzml(_write(tmp_path / f"waters{suffix}", waters))
    assert run.meta["function"] == 1 and len(run.meta["lockspray"]) == 3
    assert run.polarity_tags() == {"positive": 0, "negative": 6, "untagged": 0}


def test_an_untagged_scan_is_written_without_a_tag(tmp_path):
    from lcmsdeconv.io.mzml_writer import write_mzml

    run = read_mzml(_write(tmp_path / "partly.mzML", CASES["partly"][0]))
    back = read_mzml(write_mzml(run, tmp_path / "again.mzML"))
    assert [s.polarity_tagged for s in back.spectra] == [s.polarity_tagged for s in run.spectra]
    assert [s.polarity for s in back.spectra] == [s.polarity for s in run.spectra]



# ------------------------------------------------------------------ the method's settings
def test_assume_polarity_round_trips_and_an_old_method_loads_without_it(tmp_path):
    method = Method.load("iprp_neg_oligo")
    assert method.acquisition.assume_polarity is None
    for value in ("negative", "cycle"):
        method.acquisition.assume_polarity = value
        path = tmp_path / f"{value}.yaml"
        method.to_yaml(path)
        assert Method.from_yaml(path).acquisition.assume_polarity == value
    old = Method.from_dict({"acquisition": {"polarity": "negative", "uv_channel": None}})
    assert old.acquisition.assume_polarity is None
    assert Method.from_dict({"acquisition": {"assume_polarity": " Negative "}}
                            ).acquisition.assume_polarity == "negative"
    assert Method.from_dict({"acquisition": {"assume_polarity": "Cycle"}}
                            ).acquisition.assume_polarity == "cycle"


def test_every_bundled_method_states_no_polarity():
    from lcmsdeconv.core.method import bundled_methods

    for name in bundled_methods():
        assert Method.load(name).acquisition.assume_polarity is None, name


@pytest.mark.parametrize("bad", ["neg", "both", "auto", 1, True, ["negative"]])
def test_a_malformed_assumed_polarity_is_refused(bad):
    with pytest.raises(PolaritySettingError,
                       match="assume_polarity must be positive, negative, cycle or"):
        Method.from_dict({"acquisition": {"assume_polarity": bad}})


@pytest.mark.parametrize("value", ["neg", "Negative", " negative ", "", "AUTO", 1, ["both"]])
def test_an_unknown_method_polarity_loads_but_is_not_processed(value):
    """0.1.2 processed any value but positive, negative and both as auto: one it read so is
    refused, never read as something else (case and spaces are not folded)."""
    method = Method.from_dict({"acquisition": {"polarity": value}})  # loads as before
    assert method.acquisition.polarity == value
    with pytest.raises(PolarityError, match="must be auto, positive, negative or both, written so"):
        select_polarities(_run("NNN"), method.acquisition.polarity)


def test_a_method_polarity_left_empty_is_auto(tmp_path):
    """``polarity:`` with no value (null) is auto, as 0.1.2 read it."""
    path = tmp_path / "m.yaml"
    path.write_text("name: m\nacquisition:\n  polarity:\n", encoding="utf-8")
    method = Method.from_yaml(path)
    assert method.acquisition.polarity is None
    assert select_polarities(_run("NNPP"), method.acquisition.polarity).polarities == [-1, 1]


# ------------------------------------------------------------------ the selection
def _run(pattern):
    """P: tagged positive, N: tagged negative, U: untagged (read +1), in acquisition order."""
    return Run([Spectrum(np.array([1000.0]), np.array([1.0]), rt=0.1 * i, index=i,
                         polarity=-1 if c == "N" else 1, polarity_tagged=c != "U")
                for i, c in enumerate(pattern)])


def _with_u(base, positions):
    s = list(base)
    for p in positions:
        s[p] = "U"
    return "".join(s)


PN = "PN" * 12
P_ALT, N_ALT = "PU" * 12, "NU" * 12  # one polarity tagged, the other's scans untagged
CYC_BOTH = _with_u(PN, (4, 7, 14, 19))  # untagged at the positions of both polarities
CYC_P = _with_u(PN, (4, 10, 16))  # untagged at the positive scans' positions only
BLOCKS = "P" * 20 + "U" * 12 + "P" * 8  # a segment without tags
SCATTERED = "PPUPPPUPPUPPPPUPPPUPPPPU"
NO_PERIOD = "PPNPNNPUNPPNUNPNNPUPNNPPNPNPPU"  # both polarities, no switching cycle
PATTERNS = {"all N": "N" * 6, "all U": "U" * 6, "N+U": "NNNUUU", "P+N": "PNPNPN",
            "P+N+U": "PNUPNU", "all P": "P" * 6, "P+U": "PPPUUU", "P alt": P_ALT,
            "N alt": N_ALT, "cyclic both": CYC_BOTH, "cyclic P": CYC_P, "blocks": BLOCKS,
            "scattered": SCATTERED, "no period": NO_PERIOD}
METHODS = ("auto", "positive", "negative", "both")
STATED = (None, "positive", "negative", "cycle")


@pytest.mark.parametrize("pattern, method, stated, outcome", [
    ("NNNN", "negative", None, "-"),
    ("NNNN", "auto", None, "-"),
    ("NNNN", "negative", "negative", "-"),        # applies to no scan: no effect, no record
    ("NNNN", "negative", "positive", "-"),        # every scan tagged: not used, the tags decide
    ("NNNN", "negative", "cycle", "-"),
    ("NNNN", "positive", None, "no scans"),
    ("NNNN", "positive", "negative", "no scans"),
    ("UUUU", "negative", None, "error: negative"),  # untagged, nothing stated: refused
    ("UUUU", "positive", None, "error: positive"),
    ("UUUU", "auto", None, "error: positive|negative"),  # a choice: no single remedy
    ("UUUU", "both", None, "error: positive|negative"),
    ("UUUU", "negative", "positive", "no scans: negative"),
    ("UUUU", "negative", "negative", "-"),
    ("UUUU", "auto", "negative", "-"),
    ("UUUU", "auto", "positive", "+"),
    ("UUUU", "auto", "cycle", "refused: positive|negative"),  # no tag gives a cycle
    ("NNUU", "negative", None, "error: negative"),  # some untagged, nothing stated: refused too
    ("NNUU", "positive", None, "error"),          # no statement lets a positive method process it
    ("NNUU", "negative", "negative", "-"),
    ("NNUU", "auto", "positive", "refused: negative"),  # stating the tags' polarity helps
    ("NNUU", "positive", "positive", "refused"),  # it would not: no positive scan then
    ("PNPN", "both", "negative", "-+"),           # tagged switching: the statement changes nothing
    ("PNUU", "both", "negative", "-+"),           # untagged scans of a short run: all negative
    ("PPPP", "negative", "negative", "no scans"),  # not used: a method for positive scans
    ("PPUU", "negative", "negative", "refused"),
    ("PPUU", "auto", "negative", "refused: positive"),
    ("", "auto", None, "no scans"),
    ("", "negative", "negative", "no scans"),
])
def test_the_polarities_processed(pattern, method, stated, outcome):
    run = _run(pattern)
    if outcome.startswith(("refused", "no scans", "error")):
        with pytest.raises(PolarityError) as err:
            select_polarities(run, method, stated, "option")
        text = str(err.value)
        assert ("is refused" in text) == outcome.startswith("refused")
        assert ("no polarity is stated for" in text) == outcome.startswith("error")
        remedies = tuple(outcome.split(": ")[1].split("|")) if ": " in outcome else ()
        assert err.value.remedies == remedies
        assert err.value.remedy == (remedies[0] if len(remedies) == 1 else None)
        assert err.value.tags == run.polarity_tags() and err.value.waters_function is None
        return
    sel = select_polarities(run, method, stated, "option")
    assert "".join("+" if p > 0 else "-" for p in sel.polarities) == outcome
    assert not sel.warnings
    untagged = pattern.count("U")
    if not untagged:
        assert sel.run is run and sel.record is None  # every scan tagged: as before
        return
    assert sel.record == {"tagged": {"positive": pattern.count("P"),
                                     "negative": pattern.count("N")},
                          "untagged": untagged, "untagged_read_as": stated, "stated": "option",
                          "structure": "all" if untagged == len(pattern) else "scattered"}
    sign = -1 if stated == "negative" else 1
    assert [s.polarity for s in sel.run.spectra] == [
        sign if c == "U" else (-1 if c == "N" else 1) for c in pattern]
    assert [s.polarity for s in run.spectra] == [-1 if c == "N" else 1 for c in pattern]


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("pattern", ["UUUUUU", "NNNUUU", "PPPUUU", "PNUPNU", P_ALT, CYC_BOTH,
                                     BLOCKS, SCATTERED])
def test_an_untagged_scan_with_nothing_stated_is_refused_for_every_method_polarity(pattern,
                                                                                    method):
    """Since 0.1.3: every MS scan's polarity must be tagged or stated, whatever the method's
    polarity, whether all scans or some are untagged; nothing is read as positive by default."""
    run = _run(pattern)
    with pytest.raises(PolarityError) as err:
        select_polarities(run, method)
    text = str(err.value)
    assert "carry no polarity tag, and no polarity is stated for them" in text
    assert "The polarity of every MS scan must be tagged in the file or stated" in text
    assert "none is assumed" in text and "read as positive" not in text
    assert err.value.structure is not None
    assert [s.polarity for s in run.spectra] == [-1 if c == "N" else 1 for c in pattern]


def test_the_messages_name_what_the_run_holds_and_the_remedy():
    with pytest.raises(PolarityError) as err:
        select_polarities(_run("U" * 720), "negative")
    text = str(err.value)
    assert text.startswith("the run's 720 MS scans carry no polarity tag, and no polarity is "
                           "stated for them.")
    assert ("If the run was acquired in negative mode, state it: --assume-polarity negative "
            "(desktop application: Untagged scans: negative; method: "
            "acquisition.assume_polarity: negative)") in text
    assert err.value.remedy == "negative" and err.value.structure == "all"
    # a method of either polarity: the choice is the user's
    with pytest.raises(PolarityError) as err:
        select_polarities(_run("U" * 720), "auto")
    assert err.value.remedy is None and err.value.remedies == ("positive", "negative")
    assert ("State their polarity: --assume-polarity positive or negative (desktop application: "
            "Untagged scans; method: acquisition.assume_polarity)") in str(err.value)
    with pytest.raises(PolarityError) as err:
        select_polarities(_run("U" * 720), "both")
    assert "cannot be processed as one: convert it again with its polarity tags" in str(err.value)
    with pytest.raises(PolarityError) as err:
        select_polarities(_run("P" * 692), "negative")
    assert "its 692 MS scans are tagged positive" in str(err.value)
    assert "a method for positive scans" in str(err.value) and err.value.remedy is None
    # stated where every scan is tagged: the same refusal, which says the statement applied to none
    with pytest.raises(PolarityError) as err:
        select_polarities(_run("P" * 692), "negative", "negative", "option")
    assert "is refused" not in str(err.value) and "applies to none" in str(err.value)
    with pytest.raises(PolarityError) as err:
        select_polarities(_run("N" * 5 + "U"), "auto", "positive", "method")
    text = str(err.value)
    assert "positive (the method's acquisition.assume_polarity), is refused" in text
    assert "the run's tagged scans are all negative" in text and "the file" not in text
    assert "(of its 6 MS scans, 5 are tagged negative and 1 carries no polarity tag)" in text
    assert ("State negative: --assume-polarity negative (desktop application: Untagged scans: "
            "negative; method: acquisition.assume_polarity: negative)") in text
    assert "Leave out" not in text and err.value.remedy == "negative"


@pytest.mark.parametrize("pattern, polarity", [("PPPUUU", "negative"), ("NNNUUU", "positive")])
@pytest.mark.parametrize("source", ["option", "method"])
def test_a_refused_statement_of_the_method_s_own_polarity_names_a_method_that_fits(pattern,
                                                                                  polarity,
                                                                                  source):
    """The method processes the stated polarity only, and no tagged scan has it. Stating the tags'
    polarity would leave it no scan, and leaving the statement out is refused too (no scan's
    polarity may be undetermined). So the message names a method of the tags' polarity, with
    that statement, and there is no remedy."""
    other = "positive" if polarity == "negative" else "negative"
    with pytest.raises(PolarityError) as err:
        select_polarities(_run(pattern), polarity, polarity, source)
    text = str(err.value)
    assert "is refused" in text and err.value.remedy is None and err.value.remedies == ()
    assert (f"The method processes {polarity} scans only: process the run with a method for "
            f"{other} scans (acquisition.polarity: {other} or auto)") in text
    assert "Leave out" not in text and "null" not in text
    assert (f"whose acquisition.assume_polarity is {other}." if source == "method" else
            f", stating {other}: --assume-polarity {other}") in text
    # what it names works: a method of the tags' polarity, stating the tags' polarity
    assert select_polarities(_run(pattern), other, other, source).polarities == [
        1 if other == "positive" else -1]


def test_the_messages_count_in_the_singular():
    with pytest.raises(PolarityError) as err:
        select_polarities(_run("U"), "auto")
    assert str(err.value).startswith("the run's 1 MS scan carries no polarity tag, and no "
                                     "polarity is stated for it.")
    with pytest.raises(PolarityError) as err:
        select_polarities(_run("NNNNNU"), "auto")
    assert str(err.value).startswith(
        "1 of the run's 6 MS scans carries no polarity tag, and no polarity is stated for it; "
        "the others are tagged (5 negative).")
    assert "If it is a negative scan, state it: --assume-polarity negative" in str(err.value)
    with pytest.raises(PolarityError) as err:
        select_polarities(_run("PU"), "auto")
    assert "stated for it; the other is tagged (1 positive)." in str(err.value)
    from lcmsdeconv.core.polarity import record_text

    record = select_polarities(_run("NU"), "negative", "negative", "option").record
    assert record_text(record).startswith("1 scan without a polarity tag read as negative, as "
                                          "stated")


@pytest.mark.parametrize("method", ["auto", "positive", "negative", "both"])
@pytest.mark.parametrize("stated", [None, "positive", "negative", "cycle"])
def test_a_run_with_no_ms_scans_is_refused_for_every_setting(method, stated):
    run = Run([])
    with pytest.raises(PolarityError) as err:
        select_polarities(run, method, stated, "option")
    text = str(err.value)
    assert text.startswith("the run has no MS scans")
    assert "Process it with a method" not in text and "were read as" not in text
    assert "--waters-function" not in text  # not a Waters run
    assert err.value.remedy is None and err.value.tags == {"positive": 0, "negative": 0,
                                                           "untagged": 0}


def test_a_run_with_no_ms_scans_but_a_uv_trace_integrates_the_trace(monkeypatch):
    """As 0.1.2 did, now with a warning; for every method polarity."""
    from lcmsdeconv.core.model import Chromatogram
    from lcmsdeconv.process import process_run

    t = np.linspace(0, 5, 301)
    uv = Chromatogram(t, 5 + 100 * np.exp(-0.5 * ((t - 2) / 0.05) ** 2)
                      + 30 * np.exp(-0.5 * ((t - 3) / 0.05) ** 2), "UV 260", "uv", "mAU")
    for name in ("rplc_pos_protein", "iprp_neg_oligo", "hilic_glycan"):
        result = process_run(Run([], {"UV 260": uv}, name="uv"), Method.load(name),
                             predictor=object())
        assert [k for k, v in result.peak_tables.items() if len(v)] == ["UV 260"]
        assert len(result.peak_tables["UV 260"]) == 2 and result.purity["signal"] == "UV 260"
        assert result.warnings == ["the run holds no MS scans: only its UV trace is integrated"]
        assert result.polarity is None


# ------------------------------------------------------------------ switching files that lost tags
@pytest.mark.parametrize("pattern, kind, period, extra", [
    ("U" * 6, "all", None, {}),
    (P_ALT, "alternating", 2, {"open_polarity": "negative"}),
    (N_ALT, "alternating", 2, {"open_polarity": "positive"}),
    ("PPUU" * 4, "alternating", 4, {"open_polarity": "negative"}),  # 2 + 2 scans a cycle
    ("PNU" * 8, "alternating", 3, {"open_polarity": None}),  # which polarity: no tag tells
    (CYC_BOTH, "cyclic", 2, {"at": ("positive", "negative"),
                             "read": {"positive": 2, "negative": 2}}),
    (CYC_P, "cyclic", 2, {"at": ("positive",), "read": {"positive": 3, "negative": 0}}),
    # every fourth scan lost its tag: they sit at the negative positions of the 2-scan cycle,
    # not at an open position of a 4-scan one
    (_with_u(PN, range(3, 24, 4)), "cyclic", 2, {"at": ("negative",)}),
    ("PN" * 3 + "UU", "cyclic", 2, {"at": ("positive", "negative")}),
    (BLOCKS, "blocks", None, {"runs": (12,)}),
    (BLOCKS + "U" * 10, "blocks", None, {"runs": (12, 10)}),
    ("N" * 100 + "U" * 300, "blocks", None, {"runs": (300,)}),  # a segment of the run
    (BLOCKS + "U" * 10 + "P" + "U" * 10, "scattered", None, {"runs": (12, 10, 10)}),
    ("P" * 20 + "U" * 9 + "P" * 8, "scattered", None, {"runs": (9,)}),
    (SCATTERED, "scattered", None, {}),
    (NO_PERIOD, "scattered", None, {}),
    ("NNNNNU", "scattered", None, {}),  # too short for a cycle
    ("PNPNPNU", "scattered", None, {}),  # 7 scans: fewer than 4 whole cycles of 2
])
def test_the_structure_of_the_untagged_scans(pattern, kind, period, extra):
    from lcmsdeconv.core.polarity import untagged_structure

    s = untagged_structure(_run(pattern))
    assert (s.kind, s.period) == (kind, period)
    for key, value in extra.items():
        assert getattr(s, key) == value, key
    assert untagged_structure(_run(pattern.replace("U", "P"))) is None  # every scan tagged


def _expected_7_1(pattern, method, stated):
    """The documented cases (switching files that lost some tags), where they give a row."""
    if stated is None:
        return ("error", {P_ALT: ("negative",), N_ALT: ("positive",), CYC_BOTH: ("cycle",)}.get(
            pattern))
    if pattern == P_ALT and stated == "negative" or pattern == N_ALT and stated == "positive":
        return ("processes", "alternating")
    if pattern in (P_ALT, N_ALT) and stated == "cycle":
        return ("refused", ("negative",) if pattern == P_ALT else ("positive",))
    if pattern == BLOCKS and stated == "negative":
        return ("processes", "blocks")
    if pattern == SCATTERED and stated == "negative" and method != "negative":
        return ("refused", ("positive",))
    if pattern == CYC_BOTH:
        return (("processes", "cyclic") if stated == "cycle" else ("refused", ("cycle",)))
    if pattern == NO_PERIOD and stated == "cycle":
        return ("refused", None)
    return None


@pytest.mark.parametrize("stated", STATED)
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("pattern", [P_ALT, N_ALT, CYC_BOTH, CYC_P, BLOCKS, SCATTERED,
                                     NO_PERIOD])
def test_switching_files_that_lost_tags_follow_the_decision_table(pattern, method, stated):
    expected = _expected_7_1(pattern, method, stated)
    run = _run(pattern)
    try:
        sel = select_polarities(run, method, stated, "option")
    except PolarityError as err:
        outcome, remedies = ("error" if stated is None else "refused"), err.remedies
        if expected is not None and expected[1] is not None:
            assert remedies == expected[1]
        if stated == "cycle" and pattern == NO_PERIOD:
            assert "follow no polarity-switching cycle" in str(err)
    else:
        outcome = "processes"
        assert sel.record["structure"] == untagged_kind(pattern)
        if expected is not None:
            assert sel.record["structure"] == expected[1]
        signs = {"P": 1, "N": -1}
        if stated == "cycle":  # each untagged scan the polarity of its position in the cycle
            assert [s.polarity for s in sel.run.spectra] == [signs[c] for c in PN]
            assert isinstance(sel.record["untagged_read_as"], dict)
        else:
            assert {s.polarity for s, c in zip(sel.run.spectra, pattern) if c == "U"} == {
                1 if stated == "positive" else -1}
        wanted = {"positive": [1], "negative": [-1]}.get(method)
        assert sel.polarities == (wanted or sorted({s.polarity for s in sel.run.spectra}))
    if expected is not None:
        assert outcome == expected[0]


def untagged_kind(pattern):
    from lcmsdeconv.core.polarity import untagged_structure

    return untagged_structure(_run(pattern)).kind


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("stated", STATED)
@pytest.mark.parametrize("name", list(PATTERNS))
def test_every_remedy_offered_lets_the_method_process_the_run(name, stated, method):
    """What an error offers (the GUI's buttons) works: each of its remedies, stated, lets the
    method process the run; and a record is never written without a statement."""
    run = _run(PATTERNS[name])
    try:
        sel = select_polarities(run, method, stated, "option")
    except PolarityError as err:
        assert err.remedy is None or err.remedy in err.remedies
        assert stated not in err.remedies or stated is None
        for remedy in err.remedies:
            fixed = select_polarities(run, method, remedy, "option")
            assert fixed.polarities and fixed.record["stated"] == "option"
        return
    assert sel.record is None or sel.record["stated"] == "option"
    assert (sel.record is None) == ("U" not in PATTERNS[name])


def test_cycle_gives_each_untagged_scan_the_polarity_of_its_position():
    run = _run(CYC_BOTH)
    sel = select_polarities(run, "both", "cycle", "method")
    assert [s.polarity for s in sel.run.spectra] == [1, -1] * 12
    assert [s.polarity for s in run.spectra][4] == 1 and run.spectra[7].polarity == 1  # as read
    assert not run.spectra[7].polarity_tagged and not sel.run.spectra[7].polarity_tagged
    assert sel.polarities == [-1, 1] and not sel.warnings
    assert sel.record == {"tagged": {"positive": 10, "negative": 10}, "untagged": 4,
                          "untagged_read_as": {"positive": 2, "negative": 2}, "stated": "method",
                          "structure": "cyclic"}
    from lcmsdeconv.core.polarity import record_text

    assert record_text(sel.record) == (
        "4 scans without a polarity tag, at positions of the polarity-switching cycle, read from "
        "the cycle (2 positive, 2 negative), as stated (the method's acquisition.assume_polarity)")
    # a single polarity stated for them is refused: it would mislabel half of them
    with pytest.raises(PolarityError) as err:
        select_polarities(run, "both", "negative", "option")
    assert "of both polarities" in str(err.value) and err.value.remedy == "cycle"
    assert "--assume-polarity cycle (desktop application: Untagged scans: from the switching " \
           "cycle; method: acquisition.assume_polarity: cycle)" in str(err.value)
    # nothing stated: the message names cycle
    with pytest.raises(PolarityError) as err:
        select_polarities(run, "auto")
    assert "State cycle to give each the polarity of its position" in str(err.value)
    assert err.value.remedies == ("cycle",) and err.value.structure == "cyclic"


def test_cycle_is_refused_where_no_tag_gives_the_polarity():
    with pytest.raises(PolarityError) as err:  # untagged scans at positions no tagged scan holds
        select_polarities(_run(P_ALT), "auto", "cycle", "option")
    text = str(err.value)
    assert text.startswith("cycle, stated for scans without a polarity tag (assume_polarity: "
                           "--assume-polarity, or Untagged scans in the desktop application), "
                           "is refused: the run's tagged scans are all positive")
    assert "as in a polarity-switching run whose negative scans lost their tags" in text
    assert err.value.remedy == "negative"
    with pytest.raises(PolarityError) as err:  # no tagged scan at all
        select_polarities(_run("U" * 12), "negative", "cycle", "method")
    assert "no tagged scan gives a polarity-switching cycle" in str(err.value)
    assert err.value.remedy == "negative"
    with pytest.raises(PolarityError) as err:  # both polarities, open positions
        select_polarities(_run("PNU" * 8), "auto", "cycle", "option")
    assert "that no two tagged scans give a polarity" in str(err.value)
    assert err.value.remedies == ("positive", "negative")


def test_a_statement_is_accepted_where_the_untagged_scans_alternate_or_form_blocks():
    """The tagged scans are all positive, the untagged ones negative scans that lost their tags:
    stating negative is not a contradiction there (an earlier rule refused it)."""
    sel = select_polarities(_run(P_ALT), "negative", "negative", "option")
    assert sel.polarities == [-1] and sel.record["structure"] == "alternating"
    from lcmsdeconv.core.polarity import record_text

    assert record_text(sel.record).startswith(
        "12 scans without a polarity tag, alternating with the tagged scans, read as negative, as "
        "stated")
    sel = select_polarities(_run("N" * 100 + "U" * 300), "positive", "positive", "option")
    assert sel.polarities == [1] and sel.record["structure"] == "blocks"
    # scattered among scans all tagged the other way: refused, as before
    with pytest.raises(PolarityError):
        select_polarities(_run(SCATTERED), "auto", "negative", "option")


# ------------------------------------------------------------------ process_run and the CLI
def _bands(pattern, n=240):
    """A TIC-only run: one band at 2 min, the polarity tags as ``pattern`` says, repeated."""
    t = np.arange(n) / 60.0
    tic = 1000.0 + 2e4 * np.exp(-0.5 * ((t - 2.0) / 0.1) ** 2)
    return Run([Spectrum(np.array([1000.0]), np.array([y]), rt=float(x), index=i,
                         polarity=-1 if pattern[i % len(pattern)] == "N" else 1,
                         polarity_tagged=pattern[i % len(pattern)] != "U")
                for i, (x, y) in enumerate(zip(t, tic))], name="bands")


def _processed(monkeypatch, run, method, **kw):
    from lcmsdeconv import process
    from lcmsdeconv.core.model import FrameResult

    seen = []

    def deconvolve(spec, *a, **k):
        seen.append(spec.polarity)
        return FrameResult(spec.rt, spec.polarity, [])

    monkeypatch.setattr(process, "deconvolve_spectrum", deconvolve)
    return process.process_run(run, method, predictor=object(), **kw), seen


def test_process_run_refuses_untagged_scans_and_processes_them_when_stated(monkeypatch):
    method = Method.load("rda_iprp_neg_oligo")
    method.acquisition.lock_mass_mz = None
    auto = Method.load("rda_iprp_neg_oligo")
    auto.acquisition.polarity, auto.acquisition.lock_mass_mz = "auto", None
    for m, remedy in ((method, "negative"), (auto, None)):
        with pytest.raises(PolarityError) as err:
            _processed(monkeypatch, _bands("U"), m)
        assert err.value.remedy == remedy
    result, seen = _processed(monkeypatch, _bands("U"), method, assume_polarity="negative")
    assert seen and set(seen) == {-1} and not result.warnings
    assert {r.polarity for r in result.regions} == {-1}
    assert result.summary()["polarity"] == {"tagged": {"positive": 0, "negative": 0},
                                            "untagged": 240, "untagged_read_as": "negative",
                                            "stated": "option", "structure": "all"}
    method.acquisition.assume_polarity = "negative"  # the method's own statement
    result, _seen = _processed(monkeypatch, _bands("U"), method)
    assert result.polarity["stated"] == "method"
    result, seen = _processed(monkeypatch, _bands("U"), auto, assume_polarity="positive")
    assert set(seen) == {1} and not result.warnings
    assert list(result.summary())[:9] == ["run", "method", "software", "n_species", "n_regions",
                                          "rt_window", "lock_mass", "polarity", "species"]
    # the statement used is recorded with the settings 0.1.3 added
    assert result.summary()["software"]["settings"]["assume_polarity"] == "positive"


def test_process_run_reads_a_switching_run_that_lost_tags_from_its_cycle(monkeypatch):
    method = Method.load("small_molecule_switching")
    run = _bands(CYC_BOTH)
    with pytest.raises(PolarityError) as err:
        _processed(monkeypatch, run, method)
    assert err.value.remedy == "cycle"
    result, seen = _processed(monkeypatch, run, method, assume_polarity="cycle")
    assert set(seen) == {1, -1} and {r.polarity for r in result.regions} == {1, -1}
    assert result.polarity["structure"] == "cyclic"
    assert result.polarity["untagged_read_as"] == {"positive": 20, "negative": 20}


def test_a_tagged_run_is_processed_as_before(monkeypatch):
    method = Method.load("rda_iprp_neg_oligo")
    method.acquisition.lock_mass_mz = None
    method.acquisition.assume_polarity = "negative"  # applies to no scan
    run = _bands("N")
    result, seen = _processed(monkeypatch, run, method)
    assert set(seen) == {-1} and result.polarity is None and "polarity" not in result.summary()
    assert not result.warnings
    # every scan is tagged: a statement, even of the other polarity or cycle, is not used
    for stated in ("positive", "cycle"):
        again, seen = _processed(monkeypatch, run, method, assume_polarity=stated)
        assert set(seen) == {-1} and again.polarity is None and not again.warnings
        assert again.summary().keys() == result.summary().keys()


def _cli(monkeypatch):
    """The command line with the deconvolution patched out."""
    from click.testing import CliRunner

    import lcmsdeconv.process
    from lcmsdeconv.core.model import FrameResult

    monkeypatch.setattr(lcmsdeconv.process, "deconvolve_spectrum", lambda spec, *a, **k:
                        FrameResult(spec.rt, spec.polarity, []))
    real = lcmsdeconv.process.process_run
    monkeypatch.setattr(lcmsdeconv.process, "process_run", lambda run, method, **kw: real(
        run, method, predictor=object(), assume_polarity=kw.get("assume_polarity")))
    return CliRunner()


def _untagged_file(tmp_path, n=30, name="untagged.mzML"):
    """A run of ``n`` scans written without a polarity tag (the writer leaves an untagged scan's
    out)."""
    from lcmsdeconv.io.mzml_writer import write_mzml

    return write_mzml(Run([dataclasses.replace(s, polarity_tagged=False)
                           for s in _bands("N", n).spectra], name="u"), tmp_path / name)


def test_the_command_line_exits_3_on_a_polarity_error(tmp_path, monkeypatch):
    from lcmsdeconv.cli import EXIT_POLARITY, main

    assert EXIT_POLARITY == 3
    path = _untagged_file(tmp_path)
    runner = _cli(monkeypatch)
    res = runner.invoke(main, ["process", str(path), "-m", "iprp_neg_oligo", "-o",
                               str(tmp_path / "out")])
    assert res.exit_code == 3, res.output
    assert "Error: the run's 30 MS scans carry no polarity tag" in res.output
    assert "30 MS frames, polarities []" in res.output
    assert "30 of them carry no polarity tag (no polarity is stated for them: " \
           "--assume-polarity)" in res.output
    assert not (tmp_path / "out" / "results.json").exists()
    res = runner.invoke(main, ["process", str(path), "-m", "iprp_neg_oligo", "-o",
                               str(tmp_path / "out"), "--no-report", "--assume-polarity",
                               "NEGATIVE"])
    assert res.exit_code == 0, res.output
    assert "30 of them carry no polarity tag (read as negative: --assume-polarity)" in res.output
    assert "polarity: 30 scans without a polarity tag read as negative (--assume-polarity)" \
        in res.output
    summary = json.loads((tmp_path / "out" / "results.json").read_text())
    assert summary["polarity"]["untagged_read_as"] == "negative" and not summary["warnings"]
    # a usage error: 2; another error (a Waters function the file lacks): 1
    res = runner.invoke(main, ["process", str(path), "--assume-polarity", "neutral"])
    assert res.exit_code == 2
    waters = _waters_switching(tmp_path, ".mzML")
    res = runner.invoke(main, ["process", str(waters), "-m", "iprp_neg_oligo", "-o",
                               str(tmp_path / "w"), "--waters-function", "9"])
    assert res.exit_code == 1 and "Error:" in res.output
    # a tagged run of the other polarity: 3 as well
    tagged = _write(tmp_path / "positive.mzML", _ms1([POS] * 6))
    res = runner.invoke(main, ["process", str(tagged), "-m", "iprp_neg_oligo", "-o",
                               str(tmp_path / "p")])
    assert res.exit_code == 3 and "a method for positive scans" in res.output


def test_the_command_line_reads_untagged_scans_from_the_cycle(tmp_path, monkeypatch):
    from lcmsdeconv.cli import main
    from lcmsdeconv.io.mzml_writer import write_mzml

    path = write_mzml(_bands(CYC_BOTH, 48), tmp_path / "switching.mzML")
    runner = _cli(monkeypatch)
    res = runner.invoke(main, ["process", str(path), "-m", "small_molecule_switching", "-o",
                               str(tmp_path / "a"), "--no-report"])
    assert res.exit_code == 3 and "--assume-polarity cycle" in res.output
    res = runner.invoke(main, ["process", str(path), "-m", "small_molecule_switching", "-o",
                               str(tmp_path / "b"), "--no-report", "--assume-polarity", "cycle"])
    assert res.exit_code == 0, res.output
    assert "8 of them carry no polarity tag (read from the switching cycle: --assume-polarity)" \
        in res.output
    assert ("polarity: 8 scans without a polarity tag, at positions of the polarity-switching "
            "cycle, read from the cycle (4 positive, 4 negative) (--assume-polarity)") in res.output
    record = json.loads((tmp_path / "b" / "results.json").read_text())["polarity"]
    assert record["untagged_read_as"] == {"positive": 4, "negative": 4}


def test_a_stripped_oligo_run_stated_negative_is_the_tagged_run(tmp_path):
    """A small synthetic oligonucleotide run, and the same run with its polarity tags removed:
    stated negative, the stripped run gives the tagged run's species, masses and amounts."""
    from lcmsdeconv.io.mzml_writer import write_mzml
    from lcmsdeconv.process import process_run
    from lcmsdeconv.synth.chromatography import generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    cfg = SynthConfig(classes=[ClassConfig("rna", (6000.0, 9000.0))], mode="iprp", polarity=-1)
    run, _truth = generate_run(cfg, np.random.default_rng(3), n_peaks=1, rt_range=(0.5, 1.5),
                               scan_rate_hz=2.0)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    tagged = read_mzml(write_mzml(run, tmp_path / "a" / "run.mzML"))
    stripped = Run([dataclasses.replace(s, polarity=1, polarity_tagged=False)
                    for s in run.spectra], run.chromatograms, run.name)
    stripped = read_mzml(write_mzml(stripped, tmp_path / "b" / "run.mzML"))
    assert stripped.polarity_tags()["untagged"] == len(stripped.spectra)
    method = Method.load("iprp_neg_oligo")
    method.deconvolution.model = "comb"
    with pytest.raises(PolarityError):
        process_run(stripped, method)
    a = process_run(tagged, method).summary()
    stated = process_run(stripped, method, assume_polarity="negative", provenance=True)
    b = stated.summary()
    assert b.pop("polarity")["untagged"] == len(stripped.spectra)
    # the statement is recorded with the settings 0.1.3 added
    assert b["software"]["settings"].pop("assume_polarity") == "negative"
    assert a["software"]["settings"].pop("assume_polarity") is None
    for s in (a, b):
        s.pop("timings")
    assert a["n_species"] > 0 and a == b
    # the record in the report's header and on the provenance page
    from lcmsdeconv.io.results import write_outputs

    write_outputs(stated, tmp_path / "out", report=True, plots=False, provenance=True)
    said = (f"{len(stripped.spectra)} scans without a polarity tag read as negative, as stated "
            "(assume_polarity: --assume-polarity, or Untagged scans in the desktop application)")
    assert said in (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    assert f"<p>Polarity: {said}.</p>" in (tmp_path / "out" / "provenance.html").read_text(
        encoding="utf-8")
    record = json.loads((tmp_path / "out" / "provenance.json").read_text())["polarity"]
    assert record == stated.polarity


# ------------------------------------------------------------------ Waters polarity switching
def _waters_switching(tmp_path, suffix, first=POS, second=NEG):
    """A Waters polarity-switching run as MassLynx keeps it: function 1 (ES+) and function 2
    (ES-) of 20 scans each, interleaved, and a lockspray function 3 (4 narrow scans)."""
    specs = []
    for k in range(20):
        specs.append(dict(id=f"function=1 process=0 scan={k + 1}", rt=0.1 * k, polarity=first))
        specs.append(dict(id=f"function=2 process=0 scan={k + 1}", rt=0.1 * k + 0.03,
                          polarity=second))
        if k % 5 == 0:
            specs.append(dict(id=f"function=3 process=0 scan={k // 5 + 1}", rt=0.1 * k + 0.06,
                              polarity=NEG, window=LOCK))
    return _write(tmp_path / f"switching{suffix}", specs)


@pytest.mark.parametrize("suffix", [".mzML", ".mzMLb"])
def test_a_waters_switching_run_names_the_function_that_holds_the_other_polarity(tmp_path,
                                                                                  suffix):
    path = _waters_switching(tmp_path, suffix)
    run = read_mzml(path)
    assert run.meta["function"] == 1 and run.polarities == [1]
    assert run.meta["waters_functions"] == {1: 20, 2: 20, 3: 4} and len(run.meta["lockspray"]) == 4
    assert run.meta["waters_polarities"] == {  # the lockspray left out
        1: {"positive": 20, "negative": 0, "untagged": 0},
        2: {"positive": 0, "negative": 20, "untagged": 0}}
    with pytest.raises(PolarityError) as err:
        select_polarities(run, "negative")
    text = str(err.value)
    assert "function 2 holds 20 negative scans: read it with --waters-function 2" in text
    assert "Process function 1 with a method for positive scans" in text
    assert err.value.waters_function == 2 and err.value.remedy is None
    for method in ("both", "auto"):
        sel = select_polarities(run, method)
        assert sel.polarities == [1] and sel.run is run and sel.record is None
        assert len(sel.warnings) == 1 and "only one function of a Waters run is read" in (
            sel.warnings[0])
        assert "function 2 holds 20 negative scans" in sel.warnings[0]
    assert select_polarities(run, "positive").warnings == []  # the method wants function 1's
    other = read_mzml(path, function=2)
    assert other.polarities == [-1] and select_polarities(other, "negative").warnings == []
    assert "function 1 holds 20 positive scans" in select_polarities(other, "both").warnings[0]


@pytest.mark.parametrize("suffix", [".mzML", ".mzMLb"])
def test_waters_runs_of_one_polarity_record_nothing(tmp_path, suffix):
    """An MS function and the lockspray (an RDa's layout), or MSE's two wide functions of one
    polarity: run.meta as before."""
    run = read_mzml(_waters_switching(tmp_path, suffix, first=NEG, second=NEG))
    assert "waters_polarities" not in run.meta
    assert select_polarities(run, "both").warnings == []


def test_an_untagged_waters_switching_run_says_the_other_function_may_hold_the_polarity(tmp_path):
    run = read_mzml(_waters_switching(tmp_path, ".mzML", first=None, second=None))
    assert run.meta["waters_polarities"][2] == {"positive": 0, "negative": 0, "untagged": 20}
    for method, remedies in (("negative", ("negative",)), ("auto", ("positive", "negative"))):
        with pytest.raises(PolarityError) as err:
            select_polarities(run, method)
        text = str(err.value)
        assert "function 2 was not, and its scans carry no polarity tag either" in text
        assert "--waters-function 2" in text
        assert err.value.remedies == remedies and err.value.waters_function is None
    # function 1 untagged, function 2 tagged negative: the error offers function 2 too
    run = read_mzml(_waters_switching(tmp_path, ".mzMLb", first=None, second=NEG))
    with pytest.raises(PolarityError) as err:
        select_polarities(run, "negative")
    assert "function 2 holds 20 negative scans" in str(err.value)
    assert err.value.waters_function == 2 and err.value.remedy == "negative"
    # stated: processed, and under both the warning names function 2
    sel = select_polarities(run, "both", "positive", "option")
    assert sel.polarities == [1] and "function 2 holds 20 negative scans" in sel.warnings[0]


def test_the_command_line_names_the_waters_function(tmp_path, monkeypatch):
    from lcmsdeconv.cli import main

    path = _waters_switching(tmp_path, ".mzML")
    runner = _cli(monkeypatch)
    res = runner.invoke(main, ["process", str(path), "-m", "iprp_neg_oligo", "-o",
                               str(tmp_path / "a"), "--no-report"])
    assert res.exit_code == 3 and "read it with --waters-function 2" in res.output
    res = runner.invoke(main, ["process", str(path), "-m", "iprp_neg_oligo", "-o",
                               str(tmp_path / "b"), "--no-report", "--waters-function", "2"])
    assert res.exit_code == 0, res.output
    warned = json.loads((tmp_path / "b" / "results.json").read_text())["warnings"]
    assert not [w for w in warned if "polarity" in w or "function" in w]  # flat scans: saturation


# ------------------------------------------------------------------ other sources of scans
def test_text_spectra_carry_no_polarity_tag(tmp_path, monkeypatch):
    from lcmsdeconv.io.text import read_text_spectrum, write_text_spectrum

    spectra = []
    for i in range(30):
        s = Spectrum(np.linspace(400, 2000, 64), np.full(64, 1000.0 + 50 * i), rt=0.05 * i)
        spectra.append(read_text_spectrum(write_text_spectrum(s, tmp_path / f"s{i}.txt"),
                                          rt=0.05 * i))
    run = Run(spectra, name="text")
    assert run.polarity_tags() == {"positive": 0, "negative": 0, "untagged": 30}
    method = Method.load("iprp_neg_oligo")
    with pytest.raises(PolarityError) as err:
        _processed(monkeypatch, run, method)
    assert err.value.remedy == "negative" and "carry no polarity tag" in str(err.value)
    result, seen = _processed(monkeypatch, run, method, assume_polarity="negative")
    assert set(seen) <= {-1} and result.polarity["untagged_read_as"] == "negative"
    # a polarity the caller gives counts as stated: the scan is tagged
    tagged = read_text_spectrum(tmp_path / "s0.txt", polarity=-1)
    assert tagged.polarity == -1 and tagged.polarity_tagged


def test_a_thermo_raw_refusal_tells_of_opentfraw_s_misreadings():
    run = _run("P" * 6)
    run.meta = {"instrument": "Orbitrap", "format": "thermo-raw"}
    with pytest.raises(PolarityError) as err:
        select_polarities(run, "negative")
    assert "opentfraw misreads the polarity" in str(err.value)
    assert "acquired in negative mode, convert it to mzML" in str(err.value)
    with pytest.raises(PolarityError) as err:
        select_polarities(_run("P" * 6), "negative")
    assert "opentfraw" not in str(err.value)
    untagged = _run("U" * 6)
    untagged.meta = {"instrument": "Orbitrap", "format": "thermo-raw"}
    with pytest.raises(PolarityError) as err:
        select_polarities(untagged, "negative")
    assert "opentfraw found no polarity in these scans' metadata or filter string" in str(err.value)


def test_a_bad_assume_polarity_argument_is_named_as_the_argument(monkeypatch):
    method = Method.load("iprp_neg_oligo")
    with pytest.raises(PolarityError, match=r"^assume_polarity must be 'positive', 'negative', "
                                            r"'cycle' or None, not 'neg'"):
        _processed(monkeypatch, _bands("N"), method, assume_polarity="neg")


# ------------------------------------------------------------------ the analysis window
def test_a_window_without_scans_of_the_polarity_processed_is_warned(monkeypatch):
    """A segmented acquisition: negative for 2 min, then positive; the window holds positive
    scans only."""
    t = np.arange(600) / 60.0
    run = Run([Spectrum(np.array([1000.0]), np.array([1000.0 + 2e4 * np.exp(
        -0.5 * ((x - (1.0 if x < 2 else 5.0)) / 0.1) ** 2)]), rt=float(x), index=i,
        polarity=-1 if x < 2 else 1) for i, x in enumerate(t)], name="segments")
    method = Method.load("rda_iprp_neg_oligo")
    method.acquisition.lock_mass_mz = None
    method.regions.rt_window = [3.0, 8.0]
    result, seen = _processed(monkeypatch, run, method)
    assert not seen and not result.regions
    assert result.warnings == ["the analysis window (from 3 min to 8 min) holds no negative "
                               "scans; the run's negative scans span 0.00-1.98 min"]
    method.acquisition.polarity = "both"  # the positive scans are processed; the negative not
    result, seen = _processed(monkeypatch, run, method)
    assert set(seen) == {1} and len(result.warnings) == 1
    method.regions.rt_window = [1.0, 8.0]  # both polarities in the window: no warning
    assert not _processed(monkeypatch, run, method)[0].warnings


# ------------------------------------------------------------------ the command line, more
def test_the_command_line_says_a_statement_was_not_used(tmp_path, monkeypatch):
    from lcmsdeconv.cli import main
    from lcmsdeconv.io.mzml_writer import write_mzml

    tagged = write_mzml(_bands("N", 30), tmp_path / "tagged.mzML")
    untagged = _untagged_file(tmp_path)
    runner = _cli(monkeypatch)
    res = runner.invoke(main, ["process", str(tagged), "-m", "iprp_neg_oligo", "-o",
                               str(tmp_path / "a"), "--no-report", "--assume-polarity", "positive"])
    assert res.exit_code == 0, res.output
    assert ("--assume-polarity positive: every MS scan carries a polarity tag; not used"
            in res.output)
    assert "30 MS frames, polarities [-1]" in res.output
    assert "polarity" not in json.loads((tmp_path / "a" / "results.json").read_text())
    res = runner.invoke(main, ["process", str(tagged), "-m", "iprp_neg_oligo", "-o",
                               str(tmp_path / "b"), "--no-report", "--quiet",
                               "--assume-polarity", "positive"])
    assert res.exit_code == 0 and "not used" not in res.output
    # the method states it: the count line says so
    method = Method.load("iprp_neg_oligo")
    method.acquisition.assume_polarity = "negative"
    method.to_yaml(tmp_path / "m.yaml")
    res = runner.invoke(main, ["process", str(untagged), "-m", str(tmp_path / "m.yaml"), "-o",
                               str(tmp_path / "c"), "--no-report"])
    assert res.exit_code == 0, res.output
    assert ("30 of them carry no polarity tag (read as negative: the method's "
            "acquisition.assume_polarity)") in res.output
    assert ("polarity: 30 scans without a polarity tag read as negative (the method's "
            "acquisition.assume_polarity)") in res.output
    # a malformed polarity statement in a method file: a polarity error naming it, no traceback,
    # exit 3, nothing written; another malformed setting: exit 1
    (tmp_path / "bad.yaml").write_text((tmp_path / "m.yaml").read_text().replace(
        "assume_polarity: negative", "assume_polarity: neg"))
    res = runner.invoke(main, ["process", str(untagged), "-m", str(tmp_path / "bad.yaml"), "-o",
                               str(tmp_path / "d")])
    assert res.exit_code == 3 and "Error: method " in res.output
    assert "acquisition.assume_polarity must be positive, negative, cycle or null" in res.output
    assert "Traceback" not in res.output and not (tmp_path / "d").exists()
    (tmp_path / "bad2.yaml").write_text((tmp_path / "m.yaml").read_text().replace(
        "lock_mass_mz: null", "lock_mass_mz: -1"))
    res = runner.invoke(main, ["process", str(untagged), "-m", str(tmp_path / "bad2.yaml"), "-o",
                               str(tmp_path / "e")])
    assert res.exit_code == 1 and "acquisition.lock_mass_mz must be an m/z" in res.output
    assert not (tmp_path / "e").exists()


def test_evaluate_reports_a_refusal(tmp_path):
    from click.testing import CliRunner

    from lcmsdeconv.cli import main

    _untagged_file(tmp_path, name="run.mzML")
    res = CliRunner().invoke(main, ["evaluate", str(tmp_path), "-m", "iprp_neg_oligo"])
    assert res.exit_code == 3 and "Error: the run's 30 MS scans carry no polarity tag" in res.output
    # a method whose polarity statement is not one of its values: a polarity error too; another
    # malformed setting: an error naming it, exit 1, no traceback
    method = Method.load("iprp_neg_oligo").to_dict()
    method["acquisition"]["assume_polarity"] = "neg"
    _yaml_file(tmp_path / "bad.yaml", method)
    res = CliRunner().invoke(main, ["evaluate", str(tmp_path), "-m", str(tmp_path / "bad.yaml")])
    assert res.exit_code == 3, res.output
    assert "Error: acquisition.assume_polarity must be positive, negative, cycle" in res.output
    method["acquisition"]["assume_polarity"] = None
    method["acquisition"]["lock_mass_mz"] = -1
    _yaml_file(tmp_path / "bad2.yaml", method)
    res = CliRunner().invoke(main, ["evaluate", str(tmp_path), "-m", str(tmp_path / "bad2.yaml")])
    assert res.exit_code == 1 and "Error: acquisition.lock_mass_mz must be an m/z" in res.output
    assert "Traceback" not in res.output


def _yaml_file(path, d):
    import yaml

    path.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
    return path
