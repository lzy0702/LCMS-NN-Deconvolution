"""A peak-level test of the charge states listed with a species.

The fit gives an amount to every charge state at which signal lies in a species' window, and the
decoder's gate confirms a state by its envelope as a whole. Neither looks at single isotope
peaks, so a state can be listed whose window holds another compound's ions. This test reads the
species' own isotope peaks at its strongest listed charge state (the reference: the peaks of its
summed apex spectrum that lie on one comb of spacing 1/z) and asks of every other fitted state
whether the same neutral isotope masses show there: signal at the m/z they predict, with heights
like the reference's, on a trace that peaks with the species and follows the reference's trace.

Where no state of a species has resolved isotope peaks there are no single peaks to read. The
states' envelopes are compared instead (:func:`_check_envelopes`): each state's summed apex
spectrum is moved to the neutral-mass domain, where the envelopes of one species lie on each
other, brought to one peak width and smoothed to the envelope level; a state is the species' own
where its envelope has the reference state's profile, place and width and its trace peaks with
the species and follows the reference's. A state too weak for that is not tested. This reading
is coarser than the isotope peaks: on runs blurred to unresolved peaks, 13 % of the states it
passed were ones the isotope peaks reject.

Both readings set the reference state against the class's theoretical isotope pattern at the
species' mass and mark a reference that does not look like it; theory does not replace the
measured reference (a clean measured state fits the other states better than the class pattern).

A state near the level below which the instrument records nothing shows a few single-scan
points and no envelope whose heights could be compared. With ``targeted`` such a state, where it
fails the comparison, is counted instead (:mod:`lcmsdeconv.deconv.targeted`): the scans' recorded
points at the m/z the reference's isotope peaks predict, against control positions between
them. A state found so is confirmed, its record saying ``"by": "targeted search"`` with the
count. Only a sparse state is counted (under ``TARGETED_MAX_FILL`` of its slots holding a
point): one that is recorded throughout has heights to compare, and failed on them.

The comparison's two thresholds (``FOUND_MIN``, ``SHAPE_MIN``) do not move with the strength of
a state, although the chance that an isotope peak is missing grows as the signal falls towards
the level below which nothing is recorded. Each tested state therefore also carries a reading
that does (:func:`_evidence`, listed only: no verdict depends on it): the share of the strong
peaks a real state of this strength would show, how often a peak lies at decoy positions
between the predicted ones, and the log-likelihood ratio of the peaks seen and missing between
"a state of this strength" and "chance". Where the instrument thresholded the scans the reading
is made scan by scan, against each scan's own threshold (:meth:`_Scans.threshold`): that level
moves a hundredfold within a run, and measured so, on the elution flanks of known species in
four public Orbitrap runs, one curve describes how often a peak is stored (``STORED_HALF``,
``STORED_STEEP``).

The test changes which states tables list as the species' own (:meth:`Species.listed_charges`)
and marks a reference envelope that does not look like one species. It changes no amount, mass
or species. Where it cannot be made (centroided scans, no reference with three peaks on a comb,
a reference too weak) the states stay as the decoder's gate left them.

The thresholds were set by hand: the isotope peaks' on six public oligonucleotide runs against a
reading of six cases by eye (at decoy masses none of 4738 states passed), the envelopes' on 11
time-of-flight runs of oligonucleotides near 8 kDa (dev/next-version/charge_state_checks.md).
Their scaling with mass beyond that is by the width of the envelope and is not measured.
"""
from __future__ import annotations

import time
from typing import Any

import numpy as np

from ..chem.adducts import carrier_mass

#: spacing of the isotope peaks of a neutral species (Da)
ISO = 1.00335
#: the reference spectrum: the scans within this of the species' apex, summed (min)
SPECTRUM_HALF_MIN = 0.05
#: the trace of a tested state must peak within this of the species' apex, and be the highest
#: point within ``APEX_LOCAL_MIN`` of that peak (min)
APEX_WITHIN_MIN = 0.12
APEX_LOCAL_MIN = 0.2
#: the traces are compared over this either side of the apex (min)
TRACE_HALF_MIN = 0.3
#: reference peaks: local maxima at least this share of the tallest, within ``COMB_OFF`` of a
#: whole number of isotope spacings from the tallest; at least ``TEMPLATE_MIN_PEAKS`` of them
TEMPLATE_MIN_REL = 0.08
COMB_OFF = 0.15
TEMPLATE_MIN_PEAKS = 3
#: a tested state must show signal at this share of the reference peaks of relative height
#: ``STRONG_REL`` or more
STRONG_REL = 0.3
FOUND_MIN = 0.6
#: its heights at the predicted m/z must correlate with the reference's (Pearson, four peaks or
#: more; with three, the cosine)
SHAPE_MIN = 0.7
COSINE_MIN = 0.9
#: and its trace with the reference's
TRACE_R_MIN = 0.7
#: the strength-aware reading of a tested state (:func:`_evidence`; listed, no verdict): the
#: scatter of an isotope peak's height beyond the noise, as a share of the height (provisional,
#: not yet measured per instrument); the decoy combs, in isotope spacings from the predicted
#: peaks; the limits of the chance estimate, which a few dozen decoy positions cannot place
#: lower; and the chance of being seen from which a missing peak contradicts the state
EVIDENCE_REL_SD = 0.25
EVIDENCE_DECOYS = (0.25, 0.5, 0.75)
EVIDENCE_CHANCE = (0.02, 0.9)
EVIDENCE_SURE = 0.99
#: thresholded scans (the instrument stores a peak whose top passes its threshold, and nothing
#: between the peaks). The threshold of a scan near an m/z is read off the peaks it stores: this
#: percentile of the peak tops within ``THRESHOLD_REACH`` Th, of the whole scan where fewer than
#: ``THRESHOLD_TOPS`` are (within a scan it moves by half; from scan to scan a hundredfold, with
#: the injection time)
THRESHOLD_PCT = 5.0
THRESHOLD_REACH = 100.0
THRESHOLD_TOPS = 30
#: how often a scan stores a peak expected at ``x`` thresholds: ``1 / (1 + (STORED_HALF / x) **
#: STORED_STEEP)``. Measured on four public Orbitrap runs (the reference state of a known species
#: as the gauge of a weaker state's peaks, scan by scan along its elution): a half at 1.1 to 1.4
#: thresholds, 0.82 to 0.87 at 2 to 3, 0.96 to 1.00 at 3 to 5, every peak above 5
STORED_HALF = 1.1
STORED_STEEP = 2.5
#: a decoy position counts where a peak top stands at this share or more of the height the state
#: would show beside it (a flank of the state's own peaks has no top; a noise peak under a
#: strong state is no chance of its peaks)
EVIDENCE_DECOY_REL = 0.5
#: how far above the least-squares scale the scale of a state in thresholded scans is looked for
SCALE_REACH = 30.0
#: a scan's m/z axis has gaps where this share of its steps is more than ``GAP_STEPS`` times the
#: steps around it: the islands a reader leaves of a thresholded profile whose zeros it drops
GAP_STEPS = 2.5
GAP_SHARE = 0.02
#: a second top of the reference envelope counts where it stands this far (relative height)
#: above the dip before it
TOP_STEP = 0.15
#: below this share of the reference window's peak height on the comb, the envelope is marked
PURITY_MIN = 0.7
#: isotope peaks count as resolved where their spacing is this many peak widths (FWHM) or more:
#: baseline-resolved, so that each top is one isotope peak (at two widths a 7 kDa species on a
#: time-of-flight instrument of 15 000 was tested and its real states failed)
RESOLVED_FWHM = 4.0
#: how many of the listed states are tried as the reference, strongest first
REFERENCE_TRIES = 3
#: below this correlation of the reference peaks' heights with the class's theoretical pattern
#: (the isotope index of the tallest peak fitted within ``THEORY_LAGS``) the envelope is marked
THEORY_MIN = 0.8
THEORY_LAGS = 2

# --- the envelopes, where isotope peaks are not resolved
#: smoothing of a state's profile in the neutral-mass domain (Gaussian sd, Da): isotope peaks a
#: dalton apart and half resolved leave a ripple whose tops jump by whole daltons
ENV_SMOOTH_SD = 0.6
#: the envelopes are compared within this many sd of the smoothed envelope either side of the
#: mass (isotope distribution, instrument peak and smoothing together; 8 Da at 8 kDa), not less
#: than ``ENV_CORE_MIN`` Da
ENV_CORE_SD = 2.75
ENV_CORE_MIN = 4.0
#: a state's smoothed profile must correlate with the reference state's
ENV_PROFILE_MIN = 0.9
#: its centroid (the part above ``ENV_BODY`` of the top) must lie within ``ENV_CENTROID_SD`` sd
#: of the envelope, not less than ``ENV_CENTROID_MIN`` Da, of the reference's (1 Da at 8 kDa)
ENV_BODY = 0.2
ENV_CENTROID_SD = 1.0 / 3.0
ENV_CENTROID_MIN = 1.0
#: and its width within this factor of the reference's (an ion of another charge z' read at z
#: has its width scaled by z/z')
ENV_WIDTH_MAX = 1.5
#: the traces are those of a window this many sd either side of the mass, not less than
#: ``ENV_TRACE_MIN`` Da (2.5 Da at 8 kDa)
ENV_TRACE_SD = 0.85
ENV_TRACE_MIN = 2.5
#: a state is too weak to compare where the noise of a point at its top is more than 1 / this
#: of the top: under 500 counts of the summed scans on a counting detector, under this many
#: sd of a point of the summed scans where the scans have a noise floor
ENV_TOP_SNR = 22.4
#: sd of the isotope distribution (Da) as a share of the square root of the mass, where the
#: class has no pattern
ENV_ISO_SD = 0.03
#: the flag of a species whose reference envelope has several tops or peaks off the comb, or
#: does not look like the theoretical one
ATYPICAL_FLAG = "atypical_envelope"
#: the flag of a species of which no second charge state is confirmed
#: (:func:`flag_no_second_charge_state`)
NO_SECOND_FLAG = "no_second_charge_state"
#: where the test could not be made for these reasons the decoder's listing counts instead
GATE_COUNTS = ("centroided scans", "no scans of its polarity", "outside the scan range")
#: the class whose species are not flagged for it
NO_SECOND_EXEMPT = ("small_molecule",)

REFERENCE, CONFIRMED, NOT_CONFIRMED, UNTESTED = "reference", "confirmed", "not confirmed", "untested"
#: a state is counted by the targeted search only where fewer of its slots than this hold a point
TARGETED_MAX_FILL = 0.5
#: the two readings (a record's ``method``)
ISOTOPE_PEAKS, ENVELOPES = "isotope peaks", "envelopes"


def _half_window(mass: float) -> float:
    """Half width (Da, neutral) of the window the reference peaks are read in."""
    return 3.0 + 0.5 * min(1.0, mass / 5000.0)


def _gapped(mz: np.ndarray) -> bool:
    """Whether a scan's m/z axis has gaps (``GAP_STEPS``, ``GAP_SHARE``)."""
    d = np.diff(np.asarray(mz, dtype=float))
    if d.size < 50:
        return False
    from scipy.ndimage import median_filter

    return float(np.mean(d > GAP_STEPS * median_filter(d, size=9, mode="nearest"))) > GAP_SHARE


def _stored(x: np.ndarray) -> np.ndarray:
    """How often a thresholded scan stores a peak expected at ``x`` thresholds."""
    r = (np.maximum(np.asarray(x, dtype=float), 0.0) / STORED_HALF) ** STORED_STEEP
    return r / (1.0 + r)


def _stored_scale(o: np.ndarray, heights: np.ndarray, shares: np.ndarray, limits: np.ndarray,
                  start: float) -> float:
    """The scale of a state in thresholded scans. A scan stores a peak or leaves it out whole,
    so near the threshold the summed height of a peak holds only the scans that stored it and
    a least-squares scale (``start``) reads low. Taken instead: the scale, from ``start`` up to
    ``SCALE_REACH`` times it, at which the summed heights expected (each scan counted with the
    chance that it stores the peak) fit those seen best."""
    if not start > 0:
        return 0.0
    grid = start * np.geomspace(1.0, SCALE_REACH, 80)
    x = grid[:, None, None] * shares[None, :, None] * heights[None, None, :]
    e = (_stored(x / limits[None, :, None]) * x).sum(axis=1)
    return float(grid[int(np.argmin(((e - o[None, :]) ** 2).sum(axis=1)))])


def _maxima(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if x.size < 3:
        return np.zeros(0), np.zeros(0)
    pk = np.flatnonzero((y[1:-1] > y[:-2]) & (y[1:-1] >= y[2:])) + 1
    return x[pk], y[pk]


def envelope_tops(heights) -> int:
    """The number of tops of an envelope given as peak heights relative to the tallest, in mass
    order: a top counts where the heights fall ``TOP_STEP`` or more after rising as much. One
    species has one (a pattern of chlorine or bromine has more)."""
    tops = 0
    lowest = cur = 0.0
    for v in [float(h) for h in heights] + [0.0]:
        if v > cur:
            cur = v
        elif cur - v >= TOP_STEP and cur - lowest >= TOP_STEP:
            tops += 1
            lowest = cur = v
        if v < lowest:
            lowest = cur = v
    return tops


class _Scans:
    """The MS1 scans of one polarity, as the test reads them."""

    def __init__(self, run, polarity: int):
        self.run = run
        self.frames = [f for f in run.frames(polarity) if f.ms_level == 1 and f.mz.size]
        self.t = np.array([f.rt for f in self.frames], dtype=float)
        self.profile = bool(self.frames) and all(f.is_profile is True for f in self.frames)
        if self.frames:
            # the widest extent any scan shows: a thresholded scan starts at its first ion, not
            # at the start of the scan range
            self.mz_min = float(min(f.mz[0] for f in self.frames))
            self.mz_max = float(max(f.mz[-1] for f in self.frames))
        else:
            self.mz_min = self.mz_max = 0.0
        # a thresholded scan is zero between its peaks; a full profile has a noise floor, read
        # on one scan (0 where the scans are thresholded)
        self.sigma = 0.0
        if self.frames:
            from ..chem.instrument import estimate_noise_sigma

            mid = self.frames[len(self.frames) // 2].intensity
            if np.mean(mid > 0) > 0.9:
                self.sigma = estimate_noise_sigma(mid)
        # a counting detector writes whole counts, down to single ions
        self.counts = False
        if self.frames:
            pos = mid[mid > 0]
            self.counts = bool(pos.size and pos.min() <= 3.0 and np.all(pos == np.round(pos)))
        # thresholded scans hold islands of points: zeros between them (no noise floor, above),
        # or gaps in the m/z axis where the reader dropped the zeros. Counts are read otherwise
        self.thresholded = bool(self.frames) and not self.counts and (
            self.sigma == 0.0 or _gapped(self.frames[len(self.frames) // 2].mz))
        self._thresholds: dict[tuple[int, int], float | None] = {}

    def threshold(self, i: int, mz: float) -> float | None:
        """The level under which scan ``i`` stores no peak near ``mz``: the ``THRESHOLD_PCT``-th
        percentile of the peak tops it stores within ``THRESHOLD_REACH`` of ``mz`` (of the whole
        scan where fewer than ``THRESHOLD_TOPS`` lie there). None where the scans are not
        thresholded or the scan stores too few peaks to tell."""
        if not self.thresholded:
            return None
        key = (int(i), int(mz // THRESHOLD_REACH))
        if key not in self._thresholds:
            f = self.frames[i]
            c = (key[1] + 0.5) * THRESHOLD_REACH
            a, b = np.searchsorted(f.mz, [c - THRESHOLD_REACH, c + THRESHOLD_REACH])
            tops = _maxima(f.mz[a:b], f.intensity[a:b])[1]
            if tops.size < THRESHOLD_TOPS:
                tops = _maxima(f.mz, f.intensity)[1]
            self._thresholds[key] = (float(np.percentile(tops, THRESHOLD_PCT))
                                     if tops.size >= THRESHOLD_TOPS else None)
        return self._thresholds[key]

    def around(self, rt: float) -> np.ndarray:
        """The scans within ``SPECTRUM_HALF_MIN`` of ``rt`` (the nearest one where none is)."""
        idx = np.flatnonzero(np.abs(self.t - rt) <= SPECTRUM_HALF_MIN)
        return idx if idx.size else np.array([int(np.argmin(np.abs(self.t - rt)))])

    def window(self, idx: np.ndarray, lo: float, hi: float) -> tuple[np.ndarray, np.ndarray]:
        """The scans ``idx`` summed between the m/z ``lo`` and ``hi``: m/z and intensity. Only
        the window is summed: a full-profile scan holds some 10^5 points."""
        s = self.run.sum_frames([self.frames[i].sliced(lo, hi) for i in idx])
        x = np.asarray(s.mz, dtype=float)
        y = np.asarray(s.intensity, dtype=float)
        if x.size > 1 and np.any(np.diff(x) < 0):
            o = np.argsort(x, kind="stable")
            x, y = x[o], y[o]
        return x, y

    def comb_trace(self, p: np.ndarray, rt: float, tol: float) -> tuple[np.ndarray, np.ndarray]:
        """Per scan within reach of ``rt``, the summed heights at the m/z ``p`` (each the tallest
        point within ``tol``, relative)."""
        idx = np.flatnonzero(np.abs(self.t - rt) <= TRACE_HALF_MIN + APEX_LOCAL_MIN)
        y = np.zeros(idx.size)
        lo, hi = p * (1.0 - tol), p * (1.0 + tol)
        for k, i in enumerate(idx):
            f = self.frames[i]
            a = np.searchsorted(f.mz, lo)
            b = np.searchsorted(f.mz, hi)
            for u, v in zip(a, b):
                if v > u:
                    y[k] += float(f.intensity[u:v].max())
        return self.t[idx], y


    def window_trace(self, lo: float, hi: float, rt: float) -> tuple[np.ndarray, np.ndarray]:
        """Per scan within reach of ``rt``, the summed intensity between the m/z ``lo`` and
        ``hi``."""
        idx = np.flatnonzero(np.abs(self.t - rt) <= TRACE_HALF_MIN + APEX_LOCAL_MIN)
        y = np.zeros(idx.size)
        for k, i in enumerate(idx):
            f = self.frames[i]
            a, b = np.searchsorted(f.mz, [lo, hi])
            if b > a:
                y[k] = float(f.intensity[a:b].sum(dtype=np.float64))
        return self.t[idx], y

    def too_weak(self, height: float, n_scans: int) -> bool:
        """Whether a top of ``height`` in ``n_scans`` summed scans is too noisy to compare
        envelopes (``ENV_TOP_SNR``). Thresholded scans that are no counts have no measure of
        their noise: nothing is too weak there."""
        if self.counts:
            return height < ENV_TOP_SNR ** 2
        if self.sigma > 0:
            return height < ENV_TOP_SNR * self.sigma * float(np.sqrt(n_scans))
        return False


def _heights(x: np.ndarray, y: np.ndarray, p: np.ndarray, tol: float) -> np.ndarray:
    out = np.zeros(p.size)
    a = np.searchsorted(x, p * (1.0 - tol))
    b = np.searchsorted(x, p * (1.0 + tol))
    for i, (u, v) in enumerate(zip(a, b)):
        if v > u:
            out[i] = y[u:v].max()
    return out


def _template(x, y, mass: float, z: int, carrier: float):
    """The species' isotope peaks at charge ``z``: neutral masses, relative heights, the share
    of the window's peak height on the comb and the envelope's tops; None with fewer than
    ``TEMPLATE_MIN_PEAKS`` on one comb."""
    c = mass / z + carrier
    w = _half_window(mass) / z
    a, b = np.searchsorted(x, [c - w, c + w])
    px, py = _maxima(x[a:b], y[a:b])
    if px.size < TEMPLATE_MIN_PEAKS:
        return None
    keep = py >= TEMPLATE_MIN_REL * py.max()
    px, py = px[keep], py[keep]
    k = (px - px[int(np.argmax(py))]) * z / ISO
    on = np.abs(k - np.round(k)) <= COMB_OFF
    purity = float(py[on].sum() / py.sum())
    px, py = px[on], py[on]
    if px.size < TEMPLATE_MIN_PEAKS:
        return None
    h = py / py.max()
    return (px - carrier) * z, h, purity, envelope_tops(h)


def _trace_verdict(t, tr, y_ref, rt: float) -> tuple[float, bool]:
    """A state's trace against the reference state's: their correlation within
    ``TRACE_HALF_MIN`` of the apex, and whether the trace peaks with the species."""
    m = np.abs(t - rt) <= TRACE_HALF_MIN
    r = 0.0
    if m.sum() >= 3 and tr[m].std() > 0 and y_ref[m].std() > 0:
        r = float(np.corrcoef(tr[m], y_ref[m])[0, 1])
    near_apex = np.abs(t - rt) <= APEX_WITHIN_MIN
    apex = False
    if near_apex.any():
        ia = int(np.argmax(np.where(near_apex, tr, -1.0)))
        apex = bool(tr[ia] > 0 and tr[ia] >= 0.999 * tr[np.abs(t - t[ia]) <= APEX_LOCAL_MIN].max())
    return r, apex


def _class_pattern(species, mass: float):
    """The theoretical isotope pattern of the species' class at ``mass``; None where the class
    has none."""
    cls = getattr(species, "compound_class", None)
    if not cls:
        return None
    try:
        from ..chem.classes import class_isotope_pattern

        return class_isotope_pattern(mass, cls)
    except (KeyError, ValueError):
        return None


def _theory_heights(pattern, masses: np.ndarray, heights: np.ndarray) -> float | None:
    """Correlation of the reference peaks' heights with the theoretical pattern's, over the
    theoretical peaks of ``TEMPLATE_MIN_REL`` or more (a reference peak that is missing counts
    as zero). The reported mass does not fix which isotope the tallest peak is: the index is
    fitted within ``THEORY_LAGS``."""
    if pattern is None:
        return None
    a = np.asarray(pattern.abundances, dtype=float)
    a = a / a.max()
    keep = a >= TEMPLATE_MIN_REL
    if keep.sum() < 3:
        return None
    top = int(np.argmax(a))
    n = np.round((masses - masses[int(np.argmax(heights))]) / ISO).astype(int)
    best = None
    for lag in range(-THEORY_LAGS, THEORY_LAGS + 1):
        meas = np.zeros(a.size)
        j = top + lag + n
        ok = (j >= 0) & (j < a.size)
        meas[j[ok]] = heights[ok]
        if meas[keep].std() > 0:
            v = float(np.corrcoef(meas[keep], a[keep])[0, 1])
            best = v if best is None else max(best, v)
    return best


def _evidence(x, y, floor: float, p: np.ndarray, o: np.ndarray, heights: np.ndarray, z: int,
              tol: float, per_scan: tuple[np.ndarray, np.ndarray] | None = None) -> dict[str, Any]:
    """The peaks seen and missing at the predicted m/z, read by the state's strength.

    The state's scale is fitted to the heights at the predicted positions (least squares, a
    missing peak counting as zero; in thresholded scans :func:`_stored_scale`); an isotope peak
    of relative height ``h`` is then expected at ``scale * h``.

    Thresholded scans (``per_scan``: each summed scan's share of the species, read on the
    reference state, and its threshold near the state's m/z): a scan stores the peak with the
    chance :func:`_stored` gives its expected height in that scan over the scan's threshold,
    and the peak is seen in the summed scans where any scan stores it. A decoy position between
    the predicted peaks counts where a peak top stands there at ``EVIDENCE_DECOY_REL`` or more
    of the height expected beside it.

    Scans with a noise floor (``floor``, three noise sigmas of the summed scans): the peak is
    seen (a point above the floor) with the probability that a normal reading around its
    expected height, with the noise and ``EVIDENCE_REL_SD`` of the height as its scatter, lies
    above the floor; a decoy position counts where a point above the floor lies. This form is
    provisional: no run with such scans has been measured.

    ``reading``: which of the two. ``strength``: the tallest expected peak over the threshold of
    the scan that shows it best (over the floor). ``expected_found``: the share of the strong
    peaks a state of this strength would show, to set against ``found``. ``chance``: the share
    of decoy positions that count. ``evidence``: the natural log of the likelihood ratio of the
    pattern seen, "a state of this strength" against "chance", summed over the peaks; a peak
    seen where chance is rare adds much, a missing peak takes away the more the surer it would
    have been seen. ``sure_missing``: the missing peaks whose chance of being seen was
    ``EVIDENCE_SURE`` or more. Empty where the scans give neither thresholds nor a floor."""
    if not heights.size:
        return {}
    scale = float((o * heights).sum() / (heights * heights).sum())
    expected = scale * heights
    hits = trials = 0
    if per_scan is not None:
        shares, limits = per_scan
        scale = _stored_scale(o, heights, shares, limits, scale)
        expected = scale * heights
        missed = np.ones(heights.size)
        for share, limit in zip(shares, limits):
            missed *= 1.0 - _stored(share * expected / limit)
        p_seen = 1.0 - missed
        seen = o > 0
        strength = scale * float(np.max(shares / limits))
        tx, ty = _maxima(x, y)
        for shift in EVIDENCE_DECOYS:
            d = _heights(tx, ty, p + shift * ISO / z, tol)
            hits += int(((d > 0) & (d >= EVIDENCE_DECOY_REL * expected)).sum())
            trials += int(d.size)
        reading = "scan thresholds"
    elif floor > 0:
        from scipy.special import ndtr

        sd = np.sqrt((floor / 3.0) ** 2 + (EVIDENCE_REL_SD * expected) ** 2)
        p_seen = ndtr((expected - floor) / sd)
        seen = o > floor
        strength = scale / floor
        for shift in EVIDENCE_DECOYS:
            d = _heights(x, y, p + shift * ISO / z, tol)
            hits += int((d > floor).sum())
            trials += int(d.size)
        reading = "noise floor"
    else:
        return {}
    chance = min(max((hits + 0.5) / (trials + 1.0), EVIDENCE_CHANCE[0]), EVIDENCE_CHANCE[1])
    ps = np.clip(p_seen, 1e-4, 1.0 - 1e-4)
    llr = float(np.where(seen, np.log(ps / chance), np.log((1.0 - ps) / (1.0 - chance))).sum())
    strong = heights >= STRONG_REL
    return {"reading": reading, "strength": round(strength, 2),
            "expected_found": round(float(p_seen[strong].mean()), 3),
            "chance": round(float(chance), 3), "evidence": round(llr, 2),
            "sure_missing": int((~seen & (p_seen >= EVIDENCE_SURE)).sum())}


def _test_state(scans: _Scans, x, y, floor, masses, heights, z: int, carrier: float, rt: float,
                t_ref, y_ref, tol: float, per_scan=None) -> dict[str, Any]:
    p = masses / z + carrier
    o = _heights(x, y, p, tol)
    strong = heights >= STRONG_REL
    found = float(np.mean(o[strong] > floor))
    pearson = cosine = None
    if o.any():
        cosine = float((o * heights).sum() / (np.linalg.norm(o) * np.linalg.norm(heights)))
        if o.size >= 4 and o.std() > 0 and heights.std() > 0:
            pearson = float(np.corrcoef(o, heights)[0, 1])
    # how much of the peak height around the predicted positions lies on them
    a, b = np.searchsorted(x, [p.min() - 0.3 / z, p.max() + 0.3 / z])
    px, py = _maxima(x[a:b], y[a:b])
    purity = 0.0
    if px.size and py.sum() > 0:
        d = np.min(np.abs(px[:, None] - p[None, :]) / p[None, :], axis=1)
        purity = float(py[d <= tol].sum() / py.sum())
    t, tr = scans.comb_trace(p, rt, tol)
    r, apex = _trace_verdict(t, tr, y_ref, rt)
    shape_ok = (pearson >= SHAPE_MIN) if pearson is not None else (
        cosine is not None and cosine >= COSINE_MIN)
    if not o.any():
        reason = "no signal at the m/z its isotope peaks predict"
    elif found < FOUND_MIN:
        reason = "signal at fewer than 60 % of the strong isotope peaks"
    elif not shape_ok:
        reason = "peak heights unlike the reference state's"
    elif not apex:
        reason = "its trace does not peak with the species"
    elif r < TRACE_R_MIN:
        reason = "its trace does not follow the reference state's"
    else:
        reason = ""
    return {"status": NOT_CONFIRMED if reason else CONFIRMED, "reason": reason,
            "found": round(found, 3),
            "shape": None if (pearson if pearson is not None else cosine) is None
            else round(pearson if pearson is not None else cosine, 3),
            "shape_by": "pearson" if pearson is not None else "cosine",
            "purity": round(purity, 3), "trace_r": round(r, 3), "apex": apex,
            **_evidence(x, y, floor, p, o, heights, z, tol, per_scan)}


def _untested(species, reason: str) -> dict[str, Any]:
    return {"status": UNTESTED, "reason": reason, "reference_charge": None, "states": {}}


def _targeted(scans: _Scans, instrument, masses, heights, ref: int, z: int, carrier: float,
              rt: float) -> dict | None:
    """The targeted search's count for state ``z`` (:func:`lcmsdeconv.deconv.targeted.
    state_evidence`) over the scans around the apex, from the reference state's strong isotope
    peaks; None where it cannot be made or the state is not a sparse one."""
    if instrument is None:
        return None
    from ..deconv.coelution import FrameStack
    from ..deconv.targeted import reference_trace, state_evidence

    idx = np.flatnonzero(np.abs(scans.t - rt) <= TRACE_HALF_MIN + APEX_LOCAL_MIN)
    if idx.size < 4:
        return None
    stack = FrameStack([scans.frames[i] for i in idx])
    neutral = np.asarray(masses, dtype=float)[np.asarray(heights) >= STRONG_REL]
    rec = state_evidence(stack, neutral, z, carrier, instrument.fwhm,
                         reference_trace(stack, neutral, ref, carrier, instrument.fwhm))
    if rec is None or rec["hits"] >= TARGETED_MAX_FILL * rec["slots"]:
        return None
    return rec


def check_species(species, scans: _Scans, instrument, tolerance_ppm: float = 10.0,
                  targeted: bool = False) -> dict:
    """The test's record for one species (see the module text):

    ``{"status": "tested" | "untested", "reason", "reference_charge", "template_peaks",
    "envelope_tops", "template_purity", "atypical_envelope", "tolerance_ppm", "states"}``,
    ``states`` mapping each fitted charge state to ``{"status": "reference" | "confirmed" |
    "not confirmed" | "untested", "reason", "found", "shape", "shape_by", "purity", "trace_r",
    "apex", "reading", "strength", "expected_found", "chance", "evidence", "sure_missing"}`` (the
    measures only for a tested state; the last six are :func:`_evidence`'s, listed only)."""
    fitted = sorted(int(z) for z, v in species.charges.items() if v > 0)
    if len(fitted) < 2:
        return _untested(species, "one charge state")
    if not scans.frames:
        return _untested(species, "no scans of its polarity")
    if not scans.profile:
        return _untested(species, "centroided scans")
    carrier = carrier_mass(species.polarity)
    mass = float(species.mass_average if species.mass_average is not None else species.mass)
    rt = float(species.rt_apex)
    tol = float(tolerance_ppm) * 1e-6
    idx = scans.around(rt)
    # the level below which a point of the summed scans is no signal
    floor = 3.0 * scans.sigma * float(np.sqrt(idx.size))

    def centre(z: int) -> tuple[float, float]:
        return mass / z + carrier, _half_window(mass) / z

    def resolved(z: int) -> bool:
        return instrument is None or ISO / z >= RESOLVED_FWHM * float(instrument.fwhm(centre(z)[0]))

    def in_range(z: int) -> bool:
        c, w = centre(z)
        return scans.mz_min + w <= c <= scans.mz_max - w

    spectra: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def spectrum(z: int) -> tuple[np.ndarray, np.ndarray]:
        """The summed scans around the species' window at charge ``z``."""
        if z not in spectra:
            c, w = centre(z)
            pad = w + 0.35 / z + 2.0 * tol * c
            spectra[z] = scans.window(idx, c - pad, c + pad)
        return spectra[z]

    gate = species.confirmed_charges
    cands = [z for z in fitted if (gate is None or z in gate) and in_range(z)] or [
        z for z in fitted if in_range(z)]
    cands = [z for z in cands if resolved(z)]
    if not cands:
        return _check_envelopes(species, scans, instrument, mass, rt, carrier, idx, fitted)

    def height(z: int) -> float:
        c, w = centre(z)
        x, y = spectrum(z)
        a, b = np.searchsorted(x, [c - w, c + w])
        return float(y[a:b].max()) if b > a else 0.0

    ref = tpl = None
    for z in sorted(cands, key=height, reverse=True)[:REFERENCE_TRIES]:
        tpl = _template(*spectrum(z), mass, z, carrier)
        if tpl is not None:
            ref = z
            break
    if ref is None:
        return _untested(species, "no reference state with three isotope peaks on one comb")
    masses, heights, purity, tops = tpl
    theory = _theory_heights(_class_pattern(species, mass), masses, heights)
    t_ref, y_ref = scans.comb_trace(masses / ref + carrier, rt, tol)
    # each summed scan's share of the species, read on the reference state's peaks
    shares = np.zeros(idx.size)
    if scans.thresholded:
        for k, i in enumerate(idx):
            f = scans.frames[i]
            shares[k] = float(_heights(f.mz, f.intensity, masses / ref + carrier, tol).sum())
    if shares.sum() > 0:
        shares /= shares.sum()

    def per_scan(z: int):
        """The summed scans' shares and their thresholds near the state; None without them."""
        if not shares.any():
            return None
        limits = [scans.threshold(int(i), centre(z)[0]) for i in idx]
        if any(v is None or not v > 0 for v in limits):
            return None
        return shares, np.array(limits, dtype=float)

    states: dict[int, dict] = {ref: {"status": REFERENCE, "reason": ""}}
    for z in fitted:
        if z == ref:
            continue
        p = masses / z + carrier
        if p.min() < scans.mz_min or p.max() > scans.mz_max:
            states[z] = {"status": UNTESTED, "reason": "outside the scan range"}
        elif not resolved(z):
            states[z] = {"status": UNTESTED, "reason": "isotope peaks not resolved"}
        else:
            states[z] = _test_state(scans, *spectrum(z), floor, masses, heights, z, carrier, rt,
                                    t_ref, y_ref, tol, per_scan(z))
            if targeted and states[z]["status"] == NOT_CONFIRMED:
                count = _targeted(scans, instrument, masses, heights, ref, z, carrier, rt)
                if count is not None and count["found"]:
                    states[z].update(status=CONFIRMED, reason="", by="targeted search",
                                     targeted=count)
    return {"status": "tested", "method": ISOTOPE_PEAKS, "reason": "",
            "reference_charge": int(ref),
            "template_peaks": int(masses.size), "envelope_tops": int(tops),
            "template_purity": round(purity, 3),
            "reference_theory": None if theory is None else round(theory, 3),
            "atypical_envelope": bool(tops >= 2 or purity < PURITY_MIN
                                      or (theory is not None and theory < THEORY_MIN)),
            "tolerance_ppm": float(tolerance_ppm), "states": states}


def _gauss(sd: float, step: float) -> np.ndarray:
    n = int(4.0 * sd / step) + 1
    k = np.exp(-0.5 * (np.arange(-n, n + 1) * step / sd) ** 2)
    return k / k.sum()


def _body(grid: np.ndarray, gs: np.ndarray, core: np.ndarray):
    """Centroid (Da from the mass) and width (2.355 sd) of a smoothed profile's body: the run
    around its top within the core that stays above ``ENV_BODY`` of the top."""
    y = np.where(core, gs, 0.0)
    h = float(y.max())
    if h <= 0:
        return None, None
    a = b = int(np.argmax(y))
    while a > 0 and y[a - 1] > ENV_BODY * h:
        a -= 1
    while b < y.size - 1 and y[b + 1] > ENV_BODY * h:
        b += 1
    x, w = grid[a:b + 1], y[a:b + 1]
    c = float((x * w).sum() / w.sum())
    return c, float(2.355 * np.sqrt(max((w * (x - c) ** 2).sum() / w.sum(), 0.0)))


def _like(gs, cen, wid, ref_gs, ref_cen, ref_wid, core, centroid_max: float):
    """A smoothed profile against a reference one: correlation over the core, centroid
    difference (Da), width ratio, and whether the three are within the limits."""
    a, b = gs[core], ref_gs[core]
    r = float(np.corrcoef(a, b)[0, 1]) if a.std() > 0 and b.std() > 0 else 0.0
    d = cen - ref_cen
    w = wid / ref_wid if ref_wid else 0.0
    ok = (r >= ENV_PROFILE_MIN and abs(d) <= centroid_max
          and 1.0 / ENV_WIDTH_MAX <= w <= ENV_WIDTH_MAX)
    return r, d, w, ok


def _check_envelopes(species, scans: _Scans, instrument, mass: float, rt: float, carrier: float,
                     idx: np.ndarray, fitted: list[int]) -> dict:
    """The record of a species none of whose states has resolved isotope peaks: its states'
    envelopes compared in the neutral-mass domain (see the module text). As
    :func:`check_species` returns it, with ``method`` "envelopes" and per tested state
    ``profile``, ``centroid`` (Da), ``width`` (ratio), ``trace_r``, ``apex`` and ``height``;
    ``reference_theory`` holds the reference state's three measures against the theoretical
    envelope and ``agrees``."""
    def peak_width(z: int) -> float:
        """Width (FWHM, Da neutral) of the instrument's peak at charge ``z``."""
        return 0.0 if instrument is None else float(instrument.fwhm(mass / z + carrier)) * z

    pattern = _class_pattern(species, mass)
    width = max(peak_width(z) for z in fitted)
    if pattern is not None:
        ab = np.asarray(pattern.abundances, dtype=float)
        off = np.asarray(pattern.masses, dtype=float) - pattern.average_mass
        sd_iso = float(np.sqrt((ab * off ** 2).sum() / ab.sum()))
    else:
        sd_iso = ENV_ISO_SD * float(np.sqrt(mass))
    sd = float(np.sqrt(sd_iso ** 2 + (width / 2.355) ** 2 + ENV_SMOOTH_SD ** 2))
    half = max(ENV_CORE_MIN, ENV_CORE_SD * sd)
    reach = half + 4.0 * ENV_SMOOTH_SD + 1.0
    step = max(0.05, sd / 50.0)
    grid = np.arange(-reach, reach + step / 2, step)
    core = np.abs(grid) <= half
    smooth = _gauss(ENV_SMOOTH_SD, step)
    centroid_max = max(ENV_CENTROID_MIN, ENV_CENTROID_SD * sd)
    trace_half = max(ENV_TRACE_MIN, ENV_TRACE_SD * sd)

    def in_range(z: int) -> bool:
        c = mass / z + carrier
        return scans.mz_min + reach / z <= c <= scans.mz_max - reach / z

    profiles: dict[int, np.ndarray] = {}

    def profile(z: int) -> np.ndarray:
        """The summed scans around the species at charge ``z``, on the mass grid, at the
        widest peak width any of its states has."""
        if z in profiles:
            return profiles[z]
        c = mass / z + carrier
        x, y = scans.window(idx, c - (reach + 1.0) / z, c + (reach + 1.0) / z)
        g = np.zeros(grid.size)
        if x.size >= 2:
            xm = (x - carrier) * z - mass
            g = np.interp(grid, xm, y, left=0.0, right=0.0)
            # a zero-suppressed profile has no points where it has no signal
            near = np.clip(np.searchsorted(xm, grid), 1, xm.size - 1)
            gap = np.minimum(np.abs(grid - xm[near - 1]), np.abs(grid - xm[near]))
            g[gap > 3.0 * max(float(np.median(np.diff(xm))), step)] = 0.0
            blur = np.sqrt(max(width ** 2 - peak_width(z) ** 2, 0.0)) / 2.355
            if blur > step / 2:
                g = np.convolve(g, _gauss(blur, step), mode="same")
        profiles[z] = g
        return g

    def top(z: int) -> float:
        return float(profile(z)[core].max())

    def trace(z: int):
        c = mass / z + carrier
        return scans.window_trace(c - trace_half / z, c + trace_half / z, rt)

    gate = species.confirmed_charges
    reach_z = [z for z in fitted if in_range(z)]
    cands = [z for z in reach_z if gate is None or z in gate] or reach_z
    if not cands:
        return _untested(species, "outside the scan range")
    ref = max(cands, key=top)
    h_ref = top(ref)
    gs_ref = np.convolve(profile(ref), smooth, mode="same")
    cen_ref, wid_ref = _body(grid, gs_ref, core)
    if cen_ref is None or scans.too_weak(h_ref, idx.size):
        return _untested(species, "the strongest state is too weak to compare envelopes")
    t_ref, y_ref = trace(ref)

    theory = None
    if pattern is not None:
        g = np.zeros(grid.size)
        peak_sd = max(width / 2.355, step)
        for d, a in zip(off, ab):
            g += a * np.exp(-0.5 * ((grid - d) / peak_sd) ** 2)
        gs = np.convolve(g, smooth, mode="same")
        cen, wid = _body(grid, gs, core)
        r, d, w, ok = _like(gs_ref, cen_ref, wid_ref, gs, cen, wid, core, centroid_max)
        theory = {"profile": round(r, 3), "centroid": round(d, 3), "width": round(w, 3),
                  "agrees": bool(ok)}

    states: dict[int, dict] = {ref: {"status": REFERENCE, "reason": "",
                                     "height": round(h_ref, 1)}}
    for z in fitted:
        if z == ref:
            continue
        if not in_range(z):
            states[z] = {"status": UNTESTED, "reason": "outside the scan range"}
            continue
        h = top(z)
        gs = np.convolve(profile(z), smooth, mode="same")
        cen, wid = _body(grid, gs, core)
        if h <= 0 or cen is None:
            states[z] = {"status": NOT_CONFIRMED, "reason": "no signal in its window",
                         "height": 0.0}
            continue
        if scans.too_weak(h, idx.size):
            states[z] = {"status": UNTESTED, "reason": "signal too weak to compare envelopes",
                         "height": round(h, 1)}
            continue
        r, d, w, ok = _like(gs, cen, wid, gs_ref, cen_ref, wid_ref, core, centroid_max)
        t, tr = trace(z)
        tr_r, apex = _trace_verdict(t, tr, y_ref, rt)
        if r < ENV_PROFILE_MIN:
            reason = "envelope unlike the reference state's"
        elif abs(d) > centroid_max:
            reason = "envelope not where the reference state's is"
        elif not ok:
            reason = "envelope narrower or wider than the reference state's"
        elif not apex:
            reason = "its trace does not peak with the species"
        elif tr_r < TRACE_R_MIN:
            reason = "its trace does not follow the reference state's"
        else:
            reason = ""
        states[z] = {"status": NOT_CONFIRMED if reason else CONFIRMED, "reason": reason,
                     "profile": round(r, 3), "centroid": round(d, 3), "width": round(w, 3),
                     "trace_r": round(tr_r, 3), "apex": apex, "height": round(h, 1)}
    return {"status": "tested", "method": ENVELOPES, "reason": "", "reference_charge": int(ref),
            "reference_theory": theory,
            "atypical_envelope": bool(theory is not None and not theory["agrees"]),
            "states": states}


def check_charge_states(species_list, run, instrument, tolerance_ppm: float = 10.0,
                        targeted: bool = False) -> dict:
    """Run the test on every species of ``species_list`` against the scans of ``run`` (the
    analysis window's), set each one's ``charge_check`` record and the ``ATYPICAL_FLAG`` flag,
    and return the run's counts: ``{"tested", "tested_by_envelopes", "untested",
    "states_confirmed", "states_not_confirmed", "states_untested", "atypical_envelopes",
    "tolerance_ppm", "seconds"}`` (``tested`` counts both readings), with ``targeted`` also
    ``"states_by_targeted_search"``. Amounts, masses and species are not touched."""
    t0 = time.perf_counter()
    scans: dict[int, _Scans] = {}
    out = {"tested": 0, "tested_by_envelopes": 0, "untested": 0, "states_confirmed": 0,
           "states_not_confirmed": 0, "states_untested": 0, "atypical_envelopes": 0,
           "tolerance_ppm": float(tolerance_ppm)}
    if targeted:
        out["states_by_targeted_search"] = 0
    for s in species_list:
        pol = int(s.polarity)
        if pol not in scans:
            scans[pol] = _Scans(run, pol)
        rec = check_species(s, scans[pol], instrument, tolerance_ppm, targeted=targeted)
        s.charge_check = rec
        if ATYPICAL_FLAG in s.flags:
            s.flags.remove(ATYPICAL_FLAG)
        if rec["status"] != "tested":
            out["untested"] += 1
            continue
        out["tested"] += 1
        if rec.get("method") == ENVELOPES:
            out["tested_by_envelopes"] += 1
        for st in rec["states"].values():
            if st["status"] == CONFIRMED:
                out["states_confirmed"] += 1
                if st.get("by") == "targeted search":
                    out["states_by_targeted_search"] += 1
            elif st["status"] == NOT_CONFIRMED:
                out["states_not_confirmed"] += 1
            elif st["status"] == UNTESTED:
                out["states_untested"] += 1
        if rec["atypical_envelope"]:
            out["atypical_envelopes"] += 1
            s.flags.append(ATYPICAL_FLAG)
    out["seconds"] = round(time.perf_counter() - t0, 3)
    return out


def confirmed_states(species) -> int:
    """How many charge states of a species are confirmed as its own. Where the test was made:
    its reference and the states that passed (a state it could not test does not count). Where
    its strongest state was too weak to compare, or showed no isotope peaks on a comb: none.
    Where the scans do not allow the test (``GATE_COUNTS``) or it was not run: the states the
    decoder listed."""
    rec = species.charge_check
    if rec and rec.get("status") == "tested":
        return 1 + sum(st.get("status") == CONFIRMED for st in rec["states"].values())
    if rec and rec.get("reason") == "one charge state":
        return 1
    if rec and rec.get("reason") not in GATE_COUNTS:
        return 0
    return len(species.listed_charges())


def flag_no_second_charge_state(species_list, min_mass: float = 2000.0) -> dict:
    """Flag (``NO_SECOND_FLAG``) every species of which fewer than two charge states are
    confirmed (:func:`confirmed_states`): in a manual reading of multiply charged analytes a
    species seen at one charge state is usually not taken into the result. Species lighter than
    ``min_mass`` and those of the classes ``NO_SECOND_EXEMPT`` are not flagged. Nothing is
    dropped. Returns ``{"species", "share_percent", "min_mass"}``: how many are flagged and
    their share of the base-form signal of ``species_list``."""
    total = flagged = 0.0
    n = 0
    for s in species_list:
        if NO_SECOND_FLAG in s.flags:
            s.flags.remove(NO_SECOND_FLAG)
        amount = float(getattr(s, "base_intensity", 0.0) or 0.0)
        total += amount
        if (float(s.mass) >= min_mass and confirmed_states(s) < 2
                and getattr(s, "compound_class", None) not in NO_SECOND_EXEMPT):
            s.flags.append(NO_SECOND_FLAG)
            n += 1
            flagged += amount
    return {"species": n, "share_percent": round(100.0 * flagged / total, 4) if total > 0 else 0.0,
            "min_mass": float(min_mass)}


def check_text(record: dict | None) -> str:
    """One line for tables: how the listed charge states of a species were decided."""
    if not record:
        return ""
    if record.get("status") != "tested":
        return f"not tested: {record.get('reason')}" if record.get("reason") else "not tested"
    if record.get("method") == ENVELOPES:
        text = f"envelopes, reference z = {record['reference_charge']}"
        if record.get("atypical_envelope"):
            text += "; reference envelope unlike the theoretical one"
        return text
    text = f"isotope peaks, reference z = {record['reference_charge']}"
    if record.get("atypical_envelope"):
        tops = record.get("envelope_tops", 1)
        theory = record.get("reference_theory")
        if tops >= 2:
            text += f"; reference envelope has {tops} tops"
        elif record.get("template_purity", 1.0) < PURITY_MIN:
            text += "; reference envelope has peaks off its comb"
        elif theory is not None and theory < THEORY_MIN:
            text += "; reference heights unlike the theoretical pattern"
    return text
