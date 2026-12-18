"""Recipe v7 (``--recipe v7``): v6 with spectra at a resolving power of 1 000-5 000 and polymer
series.

The polymer option (``SynthConfig.polymer_prob``) is off elsewhere and leaves the earlier
recipes' frames and resume fingerprints as they were. A v7 network reads the isotope-charge
channels by the method, as a v6 one does (its low-resolution peptide spectra carry them).
"""

import importlib.util
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.synth import polymer
from lcmsdeconv.synth.config import SynthConfig, settings_repr
from lcmsdeconv.synth.frames import generate_frame, sample_scene

ROOT = Path(__file__).resolve().parents[1]


def _script():
    spec = importlib.util.spec_from_file_location("train_charge_net",
                                                  ROOT / "scripts" / "train_charge_net.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_v7_is_v6_with_four_components():
    script = _script()
    v6, v7 = script.mixture_v6(), script.mixture_v7()
    assert len(v7) == len(v6) + 4
    assert sum(w for w, _ in v7) == pytest.approx(1.0)
    rest = 1.0 - sum(script.V7_WEIGHTS.values())
    for (w6, c6), (w7, c7) in zip(v6, v7):
        assert w7 == pytest.approx(w6 * rest)
        assert settings_repr(c7) == settings_repr(c6)
    added = dict(zip(script.V7_WEIGHTS, v7[len(v6):]))
    for name, (weight, cfg) in added.items():
        assert weight == script.V7_WEIGHTS[name]
        assert cfg.instrument_kind == "tof" and cfg.scan_range == "instrument"
        assert cfg.background_strong_prob == 0.25 and cfg.crop_size == script.V3_WINDOW
    low = script.V7_LOW_RESOLUTION
    assert low == (1000.0, 5000.0)
    for name in ("low_peptide", "low_general", "low_oligo"):
        assert added[name][1].resolution_range == low and added[name][1].polymer_prob == 0.0
    peptides = added["low_peptide"][1]
    assert peptides.iso_any_instrument and peptides.iso_neighbour_share
    assert [c.extra.get("synthesis") for c in peptides.classes] == ["spps"]
    assert not any(added[n][1].iso_any_instrument for n in ("low_general", "low_oligo", "polymer"))
    assert added["low_oligo"][1].polarity == -1 and added["low_oligo"][1].mode == "iprp"
    poly = added["polymer"][1]
    assert poly.polymer_prob == 1.0 and poly.n_main_range == (0, 1)
    assert poly.resolution_range == script.V7_POLYMER_RESOLUTION
    # v6's components keep the fingerprints they had, which do not name the new setting
    assert "polymer_prob" not in settings_repr(v6)
    assert "polymer_prob=1.0" in settings_repr(v7)
    assert script.ISO_BY_METHOD == ("v6", "v7")


def test_a_frame_without_the_option_draws_no_polymer():
    from lcmsdeconv.chem.adducts import AdductLibrary

    cfg = SynthConfig(crop_size=32768)
    lib = AdductLibrary.from_mode(cfg.mode, cfg.polarity)
    a = sample_scene(cfg, np.random.default_rng(5), lib)
    b = sample_scene(replace(cfg, polymer_prob=0.0), np.random.default_rng(5), lib)
    assert "polymer" not in a.meta and len(a.components) == len(b.components)
    assert all(c.compound.compound_class != "polymer" for c in a.components)


def test_the_training_series_leave_plga_out():
    units = {u for _n, _e, us in polymer.TRAINING_SERIES for u in us}
    assert polymer.GA not in units
    assert not any(set(us) == {polymer.LA, polymer.GA} for _n, _e, us in polymer.TRAINING_SERIES)
    assert sum(w for w, _c in polymer.TRAINING_CARRIERS) == pytest.approx(1.0)


def test_negative_binomial_counts_are_broader_than_poisson():
    mean = 30.0
    for shape in (3.0, 40.0):
        c = polymer.negative_binomial_counts(mean, shape)
        n = np.array(list(c))
        w = np.array(list(c.values()))
        m = (n * w).sum() / w.sum()
        var = ((n - m) ** 2 * w).sum() / w.sum()
        assert m == pytest.approx(mean, rel=0.05)
        assert var == pytest.approx(mean + mean * mean / shape, rel=0.1)
    p = polymer.poisson_counts(mean)
    assert len(polymer.negative_binomial_counts(mean, 3.0)) > len(p)


def test_polymer_frames_hold_series_of_oligomers_at_their_charges():
    script = _script()
    cfg = dict(zip(script.V7_WEIGHTS, script.mixture_v7()[-4:]))["polymer"][1]
    names = {n for n, _e, _u in polymer.TRAINING_SERIES}
    seen = set()
    for seed in range(6):
        fs = generate_frame(cfg, np.random.default_rng(seed))
        assert fs.meta["polymer"] is True
        oligomers = [t for t in fs.truths if t.compound_class == "polymer"]
        assert len(oligomers) >= 5
        seen |= {t.name.rsplit(" (", 1)[0] for t in oligomers}
        assert len([t for t in fs.truths if t.compound_class not in ("polymer", "background")
                    and t.kind == "main"]) <= 1
        # the labels hold the series' charges
        assert (fs.topk_z[:, 0] > 0).sum() > 100
    assert seen <= names and len(seen) >= 3
    # every oligomer's charges are at m/z 180 or above, its fractions sum to one, and its
    # carriers are those drawn
    rng = np.random.default_rng(11)
    comps = polymer.sample_training_series(rng, 1e6, 40)
    for ci in comps:
        assert sum(ci.charges.values()) == pytest.approx(1.0)
        assert all(ci.compound.mass / z >= polymer.TRAINING_MIN_MZ or ci.charges == {1: 1.0}
                   for z in ci.charges)
        for z, states in ci.adducts.items():
            assert sum(states.values()) == pytest.approx(1.0)
            for st in states:
                assert sum(k for _n, k in st.counts) <= z
    assert max(ci.intensity for ci in comps) == pytest.approx(1e6)


def test_oligomer_masses_are_their_formulas():
    pat = polymer._oligomer("H2O", (polymer.EO,), (20,))
    # the pattern's average leaves out isotopologues under 1e-5 of the strongest
    assert pat.average_mass == pytest.approx((Formula("H2O") + Formula("C2H4O") * 20).avg_mass,
                                             abs=1e-3)
    assert polymer._oligomer("H2O", (polymer.EO,), (20,)) is pat  # cached


def test_low_resolution_peptide_frames_carry_the_channels_with_a_low_isotope_limit():
    script = _script()
    added = dict(zip(script.V7_WEIGHTS, script.mixture_v7()[-4:]))
    low = replace(added["low_peptide"][1], iso_channels=True)
    qtof = replace(script.mixture_v6()[-1][1], iso_channels=True)
    for seed in (1, 2):
        a = generate_frame(low, np.random.default_rng(seed))
        b = generate_frame(qtof, np.random.default_rng(seed))
        assert a.meta["isotope_mode"] is True and a.meta["resolution"] <= 5000
        assert b.meta["resolution"] >= 40000
        # the isotope limit (channel 6) is far lower at the low resolving power
        assert a.features[6].max() < b.features[6].max()
    for name in ("low_general", "low_oligo", "polymer"):
        cfg = replace(added[name][1], iso_channels=True)
        fs = generate_frame(cfg, np.random.default_rng(3))
        assert not fs.features[4:7].any() and "isotope_mode" not in fs.meta


def test_training_refuses_v7_without_iso_by_method():
    pytest.importorskip("torch")
    from lcmsdeconv.nn.train import TrainConfig, train

    cfg = TrainConfig(arch="ladder", model_size="small", window=131072, iso_channels=True,
                      iso_by_method=False, epochs=1, train_len=1, val_len=1)
    with pytest.raises(ValueError, match="iso_by_method"):
        train(cfg, synth_config=_script().mixture_v7())
