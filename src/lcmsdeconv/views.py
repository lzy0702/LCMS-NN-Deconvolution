"""Data for looking at a run and its species: traces, windows, spectra (no plotting, no Qt).

What the browser front end draws comes from here (:mod:`lcmsdeconv.web.bundle`), read from the
run and a processed result; nothing is processed again and no result is changed.

* :func:`view_store`: a run's scans as flat arrays (every scan's m/z and intensity one after
  the other, with offsets), and its traces (TIC and BPC per polarity, UV and the LC's sensors).
* :func:`species_bounds`: where a species elutes (the integrated peak of its deconvolved trace
  that holds its apex, else its region's bounds), and :func:`window_of`, the window it is looked
  at in.
* :func:`species_views`: for each species, the retention-time window it is looked at in, each
  charge state's m/z window (:func:`state_window`: the window the isotope-peak test of charge
  states reads, :mod:`lcmsdeconv.features.charge_check`) and its extracted-ion trace, its
  deconvolved trace, its spectrum averaged over its apex at half height (:func:`_spectrum`),
  the charge comb with the class's isotope positions, and the UV trace on the MS time axis.
* :func:`decimate`: min/max decimation of a trace or spectrum to a number of points.

A species' spectrum is the average of the scans within its apex's half-height span, over the
m/z range of its charge states (``mz_range``), on the union of the scans' points
(:meth:`lcmsdeconv.core.model.Run.sum_frames`). The browser zooms it to each charge state
(:func:`state_zoom`), so inside those zoom ranges every point of the average is kept while they
hold :data:`MAX_WINDOW_POINTS` together, and each range keeps its share of that many above it;
outside them the spectrum is decimated to :data:`MAX_SPECTRUM_POINTS` (:func:`keep_points`). Its
keys: ``mz``, ``y`` (the points kept, sorted), ``rt`` (the first and last scan averaged),
``scans`` (how many: the divisor), ``mz_range`` (the m/z range every scan was cut to),
``points`` (the points of the whole average over ``mz_range``), ``full`` (the merged zoom ranges
whose every point is kept, ``[[lo, hi], ...]``) and ``gaps`` (the steps ``k`` from point ``k``
to ``k + 1`` kept that span m/z no scan measured: the average is zero there,
:func:`lcmsdeconv.core.profile.union_cover`). The browser recomputes the same average for a
zoomed range from the run it holds (``web/app/src/spectrum_core.js``), from ``rt``, ``scans``
and ``mz_range``.
"""

from __future__ import annotations

import numpy as np

#: the most points of a species' extracted-ion trace, deconvolved trace and UV trace
MAX_EIC_POINTS = 2000
#: the most points of a species' spectrum outside its charge states' zoom ranges (those points
#: decimated together, :func:`keep_points`)
MAX_SPECTRUM_POINTS = 4000
#: the most points of a species' spectrum inside its charge states' zoom ranges together: up to
#: this many, every point of the average there is kept (a state's zoom shows all of them); above
#: it each range keeps its share and the browser recomputes the average on zoom from the run.
#: On three public Orbitrap runs (thresholded profiles, 13 to 93 species) every range stayed
#: whole and the spectra grew 1.25 to 1.4 times over 4000 points for the whole range; dense
#: profiles calibrated scan by scan interleave into an average many times denser than a scan,
#: and those go over it
MAX_WINDOW_POINTS = 8000
#: a charge state's zoom range reaches beyond its window by this share of the window's width,
#: and by at least ``ZOOM_MIN_PAD / |z|`` (:func:`state_zoom`)
ZOOM_PAD = 0.3
ZOOM_MIN_PAD = 0.5
#: the most points of a whole-run trace (TIC, BPC, UV)
MAX_CHROM_POINTS = 20000
#: an isotope of the comb is listed from this share of the class pattern's tallest peak
COMB_MIN_REL = 0.01


# ------------------------------------------------------------------ decimation
def decimate_index(y, max_points: int) -> np.ndarray:
    """The indices :func:`decimate` keeps of ``y`` (sorted): the points split into
    ``max_points // 2`` consecutive bins of ``ceil(n / bins)`` points, of each bin the first of
    its lowest and the first of its highest values (a value that is not finite counts as 0);
    every index where there are no more than ``max_points`` points or ``max_points`` is not
    positive. The browser's View worker repeats it (``web/app/src/spectrum_core.js``)."""
    y = np.asarray(y, dtype=float)
    n = int(y.size)
    if max_points <= 0 or n <= max_points:
        return np.arange(n)
    bins = max(1, int(max_points) // 2)
    k = -(-n // bins)
    bins = -(-n // k)
    pad = bins * k - n
    finite = np.where(np.isfinite(y), y, 0.0)
    hi = np.concatenate([finite, np.full(pad, -np.inf)]).reshape(bins, k)
    lo = np.concatenate([finite, np.full(pad, np.inf)]).reshape(bins, k)
    base = np.arange(bins) * k
    return np.unique(np.concatenate([base + np.argmin(lo, axis=1), base + np.argmax(hi, axis=1)]))


def decimate(x, y, max_points: int) -> tuple[np.ndarray, np.ndarray]:
    """``x`` and ``y`` cut down to at most ``max_points`` points: the points split into
    ``max_points // 2`` consecutive bins, of each bin its lowest and its highest point, in their
    order (peaks and gaps stay visible). As they are where there are no more points."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if max_points <= 0 or y.size <= max_points:
        return x, y
    idx = decimate_index(y, max_points)
    return x[idx], y[idx]


def merge_ranges(ranges) -> list[list[float]]:
    """Ranges ``[(lo, hi), ...]`` sorted and joined where they overlap or touch."""
    out: list[list[float]] = []
    for a, b in sorted((float(a), float(b)) for a, b in ranges):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def keep_points(x, y, ranges, max_window: int = MAX_WINDOW_POINTS,
                max_outside: int = MAX_SPECTRUM_POINTS) -> tuple[np.ndarray, list[list[float]]]:
    """The points of a spectrum (``x`` sorted) to keep, and the ranges kept whole.

    ``ranges`` (m/z, ``[(lo, hi), ...]``) are merged (:func:`merge_ranges`). While they hold at
    most ``max_window`` points together every one of them is kept; above that each merged range
    keeps its share, ``max(2, floor(max_window * n_i / n_inside))`` of its ``n_i`` points, by
    :func:`decimate_index`. The points outside every range are decimated together to
    ``max_outside``. So at most ``max_window + max_outside + 2`` per range are kept (a cap that
    is not positive keeps everything). Returns the sorted indices and the merged ranges whose
    every point is kept, ``[[lo, hi], ...]`` (a range holding no point counts as kept).
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    merged = merge_ranges(ranges)
    inside = np.zeros(x.size, dtype=bool)
    cuts = []
    for a, b in merged:
        i0 = int(np.searchsorted(x, a))
        i1 = max(i0, int(np.searchsorted(x, b, side="right")))
        inside[i0:i1] = True
        cuts.append((i0, i1))
    n_inside = int(np.count_nonzero(inside))
    keep, full = [], []
    for (a, b), (i0, i1) in zip(merged, cuts):
        n_i = i1 - i0
        if max_window <= 0 or n_inside <= max_window:
            share = n_i
        else:
            share = max(2, (int(max_window) * n_i) // n_inside)
        keep.append(i0 + decimate_index(y[i0:i1], share))
        if share >= n_i:
            full.append([a, b])
    outside = np.flatnonzero(~inside)
    keep.append(outside[decimate_index(y[outside], max_outside)])
    return np.unique(np.concatenate(keep)).astype(np.int64), full


def shipped_gaps(cover, idx) -> np.ndarray:
    """The steps ``k`` (from kept point ``idx[k]`` to ``idx[k + 1]``) over which some step of
    the whole axis is not covered (``cover``: one flag per step of the whole axis,
    :func:`lcmsdeconv.core.profile.union_cover`): no scan measured m/z there."""
    idx = np.asarray(idx, dtype=np.int64)
    if idx.size < 2:
        return np.zeros(0, dtype=np.int64)
    uncovered = np.concatenate([[0], np.cumsum(~np.asarray(cover, dtype=bool))])
    return np.flatnonzero(uncovered[idx[1:]] - uncovered[idx[:-1]] > 0)


def _xy(x, y, max_points: int, xkey: str = "t") -> dict:
    """A trace as plain lists, decimated to ``max_points``."""
    xs, ys = decimate(x, y, max_points)
    return {xkey: xs.tolist(), "y": ys.tolist()}


# ------------------------------------------------------------------ the run's scans and traces
def chromatogram_key(kind: str, name: str, polarity: int | None = None) -> str:
    """A trace's key: ``tic:1``, ``bpc:-1`` (computed from the scans, per polarity),
    ``uv:<name>`` (a UV trace), ``other:<name>`` (any other trace the file holds)."""
    if kind in ("tic", "bpc"):
        return f"{kind}:{int(polarity)}"
    return f"{kind}:{name}"


def _polarity_name(kind: str, polarity: int) -> str:
    return f"{kind.upper()}{'+' if polarity > 0 else '-'}"


def run_chromatograms(run, uv_traces=None) -> list[dict]:
    """The run's traces: the TIC and the BPC of each polarity (as :meth:`Run.tic` and
    :meth:`Run.bpc` compute them), each UV trace (``uv_traces`` by name in place of the run's
    own, as processing read them: a blank subtracted) and every other trace of the file (kind
    "other": the LC's sensors, the file's own TIC). Each ``{key, name, kind, unit, polarity, t,
    y}`` with ``t`` (min) and ``y`` float64 arrays; a UV file attached to the run
    (:func:`lcmsdeconv.io.mzml.attach_uv_csv`) has ``attached`` true besides."""
    out = []
    for pol in run.polarities:
        for kind, ch in (("tic", run.tic(pol)), ("bpc", run.bpc(pol))):
            out.append({"key": chromatogram_key(kind, "", pol), "name": _polarity_name(kind, pol),
                        "kind": kind, "unit": "counts", "polarity": int(pol),
                        "t": np.asarray(ch.time, dtype=float),
                        "y": np.asarray(ch.intensity, dtype=float)})
    uv_traces = uv_traces or {}
    for name, ch in run.chromatograms.items():
        kind = "uv" if ch.kind == "uv" else "other"
        attached = kind == "uv" and bool(ch.meta.get("attached"))
        ch = uv_traces.get(name, ch) if kind == "uv" else ch
        out.append({"key": chromatogram_key(kind, name), "name": name, "kind": kind,
                    "unit": ch.unit, "polarity": None,
                    "t": np.asarray(ch.time, dtype=float),
                    "y": np.asarray(ch.intensity, dtype=float),
                    **({"attached": True} if attached else {})})
    return out


def view_store(run) -> dict:
    """The run's MS scans as flat arrays: ``rt`` (min, float64, n scans), ``pol`` (int8, +1 or
    -1), ``off`` (uint32, n + 1: scan i's points are ``off[i]:off[i+1]``), ``mz`` (float64) and
    ``inten`` (float32) of every scan one after the other, ``prof`` (uint8, n: 1 where the scan
    is read as a profile, as :meth:`Run.sum_frames` reads it, 0 where it is centroided),
    ``kind`` ("profile" where every scan is, else "centroid") and ``chrom``
    (:func:`run_chromatograms`)."""
    spectra = run.spectra
    n = len(spectra)
    rt = np.fromiter((s.rt for s in spectra), dtype=np.float64, count=n)
    pol = np.fromiter((1 if s.polarity >= 0 else -1 for s in spectra), dtype=np.int8, count=n)
    sizes = np.fromiter((s.mz.size for s in spectra), dtype=np.int64, count=n)
    off = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(sizes, out=off[1:])
    if off[-1] > np.iinfo(np.uint32).max:
        raise MemoryError("the run holds more points than one array can address")
    mz = (np.concatenate([np.asarray(s.mz, dtype=np.float64) for s in spectra]) if n
          else np.zeros(0, dtype=np.float64))
    inten = (np.concatenate([np.asarray(s.intensity, dtype=np.float32) for s in spectra]) if n
             else np.zeros(0, dtype=np.float32))
    prof = np.fromiter((0 if s.is_profile is False else 1 for s in spectra), dtype=np.uint8,
                       count=n)
    profile = n > 0 and bool(prof.all())
    return {"rt": rt, "pol": pol, "off": off.astype(np.uint32), "mz": mz, "inten": inten,
            "prof": prof, "kind": "profile" if profile else "centroid",
            "chrom": run_chromatograms(run)}


# ------------------------------------------------------------------ windows
def _half_window(mass: float) -> float:
    try:
        from .features.charge_check import _half_window as half
    except ImportError:  # pragma: no cover - the test's own rule
        return 3.0 + 0.5 * min(1.0, mass / 5000.0)
    return float(half(mass))


def state_window(mass: float, z: int, polarity: int,
                 carrier: str | None = None) -> tuple[float, float, float]:
    """The m/z window of a species of (average) ``mass`` at charge ``z``: its centre ``mass / z
    + carrier`` and its ends, half a width of ``_half_window(mass) / z`` either side, the window
    the isotope-peak test of charge states reads the state in
    (:func:`lcmsdeconv.features.charge_check.check_species`)."""
    from .chem.adducts import carrier_mass

    z = int(z)
    centre = float(mass) / z + carrier_mass(polarity, carrier)
    half = _half_window(float(mass)) / z
    return centre, centre - half, centre + half


def state_zoom(st: dict) -> tuple[float, float]:
    """The m/z range the browser's charge-state button zooms the species' spectrum to: the
    state's window (``mz_lo``, ``mz_hi``) widened either side by ``ZOOM_PAD`` of its width, at
    least ``ZOOM_MIN_PAD / |z|``. ``selectState`` in ``web/app/src/ui/review.js`` computes the
    same numbers, in the same order (a zoom inside a range kept whole asks for nothing more)."""
    lo, hi = float(st["mz_lo"]), float(st["mz_hi"])
    pad = max(ZOOM_PAD * (hi - lo), ZOOM_MIN_PAD / abs(int(st["z"])))
    return lo - pad, hi + pad


def window_traces(spectra, windows) -> list[tuple[np.ndarray, np.ndarray]]:
    """The summed intensity in each window ``(polarity, rt_lo, rt_hi, mz_lo, mz_hi)`` of every
    scan of that polarity within its time span (as :meth:`Run.eic` sums a scan: float64), in
    one pass over the scans: per window, ``(t, y)``."""
    if not windows:
        return []
    arr = np.asarray(windows, dtype=float).reshape(len(windows), 5)
    wpol, wt0, wt1, wlo, whi = arr.T
    rec_w, rec_t, rec_y = [], [], []
    for s in spectra:
        m = (wpol == (1 if s.polarity >= 0 else -1)) & (wt0 <= s.rt) & (s.rt <= wt1)
        if not m.any():
            continue
        idx = np.flatnonzero(m)
        mz = s.mz
        c = np.zeros(mz.size + 1)
        np.cumsum(s.intensity, dtype=np.float64, out=c[1:])
        i0 = np.searchsorted(mz, wlo[idx])
        i1 = np.searchsorted(mz, whi[idx], side="right")
        rec_w.append(idx)
        rec_t.append(np.full(idx.size, float(s.rt)))
        rec_y.append(np.maximum(c[i1] - c[i0], 0.0))
    out = [(np.zeros(0), np.zeros(0)) for _ in windows]
    if not rec_w:
        return out
    w = np.concatenate(rec_w)
    t = np.concatenate(rec_t)
    y = np.concatenate(rec_y)
    order = np.argsort(w, kind="stable")  # each window's points stay in scan order
    w, t, y = w[order], t[order], y[order]
    cuts = np.searchsorted(w, np.arange(len(windows) + 1))
    for k in range(len(windows)):
        a, b = cuts[k], cuts[k + 1]
        if b > a:
            out[k] = (t[a:b], y[a:b])
    return out


def _support(t: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """The first and last time a trace is above zero (its ends where it never is)."""
    nz = np.flatnonzero(y > 0)
    if nz.size == 0:
        return float(t[0]), float(t[-1])
    return float(t[nz[0]]), float(t[nz[-1]])


def _region_bounds(result, species) -> tuple[float, float] | None:
    """The bounds of the region the species was found in (its polarity's region of its
    ``region_id``), None where the result holds none."""
    pol = 1 if species.polarity >= 0 else -1
    for r in getattr(result, "regions", None) or ():
        if int(r.id) == int(species.region_id) and (1 if r.polarity >= 0 else -1) == pol:
            return float(r.start), float(r.end)
    return None


def _apex_peak(result, species) -> tuple[float, float] | None:
    """The start and end of the peak of the species' integrated deconvolved trace that holds
    its apex (the tallest where several do), None where the result did not integrate the trace
    (processing integrates the first ``report.max_species_plots * 4`` species) or no peak holds
    the apex."""
    try:
        ch = result.species_eic(species)
    except Exception:
        return None
    table = (getattr(result, "peak_tables", None) or {}).get(ch.name)
    held = (getattr(result, "chromatograms", None) or {}).get(ch.name)
    if table is None or held is None or not len(table):
        return None
    mine = np.asarray(species.intensity, dtype=float)
    theirs = np.asarray(held.intensity, dtype=float)
    if mine.shape != theirs.shape or not np.array_equal(mine, theirs):
        return None  # another species' trace of the same name
    apex = float(species.rt_apex)
    holding = [p for p in table.peaks if p.start <= apex <= p.end]
    if not holding:
        return None
    p = max(holding, key=lambda q: q.height)
    return float(p.start), float(p.end)


def species_bounds(result, species) -> dict:
    """Where a species elutes: ``rt_start`` and ``rt_end``, read from ``source`` "peak" (the
    peak of its integrated deconvolved trace that holds its apex, cut to where the trace is
    above zero), else "region" (the bounds of the region it was found in), else "trace" (the
    first and last time its deconvolved trace is above zero); also ``band`` (the region's
    bounds, or None), ``trace_span`` (where the trace is above zero: the span its amount is
    summed over) and ``half_height`` (the apex's span at half height)."""
    t = np.asarray(species.time, dtype=float)
    y = np.asarray(species.intensity, dtype=float)
    apex = float(species.rt_apex) if t.size else float("nan")
    span = _support(t, y) if t.size else (apex, apex)
    half = half_height_span(t, y, apex) if t.size else (apex, apex)
    band = _region_bounds(result, species)
    peak = _apex_peak(result, species)
    if peak is not None:
        lo, hi = max(peak[0], span[0]), min(peak[1], span[1])
        if hi < lo:
            lo, hi = peak
        bounds, source = (lo, hi), "peak"
    elif band is not None:
        bounds, source = band, "region"
    else:
        bounds, source = span, "trace"
    return {"rt_start": float(bounds[0]), "rt_end": float(bounds[1]), "source": source,
            "band": None if band is None else [float(band[0]), float(band[1])],
            "trace_span": [float(span[0]), float(span[1])],
            "half_height": [float(half[0]), float(half[1])]}


def half_height_span(t, y, apex_rt: float) -> tuple[float, float]:
    """The times either side of the apex nearest ``apex_rt`` where the trace falls below half
    the apex's height (the last points at or above it)."""
    t = np.asarray(t, dtype=float)
    y = np.asarray(y, dtype=float)
    if t.size == 0:
        return float(apex_rt), float(apex_rt)
    i = int(np.argmin(np.abs(t - apex_rt)))
    if not y[i] > 0:
        i = int(np.argmax(y))
    level = 0.5 * float(y[i])
    below = np.flatnonzero(y < level)
    left = below[below < i]
    right = below[below > i]
    lo = int(left[-1]) + 1 if left.size else 0
    hi = int(right[0]) - 1 if right.size else t.size - 1
    return float(t[lo]), float(t[hi])


# ------------------------------------------------------------------ the UV-to-MS delay
#: where a delay shown came from (``delay_from``)
DELAY_SOURCES_ZH = {"method": "方法设定", "volume": "体积÷流速", "estimate": "本运行估计",
                    "display": "显示用估计", "none": "无延迟信息，显示原始 UV 时间"}


def display_uv_delay(result, run=None) -> dict:
    """The UV-to-MS delay to draw UV traces with: the one processing used
    (``result.uv_delay``), else, where it left none (the UV purity's scope is "all" and the method
    sets none), this run's estimate (:func:`lcmsdeconv.process.uv_delay_setting` with
    ``estimate``), marked ``delay_from`` "display"; 0 where there is none. ``{delay_min,
    delay_from, label_zh}``; the UV maps onto the MS axis as UV time - delay."""
    rec = dict(getattr(result, "uv_delay", None) or {})
    delay, source = rec.get("delay_min"), rec.get("delay_from")
    if delay is None and run is not None:
        uvs = [c for c in getattr(result, "chromatograms", {}).values() if c.kind == "uv"]
        if uvs and result.species:
            try:
                from .core.method import analysis_window
                from .process import uv_delay_setting

                window = analysis_window(result.method)
                uv = uvs[0] if window is None else uvs[0].sliced(*window)
                est = uv_delay_setting(result.method, run, uv, result.species, window,
                                       estimate=True)
                if est.get("delay_min") is not None and est.get("delay_from") != "none":
                    delay = est["delay_min"]
                    source = "display" if est.get("delay_from") == "estimate" else est["delay_from"]
            except Exception:  # a display aid only: never fails the views
                delay = None
    if delay is None:
        delay, source = 0.0, "none"
    source = source or "none"
    return {"delay_min": float(delay), "delay_from": source,
            "label_zh": DELAY_SOURCES_ZH.get(source, source)}


# ------------------------------------------------------------------ per species
def _comb(species, states: list[dict]) -> list[dict]:
    """Each state's m/z and the m/z of the class's isotopes at it (from ``COMB_MIN_REL`` of the
    tallest), placed at the species' monoisotopic mass where that is its reported mass, else at
    its average mass."""
    from .chem.adducts import carrier_mass

    mass_avg = float(species.mass_average if species.mass_average is not None else species.mass)
    iso_masses = np.zeros(0)
    rel = np.zeros(0)
    try:
        from .chem.classes import class_isotope_pattern

        pat = class_isotope_pattern(mass_avg, species.compound_class).truncated(COMB_MIN_REL)
        if species.mass_type == "mono" and species.mass_mono is not None:
            iso_masses = pat.masses - pat.mono_mass + float(species.mass_mono)
        else:
            iso_masses = pat.masses - pat.average_mass + mass_avg
        rel = pat.normalized("max")
    except (KeyError, ValueError, TypeError):
        pass
    carrier = carrier_mass(species.polarity, getattr(species, "charge_carrier", None))
    out = []
    for st in states:
        z = st["z"]
        out.append({"z": z, "mz": st["mz"], "status": st["status"],
                    "isotopes": (iso_masses / z + carrier).tolist(),
                    "abundances": rel.tolist()})
    return out


def _states(species) -> list[dict]:
    """The species' fitted charge states (those with an amount), each with its window, its
    status in the tables (listed or unconfirmed: :meth:`Species.listed_charges`), what the
    isotope-peak test said of it, and its share of the fitted amount."""
    mass = float(species.mass_average if species.mass_average is not None else species.mass)
    listed = set(species.listed_charges())
    check = species.charge_check or {}
    tested = check.get("states", {}) if isinstance(check, dict) else {}
    total = sum(v for v in species.charges.values() if v > 0)
    out = []
    for z in sorted(int(k) for k, v in species.charges.items() if v > 0):
        centre, lo, hi = state_window(mass, z, species.polarity,
                                      getattr(species, "charge_carrier", None))
        rec = tested.get(z, tested.get(str(z))) or {}
        out.append({"z": z, "mz": centre, "mz_lo": lo, "mz_hi": hi,
                    "status": "listed" if z in listed else "unconfirmed",
                    "check": rec.get("status"), "reason": rec.get("reason"),
                    "share": (float(species.charges.get(z, species.charges.get(str(z), 0.0)))
                              / total if total > 0 else None),
                    "window_source": "charge_check"})
    return out


def _scan_step(times: np.ndarray) -> float:
    return float(np.median(np.diff(times))) if times.size > 1 else 0.0


#: the least a species' window reaches beyond its bounds (min)
MIN_WINDOW_PAD = 0.05


def window_of(bounds: dict, apex: float, times: np.ndarray) -> tuple[float, float]:
    """The retention-time window a species is looked at in: its bounds
    (:func:`species_bounds`) and its apex's half-height span, padded either side by one peak
    width (the half-height span's, at least three scans and :data:`MIN_WINDOW_PAD`), within the
    scans' times ``times``."""
    h0, h1 = bounds["half_height"]
    start = min(bounds["rt_start"], h0)
    end = max(bounds["rt_end"], h1)
    if not (np.isfinite(start) and np.isfinite(end)):
        start = end = apex
    pad = max(h1 - h0 if np.isfinite(h1 - h0) else 0.0, 3.0 * _scan_step(times), MIN_WINDOW_PAD)
    lo, hi = start - pad, end + pad
    if times.size:
        lo, hi = max(lo, float(times[0])), min(hi, float(times[-1]))
        if not hi >= lo:
            lo, hi = float(times[0]), float(times[-1])
    return float(lo), float(hi)


def species_views(result, run, uv_delay: dict | None = None,
                  max_eic_points: int = MAX_EIC_POINTS,
                  max_spectrum_points: int = MAX_SPECTRUM_POINTS,
                  max_window_points: int = MAX_WINDOW_POINTS) -> dict[int, dict]:
    """Each species' view data, by id (see the module text): ``{rt_window, apex_rt, states,
    deconv_eic, spectrum, comb, uv}``. ``run`` is the run as processing read it (the scans of the
    polarities stated, the lock-mass correction applied). Every array is a plain list. A
    spectrum keeps every point inside its states' zoom ranges up to ``max_window_points`` and
    ``max_spectrum_points`` outside them (:func:`keep_points`)."""
    species = list(getattr(result, "species", ()) or ())
    if not species:
        return {}
    by_pol: dict[int, list] = {}
    for s in run.spectra:
        by_pol.setdefault(1 if s.polarity >= 0 else -1, []).append(s)
    times = {p: np.array([s.rt for s in fr], dtype=float) for p, fr in by_pol.items()}
    uv_delay = uv_delay if uv_delay is not None else display_uv_delay(result, run)
    uv = next((c for c in result.chromatograms.values() if c.kind == "uv"), None)
    if uv is None:  # an attached UV file, else the first UV trace (Run.processing_uv)
        uv = run.processing_uv()

    plans = []
    windows = []
    for sp in species:
        pol = 1 if sp.polarity >= 0 else -1
        t = np.asarray(sp.time, dtype=float)
        y = np.asarray(sp.intensity, dtype=float)
        apex = float(sp.rt_apex) if t.size else float("nan")
        ts = times.get(pol, np.zeros(0))
        bounds = species_bounds(result, sp)
        lo, hi = window_of(bounds, apex, ts)
        h0, h1 = bounds["half_height"]
        states = _states(sp)
        first = len(windows)
        windows.extend((pol, lo, hi, st["mz_lo"], st["mz_hi"]) for st in states)
        plans.append((sp, pol, t, y, apex, bounds, (h0, h1), (lo, hi), states, first))

    traces = window_traces(run.spectra, windows)

    out: dict[int, dict] = {}
    for sp, pol, t, y, apex, bounds, (h0, h1), (lo, hi), states, first in plans:
        for k, st in enumerate(states):
            et, ey = traces[first + k]
            st["eic"] = _xy(et, ey, max_eic_points)
        deic = _xy(t, y, max_eic_points) if t.size else None
        spectrum = _spectrum(run, by_pol.get(pol, []), times.get(pol, np.zeros(0)), states,
                             apex, h0, h1, max_spectrum_points, max_window_points)
        uv_view = None
        if uv is not None and uv.time.size:
            tu = np.asarray(uv.time, dtype=float) - uv_delay["delay_min"]
            m = (tu >= lo) & (tu <= hi)
            uv_view = {**_xy(tu[m], np.asarray(uv.intensity, dtype=float)[m], max_eic_points),
                       "name": uv.name, "unit": uv.unit, "delay_min": uv_delay["delay_min"],
                       "delay_from": uv_delay["delay_from"], "label_zh": uv_delay["label_zh"]}
        out[int(sp.id)] = {
            "rt_window": [float(lo), float(hi)], "apex_rt": apex,
            "half_height": [float(h0), float(h1)],
            "rt_bounds": [bounds["rt_start"], bounds["rt_end"]],
            "rt_bounds_source": bounds["source"], "band": bounds["band"],
            "states": states, "deconv_eic": deic, "spectrum": spectrum,
            "comb": _comb(sp, states), "uv": uv_view}
    return out


def average_spectrum(run, parts: list, n_scans: int) -> tuple[np.ndarray, np.ndarray,
                                                                np.ndarray]:
    """The scans ``parts`` (each cut to the m/z range) summed as :meth:`Run.sum_frames` sums
    them, divided by ``n_scans`` (the scans averaged, those with nothing in the range
    included): ``x`` (sorted), ``y`` (float64, the sum in single precision as ``sum_frames``
    gives it, then divided) and ``cover`` (one flag per step of ``x``: some profile scan holds
    a linear piece there, :func:`lcmsdeconv.core.profile.union_cover`; centroided scans hold
    none; scans on one axis, which ``sum_frames`` adds point by point, cover the steps of the
    axis inside a piece of it: where no m/z is written twice, those that are not its gaps).
    ``web/app/src/spectrum_core.js`` computes the same for a zoomed range."""
    from .core.profile import union_cover

    s = run.sum_frames(parts)
    x = np.asarray(s.mz, dtype=float)
    y = np.asarray(s.intensity, dtype=float) / n_scans
    if x.size > 1 and np.any(np.diff(x) < 0):
        o = np.argsort(x, kind="stable")
        x, y = x[o], y[o]
    prof = [f for f in parts if f.is_profile is not False]
    ref = prof[0] if prof else None
    if ref is not None and all(f.mz.size == ref.mz.size and np.array_equal(f.mz, ref.mz)
                               for f in prof[1:]):
        prof = [ref]  # scans on one axis: one of them holds every piece any of them holds
    cover = union_cover([(f.mz, f.intensity) for f in prof], x)
    return x, y, cover


def _spectrum(run, frames: list, times: np.ndarray, states: list[dict], apex: float, h0: float,
              h1: float, max_points: int, max_window: int = MAX_WINDOW_POINTS) -> dict:
    """The scans within the apex's half-height span averaged (summed as
    :meth:`Run.sum_frames` sums them, divided by their number), over the m/z range of the
    states' windows (and a little beyond): every point inside the states' zoom ranges
    (:func:`state_zoom`) up to ``max_window`` of them, the rest decimated to ``max_points``
    (:func:`keep_points`); with the size of the whole average (``points``), the zoom ranges
    kept whole (``full``) and the steps between kept points no scan measured (``gaps``)."""
    empty = {"mz": [], "y": [], "rt": [h0, h1], "scans": 0, "mz_range": None, "points": 0,
             "full": [], "gaps": []}
    if not frames or times.size == 0:
        return empty
    sel = [f for f, rt in zip(frames, times) if h0 <= rt <= h1]
    if not sel:
        sel = [frames[int(np.argmin(np.abs(times - apex)))]] if np.isfinite(apex) else []
    if not sel:
        return empty
    if states:
        lo = min(st["mz_lo"] for st in states)
        hi = max(st["mz_hi"] for st in states)
        pad = 0.05 * (hi - lo) + 1.0
        lo, hi = lo - pad, hi + pad
    else:
        lo = min(float(f.mz[0]) for f in sel if f.mz.size) if any(f.mz.size for f in sel) else 0.0
        hi = max(float(f.mz[-1]) for f in sel if f.mz.size) if any(f.mz.size for f in sel) else 0.0
    parts = [f.sliced(lo, hi) for f in sel]
    parts = [f for f in parts if f.mz.size]
    rt = [float(sel[0].rt), float(sel[-1].rt)]
    if not parts:
        return dict(empty, rt=rt, scans=len(sel), mz_range=[lo, hi])
    x, y, cover = average_spectrum(run, parts, len(sel))
    idx, full = keep_points(x, y, [state_zoom(st) for st in states], max_window, max_points)
    return {"mz": x[idx].tolist(), "y": y[idx].tolist(), "rt": rt, "scans": len(sel),
            "mz_range": [lo, hi], "points": int(x.size), "full": full,
            "gaps": shipped_gaps(cover, idx).tolist()}
