"""The charge carrier (``deconvolution.charge_carrier``): ions carried by NH4+, Na+ or an anion
read the neutral mass at every charge."""

from __future__ import annotations

import numpy as np
import pytest

from lcmsdeconv.chem import adducts as A
from lcmsdeconv.chem.elements import PROTON_MASS
from lcmsdeconv.core.method import Method
from lcmsdeconv.process import process_run
from lcmsdeconv.synth.polymer import Chain, poisson_counts, render_polymer_run, single_counts


def test_carrier_masses_and_scope():
    assert A.carrier_mass(1) == PROTON_MASS and A.carrier_mass(-1) == -PROTON_MASS
    with A.use_carrier("NH4"):
        assert A.carrier_mass(1) == pytest.approx(18.033826, abs=1e-6)
        assert A.carrier_mass(-1) == -PROTON_MASS          # a cation leaves negative scans
        assert A.active_carrier(1) == "NH4" and A.active_carrier(-1) == "H"
        with A.use_carrier("Cl"):                          # nested: the inner one only
            assert A.carrier_mass(-1) == pytest.approx(34.969401, abs=1e-6)
            assert A.carrier_mass(1) == PROTON_MASS
        assert A.carrier_mass(1) == pytest.approx(18.033826, abs=1e-6)
    assert A.carrier_mass(1) == PROTON_MASS                # restored
    assert A.carrier_mass(1, "Na") == pytest.approx(22.989221, abs=1e-6)
    assert A.carrier_mass(-1, "Na") == -PROTON_MASS        # named for the wrong polarity
    assert A.carrier_mass(-1, "acetate") == pytest.approx(59.013853, abs=1e-6)
    with pytest.raises(ValueError):
        with A.use_carrier("Mg"):
            pass
    assert A.carrier_mass(1) == PROTON_MASS


def test_cation_adducts_are_not_fitted_under_another_positive_carrier():
    names = A.AdductLibrary.from_mode("polymer", 1).names()
    assert {"Na", "K", "NH4"} <= set(names)
    with A.use_carrier("NH4"):
        assert A.AdductLibrary.from_mode("polymer", 1).names() == []
        assert "HFIP" in A.AdductLibrary.from_mode("iprp", -1).names()
        assert "Na" in A.AdductLibrary.from_mode("iprp", -1).names()   # negative: exchanges
        assert "ACN" in A.AdductLibrary.from_mode("rplc", 1, include=["ACN"]).names()
    with A.use_carrier("Cl"):
        assert "Na" in A.AdductLibrary.from_mode("rplc", 1).names()


def test_method_setting_is_checked():
    m = Method.load("polymer_nh4_pos")
    assert m.deconvolution.charge_carrier == "NH4"
    assert m.deconvolution.quantify_max_components == 150
    assert Method().deconvolution.charge_carrier == "H"
    d = m.to_dict()
    d["deconvolution"]["charge_carrier"] = "nh4"
    with pytest.raises(ValueError, match="charge_carrier"):
        Method.from_dict(d)
    d["deconvolution"]["charge_carrier"] = "formate"
    assert Method.from_dict(d).deconvolution.charge_carrier == "formate"


def test_settings_row():
    from lcmsdeconv import settings_meta as S

    row = next(r for r in S.rows() if r["key"] == "deconvolution.charge_carrier")
    assert row["type"] == "choice" and row["default"] == "H"
    assert {c["value"] for c in row["choices"]} == set(A.CARRIER_IONS)


@pytest.fixture(scope="module")
def peg_run():
    m = Method.load("polymer_nh4_pos")
    chain = Chain("PEG", "H2O", ("C2H4O",), single_counts(poisson_counts(12)), rt=2.0)
    run, olig = render_polymer_run([chain], m.instrument, np.random.default_rng(4),
                                   carriers={"NH4": 0.85, "H": 0.15}, mz_range=(150.0, 1500.0))
    return run, olig


def test_ammonium_carried_oligomers_read_their_neutral_masses(peg_run):
    run, olig = peg_run
    strong = [o for o in olig if o["share"] >= 0.05]
    res = process_run(run, Method.load("polymer_nh4_pos"))
    masses = np.array([s.mass for s in res.species])
    for o in strong:
        assert np.min(np.abs(masses - o["average_mass"])) < 0.05, o["average_mass"]
    # the ions with a proton in place of one NH4+ are a species 17.027 Da below
    top = max(strong, key=lambda o: o["share"])
    assert np.min(np.abs(masses - (top["average_mass"] - 17.0265))) < 0.1
    assert {s.charge_carrier for s in res.species} == {"NH4"}
    d = res.species[0].to_dict()
    assert d["charge_carrier"] == "NH4"
    # the proton carrier reads them z x 17.03 Da off: few of the oligomers' masses come out
    m = Method.load("polymer_nh4_pos")
    m.deconvolution.charge_carrier = "H"
    wrong = process_run(run, m)
    got = np.array([s.mass for s in wrong.species])
    near = sum(bool(got.size) and np.min(np.abs(got - o["average_mass"])) < 0.05 for o in strong)
    assert near < len(strong) // 2


def test_views_place_ions_with_the_species_carrier(peg_run):
    from lcmsdeconv.views import state_window

    centre, _, _ = state_window(1000.0, 2, 1, "NH4")
    assert centre == pytest.approx(500.0 + 18.033826, abs=1e-5)
    centre, _, _ = state_window(1000.0, 2, 1)
    assert centre == pytest.approx(500.0 + PROTON_MASS, abs=1e-6)
    sp = process_run(peg_run[0], Method.load("polymer_nh4_pos")).species[0]
    with A.use_carrier("H"):  # outside processing: the species says which ion
        assert A.carrier_mass(sp.polarity, sp.charge_carrier) == pytest.approx(18.033826,
                                                                              abs=1e-6)
