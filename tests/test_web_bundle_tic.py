"""The TIC with background ions left out, in the browser's result bundle and its report figures.

The run is tests/test_tic_exclude.py's: two synthetic proteins under a constant background of
triethylamine, siloxane and phthalate ions, processed by the browser's session with and without
the suggested entries of those ions in ``regions.tic_exclude``, and with entries of negative ions
only (none of which applies to this positive run).
"""

from __future__ import annotations

import copy
import json

import numpy as np
import pytest

from lcmsdeconv.chrom import tic as T
from lcmsdeconv.web.api import Session
from lcmsdeconv.web.bundle import bundle_chromatograms, leaves_ions_out, tic_exclude_info

from .test_tic_exclude import BACKGROUND, _protein_run, _with_background

METHOD = "rplc_pos_protein"
RUN_KEYS = ["tic:1", "bpc:1", "uv:UV1"]
TRACE_KEYS = {"key", "name", "kind", "unit", "polarity", "t", "y", "n_points"}


@pytest.fixture(scope="module")
def case(tmp_path_factory):
    from lcmsdeconv.io.mzml_writer import write_mzml

    run, _truth = _protein_run()
    bg = _with_background(run, total=0.5 * float(run.tic(1).intensity.max()))
    path = write_mzml(bg, tmp_path_factory.mktemp("bundle_tic") / "bg.mzML")
    entries = [e for a in T.additive_ions() if a["key"] in BACKGROUND for e in a["entries"]]
    s = Session()
    s.open_run(str(path))
    yaml_text = next(m for m in s.methods() if m["name"] == METHOD)["yaml"]
    plain = s.process(yaml_text)
    plain_result = s.result
    empty = s.process(yaml_text, overrides={T.KEY: []})
    # entries of negative ions only, on this positive run: none applies
    negative = [e for a in T.additive_ions() if a["polarity"] == "negative" for e in a["entries"]]
    other = s.process(yaml_text, overrides={T.KEY: negative})
    other_result = s.result
    excluded = s.process(yaml_text, overrides={T.KEY: entries})
    return {"session": s, "entries": entries, "plain": plain, "plain_result": plain_result,
            "empty": empty, "negative": negative, "other": other, "other_result": other_result,
            "excluded": excluded, "result": s.result, "run": s.view_run}


def _without_timings(bundle: dict) -> str:
    b = {k: v for k, v in bundle.items() if k not in ("timings", "cli", "run")}
    files = dict(b["files"])
    res = json.loads(files["results.json"])
    res.pop("timings", None)
    files["results.json"] = res
    b["files"] = files
    return json.dumps(b, sort_keys=True, allow_nan=False, ensure_ascii=False)


# ------------------------------------------------------------------ the bundle
def test_an_empty_list_changes_nothing(case):
    plain, empty = case["plain"], case["empty"]
    for b in (plain, empty):
        assert "tic_exclude" not in b
        assert [c["key"] for c in b["chromatograms"]] == RUN_KEYS
        assert all(set(c) == TRACE_KEYS for c in b["chromatograms"])
    assert tic_exclude_info(case["plain_result"]) is None
    # processed with the list empty, the bundle is the one processed without it
    assert _without_timings(empty) == _without_timings(plain)


def test_the_excluded_tic_follows_the_run_traces(case):
    b, result = case["excluded"], case["result"]
    keys = [c["key"] for c in b["chromatograms"]]
    assert keys == RUN_KEYS + ["tic_excluded:1"]
    ex = b["chromatograms"][-1]
    want = T.excluded_chromatograms(result)[0]
    assert ex["kind"] == "tic" and ex["polarity"] == 1 and ex["unit"] == want["unit"]
    assert ex["name"] == want["name"] == "TIC+ (background left out)"
    assert ex["name_zh"] == want["name_zh"] == "TIC+（已排除背景离子）"
    assert ex["excluded"] is True and ex["n_points"] == len(want["t"])
    res = json.loads(b["files"]["results.json"])
    assert ex["tic_exclude"] == res["tic_exclude"]["polarities"]["+"]
    # the trace the TIC peak table was integrated on
    np.testing.assert_allclose(ex["t"], result.chromatograms["TIC+"].time)
    np.testing.assert_allclose(ex["y"], result.chromatograms["TIC+"].intensity)
    # tic:1 stays the TIC of every ion, as without the list
    tic, tic0 = b["chromatograms"][0], case["plain"]["chromatograms"][0]
    assert tic["key"] == "tic:1" and tic["y"] == tic0["y"]
    assert np.median(ex["y"]) < np.median(tic["y"]) / 10
    # the TIC peak table is the excluded trace's, under the TIC's name
    assert [t["name"] for t in b["peak_tables"] if t["kind"] == "tic"] == ["TIC+"]


def test_the_excluded_tic_is_decimated_alike(case):
    out = bundle_chromatograms(case["result"], case["run"], max_points=50)
    assert [c["key"] for c in out] == RUN_KEYS + ["tic_excluded:1"]
    by = {c["key"]: c for c in out}
    assert len(by["tic_excluded:1"]["t"]) == len(by["tic:1"]["t"]) <= 50
    assert by["tic_excluded:1"]["n_points"] == by["tic:1"]["n_points"] == 240
    # the minimum and maximum of each bin are kept: the peak stays
    assert max(by["tic_excluded:1"]["y"]) == pytest.approx(
        float(case["result"].chromatograms["TIC+"].intensity.max()))


def test_the_bundle_records_the_entries_and_their_windows(case):
    b = case["excluded"]
    res = json.loads(b["files"]["results.json"])["tic_exclude"]
    info = b["tic_exclude"]
    assert info["entries"] == res["entries"] == T.tic_exclude_setting(case["entries"])
    assert set(info["polarities"]) == set(res["polarities"]) == {"+"}
    pos = info["polarities"]["+"]
    assert {k: v for k, v in pos.items() if k != "mz_windows"} == res["polarities"]["+"]
    assert pos["mz_windows"] == T.windows_json(case["entries"], 1)
    assert len(pos["mz_windows"]) == pos["windows"] > 0
    assert all(w["lo"] < w["hi"] for w in pos["mz_windows"])
    json.dumps(b, allow_nan=False)


def test_entries_of_the_other_polarity_add_no_trace(case):
    b, plain, result = case["other"], case["plain"], case["other_result"]
    # the result records the list, with no window on the polarity processed
    assert result.tic_exclude["polarities"] == {"+": {"windows": 0, "removed_share": 0.0}}
    assert [c["key"] for c in T.excluded_chromatograms(result)] == ["tic_excluded:1"]
    # the bundle keeps the record and lists no second TIC, which would be the TIC of every ion
    info = b["tic_exclude"]
    assert info["entries"] == T.tic_exclude_setting(case["negative"])
    assert info["polarities"] == {"+": {"windows": 0, "removed_share": 0.0, "mz_windows": []}}
    assert [c["key"] for c in b["chromatograms"]] == RUN_KEYS
    assert b["chromatograms"] == plain["chromatograms"]
    assert b["peak_tables"] == plain["peak_tables"]
    assert bundle_chromatograms(result, case["run"]) == plain["chromatograms"]


# ------------------------------------------------------------------ figures
def _tic_axis(fig):
    return next(ax for ax in fig.axes if ax.get_ylabel().startswith("TIC"))


def test_the_overview_draws_both_tics_with_a_legend(case):
    from lcmsdeconv.report.figures import overview_figure, overview_traces, render

    b = case["excluded"]
    assert [c["key"] for c in overview_traces(b)] == ["uv:UV1", "tic:1", "bpc:1"]
    fig = overview_figure(b)
    assert len(fig.axes) == 3
    ax = _tic_axis(fig)
    labels = [ln.get_label() for ln in ax.get_lines()]
    assert labels == ["全部离子", "已排除背景离子"]
    leg = ax.get_legend()
    assert leg is not None and [t.get_text() for t in leg.get_texts()] == labels
    share = b["tic_exclude"]["polarities"]["+"]["removed_share"]
    n = b["tic_exclude"]["polarities"]["+"]["windows"]
    assert leg.get_title().get_text() == f"排除 {n} 个 m/z 窗口，去除离子流 {100 * share:.1f} %"
    # the excluded trace is drawn as the bundle holds it
    np.testing.assert_array_equal(ax.get_lines()[1].get_ydata(), b["chromatograms"][-1]["y"])
    assert render(fig, "png").startswith(b"\x89PNG")


def test_the_overview_without_the_list_is_as_before(case):
    from lcmsdeconv.report.figures import overview_figure

    fig = overview_figure(case["plain"])
    for ax in fig.axes:
        assert len(ax.get_lines()) == 1 and ax.get_legend() is None
    assert _tic_axis(fig).get_lines()[0].get_color() == "#1b6ec2"


def test_the_species_figure_draws_both_tics(case):
    from lcmsdeconv.report.figures import species_eic_figure

    b = case["excluded"]
    sid = b["species_order"][0]
    ax = _tic_axis(species_eic_figure(b, sid))
    assert [ln.get_label() for ln in ax.get_lines()][:2] == ["全部离子", "已排除背景离子"]
    assert ax.get_legend() is not None
    plain = case["plain"]
    ax0 = _tic_axis(species_eic_figure(plain, plain["species_order"][0]))
    assert ax0.get_legend() is None
    assert [ln.get_label() for ln in ax0.get_lines()][0].startswith("_")


def test_figures_of_entries_of_the_other_polarity_are_as_without_the_list(case):
    from lcmsdeconv.report.figures import overview_figure, render, species_eic_figure

    other, plain = case["other"], case["plain"]
    assert render(overview_figure(other), "png") == render(overview_figure(plain), "png")
    sid = plain["species_order"][0]
    assert other["species_order"][0] == sid
    assert (render(species_eic_figure(other, sid), "png")
            == render(species_eic_figure(plain, sid), "png"))


def test_a_trace_with_no_window_is_not_drawn(case):
    from lcmsdeconv.report.figures import excluded_tic, overview_figure

    b = copy.deepcopy(case["excluded"])
    ex = b["chromatograms"][-1]
    assert excluded_tic(b, 1) is ex
    ex["tic_exclude"] = {"windows": 0, "removed_share": 0.0}
    assert excluded_tic(b, 1) is None and excluded_tic(b) is None
    ax = _tic_axis(overview_figure(b))
    assert len(ax.get_lines()) == 1 and ax.get_legend() is None
    # a trace that does not say how many windows it has is drawn
    del ex["tic_exclude"]
    assert excluded_tic(b, 1) is ex
    # the bundle lists a polarity's trace by the same rule
    assert not leaves_ions_out({"windows": 0, "removed_share": 0.0})
    assert leaves_ions_out({"windows": 3, "removed_share": 0.0})
    assert leaves_ions_out({}) and leaves_ions_out(None)
