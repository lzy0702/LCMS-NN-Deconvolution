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
    out = views.species_views(result, run, max_eic_points=20, max_spectrum_points=50)
    for v in out.values():
        for st in v["states"]:
            assert len(st["eic"]["t"]) <= 20
        assert len(v["deconv_eic"]["t"]) <= 20
        assert len(v["spectrum"]["mz"]) <= 50
        if v["uv"] is not None:
            assert len(v["uv"]["t"]) <= 20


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
    for i in (0, n - 1):
        a, b = int(vs["off"][i]), int(vs["off"][i + 1])
        np.testing.assert_array_equal(vs["mz"][a:b], run.spectra[i].mz)
    keys = [c["key"] for c in vs["chrom"]]
    assert "tic:1" in keys and "bpc:1" in keys and any(k.startswith("uv:") for k in keys)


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
