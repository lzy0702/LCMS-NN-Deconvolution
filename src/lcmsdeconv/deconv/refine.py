"""Refine candidates by weighted NNLS envelope fitting on the grid, with residual iteration."""

from __future__ import annotations

import numpy as np

from ..chem.adducts import AdductLibrary, AdductState, carrier_mass
from ..chem.instrument import InstrumentModel
from ..core.model import ADDUCT_BOUND_FLAG, SHARED_ADDUCTS_FLAG, Component, join_confirmed
from .decode import Candidate
from .nnls_solve import fit_weights, weighted_nnls
from .templates import build_template


def _fit_candidate(
    cand: Candidate,
    residual: np.ndarray,
    weights: np.ndarray,
    grid,
    instrument: InstrumentModel,
    compound_class: str,
    adduct_states: list[AdductState],
    z_extend: int = 1,
    min_coef_frac: float = 1e-3,
    mz_range: tuple[float, float] | None = None,
    max_charges: int = 70,
    max_columns: int = 700,
) -> tuple[dict[tuple[int, str], float], list, float]:
    """Weighted NNLS of one candidate (charges x adduct states) against the residual.

    The charge range is bounded by what the spectrum could actually show: a charge whose m/z
    falls outside the measured range contributes no observable peak, so including it only adds
    a column that the solver must work through. Charge assignments are noisy enough that
    without this bound a single candidate can pull in sixty charge states spanning the whole
    grid, which makes the non-negative least-squares solve orders of magnitude slower.

    Returns (coefficients keyed by (z, adduct_label), templates used, explained_intensity).
    """
    charges = sorted(cand.charges)
    if charges:
        zlo = max(1, min(charges) - z_extend)
        zhi = max(charges) + z_extend
    else:
        zlo, zhi = 1, 1
    if mz_range is not None and cand.mass > 0:
        mz_lo, mz_hi = mz_range
        carrier = abs(carrier_mass(grid.polarity))
        z_from_hi = max(1, int(np.floor(cand.mass / max(mz_hi - carrier, 1e-6))))
        z_from_lo = max(1, int(np.ceil(cand.mass / max(mz_lo - carrier, 1e-6))))
        zlo = max(zlo, z_from_hi)
        zhi = min(zhi, z_from_lo)
    if zhi < zlo:
        zlo = zhi = max(1, min(charges) if charges else 1)
    # Keep the problem small enough to solve quickly: with many adduct states the column count
    # is charges x states, and the charges carrying most of the envelope are the central band.
    allowed = max(3, min(max_charges, max_columns // max(1, len(adduct_states))))
    if zhi - zlo + 1 > allowed:
        centre = int(np.median(charges)) if charges else (zlo + zhi) // 2
        half = allowed // 2
        zlo, zhi = max(zlo, centre - half), min(zhi, centre + half)
    zrange = range(zlo, zhi + 1)

    columns = []
    keys = []
    tmass = cand.mass * float(np.exp(getattr(cand, "template_shift", 0.0)))
    for z in zrange:
        for st in adduct_states:
            tpl = build_template(tmass, z, grid, instrument, compound_class,
                                 adduct_mass=st.mass, adduct_label=st.label)
            if tpl is None:
                continue
            columns.append(tpl)
            keys.append((z, st.label))
    if not columns:
        return {}, [], 0.0

    support = np.unique(np.concatenate([c.bins for c in columns]))
    support = support[(support >= 0) & (support < grid.size)]
    if support.size == 0:
        return {}, [], 0.0
    A = np.zeros((support.size, len(columns)), dtype=np.float64)
    for j, col in enumerate(columns):
        # every template bin is in the support by construction, so a sorted lookup suffices
        A[np.searchsorted(support, col.bins), j] = col.values
    w = weights[support]
    x = weighted_nnls(A, residual[support], w)
    if x.size == 0:
        return {}, [], 0.0
    peak = x.max() if x.size else 0.0
    coeffs: dict[tuple[int, str], float] = {}
    used = []
    for j, (key, t) in enumerate(zip(keys, columns)):
        if x[j] > min_coef_frac * peak and x[j] > 0:
            coeffs[key] = coeffs.get(key, 0.0) + float(x[j])
            used.append((t, float(x[j])))
    explained = float(sum(c for c in coeffs.values()))
    return coeffs, used, explained


def own_charges(cand: Candidate) -> set[int] | None:
    """The charge states measured as the candidate's own envelopes at its mass: those its gate
    passed (with those the gate passed for a duplicate merged into it) and those
    :func:`observed_charges` added, less any the gate rejected. A voted state the gate rejected
    holds another species' signal, and one it could not measure (no envelope above the noise
    there) may hold anything; neither is the candidate's. None for a candidate with no gate
    record (renamed by the adduct dedupe, or never gated)."""
    gate = getattr(cand, "gate_charges", None)
    if gate is None:
        return None
    own = set(gate) | set(getattr(cand, "observed_extra", None) or ())
    return own - set(getattr(cand, "gate_failed", None) or ())


def align_template(cand: Candidate, spectrum: np.ndarray, grid, instrument: InstrumentModel,
                   compound_class: str, max_bins: float = 1.5, step_bins: float = 0.25,
                   max_charges: int = 8, max_da: float = 0.3) -> float:
    """Shift (ln mass) that best lines the class's isotope pattern up with ``spectrum``.

    A compound class stands for an average composition, which puts each resolved isotopologue
    up to 0.1-0.2 Da from where a given molecule has it - one grid bin at Orbitrap resolving
    power and charge four. A least-squares fit cannot absorb that: a template a bin off the
    peaks it should explain is scaled to a third of them. Every charge state's base template
    is slid over +-``max_bins``, or +-``max_da`` daltons where that is wider (the same shift in
    ln(m/z) for all of them, as a mass error would be), and the shift with the largest
    normalized overlap with the spectrum is kept, no shift unless one does clearly better. The
    overlap is smooth in the shift, so a parabola through the best step and its neighbours puts
    the optimum between steps: at Orbitrap resolving power a peak is narrower than a bin, and a
    quarter bin off its peaks a template is scaled 2-9 % low. Only where the instrument resolves
    the isotopes of the candidate's central charge state; elsewhere a bin is a small part of an
    envelope and the shift is 0.
    """
    # the candidate's own envelopes (:func:`own_charges`): a charge state that failed the gate
    # holds another species' comb, which the overlap would follow
    own = own_charges(cand)
    if own is None:
        own = set(cand.charges) - set(getattr(cand, "gate_failed", None) or ())
    zs = _align_charges(cand.mass, own or cand.charges, grid, instrument, max_charges)
    if zs is None:
        return 0.0
    reach = _align_reach(cand.mass, grid, max_bins, step_bins, max_da)
    shifts = np.arange(-reach, reach + 1e-9, step_bins)
    scores = np.array([_overlap(cand.mass * float(np.exp(s * grid.step)), zs, spectrum, grid,
                                instrument, compound_class) for s in shifts])
    k = int(np.argmax(scores))
    if scores[k] <= 0:
        return 0.0
    zero = int(np.argmin(np.abs(shifts)))
    # centred on no shift unless a step explains clearly more; the parabola refines either
    if scores[zero] >= (1.0 - 1e-3) * scores[k]:
        k = zero
    best = float(shifts[k])
    if 0 < k < shifts.size - 1:
        a, b, c = scores[k - 1], scores[k], scores[k + 1]
        den = a - 2.0 * b + c
        if den < 0:
            best += float(np.clip(0.5 * (a - c) / den, -0.5, 0.5)) * step_bins
    return best * grid.step


#: the spacing of an isotope comb (13C - 12C), Da
ISOTOPE_DA = 1.0033548
#: ``deconvolution.isotope_offset_walk`` and ``isotope_offset_shared``: where the instrument
#: resolves the isotopes, an envelope about one isotope spacing from another lies on its isotope
#: comb peak for peak and only where each is centred tells them apart. With the first, the
#: adduct walk takes no landing this many spacings or more from the lighter envelope's measured
#: centre (:func:`_recenter_base`): with the bundled method every walk taken on the four public
#: runs lands within 0.72 Da of it, a walk onto a lighter species' form one isotope off (with
#: tributylamine added to the adducts) lands 0.9 Da from it
ISOTOPE_WALK_OFFSET = 0.8
#: and with the second a stronger species' adduct column at the same charge, placed at its
#: average mass, between these many spacings from where a weaker species' envelopes are centred
#: (one is the nearest whole number) holds none of its base columns at its resolved measured
#: charges (:func:`drop_shared_evidence`)
ISOTOPE_SHARED_OFFSET = (0.5, 1.5)


def _align_charges(mass: float, charges, grid, instrument: InstrumentModel | None,
                   max_charges: int = 8) -> list[int] | None:
    """The charge states a template alignment reads (at most ``max_charges`` about the middle),
    or None where the instrument does not resolve the isotopes of the central one."""
    zs = sorted(int(z) for z in charges if z >= 1)
    if not zs or instrument is None:
        return None
    zc = zs[len(zs) // 2]
    mz_c = (mass + zc * carrier_mass(grid.polarity)) / zc
    if ISOTOPE_DA / zc < 2.0 * mz_c / max(float(instrument.resolving_power(mz_c)), 1.0):
        return None
    if len(zs) > max_charges:
        mid = len(zs) // 2
        zs = zs[max(0, mid - max_charges // 2): mid + max_charges // 2]
    return zs


def _align_reach(mass: float, grid, max_bins: float = 1.5, step_bins: float = 0.25,
                 max_da: float = 0.3) -> float:
    """Half-width of the alignment window in bins: +-max_bins, or +-max_da where that is wider.
    The offsets to absorb are in daltons, and 1.5 bins is 0.04 Da at 1.2 kDa (where half the
    alignments of the IP-HILIC NC run were pinned to the edge of the window, and a 1235 Da
    shortmer was quantified 400 times low)."""
    reach = max(max_bins, max_da / max(mass, 1.0) / grid.step)
    return float(np.floor(reach / step_bins) * step_bins)


def _overlap(mass: float, zs, spectrum: np.ndarray, grid, instrument: InstrumentModel,
             compound_class: str) -> float:
    """Normalized overlap of the class's base templates at ``mass`` with ``spectrum``."""
    total = 0.0
    for z in zs:
        t = build_template(mass, z, grid, instrument, compound_class)
        if t is None:
            continue
        norm = float(np.sqrt(t.values @ t.values))
        if norm > 0:
            total += float(spectrum[t.bins] @ t.values) / norm
    return total


def _better_tooth(mass: float, near: float, zs, spectrum: np.ndarray, grid,
                  instrument: InstrumentModel, compound_class: str,
                  weights: np.ndarray | None = None, beyond=(2, 3, 4, 5, 6, 7)) -> float:
    """Of the comb's two teeth either side of ``mass`` - ``near`` Da from it and one spacing
    further on the other side - the one whose template carries more of the spectrum.

    Both teeth's base templates (charges ``zs``) are fitted together, by NNLS with the fit's
    ``weights``, with templates ``beyond`` spacings past the pair on either side: oligonucleotide
    impurities share their parent's comb to within a tenth of a dalton (an envelope 2 Da
    lighter or a deaminated form to 0.02 Da, a desulfurized or sodium form to 0.08-0.09 Da), and
    an envelope of the same comb two to seven spacings off overlaps the candidate's and favours
    the tooth on its side of it.
    Compared alone, by their overlaps, the two teeth differ by 0.03-26 %, and right and wrong
    picks share that range: FLP + K of the IP-RPLC conjugate run went one spacing light, under a
    species 3-4 Da lighter on its comb; fitted with it, its own tooth carries four times the
    other's. A neighbour beside the pair (one spacing past either tooth) cannot be told from it
    and is left to the pair. The templates reach seven spacings past the pair: a neighbour just
    past the outermost one is absorbed by it, which over-predicts the pair's flank on that side
    and pushes the choice away from the neighbour (with four, n-2 of the IP-HILIC NC run went to
    the other tooth for its comb read 0.005-0.02 Da heavier; with seven it keeps its tooth over
    +-0.03 Da). Where neither tooth carries anything (the candidate's envelope lies further
    along the comb), the larger overlap decides, as before."""
    other = near - np.sign(near) * ISOTOPE_DA
    step = -1 if near > 0 else 1  # the other tooth, in spacings from the nearest
    lo, hi = min(0, step), max(0, step)
    teeth = [0, step] + [lo - k for k in beyond] + [hi + k for k in beyond]
    cols, keys = [], []
    for z in zs:
        for n in teeth:
            t = build_template(mass + near + n * ISOTOPE_DA, z, grid, instrument, compound_class)
            if t is not None:
                cols.append(t)
                keys.append(n)
    if cols:
        support = np.unique(np.concatenate([c.bins for c in cols]))
        A = np.zeros((support.size, len(cols)))
        for j, c in enumerate(cols):
            A[np.searchsorted(support, c.bins), j] = c.values
        x = weighted_nnls(A, np.clip(spectrum[support], 0.0, None),
                          None if weights is None else weights[support])
        keys = np.asarray(keys)
        c_near, c_other = float(x[keys == 0].sum()), float(x[keys == step].sum())
        if c_near + c_other > 0:
            return near if c_near >= c_other else other
    if (_overlap(mass + other, zs, spectrum, grid, instrument, compound_class)
            > _overlap(mass + near, zs, spectrum, grid, instrument, compound_class)):
        return other
    return near


def comb_phase_shift(mass: float, charges, mz: np.ndarray, intensity: np.ndarray,
                     polarity: int, instrument: InstrumentModel, compound_class: str,
                     width_sigmas: float = 2.5, min_share: float = 0.1,
                     max_disagree_da: float = 0.1) -> tuple[float, float, int]:
    """Where a candidate's own resolved isotopologues sit against the class template:
    ``(shift in Da, coherence, charge states used)``, read off the points ``mz``/``intensity``
    (a spectrum, or a grid's bins and values).

    Each resolved charge state's points within ``width_sigmas`` envelope widths of the
    candidate's position are folded onto one isotope spacing: the phase of their intensity-
    weighted sum against the template's own isotopologues is the shift that puts the template
    on them, modulo one spacing (taken within half a spacing of the candidate's mass). The
    states are added as unit phasors weighted by their coherent intensity. ``coherence`` is the
    length of that sum over the windows' total intensity: the share of it that lines up on one
    comb. It is 0 unless at least two states agree, each within ``max_disagree_da`` of the
    combined phase, and every state carrying ``min_share`` of the weight agrees (a foreign
    peak in one window). A weaker state cannot veto - its phase is the less certain - but it
    counts towards the two only where it agrees.
    """
    from ..chem.classes import class_isotope_pattern

    mz = np.asarray(mz, dtype=float)
    intensity = np.asarray(intensity, dtype=float)
    if mz.size == 0 or mass <= 0 or instrument is None:
        return 0.0, 0.0, 0
    carrier = carrier_mass(polarity)
    pat = class_isotope_pattern(mass, compound_class)
    a = pat.abundances / max(float(pat.abundances.sum()), 1e-300)
    iso_mass = pat.masses + (mass - pat.average_mass)
    p_t = complex(np.sum(a * np.exp(2j * np.pi * iso_mass / ISOTOPE_DA)))
    if abs(p_t) <= 0:
        return 0.0, 0.0, 0
    env_sigma = float(np.sqrt(np.sum(a * (pat.masses - pat.average_mass) ** 2)))
    units, weights, window_total = [], [], 0.0
    for z in sorted(int(z) for z in charges if int(z) >= 1):
        mz_c = (mass + z * carrier) / z
        fwhm = mz_c / max(float(instrument.resolving_power(mz_c)), 1.0)
        if ISOTOPE_DA / z < 2.0 * fwhm:
            continue  # isotopes not resolved at this charge
        hw = width_sigmas * env_sigma / z + 2.0 * fwhm
        lo, hi = np.searchsorted(mz, [mz_c - hw, mz_c + hw])
        if hi - lo < 3:
            continue
        w = np.clip(intensity[lo:hi], 0.0, None)
        if w.sum() <= 0:
            continue
        p_o = complex(np.sum(w * np.exp(2j * np.pi * z * (mz[lo:hi] - carrier) / ISOTOPE_DA)))
        d = p_o * np.conj(p_t)
        if abs(d) <= 0:
            continue
        units.append(d / abs(d))
        weights.append(abs(p_o))
        window_total += float(w.sum())
    if not units:
        return 0.0, 0.0, 0
    total = complex(np.sum(np.array(weights) * np.array(units)))
    shift = float(np.angle(total)) / (2.0 * np.pi) * ISOTOPE_DA
    coherence = abs(total) / window_total
    wsum = float(np.sum(weights))
    agreeing = 0
    for u, w in zip(units, weights):
        own = float(np.angle(u * np.conj(total))) / (2.0 * np.pi) * ISOTOPE_DA
        if abs(own) <= max_disagree_da:
            agreeing += 1
        elif w >= min_share * wsum:
            coherence = 0.0
    if agreeing < 2:
        coherence = 0.0
    return shift, float(coherence), len(units)


def tooth_position(mass: float, charges, scans, instrument: InstrumentModel,
                   compound_class: str, reach_da: float = 1.6, step_da: float = 0.02,
                   width_sigmas: float = 2.5) -> tuple[float, float] | None:
    """Which tooth of its isotope comb a species' resolved envelopes sit on: ``(average mass,
    margin)``, or None where no resolved charge state of ``charges`` holds signal in ``scans``.

    The class's isotope pattern is placed at ``mass`` plus shifts of up to ``reach_da`` and
    matched against every scan's own points within the envelope's windows (each scan on its own
    axis: on the union of many scans' axes the points are densest where most scans measured);
    the shift with the largest summed overlap gives the average mass. ``margin`` is how much
    better that fits than the best placement one isotope spacing away (1 - other / best).

    Two readings of one molecule land on one tooth wherever a region's summed spectrum put
    their average masses (a neighbour's envelope can pull them a dalton apart); a deaminated
    form, 0.98 Da heavier, lands one tooth away, and an isomer on the same one.
    """
    from ..chem.classes import class_isotope_pattern

    if mass <= 0 or instrument is None or not scans:
        return None
    pat = class_isotope_pattern(mass, compound_class)
    a = pat.abundances / max(float(pat.abundances.sum()), 1e-300)
    keep = a >= 1e-3 * a.max()
    a, rel = a[keep], (pat.masses - pat.average_mass)[keep]
    env_sigma = float(np.sqrt(np.sum(a * rel ** 2) / max(float(a.sum()), 1e-300)))
    carrier = carrier_mass(scans[0].polarity)
    shifts = np.arange(-reach_da, reach_da + 0.5 * step_da, step_da)
    scores = np.zeros(shifts.size)
    used = False
    for z in sorted({int(z) for z in charges if int(z) >= 1}):
        mz_c = (mass + z * carrier) / z
        fwhm = mz_c / max(float(instrument.resolving_power(mz_c)), 1.0)
        if ISOTOPE_DA / z < 2.0 * fwhm:
            continue  # isotopes not resolved at this charge
        sig = fwhm / 2.354820045
        hw = (width_sigmas * env_sigma + reach_da) / z + 2.0 * fwhm
        # isotopologue m/z for every shift: (shift, isotopologue)
        pos = (mass + shifts[:, None] + rel[None, :] + z * carrier) / z
        for s in scans:
            lo, hi = np.searchsorted(s.mz, [mz_c - hw, mz_c + hw])
            if hi - lo < 3:
                continue
            x = np.asarray(s.mz[lo:hi], dtype=float)
            y = np.clip(np.asarray(s.intensity[lo:hi], dtype=float), 0.0, None)
            if y.sum() <= 0:
                continue
            # the template at the scan's points, one isotopologue at a time: (shift, point)
            t = np.zeros((shifts.size, x.size))
            for j in range(a.size):
                t += a[j] * np.exp(-0.5 * ((x[None, :] - pos[:, j:j + 1]) / sig) ** 2)
            scores += t @ y
            used = True
    if not used or scores.max() <= 0:
        return None
    k = int(np.argmax(scores))
    away = np.abs(np.abs(shifts - shifts[k]) - ISOTOPE_DA) <= 0.25
    other = float(scores[away].max()) if away.any() else 0.0
    return float(mass + shifts[k]), float(1.0 - other / scores[k])


def align_candidate(cand: Candidate, spectrum: np.ndarray, grid, instrument: InstrumentModel,
                    compound_class: str, min_coherence: float = 0.5,
                    forms_of: list[float] | None = None, form_shifts=(),
                    form_tol_da: float = 1.0, grid_mz: np.ndarray | None = None,
                    ladder_of=None, ladder_tol_da: float = 0.03, off_comb_da: float = 0.15,
                    between_ratio: float = 0.25, weights: np.ndarray | None = None) -> float:
    """:func:`align_template`, and where its best shift is the window's edge or lies between the
    teeth of the candidate's own isotope comb on noise, that comb (:func:`comb_phase_shift` over
    the charge states that passed the gate, read on ``spectrum`` - the residual, so that species
    already fitted do not count).

    A weak species' average mass can be read several tenths of a dalton off - a neighbour on the
    same isotope comb pulls the mean shift - and its templates then need more than the window
    allows: n-2 of the NC product 0.37-0.49 Da, a 1.9 kDa shortmer 0.36 Da. Pinned at the edge,
    between two isotopologues, they fit another species' peaks or nothing (300 times low).
    Searching the overlap past the edge finds those shifts too, but lets a candidate beside a
    strong species slide onto that species' peaks. The comb is read off the candidate's own
    envelopes instead, and taken when (a) the overlap ran into the window's edge, (b) the comb
    lies beyond the window or at its edge and (c) at least two gate-passed charge states agree on it
    (``min_coherence``). Beyond the window, of the comb's two teeth either side of the measured
    mass the one whose template carries more of the spectrum, fitted with its same-comb
    neighbours, is taken (:func:`_better_tooth`): a mass read more than half a spacing off has
    its nearest tooth on the wrong side, and the edge between them fits neither (at the edge
    the edge's own tooth is taken, below). A mass read about half a spacing off
    has both teeth beyond the window, and the overlap can peak inside it on whatever weak signal
    lies between them: 1908.3 and 2887.4 of the IP-RPLC NC run, read 0.54 and 0.53 Da light, had
    their templates there, 115 and 2000 times below the better tooth, and were missed. An optimum
    inside the window is therefore kept where it lies on the comb (within ``off_comb_da`` of a
    tooth: the species' own isotopologues, as for nearly every species) or holds at least
    ``between_ratio`` of the larger of the two teeth's overlaps (real signal), and otherwise the
    better tooth is taken, under (c) and the guards below. A candidate whose gate measured
    another mass's envelopes (renamed by the adduct dedupe) has no gate charges and is not
    touched, and neither is one within ``form_tol_da`` of an adduct form of an accepted
    species (masses ``forms_of``: accepted species, and masses the adduct walk moved candidates
    from; adduct shifts ``form_shifts``): an adduct form's mass is read off by its neighbouring
    forms, by up to three quarters of a dalton, and its two teeth fit alike (NC + 3Na of the
    IP-HILIC NC run, read 0.73 Da light, to 1 %). Nor is a sodium/potassium form deeper than
    that (four to eight of them, :func:`_on_cation_ladder` over ``ladder_of``, the accepted
    species and where their templates sit) whose comb lies on its parent's comb moved by the
    ladder's monoisotopic shift. The comb is read over the gate-passed states, the teeth compared
    over the middle ones of them; the overlap search reads the candidate's own states
    (:func:`own_charges`), which also hold those added for the fit. ``cand.comb_placed`` says
    whether the comb placed the templates (:func:`report_comb_masses`).

    The comb is at the window's edge where its nearest tooth lies inside the window and the edge
    optimum within ``off_comb_da`` of one of its teeth, the tolerance that puts an optimum inside
    the window on the comb, the distance wrapped to the nearest tooth as there (above about
    17 kDa the window can hold the teeth either side of the measured mass, and a mass read more
    than half a spacing off has its own tooth on the other side of the nearest one). That
    optimum is the tooth, cut short by the window (no parabola is fitted at the edge), and that
    tooth takes the templates, under the guards above. It is not weighed against the tooth one
    spacing further, beyond the window's other edge, which the overlap search never reached:
    :func:`_better_tooth` took that one for a 13.2 kDa synthetic impurity, a spacing from its
    truth, where the edge's tooth lay 0.003 Da from it. On the four runs four alignments end
    so, 0.0005-0.024 Da from their tooth, their overlaps peaking past the midpoint of the last
    step. 3207.4 of the IP-RPLC NC run, its tooth 0.005 Da inside the 0.289 Da window, was
    otherwise not comb-placed and was reported at its mean-shift mass, 0.30 Da light. An optimum
    inside the window on the comb keeps its place and the mean-shift mass, so the reported mass
    still jumps at that midpoint: 3207.4's overlap peaks 0.001 Da past it, and that of 3315.35
    of the same run, read 0.28 Da light of its tooth, 0.0007 Da short of it.
    """
    shift = align_template(cand, spectrum, grid, instrument, compound_class)
    cand.comb_placed = False
    gate = getattr(cand, "gate_charges", None)
    if not gate:
        return shift
    if forms_of and any(abs(cand.mass - m - d) <= form_tol_da for m in forms_of
                        for d in form_shifts):
        return shift
    zs = _align_charges(cand.mass, gate, grid, instrument)
    if zs is None:
        return shift
    reach = _align_reach(cand.mass, grid)
    interior = abs(shift / grid.step) < reach - 1e-6
    if grid_mz is None:
        grid_mz = grid.bin_to_mz(np.arange(grid.size))
    comb, coherence, n = comb_phase_shift(cand.mass, gate, grid_mz, spectrum, grid.polarity,
                                          instrument, compound_class)
    if n == 0 or coherence < min_coherence:
        return shift
    tooth = None
    if interior:
        # an optimum inside the window on the comb is the species' own tooth (on the four runs
        # such optima lie within 0.09 Da of the comb, those between the teeth 0.19-0.48 Da from
        # it). A mass read more than half a spacing off can have it on the wrong tooth, but the
        # two teeth's overlaps do not tell that apart reliably
        if abs(_wrap_spacing(cand.mass * float(np.expm1(shift)) - comb)) <= off_comb_da:
            return shift
        # an optimum off the comb is kept unless it holds under ``between_ratio`` of the larger
        # of the two teeth's overlaps: then it lies between the teeth on noise (1908.3 and
        # 2887.4 of the IP-RPLC NC run, read 0.54 and 0.53 Da light, 115 and 2000 times below
        # their tooth; on the four runs such optima hold at most 15 % of it)
        other = comb - np.sign(comb) * ISOTOPE_DA
        teeth = max(_overlap(cand.mass + comb, zs, spectrum, grid, instrument, compound_class),
                    _overlap(cand.mass + other, zs, spectrum, grid, instrument, compound_class))
        if (_overlap(cand.mass * float(np.exp(shift)), zs, spectrum, grid, instrument,
                     compound_class) >= between_ratio * teeth):
            return shift
    elif abs(comb) <= reach * cand.mass * grid.step:
        # the comb's nearest tooth lies inside the window: an edge optimum within ``off_comb_da``
        # of a tooth of the comb (wrapped, as inside the window: above about 17 kDa the window
        # can hold the teeth either side of the measured mass) is that tooth, cut short by the
        # window, and that tooth is taken, not the better of two (the joint fit can pick the
        # one a spacing beyond the window's other edge, where the search never looked); an edge
        # further from the comb is kept
        edge = cand.mass * float(np.expm1(shift))
        if abs(_wrap_spacing(edge - comb)) > off_comb_da:
            return shift
        tooth = comb + ISOTOPE_DA * round((edge - comb) / ISOTOPE_DA)
    if tooth is None:
        # the tooth: of the comb's two either side of the measured mass, the one fitted with its
        # same-comb neighbours carries more of the spectrum
        tooth = _better_tooth(cand.mass, comb, zs, spectrum, grid, instrument, compound_class,
                              weights)
    # a sodium/potassium form deeper than the exemption's three of a type (DA-NC + 4Na and
    # NC + 6Na + K of the IP-HILIC NC run) sits exactly on its parent's comb moved by the
    # ladder's monoisotopic shift; placed there it is fitted whole as a false species, so it
    # keeps the edge like the exempt forms. A species of another composition near such a mass
    # lies on that comb only by chance
    if ladder_of and _on_cation_ladder(cand.mass, tooth, ladder_of, compound_class, form_tol_da,
                                       ladder_tol_da):
        return shift
    cand.comb_placed = True
    return float(np.log1p(tooth / cand.mass))


def _template_phase(mass: float, compound_class: str) -> float:
    """Where the class template's isotopologues sit for a species of average mass ``mass``,
    modulo one isotope spacing (Da)."""
    from ..chem.classes import class_isotope_pattern

    pat = class_isotope_pattern(mass, compound_class)
    a = pat.abundances / max(float(pat.abundances.sum()), 1e-300)
    iso = pat.masses + (mass - pat.average_mass)
    phasor = np.sum(a * np.exp(2j * np.pi * iso / ISOTOPE_DA))
    return float(np.angle(phasor)) / (2.0 * np.pi) * ISOTOPE_DA


def _wrap_spacing(x: float) -> float:
    """``x`` (Da) modulo one isotope spacing, between minus and plus half a spacing."""
    return (x / ISOTOPE_DA - round(x / ISOTOPE_DA)) * ISOTOPE_DA


def _on_cation_ladder(mass: float, comb_da: float, ladder_of, compound_class: str,
                      tol_da: float, phase_tol_da: float, min_total: int = 4,
                      max_total: int = 8, max_k: int = 2) -> bool:
    """Whether a candidate read at ``mass``, whose comb puts its template at ``mass + comb_da``,
    is an ``a`` Na + ``b`` K form (``min_total`` <= a + b <= ``max_total``, b <= ``max_k``) of a
    species in ``ladder_of`` - pairs (average mass, template position less that mass, Da): within
    ``tol_da`` of its mass plus the ladder's average-mass shift, and its comb within
    ``phase_tol_da`` of the species' comb plus the ladder's monoisotopic shift. The forms share
    their parent's isotope comb exactly (sodium has one isotope), whatever their measured masses;
    a species of another composition near such a mass has its comb anywhere within the spacing,
    and within ``phase_tol_da`` of that one about one time in sixteen."""
    from ..chem.adducts import ADDUCTS

    na, k = ADDUCTS["Na"], ADDUCTS["K"]
    # the comb as comb_phase_shift measured it, against the class template at the read mass: the
    # template at mass + comb_da can come from the next 0.2 % pattern bin, whose comb sits up to
    # 0.09 Da elsewhere, and the verdict would depend on which of the comb's teeth was taken
    phase_c = _template_phase(mass, compound_class) + comb_da
    for mp, sp in ladder_of:
        if mass <= mp:
            continue
        phase_p = None
        for b in range(0, max_k + 1):
            for a in range(max(0, min_total - b), max_total - b + 1):
                if abs(mass - mp - a * na.avg_mass - b * k.avg_mass) > tol_da:
                    continue
                if phase_p is None:
                    phase_p = _template_phase(mp + sp, compound_class)
                if abs(_wrap_spacing(phase_c - phase_p - a * na.mass - b * k.mass)) <= phase_tol_da:
                    return True
    return False


def refine_frame(
    candidates: list[Candidate],
    grid,
    observed: np.ndarray,
    noise_sigma: float,
    instrument: InstrumentModel,
    compound_class: str,
    library: AdductLibrary,
    raw_mz: np.ndarray | None = None,
    raw_int: np.ndarray | None = None,
    max_iter: int = 2,
    min_charge_support: int = 2,
    min_component_frac: float = 1e-4,
    max_mass_spread_ppm: float = 150.0,
    adduct_refit_frac: float = 1e-3,
    residual: np.ndarray | None = None,
    start_id: int = 0,
    strongest_explained: float = 0.0,
    trace: list | None = None,
    trace_pass: int = 0,
    frames=None,
    coelution_r: float = 0.5,
    known_masses: list[float] | None = None,
    walked: list[float] | None = None,
    known_shifts: list[float] | None = None,
    singly_charged_ok: bool = True,
    parts: dict | None = None,
    walks: list | None = None,
    isotope_guard: bool = False,
) -> tuple[list[Component], float, np.ndarray]:
    """Greedy weighted-NNLS fit of candidates, strongest first.

    Fits against ``residual`` (the observed spectrum by default) while weighting by the original
    measurement, and returns the accepted components, the fraction of signal-bearing intensity
    still unexplained, and the updated residual so the caller can re-detect on what is left.
    ``frames`` and ``coelution_r`` decide which charge states beyond the voting band are the
    species' own (:func:`observed_charges`). ``known_masses`` are the species accepted by
    earlier passes over the same spectrum, ``known_shifts`` where their templates sit (Da from
    each mass), and ``walked`` the masses the adduct walk moved candidates from in them; the
    masses walked from in this pass are appended to it. Without ``singly_charged_ok`` a fit
    to z = 1 alone is unsupported like any other single charge state, and z = 1 is added for
    the fit only where its envelope is singly charged (:func:`observed_charges`).

    Candidates that passed the gate only by a relaxed test (``Candidate.relaxed``) are fitted
    after the others, whatever their scores, and their components carry the mark
    (``Component.relaxed``); the merge of adduct forms leaves a component without the mark
    apart from a marked one an adduct ladder below it.

    ``walks``, when a list is passed, receives one record per candidate the adduct walk moved
    onto a lighter species and the fit accepted there: the mass it came ``from`` and went ``to``,
    the adduct ``state`` between them ({adduct name: count}), the charge states the decoder
    ``voted`` for it, its ``score`` and the ``pass``.

    ``parts``, when a dict is passed, receives where the fit placed each accepted component's
    templates: ``parts[id(component)] = (component, [(template mass, [(z, adduct label, key,
    fitted)])])``, one entry per part, ``key`` being the column of ``component.columns`` the
    part's template is counted in. A component is one part as fitted; the merges below
    (:func:`_merge_same_mass`, :func:`_merge_adduct_components`) carry a merged component's
    parts into the one they keep (:func:`_carry_parts`), each still where its own fit placed it.
    Passing nothing leaves the computation unchanged.

    ``isotope_guard`` (``deconvolution.isotope_offset_walk``) holds the adduct walk to landings
    less than four fifths of an isotope spacing from the lighter envelope's centre where the
    instrument resolves the isotopes (:func:`_recenter_base`); each walk it refuses that the
    refit would have taken is recorded in ``trace`` (stage ``walk``, outcome ``isotope_offset``).
    """
    residual = observed.astype(np.float64).copy() if residual is None else residual
    weights = fit_weights(observed, noise_sigma, grid.step,
                          float(instrument.resolving_power(1000.0)) if instrument is not None
                          else 30000.0)
    # Detection uses only the base state and one of each adduct: enough to recognise a species
    # without paying for every adduct combination on candidates that will be rejected anyway.
    states_fast = [AdductState()]
    states_full = library.states()
    mz_range = (float(raw_mz.min()), float(raw_mz.max())) if raw_mz is not None and raw_mz.size else None
    # An abundance floor relative to the whole grid would depend on how wide the grid is and how
    # noisy the baseline is. Impurity limits are quoted against the main component, so that is
    # what candidates are measured against: the strongest fit seen so far in this frame.
    strongest = float(strongest_explained)

    components: list[Component] = []
    remaining = list(candidates)
    cid = start_id
    # strongest first; the candidates that passed the gate only by a relaxed test after the
    # others, so that their adduct columns fit what the others leave (``Candidate.relaxed``)
    remaining.sort(key=lambda c: (bool(getattr(c, "relaxed", False)), -c.score))

    def decide(cand_mass: float, outcome: str, mass: float | None = None) -> None:
        if trace is not None:
            trace.append({"pass": trace_pass, "stage": "fit", "candidate": float(cand_mass),
                          "outcome": outcome, "mass": None if mass is None else float(mass)})

    resolution = float(instrument.resolving_power(1000.0)) if instrument is not None else 30000.0
    # where adduct forms of accepted species sit: the library's states, and up to three of one
    # type (sodium ladders run past the two a fit allows per type)
    avg = library.avg_deltas()
    form_shifts = sorted({s.avg_mass for s in states_full if s.counts}
                         | {n * d for d in avg.values() for n in (1, 2, 3)})
    grid_mz = grid.bin_to_mz(np.arange(grid.size))
    # a mass the walk moved a candidate from is an adduct form of the species it joined: forms
    # one adduct state above it belong to the same species (NC + 3Na of the IP-HILIC NC run
    # walked onto NC; without it as an anchor NC's +5Na and +3Na+K forms were comb-placed and
    # reported as a 3.3 % impurity)
    walked_from: list[float] = walked if walked is not None else []
    # sodium ladders deeper than the exemption's three (refine._on_cation_ladder) only where the
    # region evidences sodium: elsewhere a species can sit on such a comb by chance (a 4949 Da
    # report of the IP-RPLC NC run lies on NC - dG's comb moved by six sodium, to 0.003 Da)
    sodium = "Na" in library.names()
    for cand in remaining:
        cand_mass0 = cand.mass
        voted = set(cand.charges)  # the charge states the decoder gave the candidate
        if raw_mz is not None and raw_mz.size and cand.charges and cand.charges != {1}:
            # fit the species' whole observed envelope, not only the charges that voted for it:
            # charge states the charge map got wrong are otherwise left in the residual, where
            # they are later explained as separate, false species
            voted = set(cand.charges)
            cand.charges = observed_charges(cand.mass, cand.charges, raw_mz, raw_int,
                                            3.0 * noise_sigma, grid.polarity, compound_class,
                                            resolution, mz_range, frames=frames,
                                            coelution_r=coelution_r, instrument=instrument,
                                            singly_charged_ok=singly_charged_ok)
            cand.observed_extra = set(cand.charges) - voted
        forms = list(known_masses or ()) + [c.mass for c in components] + walked_from
        ladder = ((list(zip(known_masses or (), known_shifts or ()))
                   + [(c.mass, c.mass * float(np.expm1(c.template_shift))) for c in components])
                  if sodium else None)
        cand.template_shift = align_candidate(
            cand, residual, grid, instrument, compound_class,
            forms_of=forms, form_shifts=form_shifts, grid_mz=grid_mz, ladder_of=ladder,
            weights=weights)
        coeffs, used, explained = _fit_candidate(
            cand, residual, weights, grid, instrument, compound_class, states_fast,
            mz_range=mz_range,
        )
        if explained <= 0:
            decide(cand_mass0, "no_fit")
            continue
        charges_present = {z for (z, _lab) in coeffs}
        if (len(charges_present) < min_charge_support
                and (charges_present != {1} or not singly_charged_ok)
                and not getattr(cand, "single_charge", False)):
            decide(cand_mass0, "charge_support")
            continue
        strongest = max(strongest, explained)
        if explained < min_component_frac * strongest:
            decide(cand_mass0, "abundance_floor")
            continue
        # aggregate by charge and by adduct
        charge_int: dict[int, float] = {}
        adduct_int: dict[str, float] = {}
        for (z, lab), v in coeffs.items():
            charge_int[z] = charge_int.get(z, 0.0) + v
            adduct_int[lab or "base"] = adduct_int.get(lab or "base", 0.0) + v
        comp = Component(
            mass=cand.mass, intensity=explained, mass_type="average",
            charges=charge_int, adducts=adduct_int, score=cand.score,
            compound_class=compound_class, id=cid, template_shift=cand.template_shift,
        )
        if raw_mz is not None:
            _refine_mass(comp, raw_mz, raw_int, grid.polarity, resolution=resolution)
        comp.comb_placed = cand.comb_placed
        if comp.mass_spread_ppm > max_mass_spread_ppm and len(charges_present) > 2:
            # charge states disagree on the mass: a degenerate fit, not a real species
            decide(cand_mass0, "mass_spread", comp.mass)
            continue
        full = None
        if len(states_full) > 1 and explained >= adduct_refit_frac * strongest:
            full = _fit_candidate(cand, residual, weights, grid, instrument, compound_class,
                                  states_full, mz_range=mz_range)
            # An adduct only ever adds mass, so if the fit is centred on an adducted form the
            # lighter base form cannot be represented at all. Trying the centre one adduct
            # lower, and keeping it when it explains more with the same adduct model, recovers
            # the true neutral mass.
            guarded: list | None = [] if isotope_guard else None
            moved, full2 = _recenter_base(
                cand, full, residual, weights, grid, instrument, compound_class, states_full,
                library, mz_range, raw_mz=raw_mz, raw_int=raw_int, noise_sigma=noise_sigma,
                resolution=resolution, grid_mz=grid_mz, forms_of=forms, form_shifts=form_shifts,
                ladder_of=ladder, isotope_guard=isotope_guard, guarded=guarded,
            )
            if guarded and trace is not None:
                for g in guarded:
                    trace.append({"pass": trace_pass, "stage": "walk",
                                  "candidate": float(cand_mass0), "outcome": "isotope_offset",
                                  "mass": g["landing"], "centre": g["centre"]})
            if moved is not cand:
                walked_from.append(float(cand.mass))
                cand, full = moved, full2
                # re-centred: measure the mass again from the raw envelopes at the new centre,
                # with the templates where the lighter form's own alignment put them
                comp.mass = cand.mass
                comp.template_shift = cand.template_shift
                if raw_mz is not None:
                    _refine_mass(comp, raw_mz, raw_int, grid.polarity, resolution=resolution)
                comp.comb_placed = cand.comb_placed
                if walks is not None:
                    # the decoder's candidate, taken by the fit as an adduct form of the species
                    # it walked onto: the decoder's evidence of an envelope at that form's mass
                    # (features.isobaric.split_isobaric_forms)
                    deltas = library.avg_deltas()
                    state: dict[str, int] = {}
                    for d in moved.walk_steps:
                        name = min(deltas, key=lambda n: abs(deltas[n] - d))
                        state[name] = state.get(name, 0) + 1
                    walks.append({"from": float(cand_mass0), "to": float(comp.mass),
                                  "state": state, "voted": sorted(voted),
                                  "score": float(cand.score), "pass": trace_pass})
        if full is not None:
            coeffs_full, used_full, explained_full = full
            if explained_full >= 0.8 * explained:
                coeffs, used, explained = coeffs_full, used_full, explained_full
                adduct_int = {}
                charge_int = {}
                for (z, lab), v in coeffs.items():
                    charge_int[z] = charge_int.get(z, 0.0) + v
                    adduct_int[lab or "base"] = adduct_int.get(lab or "base", 0.0) + v
                comp.charges, comp.adducts, comp.intensity = charge_int, adduct_int, explained
        comp.columns = {k: float(v) for k, v in coeffs.items()}
        comp.relaxed = bool(getattr(cand, "relaxed", False))
        # which of the fitted states are the species' own envelopes (the rest are fitted so that
        # their signal is not left over; tables do not list them)
        own = own_charges(cand)
        comp.confirmed_charges = None if own is None else {int(z) for z in comp.charges if z in own}
        components.append(comp)
        decide(cand_mass0, "accepted", comp.mass)
        cid += 1
        if parts is not None:  # the templates subtracted below, at the fit's template mass
            parts[id(comp)] = (comp, [(float(used[0][0].mass) if used else
                                       comp.mass * float(np.exp(comp.template_shift)),
                                       [(z, lab, (z, lab), v)
                                        for (z, lab), v in comp.columns.items()])])
        # subtract fitted envelope
        for tpl, coef in used:
            np.subtract.at(residual, tpl.bins, tpl.values * coef)
        residual = np.clip(residual, 0, None)

    # residual over signal-bearing bins only (whole-grid noise would dominate otherwise)
    sig_bins = observed > 10.0 * noise_sigma
    denom = float(observed[sig_bins].sum()) + 1e-9
    residual_fraction = float(residual[sig_bins].sum() / denom) if sig_bins.any() else 0.0
    for c in components:
        c.flags = list(c.flags)
    if trace is not None:
        trace.append({"pass": trace_pass, "stage": "pre_merge",
                      "masses": [float(c.mass) for c in components]})
    _merge_same_mass(components, parts=parts)
    _merge_adduct_components(components, library, parts=parts)
    if trace is not None:
        trace.append({"pass": trace_pass, "stage": "post_merge",
                      "masses": [float(c.mass) for c in components]})
    _flag_harmonics(components)
    _flag_adduct_ambiguity(components, library)
    return components, residual_fraction, residual


def _recenter_base(cand, full, residual, weights, grid, instrument, compound_class,
                   states_full, library, mz_range, raw_mz=None, raw_int=None,
                   noise_sigma: float = 0.0, resolution: float = 30000.0, max_steps: int = 3,
                   min_ratio: float = 0.5, min_gain: float = 0.01, grid_mz=None,
                   forms_of=None, form_shifts=(), ladder_of=None, isotope_guard: bool = False,
                   guarded: list | None = None):
    """Walk the candidate centre down the adduct ladder while the spectrum supports it.

    Returns ``(candidate, full_fit)``: the original pair when nothing better is found.

    A step down by an adduct mass ``d`` is taken only when the lighter form's envelopes are
    present on most of the same charge states *and* carry at least ``min_ratio`` of the current
    form's height. Under any realistic adduct load the base form is the strongest member of its
    ladder, so a much weaker envelope one adduct lower is a different species (an impurity
    22 Da light, the next oligomer), not this species' base; walking onto it is what used to
    report a main component two sodium ions too light. The walk is then confirmed by refitting
    with the same adduct model at both centres and keeping the lighter one only if it explains
    more of the spectrum.

    With ``isotope_guard``, where the instrument resolves the isotopes at half or more of the
    walk's charge states, a landing four fifths of an isotope spacing or more from the lighter
    envelope's measured centre is not taken: the candidate's envelopes then lie on a lighter
    species' adduct form one isotope off, peak for peak, and the refit at the landing takes
    their ions for that form (6979.72 Da walked one DIPEA step onto 6851.36 Da with
    tributylamine among the adducts, landing 0.9 Da off its centre; with the bundled method
    every walk taken on the public runs lands within 0.72 Da of it).
    ``guarded``, when a list is passed, receives a record of each landing the guard refuses
    that the refit would have taken.
    """
    if raw_mz is None or raw_mz.size == 0 or not cand.charges or full is None:
        return cand, full
    # the candidate's mass is an average mass: step by average-mass shifts (K - H is 0.13 Da
    # heavier than its monoisotopic shift)
    deltas = sorted({d for d in library.avg_deltas().values() if d > 0})
    if not deltas:
        return cand, full
    from .decode import ISOTOPE_SPACING, envelope_geometry

    carrier = carrier_mass(grid.polarity)
    # the walk reads the candidate's own envelopes (:func:`own_charges`): a charge state whose
    # window failed the gate, or that it could not measure, may hold some other species' signal
    # (an unrelated peak 30 times taller under n-2's z9 window walked it down to a phantom
    # 22 Da lighter)
    own = own_charges(cand)
    if own is None:
        own = set(cand.charges) - set(cand.gate_failed or ())
    charges = sorted(own)[:12]
    thr = 3.0 * noise_sigma

    def heights(mass: float) -> tuple[int, float]:
        env_sigma, offset = envelope_geometry(mass, compound_class)
        hits, total = 0, 0.0
        for z in charges:
            mz_pred = (mass + offset + z * carrier) / z
            half = max(0.5 * env_sigma / z, mz_pred / max(resolution, 1.0))
            lo = int(np.searchsorted(raw_mz, mz_pred - half))
            hi = int(np.searchsorted(raw_mz, mz_pred + half))
            if hi - lo < 1:
                continue
            h = float(raw_int[lo:hi].max())
            if h > thr:
                hits += 1
                total += h
        return hits, total

    start_hits, start_height = heights(cand.mass)
    if start_hits < 2 or start_height <= 0:
        return cand, full
    floor = max(2, int(round(0.6 * start_hits)))
    mass = cand.mass
    current = start_height
    moved = False
    steps: list[float] = []  # the adduct mass steps the walk takes
    for _ in range(max_steps):
        best_d, best_h = None, -1.0
        for d in deltas:
            if mass - d <= 0:
                continue
            hits, h = heights(mass - d)
            if hits >= floor and h >= min_ratio * current and h > best_h:
                best_d, best_h = d, h
        if best_d is None:
            break
        mass -= best_d
        current = best_h
        moved = True
        steps.append(float(best_d))
    if not moved:
        return cand, full
    # the lighter form must be an envelope of its own, centred where the walk lands: a weak
    # candidate stepped down by adducts can land on the flank of a much stronger species'
    # envelope, whose isotopologues an aligned template then fits (the IP-RPLC NC product's
    # tail was split into 5159.3 and 5166.1 Da that way, its own component dropped)
    env_sigma, _off = envelope_geometry(mass, compound_class)
    centre = _envelope_centre(mass, charges, raw_mz, raw_int, grid.polarity, compound_class,
                              resolution)
    if centre is None or abs(centre - mass) > max(0.5 * env_sigma, 0.5):
        return cand, full
    trial = Candidate(mass=mass, score=cand.score, charges=set(cand.charges),
                      intensity=cand.intensity, gate_charges=cand.gate_charges,
                      gate_failed=cand.gate_failed, observed_extra=cand.observed_extra)
    trial.walk_steps = tuple(steps)
    trial.relaxed = bool(getattr(cand, "relaxed", False))
    # the lighter form's isotopologues are its own: the heavier centre's alignment is not theirs.
    # It is placed by the rule that placed the candidate it is compared with, the adduct-form
    # guard included: a candidate placed by its comb against a trial pinned at the window's edge
    # would always win. A trial at an accepted species' own mass is not a form of it: placed on
    # that species' comb it fits what the species left, and the walk joins the candidate to it
    # (NC + 3Na of the IP-HILIC NC run, guarded at its edge, joined NC this way)
    trial.template_shift = align_candidate(trial, residual, grid, instrument, compound_class,
                                           forms_of=forms_of, form_shifts=form_shifts,
                                           grid_mz=grid_mz, ladder_of=ladder_of,
                                           weights=weights)
    full2 = _fit_candidate(trial, residual, weights, grid, instrument, compound_class,
                           states_full, mz_range=mz_range)
    if full2[2] < full[2] * (1.0 + min_gain):
        return cand, full
    # a walk the refit takes: where the isotopes are resolved, not onto a landing one isotope off
    # the lighter envelope's centre (asked here, after the refit, so that a refused landing is
    # one the walk would have taken)
    if (isotope_guard and abs(centre - mass) >= ISOTOPE_WALK_OFFSET * ISOTOPE_SPACING
            and _isotopes_resolved(mass, charges, instrument, grid.polarity)):
        if guarded is not None:
            guarded.append({"landing": float(mass), "centre": float(centre)})
        return cand, full
    return trial, full2


def _envelope_centre(mass: float, charges, raw_mz, raw_int, polarity: int, compound_class: str,
                     resolution: float) -> float | None:
    """Where the envelopes near ``mass`` are centred: the median of the per-charge mean shifts of
    :func:`_refine_mass`, started at ``mass``, over the charge states whose shift stays within
    one envelope width of it; None when none does. A charge state whose window holds a
    stronger co-eluting species' envelope converges onto that one and is left out, and on the
    flank of a stronger envelope every charge state runs off toward its centre."""
    from .decode import _mean_shift, envelope_geometry

    env_sigma, offset = envelope_geometry(mass, compound_class)
    kern_da = float(np.sqrt(env_sigma ** 2 + (mass / max(resolution, 1.0) / 2.354820045) ** 2))
    carrier = carrier_mass(polarity)
    ms = []
    for z in charges:
        pos, kw = _mean_shift(raw_mz, raw_int, (mass + offset + z * carrier) / z, kern_da / z)
        m = z * (pos - carrier) - offset
        if kw > 0 and abs(m - mass) <= env_sigma:
            ms.append(m)
    return float(np.median(ms)) if ms else None


def _isotopes_resolved(mass: float, charges, instrument, polarity: int) -> bool:
    """Whether the instrument resolves the isotopes of ``mass`` (spacing at least two peak
    widths, :func:`lcmsdeconv.deconv.mono.resolved_charges`) at half or more of ``charges``."""
    from .mono import resolved_charges

    zs = sorted({int(z) for z in charges})
    if not zs or instrument is None:
        return False
    return 2 * len(resolved_charges(mass, {z: 1.0 for z in zs}, instrument, polarity,
                                    2.0)) >= len(zs)


def _avg_shift(label: str, avg_of: dict, library) -> float:
    """The average-mass shift of adduct state ``label`` (inf where the library cannot place it,
    so that the isotope offset guard never frees a column on it)."""
    if label in avg_of:
        return avg_of[label]
    state = library.state_of(label)
    return float(state.avg_mass) if state is not None else np.inf


def _set_mass(comp: Component, mass: float) -> None:
    """Move a component's mass without moving its templates: the template shift is adjusted so
    that templates stay where the fit aligned them (mass * exp(template_shift) is kept)."""
    if comp.mass > 0 and mass > 0:
        comp.template_shift += float(np.log(comp.mass / mass))
    comp.mass = float(mass)


def report_comb_masses(components: list[Component]) -> None:
    """Report each species whose templates its own isotope comb placed at the templates'
    position, ``mass * exp(template_shift)``, where that lies within half an isotope spacing of
    the mass :func:`_refine_mass` measured; the templates stay where they are
    (:func:`_set_mass`).

    :func:`align_candidate` takes the comb where the overlap search ran into its window's edge or
    stopped between the comb's teeth: the mean shift was pulled off by a neighbour on the same
    comb (n-2 of the NC product read 0.49 Da light by a 4497 Da species six spacings below it,
    0.27 Da heavy under IP-HILIC; the 1.9 kDa shortmer 1883.3 0.34 Da light by an envelope 2 Da
    lighter). Read off the comb, the template position lies within the class pattern's
    composition error of the truth (0.06 Da for both n-2s, 0.02 Da for 1883.3; -0.12 to +0.17 Da
    on the four runs), but only modulo one spacing: the comb's tooth is the measured mass's
    nearest only where the template position is taken. A tooth the gate's mass or the choice
    between the two teeth took against the measured mass is a weak basis (FLP + K of the IP-RPLC
    conjugate run one spacing light by the teeth's overlaps; a 13 kDa impurity of a synthetic
    run, measured 0.27 Da heavy, whose gate mass put its templates a spacing light). Where the
    measured mass is pulled more than half a spacing towards the wrong tooth and the templates
    sit on it, no reading tells, and the species is reported a spacing off: with the teeth
    chosen by their overlaps alone, the +Na form of a synthetic 9.1 kDa polymer, read 0.56 Da
    light, had its templates on the tooth below and was reported 0.98 Da light, no longer folded
    into its parent (fitted with its same-comb neighbours, :func:`_better_tooth`, its templates
    sit on its own tooth: its measured mass stands, and it folds).

    Done once per frame, after every pass and the frame's adduct steps: the next pass's filter of
    masses already found, the adduct-form exemption, the cation-ladder rule and the adduct
    merges and drops read the measured masses. Moved inside the pass, a later pass found the
    same envelope at its gate mass again, more than the filter's half dalton away, and fitted it
    on the other tooth as a second species, and the adduct steps changed several species' forms.
    """
    for c in components:
        if not getattr(c, "comb_placed", False):
            continue
        tpos = c.mass * float(np.exp(c.template_shift))
        if abs(tpos - c.mass) <= 0.5 * ISOTOPE_DA:
            _set_mass(c, tpos)


def _refine_mass(comp: Component, raw_mz, raw_int, polarity, tol_ppm: float = 200.0,
                 resolution: float = 30000.0, link_ppm: float = 60.0, link_da: float = 1.5):
    """Measure the mass on the raw spectrum, one charge state at a time.

    Each fitted charge state's envelope is located by a Gaussian-kernel mean shift as wide as
    the envelope (see :func:`lcmsdeconv.deconv.decode.refine_candidate_masses`), which sees
    resolved isotopologues as one envelope instead of hopping between them, and the envelope's
    skew is corrected so the result estimates the average mass. The per-charge masses are
    clustered and the cluster holding most of the fitted intensity gives the mass, so one charge
    state that overlaps another species' envelope does not drag the result.
    ``mass_spread_ppm`` is the weighted spread within that cluster.
    """
    from .decode import _mean_shift, envelope_geometry

    order = np.argsort(raw_mz)
    raw_mz = np.asarray(raw_mz)[order]
    raw_int = np.clip(np.asarray(raw_int, dtype=float)[order], 0, None)
    env_sigma, offset = envelope_geometry(comp.mass, comp.compound_class)
    inst_sigma_da = comp.mass / max(resolution, 1.0) / 2.354820045
    kern_da = float(np.sqrt(env_sigma ** 2 + inst_sigma_da ** 2))
    carrier = carrier_mass(polarity)
    masses, wts = [], []
    for z, inten in comp.charges.items():
        if inten <= 0:
            continue
        mz_pred = (comp.mass + offset + z * carrier) / z
        pos, kw = _mean_shift(raw_mz, raw_int, mz_pred, kern_da / z)
        if kw <= 0:
            continue
        m = z * (pos - carrier) - offset
        if abs(m - comp.mass) > comp.mass * tol_ppm * 1e-6:
            continue
        masses.append(m)
        wts.append(inten)
    if not masses:
        return
    ms = np.array(masses)
    ws = np.array(wts)
    srt = np.argsort(ms)
    ms, ws = ms[srt], ws[srt]
    link = max(comp.mass * link_ppm * 1e-6, link_da)
    groups = np.split(np.arange(ms.size), np.nonzero(np.diff(ms) > link)[0] + 1)
    best = max(groups, key=lambda g: ws[g].sum())
    bm, bw = ms[best], ws[best]
    mean = float(np.average(bm, weights=bw))
    _set_mass(comp, mean)
    comp.mass_spread_ppm = (float(np.sqrt(np.average((bm - mean) ** 2, weights=bw)) / mean * 1e6)
                            if bm.size > 1 else 0.0)


def _carry_parts(parts: dict | None, kept: Component, part: Component,
                 keys: dict | None = None) -> None:
    """Where ``parts`` is a dict (:func:`refine_frame`'s), move the fitted parts of ``part``, which
    a merge joined to ``kept``, to ``kept``: each still where its own fit placed it, counted in
    the column of ``kept`` that ``keys`` maps its column to ({key in ``part``: key in ``kept``};
    None: the same key)."""
    if parts is None:
        return
    _c, moved = parts.pop(id(part), (part, []))
    if keys is not None:
        moved = [(tm, [(z, lab, keys.get(k, k), v) for z, lab, k, v in cols])
                 for tm, cols in moved]
    parts.setdefault(id(kept), (kept, []))[1].extend(moved)


def _merge_same_mass(components: list[Component], tol_ppm: float = 150.0, tol_da: float = 0.4,
                     parts: dict | None = None):
    """Combine components that refined to the same mass (duplicate candidates). ``parts``, when
    a dict is passed, follows the merges (:func:`_carry_parts`)."""
    components.sort(key=lambda c: -c.intensity)
    keep: list[Component] = []
    for c in components:
        hit = None
        for k in keep:
            tol = max(k.mass * tol_ppm * 1e-6, tol_da)
            if abs(c.mass - k.mass) <= tol:
                hit = k
                break
        if hit is None:
            keep.append(c)
            continue
        w0, w1 = hit.intensity, c.intensity
        _set_mass(hit, (hit.mass * w0 + c.mass * w1) / max(w0 + w1, 1e-12))
        hit.intensity += c.intensity
        hit.relaxed = hit.relaxed and c.relaxed
        hit.confirmed_charges = join_confirmed(hit.confirmed_charges, hit.charges,
                                               c.confirmed_charges, c.charges)
        for z, v in c.charges.items():
            hit.charges[z] = hit.charges.get(z, 0.0) + v
        for a, v in c.adducts.items():
            hit.adducts[a] = hit.adducts.get(a, 0.0) + v
        for key, v in c.columns.items():
            hit.columns[key] = hit.columns.get(key, 0.0) + v
        _carry_parts(parts, hit, c)
    components[:] = keep


def _merge_adduct_components(components: list[Component], library: AdductLibrary,
                             tol_da: float = 0.5, parts: dict | None = None):
    """Merge components separated by an adduct delta into the more intense (base) one. ``parts``,
    when a dict is passed, follows the merges (:func:`_carry_parts`). A component is not merged
    into one fitted from a candidate of a relaxed gate test unless it is one itself
    (``Component.relaxed``)."""
    deltas = library.avg_deltas()
    names = library.names()
    components.sort(key=lambda c: -c.intensity)
    keep: list[Component] = []
    for c in components:
        merged = False
        for base in keep:
            if base.relaxed and not c.relaxed:
                continue
            dm = c.mass - base.mass
            for name, d in deltas.items():
                for n in (1, 2, 3):
                    if abs(dm - n * d) <= tol_da:
                        lab = f"+{n if n > 1 else ''}{name}"
                        base.adducts[lab] = base.adducts.get(lab, 0.0) + c.intensity
                        base.intensity += c.intensity
                        base.confirmed_charges = join_confirmed(
                            base.confirmed_charges, base.charges, c.confirmed_charges, c.charges)
                        for z, v in c.charges.items():
                            base.charges[z] = base.charges.get(z, 0.0) + v
                        # its columns too, under the combined labels: the coincident-adduct
                        # step rebuilds a component from its columns
                        step = AdductState.from_label(lab, names)
                        keys: dict | None = {} if parts is not None else None
                        for (z, clab), v in c.columns.items():
                            key = (z, step.plus(AdductState.from_label(clab, names), names).label)
                            base.columns[key] = base.columns.get(key, 0.0) + v
                            if keys is not None:
                                keys[(z, clab)] = key
                        _carry_parts(parts, base, c, keys)
                        merged = True
                        break
                if merged:
                    break
            if merged:
                break
        if not merged:
            keep.append(c)
    components[:] = keep


def _flag_adduct_ambiguity(components: list[Component], library: AdductLibrary,
                           min_fraction: float = 0.005, tol_da: float = 1.5):
    """Warn when a reported adduct delta is close to a known modification of the same class.

    +NH4 (17.027) and oxidation (+15.995) differ by ~1 Da, so at modest resolving power an
    unresolved impurity can be reported as an adduct. The user needs to know which library
    entries could be aliasing a product-related impurity.
    """
    from ..chem.modifications import annotate_delta

    deltas = library.deltas()
    for c in components:
        fr = c.adduct_fractions()
        for label, frac in fr.items():
            if label == "base" or frac < min_fraction:
                continue
            name = label.lstrip("+")
            n = 1
            while name and name[0].isdigit():
                n = int(name[0])
                name = name[1:]
            d = deltas.get(name)
            if d is None:
                continue
            hits = annotate_delta(n * d, c.compound_class, tolerance=tol_da)
            if hits:
                c.flags.append(f"adduct {label} within {tol_da} Da of {hits[0].name}")


def _flag_harmonics(components: list[Component], tol_ppm: float = 100.0):
    by_int = sorted(components, key=lambda c: -c.intensity)
    for i, c in enumerate(by_int):
        for bigger in by_int[:i]:
            for factor in (2.0, 0.5):
                if abs(c.mass - bigger.mass * factor) / c.mass * 1e6 < tol_ppm:
                    if c.intensity < 0.2 * bigger.intensity:
                        c.flags.append("possible_harmonic")
                    break


def _dropped(dropped: list | None, step: str, c: Component, columns: dict, partners,
             whole: bool = True) -> None:
    """Record, where ``dropped`` is a list (:func:`~lcmsdeconv.deconv.pipeline.deconvolve_spectrum`'s
    ``keep``), fitted columns that a step after the fit took away: ``step``, the component, the
    columns ({(z, label): fitted}), the stronger components they were attributed to, and whether
    the component itself was dropped."""
    if dropped is not None:
        dropped.append({"step": step, "component": c, "columns": dict(columns),
                        "attributed_to": [k for k in partners if k is not None], "whole": whole})


#: the least share of a component's fitted columns its base form holds for a component of a
#: relaxed gate test to stay (:func:`drop_coincident_adducts`): the share below which the
#: per-scan fit builds no column for a form (``features.quantify.TemplateBank``)
RELAXED_MIN_BASE = 0.02


def drop_coincident_adducts(components: list[Component], library: AdductLibrary,
                            tol_da: float = 0.5, trace: list | None = None,
                            dropped: list | None = None, frames=None, polarity: int = 0,
                            resolution: float = 30000.0,
                            own_elution: float = 0.0) -> list[Component]:
    """Give a weaker species' adduct envelopes that coincide with a stronger species' to it.

    Adduct ladders overlap: the PS-to-PO impurity of an oligonucleotide plus potassium
    (M - 16.03 + 37.96 Da) is the oligonucleotide plus sodium (M + 21.98 Da) to within 0.07 Da,
    and two envelopes at one mass are one envelope. The stronger species' adduct is the likelier
    source - its ladder is what the mobile phase decorates - and fitted to the weaker species
    such a column turns the main species' adducts into an impurity's amount. So an adduct column
    of a component whose mass (species plus adduct) lies within ``tol_da`` of a stronger
    component's mass plus any adduct state of the library is removed from it, whether or not the
    stronger component fitted that state; a component left with no column is dropped.
    ``dropped``, when a list is passed, receives the columns removed (:func:`_dropped`).

    A component fitted from a candidate that passed the decoder's gate only by a relaxed test
    (``Component.relaxed``) is held to more. Its adduct columns are compared where the templates
    sit as well as by the masses measured: the mass of a weak component is read from little
    signal (the loss of two ammonia from a 2689.10 Da peptide was measured 0.26 Da below its
    templates and the peptide, at this step, 0.27 Da above its own: the weak one's second
    ammonium column lay 0.54 Da from the peptide by the masses and 0.01 Da by the templates,
    and in the per-scan fit that column took 93 % of the peptide's amount). An adduct
    column on the base form of a component without the mark is taken from it whichever of the
    two the fit made stronger. And it is dropped when its base form then holds less than
    :data:`RELAXED_MIN_BASE` of what it keeps: the gate's evidence was of envelopes at its own
    mass, and the per-scan fit builds no column for a form below that share.

    A rich adduct list puts some state of the stronger species within ``tol_da`` of a tenth of
    all masses (58 states of six types on the RDa method: a 4437.57 Da species' TPAO form lay
    0.12 Da from a co-eluting 4226.54 Da species plus two triethylamine and one HFIP, types no
    envelope of the region showed, and its TPAO columns, a quarter of its signal, were taken
    away). Passed the library of the types the spectrum evidences (``library``) and its scans
    (``frames``, :class:`lcmsdeconv.deconv.coelution.FrameStack`) with ``own_elution`` above 0
    and the spectrum's ``polarity``, a column of a component without the relaxed mark that
    coincides so stays where its ions elute with its own component and apart from the stronger
    one: at least ``own_elution`` of its trace is left, as a band of its own
    (:func:`own_elution_share`), once the stronger component's elution profile is taken out,
    and that band's apex lies within its own component's run at half height (each component
    shown by the trace of its strongest base column). An adduct column that is the stronger
    species' ions elutes with that species and goes as before.
    """
    if len(components) < 2:
        return components
    # average masses compared: average-mass shifts
    shifts = sorted({s.avg_mass for s in library.states()} | {0.0})
    shift_of = {s.label or "base": s.avg_mass for s in library.states()}
    elution = own_elution > 0 and frames is not None and polarity != 0
    carrier = carrier_mass(polarity) if elution else 0.0
    base_traces: dict[int, np.ndarray | None] = {}

    def window(k: Component, z: int, shift: float) -> tuple[float, float]:
        """(m/z, half-width) of ``k``'s envelope at charge ``z`` shifted by ``shift`` Da."""
        from .decode import envelope_geometry

        mz = (k.mass + shift + z * carrier) / z
        sigma = envelope_geometry(k.mass, k.compound_class)[0]
        return mz, max(2.0 * sigma / z, mz / max(resolution, 1.0))

    def base_trace(k: Component) -> np.ndarray | None:
        """The trace of ``k``'s strongest base column (None where it has none)."""
        if id(k) not in base_traces:
            base = [(v, z) for (z, lab), v in k.columns.items()
                    if v > 0 and (not lab or lab == "base")]
            if base:
                mz, hw = window(k, max(base)[1], 0.0)
                base_traces[id(k)] = frames.traces([mz], [hw])[0]
            else:
                base_traces[id(k)] = None
        return base_traces[id(k)]

    def own_ions(c: Component, k: Component, z: int, shift: float) -> bool:
        """Whether ``c``'s column at ``z`` and ``shift`` elutes with ``c`` and apart from ``k``."""
        own, other = base_trace(c), base_trace(k)
        if own is None or other is None or own.max() <= 0:
            return False
        mz, hw = window(c, z, shift)
        band = _own_band(frames.traces([mz], [hw])[0], np.array([other]))
        if band is None or band[0] < own_elution:
            return False
        lo, hi = _run(own, int(np.argmax(own)))
        return lo <= band[1] <= hi

    def placed(k: Component) -> float:
        """Where ``k``'s templates sit (Da)."""
        return k.mass * float(np.exp(k.template_shift))

    ordinary = [k for k in components if not k.relaxed]
    kept: list[Component] = []
    for c in sorted(components, key=lambda c: -c.intensity):
        cols = dict(c.columns)
        removed: dict = {}
        partners: list[Component] = []
        # the components without the mark that the fit made weaker than a marked one
        later = ([k for k in ordinary if all(k is not q for q in kept)]
                 if c.relaxed and cols else [])
        if (kept or later) and cols:
            for z, lab in list(cols):
                if not lab or lab == "base" or cols[(z, lab)] <= 0:
                    continue
                shift = shift_of.get(lab)
                if shift is None:  # a combined label beyond the library's limits
                    st = library.state_of(lab)
                    shift = st.avg_mass if st is not None else 0.0
                m = c.mass + shift
                hit = next((k for k in kept if any(abs(k.mass + d - m) <= tol_da for d in shifts)),
                           None)
                if hit is None and c.relaxed:
                    t = placed(c) + shift
                    hit = next((k for k in kept
                                if any(abs(placed(k) + d - t) <= tol_da for d in shifts)), None)
                    if hit is None:
                        hit = next((k for k in later if abs(k.mass - m) <= tol_da
                                    or abs(placed(k) - t) <= tol_da), None)
                if hit is not None and elution and not c.relaxed and own_ions(c, hit, z, shift):
                    if trace is not None:
                        trace.append({"pass": -1, "stage": "fit", "candidate": float(c.mass),
                                      "outcome": "coincident_own_elution",
                                      "mass": float(c.mass), "column": [int(z), lab],
                                      "stronger": float(hit.mass)})
                    continue
                if hit is not None:
                    if dropped is not None:
                        removed[(z, lab)] = cols[(z, lab)]
                        if all(hit is not k for k in partners):
                            partners.append(hit)
                    del cols[(z, lab)]
        total = float(sum(v for v in cols.values() if v > 0))
        if c.relaxed and total > 0:
            own = float(sum(v for (_z, lab), v in cols.items()
                            if v > 0 and (not lab or lab == "base")))
            if own < RELAXED_MIN_BASE * total:
                _dropped(dropped, "relaxed_no_base", c, c.columns, partners)
                if trace is not None:
                    trace.append({"pass": -1, "stage": "fit", "candidate": float(c.mass),
                                  "outcome": "relaxed_no_base", "mass": float(c.mass)})
                continue
        if len(cols) < len(c.columns):
            _dropped(dropped, "coincident_adducts", c, removed, partners, whole=total <= 0)
            if total <= 0:
                if trace is not None:
                    trace.append({"pass": -1, "stage": "fit", "candidate": float(c.mass),
                                  "outcome": "coincident_adducts", "mass": float(c.mass)})
                continue
            charges: dict[int, float] = {}
            adducts: dict[str, float] = {}
            for (z, lab), v in cols.items():
                charges[z] = charges.get(z, 0.0) + v
                adducts[lab or "base"] = adducts.get(lab or "base", 0.0) + v
            c.columns, c.charges, c.adducts, c.intensity = cols, charges, adducts, total
        kept.append(c)
    return kept


#: flag of a component kept on its own base columns whose shared adduct columns were taken
#: from it (:func:`drop_shared_evidence` with ``own_states``)


#: what an adduct state may hold of its component's base form whatever the region's strongest
#: species shows (:func:`bound_adduct_columns`): under an ordinary adduct load the base form is
#: the strongest member of its ladder, so a state up to its base form's amount is an adduct
#: form everywhere (the run-level fold asks the same of a parent:
#: :func:`lcmsdeconv.features.link.fold_adduct_forms`)
ADDUCT_BOUND_FLOOR = 1.0
#: a species made by the bound needs charge states whose isotope peaks are resolved: the spacing
#: at least this many peak widths (the measure of the isotope-peak test of charge states)
ADDUCT_BOUND_RESOLVED = 4.0
_ISO_SPACING = 1.00335


def bound_adduct_columns(components: list[Component], library: AdductLibrary, margin: float,
                         floor: float = ADDUCT_BOUND_FLOOR, tol_da: float = 0.5,
                         trace: list | None = None, dropped: list | None = None,
                         parts: dict | None = None, max_splits: int = 3, polarity: int = 1,
                         resolution: float = 30000.0, own_states: int = 2,
                         flank: float = 0.1,
                         resolved_fwhm: float = ADDUCT_BOUND_RESOLVED) -> list[Component]:
    """Hold each component's adduct columns to what its own base form can carry.

    The fit gives every adduct state of a component a column of its own, so nothing ties an
    adduct column to the base form it is a form of, and the candidates' adduct dedupe takes the
    lighter of two candidates an adduct ladder apart for the base form whatever their heights
    (:func:`~lcmsdeconv.deconv.decode.dedupe_adduct_candidates`). A weak species an adduct mass
    below a stronger one then holds the stronger one as its adduct form: a peptide impurity of
    2632.06 Da was reported under the 2615.24 Da of its own loss of ammonia, 58 % of the amount
    in the ammonium column and 7 % in the base form, while the main peptide of the same region
    showed 0.5 % of its base form in that column. Mass and elution profile cannot tell an
    adduct form from a species at the same place; the amounts can. Species that elute together
    are ionised under one condition, so the adduct load of the region's strongest species (the
    one with the largest base form) is the measure: a state's columns of a component may hold
    at most ``margin`` times that species' ratio of the state to its base form, times the
    component's own base form, and never less than ``floor`` times its base form.

    What a state holds beyond that is not this component's adduct form. The states over the
    bound are taken in turn, the largest first, and each is one of three things:

    * where a component's templates already sit at the component's mass plus the state (within
      ``tol_da``), the state's columns are counted with that component;
    * where the state's columns stand on signal of their own at ``own_states`` charge states
      whose isotope peaks the instrument resolves (the spacing at least ``resolved_fwhm`` peak
      widths), they are a species of its own there: its columns become that species' base
      form, and the component's columns of states that contain it follow under the remaining
      adducts (+Na+NH4 of the component is +Na of the species at +NH4). Without resolved
      isotope peaks a mass a few daltons from a stronger species cannot be told from the flank
      of its envelope, and no species is made;
    * otherwise no species stands there: its columns that lie on a stronger species' envelopes
      are left out of the component, counted with nothing (:data:`SHARED_ADDUCTS_FLAG`): the
      "+2 ion-pair" columns of an n-1 impurity that hold the main species' base form, or a
      "+Na" column 6 Da above a species forty times stronger, which holds the flank of its
      envelope. The others stay the component's adduct form.

    A column stands on a stronger species' envelope when a column of another component holds at
    least as much within two envelope sigmas of it (the measure of
    :func:`drop_shared_evidence`), or ``1 / flank`` times as much within four: the flank of an
    envelope the template does not follow to the end. Such columns never enter a new species.
    The component keeps its base form and the states not taken; one left with no column is
    dropped. Species and component are flagged
    (:data:`~lcmsdeconv.core.model.ADDUCT_BOUND_FLAG`), and a new species is tested in its
    turn (at most ``max_splits`` species from one component).

    Only the ownership of fitted columns changes: no template is moved and nothing is fitted
    again, so the step costs no solve. ``dropped`` receives the columns taken from each
    component (step ``"adduct_bound"``, attributed to the species they went to), ``parts``
    follows them (each column still where its own fit placed it).
    """
    if not margin > 0 or not components:
        return components
    from .decode import envelope_geometry

    names = library.names()

    def is_base(lab: str) -> bool:
        return not lab or lab == "base"

    def base_of(c: Component) -> float:
        return float(sum(v for (_z, lab), v in c.columns.items() if v > 0 and is_base(lab)))

    def placed(k: Component) -> float:
        return k.mass * float(np.exp(k.template_shift))

    def state(lab: str) -> AdductState | None:
        return AdductState() if is_base(lab) else library.state_of(lab)

    ref = max(components, key=base_of)
    ref_base = base_of(ref)
    if ref_base <= 0:
        return components
    carrier = carrier_mass(polarity)
    masses = {st.label or "base": st.mass for st in library.states()}
    masses.setdefault("base", 0.0)
    geometry: dict[int, tuple] = {}

    def columns_of(k: Component) -> tuple:
        """(m/z, half-width, amount) of a component's columns (as drop_shared_evidence)."""
        got = geometry.get(id(k))
        if got is None or got[0] is not k.columns:
            cols = [(z, lab, v) for (z, lab), v in k.columns.items() if v > 0]
            env_sigma, _off = envelope_geometry(k.mass, k.compound_class)
            zs = np.array([z for z, _lab, _v in cols], dtype=float)
            mz = np.array([(k.mass + masses.get(lab or "base", 0.0) + z * carrier) / z
                           for z, lab, _v in cols])
            hw = (np.maximum(2.0 * env_sigma / zs, mz / max(resolution, 1.0)) if cols
                  else np.zeros(0))
            got = (k.columns, mz, hw, np.array([v for _z, _lab, v in cols], dtype=float))
            geometry[id(k)] = got
        return got[1:]

    def holders(c: Component, z: int, lab: str, v: float, others: list) -> list[Component]:
        """The other components a column of ``c`` lies on (an envelope, or its flank)."""
        mz = (c.mass + masses.get(lab or "base", 0.0) + z * carrier) / z
        out_ = []
        for k in others:
            kmz, khw, kv = columns_of(k)
            d = np.abs(kmz - mz)
            if kmz.size and (((d <= khw) & (kv >= v)).any()
                             or ((d <= 2.0 * khw) & (flank * kv >= v)).any()):
                out_.append(k)
        return out_
    ratio: dict[frozenset, float] = {}
    for (_z, lab), v in ref.columns.items():
        st = state(lab)
        if v > 0 and st is not None and st.counts:
            key = frozenset(st.counts)
            ratio[key] = ratio.get(key, 0.0) + v / ref_base

    def rebuild(c: Component, cols: dict) -> None:
        charges: dict[int, float] = {}
        adducts: dict[str, float] = {}
        for (z, lab), v in cols.items():
            charges[z] = charges.get(z, 0.0) + v
            adducts[lab or "base"] = adducts.get(lab or "base", 0.0) + v
        c.columns, c.charges, c.adducts = cols, charges, adducts
        c.intensity = float(sum(v for v in cols.values() if v > 0))
        if c.confirmed_charges is not None:
            c.confirmed_charges = {z for z in c.confirmed_charges if z in charges}

    out = list(components)
    next_id = max((c.id for c in out), default=-1) + 1
    settled: dict[int, set] = {}  # states of a component judged and left with it
    queue = [(c, 0) for c in sorted(out, key=lambda c: -c.intensity) if c is not ref]
    while queue:
        c, depth = queue.pop(0)
        if all(c is not k for k in out) or depth >= max_splits:
            continue
        own = base_of(c)
        totals: dict[frozenset, list] = {}  # state -> [amount, state]
        for (_z, lab), v in c.columns.items():
            st = state(lab)
            if v > 0 and st is not None and st.counts:
                totals.setdefault(frozenset(st.counts), [0.0, st])[0] += v
        over = [(amt, st) for key, (amt, st) in totals.items()
                if amt > max(margin * ratio.get(key, 0.0), floor) * own
                and key not in settled.get(id(c), ())]
        if not over:
            continue
        amt, taken = max(over, key=lambda t: t[0])
        need = dict(taken.counts)
        at = placed(c) + taken.avg_mass
        hit = next((k for k in out if k is not c
                    and (abs(placed(k) - at) <= tol_da
                         or abs(k.mass - (c.mass + taken.avg_mass)) <= tol_da)), None)
        held: dict[tuple[int, str], list[Component]] = {}
        if hit is None:
            # no fitted component stands there: the state must stand on signal of its own
            others = [k for k in out if k is not c]
            mine = [(z, lab, v) for (z, lab), v in c.columns.items()
                    if v > 0 and (st := state(lab)) is not None
                    and frozenset(st.counts) == frozenset(taken.counts)]
            for z, lab, v in mine:
                by = holders(c, z, lab, v, others)
                if by:
                    held[(z, lab)] = by
            free = {z for z, lab, _v in mine if (z, lab) not in held
                    and _ISO_SPACING / z >= resolved_fwhm * (
                        (c.mass + masses.get(lab or "base", 0.0) + z * carrier) / z
                        / max(resolution, 1.0))}
            if len(free) < max(own_states, 1):
                # no species stands on so little: the columns on a stronger species' envelopes
                # are left out of the component, the others stay its adduct form
                settled.setdefault(id(c), set()).add(frozenset(taken.counts))
                if held:
                    gone_cols = {(z, lab): v for z, lab, v in mine if (z, lab) in held}
                    by_all: list[Component] = []
                    for ks in held.values():
                        by_all.extend(k for k in ks if all(k is not b for b in by_all))
                    left = {k: v for k, v in c.columns.items() if k not in gone_cols}
                    gone = not any(v > 0 for v in left.values())
                    _dropped(dropped, "adduct_bound", c, gone_cols, by_all, whole=gone)
                    if trace is not None:
                        trace.append({"pass": -1, "stage": "fit", "candidate": float(c.mass),
                                      "outcome": "adduct_bound_left_out", "mass": float(at)})
                    if gone:
                        out = [k for k in out if k is not c]
                        continue
                    rebuild(c, left)
                    if SHARED_ADDUCTS_FLAG not in c.flags:
                        c.flags.append(SHARED_ADDUCTS_FLAG)
                queue.append((c, depth))
                continue
        moved: dict[tuple[int, str], tuple[tuple[int, str], float]] = {}
        for (z, lab), v in c.columns.items():
            st = state(lab)
            if st is None or not st.counts:
                continue
            have = dict(st.counts)
            if all(have.get(n, 0) >= k for n, k in need.items()):
                rest = {n: k - need.get(n, 0) for n, k in have.items() if k - need.get(n, 0) > 0}
                moved[(z, lab)] = ((z, AdductState._ordered(rest, names).label), v)
        if held:
            # the state's columns on a stronger species' envelopes enter no species
            lost = {k: moved.pop(k)[1] for k in list(held) if k in moved}
            by_all = []
            for ks in held.values():
                by_all.extend(k for k in ks if all(k is not b for b in by_all))
            _dropped(dropped, "adduct_bound", c, lost, by_all, whole=False)
            c.columns = {k: v for k, v in c.columns.items() if k not in lost}
            if SHARED_ADDUCTS_FLAG not in c.flags:
                c.flags.append(SHARED_ADDUCTS_FLAG)
        if hit is None:
            hit = Component(mass=at, intensity=0.0, mass_type=c.mass_type, score=c.score,
                            mass_spread_ppm=c.mass_spread_ppm, compound_class=c.compound_class,
                            id=next_id, relaxed=c.relaxed)
            next_id += 1
            out.append(hit)
            cols_hit: dict = {}
        else:
            cols_hit = dict(hit.columns)
            if parts is not None and id(hit) not in parts:
                # the species was fitted as one: its own columns are a part at its own place
                parts[id(hit)] = (hit, [(placed(hit), [(z, lab, (z, lab), v)
                                                      for (z, lab), v in hit.columns.items()])])
        for _key, (key, v) in moved.items():
            cols_hit[key] = cols_hit.get(key, 0.0) + v
        rebuild(hit, cols_hit)
        if parts is not None:
            entry = parts.get(id(c))
            rows = ([(tm, [(z, lab, moved[k][0], v) for z, lab, k, v in cols if k in moved])
                     for tm, cols in entry[1]] if entry is not None else
                    [(placed(c), [(z, lab, key, v) for (z, lab), (key, v) in moved.items()])])
            parts.setdefault(id(hit), (hit, []))[1].extend(r for r in rows if r[1])
        left = {k: v for k, v in c.columns.items() if k not in moved}
        gone = not any(v > 0 for v in left.values())
        _dropped(dropped, "adduct_bound", c, {k: v for k, (_n, v) in moved.items()}, [hit],
                 whole=gone)
        text = f"{ADDUCT_BOUND_FLAG}: {taken.label} of {c.mass:.2f} Da"
        if text not in hit.flags:
            hit.flags.append(text)
        if trace is not None:
            trace.append({"pass": -1, "stage": "fit", "candidate": float(c.mass),
                          "outcome": "adduct_bound", "mass": float(hit.mass)})
        if gone:
            out = [k for k in out if k is not c]
        else:
            rebuild(c, left)
            if ADDUCT_BOUND_FLAG not in c.flags:
                c.flags.append(ADDUCT_BOUND_FLAG)
            queue.append((c, depth + 1))
        if hit is not ref:
            queue.append((hit, depth + 1))
    return out


def _shared_verdict(shared: float, own: int, total: float, shared_fraction: float,
                    own_states: int) -> str:
    """What the shared-evidence rule (:func:`drop_shared_evidence`) makes of a component of
    ``total`` fitted evidence, ``shared`` of it held by stronger components and ``own`` measured
    base charge states not held: ``whole`` (kept as it is), ``flagged`` (kept without the
    adduct columns held) or ``dropped``."""
    if not (total > 0 and shared >= shared_fraction * total):
        return "whole"
    return "flagged" if own_states > 0 and own >= own_states else "dropped"


def drop_shared_evidence(components: list[Component], library: AdductLibrary, polarity: int,
                         resolution: float = 30000.0, shared_fraction: float = 0.8,
                         trace: list | None = None, dropped: list | None = None,
                         own_states: int = 0, frames=None,
                         own_elution: float = 0.0, isotope_guard: bool = False,
                         raw_mz: np.ndarray | None = None, raw_int: np.ndarray | None = None,
                         instrument: InstrumentModel | None = None) -> list[Component]:
    """Remove components whose envelopes a stronger component already explains.

    A charge misassignment reads a strong envelope as some other mass: charge 40 read as 39,
    or a whole series read at a fraction of its charge. The resulting "species" has no ions of
    its own; its envelopes sit on the stronger species' envelopes (any of its adduct forms
    included), where a stronger fitted column already accounts for them. A genuine weak species
    sits between them. When at least ``shared_fraction`` of a component's fitted intensity lies
    within two envelope sigmas of a stronger column of a stronger component, the component is
    dropped as an artefact. A real dimer survives, since its odd charge states are its own.
    ``dropped``, when a list is passed, receives each component dropped (:func:`_dropped`),
    attributed to the stronger components whose columns hold its fit, the largest share first.

    The share counts adduct columns, and an adduct ladder can fall on a neighbour: the n-1
    impurity of an oligonucleotide plus two ion-pairing adducts lies 0.15-0.19 m/z from the base
    envelopes of a co-eluting species 320 Da heavier, the fit puts part of that species' signal
    on those columns, and a species measured at two charge states of its own then counts as
    nine tenths shared. With ``own_states`` above 0 such a component stays: when its base
    columns that no stronger column holds span at least that many charge states (those the
    decoder's gate measured, where there is a gate record), only its shared adduct columns are
    taken from it (recorded in ``dropped`` as columns, not as the component) and it is flagged
    :data:`SHARED_ADDUCTS_FLAG`. A charge misassignment has no base column of its own at two
    measured states and is dropped as before.

    Two species that elute apart within one region can lie on one envelope: a deletion impurity
    2 Da above the potassium form of another impurity shares its isotope comb, two spacings on,
    and the summed spectrum gives no way to tell the weaker from a reading of the stronger. The
    scans do. With ``own_elution`` above 0 and the region's scans in ``frames``
    (:class:`lcmsdeconv.deconv.coelution.FrameStack`), a column that a stronger column holds is
    counted as shared only if its ions elute with a stronger component of the region
    (:func:`own_elution_share`; each stronger component kept so far is a reference, shown by
    the trace of its strongest base column, whether or not it has a column at that m/z: an
    ion form of it that the adduct list does not hold elutes with it all the same): where at
    least ``own_elution`` of the trace of the column's window is left once those components'
    elution profiles are taken out of it, and what is left is an elution band apart from all
    of them, the column shows an elution band of its own. The ions of one species elute
    together, so where such columns show different bands only the largest set that shows one
    band (each one's run at half height holds the apex of the set's first) counts as the
    component's. A misreading's ions are
    the stronger species' and elute with it. The test runs only for a component the rule would
    drop, before ``own_states`` is looked at, and it abstains (the column stays shared) where
    none of the stronger components shows a profile or the library cannot place the column's
    label.

    The window is two envelope sigmas wide, some 5 Da at 6.5 kDa, and where the instrument
    resolves the isotopes a stronger species' adduct column one isotope spacing from a weaker
    species' envelope lies on its isotope comb peak for peak: a species 0.9 Da above another's
    potassium and tributylamine form is held by that form. With ``isotope_guard``
    (``deconvolution.isotope_offset_shared``) and the summed spectrum in ``raw_mz`` /
    ``raw_int``, a base column of the component at one of its measured charge states that the
    instrument resolves (isotope spacing at least two peak widths) is not held by a stronger
    species' adduct column at the same charge whose form, at its average mass, lies between
    :data:`ISOTOPE_SHARED_OFFSET` spacings from where the component's envelopes are centred: the
    median shift of its base envelopes at those charge states (:func:`_envelope_centre`). The
    guard abstains for a component whose envelopes are not centred within half a spacing of its
    mass (a reading of a stronger form has them on that form) or where no centre is measured.
    It leaves base columns of a stronger species, which that species' own envelopes put there,
    columns at other charges (charge misreadings) and the component's own adduct columns as
    they are. Each component whose outcome the guard changes is recorded in ``trace`` (outcome
    ``isotope_offset``): ``kept`` is what the rule made of it (``whole``, or ``flagged`` where
    ``own_states`` kept it without the adduct columns held), ``otherwise`` what it would have
    made of it with the columns the guard freed held as before (``flagged`` or ``dropped``; the
    elution test as it came out), with its centre, the columns freed and, for each, the
    stronger species, form and offset in spacings that no longer holds it.
    """
    from .decode import ISOTOPE_SPACING, envelope_geometry
    from .mono import resolved_charges

    if len(components) < 2:
        return components
    carrier = carrier_mass(polarity)
    masses = {s.label or "base": s.mass for s in library.states()}
    masses.setdefault("base", 0.0)
    order = sorted(components, key=lambda c: -c.intensity)
    kept: list[Component] = []
    # (mz, half-width, coef) of each kept component's columns, and the component
    kept_cols: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    # the isotope offset guard: (charge, neutral average mass of the form; inf for a base
    # column, label) of each kept component's columns, in step with kept_cols
    guard = (isotope_guard and instrument is not None and raw_mz is not None
             and raw_int is not None and np.size(raw_mz) > 0)
    kept_forms: list[tuple[np.ndarray, np.ndarray, list]] = []
    avg_of = {s.label: s.avg_mass for s in library.states() if s.label}
    lo_off, hi_off = ISOTOPE_SHARED_OFFSET
    owners: list[Component] = []
    # (m/z, half-width) of each one's strongest base column, which shows where it elutes (its
    # strongest column of all may be an adduct column on another species), and their traces
    refs: list[tuple[float, float]] = []
    ref_traces: list[np.ndarray] = []
    for c in order:
        cols = [(z, lab, v) for (z, lab), v in c.columns.items() if v > 0]
        if kept and cols:
            total = sum(v for _z, _lab, v in cols)
            shared = 0.0
            by: dict[int, float] = {}
            held: set[tuple[int, str]] = set()
            holder: dict[tuple[int, str], int] = {}
            c_sigma = envelope_geometry(c.mass, c.compound_class)[0]
            # the isotope offset guard: the component's resolved measured base charges, and
            # where its envelopes are centred there; empty: the guard abstains
            own_res: set[int] = set()
            centre = 0.0
            if guard:
                measured = c.confirmed_charges
                base_z = {z: 1.0 for z, lab, _v in cols if (not lab or lab == "base")
                          and (measured is None or z in measured)}
                own_res = set(resolved_charges(c.mass, base_z, instrument, polarity, 2.0))
                if own_res:
                    found_c = _envelope_centre(c.mass, sorted(own_res), raw_mz, raw_int,
                                               polarity, c.compound_class, resolution)
                    if found_c is None or abs(found_c - c.mass) > lo_off * ISOTOPE_SPACING:
                        own_res = set()
                    else:
                        centre = found_c
            guard_freed: dict[tuple[int, str], float] = {}
            freed_by: dict[tuple[int, str], list] = {}
            for z, lab, v in cols:
                mz = (c.mass + masses.get(lab or "base", 0.0) + z * carrier) / z
                on_own = z in own_res and (not lab or lab == "base")
                off_comb = False
                for j, (kmz, khw, kcoef) in enumerate(kept_cols):
                    hit = (np.abs(kmz - mz) <= khw) & (kcoef >= v)
                    if on_own and hit.any():
                        # a stronger species' form about one isotope spacing from where this
                        # component's envelopes are centred lies on its isotope comb, not on
                        # its envelope
                        kz, kform, klab = kept_forms[j]
                        off = np.abs(kform - centre) / ISOTOPE_SPACING
                        away = hit & (kz == z) & (off >= lo_off) & (off <= hi_off)
                        if away.any():
                            off_comb = True
                            freed_by.setdefault((z, lab), []).extend(
                                [int(z), round(float(owners[j].mass), 2), klab[i],
                                 round(float((kform[i] - centre) / ISOTOPE_SPACING), 2)]
                                for i in np.flatnonzero(away))
                            hit = hit & ~away
                    if hit.any():
                        shared += v
                        held.add((z, lab))
                        holder[(z, lab)] = j
                        by[j] = by.get(j, 0.0) + v
                        break
                else:
                    if off_comb:
                        guard_freed[(z, lab)] = v
            if (total > 0 and shared >= shared_fraction * total and own_elution > 0
                    and frames is not None):
                # the columns whose ions elute apart from every stronger component of the region
                found: dict[tuple[int, str], tuple[float, int, int, int]] = {}
                for z, lab, _v in cols:
                    if (z, lab) not in holder:
                        continue
                    delta = masses.get(lab or "base")
                    if delta is None:  # a merged component's column beyond the library's limits
                        state = library.state_of(lab)
                        if state is None:
                            continue
                        delta = state.mass
                    mz = (c.mass + delta + z * carrier) / z
                    hw = max(2.0 * c_sigma / z, mz / max(resolution, 1.0))
                    if len(ref_traces) < len(refs):
                        more = refs[len(ref_traces):]
                        ref_traces.extend(frames.traces([r[0] for r in more],
                                                        [r[1] for r in more]))
                    band = _own_band(frames.traces([mz], [hw])[0], np.array(ref_traces))
                    if band is not None and band[0] >= own_elution:
                        found[(z, lab)] = band
                # the ions of one species elute together: of columns that show different
                # bands, the largest set that shows one (by what the fit put on it)
                freed: dict[tuple[int, str], float] = {}
                weight = {(z, lab): v for z, lab, v in cols}
                best = 0.0
                for b0 in found.values():
                    group = {k: b[0] for k, b in found.items() if b[2] <= b0[1] <= b[3]}
                    held_by = sum(weight[k] for k in group)
                    if held_by > best:
                        best, freed = held_by, group
                for z, lab, v in cols:
                    if (z, lab) in freed:
                        shared -= v
                        held.discard((z, lab))
                        j = holder[(z, lab)]
                        if j in by:
                            by[j] -= v
                if freed and shared < shared_fraction * total and trace is not None:
                    trace.append({"pass": -1, "stage": "fit", "candidate": float(c.mass),
                                  "outcome": "own_elution", "mass": float(c.mass),
                                  "columns": [[int(z), lab or "base", round(float(f), 3)]
                                              for (z, lab), f in sorted(freed.items())]})
                by = {j: v for j, v in by.items() if v > 0}
            measured = c.confirmed_charges
            own = {z for z, lab, _v in cols if (not lab or lab == "base")
                   and (z, lab) not in held and (measured is None or z in measured)}
            if guard_freed and trace is not None:
                # what the rule makes of the component, and what it would have made of it with
                # the columns the guard freed held as before (the elution test as it came out)
                now = _shared_verdict(shared, len(own), total, shared_fraction, own_states)
                was = _shared_verdict(shared + sum(guard_freed.values()),
                                      len(own - {z for z, _lab in guard_freed}), total,
                                      shared_fraction, own_states)
                if now != was:
                    trace.append({"pass": -1, "stage": "fit", "candidate": float(c.mass),
                                  "outcome": "isotope_offset", "mass": float(c.mass),
                                  "kept": now, "otherwise": was, "centre": float(centre),
                                  "columns": [[int(z), lab or "base", round(float(v), 3)]
                                              for (z, lab), v in sorted(guard_freed.items())],
                                  "holders": [h for k in sorted(guard_freed)
                                              for h in freed_by.get(k, [])]})
            if total > 0 and shared >= shared_fraction * total:
                partners = [owners[j] for j in sorted(by, key=lambda j: -by[j])]
                if own_states > 0 and len(own) >= own_states:
                    removed = {(z, lab): v for z, lab, v in cols
                               if (z, lab) in held and lab and lab != "base"}
                    left = {k: v for k, v in c.columns.items() if k not in removed}
                    charges: dict[int, float] = {}
                    adducts: dict[str, float] = {}
                    for (z, lab), v in left.items():
                        charges[z] = charges.get(z, 0.0) + v
                        adducts[lab or "base"] = adducts.get(lab or "base", 0.0) + v
                    _dropped(dropped, "shared_evidence", c, removed, partners, whole=False)
                    c.columns, c.charges, c.adducts = left, charges, adducts
                    c.intensity = float(sum(v for v in left.values() if v > 0))
                    if c.confirmed_charges is not None:
                        c.confirmed_charges = {z for z in c.confirmed_charges if z in charges}
                    if SHARED_ADDUCTS_FLAG not in c.flags:
                        c.flags.append(SHARED_ADDUCTS_FLAG)
                    cols = [(z, lab, v) for (z, lab), v in left.items() if v > 0]
                else:
                    if trace is not None:
                        trace.append({"pass": -1, "stage": "fit", "candidate": float(c.mass),
                                      "outcome": "shared_evidence", "mass": float(c.mass)})
                    _dropped(dropped, "shared_evidence", c, c.columns, partners)
                    continue
        kept.append(c)
        if cols:
            env_sigma, _off = envelope_geometry(c.mass, c.compound_class)
            zs = np.array([z for z, _lab, _v in cols], dtype=float)
            mz = np.array([(c.mass + masses.get(lab or "base", 0.0) + z * carrier) / z
                           for z, lab, _v in cols])
            # two envelope sigmas hold 95 % of an isotope envelope's ions
            hw = np.maximum(2.0 * env_sigma / zs, mz / max(resolution, 1.0))
            coef = np.array([v for _z, _lab, v in cols])
            kept_cols.append((mz, hw, coef))
            if guard:
                kept_forms.append((zs.astype(int), np.array(
                    [c.mass + _avg_shift(lab, avg_of, library) if lab and lab != "base"
                     else np.inf for _z, lab, _v in cols]), [lab for _z, lab, _v in cols]))
            owners.append(c)
            base = [i for i, (_z, lab, _v) in enumerate(cols) if not lab or lab == "base"]
            top = max(base or range(len(cols)), key=lambda i: coef[i])
            refs.append((float(mz[top]), float(hw[top])))
    return kept


#: scans in a row, the apex among them, at half the apex or more: a profile of its own
OWN_ELUTION_RUN = 3
#: a reference's reach: the scans where it stands at this share of its apex or more. What peaks
#: there rides on the reference's peak and cannot be told from an ion form of it.
OWN_ELUTION_BAND = 0.1
#: what is left may be this many times as wide (at half height) as the widest reference
OWN_ELUTION_WIDTH = 2.0
#: what is left may reach this many times as far at a tenth of its apex as at half of it: an
#: elution band stands on its own foot (1.8 for a Gaussian), a bump on a background does not
OWN_ELUTION_FOOT = 3.0


def own_elution_share(frames, window: tuple[float, float],
                      references: list[tuple[float, float]]) -> float | None:
    """The share of a window's signal that does not elute with any of the reference windows.

    ``window`` and each of ``references`` are ``(m/z, half-width)``; ``frames`` is the region's
    scans (:class:`lcmsdeconv.deconv.coelution.FrameStack`). The references' traces, each
    scaled so that together they fit the window's trace best (non-negative least squares), are
    taken out of it; the share is what is left above zero over the window's whole trace. It is
    0 where what is left has no profile of its own: fewer than :data:`OWN_ELUTION_RUN` scans in
    a row around its apex at half the apex or more, which is what noise on a co-eluting trace
    leaves. It is 0 as well where what is left is not an elution band apart from the
    references: where its run at half height reaches the first or the last scan (the flank of
    something eluting outside the region), where it is more than :data:`OWN_ELUTION_WIDTH`
    times as wide as the widest reference (a plateau of background), where its run at a tenth
    of its apex is more than :data:`OWN_ELUTION_FOOT` times its run at half height (a bump on
    a background), or where it peaks within
    a reference's reach (the scans where that reference stands at :data:`OWN_ELUTION_BAND` of
    its apex or more: a trace that peaks on a reference's peak and differs from it in shape,
    as an ion form of a species whose own trace is flattened at the top does, is still that
    reference's signal). A reference without a profile
    (:func:`lcmsdeconv.deconv.coelution.can_judge`) is left out. None where the test cannot
    judge: too few scans, no reference with a profile, or no signal in the window.
    """
    if not references:
        return None
    tr = frames.traces([window[0]] + [r[0] for r in references],
                       [window[1]] + [r[1] for r in references])
    band = _own_band(tr[0], tr[1:])
    return None if band is None else band[0]


def _run(trace: np.ndarray, apex: int, level: float = 0.5) -> tuple[int, int]:
    """First and last scan of the run around ``apex`` at ``level`` of its height or more."""
    above = trace >= level * trace[apex]
    lo = hi = apex
    while lo > 0 and above[lo - 1]:
        lo -= 1
    while hi < trace.size - 1 and above[hi + 1]:
        hi += 1
    return lo, hi


def _own_band(own: np.ndarray, refs: np.ndarray) -> tuple[float, int, int, int] | None:
    """:func:`own_elution_share` on traces (``refs``: one row per reference), with the band of
    what is left: the share, the scan of its apex and the first and last scan of its run at
    half height (indices within the region)."""
    from scipy.optimize import nnls

    from .coelution import can_judge

    total = float(own.sum())
    if len(refs) == 0 or total <= 0:
        return None
    use = [k for k in range(len(refs)) if can_judge(refs, k)]
    if not use:
        return None
    basis = np.asarray(refs, dtype=float)[use].T
    scale, _rnorm = nnls(basis, own)
    left = np.clip(own - basis @ scale, 0.0, None)
    if left.max() <= 0:
        return 0.0, 0, 0, 0
    apex = int(np.argmax(left))
    lo, hi = _run(left, apex)
    if hi - lo + 1 < OWN_ELUTION_RUN:
        return 0.0, apex, lo, hi
    if lo == 0 or hi == left.size - 1:
        return 0.0, apex, lo, hi  # the flank of something that elutes outside the region
    widest = 0
    for k in range(basis.shape[1]):
        ref = basis[:, k]
        top = float(ref.max())
        if top <= 0:
            continue
        if ref[apex] >= OWN_ELUTION_BAND * top:
            return 0.0, apex, lo, hi  # it peaks on this reference's peak
        a, b = _run(ref, int(np.argmax(ref)))
        widest = max(widest, b - a + 1)
    if hi - lo + 1 > OWN_ELUTION_WIDTH * widest:
        return 0.0, apex, lo, hi  # a plateau, not an elution band
    foot = _run(left, apex, 0.1)
    if foot[1] - foot[0] + 1 > OWN_ELUTION_FOOT * (hi - lo + 1):
        return 0.0, apex, lo, hi  # a bump on a background
    return float(left.sum()) / total, apex, lo, hi


def drop_multimers(components: list[Component], polarity: int, resolution: float = 30000.0,
                   frames=None, coelution_r: float = 0.5, tol_ppm: float = 500.0,
                   max_order: int = 6, ratio: float = 0.6, own_share: float = 0.25,
                   trace: list | None = None, dropped: list | None = None) -> list[Component]:
    """Remove components at n times the mass of a stronger, co-eluting component (n = 2 to
    ``max_order``): multimers the source makes of a species' own molecules.

    A non-covalent dimer's charge states that are multiples of two hold its monomer's ions, but
    the odd ones are its own, so :func:`drop_shared_evidence` keeps it. Before the fit,
    :func:`~lcmsdeconv.deconv.decode.suppress_harmonics` drops a candidate at n*M only when its
    mass-histogram score is clearly below the monomer's, and with resolved isotopes a multimer's
    score is not: the monomer's isotopologues, read at n times their charge, put teeth n daltons
    apart, each scored on its own instead of smoothed into one envelope, and the charge
    ladder at n*M finds the monomer's states and the multimer's own between them. The 1580 Da
    shortmer of the IP-RPLC NC run and its [2M-3H]3- dimer scored 1 : 0.74, and the dimer was
    reported at 0.8 % of the shortmer. The fitted amounts measure each species' own envelopes,
    so they decide here: a component within the multimer tolerance of ``suppress_harmonics``
    (``tol_ppm``, at least 2 Da and n * 0.5 Da) of n times a component with more than 1 /
    ``ratio`` times its intensity is dropped where it co-elutes with it - a multimer is made of
    the monomer's molecules as they elute. The strongest charge state of its own (not a multiple
    of n) is compared with the monomer's strongest over the scans the spectrum sums
    (:func:`~lcmsdeconv.deconv.coelution.coeluting`). Where that test cannot judge, the
    component is kept: without ``frames`` (or with ``coelution_r <= 0``), where it has no
    base-form state of its own or the monomer no base-form state, with fewer than
    :data:`~lcmsdeconv.deconv.coelution.MIN_SCANS` scans, or where the monomer's trace carries
    signal in fewer scans than that (:func:`~lcmsdeconv.deconv.coelution.can_judge`). Regions
    can be two or three scans long (``regions.min_frames`` is 2 in every bundled method), and a
    species at n x M eluting apart from its monomer would otherwise go there without evidence;
    with ``coelution_r <= 0`` only harmonics (below) go. A component whose own states carry
    less than ``own_share`` of its fit is the monomer's ions read at n times their charge, a
    harmonic, and goes without the test: what its own states hold is too little to show an
    elution profile (the 1234 Da shortmer's ions read as a 2469 Da species of the IP-HILIC NC
    run, 9 % of its fit on odd states). The bar is half of what a genuine species at
    2M carries on its odd states over an even charge ladder: such a species, eluting on its own,
    is judged by its elution, not by its charge-state distribution (the dimer of the IP-RPLC NC
    run has 75 % of its fit on odd states). Methods for native and size-exclusion work, where
    oligomers are the point, turn this off with ``suppress_multimers: false``.
    ``dropped``, when a list is passed, receives each component dropped (:func:`_dropped`),
    attributed to its monomer.
    """
    from .coelution import can_judge, coeluting
    from .decode import envelope_geometry

    if len(components) < 2:
        return components
    carrier = carrier_mass(polarity)

    def window(c: Component, own_of: int = 1) -> tuple[float, float] | None:
        """The envelope core of ``c``'s strongest base-form state (z not a multiple of
        ``own_of`` when that is above one)."""
        cols = [(v, z) for (z, lab), v in c.columns.items()
                if v > 0 and (not lab or lab == "base") and (own_of < 2 or z % own_of)]
        if not cols:
            return None
        _v, z = max(cols)
        env_sigma, offset = envelope_geometry(c.mass, c.compound_class)
        mz = (c.mass + offset + z * carrier) / z
        return mz, max(env_sigma / z, mz / max(resolution, 1.0))

    def coelutes(c: Component, k: Component, n: int) -> bool:
        total = sum(v for v in c.columns.values() if v > 0)
        own_fit = sum(v for (z, _lab), v in c.columns.items() if v > 0 and z % n)
        if own_fit < own_share * total:
            return True  # the monomer's ions at n times their charge: a harmonic
        own, mono = window(c, n), window(k)
        if own is None or mono is None or frames is None or coelution_r <= 0:
            return False  # nothing to judge its elution by
        tr = frames.traces([mono[0], own[0]], [mono[1], own[1]])
        if not can_judge(tr, 0):
            return False  # fewer than four scans, or no profile in the monomer's trace
        return bool(coeluting(tr, 0, coelution_r)[1])

    kept: list[Component] = []
    for c in sorted(components, key=lambda c: -c.intensity):
        tol = max(c.mass * tol_ppm * 1e-6, 2.0)
        monomers = [(k, n) for k in kept if c.intensity < ratio * k.intensity
                    for n in range(2, max_order + 1)
                    if abs(c.mass - n * k.mass) <= max(tol, n * 0.5)]
        monomer = next((m for m in monomers if coelutes(c, *m)), None)
        if monomer is not None:
            if trace is not None:
                trace.append({"pass": -1, "stage": "fit", "candidate": float(c.mass),
                              "outcome": "multimer", "mass": float(monomer[0].mass)})
            _dropped(dropped, "multimer", c, c.columns, [monomer[0]])
            continue
        kept.append(c)
    return kept


def drop_harmonic_readings(components: list[Component], raw_mz: np.ndarray | None,
                           raw_int: np.ndarray | None, polarity: int,
                           instrument: InstrumentModel, library: AdductLibrary,
                           min_ratio: float = 1.25, ratio: float = 0.6, own_share: float = 0.25,
                           sigmas: float = 3.0, trace: list | None = None,
                           dropped: list | None = None, comb_test: bool = True,
                           raw_profile: bool = True) -> list[Component]:
    """Remove components that are other species' ions read at other charges.

    Where a species' isotopologues are barely resolved at the instrument's resolving power, as a
    large oligonucleotide's can be on a time-of-flight instrument, the charge estimator also
    reads its ions at higher charges, and the fit makes heavier species of them: rational
    multiples of its mass (p/q M, its z = q read as z = p), multiples of one of its adduct forms
    or of a co-eluting impurity (3 (M + 2 A)), or a multiple whose base mass its own adduct
    columns shift (3 M - 2 (Na - H), fitted as +2Na forms on the species' ions).
    :func:`drop_multimers` and the candidate-stage tests
    (:func:`~lcmsdeconv.deconv.decode.suppress_harmonics`,
    :func:`~lcmsdeconv.deconv.decode.drop_harmonics_of`) judge exact multiples of a base mass,
    and :func:`drop_shared_evidence` asks for 80 % of a fit within two envelope sigmas of
    stronger columns; such readings pass all three.

    A component at least ``min_ratio`` times heavier than a stronger component, or at most
    1 / ``min_ratio`` of its mass (with under ``ratio`` of its intensity, as drop_multimers pairs
    them), is judged one fitted (charge, adduct) column at a time on the raw spectrum. Where the
    profile shows a resolved isotope ladder at the column
    (:func:`~lcmsdeconv.deconv.decode.isotope_ladder_spacing`), the ladder decides: the column is
    the component's own when the ladder reads its charge (within max(1.5, 10 %)), another ion's
    otherwise - a species' ions read at three times their charge show the ladder of their own
    charge. Without a readable ladder, where the instrument would not resolve the column's
    isotopes (1.00336 / z under two peak widths), a column within ``sigmas`` envelope sigmas (at
    least one peak width) of an ion a stronger component fitted is not its own: the z % n rule
    of drop_multimers for any ratio of masses and any adduct form. Where it would resolve them,
    the column holds overlapping ions that no ladder attributes, and three envelope sigmas span
    several spacings there, so it is not judged: an Orbitrap's singly charged ion beside a
    stronger species' weak adduct column three charges up, its ladder interleaved with that
    column's ions, is its own species.

    Where the instrument resolves a lighter species' isotopes but not the judged component's (a
    time-of-flight instrument of 15 000 resolving power puts an 8 kDa oligonucleotide's
    isotopologues 1.9 peak widths apart, a 16 kDa species' 0.9), a column whose window,
    max(2 envelope sigmas / z, 0.6 Th), shows the resolved comb of a charge at most z /
    ``min_ratio`` (:func:`~lcmsdeconv.deconv.decode.isotope_comb_charge`) holds that species'
    ion and is not the component's own - whether that species is a stronger component, a weaker
    one (a reading fitted before the form it reads takes that form's ions) or no component at
    all (forms beyond the adduct library's limits). A genuine species' own partly resolved comb,
    read one or two charges below its own, does not count against it. A component without a
    stronger partner is judged by those combs alone, on the columns whose isotopes the
    instrument would not resolve (the four-peak ladder test finds ripples on a smooth hump and
    is not used there): a reading fitted on its own, or stronger than the species it reads,
    goes too. The ions of a component dropped as a reading stay its partner's: a weaker reading
    of the same ions sits on them as well. Where the spectrum is centroided (``raw_profile``
    False) the comb test draws its sticks with the instrument's line shape. ``comb_test`` False
    (``deconvolution.harmonic_comb_test: false``) keeps 0.1.2's judgement: no comb test, no
    component judged without a partner, and the ions of a dropped reading nobody's.

    A component with less than ``own_share`` of its judged fit on its own columns
    (drop_multimers' bar for a harmonic) goes. A genuine heavier or lighter species has
    envelopes of its own between the stronger one's ions, humps where the instrument does not
    resolve its isotopes, and a non-covalent dimer its odd charge states: they stay, the dimer
    for drop_multimers' co-elution test. Methods that turn ``suppress_multimers`` off, where
    oligomers are the point, do not run this either. ``dropped``, when a list is passed,
    receives each component dropped (:func:`_dropped`), attributed to the stronger component it
    was compared with (to none where it had no partner).
    """
    from .decode import (
        ISOTOPE_SPACING,
        envelope_geometry,
        isotope_comb_charge,
        isotope_ladder_spacing,
    )

    if not components or raw_mz is None or raw_int is None or raw_mz.size < 5:
        return components
    carrier = carrier_mass(polarity)
    shift = {s.label: s.mass for s in library.states()}

    def adduct_mass(label: str) -> float:
        label = "" if label == "base" else (label or "")
        if label in shift:
            return shift[label]
        st = library.state_of(label)  # a combined label beyond the library's limits
        return st.mass if st is not None else 0.0

    def columns(c: Component) -> tuple[float, list[tuple[float, int, float]]]:
        """(envelope sigma in Da, [(m/z, z, coefficient)] of every fitted column of ``c``):
        where its templates put each ion's envelope."""
        sig, offset = envelope_geometry(c.mass, c.compound_class)
        tmass = c.mass * float(np.exp(c.template_shift)) + offset
        return sig, [((tmass + adduct_mass(lab) + z * carrier) / z, int(z), float(v))
                     for (z, lab), v in c.columns.items() if v > 0]

    def ions(c: Component, sig: float, cols) -> np.ndarray:
        """(m/z, half-width) of every fitted ion of ``c``."""
        return np.array([(mz, max(sigmas * sig / z, float(instrument.fwhm(mz))))
                         for mz, z, _v in cols]).reshape(-1, 2)

    kept: list[Component] = []
    kept_ions: list[np.ndarray] = []  # (m/z, half-width) of each kept component's fitted ions
    # the ions of the components dropped as readings of a partner: the ions they were read
    # from, which stay their partners' (a weaker reading of the same ions sits on them as well)
    read_ions: list[np.ndarray] = []
    for c in sorted(components, key=lambda c: -c.intensity):
        partner = next((k for k in kept if c.intensity < ratio * k.intensity
                        and (c.mass >= min_ratio * k.mass or c.mass * min_ratio <= k.mass)),
                       None)
        sig, cols = columns(c)
        if cols and (partner is not None or comb_test):
            theirs = np.zeros((0, 2))
            if partner is not None:
                stronger = [i for k, i in zip(kept, kept_ions) if k.intensity > c.intensity]
                if stronger or read_ions:
                    theirs = np.vstack(stronger + read_ions)
            total = own = 0.0
            for mz, z, v in cols:
                fwhm = float(instrument.fwhm(mz))
                half = max(2.0 * sig / z, 0.6)
                if partner is not None:
                    d = isotope_ladder_spacing(mz, half, raw_mz, raw_int, 0.0, fwhm)
                    if d is not None:  # resolved isotopes say whose ions these are
                        total += v
                        if abs(ISOTOPE_SPACING / d - z) <= max(1.5, 0.1 * z):
                            own += v
                        continue
                if ISOTOPE_SPACING / z >= 2.0 * fwhm:
                    continue  # resolved, yet no clean ladder: overlapping ions, not judged
                total += v
                if partner is not None and np.any(np.abs(theirs[:, 0] - mz) <= theirs[:, 1]):
                    continue
                if comb_test:
                    # the resolved isotope comb of an ion of a lighter species (charge at most
                    # z / min_ratio): its isotopes are resolved where this column's are not
                    zc = isotope_comb_charge(mz, half, raw_mz, raw_int, fwhm, z,
                                             is_profile=raw_profile)
                    if zc is not None and zc * min_ratio <= z:
                        continue
                own += v
            if total > 0 and own < own_share * total:
                if trace is not None:
                    trace.append({"pass": -1, "stage": "fit", "candidate": float(c.mass),
                                  "outcome": "harmonic_reading",
                                  "mass": None if partner is None else float(partner.mass)})
                _dropped(dropped, "harmonic_reading", c, c.columns, [partner])
                if partner is not None and comb_test:
                    read_ions.append(ions(c, sig, cols))
                continue
        kept.append(c)
        kept_ions.append(ions(c, sig, cols))
    return kept


def observed_charges(mass: float, charges, raw_mz: np.ndarray, raw_int: np.ndarray, thr: float,
                     polarity: int, compound_class: str, resolution: float,
                     mz_range: tuple[float, float] | None = None, max_gap: int = 1,
                     z_cap: int = 150, frames=None, coelution_r: float = 0.5,
                     instrument=None, singly_charged_ok: bool = True) -> set[int]:
    """Charges of a species' envelope that the spectrum shows, grown outward from ``charges``.

    Starting from the charge band that voted for the species, each next charge outward is kept
    while an envelope is observed where that charge would put the species, tolerating
    ``max_gap`` missing states, and stopping at the edge of the measured m/z range. Observed
    means above ``thr`` and, where the instrument resolves the isotopes, with the isotope comb
    of that charge filled in proportion (:func:`~lcmsdeconv.deconv.decode.
    isotopes_contradict_charge` relative to the envelope's own height). With ``frames`` (a
    :class:`~lcmsdeconv.deconv.coelution.FrameStack` of the scans the spectrum sums) the
    envelope must also co-elute with the starting band (correlation ``coelution_r`` or better):
    above the noise of a thresholded spectrum there is signal of some ion near almost every
    position, and only its isotopes and its time course tell whether it is this species.
    Without ``singly_charged_ok`` z = 1 is observed only where its envelope has no peaks between
    its isotopologues (:func:`~lcmsdeconv.deconv.decode.singly_charged_contradicted`).
    """
    from .coelution import correlation, shows_profile
    from .decode import envelope_geometry, isotopes_contradict_charge, singly_charged_contradicted

    charges = {int(z) for z in charges if z >= 1}
    if not charges:
        return charges
    env_sigma, offset = envelope_geometry(mass, compound_class)
    carrier = carrier_mass(polarity)

    def window(z: int) -> tuple[float, float]:
        mz = (mass + offset + z * carrier) / z
        return mz, max(0.5 * env_sigma / z, mz / max(resolution, 1.0))

    ref = None
    if frames is not None and coelution_r > 0:
        band = sorted(charges)
        ref = frames.traces([window(z)[0] for z in band], [window(z)[1] for z in band]).sum(0)
        if not shows_profile(ref):
            ref = None

    def present(z: int) -> bool | None:
        mz, half = window(z)
        if mz_range is not None and not (mz_range[0] <= mz <= mz_range[1]):
            return None
        lo = int(np.searchsorted(raw_mz, mz - half))
        hi = int(np.searchsorted(raw_mz, mz + half))
        core = float(raw_int[lo:hi].max()) if hi > lo else 0.0
        if core <= thr:
            return False
        r_here = float(instrument.resolving_power(mz)) if instrument is not None else resolution
        if isotopes_contradict_charge(mass, z, mz, raw_mz, raw_int, thr, polarity,
                                      compound_class, mz / max(r_here, 1.0), height=core):
            return False
        if (z == 1 and not singly_charged_ok
                and singly_charged_contradicted(mz, max(2.0 * env_sigma, 1.5), raw_mz, raw_int,
                                                thr, core)):
            return False
        if ref is not None:
            return correlation(ref, frames.traces([mz], [half])[0]) >= coelution_r
        return True

    out = set(charges)
    for direction in (-1, 1):
        z = (min(charges) - 1) if direction < 0 else (max(charges) + 1)
        gap = 0
        while 1 <= z <= z_cap:
            p = present(z)
            if p is None:
                break
            if p:
                out.add(z)
                gap = 0
            else:
                gap += 1
                if gap > max_gap:
                    break
            z += direction
    return out
