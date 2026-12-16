"""``integration.<signal>.baseline_penetration``: a drop-line cluster's straight baseline
("keep", the default) or one redrawn through the valleys it cuts through ("redraw").

Synthetic traces only. The counts trace is a TIC-like trace of 1e8 counts with white noise of
2e4 counts, two broad bands at 5 and 15 min and two narrow peaks between them (9.3 and 10 min)
on the bands' flanks; a slope threshold of 1 count/min (set by hand, as on a real TIC whose
method held a UV-sized value) never settles there, so a window around the narrow peaks is one
valley-linked cluster whose chord runs above the 10-min peak."""

import dataclasses

import numpy as np
import pytest

from lcmsdeconv.chrom import integrate as integ
from lcmsdeconv.chrom.events import build_schedule
from lcmsdeconv.chrom.integrate import integrate_chromatogram
from lcmsdeconv.core.method import INTEGRATION_CHOICES, IntegrationSettings, Method, bundled_methods
from lcmsdeconv.core.model import Chromatogram, Run, Spectrum
from lcmsdeconv.features.regions import find_regions

T = np.arange(0.0, 20.0, 0.01)
RIDER_AREA = 4.0e6 * 0.06 * np.sqrt(2 * np.pi) * 60.0  # the 10-min peak, counts*s


def _g(t, center, sigma, height):
    return height * np.exp(-0.5 * ((t - center) / sigma) ** 2)


def _counts_trace(seed=2) -> Chromatogram:
    rng = np.random.default_rng(seed)
    y = (1.0e6 + _g(T, 5.0, 1.0, 2.0e8) + _g(T, 15.0, 1.0, 2.0e8) + _g(T, 10.0, 0.06, 4.0e6)
         + _g(T, 9.3, 0.06, 1.5e6) + rng.normal(0.0, 2.0e4, T.size))
    return Chromatogram(T, y, "TIC", "tic")


def _settings(mode, **kw) -> IntegrationSettings:
    return IntegrationSettings(peak_width=0.2, slope_sensitivity=1.0, baseline_penetration=mode,
                               **kw)


def _at(peaks, rt, tol=0.05):
    return [p for p in peaks if abs(p.rt - rt) < tol]


def _rows(table):
    return [dataclasses.asdict(p) for p in table.peaks]


def _prominence(chrom, p) -> float:
    """A peak's highest point above the straight line between the trace at its start and end."""
    m = (chrom.time >= p.start - 1e-9) & (chrom.time <= p.end + 1e-9)
    tt, yy = chrom.time[m], chrom.intensity[m]
    return float(np.max(yy - (yy[0] + (yy[-1] - yy[0]) * (tt - tt[0]) / (tt[-1] - tt[0]))))


# ------------------------------------------------------------------------------- the setting
def test_the_setting_is_keep_in_every_bundled_method_and_round_trips():
    assert INTEGRATION_CHOICES["baseline_penetration"] == ("keep", "redraw")
    assert IntegrationSettings().baseline_penetration == "keep"
    for name in bundled_methods():
        m = Method.load(name)
        for signal in m.integration:
            assert m.integration_for(signal).baseline_penetration == "keep", (name, signal)
    d = Method.load("rplc_pos_protein").to_dict()
    d["integration"]["tic"]["baseline_penetration"] = "redraw"
    m = Method.from_dict(d)
    assert m.integration_for("tic").baseline_penetration == "redraw"
    assert Method.from_dict(m.to_dict()).integration_for("tic").baseline_penetration == "redraw"
    d["integration"]["tic"].pop("baseline_penetration")  # a file without the key reads keep
    assert Method.from_dict(d).integration_for("tic").baseline_penetration == "keep"


def test_keep_is_left_out_of_a_written_method_and_the_settings_still_offer_it():
    """At "keep" a method is written as before the setting existed (the native outputs'
    record holds every bundled method's YAML); "redraw" is written, and the settings rows the
    browser edits list the key on every signal either way."""
    from lcmsdeconv import settings_meta as sm

    for name in bundled_methods():
        assert "baseline_penetration" not in Method.load(name).to_yaml(), name
    assert "baseline_penetration" not in Method().to_yaml()
    m = Method.load("orbitrap_iprp_neg_oligo")
    rows = {r["key"]: r for r in sm.rows(m)}
    for signal in m.to_dict()["integration"]:
        assert rows[f"integration.{signal}.baseline_penetration"]["value"] == "keep", signal
    d = sm.apply_overrides(m, {"integration.tic.baseline_penetration": "redraw"})
    assert d["integration"]["tic"]["baseline_penetration"] == "redraw"
    m2 = Method.from_dict(d)
    assert "baseline_penetration: redraw" in m2.to_yaml()
    assert {r["key"]: r for r in sm.rows(m2)}["integration.tic.baseline_penetration"][
        "value"] == "redraw"
    back = sm.apply_overrides(m2, {"integration.tic.baseline_penetration": "keep"})
    assert "baseline_penetration" not in back["integration"]["tic"]
    assert Method.from_dict(back).to_yaml() == m.to_yaml()


# ------------------------------------------------------------------ the chord drop and its fix
def test_keep_drops_the_peak_under_the_chord_and_redraw_keeps_it_whatever_the_window():
    chrom = _counts_trace()
    wide, narrow = chrom.sliced(7.0, 13.0), chrom.sliced(8.0, 12.2)
    # keep: the 10-min peak lies under the chord of the 7-13 min window and is dropped (its
    # height is negative); in the narrower window it is kept with an area the window decides
    assert not _at(integrate_chromatogram(wide, _settings("keep")).peaks, 10.0)
    under = _at(integrate_chromatogram(wide, _settings("keep", height_reject=-1e30)).peaks, 10.0)
    assert len(under) == 1 and under[0].height < 0
    part = _at(integrate_chromatogram(narrow, _settings("keep")).peaks, 10.0)
    assert len(part) == 1 and part[0].area < 0.6 * RIDER_AREA
    # redraw: both narrow peaks in both windows, positive heights, the same areas
    found = []
    for chrom_w in (wide, narrow):
        peaks = integrate_chromatogram(chrom_w, _settings("redraw")).peaks
        assert [round(p.rt, 1) for p in peaks] == [9.3, 10.0]
        assert all(p.height > 0 for p in peaks)
        found.append(peaks)
    for a, b in zip(*found):
        assert a.area == pytest.approx(b.area, rel=1e-3)
    assert found[0][1].area == pytest.approx(RIDER_AREA, rel=0.03)


def test_redraw_reports_no_noise_piece_of_the_cluster():
    """The window's noise-only stretches (7-9 and 10.3-13 min) are cut into many pieces by the
    never-settling slope; with the chord those lie under it (negative heights), with the redrawn
    baseline none is reported, and every reported piece stands at least PIECE_PROMINENCE_SNR
    times the point noise above its own valley-to-valley line."""
    chrom = _counts_trace().sliced(7.0, 13.0)
    noise = integ._trace_noise(chrom.intensity)
    kept = integrate_chromatogram(chrom, _settings("keep", height_reject=-1e30)).peaks
    assert len(kept) > 10 and sum(p.height < 0 for p in kept) > 10
    peaks = integrate_chromatogram(chrom, _settings("redraw", height_reject=-1e30)).peaks
    assert [round(p.rt, 1) for p in peaks] == [9.3, 10.0]
    assert all(_prominence(chrom, p) >= integ.PIECE_PROMINENCE_SNR * noise for p in peaks)


def test_keep_is_the_default_and_redraw_leaves_settling_traces_alone():
    """keep is the default bit for bit; redraw changes nothing where no cluster's chord drops
    a piece: the counts trace with the automatic slope threshold (which settles between peaks),
    the whole counts trace with the hand-set threshold (its clusters close on the flat ends)."""
    chrom = _counts_trace()
    for w in ((7.0, 13.0), (9.0, 11.5)):
        part = chrom.sliced(*w)
        auto = IntegrationSettings(peak_width=0.2, slope_sensitivity=0.0)
        assert integrate_chromatogram(part, auto).peaks
        assert _rows(integrate_chromatogram(part, auto)) == _rows(integrate_chromatogram(
            part, dataclasses.replace(auto, baseline_penetration="keep")))
        assert _rows(integrate_chromatogram(part, auto)) == _rows(integrate_chromatogram(
            part, dataclasses.replace(auto, baseline_penetration="redraw")))
    assert _rows(integrate_chromatogram(chrom, _settings("keep"))) == _rows(
        integrate_chromatogram(chrom, _settings("redraw")))
    assert _rows(integrate_chromatogram(chrom.sliced(7.0, 13.0), IntegrationSettings(
        peak_width=0.2, slope_sensitivity=1.0))) == _rows(integrate_chromatogram(
            chrom.sliced(7.0, 13.0), _settings("keep")))


def test_redraw_leaves_a_uv_trace_alone():
    """A UV trace (AU, 20 points per second) integrated as the UV block reads it: a drop-line
    pair, a shoulder and a lone peak on a drifting baseline give the same table either way."""
    dt = 0.05 / 60.0
    t = np.arange(10.0, 16.0, dt)
    rng = np.random.default_rng(0)
    y = (0.03 + 0.002 * (t - 10.0) + np.convolve(rng.normal(0, 3e-5, t.size), np.ones(9) / 9,
                                                 mode="same")
         + _g(t, 11.0, 0.042, 0.05) + _g(t, 11.2, 0.042, 0.03) + _g(t, 12.5, 0.042, 0.08)
         + _g(t, 12.62, 0.042, 0.015) + _g(t, 14.5, 0.042, 0.002))
    chrom = Chromatogram(t, y, "UV 260", "uv", "AU")
    for kw in ({"peak_end": "settled", "shoulders": "drop", "height_snr_reject": 10.0}, {}):
        uv = IntegrationSettings(peak_width=0.1, slope_sensitivity=0.0, slope_noise="blocks", **kw)
        keep = integrate_chromatogram(chrom, uv)
        assert len(keep.peaks) >= 3
        assert _rows(keep) == _rows(integrate_chromatogram(
            chrom, dataclasses.replace(uv, baseline_penetration="redraw")))


# ---------------------------------------------------------------- shoulders and baseline codes
def _pieces():
    """A hand-made cluster of five pieces (indices on a 0.01-min grid over 10 min): a falling
    tail (1-3 min), a real peak at 3.4 min cut at a shoulder drop at 3.8 min from its shoulder at
    3.9 min, a noise wiggle (4.5-5.2 min) and the rising front of a tall peak (5.2-7 min). The
    chord from 1 to 7 min runs far above all but the front."""
    t = np.arange(0.0, 10.0, 0.01)
    y = np.random.default_rng(0).normal(0.0, 0.01, t.size)
    y[:301] += 1000.0 * np.exp(-t[:301] / 0.4)
    y += 1000.0 * np.exp(-0.5 * ((t - 7.0) / 0.6) ** 2) * (t <= 7.0)
    y += _g(t, 3.4, 0.15, 50.0) + _g(t, 3.9, 0.1, 12.0)
    y[450:521] = 0.003 * np.sin(np.pi * np.arange(71) / 70.0)
    starts, ends = [100, 300, 380, 450, 520], [300, 380, 450, 520, 700]
    apexes = [100, 340, 390, 485, 700]
    valleys = [(False, True), (True, True), (True, True), (True, True), (True, False)]
    marks = [("B", "V"), ("V", "S"), ("S", "V"), ("V", "V"), ("V", "B")]
    hints = [None, None, 390, None, None]
    return t, y, starts, apexes, ends, valleys, marks, hints


def test_a_shoulder_drop_above_the_redrawn_line_is_no_baseline_point_and_p_marks_the_valleys():
    t, y, starts, apexes, ends, valleys, marks, hints = _pieces()
    noise = integ._redraw_noise(t, y, 0.2)
    redraw = _settings("redraw")
    sched = build_schedule(t, redraw)
    plan = integ._redrawn_cluster(t, y, y, starts, ends, range(5), marks, sched, noise)
    assert plan is not None
    units, base_from, base_to, starts_at, ends_at = plan
    # the valleys at 3, 4.5 and 5.2 min become baseline points; the shoulder drop (3.8 min)
    # lies above the line from 3 to 4.5 min, so the peak and its shoulder share that line
    assert list(base_from) == [100, 300, 300, 450, 520]
    assert list(base_to) == [300, 450, 450, 520, 700]
    assert list(starts_at) == [False, True, False, True, True]
    assert list(ends_at) == [True, False, True, True, False]
    # the tail (0) and the wiggle (3) are left out
    assert units == [(1, 1), (2, 2), (4, 4)]

    peaks = integ._build_peaks(t, y, y, starts, apexes, ends, valleys, sched, redraw, marks,
                               hints)
    # the tail and the wiggle are not reported; the shoulder piece is, with the shoulder flag
    assert [(round(p.start, 2), round(p.end, 2)) for p in peaks] == [
        (3.0, 3.8), (3.8, 4.5), (5.2, 7.0)]
    main, shoulder, front = peaks
    assert main.code == "PS" and shoulder.code == "SP" and front.code[0] == "P"
    assert shoulder.flags == ["shoulder"] and shoulder.rt == pytest.approx(3.9)
    assert main.baseline_end == pytest.approx(shoulder.baseline_start)
    assert main.height == pytest.approx(50.0, rel=0.05) and shoulder.height > 5.0

    keep = _settings("keep")
    old = integ._build_peaks(t, y, y, starts, apexes, ends, valleys, build_schedule(t, keep),
                             keep, marks, hints)
    assert len(old) == 5 and old[1].height < 0 and old[2].height < 0


def test_a_shoulder_drop_the_line_passes_far_above_becomes_a_baseline_point():
    """Shoulder drops are not exempt: where the line drawn so far passes far above one (the
    hand-set slope cuts noise flanks into shoulder pieces), it is a baseline point like a
    valley."""
    t, y, starts, apexes, ends, valleys, marks, hints = _pieces()
    marks = [("B", "V"), ("V", "S"), ("S", "V"), ("V", "S"), ("S", "B")]  # 5.2 min a shoulder
    noise = integ._redraw_noise(t, y, 0.2)
    sched = build_schedule(t, _settings("redraw"))
    units, base_from, base_to, starts_at, ends_at = integ._redrawn_cluster(
        t, y, y, starts, ends, range(5), marks, sched, noise)
    assert starts_at[4] and list(base_from)[4] == 520


def test_valley_to_valley_and_single_peaks_are_left_to_their_own_rules():
    t, y, starts, apexes, ends, valleys, marks, hints = _pieces()
    for kw in ({"baseline_all_valleys": True}, {}):
        rows = []
        for mode in ("keep", "redraw"):
            s = _settings(mode, **kw)
            sched = build_schedule(t, s)
            if kw:
                rows.append(integ._build_peaks(t, y, y, starts, apexes, ends, valleys, sched, s,
                                               marks, hints))
            else:  # one piece alone: no cluster to redraw
                rows.append(integ._build_peaks(t, y, y, starts[1:2], apexes[1:2], ends[1:2],
                                               [(False, False)], sched, s))
        assert [dataclasses.asdict(p) for p in rows[0]] == [dataclasses.asdict(p) for p in rows[1]]


# ------------------------------------------------------------------ regions from the ion current
def _run() -> Run:
    """The flat, noisy ion current of test_mass_trace_regions: a background ion carrying the
    noise, a main species at 3 min and a weak one at 7 min in a third channel."""
    mz = np.array([500.3, 700.3, 900.3])
    t = np.arange(0.0, 10.0, 0.02)
    rng = np.random.default_rng(0)
    back = 2.0e5 + rng.normal(0.0, 2.0e3, t.size)
    main = 5.0e5 * np.exp(-0.5 * ((t - 3.0) / 0.06) ** 2)
    small = np.clip(rng.normal(0.0, 4.0, t.size), 0.0, None)
    small = small + 1.5e3 * np.exp(-0.5 * ((t - 7.0) / 0.06) ** 2)
    return Run([Spectrum(mz, np.array([b, m, s]), float(rt), polarity=-1)
                for rt, b, m, s in zip(t, back, main, small)])


@pytest.mark.parametrize("mass_traces", [False, True])
def test_regions_of_a_flat_noisy_ion_current_are_the_same_either_way(mass_traces):
    run = _run()
    found = []
    for mode in ("keep", "redraw"):
        regions = find_regions(run, "tic", -1, integration=IntegrationSettings(
            peak_width=0.2, baseline_penetration=mode), min_snr=3.0, min_rel_height=0.001,
            mass_traces=mass_traces)
        found.append([(r.start, r.end, r.found_by, len(r.frames)) for r in regions])
    assert found[0] and found[0] == found[1]


# ------------------------------------------------------- traces a gated window starts on a tail
TAIL = np.where(T > 2, 2e8 * np.exp(-(T - 2)), 2e8 * np.exp(-0.5 * ((T - 2) / 0.3) ** 2))


def _on_tail(extra, seed, noise=None) -> Chromatogram:
    """1e6 counts plus a 2e8-count band's exponential tail from 2 min plus ``extra``, with white
    noise of 2e4 counts (or ``noise``); a window from 3 min starts on the tail, so the hand-set
    slope threshold never settles and the window is one gated cluster."""
    rng = np.random.default_rng(seed)
    y = 1e6 + TAIL + extra + (rng.normal(0.0, 2.0e4, T.size) if noise is None else noise)
    return Chromatogram(T, y, "TIC", "tic")


def _area(peaks, lo, hi):
    return sum(p.area for p in peaks if lo <= p.rt <= hi)


@pytest.mark.parametrize("sigma, height", [(0.2, 6.0e5), (0.4, 4.0e5)])
def test_a_band_noise_cuts_near_its_apex_is_still_reported_with_its_area(sigma, height):
    """A low band (20 to 30 times the noise) that the hand-set slope cuts at noise valleys near
    its apex: a half that does not stand on its own is merged with its neighbour, a half that
    does keeps its drop line, and the band is reported with its area whatever the window
    start (judged piece by piece, the halves were left out in a window from 3 min)."""
    true = height * sigma * np.sqrt(2 * np.pi) * 60.0
    for seed in (5, 6, 7):
        chrom = _on_tail(_g(T, 12.0, sigma, height), seed=seed)
        for w0 in (3.0, 9.0):
            peaks = integrate_chromatogram(chrom.sliced(w0, 18.0), _settings("redraw")).peaks
            near = [p for p in peaks if 12.0 - 3 * sigma <= p.rt <= 12.0 + 3 * sigma]
            assert 1 <= len(near) <= 2, (seed, w0, [(p.rt, p.start, p.end) for p in near])
            assert sum(p.area for p in near) == pytest.approx(true, rel=0.15), (seed, w0)


def test_a_flat_topped_band_keeps_its_top():
    """A band clipped at 5e7 counts (a saturated detector, 1.2-min flat top with noise): the
    noise valleys on the top are merged and the whole band is reported."""
    band = np.minimum(_g(T, 12.0, 0.6, 2.5e8), 5.0e7)
    true = float(np.sum((band[1:] + band[:-1]) / 2 * np.diff(T))) * 60.0
    chrom = _on_tail(band, seed=1)
    for w0 in (3.0, 9.0):
        peaks = integrate_chromatogram(chrom.sliced(w0, 18.0), _settings("redraw")).peaks
        on_band = [p for p in peaks if 10.5 <= p.rt <= 13.5]
        assert 1 <= len(on_band) <= 2
        assert _area(peaks, 10.5, 13.5) == pytest.approx(true, rel=0.03)
        assert min(p.start for p in on_band) < 10.0 and max(p.end for p in on_band) > 14.0


@pytest.mark.parametrize("depth", [25, 100, 400])
def test_a_dip_between_peaks_is_no_baseline_point(depth):
    """An ion-suppression dip (negative peak) between two real peaks is the deepest point under
    the chord, but the baseline is not drawn into it: the neighbours keep their areas and the
    dip's walls are not reported."""
    p_and_q = _g(T, 12.0, 0.08, 2.0e6) + _g(T, 13.5, 0.08, 2.0e6)
    true = 2.0e6 * 0.08 * np.sqrt(2 * np.pi) * 60.0
    chrom = _on_tail(p_and_q - _g(T, 12.6, 0.05, depth * 2.0e4), seed=3)
    peaks = integrate_chromatogram(chrom.sliced(9.0, 18.0), _settings("redraw")).peaks
    assert [round(p.rt, 1) for p in peaks] == [12.0, 13.5]
    for p in peaks:
        assert p.area == pytest.approx(true, rel=0.06)


def test_the_redraw_noise_reads_correlated_noise_and_ignores_slopes():
    """The redraw noise (a Savitzky-Golay residual over one peak width) reads white noise, reads
    most of a noise correlated over a few scans (the first differences read half of it) and is
    not raised by steep slopes."""
    rng = np.random.default_rng(6)
    c = np.convolve(rng.normal(0.0, 1.0, T.size + 5), np.ones(5) / 5, mode="valid")[:T.size]
    y = 1.0e6 + c / c.std() * 2.0e4  # white noise averaged over 5 scans, SD 2e4
    assert integ._trace_noise(y) < 0.5 * 2.0e4
    assert integ._redraw_noise(T, y, 0.2) > max(0.65 * 2.0e4, 1.5 * integ._trace_noise(y))
    white = 1.0e6 + np.random.default_rng(7).normal(0.0, 2.0e4, T.size)
    assert integ._redraw_noise(T, white, 0.2) == pytest.approx(2.0e4, rel=0.1)
    t, y, *_ = _pieces()  # steep exponential flanks, white noise 0.01
    assert integ._trace_noise(y) > 5 * 0.01
    assert integ._redraw_noise(t, y, 0.2) == pytest.approx(0.01, rel=0.3)


def test_a_trace_that_is_mostly_zero_reads_a_noise_and_no_noise_means_no_redraw():
    """A trace that is exactly zero between its bands (a mass trace, a deconvolved EIC): the
    first differences read 0, the redraw noise reads the bands' noise; and a cluster is never
    redrawn without a noise to scale by."""
    t = np.arange(0.0, 20.0, 0.02)
    rng = np.random.default_rng(4)
    band = _g(t, 6.0, 0.5, 1.0e7)
    y = np.clip(band + rng.normal(0.0, 1.0, t.size) * np.sqrt(band * 2e2), 0.0, None)
    y[band < 1e3] = 0.0
    assert integ._trace_noise(y) == 0.0
    assert integ._redraw_noise(t, y, 0.2) > 0.0
    t, y, starts, apexes, ends, valleys, marks, hints = _pieces()
    sched = build_schedule(t, _settings("redraw"))
    assert integ._redrawn_cluster(t, y, y, starts, ends, range(5), marks, sched, 0.0) is None
    assert integ._redrawn_cluster(t, y, y, starts, ends, range(5), marks, sched,
                                  float("nan")) is None


def test_shoulder_cut_noise_is_judged_with_its_group():
    """With shoulders: drop the hand-set threshold cuts noise flanks at shoulder drops too; those
    pieces are judged with their valley-bounded group, so redraw reports the two narrow peaks
    only (keep, with its chord, drops them)."""
    chrom = _counts_trace().sliced(7.0, 13.0)
    s = _settings("redraw", shoulders="drop")
    peaks = integrate_chromatogram(chrom, s).peaks
    assert [round(p.rt, 1) for p in peaks] == [9.3, 10.0]
    assert all(p.height > 0 for p in peaks)


def test_a_nan_in_the_window_does_not_turn_redraw_off():
    chrom = _counts_trace().sliced(7.0, 13.0)
    for at in (7.05, 12.9):
        y = chrom.intensity.copy()
        y[int(np.argmin(np.abs(chrom.time - at)))] = np.nan
        peaks = integrate_chromatogram(Chromatogram(chrom.time, y, "TIC", "tic"),
                                       _settings("redraw")).peaks
        assert [round(p.rt, 1) for p in peaks] == [9.3, 10.0]


def test_tail_skim_pairs_only_touching_peaks():
    """The guard leaves the noise between a tall peak and a rider out of the report; the rider
    then does not touch the tall peak and is not skimmed off its tail."""
    chrom = _on_tail(_g(T, 10.0, 0.1, 4.0e7) + _g(T, 11.0, 0.06, 6.0e5), seed=0)
    s = _settings("redraw", tail_skim_height_ratio=5.0, skim_valley_ratio=0.0)
    peaks = integrate_chromatogram(chrom.sliced(3.0, 18.0), s).peaks
    parent, rider = _at(peaks, 10.0)[0], _at(peaks, 11.0)[0]
    assert parent.end < rider.start
    assert parent.code[1] != "T" and not any("skim" in f for f in rider.flags)
