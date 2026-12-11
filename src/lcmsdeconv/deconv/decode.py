"""Decode NN charge maps into candidate neutral masses via a mass histogram."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..nn.grid import LogMzGrid


class ChargeSupport:
    """Which charges contributed to each mass-histogram bin, without a per-bin Python set.

    Contributions are kept as flat (bin, charge) arrays sorted by bin; the charges supporting a
    bin range are then a slice, which keeps histogram accumulation vectorized.
    """

    __slots__ = ("bins", "charges", "n", "_starts", "weights", "top1")

    def __init__(self, bins: np.ndarray, charges: np.ndarray, n: int,
                 weights: np.ndarray | None = None, top1: np.ndarray | None = None):
        order = np.argsort(bins, kind="stable")
        self.bins = bins[order]
        self.charges = charges[order]
        self.n = n
        # each vote's weight and whether it is the estimator's first choice for its bin
        self.weights = None if weights is None else np.asarray(weights, dtype=np.float64)[order]
        self.top1 = None if top1 is None else np.asarray(top1, dtype=bool)[order]
        self._starts = np.searchsorted(self.bins, np.arange(n + 1))

    def charges_in(self, lo: int, hi: int, min_top1: float = 0.0) -> set[int]:
        """The charges voting within [lo, hi). With ``min_top1`` above 0 a charge counts only
        when at least that share of its own vote weight comes from first-choice votes (any value
        up to 1e-9: at least one first-choice vote names it)."""
        a = int(self._starts[max(0, min(lo, self.n))])
        b = int(self._starts[max(0, min(hi, self.n))])
        if b <= a:
            return set()
        if min_top1 <= 0 or self.weights is None:
            return set(np.unique(self.charges[a:b]).tolist())
        u, inv = np.unique(self.charges[a:b], return_inverse=True)
        w = self.weights[a:b]
        wz = np.bincount(inv, weights=w, minlength=u.size)
        w1 = np.bincount(inv, weights=np.where(self.top1[a:b], w, 0.0), minlength=u.size)
        return set(u[(w1 > 0) & (w1 >= min_top1 * wz)].tolist())


@dataclass
class Candidate:
    mass: float
    score: float
    charges: set[int] = field(default_factory=set)
    intensity: float = 0.0
    # seen at one charge state only, the charge fixed by resolved isotope spacing
    single_charge: bool = False
    # where the class's isotope pattern puts this species' resolved isotopologues against where
    # the data show them, in ln(mass) units: templates are built at mass * exp(template_shift)
    template_shift: float = 0.0
    # the charge states whose own envelopes passed the gate (refine_candidate_masses), as
    # opposed to every state the charge map voted for: None before the gate
    gate_charges: set[int] | None = None
    # the voted states the gate measured and rejected (an envelope that moved off, contradicted
    # the charge by its isotopes, was discontinuous, belonged to another mass or did not
    # co-elute): another species' signal lies under them. None before the gate
    gate_failed: set[int] | None = None
    # the states refine.observed_charges added beyond the voted ones at this mass, each above
    # the noise, with its isotope comb and co-eluting with the voted band. None before the fit
    observed_extra: set[int] | None = None
    # whether refine.align_candidate placed the templates on a tooth of the candidate's own
    # isotope comb (where the overlap search ran into its window's edge, or stopped between the
    # comb's teeth)
    comb_placed: bool = False
    # the adduct mass steps refine's adduct walk took down to this candidate's mass (set on the
    # lighter candidate the walk returns; empty on a candidate that did not walk)
    walk_steps: tuple = ()
    # the charge states the gate found by a targeted search from one state that resolved isotope
    # spacing fixes (lcmsdeconv.deconv.targeted): charge -> the count's record. None otherwise
    targeted: dict | None = None
    # passed the gate only by one of its relaxed tests (a co-eluting subset of its charge states,
    # ``coelution_subset``; one state and a targeted search from it, ``targeted_search``): such a
    # candidate does not take a candidate that passed without them as its adduct form
    # (:func:`dedupe_adduct_candidates`, ``refine.refine_frame``,
    # ``refine.drop_coincident_adducts``)
    relaxed: bool = False


def accumulate_mass_histogram(
    grid: LogMzGrid,
    intensity: np.ndarray,
    prediction,
    noise_sigma: float,
    snr: float = 3.0,
    prob_min: float = 0.05,
    mass_step: float = 5e-6,
    mass_min: float = 100.0,
    mass_max: float = 500000.0,
    z_min: int = 1,
    z_max: int = 100,
    apex_floor: float = 0.2,
    top2_after_z1: float | None = None,
    iso_z: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, ChargeSupport]:
    """Accumulate charge-weighted intensity into a log-mass histogram.

    Returns (log_mass_axis, weighted_intensity, charge_support_sets).

    Two options restrain a network's votes (both off by default; the comb estimator needs
    neither): ``top2_after_z1``, no second-choice vote on a bin whose first choice is z = 1 with
    at least this probability; ``iso_z`` (the isotope reader's charge per bin, 0 where it reads
    none), no vote for a charge other than the reader's on a bin it reads.
    """
    thr = snr * noise_sigma
    lm_min, lm_max = np.log(mass_min), np.log(mass_max)
    n = int((lm_max - lm_min) / mass_step) + 1
    hist = np.zeros(n, dtype=np.float64)
    pair_bins: list[np.ndarray] = []
    pair_z: list[np.ndarray] = []
    pair_w: list[np.ndarray] = []
    pair_t1: list[np.ndarray] = []

    u = grid.u
    for which, (zarr, parr) in enumerate(((prediction.top1_z, prediction.top1_p),
                                          (prediction.top2_z, prediction.top2_p))):
        mask = (intensity > thr) & (zarr >= z_min) & (zarr <= z_max) & (parr >= prob_min)
        if which == 1 and top2_after_z1 is not None:
            mask &= ~((prediction.top1_z == 1) & (prediction.top1_p >= top2_after_z1))
        if iso_z is not None:
            mask &= (iso_z <= 0) | (iso_z == zarr)
        if not np.any(mask):
            continue
        idx = np.nonzero(mask)[0]
        z = zarr[idx].astype(np.float64)
        mass = z * np.exp(u[idx])  # proton-charged neutral mass
        good = (mass >= mass_min) & (mass <= mass_max)
        idx, z, mass = idx[good], z[good], mass[good]
        apex_w = apex_floor + (1.0 - apex_floor) * np.asarray(prediction.apex, dtype=float)[idx]
        w = intensity[idx] * parr[idx] * apex_w
        hb = ((np.log(mass) - lm_min) / mass_step).astype(np.int64)
        hb = np.clip(hb, 0, n - 1)
        np.add.at(hist, hb, w)
        pair_bins.append(hb)
        pair_z.append(z.astype(np.int32))
        pair_w.append(np.asarray(w, dtype=np.float64))
        pair_t1.append(np.full(hb.size, which == 0))
    lm_axis = lm_min + np.arange(n) * mass_step
    if pair_bins:
        support = ChargeSupport(np.concatenate(pair_bins), np.concatenate(pair_z), n,
                                np.concatenate(pair_w), np.concatenate(pair_t1))
    else:
        support = ChargeSupport(np.array([], dtype=np.int64), np.array([], dtype=np.int32), n)
    return lm_axis, hist, support


#: Isotope spacing (13C - 12C), the period of a resolved isotope pattern in the mass domain.
ISOTOPE_SPACING = 1.0033548


def smooth_mass_histogram(lm_axis: np.ndarray, hist: np.ndarray, smooth_bins: int = 5,
                          smooth_da: float = 1.2, passes: int = 3) -> np.ndarray:
    """Smooth a log-mass histogram over a fixed width in daltons, not in bins.

    When isotopes are resolved, every isotopologue peak votes for its own mass and the histogram
    of one species is a comb with a 1.0034 Da period, whose every tooth would otherwise become a
    candidate. Three passes of a 1.2 Da box approximate a Gaussian of 0.6 Da, which leaves under
    one percent of that ripple while barely widening envelopes that are several daltons wide
    anyway (large molecules, unresolved isotopes). The width is never narrower than
    ``smooth_bins`` histogram bins.
    """
    n = hist.size
    if n < 3:
        return hist.astype(float)
    step = float(lm_axis[1] - lm_axis[0])
    mass = np.exp(lm_axis)
    hw = np.maximum(smooth_bins // 2, np.round(0.5 * smooth_da / (mass * step))).astype(np.int64)
    hw = np.minimum(hw, 5000)
    idx = np.arange(n)
    lo = np.clip(idx - hw, 0, n)
    hi = np.clip(idx + hw + 1, 0, n)
    out = hist.astype(float)
    for _ in range(max(1, passes)):
        cs = np.concatenate([[0.0], np.cumsum(out)])
        out = (cs[hi] - cs[lo]) / np.maximum(hi - lo, 1)
    return out


def pick_candidates(
    lm_axis: np.ndarray,
    hist: np.ndarray,
    charge_support: ChargeSupport,
    min_charge_support: int = 2,
    rel_height: float = 1e-4,
    smooth_bins: int = 5,
    merge_ppm: float = 200.0,
    max_candidates: int = 200,
    smooth_da: float = 1.2,
    single_charge_ok: bool = False,
    singly_charged_ok: bool = True,
    min_state_top1: float = 0.0,
) -> list[Candidate]:
    """Peak-pick the mass histogram into candidate masses.

    With ``min_state_top1`` above 0 a voted charge counts as one of the candidate's states only
    with at least that share of its own vote weight from first-choice votes
    (:meth:`ChargeSupport.charges_in`).

    ``single_charge_ok`` keeps peaks voted for by a single charge state (z >= 2) as well; the
    gate (:func:`refine_candidate_masses`) then accepts them only when resolved isotope spacing
    fixes that charge. A peak voted for by z = 1 alone is a candidate where ``singly_charged_ok``
    (singly charged species count); otherwise z = 1 is one charge state like any other.
    """
    if hist.max() <= 0:
        return []
    sm = smooth_mass_histogram(lm_axis, hist, smooth_bins, smooth_da)
    thr = rel_height * sm.max()
    mid = sm[1:-1]
    peaks = np.nonzero((mid > sm[:-2]) & (mid >= sm[2:]) & (mid > thr))[0] + 1
    step = float(lm_axis[1] - lm_axis[0])
    cands: list[Candidate] = []
    singles: list[Candidate] = []
    for p in peaks:
        # the support window follows the smoothing width so that every vote that built the
        # peak is counted, plus the bins of the original fixed window
        hw = max(smooth_bins * 3, int(round(0.75 * smooth_da / (np.exp(lm_axis[p]) * step))))
        lo, hi = max(0, p - hw), min(len(hist), p + hw + 1)
        support = charge_support.charges_in(lo, hi, min_state_top1)
        single = len(support) < min_charge_support and (support != {1} or not singly_charged_ok)
        if single and not (single_charge_ok and len(support) == 1):
            continue
        # sub-bin parabolic interpolation for a mass accurate to a few ppm
        lm = float(lm_axis[p])
        if 0 < p < len(sm) - 1:
            y0, y1, y2 = sm[p - 1], sm[p], sm[p + 1]
            den = y0 - 2 * y1 + y2
            if den < 0:
                shift = 0.5 * (y0 - y2) / den
                lm += float(np.clip(shift, -1.0, 1.0)) * step
        mass = float(np.exp(lm))
        (singles if single else cands).append(
            Candidate(mass=mass, score=float(sm[p]), charges=support,
                      intensity=float(hist[lo:hi].sum())))
    cands.sort(key=lambda c: -c.score)
    cands = cands[:max_candidates]
    # Peaks voted for by one charge state are far more numerous (every noise envelope makes
    # one) and must not push the regular candidates out of the list: they get a separate,
    # smaller allowance after them, so a near-duplicate merges into the regular candidate.
    singles.sort(key=lambda c: -c.score)
    cands += singles[: max_candidates // 4]
    # merge near-duplicate masses
    merged: list[Candidate] = []
    for c in cands:
        dup = False
        for m in merged:
            tol = max(m.mass * merge_ppm * 1e-6, 0.3)
            if abs(c.mass - m.mass) <= tol:
                m.charges |= c.charges
                dup = True
                break
        if not dup:
            merged.append(c)
    return merged


def dedupe_adduct_candidates(
    candidates: list[Candidate], deltas: dict[str, float], max_n: int = 3, tol_da: float = 0.5,
    hold: int = 0, hold_ratio: float = 0.5,
) -> list[Candidate]:
    """Drop candidates that are an adduct of an already-kept (more intense) candidate.

    Their signal is captured by the kept candidate's adduct columns during fitting, so fitting
    them separately would double-count the same ions and leave a shifted, degenerate mass.

    A weaker candidate one adduct ladder below a kept one is taken for its base form, and the
    kept candidate moves down to its mass. The ``hold`` strongest candidates kept do not move
    onto a partner with less than ``hold_ratio`` of their score: under any realistic adduct
    load the base form is the strongest member of its ladder (``refine._recenter_base``), and
    such a partner is a species of its own whose mass difference to it happens to match adducts
    (an impurity within 0.5 Da of one amine adduct below the main species), which stays a
    candidate. The pipeline holds the candidates whose adduct forms decide which adduct types a
    region evidences (``pipeline.evidenced_adducts``): moved onto such a partner, the strongest
    candidate's trial no longer lies on its adduct forms, the region fits no adduct columns,
    and its species' adduct ladders are reported as species. Other candidates still move:
    whether a weak partner is a base form or another species is left to the fit.

    A candidate moved down keeps no gate record of its own (its gate measured the heavier
    form). It takes the partner's where the partner has at least ``hold_ratio`` of its score,
    and none otherwise.

    A candidate that passed the gate only by a relaxed test (``Candidate.relaxed``) is not made
    the base form of a heavier one that passed without: both stay candidates. Such a candidate
    is weak evidence of a species at its own mass and none that a stronger envelope an adduct
    ladder above it is its adduct form: an in-source loss of two ammonia from a peptide, 0.6 %
    of its height and admitted on a co-eluting subset of its charge states, took the peptide's
    loss of one ammonia (7 %) as its ammonium form and then the peptide itself in a second
    ammonium column, and a 6414.9 Da candidate admitted by the targeted search took a confirmed
    6672.9 Da species as its form with two amines. The other way round nothing changes: a
    relaxed candidate an adduct ladder above an ordinary one is its adduct form.
    """
    kept: list[Candidate] = []
    for c in sorted(candidates, key=lambda x: -x.score):
        merged = False
        for i, base in enumerate(kept):
            dm = c.mass - base.mass
            if abs(dm) <= tol_da:
                continue
            if dm < 0 and i < hold and c.score < hold_ratio * base.score:
                continue  # a species of its own below a held candidate
            if (c.relaxed and not base.relaxed) if dm < 0 else (base.relaxed and not c.relaxed):
                # the lighter of the two passed the gate only by a relaxed test, the heavier
                # without one: both stay candidates (see ``Candidate.relaxed``)
                continue
            for d in deltas.values():
                for n in range(1, max_n + 1):
                    if abs(abs(dm) - n * d) > tol_da:
                        continue
                    base.charges |= c.charges
                    if dm < 0:
                        # the lighter form is the base species: the stronger candidate we kept
                        # is its adduct, so the base identity moves down to this mass. Its
                        # gate measured the heavier form's envelopes, not this mass's: they no
                        # longer say where this mass's isotopologues sit
                        base.mass = c.mass
                        base.relaxed = c.relaxed
                        if c.score >= hold_ratio * base.score:
                            # a partner of comparable score is the base form of the ladder,
                            # and its own gate measured this mass's envelopes: its verdicts
                            # are taken. Without them the templates stay where the overlap
                            # search stops, and when that is its window's edge, short of the
                            # isotope comb, the fit holds a fraction of the species and a
                            # lighter candidate's adduct column takes the rest (a 7.66 kDa
                            # strand under a heavy sodium/potassium load was fitted at a
                            # tenth and reported 19 Da low)
                            base.gate_charges = (None if c.gate_charges is None
                                                 else set(c.gate_charges))
                            base.gate_failed = (None if c.gate_failed is None
                                                else set(c.gate_failed))
                        else:
                            # a much weaker partner may be a species of its own a ladder
                            # below (see ``hold``): which it is is left to the fit, and placed
                            # on its own comb it took the stronger species as its adduct form
                            base.gate_charges = None
                            base.gate_failed = None
                    merged = True
                    break
                if merged:
                    break
            if merged:
                break
        if not merged:
            kept.append(c)
    return kept


def _mean_shift(x: np.ndarray, w: np.ndarray, start: float, sigma: float,
                max_iter: int = 25) -> tuple[float, float]:
    """Gaussian-kernel mean shift on weighted points sorted by ``x``.

    Returns (converged position, kernel-weighted intensity there). Started at a species'
    predicted position it climbs to the nearest envelope, and with a kernel as wide as the
    envelope it sees resolved isotopologues as one envelope rather than a comb.
    """
    pos = float(start)
    mass_w = 0.0
    for _ in range(max_iter):
        lo = int(np.searchsorted(x, pos - 3.0 * sigma))
        hi = int(np.searchsorted(x, pos + 3.0 * sigma))
        if hi <= lo:
            return pos, 0.0
        k = w[lo:hi] * np.exp(-0.5 * ((x[lo:hi] - pos) / sigma) ** 2)
        mass_w = float(k.sum())
        if mass_w <= 0:
            return pos, 0.0
        new = float((k * x[lo:hi]).sum() / mass_w)
        if abs(new - pos) < 1e-4 * sigma:
            pos = new
            break
        pos = new
    return pos, mass_w


def envelope_geometry(mass: float, compound_class: str) -> tuple[float, float]:
    """(isotope-envelope sigma in Da, mean-shift offset of the envelope from its average mass).

    The offset is what a mean shift with an envelope-wide kernel converges to on the noise-free
    pattern, minus the average mass: isotope envelopes are skewed, so the smoothed mode sits a
    little below the average, and subtracting the same quantity measured on theory removes that
    bias from observed masses.
    """
    from ..chem.classes import class_isotope_pattern

    pat = class_isotope_pattern(mass, compound_class)
    a = pat.abundances / max(pat.abundances.sum(), 1e-300)
    avg = float((a * pat.masses).sum())
    sig = float(np.sqrt(max((a * (pat.masses - avg) ** 2).sum(), 1e-12)))
    kern = max(sig, 0.35)
    order = np.argsort(pat.masses)
    conv, _w = _mean_shift(pat.masses[order], a[order], avg, kern)
    return sig, conv - avg


def isotopes_contradict_charge(mass: float, z: int, centre_mz: float, raw_mz: np.ndarray,
                               raw_int: np.ndarray, thr: float, polarity: int,
                               compound_class: str, fwhm: float,
                               min_populated: float = 0.6, min_rel: float = 0.3,
                               height: float = 0.0, min_fill: float = 1.0 / 3.0) -> bool:
    """True when resolved isotopes show the envelope at ``centre_mz`` is not charge ``z``.

    At charge z the isotopologues of a species lie 1.00336/z apart. When the instrument resolves
    that spacing, the major isotopologue positions (abundance at least ``min_rel`` of the
    largest) must hold observed peaks; a charge state whose positions are mostly empty is not
    this species at this charge. Singly charged background ions show one peak per 1.003 Th, so
    reading them at z = 30 predicts thirty positions per dalton of which one or two are
    populated - the test removes the false high-charge ladders such background otherwise
    forms on real data. When the spacing is not resolved the test cannot speak and returns
    False.

    A position counts as populated by a peak above ``thr`` and, given the envelope's
    ``height`` (its strongest isotopologue, where the envelope was found), of at least
    ``min_fill`` of the height the isotope pattern predicts there. Vendor software keeps only
    signal, so in a correctly resampled spectrum some ion stands above the noise near almost
    every position; what a comb read at the wrong charge lacks is peaks of the right size.
    """
    from ..chem.adducts import carrier_mass
    from ..chem.classes import class_isotope_pattern

    spacing = ISOTOPE_SPACING / z
    if spacing < 2.0 * fwhm:
        return False
    pat = class_isotope_pattern(mass, compound_class)
    a = pat.abundances / max(pat.abundances.max(), 1e-300)
    major = a >= min_rel
    if major.sum() < 2:
        return False
    carrier = carrier_mass(polarity)
    avg = float((pat.abundances * pat.masses).sum() / max(pat.abundances.sum(), 1e-300))
    iso_mz = (pat.masses[major] - avg + mass + z * carrier) / z
    need = np.maximum(thr, min_fill * a[major] * max(height, 0.0))
    tol = max(0.5 * fwhm, 0.2 * spacing)
    # The comb is slid across one spacing and the best placement counts: the measured mass can
    # be off by a fraction of a dalton (a neighbouring adduct or impurity pulls the envelope's
    # centre), which at low charge is a large fraction of the spacing, while background read at
    # the wrong charge cannot fill a comb at any placement.
    # A placement whose filled positions all lie on one sub-comb - every f-th isotopologue, f
    # dividing z - while the pattern has major isotopologues off it is an ion of charge z/f read
    # at its harmonic, not this charge, and does not count. Below about 2 kDa the pattern has
    # three major isotopologues, and a comb at half the charge fills two of them: the singly and
    # doubly charged ions of a 915 Da species were read as charges 2 and 4 of an 1831 Da one.
    k_major = np.rint((pat.masses[major] - pat.masses[major].min()) / ISOTOPE_SPACING).astype(int)
    subs = [f for f in range(2, z + 1) if z % f == 0 and len(set((k_major % f).tolist())) > 1]
    best = 0
    for shift in np.linspace(-0.5, 0.5, 11) * spacing:
        hit = []
        for j, (x, level) in enumerate(zip(iso_mz + shift, need)):
            lo = int(np.searchsorted(raw_mz, x - tol))
            hi = int(np.searchsorted(raw_mz, x + tol))
            if hi > lo and raw_int[lo:hi].max() > level:
                hit.append(j)
        if len(hit) >= 2 and any(len(set((k_major[hit] % f).tolist())) == 1 for f in subs):
            continue
        best = max(best, len(hit))
    return best < min_populated * major.sum()


def singly_charged_contradicted(centre_mz: float, half_width: float, raw_mz: np.ndarray,
                                raw_int: np.ndarray, thr: float, height: float,
                                min_fill: float = 1.0 / 3.0) -> bool:
    """True when the envelope at ``centre_mz``, read as singly charged, has peaks between its
    isotopologues.

    An envelope of any charge has an isotopologue every 1.0034 Th, so it fills the isotope comb
    of charge one (:func:`isotopes_contradict_charge` cannot tell), and the comb estimator reads
    z = 1 as a divisor of the true charge: the NC product's non-covalent dimer [2M-5H]5- of the
    IP-RPLC NC run, read at z = 1, was a 2065 Da "species" at 0.8 % of NC. A charge c >= 2 puts
    peaks between those positions - half a spacing off for even c, a third for c = 3, 0.4 and
    0.6 for c = 5, some k/c within a third of the middle for every c - so a local maximum there
    (a quarter to three quarters of a spacing from the envelope's strongest point) of at least
    ``min_fill`` of the envelope's ``height``, within ``half_width`` of the centre, says the
    ions carry more than one charge.
    """
    lo = int(np.searchsorted(raw_mz, centre_mz - half_width))
    hi = int(np.searchsorted(raw_mz, centre_mz + half_width))
    if hi - lo < 3:
        return False
    x, y = raw_mz[lo:hi], raw_int[lo:hi]
    ref = float(x[int(np.argmax(y))])
    level = max(thr, min_fill * max(height, 0.0))
    idx = np.nonzero((y[1:-1] >= y[:-2]) & (y[1:-1] > y[2:]) & (y[1:-1] > level))[0] + 1
    if idx.size == 0:
        return False
    frac = np.mod((x[idx] - ref) / ISOTOPE_SPACING, 1.0)
    return bool(np.any((frac >= 0.25) & (frac <= 0.75)))


def isotope_ladder_spacing(centre_mz: float, half_width: float, raw_mz: np.ndarray,
                           raw_int: np.ndarray, thr: float, fwhm: float,
                           min_rel: float = 0.2, min_peaks: int = 4) -> float | None:
    """Spacing of the isotopologue ladder around ``centre_mz``, measured from its peaks.

    The local maxima of the profile within ``half_width`` that stand above ``thr`` and above
    ``min_rel`` of the strongest are centroided; maxima closer than one ``fwhm`` are one peak.
    When at least ``min_peaks`` of them form a ladder - consecutive gaps that agree with their
    median within 10 % - the median gap is returned, else None. The spacing is 1.00336/z, so
    it reads the charge directly, without assuming one.
    """
    lo = int(np.searchsorted(raw_mz, centre_mz - half_width))
    hi = int(np.searchsorted(raw_mz, centre_mz + half_width))
    if hi - lo < 5:
        return None
    x, y = raw_mz[lo:hi], raw_int[lo:hi]
    level = max(thr, min_rel * float(y.max()))
    idx = np.nonzero((y[1:-1] >= y[:-2]) & (y[1:-1] > y[2:]) & (y[1:-1] > level))[0] + 1
    if idx.size < min_peaks:
        return None
    pos = []
    for i in idx:
        a, b = max(i - 2, 0), min(i + 3, y.size)
        w = np.clip(y[a:b] - 0.5 * y[i], 0, None)
        pos.append(float((x[a:b] * w).sum() / w.sum()) if w.sum() > 0 else float(x[i]))
    peaks = [pos[0]]
    for q in pos[1:]:
        if q - peaks[-1] >= fwhm:
            peaks.append(q)
    if len(peaks) < min_peaks:
        return None
    gaps = np.diff(peaks)
    d = float(np.median(gaps))
    if d <= 0 or np.mean(np.abs(gaps - d) <= 0.1 * d) < 0.75:
        return None
    return d


#: an isotope comb counts as resolved (:func:`isotope_comb_charge`) from this many peak widths
#: apart: two equal Gaussian peaks 1.5 FWHM apart leave a valley of 42 % of their height between
#: them; 1.0 FWHM apart, 94 % (a dip of 6 %, nothing to read). At a time-of-flight resolving
#: power of 15 000 that admits the combs of species up to 10 kDa
COMB_MIN_SEPARATION = 1.5
#: the contrast from which a window's profile holds an isotope comb (:func:`isotope_comb_charge`):
#: an envelope whose isotopes are not resolved scores about zero (rendered 16-36 kDa
#: oligonucleotides and 19-78 kDa proteins at a time-of-flight resolving power of 15 000: -0.09
#: to 0.00; a 24 kDa oligonucleotide at 30 000, its isotopologues 1.25 peak widths apart: up to
#: 0.06), a comb 1.9 peak widths apart 0.38-0.50 (a rendered 8 kDa oligonucleotide at
#: 15 000); a quarter of that is a comb
COMB_MIN_CONTRAST = 0.1


def isotope_comb_charge(centre_mz: float, half_width: float, raw_mz: np.ndarray,
                        raw_int: np.ndarray, fwhm: float, z_max: int,
                        min_separation: float = COMB_MIN_SEPARATION,
                        min_contrast: float = COMB_MIN_CONTRAST,
                        agreement: float = 0.6, is_profile: bool = True) -> int | None:
    """The charge whose resolved isotope comb the spectrum within ``half_width`` of
    ``centre_mz`` shows, or None.

    The spectrum (``raw_mz`` sorted) is read on a uniform axis of a sixth of a peak width
    (``fwhm``): a profile by linear interpolation within its segments, the gaps of a thresholded
    profile reading as zero (:func:`lcmsdeconv.core.profile.profile_on_axis`); a centroided
    spectrum (``is_profile`` False: sticks, such as the union of a region's centroided scans
    that ``Run.sum_frames`` builds) by drawing each stick as a Gaussian peak of width ``fwhm``,
    as the grid view draws centroided scans. Read as a profile, the union of many scans' sticks
    is none: interpolation runs straight across isotope valleys or reads the space between
    sticks as gaps, and a comb is lost or read at another charge. For each charge z = 1 ...
    ``z_max`` whose half spacing (1.00336 / 2z) is at least one step of that axis, the contrast
    is the profile's autocorrelation at one spacing less that at half a spacing, over its power
    at lag zero: a comb of that spacing has its neighbouring isotopologues one spacing and its
    valleys half a spacing away, while an envelope whose isotopes are not resolved (a hump as
    wide as its isotope envelope) decorrelates monotonically and scores about zero or below.
    Where :func:`isotope_ladder_spacing` needs four clean, regular peaks, this reads a comb
    whose valleys are shallow (isotopologues 1.5-2 peak widths apart) or whose peaks other ions
    crowd. The best-scoring charge is the answer, except that a comb of charge z also scores at
    its odd divisors (z/3: three spacings against one and a half), so an odd multiple of the
    best scoring within ``agreement`` of it is (the largest such). Charges whose spacing is
    under ``min_separation`` peak widths are scored but are no answer: an envelope at the edge
    of resolution reads as its own charge, and so does a comb the data resolve where ``fwhm``
    (the instrument model's) says they cannot - read only at charges whose spacing is a peak
    width or more, an 18.9 kDa species' comb that data of resolving power 50 000 resolve at z
    18 scored best at z 6 under a model of 15 000. None where the answer does not reach
    ``min_contrast``.
    """
    from ..chem.instrument import FWHM_TO_SIGMA
    from ..core.profile import profile_on_axis

    if fwhm <= 0 or half_width <= 0 or raw_mz.size < 5 or z_max < 1:
        return None
    step = fwhm / 6.0
    axis = np.arange(centre_mz - half_width, centre_mz + half_width + 0.5 * step, step)
    lo = int(np.searchsorted(raw_mz, axis[0] - 3.0 * fwhm))
    hi = int(np.searchsorted(raw_mz, axis[-1] + 3.0 * fwhm))
    if hi - lo < 5:
        return None
    if is_profile:
        y = profile_on_axis(axis, raw_mz[lo:hi], raw_int[lo:hi])
    else:
        x = np.asarray(raw_mz[lo:hi], dtype=float)
        h = np.asarray(raw_int[lo:hi], dtype=float)
        y = np.zeros(axis.size)
        for a in range(0, x.size, 512):  # bounded memory in crowded windows
            d = (axis[None, :] - x[a:a + 512, None]) / (fwhm * FWHM_TO_SIGMA)
            y += (h[a:a + 512, None] * np.exp(-0.5 * d * d)).sum(axis=0)
    y = np.clip(y - float(y.min()), 0.0, None)
    a0 = float(np.dot(y, y))
    if a0 <= 0:
        return None
    scores: dict[int, float] = {}
    for z in range(1, int(z_max) + 1):
        spacing = ISOTOPE_SPACING / z
        k = int(round(spacing / step))
        k2 = int(round(0.5 * spacing / step))
        if k2 < 1:
            break  # half a spacing under one step of the axis: no finer comb can be read
        if k >= y.size:
            continue
        scores[z] = (float(np.dot(y[:-k], y[k:])) - float(np.dot(y[:-k2], y[k2:]))) / a0
    if not scores:
        return None
    z = max(scores, key=scores.get)
    best = scores[z]
    if best <= 0:
        return None
    # an odd multiple scoring near the best is the comb's charge, the best its divisor
    odd = [m * z for m in range(3, int(z_max) // z + 1, 2)
           if scores.get(m * z, -1.0) >= agreement * best]
    if odd:
        z = max(odd)
    if scores[z] < min_contrast or ISOTOPE_SPACING / z < min_separation * fwhm:
        return None
    return z


def isotope_charge_unique(mass: float, z: int, centre_mz: float, raw_mz: np.ndarray,
                          raw_int: np.ndarray, thr: float, polarity: int, compound_class: str,
                          fwhm: float, min_populated: float = 0.8, height: float = 0.0) -> bool:
    """True when resolved isotopes fix the envelope at ``centre_mz`` at charge ``z`` alone.

    One charge state is evidence enough for a species when the instrument resolves its
    isotopologue spacing, 1.00336/z: the peaks of the envelope must form a ladder whose
    measured spacing is that of charge z rather than z - 1 or z + 1 (within a third of the
    difference), and the comb of isotopologue positions at z must be filled (``min_populated``
    of the major positions above ``thr``). A species at 2z would show a ladder of half the
    spacing, one at z/2 double; an envelope made of several overlapping species shows no clean
    ladder and is declined.
    """
    if z < 2 or ISOTOPE_SPACING / z < 2.0 * fwhm:
        return False
    env_sigma, _offset = envelope_geometry(mass, compound_class)
    d = isotope_ladder_spacing(centre_mz, 2.0 * env_sigma / z, raw_mz, raw_int, thr, fwhm)
    if d is None:
        return False
    expected = ISOTOPE_SPACING / z
    if abs(d - expected) > expected / (3.0 * (z + 1)):
        return False
    return not isotopes_contradict_charge(mass, z, centre_mz, raw_mz, raw_int, thr, polarity,
                                          compound_class, fwhm, min_populated=min_populated,
                                          height=height)


def envelope_discontinuous(centre_mz: float, half_width: float, raw_mz: np.ndarray,
                           raw_int: np.ndarray, fwhm: float, min_coverage: float = 0.35,
                           rel_level: float = 0.2, spacing: float | None = None) -> bool:
    """True when an envelope that should be a continuous hump is a few separate spikes.

    An envelope whose isotopes the instrument cannot separate, and which is much wider than one
    peak, appears in profile data as a continuous hump. If the profile within ``half_width`` of
    the envelope's centre stays above ``rel_level`` of its maximum over less than
    ``min_coverage`` of that interval, the "envelope" is made of narrow peaks belonging to
    something else - typically the resolved isotopes of a low-charge species, read at a high
    charge as a much heavier one.

    A spacing of more than three of the scans' own point spacings is a gap. ``spacing`` gives
    that spacing; without it, it is read off ``raw_mz``, which is right for one scan but not for
    the union of scans calibrated one by one, whose points fall several to a scan spacing.
    """
    if half_width < 3.0 * fwhm:
        return False  # a single peak is the whole envelope: nothing to test
    lo = int(np.searchsorted(raw_mz, centre_mz - half_width))
    hi = int(np.searchsorted(raw_mz, centre_mz + half_width))
    if hi - lo < 3:
        return True
    x = raw_mz[lo:hi]
    y = raw_int[lo:hi]
    level = rel_level * float(y.max())
    if level <= 0:
        return True
    dx = np.diff(x)
    own = spacing if spacing is not None and spacing > 0 else (
        float(np.median(dx)) if dx.size else 0.0)
    gap = 3.0 * own
    above = (y[:-1] >= level) & (y[1:] >= level) & (dx <= max(gap, 1e-12))
    return float(dx[above].sum()) < min_coverage * 2.0 * half_width


def comb_phase(z: int, centre_mz: float, half_width: float, raw_mz: np.ndarray,
               raw_int: np.ndarray, carrier: float) -> float | None:
    """Where the isotopologues of the envelope at ``centre_mz`` (charge ``z``) sit in neutral
    mass, modulo one isotope spacing (Da): the phase of the points within ``half_width`` folded
    onto one spacing, weighted by their intensity. None without points to fold."""
    lo, hi = np.searchsorted(raw_mz, [centre_mz - half_width, centre_mz + half_width])
    if hi - lo < 3:
        return None
    w = raw_int[lo:hi]
    p = complex(np.sum(w * np.exp(2j * np.pi * z * (raw_mz[lo:hi] - carrier) / ISOTOPE_SPACING)))
    if abs(p) <= 0:
        return None
    return float(np.angle(p)) / (2.0 * np.pi) * ISOTOPE_SPACING


def comb_positions(mass: float, z: int, phase: float, carrier: float, compound_class: str,
                   min_rel: float = 0.3) -> np.ndarray:
    """The m/z of the major isotopologues (at least ``min_rel`` of the largest) of a species of
    average mass about ``mass`` at charge ``z``, its comb placed at ``phase`` (Da, modulo one
    spacing, :func:`comb_phase`) within half a spacing of where the class template puts it."""
    from ..chem.classes import class_isotope_pattern

    pat = class_isotope_pattern(mass, compound_class)
    a = pat.abundances / max(float(pat.abundances.sum()), 1e-300)
    t = pat.masses - float((a * pat.masses).sum()) + mass
    phi_t = float(np.angle(np.sum(a * np.exp(2j * np.pi * t / ISOTOPE_SPACING)))) / (
        2.0 * np.pi) * ISOTOPE_SPACING
    d = phase - phi_t
    d = (d / ISOTOPE_SPACING - round(d / ISOTOPE_SPACING)) * ISOTOPE_SPACING
    major = pat.abundances >= min_rel * float(pat.abundances.max())
    return (t[major] + d + z * carrier) / z


def refine_candidate_masses(
    candidates: list[Candidate],
    raw_mz: np.ndarray,
    raw_int: np.ndarray,
    polarity: int,
    noise_sigma: float = 0.0,
    tol_ppm: float = 400.0,
    min_charges: int = 2,
    max_spread_ppm: float = 150.0,
    snr: float = 3.0,
    drop_unsupported: bool = True,
    compound_class: str = "peptide",
    resolution: float = 30000.0,
    link_ppm: float = 60.0,
    link_da: float = 1.5,
    min_cluster_weight: float = 0.5,
    instrument=None,
    profile: bool = False,
    single_charge_ok: bool = False,
    envelope_move: bool = False,
    frames=None,
    coelution_r: float = 0.5,
    own_comb: bool = True,
    singly_charged_ok: bool = True,
    coelution_subset: bool = False,
    targeted_search: bool = False,
) -> list[Candidate]:
    """Measure candidate masses on the raw spectrum and drop unsupported candidates.

    A real neutral mass must produce an envelope at its predicted m/z for at least
    ``min_charges`` charge states, and the masses those envelopes imply must agree. For each
    charge state a Gaussian-kernel mean shift, started at the predicted position with a kernel
    as wide as the envelope, climbs to the nearest envelope; the mass it lands on is corrected
    for the envelope's skew so that it estimates the average mass. The per-charge masses are
    then clustered (single linkage at ``max(link_ppm, link_da)``) and the cluster carrying most
    of the intensity decides: it needs ``min_charges`` members, at least ``min_cluster_weight``
    of the intensity and a spread within ``max_spread_ppm``. Charge states in other clusters are
    envelopes of other species that happened to lie under one charge state's window, and no
    longer veto an otherwise consistent candidate.

    A mean shift that has to travel further than ``tol_ppm`` (with ``envelope_move``, or 2.5
    envelope widths if more) belongs to some other envelope and is discarded for that charge
    state. Candidates carried by the wings of a stronger envelope
    converge onto that envelope and are removed by the later duplicate merge.

    With ``single_charge_ok`` a candidate seen at one charge state only is kept when resolved
    isotope spacing fixes that charge (:func:`isotope_charge_unique`); it is marked
    ``single_charge``. Under ion pairing, oligonucleotides often carry one dominant charge state,
    and an impurity at a few percent then shows that state alone above the noise.

    ``frames``, a :class:`~lcmsdeconv.deconv.coelution.FrameStack` of the scans the spectrum
    sums, adds the test that the noise threshold cannot make on vendor-thresholded data: the
    charge states of the deciding cluster must co-elute with its strongest one (scan-by-scan
    traces of their envelope cores correlating at ``coelution_r`` or better,
    :func:`~lcmsdeconv.deconv.coelution.coeluting`). A state that does not is another
    species' envelope under this one's window and leaves the cluster, which must still have
    ``min_charges`` members. ``coelution_r <= 0`` turns the test off. A window holds the
    species' envelope and whatever else lies within it, so with ``own_comb`` a state whose window
    does not co-elute is judged again on the species' own isotopologues (narrow windows on the
    comb the strongest state's envelope sets, where the isotopes are resolved) and kept if they
    co-elute at :data:`~lcmsdeconv.deconv.coelution.COMB_RESCUE_R` or better.

    The strongest state's window is the reference, and it can be the one that holds another
    species' ions: beside a much stronger neighbour the window of a weak species' main charge
    state carries the neighbour's tail, follows the neighbour's elution, and every other state
    then fails against it. With ``coelution_subset``, when the test against the strongest state
    leaves fewer than ``min_charges`` states, each other state that shows a profile is tried as
    the reference in turn, and the group that holds most intensity among those with at least
    ``min_charges`` members that co-elute with their reference decides. The states left out are
    then other species' ions, and their intensity no longer counts against the group in the
    ``min_cluster_weight`` test.

    With ``targeted_search`` a candidate left with one charge state that resolved isotope
    spacing fixes (:func:`isotope_charge_unique`) is searched for the states next to it
    (:mod:`lcmsdeconv.deconv.targeted`): the state's isotope comb and its scans say where and
    when the next state's isotope peaks would be recorded, and the scans' recorded points there
    are counted against control positions. A state found so is one of the candidate's
    ``gate_charges`` and is named in ``Candidate.targeted``; the candidate passes with it. It
    needs ``frames`` and thresholded scans, and never takes a state the gate measured and
    rejected.

    Without ``singly_charged_ok`` a candidate seen at z = 1 alone is unsupported like any other
    single charge state, and a z = 1 state counts only where its envelope has no peaks between
    its isotopologues (:func:`singly_charged_contradicted`): oligonucleotides of 0.8-2.5 kDa
    show z = 1 beside z = 2, and only that pair puts a species below 1.2 kDa on two charge
    states within m/z 400-2500.
    """
    from ..chem.adducts import carrier_mass
    from ..chem.classes import class_isotope_pattern
    from .coelution import COMB_RESCUE_R, coeluting, shows_profile

    carrier = carrier_mass(polarity)
    thr = snr * noise_sigma
    out: list[Candidate] = []
    order = np.argsort(raw_mz)
    raw_mz = raw_mz[order]
    raw_int = np.clip(raw_int[order].astype(float), 0, None)

    def own_traces(members, ref: int, masses, matched_z, where, env_sigma):
        """Traces of the species' own isotopologues in the states ``members`` (indices into the
        per-state lists): narrow windows, half a peak width either side, on the major
        isotopologues of the comb that the reference state's envelope sets, summed. Every
        charge state of a molecule has its isotopologues at the same neutral masses, so the
        windows of a state of another species miss its peaks. A state whose isotopes are not
        resolved keeps its window's trace. None where the reference's isotopes are not resolved
        or its own comb shows no elution profile: then its window holds no comb of its charge,
        and the test would abstain on nothing."""
        i_ref = int(members[ref])
        z_ref = int(matched_z[i_ref])
        pos_ref, fwhm_ref = where[i_ref][0], where[i_ref][1]
        if ISOTOPE_SPACING / z_ref < 2.0 * fwhm_ref:
            return None
        phase = comb_phase(z_ref, pos_ref, 2.5 * env_sigma / z_ref + 2.0 * fwhm_ref, raw_mz,
                           raw_int, carrier)
        if phase is None:
            return None
        rows = []
        anchored = True
        for i in members:
            z_i = int(matched_z[i])
            pos_i, fwhm_i, half_i = where[i][0], where[i][1], where[i][2]
            if ISOTOPE_SPACING / z_i < 2.0 * fwhm_i:
                rows.append(frames.traces([pos_i], [half_i])[0])
                continue
            cm = comb_positions(float(masses[i]), z_i, phase, carrier, compound_class)
            per = frames.traces(cm, np.full(cm.size, 0.5 * fwhm_i))
            rows.append(per.sum(0))
            if i == i_ref:
                # the comb reaches past the reference's window, which must hold its share of
                # the comb (a quarter of what the pattern puts there will do; another ion beside
                # it adds): a window between the isotopologues of an ion of another charge (a
                # 1.6 kDa shortmer's z = 1, read at z = 2 for its dimer) holds 1 % of a comb
                # that is that ion's
                pat = class_isotope_pattern(float(masses[i]), compound_class)
                a = pat.abundances[pat.abundances >= 0.3 * float(pat.abundances.max())]
                inside = np.abs(cm - pos_i) <= half_i
                total = float(per.sum())
                expected = float(a[inside].sum() / a.sum()) if a.size == cm.size else 0.0
                anchored = total > 0 and float(per[inside].sum()) >= 0.25 * expected * total
        rows = np.vstack(rows)
        return rows if anchored and shows_profile(rows[ref]) else None

    def accept_targeted(c: Candidate, masses, matched_z, where, i: int, env_sigma: float) -> bool:
        """Keep ``c`` on its one charge state ``i``, fixed by resolved isotopes, and the states
        a targeted search from it finds (:mod:`lcmsdeconv.deconv.targeted`)."""
        if not (targeted_search and frames is not None and instrument is not None
                and raw_mz.size):
            return False
        from .targeted import further_states

        pos_i, fwhm_i, _half_i, core_i = where[i]
        z_i = int(matched_z[i])
        if not isotope_charge_unique(masses[i], z_i, pos_i, raw_mz, raw_int, thr,
                                     polarity, compound_class, fwhm_i, height=core_i):
            return False
        phase = comb_phase(z_i, pos_i, 2.5 * env_sigma / z_i + 2.0 * fwhm_i, raw_mz, raw_int,
                           carrier)
        if phase is None:
            return False
        comb = comb_positions(float(masses[i]), z_i, phase, carrier, compound_class)
        found = further_states(frames, comb * z_i - z_i * carrier, z_i, carrier, instrument.fwhm,
                               (float(raw_mz[0]), float(raw_mz[-1])),
                               skip=failed | set(matched_z),
                               z_min=1 if singly_charged_ok else 2)
        if not found:
            return False
        c.mass = float(masses[i])
        c.charges = {z_i} | set(found)
        c.gate_charges = set(c.charges)
        c.gate_failed = (failed | set(matched_z)) - c.gate_charges
        c.targeted = found
        c.relaxed = True
        out.append(c)
        return True

    def accept_single(c: Candidate, masses, matched_z, where, i: int) -> bool:
        """Keep ``c`` on its one charge state ``i`` if resolved isotopes fix that charge."""
        if not (single_charge_ok and instrument is not None):
            return False
        pos_i, fwhm_i, _half_i, core_i = where[i]
        if not isotope_charge_unique(masses[i], matched_z[i], pos_i, raw_mz, raw_int, thr,
                                     polarity, compound_class, fwhm_i, height=core_i):
            return False
        c.mass = float(masses[i])
        c.charges = {int(matched_z[i])}
        c.gate_charges = set(c.charges)
        c.gate_failed = failed | (set(matched_z) - c.gate_charges)
        c.single_charge = True
        out.append(c)
        return True

    for c in candidates:
        env_sigma, offset = envelope_geometry(c.mass, compound_class)
        inst_sigma_da = c.mass / max(resolution, 1.0) / 2.354820045
        kern_da = float(np.sqrt(env_sigma ** 2 + inst_sigma_da ** 2))
        max_move_da = c.mass * tol_ppm * 1e-6
        if envelope_move:
            # a candidate anywhere within its envelope's half-width may climb to the envelope's
            # centre: when charges are read from isotope spacing, a strong unrelated peak that
            # sits on an envelope's isotope ladder inherits its charge and can pull the
            # histogram peak several daltons off for small molecules
            max_move_da = max(max_move_da, 2.5 * kern_da)
        masses, weights, matched_z, where = [], [], [], []
        failed: set[int] = set()
        for z in sorted(c.charges):
            mz_pred = (c.mass + offset + z * carrier) / z
            pos, kw = _mean_shift(raw_mz, raw_int, mz_pred, kern_da / z)
            if kw <= 0:
                continue
            m = z * (pos - carrier) - offset
            if abs(m - c.mass) > max_move_da:
                failed.add(int(z))
                continue
            # the envelope must actually stand above the noise around where the shift converged;
            # with resolved isotopes the converged centre can sit in the valley between two
            # isotopologues, so the core of the envelope is searched, not the single point
            half = max(0.5 * kern_da / z, 2.0 * pos / max(resolution, 1.0))
            lo = int(np.searchsorted(raw_mz, pos - half))
            hi = int(np.searchsorted(raw_mz, pos + half))
            core = float(raw_int[lo:hi].max()) if hi > lo else 0.0
            if core <= thr:
                continue
            r_here = float(instrument.resolving_power(pos)) if instrument is not None else resolution
            fwhm = pos / max(r_here, 1.0)
            if isotopes_contradict_charge(m, z, pos, raw_mz, raw_int, thr, polarity,
                                          compound_class, fwhm, height=core):
                failed.add(int(z))
                continue
            if (z == 1 and not singly_charged_ok
                    and singly_charged_contradicted(pos, max(2.0 * env_sigma, 1.5), raw_mz,
                                                    raw_int, thr, core)):
                failed.add(1)
                continue
            if profile and ISOTOPE_SPACING / z < 2.0 * fwhm:
                hw = env_sigma / z
                own = frames.spacing(pos - hw, pos + hw) if frames is not None else None
                if envelope_discontinuous(pos, hw, raw_mz, raw_int, fwhm, spacing=own):
                    failed.add(int(z))
                    continue
            masses.append(m)
            weights.append(kw)
            matched_z.append(int(z))
            where.append((pos, fwhm, half, core))

        if len(masses) < min_charges:
            if len(masses) == 1 and (accept_targeted(c, masses, matched_z, where, 0, env_sigma)
                                     or accept_single(c, masses, matched_z, where, 0)):
                continue
            if drop_unsupported and (c.charges != {1} or not singly_charged_ok):
                continue
            out.append(c)
            continue
        ms = np.array(masses)
        ws = np.array(weights)
        zs = np.array(matched_z)
        srt = np.argsort(ms)
        ms, ws, zs = ms[srt], ws[srt], zs[srt]
        link = max(c.mass * link_ppm * 1e-6, link_da)
        breaks = np.nonzero(np.diff(ms) > link)[0] + 1
        groups = np.split(np.arange(ms.size), breaks)
        best = max(groups, key=lambda g: ws[g].sum())
        left_out = 0.0  # intensity of states a co-eluting subset left out (coelution_subset)
        if frames is not None and coelution_r > 0 and best.size >= 2:
            members = srt[best]
            ref = int(np.argmax(ws[best]))
            traces = frames.traces([where[i][0] for i in members], [where[i][2] for i in members])
            keep = coeluting(traces, ref, coelution_r)
            if own_comb and not keep.all():
                # an ion of another elution beside one isotopologue made the z = 3 window of the
                # 1.9 kDa shortmer of the IP-HILIC NC run correlate at 0.36 with its z = 2; its
                # isotopologues there correlate at 0.97
                own = own_traces(members, ref, masses, matched_z, where, env_sigma)
                if own is not None:
                    keep |= coeluting(own, ref, max(coelution_r, COMB_RESCUE_R))
            if coelution_subset and int(keep.sum()) < min_charges:
                # the strongest state's window may be the one that holds another species' ions
                group_w = ws[best]
                found = None
                for k in np.argsort(-group_w)[1:]:
                    k = int(k)
                    if not shows_profile(traces[k]):
                        continue
                    alt = coeluting(traces, k, coelution_r)
                    if own_comb and not alt.all():
                        own = own_traces(members, k, masses, matched_z, where, env_sigma)
                        if own is not None:
                            alt |= coeluting(own, k, max(coelution_r, COMB_RESCUE_R))
                    if int(alt.sum()) >= min_charges and (
                            found is None or group_w[alt].sum() > group_w[found].sum()):
                        found = alt
                if found is not None:
                    left_out += float(group_w[~found].sum())
                    keep = found
                    c.relaxed = True
            best = best[keep]
        if best.size < min_charges or ws[best].sum() < min_cluster_weight * (ws.sum() - left_out):
            if (best.size == 1 and ws[best].sum() >= min_cluster_weight * ws.sum()
                    and (accept_targeted(c, masses, matched_z, where, int(srt[best[0]]), env_sigma)
                         or accept_single(c, masses, matched_z, where, int(srt[best[0]])))):
                continue
            if drop_unsupported:
                continue
            out.append(c)
            continue
        bm, bw = ms[best], ws[best]
        cw = np.cumsum(bw)
        med = float(bm[int(np.searchsorted(cw, 0.5 * cw[-1]))])
        spread = float(np.sqrt(np.average((bm - med) ** 2, weights=bw)) / med * 1e6)
        if drop_unsupported and spread > max_spread_ppm:
            continue
        c.mass = med
        c.gate_charges = set(zs[best].tolist())
        c.gate_failed = failed | (set(matched_z) - c.gate_charges)
        c.charges = c.gate_charges | c.charges
        out.append(c)
    return out


def suppress_harmonics(candidates: list[Candidate], tol_ppm: float = 500.0,
                       max_order: int = 6, score_ratio: float = 0.6,
                       suppress_multimers: bool = True) -> list[Candidate]:
    """Drop candidates that are a charge harmonic of a stronger one.

    Reading an envelope's charges as z/n puts a spurious candidate at M/n carrying exactly the
    same ions, and reading them as n*z puts one at n*M. Both are artefacts of the charge
    assignment rather than separate species, and both are dropped when clearly weaker than the
    candidate they mirror.

    Multiples (n*M) are the ambiguous direction: a genuine dimer is indistinguishable from a
    doubled charge assignment within one spectrum. ``suppress_multimers`` should be turned off
    for native and size-exclusion work, where oligomers are the point of the experiment.
    """
    kept: list[Candidate] = []
    for c in sorted(candidates, key=lambda x: -x.score):
        harmonic = False
        for s in kept:
            if c.score >= score_ratio * s.score:
                continue
            tol = max(c.mass * tol_ppm * 1e-6, 2.0)
            for n in range(2, max_order + 1):
                if abs(c.mass - s.mass / n) <= tol:
                    harmonic = True
                    break
                if suppress_multimers and abs(c.mass - s.mass * n) <= max(tol, n * 0.5):
                    harmonic = True
                    break
            if harmonic:
                break
        if not harmonic:
            kept.append(c)
    return kept


def drop_harmonics_of(candidates: list[Candidate], masses: list[float], tol_ppm: float = 500.0,
                      max_order: int = 6, suppress_multimers: bool = True) -> list[Candidate]:
    """Drop candidates that are a charge harmonic of an already-accepted mass.

    Once a species has been fitted and subtracted it no longer appears in the candidate list,
    so a later pass over the residual has nothing to recognise its harmonics against. Passing
    the accepted masses back in keeps M/n and n*M artefacts out of the later passes.
    """
    if not masses:
        return candidates
    kept: list[Candidate] = []
    for c in candidates:
        harmonic = False
        for m in masses:
            tol = max(c.mass * tol_ppm * 1e-6, 2.0)
            for n in range(2, max_order + 1):
                if abs(c.mass - m / n) <= tol:
                    harmonic = True
                    break
                if suppress_multimers and abs(c.mass - m * n) <= max(tol, n * 0.5):
                    harmonic = True
                    break
            if harmonic:
                break
        if not harmonic:
            kept.append(c)
    return kept
