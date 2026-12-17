"""The browser front end's session (lcmsdeconv.web.api.Session) and its result bundle.

A small synthetic protein run is read and processed as ``lcmsdeconv process`` does it; the
bundle's native files are compared with the command line's own outputs.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from lcmsdeconv.views import MAX_SPECTRUM_POINTS, MAX_WINDOW_POINTS
from lcmsdeconv.web.api import Session, WebError, apply_overrides, error_info, parse_aliases
from lcmsdeconv.web.bundle import SCHEMA, plain

METHOD = "rplc_pos_protein"

RUN_INFO_KEYS = {"name", "file", "n_scans", "rt_range", "mz_range", "polarities", "ms_levels",
                 "chromatograms", "estimated_mb", "notes_zh"}
BUNDLE_KEYS = {"schema", "run", "method", "software", "merged", "columns", "rows", "species",
               "chromatograms", "peak_tables", "run_judgements", "warnings", "warnings_zh",
               "files", "timings"}
SPECIES_KEYS = {"id", "name", "mass", "mass_type", "mass_mono", "mass_average", "polarity",
                "rt_apex", "rt_start", "rt_end", "area", "area_all_forms", "percent_base",
                "percent_merged", "charges_listed", "charges_unconfirmed", "charge_check",
                "flags", "annotations", "adducts", "judgements", "view"}
VIEW_KEYS = {"rt_window", "apex_rt", "states", "deconv_eic", "spectrum", "comb", "uv",
             "rt_bounds", "rt_bounds_source", "band", "half_height"}
SPECTRUM_KEYS = {"mz", "y", "rt", "scans", "mz_range", "points", "full", "gaps"}


def _synth(out: Path, preset: str = "protein", seed: int = 3, peaks: int = 2,
           minutes: float = 1.5) -> Path:
    """A run as ``lcmsdeconv synth --preset protein --rate 1`` writes it."""
    from lcmsdeconv.io.mzml_writer import write_mzml
    from lcmsdeconv.synth.chromatography import generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    cfg = SynthConfig(classes=[ClassConfig("peptide", (8000.0, 150000.0))], mode="rplc",
                      polarity=1)
    run, _truth = generate_run(cfg, np.random.default_rng(seed), n_peaks=peaks,
                               rt_range=(0.5, 0.5 + minutes), scan_rate_hz=1.0)
    out.mkdir(parents=True, exist_ok=True)
    return write_mzml(run, out / "run.mzML")


def _yaml(session: Session, name: str = METHOD) -> str:
    return next(m for m in session.methods() if m["name"] == name)["yaml"]


@pytest.fixture(scope="module")
def run_file(tmp_path_factory):
    return _synth(tmp_path_factory.mktemp("web") / "protein")


@pytest.fixture(scope="module")
def processed(run_file):
    s = Session()
    info = s.open_run(str(run_file))
    texts = []
    bundle = s.process(_yaml(s), progress=texts.append)
    return s, info, bundle, texts


@pytest.fixture(scope="module")
def native(run_file, tmp_path_factory):
    """The command line's outputs for the same run and method."""
    from click.testing import CliRunner

    from lcmsdeconv.cli import main

    out = tmp_path_factory.mktemp("native")
    res = CliRunner().invoke(main, ["process", str(run_file), "--method", METHOD, "--out",
                                    str(out), "--no-report", "--quiet"])
    assert res.exit_code == 0, res.output
    return out


def _dumps(obj) -> str:
    return json.dumps(obj, allow_nan=False, ensure_ascii=False)


def test_methods_are_the_bundled_ones():
    from lcmsdeconv.core.method import Method, bundled_methods

    ms = Session().methods()
    assert [m["name"] for m in ms] == bundled_methods()
    for m in ms:
        assert m["title"] and m["title_zh"] and m["yaml"]
        assert any("一" <= c <= "鿿" for c in m["title_zh"])
    check = Session().method_check(next(m["yaml"] for m in ms if m["name"] == METHOD))
    assert check["ok"] and check["name"] == METHOD
    assert check["yaml"] == Method.load(METHOD).to_yaml()
    check = Session().method_check("name: [unclosed")
    assert check["ok"] is False and check["errors"][0]["message_zh"]


def test_settings_rows_hold_the_method_values():
    s = Session()
    rows = s.settings(_yaml(s))
    assert rows and all("key" in r and "value" in r for r in rows)
    _dumps(rows)


def test_run_info_and_viewstore(processed, run_file):
    from lcmsdeconv.io.mzml import read_mzml

    s, info, _bundle, _texts = processed
    assert RUN_INFO_KEYS <= set(info)
    _dumps(info)
    run = read_mzml(run_file)
    assert info["n_scans"] == len(run.spectra)
    assert info["polarities"] == [1] and info["ms_levels"] == [1]
    assert {c["key"] for c in info["chromatograms"]} >= {"tic:1", "bpc:1"}
    assert info["fingerprint"]["size"] == Path(run_file).stat().st_size

    vs = s.viewstore()
    n = len(run.spectra)
    assert vs["rt"].dtype == np.float64 and vs["rt"].shape == (n,)
    assert vs["pol"].dtype == np.int8 and vs["pol"].shape == (n,)
    assert vs["off"].dtype == np.uint32 and vs["off"].shape == (n + 1,)
    assert vs["mz"].dtype == np.float64 and vs["inten"].dtype == np.float32
    assert vs["prof"].dtype == np.uint8 and vs["prof"].shape == (n,) and vs["prof"].all()
    assert int(vs["off"][-1]) == vs["mz"].size == vs["inten"].size
    i = n // 2
    a, b = int(vs["off"][i]), int(vs["off"][i + 1])
    np.testing.assert_array_equal(vs["mz"][a:b], run.spectra[i].mz)
    np.testing.assert_array_equal(vs["inten"][a:b], run.spectra[i].intensity)
    tic = next(c for c in vs["chrom"] if c["key"] == "tic:1")
    assert tic["t"].dtype == np.float64 and tic["y"].dtype == np.float64
    np.testing.assert_array_equal(tic["y"], run.tic(1).intensity)


def test_bundle_shape_and_json(processed):
    _s, _info, bundle, texts = processed
    assert BUNDLE_KEYS <= set(bundle)
    assert bundle["schema"] == SCHEMA
    _dumps(bundle)  # plain JSON: no NaN, no numpy
    assert texts and any(t.startswith("deconvolving region") for t in texts)
    assert bundle["method"]["name"] == METHOD and "deconvolution" in bundle["method"]["yaml"]
    assert {"key", "en", "zh"} <= set(bundle["columns"][0])
    assert bundle["rows"] and all({"species_id", "form_row", "judgement_codes"} <= set(r)
                                  for r in bundle["rows"])
    assert set(bundle["rows_by_basis"]) == {"base", "merged"}
    for sid, sp in bundle["species"].items():
        assert SPECIES_KEYS <= set(sp) and str(sp["id"]) == sid
        assert VIEW_KEYS <= set(sp["view"])
        for st in sp["view"]["states"]:
            assert st["status"] in ("listed", "unconfirmed", "fitted")
            assert st["mz_lo"] < st["mz"] < st["mz_hi"]
            assert len(st["eic"]["t"]) == len(st["eic"]["y"]) <= 2000
        spec = sp["view"]["spectrum"]
        assert SPECTRUM_KEYS <= set(spec)
        n_states = len(sp["view"]["states"])
        assert len(spec["mz"]) == len(spec["y"]) <= (MAX_SPECTRUM_POINTS + MAX_WINDOW_POINTS
                                                     + 2 * n_states)
        assert spec["points"] >= len(spec["mz"]) and spec["scans"] >= 1
        assert all(0 <= k < len(spec["mz"]) - 1 for k in spec["gaps"])
        assert all(len(r) == 2 and r[0] < r[1] for r in spec["full"])
    row_ids = {r["species_id"] for r in bundle["rows"] if r["species_id"] is not None}
    assert row_ids <= {int(k) for k in bundle["species"]}
    for ch in bundle["chromatograms"]:
        assert len(ch["t"]) == len(ch["y"]) <= 20000
    kinds = {t["kind"] for t in bundle["peak_tables"]}
    assert kinds <= {"uv", "tic"} and "tic" in kinds
    assert len(bundle["warnings_zh"]) == len(bundle["warnings"])
    for j in bundle["run_judgements"]:
        assert {"code", "level", "params", "text_en", "text_zh"} <= set(j)
    # how much of each region's spectrum the species explain, with the signals left over
    cov = bundle["spectrum_coverage"]
    assert 0.0 <= cov["explained_pct"] <= 100.0 and cov["regions"]
    for reg in cov["regions"]:
        for sig in reg["signals"]:
            assert sig["kind"] in ("unreported", "unread", "on_fit", "reported")
    assert "RUN_COVERAGE" in {j["code"] for j in bundle["run_judgements"]}


def test_native_files_are_what_process_writes(processed, native, tmp_path):
    from lcmsdeconv.io.results import write_outputs

    s, _info, bundle, _texts = processed
    files = bundle["files"]
    # byte for byte what write_outputs writes for the same result
    written = write_outputs(s.result, tmp_path, report=False, provenance=False)
    assert sorted(files) == sorted(p.name for p in written)
    for p in written:
        assert files[p.name] == p.read_bytes().decode("utf-8"), p.name
    # and the command line's: the same files, the same text (results.json: but the timings)
    assert sorted(files) == sorted(p.name for p in native.iterdir())
    for name, text in files.items():
        cli = (native / name).read_bytes().decode("utf-8")
        if name == "results.json":
            a, b = json.loads(text), json.loads(cli)
            a.pop("timings"), b.pop("timings")
            assert a == b
        else:
            assert text == cli, name


def test_exports_of_the_native_files(processed):
    s, _info, bundle, _texts = processed
    name, mime, data = s.export("results_json")
    assert name.endswith(".json") and mime == "application/json"
    assert data == bundle["files"]["results.json"].encode("utf-8")
    name, mime, data = s.export("species_csv")
    assert name.endswith(".csv") and mime == "text/csv"
    assert data == bundle["files"]["species.csv"].encode("utf-8")


def test_overrides_change_the_method():
    from lcmsdeconv.core.method import Method

    m = Method.load(METHOD)
    new = apply_overrides(m, {"quant.impurity_floor_pct": 5.0,
                              "integration.uv.peak_width": 0.2})
    assert new.quant.impurity_floor_pct == 5.0
    assert new.integration["uv"].peak_width == 0.2
    assert m.quant.impurity_floor_pct != 5.0  # the method given is left as it was
    assert new.deconvolution.charge_range == m.deconvolution.charge_range
    assert apply_overrides(m, {}) is m
    with pytest.raises(WebError) as exc:
        apply_overrides(m, {"quant.no_such_setting": 1})
    assert exc.value.code == "E_METHOD"


def test_overrides_and_switches_are_checked_by_their_rows():
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.web.api import cli_switches

    pytest.importorskip("lcmsdeconv.settings_meta")
    m = Method.load(METHOD)
    new = apply_overrides(m, {"quant.impurity_floor_pct": "5"})  # a form's text, read as a number
    assert new.quant.impurity_floor_pct == 5.0
    with pytest.raises(WebError) as exc:
        apply_overrides(m, {"quant.impurity_floor_pct": "five"})
    info = error_info(exc.value)
    assert info["code"] == "E_METHOD" and info["detail"]["errors"][0]["key"] == \
        "quant.impurity_floor_pct"
    assert "quant.impurity_floor_pct" in info["message_zh"]
    sw = cli_switches({"cli.merge_adduct_forms": "false", "cli.rt_window": [None, "2.5"],
                       "cli.assume_polarity": "negative"})
    assert sw == {"merge_adduct_forms": False, "split_isobaric_forms": None,
                  "rt_window": [None, 2.5], "assume_polarity": "negative"}
    with pytest.raises(WebError) as exc:
        cli_switches({"cli.rt_window": [3.0, 1.0]})
    assert exc.value.code == "E_METHOD"
    rows = Session().settings(METHOD)
    keys = {r["key"] for r in rows}
    assert "quant.impurity_floor_pct" in keys and "cli.rt_window" in keys
    assert all(r.get("label_zh") for r in rows)


def test_process_with_overrides_and_switches(processed):
    s, _info, first, _texts = processed
    s2 = Session()
    s2.open_run(s.path)
    floor = 30.0
    b = s2.process(_yaml(s2), overrides={"quant.impurity_floor_pct": floor,
                                         "cli.merge_adduct_forms": True},
                   rt_window=[0.6, None])
    assert s2.method.quant.impurity_floor_pct == floor
    assert f"impurity_floor_pct: {floor}" in b["method"]["yaml"]
    summary = json.loads(b["files"]["results.json"])
    assert summary["rt_window"] == [0.6, None]
    assert summary["adduct_forms"]["merged"] is True and b["merged"] is True
    assert summary["adduct_forms"]["set_by"] == "option"
    assert all(r["percent"] >= floor for r in summary["impurities"] if r.get("percent"))
    assert b["cli"]["merge_adduct_forms"] is True
    _dumps(b)


def test_polarity_refusal_is_reported(processed):
    s, _info, _bundle, _texts = processed
    with pytest.raises(Exception) as exc:
        s.process(_yaml(s, "iprp_neg_oligo"))  # a negative method on a positive run
    info = error_info(exc.value)
    assert info["code"] == "E_POLARITY" and info["message_zh"]
    _dumps(info)


def test_errors_and_aliases(tmp_path):
    s = Session()
    with pytest.raises(WebError) as exc:
        s.open_run(str(tmp_path / "missing.mzML"))
    assert exc.value.code == "E_READ"
    with pytest.raises(WebError):
        s.viewstore()
    a = parse_aliases("# names\nrun=Sample A\n\n")
    assert len(a) == 1 and a.apply("run 1") == "Sample A 1"
    with pytest.raises(WebError) as exc:
        parse_aliases("no equals sign")
    assert exc.value.code == "E_INPUT"


def test_aliases_reach_the_bundle(processed):
    s, _info, _bundle, _texts = processed
    s2 = Session()
    info = s2.open_run(s.path, aliases="run=Sample A")
    assert info["name"] == "Sample A"
    b = s2.process(_yaml(s2))
    assert json.loads(b["files"]["results.json"])["run"] == "Sample A"
    assert json.loads(b["files"]["results.json"])["alias_pairs"] == 1


def test_uv_csv_is_added(processed, tmp_path):
    s, _info, _bundle, _texts = processed
    csv = tmp_path / "uv.csv"
    t = np.linspace(0.5, 2.0, 50)
    csv.write_text("time,abs\n" + "".join(f"{a},{np.exp(-(a - 1.2) ** 2 / 0.01)}\n" for a in t))
    s2 = Session()
    info = s2.open_run(s.path, uv_csv=str(csv))
    assert any(c["key"] == "uv:UV" and c.get("attached") for c in info["chromatograms"])


def test_plain_makes_json():
    out = plain({1: np.float32(1.5), "a": (np.int64(2), float("nan")), "b": np.arange(3),
                 "c": np.bool_(True), "d": {np.inf}})
    assert out == {"1": 1.5, "a": [2, None], "b": [0, 1, 2], "c": True, "d": [None]}
    _dumps(out)


def test_target_and_match(processed):
    pytest.importorskip("lcmsdeconv.chem.target")
    s, _info, bundle, _texts = processed
    main = bundle["species"][str(bundle["species_order"][0])]
    spec = {"kind": "mass", "mass": main["mass"], "mass_kind": "average", "name": "main"}
    t = s.target(spec)
    assert t["ok"] and t["average_mass"] == pytest.approx(main["mass"])
    m = s.match_target(spec)
    assert m["best"] == main["id"]
    _dumps(t), _dumps(m)


def test_target_library_and_modified_sequence():
    pytest.importorskip("lcmsdeconv.chem.target")
    from lcmsdeconv.web import worker_entry

    lib = Session().target_library()
    assert len(lib["residues"]) == 41 and len(lib["spacers"]) == 4
    assert len(lib["end_groups"]) == 20 and lib["styles"] == []
    assert [c["id"] for c in lib["conjugates"]] == ["galnac", "maleimide"]
    reply = json.loads(json.dumps(worker_entry.dispatch("target_library", {})))
    assert reply == lib
    spec = {"kind": "oligo_sequence", "sequence": "GalNAc dG*dMeC dA",
            "end_groups": {"GalNAc": {"mass": 1631.73}}}
    t = worker_entry.dispatch("target", {"spec": spec})
    assert t["ok"] and t["formula"] is None and t["mono_mass"] is None
    assert t["details"]["end_groups"]["five_prime"]["name"] == "GalNAc"
    _dumps(lib), _dumps(t)


TABLE_S1_TEXT = """Table S1. Model oligonucleotides.
Name Sequence (5'→3') Avg. MW (Da)
FLP GalNAc dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC 6793.98
PO GalNAc dG dMeC dA dT dT dMeC dT dA *dA dT dA dG dMeC dA dG dMeC 6777.92
Switch (dT/dG) GalNAc dT dMeC dA dG dG dMeC dG dA dA dG dA dT dMeC dA dT dMeC 6819.00
NC dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC 5162.25
8-mer oC fA oA *oG *oU *fC *fG *dT 2,601.80
* PO linkage; all other linkages are phosphorothioate (PS).
"""


def test_target_rows_reads_a_pasted_table():
    pytest.importorskip("lcmsdeconv.chem.target")
    from lcmsdeconv.web import worker_entry

    s = Session()
    # as pasted: '*' read as PS (the default), GalNAc undefined
    r = s.target_rows(TABLE_S1_TEXT)
    assert r["ok"] and [x["name"] for x in r["rows"]] == ["FLP", "PO", "Switch (dT/dG)", "NC",
                                                         "8-mer"]
    assert r["convention_hint"]["value"] == "star_po" and r["convention_hint"]["line"] == 8
    assert r["mass_kind_hint"]["value"] == "average"
    assert [x["reason_zh"] for x in r["skipped_lines"]] == ["无法解析", "表头", "表注"]
    assert r["rows"][4]["mass"] == pytest.approx(2601.80)
    flp = r["rows"][0]["result"]["unknown_end"]
    assert flp["text"] == "GalNAc" and flp["where"] == "5'"
    assert r["convention_check"] == {"star_ps": 0, "star_po": 2}  # NC and the 8-mer
    # under the paper's convention the implied conjugate is FLP less NC
    r = s.target_rows(TABLE_S1_TEXT, linkage_convention="star_po")
    assert r["rows"][0]["result"]["unknown_end"]["implied_net"] == pytest.approx(1631.70,
                                                                                abs=0.06)
    assert abs(r["rows"][3]["result"]["delta_da"]) < 0.06
    # with GalNAc defined every row matches; the dispatch reaches the same function
    args = {"text": TABLE_S1_TEXT, "linkage_convention": "star_po",
            "end_groups": {"GalNAc": {"mass": 1631.73}}}
    r = worker_entry.dispatch("target_rows", args)
    assert r["convention_check"] == {"star_ps": 0, "star_po": 5}
    assert all(abs(x["result"]["delta_da"]) < 0.06 for x in r["rows"])
    assert r["rows"][1]["result"]["po_count"] == 1 and r["rows"][1]["spec"]["name"] == "PO"
    assert s.target(r["rows"][1]["spec"])["details"]["reference"]["mass"] == 6777.92
    _dumps(r)


def test_target_rows_tabs_wrapped_rows_and_limits():
    s = Session()
    tab = "Name\tSequence\tMonoisotopic mass\nNC\tdG dMeC dA dT\t1234.5\n"
    r = s.target_rows(tab)
    assert r["mass_kind_hint"]["value"] == "mono" and r["rows"][0]["name"] == "NC"
    assert r["rows"][0]["mass_kind"] == "mono" and r["rows"][0]["sequence"] == "dG dMeC dA dT"
    wrapped = ("NC dG dMeC dA dT dT dMeC dT dA\ndA dT dA dG dMeC dA dG dMeC 5162.25\n"
               "DA-NC dG dT dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC 5163.23")
    r = s.target_rows(wrapped, linkage_convention="star_po")
    assert [x["name"] for x in r["rows"]] == ["NC", "DA-NC"]
    assert r["rows"][0]["result"]["n_residues"] == 16 and r["rows"][0]["line"] == 1
    assert not s.target_rows("no sequence here")["ok"]
    assert "文本过长" in s.target_rows("x" * 200_001)["errors_zh"][0]
    many = s.target_rows("dA dC 600.1\n" * 250)
    assert len(many["rows"]) == 200 and "行数过多" in many["warnings_zh"][0]


FLP_WORDS = "GalNAc dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC".split()


def test_target_rows_as_tables_are_copied():
    s = Session()
    one = lambda r: [(x["name"], x["result"]["n_residues"], x["mass"]) for x in r["rows"]]  # noqa: E731
    # a cell per residue (a table copied from a word processor)
    r = s.target_rows("\t".join(["FLP", *FLP_WORDS, "6793.98"]), linkage_convention="star_po")
    assert one(r) == [("FLP", 16, 6793.98)]
    assert r["rows"][0]["result"]["unknown_end"]["implied_net"] == pytest.approx(1631.70, abs=0.06)
    # a row without a name keeps its leading conjugate in the sequence
    r = s.target_rows(" ".join([*FLP_WORDS, "6793.98"]), linkage_convention="star_po")
    assert r["rows"][0]["name"] is None and r["rows"][0]["sequence"].startswith("GalNAc ")
    assert r["rows"][0]["result"]["unknown_end"]["text"] == "GalNAc"
    # a wrapped row whose next line starts with '*', and a mass on a line of its own
    r = s.target_rows("FLP " + " ".join(FLP_WORDS[:9]) + "\n*" + " ".join(FLP_WORDS[9:])
                      + " 6777.92", linkage_convention="star_po")
    assert one(r) == [("FLP", 16, 6777.92)] and r["rows"][0]["result"]["po_count"] == 1
    assert one(s.target_rows("8-mer oC fA oA *oG *oU\n*fC *fG *dT 2601.80")) == \
        [("8-mer", 8, 2601.80)]
    assert one(s.target_rows("8-mer oC fA oA *oG *oU *fC *fG *dT\n2601.80")) == \
        [("8-mer", 8, 2601.80)]
    # one cell per line (a table copied from a PDF viewer)
    r = s.target_rows("FLP\nGalNAc\ndG\ndMeC\ndA\ndT\n6793.98\nNC\ndG\ndMeC\ndA\n5162.25\n")
    assert one(r) == [("FLP", 4, 6793.98), ("NC", 3, 5162.25)]
    # the footnote as printed, with a superscript mark
    r = s.target_rows("FLP GalNAc dG*dMeC dA dT 6793.98\n¹PO linkage (*)")
    assert r["convention_hint"]["value"] == "star_po"
    # names with numbers, and a name that could be read as letters
    for text, name in (("ASO 1 dG*dA*dC*dT 1300.00", "ASO 1"), ("Oligo 3 dG*dA 600", "Oligo 3"),
                       ("SEQ ID NO: 5 dG*dA 600", "SEQ ID NO: 5")):
        assert s.target_rows(text)["rows"][0]["name"] == name, text
    row = s.target_rows("CT dG dMeC dA dT 1300.0")["rows"][0]
    assert row["name"] == "CT" and "可读作行名" in row["notes_zh"][0]


def test_final_results_and_exports(processed):
    pytest.importorskip("lcmsdeconv.report.final")
    s, _info, bundle, _texts = processed
    sid = str(bundle["species_order"][0])
    review = {"schema": "lcmsdeconv.web.review/1", "run": {"name": bundle["run"]["name"]},
              "decisions": {sid: {"verdict": "confirmed", "charges": {}, "comment": "ok",
                                  "include_in_total": True}}, "notes": [], "sample": None}
    final = s.final_results(review, {})
    _dumps(final)
    assert final["rows"]
    name, mime, data = s.export("final_csv", review, {})
    assert name.endswith(".csv") and data
    name, mime, data = s.export("review_json", review, {})
    assert json.loads(data.decode("utf-8"))["decisions"][sid]["verdict"] == "confirmed"


def test_judgements_reach_species_and_rows(processed):
    pytest.importorskip("lcmsdeconv.judgements")
    pytest.importorskip("lcmsdeconv.i18n.zh")
    _s, _info, bundle, _texts = processed
    assert bundle["judgements_available"] is True
    assert any(sp["judgements"] for sp in bundle["species"].values())
    for r in bundle["rows"]:
        if r["species_id"] is not None and not r["form_row"]:
            sp = bundle["species"][str(r["species_id"])]
            assert r["judgement_codes"] == list(dict.fromkeys(j["code"] for j in sp["judgements"]))
            # each code at the highest level its species' judgements give it (the page's 需关注
            # counts and the reports' needs_attention read the same levels)
            rank = {"info": 0, "warn": 1, "problem": 2}
            want = {}
            for j in sp["judgements"]:
                if j["code"] not in want or rank[j["level"]] > rank[want[j["code"]]]:
                    want[j["code"]] = j["level"]
            assert r["judgement_levels"] == want
            assert list(r["judgement_levels"]) == r["judgement_codes"]
    for sp in bundle["species"].values():
        for j in sp["judgements"]:
            assert j["level"] in ("info", "warn", "problem") and j["text_zh"] and j["code"]
    assert bundle["run_judgements"]


# ------------------------------------------------------------------ polarity of untagged scans
@pytest.fixture(scope="module")
def untagged_file(run_file, tmp_path_factory):
    """The synthetic run written again with no polarity tag on any scan."""
    import dataclasses

    from lcmsdeconv.core.model import Run
    from lcmsdeconv.io.mzml import read_mzml
    from lcmsdeconv.io.mzml_writer import write_mzml

    run = read_mzml(run_file)
    bare = Run([dataclasses.replace(s, polarity_tagged=False) for s in run.spectra],
               dict(run.chromatograms), run.name, run.source, run.meta)
    path = write_mzml(bare, tmp_path_factory.mktemp("untagged") / "run.mzML")
    assert read_mzml(path).polarity_tags()["untagged"] == len(run.spectra)
    return path


def test_untagged_scans_are_shown_with_the_polarity_stated(untagged_file):
    s = Session()
    info = s.open_run(str(untagged_file), assume_polarity="negative")
    keys = [c["key"] for c in info["chromatograms"]]
    assert info["polarities"] == [-1] and info["polarity_stated"] == "negative"
    assert "tic:-1" in keys and "tic:1" not in keys
    assert any("已按所述极性读取" in n for n in info["notes_zh"])
    vs = s.viewstore()
    assert vs["source"] == "opened" and set(vs["pol"].tolist()) == {-1}
    assert [c["key"] for c in vs["chrom"] if c["kind"] in ("tic", "bpc")] == ["tic:-1", "bpc:-1"]
    b = s.process(_yaml(s, "iprp_neg_oligo"))
    assert b["run"]["polarities"] == [-1]
    assert [c["key"] for c in b["chromatograms"]] == [c["key"] for c in vs["chrom"]]
    assert all(sp["polarity"] == -1 for sp in b["species"].values())
    after = s.viewstore()
    assert after["source"] == "processed" and set(after["pol"].tolist()) == {-1}


def test_a_statement_made_at_processing_reaches_the_run_shown(untagged_file):
    s = Session()
    info = s.open_run(str(untagged_file))
    assert info["polarity_stated"] is None
    assert any("未标注极性" in n and "处理前需" in n for n in info["notes_zh"])
    b = s.process(_yaml(s, "iprp_neg_oligo"), overrides={"cli.assume_polarity": "negative"})
    assert b["run"]["polarities"] == [-1] and b["run"]["polarity_stated"] == "negative"
    assert {c["key"] for c in b["run"]["chromatograms"]} >= {"tic:-1", "bpc:-1"}
    assert set(s.viewstore()["pol"].tolist()) == {-1}


def test_a_refused_statement_leaves_the_scans_untagged(untagged_file):
    s = Session()
    info = s.open_run(str(untagged_file), assume_polarity="cycle")  # no tag gives a cycle
    assert info["polarities"] == [1] and info["polarity_stated"] is None
    assert any("不能用于" in n for n in info["notes_zh"])
    with pytest.raises(Exception) as exc:
        s.process(_yaml(s, "iprp_neg_oligo"))
    assert error_info(exc.value)["code"] == "E_POLARITY"


# ------------------------------------------------------------------ a failed open, method texts
def test_a_failed_open_leaves_no_run_to_process(processed, tmp_path):
    s0, _info, _bundle, _texts = processed
    s = Session()
    assert s.open_run(s0.path, aliases="run=Sample A")["name"] == "Sample A"
    bad = tmp_path / "bad.mzML"
    bad.write_text("not a run")
    with pytest.raises(WebError) as exc:
        s.open_run(str(bad))
    assert exc.value.code == "E_READ"
    assert s.run is None and s.aliases is None and s.info is None and s.bundle is None
    for call in (lambda: s.process(_yaml(s)), s.viewstore, lambda: s.export("results_json")):
        with pytest.raises(WebError) as exc:
            call()
        assert exc.value.code == "E_INPUT"


def test_method_names_and_texts_are_checked():
    s = Session()
    for text in ("rplc_pos_protien", "no_such_method", "- a\n- b\n", "42"):
        check = s.method_check(text)
        assert check["ok"] is False and check["errors"][0]["message_zh"], text
    assert "找不到方法" in s.method_check("rplc_pos_protien")["errors"][0]["message_zh"]
    with pytest.raises(WebError) as exc:
        s.settings("rplc_pos_protien")
    assert exc.value.code == "E_METHOD" and "Method not found" in exc.value.message
    assert s.method_check(METHOD)["name"] == METHOD
    assert s.method_check("")["ok"] is True  # no method: the default, as without --method


# ------------------------------------------------------------------ peak tables, judgement codes
def test_peak_table_columns_have_their_own_labels(processed):
    _s, _info, bundle, _texts = processed
    species_area = next(c["zh"] for c in bundle["columns_by_basis"]["base"] if c["key"] == "area")
    for t in bundle["peak_tables"]:
        cols = {c["key"]: c["zh"] for c in t["columns"]}
        assert cols["area"].startswith("峰面积") and cols["area"] != species_area
        assert t["area_unit"] in cols["area"] and cols["id"] == "峰号"


def test_judgement_codes_are_read_on_each_basis(processed):
    from types import SimpleNamespace

    from lcmsdeconv.web.bundle import basis_codes, basis_rows

    s, _info, bundle, _texts = processed
    seen = []

    def species_judgements(species, result):
        seen.append((result.adduct_forms_merged, len(result.impurities)))
        return [] if result.adduct_forms_merged else [{"code": "FORMS_NOT_MERGED"}]

    fake = SimpleNamespace(species_judgements=species_judgements)
    result = s.result
    assert result.adduct_forms_merged is False
    processed_codes = {int(sp.id): ["FORMS_NOT_MERGED"] for sp in result.species}
    # the basis processed: its codes as they are
    assert basis_codes(fake, result, False, basis_rows(result, False), processed_codes) \
        is processed_codes
    rows = basis_rows(result, True)
    merged = basis_codes(fake, result, True, rows, processed_codes)
    assert all(codes == [] for codes in merged.values())
    assert seen and all(m is True and n == len(rows) for m, n in seen)
    assert result.adduct_forms_merged is False  # the result is not changed
    assert bundle["judgements_basis"] == "base"
    for r in bundle["rows_by_basis"]["merged"]:
        assert "FORMS_NOT_MERGED" not in r["judgement_codes"]
        assert set(r["judgement_levels"]) == set(r["judgement_codes"])
    # levels: the processed basis as given; the other read again, with each judgement's level
    from lcmsdeconv.web.bundle import basis_levels, code_levels

    assert code_levels([{"code": "A", "level": "info"}, {"code": "B", "level": "warn"},
                        {"code": "A", "level": "problem"}, {"code": "B", "level": "info"}]) \
        == {"A": "problem", "B": "warn"}
    levels = {int(sp.id): {"FORMS_NOT_MERGED": "info"} for sp in result.species}
    assert basis_levels(fake, result, False, basis_rows(result, False), levels) is levels

    def warned(species, result):
        return [{"code": "ONE", "level": "warn"}, {"code": "ONE", "level": "info"}]

    again = basis_levels(SimpleNamespace(species_judgements=warned), result, True, rows, levels)
    assert all(v == {"ONE": "warn"} for v in again.values())


def test_peak_table_headers_are_the_peak_table_names(processed):
    """The peak tables' Chinese headers come from i18n.zh.column_zh(table="peaks") and are the
    labels the tables had before (峰号, 峰面积 with the unit, the species table's other labels)."""
    from lcmsdeconv.i18n import zh
    from lcmsdeconv.report.html import READING_NAMES
    from lcmsdeconv.tables import PEAK_COLUMNS
    from lcmsdeconv.web.bundle import _columns, peak_column_zh, peak_columns

    _s, _info, bundle, _texts = processed
    for t in bundle["peak_tables"]:
        assert [c["zh"] for c in t["columns"]] == [
            zh.column_zh(c["key"], c["en"], table="peaks", area_unit=t["area_unit"])
            for c in t["columns"]]
    scoped = [("reading_pct", f"% ({name})") for name in READING_NAMES.values()]
    cols = list(PEAK_COLUMNS) + scoped + [("counted", "Counted"), ("note", "Note")]
    for unit in (None, "", "mAU*s", "signal*s"):
        assert peak_columns(cols, unit) == _columns(cols, peak_column_zh(unit))
    assert [c["zh"] for c in peak_columns(PEAK_COLUMNS, "mAU*s")] == [
        "峰号", "保留时间 (min)", "起点 (min)", "终点 (min)", "峰面积 (mAU*s)", "峰高",
        "半峰宽 (min)", "面积 %", "拖尾因子", "基线代码"]
    assert [c["zh"] for c in peak_columns(scoped, None)] == [
        "面积 %（全部峰）", "面积 %（样品峰）", "面积 %（有物种信号的峰）"]
