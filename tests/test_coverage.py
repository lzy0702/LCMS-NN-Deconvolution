"""Spectrum coverage and the unexplained signals (lcmsdeconv.features.coverage): the explained
share, the charge read from resolved isotopes or from a charge-state series, the guards against
reading a finer comb at a lower charge, the kind of each signal and the run's figure."""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pytest

from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.features import coverage as C
from lcmsdeconv.nn.grid import LogMzGrid

STEP = 2e-5


def _poisson(mass: float, n: int = 8) -> list[float]:
    lam = mass / 1800.0
    return [math.exp(-lam) * lam ** k / math.factorial(k) for k in range(n)]


def _comb(grid: LogMzGrid, inst: InstrumentModel, mass: float, z: int, amp: float = 1.0,
          n_iso: int = 8) -> np.ndarray:
    """A resolved isotope envelope of ``mass`` at charge ``z`` on the grid (monoisotopic first)."""
    mz = grid.mz
    y = np.zeros(grid.size)
    for k, w in enumerate(_poisson(mass, n_iso)):
        c = (mass + k * C.ISOTOPE_SPACING) / z + grid.carrier
        sd = float(inst.fwhm(c)) / 2.3548
        y += amp * w * np.exp(-0.5 * ((mz - c) / sd) ** 2)
    return y


def _envelope(grid: LogMzGrid, mass: float, charges: range, apex_z: float,
              amp: float = 1.0) -> np.ndarray:
    """An unresolved protein: one smooth peak per charge state, about an apex charge."""
    mz = grid.mz
    y = np.zeros(grid.size)
    for z in charges:
        c = mass / z + grid.carrier
        sd = 3.0 / z
        w = math.exp(-0.5 * ((z - apex_z) / 3.0) ** 2)
        y += amp * w * np.exp(-0.5 * ((mz - c) / sd) ** 2)
    return y


def _record(grid, observed, residual, inst=None, **kw):
    return C.coverage_record(observed, residual, grid, noise_sigma=1e-4,
                             fwhm=None if inst is None else inst.fwhm, **kw)


# ------------------------------------------------------------------ explained share
def test_explained_share_is_what_the_fit_took_away():
    grid = LogMzGrid(300.0, 1500.0, STEP, 1)
    inst = InstrumentModel(resolution=30000.0)
    a = _comb(grid, inst, 3000.0, 3)
    b = _comb(grid, inst, 2500.0, 2, amp=0.1)
    rec = _record(grid, a + b, b, inst)
    sig = (a + b) > C.SIGNAL_SNR * 1e-4
    want = 100.0 * (a + b)[sig].sum() - 100.0 * b[sig].sum()
    assert rec["explained_pct"] == pytest.approx(want / (a + b)[sig].sum(), abs=0.5)
    assert rec["unexplained_pct"] == pytest.approx(100.0 - rec["explained_pct"])
    assert rec["dropped_pct"] == 0.0
    # the one thing left is the weaker species, read at its charge and mass
    assert rec["n_signals"] == 1
    s = rec["signals"][0]
    assert s["z"] == 2 and s["mass_from"] == "isotopes"
    assert s["mass"] == pytest.approx(2500.0, abs=2500.0 * STEP + 0.005)
    assert s["fitted_share"] < 0.2


def test_dropped_share_is_a_share_of_the_signal():
    grid = LogMzGrid(300.0, 1500.0, STEP, 1)
    inst = InstrumentModel(resolution=30000.0)
    a = _comb(grid, inst, 3000.0, 3)
    rec = _record(grid, a, np.zeros_like(a), inst, dropped_intensity=0.25 * a[a > 1e-3].sum())
    assert rec["explained_pct"] == pytest.approx(100.0)
    assert rec["dropped_pct"] == pytest.approx(25.0, abs=0.5)
    assert rec["signals"] == []


def test_an_empty_spectrum_has_no_shares():
    grid = LogMzGrid(300.0, 1500.0, STEP, 1)
    z = np.zeros(grid.size)
    rec = _record(grid, z, z)
    assert rec["observed"] == 0.0 and rec["explained_pct"] is None and rec["signals"] == []
    assert C.run_coverage([{"region": 1, **rec}]) is None
    assert C.run_coverage([]) is None


# ------------------------------------------------------------------ the charge readers
@pytest.mark.parametrize("mass, z, pol", [(3000.0, 3, 1), (500.0, 1, 1), (5000.0, 4, -1),
                                          (3000.0, 6, 1)])
def test_isotope_spacing_reads_charge_and_monoisotopic_mass(mass, z, pol):
    grid = LogMzGrid(200.0, 2000.0, STEP, pol)
    inst = InstrumentModel(resolution=60000.0)
    y = _comb(grid, inst, mass, z)
    rec = _record(grid, y, y, inst)
    assert rec["explained_pct"] == pytest.approx(0.0, abs=1e-9)
    s = rec["signals"][0]
    # z = 6 is not read as 3 (every other tooth, with a tooth in each valley) nor as 12 (every
    # tooth with an empty position between each two)
    assert (s["z"], s["mass_from"]) == (z, "isotopes")
    # the mass is read at the lightest tooth's apex bin: within a bin of the grid
    assert s["mass"] == pytest.approx(mass, abs=mass * STEP + 0.005)
    # its m/z is its strongest tooth's
    teeth = [(mass + k * C.ISOTOPE_SPACING) / z + grid.carrier for k in range(8)]
    assert min(abs(s["mz"] - t) for t in teeth) < 0.02


def test_teeth_closer_than_the_peak_width_are_not_read():
    """At a resolution that cannot separate a z = 16 comb, the residual's bumps read no charge
    from isotope spacing (no z = 2 or z = 8 from the lumps)."""
    grid = LogMzGrid(200.0, 2000.0, STEP, 1)
    inst = InstrumentModel(resolution=8000.0)
    y = _comb(grid, inst, 12000.0, 16, n_iso=14)
    rec = _record(grid, y, y, inst)
    assert all(s["mass_from"] != "isotopes" for s in rec["signals"])


def test_an_unresolved_protein_is_read_from_its_charge_state_series():
    grid = LogMzGrid(400.0, 2500.0, STEP, 1)
    mass = 15000.0
    y = _envelope(grid, mass, range(9, 25), 15.0)
    rec = _record(grid, y, y, InstrumentModel(resolution=8000.0), max_signals=5)
    s = rec["signals"][0]
    assert s["mass_from"] == "series"
    assert s["mass"] == pytest.approx(mass, abs=3.0)
    assert set(range(12, 19)) <= set(s["charges"])
    assert s["z"] in range(14, 17)
    # its states are one signal, holding nearly all of the residual
    assert s["pct"] > 90.0


def test_a_missing_species_beside_a_fitted_one_is_listed():
    """What the fit left is a whole species: it is listed with its mass; the fitted species'
    small remainder (a template a little off) stands on the fit and is told apart."""
    grid = LogMzGrid(300.0, 2000.0, STEP, 1)
    inst = InstrumentModel(resolution=60000.0)
    main = _comb(grid, inst, 3000.0, 3)
    missed = _comb(grid, inst, 2871.5, 3, amp=0.08)
    observed = main + missed
    residual = missed + 0.03 * main          # the fit explained 97 % of the main species
    rec = _record(grid, observed, residual, inst)
    by_mass = {round(s["mass"]): s for s in rec["signals"] if s["mass"] is not None}
    assert 2872 in by_mass or 2871 in by_mass
    s = by_mass.get(2872) or by_mass[2871]
    assert s["fitted_share"] < C.ON_FIT_SHARE
    rest = [x for x in rec["signals"] if x is not s]
    assert all(x["fitted_share"] >= C.ON_FIT_SHARE for x in rest)


def test_the_list_keeps_the_strongest_above_the_share():
    grid = LogMzGrid(300.0, 2000.0, STEP, 1)
    inst = InstrumentModel(resolution=60000.0)
    y = sum(_comb(grid, inst, m, 2, amp=a)
            for m, a in ((1200.0, 1.0), (1500.0, 0.5), (1800.0, 0.2), (2100.0, 0.001)))
    rec = _record(grid, y, y, inst, max_signals=2)
    assert [round(s["mass"]) for s in rec["signals"]] == [1200, 1500]
    rec = _record(grid, y, y, inst, max_signals=10, min_share_pct=0.2)
    assert [round(s["mass"]) for s in rec["signals"]] == [1200, 1500, 1800]


# ------------------------------------------------------------------ kinds, species, the run
def test_signal_kind_order():
    assert C.signal_kind({"mass": 1.0, "nearest": {"same": True}, "fitted_share": 0.9}) \
        == "reported"
    assert C.signal_kind({"mass": 1.0, "nearest": {"same": False}, "fitted_share": 0.6}) \
        == "on_fit"
    assert C.signal_kind({"mass": None, "fitted_share": 0.1}) == "unread"
    assert C.signal_kind({"mass": 1.0, "nearest": None, "fitted_share": 0.0}) == "unreported"
    assert set(C.KINDS) == {"unreported", "unread", "on_fit", "reported"}


def _sp(i, mass, rt, pol=1, region=None, mono=None, avg=None):
    return SimpleNamespace(id=i, mass=mass, mass_mono=mono, mass_average=avg, polarity=pol,
                           rt_apex=rt, region_id=region)


def test_attach_species_names_the_nearest_of_the_region():
    regions = [{"region": 3, "polarity": 1, "start": 5.0, "end": 6.0, "rt": 5.5, "signals": [
        {"mass": 12000.4, "mass_from": "isotopes", "fitted_share": 0.0},
        {"mass": 15000.0, "mass_from": "series", "fitted_share": 0.0},
        {"mass": 11561.0, "mass_from": "isotopes", "fitted_share": 0.0},
        {"mass": None, "mass_from": None, "fitted_share": 0.0}]}]
    species = [_sp(1, 12000.0, 5.4, mono=12000.0),
               _sp(2, 15003.0, 5.6, mono=14993.0, avg=15004.5),
               _sp(3, 11561.0, 9.0),                 # another region
               _sp(4, 11561.0, 5.5, pol=-1)]         # another polarity
    C.attach_species(regions, species)
    s1, s2, s3, s4 = regions[0]["signals"]
    assert s1["nearest"]["id"] == 1 and s1["nearest"]["same"] and s1["kind"] == "reported"
    # a series reads an apex: compared with the average mass, within 400 ppm
    assert s2["nearest"]["id"] == 2 and s2["nearest"]["mass"] == 15004.5
    assert s2["nearest"]["same"] and s2["kind"] == "reported"
    assert s3["nearest"]["id"] in (1, 2) and not s3["nearest"]["same"]
    assert s3["kind"] == "unreported"
    assert s4["nearest"] is None and s4["kind"] == "unread"


def test_run_coverage_is_weighted_by_signal():
    regions = [
        {"region": 1, "polarity": 1, "rt": 2.0, "observed": 100.0, "explained_pct": 90.0,
         "unexplained_pct": 10.0, "dropped_pct": 0.0, "signals": [
             {"mz": 800.0, "z": 3, "charges": [3], "mass": 2397.0, "pct": 4.0,
              "kind": "unreported", "nearest": None}]},
        {"region": 2, "polarity": 1, "rt": 4.0, "observed": 300.0, "explained_pct": 50.0,
         "unexplained_pct": 50.0, "dropped_pct": 4.0, "signals": [
             {"mz": 900.0, "z": 2, "charges": [2], "mass": 1797.0, "pct": 9.0,
              "kind": "unreported", "nearest": None},
             {"mz": 950.0, "z": None, "charges": [], "mass": None, "pct": 20.0,
              "kind": "unread"}]},
        {"region": 3, "polarity": 1, "rt": 6.0, "observed": 0.0, "explained_pct": None,
         "unexplained_pct": None, "dropped_pct": None, "signals": []}]
    run = C.run_coverage(regions)
    assert run["n_regions"] == 2 and run["observed"] == 400.0
    assert run["explained_pct"] == pytest.approx(60.0)
    assert run["unexplained_pct"] == pytest.approx(40.0)
    assert run["dropped_pct"] == pytest.approx(3.0)
    assert run["worst"] == {"region": 2, "polarity": 1, "rt": 4.0, "unexplained_pct": 50.0}
    assert run["n_signals"] == 3 and run["n_unreported"] == 2
    assert [u["mass"] for u in run["unreported"]] == [1797.0, 2397.0]
    assert run["unreported"][0]["region"] == 2


# ------------------------------------------------------------------ end to end
def test_impurities_the_fit_left_out_are_listed_as_unreported():
    """A synthetic protein with two impurities of about 4 % each (-438 and -324 Da), deconvolved
    with one component per spectrum: the two are not reported, and the unexplained signals name
    their masses; the run's judgements say so."""
    from lcmsdeconv import judgements as J
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.process import process_run
    from lcmsdeconv.synth.chromatography import generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    method = Method.load("rplc_pos_protein")
    res = float(method.instrument.resolution)
    cfg = SynthConfig(classes=[ClassConfig("peptide", (12000.0, 20000.0))], mode="rplc",
                      polarity=1, adduct_max_lambda=0.03, resolution_range=(res, res))
    run, truth = generate_run(cfg, np.random.default_rng(5), n_peaks=1, rt_range=(0.5, 1.6),
                              scan_rate_hz=1.0)
    method.deconvolution.max_components = 1
    for k in method.integration:
        method.integration[k].slope_sensitivity = 1.0
    result = process_run(run, method, model_path="comb")

    missed = [c.mass for c, share in truth.peaks[0].members
              if c.kind == "impurity" and share > 0.03 and abs(c.meta.get("delta", 0)) > 100
              and not any(abs(s.mass - c.mass) < 3.0 for s in result.species)]
    assert len(missed) == 2
    cov = result.spectrum_coverage
    assert cov is not None and cov["n_regions"] >= 1
    assert 50.0 < cov["explained_pct"] < 95.0
    listed = [u["mass"] for u in cov["unreported"]]
    for m in missed:
        assert any(abs(x - m) < 3.0 for x in listed), (m, listed)
    # what the judgements and the summary carry
    summary = result.summary()
    assert summary["spectrum_coverage"]["n_unreported"] == cov["n_unreported"]
    codes = {j["code"]: j for j in J.run_judgements(result)}
    assert "RUN_COVERAGE" in codes
    unrep = codes["RUN_UNREPORTED_SIGNALS"]
    assert unrep["level"] == "warn" and unrep["params"]["n"] == cov["n_unreported"]
