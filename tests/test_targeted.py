"""The targeted search for a further charge state: from one state that resolved isotope spacing
fixes, the scans' recorded points at the next state's predicted isotope positions are counted
against control positions between them."""
import numpy as np
import pytest

from lcmsdeconv.chem.adducts import PROTON_MASS
from lcmsdeconv.chem.classes import class_isotope_pattern
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.core.method import Method
from lcmsdeconv.core.model import Run, Species, Spectrum
from lcmsdeconv.deconv.coelution import FrameStack
from lcmsdeconv.deconv.decode import Candidate, refine_candidate_masses
from lcmsdeconv.deconv.targeted import further_states, reference_trace, state_evidence
from lcmsdeconv.features.charge_check import ISO, check_charge_states
from lcmsdeconv.process import _deconv_params

INST = InstrumentModel("orbitrap", 140000.0, mz_ref=200.0)
MASS = 5162.25
N_SCANS = 15
AXIS = np.arange(1200.0, 2700.0, 0.002)
ELUTES = np.exp(-0.5 * ((np.arange(N_SCANS) - 7.0) / 2.0) ** 2)
FLOOR = 45.0  # the level below which a scan records nothing


def _envelope(mass, z):
    pat = class_isotope_pattern(mass, "dna")
    avg = float((pat.abundances * pat.masses).sum() / pat.abundances.sum())
    return (pat.masses - avg + mass - z * PROTON_MASS) / z, pat.abundances / pat.abundances.max()


def _scans(states, spikes=0, seed=0):
    """Thresholded scans of the species at ``states`` (charge -> height), each state eluting as
    ELUTES, with ``spikes`` recorded noise points per scan at random m/z."""
    rng = np.random.default_rng(seed)
    scans = []
    for k in range(N_SCANS):
        y = np.zeros_like(AXIS)
        for z, height in states.items():
            centres, rel = _envelope(MASS, z)
            sig = float(INST.fwhm(centres.mean())) / 2.3548
            for c, h in zip(centres, height * ELUTES[k] * rel):
                a, b = np.searchsorted(AXIS, [c - 5 * sig, c + 5 * sig])
                y[a:b] += h * np.exp(-0.5 * ((AXIS[a:b] - c) / sig) ** 2)
        y[rng.integers(0, AXIS.size, spikes)] += 1.5 * FLOOR
        y[y < FLOOR] = 0.0
        scans.append(Spectrum(AXIS, y, 10.0 + 0.02 * k, -1, is_profile=True))
    return scans


def _neutral(z):
    centres, rel = _envelope(MASS, z)
    return (centres[rel >= 0.3] + PROTON_MASS) * z


def test_a_state_near_the_recording_floor_is_found_by_its_count():
    stack = FrameStack(_scans({3: 1000.0, 2: 70.0}, spikes=40))
    neutral = _neutral(3)
    ref = reference_trace(stack, neutral, 3, -PROTON_MASS, INST.fwhm)
    rec = state_evidence(stack, neutral, 2, -PROTON_MASS, INST.fwhm, ref)
    # a few single-scan points, on the tall isotope peaks of the scans at the apex
    assert rec["found"] and 3 <= rec["hits"] < 0.5 * rec["slots"]
    assert rec["positions"] >= 2 and rec["expected"] < 1.0 and rec["apex"] > 1.0
    # nothing at z = 4: its positions hold no more points than any others
    assert not state_evidence(stack, neutral, 4, -PROTON_MASS, INST.fwhm, ref)["found"]
    found = further_states(stack, neutral, 3, -PROTON_MASS, INST.fwhm, (1200.0, 2700.0))
    assert set(found) == {2}
    # a state the caller rules out is not searched, and the search stops at the scan range
    assert further_states(stack, neutral, 3, -PROTON_MASS, INST.fwhm, (1200.0, 2700.0),
                          skip={2}) == {}
    assert further_states(stack, neutral, 3, -PROTON_MASS, INST.fwhm, (1200.0, 2000.0)) == {}


def test_points_at_one_position_or_in_crowded_scans_are_no_state():
    neutral = _neutral(3)
    # another ion on one of the predicted positions, eluting with the species
    scans = _scans({3: 1000.0})
    spot = (neutral[2] - 2 * PROTON_MASS) / 2
    for k, s in enumerate(scans):
        if ELUTES[k] > 0.3:
            s.intensity[np.searchsorted(AXIS, spot)] = 3 * FLOOR
    stack = FrameStack(scans)
    ref = reference_trace(stack, neutral, 3, -PROTON_MASS, INST.fwhm)
    rec = state_evidence(stack, neutral, 2, -PROTON_MASS, INST.fwhm, ref)
    assert rec["hits"] >= 3 and rec["positions"] == 1 and not rec["found"]
    # scans that hold points everywhere (not thresholded): the count is not made
    full = [Spectrum(AXIS, s.intensity + 1.0, s.rt, -1, is_profile=True)
            for s in _scans({3: 1000.0, 2: 70.0})]
    stack = FrameStack(full)
    ref = reference_trace(stack, neutral, 3, -PROTON_MASS, INST.fwhm)
    assert state_evidence(stack, neutral, 2, -PROTON_MASS, INST.fwhm, ref) is None


def _gate(scans, **kw):
    y = np.sum([s.intensity for s in scans], axis=0)
    return refine_candidate_masses([Candidate(MASS, 1.0, {3})], AXIS, y, -1, noise_sigma=1.0,
                                   compound_class="dna", resolution=50000.0, instrument=INST,
                                   profile=True, frames=FrameStack(scans), **kw)


def test_the_gate_passes_a_candidate_with_a_state_the_search_finds():
    scans = _scans({3: 1000.0, 2: 70.0}, spikes=40)
    # one voted state is no species by default
    assert _gate(scans) == []
    (c,) = _gate(scans, targeted_search=True)
    assert c.gate_charges == {2, 3} and c.charges == {2, 3} and not c.single_charge
    assert set(c.targeted) == {2} and c.targeted[2]["found"] and c.relaxed
    assert abs(c.mass - MASS) < 0.5
    # without a second state in the scans the candidate stays out
    assert _gate(_scans({3: 1000.0}, spikes=40), targeted_search=True) == []


ORBI = InstrumentModel("orbitrap", 140000.0, mz_ref=200.0)
RUN_MASS, RT = 5000.0, 5.0
OFFSETS = (np.arange(7) - 3) * ISO
HEIGHTS = np.array([0.35, 0.7, 1.0, 0.9, 0.6, 0.3, 0.12])
RUN_AXIS = np.arange(600.0, 2000.0, 0.002)
TIMES = np.round(np.arange(4.0, 6.0001, 0.02), 4)


def _run(states, extra=()):
    """A thresholded negative-mode run: the species at ``states`` (charge -> strength) eluting
    at RT, plus ``extra`` ions ((m/z, height, apex time))."""
    def peaks(y, mz, height, sigma=0.006):
        for c, h in zip(np.atleast_1d(mz), np.atleast_1d(height)):
            a, b = np.searchsorted(RUN_AXIS, [c - 6 * sigma, c + 6 * sigma])
            y[a:b] += h * np.exp(-0.5 * ((RUN_AXIS[a:b] - c) / sigma) ** 2)

    spectra = []
    for i, t in enumerate(TIMES):
        y = np.zeros(RUN_AXIS.size)
        for z, k in states.items():
            peaks(y, (RUN_MASS + OFFSETS) / z - PROTON_MASS,
                  1e6 * k * HEIGHTS * np.exp(-0.5 * ((t - RT) / 0.05) ** 2))
        peaks(y, [610.0, 1990.0], [2e3, 2e3])
        for mz, h, apex in extra:
            peaks(y, mz, 1e6 * h * np.exp(-0.5 * ((t - apex) / 0.05) ** 2))
        keep = y > 1.0
        spectra.append(Spectrum(RUN_AXIS[keep], y[keep].astype(np.float32), float(t), -1, 1,
                                f"scan={i}", i, True))
    return Run(spectra, {}, "synthetic", "")


def _species(charges):
    y = np.exp(-0.5 * ((TIMES - RT) / 0.05) ** 2)
    return Species(id=1, mass=RUN_MASS, mass_type="average", polarity=-1,
                   compound_class="ps_rna", time=TIMES.copy(), intensity=y,
                   charges=dict(charges), confirmed_charges=None, mass_average=RUN_MASS)


def test_the_isotope_peak_test_confirms_a_sparse_state_by_its_count():
    # z = 3 just above the level a scan records: its two tallest isotope peaks in three scans
    run = _run({4: 1.0, 3: 1.3e-6})
    s = _species({4: 100.0, 3: 1.0})
    check_charge_states([s], run, ORBI)
    st = s.charge_check["states"][3]
    assert st["status"] == "not confirmed" and s.listed_charges() == [4]
    out = check_charge_states([s], run, ORBI, targeted=True)
    st = s.charge_check["states"][3]
    assert st["status"] == "confirmed" and st["by"] == "targeted search"
    assert st["targeted"]["hits"] >= 3 and st["targeted"]["positions"] >= 2
    assert s.listed_charges() == [3, 4] and out["states_by_targeted_search"] == 1
    # another ion on one predicted position is no state, and a state recorded throughout that
    # fails on its heights is not counted
    spot = (RUN_MASS + OFFSETS[2]) / 3 - PROTON_MASS
    for run, charges in ((_run({4: 1.0}, extra=[(spot, 5e-6, RT)]), {4: 100.0, 3: 1.0}),
                         (_run({4: 1.0, 3: 0.0}, extra=[((RUN_MASS + OFFSETS[k]) / 3 - PROTON_MASS,
                                                         0.2 * (1 + (k % 2) * 4), RT)
                                                        for k in range(7)]), {4: 100.0, 3: 30.0})):
        s = _species(charges)
        check_charge_states([s], run, ORBI, targeted=True)
        assert s.charge_check["states"][3]["status"] == "not confirmed"


def test_the_setting_reaches_the_gate_and_is_checked():
    m = Method.load("orbitrap_iprp_neg_oligo")
    assert m.deconvolution.targeted_charge_search is False
    assert _deconv_params(m).targeted_search is False
    m.deconvolution.targeted_charge_search = True
    assert _deconv_params(m).targeted_search is True
    assert Method.from_dict(m.to_dict()).deconvolution.targeted_charge_search is True
    d = m.to_dict()
    d["deconvolution"]["targeted_charge_search"] = "yes"
    with pytest.raises(ValueError, match="targeted_charge_search must be true or false"):
        Method.from_dict(d)
