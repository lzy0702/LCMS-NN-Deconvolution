"""lcmsdeconv.views: the data the browser front end draws (traces, windows, spectra)."""

from __future__ import annotations

import time
from types import SimpleNamespace

import numpy as np
import pytest

from lcmsdeconv import views
from lcmsdeconv.core.model import Run, Species, Spectrum


@pytest.fixture(scope="module")
def processed():
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.process import process_run
    from lcmsdeconv.synth.chromatography import generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    cfg = SynthConfig(classes=[ClassConfig("peptide", (8000.0, 150000.0))], mode="rplc",
                      polarity=1)
    run, _truth = generate_run(cfg, np.random.default_rng(3), n_peaks=2, rt_range=(0.5, 2.0),
                               scan_rate_hz=1.0)
    result = process_run(run, Method.load("rplc_pos_protein"))
    return run, result


def test_decimate_keeps_extremes_and_limits():
    rng = np.random.default_rng(0)
    x = np.arange(10007, dtype=float)
    y = rng.random(10007)
    y[1234], y[8000] = 5.0, -3.0
    xs, ys = views.decimate(x, y, 2000)
    assert len(xs) == len(ys) <= 2000
    assert np.all(np.diff(xs) > 0)
    assert 1234.0 in xs and 8000.0 in xs and ys.max() == 5.0 and ys.min() == -3.0
    xs, ys = views.decimate(x[:50], y[:50], 2000)
    np.testing.assert_array_equal(ys, y[:50])
    xs, ys = views.decimate(x, np.full(x.size, np.nan), 100)  # not finite: no failure
    assert len(xs) <= 100


def test_state_window_is_the_isotope_tests_window():
    from lcmsdeconv.chem.adducts import mz_from_mass
    from lcmsdeconv.features.charge_check import _half_window

    for mass, z, pol in ((12000.0, 12, 1), (7000.5, 5, -1), (2500.0, 2, 1)):
        c, lo, hi = views.state_window(mass, z, pol)
        assert c == pytest.approx(mz_from_mass(mass, z, pol), abs=1e-9)
        assert hi - c == pytest.approx(_half_window(mass) / z)
        assert c - lo == pytest.approx(_half_window(mass) / z)


def test_window_traces_sum_as_run_eic(processed):
    run, _result = processed
    rts = run.rts
    windows = [(1, rts[0], rts[-1], 900.0, 905.0), (1, rts[10], rts[30], 1200.0, 1250.0),
               (-1, rts[0], rts[-1], 900.0, 905.0)]
    out = views.window_traces(run.spectra, windows)
    eic = run.eic(900.0, 905.0, 1)
    np.testing.assert_allclose(out[0][1], eic.intensity, rtol=1e-9, atol=1e-6)
    np.testing.assert_array_equal(out[0][0], eic.time)
    eic = run.eic(1200.0, 1250.0, 1)
    m = (eic.time >= rts[10]) & (eic.time <= rts[30])
    np.testing.assert_allclose(out[1][1], eic.intensity[m], rtol=1e-9, atol=1e-6)
    assert out[2][0].size == 0  # no scans of that polarity


def test_species_views(processed):
    run, result = processed
    out = views.species_views(result, run)
    assert set(out) == {s.id for s in result.species}
    main = result.species[0]  # the strongest
    v = out[main.id]
    lo, hi = v["rt_window"]
    assert lo <= main.rt_apex <= hi
    assert v["apex_rt"] == pytest.approx(main.rt_apex)
    step = float(np.median(np.diff(run.rts)))
    best = max(v["states"], key=lambda st: st["share"] or 0.0)
    t, y = np.array(best["eic"]["t"]), np.array(best["eic"]["y"])
    assert t.size and lo - 1e-9 <= t.min() and t.max() <= hi + 1e-9
    h0, h1 = v["half_height"]
    assert abs(t[int(np.argmax(y))] - main.rt_apex) <= (h1 - h0) + 2 * step  # EIC peaks at the apex
    listed = set(main.listed_charges())
    for st in v["states"]:
        assert st["status"] == ("listed" if st["z"] in listed else "unconfirmed")
    # the deconvolved trace is the species' own
    np.testing.assert_allclose(v["deconv_eic"]["y"], main.intensity)
    # the spectrum covers the states' windows, is sorted, and averages the apex scans
    sp = v["spectrum"]
    mz = np.array(sp["mz"])
    assert mz.size and np.all(np.diff(mz) >= 0)
    assert sp["mz_range"][0] <= min(st["mz_lo"] for st in v["states"])
    assert sp["scans"] >= 1 and sp["rt"][0] >= h0 - 1e-9 and sp["rt"][1] <= h1 + 1e-9
    # the comb: one entry per state, isotopes around the state's m/z
    assert [c["z"] for c in v["comb"]] == [st["z"] for st in v["states"]]
    for c, st in zip(v["comb"], v["states"]):
        iso = np.array(c["isotopes"])
        assert iso.size == len(c["abundances"]) > 0
        assert iso.min() <= c["mz"] <= iso.max()
        assert st["mz_lo"] < c["mz"] < st["mz_hi"]
    # the UV on the MS time axis, shifted by the delay shown
    uv = next(c for c in result.chromatograms.values() if c.kind == "uv")
    d = v["uv"]["delay_min"]
    tu = np.array(v["uv"]["t"])
    assert tu.size and np.all((tu >= lo - 1e-9) & (tu <= hi + 1e-9))
    assert np.isin(np.round(tu + d, 9), np.round(uv.time, 9)).all()


def test_view_limits(processed):
    run, result = processed
    out = views.species_views(result, run, max_eic_points=20, max_spectrum_points=50,
                              max_window_points=50)
    for v in out.values():
        for st in v["states"]:
            assert len(st["eic"]["t"]) <= 20
        assert len(v["deconv_eic"]["t"]) <= 20
        sp = v["spectrum"]
        assert len(sp["mz"]) == len(sp["y"]) <= 50 + 50 + 2 * len(v["states"])
        assert sp["points"] > len(sp["mz"])
        if v["uv"] is not None:
            assert len(v["uv"]["t"]) <= 20


def _jittered(run, ppm: float = 1.5, seed: int = 1) -> Run:
    """Each scan's m/z moved by its own offset (N(0, ppm)), as scans calibrated one by one."""
    rng = np.random.default_rng(seed)
    out = []
    for s in run.spectra:
        f = 1.0 + rng.normal(0.0, ppm * 1e-6)
        out.append(Spectrum(s.mz * f, s.intensity, s.rt, s.polarity, s.ms_level, s.scan_id,
                            s.index, s.is_profile, dict(s.meta), s.polarity_tagged))
    return Run(out, run.chromatograms, run.name, run.source, run.meta)


def _whole_average(run, polarity: int, spec: dict):
    """A species' spectrum read again from its record, as the browser's View worker reads it:
    the scans of its polarity within ``rt``, as many as ``scans``, cut to ``mz_range``, summed,
    divided; with each step's cover from the scans read one by one."""
    from lcmsdeconv.core.profile import gap_mask, scan_points

    rt0, rt1 = spec["rt"]
    lo, hi = spec["mz_range"]
    sel = [f for f in run.spectra
           if (1 if f.polarity >= 0 else -1) == polarity and rt0 <= f.rt <= rt1]
    assert len(sel) == spec["scans"]
    parts = [f.sliced(lo, hi) for f in sel]
    parts = [f for f in parts if f.mz.size]
    s = run.sum_frames(parts)
    x = np.asarray(s.mz, dtype=float)
    y = np.asarray(s.intensity, dtype=float) / len(sel)
    o = np.argsort(x, kind="stable")
    x, y = x[o], y[o]
    cover = np.zeros(max(x.size - 1, 0), dtype=bool)
    for f in parts:
        if f.is_profile is False:
            continue
        sx, _sv = scan_points(f.mz, f.intensity)
        if sx.size < 2:
            continue
        piece = ~gap_mask(sx)
        k = np.searchsorted(sx, x[:-1], side="right") - 1
        ok = (k >= 0) & (k < sx.size - 1)
        cover[ok] |= piece[k[ok]]
    return x, y, cover


def _check_spectrum(run, sp, v, whole_expected: bool | None):
    spec = v["spectrum"]
    pol = 1 if sp.polarity >= 0 else -1
    x, y, cover = _whole_average(run, pol, spec)
    mz, yy = np.array(spec["mz"]), np.array(spec["y"])
    assert spec["points"] == x.size
    # every point shipped is a point of the average, at its own value
    idx = np.searchsorted(x, mz)
    np.testing.assert_array_equal(x[idx], mz)
    np.testing.assert_array_equal(y[idx], yy)
    # the ranges kept whole are the states' zoom ranges, merged
    zooms = views.merge_ranges([views.state_zoom(st) for st in v["states"]])
    if whole_expected is True:
        assert spec["full"] == zooms
    elif whole_expected is False:  # shared out: only a range of two points or fewer is whole
        assert len(spec["full"]) < len(zooms)
        assert all(np.count_nonzero((x >= a) & (x <= b)) <= 2 for a, b in spec["full"])
    for a, b in spec["full"]:
        assert [a, b] in zooms
        m = (x >= a) & (x <= b)
        np.testing.assert_array_equal(np.isin(np.flatnonzero(m), idx), True)
    # a step between kept points is a gap where some step of the average between them is not
    # covered by any scan
    want = [k for k in range(idx.size - 1) if not cover[idx[k]:idx[k + 1]].all()]
    assert spec["gaps"] == want
    return x.size, sum(int(np.count_nonzero((x >= a) & (x <= b))) for a, b in zooms)


def test_species_spectrum_keeps_the_zoom_ranges_whole(processed):
    run, result = processed
    out = views.species_views(result, run)
    for sp in result.species:
        n, n_in = _check_spectrum(run, sp, out[sp.id], None)
        spec = out[sp.id]["spectrum"]
        if n_in <= views.MAX_WINDOW_POINTS:
            assert spec["full"] and len(spec["mz"]) >= n_in
    assert any(out[sp.id]["spectrum"]["gaps"] for sp in result.species)


def test_species_spectrum_of_interleaved_scans(processed):
    """Scans calibrated one by one: the average holds every scan's points; the zoom ranges are
    whole up to the cap, shared out above it, and the gaps are the scans' own."""
    run, result = processed
    run = _jittered(run)
    big = views.species_views(result, run, max_window_points=10 ** 7)
    small = views.species_views(result, run, max_window_points=200)
    for sp in result.species:
        n, n_in = _check_spectrum(run, sp, big[sp.id], True)
        assert n > n_in > 200
        _check_spectrum(run, sp, small[sp.id], False)
        spec = small[sp.id]["spectrum"]
        assert len(spec["mz"]) <= 200 + views.MAX_SPECTRUM_POINTS + 2 * len(small[sp.id]["states"])


def test_decimate_index_is_what_decimate_keeps():
    rng = np.random.default_rng(4)
    y = rng.random(5003)
    y[17] = np.nan
    x = np.arange(y.size, dtype=float)
    for m in (0, 2, 3, 100, 999, 5003, 6000):
        idx = views.decimate_index(y, m)
        xs, _ys = views.decimate(x, y, m)
        np.testing.assert_array_equal(x[idx], xs)
        assert idx.size <= max(m, 0) or idx.size == y.size
    assert views.decimate_index(np.zeros(0), 10).size == 0


def test_state_zoom_is_the_review_buttons_range():
    """The m/z range a charge-state button zooms to, computed as the review page computes it."""
    from pathlib import Path

    st = {"z": -7, "mz_lo": 1000.25, "mz_hi": 1001.75}
    lo, hi = views.state_zoom(st)
    pad = max(0.3 * (1001.75 - 1000.25), 0.5 / 7)
    assert (lo, hi) == (1000.25 - pad, 1001.75 + pad)
    st = {"z": 40, "mz_lo": 500.0, "mz_hi": 500.01}  # a narrow window: half a charge unit
    assert views.state_zoom(st) == (500.0 - 0.5 / 40, 500.01 + 0.5 / 40)
    review = Path(__file__).resolve().parents[1] / "web" / "app" / "src" / "ui" / "review.js"
    text = review.read_text(encoding="utf-8")
    assert "Math.max(0.3 * (s.mz_hi - s.mz_lo), 0.5 / Math.abs(s.z))" in text
    assert "spec.setXRange(s.mz_lo - pad, s.mz_hi + pad)" in text


def test_keep_points():
    rng = np.random.default_rng(9)
    x = np.sort(rng.uniform(100.0, 200.0, 20000))
    y = rng.random(x.size)
    ranges = [(120.0, 121.0), (120.5, 122.0), (150.0, 150.5), (199.5, 230.0), (50.0, 60.0)]
    merged = views.merge_ranges(ranges)
    assert merged == [[50.0, 60.0], [120.0, 122.0], [150.0, 150.5], [199.5, 230.0]]
    inside = np.zeros(x.size, dtype=bool)
    for a, b in merged:
        inside |= (x >= a) & (x <= b)
    n_in = int(inside.sum())
    # under the cap: every point inside, the outside decimated together
    idx, full = views.keep_points(x, y, ranges, max_window=n_in, max_outside=300)
    assert full == merged
    np.testing.assert_array_equal(np.isin(np.flatnonzero(inside), idx), True)
    out = np.flatnonzero(~inside)
    np.testing.assert_array_equal(idx[~inside[idx]], out[views.decimate_index(y[out], 300)])
    assert np.all(np.diff(idx) > 0)
    # over the cap: each range its share, none whole, at most cap + outside + 2 per range
    cap = n_in // 3
    idx, full = views.keep_points(x, y, ranges, max_window=cap, max_outside=300)
    assert full == [[50.0, 60.0]]  # holds no point: nothing to leave out
    assert idx.size <= cap + 300 + 2 * len(merged)
    for a, b in merged[1:]:
        m = (x >= a) & (x <= b)
        n_i = int(m.sum())
        share = max(2, cap * n_i // n_in)
        got = np.count_nonzero(m[idx])
        assert got <= share < n_i
        i0 = int(np.searchsorted(x, a))
        np.testing.assert_array_equal(idx[m[idx]], i0 + views.decimate_index(y[m], share))
    # a tiny cap still leaves two points of each range; no cap keeps everything
    idx, full = views.keep_points(x, y, ranges, max_window=1, max_outside=10)
    assert idx.size <= 1 + 10 + 2 * len(merged) and full == [[50.0, 60.0]]
    idx, full = views.keep_points(x, y, ranges, max_window=0, max_outside=0)
    assert idx.size == x.size and full == merged
    # no ranges: the decimation as it always was
    idx, full = views.keep_points(x, y, [], max_window=10, max_outside=500)
    np.testing.assert_array_equal(idx, views.decimate_index(y, 500))
    assert full == []


def test_shipped_gaps_count_every_step_between_kept_points():
    cover = np.array([True, False, True, True, True, False, True])
    assert views.shipped_gaps(cover, [0, 1, 2, 7]).tolist() == [1, 2]
    assert views.shipped_gaps(cover, [0, 2, 5]).tolist() == [0]
    assert views.shipped_gaps(cover, [2, 5]).tolist() == []
    assert views.shipped_gaps(cover, [3]).tolist() == []


def test_average_spectrum_cover_of_scans_on_one_axis_and_on_several():
    from lcmsdeconv.core.profile import gap_mask, union_cover

    # one axis with a wide gap and m/z written twice: inside the data (the piece after holds
    # the zero-width step) and just before the gap (no piece holds it, though no gap of the
    # axis's spacing either)
    mz = np.array([500.0, 500.01, 500.02, 500.02, 500.03, 500.04, 500.04, 503.0, 503.01, 503.02])
    y = np.arange(1.0, mz.size + 1, dtype=np.float32)
    scans = [Spectrum(mz, y, 1.0 + 0.1 * i, 1, is_profile=p) for i, p in
             enumerate((True, False, True))]
    run = Run(scans, name="axis")
    x, avg, cover = views.average_spectrum(run, scans, 4)
    np.testing.assert_array_equal(x, mz)
    np.testing.assert_allclose(avg, 3 * y / 4)
    assert cover.tolist() == union_cover([(mz, y)], mz).tolist()
    assert cover.tolist() == [True] * 5 + [False, False, True, True]
    assert (~gap_mask(mz)).tolist() == [True] * 6 + [False, True, True]
    plain = np.delete(mz, [3, 6])
    _, _, c = views.average_spectrum(run, [Spectrum(plain, y[:-2], 1.0, 1, is_profile=True)] * 2, 2)
    assert c.tolist() == (~gap_mask(plain)).tolist()
    centroids = [Spectrum(mz, y, 1.0, 1, is_profile=False)] * 2
    assert not views.average_spectrum(run, centroids, 2)[2].any()

    # axes a few ppm apart: the union, each profile scan covering its own pieces
    other = Spectrum(mz * (1 + 3e-6), y, 1.3, 1, is_profile=True)
    parts = [scans[0], scans[1], other]
    x, _, cover = views.average_spectrum(run, parts, 3)
    assert np.all(np.diff(x) > 0) and x.size == 2 * np.unique(mz).size
    assert cover.tolist() == union_cover([(f.mz, f.intensity) for f in (scans[0], other)],
                                         x).tolist()


def test_display_uv_delay(processed):
    run, result = processed
    shown = views.display_uv_delay(result, run)
    assert shown["delay_from"] in ("method", "volume", "estimate", "display", "none")
    assert np.isfinite(shown["delay_min"]) and shown["label_zh"]
    fixed = SimpleNamespace(uv_delay={"delay_min": 0.25, "delay_from": "method"})
    assert views.display_uv_delay(fixed)["delay_min"] == 0.25
    assert views.display_uv_delay(SimpleNamespace(uv_delay=None)) == {
        "delay_min": 0.0, "delay_from": "none", "label_zh": views.DELAY_SOURCES_ZH["none"]}


def test_view_store(processed):
    run, _result = processed
    vs = views.view_store(run)
    n = len(run.spectra)
    assert vs["off"].dtype == np.uint32 and vs["off"][-1] == vs["mz"].size
    assert vs["kind"] == "profile"
    assert vs["prof"].dtype == np.uint8 and vs["prof"].shape == (n,) and vs["prof"].all()
    for i in (0, n - 1):
        a, b = int(vs["off"][i]), int(vs["off"][i + 1])
        np.testing.assert_array_equal(vs["mz"][a:b], run.spectra[i].mz)
    keys = [c["key"] for c in vs["chrom"]]
    assert "tic:1" in keys and "bpc:1" in keys and any(k.startswith("uv:") for k in keys)


def test_view_store_marks_each_scan_profile_or_centroided():
    mz = np.array([500.0, 500.01, 500.02])
    y = np.ones(3, dtype=np.float32)
    run = Run([Spectrum(mz, y, 1.0, 1, is_profile=True), Spectrum(mz, y, 1.1, 1, is_profile=False),
               Spectrum(mz, y, 1.2, 1)], name="mixed")
    vs = views.view_store(run)
    assert vs["prof"].tolist() == [1, 0, 1] and vs["kind"] == "centroid"
    assert views.view_store(Run([], name="empty"))["prof"].shape == (0,)


def _fake_run(n_scans: int, points: int, rng) -> Run:
    axis = np.linspace(500.0, 3000.0, points)
    spectra = []
    for i in range(n_scans):
        spectra.append(Spectrum(axis, rng.random(points).astype(np.float32), 0.5 + 0.02 * i,
                                1, is_profile=True))
    return Run(spectra, name="fake")


def test_views_are_fast(processed):
    """100 species with 8 charge states each on a 500-scan run: a few seconds at most."""
    rng = np.random.default_rng(1)
    run = _fake_run(500, 20000, rng)
    t = run.rts
    species = []
    for k in range(100):
        apex = 1.0 + 0.08 * k
        y = np.exp(-0.5 * ((t - apex) / 0.05) ** 2)
        mass = 5000.0 + 300.0 * k
        species.append(Species(id=k, mass=mass, mass_type="average", polarity=1,
                               compound_class="peptide", time=t, intensity=y,
                               charges={z: 1.0 for z in range(4, 12)}, mass_average=mass))
    result = SimpleNamespace(species=species, chromatograms={}, uv_delay=None, method=None)
    t0 = time.perf_counter()
    out = views.species_views(result, run)
    took = time.perf_counter() - t0
    assert len(out) == 100
    assert took < 15.0, took


def _tailing_species(t: np.ndarray) -> Species:
    """A species whose trace has a low tail to the run's end after its peak at 1.2 min."""
    y = np.exp(-0.5 * ((t - 1.2) / 0.05) ** 2) + np.where(t > 1.2, 1e-4, 0.0)
    return Species(id=7, mass=15000.0, mass_type="average", polarity=1,
                   compound_class="peptide", time=t, intensity=y, charges={10: 1.0},
                   region_id=0, mass_average=15000.0)


def _bounds_result(sp: Species, peaks, regions):
    from lcmsdeconv.core.model import Chromatogram, PeakTable

    def species_eic(s):
        return Chromatogram(s.time, s.intensity, f"m {s.mass:.2f}", "deic", "counts")

    ch = species_eic(sp)
    tables = {ch.name: PeakTable(peaks, ch.name)} if peaks else {}
    return SimpleNamespace(regions=regions, peak_tables=tables,
                           chromatograms={ch.name: ch} if peaks else {},
                           species_eic=species_eic)


def test_species_bounds_come_from_the_apex_peak_then_the_region():
    from lcmsdeconv.core.model import Peak
    from lcmsdeconv.features.regions import Region

    t = np.linspace(0.5, 3.5, 181)
    sp = _tailing_species(t)
    region = Region(id=0, start=0.9, end=1.6, polarity=1, frames=[])
    other = Region(id=0, start=2.0, end=3.0, polarity=-1, frames=[])  # another polarity's
    peaks = [Peak(rt=1.2, start=0.4, end=1.5, area=1.0, height=1.0),
             Peak(rt=2.5, start=1.5, end=3.5, area=0.1, height=1e-4)]
    b = views.species_bounds(_bounds_result(sp, peaks, [other, region]), sp)
    # the peak holding the apex, cut to where the trace is above zero
    assert b["source"] == "peak" and (b["rt_start"], b["rt_end"]) == (pytest.approx(0.5), 1.5)
    assert b["band"] == [0.9, 1.6] and b["trace_span"] == [0.5, 3.5]
    b = views.species_bounds(_bounds_result(sp, [], [other, region]), sp)
    assert b["source"] == "region" and (b["rt_start"], b["rt_end"]) == (0.9, 1.6)
    b = views.species_bounds(_bounds_result(sp, [], [other]), sp)
    assert b["source"] == "trace" and b["band"] is None
    assert (b["rt_start"], b["rt_end"]) == (pytest.approx(0.5), pytest.approx(3.5))
    # the window: the bounds and the half-height span, padded, not the tail to the run's end
    b = views.species_bounds(_bounds_result(sp, [], [other, region]), sp)
    lo, hi = views.window_of(b, 1.2, t)
    h0, h1 = b["half_height"]
    assert lo < 0.9 and 1.6 < hi < 2.0 and h0 < 1.2 < h1
    assert hi - 1.6 == pytest.approx(max(h1 - h0, 3 * (t[1] - t[0]), views.MIN_WINDOW_PAD))


def test_species_bounds_of_a_processed_run(processed):
    run, result = processed
    out = views.species_views(result, run)
    rts = run.rts
    for sp in result.species:
        b = views.species_bounds(result, sp)
        assert b["source"] in ("peak", "region", "trace")
        if b["source"] == "peak":
            assert b["rt_start"] <= sp.rt_apex <= b["rt_end"]
            assert b["trace_span"][0] <= b["rt_start"] and b["rt_end"] <= b["trace_span"][1]
        v = out[sp.id]
        assert v["rt_bounds"] == [b["rt_start"], b["rt_end"]]
        assert v["rt_bounds_source"] == b["source"] and v["band"] == b["band"]
        lo, hi = v["rt_window"]
        assert max(rts[0], min(b["rt_start"], b["half_height"][0])) >= lo - 1e-9
        assert min(rts[-1], max(b["rt_end"], b["half_height"][1])) <= hi + 1e-9
