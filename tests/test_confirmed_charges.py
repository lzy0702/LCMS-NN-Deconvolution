"""The charge states a species is listed with are those measured as its own envelopes; a state
the decoder's gate rejected stays in the fit (so that its signal is not left over for a false
species) and keeps its amount, but is not listed."""
import numpy as np

from lcmsdeconv.chem.adducts import ADDUCTS, AdductLibrary
from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.core.model import Component, FrameResult, Species, charge_text, join_confirmed
from lcmsdeconv.deconv.decode import Candidate
from lcmsdeconv.deconv.refine import _merge_adduct_components, _merge_same_mass, refine_frame
from lcmsdeconv.deconv.templates import build_template
from lcmsdeconv.features.annotate import impurity_table
from lcmsdeconv.features.link import link_species
from lcmsdeconv.nn.grid import LogMzGrid

ORBI = InstrumentModel("orbitrap", 140000.0, mz_ref=200.0)


def test_charge_text_keeps_gaps():
    assert charge_text([]) == ""
    assert charge_text({4}) == "4"
    assert charge_text([6, 3, 4, 5]) == "3-6"
    assert charge_text([2, 3, 5, 8, 9]) == "2-3, 5, 8-9"


def test_joined_pieces_keep_what_either_confirmed():
    assert join_confirmed(None, {3: 1.0}, None, {4: 1.0}) is None
    assert join_confirmed({3, 4}, {3: 1.0, 4: 1.0, 7: 1.0}, {5}, {5: 1.0, 9: 1.0}) == {3, 4, 5}
    # a piece without a record counts every state it has
    assert join_confirmed(None, {3: 1.0, 7: 1.0}, {5}, {5: 1.0, 9: 1.0}) == {3, 5, 7}


def _species(charges, confirmed):
    t = np.linspace(1.0, 2.0, 5)
    return Species(id=0, mass=5000.0, mass_type="average", polarity=-1, compound_class="ps_rna",
                   time=t, intensity=np.ones(5), charges=charges, confirmed_charges=confirmed)


def test_a_species_lists_its_confirmed_states_and_accounts_for_the_rest():
    s = _species({3: 5.0, 4: 3.0, 7: 2.0, 9: 0.0}, {3, 4, 9})
    assert s.listed_charges() == [3, 4]
    assert s.unconfirmed_charges() == [7]
    assert abs(s.unconfirmed_charge_share() - 0.2) < 1e-12
    d = s.to_dict()
    assert d["charges"] == {3: 5.0, 4: 3.0, 7: 2.0, 9: 0.0}  # the fitted amounts, as before
    assert d["charges_confirmed"] == [3, 4] and d["charges_unconfirmed"] == [7]
    assert abs(d["unconfirmed_charge_share"] - 0.2) < 1e-12
    # no record: every fitted state counts
    s = _species({3: 5.0, 7: 2.0}, None)
    assert s.listed_charges() == [3, 7] and s.unconfirmed_charges() == []
    assert s.unconfirmed_charge_share() == 0.0
    # none of the confirmed states kept an amount: the fitted ones are listed rather than none
    s = _species({7: 2.0}, {3})
    assert s.listed_charges() == [7] and s.unconfirmed_charges() == []


def test_the_fit_keeps_a_rejected_state_but_does_not_confirm_it():
    """Another ion under the species' z = 5 (a state the gate rejected): the fit gives it an
    amount there, and the component's confirmed states are the two the gate passed."""
    mass = 5162.5
    grid = LogMzGrid(400.0, 3000.0, 2e-5, -1)
    spectrum = np.zeros(grid.size)
    for z, h in ((2, 1e6), (3, 8e5), (5, 3e5)):
        t = build_template(mass, z, grid, ORBI, "ps_rna")
        spectrum[t.bins] += h * t.values
    lib = AdductLibrary.from_mode("iprp", -1, exclude=("TEA", "DIPEA", "HFIP", "K", "Na"))
    cand = Candidate(mass, 1.0, {2, 3, 5}, gate_charges={2, 3}, gate_failed={5})
    comps, _frac, _res = refine_frame([cand], grid, spectrum, 100.0, ORBI, "ps_rna", lib)
    assert len(comps) == 1
    c = comps[0]
    assert set(c.charges) == {2, 3, 5} and c.charges[5] > 0
    assert c.confirmed_charges == {2, 3}
    # a candidate without a gate record has none: every fitted state counts
    bare = Candidate(mass, 1.0, {2, 3, 5})
    comps, _frac, _res = refine_frame([bare], grid, spectrum, 100.0, ORBI, "ps_rna", lib)
    assert comps[0].confirmed_charges is None


def test_merged_components_join_their_confirmed_states():
    a = Component(mass=5000.00, intensity=10.0, charges={3: 6.0, 4: 4.0}, confirmed_charges={3, 4})
    b = Component(mass=5000.01, intensity=4.0, charges={4: 1.0, 5: 2.0, 9: 1.0}, confirmed_charges={5})
    comps = [a, b]
    _merge_same_mass(comps)
    assert len(comps) == 1 and comps[0].confirmed_charges == {3, 4, 5}
    assert set(comps[0].charges) == {3, 4, 5, 9}
    # an adduct form merged into its base brings the states confirmed for the form
    lib = AdductLibrary.from_mode("iprp", -1, exclude=("TEA", "DIPEA", "HFIP", "K"))
    base = Component(mass=5000.0, intensity=10.0, charges={3: 6.0, 4: 4.0}, confirmed_charges={3, 4})
    form = Component(mass=5000.0 + ADDUCTS["Na"].avg_mass, intensity=3.0,
                     charges={4: 1.0, 5: 1.0, 8: 1.0}, confirmed_charges={4, 5})
    comps = [base, form]
    _merge_adduct_components(comps, lib)
    assert len(comps) == 1 and comps[0].confirmed_charges == {3, 4, 5}


def test_linked_species_and_the_impurity_table_carry_the_listing():
    times = np.linspace(1.0, 2.0, 9)
    frames = []
    for t in times:
        h = float(np.exp(-0.5 * ((t - 1.5) / 0.15) ** 2))
        comps = [Component(mass=5000.0, intensity=10.0 * h, compound_class="ps_rna", id=0,
                           charges={3: 5.0 * h, 4: 3.0 * h, 11: 2.0 * h},
                           adducts={"base": 10.0 * h}, confirmed_charges={3, 4}),
                 Component(mass=4000.0, intensity=5.0 * h, compound_class="ps_rna", id=1,
                           charges={2: 3.0 * h, 3: 2.0 * h}, adducts={"base": 5.0 * h})]
        frames.append(FrameResult(rt=float(t), polarity=-1, components=comps,
                                  residual_fraction=0.0))
    species = link_species(frames)
    by_mass = {round(s.mass): s for s in species}
    main, other = by_mass[5000], by_mass[4000]
    assert main.confirmed_charges == {3, 4} and main.listed_charges() == [3, 4]
    assert main.unconfirmed_charges() == [11]
    assert other.confirmed_charges is None and other.listed_charges() == [2, 3]
    rows = {round(r["mass"]): r for r in impurity_table(species, floor_pct=0.0)}
    assert rows[5000]["charges"] == "3-4" and rows[5000]["charges_unconfirmed"] == "11"
    assert abs(rows[5000]["unconfirmed_charge_share"] - 0.2) < 1e-9
    assert rows[4000]["charges"] == "2-3" and rows[4000]["charges_unconfirmed"] == ""
