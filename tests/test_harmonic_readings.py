"""Harmonic readings (refine.drop_harmonic_readings) and the adduct dedupe's hold, on synthetic
time-of-flight spectra of phosphorothioate oligonucleotides: resolving power 14 000 at m/z 800,
where the isotopologues of a synthetic 11.5 kDa species at charges 8-16 are one to two peak
widths apart and the comb also reads its ions at higher charges; and the isotope combs of lighter
species (decode.isotope_comb_charge) at a flat 15 000, where an 8 kDa species' comb is partly
resolved and a 16 kDa species is a hump, on profile sums and on the stick unions of centroided
scans."""

import numpy as np
import pytest

from lcmsdeconv.chem.adducts import AdductLibrary
from lcmsdeconv.chem.classes import class_isotope_pattern
from lcmsdeconv.chem.formula import Formula
from lcmsdeconv.chem.instrument import InstrumentModel, centroid_profile
from lcmsdeconv.core.model import Component, Run, Spectrum
from lcmsdeconv.deconv import pipeline as P
from lcmsdeconv.deconv.classical import make_predictor
from lcmsdeconv.deconv.decode import Candidate, dedupe_adduct_candidates
from lcmsdeconv.deconv.refine import drop_harmonic_readings

MP = 1.00727646688
TOF = InstrumentModel("tof", 14000.0, mz_ref=800.0, mz_exponent=0.8)
#: tripropylamine N-oxide, the oxidised ion-pairing amine: an adduct ladder on every species
TPAO = "C9H21NO"
LIB = AdductLibrary.from_mode("iprp", -1, include=(TPAO,), exclude=("TEA", "DIPEA", "HFIP", "K"),
                              max_per_type=2, max_total=3)
SHIFT = {s.label: s.mass for s in LIB.states()}
#: a time-of-flight axis: equal steps in sqrt(m/z), 0.02 m/z at m/z 730
AXIS = np.arange(np.sqrt(500.0), np.sqrt(2000.0), 0.000371) ** 2
#: a synthetic 11.5 kDa species
M = 11500.0
#: its charge states
ZH = {8: 0.25, 9: 0.45, 10: 0.7, 11: 0.9, 12: 1.0, 13: 0.95, 14: 0.75, 15: 0.5, 16: 0.25}
#: its C9H21NO ladder: one and two C9H21NO, as fractions of its base form
LADDER = (0.12, 0.04)


def _render(mass, heights, add=0.0, x=AXIS):
    """Profile of a ps_rna species of average mass ``mass`` (its ``add`` form) at {z: height}."""
    pat = class_isotope_pattern(mass, "ps_rna")
    m = pat.masses - pat.average_mass + mass + add
    a = pat.abundances / pat.abundances.max()
    y = np.zeros_like(x)
    for z, h in heights.items():
        for c, v in zip((m - z * MP) / z, a):
            if v < 1e-3:
                continue
            s = float(TOF.fwhm(c)) / 2.3548
            lo, hi = np.searchsorted(x, [c - 5 * s, c + 5 * s])
            y[lo:hi] += h * v * np.exp(-0.5 * ((x[lo:hi] - c) / s) ** 2)
    return y


def _comp(mass, cols, scale=1.0):
    """A component as the fit leaves it: its (charge, adduct label) coefficients."""
    cols = {(z, lab): v * scale for (z, lab), v in cols.items()}
    charges: dict = {}
    adducts: dict = {}
    for (z, lab), v in cols.items():
        charges[z] = charges.get(z, 0.0) + v
        adducts[lab or "base"] = adducts.get(lab or "base", 0.0) + v
    return Component(mass, sum(cols.values()), charges=charges, adducts=adducts,
                     compound_class="ps_rna", columns=cols)


def _species_spectrum():
    """The species with its C9H21NO form (12 % of it), and a fitted component of it."""
    tp = "+" + TPAO
    y = _render(M, {z: 1e5 * h for z, h in ZH.items()})
    y += _render(M, {z: 1e5 * LADDER[0] * h for z, h in ZH.items()}, SHIFT[tp])
    mono = _comp(M, {**{(z, ""): h for z, h in ZH.items()},
                     **{(z, tp): LADDER[0] * h for z, h in ZH.items()}}, 1e6)
    return y, mono


def test_readings_of_a_stronger_species_go_and_species_of_their_own_stay():
    y, mono = _species_spectrum()
    tp = "+" + TPAO
    # three times the species less two sodium exchanges: its +2Na form lies on the species' ions
    # at three times their charge (no exact multiple of anything), with weak flank columns
    na2 = SHIFT["+2Na"]
    harm = _comp(3 * M - na2, {**{(3 * z, "+2Na"): 0.2 for z in (10, 11, 12, 13)},
                               (36, ""): 0.04, (39, ""): 0.03, (33, tp): 0.02}, 2e5)
    # 39/14 of the species: its z = 14 read as z = 39, with a weak column of its own
    rational = _comp(39 / 14 * (M - 14 * MP) + 39 * MP, {(39, ""): 0.5, (31, ""): 0.1}, 1e5)
    # a genuine 25.7 kDa species: unresolved envelopes of its own at z 15-30
    gz = {z: float(np.exp(-0.5 * ((z - 22) / 4.0) ** 2)) for z in range(15, 31)}
    y = y + _render(25700.0, {z: 3e3 * h for z, h in gz.items()})
    real = _comp(25700.0, {(z, ""): h for z, h in gz.items()}, 6e4)
    # a non-covalent dimer: its odd states are its own, its even ones the species' ions
    dz = {z: float(np.exp(-0.5 * ((z - 24) / 3.0) ** 2)) for z in range(18, 31)}
    y = y + _render(2 * M, {z: 2e3 * h for z, h in dz.items() if z % 2})
    dimer = _comp(2 * M, {(z, ""): h for z, h in dz.items()}, 5e4)
    # lighter: half the species, its even states read at half their charge, and a genuine
    # 5.5 kDa shortmer with resolved envelopes of its own
    half = _comp(M / 2, {(z // 2, ""): h for z, h in ZH.items() if z % 2 == 0}, 1e5)
    sz = {z: float(np.exp(-0.5 * ((z - 6) / 1.5) ** 2)) for z in range(4, 10)}
    y = y + _render(5500.0, {z: 4e3 * h for z, h in sz.items()})
    short = _comp(5500.0, {(z, ""): h for z, h in sz.items()}, 1e5)
    trace: list = []
    kept = drop_harmonic_readings([mono, harm, rational, real, dimer, half, short], AXIS, y, -1,
                                  TOF, LIB, trace=trace)
    assert {round(c.mass, 1) for c in kept} == {M, 25700.0, 2 * M, 5500.0}
    dropped = sorted(r["candidate"] for r in trace if r["outcome"] == "harmonic_reading")
    assert np.allclose(dropped, sorted([harm.mass, rational.mass, half.mass]))
    assert all(r["mass"] == M for r in trace)
    # where nothing pairs them (a stronger component at under 1.25 times their mass, or no
    # stronger one), no window or ladder judges them, only the combs of lighter species: these
    # show on two of the 3 x reading's seven columns (the species' z 10 and 11; at its higher
    # charges its isotopologues are under 1.5 peak widths apart at this resolving power), under
    # half its fit, and on none of the rational reading's: both stay
    assert drop_harmonic_readings([harm, rational], AXIS, y, -1, TOF, LIB) == [harm, rational]
    assert drop_harmonic_readings([mono, harm], None, None, -1, TOF, LIB) == [mono, harm]


def test_a_reading_at_three_times_an_impurity_does_not_remove_it(monkeypatch):
    """A later pass drops charge harmonics of the species found so far (decode.drop_harmonics_of),
    not of the harmonic readings among them: a reading at three times a co-eluting impurity's
    mass, fitted in the first pass on the impurity's ions at three times their charge, would
    otherwise remove the impurity as its third."""
    imp = M + 57.0  # 5 % of the species
    y = _render(M, {z: 1e5 * h for z, h in ZH.items()})
    y = y + _render(imp, {z: 5e3 * h for z, h in ZH.items()})
    y = y + np.abs(np.random.default_rng(0).normal(0.0, 20.0, y.size))
    spec = Spectrum(AXIS, y, rt=10.0, polarity=-1, is_profile=True)
    mono = _comp(M, {(z, ""): h for z, h in ZH.items()}, 1e6)
    reading = _comp(3 * imp, {(3 * z, ""): h for z, h in ZH.items() if 8 <= z <= 11}, 2e5)
    params = P.DeconvParams(compound_class="ps_rna", class_candidates=("ps_rna",),
                            mass_range=(1000.0, 60000.0), charge_range=(2, 40),
                            adduct_mode="iprp", max_components=200)

    def second_pass():
        seen: list = []

        def refine_frame(candidates, grid, observed, *a, **k):
            # the first pass "fits" the species and the reading; the second ends the passes
            seen.append([c.mass for c in candidates])
            return ([mono, reading] if len(seen) == 1 else []), 0.5, observed.astype(float)

        monkeypatch.setattr(P, "refine_frame", refine_frame)
        P.deconvolve_spectrum(spec, make_predictor(None, z_max=40), params, TOF)
        return seen[1] if len(seen) > 1 else []  # no second fit: nothing was left to fit

    assert any(abs(m - imp) < 1.0 for m in second_pass())
    # without the reading test the impurity is the reading's third
    monkeypatch.setattr(P, "drop_harmonic_readings", lambda components, *a, **k: components)
    assert not any(abs(m - imp) < 1.0 for m in second_pass())


def _tpao_avg() -> float:
    return float(Formula(TPAO).avg_mass)


def test_the_strongest_candidates_keep_their_mass_against_a_much_weaker_partner():
    """An impurity one C9H21NO (within the dedupe's 0.5 Da) below the main species is a species
    of its own, not the main species' base form: under any realistic adduct load the base form
    is the strongest member of its ladder."""
    deltas = {TPAO: _tpao_avg()}
    below = M - _tpao_avg() + 0.4

    def run(partner_score, hold):
        strong = Candidate(M, 1.0, {11, 12, 13}, gate_charges={11, 12, 13}, gate_failed=set())
        weak = Candidate(below, partner_score, {11, 12}, gate_charges={11, 12})
        return dedupe_adduct_candidates([strong, weak], deltas, hold=hold)

    kept = run(0.05, hold=2)
    assert [round(c.mass, 2) for c in kept] == [M, round(below, 2)]
    assert kept[0].gate_charges == {11, 12, 13} and kept[0].charges == {11, 12, 13}
    # a partner with half its score or more is taken for its base form, as are much weaker
    # partners of candidates beyond the held ones. The moved candidate takes the gate verdicts
    # of a partner of comparable score and has none after a much weaker one
    for partner_score, hold, gate in ((0.6, 2, {11, 12}), (0.05, 0, None)):
        kept = run(partner_score, hold)
        assert len(kept) == 1 and abs(kept[0].mass - below) < 1e-9
        assert kept[0].gate_charges == gate and kept[0].charges == {11, 12, 13}
    # only the strongest candidates are held: the third keeps moving onto a weak partner
    cands = [Candidate(M, 1.0, {11, 12, 13}), Candidate(5000.0, 0.8, {5, 6}),
             Candidate(6000.0, 0.5, {6, 7}), Candidate(6000.0 - _tpao_avg(), 0.01, {6, 7})]
    kept = dedupe_adduct_candidates(cands, deltas, hold=2)
    assert sorted(round(c.mass, 2) for c in kept) == [5000.0, round(6000.0 - _tpao_avg(), 2), M]


def _adduct_ladder_scans(partner_offset=0.4):
    """Eight scans of the species with its C9H21NO ladder (12 and 4 %) and a 3 % impurity
    ``partner_offset`` Da above one C9H21NO below it, as a vendor writes them."""
    x = AXIS
    tp = SHIFT["+" + TPAO]
    y = _render(M, {z: 1e5 * h for z, h in ZH.items()}, x=x)
    for n, share in enumerate(LADDER, 1):
        y += _render(M, {z: 1e5 * share * h for z, h in ZH.items()}, n * tp, x=x)
    y += _render(M - _tpao_avg() + partner_offset, {z: 3e3 * h for z, h in ZH.items()}, x=x)
    rng = np.random.default_rng(1)
    scans = []
    for k, e in enumerate(np.exp(-0.5 * ((np.arange(8) - 3.5) / 1.5) ** 2)):
        s = y * e + np.abs(rng.normal(0.0, 30.0, x.size))
        keep = s > 90.0
        scans.append(Spectrum(x[keep], s[keep], rt=10.0 + 0.02 * k, polarity=-1, is_profile=True))
    return Run(scans).sum_frames(scans)


def test_an_impurity_one_adduct_below_does_not_cost_the_region_its_adduct_fold(monkeypatch):
    """The dedupe used to move the main species' candidate down onto a 3 % impurity whose mass
    lies 0.4 Da off one C9H21NO below it; the adduct evidence then tried the impurity's C9H21NO
    form, 0.4 Da off the main species, found none, and the region fitted no C9H21NO columns: the
    main species' adduct ladder (a seventh of its signal) was reported as two impurities."""
    spec = _adduct_ladder_scans()
    params = P.DeconvParams(compound_class="ps_rna", class_candidates=("ps_rna",),
                            mass_range=(1000.0, 60000.0), charge_range=(2, 40),
                            adduct_mode="iprp", adduct_include=(TPAO,), adduct_max_total=3,
                            adduct_max_per_type=2, max_components=200)

    def deconvolve():
        fr = P.deconvolve_spectrum(spec, make_predictor(None, z_max=40), params, TOF)
        return fr, max(fr.components, key=lambda c: c.intensity)

    fr, main = deconvolve()
    assert TPAO in fr.meta["adducts"]
    assert abs(main.mass - M) < 0.3
    assert 0.07 < main.adduct_fractions().get("+" + TPAO, 0.0) < 0.15  # 10 % of its forms
    assert not any(abs(c.mass - M - n * _tpao_avg()) < 1.0 for c in fr.components for n in (1, 2))
    # without the hold the fold is lost
    monkeypatch.setattr(P, "ADDUCT_EVIDENCE_SPECIES", 0)
    fr, main = deconvolve()
    assert TPAO not in fr.meta["adducts"]
    assert any(abs(c.mass - M - _tpao_avg()) < 1.0 for c in fr.components)


#: nusinersen, a published phosphorothioate 18-mer (7.1 kDa); 2 and 3 times its composition
NUSINERSEN = "C234H340N61O128P17S17"


def _nominal_pattern(formula):
    """Average masses and abundances of a formula's isotopologues, one per nominal mass."""
    from lcmsdeconv.chem.isotopes import isotope_pattern

    p = isotope_pattern(formula, threshold=1e-5)
    k = np.rint((p.masses - p.masses.min()) / 1.0033548).astype(int)
    a = np.bincount(k, weights=p.abundances)
    w = np.bincount(k, weights=p.abundances * p.masses)
    keep = a > 1e-4 * a.max()
    return w[keep] / a[keep], a[keep] / a[keep].sum()


def _oligo_family_scans(heavy: bool):
    """Twelve scans of the 7.1 kDa oligonucleotide (exact isotopes, so the class template is a
    little off its isotope comb, as on real data) at charges 4-12 with a C9H21NO ladder (0-4)
    and sodium forms, a PS-to-PO and a +16 Da impurity (5 and 3 %), on a time-of-flight axis
    with vendor thresholding; with ``heavy`` a co-eluting genuine 21 kDa species at charges
    15-30 (base and +C9H21NO) as well."""
    tp = Formula(TPAO).mono_mass
    na = (Formula("Na") - Formula("H")).mono_mass
    zh = {4: 0.15, 5: 0.35, 6: 0.60, 7: 0.85, 8: 1.0, 9: 0.90, 10: 0.65, 11: 0.40, 12: 0.20}
    forms = [(0.0, 0.75), (tp, 0.10), (2 * tp, 0.03), (3 * tp, 0.008), (4 * tp, 0.002),
             (na, 0.04), (na + tp, 0.03), (na + 2 * tp, 0.01), (2 * na, 0.007)]
    ions = []
    for formula, scale, fs in ((NUSINERSEN, 1.0, forms),
                               ("C234H340N61O129P17S16", 0.05, forms[:4]),
                               ("C234H340N61O129P17S17", 0.03, forms[:4])):
        m, a = _nominal_pattern(formula)
        ions += [(m + add, a, z, scale * h * f) for z, h in zh.items() for add, f in fs]
    if heavy:
        m, a = _nominal_pattern("C690H1010N180O380P51S51")
        hz = {z: 0.3 * float(np.exp(-0.5 * ((z - 22) / 4.0) ** 2)) for z in range(15, 31)}
        ions += [(m + add, a, z, h * f) for z, h in hz.items() for add, f in ((0.0, 0.8),
                                                                               (tp, 0.2))]
    x = np.arange(np.sqrt(500.0), np.sqrt(2200.0), 0.000371) ** 2
    y = np.zeros_like(x)
    for masses, ab, z, h in ions:
        for c, v in zip((masses - z * MP) / z, ab):
            s = float(TOF.fwhm(c)) / 2.3548
            lo, hi = np.searchsorted(x, [c - 5 * s, c + 5 * s])
            y[lo:hi] += 2.0e5 * h * v * np.exp(-0.5 * ((x[lo:hi] - c) / s) ** 2)
    rng = np.random.default_rng(3)
    scans = []
    for k, e in enumerate(np.exp(-0.5 * ((np.arange(12) - 5.0) / 2.0) ** 2)):
        s = y * e + np.abs(rng.normal(0.0, 20.0, x.size))
        keep = s > 60.0
        scans.append(Spectrum(x[keep], s[keep], rt=10.0 + 0.0167 * k, polarity=-1,
                              is_profile=True))
    return Run(scans).sum_frames(scans)


def test_an_oligonucleotide_family_on_a_time_of_flight_leaves_no_readings():
    """The comb reads the 7.1 kDa family's ions at higher charges as heavier species (the rule
    off, they are reported); they go, and a genuine co-eluting 21 kDa species stays."""
    params = P.DeconvParams(compound_class="ps_rna", class_candidates=("ps_rna",),
                            mass_range=(1000.0, 60000.0), charge_range=(2, 40),
                            adduct_mode="iprp", adduct_include=(TPAO,), adduct_max_total=3,
                            adduct_max_per_type=2, max_components=200)
    for heavy in (False, True):
        trace: list = []
        fr = P.deconvolve_spectrum(_oligo_family_scans(heavy), make_predictor(None, z_max=40),
                                   params, TOF, trace=trace)
        main = max(fr.components, key=lambda c: c.intensity)
        assert abs(main.mass - 7127.2) < 0.5
        above = [c for c in fr.components if c.mass > 1.25 * main.mass]
        if heavy:
            genuine = [c for c in above if abs(c.mass - 21121.4) < 2.0]
            assert len(genuine) == 1 and genuine[0].intensity > 0.3 * main.intensity
            # nothing else of any size (a 0.1 % sliver at z 36-40 is left)
            total = sum(c.intensity for c in fr.components)
            assert sum(c.intensity for c in above if c not in genuine) < 0.005 * total
        else:
            assert above == []
        assert sum(r.get("outcome") == "harmonic_reading" for r in trace) >= 4


#: a time-of-flight instrument of 15 000 resolving power at every m/z: the isotopologues of an
#: 8 kDa oligonucleotide lie 1.9 peak widths apart at any charge (partly resolved), those of a
#: 16 kDa or heavier species under one peak width (a hump)
FLAT_TOF = InstrumentModel("tof", 15000.0, mz_ref=800.0, mz_exponent=0.0)
FLAT_AXIS = np.arange(np.sqrt(500.0), np.sqrt(2500.0), 0.00024) ** 2
#: a synthetic 8 kDa phosphorothioate DNA and its charge states; a 16 kDa species
MONO = 8000.0
MONO_Z = {5: 0.2, 6: 0.6, 7: 0.7, 8: 0.6, 9: 0.9, 10: 1.0, 11: 0.9, 12: 0.4}
HEAVY_16 = 15998.0
#: the charge states of a 24 kDa species (z 15-30) and of a 16 kDa one (z 13-23)
Z24 = {z: float(np.exp(-0.5 * ((z - 22) / 4.0) ** 2)) for z in range(15, 31)}
Z16 = {z: float(np.exp(-0.5 * ((z - 18) / 3.0) ** 2)) for z in range(13, 24)}
FLAT_LIB = AdductLibrary.from_mode("iprp", -1, include=(TPAO,),
                                   exclude=("TEA", "DIPEA", "HFIP"), max_per_type=2, max_total=3)


def _render_flat(mass, heights, cls="ps_dna", scale=1.0, instrument=FLAT_TOF, axis=FLAT_AXIS):
    """``mass`` (average) of class ``cls`` at {z: height} on ``instrument`` (FLAT_TOF), read on
    ``axis`` (FLAT_AXIS); its m/z times ``scale`` (a scan's calibration)."""
    pat = class_isotope_pattern(mass, cls)
    m = pat.masses - pat.average_mass + mass
    a = pat.abundances / pat.abundances.max()
    y = np.zeros_like(axis)
    for z, h in heights.items():
        for c, v in zip((m - z * MP) / z * scale, a):
            if v < 1e-3:
                continue
            s = float(instrument.fwhm(c)) / 2.3548
            lo, hi = np.searchsorted(axis, [c - 5 * s, c + 5 * s])
            y[lo:hi] += h * v * np.exp(-0.5 * ((axis[lo:hi] - c) / s) ** 2)
    return y


def _flat_sum(parts, seed, centroided=False, n_scans=12, noise=30.0, cls="ps_dna"):
    """A region's summed spectrum of ``parts`` [(mass, {z: height})] with noise, as
    (m/z, intensity, is_profile): a profile, or with ``centroided`` what Run.sum_frames makes of
    ``n_scans`` centroided scans - each a share of the elution, calibrated a few ppm off the
    others and centroided at its local maxima as a vendor's centroider does - the union of
    their sticks."""
    rng = np.random.default_rng(seed)
    if not centroided:
        y = sum(_render_flat(m, hz, cls) for m, hz in parts)
        return FLAT_AXIS, y + np.abs(rng.normal(0.0, noise, FLAT_AXIS.size)), True
    share = np.exp(-0.5 * ((np.arange(n_scans) - 0.5 * (n_scans - 1)) / (0.25 * n_scans)) ** 2)
    share = share * n_scans / share.sum()
    scans = []
    for k, e in enumerate(share):
        scale = 1.0 + rng.normal(0.0, 2e-6)
        y = sum(_render_flat(m, {z: h * e for z, h in hz.items()}, cls, scale) for m, hz in parts)
        y = y + np.abs(rng.normal(0.0, noise, FLAT_AXIS.size))
        mz, apex, _width = centroid_profile(FLAT_AXIS, y, noise_sigma=noise, min_snr=3.0)
        scans.append(Spectrum(mz, apex.astype(np.float32), rt=10.0 + 0.01 * k, polarity=-1,
                              is_profile=False))
    s = Run(scans).sum_frames(scans)
    assert s.is_profile is False
    return s.mz.astype(float), s.intensity.astype(float), False


def _comb_at(mass, z, x, y, is_profile, z_max=None):
    """The comb charge read in the 0.6 Th window of ``mass`` at charge ``z``."""
    from lcmsdeconv.deconv.decode import isotope_comb_charge

    c = (mass - z * MP) / z
    return isotope_comb_charge(c, 0.6, x, y, float(FLAT_TOF.fwhm(c)), z_max or z,
                               is_profile=is_profile)


def test_a_resolved_isotope_comb_reads_its_charge_and_a_hump_none():
    """The 8 kDa species' comb reads its own charge; the 16 kDa species' states are humps
    (isotopologues 0.94 peak widths apart) and read None; a 16 kDa state on the 8 kDa species'
    ion at half its charge reads the lighter species' comb. The same on centroided scans, whose
    sticks are drawn with the instrument's line shape: resampled as a profile, the union of
    their sticks reads as one segment and the comb is lost or misread."""
    for centroided in (False, True):
        for z in (6, 9, 12):
            x, y, prof = _flat_sum([(MONO, {z: 1e5})], z, centroided)
            assert _comb_at(MONO, z, x, y, prof, 3 * z) == z, (centroided, z)
        for z in (13, 17, 21):
            x, y, prof = _flat_sum([(HEAVY_16, {z: 1e5})], z, centroided)
            assert _comb_at(HEAVY_16, z, x, y, prof) is None, (centroided, z)
        x, y, prof = _flat_sum([(2 * MONO, {18: 3e4}), (MONO, {9: 1e5})], 18, centroided)
        assert _comb_at(2 * MONO, 18, x, y, prof) == 9, centroided
    # a comb 1.4 peak widths apart (10.75 kDa) is scored but no answer (COMB_MIN_SEPARATION), and
    # noise alone reaches the contrast bar rarely (COMB_MIN_CONTRAST; without it, half the time)
    x, y, prof = _flat_sum([(10750.0, {9: 1e5})], 3)
    assert _comb_at(10750.0, 9, x, y, prof, 27) is None
    noise = [np.abs(np.random.default_rng(s).normal(0.0, 30.0, FLAT_AXIS.size)) for s in range(10)]
    assert sum(_comb_at(MONO, 9, FLAT_AXIS, n, True, 27) is not None for n in noise) <= 2


def _flat_components():
    """The 8 kDa species (its base form), a reading of it at three times its mass fitted on its
    ions at three times their charge (with a weak column of its own), and a genuine 24 kDa
    species 0.4 Da below three times the species, whose every third state lies on one of the
    species' ions."""
    form = Component(MONO, 3e5, charges=dict(MONO_Z), adducts={"base": 1.0},
                     compound_class="ps_dna", columns={(z, ""): 3e4 * h for z, h in MONO_Z.items()})
    reading = Component(3 * MONO, 6e5, compound_class="ps_dna",
                        columns={**{(3 * z, ""): 6e4 * h for z, h in MONO_Z.items() if z <= 10},
                                 (31, ""): 1e4})
    genuine = Component(3 * MONO - 0.4, 2e5, compound_class="ps_dna",
                        columns={(z, ""): 2e4 * h for z, h in Z24.items()})
    return form, reading, genuine


def test_readings_on_a_lighter_species_combs_go_and_a_hump_species_stays():
    """Where the instrument resolves a lighter species' isotopes but not the heavier reading's,
    a column on that species' ion shows its comb: the column is not the reading's own, whether
    or not the lighter species is the stronger fit (a reading fitted first takes the ions of
    the form it reads, and that form is then the weaker component), and a component without a
    stronger partner is judged by its combs alone. A genuine heavy species (a hump at every
    charge) and a 16 kDa species eluting on its own stay. The same on centroided scans; a
    reading dropped without a partner is attributed to nothing."""
    from lcmsdeconv.provenance import dropped_records

    for centroided in (False, True):
        form, reading, genuine = _flat_components()
        x, y, prof = _flat_sum([(MONO, {z: 1e5 * h for z, h in MONO_Z.items()})], 6, centroided)
        kept = drop_harmonic_readings([reading, form], x, y, -1, FLAT_TOF, FLAT_LIB,
                                      raw_profile=prof)
        assert kept == [form], centroided
        dropped: list = []
        trace: list = []
        assert drop_harmonic_readings([reading], x, y, -1, FLAT_TOF, FLAT_LIB, raw_profile=prof,
                                      trace=trace, dropped=dropped) == []
        assert [r["mass"] for r in trace if r["outcome"] == "harmonic_reading"] == [None]
        rec = dropped_records(dropped)
        assert [(r["step"], r["mass"], r["attributed_to"]) for r in rec] == [
            ("harmonic_reading", 3 * MONO, [])]
        # a genuine 24 kDa species beside the light one, and a 16 kDa species alone
        x, y, prof = _flat_sum([(MONO, {z: 1e5 * h for z, h in MONO_Z.items()}),
                                (3 * MONO - 0.4, {z: 3e4 * h for z, h in Z24.items()})], 6,
                               centroided)
        assert drop_harmonic_readings([form, genuine], x, y, -1, FLAT_TOF, FLAT_LIB,
                                      raw_profile=prof) == [form, genuine], centroided
        x, y, prof = _flat_sum([(HEAVY_16, {z: 5e4 * h for z, h in Z16.items()})], 7, centroided)
        alone = Component(HEAVY_16, 4e5, compound_class="ps_dna",
                          columns={(z, ""): 4e4 * h for z, h in Z16.items()})
        assert drop_harmonic_readings([alone], x, y, -1, FLAT_TOF, FLAT_LIB,
                                      raw_profile=prof) == [alone], centroided


def test_the_comb_test_off_keeps_the_judgement_of_0_1_2():
    """``comb_test`` False (deconvolution.harmonic_comb_test: false) judges as 0.1.2 did: the
    reading, stronger than the form it reads, has no stronger partner and is not judged, and the
    form keeps its columns by the isotope ladders they show; a reading alone stays. The method
    setting reaches the pipeline's parameters and results.json's software block."""
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.process import _deconv_params, software_block

    form, reading, _genuine = _flat_components()
    x, y, prof = _flat_sum([(MONO, {z: 1e5 * h for z, h in MONO_Z.items()})], 6)
    kept = drop_harmonic_readings([reading, form], x, y, -1, FLAT_TOF, FLAT_LIB, comb_test=False)
    assert kept == [reading, form]
    assert drop_harmonic_readings([reading], x, y, -1, FLAT_TOF, FLAT_LIB,
                                  comb_test=False) == [reading]
    method = Method.load("rda_iprp_neg_oligo")
    assert method.deconvolution.harmonic_comb_test is True
    assert _deconv_params(method).harmonic_comb_test is True
    method.deconvolution.harmonic_comb_test = False
    assert _deconv_params(method).harmonic_comb_test is False
    assert software_block(method)["settings"]["harmonic_comb_test"] is False
    assert P.DeconvParams().harmonic_comb_test is True


def test_the_comb_test_setting_is_true_or_false():
    """deconvolution.harmonic_comb_test is refused unless true or false (a quoted "false" would
    otherwise read as true), as the other switches 0.1.3 added are."""
    from lcmsdeconv.core.method import Method

    d = Method.load("rda_iprp_neg_oligo").to_dict()
    d["deconvolution"]["harmonic_comb_test"] = "false"
    with pytest.raises(ValueError, match="harmonic_comb_test must be true or false"):
        Method.from_dict(d)
    d["deconvolution"]["harmonic_comb_test"] = False
    assert Method.from_dict(d).deconvolution.harmonic_comb_test is False


def test_a_coeluting_dimer_keeps_its_odd_states_and_a_heavy_main_species_stays():
    """A dimer that co-elutes with its monomer has its even states on the monomer's ions (their
    combs show) but its odd states are humps of its own: it is not a reading (drop_multimers
    judges it by its elution). A heavy species alone in its region, a hump at every charge, is
    not judged against anything and stays: no isotope ladder is read off a smooth hump (the
    four-peak ladder test, not used there, finds ripples on one)."""
    form = Component(MONO, 3e6, compound_class="ps_dna",
                     columns={(z, ""): 3e5 * h for z, h in MONO_Z.items()})
    dimer = Component(2 * MONO, 3e5, compound_class="ps_dna",
                      columns={(z, ""): 3e4 * h for z, h in Z16.items()})
    x, y, prof = _flat_sum([(MONO, {z: 1e5 * h for z, h in MONO_Z.items()}),
                            (2 * MONO, {z: 2e4 * h for z, h in Z16.items()})], 8)
    assert drop_harmonic_readings([form, dimer], x, y, -1, FLAT_TOF, FLAT_LIB) == [form, dimer]
    # a 33 kDa protein on its own: unresolved at every charge (0.45 peak widths apart)
    pz = {z: float(np.exp(-0.5 * ((z - 30) / 5.0) ** 2)) for z in range(20, 41)}
    x, y, prof = _flat_sum([(33000.0, {z: 1e5 * h for z, h in pz.items()})], 9, cls="peptide")
    main = Component(33000.0, 4e6, compound_class="peptide",
                     columns={(z, ""): 2e5 * h for z, h in pz.items()})
    assert drop_harmonic_readings([main], x, y, -1, FLAT_TOF, FLAT_LIB) == [main]


def test_the_ions_of_a_dropped_reading_stay_its_partner_s():
    """A reading dropped as the species' ions read at other charges takes its weak column of its
    own with it: that ion is the reading's partner's too, and a weaker reading fitted on it (and
    on nothing else of note) goes, although no kept component fitted that ion."""
    form = Component(MONO, 1e6, compound_class="ps_dna",
                     columns={(z, ""): 1e5 * h for z, h in MONO_Z.items()})
    first = Component(3 * MONO, 3e5, compound_class="ps_dna",
                      columns={**{(3 * z, ""): 6e4 * h for z, h in MONO_Z.items() if z <= 10},
                               (31, ""): 1e4})
    # a weaker heavy component whose main column lies on the first reading's own column
    mz31 = (3 * MONO - 31 * MP) / 31
    second = Component(40 * (mz31 + MP), 1e5, compound_class="ps_dna",
                       columns={(40, ""): 8e3, (41, ""): 2e3})
    x, y, _prof = _flat_sum([(MONO, {z: 1e5 * h for z, h in MONO_Z.items()})], 6)
    trace: list = []
    kept = drop_harmonic_readings([form, first, second], x, y, -1, FLAT_TOF, FLAT_LIB,
                                  trace=trace)
    assert kept == [form]
    assert [(round(r["candidate"]), r["mass"]) for r in trace] == [(round(first.mass), MONO),
                                                                    (round(second.mass), MONO)]
    # 0.1.2 kept it: nothing it was judged against had fitted that ion
    assert drop_harmonic_readings([form, first, second], x, y, -1, FLAT_TOF, FLAT_LIB,
                                  comb_test=False) == [form, second]


def test_the_pipeline_hands_the_step_the_data_type_and_the_setting(monkeypatch):
    """deconvolve_spectrum gives drop_harmonic_readings the summed spectrum's type (the sticks of
    centroided scans are drawn for the comb test, not interpolated) and harmonic_comb_test. A
    reading fitted before the form it reads, on centroided scans: with the comb test the reading
    goes; without it (0.1.2) it is reported beside the form. Where multimers are the point
    (suppress_multimers false, sec_native) the step does not run at all."""
    x, y, _prof = _flat_sum([(MONO, {z: 1e5 * h for z, h in MONO_Z.items()})], 6,
                            centroided=True)
    spec = Spectrum(x, y.astype(np.float32), rt=10.0, polarity=-1, is_profile=False)
    seen: list = []
    real = P.drop_harmonic_readings

    def spy(components, *a, **k):
        seen.append((k.get("raw_profile"), k.get("comb_test")))
        return real(components, *a, **k)

    monkeypatch.setattr(P, "drop_harmonic_readings", spy)

    def run(comb_test, suppress=True):
        form, reading, _genuine = _flat_components()
        fits: list = []

        def refine_frame(candidates, grid, observed, *a, **k):
            fits.append(1)  # the first pass "fits" the reading and the form; nothing after
            return ([reading, form] if len(fits) == 1 else []), 0.5, observed.astype(float)

        monkeypatch.setattr(P, "refine_frame", refine_frame)
        params = P.DeconvParams(compound_class="ps_dna", class_candidates=("ps_dna",),
                                mass_range=(1000.0, 60000.0), charge_range=(2, 40),
                                adduct_mode="iprp", adduct_include=(TPAO,), max_components=200,
                                harmonic_comb_test=comb_test, suppress_multimers=suppress)
        fr = P.deconvolve_spectrum(spec, make_predictor(None, z_max=40), params, FLAT_TOF)
        return [c for c in fr.components], form, reading

    seen.clear()
    kept, form, reading = run(True)
    assert kept == [form]
    assert seen and set(seen) == {(False, True)}
    seen.clear()
    kept, form, reading = run(False)
    assert len(kept) == 2 and form in kept and reading in kept
    assert seen and set(seen) == {(False, False)}
    seen.clear()
    kept, form, reading = run(True, suppress=False)
    assert len(kept) == 2 and form in kept and reading in kept
    assert seen == []


def test_a_species_the_data_resolve_better_than_the_model_keeps_its_columns():
    """Data more resolved than the method's instrument model: a 19 kDa species' isotopes,
    rendered at a resolving power of 50 000, are a comb 2.6 peak widths apart at its charges,
    while the model (15 000) holds them unresolvable (0.8 of its peak width). Read only at the
    charges whose spacing is one of the model's peak widths or more, its own comb scored best at
    about a third of its charge, passed for a lighter species' comb at every column, and the
    species, alone in its region, went. Every charge the axis can show is scored: its own wins,
    and that is no lighter species' comb. A reading on a lighter species' comb still goes."""
    sharp = InstrumentModel("tof", 50000.0, mz_ref=800.0, mz_exponent=0.0)
    axis = np.arange(np.sqrt(500.0), np.sqrt(2500.0), 0.00006) ** 2
    rng = np.random.default_rng(10)
    mass = 18900.0
    zh = {z: float(np.exp(-0.5 * ((z - 18) / 3.0) ** 2)) for z in range(12, 26)}
    y = _render_flat(mass, {z: 1e5 * h for z, h in zh.items()}, instrument=sharp, axis=axis)
    y = y + np.abs(rng.normal(0.0, 30.0, axis.size))
    for z in (12, 18, 24):
        assert _comb_at(mass, z, axis, y, True) is None, z
    alone = Component(mass, 4e5, compound_class="ps_dna",
                      columns={(z, ""): 4e4 * h for z, h in zh.items()})
    assert drop_harmonic_readings([alone], axis, y, -1, FLAT_TOF, FLAT_LIB) == [alone]
    # an 8 kDa species on the same sharp data, and a reading of it at three times its mass
    form, reading, _genuine = _flat_components()
    y8 = _render_flat(MONO, {z: 1e5 * h for z, h in MONO_Z.items()}, instrument=sharp, axis=axis)
    y8 = y8 + np.abs(rng.normal(0.0, 30.0, axis.size))
    assert drop_harmonic_readings([reading, form], axis, y8, -1, FLAT_TOF, FLAT_LIB) == [form]


def test_the_comb_limit_keeps_a_species_own_comb_read_a_charge_low_and_judges_a_4_3_reading():
    """The comb charge counts against a column only at z / 1.25 or below. A genuine 19 kDa species
    alone at a resolving power of 30 000 (its isotopologues 1.6 peak widths apart) has its own comb
    read one charge below its own at nearly every state (neighbouring charges share the axis' lag
    there): it stays. A reading at 4/3 of the 8 kDa species (its z 3k ions read at 4k), alone,
    shows that species' comb at 3/4 of its charge: it goes."""
    tof30 = InstrumentModel("tof", 30000.0, mz_ref=800.0, mz_exponent=0.0)
    axis = np.arange(np.sqrt(500.0), np.sqrt(2500.0), 0.00012) ** 2
    mass = 19000.0
    zh = {z: float(np.exp(-0.5 * ((z - 19.0) / 4.0) ** 2)) for z in range(10, 32)}
    y = _render_flat(mass, {z: 1e5 * h for z, h in zh.items()}, instrument=tof30, axis=axis)
    y = y + np.abs(np.random.default_rng(11).normal(0.0, 30.0, axis.size))
    alone = Component(mass, 4e5, compound_class="ps_dna",
                      columns={(z, ""): 4e4 * h for z, h in zh.items()})
    assert drop_harmonic_readings([alone], axis, y, -1, tof30, FLAT_LIB) == [alone]
    x, y8, prof = _flat_sum([(MONO, {z: 1e5 * h for z, h in MONO_Z.items()})], 6)
    reading = Component(4 * MONO / 3, 4e5, compound_class="ps_dna",
                        columns={(4 * k, ""): 4e4 * MONO_Z[3 * k] for k in (2, 3, 4)})
    assert drop_harmonic_readings([reading], x, y8, -1, FLAT_TOF, FLAT_LIB) == []


def test_columns_the_instrument_resolves_are_not_judged_by_combs():
    """Where the instrument resolves a component's isotopes (a 6 kDa component at 15 000: 2.5 peak
    widths apart) the comb test does not judge its columns, even where they lie on a lighter
    species' comb (a 3 kDa species at half the charge): species that the instrument resolves
    (Orbitrap oligonucleotides, small molecules) are left to the isotope tests that read their own
    combs."""
    light = 3000.0
    lz = {2: 0.6, 3: 1.0, 4: 0.8, 5: 0.4}
    x, y, prof = _flat_sum([(light, {z: 1e5 * h for z, h in lz.items()})], 12)
    double = Component(2 * light, 4e5, compound_class="ps_dna",
                       columns={(2 * z, ""): 4e4 * h for z, h in lz.items()})
    assert drop_harmonic_readings([double], x, y, -1, FLAT_TOF, FLAT_LIB) == [double]
