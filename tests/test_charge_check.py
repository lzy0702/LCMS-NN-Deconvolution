"""The isotope-peak test of charge states: a state is listed as a species' own where the isotope
peaks of its strongest state show there too; it decides what is listed and marked, never an
amount. And the review interface that is left for later stages."""
import numpy as np
import pytest

from lcmsdeconv.chem.adducts import PROTON_MASS
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.core.method import Method
from lcmsdeconv.core.model import Run, Species, Spectrum
from lcmsdeconv.features.annotate import impurity_table
from lcmsdeconv.features.charge_check import (
    ATYPICAL_FLAG,
    ISO,
    check_charge_states,
    check_text,
    envelope_tops,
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
    ("unresolved", "isotope peaks not resolved"),
    ("one state", "one charge state"),
    ("no peaks", "no reference state with three isotope peaks on one comb"),
])
def test_where_the_test_cannot_be_made_the_gates_listing_stays(case, reason):
    run = _run({3: 0.5, 4: 1.0}, profile=case != "centroid")
    charges, confirmed = {3: 5.0, 4: 10.0, 7: 3.0}, {3, 4}
    instrument = ORBI
    if case == "unresolved":  # a time-of-flight at 2000: a peak is 0.6 m/z wide at 1250
        instrument = InstrumentModel("tof", 2000.0)
    elif case == "one state":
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
    assert "<td>3-4 *</td>" in marked and "do not look like one species" in marked
    plain = page([])
    assert "<td>3-4</td>" in plain and "do not look like one species" not in plain
