"""Regions from mass traces where the ion current opens no peak (``regions.mass_traces``)."""

import numpy as np
import pytest

from lcmsdeconv.core.method import IntegrationSettings, Method
from lcmsdeconv.core.model import Run, Spectrum
from lcmsdeconv.features.regions import find_regions, mass_trace_chromatogram

T = np.arange(0.0, 10.0, 0.02)
MZ = np.array([500.3, 700.3, 900.3])  # a background ion, the main species, a weak species


def _run(weak=((7.0, 1.5e3),), spike_at=None) -> Run:
    """A background ion that is there throughout and carries the ion current's noise, a main
    species at 3 min, and weak species (retention time, height) in a third channel: under the
    ion current's noise each, hundreds of times the noise of their own channel."""
    rng = np.random.default_rng(0)
    back = 2.0e5 + rng.normal(0.0, 2.0e3, T.size)
    main = 5.0e5 * np.exp(-0.5 * ((T - 3.0) / 0.06) ** 2)
    small = np.clip(rng.normal(0.0, 4.0, T.size), 0.0, None)
    for rt, height in weak:
        small = small + height * np.exp(-0.5 * ((T - rt) / 0.06) ** 2)
    if spike_at is not None:
        small[int(round(spike_at / 0.02))] += 5.0e4
    return Run([Spectrum(MZ, np.array([b, m, s]), float(rt), polarity=-1)
                for rt, b, m, s in zip(T, back, main, small)])


def _regions(run, mass_traces):
    return find_regions(run, "tic", -1, integration=IntegrationSettings(peak_width=0.2),
                        min_snr=3.0, min_rel_height=0.001, mass_traces=mass_traces)


def _at(regions, rt):
    return [r for r in regions if r.start <= rt <= r.end]


def test_the_mass_trace_chromatogram_leaves_out_the_background_and_single_scans():
    run = _run(spike_at=5.0)
    chrom = mass_trace_chromatogram(run.frames(-1))
    y = chrom.intensity
    assert chrom.time.size == T.size
    # the band of the weak species, nearly whole; the main species
    assert y[int(round(7.0 / 0.02))] == pytest.approx(1.5e3, rel=0.1)
    assert y[int(round(3.0 / 0.02))] == pytest.approx(5.0e5, rel=0.1)
    # nothing of the background ion (2e5 in every scan), nor of one scan at 5e4
    quiet = (np.abs(T - 3.0) > 0.5) & (np.abs(T - 7.0) > 0.5)
    assert y[quiet].max() < 40.0
    assert mass_trace_chromatogram(run.frames(-1)[:3]) is None


def test_a_species_the_ion_current_shows_no_peak_for_gets_a_region_from_its_mass_trace():
    run = _run()
    plain = _regions(run, 0)
    assert _at(plain, 3.0) and not _at(plain, 7.0)
    assert {r.found_by for r in plain} == {"trace"}

    regions = _regions(run, 10)
    (extra,) = _at(regions, 7.0)
    assert extra.found_by == "mass traces"
    # as narrow as the band: two widths at half height (0.14 min) and the margin either side
    assert 6.6 < extra.start < 6.8 and 7.2 < extra.end < 7.4
    assert [r.found_by for r in _at(regions, 3.0)] == ["trace"]
    # the regions of the ion current are as they were, and ids follow retention time
    assert [(r.start, r.end) for r in regions if r.found_by == "trace"] == \
        [(r.start, r.end) for r in plain]
    assert [r.id for r in regions] == list(range(len(regions)))
    assert all(a.start < b.start for a, b in zip(regions, regions[1:]))


def test_the_tallest_first_up_to_the_limit_and_none_under_the_floors():
    run = _run(weak=((7.0, 1.5e3), (8.5, 1.2e3), (5.5, 300.0)))
    regions = _regions(run, 10)
    # 300 is under 0.1 % of the tallest peak of the mass-trace chromatogram
    assert _at(regions, 7.0) and _at(regions, 8.5) and not _at(regions, 5.5)
    regions = _regions(run, 1)
    assert _at(regions, 7.0) and not _at(regions, 8.5)


def test_a_mass_trace_region_ends_where_the_region_beside_it_begins():
    run = _run(weak=((3.45, 1.5e3),))
    regions = _regions(run, 10)
    (main,) = [r for r in _at(regions, 3.0) if r.found_by == "trace"]
    (extra,) = [r for r in regions if r.found_by == "mass traces"]
    assert extra.start >= main.end and extra.start <= 3.45 <= extra.end


def test_the_setting_is_on_in_the_oligonucleotide_methods_checked_and_reaches_find_regions(monkeypatch):
    from .test_region_pieces import _process

    # on in the bundled oligonucleotide methods, off elsewhere and in a method that does not
    # name it
    for name in ("iprp_neg_oligo", "orbitrap_iprp_neg_oligo", "rda_iprp_neg_oligo"):
        assert Method.load(name).regions.mass_traces is True
    for name in ("qtof_rplc_pos_peptide", "rplc_pos_protein", "polymer_pos", "sec_native"):
        assert Method.load(name).regions.mass_traces is False
    m = Method()
    assert (m.regions.mass_traces, m.regions.max_mass_trace_regions) == (False, 10)
    m = Method.load("orbitrap_iprp_neg_oligo")
    m.regions.mass_traces = False
    _result, calls = _process(monkeypatch, _run(), m)
    assert calls["find_regions"][0][1]["mass_traces"] == 0
    _result, calls = _process(monkeypatch, _run(), Method.load("orbitrap_iprp_neg_oligo"))
    assert calls["find_regions"][0][1]["mass_traces"] == 10
    m = Method.load("orbitrap_iprp_neg_oligo")
    m.regions.mass_traces, m.regions.max_mass_trace_regions = True, 4
    assert Method.from_dict(m.to_dict()).regions.mass_traces is True
    _result, calls = _process(monkeypatch, _run(), m)
    assert calls["find_regions"][0][1]["mass_traces"] == 4
    with pytest.raises(ValueError, match="mass_traces"):
        Method.from_dict({"regions": {"mass_traces": "yes"}})
    for bad in (0, 2.5, True):
        with pytest.raises(ValueError, match="max_mass_trace_regions"):
            Method.from_dict({"regions": {"max_mass_trace_regions": bad}})
