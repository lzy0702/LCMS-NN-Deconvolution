"""Chromatographic peak integration with Agilent-CDS-style integration events.

Detection follows the classical bunched-and-smoothed derivative approach: the signal is
bunched to roughly a dozen points across the expected peak width, the first derivative is
compared with a slope-sensitivity threshold to mark peak starts and ends, apexes are the
downward zero crossings, and the baseline is built from the baseline points that detection
leaves behind. Timed events then override that construction the way an analyst would.

Baseline codes follow the usual two-letter convention: first letter for the peak start,
second for the end, ``B`` baseline, ``V`` valley, ``P`` penetrated, ``T`` tangent-skimmed,
``M`` manual, ``S`` shoulder, ``F`` forced/solvent.
"""

from __future__ import annotations

import numpy as np

from ..core._compat import trapezoid
from ..core.model import Chromatogram, Peak, PeakTable
from .events import build_schedule


def _trace_noise(y) -> float:
    """The trace's point noise: the robust spread of its first differences
    (:func:`lcmsdeconv.features.regions._trace_noise`)."""
    from ..features.regions import _trace_noise as noise

    return noise(y)


def _choice(settings, key: str) -> str:
    """An integration keyword setting as processing reads it (an unknown value: the default)."""
    from ..core.method import INTEGRATION_CHOICES, choice_read

    return choice_read(getattr(settings, key, None), INTEGRATION_CHOICES[key])


def _bunch_and_smooth(y: np.ndarray, points_per_peak: float) -> np.ndarray:
    """Light smoothing scaled to the expected peak width (never wider than the peak)."""
    if y.size < 5:
        return y.astype(float)
    win = int(max(3, min(round(points_per_peak / 4.0), (y.size - 1) // 2)))
    if win % 2 == 0:
        win += 1
    if win <= 3:
        return y.astype(float)
    kernel = np.ones(win) / win
    pad = win // 2
    padded = np.pad(y.astype(float), pad, mode="edge")
    return np.convolve(padded, kernel, mode="valid")


def _auto_slope_sensitivity(dy: np.ndarray) -> float:
    """Derive a slope threshold from the noise of the derivative when none is given."""
    d = dy[np.isfinite(dy)]
    if d.size < 8:
        return 0.0
    mad = np.median(np.abs(d - np.median(d)))
    return float(5.0 * 1.4826 * mad)


#: ``slope_noise: blocks``: the block length (minutes) and the quantile of the blocks' derivative
#: noise that set the automatic slope threshold
NOISE_BLOCK_MIN = 1.0
NOISE_BLOCK_QUANTILE = 50.0


def _auto_slope_sensitivity_blocks(t: np.ndarray, dy: np.ndarray) -> float:
    """:func:`_auto_slope_sensitivity` read on the quiet part of the trace: five robust standard
    deviations of the derivative, the deviation taken per block of ``NOISE_BLOCK_MIN`` minutes and
    its median (``NOISE_BLOCK_QUANTILE``) over the blocks, so that the void, a column wash or a
    crowded stretch of peaks inside the integrated span do not raise it."""
    ok = np.isfinite(dy)
    t, dy = t[ok], dy[ok]
    if t.size < 8:
        return 0.0
    edges = np.arange(t[0], t[-1] + NOISE_BLOCK_MIN, NOISE_BLOCK_MIN)
    spreads = []
    for a, b in zip(edges[:-1], edges[1:]):
        d = dy[(t >= a) & (t < b)]
        if d.size >= 8:
            spreads.append(float(np.median(np.abs(d - np.median(d)))))
    if not spreads:
        return _auto_slope_sensitivity(dy)
    return float(5.0 * 1.4826 * np.percentile(spreads, NOISE_BLOCK_QUANTILE))


#: ``derivative: savgol``: the Savitzky-Golay window (peak widths) and polynomial order
SAVGOL_WINDOW_WIDTHS = 0.5
SAVGOL_ORDER = 2


def _smoothed_and_slope(t, y, settings, peak_width):
    """The smoothed trace and its derivative that detection reads: the trace averaged over a
    quarter of a peak width ("bunched") and its point-to-point gradient (``derivative: bunched``,
    as in 0.1.2); for ``derivative: savgol``, the same smoothed trace and the Savitzky-Golay
    derivative of the trace (order :data:`SAVGOL_ORDER`, over :data:`SAVGOL_WINDOW_WIDTHS` peak
    widths: an odd number of points, at least 5; the bunched derivative where the trace is
    shorter than that)."""
    dt = float(np.median(np.diff(t))) or 1e-6
    ppp = max(4.0, peak_width / dt)
    ys = _bunch_and_smooth(y, ppp)
    if _choice(settings, "derivative") == "savgol":
        n = max(5, int(round(SAVGOL_WINDOW_WIDTHS * peak_width / dt)) | 1)
        if n <= y.size:
            from scipy.signal import savgol_filter

            return ys, savgol_filter(np.asarray(y, dtype=float), n, SAVGOL_ORDER, deriv=1,
                                     delta=dt, mode="interp")
    return ys, np.gradient(ys, t)


def _slope_threshold(t, dy, settings) -> float:
    """The slope threshold in use: ``slope_sensitivity`` where above 0 (set by hand, in the
    trace's units per minute), else read from the derivative's noise (``slope_noise``: the whole
    span, or the median one-minute block)."""
    slope_thr = float(settings.slope_sensitivity)
    if slope_thr <= 0:
        if _choice(settings, "slope_noise") == "blocks":
            slope_thr = _auto_slope_sensitivity_blocks(t, dy)
        else:
            slope_thr = _auto_slope_sensitivity(dy)
    if slope_thr <= 0:
        slope_thr = 1e-12
    return slope_thr


def integrate_chromatogram(chrom: Chromatogram, settings, name: str | None = None) -> PeakTable:
    """Integrate one signal and return its peak table."""
    t = np.asarray(chrom.time, dtype=float)
    y = np.asarray(chrom.intensity, dtype=float)
    if t.size < 5:
        return PeakTable([], name or chrom.name, settings.area_unit)
    order = np.argsort(t)
    t, y = t[order], y[order]

    sched = build_schedule(t, settings)
    dt = float(np.median(np.diff(t))) or 1e-6
    peak_width = max(float(settings.peak_width), 3 * dt)

    ys, dy = _smoothed_and_slope(t, y, settings, peak_width)
    slope_thr = _slope_threshold(t, dy, settings)

    if _choice(settings, "peak_end") == "settled":
        starts, apexes, ends, valleys = _detect_settled(t, ys, dy, slope_thr, sched, peak_width)
    else:
        starts, apexes, ends, valleys = _detect(t, ys, dy, slope_thr, sched, peak_width)
    if not starts:
        return PeakTable([], name or chrom.name, settings.area_unit)
    marks = hints = None
    if _choice(settings, "shoulders") in ("drop", "tangent"):
        starts, apexes, ends, valleys, marks, hints = _split_shoulders(
            t, ys, dy, slope_thr, starts, apexes, ends, valleys, peak_width)

    peaks = _build_peaks(t, y, ys, starts, apexes, ends, valleys, sched, settings, marks, hints)
    peaks = _apply_peak_sum_slices(t, y, peaks, sched, settings)
    snr = float(getattr(settings, "height_snr_reject", 0.0) or 0.0)
    peaks = _apply_rejects(peaks, settings, _trace_noise(y) if snr > 0 else 0.0)
    table = PeakTable(peaks, name or chrom.name, settings.area_unit)
    table.update_area_pct()
    for i, p in enumerate(table.peaks):
        p.id = i + 1
    return table


#: the UV integration warns where the slope threshold in use exceeds this many times the trace's
#: noise-based threshold (the blocks estimate), or where it yields one peak although the trace
#: holds more than one resolved maximum above this many times its point noise (and above
#: WARNING_FLOOR_MARGIN times the smallest peak a threshold read from that noise integrates)
SLOPE_WARNING_FACTOR = 10.0
#: a resolved maximum counts towards the second warning only where it is this many times taller
#: than the smallest peak (as wide as the method's peak width) that a slope threshold read from
#: the trace's point noise integrates: one under that is missed by any noise-based threshold
WARNING_FLOOR_MARGIN = 2.0
#: a Gaussian peak's steepest slope is this many times its height over its width at half height
_MAX_SLOPE_PER_HEIGHT_FWHM = 1.4284
#: a trace whose highest maximum is at least this share of the trace's span wide at half its
#: height (prominence) is one band without baseline (a short excerpt): the third warning
ONE_BAND_SHARE = 0.2


def _noise_detection_floor(t: np.ndarray, settings, peak_width: float, noise: float) -> float:
    """The smallest peak (its height; a Gaussian as wide at half height as ``peak_width``) that a
    slope threshold read from white noise of ``noise`` (the trace's point noise) integrates: five
    standard deviations of that noise's derivative as detection reads it (as
    :func:`_auto_slope_sensitivity`; the response of :func:`_smoothed_and_slope` to one point),
    over a Gaussian's steepest slope per height. The point noise holds no peak, even on a trace
    that is all peak, where the derivative's own spread does."""
    impulse = np.zeros(t.size)
    impulse[t.size // 2] = 1.0
    _ys, response = _smoothed_and_slope(t, impulse, settings, peak_width)
    sd = noise * float(np.sqrt(np.sum(response * response)))
    return 5.0 * sd * peak_width / _MAX_SLOPE_PER_HEIGHT_FWHM


def integration_warnings(chrom: Chromatogram, settings, table: PeakTable,
                         key: str = "integration.uv") -> list[str]:
    """What a trace's integration should warn of (every UV method; a warning, nothing changes):
    (i) a slope threshold in use above :data:`SLOPE_WARNING_FACTOR` times what the trace's noise
    needs (the blocks estimate of :func:`_auto_slope_sensitivity_blocks`): a threshold in the
    trace's units per minute set for another unit or scale leaves the smaller peaks out; (ii) no
    integrated peak, or one, although the trace holds more resolved maxima (prominence) above
    :data:`SLOPE_WARNING_FACTOR` times its point noise and above :data:`WARNING_FLOOR_MARGIN`
    times the smallest peak a threshold read from that noise integrates
    (:func:`_noise_detection_floor`): a noise-based threshold read on a trace that is all peak,
    without baseline, is too high, where a maximum under that floor is missed by any noise-based
    threshold; (iii) where (ii) is not given: no integrated peak with the slope threshold read
    from the trace's noise (``slope_sensitivity`` 0), although the trace is one band, its highest
    maximum more than :data:`SLOPE_WARNING_FACTOR` times its point noise above its sides and at
    least :data:`ONE_BAND_SHARE` of the trace's span wide at half that height: a trace without
    baseline (a short excerpt sampled coarsely, on which the band also inflates the point noise
    that (ii) reads). Only the span the integration reads (the chromatogram as passed)."""
    from scipy.signal import find_peaks, peak_widths

    t = np.asarray(chrom.time, dtype=float)
    y = np.asarray(chrom.intensity, dtype=float)
    if t.size < 16:
        return []
    order = np.argsort(t)
    t, y = t[order], y[order]
    dt = float(np.median(np.diff(t))) or 1e-6
    peak_width = max(float(settings.peak_width), 3 * dt)
    ys, dy = _smoothed_and_slope(t, y, settings, peak_width)
    used = _slope_threshold(t, dy, settings)
    needed = _auto_slope_sensitivity_blocks(t, dy)
    unit = getattr(chrom, "unit", "") or ""
    out = []
    if needed > 0 and used > SLOPE_WARNING_FACTOR * needed:
        floor = used * peak_width / _MAX_SLOPE_PER_HEIGHT_FWHM
        out.append(f"the {chrom.name} integration's slope threshold ({used:.4g} per min) is "
                   f"{used / needed:.0f} x what the trace's noise needs: peaks under about "
                   f"{floor:.3g} {unit} (at the method's peak width) are not integrated; set "
                   f"{key}.slope_sensitivity: 0 with slope_noise: blocks, or check the trace's "
                   "units".replace("  ", " "))
    noise = _trace_noise(y)
    if len(table) <= 1 and noise > 0:
        floor = WARNING_FLOOR_MARGIN * _noise_detection_floor(t, settings, peak_width, noise)
        maxima, _ = find_peaks(ys, prominence=max(SLOPE_WARNING_FACTOR * noise, floor))
        if maxima.size > len(table):
            found = "one peak" if len(table) else "no peak"
            held = f"{maxima.size} resolved maxima" if maxima.size > 1 else "a resolved maximum"
            out.append(f"the {chrom.name} integration found {found} although the trace holds "
                       f"{held} that a slope threshold read from its noise integrates (above "
                       f"{SLOPE_WARNING_FACTOR:g} x its noise and {floor:.3g} {unit}): check "
                       f"{key}.slope_sensitivity and peak_width (0 reads the slope threshold "
                       "from the trace's noise, which needs some baseline in the trace; a "
                       "number above 0 sets it by hand)".replace("  ", " "))
            return out
    if len(table) == 0 and noise > 0 and float(settings.slope_sensitivity) <= 0:
        tops, props = find_peaks(ys, prominence=SLOPE_WARNING_FACTOR * noise)
        span = float(t[-1] - t[0])
        if tops.size and span > 0:
            i = int(np.argmax(props["prominences"]))
            width = float(peak_widths(ys, tops[i:i + 1], rel_height=0.5)[0][0]) * dt
            if width >= ONE_BAND_SHARE * span:
                out.append(f"no peak was integrated on the {chrom.name} trace with the slope "
                           f"threshold read from its noise, although the trace is one band "
                           f"({width:.2f} of its {span:.2f} min wide at half height, "
                           f"{props['prominences'][i] / noise:.0f} x its point noise): a trace "
                           "without baseline (a short excerpt) reads its noise off the band; set "
                           f"{key}.slope_sensitivity by hand (a number above 0, in the trace's "
                           "units per minute)")
    return out


def _detect(t, ys, dy, slope_thr, sched, peak_width):
    """State machine over the derivative: returns start/apex/end indices and valley flags."""
    n = t.size
    apexes: list[int] = []
    ends: list[int] = []
    valleys: list[tuple[bool, bool]] = []  # (start_is_valley, end_is_valley)

    i = 1
    in_peak = False
    apex = 0
    start_valley = False
    min_pts = max(2, int(round(peak_width / max(np.median(np.diff(t)), 1e-9) / 8)))
    while i < n - 1:
        on = sched.is_on(t[i])
        if not on:
            if in_peak:
                ends.append(i)
                apexes.append(apex)
                valleys.append((start_valley, False))
                in_peak = False
            i += 1
            continue
        if not in_peak:
            if dy[i] > slope_thr:
                in_peak = True
                apex = i
                start_valley = False
            i += 1
            continue
        # inside a peak
        if ys[i] > ys[apex]:
            apex = i
        going_up_again = dy[i] > slope_thr
        settled = abs(dy[i]) <= slope_thr
        if i > apex + min_pts and going_up_again:
            # valley: a new peak starts before the signal returns to baseline
            v = int(apex + np.argmin(ys[apex:i + 1]))
            ends.append(v)
            apexes.append(apex)
            valleys.append((start_valley, True))
            start_valley = True
            apex = i
            i += 1
            continue
        if i > apex + min_pts and settled and dy[i] >= -slope_thr:
            ends.append(i)
            apexes.append(apex)
            valleys.append((start_valley, False))
            in_peak = False
            i += 1
            continue
        i += 1
    if in_peak:
        ends.append(n - 1)
        apexes.append(apex)
        valleys.append((start_valley, False))
    # rebuild the starts list consistently with valley splits
    out_starts: list[int] = []
    cursor = None
    for k in range(len(ends)):
        if k == 0 or not valleys[k][0]:
            cursor = _find_start(ys, ends[k], apexes[k], out_starts)
        else:
            cursor = ends[k - 1]
        out_starts.append(cursor)
    return out_starts, apexes, ends, valleys


def _find_start(ys, end_idx, apex_idx, previous_starts):
    j = apex_idx
    lower = previous_starts[-1] if previous_starts else 0
    while j > lower and ys[j - 1] <= ys[j]:
        j -= 1
    return j


#: ``peak_end: settled``: the slope must stay within the threshold for this share of the peak width
#: before a peak ends (a trace that leaves the band again before that has passed a valley or a step)
SETTLE_FRACTION = 1.0


def _detect_settled(t, ys, dy, slope_thr, sched, peak_width):
    """:func:`_detect` with Agilent's end rule (``peak_end: settled``).

    After the apex, a slope within the threshold ends the peak only where it stays there for one
    peak width (``SETTLE_FRACTION``; the trace has settled on its baseline: a stretch shorter than
    a peak between two peaks is a plateau inside their cluster). A trace that rises again before
    that has passed a valley: the lowest point between is a drop line and the peaks form one
    cluster under one baseline. A trace that falls on again (a step on a tail) stays in the peak.
    A peak's start is the foot of the monotone rise before its apex, never before the previous
    peak's end.
    """
    n = t.size
    dtm = max(float(np.median(np.diff(t))), 1e-9)
    min_pts = max(2, int(round(peak_width / dtm / 8)))
    settle = max(min_pts, int(round(SETTLE_FRACTION * peak_width / dtm)))
    apexes: list[int] = []
    ends: list[int] = []
    valleys: list[tuple[bool, bool]] = []
    i = 1
    in_peak = False
    apex = 0
    start_valley = False
    while i < n - 1:
        if not sched.is_on(t[i]):
            if in_peak:
                ends.append(i)
                apexes.append(apex)
                valleys.append((start_valley, False))
                in_peak = False
            i += 1
            continue
        if not in_peak:
            if dy[i] > slope_thr:
                in_peak, apex, start_valley = True, i, False
            i += 1
            continue
        if ys[i] > ys[apex]:
            apex = i
        if i > apex + min_pts:
            if dy[i] > slope_thr:
                v = int(apex + np.argmin(ys[apex:i + 1]))
                ends.append(v)
                apexes.append(apex)
                valleys.append((start_valley, True))
                start_valley = True
                apex = i
                i += 1
                continue
            if abs(dy[i]) <= slope_thr:
                j = i
                while j < n - 1 and j - i < settle and abs(dy[j]) <= slope_thr and sched.is_on(t[j]):
                    j += 1
                if j - i >= settle or j >= n - 1 or not sched.is_on(t[j]):
                    ends.append(i)
                    apexes.append(apex)
                    valleys.append((start_valley, False))
                    in_peak = False
                    i += 1
                    continue
                i = j  # left the band before settling: rising (a valley) or falling on
                continue
        i += 1
    if in_peak:
        ends.append(n - 1)
        apexes.append(apex)
        valleys.append((start_valley, False))
    starts: list[int] = []
    for k in range(len(ends)):
        if k > 0 and valleys[k][0]:
            starts.append(ends[k - 1])
            continue
        j = apexes[k]
        lower = ends[k - 1] if k > 0 else 0
        while j > lower and ys[j - 1] <= ys[j]:
            j -= 1
        starts.append(j)
    return starts, apexes, ends, valleys


def _shoulder_points(dy, lo, hi, thr, rising):
    """Shoulder drop points on one flank, ``dy[lo:hi + 1]``: on a falling flank (``rising`` False)
    a shoulder is where the slope, still negative, turns less steep by at least ``thr`` and then
    steeper again by at least ``thr`` (a local maximum of the slope with that hysteresis on both
    sides); on a rising flank, the mirror image. Returns the indices of those slope extrema."""
    sgn = 1.0 if rising else -1.0
    d = sgn * dy  # the flank's steepness: positive, larger is steeper
    out: list[int] = []
    best = -np.inf  # steepest so far
    cand = None  # index of the least steep point since the slope eased by thr
    for j in range(lo, hi + 1):
        v = d[j]
        if cand is None:
            if v > best:
                best = v
            elif v < best - thr:
                cand = j
        else:
            if v < d[cand]:
                cand = j
            elif v > d[cand] + thr:
                out.append(cand)
                best, cand = v, None
    return out


def _split_shoulders(t, ys, dy, thr, starts, apexes, ends, valleys, peak_width):
    """Split detected peaks at shoulders (``shoulders: drop``; ``tangent`` is read as drop): drop
    lines at the shoulder points of :func:`_shoulder_points` on both flanks. The pieces stay in
    their peak's cluster (one baseline); a shoulder piece's apex is the point of strongest
    downward curvature in it. Returns the new lists plus ``marks`` (the code letter of each
    piece's start and end: "S" at a shoulder drop) and ``hints`` (an apex index for shoulder
    pieces, else None)."""
    dtm = max(float(np.median(np.diff(t))), 1e-9)
    min_pts = max(2, int(round(peak_width / dtm / 8)))
    d2 = np.gradient(dy, t)
    o_s, o_a, o_e, o_v, o_m, o_h = [], [], [], [], [], []
    for k in range(len(ends)):
        s, a, e = starts[k], apexes[k], ends[k]
        sv, ev = valleys[k]
        m0, m1 = ("V" if sv else "B"), ("V" if ev else "B")
        front = [q for q in _shoulder_points(dy, s, a, thr, True)
                 if q - s >= min_pts and a - q >= min_pts]
        rear = [q for q in _shoulder_points(dy, a, e, thr, False)
                if q - a >= min_pts and e - q >= min_pts]
        bounds = [s] + front + rear + [e]
        main_at = len(front)
        for p in range(len(bounds) - 1):
            ps, pe = bounds[p], bounds[p + 1]
            if p == main_at:
                pa, hint = a, None
            else:
                pa = hint = int(ps + np.argmin(d2[ps:pe + 1]))
            o_s.append(ps)
            o_a.append(pa)
            o_e.append(pe)
            o_v.append((sv if p == 0 else True, ev if p == len(bounds) - 2 else True))
            o_m.append((m0 if p == 0 else "S", m1 if p == len(bounds) - 2 else "S"))
            o_h.append(hint)
    return o_s, o_a, o_e, o_v, o_m, o_h


def _baseline_level(t, y, idx, sched):
    for a, b in sched.baseline_hold:
        if a <= t[idx] <= b:
            k = int(np.searchsorted(t, a))
            return float(y[min(k, y.size - 1)])
    return float(y[idx])


def _build_peaks(t, y, ys, starts, apexes, ends, valleys, sched, settings, marks=None,
                 hints=None) -> list[Peak]:
    """Integrate detected peaks, grouping valley-joined peaks under a common baseline.

    Peaks that are not baseline-resolved form a cluster: one baseline is drawn from the start
    of the first peak to the end of the last, and the peaks inside are separated by a vertical
    drop line at the valley (Agilent's default). Turning on ``baseline_all_valleys`` instead
    resets the baseline at every valley, which is the valley-to-valley alternative. ``marks``
    and ``hints`` (from :func:`_split_shoulders`) name the pieces cut at shoulders: a shoulder
    drop ("S") never resets the baseline (valley-to-valley spans the valley-bounded group of
    pieces), and a shoulder piece's apex is its ``hints`` index (flag "shoulder"). Without them
    the pieces are the detected peaks, as in 0.1.2. A peak a ``solvent_peak`` event marks (code
    F) carries the flag "solvent".
    """
    to_seconds = 60.0 if str(settings.area_unit).endswith("s") else 1.0
    clusters: list[list[int]] = []
    for k in range(len(ends)):
        sv = valleys[k][0] if k < len(valleys) else False
        if sv and clusters:
            clusters[-1].append(k)
        else:
            clusters.append([k])

    peaks: list[Peak] = []
    for cluster in clusters:
        first, last = cluster[0], cluster[-1]
        s0, e1 = starts[first], ends[last]
        if e1 <= s0:
            continue
        all_valleys = bool(getattr(sched, "switches", {}).get("baseline_all_valleys", [False])[
            min(s0, len(t) - 1)]) if hasattr(sched, "switches") else settings.baseline_all_valleys
        # the valley-bounded groups of the cluster: a shoulder drop does not end a group
        group_of: dict[int, tuple[int, int]] = {}
        group: list[int] = []
        for k in cluster:
            if group and not (marks is not None and marks[k][0] == "S"):
                for j in group:
                    group_of[j] = (starts[group[0]], ends[group[-1]])
                group = []
            group.append(k)
        for j in group:
            group_of[j] = (starts[group[0]], ends[group[-1]])
        for k in cluster:
            s, a, e = starts[k], apexes[k], ends[k]
            if e <= s:
                continue
            sv, ev = valleys[k] if k < len(valleys) else (False, False)
            if all_valleys:
                gs, ge = group_of[k]
                b_lo, b_hi = _baseline_level(t, y, gs, sched), _baseline_level(t, y, ge, sched)
                t_lo, t_hi = t[gs], t[ge]
            else:
                b_lo, b_hi = _baseline_level(t, y, s0, sched), _baseline_level(t, y, e1, sched)
                t_lo, t_hi = t[s0], t[e1]
            for bt in sched.baseline_now:
                if abs(bt - t[s]) <= 2 * (t[1] - t[0]):
                    b_lo, t_lo = float(y[s]), float(t[s])
            seg_t = t[s:e + 1]
            seg_y = y[s:e + 1]
            span = max(t_hi - t_lo, 1e-12)
            base = b_lo + (b_hi - b_lo) * (seg_t - t_lo) / span
            above = seg_y - base
            area = float(trapezoid(np.clip(above, 0, None), seg_t)) * to_seconds
            hint = hints[k] if hints is not None else None
            if hint is not None and above.size:
                ia = int(min(max(hint - s, 0), above.size - 1))
                height = float(above[ia])
                apex_t = float(seg_t[ia])
            else:
                height = float(np.max(above)) if above.size else 0.0
                apex_t = float(seg_t[int(np.argmax(above))]) if above.size else float(t[a])
            if marks is not None:
                code = marks[k][0] + marks[k][1]
            else:
                code = ("V" if sv else "B") + ("V" if ev else "B")
            if np.any(above < -0.02 * max(float(np.max(above)) if above.size else 0.0, 1e-12)):
                code = code[0] + "P"
            for st in sched.solvent_peak:
                if seg_t[0] <= st <= seg_t[-1]:
                    code = "F" + code[1]
            flags = ["shoulder"] if hint is not None else []
            if code.startswith("F"):
                flags.append("solvent")
            peaks.append(Peak(rt=apex_t, start=float(seg_t[0]), end=float(seg_t[-1]), area=area,
                              height=height, width_half=_width_at_fraction(seg_t, above, 0.5),
                              symmetry=_symmetry(seg_t, above, apex_t),
                              tailing=_tailing(seg_t, above, apex_t),
                              code=code, baseline_start=float(base[0]), baseline_end=float(base[-1]),
                              flags=flags))
    peaks.sort(key=lambda p: p.rt)
    peaks = _apply_splits(t, y, peaks, sched, settings)
    peaks = _apply_tangent_skim(t, y, peaks, sched, settings)
    return peaks


def _width_at_fraction(seg_t, above, frac) -> float:
    if above.size < 3 or above.max() <= 0:
        return 0.0
    half = frac * above.max()
    idx = np.nonzero(above >= half)[0]
    if idx.size < 2:
        return 0.0
    return float(seg_t[idx[-1]] - seg_t[idx[0]])


def _symmetry(seg_t, above, apex_t) -> float:
    if above.size < 3 or above.max() <= 0:
        return 0.0
    half = 0.5 * above.max()
    idx = np.nonzero(above >= half)[0]
    if idx.size < 2:
        return 0.0
    left = apex_t - seg_t[idx[0]]
    right = seg_t[idx[-1]] - apex_t
    return float(right / left) if left > 0 else 0.0


def _tailing(seg_t, above, apex_t) -> float:
    """USP tailing factor: total width at 5 % height over twice the leading half-width."""
    if above.size < 3 or above.max() <= 0:
        return 0.0
    lvl = 0.05 * above.max()
    idx = np.nonzero(above >= lvl)[0]
    if idx.size < 2:
        return 0.0
    a = apex_t - seg_t[idx[0]]
    total = seg_t[idx[-1]] - seg_t[idx[0]]
    return float(total / (2 * a)) if a > 0 else 0.0


def _apply_splits(t, y, peaks, sched, settings) -> list[Peak]:
    if not sched.split_peak:
        return peaks
    to_seconds = 60.0 if str(settings.area_unit).endswith("s") else 1.0
    out: list[Peak] = []
    for p in peaks:
        cuts = [c for c in sched.split_peak if p.start < c < p.end]
        if not cuts:
            out.append(p)
            continue
        bounds = [p.start] + sorted(cuts) + [p.end]
        for a, b in zip(bounds[:-1], bounds[1:]):
            i0 = int(np.searchsorted(t, a))
            i1 = int(np.searchsorted(t, b))
            if i1 <= i0:
                continue
            seg_t, seg_y = t[i0:i1 + 1], y[i0:i1 + 1]
            base = np.linspace(p.baseline_at(a), p.baseline_at(b), seg_t.size)
            above = seg_y - base
            area = float(trapezoid(np.clip(above, 0, None), seg_t)) * to_seconds
            out.append(Peak(rt=float(seg_t[int(np.argmax(above))]), start=float(a), end=float(b),
                            area=area, height=float(np.max(above)),
                            width_half=_width_at_fraction(seg_t, above, 0.5),
                            code="VV", baseline_start=p.baseline_at(a), baseline_end=p.baseline_at(b),
                            flags=["split"]))
    return out


def _apply_tangent_skim(t, y, peaks, sched, settings) -> list[Peak]:
    """Skim a small rider off the tail (or front) of a much larger parent peak."""
    ratio = float(getattr(settings, "tail_skim_height_ratio", 0.0))
    front_ratio = float(getattr(settings, "front_skim_height_ratio", 0.0))
    if ratio <= 0 and front_ratio <= 0:
        return peaks
    to_seconds = 60.0 if str(settings.area_unit).endswith("s") else 1.0
    valley_ratio = float(getattr(settings, "skim_valley_ratio", 0.0)) / 100.0
    out = list(peaks)
    for i in range(1, len(out)):
        parent, child = out[i - 1], out[i]
        if child.code[0] != "V" or child.height <= 0:
            continue
        if ratio > 0 and parent.height / child.height >= ratio and parent.rt < child.rt:
            valley_y = float(np.interp(child.start, t, y))
            if valley_ratio > 0 and valley_y < valley_ratio * (child.height + child.baseline_start):
                continue
            i0 = int(np.searchsorted(t, child.start))
            i1 = int(np.searchsorted(t, child.end))
            if i1 <= i0:
                continue
            seg_t, seg_y = t[i0:i1 + 1], y[i0:i1 + 1]
            base = np.linspace(valley_y, float(np.interp(child.end, t, y)), seg_t.size)
            above = seg_y - base
            child.area = float(trapezoid(np.clip(above, 0, None), seg_t)) * to_seconds
            child.height = float(np.max(above))
            child.baseline_start, child.baseline_end = float(base[0]), float(base[-1])
            child.code = "T" + child.code[1]
            child.flags.append("tangent skim (rear)")
            parent.code = parent.code[0] + "T"
        elif front_ratio > 0 and child.height / max(parent.height, 1e-12) >= front_ratio and parent.rt < child.rt:
            parent.code = "T" + parent.code[1]
            parent.flags.append("tangent skim (front)")
    return out


def _apply_peak_sum_slices(t, y, peaks, sched, settings) -> list[Peak]:
    if not sched.peak_sum_slice:
        return peaks
    to_seconds = 60.0 if str(settings.area_unit).endswith("s") else 1.0
    out = [p for p in peaks if not any(a <= p.rt <= b for a, b in sched.peak_sum_slice)]
    for a, b in sched.peak_sum_slice:
        i0, i1 = int(np.searchsorted(t, a)), int(np.searchsorted(t, b))
        if i1 <= i0:
            continue
        seg_t, seg_y = t[i0:i1 + 1], y[i0:i1 + 1]
        base = np.linspace(seg_y[0], seg_y[-1], seg_t.size)
        above = seg_y - base
        out.append(Peak(rt=float(seg_t[int(np.argmax(above))]), start=float(a), end=float(b),
                        area=float(trapezoid(np.clip(above, 0, None), seg_t)) * to_seconds,
                        height=float(np.max(above)), code="MM",
                        baseline_start=float(seg_y[0]), baseline_end=float(seg_y[-1]),
                        flags=["peak sum slice"]))
    out.sort(key=lambda p: p.rt)
    return out


def _apply_rejects(peaks, settings, noise: float = 0.0) -> list[Peak]:
    """The peaks the reject settings keep; ``height_snr_reject`` drops those lower than that many
    times ``noise`` (the trace's point noise)."""
    keep = [p for p in peaks
            if p.area >= settings.area_reject and p.height >= settings.height_reject]
    snr = float(getattr(settings, "height_snr_reject", 0.0) or 0.0)
    if snr > 0 and noise > 0:
        keep = [p for p in keep if p.height >= snr * noise]
    if settings.max_area > 0:
        keep = [p for p in keep if p.area <= settings.max_area]
    if settings.max_height > 0:
        keep = [p for p in keep if p.height <= settings.max_height]
    if settings.area_pct_reject > 0 and keep:
        total = sum(p.area for p in keep)
        if total > 0:
            keep = [p for p in keep if 100.0 * p.area / total >= settings.area_pct_reject]
    return keep


def manual_integrate(chrom: Chromatogram, start: float, end: float,
                     baseline_start: float | None = None, baseline_end: float | None = None,
                     area_unit: str = "signal*s") -> Peak:
    """Integrate a user-drawn peak between two times with an optional manual baseline."""
    t = np.asarray(chrom.time, dtype=float)
    y = np.asarray(chrom.intensity, dtype=float)
    i0, i1 = int(np.searchsorted(t, start)), int(np.searchsorted(t, end))
    i0, i1 = max(0, i0), min(t.size - 1, i1)
    seg_t, seg_y = t[i0:i1 + 1], y[i0:i1 + 1]
    b0 = float(seg_y[0]) if baseline_start is None else float(baseline_start)
    b1 = float(seg_y[-1]) if baseline_end is None else float(baseline_end)
    base = np.linspace(b0, b1, seg_t.size)
    above = seg_y - base
    to_seconds = 60.0 if str(area_unit).endswith("s") else 1.0
    return Peak(rt=float(seg_t[int(np.argmax(above))]), start=float(seg_t[0]), end=float(seg_t[-1]),
                area=float(trapezoid(np.clip(above, 0, None), seg_t)) * to_seconds,
                height=float(np.max(above)),
                width_half=_width_at_fraction(seg_t, above, 0.5), code="MM",
                baseline_start=b0, baseline_end=b1, flags=["manual"])
