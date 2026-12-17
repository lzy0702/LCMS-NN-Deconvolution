"""regions.window_trace: with an analysis window, regions are found on the whole run's trace
(run, the default) or on the trace cut to the window (window, as before the setting). On a counts
TIC whose slope never settles, one straight baseline runs from the trace's first point to its
last, so where the trace is cut decides the heights beneath it."""

import numpy as np
import pytest

from lcmsdeconv import process as proc
from lcmsdeconv import settings_meta as S
from lcmsdeconv.core.method import WINDOW_TRACES, IntegrationSettings, Method, bundled_methods
from lcmsdeconv.core.model import Chromatogram, Run, Spectrum
from lcmsdeconv.features.regions import find_regions

T = np.arange(0.0, 20.0, 0.01)
#: slope_sensitivity set by hand far below the noise of a 1e6-count trace: the slope never settles
NEVER_SETTLES = IntegrationSettings(peak_width=0.2, slope_sensitivity=1.0)


def _g(t, center, sigma, height):
    return height * np.exp(-0.5 * ((t - center) / sigma) ** 2)


def _counts(seed=2) -> np.ndarray:
    """1e6 counts, two 2e8-count bands at 5 and 15 min, narrow peaks at 9.3 and 10 min between
    them, white noise of 2e4 counts (test_tic_chord's trace)."""
    rng = np.random.default_rng(seed)
    return (1.0e6 + _g(T, 5.0, 1.0, 2.0e8) + _g(T, 15.0, 1.0, 2.0e8) + _g(T, 10.0, 0.06, 4.0e6)
            + _g(T, 9.3, 0.06, 1.5e6) + rng.normal(0.0, 2.0e4, T.size))


def _run(background: float = 0.0) -> Run:
    """The trace as the ion current of a run: two channels sharing it, and with ``background``
    a third, drifting ion at m/z 300 that a TIC exclusion window can leave out."""
    drift = background * (1.0 + 0.5 * np.sin(T / 3.0))
    spectra = []
    for t, y, b in zip(T, _counts(), drift):
        mz, inten = [500.0, 600.0], [0.5 * y, 0.5 * y]
        if background:
            mz, inten = [300.0] + mz, [b] + inten
        spectra.append(Spectrum(np.array(mz), np.array(inten), float(t), polarity=-1))
    return Run(spectra)


def _spans(regions):
    return [(round(r.start, 3), round(r.end, 3), r.found_by, len(r.frames)) for r in regions]


def _holding(regions, rt):
    return [r for r in regions if r.start <= rt <= r.end]


# ------------------------------------------------------------------------------ the setting
def test_run_is_the_default_left_out_of_a_written_method_and_offered_in_the_settings():
    assert WINDOW_TRACES == ("run", "window")
    m = Method.from_dict({"lcmsdeconv_version": "0.1.3"})
    assert m.regions.window_trace == "run"
    assert "window_trace" not in m.to_dict()["regions"]
    for name in bundled_methods():
        method = Method.load(name)
        assert method.regions.window_trace == "run"
        assert "window_trace" not in method.to_dict()["regions"]
    row = {r["key"]: r for r in S.rows(m)}["regions.window_trace"]
    assert (row["value"], row["default"]) == ("run", "run")
    assert [c["value"] for c in row["choices"]] == ["run", "window"]
    # "window" is written and read back; "run" is left out again
    d = S.apply_overrides(m, {"regions.window_trace": "window"})
    assert d["regions"]["window_trace"] == "window"
    back = Method.from_dict(d)
    assert back.regions.window_trace == "window"
    assert Method.from_dict(back.to_dict()).to_yaml() == back.to_yaml()
    assert "window_trace" not in S.apply_overrides(d, {"regions.window_trace": "run"})["regions"]


def test_a_value_that_is_neither_is_refused():
    with pytest.raises(ValueError, match="regions.window_trace must be one of run, window"):
        Method.from_dict({"lcmsdeconv_version": "0.1.3", "regions": {"window_trace": "all"}})
    with pytest.raises(S.SettingsError):
        S.apply_overrides(Method(), {"regions.window_trace": "all"})
    m = Method.from_dict({"lcmsdeconv_version": "0.1.3", "regions": {"window_trace": "Window"}})
    assert m.regions.window_trace == "window"
    # a file written before 0.1.3 is not checked; processing reads an unknown value as run
    old = Method.from_dict({"regions": {"window_trace": "all"}})
    assert proc.window_trace_setting(old) == "run"


# ------------------------------------------------------------------------- the region finder
def test_cut_to_the_window_the_chord_drops_every_peak_and_the_whole_run_finds_them():
    run = _run()
    whole = find_regions(run, "tic", -1, integration=NEVER_SETTLES)
    assert len(_holding(whole, 10.0)) == 1
    view = run.windowed(7.0, 13.0)
    # cut to the window, the chord from 7 to 13 min lies above both narrow peaks: no trace peak
    # is left and the window falls back to fixed regions
    cut = find_regions(view, "tic", -1, integration=NEVER_SETTLES)
    assert cut and all(r.found_by == "fixed" for r in cut)
    # read on the whole run's trace, the peak at 10 min has the region it has without a window
    found = find_regions(view, "tic", -1, integration=NEVER_SETTLES, trace_run=run)
    assert all(r.found_by == "trace" for r in found)
    assert _spans(_holding(found, 10.0)) == _spans(_holding(whole, 10.0))
    # and the 9.3-min peak passes the window's own relative floors (the whole run's total area,
    # held by the two large bands, leaves it out there)
    assert len(_holding(found, 9.3)) == 1 and not _holding(whole, 9.3)


def test_read_on_the_whole_run_the_regions_do_not_depend_on_where_the_window_ends():
    run = _run()
    found = [_spans(find_regions(run.windowed(a, b), "tic", -1, integration=NEVER_SETTLES,
                                 trace_run=run))
             for a, b in ((7.0, 13.0), (8.0, 12.2), (6.0, 14.0))]
    assert found[0] and found[0] == found[1] == found[2]
    # cut to the window, they do
    cut = [_spans(find_regions(run.windowed(a, b), "tic", -1, integration=NEVER_SETTLES))
           for a, b in ((7.0, 13.0), (8.0, 12.2))]
    assert cut[0] != cut[1]


def test_without_a_window_the_whole_run_as_trace_run_changes_nothing():
    run = _run()
    assert (_spans(find_regions(run, "tic", -1, integration=NEVER_SETTLES, trace_run=run))
            == _spans(find_regions(run, "tic", -1, integration=NEVER_SETTLES)))


def test_the_whole_run_trace_leaves_out_the_excluded_ions_too():
    plain, noisy = _run(), _run(background=3.0e7)
    windows = [(299.5, 300.5)]
    expected = _spans(find_regions(plain.windowed(7.0, 13.0), "tic", -1,
                                   integration=NEVER_SETTLES, trace_run=plain))
    got = _spans(find_regions(noisy.windowed(7.0, 13.0), "tic", -1, integration=NEVER_SETTLES,
                              tic_exclude=windows, trace_run=noisy))
    assert got == expected


def test_a_uv_source_reads_the_whole_run_s_uv():
    run = _run()
    run.chromatograms["UV 260"] = Chromatogram(T, _counts(seed=5) / 1.0e4, "UV 260", "uv")
    settings = IntegrationSettings(peak_width=0.2, slope_sensitivity=1.0e-4)
    whole = find_regions(run, "uv", -1, integration=settings)
    view = run.windowed(7.0, 13.0)
    found = find_regions(view, "uv", -1, integration=settings, trace_run=run)
    assert _holding(whole, 10.0)
    assert _spans(_holding(found, 10.0)) == _spans(_holding(whole, 10.0))


# ---------------------------------------------------------------------------- processing
@pytest.mark.parametrize("setting,window,whole_trace", [
    ("run", [7.0, 13.0], True), ("window", [7.0, 13.0], False),
    ("run", None, False), ("window", None, False)])
def test_processing_passes_the_whole_run_only_with_a_window_and_run(monkeypatch, setting, window,
                                                                    whole_trace):
    seen = []

    def spy(view, *args, trace_run=None, **kw):
        seen.append((view, trace_run))
        return []

    monkeypatch.setattr(proc, "find_regions", spy)
    run = _run()
    method = Method.load("orbitrap_iprp_neg_oligo")
    method.regions.rt_window = window
    method.regions.window_trace = setting
    result = proc.process_run(run, method, model_path="comb")
    assert seen
    for view, trace_run in seen:
        assert (trace_run is run) == whole_trace
        assert trace_run is None or view is not run
    # results.json names the setting where a window is set; without one the block is as before
    settings = result.summary()["software"]["settings"]
    assert settings.get("window_trace") == (setting if window else None)
