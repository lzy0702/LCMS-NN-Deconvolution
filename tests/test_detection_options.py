"""Two optional rules for weak species beside a strong neighbour: a fitted species kept on its
own base envelopes (``deconvolution.shared_evidence_own_columns``), and the settings of both
(the candidate gate's ``deconvolution.coelution_subset`` is tested in ``test_coelution.py``)."""

import numpy as np
import pytest

from lcmsdeconv.chem.adducts import AdductLibrary
from lcmsdeconv.core.method import Method
from lcmsdeconv.core.model import Component, FrameResult
from lcmsdeconv.deconv.refine import SHARED_ADDUCTS_FLAG, drop_shared_evidence
from lcmsdeconv.features.link import link_species

LIB = AdductLibrary.from_mode("iprp", -1, exclude=("TEA", "DIPEA", "HFIP"))
STATE = next(s for s in LIB.states() if s.label)
NEIGHBOUR = 8104.8


def _pair(measured=(9, 10), base=(7.0, 7.0)):
    """A strong species, and a weak one whose adduct form ``STATE`` has the strong one's mass:
    86 % of the weak one's fitted intensity lies on the strong one's base envelopes."""
    strong = Component(NEIGHBOUR, 2000.0, charges={9: 1000.0, 10: 1000.0},
                       adducts={"base": 2000.0}, columns={(9, ""): 1000.0, (10, ""): 1000.0})
    cols = {(9, ""): base[0], (10, ""): base[1], (9, STATE.label): 40.0, (10, STATE.label): 46.0}
    weak = Component(NEIGHBOUR - STATE.mass, sum(cols.values()),
                     charges={9: base[0] + 40.0, 10: base[1] + 46.0},
                     adducts={"base": sum(base), STATE.label: 86.0}, columns=cols,
                     confirmed_charges=None if measured is None else set(measured))
    return strong, weak


def test_a_species_with_base_envelopes_of_its_own_at_two_charge_states_can_stay():
    strong, weak = _pair()
    assert drop_shared_evidence([strong, weak], LIB, -1) == [strong]

    strong, weak = _pair()
    dropped: list = []
    out = drop_shared_evidence([strong, weak], LIB, -1, own_states=2, dropped=dropped)
    assert out == [strong, weak]
    # the adduct envelopes on the neighbour's are taken from it, and it says so
    assert weak.columns == {(9, ""): 7.0, (10, ""): 7.0} and weak.intensity == 14.0
    assert weak.adducts == {"base": 14.0} and weak.charges == {9: 7.0, 10: 7.0}
    assert SHARED_ADDUCTS_FLAG in weak.flags
    (record,) = dropped
    assert record["step"] == "shared_evidence" and record["whole"] is False
    assert set(record["columns"]) == {(9, STATE.label), (10, STATE.label)}
    assert record["attributed_to"] == [strong]


def test_the_flag_of_a_kept_component_reaches_the_linked_species():
    frames = []
    for t in np.linspace(1.0, 2.0, 9):
        h = float(np.exp(-0.5 * ((t - 1.5) / 0.15) ** 2))
        comps = [Component(mass=5000.0, intensity=10.0 * h, compound_class="ps_rna", id=0,
                           charges={3: 6.0 * h, 4: 4.0 * h}, adducts={"base": 10.0 * h}),
                 Component(mass=4000.0, intensity=5.0 * h, compound_class="ps_rna", id=1,
                           charges={2: 3.0 * h, 3: 2.0 * h}, adducts={"base": 5.0 * h},
                           flags=[SHARED_ADDUCTS_FLAG] if 1.3 < t < 1.7 else [])]
        frames.append(FrameResult(rt=float(t), polarity=-1, components=comps,
                                  residual_fraction=0.0))
    by_mass = {round(s.mass): s for s in link_species(frames)}
    assert SHARED_ADDUCTS_FLAG in by_mass[4000].flags
    assert SHARED_ADDUCTS_FLAG not in by_mass[5000].flags


def test_own_base_envelopes_count_only_at_measured_charge_states():
    # one of the two base envelopes is a fitted state the decoder's gate did not measure
    strong, weak = _pair(measured=(9,))
    assert drop_shared_evidence([strong, weak], LIB, -1, own_states=2) == [strong]
    # without a gate record every fitted state counts
    strong, weak = _pair(measured=None)
    assert drop_shared_evidence([strong, weak], LIB, -1, own_states=2) == [strong, weak]


def test_a_charge_misreading_is_dropped_whatever_the_setting():
    # every envelope of the weaker reading, base envelopes included, is the stronger species'
    strong = Component(NEIGHBOUR, 2000.0, charges={9: 1000.0, 10: 1000.0},
                       adducts={"base": 2000.0}, columns={(9, ""): 1000.0, (10, ""): 1000.0})
    reading = Component(NEIGHBOUR, 20.0, charges={9: 10.0, 10: 10.0}, adducts={"base": 20.0},
                        columns={(9, ""): 10.0, (10, ""): 10.0}, confirmed_charges={9, 10})
    assert drop_shared_evidence([strong, reading], LIB, -1, own_states=2) == [strong]


def test_the_two_settings_reach_the_decoder_and_the_summary():
    from lcmsdeconv.process import _deconv_params

    m = Method()
    p = _deconv_params(m)
    assert (p.shared_evidence_own_states, p.coelution_subset) == (0, False)
    m.deconvolution.shared_evidence_own_columns = True
    m.deconvolution.coelution_subset = True
    p = _deconv_params(m)
    assert (p.shared_evidence_own_states, p.coelution_subset) == (2, True)
    again = Method.from_dict(m.to_dict())
    assert again.deconvolution.shared_evidence_own_columns is True
    assert again.deconvolution.coelution_subset is True
    for name in ("shared_evidence_own_columns", "coelution_subset"):
        with pytest.raises(ValueError, match=name):
            Method.from_dict({"deconvolution": {name: "yes"}})
