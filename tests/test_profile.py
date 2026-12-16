"""Vendor-thresholded profile scans: sample widths, interpolation, region sums, grid views."""

import numpy as np

from lcmsdeconv.core.model import Run, Spectrum
from lcmsdeconv.core.profile import (
    gap_mask,
    profile_on_axis,
    profiles_on_union,
    sample_widths,
    scan_points,
    union_cover,
)
from lcmsdeconv.nn.grid import LogMzGrid, spectrum_to_grid


def _segments(starts, n=7, spacing=0.002, height=1000.0):
    """Short profile segments of ``n`` points (a Gaussian peak each), gaps between them."""
    mz, y = [], []
    for s in starts:
        x = s + spacing * np.arange(n)
        mz.append(x)
        y.append(height * np.exp(-0.5 * ((x - x.mean()) / (1.5 * spacing)) ** 2))
    return np.concatenate(mz), np.concatenate(y)


def test_widths_follow_the_midpoint_rule_on_a_continuous_axis():
    u = np.log(1000.0 + 0.002 * np.arange(200))
    w = sample_widths(u)
    g = np.diff(u)
    # interior samples stand for half the distance to each neighbour
    assert np.allclose(w[1:-1], 0.5 * (g[:-1] + g[1:]))
    # the two ends stand for their own spacing, not half of it
    assert np.isclose(w[0], g[0]) and np.isclose(w[-1], g[-1])


def test_a_segment_edge_does_not_stand_for_the_gap_beside_it():
    mz, _ = _segments([1000.0, 1003.0, 1010.0])
    u = np.log(mz)
    w = sample_widths(u)
    own = np.median(np.diff(u[:7]))
    # every sample, the edges included, stands for about its own spacing
    assert np.all(w < 1.5 * own) and np.all(w > 0.5 * own)
    gaps = gap_mask(mz)
    assert gaps.sum() == 2 and gaps[6] and gaps[13]


def test_an_isolated_sample_takes_the_local_spacing():
    mz, _ = _segments([1000.0, 1010.0])
    mz = np.sort(np.concatenate([mz, [1005.0]]))
    w = sample_widths(np.log(mz))
    own = np.median(np.diff(np.log(mz[:7])))
    assert 0.5 * own < w[7] < 1.5 * own


def test_resampling_a_thresholded_scan_keeps_its_area():
    mz, y = _segments([1000.0, 1004.0, 1009.0])
    g = LogMzGrid(990.0, 1020.0, 2e-5, 1)
    out = g.resample_profile(mz, y)
    u = np.log(mz - g.carrier)
    # the grid holds the scan's own area (intensity x width), not the gaps' worth
    area_scan = float(np.sum(y * sample_widths(u)))
    assert np.isclose(out.sum() * g.step, area_scan, rtol=1e-6)
    # nothing is written between the segments
    between = (g.mz > 1000.02) & (g.mz < 1003.99)
    assert out[between].max() == 0.0


def test_profile_on_axis_is_zero_inside_gaps_and_outside_the_scan():
    mz, y = _segments([1000.0, 1004.0])
    axis = np.array([999.0, 1000.006, 1002.0, 1004.006, 1006.0])
    v = profile_on_axis(axis, mz, y)
    assert v[0] == 0.0 and v[2] == 0.0 and v[4] == 0.0
    assert np.isclose(v[1], np.interp(1000.006, mz, y))
    assert np.isclose(v[3], np.interp(1004.006, mz, y))


def test_region_sum_neither_ramps_across_gaps_nor_drops_points():
    # scan A has a peak at 1002 where scan B has a gap; B has one at 1006 where A has a gap
    a_mz, a_y = _segments([1000.0, 1002.0, 1010.0])
    b_mz, b_y = _segments([1000.0, 1006.0, 1010.0])
    frames = [Spectrum(a_mz, a_y.astype(np.float32), 1.0, 1, is_profile=True),
              Spectrum(b_mz, b_y.astype(np.float32), 1.01, 1, is_profile=True)]
    run = Run(frames)
    s = run.sum_frames(frames)
    # every point either scan measured is on the summed axis
    assert np.all(np.isin(a_mz, s.mz)) and np.all(np.isin(b_mz, s.mz))
    # A's peak is A's alone (B holds nothing in its gap), B's peak is B's alone
    for x, y0 in zip(a_mz[7:14], a_y[7:14]):
        assert np.isclose(s.intensity[np.searchsorted(s.mz, x)], y0, rtol=1e-5)
    for x, y0 in zip(b_mz[7:14], b_y[7:14]):
        assert np.isclose(s.intensity[np.searchsorted(s.mz, x)], y0, rtol=1e-5)
    assert len(s.meta["frames"]) == 2


def test_grid_view_of_a_region_is_the_sum_of_its_scans_grid_views():
    rng = np.random.default_rng(3)
    frames = []
    for k in range(5):
        starts = np.sort(rng.uniform(1000.0, 1050.0, 12))
        mz, y = _segments(starts, height=float(rng.uniform(500, 2000)))
        frames.append(Spectrum(mz, y.astype(np.float32), 1.0 + 0.01 * k, 1, is_profile=True))
    run = Run(frames)
    s = run.sum_frames(frames)
    grid, observed, _sigma = spectrum_to_grid(s.mz, s.intensity, 1, frames=s.meta["frames"])
    ref = np.zeros(grid.size)
    for f in frames:
        ref += grid.resample_profile(f.mz, f.intensity)
    assert np.allclose(observed, ref)
    # same total area as the scans themselves
    areas = sum(float(np.sum(f.intensity * sample_widths(grid.mz_to_u(f.mz)))) for f in frames)
    assert np.isclose(observed.sum() * grid.step, areas, rtol=1e-5)


def test_frames_on_one_axis_sum_point_by_point():
    ax = 1000.0 + 0.002 * np.arange(300)
    frames = [Spectrum(ax.copy(), np.full(300, float(k + 1), np.float32), 1.0 + 0.01 * k, 1,
                       is_profile=True) for k in range(3)]
    s = Run(frames).sum_frames(frames)
    assert s.mz.size == 300 and np.allclose(s.intensity, 6.0)
    grid, observed, _ = spectrum_to_grid(s.mz, s.intensity, 1, frames=s.meta["frames"])
    assert np.allclose(observed, grid.resample_profile(s.mz, s.intensity))


def test_isolated_first_and_last_points_stand_for_their_own_spacing():
    # one point, a long gap, peaks, a long gap, one point
    mz = np.concatenate([[1000.0], 1005.0 + 0.004 * np.arange(7), 1010.0 + 0.004 * np.arange(7),
                         [1020.0]])
    u = np.log(mz)
    own = np.median(np.diff(u[1:8]))
    w = sample_widths(u)
    assert np.all(w < 1.5 * own)
    gaps = gap_mask(mz)
    assert gaps[0] and gaps[-1]


def test_short_segments_among_gaps_keep_their_own_spacing():
    d = 4e-6
    idx = np.sort(np.concatenate([np.arange(0, 20000, 12), np.arange(1, 20000, 12)]))
    u = np.log(1000.0) + d * idx  # two-point segments: gaps are half the spacings
    assert np.allclose(np.median(sample_widths(u)), d, rtol=0.05)
    assert gap_mask(np.exp(u)).sum() == np.count_nonzero(np.diff(idx) > 1)


def test_scans_on_shifted_axes_keep_every_point_in_their_sum():
    """Scans calibrated one by one sit a fraction of a ppm apart: their sum keeps every point
    each measured, and the scans' own spacing is read from the scans, not from the union."""
    from lcmsdeconv.deconv.coelution import FrameStack

    rng = np.random.default_rng(5)
    base = 1000.0 + 0.004 * np.arange(5000)
    frames = []
    for k in range(20):
        ax = base * (1.0 + rng.uniform(-1.0, 1.0) * 1e-6)
        keep = (np.arange(5000) % 50) < 7 + k % 3  # 7- to 9-point segments, scan by scan
        keep[2500] = True  # and one isolated point
        y = np.where(keep, 100.0, 0.0)
        frames.append(Spectrum(ax[keep], y[keep].astype(np.float32), 1.0 + 0.01 * k, 1,
                               is_profile=True))
    s = Run(frames).sum_frames(frames)
    assert all(np.all(np.isin(f.mz, s.mz)) for f in frames)
    near = np.abs(s.mz - base[2500]) < 0.002
    assert near.any() and s.intensity[near].max() > 0.9 * 100.0
    # the union is much denser than a scan; the stack still knows the scans' spacing
    assert np.median(np.diff(s.mz)) < 0.2 * 0.004
    assert abs(FrameStack(frames).spacing(1000.0, 1010.0) - 0.004) < 2e-4


def test_unresolved_envelopes_survive_scans_on_shifted_axes():
    """A protein whose isotopes are not resolved, in scans whose axes differ by +-1 ppm: the
    continuity test reads the summed raw view at one scan's point density and keeps it."""
    from lcmsdeconv.chem.adducts import AdductLibrary, AdductState
    from lcmsdeconv.chem.classes import class_isotope_pattern
    from lcmsdeconv.chem.instrument import InstrumentModel
    from lcmsdeconv.deconv.oracle import OraclePredictor
    from lcmsdeconv.deconv.pipeline import DeconvParams, deconvolve_spectrum
    from lcmsdeconv.synth.charge import charge_distribution
    from lcmsdeconv.synth.render import ComponentInstance, Scene, build_sticks, render_profile
    from lcmsdeconv.synth.spec import Compound

    mass = 17017.34
    inst = InstrumentModel("tof", 30000)
    rng = np.random.default_rng(21)
    pat = class_isotope_pattern(mass, "peptide")
    comp = Compound(mass, "peptide", pat.shifted(mass - pat.average_mass), name="x")
    cd = charge_distribution(mass, "peptide", "denatured", 1, rng)
    ci = ComponentInstance(comp, 1e6, cd, {z: {AdductState(): 1.0} for z in cd})
    lib = AdductLibrary.from_mode("rplc", 1, max_per_type=2, max_total=2)
    sticks = build_sticks(Scene([ci], 1, lib))
    base = inst.profile_axis(500, 4000)
    frames = []
    for k in range(8):
        ax = base * (1.0 + rng.uniform(-1.0, 1.0) * 1e-6)
        y = render_profile(sticks, ax, inst) * np.exp(-0.5 * ((k - 3.5) / 2.0) ** 2)
        y = y + np.abs(rng.normal(0, 3.0, ax.size))
        keep = y > 9.0
        frames.append(Spectrum(ax[keep], y[keep].astype(np.float32), 1.0 + 0.01 * k, 1,
                               is_profile=True))
    summed = Run(frames).sum_frames(frames)
    params = DeconvParams(compound_class="peptide", adduct_mode="rplc", adduct_include=("Na",),
                          adduct_exclude=("K", "NH4"), adduct_max_total=2)
    fr = deconvolve_spectrum(summed, OraclePredictor(sticks, LogMzGrid(polarity=1)), params, inst)
    top = max(fr.components, key=lambda c: c.intensity)
    assert abs(top.mass - mass) < 1.0 and len(top.charges) > 10


def _random_scans(rng, n_scans=6):
    """Scans of short segments and isolated points on axes a fraction of a ppm apart, some
    unsorted, one empty and one of a single point."""
    base = 1000.0 + 0.002 * np.arange(4000)
    scans = []
    for k in range(n_scans):
        ax = base * (1.0 + rng.uniform(-1.0, 1.0) * 1e-6)
        keep = rng.random(base.size) < 0.02
        keep = np.convolve(keep, np.ones(5), mode="same") > 0
        keep[rng.integers(0, base.size, 5)] = True  # isolated points
        y = rng.uniform(0.0, 5e6, base.size)
        y[rng.random(base.size) < 0.2] = 0.0  # real scans hold zero samples too
        x, v = ax[keep], y[keep]
        if k == 1:
            order = rng.permutation(x.size)
            x, v = x[order], v[order]
        scans.append((x, v))
    scans.append((np.zeros(0), np.zeros(0)))
    scans.append((np.array([1003.0]), np.array([7.0])))
    return scans


def test_union_sum_equals_the_scans_read_one_by_one():
    rng = np.random.default_rng(11)
    scans = _random_scans(rng)
    # every scan's points, and points in between (in gaps, outside every scan)
    axis = np.unique(np.concatenate([x for x, _ in scans] + [np.linspace(998.0, 1010.0, 6001)]))
    ref = sum(profile_on_axis(axis, x, v) for x, v in scans)
    got = profiles_on_union(scans, axis)
    # equal to rounding: the sweep's cumulative sums carry terms of order y * x / spacing
    np.testing.assert_allclose(got, ref, rtol=1e-7, atol=1e-8 * ref.max())
    # where no scan holds a piece or a point the sum is exactly nothing, and never negative
    covered = sum(profile_on_axis(axis, x, np.ones(x.size)) for x, _ in scans) > 0
    assert covered.any() and not covered.all()
    assert np.all(got[~covered] == 0.0) and got.min() >= 0.0


def _cover_scan_by_scan(scans, axis):
    """Per step of ``axis``: does some scan, read alone, hold a piece at the step's first end."""
    out = np.zeros(max(axis.size - 1, 0), dtype=bool)
    for mz, y in scans:
        x, _v = scan_points(mz, y)
        if x.size < 2:
            continue
        piece = ~gap_mask(x)
        k = np.searchsorted(x, axis[:-1], side="right") - 1
        ok = (k >= 0) & (k < x.size - 1)
        out[ok] |= piece[k[ok]]
    return out


def test_union_cover_marks_the_steps_some_scan_measured():
    """The steps of the union axis inside some scan's piece: per-scan offsets, an unsorted scan,
    a repeated m/z, isolated points, an empty scan and one of a single point."""
    rng = np.random.default_rng(17)
    scans = _random_scans(rng)
    x, v = scans[0]
    order = np.argsort(x)
    x, v = x[order], v[order]
    i = x.size // 2
    scans[0] = (np.insert(x, i + 1, x[i]), np.insert(v, i + 1, v[i] + 10.0))
    axis = np.unique(np.concatenate([a for a, _ in scans]))
    cover = union_cover(scans, axis)
    assert cover.dtype == bool and cover.shape == (axis.size - 1,)
    np.testing.assert_array_equal(cover, _cover_scan_by_scan(scans, axis))
    assert cover.any() and not cover.all()
    # between two points of the union the scans hold something exactly where a step is covered
    mid = 0.5 * (axis[:-1] + axis[1:])
    ones = [(a, np.ones(a.size)) for a, _ in scans]
    held = sum(profile_on_axis(mid, a, b) for a, b in ones)
    np.testing.assert_array_equal(held > 0, cover)
    both = np.unique(np.concatenate([axis, mid]))
    total = profiles_on_union(ones, both)
    np.testing.assert_array_equal(total[np.searchsorted(both, mid)] > 0, cover)
    # counted a share of the pieces at a time: the same flags
    from lcmsdeconv.core import profile

    small = profile.UNION_SLICE
    try:
        profile.UNION_SLICE = 50
        np.testing.assert_array_equal(union_cover(scans, axis), cover)
    finally:
        profile.UNION_SLICE = small
    # no scans, no steps
    assert not union_cover([], axis).any()
    assert union_cover(scans, axis[:1]).size == 0 and union_cover(scans, axis[:0]).size == 0


def test_union_cover_leaves_centroided_peaks_alone():
    """A centroided scan in a sum: its peaks are points of the union, with nothing measured
    either side of them unless a profile scan's piece spans the step."""
    prof = Spectrum(1000.0 + 0.002 * np.arange(50), np.full(50, 5.0, dtype=np.float32), 1.0, 1,
                    is_profile=True)
    cent = Spectrum(np.array([999.5, 1000.0301, 1001.0]), np.array([7.0, 9.0, 3.0], np.float32),
                    1.01, 1, is_profile=False)
    frames = [prof, cent]
    s = Run(frames).sum_frames(frames)
    axis = np.asarray(s.mz, dtype=float)
    cover = union_cover([(f.mz, f.intensity) for f in frames if f.is_profile is not False], axis)
    k = int(np.searchsorted(axis, 1000.0301))
    assert cover[k - 1] and cover[k]  # inside the profile scan's segment
    assert not cover[0] and not cover[-1]  # the centroided peaks outside it stand alone
    assert int(np.count_nonzero(cover)) == 50  # the 49 pieces, one of them split in two


def test_a_large_region_is_summed_slice_by_slice_to_the_same_values():
    """Above ``one_pass`` pieces the sweep runs on slices of the axis (its working memory is a
    slice's): the same sum to rounding, exact zeros where nothing lies, whatever the slices."""
    rng = np.random.default_rng(13)
    scans = _random_scans(rng)
    axis = np.unique(np.concatenate([x for x, _ in scans] + [np.linspace(998.0, 1010.0, 6001)]))
    whole = profiles_on_union(scans, axis)
    ref = sum(profile_on_axis(axis, x, v) for x, v in scans)
    covered = sum(profile_on_axis(axis, x, np.ones(x.size)) for x, _ in scans) > 0
    for pieces in (1, 7, 300, 10 ** 9):
        got = profiles_on_union(scans, axis, one_pass=0, slice_pieces=pieces)
        np.testing.assert_allclose(got, ref, rtol=1e-7, atol=1e-8 * ref.max())
        assert np.all(got[~covered] == 0.0) and got.min() >= 0.0
    # one slice holding everything is the single sweep itself
    np.testing.assert_array_equal(
        profiles_on_union(scans, axis, one_pass=0, slice_pieces=10 ** 9), whole)
    # two pieces and a slice for each
    x, v = np.array([1000.0, 1000.01, 1000.02]), np.array([1.0, 2.0, 4.0])
    np.testing.assert_allclose(profiles_on_union([(x, v)], x, one_pass=0, slice_pieces=1), v,
                               rtol=1e-9)


def test_a_repeated_mz_is_read_once_not_as_an_infinite_slope():
    """A converted file can write one m/z twice: the zero-width piece between the two must not
    turn the rest of the sum into NaN."""
    rng = np.random.default_rng(12)
    scans = _random_scans(rng, 3)
    x, v = scans[0]
    order = np.argsort(x)
    x, v = x[order], v[order]
    i = x.size // 2
    x = np.insert(x, i + 1, x[i])
    v = np.insert(v, i + 1, v[i] + 1000.0)
    scans[0] = (x, v)
    axis = np.unique(np.concatenate([a for a, _ in scans]))
    got = profiles_on_union(scans, axis)
    assert np.all(np.isfinite(got))
    ref = sum(profile_on_axis(axis, a, b) for a, b in scans)
    np.testing.assert_allclose(got, ref, rtol=1e-7, atol=1e-8 * ref.max())
    # the repeated point is read at the mean of its two values, by both readers
    alone = profile_on_axis(np.array([x[i]]), x, v)[0]
    assert np.isclose(alone, v[i] + 500.0)
    frames = [Spectrum(a, b.astype(np.float32), 1.0 + 0.01 * k, 1, is_profile=True)
              for k, (a, b) in enumerate(scans) if a.size]
    s = Run(frames).sum_frames(frames)
    assert np.all(np.isfinite(s.intensity))


def test_axes_a_few_ppm_apart_are_not_added_index_by_index():
    """Two scans of one ion, calibrated 8 ppm apart, with as many points each: the sum must keep
    the ion where both scans put it, not on the first scan's axis."""
    def scan(shift_ppm):
        ax = (1499.0 + 0.01 * np.arange(200)) * (1.0 + shift_ppm * 1e-6)
        y = 1e5 * np.exp(-0.5 * ((ax - 1500.0) / 0.02) ** 2)
        return Spectrum(ax, y.astype(np.float32), 1.0, 1, is_profile=True)

    frames = [scan(0.0), scan(8.0)]
    s = Run(frames).sum_frames(frames)
    assert s.mz.size == 400
    sel = np.abs(s.mz - 1500.0) < 0.1
    centroid = float(np.sum(s.mz[sel] * s.intensity[sel]) / np.sum(s.intensity[sel]))
    assert abs(centroid - 1500.0) < 1e-6 * 1500.0


def test_mixed_profile_and_centroided_scans_are_gridded_scan_by_scan():
    """However the sum is labelled - after its largest scan, here a centroided one - a profile
    scan is resampled and a centroided one drawn, each on its own."""
    from lcmsdeconv.chem.instrument import InstrumentModel

    ax = 1199.9 + 0.005 * np.arange(40)
    prof = Spectrum(ax, (1e5 * np.exp(-0.5 * ((ax - 1200.0) / 0.01) ** 2)).astype(np.float32),
                    1.0, 1, is_profile=True)
    cmz = np.linspace(1150.0, 1250.0, 60)
    cent = Spectrum(cmz, np.full(60, 50.0, np.float32), 1.01, 1, is_profile=False)
    frames = [prof, cent]
    s = Run(frames).sum_frames(frames)
    assert s.is_profile is False  # labelled after the scan with the most points
    inst = InstrumentModel("tof", 30000.0)
    grid, observed, _ = spectrum_to_grid(s.mz, s.intensity, 1, is_profile=s.is_profile,
                                         instrument=inst, frames=s.meta["frames"])
    ref = grid.resample_profile(prof.mz, prof.intensity) + grid.render_centroids(cent.mz,
                                                                                cent.intensity, inst)
    np.testing.assert_allclose(observed, ref, rtol=1e-9, atol=1e-9)


def test_points_a_rounding_error_apart_are_one_point():
    """Two m/z values one ulp apart make a piece whose slope the sweep cannot cancel."""
    x = 1000.0 + 0.002 * np.arange(40)
    v = 1e6 * np.exp(-0.5 * ((x - x.mean()) / 0.01) ** 2)
    x2 = np.insert(x, 21, np.nextafter(x[20], np.inf))
    v2 = np.insert(v, 21, 0.5 * v[20])  # a second reading, a rounding error further
    axis = np.unique(np.concatenate([x2, x + 1e-4]))
    got = profiles_on_union([(x2, v2), (x + 1e-4, v)], axis)
    ref = profile_on_axis(axis, x2, v2) + profile_on_axis(axis, x + 1e-4, v)
    np.testing.assert_allclose(got, ref, rtol=1e-7, atol=1e-8 * ref.max())


def test_a_scan_written_twice_is_resampled_as_once():
    """resample_profile reads a repeated m/z as the other readers do: once, at the mean of its
    values. A zero spacing used to make every spacing a gap, and the scan vanished."""
    grid = LogMzGrid(900.0, 1100.0, 2e-5, 1)
    mz, y = _segments([1000.0, 1002.0, 1010.0])
    once = grid.resample_profile(mz, y)
    twice = grid.resample_profile(np.repeat(mz, 2), np.repeat(y, 2))
    np.testing.assert_allclose(twice, once)
    # an isolated point written twice, with two readings
    lone = np.array([1000.5, 1000.5])
    got = grid.resample_profile(np.concatenate([mz, lone]), np.concatenate([y, [500.0, 700.0]]))
    ref = grid.resample_profile(np.concatenate([mz, lone[:1]]), np.concatenate([y, [600.0]]))
    np.testing.assert_allclose(got, ref)


def test_centroided_scans_are_drawn_whatever_the_sum_is_labelled():
    """Scans that are all centroided, on axes a few ppm apart, are drawn with the line shape
    even when the caller leaves the sum labelled a profile (the signature's default)."""
    from lcmsdeconv.chem.instrument import InstrumentModel

    inst = InstrumentModel("tof", 30000.0)
    frames = []
    for k in range(4):
        cmz = np.linspace(1150.0, 1250.0, 50) * (1.0 + 3e-6 * k)
        frames.append(Spectrum(cmz, np.full(50, 100.0, np.float32), 1.0 + 0.01 * k, 1,
                               is_profile=False))
    s = Run(frames).sum_frames(frames)
    grid, observed, _ = spectrum_to_grid(s.mz, s.intensity, 1, instrument=inst,
                                         frames=s.meta["frames"])
    ref = sum(grid.render_centroids(f.mz, f.intensity, inst) for f in frames)
    np.testing.assert_allclose(observed, ref, rtol=1e-9, atol=1e-9)
