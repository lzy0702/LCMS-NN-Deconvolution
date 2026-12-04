"""A blank run's UV trace subtracted from a sample's, where their baselines coincide.

A blank injection (the same LC method, no sample) carries the gradient's own absorbance: the
baseline drift and the system peaks the sample's trace carries too. Subtracted, it leaves the
sample's peaks on a flat baseline. It is subtracted only where it is the sample's baseline: on
the sample's baseline segments (the stretches between its integrated peaks) the two traces must
coincide within the trace's noise, after a shift in retention time and a constant offset
(:func:`subtract_blank`). Otherwise the sample's trace is integrated as without a blank, and the
record says why. The blank must have been recorded over the sample's analysed span (to within one
peak width at either end): one recorded over part of it cannot show that it coincides with the
rest. Only its shift may leave an end uncovered: a blank recorded over the same span as the
sample (two injections of one LC method) cannot cover the sample's whole span once moved, so each
shift is judged on the part of the segments the moved blank covers.
"""

from __future__ import annotations

import numpy as np

from ..core.model import Chromatogram

#: the retention-time shift searched between the blank and the sample (minutes, either way)
BLANK_MAX_SHIFT_MIN = 0.5
#: the blank coincides with the sample where its smoothed residual stays within this many times
#: the trace's noise on every baseline segment
BLANK_TOLERANCE_NOISE = 5.0
#: shifts whose residual spread lies within this share of the smallest are equally good: the
#: smallest of them is taken (a featureless baseline has no shift to find)
BLANK_SHIFT_TIE = 0.02
#: at least this many baseline segments, and this many peak widths of them in all
BLANK_MIN_SEGMENTS = 2
BLANK_MIN_SEGMENT_WIDTHS = 3.0
#: the noise is read per block of this many minutes of the segments
BLANK_NOISE_BLOCK_MIN = 0.5


def baseline_segments(t: np.ndarray, peaks, peak_width: float) -> list[tuple[int, int]]:
    """The sample's baseline segments as index ranges [i0, i1] of ``t``: the stretches before,
    between and after the integrated ``peaks``, each trimmed by half a peak width at both ends
    (the peaks' feet), kept where at least one peak width remains."""
    if t.size < 2:
        return []
    spans = sorted((p.start, p.end) for p in peaks)
    edges = []
    lo = float(t[0])
    for a, b in spans:
        if a > lo:
            edges.append((lo, a))
        lo = max(lo, b)
    if lo < float(t[-1]):
        edges.append((lo, float(t[-1])))
    trim = 0.5 * peak_width
    out = []
    for a, b in edges:
        a2 = a + (trim if a > float(t[0]) else 0.0)
        b2 = b - (trim if b < float(t[-1]) else 0.0)
        if b2 - a2 < peak_width:
            continue
        i0, i1 = int(np.searchsorted(t, a2)), int(np.searchsorted(t, b2, side="right")) - 1
        if i1 - i0 >= 3:
            out.append((i0, i1))
    return out


def _noise(t: np.ndarray, y: np.ndarray, segments) -> float:
    """The trace's noise on its baseline segments: per block of BLANK_NOISE_BLOCK_MIN minutes of
    each segment, the robust standard deviation about the block's quadratic fit (which takes up
    the drift and a peak's tail, not the noise); the median over the blocks (it holds the noise's
    slow part, which a detector's filter correlates and first differences understate)."""
    spreads = []
    for i0, i1 in segments:
        tt, yy = t[i0:i1 + 1], y[i0:i1 + 1]
        edges = np.arange(tt[0], tt[-1] + BLANK_NOISE_BLOCK_MIN, BLANK_NOISE_BLOCK_MIN)
        for a, b in zip(edges[:-1], edges[1:]):
            m = (tt >= a) & (tt < b)
            if m.sum() < 12:
                continue
            fit = np.polyval(np.polyfit(tt[m] - a, yy[m], 2), tt[m] - a)
            r = yy[m] - fit
            spreads.append(float(1.4826 * np.median(np.abs(r - np.median(r)))))
    if spreads:
        return float(np.median(spreads))
    from ..features.regions import _trace_noise

    return _trace_noise(y)


def _boxcar(y: np.ndarray, width: int) -> np.ndarray:
    """``y`` smoothed by a centred running mean of ``width`` points (fewer at the ends)."""
    if width <= 1 or y.size < 2:
        return y.astype(float)
    k = np.ones(int(width))
    num = np.convolve(y, k, mode="same")
    den = np.convolve(np.ones(y.size), k, mode="same")
    return num / den


def _covered_parts(t: np.ndarray, segments, lo: float, tb: np.ndarray, shift: float,
                   peak_width: float) -> list[tuple[int, int, bool]]:
    """The parts of the baseline ``segments`` (index ranges of ``t``) that the blank's trace
    (times ``tb``) covers once moved by ``shift`` (blank time = sample time + shift): per segment
    the run of its points whose moved time lies within [tb[0], tb[-1]], kept where it is at least
    one peak width and four points long, as (i0, i1, follows a peak). A segment follows a peak
    where it starts after ``lo``, the analysed span's start, whatever the blank covers of it."""
    out = []
    for a, b in segments:
        u = t[a:b + 1] + shift
        inside = np.flatnonzero((u >= tb[0]) & (u <= tb[-1]))
        if inside.size == 0:
            continue
        i0, i1 = a + int(inside[0]), a + int(inside[-1])
        if i1 - i0 >= 3 and t[i1] - t[i0] >= peak_width:
            out.append((i0, i1, bool(t[a] > lo + 1e-9)))
    return out


def _enough(t: np.ndarray, parts, peak_width: float) -> bool:
    """At least BLANK_MIN_SEGMENTS parts, and BLANK_MIN_SEGMENT_WIDTHS peak widths of them in
    all."""
    return (len(parts) >= BLANK_MIN_SEGMENTS
            and sum(t[b] - t[a] for a, b, _ in parts) >= BLANK_MIN_SEGMENT_WIDTHS * peak_width)


def _edge_level(tb: np.ndarray, yb: np.ndarray, at_start: bool, peak_width: float) -> float:
    """The blank's level at one end of its trace: the median over its first (``at_start``) or
    last half peak width (one point at least)."""
    if at_start:
        m = tb <= tb[0] + 0.5 * peak_width
    else:
        m = tb >= tb[-1] - 0.5 * peak_width
    return float(np.median(yb[m])) if m.any() else float(yb[0] if at_start else yb[-1])


def uncovered_text(record: dict) -> str:
    """The part of the analysed span a subtracted blank does not reach (the record's
    ``uncovered_min``), as a clause to append; empty where it reaches all of it."""
    unc = record.get("uncovered_min") or 0.0
    if unc < 0.005:
        return ""
    return (f"; it does not reach {unc:.2f} min of the analysed span, where its level at its end "
            "is subtracted")


def subtract_blank(sample: Chromatogram, blank: Chromatogram, peaks, peak_width: float,
                   span: tuple[float, float] | None = None) -> tuple[Chromatogram, dict]:
    """The sample's UV trace less the blank's, where the blank coincides with the sample's
    baseline; returns (the trace to integrate, the record).

    ``peaks`` are the sample's peaks integrated without the blank (within ``span``, the analysis
    window, where one is set); its baseline segments are the stretches between them
    (:func:`baseline_segments`). The blank's trace must have been recorded over the analysed span
    (``span`` within the sample's trace, else the sample's whole trace) to within one peak width
    at either end; otherwise it is not subtracted, whatever it covers. The blank is moved by the
    retention-time shift s (blank time = sample time + s, within BLANK_MAX_SHIFT_MIN) that makes
    the residual sample - blank vary least over the segments, and by the residual's median there
    (a constant offset: the detector's zero differs between injections). Each shift is judged on
    the parts of the segments the moved blank covers (:func:`_covered_parts`; a blank recorded
    over the sample's own span covers less of it the further it is moved: only the shift, and the
    one peak width above, can leave an end of the span uncovered), and a shift whose parts are too
    few (BLANK_MIN_SEGMENTS, BLANK_MIN_SEGMENT_WIDTHS peak widths) is not tried. The blank coincides
    where the residual, smoothed over one peak width, stays within BLANK_TOLERANCE_NOISE times
    the trace's noise (:func:`_noise`, read on all the segments) on every part the chosen shift
    covers: then the trace returned is the sample less the moved blank and the offset, over the
    sample's whole time axis (flagged in its ``meta``); where the moved blank does not reach,
    its level at that end (the median over half a peak width) is subtracted instead, so that the
    trace stays continuous and its peaks there keep their shape (``uncovered_min`` records how
    much of the analysed span that is). Otherwise the sample's own trace is returned. A segment
    that follows a peak starts on the peak's tail, which the blank has nothing to match: its
    leading stretch where the sample stays above the blank by more than the tolerance is left
    out of the test (``tails_min`` in all) where it ends within the segment, or falls throughout
    to half its height or less; otherwise it is tested (a difference that does not decay is no
    tail). The parts must still be enough once the tails are left out. The record:
    ``subtracted``, ``reason``, ``trace`` (the blank's), ``shift_min``, ``offset``, ``segments``
    (count) and ``segments_min`` (their length in all) compared, ``noise``, ``tails_min``,
    ``uncovered_min``, ``max_deviation_noise`` (the largest smoothed residual, in noise units)
    and ``at_min`` (where), ``tolerance_noise``."""
    record = {"subtracted": False, "reason": "", "trace": blank.name, "shift_min": None,
              "offset": None, "segments": 0, "segments_min": 0.0, "noise": None,
              "tails_min": 0.0, "uncovered_min": None, "max_deviation_noise": None,
              "at_min": None, "tolerance_noise": BLANK_TOLERANCE_NOISE}
    t = np.asarray(sample.time, dtype=float)
    y = np.asarray(sample.intensity, dtype=float)
    tb = np.asarray(blank.time, dtype=float)
    yb = np.asarray(blank.intensity, dtype=float)
    order = np.argsort(tb)
    tb, yb = tb[order], yb[order]
    if t.size < 16 or tb.size < 16:
        record["reason"] = "the blank's or the sample's UV trace is too short to compare"
        return sample, record
    lo, hi = (float(t[0]), float(t[-1])) if span is None else (max(span[0], float(t[0])),
                                                               min(span[1], float(t[-1])))
    # a blank recorded over part of the analysed span cannot coincide with all of the sample's
    # baseline: it must reach both ends (to within one peak width, a point or two of another
    # acquisition), so that only its shift can leave an end uncovered
    if tb[0] > lo + peak_width or tb[-1] < hi - peak_width:
        record["reason"] = (f"the blank's UV trace ({tb[0]:.2f}-{tb[-1]:.2f} min) was not recorded "
                            f"over the sample's analysed span ({lo:.2f}-{hi:.2f} min)")
        return sample, record
    inside = (t >= lo) & (t <= hi)
    ti, yi = t[inside], y[inside]
    segments = baseline_segments(ti, peaks, peak_width)
    record["segments"] = len(segments)
    record["segments_min"] = float(sum(ti[b] - ti[a] for a, b in segments))
    if (len(segments) < BLANK_MIN_SEGMENTS
            or record["segments_min"] < BLANK_MIN_SEGMENT_WIDTHS * peak_width):
        record["reason"] = (f"too few baseline segments to compare the blank with "
                            f"({len(segments)}, {record['segments_min']:.2f} min)")
        return sample, record
    dt = float(np.median(np.diff(t))) or 1e-6

    def spread(parts, shift):
        idx = np.concatenate([np.arange(a, b + 1) for a, b, _ in parts])
        return float(np.var(yi[idx] - np.interp(ti[idx] + shift, tb, yb)))

    # each shift on the segments' parts the moved blank covers (on a grid of whole steps, 0
    # included); one whose parts are too few is not tried
    step = max(dt, peak_width / 4.0)
    reach = int(np.floor(BLANK_MAX_SHIFT_MIN / step + 1e-9))
    coarse = {}
    for k in range(-reach, reach + 1):
        parts = _covered_parts(ti, segments, lo, tb, k * step, peak_width)
        if _enough(ti, parts, peak_width):
            coarse[k * step] = spread(parts, k * step)
    if not coarse:
        record["reason"] = (f"the blank's UV trace ({tb[0]:.2f}-{tb[-1]:.2f} min) covers too few "
                            f"of the sample's baseline segments at every shift within "
                            f"{BLANK_MAX_SHIFT_MIN:g} min")
        return sample, record
    best = min(coarse, key=coarse.get)
    fine = dict(coarse)
    near = int(np.floor(step / dt + 1e-9))
    for j in range(-near, near + 1):
        s = best + j * dt
        if s in fine or abs(s) > BLANK_MAX_SHIFT_MIN + 1e-12:
            continue
        parts = _covered_parts(ti, segments, lo, tb, s, peak_width)
        if _enough(ti, parts, peak_width):
            fine[s] = spread(parts, s)
    smallest = min(fine.values())
    tied = [s for s, v in fine.items() if v <= smallest * (1.0 + BLANK_SHIFT_TIE) + 1e-30]
    shift = float(min(tied, key=abs))
    parts = _covered_parts(ti, segments, lo, tb, shift, peak_width)
    record["segments"] = len(parts)
    record["segments_min"] = float(sum(ti[b] - ti[a] for a, b, _ in parts))
    # the minutes of the analysed span the moved blank does not reach, at either end
    uncovered = (max(0.0, min(hi, float(tb[0]) - shift) - lo)
                 + max(0.0, hi - max(lo, float(tb[-1]) - shift)))
    record["uncovered_min"] = float(uncovered)
    idx = np.concatenate([np.arange(a, b + 1) for a, b, _ in parts])
    resid = yi[idx] - np.interp(ti[idx] + shift, tb, yb)
    noise = _noise(ti, yi, segments)
    if noise <= 0:
        record["reason"] = "the trace's noise could not be read on its baseline segments"
        return sample, record
    width = max(1, int(round(peak_width / dt)))
    tolerance = BLANK_TOLERANCE_NOISE * noise
    # a segment that follows a peak starts on its tail: the leading stretch where the sample
    # stays above the blank by more than the tolerance is the peak's, not the baseline's (the
    # blank has no peak to match it). It ends within the segment, or, where it does not, it falls
    # throughout to half its height at least; else it is no tail
    offset = float(np.median(resid))
    tails = np.zeros(resid.size, dtype=bool)
    for _ in range(3):  # the offset read without the tails, and the tails with that offset
        before = tails.copy()
        tails[:] = False
        pos = 0
        for a, b, follows in parts:
            n = b - a + 1
            if follows:
                rs = _boxcar(resid[pos:pos + n] - offset, width)
                within = rs <= tolerance
                k = int(np.argmax(within)) if within.any() else n
                decays = bool(rs[-1] <= 0.5 * rs[0] and np.all(np.diff(rs) <= noise))
                if 0 < k < n or (k == n and decays):
                    tails[pos:pos + k] = True
            pos += n
        if (~tails).sum() >= 16:
            offset = float(np.median(resid[~tails]))
        if np.array_equal(tails, before):
            break
    starts = np.cumsum([0] + [b - a + 1 for a, b, _ in parts[:-1]])
    left = [int((~tails[p0:p0 + b - a + 1]).sum()) for (a, b, _), p0 in zip(parts, starts)]
    usable = [k * dt for k in left if k * dt >= peak_width]
    record["tails_min"] = float(tails.sum() * dt)
    if (len(usable) < BLANK_MIN_SEGMENTS
            or sum(usable) < BLANK_MIN_SEGMENT_WIDTHS * peak_width):
        record.update({"shift_min": shift, "offset": offset, "noise": noise})
        record["reason"] = (f"too few baseline segments to compare the blank with once the peaks' "
                            f"tails are left out ({len(usable)}, {sum(usable):.2f} min)")
        return sample, record
    worst, at = 0.0, None
    pos = 0
    for a, b, _ in parts:
        n = b - a + 1
        rs = _boxcar(resid[pos:pos + n] - offset, width)
        rs[tails[pos:pos + n]] = 0.0
        pos += n
        k = int(np.argmax(np.abs(rs)))
        if abs(rs[k]) > worst:
            worst, at = float(abs(rs[k])), float(ti[a + k])
    record.update({"shift_min": shift, "offset": offset, "noise": noise,
                   "max_deviation_noise": worst / noise, "at_min": at})
    if worst > BLANK_TOLERANCE_NOISE * noise:
        record["reason"] = (f"the blank departs from the sample's baseline by "
                            f"{worst / noise:.1f} x the trace's noise at {at:.2f} min (more than "
                            f"{BLANK_TOLERANCE_NOISE:g} x)")
        return sample, record
    # the moved blank where it reaches, its level at the nearer end where it does not
    level = np.interp(t + shift, tb, yb, left=_edge_level(tb, yb, True, peak_width),
                      right=_edge_level(tb, yb, False, peak_width))
    corrected = y - (level + offset)
    record["subtracted"] = True
    on = (f"all {len(segments)} of the sample's" if len(parts) == len(segments)
          else f"{len(parts)} of the sample's {len(segments)}")
    record["reason"] = (f"the blank coincides with the sample's baseline on {on} baseline "
                        f"segments within {BLANK_TOLERANCE_NOISE:g} x the trace's "
                        f"noise{uncovered_text(record)}")
    out = Chromatogram(t.copy(), corrected, sample.name, sample.kind, sample.unit,
                       dict(sample.meta) | {"blank_subtracted": True})
    return out, record
