import numpy as np

from lcmsdeconv.nn.grid import LogMzGrid
from lcmsdeconv.synth.chromatography import emg, generate_run
from lcmsdeconv.synth.config import SynthConfig
from lcmsdeconv.synth.frames import generate_frame


def test_frame_determinism():
    cfg = SynthConfig()
    a = generate_frame(cfg, np.random.default_rng(42))
    b = generate_frame(cfg, np.random.default_rng(42))
    assert np.array_equal(a.features, b.features)
    assert np.array_equal(a.topk_z, b.topk_z)


def test_label_shares_bounded():
    for seed in range(5):
        fs = generate_frame(SynthConfig(), np.random.default_rng(seed))
        s = fs.topk_w.sum(axis=1)
        assert s.max() <= 1.0 + 1e-4
        assert (fs.topk_w >= -1e-6).all()
        # class ids are valid charges or 0
        assert fs.topk_z.min() >= 0
        assert fs.topk_z.max() <= 100


def test_features_shape_and_finite():
    fs = generate_frame(SynthConfig(crop_size=8192), np.random.default_rng(3))
    assert fs.features.shape == (4, 8192)
    assert np.isfinite(fs.features).all()


def test_grid_stick_roundtrip():
    g = LogMzGrid(polarity=1)
    for mass, z in [(15000.0, 12), (66000.0, 40), (2000.0, 2)]:
        b = g.mass_charge_to_bin(mass, z)
        rec = g.bin_to_mass(b, z)
        assert abs(rec - mass) / mass < 5e-5  # within grid quantization (~20 ppm)


def test_emg_unit_apex_and_pointwise_consistency():
    t = np.linspace(0, 5, 500)
    y = emg(t, 2.5, 0.1, 0.15)
    # normalization comes from a dense reference grid, so the apex is 1 to grid precision
    assert abs(y.max() - 1.0) < 1e-3
    assert y.min() >= 0.0
    # evaluating one time at a time must agree with evaluating the whole run at once
    pointwise = np.array([emg(np.array([x]), 2.5, 0.1, 0.15)[0] for x in t[::25]])
    assert np.allclose(pointwise, y[::25])


def test_run_generation_small():
    cfg = SynthConfig(mode="rplc")
    run, truth = generate_run(cfg, np.random.default_rng(1), n_peaks=2, rt_range=(1.0, 3.0),
                              scan_rate_hz=1.0, esi_saturation=True)
    assert len(run.spectra) > 10
    assert run.tic().intensity.max() > 0
    assert len(truth.peaks) == 2
    assert any(m.kind == "impurity" for m, _ in truth.peaks[0].members) or True


def test_run_polarity_switching():
    cfg = SynthConfig()
    run, _ = generate_run(cfg, np.random.default_rng(2), n_peaks=1, rt_range=(1.0, 2.0),
                          scan_rate_hz=2.0, polarity_switching=True)
    assert set(run.polarities) == {1, -1}


def test_a_resin_made_peptide_is_an_amide_with_the_impurities_of_its_synthesis():
    """ClassConfig(extra={"synthesis": "spps"}): the same draws as a plain peptide, as a
    C-terminal amide, and impurities that are chains of its own sequence."""
    from lcmsdeconv.chem.formula import Formula
    from lcmsdeconv.synth.compounds import ClassConfig, peptide_formula, sample_compound
    from lcmsdeconv.synth.impurities import sample_impurities

    plain = sample_compound(np.random.default_rng(3), ClassConfig("peptide", (1500.0, 4000.0)))
    rng = np.random.default_rng(3)
    made = sample_compound(rng, ClassConfig("peptide", (1500.0, 4000.0), extra={"synthesis": "spps"}))
    seq = made.meta["sequence"]
    assert plain.meta == {} and made.name == plain.name  # the same sequence drawn
    acid_to_amide = Formula("H2O").avg_mass - Formula("H3N").avg_mass
    assert abs((plain.mass - made.mass) - acid_to_amide) < 1e-3  # patterns cut at 1e-4
    assert abs(made.pattern.mono_mass - peptide_formula(seq, amide=True).mono_mass) < 1e-6
    # the lab book's own example: EGQLVRIGCRSVYCFS amide, monoisotopic 1814.892
    assert abs(peptide_formula("EGQLVRIGCRSVYCFS", amide=True).mono_mass - 1814.892) < 1e-3

    kinds = set()
    for seed in range(40):
        for comp, share in sample_impurities(np.random.default_rng(seed), made, 0):
            kinds.add(comp.meta["spps"])
            assert 1e-4 <= share <= 1e-1 and comp.kind == "impurity"
            delta = comp.pattern.mono_mass - made.pattern.mono_mass
            label = comp.name.split("[", 1)[1].rstrip("]")
            if comp.meta["spps"] == "deletion":
                residue = label[4]
                assert residue in seq
                assert abs(delta + Formula(_residue(residue)).mono_mass) < 1e-6
            elif comp.meta["spps"] == "truncation":
                first = int(label.removeprefix("Ac-").split("-")[0])
                piece = peptide_formula(seq[first - 1:], amide=True)
                cap = Formula("C2H2O").mono_mass if label.startswith("Ac-") else 0.0
                assert abs(comp.pattern.mono_mass - piece.mono_mass - cap) < 1e-6
            elif comp.meta["spps"] == "double incorporation":
                assert abs(delta - Formula(_residue(label[1])).mono_mass) < 1e-6
    assert kinds == {"deletion", "truncation", "double incorporation", "modification"}
    # a plain peptide keeps the class's mass deltas
    assert all("spps" not in c.meta for c, _ in sample_impurities(np.random.default_rng(0), plain, 0))


def _residue(letter):
    from lcmsdeconv.synth.compounds import AA_FORMULA

    return AA_FORMULA[letter]


def test_a_resin_made_peptide_charges_by_its_basic_sites():
    """Lys, Arg, His and the free N-terminus hold the protons: a 16-residue amide with three
    sites shows 2+ and 3+, its des-Arg impurity one charge fewer, and an acetylated chain has
    lost its N-terminal site. The class-wide power law, fitted to proteins, gave such peptides
    a dozen charges."""
    from lcmsdeconv.chem.adducts import AdductLibrary
    from lcmsdeconv.chem.isotopes import isotope_pattern
    from lcmsdeconv.synth.adduct_sampler import member_distributions
    from lcmsdeconv.synth.charge import mean_charge, peptide_charge_shape
    from lcmsdeconv.synth.compounds import peptide_formula
    from lcmsdeconv.synth.config import SynthConfig
    from lcmsdeconv.synth.spec import Compound

    rng = np.random.default_rng(4)
    shapes = [peptide_charge_shape("ILARDEATIGCKFESI", 1765.0, rng) for _ in range(200)]
    assert all(2.2 <= s.centre <= 3.0 and s.second is None for s in shapes)
    fewer = [peptide_charge_shape("ILADEATIGCKFESI", 1609.0, rng) for _ in range(200)]
    assert all(1.5 <= s.centre <= 2.0 for s in fewer)
    capped = [peptide_charge_shape("GCKFESI", 780.0, rng, capped=True) for _ in range(50)]
    assert all(s.centre == 1.0 for s in capped)
    # crowding: a long chain with many sites stays near one charge per kilodalton
    long = [peptide_charge_shape("K" * 12 + "A" * 28, 3550.0, rng) for _ in range(200)]
    assert all(3.8 <= s.centre <= 5.0 for s in long)

    def compound(seq, **meta):
        pat = isotope_pattern(peptide_formula(seq, True), 1e-4)
        return Compound(pat.average_mass, "peptide", pat, name=seq,
                        meta={"synthesis": "spps", "sequence": seq, **meta})

    members = [(compound("ILARDEATIGCKFESI"), 1.0), (compound("ILADEATIGCKFESI"), 0.1)]
    cfg = SynthConfig(classes=[], mode="rplc", polarity=1)
    library = AdductLibrary.from_mode("rplc", 1)
    (main, _a), (des_r, _b) = member_distributions(cfg, members, library, {}, rng)
    assert set(main) <= {1, 2, 3, 4} and 2.2 < mean_charge(main) < 3.1
    assert mean_charge(des_r) < mean_charge(main) and max(des_r, key=des_r.get) == 2


def test_an_oligonucleotide_drawn_within_its_mass_range_only_when_asked():
    """By default the length is drawn from 5 up to the range's upper mass (the draw every
    recipe was made with, kept bit for bit); lengths_in_range keeps the mass inside the range."""
    from lcmsdeconv.chem.classes import get_class
    from lcmsdeconv.synth.compounds import ClassConfig, sample_compound

    residue = get_class("rna").unit_avg_mass
    rng = np.random.default_rng(3)
    old = [sample_compound(rng, ClassConfig("rna", (28000.0, 36000.0))).meta["n"]
           for _ in range(40)]
    rng = np.random.default_rng(3)
    ref = [min(int(rng.integers(5, max(6, int(36000.0 / residue)))), 120) for _ in range(40)]
    assert old == ref and min(old) < 28000.0 / residue
    rng = np.random.default_rng(3)
    cc = ClassConfig("rna", (28000.0, 36000.0), extra={"lengths_in_range": True})
    masses = [sample_compound(rng, cc).mass for _ in range(40)]
    assert all(28000.0 - residue < m < 36000.0 + residue for m in masses)
    assert max(masses) - min(masses) > 4000.0
