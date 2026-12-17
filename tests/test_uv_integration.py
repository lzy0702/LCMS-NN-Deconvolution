"""UV integration of crowded traces (peak_end settled, shoulder drops, the block-wise slope
threshold, the noise floor), the scope of the UV purity (its three readings), the UV-to-MS delay
and the subtraction of a blank run's UV trace. Synthetic traces only: a UV trace in AU, 20 points
per second, white noise of 1e-5 AU smoothed by a detector time constant."""

import json

import numpy as np
import pytest

from lcmsdeconv.chrom import integrate as integ
from lcmsdeconv.chrom.blank import subtract_blank
from lcmsdeconv.chrom.integrate import integrate_chromatogram, integration_warnings
from lcmsdeconv.core.method import (
    INTEGRATION_CHOICES,
    IntegrationEvent,
    IntegrationSettings,
    Method,
    bundled_methods,
)
from lcmsdeconv.core.model import Chromatogram, Peak, PeakTable, Species
from lcmsdeconv.quant.purity import (
    CHECK_FLAG,
    HUMP_WITH_SPECIES,
    REASONS,
    area_percent_purity,
    hump_species_warning,
    reading_percents,
    scope_readings,
    uv_ms_delay,
    uv_scope,
)

DT = 0.05 / 60.0  # minutes per point (20 Hz)
FWHM = 0.10


def _g(t, center, height, fwhm=FWHM):
    return height * np.exp(-0.5 * ((t - center) / (fwhm / 2.3548)) ** 2)


def _area(height, fwhm=FWHM):
    return height * fwhm / 2.3548 * np.sqrt(2 * np.pi) * 60.0  # AU*s


def _trace(components, t0=10.0, t1=16.0, base=0.03, noise=1e-5, seed=0, extra=None,
           name="UV 260"):
    t = np.arange(t0, t1, DT)
    rng = np.random.default_rng(seed)
    y = base + np.convolve(rng.normal(0, noise * 3, t.size), np.ones(9) / 9, mode="same")
    for c, h, *w in components:
        y = y + _g(t, c, h, *(w or [FWHM]))
    if extra is not None:
        y = y + extra(t)
    return Chromatogram(t, y, name, "uv", "AU")


def _uv_settings(**kw):
    s = IntegrationSettings(slope_sensitivity=0.0, slope_noise="blocks", peak_width=FWHM,
                            peak_end="settled", shoulders="drop", height_snr_reject=10.0)
    for k, v in kw.items():
        setattr(s, k, v)
    return s


# ------------------------------------------------------------------------------- integration
def test_a_noisy_valley_cluster_gets_one_baseline_and_a_drop_line():
    """Two peaks 0.2 min apart: on a noisy trace the 0.1.2 end rule ends the first peak where the
    descent flattens, just before the valley, and the second starts on its own baseline; with
    peak_end settled they form one cluster (BV, VB) whose areas add up to the truth."""
    chrom = _trace([(13.0, 0.30), (13.2, 0.10)])
    old = integrate_chromatogram(chrom, IntegrationSettings(slope_sensitivity=0.0, peak_width=FWHM))
    assert [p.code[0] for p in old.peaks if p.height > 0.05] == ["B", "B"]
    new = integrate_chromatogram(chrom, _uv_settings(shoulders="off"))
    big = [p for p in new.peaks if p.height > 0.05]
    assert [p.code for p in big] == ["BV", "VB"]
    assert sum(p.area for p in big) == pytest.approx(_area(0.30) + _area(0.10), rel=0.02)
    assert big[1].area == pytest.approx(_area(0.10), rel=0.08)
    # valley to valley on request: each piece on its own baseline from valley to valley
    vv = integrate_chromatogram(chrom, _uv_settings(shoulders="off", baseline_all_valleys=True))
    assert len([p for p in vv.peaks if p.height > 0.05]) == 2


def test_a_plateau_shorter_than_a_peak_does_not_end_the_cluster():
    """A small early peak whose tail runs into a larger peak's front over a plateau above the
    baseline: one cluster on the true baseline, not two."""
    plateau = lambda t: 0.005 * ((t > 11.07) & (t < 11.22))  # noqa: E731
    chrom = _trace([(11.0, 0.02), (11.55, 0.15), (11.3, 0.012)], extra=plateau)
    tab = integrate_chromatogram(chrom, _uv_settings())
    first = next(p for p in tab.peaks if abs(p.rt - 11.0) < 0.03)
    assert first.code[1] == "V"  # a drop line, not the end of a peak
    assert first.baseline_start == pytest.approx(0.03, abs=0.001)


def test_shoulders_drop_splits_an_unresolved_rider():
    chrom = _trace([(13.0, 0.30), (13.11, 0.06)])
    off = integrate_chromatogram(chrom, _uv_settings(shoulders="off"))
    assert len([p for p in off.peaks if p.height > 0.01]) == 1
    tab = integrate_chromatogram(chrom, _uv_settings())
    big = [p for p in tab.peaks if p.height > 0.01]
    assert len(big) == 2
    rider = big[1]
    assert "shoulder" in rider.flags and rider.code[0] == "S" and big[0].code[1] == "S"
    assert abs(rider.rt - 13.11) < 0.03
    assert sum(p.area for p in big) == pytest.approx(_area(0.30) + _area(0.06), rel=0.02)
    assert rider.area == pytest.approx(_area(0.06), rel=0.5)  # a drop line at a shoulder is approximate


def test_the_block_threshold_ignores_a_wash_in_the_span():
    """The automatic slope threshold read over the whole span rises when the span takes in a
    column wash whose absorbance wobbles; read per one-minute block (slope_noise blocks) it
    hardly moves."""
    peaks = [(11.0, 0.01), (12.0, 0.04), (13.0, 0.06), (13.5, 0.5), (15.0, 0.012)]
    wash = lambda t: 0.01 * np.sin(2 * np.pi * t / 0.5) * (t > 24)  # noqa: E731

    def thresholds(chrom):
        t, y = chrom.time, chrom.intensity
        dy = np.gradient(integ._bunch_and_smooth(y, FWHM / DT), t)
        return integ._auto_slope_sensitivity(dy), integ._auto_slope_sensitivity_blocks(t, dy)

    for seed in (0, 1):
        window = thresholds(_trace(peaks, t0=5.0, t1=20.0, noise=3e-5, seed=seed))
        whole = thresholds(_trace(peaks, t0=0.0, t1=36.0, noise=3e-5, seed=seed, extra=wash))
        assert whole[0] / window[0] > 1.4
        assert whole[1] / window[1] == pytest.approx(1.0, abs=0.2)


def test_the_noise_floor_drops_baseline_steps():
    """A step of the baseline (3e-4 AU within a second) starts a peak a few times the noise high;
    height_snr_reject 10 drops it, and keeps a real peak."""
    step = lambda t: 3e-4 / (1 + np.exp(-np.clip((t - 14.5) / 0.003, -50, 50)))  # noqa: E731
    chrom = _trace([(13.0, 0.2)], noise=3e-5, extra=step)
    kept = integrate_chromatogram(chrom, _uv_settings(height_snr_reject=0.0))
    assert any(abs(p.rt - 14.5) < 0.1 and p.height < 1e-4 for p in kept.peaks)
    tab = integrate_chromatogram(chrom, _uv_settings())
    assert not any(abs(p.rt - 14.5) < 0.1 for p in tab.peaks)
    assert any(abs(p.rt - 13.0) < 0.01 for p in tab.peaks)


def test_a_manual_threshold_far_above_the_noise_is_warned_of():
    """A slope threshold set by hand (1.0 AU/min) leaves the small peaks of an AU trace out; the
    integration warns of it, and the automatic threshold finds them without a warning."""
    chrom = _trace([(12.0, 0.01), (13.0, 0.3), (14.2, 0.02)])
    manual = _uv_settings(slope_sensitivity=1.0)
    tab = integrate_chromatogram(chrom, manual)
    warnings = integration_warnings(chrom, manual, tab)
    assert any("slope threshold" in w and "slope_sensitivity: 0" in w for w in warnings)
    auto = _uv_settings()
    tab = integrate_chromatogram(chrom, auto)
    assert len([p for p in tab.peaks if p.height > 0.005]) == 3
    assert integration_warnings(chrom, auto, tab) == []


def test_a_trace_without_baseline_is_warned_of():
    """A trace that is all peak (0.8 min of one band, no baseline) gives the noise-based slope
    threshold nothing quiet to read: it integrates no peak, and the integration says so; a
    threshold set by hand integrates the band."""
    chrom = _trace([(13.0, 0.3, 0.3)], t0=12.6, t1=13.4)
    auto = _uv_settings()
    tab = integrate_chromatogram(chrom, auto)
    assert len(tab) == 0
    warnings = integration_warnings(chrom, auto, tab)
    assert any("found no peak although the trace holds a resolved maximum" in w
               and "needs some baseline" in w for w in warnings)
    manual = _uv_settings(slope_sensitivity=1.0)
    assert len(integrate_chromatogram(chrom, manual)) >= 1


def test_a_band_without_baseline_that_integrates_nothing_is_warned_of():
    """A short excerpt sampled coarsely (0.8 min at 1 Hz, as the synthetic presets' UV) that is
    one band (0.25 min wide at half height): the band raises the point noise the second warning
    compares with, and the threshold read from the noise integrates no peak; the third warning
    says so. Noise alone over the same span is no reason to warn."""
    t = np.arange(0.63, 1.43, 1 / 60)
    noise = np.random.default_rng(2).normal(0.0, 50.0, t.size)
    settings = IntegrationSettings(slope_sensitivity=0.0, slope_noise="blocks", peak_width=0.15)
    band = Chromatogram(t, 500.0 + noise + _g(t, 1.0, 3e4, 0.25), "UV1", "uv", "")
    tab = integrate_chromatogram(band, settings)
    assert len(tab) == 0
    warnings = integration_warnings(band, settings, tab)
    assert len(warnings) == 1 and "no peak was integrated on the UV1 trace" in warnings[0]
    assert "although the trace is one band" in warnings[0]
    assert "integration.uv.slope_sensitivity by hand" in warnings[0]
    flat = Chromatogram(t, 500.0 + noise, "UV1", "uv", "")
    tab = integrate_chromatogram(flat, settings)
    assert len(tab) == 0 and integration_warnings(flat, settings, tab) == []
    # a threshold set by hand integrates the band
    by_hand = IntegrationSettings(slope_sensitivity=1.0, peak_width=0.15)
    assert len(integrate_chromatogram(band, by_hand)) >= 1


def test_a_maximum_no_noise_based_threshold_integrates_is_no_reason_to_warn():
    """A counts-scale trace sampled at 2 Hz (as the synthetic presets' UV), white noise: two minor
    bands at 13 and 15 x the point noise lie under the smallest peak a threshold read from that
    noise integrates at a peak width of 0.1 min (about 30 x without smoothing): missing them is no
    reason to warn. A band five times taller, missed by a threshold set by hand six times too high
    (under the first warning's factor of 10), is."""
    t = np.arange(0.5, 6.5, 1.0 / 120.0)
    rng = np.random.default_rng(5)
    y = 1000.0 + rng.normal(0.0, 2000.0, t.size) + _g(t, 2.0, 1.3e6, 0.12)
    minors = y + _g(t, 3.8, 3.0e4) + _g(t, 5.4, 2.6e4)
    settings = _uv_settings(peak_end="slope", shoulders="off", height_snr_reject=0.0)
    chrom = Chromatogram(t, minors, "UV1", "uv", "")
    tab = integrate_chromatogram(chrom, settings)
    assert len(tab) == 1
    noise = integ._trace_noise(minors)
    ys, _dy = integ._smoothed_and_slope(t, minors, settings, settings.peak_width)
    from scipy.signal import find_peaks

    assert len(find_peaks(ys, prominence=integ.SLOPE_WARNING_FACTOR * noise)[0]) == 3
    assert integration_warnings(chrom, settings, tab) == []
    taller = Chromatogram(t, y + _g(t, 3.8, 2.0e5), "UV1", "uv", "")
    dy = integ._smoothed_and_slope(t, taller.intensity, settings, settings.peak_width)[1]
    by_hand = _uv_settings(peak_end="slope", shoulders="off", height_snr_reject=0.0,
                           slope_sensitivity=6.0 * integ._auto_slope_sensitivity_blocks(t, dy))
    tab = integrate_chromatogram(taller, by_hand)
    assert len(tab) == 1
    warnings = integration_warnings(taller, by_hand, tab)
    assert len(warnings) == 1 and "found one peak although the trace holds 2 resolved" in warnings[0]


def test_the_savgol_derivative_reads_the_same_peaks_with_a_smoother_slope():
    """derivative: savgol reads the slope as a Savitzky-Golay derivative over half a peak width:
    on a noisy trace of a band, a shoulder and a resolved impurity its noise-based threshold is
    lower than the bunched derivative's, and it integrates the same peaks (areas within 5 %; the
    impurity may join the band's cluster on its valley); a trace shorter than its window falls
    back to the bunched derivative."""
    chrom = _trace([(12.0, 0.3), (12.12, 0.06), (12.5, 0.01)], noise=3e-5, seed=4)
    bunched, savgol = _uv_settings(), _uv_settings(derivative="savgol")
    t, y = chrom.time, chrom.intensity
    thresholds = [integ._slope_threshold(t, integ._smoothed_and_slope(t, y, s, FWHM)[1], s)
                  for s in (bunched, savgol)]
    assert thresholds[1] < 0.5 * thresholds[0]
    tabs = [integrate_chromatogram(chrom, s) for s in (bunched, savgol)]
    big = [[p for p in tab.peaks if p.height > 0.005] for tab in tabs]
    assert len(big[0]) == len(big[1]) == 3
    assert all(tab[0].code == "BS" and tab[1].code[0] == "S" for tab in big)
    for a, b in zip(*big):
        assert abs(a.rt - b.rt) < 0.01 and b.area == pytest.approx(a.area, rel=0.05)
    short = _trace([(12.0, 0.3)], t0=11.99, t1=12.01)
    ys, dy = integ._smoothed_and_slope(short.time, short.intensity, savgol, FWHM)
    assert np.array_equal(dy, np.gradient(ys, short.time))


def test_the_bundled_methods_read_their_uv_slope_threshold_from_the_noise():
    """The new integration settings default to 0.1.2's behaviour; the UV of every bundled method
    reads its slope threshold from the trace's noise; only the RDa method sets the crowded-trace
    rules and the UV purity's scope; the TIC and deconvolved traces keep 0.1.2's settings."""
    s = IntegrationSettings()
    assert (s.peak_end, s.slope_noise, s.height_snr_reject, s.shoulders, s.derivative) == (
        "slope", "trace", 0.0, "off", "bunched")
    for name in bundled_methods():
        m = Method.load(name)
        for kind in ("tic", "deic"):
            k = m.integration_for(kind)
            assert (k.peak_end, k.slope_noise, k.height_snr_reject) == ("slope", "trace", 0.0)
        uv = m.integration_for("uv")
        assert uv.slope_sensitivity == 0.0, name
        assert all(k.derivative == "bunched" for k in m.integration.values()), name
        assert m.acquisition.uv_ms_delay_ul is None and m.acquisition.uv_blank is None
        if name == "rda_iprp_neg_oligo":
            assert (uv.peak_end, uv.slope_noise, uv.shoulders, uv.height_snr_reject) == (
                "settled", "blocks", "drop", 10.0)
            q = m.quant
            assert (q.uv_purity_scope, q.uv_ms_min_response, q.uv_hump_width,
                    q.uv_zone_margin) == ("sample", 0.02, 6.0, 13.0)
        else:
            assert (uv.peak_end, uv.shoulders, uv.height_snr_reject) == ("slope", "off", 0.0)
            assert uv.slope_noise == ("trace" if name in ("orbitrap_topdown", "polymer_pos",
                                                          "polymer_nh4_pos")
                                      else "blocks"), name
            assert (m.quant.uv_purity_scope, m.quant.uv_hump_width) == ("all", 0.0)


@pytest.mark.parametrize("key, value", [("peak_end", "sometimes"), ("slope_noise", "local"),
                                        ("shoulders", "skim"), ("derivative", "spline"),
                                        ("baseline_penetration", "sometimes")])
def test_a_keyword_setting_outside_its_values_is_refused_in_a_0_1_3_file(key, value):
    d = Method.load("rplc_pos_protein").to_dict()
    d["integration"]["uv"][key] = value
    with pytest.raises(ValueError, match=f"integration.uv.{key} must be one of"):
        Method.from_dict(d)
    d.pop("lcmsdeconv_version")  # a file written before 0.1.3 loads it, and it reads as default
    m = Method.from_dict(d)
    assert integ._choice(m.integration_for("uv"), key) == INTEGRATION_CHOICES[key][0]


@pytest.mark.parametrize("path, value", [("acquisition.uv_ms_delay_ul", "far"),
                                         ("acquisition.flow_rate_ml_min", 0.0),
                                         ("acquisition.uv_blank", ""),
                                         ("quant.uv_hump_width", -1.0),
                                         ("quant.uv_purity_scope", "some")])
def test_the_new_settings_are_checked(path, value):
    d = Method.load("rplc_pos_protein").to_dict()
    block, key = path.split(".")
    d[block][key] = value
    with pytest.raises(ValueError, match=path.replace(".", r"\.")):
        Method.from_dict(d)


# ------------------------------------------------------------------------- the UV purity's scope
def _species(sid, center, height, lag=0.15, fwhm=0.15):
    """A deconvolved species eluting ``lag`` min after its UV peak (MS scans every second)."""
    t = np.arange(center + lag - 0.5, center + lag + 0.5, 1 / 60)
    return Species(sid, 7000.0 + sid, "average", -1, "dna", t, _g(t, center + lag, height, fwhm))


def _ions(t0=9.0, t1=17.0, bumps=(), noise=50.0, seed=1):
    """A TIC of the method's m/z range: a flat level with scan noise, plus Gaussian bumps
    (MS time, height)."""
    t = np.arange(t0, t1, 1 / 60)
    y = 1e4 + np.random.default_rng(seed).normal(0, noise, t.size)
    for c, h in bumps:
        y = y + _g(t, c, h, 0.15)
    return Chromatogram(t, y, "TIC-", "tic")


def _by_rt(table, rt):
    return min(table.peaks, key=lambda p: abs(p.rt - rt))


def test_the_three_readings_of_the_uv_purity():
    """A void peak outside the sample's elution and a UV-only bump inside it (no ions over its
    span) are not the sample's; a peak with ions but no species of the method's class counts in
    the sample reading, flagged, not in the ms reading; the main peak and two impurities carrying
    the sample's species count in every reading."""
    chrom = _trace([(10.4, 0.3, 0.04), (12.0, 0.02), (12.5, 0.01), (13.0, 0.4), (13.4, 0.03),
                    (13.8, 0.01)])
    tab = integrate_chromatogram(chrom, _uv_settings())
    species = [_species(1, 13.0, 4e5), _species(2, 13.4, 2e4), _species(3, 12.0, 5e3)]
    ions = [_ions(bumps=[(12.15, 300.0), (13.15, 5000.0), (13.55, 800.0), (13.95, 600.0)])]
    delay = uv_ms_delay(species, chrom)
    assert delay == pytest.approx(-0.15, abs=0.02)
    scope = uv_scope(tab, species, chrom, delay, ions, FWHM, 0.02, 6.0, 10.0, "sample")
    per = scope["peaks"]
    void, bump, other = (_by_rt(tab, rt) for rt in (10.4, 12.5, 13.8))
    assert per[void.id]["rule"] == "outside" and per[void.id]["counted_in"] == ["all"]
    assert per[bump.id]["rule"] == "no_ions"
    assert per[bump.id]["reasons"]["sample"] == REASONS["no_ions"]
    assert per[bump.id]["counted_in"] == ["all"]
    assert per[other.id]["rule"] == "sample" and per[other.id]["flag"] == CHECK_FLAG
    assert per[other.id]["counted_in"] == ["all", "sample"]
    assert per[other.id]["reasons"]["ms"] == REASONS["floor"]
    for rt in (12.0, 13.0, 13.4):
        assert per[_by_rt(tab, rt).id]["counted_in"] == ["all", "sample", "ms"]
    assert scope["reference_peak"] == _by_rt(tab, 13.0).id
    pur = area_percent_purity(tab, scope=scope)
    assert len(pur.rows) == len(tab.peaks)  # every peak listed
    counted = [r for r in pur.rows if r["counted"]]
    assert sum(r["area_pct"] for r in counted) == pytest.approx(100.0)
    assert {round(r["rt"], 1) for r in counted} == {12.0, 13.0, 13.4, 13.8}
    main = next(r for r in pur.rows if r["is_main"])
    assert main["rt"] == pytest.approx(13.0, abs=0.01)
    readings = scope_readings(tab, scope)["readings"]
    assert readings["all"]["n_counted"] == len(tab.peaks)
    assert (readings["sample"]["n_counted"], readings["ms"]["n_counted"]) == (4, 3)
    assert readings["ms"]["main_percent"] > readings["sample"]["main_percent"] > \
        readings["all"]["main_percent"]
    percents = reading_percents(pur.to_dict())
    assert sum(percents["ms"].values()) == pytest.approx(100.0)
    # without the scope: the rows are as in 0.1.2, and every peak counts
    plain = area_percent_purity(tab)
    assert all("counted" not in r for r in plain.rows)
    assert len(plain.rows) == len(tab.peaks)


def test_a_broad_hump_is_not_a_peak():
    """A wash hump fourteen peak widths wide at half height, without the sample's species, is not
    counted; a cluster of three touching peaks (three peak widths) with ions is."""
    hump = lambda t: 0.5 * np.exp(-0.5 * ((t - 17.5) / 0.6) ** 2)  # noqa: E731
    chrom = _trace([(12.8, 0.1), (12.95, 0.08), (13.1, 0.1)], t0=11.0, t1=20.0, extra=hump)
    tab = integrate_chromatogram(chrom, _uv_settings())
    ions = [_ions(t0=10.0, t1=21.0, bumps=[(12.95, 4000.0), (13.1, 3000.0), (13.25, 4000.0)])]
    scope = uv_scope(tab, [], chrom, None, ions, FWHM, 0.02, 6.0, 10.0, "sample",
                     tic_reference_width=FWHM)
    assert scope["hump_reference"] == "main TIC peak"
    humps = {i for i, e in scope["peaks"].items() if e["rule"] == "hump"}
    assert humps and all(abs(p.rt - 17.5) < 1.5 for p in tab.peaks if p.id in humps)
    for rt in (12.8, 12.95, 13.1):
        e = scope["peaks"][_by_rt(tab, rt).id]
        assert e["rule"] == "sample" and "sample" in e["counted_in"]
    # hump_width 0: the hump rule is off
    off = uv_scope(tab, [], chrom, None, ions, FWHM, 0.02, 0.0, 10.0, "sample",
                   tic_reference_width=FWHM)
    assert not any(e["rule"] == "hump" for e in off["peaks"].values())


def _cut(pid, chrom, start, end, base=0.03):
    """A peak cut by hand from ``chrom``, from ``start`` to ``end`` over a flat baseline."""
    t, y = np.asarray(chrom.time), np.asarray(chrom.intensity)
    m = (t >= start) & (t <= end)
    tt, above = t[m], y[m] - base
    i = int(np.argmax(above))
    area = float(np.sum(0.5 * (above[1:] + above[:-1]) * np.diff(tt))) * 60.0
    return Peak(rt=float(tt[i]), start=start, end=end, area=area, height=float(above[i]),
                baseline_start=base, baseline_end=base, id=pid)


def test_a_wash_hump_with_carried_over_species_does_not_stretch_the_zone():
    """A column wash elutes what the column kept: a hump fourteen peak widths wide at half height,
    long after the main elution, carries some of the sample's species. Those species do not set
    the sample's zone, so the hump lies wholly outside it and is not counted; a broad elution
    with the sample's species beside the main elution is counted (peaks cut by hand: the rule,
    not the integrator, is tested)."""
    wash = lambda t: 0.2 * np.exp(-0.5 * ((t - 20.5) / 0.6) ** 2)  # noqa: E731
    chrom = _trace([(13.0, 0.4), (13.4, 0.03), (15.2, 0.05, 0.7)], t0=10.0, t1=24.0, extra=wash)
    tab = PeakTable([_cut(1, chrom, 12.8, 13.2), _cut(2, chrom, 13.25, 13.55),
                     _cut(3, chrom, 14.4, 16.0), _cut(4, chrom, 18.5, 22.5)], "UV 260")
    species = [_species(1, 13.0, 4e5), _species(2, 13.4, 2e4), _species(3, 15.2, 4e4, fwhm=0.7),
               _species(4, 20.5, 2e4, fwhm=1.4)]
    ions = [_ions(t0=9.0, t1=25.0, bumps=[(13.15, 5000.0), (13.55, 800.0), (15.35, 1500.0),
                                          (20.65, 2000.0)])]
    scope = uv_scope(tab, species, chrom, -0.15, ions, FWHM, 0.02, 6.0, 13.0, "sample")
    per = scope["peaks"]
    assert scope["reference_peak"] == 1
    assert per[4]["ms_relative_response"] > 0.02  # the wash carries the sample's species
    assert per[4]["rule"] == "hump" and per[4]["counted_in"] == ["all"]
    # the zone: the species of the main elution, 13 peak widths each side
    assert scope["zone"] == pytest.approx([11.7, 14.7], abs=0.02)
    assert per[3]["rule"] == "sample" and per[3]["counted_in"] == ["all", "sample", "ms"]
    for pid in (1, 2):
        assert per[pid]["counted_in"] == ["all", "sample", "ms"]
    # the run warns of a hump that carries the sample's species (a genuine broad elution far from
    # the others would be one too)
    warning = hump_species_warning(tab, scope, 0.02)
    assert HUMP_WITH_SPECIES in warning and "UV peaks at 18.50-22.50 min" in warning
    assert "not counted in the UV purity's sample reading" in warning
    # without the carried-over species: the same zone, and the wash is outside it for want of them
    alone = uv_scope(tab, species[:3], chrom, -0.15, ions, FWHM, 0.02, 6.0, 13.0, "sample")
    assert alone["zone"] == scope["zone"] and alone["peaks"][4]["rule"] == "outside"
    assert hump_species_warning(tab, alone, 0.02) is None
    # a broad elution in the zone without the sample's species is a hump, as before, and no
    # reason to warn; the wash with its species still is
    bare = uv_scope(tab, [species[0], species[1], species[3]], chrom, -0.15, ions, FWHM, 0.02,
                    6.0, 13.0, "sample")
    assert bare["peaks"][3]["rule"] == "hump" and bare["peaks"][4]["rule"] == "hump"
    warning = hump_species_warning(tab, bare, 0.02)
    assert "UV peaks at 18.50-22.50 min" in warning and "14.40" not in warning


@pytest.mark.parametrize("w", [0.30, 0.50, 0.65, 0.80, 1.00])
def test_a_broad_main_elution_counts_in_every_reading(w):
    """A main elution 0.30-1.00 min wide at half height (an overloaded column) that carries the
    sample's species is the sample's in every reading, however broad; a column wash without the
    sample's species is not (it lies outside the zone, or is a hump)."""
    wash = lambda t: 0.3 * np.exp(-0.5 * ((t - 21.0) / 0.6) ** 2)  # noqa: E731
    later = 14.5 + 1.2 * w + 0.4  # a resolved impurity after the main elution
    chrom = _trace([(14.5, 0.4, w), (later, 0.02)], t0=10.0, t1=24.0, extra=wash)
    tab = integrate_chromatogram(chrom, _uv_settings())
    species = [_species(1, 14.5, 4e5, fwhm=w), _species(2, later, 2e4)]
    ions = [_ions(t0=9.0, t1=25.0, bumps=[(14.65, 5000.0), (later + 0.15, 800.0)])]
    scope = uv_scope(tab, species, chrom, -0.15, ions, FWHM, 0.02, 6.0, 13.0, "sample")
    main = max((p for p in tab.peaks if abs(p.rt - 14.5) < 0.6), key=lambda p: p.area)
    assert scope["reference_peak"] == main.id
    assert scope["peaks"][main.id]["counted_in"] == ["all", "sample", "ms"]
    washed = [p for p in tab.peaks if abs(p.rt - 21.0) < 2.0]
    assert washed and all(scope["peaks"][p.id]["rule"] in ("hump", "outside") for p in washed)
    assert hump_species_warning(tab, scope, 0.02) is None


def test_a_solvent_peak_event_takes_the_peak_out_of_every_reading():
    chrom = _trace([(11.0, 0.2), (13.0, 0.3)])
    st = _uv_settings(timed_events=[IntegrationEvent(11.0, "solvent_peak")])
    tab = integrate_chromatogram(chrom, st)
    solvent = [p for p in tab.peaks if "solvent" in p.flags]
    assert len(solvent) == 1 and solvent[0].code[0] == "F"
    rows = area_percent_purity(tab).rows
    assert not any(abs(r["rt"] - 11.0) < 0.05 for r in rows)
    scope = uv_scope(tab, [_species(1, 13.0, 4e5)], chrom, -0.15, [_ions()], FWHM)
    e = scope["peaks"][solvent[0].id]
    assert e["rule"] == "solvent" and e["counted_in"] == []
    assert e["reasons"]["all"] == REASONS["solvent"]


def _chain_end(per, pid):
    """The piece a piece's ``same_species_as`` marks lead to."""
    seen = set()
    while per[pid]["same_species_as"] is not None and pid not in seen:
        seen.add(pid)
        pid = per[pid]["same_species_as"]
    return pid


def test_a_lumpy_band_is_one_species():
    """One species eluting as a lumpy band (16 sub-bands 0.06 min wide at half height, spread
    about 13 min with a standard deviation of 0.04 or 0.06 min): the integration cuts it into
    pieces, each marked the same species as the tallest (directly or through a neighbour), so
    main_percent_same_species is the whole band's. Two species across a shoulder are not
    joined."""
    for sd in (0.04, 0.06):
        rng = np.random.default_rng(3)
        centers = rng.normal(13.0, sd, 16)
        chrom = _trace([(float(c), 0.03, 0.06) for c in centers], seed=3)
        tab = integrate_chromatogram(chrom, _uv_settings())
        t = np.arange(12.3, 14.1, 1 / 60)  # the species' trace on the MS axis, 0.15 min later
        profile = sum(_g(t, c + 0.15, 4e5 / 16, 0.06) for c in centers)
        species = [Species(1, 7001.0, "average", -1, "dna", t, profile)]
        scope = uv_scope(tab, species, chrom, -0.15, [_ions(bumps=[(13.15, 5000.0)])], FWHM,
                         0.02, 6.0, 13.0, "sample")
        per = scope["peaks"]
        assert len(tab) >= 3, sd  # cut into pieces
        top = max(tab.peaks, key=lambda p: p.height)
        assert per[top.id]["same_species_as"] is None
        assert all(_chain_end(per, p.id) == top.id for p in tab.peaks), sd
        out = scope_readings(tab, scope)
        assert out["main_percent_same_species"] == pytest.approx(100.0)
        assert out["readings"]["sample"]["main_percent"] < 100.0
    # two species across a shoulder: the rider's own species dominates its span
    chrom = _trace([(13.0, 0.30), (13.11, 0.06), (14.5, 0.05)])
    tab = integrate_chromatogram(chrom, _uv_settings())
    species = [_species(1, 13.0, 4e5, fwhm=0.10), _species(2, 13.11, 8e4, fwhm=0.10),
               _species(3, 14.5, 5e4)]
    ions = [_ions(bumps=[(13.15, 5000.0), (13.26, 1000.0), (14.65, 700.0)])]
    scope = uv_scope(tab, species, chrom, -0.15, ions, FWHM)
    rider = _by_rt(tab, 13.11)
    assert "shoulder" in rider.flags
    assert scope["peaks"][rider.id]["same_species_as"] is None
    out = scope_readings(tab, scope)
    assert out["main_percent_same_species"] == pytest.approx(
        out["readings"]["sample"]["main_percent"])


def test_a_shoulder_without_species_signal_is_classified_on_its_own():
    """A shoulder cut off the main band over whose span the band's species has no signal (its
    trace ends before the rider's span, widened by half a peak width) is no piece of that species:
    it is classified on its own (ions over its span, no species: counted in the sample reading,
    flagged)."""
    chrom = _trace([(13.0, 0.30), (13.11, 0.06), (14.5, 0.05)])
    tab = integrate_chromatogram(chrom, _uv_settings())
    t = np.arange(12.95, 13.17, 1 / 60)  # MS axis: the band's species up to 13.17 (UV 13.02)
    species = [Species(1, 7001.0, "average", -1, "dna", t, _g(t, 13.15, 4e5, 0.10)),
               _species(3, 14.5, 5e4)]
    ions = [_ions(bumps=[(13.15, 5000.0), (14.65, 700.0)])]
    scope = uv_scope(tab, species, chrom, -0.15, ions, FWHM)
    rider = _by_rt(tab, 13.11)
    e = scope["peaks"][rider.id]
    assert "shoulder" in rider.flags and e["ms_relative_response"] < 0.02
    assert e["same_species_as"] is None and e["rule"] == "sample"
    assert e["counted_in"] == ["all", "sample"] and e["flag"] == CHECK_FLAG


def test_a_shoulder_of_the_same_species_is_read_with_its_peak():
    """The pieces cut off a band by shoulder or valley drops that carry the band's species are
    the same species as it: main_percent_same_species counts them into the main peak."""
    chrom = _trace([(13.0, 0.30), (13.11, 0.06), (14.5, 0.05)])
    tab = integrate_chromatogram(chrom, _uv_settings())
    band, other = _species(1, 13.0, 4e5), _species(2, 14.5, 5e4)
    scope = uv_scope(tab, [band, other], chrom, -0.15, [_ions()], FWHM)
    main, rider = _by_rt(tab, 13.0), _by_rt(tab, 13.11)
    assert "shoulder" in rider.flags
    assert scope["peaks"][rider.id]["same_species_as"] == main.id
    assert scope["peaks"][_by_rt(tab, 14.5).id]["same_species_as"] is None
    out = scope_readings(tab, scope)
    total = sum(p.area for p in tab.peaks)
    assert out["main_percent_same_species"] == pytest.approx(
        100.0 * (main.area + rider.area) / total)
    assert out["readings"]["sample"]["main_percent"] == pytest.approx(100.0 * main.area / total)


def _oligo_run(seed=3, lag=0.12, flow=None):
    """A synthetic oligonucleotide run whose UV trace (20 Hz, 1e-5 AU noise, the bands ``lag``
    min ahead of the MS) also holds a void peak and a UV-only bump; with ``flow`` (mL/min), a
    flow-rate trace in uL/min."""
    from lcmsdeconv.synth.chromatography import emg, generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    cfg = SynthConfig(classes=[ClassConfig("ps_dna", (7000.0, 9000.0))], mode="iprp",
                      polarity=-1)
    run, truth = generate_run(cfg, np.random.default_rng(seed), n_peaks=2, rt_range=(0.5, 6.5),
                              scan_rate_hz=2.0)
    bands = sorted(truth.peaks, key=lambda p: p.rt)
    top = max(p.intensity for p in bands)
    uv = _trace([], t0=0.5, t1=6.5, base=0.02)
    t, y = uv.time, uv.intensity.copy()
    for p in bands:  # band heights in AU in proportion to their amounts, the main band 0.3 AU
        prof = emg(t + lag, p.rt, p.sigma, p.tau)
        y += 0.3 * p.intensity / top * prof / prof.max()
    bump_rt = 0.5 * (bands[0].rt + bands[1].rt)
    y += _g(t, 0.8, 0.5) + _g(t, bump_rt, 0.01, 0.12)
    run.chromatograms = {"UV 260": Chromatogram(t, y, "UV 260", "uv", "AU")}
    if flow is not None:
        tf = np.arange(0.0, 7.0, 0.1)
        run.chromatograms["flow"] = Chromatogram(tf, np.full(tf.size, 1000.0 * flow), "flow",
                                                 "flow", "uL/min")
    return run, bands, bump_rt


def _oligo_method(**acquisition):
    method = Method.load("rda_iprp_neg_oligo")
    method.acquisition.lock_mass_mz = None
    method.deconvolution.max_components = 12
    method.deconvolution.compound_class, method.deconvolution.class_candidates = "ps_dna", ["ps_dna"]
    method.report.plots = False
    for k, v in acquisition.items():
        setattr(method.acquisition, k, v)
    return method


@pytest.fixture(scope="module")
def oligo_result():
    from lcmsdeconv.process import process_run

    run, bands, bump_rt = _oligo_run()
    return process_run(run, _oligo_method(), model_path="comb"), bands, bump_rt


def test_process_run_scopes_the_uv_purity_of_a_synthetic_oligo_run(oligo_result):
    """process_run with the RDa method: the void peak and the UV-only bump stay in the purity
    rows, not counted in the primary (sample) reading; the bands count. The delay is this run's
    estimate (the method sets no volume), with a warning."""
    res, bands, bump_rt = oligo_result
    rows = res.purity["rows"]
    scope = res.purity["scope"]
    assert scope["primary"] == "sample" and scope["delay_from"] == "estimate"
    assert scope["delay_min"] == pytest.approx(-0.12, abs=0.05)
    assert set(scope["readings"]) == {"all", "sample", "ms"}
    assert any("UV-to-MS delay was estimated" in w for w in res.warnings)
    for rt in (0.8, bump_rt):
        row = min(rows, key=lambda r: abs(r["rt"] - rt))
        assert abs(row["rt"] - rt) < 0.05 and not row["counted"]
        assert row["excluded"] in (REASONS["outside"], REASONS["no_ions"])
        assert row["area_pct"] is None
    for p in bands:
        row = min(rows, key=lambda r: abs(r["rt"] - (p.rt - 0.12)))
        assert abs(row["rt"] - (p.rt - 0.12)) < 0.2 and row["counted"]
    assert sum(r["area_pct"] for r in rows if r["counted"]) == pytest.approx(100.0)
    summary = res.summary()
    assert summary["software"]["settings"]["uv_purity_scope"] == "sample"
    json.dumps(summary)  # results.json can be written


def test_the_run_warns_where_the_peak_with_the_most_species_signal_is_not_counted():
    """A solvent_peak event on the main band takes the UV peak with the most species signal out
    of every reading: the run says so."""
    from lcmsdeconv.process import TOP_PEAK_NOT_COUNTED, process_run

    run, bands, _ = _oligo_run()
    main = max(bands, key=lambda p: p.intensity)
    method = _oligo_method()
    method.integration["uv"].timed_events = [
        IntegrationEvent(main.rt - 0.12 - 0.02, "solvent_peak")]  # on the band's UV axis
    res = process_run(run, method, model_path="comb")
    warnings = [w for w in res.warnings if TOP_PEAK_NOT_COUNTED in w]
    assert len(warnings) == 1, res.warnings
    assert "not counted in the UV purity's sample reading" in warnings[0]
    ref = res.uv_scope["reference_peak"]
    row = next(r for r in res.purity["rows"] if r["id"] == ref)
    assert not row["counted"] and "solvent" in row["flags"]


def test_a_window_without_ms_scans_counts_every_uv_peak():
    """An analysis window that holds UV peaks but no MS scans gives the UV purity's scope nothing
    to read (the ion traces outside the window are not the window's): every UV peak in the
    window counts, the run says why, and no UV-to-MS delay is estimated."""
    from lcmsdeconv.process import process_run

    run, _, _ = _oligo_run()
    run.spectra = [s for s in run.spectra if s.rt > 3.6]
    method = _oligo_method()
    method.regions.rt_window = [0.5, 3.4]
    res = process_run(run, method, model_path="comb")
    assert any("(from 0.5 min to 3.4 min) holds no MS scans" in w for w in res.warnings)
    assert ("the UV purity's scope needs MS scans; the analysis window holds none: every UV peak "
            "counts") in res.warnings
    assert not any("UV-to-MS delay" in w for w in res.warnings)
    assert res.uv_scope is None and "scope" not in res.purity and not res.ion_traces
    rows = res.purity["rows"]
    assert len(rows) == 3 and all(r["area_pct"] is not None for r in rows)
    assert sum(r["area_pct"] for r in rows) == pytest.approx(100.0)


def test_reintegrating_the_uv_trace_replaces_its_integration_warnings():
    """The UV integration's warnings follow the trace's table: re-integrated (process.reintegrate,
    the desktop application's re-integrate button) with settings that answer them, they go; with
    the settings that raised them, they come back."""
    import copy

    from lcmsdeconv.process import process_run, reintegrate

    run, _, _ = _oligo_run()
    method = _oligo_method()
    method.integration["uv"].slope_sensitivity = 1.0  # AU/min, far above what the noise needs
    res = process_run(run, method, model_path="comb")
    uv = "UV 260"
    raised = res.integration_warnings[uv]
    assert len(raised) == 1 and "integration's slope threshold" in raised[0]
    assert raised[0] in res.warnings
    others = [w for w in res.warnings if w not in raised]
    fixed = copy.deepcopy(method)
    fixed.integration["uv"].slope_sensitivity = 0.0
    fixed.integration["uv"].slope_noise = "blocks"
    reintegrate(res, uv, fixed)
    assert res.warnings == others and res.integration_warnings[uv] == []
    reintegrate(res, uv)  # the result's own method: the warning again, once
    assert res.warnings == others + raised and res.integration_warnings[uv] == raised


def test_the_delay_follows_the_volume_and_the_file_s_flow():
    """acquisition.uv_ms_delay_ul over the flow: the file's flow-rate trace first (a warning
    where the method's differs by more than 5 %), else the method's; the run's estimate checks
    it. saturation.uv_delay_min, where set, is used instead."""
    from lcmsdeconv.process import uv_delay_setting

    run, _, _ = _oligo_run(flow=0.4)
    uv = run.chromatograms["UV 260"]
    species = [_species(1, 3.0, 4e5)]
    m = _oligo_method(uv_ms_delay_ul=48.0)
    d = uv_delay_setting(m, run, uv, species)
    assert (d["delay_from"], d["flow_from"]) == ("volume", "file")
    assert d["delay_min"] == pytest.approx(-0.048 / 0.4)
    m = _oligo_method(uv_ms_delay_ul=48.0, flow_rate_ml_min=0.3)
    d = uv_delay_setting(m, run, uv, species)
    assert d["flow_from"] == "file" and any("the file's flow rate" in w
                                            for w in d["warnings"])
    del run.chromatograms["flow"]
    d = uv_delay_setting(m, run, uv, species)
    assert (d["flow_from"], d["delay_min"]) == ("method", pytest.approx(-0.16))
    m = _oligo_method(uv_ms_delay_ul=48.0)
    d = uv_delay_setting(m, run, uv, species)  # no flow anywhere: the run's estimate
    assert d["delay_from"] in ("estimate", "none")
    assert any("the flow rate is unknown" in w for w in d["warnings"])
    m.saturation.uv_delay_min = -0.1
    d = uv_delay_setting(m, run, uv, species, estimate=False)
    assert (d["delay_from"], d["delay_min"]) == ("method", -0.1)


def test_the_volume_delay_is_used_and_checked_by_the_estimate():
    from lcmsdeconv.process import process_run

    run, _, _ = _oligo_run(flow=0.4)
    # the bands lead the MS by 0.12 min: 48 uL at 0.4 mL/min; 200 uL is far off
    res = process_run(run, _oligo_method(uv_ms_delay_ul=48.0), model_path="comb")
    scope = res.purity["scope"]
    assert (scope["delay_from"], scope["flow_from"]) == ("volume", "file")
    assert scope["delay_min"] == pytest.approx(-0.12)
    assert not any("UV-to-MS delay" in w for w in res.warnings)
    res = process_run(run, _oligo_method(uv_ms_delay_ul=200.0), model_path="comb")
    assert any("the UV-to-MS delay estimated from this run" in w and "differs from the method's" in w
               for w in res.warnings)


# ----------------------------------------------------------------------------- the UV blank
def _drift(t):
    """A gradient's drift, gentler than the slope threshold (a steeper one leaves the first
    integration no baseline segments: the blank is then not subtracted, for want of them)."""
    return 0.001 * (t - 10.0) + 0.0005 * np.sin(t)


def _system_peaks(t):
    return _g(t, 11.0, 0.004, 0.15) + _g(t, 15.2, 0.003, 0.2)


def test_a_coinciding_blank_is_subtracted():
    """The gradient's drift and two system peaks, common to the sample and the blank (moved by
    0.2 min and offset by the detector's zero): subtracted, the sample's peaks are read on a flat
    baseline, their areas within 1 % of the truth."""
    sample = _trace([(12.5, 0.05), (13.4, 0.2)], extra=lambda t: _drift(t) + _system_peaks(t))
    blank = _trace([], t0=9.0, t1=17.0, base=0.025, seed=5,
                   extra=lambda t: _drift(t - 0.2) + _system_peaks(t - 0.2))
    first = integrate_chromatogram(sample, _uv_settings())
    out, rec = subtract_blank(sample, blank, first.peaks, FWHM)
    assert rec["subtracted"], rec["reason"]
    assert rec["shift_min"] == pytest.approx(0.2, abs=0.005)
    assert rec["offset"] == pytest.approx(0.005, abs=5e-4)
    assert out.meta["blank_subtracted"] and out.time.size == sample.time.size
    tab = integrate_chromatogram(out, _uv_settings())
    for rt, h in ((12.5, 0.05), (13.4, 0.2)):
        assert _by_rt(tab, rt).area == pytest.approx(_area(h), rel=0.01)
    assert not any(abs(p.rt - 11.0) < 0.2 or abs(p.rt - 15.2) < 0.2 for p in tab.peaks)


def test_a_blank_over_the_sample_s_own_span_is_aligned():
    """A blank run by the same LC method spans the sample's time: moved by the shift that aligns
    it (0.2 min), it leaves an end of the sample's trace uncovered. Each shift is judged on the
    baseline segments it covers, so the blank is aligned and subtracted; where it does not reach,
    its level at its end is subtracted, and the trace stays continuous there."""
    sample = _trace([(12.5, 0.05), (13.4, 0.2)], extra=lambda t: _drift(t) + _system_peaks(t))
    blank = _trace([], t0=10.0, t1=16.0, base=0.025, seed=5,
                   extra=lambda t: _drift(t - 0.2) + _system_peaks(t - 0.2))
    first = integrate_chromatogram(sample, _uv_settings())
    out, rec = subtract_blank(sample, blank, first.peaks, FWHM)
    assert rec["subtracted"], rec["reason"]
    assert rec["shift_min"] == pytest.approx(0.2, abs=0.005)
    assert rec["uncovered_min"] == pytest.approx(rec["shift_min"], abs=2 * DT)
    assert "it does not reach 0.20 min of the analysed span" in rec["reason"]
    tab = integrate_chromatogram(out, _uv_settings())
    for rt, h in ((12.5, 0.05), (13.4, 0.2)):
        assert _by_rt(tab, rt).area == pytest.approx(_area(h), rel=0.01)
    t, y = out.time, out.intensity
    edge = blank.time[-1] - rec["shift_min"]  # the moved blank's end on the sample's axis
    before = np.median(y[(t > edge - 0.1) & (t <= edge)])
    after = np.median(y[(t > edge) & (t <= edge + 0.1)])
    assert abs(after - before) < 1e-3  # the blank's level (0.03 AU with the offset) is no step


@pytest.mark.parametrize("t0, t1", [(10.0, 16.0 - DT), (10.0 + DT, 16.0)])
def test_an_aligned_blank_one_point_shorter_is_subtracted(t0, t1):
    """A blank aligned with the sample but a point shorter at either end is subtracted unmoved."""
    sample = _trace([(12.5, 0.05), (13.4, 0.2)], extra=lambda t: _drift(t) + _system_peaks(t))
    blank = _trace([], t0=t0, t1=t1, base=0.025, seed=5,
                   extra=lambda t: _drift(t) + _system_peaks(t))
    first = integrate_chromatogram(sample, _uv_settings())
    out, rec = subtract_blank(sample, blank, first.peaks, FWHM)
    assert rec["subtracted"], rec["reason"]
    assert rec["shift_min"] == 0.0 and rec["uncovered_min"] < 0.005
    assert "does not reach" not in rec["reason"]
    assert "on all 5 of the sample's baseline segments" in rec["reason"]


@pytest.mark.parametrize("t0, t1", [(10.0, 14.5), (10.0, 11.3), (11.6, 13.0), (12.0, 16.0)])
def test_a_blank_over_part_of_the_span_is_not_subtracted(t0, t1):
    """A blank recorded over part of the sample's analysed span cannot show that it coincides with
    all of the sample's baseline: it is not subtracted, however well the part it covers agrees,
    and the reason says so. Only the shift may leave an end of the span uncovered."""
    sample = _trace([(12.5, 0.05), (13.4, 0.2)], extra=lambda t: _drift(t) + _system_peaks(t))
    blank = _trace([], t0=t0, t1=t1, base=0.025, seed=5,
                   extra=lambda t: _drift(t) + _system_peaks(t))
    first = integrate_chromatogram(sample, _uv_settings())
    out, rec = subtract_blank(sample, blank, first.peaks, FWHM)
    assert not rec["subtracted"]
    assert "was not recorded over the sample's analysed span (10.00-16.00 min)" in rec["reason"]
    assert out is sample and not out.meta.get("blank_subtracted")


def test_a_blank_that_covers_the_analysis_window_is_compared_within_it():
    """The analysed span is the analysis window where one is set: a blank recorded over the window
    (not over the whole run) is compared there, and subtracted where it coincides."""
    sample = _trace([(12.5, 0.05), (13.4, 0.2)], extra=lambda t: _drift(t) + _system_peaks(t))
    blank = _trace([], t0=10.0, t1=14.5, base=0.025, seed=5,
                   extra=lambda t: _drift(t) + _system_peaks(t))
    window = (10.0, 14.4)
    first = integrate_chromatogram(sample.sliced(*window), _uv_settings())
    out, rec = subtract_blank(sample, blank, first.peaks, FWHM, window)
    assert rec["subtracted"], rec["reason"]
    assert rec["shift_min"] == 0.0 and rec["uncovered_min"] < 0.005
    tab = integrate_chromatogram(out.sliced(*window), _uv_settings())
    for rt, h in ((12.5, 0.05), (13.4, 0.2)):
        assert _by_rt(tab, rt).area == pytest.approx(_area(h), rel=0.01)
    assert not any(abs(p.rt - 11.0) < 0.2 for p in tab.peaks)


def test_a_blank_moved_off_a_segment_names_the_segments_it_was_compared_on():
    """Moved by 0.45 min, a blank recorded over the sample's span leaves the sample's last
    baseline segment uncovered: the reason names the segments compared out of the sample's."""
    sample = _trace([(12.5, 0.05), (13.4, 0.2)], extra=lambda t: _drift(t) + _system_peaks(t))
    blank = _trace([], t0=10.0, t1=16.0, base=0.025, seed=5,
                   extra=lambda t: _drift(t - 0.45) + _system_peaks(t - 0.45))
    first = integrate_chromatogram(sample, _uv_settings())
    out, rec = subtract_blank(sample, blank, first.peaks, FWHM)
    assert rec["subtracted"], rec["reason"]
    assert rec["shift_min"] == pytest.approx(0.45, abs=0.005) and rec["segments"] == 4
    assert "on 4 of the sample's 5 baseline segments" in rec["reason"]
    assert "it does not reach 0.45 min of the analysed span" in rec["reason"]


def test_the_blank_sentence_names_the_minutes_it_does_not_reach():
    from lcmsdeconv.report.html import uv_blank_sentence

    rec = {"subtracted": True, "file": "blank.csv", "shift_min": 0.2,
           "max_deviation_noise": 1.2, "uncovered_min": 0.2}
    assert "it does not reach 0.20 min of the analysed span" in uv_blank_sentence(rec)
    rec["uncovered_min"] = 0.0
    assert "does not reach" not in uv_blank_sentence(rec)


def test_a_peak_s_tail_is_no_departure_from_the_blank():
    """A tailing peak (exponentially modified, its tail as long as its width) runs on above the
    baseline after the integration ends it: the blank has nothing to match that stretch, which is
    left out of the test; a lasting difference after a peak is not."""
    from lcmsdeconv.synth.chromatography import emg

    tailing = lambda t: 0.2 * emg(t, 13.0, FWHM / 2.3548, 0.1)  # noqa: E731
    sample = _trace([(11.5, 0.05), (14.6, 0.04)], extra=lambda t: _drift(t) + tailing(t))
    blank = _trace([], t0=9.0, t1=17.0, seed=5, extra=_drift)
    first = integrate_chromatogram(sample, _uv_settings())
    out, rec = subtract_blank(sample, blank, first.peaks, FWHM)
    assert rec["subtracted"], rec["reason"]
    assert rec["tails_min"] > 0.1
    step = lambda t: 0.002 * (t > 13.5)  # noqa: E731  (the blank lacks a lasting rise)
    sample = _trace([(11.5, 0.05), (14.6, 0.04)], extra=lambda t: _drift(t) + tailing(t) + step(t))
    first = integrate_chromatogram(sample, _uv_settings())
    out, rec = subtract_blank(sample, blank, first.peaks, FWHM)
    assert not rec["subtracted"]


def test_a_blank_that_departs_from_the_baseline_is_not_subtracted():
    """A system peak the blank holds and the sample does not: the blank is not the sample's
    baseline; the sample's trace is kept, and the record says where it departs."""
    sample = _trace([(12.5, 0.05), (13.4, 0.2)], extra=_drift)
    blank = _trace([], t0=9.0, t1=17.0, seed=5,
                   extra=lambda t: _drift(t) + _g(t, 14.6, 0.004, 0.15))
    first = integrate_chromatogram(sample, _uv_settings())
    out, rec = subtract_blank(sample, blank, first.peaks, FWHM)
    assert out is sample and not rec["subtracted"]
    assert "departs from the sample's baseline" in rec["reason"]
    assert rec["at_min"] == pytest.approx(14.6, abs=0.2)
    assert rec["max_deviation_noise"] > rec["tolerance_noise"]


def test_process_run_subtracts_a_blank_file_or_says_why_not(tmp_path):
    """A blank given as a CSV trace (process_run's uv_blank, the method's acquisition.uv_blank):
    the corrected trace is integrated and kept, and results.json records the decision; one that
    cannot be read is recorded as such, with a warning."""
    from lcmsdeconv.process import process_run

    run, bands, _ = _oligo_run()
    # the bands as Gaussian UV peaks 0.12 min ahead of the MS, on the blank's drift
    drift = lambda t: 0.0005 * t + 0.0003 * np.sin(2.0 * t)  # noqa: E731
    run.chromatograms["UV 260"] = _trace(
        [(0.8, 0.3, 0.04)] + [(p.rt - 0.12, 0.3 * p.intensity / bands[-1].intensity)
                              for p in bands], t0=0.5, t1=6.5, base=0.02, extra=drift)
    blank = _trace([(0.8, 0.3, 0.04)], t0=0.3, t1=6.7, base=0.021, seed=7, extra=drift)
    path = tmp_path / "blank.csv"
    np.savetxt(path, np.c_[blank.time, blank.intensity], delimiter=",",
               header="time,absorbance", comments="")
    res = process_run(run, _oligo_method(), model_path="comb", uv_blank=str(path))
    rec = res.summary()["uv_blank"]
    assert rec["subtracted"] and rec["file"] == "blank.csv", rec
    assert res.chromatograms["UV 260"].meta.get("blank_subtracted")
    assert not any("UV blank" in w for w in res.warnings)
    res = process_run(run, _oligo_method(uv_blank=str(tmp_path / "missing.mzML")),
                      model_path="comb")
    assert not res.uv_blank["subtracted"] and "could not be read" in res.uv_blank["reason"]
    assert any(w.startswith("UV blank not subtracted") for w in res.warnings)
    assert not res.chromatograms["UV 260"].meta.get("blank_subtracted")


# ------------------------------------------------------------------------- the command line
def _write_small_run(tmp_path):
    from lcmsdeconv.io.mzml_writer import write_mzml
    from lcmsdeconv.synth.chromatography import generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    cfg = SynthConfig(classes=[ClassConfig("peptide", (12000.0, 20000.0))], mode="rplc",
                      polarity=1, adduct_max_lambda=0.03)
    run, _ = generate_run(cfg, np.random.default_rng(5), n_peaks=1, rt_range=(0.5, 1.3),
                          scan_rate_hz=1.0)
    path = tmp_path / "small.mzML"
    write_mzml(run, path)
    return path


def test_the_command_line_sets_the_analysis_window_and_the_blank(tmp_path):
    from click.testing import CliRunner

    from lcmsdeconv.cli import main

    path = _write_small_run(tmp_path)
    t = np.arange(0.0, 2.0, 1 / 600)
    uv = tmp_path / "uv.csv"
    np.savetxt(uv, np.c_[t, 0.01 + _g(t, 0.9, 0.2)], delimiter=",")
    blank = tmp_path / "blank.csv"
    np.savetxt(blank, np.c_[t, 0.01 + 0.0 * t], delimiter=",")
    method = Method.load("rplc_pos_protein")
    method.deconvolution.max_components, method.deconvolution.model = 8, "comb"
    meth = tmp_path / "m.yaml"
    method.to_yaml(meth)
    out = tmp_path / "out"
    r = CliRunner().invoke(main, ["process", str(path), "--method", str(meth), "--out", str(out),
                                  "--no-report", "--uv-csv", str(uv), "--uv-blank", str(blank),
                                  "--rt-window", "0.6", "none"])
    assert r.exit_code == 0, r.output
    summary = json.loads((out / "results.json").read_text(encoding="utf-8"))
    assert summary["rt_window"] == [0.6, None]
    assert summary["uv_blank"]["file"] == "blank.csv"
    r = CliRunner().invoke(main, ["process", str(path), "--method", str(meth), "--out",
                                  str(tmp_path / "bad"), "--rt-window", "1.2", "0.6"])
    assert r.exit_code != 0 and "rt_window" in r.output


def test_a_method_file_names_a_blank_in_its_own_folder(tmp_path, monkeypatch):
    """A relative acquisition.uv_blank names a file in the method file's folder, whatever the
    working directory; the outputs name the blank by its file name only."""
    from pathlib import Path

    from click.testing import CliRunner

    from lcmsdeconv.cli import main

    path = _write_small_run(tmp_path)
    t = np.arange(0.0, 2.0, 1 / 600)
    uv = tmp_path / "uv.csv"
    np.savetxt(uv, np.c_[t, 0.01 + _g(t, 0.9, 0.2)], delimiter=",")
    folder = tmp_path / "methods"
    folder.mkdir()
    np.savetxt(folder / "blank.csv", np.c_[t, 0.01 + 0.0 * t], delimiter=",")
    method = Method.load("rplc_pos_protein")
    method.deconvolution.max_components, method.deconvolution.model = 8, "comb"
    method.acquisition.uv_blank = "blank.csv"
    method.to_yaml(folder / "m.yaml")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    meth = Path("..") / "methods" / "m.yaml"  # the method file, relative to the working directory
    blank = Method.load(meth).acquisition.uv_blank
    assert Path(blank).is_absolute() and Path(blank).resolve() == (folder / "blank.csv").resolve()
    r = CliRunner().invoke(main, ["process", str(path), "--method", str(meth), "--out", "out",
                                  "--no-report", "--uv-csv", str(uv)])
    assert r.exit_code == 0, r.output
    text = (work / "out" / "results.json").read_text(encoding="utf-8")
    rec = json.loads(text)["uv_blank"]
    assert rec["file"] == "blank.csv" and "could not be read" not in rec["reason"], rec
    assert str(folder) not in text
    # a method set in code (not read from a file) reads a relative path from the working
    # directory, as --uv-blank does
    assert Method.from_dict(method.to_dict()).acquisition.uv_blank == "blank.csv"


# ------------------------------------------------------------------- an attached UV file
def test_an_attached_uv_file_is_the_uv_processing_reads(tmp_path):
    """A UV file attached to the run (--uv-csv, the web page's UV file) is the trace processing
    integrates and regions are found on, over the file's own UV traces and whatever
    acquisition.uv_channel names; it is put first, a file trace named UV is kept (the attached
    one is then "UV (CSV)"), and one attached again replaces it. Without it, the channel's
    trace, else the first."""
    from lcmsdeconv.core.model import Run
    from lcmsdeconv.features.regions import _source_chromatogram
    from lcmsdeconv.io.mzml import ATTACHED_UV_NAME, attach_uv_csv
    from lcmsdeconv.views import run_chromatograms

    t = np.arange(0.0, 2.0, 0.01)
    own = {"UV": Chromatogram(t, _g(t, 0.5, 0.1), "UV", "uv", "AU"),
           "UV1": Chromatogram(t, _g(t, 0.7, 0.1), "UV1", "uv", "AU"),
           "flow": Chromatogram(t, 0.0 * t + 300.0, "flow", "flow", "uL/min")}
    run = Run([], dict(own))
    assert run.processing_uv() is own["UV"] and run.processing_uv("UV1") is own["UV1"]
    assert run.processing_uv("missing") is own["UV"] and Run([]).processing_uv() is None
    path = tmp_path / "uv.csv"
    np.savetxt(path, np.c_[t, _g(t, 1.2, 0.2)], delimiter=",", header="time,absorbance",
               comments="")
    ch = attach_uv_csv(run, path)
    assert ch.name == ATTACHED_UV_NAME and ch.meta["attached"] and ch.unit == "AU"
    assert list(run.chromatograms) == [ATTACHED_UV_NAME, "UV", "UV1", "flow"]
    assert run.chromatograms["UV"] is own["UV"]  # the file's own trace is kept
    for channel in (None, "UV", "UV1", "missing"):
        assert run.processing_uv(channel) is ch
    assert _source_chromatogram(run, "uv", None) is ch
    shown = {c["name"]: c.get("attached", False) for c in run_chromatograms(run)}
    assert shown == {ATTACHED_UV_NAME: True, "UV": False, "UV1": False, "flow": False}
    again = attach_uv_csv(run, path)
    assert [c.name for c in run.uv_traces()] == [ATTACHED_UV_NAME, "UV", "UV1"]
    assert run.processing_uv("UV1") is again
    bare = Run([], {"UV1": own["UV1"]})
    assert attach_uv_csv(bare, path).name == "UV" and list(bare.chromatograms) == ["UV", "UV1"]


def test_process_run_integrates_the_attached_uv_file_over_the_run_s_own(tmp_path, oligo_result):
    """A run with a UV trace of its own, named by acquisition.uv_channel, and a UV file
    attached: the attached trace is integrated and kept, the run's own is not."""
    from lcmsdeconv.io.mzml import attach_uv_csv
    from lcmsdeconv.process import process_run

    run, _bands, _bump = _oligo_run()
    own = run.chromatograms["UV 260"]
    path = tmp_path / "uv.csv"
    np.savetxt(path, np.c_[own.time, 2.0 * own.intensity], delimiter=",",
               header="time,absorbance", comments="")
    attach_uv_csv(run, path)
    res = process_run(run, _oligo_method(uv_channel="UV 260"), model_path="comb")
    assert res.chromatograms["UV"].meta.get("attached")
    assert "UV" in res.peak_tables and "UV 260" not in res.peak_tables
    assert "UV 260" not in res.chromatograms
    first = oligo_result[0].peak_tables["UV 260"]
    biggest = max(first.peaks, key=lambda p: p.area)
    twice = max(res.peak_tables["UV"].peaks, key=lambda p: p.area)
    assert twice.area == pytest.approx(2.0 * biggest.area, rel=0.02)
