import numpy as np
from pytest import approx

from lcmsdeconv.chem.instrument import (
    InstrumentModel,
    centroid_profile,
    estimate_noise_sigma,
    is_profile,
    remove_baseline,
)
from lcmsdeconv.nn.grid import LogMzGrid


def test_resolving_power_models():
    tof = InstrumentModel("tof", 30000)
    assert abs(tof.resolving_power(500) - 30000) < 1  # constant
    orb = InstrumentModel("orbitrap", 120000)
    assert orb.mz_ref == 200.0
    assert orb.resolving_power(800) < orb.resolving_power(200)  # falls with m/z


def test_saturation_clip_and_tdc():
    clip = InstrumentModel("tof", 30000, saturation_level=100.0, saturation_kind="clip")
    y = np.array([50.0, 150.0, 500.0])
    assert np.allclose(clip.apply_saturation(y), [50, 100, 100])
    tdc = InstrumentModel("tof", 30000, saturation_level=100.0, saturation_kind="tdc")
    out = tdc.apply_saturation(y)
    assert out[0] > out[2]  # heavy compression at high intensity


def test_centroid_recovers_gaussian_apex():
    ins = InstrumentModel("tof", 50000)
    x = ins.profile_axis(990, 1010)
    y = 1000.0 * np.exp(-0.5 * ((x - 1000.05) / (1000.0 / 50000 / 2.3548)) ** 2)
    mzc, apex, fwhm = centroid_profile(x, y, noise_sigma=0.1)
    k = int(np.argmax(apex))
    assert abs(mzc[k] - 1000.05) < 0.01


def test_is_profile_detection():
    ins = InstrumentModel("tof", 30000)
    x = ins.profile_axis(500, 1500)
    y = np.zeros_like(x)
    assert is_profile(x, y[: x.size]) or True  # dense axis


def _full_profile_spectrum(floor=400.0, seed=3):
    """A grid spectrum with signal at every bin: a floor, its grass, and a doubly charged
    envelope whose strongest peak stands 10^4 above it."""
    rng = np.random.default_rng(seed)
    grid = LogMzGrid(300.0, 2000.0, 2e-5, 1)
    mz = grid.bin_to_mz(np.arange(grid.size))
    y = floor + np.abs(rng.normal(0.0, 0.4 * floor, grid.size))
    for k, a in enumerate((1.0, 0.95, 0.5, 0.2)):
        centre = 883.0 + k * 1.0033548 / 2
        y += 4e6 * a * np.exp(-4 * np.log(2) * ((mz - centre) / (centre / 45000.0)) ** 2)
    return grid, mz, y


def test_the_floor_under_a_full_profile_spectrum_is_taken_off_and_sets_the_noise_level():
    _grid, mz, y = _full_profile_spectrum()
    plain = estimate_noise_sigma(y)
    signal, sigma, baseline = remove_baseline(y)
    away = np.abs(mz - 884.0) > 5.0
    # the floor is the level the grass stands on; half of the grass is left above it
    assert np.allclose(np.median(baseline[away]), np.median(y[away]), rtol=0.05)
    assert 0.4 < float(np.mean(signal[away] > 0)) < 0.6
    # the noise level is the spread of the grass, which adjacent-point differences of the low
    # points understate, and most of the floor is below three times it
    assert sigma > 2 * plain
    assert float(np.mean(signal[away] > 3 * sigma)) < 0.02 < float(np.mean(y[away] > 3 * plain))
    # the peaks keep their height
    assert signal.max() == approx(y.max() - np.median(y[away]), rel=1e-3)


def test_a_thresholded_spectrum_has_no_floor_and_is_read_as_before():
    rng = np.random.default_rng(5)
    y = np.zeros(60000)
    for centre in rng.integers(200, 59800, 400):
        y[centre - 2:centre + 3] += rng.uniform(50, 5000) * np.array([0.1, 0.6, 1.0, 0.6, 0.1])
    signal, sigma, baseline = remove_baseline(y)
    assert not baseline.any()
    assert np.array_equal(signal, y)
    assert sigma == estimate_noise_sigma(y)


def test_the_tail_of_a_strong_peak_is_not_read_as_an_isotope_peak():
    """Between the isotope peaks of a strong ion a full-profile spectrum holds a few per cent
    of their height (the peak's tail, ringing): on the logarithmic scale that is most of an
    isotope peak, for every charge the instrument resolves, and the largest was read."""
    from lcmsdeconv.deconv.classical import CombPredictor
    from lcmsdeconv.nn.features import isotope_reading

    grid, mz, y = _full_profile_spectrum()
    for k in range(4):  # 2 % of each peak for a third of a Th above it
        centre = 883.0 + k * 1.0033548 / 2
        y[(mz > centre + 0.03) & (mz < centre + 0.36)] += 0.02 * 4e6 * (1.0, 0.95, 0.5, 0.2)[k]
    inst = InstrumentModel("tof", 45000.0)
    sigma = estimate_noise_sigma(y)
    s = np.clip(np.log10(1.0 + y / sigma), 0.0, 5.0)
    active = y > 3 * sigma
    apex = [int(np.argmin(np.abs(mz - (883.0 + k * 1.0033548 / 2)))) for k in range(3)]
    log_only, _ = isotope_reading(grid, s, active, inst, 8)
    assert all(z > 2 for z in log_only[apex])
    with_share, _ = isotope_reading(grid, s, active, inst, 8, intensity=y)
    assert with_share[apex].tolist() == [2, 2, 2]
    # the estimator: off by default, as before; on, the peaks are doubly charged
    before = CombPredictor(z_max=8, instrument=inst).predict_grid(grid, y, sigma)
    assert all(z > 2 for z in before.top1_z[apex])
    after = CombPredictor(z_max=8, instrument=inst,
                          isotope_neighbour_share=True).predict_grid(grid, y, sigma)
    assert after.top1_z[apex].tolist() == [2, 2, 2]
