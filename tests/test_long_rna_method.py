"""The long-RNA method (``iprp_neg_long_rna``): a guide RNA or mRNA fragment of 5-50 kDa."""

import math

from lcmsdeconv.core.method import Method

NAME = "iprp_neg_long_rna"
BASE = "iprp_neg_oligo"


def _flat(d, prefix=""):
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(_flat(v, f"{prefix}{k}."))
        else:
            out[f"{prefix}{k}"] = v
    return out


def _charges(mass: float, mz_low: float = 800.0, mz_high: float = 2500.0) -> range:
    """The charge states a neutral mass shows between two m/z in negative electrospray."""
    return range(math.ceil(mass / mz_high), math.floor(mass / mz_low) + 1)


def test_the_method_is_the_oligonucleotide_method_with_a_wider_range():
    base, mine = _flat(Method.load(BASE).to_dict()), _flat(Method.load(NAME).to_dict())
    differ = {k for k in base.keys() | mine.keys() if base.get(k) != mine.get(k)}
    assert differ == {"name", "description", "deconvolution.mass_range",
                      "deconvolution.charge_range", "deconvolution.compound_class",
                      "deconvolution.class_candidates", "linking.mass_tolerance_da"}
    m = Method.load(NAME)
    assert m.deconvolution.mass_range == [5000.0, 50000.0]
    assert m.deconvolution.charge_range == [5, 60]
    assert m.deconvolution.compound_class == "rna"
    # the average mass stays the primary mass: at this size the isotopes are not resolved on a
    # time-of-flight instrument, and the monoisotopic peak is far down the envelope
    assert m.deconvolution.mass_type == "average"
    # 30 ppm of a 32 kDa RNA is about 1 Da, so the dalton floor no longer decides the tolerance
    assert m.linking.mass_tolerance_da == 1.0
    assert 32000.0 * m.linking.mass_tolerance_ppm * 1e-6 > Method.load(BASE).linking.mass_tolerance_da


def test_the_charge_range_covers_a_guide_rna_and_an_mrna_fragment():
    """A 100-nt guide RNA is about 32 kDa and a 150-nt fragment about 48 kDa. Over the m/z range
    of an ion-pairing run (about 800-2500) the fragment reaches charge states the
    oligonucleotide method's range stops short of."""
    m = Method.load(NAME)
    lo, hi = m.deconvolution.charge_range
    base_hi = Method.load(BASE).deconvolution.charge_range[1]
    for mass in (32000.0, 48000.0):
        states = _charges(mass)
        assert lo <= min(states) and max(states) <= hi, (mass, states)
        assert m.deconvolution.mass_range[0] <= mass <= m.deconvolution.mass_range[1]
    assert max(_charges(48000.0)) > base_hi
