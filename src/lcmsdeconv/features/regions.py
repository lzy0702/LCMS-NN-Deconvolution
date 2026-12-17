"""Find chromatographic regions worth deconvolving."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..core.model import Chromatogram, Run, Spectrum

#: the flag of a species found from mass traces alone: its region was opened by a peak of the
#: mass-trace chromatogram where the method's region trace (the ion current, or the UV) has none
#: (``regions.mass_traces``; :func:`lcmsdeconv.process.mark_mass_trace_species`)
MASS_TRACE_ONLY_FLAG = ("found from mass traces only, where the region trace (TIC) shows no peak: "
                        "whether it counts toward the total is for the analyst to decide")


@dataclass
class Region:
    id: int
    start: float
    end: float
    polarity: int
    frames: list[Spectrum]
    #: what found it: a peak of the method's trace ("trace": the ion current, base peak or UV),
    #: fixed windows ("fixed"), or a peak of the mass-trace chromatogram where the trace has
    #: none ("mass traces"; :func:`mass_trace_chromatogram`)
    found_by: str = "trace"

    @property
    def rt(self) -> float:
        return 0.5 * (self.start + self.end)

    def summed(self, run: Run) -> Spectrum:
        return run.sum_frames(self.frames)


def find_regions(
    run: Run,
    source: str = "tic",
    polarity: int | None = None,
    window_min: float = 0.5,
    margin_min: float = 0.05,
    min_frames: int = 2,
    integration=None,
    min_rel_height: float = 0.002,
    min_rel_area: float = 0.0005,
    min_rel_tic: float = 0.001,
    min_snr: float = 10.0,
    noise: float | None = None,
    mass_traces: int = 0,
    tic_exclude: list[tuple[float, float]] | None = None,
    trace_run: Run | None = None,
) -> list[Region]:
    """Split a run into regions around detected chromatographic peaks.

    Uses the integrator when an :class:`IntegrationSettings` is supplied (peaks on the TIC or
    UV), otherwise falls back to fixed windows covering the whole run.

    A peak is kept when it stands ``min_snr`` times above the trace's noise: ``noise`` where
    given, else the noise read on ``run``'s own trace (:func:`source_noise`). An analysis window
    passes the whole run's, as a window crowded with peaks reads a higher noise on its own trace
    and would lose weak bands near the floor, while the relative floors below are taken on
    ``run``, the window. A 2 % impurity eluting on its own (the non-conjugated product in the
    IP-HILIC conjugate run) makes a TIC peak four times the noise, which ten times drops; the
    oligonucleotide methods use three, where the decoder's own tests judge what such a region
    holds (on synthetic protein runs three added false species, so the default stays ten). The
    relative floors (``min_rel_height`` of the tallest peak, ``min_rel_area`` of the total, and
    ``min_rel_tic`` of the strongest region's ion current) are kept low
    on purpose: a second component at a few percent of the main one is an ordinary sample, and a
    floor tied to the tallest peak silently deletes it before deconvolution has a chance to
    look. The oligonucleotide methods lower the height floor to 0.1 %: at 0.2 % it took the region
    of a 0.04 % shortmer of the IP-RPLC NC run (3206.4 Da of the SI) and of two co-eluting
    shortmers, whose TIC peak stands 3.5 times above the noise at 0.197 % of the tallest; there
    the noise floor decides. Neighbouring peaks become separate regions split at the valley
    between them, so each region's summed spectrum is dominated by one elution band; only peaks
    whose apexes are closer than their widths are deconvolved together.

    The ion current sums every ion, and on a high background a species can rise a hundredfold
    in its own mass channels while it raises the sum by a tenth, which opens no peak: a 2 %
    impurity eluting a minute from the main species of the IP-HILIC conjugate run lies in no
    region. With ``mass_traces`` above 0, up to that many further regions (the tallest first)
    are made from peaks of the mass-trace chromatogram (:func:`mass_trace_chromatogram`: what
    rises above each mass channel's own background) whose apex lies in no region of the trace.
    They pass the same two floors, on that chromatogram's tallest peak and noise, reach two
    widths at half height either side of the apex, and no further than the regions beside
    them.

    ``trace_run`` is the run whose trace is integrated where it is not ``run``: an analysis window
    passes the whole run (the method's ``regions.window_trace`` "run"), and the peaks whose apex
    lies within ``run``'s scan times are the peaks read; the relative floors are taken on those.
    Integrated on the window alone, the trace's ends are where it was cut, and on a counts TIC
    whose slope never settles one straight baseline runs from the first point to the last: a
    window starting where the ion current stands higher lowers every peak in it, and the IP-RPLC
    NC run's 3206.4 Da shortmer of the SI (about 0.2 % of the tallest peak without the window,
    0.08 % with the window [1.85, 24.9]) lost its region. Read on the whole run, a peak within a window
    is found as it is without one. The mass-trace regions are read on ``run``'s scans.

    ``tic_exclude`` (m/z windows, :func:`lcmsdeconv.chrom.tic.windows`; the method's
    ``regions.tic_exclude``) leaves those ions out of the trace the regions are found on (the
    TIC, the base peak, the TIC a run without UV falls back to), out of the regions' share of
    the ion current and out of the mass-trace chromatogram (a constant background adds nothing
    to it either way; one that drifts or wobbles with the spray opened empty mass-trace regions
    on a synthetic run where the windows were read).
    """
    frames = run.frames(polarity)
    if not frames:
        return []
    times = np.array([f.rt for f in frames])
    excluded = None
    if tic_exclude:
        from ..chrom.tic import excluded_traces

        excluded = excluded_traces(frames, tic_exclude, polarity, bpc=source == "bpc")

    windows: list[tuple[float, float]] = []
    extra: list[tuple[float, float]] = []
    if source in ("tic", "uv", "bpc"):
        chrom = _source_chromatogram(run, source, polarity, excluded)
        if chrom is not None and chrom.time.size > 3 and integration is not None:
            from ..chrom.integrate import integrate_chromatogram

            if trace_run is None:
                peaks = sorted(integrate_chromatogram(chrom, integration).peaks,
                               key=lambda p: p.rt)
            else:  # the whole run's trace; the peaks whose apex lies within run's scans
                whole = None
                if tic_exclude:
                    from ..chrom.tic import excluded_traces

                    whole = excluded_traces(trace_run.frames(polarity), tic_exclude, polarity,
                                            bpc=source == "bpc")
                trace = _source_chromatogram(trace_run, source, polarity, whole)
                lo, hi = float(times.min()), float(times.max())
                peaks = sorted((p for p in integrate_chromatogram(trace, integration).peaks
                                if lo <= p.rt <= hi), key=lambda p: p.rt)
            if peaks:
                top = max(p.height for p in peaks)
                total = sum(p.area for p in peaks)
                if noise is None:
                    noise = _trace_noise(chrom.intensity)
                floor = max(min_rel_height * top, min_snr * noise)
                peaks = [p for p in peaks
                         if p.height >= floor and (total <= 0 or p.area >= min_rel_area * total)]
            windows = _peak_windows(peaks, margin_min)
            if mass_traces > 0 and windows:
                extra = _mass_trace_windows(frames, windows, integration, margin_min,
                                            min_rel_height, min_snr, mass_traces,
                                            tic_exclude=tic_exclude)
    fixed = not windows
    if not windows:
        t0, t1 = float(times.min()), float(times.max())
        n = max(1, int(np.ceil((t1 - t0) / max(window_min, 1e-6))))
        edges = np.linspace(t0, t1, n + 1)
        windows = list(zip(edges[:-1], edges[1:]))

    regions: list[Region] = []
    for i, (a, b) in enumerate(sorted(windows + extra)):
        sel = [f for f in frames if a <= f.rt <= b]
        if len(sel) < min_frames:
            continue
        pol = sel[0].polarity
        found_by = "fixed" if fixed else "mass traces" if (a, b) in extra else "trace"
        regions.append(Region(i, float(a), float(b), pol, sel, found_by))

    # Deconvolving a stretch of baseline only produces envelopes fitted to noise, so regions
    # that carry a negligible share of the run's ion current are dropped.
    if regions and min_rel_tic > 0:
        if excluded is None:
            totals = np.array([sum(f.tic for f in r.frames) for r in regions], dtype=float)
        else:  # the share of what the ion current holds without the windows
            totals = np.array([sum(excluded.by_scan[id(f)] for f in r.frames) for r in regions],
                              dtype=float)
        if totals.max() > 0:
            keep = totals >= min_rel_tic * totals.max()
            regions = [r for r, k in zip(regions, keep) if k]
    for i, r in enumerate(regions):
        r.id = i
    return regions


#: the mass-trace chromatogram: channel width (m/z); the length of the blocks a channel's
#: background is read on (minutes; several peak widths); and how many times a channel's noise
#: a point must stand above that background to count
MASS_TRACE_BIN = 1.0
MASS_TRACE_BLOCK_MIN = 1.0
MASS_TRACE_SIGMAS = 5.0


def mass_trace_chromatogram(frames: list[Spectrum], bin_mz: float = MASS_TRACE_BIN,
                            block_min: float = MASS_TRACE_BLOCK_MIN,
                            sigmas: float = MASS_TRACE_SIGMAS,
                            tic_exclude: list[tuple[float, float]] | None = None
                            ) -> Chromatogram | None:
    """What rises above each mass channel's own background, summed over the channels.

    The scans are binned into channels ``bin_mz`` wide. A channel's background is the median of
    its trace over blocks of ``block_min`` minutes, the lowest of a block and its two
    neighbours (so that a band filling one block is not its own background); its noise is read
    on the trace's first differences (:func:`_trace_noise`). A point counts by what it stands
    above the background plus ``sigmas`` times the noise, and only as far as the scan before
    and the scan after stand there too (the lowest of the three), which leaves out single-scan
    spikes. A background ion that is there throughout the run contributes nothing, however
    strong; a species eluting as a band contributes its whole band. None for fewer than four
    scans or no data. Points within the ``tic_exclude`` windows (m/z, both ends included) are
    left out; the channels stay where every point puts them.
    """
    frames = [f for f in frames]
    spans = [(float(f.mz[0]), float(f.mz[-1])) for f in frames if len(f.mz)]
    if len(frames) < 4 or not spans:
        return None
    lo, hi = min(a for a, _b in spans), max(b for _a, b in spans)
    nbin = int(np.floor((hi - lo) / bin_mz)) + 1
    x = np.zeros((len(frames), nbin))
    ex_lo = np.array([w[0] for w in tic_exclude or ()], dtype=float)
    ex_hi = np.array([w[1] for w in tic_exclude or ()], dtype=float)
    for i, f in enumerate(frames):
        if len(f.mz):
            idx = ((np.asarray(f.mz, dtype=float) - lo) / bin_mz).astype(np.int64)
            w = np.clip(np.asarray(f.intensity, dtype=float), 0.0, None)
            if ex_lo.size:
                a = np.searchsorted(f.mz, ex_lo, side="left")
                b = np.searchsorted(f.mz, ex_hi, side="right")
                for j in np.flatnonzero(b > a):
                    w[a[j]:b[j]] = 0.0
            x[i] = np.bincount(idx, weights=w, minlength=nbin)[:nbin]
    rt = np.array([f.rt for f in frames], dtype=float)
    step = float(np.median(np.diff(rt))) if rt.size > 1 else 0.0
    per_block = max(8, int(round(block_min / step))) if step > 0 else len(frames)
    edges = np.linspace(0, len(frames), max(1, len(frames) // per_block) + 1).astype(int)
    med = np.stack([np.median(x[a:b], axis=0) for a, b in zip(edges[:-1], edges[1:])])
    pad = np.vstack([med[:1], med, med[-1:]])
    low = np.minimum(np.minimum(pad[:-2], pad[1:-1]), pad[2:])
    d = np.diff(x, axis=0)
    noise = 1.4826 * np.median(np.abs(d - np.median(d, axis=0)), axis=0) / np.sqrt(2.0)
    for j, (a, b) in enumerate(zip(edges[:-1], edges[1:])):
        x[a:b] -= low[j] + sigmas * noise
    np.clip(x, 0.0, None, out=x)
    held = x.copy()
    held[1:-1] = np.minimum(np.minimum(x[:-2], x[1:-1]), x[2:])
    held[0], held[-1] = np.minimum(x[0], x[1]), np.minimum(x[-1], x[-2])
    return Chromatogram(rt, held.sum(axis=1), "mass traces", "other")


def _mass_trace_windows(frames, windows, integration, margin_min, min_rel_height, min_snr,
                        limit, tic_exclude=None) -> list[tuple[float, float]]:
    """Windows of the mass-trace chromatogram's peaks whose apex lies in none of ``windows``:
    the ``limit`` tallest that pass the floors, each clipped to the windows beside it; those
    that overlap one another are one window. ``tic_exclude``: m/z windows the chromatogram
    leaves out."""
    from ..chrom.integrate import integrate_chromatogram

    chrom = mass_trace_chromatogram(frames, tic_exclude=tic_exclude)
    if chrom is None:
        return []
    peaks = integrate_chromatogram(chrom, integration).peaks
    if not peaks:
        return []
    floor = max(min_rel_height * max(p.height for p in peaks),
                min_snr * _trace_noise(chrom.intensity))
    free = [p for p in peaks
            if p.height >= floor and not any(a <= p.rt <= b for a, b in windows)]
    free = sorted(sorted(free, key=lambda p: -p.height)[:limit], key=lambda p: p.rt)
    out: list[tuple[float, float]] = []
    for p in free:
        # two widths at half height either side of the apex, within the peak's own bounds: on
        # a chromatogram that is zero between bands the integrator's bounds run far out
        lo = max(p.start, p.rt - 2.0 * p.width_half) - margin_min
        hi = min(p.end, p.rt + 2.0 * p.width_half) + margin_min
        lo = max([lo] + [b for _a, b in windows if b <= p.rt])
        hi = min([hi] + [a for a, _b in windows if a >= p.rt])
        if hi > lo:
            out.append((lo, hi))
    return _merge_windows(out)


def source_noise(run: Run, source: str = "tic", polarity: int | None = None,
                 tic_exclude: list[tuple[float, float]] | None = None) -> float | None:
    """The noise of the trace :func:`find_regions` reads for ``source`` on ``run``
    (:func:`_trace_noise`; with the ``tic_exclude`` windows left out of the ion current, as
    there); None where there is no such trace."""
    excluded = None
    if tic_exclude and source in ("tic", "bpc", "uv"):
        from ..chrom.tic import excluded_traces

        excluded = excluded_traces(run.frames(polarity), tic_exclude, polarity,
                                   bpc=source == "bpc")
    chrom = _source_chromatogram(run, source, polarity, excluded)
    return None if chrom is None else _trace_noise(chrom.intensity)


def _trace_noise(y: np.ndarray) -> float:
    """Robust noise level of a chromatogram from its first differences (peaks are sparse)."""
    y = np.asarray(y, dtype=float)
    if y.size < 4:
        return 0.0
    d = np.diff(y)
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2.0))


def _peak_windows(peaks, margin_min: float) -> list[tuple[float, float]]:
    """Retention-time windows, one per peak, split at the valley between neighbours.

    Peaks closer than their own widths (apex separation below the larger half-height width)
    are one co-elution and share a window.
    """
    if not peaks:
        return []
    groups: list[list] = [[peaks[0]]]
    for p in peaks[1:]:
        prev = groups[-1][-1]
        width = max(prev.width_half, p.width_half, 1e-6)
        if p.rt - prev.rt < width:
            groups[-1].append(p)
        else:
            groups.append([p])
    spans = [(min(p.start for p in g), max(p.end for p in g)) for g in groups]
    out: list[tuple[float, float]] = []
    for i, (a, b) in enumerate(spans):
        lo, hi = a - margin_min, b + margin_min
        if i > 0:
            prev_end = spans[i - 1][1]
            lo = max(lo, 0.5 * (prev_end + a)) if prev_end + margin_min > a - margin_min else lo
        if i + 1 < len(spans):
            next_start = spans[i + 1][0]
            hi = min(hi, 0.5 * (b + next_start)) if b + margin_min > next_start - margin_min else hi
        out.append((lo, hi))
    return out


def _merge_windows(windows: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Merge overlapping retention-time windows so co-eluting peaks share one deconvolution."""
    if not windows:
        return []
    out: list[list[float]] = []
    for a, b in sorted(windows):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def _source_chromatogram(run: Run, source: str, polarity: int | None,
                         excluded=None) -> Chromatogram | None:
    """The trace regions are found on; with ``excluded``
    (:class:`lcmsdeconv.chrom.tic.ExcludedTraces` of the same scans) the ion current's traces
    with its windows left out."""
    if source == "tic":
        return run.tic(polarity) if excluded is None else excluded.chromatogram("tic")
    if source == "bpc":
        return run.bpc(polarity) if excluded is None else excluded.chromatogram("bpc")
    if source == "uv":  # an attached UV file, else the first UV trace (Run.processing_uv)
        uv = run.processing_uv()
        if uv is not None:
            return uv
        return run.tic(polarity) if excluded is None else excluded.chromatogram("tic")
    return None
