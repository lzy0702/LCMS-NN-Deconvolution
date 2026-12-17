"""The signal decoy estimate of false species (lcmsdeconv.features.fdr): q-values, the masses a
decoy run excludes (DeconvParams.exclude_masses), and the estimate of a processed run."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from lcmsdeconv.chem.adducts import AdductState
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.deconv.oracle import OraclePredictor
from lcmsdeconv.deconv.pipeline import DeconvParams, deconvolve_spectrum, drop_excluded
from lcmsdeconv.features import fdr as F
from lcmsdeconv.nn.grid import LogMzGrid
from lcmsdeconv.synth.charge import charge_distribution
from lcmsdeconv.synth.render import ComponentInstance

from .test_deconv import _compound, _spectrum


# ------------------------------------------------------------------ q-values
def test_q_values_count_decoys_at_or_above_each_score():
    # ranked 10, 8, 5, 1 with decoys at 6 and 0.5: 0/1, 0/2, 1/3, 1/4, and 5's 1/3 lowered to
    # the 1/4 of the lower score; a decoy below every species counts at none
    assert F.q_values([5.0, 10.0, 1.0, 8.0], [6.0, 0.5]) == pytest.approx([0.25, 0.0, 0.25, 0.0])
    assert F.q_values([5.0, 10.0, 1.0, 8.0], [6.0, 2.0]) == pytest.approx([1 / 3, 0.0, 0.5, 0.0])
    # no decoys: every q-value is 0; more decoys than species: capped at 1
    assert F.q_values([3.0, 2.0], []) == [0.0, 0.0]
    assert F.q_values([1.0], [5.0, 6.0]) == [1.0]
    assert F.q_values([], [1.0]) == []


def test_tied_scores_share_their_q_value():
    assert F.q_values([5.0, 5.0], [5.0]) == pytest.approx([0.5, 0.5])


def test_q_values_never_fall_as_the_score_falls():
    rng = np.random.default_rng(3)
    t = rng.lognormal(3.0, 2.0, 60)
    d = rng.lognormal(1.0, 2.0, 15)
    q = np.asarray(F.q_values(t, d))
    order = np.argsort(-t)
    assert np.all(np.diff(q[order]) >= -1e-12)
    assert 0.0 <= q.min() and q.max() <= 1.0


# ------------------------------------------------------------------ the excluded masses
def _items(*masses):
    return [SimpleNamespace(mass=m, score=1.0) for m in masses]


def test_exclusion_takes_the_mass_its_adduct_forms_and_harmonics():
    kept = drop_excluded(_items(10000.8, 10022.0, 5000.3, 20001.0, 9990.0, 12000.0),
                         [10000.0], [0.0, 21.98], 1.5, harmonics=True)
    assert [k.mass for k in kept] == [9990.0, 12000.0]
    # without harmonics the half and double masses stay
    kept = drop_excluded(_items(10000.8, 5000.3, 20001.0), [10000.0], [0.0], 1.5,
                         harmonics=False)
    assert [k.mass for k in kept] == [5000.3, 20001.0]
    # the window is 1.5 Da or 100 ppm, whichever is wider
    kept = drop_excluded(_items(50004.0, 50006.0), [50000.0], [0.0], 1.5, harmonics=False)
    assert [k.mass for k in kept] == [50006.0]
    assert drop_excluded(_items(1.0), [], [0.0], 1.5, True)[0].mass == 1.0


def test_excluded_masses_hold_every_reading_of_every_species():
    sp = [SimpleNamespace(mass=3000.12, mass_average=3001.9, mass_mono=3000.12),
          SimpleNamespace(mass=5000.0, mass_average=None, mass_mono=None)]
    assert F.excluded_masses(sp) == (3000.12, 3001.9, 5000.0)


def test_a_decoy_reading_takes_none_of_the_excluded_masses():
    """Two proteins in one spectrum: read normally both are reported; with the stronger one's
    mass excluded, nothing is reported on it, on its sodium form or on its harmonics, and the
    weaker one is still read."""
    inst = InstrumentModel("tof", 30000)
    rng = np.random.default_rng(21)
    na = AdductState((("Na", 1),))
    comps = []
    for mass, amp in ((17017.34, 1e6), (14210.5, 2e5)):
        cd = charge_distribution(mass, "peptide", "denatured", 1, rng)
        comps.append(ComponentInstance(_compound(mass), amp, cd,
                                       {z: {AdductState(): 0.9, na: 0.1} for z in cd}))
    spec, sticks = _spectrum(comps, inst)
    params = DeconvParams(compound_class="peptide", adduct_mode="rplc", adduct_include=("Na",),
                          adduct_exclude=("K", "NH4"), adduct_max_total=2)

    def masses(p):
        fr = deconvolve_spectrum(spec, OraclePredictor(sticks, LogMzGrid(polarity=1)), p, inst)
        return [c.mass for c in fr.components]

    plain = masses(params)
    assert any(abs(m - 17017.34) < 2 for m in plain) and any(abs(m - 14210.5) < 2 for m in plain)
    decoy = masses(DeconvParams(**{**params.__dict__, "exclude_masses": (17017.34,)}))
    for m in decoy:
        assert abs(m - 17017.34) > 1.5 and abs(m - 17017.34 - 21.98) > 1.5
        assert all(abs(m - 17017.34 / n) > 2.0 for n in range(2, 7))
    assert any(abs(m - 14210.5) < 2 for m in decoy)


# ------------------------------------------------------------------ a processed run
@pytest.fixture(scope="module")
def protein_run():
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.synth.chromatography import generate_run
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    method = Method.load("rplc_pos_protein")
    res = float(method.instrument.resolution)
    cfg = SynthConfig(classes=[ClassConfig("peptide", (12000.0, 20000.0))], mode="rplc",
                      polarity=1, adduct_max_lambda=0.03, resolution_range=(res, res))
    run, _truth = generate_run(cfg, np.random.default_rng(5), n_peaks=1, rt_range=(0.5, 1.6),
                               scan_rate_hz=1.0)
    for k in method.integration:
        method.integration[k].slope_sensitivity = 1.0
    return run, method


def test_the_estimate_is_off_unless_asked(protein_run):
    from lcmsdeconv.process import process_run

    run, method = protein_run
    assert method.deconvolution.decoy_fdr is False
    result = process_run(run, method, model_path="comb")
    assert result.decoy_fdr is None and "decoy_fdr" not in result.summary()


def test_a_processed_run_gets_an_estimate_and_q_values(protein_run):
    import copy

    from lcmsdeconv import judgements as J
    from lcmsdeconv.process import process_run

    run, method = protein_run
    method = copy.deepcopy(method)
    method.deconvolution.decoy_fdr = True
    result = process_run(run, method, model_path="comb")
    rec = result.decoy_fdr
    reported = [s for s in result.species if s.adduct_form_of is None]
    assert rec["n_species"] == len(reported) > 0
    assert set(rec["q_values"]) == {str(s.id) for s in reported}
    assert all(0.0 <= q <= 1.0 for q in rec["q_values"].values())
    assert rec["fdr_estimate"] == pytest.approx(min(1.0, rec["n_decoys"] / rec["n_species"]),
                                                abs=1e-4)
    # the strongest species is above every decoy, and no decoy sits on a reported mass
    top = max(reported, key=lambda s: s.score)
    assert rec["q_values"][str(top.id)] == 0.0
    for d in rec["decoys"]:
        assert all(abs(d["mass"] - m) > 1.5 for m in F.excluded_masses(result.species))
    assert "experimental" in rec["note"] and rec["seconds"] > 0
    assert result.summary()["decoy_fdr"] is rec
    j = {x["code"]: x for x in J.run_judgements(result)}["RUN_DECOY_FDR"]
    assert j["level"] == "info" and j["params"]["n_decoys"] == rec["n_decoys"]
