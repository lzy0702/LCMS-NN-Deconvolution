"""Tell real species apart from the adduct forms they are isobaric with, by elution profile.

An adduct form's amount follows its parent's: scan by scan it is a share of the parent's base
form, and that share depends on how much of the parent the scan holds (a saturating adduct's
share falls at the parent's top, an amine ladder's stays flat), not on which flank of the band
the scan lies on. A species whose base form sits where a parent's adduct form does - an impurity
one adduct mass above its parent, or within a dalton or two of its parent's sodium or amine form -
elutes on its own: wherever its apex lies apart from
the parent's, the form's reading exceeds that share on one flank. Mass cannot tell the two apart
(the templates coincide within the envelope width); the profile can, beyond the per-scan noise of
the template fit.

:func:`profile_test` fits a form's trace as a share of its parent's base form that is a smooth
function of the parent's height (:func:`tracking_columns`: the same on both flanks at equal
height, so a flat share, a share three times lower at the top and a base compressed at a strong
apex all fit), robustly (scans exceeding the fit by more than :data:`CLIP` standard errors are
left out, so a one-sided excess does not pull it), and measures the largest excess over
contiguous scans in standard errors (:func:`excess_statistic`). The per-scan errors: the template
fit's own (:attr:`lcmsdeconv.core.model.Species.adduct_sigma`, shot noise and floor through the
weighted fit) of the form and of the base times the share, times the detector's gain, plus a
jitter in proportion to the reading (:func:`noise_model`), read from the scan-to-scan second
differences of the form's share (:func:`second_differences`: neither the share's shape nor an
excess, both slow, enter them); the gain and the scans' correlation are the run's (pooled over
every form tested), the jitter each form's own.

:func:`split_isobaric_forms` takes an excess of :data:`MIN_EXCESS_Z` standard errors or more,
over at least :data:`MIN_BAND_SCANS` scans, that is also at least :data:`MIN_EXCESS_RATIO` times
what the parent's share predicts over its band (pure forms differ between flanks by up to 1.3
times), fits it jointly to its likely sources (:func:`decompose_excess`: a species already split
from the same parent at a form with fewer adducts, whose adduct form this column then holds, and
co-eluting species whose ions reach the column, :func:`reachable`), and makes what no source
explains a species of its own at the form's mass, read again on the scans where the excess
dominates. Unless that band shows an envelope one adduct lighter and taller that no species list
holds (the excess is then that species' form: flagged, not split), the split needs the excess's
ions above their chance level (read off the envelopes the species list holds there) on at least
:data:`CONFIRM_STATES` charge states that no other listed envelope overlaps, and on most of those
where the form itself stands out (a real species shows them on all its states together; another
envelope overlapping one state does not), :data:`MIN_FORM_SHARE` of its form and
the method's share of the run (``linking.isobaric_min_percent``); short of these it stays in the
form, a candidate named in the parent's flags and the run's checks. :func:`ladder_steps` records
adduct ladders whose step rises far beyond the one below it (independent attachments give steps
that do not rise): recorded in the checks, not a flag, as their predictive value is not measured.
"""

from __future__ import annotations

from math import ceil, comb

import numpy as np
from scipy.optimize import minimize_scalar, nnls

from ..chem.adducts import AdductState
from ..core._compat import trapezoid
from ..core.model import Species

#: the excess (in standard errors of its sum over contiguous scans) that a split needs, with
#: :data:`MIN_EXCESS_RATIO`. On synthetic runs of pure forms (gain 1, 4 and 16, jitter 0-0.15,
#: scan correlation 0 and 0.3; 3000 forms in each of 18 noise regimes) whose share is the same
#: on both flanks, or 1.1-1.3 times higher on one flank at equal height, or differs 1-1.3 times
#: between same-mass isomers linked as one species, 5 standard errors let up to 2 forms in 1000
#: pass in the worst regime (a 1.3 times flank drift at gain 16 and jitter 0.15), 6.5 at most
#: 0.7 in 1000 in every condition, at the least cost in power of the pairs that do (raising the
#: ratio guard to 2 instead costs more)
MIN_EXCESS_Z = 6.5
#: ... and the form's reading over the excess band at least this many times what the parent's
#: share predicts there: pure forms differ between the flanks by up to 1.3 times at equal
#: height, and same-mass isomers linked as one species can carry different shares (synthetic
#: runs: flank drift 1.3 from 9 false splits per 1000 forms to 0, isomers whose shares differ
#: 1.3 times from 25 to 1)
MIN_EXCESS_RATIO = 1.5
#: the fewest scans an excess band spans: a chromatographic band, not a spike
MIN_BAND_SCANS = 3
#: scans exceeding the parent-tracking fit by more than this many (scaled) standard errors are
#: left out of it (the one-sided excess must not pull the fit up)
CLIP = 2.5
#: a ladder step (the n+1 form over the n form) this many times the step before it (n over
#: n - 1) departs from independent attachment: independent attachments give steps that do not
#: rise (Poisson: n / (n + 1) times the step before); amine ladders rise by up to 1.3 times, a
#: blend of two forms read in one column by about 2
LADDER_FACTOR = 3.0
#: ... and above the largest log-concave reading by this many standard errors of the n+1 form
LADDER_Z = 3.0
#: the degree of the share's polynomial in the parent's height (:func:`tracking_columns`)
SHARE_DEGREE = 3
#: the largest scatter in proportion to the reading that :func:`noise_model` allows
MAX_JITTER = 0.5
#: a split needs its ions on this many charge states (the confirmation, read by the band reader,
#: :func:`lcmsdeconv.process._band_reader`): on each, the reading at the mass read less what the
#: parent's form predicts there stands above the state's chance level, :data:`CONFIRM_FACTOR`
#: times the :data:`CONFIRM_QUANTILE` quantile of the same reading (a window's tallest point
#: above its surroundings' median) at positions of the band's summed spectrum off the envelopes
#: the species list holds there (the parent's and its forms', and each co-eluting species' and
#: its forms' at their own charge states); a state whose window such a co-eluting envelope
#: overlaps is not counted. Pure noise passes that level on about one state in 1000 (0.2-1.7 in
#: 1000 for Gaussian, half-normal and correlated noise and counts of mean 3 over windows of 4-36
#: points; 3-6 in 1000 for sparse counts in small windows and for spiky noise): for light-tailed
#: noise the reading's 99.9th percentile is 1.1-1.35 times its 99th, while it lies 1.2-7 noise
#: standard deviations up with the window's points and the noise's correlation and sparseness.
#: Ions no list holds still raise the level on a crowded spectrum, which keeps chance
#: coincidences with them as rare. Three states, not two: another envelope on one charge state
#: of the form and a chance reading on one other must not make a species
CONFIRM_STATES = 3
CONFIRM_QUANTILE = 0.99
CONFIRM_FACTOR = 1.3
#: ... and by at least this part of what the parent's form predicts there: the reader sums the
#: scans where the excess holds half the form's reading or more, so a species' ions stand at
#: least as high as the parent's form on its charge states (half that allows for a charge
#: distribution of its own), while a strong form read a few percent above its prediction stands
#: far above the chance level
CONFIRM_REL = 0.5
#: ... and on at least this share of the charge states on which the form's prediction itself
#: stands above the chance level: there a species holding as much of the band as the form shows
#: its ions too, while a strong form with another envelope on one or two of its states does not
CONFIRM_EXPECTED = 2.0 / 3.0
#: a split smaller than this share of its form's amount stays a candidate
#: (``linking.isobaric_min_form_percent``). The form's amount is what its column holds: the
#: parent's form, the split and what co-eluting species put there, so the share of one species
#: moves with what else the fit holds (a reviewed impurity read at 14 % of its form in one fit
#: and at 9 % in a fit holding more species). Over the runs measured the floor alone stopped
#: that species and nothing else: every other excess below it was below the run's share too
MIN_FORM_SHARE = 0.10
#: a split smaller than this share (%) of the run's listed species (base forms) stays a candidate
#: (``linking.isobaric_min_percent``: the report level of an impurity table)
MIN_RUN_PERCENT = 0.5
#: a species split from a column takes its own adduct form from the parent's column of that form
#: where its profile's part there is this many standard errors (:func:`join_split_forms`): a known
#: profile needs a weaker bar than a discovery
JOIN_Z = 2.0
#: the scans' correlation is read from the second differences of the forms whose own gain is at
#: most this many times the run's (the median form's): see :func:`split_isobaric_forms`
RHO_GAIN_TRIM = 4.0
#: :func:`trim_untracked_forms`: a scan of a fitted form may hold up to this many times the
#: form's share of the parent's base form read on the parent's core (a saturating adduct's share
#: is up to three times lower at the parent's top than on its flanks) ...
TRIM_SHARE_FACTOR = 4.0
#: ... plus this many times its reading's error (the template fit's, times the run's gain) ...
TRIM_NOISE = 3.0
#: ... and the readings above that are taken out where they hold this share of the form or more
TRIM_MIN_SHARE = 0.10
#: a co-eluting species' ions reach a column where its base form or one of its fitted forms lies
#: within this many isotope-envelope sigmas of the column's position, or another adduct state of
#: the run's within :data:`REACH_STATE` sigmas (:func:`reachable`)
REACH_OWN = 3.0
REACH_STATE = 1.0

#: flags
ISOBARIC_FLAG = "isobaric with "
SPLIT_FLAG = "adduct form split by elution profile: "
EXPLAINED_FLAG = "adduct form holds ions following another species' profile: "
UNLISTED_FLAG = "adduct form column: "
CANDIDATE_FLAG = "possible species isobaric with its "
TRIM_FLAG = "adduct form reading not following this species' elution, left out: "
#: the start of a ladder record's text (in the checks and the provenance, not a flag)
LADDER_TEXT = "ladder step departs from independent attachment: "

#: what a test's outcome says, for the checks and the provenance
OUTCOMES = {
    "below": "the form tracks its parent within the scans' noise",
    "below_ratio": "an excess, but within what pure forms differ between the flanks",
    "short": "an excess over too few scans",
    "edge": "an excess at the edge of the form's scans (a neighbour's tail)",
    "none": "no excess left",
    "explained": "the excess follows co-eluting species whose ions reach the column",
    "joined": "the excess is the adduct form of a species split from the same parent",
    "form_of_unlisted": "the excess is the adduct form of a lighter species no list holds",
    "candidate": "a possible species isobaric with the form, left in the form",
    "split": "a species isobaric with the form, split from it",
    "ladder": "a ladder step departs from independent attachment",
}


def _smooth(y: np.ndarray) -> np.ndarray:
    if y.size < 3:
        return y.astype(float)
    p = np.pad(y.astype(float), 1, mode="edge")
    return 0.25 * p[:-2] + 0.5 * p[1:-1] + 0.25 * p[2:]


def _height(base: np.ndarray) -> np.ndarray:
    bs = _smooth(np.clip(base, 0.0, None))
    top = float(bs.max()) if bs.size else 0.0
    return np.clip(bs / top, 0.0, 1.0) if top > 0 else np.zeros(base.size)


def tracking_columns(base: np.ndarray, degree: int = SHARE_DEGREE) -> list[np.ndarray]:
    """The columns of a share of ``base`` that is a smooth function of the parent's height ``h``
    (0 to 1, the smoothed base over its top): ``base B_k(h)``, ``B_k`` the Bernstein polynomials
    of ``degree``. Non-negative coefficients keep the share non-negative and let it be flat
    (an amine ladder), fall at the top (a saturating form: three times lower at the top than on
    the flanks is within a cubic's reach), or rise there (the base form compressed at a strong
    species' apex). A function of the height alone takes the same value on both flanks at equal
    height: only an excess on one flank is left over."""
    h = _height(base)
    return [base * comb(degree, k) * h ** k * (1.0 - h) ** (degree - k) for k in range(degree + 1)]


def _nnls_fit(X, f, sig, rows):
    w = 1.0 / sig[rows]
    coef, _ = nnls(X[rows] * w[:, None], f[rows] * w)
    return X @ coef, coef


def noise_model(r: np.ndarray, s2: np.ndarray, m: np.ndarray, factor: float = 1.0
                ) -> tuple[float, float]:
    """The variance of the residuals ``r`` as ``factor (g s2 + (c m)²)`` - ``s2`` the template
    fit's per-scan variance (shot noise and floor), ``m`` the reading the model expects - by
    maximum likelihood: ``g`` (at least 1: never less noise than the fit's own model) for the
    detector's gain, ``c`` (0 to :data:`MAX_JITTER`) for a scatter in proportion to the
    reading (the scan-to-scan jitter of an adduct's share: on real runs the forms of a strong
    species scatter by 10-20 % at its top, far beyond shot noise)."""
    r2 = r * r / factor
    m2 = m * m

    def g_of(c):
        # for a given c, the g that maximises the likelihood, by Fisher scoring
        g = 1.0
        for _ in range(50):
            v = g * s2 + c * c * m2
            w = s2 / v
            num = float(np.sum(w * (r2 / v - 1.0)))
            den = float(np.sum(w * w))
            g_new = max(1.0, g + num / den) if den > 0 else g
            if abs(g_new - g) < 1e-6 * g:
                break
            g = g_new
        return g

    def nll(c):
        g = g_of(c)
        v = g * s2 + c * c * m2
        return float(np.sum(np.log(v) + r2 / v))

    if r.size < 4:
        return 1.0, 0.0
    res = minimize_scalar(nll, bounds=(0.0, MAX_JITTER), method="bounded",
                          options={"xatol": 1e-4})
    c = float(res.x) if nll(float(res.x)) <= nll(0.0) else 0.0
    return g_of(c), c


def second_differences(f: np.ndarray, base: np.ndarray, sig_f: np.ndarray,
                       sig_b: np.ndarray | None, use: np.ndarray):
    """The reading of each scan against the share of its two neighbours,
    ``e = f_i - b_i (q_{i-1} + q_{i+1}) / 2`` (``q = f / b``), with the template fit's shot-noise
    variance ``s2`` and the reading ``m`` it expects, over the scans of ``use`` whose base and
    neighbours' bases stand three standard errors above zero: (e, s2, m, scan index). Where
    the share changes slowly from scan to scan - an adduct's share over a band, and an isobaric
    species' excess too, change over several scans - neither enters ``e``, while the
    scan-to-scan scatter does whole: ``var e = 1.5 (g s2 + (c m)²)`` (:func:`noise_model`)."""
    n = f.size
    sb = sig_b if sig_b is not None else np.zeros(n)
    ok = use & (base > 3.0 * np.maximum(sb, 1e-300)) & (base > 0)
    i = np.flatnonzero(ok[1:-1] & ok[:-2] & ok[2:]) + 1
    if i.size == 0:
        return np.zeros(0), np.zeros(0), np.zeros(0), np.zeros(0, dtype=int)
    q = np.where(ok, f / np.maximum(base, 1e-300), 0.0)
    share = 0.5 * (q[i - 1] + q[i + 1])
    m = base[i] * share
    s2 = sig_f[i] ** 2 + (np.clip(share, 0.0, None) * sb[i]) ** 2
    return f[i] - m, s2, np.clip(m, 0.0, None), i


def _jitter_given_gain(r: np.ndarray, s2: np.ndarray, m: np.ndarray, g: float,
                       factor: float = 1.0) -> float:
    """The jitter ``c`` of :func:`noise_model` by maximum likelihood with the gain ``g`` given."""
    r2 = r * r / factor
    m2 = m * m

    def nll(c):
        v = g * s2 + c * c * m2
        return float(np.sum(np.log(v) + r2 / v))

    res = minimize_scalar(nll, bounds=(0.0, MAX_JITTER), method="bounded", options={"xatol": 1e-4})
    return float(res.x) if nll(float(res.x)) <= nll(0.0) else 0.0


def scan_noise(f: np.ndarray, base: np.ndarray, sig_f: np.ndarray, sig_b: np.ndarray | None,
               use: np.ndarray) -> tuple[float, float]:
    """The per-scan noise (g, c) of form ``f`` around a share of ``base``, read from the scans
    themselves and from no model of the share (:func:`second_differences`,
    :func:`noise_model`); (1, 0) where fewer than six scans can be read."""
    e, s2, m, _i = second_differences(f, base, sig_f, sig_b, use)
    if e.size < 6:
        return 1.0, 0.0
    return noise_model(e, s2, m, factor=1.5)


#: the lag-one correlation of second differences, as a function of the scans' own lag-one
#: correlation rho (AR(1)): -2/3 for independent scans
_RHO_GRID = np.linspace(0.0, 0.9, 901)
_DIFF_CURVE = ((-1 + 1.75 * _RHO_GRID - _RHO_GRID ** 2 + 0.25 * _RHO_GRID ** 3)
               / (1.5 - 2 * _RHO_GRID + 0.5 * _RHO_GRID ** 2))


def scan_correlation_each(series) -> float:
    """The scans' lag-one correlation read from second differences, each form standardised by
    its own noise model: ``series`` holds (scan index, e, s2, m, g, c). The differences of
    independent scans correlate at -2/3; of scans correlated at rho, as :data:`_DIFF_CURVE`
    says (0 to 0.9)."""
    num = den_a = den_b = 0.0
    for idx, e, s2, m, g, c in series:
        if idx.size < 2:
            continue
        z = e / np.sqrt(np.maximum(g * s2 + (c * m) ** 2, 1e-300))
        nxt = np.flatnonzero(np.diff(idx) == 1)
        if nxt.size == 0:
            continue
        a, b = z[nxt], z[nxt + 1]
        num += float(np.sum(a * b))
        den_a += float(np.sum(a * a))
        den_b += float(np.sum(b * b))
    if den_a <= 0 or den_b <= 0:
        return 0.0
    r = num / np.sqrt(den_a * den_b)
    if r <= _DIFF_CURVE[0]:
        return 0.0
    return float(_RHO_GRID[min(int(np.searchsorted(_DIFF_CURVE, r)), _RHO_GRID.size - 1)])


def residual_correlation(series) -> float:
    """The residual-correlation estimate: the scans' lag-one correlation read from the share
    fits' residuals. ``series`` holds (standardised residuals, kept scans) of every form tested,
    and the correlation of consecutive kept scans is pooled over them (0 to 0.9). Second
    differences read it high where a strong share curves from scan to scan."""
    num = den_a = den_b = 0.0
    for z, kept in series:
        idx = np.flatnonzero(kept)
        nxt = idx[:-1][np.diff(idx) == 1]
        if nxt.size == 0:
            continue
        a, b = z[nxt], z[nxt + 1]
        num += float(np.sum(a * b))
        den_a += float(np.sum(a * a))
        den_b += float(np.sum(b * b))
    if den_a <= 0 or den_b <= 0:
        return 0.0
    return float(np.clip(num / np.sqrt(den_a * den_b), 0.0, 0.9))


def gain_factor(rho: float) -> float:
    """How much second differences read the variance of scans correlated at ``rho`` low:
    ``1.5 / (1.5 - 2 rho + rho² / 2)`` (1 for independent scans)."""
    return 1.5 / (1.5 - 2.0 * rho + 0.5 * rho ** 2)


def _effective_var(sig_f: np.ndarray, sig_b: np.ndarray | None, share: np.ndarray) -> np.ndarray:
    """The shot-noise variance of ``f - share * b`` per scan: the form's and the base's times
    the share."""
    v = sig_f ** 2
    if sig_b is not None:
        v = v + (share * sig_b) ** 2
    return v


def _fit(f, sig_f, sig_b, base, cols, use, noise, start=None, clip: float = CLIP,
         rounds: int = 12):
    """Weighted NNLS of ``f`` on ``cols`` over the scans ``use``, leaving out scans that exceed
    the fit by more than ``clip`` standard errors. The errors: ``noise`` (g, c) of
    :func:`scan_noise` on the template fit's errors of the form and of the base times the
    fitted share, times the root mean square of the kept scans' standardised residuals where
    that exceeds 1 (a scatter slower than scan to scan). ``start``, where given, are the scans
    the first fit reads; the rest join where they do not exceed it. Returns (model, kept,
    sigma, extra scale)."""
    X = np.stack(cols, axis=1)
    if start is None or np.count_nonzero(start) <= X.shape[1] + 2:
        start = use
    keep = start.copy()
    model = np.zeros(f.size)
    g, c = noise
    tot_b = float(np.sum(np.clip(base[use], 0.0, None)))
    share = np.full(f.size, float(np.sum(np.clip(f[use], 0.0, None))) / tot_b if tot_b > 0 else 0.0)
    sig = np.sqrt(g * _effective_var(sig_f, sig_b, share))
    scale = 1.0
    for _ in range(rounds):
        if np.count_nonzero(keep) <= X.shape[1] + 2:
            break
        model, _coef = _nnls_fit(X, f, sig, keep)
        share = np.where(base > 0, model / np.maximum(base, 1e-300), share)
        sig0 = np.sqrt(g * _effective_var(sig_f, sig_b, np.clip(share, 0.0, None))
                       + (c * model) ** 2)
        z0 = (f - model) / sig0
        dof = max(int(np.count_nonzero(keep)) - X.shape[1], 1)
        scale = float(np.sqrt(max(1.0, float(np.sum(z0[keep] ** 2)) / dof)))
        sig = sig0 * scale
        new = use & (z0 <= clip * scale)
        if np.array_equal(new, keep):
            break
        keep = new
    return model, keep, sig, scale


def _clean_flank(f, sig, cols, use, base) -> np.ndarray | None:
    """The flank of the parent's band (with its apex) whose fit predicts the smaller form
    amount over the band: an excess only adds, so the flank it does not reach fits the share
    the parent itself gives (a one-sided excess would pull a fit of both flanks up, and its
    scatter would hide it)."""
    idx = np.flatnonzero(use)
    if idx.size < 6:
        return None
    k = int(np.argmax(np.where(use, _smooth(np.clip(base, 0.0, None)), -1.0)))
    X = np.stack(cols, axis=1)
    best, rows_best = None, None
    for rows in (use & (np.arange(f.size) <= k), use & (np.arange(f.size) >= k)):
        if np.count_nonzero(rows) < X.shape[1] + 3:
            continue
        total = float(np.sum(_nnls_fit(X, f, sig, rows)[0][use]))
        if best is None or total < best:
            best, rows_best = total, rows
    return rows_best


def lag_one(z: np.ndarray, kept: np.ndarray) -> float:
    """The lag-one autocorrelation of ``z`` over consecutive ``kept`` scans, within 0-0.9."""
    idx = np.flatnonzero(kept)
    nxt = idx[:-1][np.diff(idx) == 1] if idx.size > 1 else idx[:0]
    if nxt.size < 4:
        return 0.0
    a, b = z[nxt], z[nxt + 1]
    den = float(np.sqrt(np.sum(a * a) * np.sum(b * b)))
    return float(np.clip(np.sum(a * b) / den, 0.0, 0.9)) if den > 0 else 0.0


def excess_statistic(z: np.ndarray, use: np.ndarray, kept: np.ndarray, rho_min: float = 0.0
                     ) -> tuple[float, int, int]:
    """The largest excess over contiguous scans: max over runs ``i..j`` of the scans ``use`` of
    ``sum z / sqrt(n kappa)``, ``z`` the scaled standardised residuals and ``kappa`` the
    long-run variance factor ``(1 + r) / (1 - r)`` of their lag-one autocorrelation ``r`` on the
    ``kept`` scans (at least ``rho_min``, the run's). Returns (statistic, i, j)."""
    idx = np.flatnonzero(use)
    if idx.size == 0:
        return 0.0, -1, -1
    r = max(lag_one(z, kept), rho_min)
    kappa = (1.0 + r) / (1.0 - r)
    zz = z[idx]
    c = np.concatenate([[0.0], np.cumsum(zz)])
    best, bi, bj = 0.0, -1, -1
    for n in range(1, zz.size + 1):
        s = (c[n:] - c[:-n]) / np.sqrt(n * kappa)
        k = int(np.argmax(s))
        if s[k] > best:
            best, bi, bj = float(s[k]), int(idx[k]), int(idx[k + n - 1])
    return best, bi, bj


def _fill_sigma(sig, use: np.ndarray, shape) -> np.ndarray | None:
    """Per-scan errors with the scans that have none (no reading: a gap of the track) given the
    median of the others over ``use``; None where too few scans carry one."""
    if sig is None or np.shape(sig) != shape:
        return None
    sig = np.asarray(sig, dtype=float).copy()
    pos = sig[use & (sig > 0)]
    if pos.size < MIN_BAND_SCANS:
        return None
    sig[~(sig > 0)] = float(np.median(pos))
    return sig


def parent_band(base: np.ndarray, sig_base: np.ndarray | None) -> np.ndarray:
    """The scans of the parent's elution band: the contiguous run around its apex where its
    (smoothed) base form stands at least three standard errors above zero - where the parent
    is seen, so that a share of it can be read; elsewhere a form's reading is no share of it."""
    bs = _smooth(np.clip(base, 0.0, None))
    use = np.zeros(base.size, dtype=bool)
    if not bs.size or not float(bs.max()) > 0:
        return use
    if sig_base is not None and np.shape(sig_base) == base.shape and np.any(sig_base > 0):
        floor = 3.0 * float(np.median(sig_base[sig_base > 0]))
    else:
        floor = 0.0
    k = int(np.argmax(bs))
    lo = hi = k
    while lo > 0 and bs[lo - 1] > floor:
        lo -= 1
    while hi < bs.size - 1 and bs[hi + 1] > floor:
        hi += 1
    use[lo:hi + 1] = True
    return use


def form_band(f: np.ndarray, sig: np.ndarray, band: np.ndarray, read: np.ndarray) -> np.ndarray:
    """The scans a form is tested over: its parent's band (:func:`parent_band`), extended on
    either side over the contiguous scans with a reading where the form's smoothed reading
    stands three standard errors above zero - where the form itself is seen, so that a species
    isobaric with it that elutes where the parent has faded is tested too. Beyond, a form reads
    clipped noise (template amounts are not negative), which, taken where it happens to be
    positive, would make an excess of nothing."""
    use = band & read
    idx = np.flatnonzero(use)
    if not idx.size:
        return use
    fs = _smooth(np.clip(f, 0.0, None))
    seen = read & (fs > 3.0 * sig)
    lo, hi = int(idx[0]), int(idx[-1])
    while lo > 0 and seen[lo - 1]:
        lo -= 1
    while hi < f.size - 1 and seen[hi + 1]:
        hi += 1
    out = use.copy()
    out[lo:hi + 1] = read[lo:hi + 1]
    return out


def _pooled_noise(g0: float, rho: float) -> tuple[float, float, float]:
    """The run's noise as :func:`profile_test` reads it: the gain read from second differences
    corrected for the scans' correlation, and that correlation."""
    return g0 * gain_factor(rho), 0.0, rho


def profile_test(f: np.ndarray, sig_f: np.ndarray, base: np.ndarray, sig_b: np.ndarray | None,
                 use: np.ndarray, fit_on: np.ndarray | None = None,
                 pooled: tuple[float, float, float] | None = None) -> dict:
    """The excess of form trace ``f`` (per-scan errors ``sig_f``) over a share of ``base``
    (errors ``sig_b``) that is a smooth function of the parent's height
    (:func:`tracking_columns`), fitted on the scans ``fit_on`` (the parent's band,
    :func:`parent_band`; default ``use``) from its clean flank (:func:`_clean_flank`) with the
    noise the kept scans show (:func:`noise_model`), and measured over the scans ``use`` (where
    the parent has no base form the share is 0, and the form's whole reading is excess): the
    statistic, its scans, the fit, the noise model's gain and jitter and the residuals' lag-one
    autocorrelation (:func:`excess_statistic`). ``pooled`` (gain, -, scan correlation) is the
    run's noise (:func:`split_isobaric_forms`); the jitter is the form's own."""
    fit_on = use if fit_on is None else fit_on & use
    cols = tracking_columns(base)
    g, c = scan_noise(f, base, sig_f, sig_b, fit_on)
    rho = 0.0
    if pooled is not None:
        # the run's gain and scan correlation (a test reads its own from a few dozen scans); the
        # jitter of a form's share is its own (strong forms 0.04-0.09, weak ones beside other
        # species' envelopes 0.2-0.5 on the runs measured)
        g0, _c0, rho = pooled
        if g < g0:
            # this test's scatter read with the run's gain: the jitter that is left
            e, s2, m, _i = second_differences(f, base, sig_f, sig_b, fit_on)
            g = g0
            if e.size >= 6:
                c = _jitter_given_gain(e, s2, m, g0, factor=1.5)
        k = gain_factor(rho)
        g, c = g * k if g > g0 else g, c * float(np.sqrt(k))
    start = _clean_flank(f, np.sqrt(g * _effective_var(sig_f, sig_b, np.zeros(f.size))), cols,
                         fit_on, base)
    model, kept, sig, scale = _fit(f, sig_f, sig_b, base, cols, fit_on, (g, c), start=start)
    z = (f - model) / sig
    stat, i, j = excess_statistic(np.where(use, z, 0.0), use, kept, rho_min=rho)
    return {"z": stat, "i": i, "j": j, "model": model, "kept": kept, "scale": float(np.sqrt(g)),
            "extra": scale, "rho": rho, "jitter": c, "resid": f - model, "sigma": sig,
            "r1": lag_one(z, kept), "zres": z}


def decompose_excess(excess: np.ndarray, err: np.ndarray, use: np.ndarray, kept: np.ndarray,
                     shares: list[np.ndarray], profiles: list[np.ndarray], rho: float = 0.0,
                     caps: list[np.ndarray | None] | None = None) -> dict:
    """Fit an excess (errors ``err``, over the scans ``use``) as the ions of its likely sources,
    all at once, by non-negative least squares: for each trace in ``shares`` (a co-eluting
    species whose ions can reach the column) a share of it that is a smooth function of its
    height (:func:`tracking_columns`), and for each trace in ``profiles`` (a species split from
    the same parent at a form with fewer adducts) a constant share of it - its own adduct form.
    ``caps``, where given, bounds each share source's part scan by scan (what its form can put
    into the column, :func:`source_cap`). Returns the fitted part of each source, the
    remainder and the largest excess of the remainder over contiguous scans
    (:func:`excess_statistic`, autocorrelation on ``kept``)."""
    cols, owner = [], []
    for i, y in enumerate(shares):
        for c in tracking_columns(np.asarray(y, dtype=float)):
            cols.append(c)
            owner.append(("share", i))
    for i, y in enumerate(profiles):
        cols.append(np.asarray(y, dtype=float))
        owner.append(("profile", i))
    if not cols:
        stat, i0, j0 = excess_statistic(np.where(use, excess / err, 0.0), use, kept, rho)
        return {"remainder": excess.copy(), "z": stat, "i": i0, "j": j0, "shares": [],
                "profiles": []}
    X = np.stack(cols, axis=1)
    w = 1.0 / err[use]
    coef, _ = nnls(X[use] * w[:, None], excess[use] * w)
    parts_s = [np.zeros(excess.size) for _ in shares]
    parts_p = [np.zeros(excess.size) for _ in profiles]
    for (kind, i), cj, col in zip(owner, coef, cols):
        (parts_s if kind == "share" else parts_p)[i] += cj * col
    if caps is not None:
        for i, cap in enumerate(caps):
            if cap is not None:
                parts_s[i] = np.minimum(parts_s[i], np.clip(cap, 0.0, None))
    rem = excess - sum(parts_s, np.zeros(excess.size)) - sum(parts_p, np.zeros(excess.size))
    stat, i0, j0 = excess_statistic(np.where(use, rem / err, 0.0), use, kept, rho)
    return {"remainder": rem, "z": stat, "i": i0, "j": j0, "shares": parts_s, "profiles": parts_p}


def _envelope_sigma(mass: float, cls: str | None) -> float:
    from .annotate import envelope_sigma

    return envelope_sigma(mass, cls or "ps_dna")


def reachable(column_mass: float, q: Species, names=None, library_states=()) -> bool:
    """Whether species ``q``'s ions can be read in a template column at ``column_mass``: ``q``'s
    base form or one of its adduct columns within :data:`REACH_OWN` isotope-envelope sigmas of
    it (an envelope that close overlaps the column's: a species' envelope 4 Da below a parent's
    +Na+TPAO column), or ``q`` plus another adduct state of the run (``library_states``,
    average-mass shifts) within :data:`REACH_STATE` sigma (a weak form ``q`` has no column for:
    most of its envelope must fall in the column's - an impurity 16 Da below its parent plus K
    lies 0.2 Da from the parent plus Na)."""
    return _reach_shift(column_mass, q, names, library_states) is not None


def _reach_shift(column_mass: float, q: Species, names=None, library_states=()):
    """(the label of ``q``'s form that reaches the column, its distance in Da), or None."""
    sig = _envelope_sigma(column_mass, q.compound_class)
    best = None
    for lab in ["base", *[k for k in q.adduct_intensity if k != "base"]]:
        d = 0.0 if lab == "base" else AdductState.from_label(lab, names).avg_mass
        dist = abs(q.mass + d - column_mass)
        if dist <= REACH_OWN * sig and (best is None or dist < best[1]):
            best = (lab, dist)
    if best is not None:
        return best
    for d in library_states:
        dist = abs(q.mass + float(d) - column_mass)
        if dist <= REACH_STATE * sig and (best is None or dist < best[1]):
            best = (float(d), dist)
    return best


def _band(resid: np.ndarray, i: int, j: int, use: np.ndarray) -> tuple[int, int]:
    """The excess band of the run ``i..j``: from the smoothed excess's maximum within it,
    outward while the smoothed excess stays above 0 and keeps falling (a valley ends it: a
    neighbour's tail or another band lies beyond)."""
    e = _smooth(np.where(use, resid, 0.0))
    k = i + int(np.argmax(e[i:j + 1]))
    lo = hi = k
    while lo > 0 and use[lo - 1] and 0 < e[lo - 1] <= e[lo]:
        lo -= 1
    while hi < e.size - 1 and use[hi + 1] and 0 < e[hi + 1] <= e[hi]:
        hi += 1
    return lo, hi


def _on_axis(t: np.ndarray, q: Species, label: str = "base") -> np.ndarray:
    """``q``'s trace of form ``label`` (all forms where it has no such column) on the time axis
    ``t``, 0 outside its own scans."""
    y = q.adduct_intensity.get(label, q.intensity) if q.adduct_intensity else q.intensity
    if q.time.size < 2:
        return np.zeros(t.size)
    out = np.interp(t, q.time, y, left=0.0, right=0.0)
    out[(t < q.time[0] - 1e-9) | (t > q.time[-1] + 1e-9)] = 0.0
    return out


def _amount(y: np.ndarray, t: np.ndarray) -> float:
    return float(trapezoid(y, t)) if t.size > 1 else float(np.sum(y))


def _amount_error(sig: np.ndarray, t: np.ndarray) -> float:
    dt = np.gradient(t) if t.size > 1 else np.ones(1)
    return float(np.sqrt(np.sum((np.asarray(sig, dtype=float) * dt) ** 2)))


def ladder_steps(s: Species, names=None, scale: float = 1.0, factor: float = LADDER_FACTOR,
                 z_min: float = LADDER_Z) -> list[dict]:
    """The adduct forms of ``s`` whose ladder step departs from independent attachment: for one
    adduct type along a chain with the other adducts fixed, the step n+1 over n more than
    ``factor`` times the step n over n - 1, the n+1 form exceeding the largest log-concave
    reading ``A(n)² / A(n-1)`` by more than ``z_min`` standard errors of its amount (per-scan
    errors of the template fit times ``scale``, the scatter the profile tests read). Independent
    attachments of one adduct make a ladder whose steps fall (Poisson: lambda / n) or stay (a
    geometric ladder), so a step that rises can mean the column holds another species' ions;
    how often it does is not measured, so this is recorded, not flagged. Returns [{"form",
    "below", "factor" (None where the n form is below its noise: a step from noise names no
    factor), "excess", "z", "text"}]."""
    if not s.adduct_intensity or "base" not in s.adduct_intensity:
        return []
    t = s.time
    amounts = {lab: _amount(y, t) for lab, y in s.adduct_intensity.items()}
    errs = {lab: _amount_error(s.adduct_sigma[lab], t) * scale
            if lab in s.adduct_sigma and np.shape(s.adduct_sigma[lab]) == t.shape else 0.0
            for lab in amounts}
    states = {lab: AdductState.from_label(lab, names).as_dict() for lab in amounts}
    by_state = {frozenset(st.items()): lab for lab, st in states.items()}
    out = []
    for lab, st in states.items():
        if lab == "base":
            continue
        for name, n in st.items():
            if n < 2:
                continue
            below, below2 = dict(st), dict(st)
            below[name] = n - 1
            below2[name] = n - 2
            if below2[name] == 0:
                del below2[name]
            lab1 = by_state.get(frozenset(below.items()))
            lab0 = by_state.get(frozenset(below2.items())) if below2 else "base"
            if lab1 is None or lab0 is None:
                continue
            a2, a1, a0 = amounts[lab], amounts[lab1], amounts[lab0]
            if not (a1 > 0 and a0 > 0):
                continue
            step, prev = a2 / a1, a1 / a0
            allowed = a1 * prev
            e = errs.get(lab, 0.0)
            if step > factor * prev and a2 - allowed > z_min * e:
                e1 = errs.get(lab1, 0.0)
                noisy = not a1 > z_min * e1
                fac = None if noisy else step / prev
                text = (LADDER_TEXT + f"{lab} step {fac:.1f} x the {lab1} step" if fac is not None
                        else LADDER_TEXT + f"{lab} step above the {lab1} step (the {lab1} form "
                        "within its noise)")
                out.append({"form": lab, "below": lab1, "factor": fac, "excess": a2 - allowed,
                            "z": (a2 - allowed) / e if e > 0 else None, "text": text})
    return out


def _test_pairs(species: list[Species], min_scans: int):
    """What :func:`split_isobaric_forms` tests: (parent, label, form trace, its errors, the
    species the form is read from) for every adduct column of a species that is no adduct form
    itself (its fitted columns and the forms folded into it), and for every species marked as an
    adduct form of one (its base form)."""
    by_id = {s.id: s for s in species}
    for p in sorted(species, key=lambda x: -x.base_intensity):
        if p.adduct_form_of is not None or not p.adduct_intensity or p.time.size < 2 * min_scans:
            continue
        for lab in [k for k in p.adduct_intensity if k != "base"]:
            yield p, lab, np.asarray(p.adduct_intensity[lab], dtype=float), p.adduct_sigma.get(lab), p
    for s in species:
        p = by_id.get(s.adduct_form_of) if s.adduct_form_of is not None else None
        if p is None or not p.adduct_intensity or "base" not in p.adduct_intensity:
            continue
        if s.isobaric_with is not None:
            continue
        y = s.adduct_intensity.get("base", s.intensity) if s.adduct_intensity else s.intensity
        sig = s.adduct_sigma.get("base")
        yield p, s.adduct_form, (s, np.asarray(y, dtype=float)), sig, s


def _minus(a: AdductState, b: AdductState, names=None) -> AdductState | None:
    """``a`` less ``b`` where ``a`` holds every adduct of ``b`` and at least one more, else None."""
    da, db = a.as_dict(), b.as_dict()
    if any(da.get(n, 0) < k for n, k in db.items()):
        return None
    rest = {n: k - db.get(n, 0) for n, k in da.items() if k - db.get(n, 0) > 0}
    if not rest:
        return None
    return AdductState._ordered(rest, names)


def _listed_total(species: list[Species]) -> float:
    """The run's listed species' base forms (the impurity table's denominator)."""
    return float(sum(s.base_intensity for s in species if s.adduct_form_of is None))


def _take_from_folded(p: Species, lab: str, amount: float, new_id: int | None) -> None:
    """A split of ``amount`` from ``p``'s column ``lab``: the forms folded into ``p`` that brought
    a part of that column give the split their share of it (in proportion to what each brought),
    their records' amounts falling with it and naming the split in ``split_off``."""
    col = _amount(np.asarray(p.adduct_intensity.get(lab, np.zeros(p.time.size))), p.time) + amount
    if not col > 0:
        return
    for r in p.folded_forms:
        v = float(r.labels.get(lab, 0.0))
        if not v > 0:
            continue
        part = min(v, amount * v / col)
        r.labels[lab] = v - part
        r.amount = max(r.amount - part, 0.0)
        if lab == r.adduct:
            r.amount_base = max(r.amount_base - part, 0.0)
        r.split_off.append({"species": new_id, "label": lab, "amount": float(part)})


def _decoder_evidence(walks, p: Species, lab: str, apart: bool, t_apex: float,
                      names=None) -> dict | None:
    """The decoder's own evidence of an envelope at the mass of column ``lab`` of ``p``, on
    :data:`CONFIRM_STATES` charge states or more. Either a species the decoder found and
    :func:`lcmsdeconv.features.link.fold_adduct_forms` counted into that column (its record in
    ``p.folded_forms``, ``how == "folded"``, the same adduct state), or a decoder candidate that
    the template fit took as that form of ``p`` (``walks``, the records of
    :func:`lcmsdeconv.deconv.refine.refine_frame` with their region's time range and polarity:
    the same state, in a region that holds the excess apex ``t_apex``, landing within the fit's
    same-mass tolerance of ``p``, 0.4 Da or 150 ppm). None without either, where ``walks`` is
    None (the evidence is not asked for) and for a form listed apart (``apart``)."""
    if walks is None or apart:
        return None
    want = AdductState.from_label(lab, names).as_dict()
    for r in p.folded_forms:
        if r.how != "folded" or AdductState.from_label(r.adduct, names).as_dict() != want:
            continue
        n = sum(1 for v in (r.charges or {}).values() if v > 0)
        if n >= CONFIRM_STATES:
            return {"source": "folded species", "mass": float(r.mass),
                    "rt_apex": float(r.rt_apex), "n_charges": int(n), "form_id": r.id,
                    "text": f"charge states from the decoder: the {r.mass:.2f} Da species "
                            f"folded into this form ({n} charge states)"}
    for w in walks:
        if w["polarity"] != p.polarity or not w["start"] <= t_apex <= w["end"]:
            continue
        if abs(w["to"] - p.mass) > max(0.4, 150e-6 * p.mass) or w["state"] != want:
            continue
        if len(w["voted"]) >= CONFIRM_STATES:
            return {"source": "fitted candidate", "mass": float(w["from"]),
                    "to": float(w["to"]), "region": int(w["region"]),
                    "n_charges": len(w["voted"]),
                    "text": f"charge states from the decoder: its candidate at "
                            f"{w['from']:.2f} Da, taken by the fit as this form "
                            f"({len(w['voted'])} charge states)"}
    return None


def _prepare_tests(species: list[Species], min_scans: int, names=None,
                   rho_from: str = "differences"):
    """The forms :func:`split_isobaric_forms` and :func:`trim_untracked_forms` test, each with
    its parent's band and errors (:func:`_test_pairs`, strongest parent first, columns before
    forms listed apart, fewest adducts first), and the run's noise read from all of them:
    (prepared, pooled, the noise record)."""
    from .link import _on

    pairs = list(_test_pairs(species, min_scans))
    rank = {id(p): i for i, p in enumerate(sorted(species, key=lambda x: -x.base_intensity))}
    pairs.sort(key=lambda it: (rank.get(id(it[0]), 0), isinstance(it[2], tuple),
                               AdductState.from_label(it[1], names).total))
    prepared = []
    pool_e, pool_s2, pool_m, pool_i = [], [], [], []
    for p, lab, f, sig0, src in pairs:
        apart = isinstance(f, tuple)
        if apart:  # a form reported apart: its trace on the union of the two time axes
            s_form, y = f
            t = np.union1d(p.time, s_form.time)
            f = _on(t, s_form.time, y)
            sig0 = None if sig0 is None else _on(t, s_form.time, np.asarray(sig0, dtype=float))
            base = _on(t, p.time, np.asarray(p.adduct_intensity["base"], dtype=float))
            sig_b0 = p.adduct_sigma.get("base")
            sig_b0 = None if sig_b0 is None else _on(t, p.time, np.asarray(sig_b0, dtype=float))
        else:
            t = p.time
            base = np.asarray(p.adduct_intensity.get("base", np.zeros(t.size)), dtype=float)
            sig_b0 = p.adduct_sigma.get("base")
        if not float(base.max()) > 0 or sig0 is None or np.shape(sig0) != t.shape:
            continue
        band = parent_band(base, sig_b0)
        sig = _fill_sigma(sig0, band, t.shape)
        sig_b = _fill_sigma(sig_b0, band, t.shape)
        if sig is None or np.count_nonzero(band) < 2 * min_scans:
            continue
        # a scan with no error recorded has no reading of the form (a gap of the track of a form
        # reported apart, counted as 0 where it was folded): missing, not a reading of 0
        read = np.asarray(sig0, dtype=float) > 0
        band = band & read
        if np.count_nonzero(band) < 2 * min_scans:
            continue
        e2, s2, m2, i2 = second_differences(f, base, sig, sig_b, band)
        pool_e.append(e2)
        pool_s2.append(s2)
        pool_m.append(m2)
        pool_i.append(i2)
        prepared.append([p, lab, f, src, apart, t, base, band, sig, sig_b, read])
    # the run's noise: the detector's gain and the scans' correlation, read from every form
    # tested (a few dozen scans each); the jitter of each form's share is its own
    pooled = None
    noise_rec = {"parent": None, "form": None, "outcome": "noise", "pooled": None,
                 "n_scans": int(sum(x.size for x in pool_e)), "n_forms": len(prepared),
                 "rho_from": rho_from}
    if pool_e and sum(x.size for x in pool_e) >= 30:
        fits = [noise_model(e2, s2, m2, factor=1.5) if e2.size >= 6 else None
                for e2, s2, m2 in zip(pool_e, pool_s2, pool_m)]
        g0 = float(np.median([x[0] for x in fits if x is not None])) if any(fits) else 1.0
        # the scans' correlation from the forms whose second differences read the run's gain: a
        # form whose share curves from scan to scan (an excess where its parent fades: what the
        # test looks for) reads a gain and a correlation far above the others', and would set
        # the run's correlation, and with it every test's errors, for all
        trim = rho_from != "differences_all"
        rho_d = scan_correlation_each([
            (i2, e2, s2, m2, g0, x[1] if x is not None else 0.0)
            for i2, e2, s2, m2, x in zip(pool_i, pool_e, pool_s2, pool_m, fits)
            if not trim or (x is not None and x[0] <= RHO_GAIN_TRIM * g0)])
        noise_rec.update(gain_raw=g0, rho_differences=rho_d,
                         n_forms_correlation=sum(1 for x in fits if x is not None and (
                             not trim or x[0] <= RHO_GAIN_TRIM * g0)))
        rho = rho_d
        if rho_from == "residuals":
            # the share fits' residuals, read with the gain alone, give the scans' correlation
            series = []
            for _p, _lab, f, _src, _apart, _t, base, band, sig, sig_b, read in prepared:
                use = form_band(f, sig, band, read)
                first = profile_test(f, sig, base, sig_b, use=use, fit_on=band,
                                     pooled=(g0, 0.0, 0.0))
                series.append((np.where(use, first["zres"], 0.0), first["kept"]))
            rho = residual_correlation(series)
            noise_rec["rho_residuals"] = rho
        pooled = _pooled_noise(g0, rho)
        noise_rec.update(pooled=pooled, gain=pooled[0], rho=rho)
    return prepared, pooled, noise_rec


def split_isobaric_forms(species: list[Species], reader=None, z_min: float = MIN_EXCESS_Z,
                         min_scans: int = MIN_BAND_SCANS, log: list | None = None,
                         names=None, library_states=(), min_ratio: float = MIN_EXCESS_RATIO,
                         min_percent: float = MIN_RUN_PERCENT,
                         min_form_share: float = MIN_FORM_SHARE, rho_from: str = "differences",
                         join_forms: bool = True, bound_sources: bool = False,
                         decoder_walks: list | None = None) -> list[Species]:
    """Split the excess of adduct-form traces over their parents' profiles into species.

    For every species (strongest base form first) and each of its adduct forms with per-scan
    errors (:attr:`~lcmsdeconv.core.model.Species.adduct_sigma`) - its adduct columns, fewest
    adducts first, and the species marked as its adduct forms
    (:func:`lcmsdeconv.features.annotate.mark_adduct_forms`) - :func:`profile_test` against the
    species' base form, with the run's noise: the gain pooled over every form tested (the median
    form's) and the scans' correlation read from the second differences of the forms whose gain
    is at most :data:`RHO_GAIN_TRIM` times the run's ("differences"; "differences_all": of every
    form, as first implemented; "residuals": from the share fits' residuals, the
    residual-correlation estimate, which the extended null refuses: it reads the correlation low
    where the share fit takes up slow noise). An excess of ``z_min`` or more, over
    ``min_scans`` scans or more, whose smoothed maximum lies inside the form's scans (not on their
    first or last two: a neighbour's tail entering the window) and that is at least ``min_ratio``
    times what the parent's share predicts over its band (the ratio guard) is fitted to its
    likely sources (:func:`decompose_excess`): species this parent's columns already gave at a
    form with fewer adducts (that part joins them as their form) and co-eluting species whose
    ions reach the column (:func:`reachable`, ``library_states`` the run's adduct states, as
    average-mass shifts; species split from other parents before it among them; that part stays
    in the column, the parent's flags name them; with ``bound_sources``, each source's part is
    bounded by what its form can put into the column, :func:`source_cap`). What no source explains,
    tested again the same way, is a possible species at the form's mass:
    ``reader(parent, form_mass, band, listed, share=...)`` (where given) reads the scans where the
    excess dominates (``listed``: the envelopes listed there, ``(mass, charge states, species
    id)``, of the species eluting there, of their adduct columns and of the species marked as
    their forms). Where it finds an envelope one adduct lighter and taller that none of these
    explains, the excess is that species' form: flagged, not split. Otherwise the excess becomes
    a species of its own if the reader confirms it (its ions above what the parent's form
    predicts, by the chance level read off the listed envelopes, on :data:`CONFIRM_STATES` charge
    states or more that no other listed envelope overlaps and on :data:`CONFIRM_EXPECTED` of the
    states where the form's prediction itself stands above that level; without a reader nothing
    is confirmed or refused), it holds
    ``min_form_share`` of its form or more and
    ``min_percent`` % of the run's listed base forms or more; otherwise it is a candidate, left in
    the form and named in the parent's flags.

    A split species takes its mass as read again on its band (else the form's), its trace from
    the form, a flag naming the form and ``isobaric_with`` (the parent's id, the form's label)
    with ``isobaric_record`` (the form's amount before and after, the test), so that
    :func:`lcmsdeconv.features.annotate.mark_adduct_forms` never makes it that form again; the
    parent's flags name what was split off, and forms folded into the parent that brought the
    column give their share (``split_off`` in their records). With ``join_forms``, it then takes
    its own adduct forms from the parent's other columns where its profile's part there stands
    :data:`JOIN_Z` standard errors (:func:`join_split_forms`, the join of split pieces). Ladder
    steps that depart from independent attachment are recorded (:func:`ladder_steps`), not
    flagged.

    ``log``, when a list is passed, receives a record of the run's noise (outcome "noise") and
    one dict per form tested and per ladder step, with its outcome (:data:`OUTCOMES`). Returns
    the species, the new ones added.
    """
    out = list(species)
    next_id = max((s.id for s in species), default=-1) + 1
    run_total = _listed_total(species)
    scales: dict[int, list[float]] = {}
    made: dict[int, list] = {}
    prepared, pooled, noise_rec = _prepare_tests(species, min_scans, names, rho_from)
    if log is not None:
        log.append(noise_rec)
    tested: list[dict] = []
    for p, lab, f, src, apart, t, base, band, sig, sig_b, read in prepared:
        if not apart:
            f = np.asarray(p.adduct_intensity[lab], dtype=float)
        n = t.size
        # the parent's band, and beyond it where the form itself is seen
        use = form_band(f, sig, band, read)
        first = profile_test(f, sig, base, sig_b, use=use, fit_on=band, pooled=pooled)
        scales.setdefault(id(p), []).append(first["scale"])
        form_amount = _amount(np.clip(f, 0.0, None), t)
        rec = {"parent": p, "form": lab, "z": first["z"], "scale": first["scale"],
               "jitter": first["jitter"], "extra": first["extra"], "r1": first["r1"],
               "band": (float(t[band][0]), float(t[band][-1])), "n": int(np.count_nonzero(use)),
               "apart": apart, "src": src, "outcome": None, "form_amount": form_amount,
               "trace": {"time": t, "form": f.copy(), "model": first["model"],
                         "sigma": first["sigma"], "base": base}}
        tested.append(rec)
        if log is not None:
            log.append(rec)
        if first["z"] < z_min:
            rec["outcome"] = "below"
            continue
        lo, hi = _band(first["resid"], first["i"], first["j"], use)
        rec["excess_band"] = (float(t[lo]), float(t[hi]))
        if hi - lo + 1 < min_scans:
            rec["outcome"] = "short"
            continue
        e = np.zeros(n)
        e[lo:hi + 1] = np.clip(first["resid"][lo:hi + 1], 0.0, None)
        k = int(np.argmax(_smooth(e)))
        rec["excess_apex"] = float(t[k])
        supp = np.flatnonzero(use)
        if k <= supp[0] + 1 or k >= supp[-1] - 1:
            rec["outcome"] = "edge"
            continue
        # the ratio guard: the form's reading over the excess band against what the parent's
        # share predicts there
        model = first["model"]
        ratio = _ratio(f, model, lo, hi)
        rec["ratio"] = ratio
        if ratio < min_ratio:
            rec["outcome"] = "below_ratio"
            continue
        amount = _amount(e, t)
        rec["excess_amount"] = amount
        if not amount > 0:
            rec["outcome"] = "none"
            continue
        state = AdductState.from_label(lab, names)
        col_mass = p.mass + state.avg_mass
        # the excess's likely sources, fitted together: species this parent's columns already
        # gave at a form with fewer adducts (this column then holds their adduct form), and
        # co-eluting species whose ions reach the column (an envelope's flank, a form outside
        # their columns, an in-source fragment's form follow them)
        made_here = []
        if not apart:
            for N, lab_n, _k_n in made.get(id(p), []):
                dlt = _minus(state, AdductState.from_label(lab_n, names), names)
                if dlt is not None:
                    made_here.append((N, dlt.label))
        # (species split earlier in this call among them; this parent's own are made_here's)
        others = [q for q in out if q is not p and q is not src and q.polarity == p.polarity
                  and (q.isobaric_with is None or q.isobaric_with[0] != p.id)
                  and q.time.size > 1 and q.time[0] <= t[k] <= q.time[-1]
                  and reachable(col_mass, q, names, library_states)]
        shares = [_on_axis(t, q) for q in others]
        keep_q = [i for i, y in enumerate(shares) if float(y[lo:hi + 1].max()) > 0]
        others = [others[i] for i in keep_q]
        shares = [shares[i] for i in keep_q]
        # with the decoder's evidence of a species at this column's mass, a co-eluting source
        # takes no more of the excess than its form can put into the column
        decoder_caps = (decoder_walks is not None and bool(others)
                        and _decoder_evidence(decoder_walks, p, lab, apart, float(t[k]), names)
                        is not None)
        if decoder_caps:
            rec["decoder_caps"] = True
        caps = ([source_cap(t, q, col_mass, names, library_states) for q in others]
                if bound_sources or decoder_caps else None)
        resid = np.where(use, first["resid"], 0.0)
        dec = decompose_excess(resid, first["sigma"], use, first["kept"], shares,
                               [N.intensity if not N.adduct_intensity
                                else N.adduct_intensity["base"] for N, _ in made_here],
                               rho=first["rho"], caps=caps)
        rec["z_remainder"] = dec["z"]
        for (N, dl), part in zip(made_here, dec["profiles"]):
            if not float(part.max()) > 0:
                continue
            part = np.clip(part, 0.0, None)
            _give_form(N, p, lab, dl, part, first["sigma"])
            rec.setdefault("joined", []).append((N, dl, _amount(part, t)))
        by = [(q, _amount(np.clip(part, 0.0, None), t)) for q, part in zip(others, dec["shares"])
              if float(part.max()) > 0]
        if by:
            rec["by"] = max(by, key=lambda x: x[1])[0]
            rec["sources"] = by
            p.flags.append(EXPLAINED_FLAG + f"{lab} ("
                           + ", ".join(f"{q.mass:.2f} Da at {q.rt_apex:.2f} min" for q, _ in by)
                           + ")")
        if dec["z"] < z_min:
            rec["outcome"] = "joined" if rec.get("joined") else "explained"
            if rec.get("joined"):
                rec["species"], rec["as_form"] = rec["joined"][0][0], rec["joined"][0][1]
            continue
        # what no source explains: a possible species of its own
        if not apart:
            f = np.asarray(p.adduct_intensity[lab], dtype=float)
        lo, hi = _band(dec["remainder"], dec["i"], dec["j"], use)
        rec["excess_band"] = (float(t[lo]), float(t[hi]))
        if hi - lo + 1 < min_scans:
            rec["outcome"] = "short"
            continue
        e = np.zeros(n)
        e[lo:hi + 1] = np.clip(dec["remainder"][lo:hi + 1], 0.0, None)
        e = np.minimum(e, np.clip(f, 0.0, None))
        k = int(np.argmax(_smooth(e)))
        rec["excess_apex"] = float(t[k])
        if k <= supp[0] + 1 or k >= supp[-1] - 1:
            rec["outcome"] = "edge"
            continue
        # the guard again on what is left: the column less its sources' parts against the share
        attributed = (sum(dec["shares"], np.zeros(n)) + sum(dec["profiles"], np.zeros(n)))
        ratio = _ratio(np.asarray(f, dtype=float) - attributed, model, lo, hi)
        rec["ratio"] = ratio
        if ratio < min_ratio:
            rec["outcome"] = "below_ratio"
            continue
        amount = _amount(e, t)
        rec["excess_amount"] = amount
        if not amount > 0:
            rec["outcome"] = "none"
            continue
        rec["passed"] = True  # what the statistics allow; the reader and the floors decide
        form_mass = p.mass + state.avg_mass
        mass = form_mass
        dom = (e >= 0.5 * np.maximum(f, 1e-12)) & (e > 0)
        if not np.count_nonzero(dom) >= 2:
            dom = e > 0
        span = (float(t[dom][0]), float(t[dom][-1]))
        rec["read_band"] = span
        confirm = None
        if reader is not None:
            # the envelopes listed there - the species eluting there, the parent among them,
            # their adduct columns and the species marked as their forms: a lighter envelope one
            # of them explains is no unlisted species, and their ions are no evidence for the
            # excess (the confirmation reads its chance level off them and does not count a
            # charge state they overlap)
            near = _listed_envelopes(out, t[k], names)
            share_pred = float(np.sum(model[dom]) / max(float(np.sum(base[dom])), 1e-300))
            got = reader(p, form_mass, span, near, share=share_pred) or {}
            if got.get("mass") is not None:
                mass = float(got["mass"])
            if got.get("lighter") is not None:
                # the excess is the adduct form of a species no list holds, one step lighter
                lab_l, m_l, rel = got["lighter"]
                rec["outcome"], rec["lighter"] = "form_of_unlisted", got["lighter"]
                rec["mass"] = mass
                p.flags.append(UNLISTED_FLAG + f"{lab} holds the {lab_l} form of a species at "
                               f"{m_l:.2f} Da ({t[k]:.2f} min, {rel:.1f} times as tall), "
                               "not reported")
                continue
            confirm = got.get("confirm")
        rec["template_mass"], rec["mass"] = form_mass, mass
        share = amount / max(form_amount, 1e-300)
        pct = 100.0 * amount / run_total if run_total > 0 else 0.0
        rec["share_of_form"], rec["percent_of_run"] = share, pct
        rec["confirm"] = confirm
        why = []
        dec_ev = None
        if confirm is not None:
            n_c = int(confirm.get("n", 0))
            expected = {int(z) for z in confirm.get("expected", ())}
            n_e = sum(1 for z in confirm.get("charges", ()) if int(z) in expected)
            if n_c < CONFIRM_STATES:
                # the reader's count falls short: the decoder's own evidence of an envelope at
                # this column's mass confirms in its place
                dec_ev = _decoder_evidence(decoder_walks, p, lab, apart, float(t[k]), names)
                if dec_ev is not None:
                    rec["decoder"] = dec_ev
            if n_c < CONFIRM_STATES and dec_ev is None:
                why.append(f"its ions stand above the form on {n_c} charge state"
                           + ("" if n_c == 1 else "s"))
            elif n_e < ceil(CONFIRM_EXPECTED * len(expected) - 1e-9):
                why.append(f"its ions stand above the form on {n_e} of the {len(expected)} "
                           "charge states the form itself stands out on")
        if share < min_form_share:
            why.append(f"below {100 * min_form_share:g} % of the form")
        if pct < min_percent:
            why.append(f"below {min_percent:g} % of the run")
        if why:
            rec["outcome"], rec["candidate_reason"] = "candidate", "; ".join(why)
            p.flags.append(CANDIDATE_FLAG + f"{lab} form at {mass:.2f} Da, {t[k]:.2f} min "
                           f"(candidate: {pct:.2f} % of the run, {100 * share:.0f} % of the "
                           f"form, z {dec['z']:.1f}; {rec['candidate_reason']})")
            continue
        before = form_amount
        new = Species(
            id=next_id, mass=mass, mass_type="average", polarity=p.polarity,
            compound_class=p.compound_class, time=t.copy(), intensity=e.copy(),
            adduct_intensity={"base": e.copy()},
            charges={z: v * amount / max(p.total_intensity, 1e-12) for z, v in p.charges.items()},
            confirmed_charges=None if p.confirmed_charges is None else set(p.confirmed_charges),
            score=p.score, mass_spread_ppm=0.0, region_id=p.region_id,
            flags=[ISOBARIC_FLAG + f"the {lab} form of {p.mass:.2f} Da: split from it by its "
                   f"elution profile (z {dec['z']:.1f}, apex {t[k]:.2f} min, parent "
                   f"{p.rt_apex:.2f} min, {100 * share:.0f} % of the form, {ratio:.1f} x what "
                   f"its share of the parent predicts; template mass {form_mass:.2f} Da)"
                   + ("" if dec_ev is None else "; " + dec_ev["text"])],
            adduct_sigma={"base": np.where(e > 0, first["sigma"], 0.0)},
            isobaric_with=(p.id, lab),
        )
        new.mono = {"decision": "split"}
        next_id += 1
        if apart:
            keep = np.clip(f - e, 0.0, None)
            idx = np.searchsorted(t, src.time)
            if src.adduct_intensity and "base" in src.adduct_intensity:
                src.adduct_intensity["base"] = keep[idx]
            src.intensity = np.clip(src.intensity - e[idx], 0.0, None)
            src.flags.append(SPLIT_FLAG + f"{mass:.2f} Da at {t[k]:.2f} min")
            after = _amount(keep, t)
        else:
            p.adduct_intensity[lab] = np.clip(f - e, 0.0, None)
            p.intensity = np.clip(p.intensity - e, 0.0, None)
            _take_from_folded(p, lab, amount, new.id)
            made.setdefault(id(p), []).append((new, lab, k))
            after = _amount(p.adduct_intensity[lab], t)
        p.flags.append(SPLIT_FLAG + f"{lab} -> {mass:.2f} Da at {t[k]:.2f} min")
        new.isobaric_record = {"form_amount_before": before, "form_amount_after": after,
                               "parent_mass": float(p.mass), "template_mass": float(form_mass),
                               "z": float(dec["z"]), "z_first": float(first["z"]),
                               "ratio": float(ratio), "apex": float(t[k]),
                               "share_of_form": float(share), "percent_of_run": float(pct),
                               "read_apart": bool(apart),
                               "confirm": confirm}
        if dec_ev is not None:
            new.isobaric_record["decoder"] = dec_ev
        out.append(new)
        rec["outcome"] = "split"
        rec["species"] = new
    if join_forms:
        for p_id, lst in made.items():
            p = next((q for q in species if id(q) == p_id), None)
            if p is None:
                continue
            for N, lab, _k in lst:
                for rec in join_split_forms(p, N, lab, tested, pooled, names, library_states,
                                            species):
                    if log is not None:
                        log.append(rec)
    # ladder steps that depart from independent attachment: recorded, not flagged
    for p in out:
        if p.adduct_form_of is not None or not p.adduct_intensity:
            continue
        sc = scales.get(id(p))
        for v in ladder_steps(p, names, scale=float(np.median(sc)) if sc else 1.0):
            if log is not None:
                log.append({"parent": p, "form": v["form"], "z": v["z"] or 0.0,
                            "outcome": "ladder", "ladder": v, "text": v["text"],
                            "band": (float(p.time[0]), float(p.time[-1]))})
    return out


def _charge_states(q: Species) -> tuple[int, ...]:
    return tuple(sorted(int(z) for z, v in (q.charges or {}).items() if v > 0))


def _listed_envelopes(species: list[Species], t: float, names=None
                      ) -> list[tuple[float, tuple[int, ...], int]]:
    """The envelopes listed at ``t``, as ``(mass, charge states, species id)``: of the species
    eluting there (their time axis spans it), of their adduct columns holding an amount (at the
    species' charge states) and of the species marked as their adduct forms."""
    here = [q for q in species if q.time.size and q.time[0] <= t <= q.time[-1]]
    ids = {q.id for q in here}
    seen = {id(q) for q in here}
    out = []
    for q in here:
        zs = _charge_states(q)
        out.append((float(q.mass), zs, q.id))
        for lab, y in (q.adduct_intensity or {}).items():
            if lab != "base" and float(np.max(y, initial=0.0)) > 0:
                out.append((float(q.mass) + AdductState.from_label(lab, names).avg_mass, zs, q.id))
    out += [(float(q.mass), _charge_states(q), q.id) for q in species
            if q.adduct_form_of in ids and id(q) not in seen]
    return out


def trim_untracked_forms(species: list[Species], factor: float = TRIM_SHARE_FACTOR,
                         noise: float = TRIM_NOISE, min_share: float = TRIM_MIN_SHARE,
                         min_scans: int = MIN_BAND_SCANS, log: list | None = None,
                         names=None) -> list[dict]:
    """Take out of each fitted adduct column the reading that does not follow its species.

    A form's amount follows its parent's scan by scan: its share of the parent's base form
    changes with the parent's height (a saturating adduct's share is up to three times lower at
    the parent's top), not with the time. A column whose reading rises where its parent's base
    form does not holds other ions: the isotope tail or envelope of a stronger species eluting
    nearby, read in the column because its mass lies within that envelope's reach (on the
    public IP-RP runs weak species' fitted forms peaking at the main product's apex, ten to a
    hundred times their parent's share there).

    For each species' fitted adduct column with per-scan errors - not the forms listed apart
    (species of their own) nor a column a folded form brought amount to (the fold judged that
    form co-eluting) - the share is read on the parent's core (the scans where its smoothed base
    form stands at half its top or more, :data:`MIN_BAND_SCANS` of them at least) as the
    column's sum over the base form's there. A scan may hold up to ``factor`` times that share
    of the parent's base form, plus ``noise`` times its reading's error (the template fit's,
    times the run's gain read as :func:`split_isobaric_forms` reads it). Where the readings
    above that hold ``min_share`` of the column's amount or more, they are taken out of the
    column and of the species' trace; less is left as it is (a pure form's noise). This judges
    the size of what departs, not its significance as the split's test does: the split's
    statistic reads each form's scatter from its own share, which a neighbour's ions make
    erratic. What is taken out is attributed to no species; the parent's flags say how much of
    the form it was (:data:`TRIM_FLAG`).

    Returns the run's noise record and one record per column tested (``outcome`` "tracks",
    "short", "folded" or "trimmed"; each with its ``share``, a trimmed one with
    ``amount_before``, ``amount_removed`` and the ``bands`` of scans it was taken from), also
    appended to ``log`` where given."""
    prepared, _pooled, noise_rec = _prepare_tests(species, min_scans, names)
    gain = float(noise_rec.get("gain_raw") or 1.0)
    recs = [noise_rec]
    for p, lab, _f, _src, apart, t, base, _band, sig, _sig_b, read in prepared:
        if apart:
            continue
        rec = {"parent": p, "form": lab, "outcome": "tracks", "bands": []}
        recs.append(rec)
        if any(float(r.labels.get(lab, 0.0)) > 0 for r in p.folded_forms):
            rec["outcome"] = "folded"
            continue
        f = np.asarray(p.adduct_intensity[lab], dtype=float)
        b = np.clip(base, 0.0, None)
        bs = _smooth(b)
        core = read & (bs >= 0.5 * float(bs.max()))
        if np.count_nonzero(core) < min_scans or not float(b[core].sum()) > 0:
            rec["outcome"] = "short"
            continue
        share = max(float(np.clip(f[core], 0.0, None).sum() / b[core].sum()), 0.0)
        rec["share"] = share
        allowed = factor * share * b + noise * np.sqrt(gain) * sig
        cut = np.where(read, np.clip(f - allowed, 0.0, None), 0.0)
        before = _amount(np.clip(f, 0.0, None), t)
        removed = _amount(cut, t)
        rec["amount_before"], rec["amount_above"] = before, removed
        if not before > 0 or removed < min_share * before:
            continue
        on = np.flatnonzero(cut > 0)
        dt = np.gradient(t) if t.size > 1 else np.ones(1)
        rec["bands"] = [{"start": float(t[r[0]]), "end": float(t[r[-1]]),
                         "amount": float(np.sum(cut[r] * dt[r]))}
                        for r in np.split(on, np.flatnonzero(np.diff(on) > 1) + 1) if r.size]
        p.adduct_intensity[lab] = f - cut
        p.intensity = np.clip(p.intensity - cut, 0.0, None)
        rec.update(outcome="trimmed", amount_removed=removed)
        where = ", ".join(f"{x['start']:.2f}-{x['end']:.2f} min" for x in rec["bands"]
                          if x["end"] - x["start"] > 0) or "single scans"
        p.flags.append(TRIM_FLAG + f"{lab}, {100.0 * removed / before:.0f} % of it ({where})")
    if log is not None:
        log.extend(recs)
    return recs


def _ratio(f: np.ndarray, model: np.ndarray, lo: int, hi: int) -> float:
    """The form's reading over the scans ``lo..hi`` over what the parent's share predicts there
    (infinite where it predicts nothing)."""
    num = float(np.sum(np.clip(f[lo:hi + 1], 0.0, None)))
    den = float(np.sum(np.clip(model[lo:hi + 1], 0.0, None)))
    return num / den if den > 0 else float("inf")


def _give_form(N: Species, p: Species, lab: str, dl: str, part: np.ndarray,
               sigma: np.ndarray) -> None:
    """``part`` of ``p``'s column ``lab`` becomes split species ``N``'s adduct form ``dl``."""
    if not N.adduct_intensity:
        N.adduct_intensity = {"base": N.intensity.copy()}
    n = N.intensity.size
    N.adduct_intensity[dl] = N.adduct_intensity.get(dl, np.zeros(n)) + part
    N.adduct_sigma[dl] = np.where(part > 0, sigma, 0.0)
    N.intensity = N.intensity + part
    p.adduct_intensity[lab] = np.clip(p.adduct_intensity[lab] - part, 0.0, None)
    p.intensity = np.clip(p.intensity - part, 0.0, None)
    N.isobaric_record.setdefault("forms_joined", []).append(
        {"form": dl, "from": lab, "amount": float(_amount(part, p.time))})


def join_split_forms(p: Species, N: Species, lab: str, tested: list[dict], pooled, names=None,
                     library_states=(), species=()) -> list[dict]:
    """The join of split pieces: species ``N``, split from ``p``'s column ``lab``, takes its
    own adduct forms from ``p``'s columns ``lab + X``: each such column is fitted with ``p``'s
    share (:func:`tracking_columns`), the co-eluting species whose ions reach it as shares of
    theirs, and ``N``'s profile, and ``N`` takes the part of its profile that stands
    :data:`JOIN_Z` standard errors (an amount of known profile needs a weaker bar than a
    discovery). A column whose own test joined or split something is left as it is. Returns a
    record per column joined (outcome "joined")."""
    out = []
    st = AdductState.from_label(lab, names)
    done = {r["form"] for r in tested if r.get("parent") is p
            and r.get("outcome") in ("joined", "split", "candidate", "form_of_unlisted")}
    t = p.time
    base = np.asarray(p.adduct_intensity.get("base", np.zeros(t.size)), dtype=float)
    prof = np.asarray(N.adduct_intensity.get("base", N.intensity), dtype=float)
    if not float(prof.max()) > 0 or not float(base.max()) > 0:
        return out
    g0 = pooled[0] if pooled is not None else 1.0
    for lab2 in [k for k in list(p.adduct_intensity) if k not in ("base", lab)]:
        if lab2 in done:
            continue
        st2 = AdductState.from_label(lab2, names)
        dl = _minus(st2, st, names)
        if dl is None:
            continue
        f2 = np.asarray(p.adduct_intensity[lab2], dtype=float)
        sig0 = p.adduct_sigma.get(lab2)
        if sig0 is None or np.shape(sig0) != t.shape:
            continue
        read = np.asarray(sig0) > 0
        band = parent_band(base, p.adduct_sigma.get("base")) & read
        sig = _fill_sigma(sig0, band, t.shape)
        if sig is None:
            continue
        use = form_band(f2, sig, band, read)
        if np.count_nonzero(use & (prof > 0)) < MIN_BAND_SCANS:
            continue
        sig_b = _fill_sigma(p.adduct_sigma.get("base"), band, t.shape)
        e2, s2, m2, _i = second_differences(f2, base, sig, sig_b, band)
        c = _jitter_given_gain(e2, s2, m2, g0, factor=1.5) if e2.size >= 6 else 0.0
        col_mass = p.mass + st2.avg_mass
        srcs = [q for q in species if q is not p and q is not N and q.polarity == p.polarity
                and q.isobaric_with is None and q.time.size > 1
                and reachable(col_mass, q, names, library_states)]
        cols = list(tracking_columns(base))
        for q in srcs:
            y = _on_axis(t, q)
            if float(y[use].max(initial=0.0)) > 0:
                cols += tracking_columns(y)
        cols.append(prof)
        X = np.stack(cols, axis=1)
        share0 = float(np.sum(f2[use])) / max(float(np.sum(base[use])), 1e-300)
        v = g0 * _effective_var(sig, sig_b, np.full(t.size, max(share0, 0.0))) + (c * f2) ** 2
        w = 1.0 / np.sqrt(np.maximum(v, 1e-300))
        A = X[use] * w[use, None]
        coef, _ = nnls(A, f2[use] * w[use])
        beta = float(coef[-1])
        if not beta > 0:
            continue
        act = np.flatnonzero(coef > 0)
        G = A[:, act].T @ A[:, act]
        try:
            cov = np.linalg.inv(G + 1e-10 * float(np.trace(G)) / act.size * np.eye(act.size))
        except np.linalg.LinAlgError:
            continue
        j = int(np.flatnonzero(act == X.shape[1] - 1)[0])
        se = float(np.sqrt(max(cov[j, j], 0.0)))
        zb = beta / se if se > 0 else 0.0
        if zb < JOIN_Z:
            continue
        part = np.minimum(beta * prof, np.clip(f2, 0.0, None))
        part[~use] = 0.0
        if not float(part.max()) > 0:
            continue
        _give_form(N, p, lab2, dl.label, part, np.sqrt(v))
        _take_from_folded(p, lab2, _amount(part, t), N.id)
        out.append({"parent": p, "form": lab2, "z": zb, "outcome": "joined", "species": N,
                    "as_form": dl.label, "excess_amount": _amount(part, t),
                    "joined": [(N, dl.label, _amount(part, t))],
                    "band": (float(t[use][0]), float(t[use][-1])), "apart": False,
                    "form_amount": _amount(np.clip(f2, 0.0, None), t), "by_profile": True})
    return out


def source_cap(t: np.ndarray, q: Species, column_mass: float, names=None, library_states=()
               ) -> np.ndarray | None:
    """What a co-eluting species ``q`` can put into a column at ``column_mass``, scan by scan:
    its form nearest the column (its base form or a fitted column; or, for an adduct state it has
    no column for, its base form times the steps its own ladder measures) times the
    least-squares projection of that form's envelope onto the column's, ``exp(-d² / 4 s²)`` for
    envelopes of sigma ``s`` whose centres lie ``d`` apart. None where none of its forms reaches
    the column."""
    hit = _reach_shift(column_mass, q, names, library_states)
    if hit is None:
        return None
    key, dist = hit
    s = _envelope_sigma(column_mass, q.compound_class)
    overlap = float(np.exp(-dist ** 2 / (4.0 * s ** 2))) if s > 0 else 1.0
    if isinstance(key, str):
        y = _on_axis(t, q, key)
    else:
        from .link import _single_steps

        steps = _single_steps(q)
        pred = max(steps.values()) if steps else 0.0
        y = _on_axis(t, q) * pred
    return overlap * y


def checks(log: list, run_total: float | None = None) -> list[dict]:
    """The run's ``adduct_profile_checks``: every test of :func:`split_isobaric_forms`' log whose
    outcome is not "below" (and every ladder step), as plain dicts: the parent (id, mass), the
    form, how it was read ("column": the parent's adduct column, its fitted and folded forms;
    "apart": a species marked as its form), the statistic, the ratio guard, the outcome and what
    it means, the excess band and amount, and where it applies the mass read again, the
    confirmation's charge states, the species split or joined and the sources the excess was
    attributed to."""
    rows = []
    for r in log:
        outcome = r.get("outcome")
        if r.get("form") is None or outcome in (None, "below"):
            continue
        p = r.get("parent")
        row = {"parent": getattr(p, "id", None),
               "parent_mass": float(p.mass) if p is not None else None,
               "form": r.get("form"), "outcome": outcome, "meaning": OUTCOMES.get(outcome, "")}
        if outcome == "ladder":
            v = r.get("ladder") or {}
            row.update(text=r.get("text"), below=v.get("below"), factor=v.get("factor"),
                       z=v.get("z"))
            rows.append(row)
            continue
        row.update(read=("apart" if r.get("apart") else "column"), z=_f(r.get("z")),
                   z_remainder=_f(r.get("z_remainder")), ratio=_f(r.get("ratio")),
                   band=_pair(r.get("band")), excess_band=_pair(r.get("excess_band")),
                   excess_apex=_f(r.get("excess_apex")), excess_amount=_f(r.get("excess_amount")),
                   form_amount=_f(r.get("form_amount")))
        if r.get("mass") is not None:
            row["mass"] = _f(r.get("mass"))
            row["template_mass"] = _f(r.get("template_mass"))
        if r.get("percent_of_run") is not None:
            row["percent_of_run"] = _f(r.get("percent_of_run"))
            row["share_of_form"] = _f(r.get("share_of_form"))
        if r.get("candidate_reason"):
            row["candidate_reason"] = r["candidate_reason"]
        if r.get("decoder"):
            row["decoder_evidence"] = r["decoder"]
        if r.get("decoder_caps"):
            row["decoder_caps"] = True
        if "confirm" in r:
            c = r.get("confirm")
            row["confirmation"] = (None if c is None
                                   else {"charge_states": [int(z) for z in c.get("charges", [])],
                                         "n": int(c.get("n", 0)),
                                         "expected": [int(z) for z in c.get("expected", [])],
                                         "level": {str(int(z)): round(float(v), 2)
                                                   for z, v in (c.get("level") or {}).items()},
                                         "overlapped": [int(z)
                                                        for z in c.get("overlapped", [])]})
        sp = r.get("species")
        if sp is not None:
            row["species"] = int(sp.id)
            row["species_mass"] = float(sp.mass)
        if r.get("as_form"):
            row["as_form"] = r["as_form"]
        if r.get("lighter") is not None:
            lab_l, m_l, rel = r["lighter"]
            row["lighter"] = {"form": lab_l, "mass": float(m_l), "height_ratio": float(rel)}
        if r.get("sources"):
            row["sources"] = [{"species": int(q.id), "mass": float(q.mass),
                               "amount": float(a)} for q, a in r["sources"]]
        rows.append(row)
    return rows


def noise_block(log: list) -> dict | None:
    """results.json's ``noise``: the run's gain (after the scans' correlation) and scan
    correlation as the profile tests read them, where they read it from, and over how many
    forms and scans."""
    rec = next((r for r in log if r.get("outcome") == "noise"), None)
    if rec is None:
        return None
    out = {"gain": _f(rec.get("gain")), "scan_correlation": _f(rec.get("rho")),
           "scan_correlation_from": rec.get("rho_from"),
           "gain_before_correlation": _f(rec.get("gain_raw")),
           "scan_correlation_differences": _f(rec.get("rho_differences")),
           "n_forms": int(rec.get("n_forms") or 0), "n_scans": int(rec.get("n_scans") or 0)}
    if rec.get("rho_residuals") is not None:
        out["scan_correlation_residuals"] = _f(rec.get("rho_residuals"))
    return out


def _f(v):
    if v is None:
        return None
    v = float(v)
    return v if np.isfinite(v) else None


def _pair(v):
    return None if v is None else [float(v[0]), float(v[1])]
