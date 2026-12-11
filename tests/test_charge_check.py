"""The test of charge states: a state is listed as a species' own where the isotope peaks of its
strongest state show there too (where they are not resolved: where its envelope lies on that
state's); it decides what is listed and marked, never an amount. A species left with one state
is marked. And the review interface that is left for later stages."""
import numpy as np
import pytest

from lcmsdeconv.chem.adducts import PROTON_MASS
from lcmsdeconv.chem.classes import class_isotope_pattern
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.core.method import Method
from lcmsdeconv.core.model import Run, Species, Spectrum
from lcmsdeconv.features.annotate import impurity_table
from lcmsdeconv.features.charge_check import (
    ATYPICAL_FLAG,
    ISO,
    NO_SECOND_FLAG,
    check_charge_states,
    check_text,
    confirmed_states,
    envelope_tops,
    flag_no_second_charge_state,
)
from lcmsdeconv.review import (
    ModelReviewer,
    ReviewDecision,
    Reviewer,
    apply_decisions,
    confirmation_report,
    review_items,
    review_status,
)

ORBI = InstrumentModel("orbitrap", 140000.0, mz_ref=200.0)
MASS, RT = 5000.0, 5.0
#: isotope peaks of the species, relative to its average mass, and their heights (one top)
OFFSETS = (np.arange(7) - 3) * ISO
HEIGHTS = np.array([0.35, 0.7, 1.0, 0.9, 0.6, 0.3, 0.12])
AXIS = np.arange(600.0, 2000.0, 0.002)
TIMES = np.round(np.arange(4.0, 6.0001, 0.02), 4)


def _peaks(y, mz, height, sigma=0.006):
    for c, h in zip(np.atleast_1d(mz), np.atleast_1d(height)):
        a, b = np.searchsorted(AXIS, [c - 6 * sigma, c + 6 * sigma])
        y[a:b] += h * np.exp(-0.5 * ((AXIS[a:b] - c) / sigma) ** 2)


def _run(states, heights=HEIGHTS, extra=(), profile=True):
    """A negative-mode run: the species at ``states`` (charge -> relative strength) eluting as a
    peak at RT, plus ``extra`` ions ((m/z, height, apex time), each one peak)."""
    spectra = []
    for i, t in enumerate(TIMES):
        y = np.zeros(AXIS.size)
        for z, k in states.items():
            _peaks(y, (MASS + OFFSETS) / z - PROTON_MASS,
                   1e6 * k * heights * np.exp(-0.5 * ((t - RT) / 0.05) ** 2))
        _peaks(y, [610.0, 1990.0], [2e3, 2e3])  # background ions at the ends of the scan range
        for mz, h, apex in extra:
            _peaks(y, mz, 1e6 * h * np.exp(-0.5 * ((t - apex) / 0.05) ** 2))
        keep = y > 1.0  # thresholded, as a vendor profile
        spectra.append(Spectrum(AXIS[keep], y[keep].astype(np.float32), float(t), -1, 1,
                                f"scan={i}", i, profile))
    return Run(spectra, {}, "synthetic", "")


def _species(charges, confirmed=None):
    y = np.exp(-0.5 * ((TIMES - RT) / 0.05) ** 2)
    return Species(id=1, mass=MASS, mass_type="average", polarity=-1, compound_class="ps_rna",
                   time=TIMES.copy(), intensity=y, charges=dict(charges),
                   confirmed_charges=confirmed, mass_average=MASS)


def test_envelope_tops_counts_tops_that_stand_above_the_dip_before_them():
    assert envelope_tops([0.3, 0.7, 1.0, 0.8, 0.5, 0.2]) == 1
    assert envelope_tops([1.0, 0.6, 0.3, 0.1]) == 1  # a small molecule: tallest first
    assert envelope_tops([0.72, 1.0, 0.75, 0.9, 0.64, 1.0, 0.6, 0.78]) >= 3
    assert envelope_tops([0.5, 1.0, 0.9, 0.95, 0.4]) == 1  # a ripple under the step is no top
    assert envelope_tops([]) == 0


def test_a_state_holding_another_ion_is_listed_apart_and_keeps_its_amount():
    """z = 3-5 are the species; its z = 7 window holds one co-eluting peak of another compound.
    The fit gave z = 7 an amount and the gate passed it: the test does not."""
    other = (MASS - 0.4) / 7 - PROTON_MASS
    run = _run({3: 0.5, 4: 1.0, 5: 0.7}, extra=[(other, 0.5, RT)])
    s = _species({3: 5.0, 4: 10.0, 5: 7.0, 7: 3.0}, {3, 4, 5, 7})
    counts = check_charge_states([s], run, ORBI)
    rec = s.charge_check
    assert rec["status"] == "tested" and rec["reference_charge"] == 4
    assert rec["template_peaks"] == 7 and rec["envelope_tops"] == 1
    assert not rec["atypical_envelope"] and ATYPICAL_FLAG not in s.flags
    assert rec["states"][4]["status"] == "reference"
    for z in (3, 5):
        st = rec["states"][z]
        assert st["status"] == "confirmed" and st["found"] == 1.0
        assert st["shape"] > 0.99 and st["trace_r"] > 0.99 and st["apex"]
    assert rec["states"][7]["status"] == "not confirmed" and rec["states"][7]["reason"]
    assert s.listed_charges() == [3, 4, 5] and s.unconfirmed_charges() == [7]
    assert abs(s.unconfirmed_charge_share() - 3.0 / 25.0) < 1e-12
    assert s.charges == {3: 5.0, 4: 10.0, 5: 7.0, 7: 3.0}  # no amount changes
    assert counts["tested"] == 1 and counts["states_confirmed"] == 2
    assert counts["states_not_confirmed"] == 1 and counts["atypical_envelopes"] == 0
    d = s.to_dict()
    assert d["charges_confirmed"] == [3, 4, 5] and d["charges_unconfirmed"] == [7]
    assert d["charge_check"]["states"]["7"]["status"] == "not confirmed"
    row = impurity_table([s], floor_pct=0.0)[0]
    assert row["charges"] == "3-5" and row["charges_unconfirmed"] == "7"
    assert row["charge_check"] == "isotope peaks, reference z = 4"


def test_a_state_the_gate_left_out_is_listed_where_its_isotope_peaks_show():
    run = _run({3: 0.5, 4: 1.0, 5: 0.7})
    s = _species({3: 5.0, 4: 10.0, 5: 7.0}, {4, 5})
    check_charge_states([s], run, ORBI)
    assert s.charge_check["states"][3]["status"] == "confirmed"
    assert s.listed_charges() == [3, 4, 5] and s.unconfirmed_charges() == []


def test_a_tested_state_carries_a_reading_by_its_strength():
    """Listed only: what a state of this strength would show, and how far the peaks seen and
    missing speak for it against chance. No verdict uses it."""
    def state5(strength=None, extra=()):
        states = {3: 0.5, 4: 1.0}
        if strength is not None:
            states[5] = strength
        s = _species({3: 5.0, 4: 10.0, 5: 7.0}, {3, 4, 5})
        check_charge_states([s], _run(states, extra=extra), ORBI)
        return s.charge_check["states"][5]

    strong = state5(0.7)
    assert strong["status"] == "confirmed" and strong["found"] == 1.0
    assert strong["strength"] > 100 and strong["expected_found"] == 1.0
    assert strong["sure_missing"] == 0 and strong["evidence"] > 20
    # near the floor part of the peaks is under it: the fixed share rejects the state, the
    # reading expects about that many missing and still counts the peaks seen for it
    weak = state5(7e-5)
    assert weak["status"] == "not confirmed" and weak["found"] == 0.4
    assert 1.0 < weak["strength"] < 2.0 and abs(weak["expected_found"] - weak["found"]) < 0.1
    assert weak["sure_missing"] == 0 and 0 < weak["evidence"] < strong["evidence"]
    # a strong state without its tallest peak: the share of peaks found passes, the reading
    # names the peak that could not have been missed
    mz = (MASS + OFFSETS) / 5 - PROTON_MASS
    gap = state5(extra=[(m, 0.7 * h, RT) for i, (m, h) in enumerate(zip(mz, HEIGHTS)) if i != 2])
    assert gap["found"] == 0.8 and gap["sure_missing"] == 1
    assert gap["evidence"] < strong["evidence"]
    # no signal at all: nothing either way
    none = state5()
    assert none["found"] == 0.0 and none["sure_missing"] == 0 and abs(none["evidence"]) < 1.0
    # these scans store too few peaks to tell the instrument's threshold: read by the noise
    assert {strong["reading"], weak["reading"], gap["reading"]} == {"noise floor"}


def _thresholded_run(states, threshold=100.0, drop=()):
    """As ``_run``, the instrument's way: a scan stores a peak whose top passes ``threshold``
    and nothing else, and some 190 noise peaks just above the threshold. ``drop``: (charge,
    isotope peak) left out whatever its height."""
    rng = np.random.default_rng(7)
    centres = np.array([MASS / z - PROTON_MASS for z in range(2, 9)])
    spectra = []
    for i, t in enumerate(TIMES):
        y = np.zeros(AXIS.size)
        for z, k in states.items():
            h = 1e6 * k * HEIGHTS * np.exp(-0.5 * ((t - RT) / 0.05) ** 2)
            ok = h >= threshold
            for zd, j in drop:
                if zd == z:
                    ok[j] = False
            _peaks(y, ((MASS + OFFSETS) / z - PROTON_MASS)[ok], h[ok])
        mz = rng.uniform(620.0, 1980.0, 200)
        mz = mz[np.min(np.abs(mz[:, None] - centres[None, :]), axis=1) > 3.0]
        _peaks(y, mz, threshold * (1.0 + rng.exponential(0.5, mz.size)))
        keep = y > 1.0
        spectra.append(Spectrum(AXIS[keep], y[keep].astype(np.float32), float(t), -1, 1,
                                f"scan={i}", i, True))
    return Run(spectra, {}, "synthetic", "")


def test_thresholded_scans_are_read_scan_by_scan_against_their_own_threshold():
    """The instrument stores a peak whose top passes the scan's threshold. The reading takes
    that threshold off the peaks each scan stores and expects a peak where one of the summed
    scans would store it. Listed only."""
    from lcmsdeconv.features.charge_check import _Scans

    def state5(strength, drop=()):
        s = _species({3: 5.0, 4: 10.0, 5: 7.0}, {3, 4, 5})
        check_charge_states([s], _thresholded_run({3: 0.5, 4: 1.0, 5: strength}, drop=drop), ORBI)
        return s.charge_check["states"][5]

    scans = _Scans(_thresholded_run({4: 1.0}), -1)
    assert scans.thresholded and 100.0 <= scans.threshold(50, 999.0) < 115.0
    assert _Scans(_run({4: 1.0}), -1).threshold(50, 999.0) is None  # too few peaks to tell

    strong = state5(0.7)
    assert strong["status"] == "confirmed" and strong["reading"] == "scan thresholds"
    assert strong["strength"] > 1000 and strong["expected_found"] == 1.0
    assert strong["sure_missing"] == 0 and strong["evidence"] > 20
    # the tallest peak at twice the threshold in the apex scan: the smaller ones are under it
    # in every scan, and the reading expects some of them missing
    weak = state5(2e-4)
    assert weak["reading"] == "scan thresholds" and weak["found"] == 0.8
    assert 1.5 < weak["strength"] < 3.0 and 0.8 < weak["expected_found"] < 1.0
    assert weak["sure_missing"] == 0 and 0 < weak["evidence"] < strong["evidence"]
    # at 1.2 thresholds most scans leave the peaks out: the summed heights read low, the
    # strength is read with that in mind, and the fixed share rejects what the reading expects
    faint = state5(1.2e-4)
    assert faint["status"] == "not confirmed" and faint["found"] == 0.4
    assert 0.9 < faint["strength"] < 1.5 and faint["expected_found"] < weak["expected_found"]
    assert faint["sure_missing"] == 0 and faint["evidence"] > 0
    # a strong state without its tallest peak: no scan could have left it out
    gap = state5(0.7, drop=[(5, 2)])
    assert gap["sure_missing"] == 1 and gap["evidence"] < strong["evidence"]


def test_a_state_whose_trace_peaks_elsewhere_is_not_the_species_own():
    """The right isotope peaks at z = 6, from a compound of the same mass eluting 0.1 min
    later: the heights agree, the trace does not."""
    run = _run({3: 0.5, 4: 1.0})
    late = _run({6: 0.8})
    for a, b in zip(run.spectra, late.spectra):
        shift = int(round(0.1 / 0.02))
        src = late.spectra[max(0, b.index - shift)]
        mz = np.concatenate([a.mz, src.mz])
        inten = np.concatenate([a.intensity, src.intensity])
        o = np.argsort(mz)
        a.mz, a.intensity = mz[o], inten[o]
    s = _species({3: 5.0, 4: 10.0, 6: 4.0}, {3, 4, 6})
    check_charge_states([s], run, ORBI)
    st = s.charge_check["states"][6]
    assert st["status"] == "not confirmed" and "trace" in st["reason"]
    assert s.listed_charges() == [3, 4]


def test_a_reference_envelope_with_two_tops_is_flagged():
    """Two compounds 3 Da apart reported as one species: the reference envelope has two tops."""
    two = np.array([0.5, 1.0, 0.45, 0.3, 0.9, 0.5, 0.2])
    run = _run({3: 0.5, 4: 1.0}, heights=two)
    s = _species({3: 5.0, 4: 10.0}, {3, 4})
    counts = check_charge_states([s], run, ORBI)
    rec = s.charge_check
    assert rec["envelope_tops"] == 2 and rec["atypical_envelope"]
    assert s.flags == [ATYPICAL_FLAG] and counts["atypical_envelopes"] == 1
    assert check_text(rec) == "isotope peaks, reference z = 4; reference envelope has 2 tops"
    # made again, the flag is there once
    check_charge_states([s], run, ORBI)
    assert s.flags == [ATYPICAL_FLAG]


@pytest.mark.parametrize("case, reason", [
    ("centroid", "centroided scans"),
    ("one state", "one charge state"),
    ("no peaks", "no reference state with three isotope peaks on one comb"),
])
def test_where_the_test_cannot_be_made_the_gates_listing_stays(case, reason):
    run = _run({3: 0.5, 4: 1.0}, profile=case != "centroid")
    charges, confirmed = {3: 5.0, 4: 10.0, 7: 3.0}, {3, 4}
    instrument = ORBI
    if case == "one state":
        charges, confirmed = {4: 10.0}, {4}
    elif case == "no peaks":
        run = _run({})
    s = _species(charges, confirmed)
    counts = check_charge_states([s], run, instrument)
    assert s.charge_check["status"] == "untested" and s.charge_check["reason"] == reason
    assert counts["tested"] == 0 and counts["untested"] == 1
    assert s.listed_charges() == sorted(confirmed)
    assert check_text(s.charge_check) == f"not tested: {reason}"
    assert s.flags == []


def test_a_state_that_cannot_be_tested_keeps_the_gates_reading():
    """z = 2 lies above the scan range: not tested, listed because the gate confirmed it; z = 9
    below it and not confirmed by the gate: not listed."""
    run = _run({3: 0.5, 4: 1.0})
    s = _species({2: 4.0, 3: 5.0, 4: 10.0, 9: 1.0}, {2, 3, 4})
    check_charge_states([s], run, ORBI)
    states = s.charge_check["states"]
    assert states[2] == {"status": "untested", "reason": "outside the scan range"}
    assert states[9]["status"] == "untested"
    assert s.listed_charges() == [2, 3, 4] and s.unconfirmed_charges() == [9]


def test_reference_heights_unlike_the_theoretical_pattern_are_marked():
    """One top, every peak on the comb, but the heights fall from the first peak as a small
    molecule's do: not what 5 kDa of the class looks like."""
    falling = np.array([1.0, 0.55, 0.3, 0.15, 0.1, 0.0, 0.0])
    run = _run({3: 0.6, 4: 1.0}, heights=falling)
    s = _species({3: 6.0, 4: 10.0}, {3, 4})
    check_charge_states([s], run, ORBI)
    rec = s.charge_check
    assert rec["method"] == "isotope peaks" and rec["envelope_tops"] == 1
    assert rec["reference_theory"] < 0.8 and rec["atypical_envelope"]
    assert check_text(rec).endswith("reference heights unlike the theoretical pattern")
    assert s.flags == [ATYPICAL_FLAG] and s.listed_charges() == [3, 4]
    # the bell of the class at this mass is like theory
    s = _species({3: 6.0, 4: 10.0}, {3, 4})
    check_charge_states([s], _run({3: 0.6, 4: 1.0}), ORBI)
    assert s.charge_check["reference_theory"] > 0.9 and s.flags == []


# --- where isotope peaks are not resolved: the envelopes

TOF = InstrumentModel("tof", 15000.0)
BIG = 8000.0


def _tof_run(content, counts=False, level=1e4):
    """A negative-mode time-of-flight run of an 8 kDa species: ``content`` lists (charge,
    strength, mass offset) of the class's isotope envelope, each isotope peak M / 15 000 wide.
    ``counts``: whole counts as a counting detector writes them."""
    pat = class_isotope_pattern(BIG, "ps_rna")
    off = pat.masses - pat.average_mass
    ab = pat.abundances / pat.abundances.max()
    spectra = []
    for i, t in enumerate(TIMES):
        y = np.zeros(AXIS.size)
        for z, k, shift in content:
            _peaks(y, (BIG + shift + off) / z - PROTON_MASS,
                   level * k * ab * np.exp(-0.5 * ((t - RT) / 0.05) ** 2),
                   sigma=BIG / 15000.0 / 2.355 / z)
        _peaks(y, [610.0, 1990.0], [50.0, 50.0])
        if counts:
            y = np.round(y)
        keep = y >= 1.0
        spectra.append(Spectrum(AXIS[keep], y[keep].astype(np.float32), float(t), -1, 1,
                                f"scan={i}", i, True))
    return Run(spectra, {}, "synthetic", "")


def _big(charges, confirmed=None):
    y = np.exp(-0.5 * ((TIMES - RT) / 0.05) ** 2)
    return Species(id=2, mass=BIG, mass_type="average", polarity=-1, compound_class="ps_rna",
                   time=TIMES.copy(), intensity=y, charges=dict(charges),
                   confirmed_charges=confirmed, mass_average=BIG)


def test_unresolved_states_are_compared_by_their_envelopes():
    """z = 8-10 are the species. Its z = 12 window holds the envelope of a compound 4 Da
    heavier, its z = 11 window nothing: neither is listed, both keep their amounts."""
    run = _tof_run([(8, 1.0, 0.0), (9, 0.6, 0.0), (10, 0.8, 0.0), (12, 0.5, 4.0)])
    charges = {8: 10.0, 9: 6.0, 10: 8.0, 11: 1.0, 12: 5.0}
    s = _big(charges, {8, 9, 10, 11, 12})
    counts = check_charge_states([s], run, TOF)
    rec = s.charge_check
    assert rec["status"] == "tested" and rec["method"] == "envelopes"
    assert rec["reference_charge"] == 8 and rec["reference_theory"]["agrees"]
    assert not rec["atypical_envelope"] and s.flags == []
    states = rec["states"]
    for z in (9, 10):
        assert states[z]["status"] == "confirmed" and states[z]["profile"] > 0.98
        assert abs(states[z]["centroid"]) < 0.2 and 0.9 < states[z]["width"] < 1.1
    assert states[12]["status"] == "not confirmed" and states[12]["reason"].startswith("envelope")
    assert states[12]["centroid"] > 2.0
    assert states[11] == {"status": "not confirmed", "reason": "no signal in its window",
                          "height": 0.0}
    assert s.listed_charges() == [8, 9, 10] and s.unconfirmed_charges() == [11, 12]
    assert s.charges == charges
    assert counts["tested"] == 1 and counts["tested_by_envelopes"] == 1
    assert counts["states_confirmed"] == 2 and counts["states_not_confirmed"] == 2
    assert check_text(rec) == "envelopes, reference z = 8"


def test_a_state_too_weak_to_compare_is_not_tested():
    """On a counting detector a top under 500 counts of the summed scans is not read: the state
    keeps the gate's reading, whichever it was."""
    run = _tof_run([(8, 1.0, 0.0), (9, 0.004, 0.0), (10, 0.004, 0.0)], counts=True)
    s = _big({8: 10.0, 9: 1.0, 10: 1.0}, {8, 9})
    check_charge_states([s], run, TOF)
    states = s.charge_check["states"]
    for z in (9, 10):
        assert states[z]["status"] == "untested" and 0 < states[z]["height"] < 500
        assert states[z]["reason"] == "signal too weak to compare envelopes"
    assert s.listed_charges() == [8, 9]
    # listed by the gate, not confirmed by the test: the species has one confirmed state
    assert confirmed_states(s) == 1
    assert flag_no_second_charge_state([s])["species"] == 1 and s.flags == [NO_SECOND_FLAG]
    # and a species whose strongest state is that weak is not tested at all
    run = _tof_run([(8, 0.006, 0.0), (9, 0.004, 0.0)], counts=True)
    s = _big({8: 2.0, 9: 1.0}, {8, 9})
    counts = check_charge_states([s], run, TOF)
    assert s.charge_check["status"] == "untested" and counts["untested"] == 1
    assert check_text(s.charge_check) == ("not tested: the strongest state is too weak to "
                                          "compare envelopes")
    assert s.listed_charges() == [8, 9] and confirmed_states(s) == 0
    assert flag_no_second_charge_state([s])["species"] == 1


def test_a_reference_envelope_unlike_the_theoretical_one_is_marked():
    """Two compounds 9 Da apart at every charge are reported as one species: its states agree
    with each other, and the reference is not the envelope of one species of this mass. (Two
    compounds 5 Da apart are not told from one: their envelope is a third wider.)"""
    run = _tof_run([(z, k, d) for z, k in ((8, 1.0), (9, 0.7)) for d in (-4.5, 4.5)])
    s = _big({8: 10.0, 9: 7.0}, {8, 9})
    counts = check_charge_states([s], run, TOF)
    rec = s.charge_check
    assert rec["states"][9]["status"] == "confirmed"
    assert not rec["reference_theory"]["agrees"]
    close = _big({8: 10.0, 9: 7.0}, {8, 9})
    check_charge_states([close], _tof_run([(z, k, d) for z, k in ((8, 1.0), (9, 0.7))
                                           for d in (-2.5, 2.5)]), TOF)
    assert close.charge_check["reference_theory"]["agrees"]
    assert 1.2 < close.charge_check["reference_theory"]["width"] < 1.5
    assert rec["atypical_envelope"] and s.flags == [ATYPICAL_FLAG]
    assert counts["atypical_envelopes"] == 1
    assert check_text(rec) == ("envelopes, reference z = 8; reference envelope unlike the "
                               "theoretical one")


# --- a species without a second confirmed charge state

def test_a_species_without_a_second_confirmed_charge_state_is_flagged_not_dropped():
    run = _run({3: 0.5, 4: 1.0})
    one = _species({4: 10.0, 7: 3.0}, {4, 7})           # z = 7 fails the isotope peaks
    two = _species({3: 5.0, 4: 10.0}, {3, 4})
    light = _species({4: 10.0}, {4})
    light.mass = 1500.0
    small = _species({4: 10.0}, {4})
    small.compound_class = "small_molecule"
    species = [one, two, light, small]
    for s, amount in zip(species, (1.0, 6.0, 2.0, 1.0)):
        s.intensity = s.intensity * amount
    check_charge_states([one, two], run, ORBI)
    out = flag_no_second_charge_state(species)
    assert one.listed_charges() == [4] and one.flags == [NO_SECOND_FLAG]
    assert confirmed_states(one) == 1 and confirmed_states(two) == 2
    assert two.flags == [] and light.flags == [] and small.flags == []
    assert out == {"species": 1, "share_percent": 10.0, "min_mass": 2000.0}
    assert len(species) == 4 and one.charges == {4: 10.0, 7: 3.0}
    # the mass limit is a setting; flagging again replaces the flag
    out = flag_no_second_charge_state(species, min_mass=1000.0)
    assert out["species"] == 2 and light.flags == [NO_SECOND_FLAG]
    assert one.flags == [NO_SECOND_FLAG]
    # where the scans do not allow the test, or it was not run, the decoder's listing counts
    plain = _species({3: 5.0, 4: 10.0}, {3, 4})
    assert confirmed_states(plain) == 2
    centroided = _species({3: 5.0, 4: 10.0, 7: 3.0}, {3, 4})
    check_charge_states([centroided], _run({3: 0.5, 4: 1.0}, profile=False), ORBI)
    assert centroided.charge_check["reason"] == "centroided scans"
    assert confirmed_states(centroided) == 2
    # no isotope peaks on a comb at its strongest state: nothing is confirmed
    empty = _species({3: 5.0, 4: 10.0}, {3, 4})
    check_charge_states([empty], _run({}), ORBI)
    assert confirmed_states(empty) == 0
    assert flag_no_second_charge_state([plain, centroided, empty])["species"] == 1


def test_no_record_lists_as_before():
    s = _species({3: 5.0, 7: 2.0}, {3})
    assert s.charge_check is None and s.listed_charges() == [3]
    assert "charge_check" not in s.to_dict()
    assert check_text(None) == ""


def test_the_method_settings_are_checked():
    m = Method.from_dict({})
    assert m.deconvolution.charge_isotope_check is True
    assert m.deconvolution.charge_isotope_ppm == 10.0
    m = Method.from_dict({"deconvolution": {"charge_isotope_check": False,
                                            "charge_isotope_ppm": 5}})
    assert m.deconvolution.charge_isotope_check is False
    assert m.deconvolution.charge_isotope_ppm == 5.0
    with pytest.raises(ValueError, match="charge_isotope_check"):
        Method.from_dict({"deconvolution": {"charge_isotope_check": "yes"}})
    assert m.deconvolution.second_charge_state_flag is True
    assert m.deconvolution.second_charge_state_min_mass == 2000.0
    m = Method.from_dict({"deconvolution": {"second_charge_state_flag": False,
                                            "second_charge_state_min_mass": 1500}})
    assert m.deconvolution.second_charge_state_flag is False
    assert m.deconvolution.second_charge_state_min_mass == 1500.0
    with pytest.raises(ValueError, match="second_charge_state_flag"):
        Method.from_dict({"deconvolution": {"second_charge_state_flag": 1}})
    for bad in (-1, True, "2000"):
        with pytest.raises(ValueError, match="second_charge_state_min_mass"):
            Method.from_dict({"deconvolution": {"second_charge_state_min_mass": bad}})
    for bad in (0, -1, True, "ten"):
        with pytest.raises(ValueError, match="charge_isotope_ppm"):
            Method.from_dict({"deconvolution": {"charge_isotope_ppm": bad}})


class _Result:
    def __init__(self, species):
        self.species = species


def test_review_items_hand_on_what_the_software_found(tmp_path):
    run = _run({3: 0.5, 4: 1.0, 5: 0.7})
    s = _species({3: 5.0, 4: 10.0, 5: 7.0, 7: 3.0}, {3, 4, 5, 7})
    check_charge_states([s], run, ORBI)
    (item,) = review_items(_Result([s]))
    assert item.species_id == 1 and item.charges_listed == [3, 4, 5]
    assert item.charges_unconfirmed == [7] and item.figure is None and item.page is None
    assert item.charge_check["states"]["7"]["status"] == "not confirmed"
    assert item.to_dict()["mass"] == MASS
    # with the output directory, the species' evidence figure where provenance drew it
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence" / "species-1-5000.00.png").write_bytes(b"")
    (tmp_path / "provenance.html").write_text("")
    (item,) = review_items(_Result([s]), tmp_path)
    assert item.figure == "evidence/species-1-5000.00.png" and item.page == "provenance.html"


def test_the_later_review_stages_are_an_interface_only():
    assert review_status() == {"status": "not reviewed",
                               "stages": {"software": "done", "model": "not reviewed",
                                          "human": "not reviewed"}}
    d = ReviewDecision(1, "model", "a model", "uncertain", {7: "rejected"}, "z = 7 is another ion")
    assert d.to_dict()["charges"] == {"7": "rejected"}
    with pytest.raises(ValueError, match="stage"):
        ReviewDecision(1, "software", "x", "confirmed")
    with pytest.raises(ValueError, match="verdicts"):
        ReviewDecision(1, "human", "x", "fine")
    assert isinstance(ModelReviewer(), Reviewer)
    with pytest.raises(NotImplementedError):
        ModelReviewer().review([])
    with pytest.raises(NotImplementedError):
        review_status([d])
    with pytest.raises(NotImplementedError):
        apply_decisions(_Result([]), [d])
    with pytest.raises(NotImplementedError):
        confirmation_report(_Result([]), [d], "report.html")


def test_the_report_marks_a_flagged_species(tmp_path):
    from lcmsdeconv.process import ProcessResult
    from lcmsdeconv.report.html import build_report

    def page(flags):
        row = {"name": "x", "mass": 5000.0, "delta_vs_main": 0.0, "rt": 5.0, "area": 10.0,
               "area_all_forms": 10.0, "percent": 100.0, "charges": "3-4", "mass_spread_ppm": 1.0,
               "adducts": {}, "annotation": "main component", "flags": flags}
        result = ProcessResult(run_name="r", method=Method.from_dict({}), impurities=[row])
        return build_report(result, tmp_path / "r.html", plots=False).read_text()

    marked = page([ATYPICAL_FLAG])
    assert "<td>3-4 *</td>" in marked and "does not look like one species" in marked
    plain = page([])
    assert "<td>3-4</td>" in plain and "does not look like one species" not in plain
    assert "without a second confirmed charge state" not in plain
    assert plain.count("<table>") == 1
    # a species without a second confirmed charge state stands in a table of its own
    apart = page([NO_SECOND_FLAG])
    assert "<h3>Species without a second confirmed charge state</h3>" in apart
    assert "<td>3-4</td>" in apart
    assert "1 species (100.00 % of the base-form signal)" in apart
    assert apart.count("<table>") == 1


def test_the_peptide_method_marks_species_of_any_mass():
    """The bundled peptide method has no mass limit for the mark; the other methods keep 2000 Da."""
    from lcmsdeconv.core.method import bundled_method_path

    def limit(name):
        return Method.load(bundled_method_path(name)).deconvolution.second_charge_state_min_mass

    assert limit("qtof_rplc_pos_peptide") == 0.0
    assert limit("orbitrap_iprp_neg_oligo") == 2000.0
