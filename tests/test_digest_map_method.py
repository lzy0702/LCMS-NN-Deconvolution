"""The RNase digest-map method (``orbitrap_rna_digest_map``): fixed retention-time regions."""

import numpy as np

from lcmsdeconv.core.method import Method
from lcmsdeconv.core.model import Run, Spectrum
from lcmsdeconv.features.regions import find_regions

NAME = "orbitrap_rna_digest_map"
T = np.arange(0.0, 20.0, 0.02)
MZ = np.array([400.2, 800.4, 1200.6])  # a background ion, the strongest product, the others
LATE = (5.0, 7.5, 10.0, 12.5, 15.0, 17.5)


def _flat(d, prefix=""):
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(_flat(v, f"{prefix}{k}."))
        else:
            out[f"{prefix}{k}"] = v
    return out


def _run() -> Run:
    """A digest map in miniature: one strong product at 3 min and six weak ones spread over the
    gradient, each well above the noise but under 0.1 % of the strongest peak, on a background
    ion that is there throughout."""
    rng = np.random.default_rng(1)
    back = 1.0e5 + rng.normal(0.0, 1.0e3, T.size)
    main = 1.0e7 * np.exp(-0.5 * ((T - 3.0) / 0.06) ** 2)
    weak = sum(5.0e3 * np.exp(-0.5 * ((T - rt) / 0.06) ** 2) for rt in LATE)
    return Run([Spectrum(MZ, np.array([b, m, w]), float(rt), polarity=-1)
                for rt, b, m, w in zip(T, back, main, weak)])


def _at(regions, rt):
    return [r for r in regions if r.start <= rt <= r.end]


def test_the_method_is_the_orbitrap_oligonucleotide_method_with_fixed_regions():
    base = _flat(Method.load("orbitrap_iprp_neg_oligo").to_dict())
    mine = _flat(Method.load(NAME).to_dict())
    differ = {k for k in base.keys() | mine.keys() if base.get(k) != mine.get(k)}
    assert differ == {"name", "description", "deconvolution.compound_class",
                      "deconvolution.class_candidates", "regions.source", "regions.mass_traces"}
    m = Method.load(NAME)
    assert m.regions.source == "fixed" and m.regions.window_min == 0.5
    assert m.deconvolution.compound_class == "rna"
    assert sorted(m.deconvolution.class_candidates) == sorted(
        Method.load("orbitrap_iprp_neg_oligo").deconvolution.class_candidates)


def test_fixed_regions_cover_the_products_the_ion_current_regions_leave_out():
    run, m = _run(), Method.load(NAME)
    on_tic = find_regions(run, "tic", -1, integration=m.integration_for("tic"),
                          min_snr=m.regions.min_snr, min_rel_height=m.regions.min_rel_height)
    assert _at(on_tic, 3.0) and not any(_at(on_tic, rt) for rt in LATE)

    fixed = find_regions(run, m.regions.source, -1, m.regions.window_min, m.regions.margin_min,
                         m.regions.min_frames, integration=m.integration_for("tic"),
                         min_snr=m.regions.min_snr, min_rel_height=m.regions.min_rel_height)
    assert {r.found_by for r in fixed} == {"fixed"}
    assert all(len(_at(fixed, rt)) >= 1 for rt in (3.0, *LATE))
    # the windows tile the run, each at most window_min wide
    assert fixed[0].start == T[0] and fixed[-1].end == T[-1]
    assert all(a.end == b.start for a, b in zip(fixed, fixed[1:]))
    assert all(r.end - r.start <= m.regions.window_min + 1e-9 for r in fixed)
