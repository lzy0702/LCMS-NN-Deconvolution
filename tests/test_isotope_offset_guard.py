"""The isotope offset guards (``deconvolution.isotope_offset_walk`` and
``isotope_offset_shared``): where the instrument resolves the isotopes, an envelope about one
isotope spacing from another lies on its isotope comb peak for peak, and only where each is
centred tells them apart. With the first the adduct walk takes no landing that far from the
lighter envelope's centre (refine._recenter_base); with the second a stronger species' adduct
column at the same charge that far from where a weaker species' envelopes are centred holds
none of its evidence (refine.drop_shared_evidence). Synthetic phosphorothioate RNA envelopes
near 6.6 kDa at charges
4 and 5, on an Orbitrap axis (isotopes six peak widths apart) and a time-of-flight one (one
peak width apart)."""

from types import SimpleNamespace

import numpy as np
import pytest

from lcmsdeconv.chem.adducts import AdductLibrary, carrier_mass
from lcmsdeconv.chem.classes import class_isotope_pattern
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.core.method import Method
from lcmsdeconv.core.model import Component
from lcmsdeconv.deconv import refine
from lcmsdeconv.deconv.decode import Candidate
from lcmsdeconv.deconv.refine import ISOTOPE_DA, drop_shared_evidence

CLS = "ps_rna"
POL = -1
CARRIER = carrier_mass(POL)
ORBI = InstrumentModel("orbitrap", 120000.0)
TOF = InstrumentModel("tof", 6000.0)
LIB = AdductLibrary.from_mode("iprp", POL, exclude=("TEA", "DIPEA", "HFIP"))
K = next(s for s in LIB.states() if s.label == "+K")
ZS = (4, 5)
#: the stronger species
STRONG = 6448.7
AXIS = np.arange(1100.0, 1800.0, 0.002)


def _render(envelopes, instrument, x=AXIS):
    """Profile of ps_rna envelopes [(average mass, height)] at charges 4 and 5."""
    y = np.zeros_like(x)
    for mass, h in envelopes:
        pat = class_isotope_pattern(mass, CLS)
        m = pat.masses - pat.average_mass + mass
        a = pat.abundances / pat.abundances.max()
        for z in ZS:
            for c, v in zip((m + z * CARRIER) / z, a):
                if v < 1e-3:
                    continue
                s = float(instrument.fwhm(c)) / 2.3548
                lo, hi = np.searchsorted(x, [c - 5 * s, c + 5 * s])
                y[lo:hi] += h * v * np.exp(-0.5 * ((x[lo:hi] - c) / s) ** 2)
    return y


def _component(mass, columns):
    charges: dict = {}
    adducts: dict = {}
    for (z, lab), v in columns.items():
        charges[z] = charges.get(z, 0.0) + v
        adducts[lab or "base"] = adducts.get(lab or "base", 0.0) + v
    return Component(mass, float(sum(columns.values())), charges=charges, adducts=adducts,
                     columns=dict(columns), compound_class=CLS)


def _held_pair(weak_mass):
    """The stronger species, fitted with a potassium form, and a weak species whose base
    envelopes the fit put within that form's window: as the fit left them."""
    strong = _component(STRONG, {(4, ""): 1000.0, (5, ""): 1000.0,
                                 (4, K.label): 60.0, (5, K.label): 60.0})
    weak = _component(weak_mass, {(4, ""): 40.0, (5, ""): 40.0})
    return strong, weak


def _drop(strong, weak, raw, instrument, **kw):
    return drop_shared_evidence([strong, weak], LIB, POL,
                                resolution=float(instrument.resolving_power(1000.0)),
                                raw_mz=AXIS, raw_int=raw, instrument=instrument, **kw)


def test_a_species_one_isotope_off_a_stronger_form_keeps_its_evidence():
    # a species one spacing above the stronger species' potassium form (at its average mass):
    # the form's comb runs through it
    weak_mass = STRONG + K.avg_mass + ISOTOPE_DA
    strong, weak = _held_pair(weak_mass)
    raw = _render([(STRONG, 1000.0), (weak_mass, 40.0)], ORBI)
    # as it was: the form's column holds all of its fit
    assert _drop(strong, weak, raw, ORBI) == [strong]
    trace: list = []
    out = _drop(strong, weak, raw, ORBI, isotope_guard=True, trace=trace)
    assert out == [strong, weak]
    (record,) = trace
    assert record["outcome"] == "isotope_offset" and record["mass"] == weak_mass
    assert abs(record["centre"] - weak_mass) < 0.2
    assert [(z, lab) for z, lab, _v in record["columns"]] == [(4, "base"), (5, "base")]


@pytest.mark.parametrize("spacings, kept", [(0.0, False), (0.3, False), (0.7, True),
                                            (1.4, True), (2.0, False)])
def test_only_a_form_about_one_isotope_off_frees_the_evidence(spacings, kept):
    # nearest to one spacing (a half to one and a half) frees it; on the species' own isotope or
    # two off, the form's window holds it as before
    weak_mass = STRONG + K.avg_mass + spacings * ISOTOPE_DA
    strong, weak = _held_pair(weak_mass)
    raw = _render([(STRONG, 1000.0), (weak_mass, 40.0)], ORBI)
    out = _drop(strong, weak, raw, ORBI, isotope_guard=True)
    assert out == ([strong, weak] if kept else [strong])


def test_a_stronger_species_base_column_one_isotope_off_stays_held():
    # a base column is the stronger species' own measured envelope, not a form placed by a
    # library shift; the spectrum shows the weak species alone, so that its centre is measured
    weak_mass = STRONG + ISOTOPE_DA
    strong = _component(STRONG, {(4, ""): 1000.0, (5, ""): 1000.0})
    weak = _component(weak_mass, {(4, ""): 40.0, (5, ""): 40.0})
    raw = _render([(weak_mass, 40.0)], ORBI)
    assert _drop(strong, weak, raw, ORBI, isotope_guard=True) == [strong]


def test_a_reading_of_the_stronger_form_stays_held():
    # a reading one spacing above the form, with no envelope of its own: its envelopes are
    # centred on the form's, so the form explains it
    reading = STRONG + K.avg_mass + ISOTOPE_DA
    strong, weak = _held_pair(reading)
    raw = _render([(STRONG, 1000.0), (STRONG + K.avg_mass, 60.0)], ORBI)
    trace: list = []
    assert _drop(strong, weak, raw, ORBI, isotope_guard=True, trace=trace) == [strong]
    assert trace == [{"pass": -1, "stage": "fit", "candidate": reading,
                      "outcome": "shared_evidence", "mass": reading}]


def test_the_guard_abstains_where_isotopes_are_not_resolved():
    weak_mass = STRONG + K.avg_mass + ISOTOPE_DA
    strong, weak = _held_pair(weak_mass)
    raw = _render([(STRONG, 1000.0), (weak_mass, 40.0)], TOF)
    assert _drop(strong, weak, raw, TOF, isotope_guard=True) == [strong]


def test_without_the_spectrum_the_guard_abstains():
    strong, weak = _held_pair(STRONG + K.avg_mass + ISOTOPE_DA)
    assert drop_shared_evidence([strong, weak], LIB, POL, isotope_guard=True) == [strong]


# --- the adduct walk ------------------------------------------------------------------------


@pytest.fixture
def refit(monkeypatch):
    """The walk's refit at the landing explains twice what the candidate's fit did."""
    monkeypatch.setattr(refine, "align_candidate", lambda *a, **k: 0.0)
    monkeypatch.setattr(refine, "_fit_candidate", lambda *a, **k: (None, None, 2.0))


def _walk(cand_mass, instrument, guard, guarded=None):
    k_avg = LIB.avg_deltas()["K"]
    raw = _render([(STRONG, 1000.0), (cand_mass, 600.0)], instrument)
    cand = Candidate(mass=cand_mass, score=1.0, charges=set(ZS), intensity=1.0)
    full = (None, None, 1.0)
    moved, _full = refine._recenter_base(
        cand, full, None, None, SimpleNamespace(polarity=POL), instrument, CLS, LIB.states(),
        LIB, None, raw_mz=AXIS, raw_int=raw, noise_sigma=1.0,
        resolution=float(instrument.resolving_power(1000.0)), isotope_guard=guard,
        guarded=guarded)
    return moved, cand_mass - k_avg


def test_a_walk_landing_one_isotope_off_the_lighter_centre_is_not_taken(refit):
    # one potassium above a point 0.9 Da above the stronger species: within the walk's own
    # 1.3 Da limit, one isotope off its centre
    cand_mass = STRONG + LIB.avg_deltas()["K"] + 0.9
    moved, landing = _walk(cand_mass, ORBI, guard=False)
    assert moved.mass == pytest.approx(landing)
    guarded: list = []
    moved, landing = _walk(cand_mass, ORBI, guard=True, guarded=guarded)
    assert moved.mass == cand_mass
    (g,) = guarded
    assert g["landing"] == pytest.approx(landing)
    assert abs(g["centre"] - STRONG) < 0.3


def test_a_walk_landing_on_the_lighter_centre_is_taken(refit):
    cand_mass = STRONG + LIB.avg_deltas()["K"]
    guarded: list = []
    moved, landing = _walk(cand_mass, ORBI, guard=True, guarded=guarded)
    assert moved.mass == pytest.approx(landing) and guarded == []


def test_the_walk_guard_abstains_where_isotopes_are_not_resolved(refit):
    cand_mass = STRONG + LIB.avg_deltas()["K"] + 0.9
    moved, landing = _walk(cand_mass, TOF, guard=True)
    assert moved.mass == pytest.approx(landing)


# --- the setting ----------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["isotope_offset_walk", "isotope_offset_shared"])
def test_each_guard_is_a_method_setting_off_by_default(name):
    from lcmsdeconv.process import _deconv_params

    other = ({"isotope_offset_walk", "isotope_offset_shared"} - {name}).pop()
    m = Method()
    assert getattr(m.deconvolution, name) is False
    assert getattr(_deconv_params(m), name) is False
    setattr(m.deconvolution, name, True)
    assert getattr(_deconv_params(m), name) is True
    assert getattr(_deconv_params(m), other) is False
    assert getattr(Method.from_dict(m.to_dict()).deconvolution, name) is True
    with pytest.raises(ValueError, match=name):
        Method.from_dict({"deconvolution": {name: "yes"}})


def test_a_single_guard_name_turns_neither_guard_on():
    d = Method.from_dict({"deconvolution": {"isotope_offset_guard": True}}).deconvolution
    assert d.isotope_offset_walk is False and d.isotope_offset_shared is False


@pytest.mark.parametrize("walk,shared", [(True, False), (False, True)])
def test_each_guard_reaches_only_its_own_step(monkeypatch, walk, shared):
    from lcmsdeconv.core.model import Spectrum
    from lcmsdeconv.deconv import pipeline as P
    from lcmsdeconv.deconv.classical import make_predictor

    seen: dict = {}
    real_fit, real_drop = P.refine_frame, P.drop_shared_evidence

    def fit(*a, **k):
        seen["walk"] = k.get("isotope_guard")
        return real_fit(*a, **k)

    def drop(*a, **k):
        seen["shared"] = k.get("isotope_guard")
        return real_drop(*a, **k)

    monkeypatch.setattr(P, "refine_frame", fit)
    monkeypatch.setattr(P, "drop_shared_evidence", drop)
    raw = _render([(STRONG, 1e5)], ORBI)
    keep = raw > 1.0
    spec = Spectrum(AXIS[keep], raw[keep], rt=1.0, polarity=POL, is_profile=True)
    params = P.DeconvParams(compound_class=CLS, class_candidates=(CLS,),
                            mass_range=(1000.0, 20000.0), charge_range=(2, 12),
                            adduct_mode="iprp", adduct_max_total=1, max_components=20,
                            isotope_offset_walk=walk, isotope_offset_shared=shared)
    P.deconvolve_spectrum(spec, make_predictor(None, z_max=12), params, ORBI)
    assert seen == {"walk": walk, "shared": shared}
