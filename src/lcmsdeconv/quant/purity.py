"""Purity, potency and MS-purity calculations."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..core._compat import trapezoid
from ..core.model import Peak, PeakTable, Species
from ..features.annotate import listed_species


@dataclass
class Calibration:
    """External-standard calibration or a plain response factor."""

    mode: str = "none"  # none | external | response_factor
    slope: float = 1.0
    intercept: float = 0.0
    r_squared: float = 0.0
    weighting: str = "none"
    amount_unit: str = "mg/mL"
    n_levels: int = 0

    def amount(self, area: float) -> float | None:
        if self.mode == "none":
            return None
        if self.mode == "response_factor":
            return area * self.slope
        if abs(self.slope) < 1e-15:
            return None
        return (area - self.intercept) / self.slope

    def to_dict(self) -> dict:
        return {"mode": self.mode, "slope": self.slope, "intercept": self.intercept,
                "r_squared": self.r_squared, "weighting": self.weighting,
                "amount_unit": self.amount_unit, "n_levels": self.n_levels}


def fit_calibration(levels: list[list[float]], weighting: str = "none",
                    force_zero: bool = False, amount_unit: str = "mg/mL") -> Calibration:
    """Least-squares calibration of area against amount, optionally 1/x or 1/x^2 weighted."""
    pts = np.asarray([lv for lv in levels if len(lv) >= 2], dtype=float)
    if pts.shape[0] < 2:
        return Calibration("none")
    amount, area = pts[:, 0], pts[:, 1]
    w = np.ones_like(amount)
    if weighting == "1/x":
        w = 1.0 / np.clip(np.abs(amount), 1e-12, None)
    elif weighting in ("1/x2", "1/x^2"):
        w = 1.0 / np.clip(amount**2, 1e-12, None)
    if force_zero:
        slope = float(np.sum(w * amount * area) / max(np.sum(w * amount**2), 1e-12))
        intercept = 0.0
    else:
        sw = w.sum()
        mx = np.sum(w * amount) / sw
        my = np.sum(w * area) / sw
        sxx = np.sum(w * (amount - mx) ** 2)
        sxy = np.sum(w * (amount - mx) * (area - my))
        slope = float(sxy / max(sxx, 1e-12))
        intercept = float(my - slope * mx)
    pred = slope * amount + intercept
    ss_res = float(np.sum(w * (area - pred) ** 2))
    ss_tot = float(np.sum(w * (area - np.average(area, weights=w)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    return Calibration("external", slope, intercept, r2, weighting, amount_unit, int(pts.shape[0]))


@dataclass
class PurityResult:
    signal: str
    rows: list[dict] = field(default_factory=list)
    main_peak_id: int | None = None
    total_area: float = 0.0

    def to_dict(self) -> dict:
        return {"signal": self.signal, "main_peak_id": self.main_peak_id,
                "total_area": self.total_area, "rows": self.rows}


def area_percent_purity(table: PeakTable, main_peak: Peak | None = None,
                        exclude_flags: tuple[str, ...] = ("solvent",),
                        scope: dict | None = None) -> PurityResult:
    """Classic area-% purity over a peak table.

    ``scope`` (:func:`uv_scope`, with ``scope["primary"]`` the reading the purity follows), where
    given, lists every peak of the table, each counted in the readings the scope says
    (``counted_in``): the total, the area %, the main peak (the largest counted) are the primary
    reading's, and each row gets ``counted``, ``counted_in``, ``excluded`` (the primary
    reading's reason, None where it counts), ``area_pct`` (None where not counted),
    ``area_pct_all``, ``ms_relative_response``, ``ion_excess_z`` and ``same_species_as``, and
    the scope's flag where it sets one. Without it the rows are 0.1.2's (``exclude_flags``
    peaks left out)."""
    if scope is not None:
        return _scoped_purity(table, scope, main_peak)
    peaks = [p for p in table.peaks if not any(f in p.flags for f in exclude_flags)]
    total = sum(p.area for p in peaks)
    if main_peak is None and peaks:
        main_peak = max(peaks, key=lambda p: p.area)
    rows = []
    for p in sorted(peaks, key=lambda x: x.rt):
        rows.append({
            "id": p.id, "name": p.name, "rt": p.rt, "area": p.area, "height": p.height,
            "area_pct": 100.0 * p.area / total if total > 0 else 0.0,
            "code": p.code, "width_half": p.width_half, "tailing": p.tailing,
            "is_main": main_peak is not None and p.id == main_peak.id,
            "flags": list(p.flags),
        })
    return PurityResult(table.signal, rows, main_peak.id if main_peak else None, total)


def _scoped_purity(table: PeakTable, scope: dict, main_peak: Peak | None = None) -> PurityResult:
    """:func:`area_percent_purity` with a UV purity scope (see there)."""
    primary = scope["primary"]
    per = scope["peaks"]
    peaks = sorted(table.peaks, key=lambda x: x.rt)
    counted = [p for p in peaks if primary in per[p.id]["counted_in"]]
    total = sum(p.area for p in counted)
    total_all = sum(p.area for p in peaks if "all" in per[p.id]["counted_in"])
    if main_peak is None and counted:
        main_peak = max(counted, key=lambda p: p.area)
    rows = []
    for p in peaks:
        e = per[p.id]
        yes = primary in e["counted_in"]
        rows.append({
            "id": p.id, "name": p.name, "rt": p.rt, "area": p.area, "height": p.height,
            "area_pct": (100.0 * p.area / total if total > 0 else 0.0) if yes else None,
            "code": p.code, "width_half": p.width_half, "tailing": p.tailing,
            "is_main": main_peak is not None and p.id == main_peak.id,
            "flags": list(p.flags) + ([e["flag"]] if e.get("flag") else []),
            "counted": yes,
            "counted_in": list(e["counted_in"]),
            "excluded": None if yes else e["reasons"][primary],
            "area_pct_all": ((100.0 * p.area / total_all if total_all > 0 else 0.0)
                             if "all" in e["counted_in"] else None),
            "ms_relative_response": e["ms_relative_response"],
            "ion_excess_z": e["ion_excess_z"],
            "same_species_as": e["same_species_as"],
        })
    return PurityResult(table.signal, rows, main_peak.id if main_peak else None, total)


# ------------------------------------------------------------------ the UV purity's scope
#: the readings of a scoped UV purity, in the order they are written
READINGS = ("all", "sample", "ms")

#: why a UV peak does not count, by rule (:func:`uv_scope`); "floor" is the ms reading's
REASONS = {
    "solvent": "solvent peak (method event)",
    "outside": "outside the sample's elution (void, wash or system peak)",
    "hump": "broad hump (column wash or gradient), not a peak",
    "no_ions": "no ions over its span: a UV-only feature (detector step, baseline disturbance)",
    "floor": "its species signal is below the floor (quant.uv_ms_min_response)",
}

#: the flag of a UV peak the sample reading counts although it carries no species of the
#: method's class (ions over its span, species signal below the floor)
CHECK_FLAG = "ions but no species of the method's class: counted; check"

#: an ion excess below this many noise units is no evidence of ions (rule no_ions)
ION_EXCESS_MIN_Z = 3.0
#: the ion trace's local baseline: this percentile over a window of this many minutes
ION_BASELINE_PERCENTILE = 10.0
ION_BASELINE_WINDOW_MIN = 2.0
#: a normal noise's 10th percentile lies this many standard deviations below its middle: the
#: excess is read above the baseline raised by that much, so that noise alone sums to nothing
_P10_BELOW_MEDIAN = 1.2816
#: species of at least this percent of the listed species (base forms) set the sample's zone
ZONE_MIN_PERCENT = 0.1
#: a piece is the same species as its neighbour where that neighbour's dominant species holds
#: at least this share of the piece's species signal
SAME_SPECIES_SHARE = 0.5


def _root_ids(species) -> dict[int, int]:
    """Each species' id, mapped to its parent's where it is a listed species' adduct form: the
    molecule the signal belongs to."""
    by_id = {s.id: s for s in species}
    out = {}
    for s in species:
        p = by_id.get(s.adduct_form_of) if s.adduct_form_of is not None else None
        out[s.id] = p.id if p is not None and p is not s and p.adduct_form_of is None else s.id
    return out


def species_signal_in_spans(spans, species) -> list[dict[int, float]]:
    """Per span (start, end) on the MS time axis: the deconvolved ion signal of each species
    (every species and adduct form; forms under their parent's id) within it, {id: signal}."""
    roots = _root_ids(species)
    out = []
    for lo, hi in spans:
        got: dict[int, float] = {}
        for s in species:
            t = np.asarray(s.time, dtype=float)
            if t.size < 2 or t[-1] < lo or t[0] > hi:
                continue
            y = np.asarray(s.intensity, dtype=float)
            m = (t >= lo) & (t <= hi)
            n = int(m.sum())
            if n >= 2:
                v = float(trapezoid(y[m], t[m]))
            elif n == 1:
                v = float(y[m][0]) * float(np.median(np.diff(t)))
            else:
                continue
            if v > 0:
                got[roots[s.id]] = got.get(roots[s.id], 0.0) + v
        out.append(got)
    return out


def ms_signal_in_spans(spans, species, delay: float) -> list[float]:
    """Per UV time span (start, end): the deconvolved ion signal of ``species`` (every species
    and adduct form) within the span moved onto the MS time axis, MS time = UV time - ``delay``
    (``delay`` as :func:`lcmsdeconv.quant.saturation.estimate_uv_delay` gives it: negative where
    the MS lags)."""
    moved = [(a - delay, b - delay) for a, b in spans]
    return [sum(d.values()) for d in species_signal_in_spans(moved, species)]


def uv_ms_delay(species, uv, max_delay: float = 0.6, half_span: float = 1.5) -> float | None:
    """The UV-to-MS delay (minutes, as :func:`lcmsdeconv.quant.saturation.estimate_uv_delay`)
    from the deconvolved species' summed trace against the UV trace, both read within
    ``half_span`` minutes of the summed trace's highest point (the sample's strongest elution):
    the void, the column wash, UV-only features and stray readings elsewhere in the run do not
    steer it. None without species signal."""
    from ..core.model import Chromatogram
    from .saturation import estimate_uv_delay

    times = sorted({float(x) for s in species for x in np.asarray(s.time, dtype=float)})
    if len(times) < 5 or uv is None or uv.time.size < 5:
        return None
    grid = np.asarray(times)
    total = np.zeros(grid.size)
    for s in species:
        t = np.asarray(s.time, dtype=float)
        if t.size:
            total += np.interp(grid, t, np.asarray(s.intensity, dtype=float), left=0.0, right=0.0)
    if total.max() <= 0:
        return None
    apex = float(grid[int(np.argmax(total))])
    lo, hi = apex - half_span, apex + half_span
    keep = (grid >= lo) & (grid <= hi)
    if keep.sum() < 5:
        return None
    return estimate_uv_delay(Chromatogram(grid[keep], total[keep], "species", "tic"),
                             uv.sliced(lo, hi), max_delay)


def ion_excess_z(spans, traces) -> list[float | None]:
    """Per span (start, end) on the MS time axis: the ion trace's excess over the span, in noise
    units: the trace (``traces``, one per polarity: the TIC of the method's m/z range) above its
    local baseline (the rolling ``ION_BASELINE_PERCENTILE``th percentile over
    ``ION_BASELINE_WINDOW_MIN`` minutes, raised by the distance from a noise's 10th percentile to
    its middle), summed over the span's scans and divided by the local noise (the robust spread
    of the trace's scan-to-scan differences within a baseline window of the span's centre) times
    the square root of the scan count; the largest over the polarities. None where no trace has a
    scan in the span."""
    from scipy.ndimage import percentile_filter

    prepared = []
    for ch in traces:
        t = np.asarray(ch.time, dtype=float)
        y = np.asarray(ch.intensity, dtype=float)
        if t.size < 8:
            continue
        order = np.argsort(t)
        t, y = t[order], y[order]
        dt = float(np.median(np.diff(t))) or 1e-6
        size = int(max(3, round(ION_BASELINE_WINDOW_MIN / dt)))
        base = percentile_filter(y, ION_BASELINE_PERCENTILE, size=size, mode="nearest")
        prepared.append((t, y, base))
    out: list[float | None] = []
    half = ION_BASELINE_WINDOW_MIN / 2.0
    for lo, hi in spans:
        best = None
        for t, y, base in prepared:
            m = (t >= lo) & (t <= hi)
            n = int(m.sum())
            if n == 0:
                continue
            c = 0.5 * (lo + hi)
            w = (t >= c - half) & (t <= c + half)
            d = np.diff(y[w])
            noise = (float(1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2.0))
                     if d.size >= 4 else 0.0)
            if noise <= 0:
                continue
            excess = y[m] - base[m] - _P10_BELOW_MEDIAN * noise
            z = float(excess.sum() / (noise * np.sqrt(n)))
            best = z if best is None else max(best, z)
        out.append(best)
    return out


def _touching_runs(peaks) -> list[list]:
    """The runs of touching peaks (each starting where the one before ends), by start."""
    runs: list[list] = []
    for p in sorted(peaks, key=lambda q: q.start):
        if runs and p.start <= runs[-1][-1].end + 1e-9:
            runs[-1].append(p)
        else:
            runs.append([p])
    return runs


def run_fwhm(run, chrom) -> float:
    """A run of touching peaks' width at half its height above the straight line from the
    first one's baseline start to the last one's baseline end (minutes; 0 where not
    measurable)."""
    if chrom is None:
        return 0.0
    a, b = run[0].start, run[-1].end
    t = np.asarray(chrom.time, dtype=float)
    y = np.asarray(chrom.intensity, dtype=float)
    m = (t >= a) & (t <= b)
    if m.sum() < 3 or b <= a:
        return 0.0
    tt = t[m]
    base = run[0].baseline_start + (run[-1].baseline_end - run[0].baseline_start) * (tt - a) / (b - a)
    above = y[m] - base
    top = float(above.max())
    if top <= 0:
        return 0.0
    over = np.flatnonzero(above >= 0.5 * top)
    return float(tt[over[-1]] - tt[over[0]])


def _zone(species, delay: float, margin: float,
          leave_out: list[tuple[float, float]] | None = None) -> list[float] | None:
    """The sample's elution on the UV axis: from the first to the last apex of the listed
    species of at least :data:`ZONE_MIN_PERCENT` % (base forms), moved onto the UV axis and
    widened by ``margin`` minutes on each side; the species whose apex (on the UV axis) lies in
    one of the ``leave_out`` spans do not set it. None without such species."""
    listed = listed_species(list(species or []))
    total = sum(s.base_intensity for s in listed)
    if total <= 0:
        return None
    apexes = [s.rt_apex + delay for s in listed
              if s.rt_apex is not None and 100.0 * s.base_intensity / total >= ZONE_MIN_PERCENT]
    apexes = [a for a in apexes if not any(lo <= a <= hi for lo, hi in leave_out or [])]
    if not apexes:
        return None
    return [float(min(apexes) - margin), float(max(apexes) + margin)]


def uv_scope(table: PeakTable, species, chrom, delay: float | None, ion_traces,
             peak_width: float, min_relative_response: float = 0.02,
             hump_width: float = 0.0, zone_margin: float = 13.0, primary: str = "sample",
             tic_reference_width: float = 0.0) -> dict:
    """Which peaks of a UV peak table count in the UV purity, read three ways
    (:data:`READINGS`): every peak but a solvent event's (``all``); every peak not shown to be
    other than the sample's (``sample``); the peaks carrying the sample's species (``ms``).

    Per peak p, over its span on the MS axis (its start and end moved by ``delay``, MS time =
    UV time - delay, and widened by half ``peak_width`` each side): the species signal
    (:func:`species_signal_in_spans`) and ``ms_relative_response`` (signal per unit of UV area,
    relative to the UV peak holding the most signal; None where no peak holds any), and
    ``ion_excess_z`` (:func:`ion_excess_z` on ``ion_traces``). A broad run is a run of touching
    peaks wider at half height than ``hump_width`` reference widths that does not hold the peak
    with the most species signal (the reference width is ``peak_width``, or
    ``tic_reference_width`` where no peak holds species signal). The sample's zone: the listed
    species' apexes (>= 0.1 %) widened by ``zone_margin`` peak widths, leaving out the species
    whose apex lies in a broad run (a column wash elutes what the column kept: its species do
    not stretch the zone over it) unless no other species is left. The first rule that holds:
    solvent (code F or flag "solvent"); outside (wholly outside the zone, below the floor);
    hump (in a broad run whose peaks are all below the floor, or which lies wholly outside the
    zone); no_ions (in the zone, or no zone, ion excess below :data:`ION_EXCESS_MIN_Z`, below
    the floor); else sample (flag :data:`CHECK_FLAG` where below the floor). ``all`` leaves out the
    solvent peaks, ``sample`` the peaks of rules 1-4, ``ms`` those of rules 1-3 and those below
    the floor. Pieces of a cluster (valley or shoulder drops) whose dominant species is their
    neighbour's (towards the cluster's tallest piece), or of which the neighbour's dominant
    species holds at least half, are ``same_species_as`` that neighbour.

    Returns {"primary", "peaks": {id: {counted_in, reasons {reading: reason or None}, rule,
    ms_signal, ms_relative_response, ion_excess_z, in_zone, same_species_as, top_species,
    flag}}, "zone", "reference_peak", "hump_reference", "hump_reference_width"}."""
    peaks = sorted(table.peaks, key=lambda p: p.start)
    d = 0.0 if delay is None else float(delay)
    widen = 0.5 * max(float(peak_width), 0.0)
    spans = [(p.start - d - widen, p.end - d + widen) for p in peaks]
    signal = species_signal_in_spans(spans, list(species or []))
    ms = [sum(v.values()) for v in signal]
    ref = max(range(len(peaks)), key=lambda i: ms[i]) if peaks else None
    ref_ratio = (ms[ref] / peaks[ref].area if ref is not None and peaks[ref].area > 0 else 0.0)
    rel: list[float | None] = []
    for p, m in zip(peaks, ms):
        rel.append(None if ref_ratio <= 0 else ((m / p.area) / ref_ratio if p.area > 0 else 0.0))
    z_ion = ion_excess_z(spans, list(ion_traces or []))
    floor = float(min_relative_response)

    def low(i):
        return rel[i] is None or rel[i] < floor

    # the broad runs: wider at half height than hump_width reference widths, and not the run
    # holding the peak with the most species signal (the main elution is never a hump)
    has_signal = ref_ratio > 0
    ref_width = float(peak_width) if has_signal else float(tic_reference_width)
    index = {p.id: i for i, p in enumerate(peaks)}
    broad: list[tuple[list[int], float, float]] = []
    if hump_width > 0 and ref_width > 0:
        for run in _touching_runs(peaks):
            idx = [index[p.id] for p in run]
            if has_signal and ref in idx:
                continue
            if run_fwhm(run, chrom) > hump_width * ref_width:
                broad.append((idx, min(p.start for p in run), max(p.end for p in run)))
    # the zone, from the species that do not elute in a broad run (all of them where none is left)
    margin = float(zone_margin) * float(peak_width)
    zone = _zone(species, d, margin, [(a, b) for _idx, a, b in broad]) or _zone(species, d, margin)
    # rule 3: a broad run without the sample's species, or wholly outside the sample's elution
    humps: set[int] = set()
    for idx, a, b in broad:
        if all(low(i) for i in idx) or (zone is not None and (b < zone[0] or a > zone[1])):
            humps.update(peaks[i].id for i in idx)

    entries: dict[int, dict] = {}
    for i, p in enumerate(peaks):
        in_zone = None if zone is None else not (p.end < zone[0] or p.start > zone[1])
        if p.code.startswith("F") or "solvent" in p.flags:
            rule = "solvent"
        elif in_zone is False and low(i):
            rule = "outside"
        elif p.id in humps:
            rule = "hump"
        elif in_zone is not False and (z_ion[i] is None or z_ion[i] < ION_EXCESS_MIN_Z) and low(i):
            rule = "no_ions"
        else:
            rule = None
        counted_in = []
        reasons = {}
        reasons["all"] = REASONS["solvent"] if rule == "solvent" else None
        reasons["sample"] = REASONS[rule] if rule else None
        reasons["ms"] = (REASONS[rule] if rule in ("solvent", "outside", "hump")
                         else REASONS["floor"] if low(i) else None)
        for reading in READINGS:
            if reasons[reading] is None:
                counted_in.append(reading)
        total = ms[i]
        top = sorted(signal[i].items(), key=lambda kv: -kv[1])[:3]
        entries[p.id] = {
            "counted_in": counted_in, "reasons": reasons, "rule": rule or "sample",
            "ms_signal": total,
            "ms_relative_response": None if rel[i] is None else float(rel[i]),
            "ion_excess_z": None if z_ion[i] is None else float(z_ion[i]),
            "in_zone": in_zone, "same_species_as": None,
            "top_species": [{"species": int(k), "share": float(v / total)} for k, v in top]
            if total > 0 else [],
            "flag": CHECK_FLAG if rule is None and low(i) else None,
        }
    _same_species(peaks, signal, entries)
    return {"primary": primary, "peaks": entries, "zone": zone,
            "reference_peak": peaks[ref].id if ref is not None and has_signal else None,
            "hump_reference": "peak_width" if has_signal else "main TIC peak",
            "hump_reference_width": ref_width}


#: the run warning where a broad run that carries the sample's species is ruled a hump
#: (:func:`hump_species_warning`)
HUMP_WITH_SPECIES = "carry the sample's species but lie in a broad run outside its elution"


def hump_species_warning(table: PeakTable, scope: dict, min_relative_response: float = 0.02
                         ) -> str | None:
    """The run warning where peaks that ``scope`` (:func:`uv_scope`) rules a hump carry the
    sample's species (``ms_relative_response`` at the floor or above): a broad run wholly
    outside the zone the other species set, taken for a column wash, which a genuine broad
    elution of the sample far from every other species would be too; the spans (UV minutes)
    of the broad runs that hold them. None where there is none."""
    per = scope["peaks"]
    floor = float(min_relative_response)
    humps = [p for p in table.peaks if per[p.id]["rule"] == "hump"]
    spans = [(run[0].start, max(p.end for p in run)) for run in _touching_runs(humps)
             if any((per[p.id]["ms_relative_response"] or 0.0) >= floor for p in run)]
    if not spans:
        return None
    where = " and ".join(f"{a:.2f}-{b:.2f}" for a, b in spans)
    return (f"UV peaks at {where} min {HUMP_WITH_SPECIES} (taken for a column wash) and are not "
            f"counted in the UV purity's {scope['primary']} reading; set an analysis window, or "
            "check them")


def _same_species(peaks, signal, entries) -> None:
    """``same_species_as`` of the pieces of each cluster (touching peaks cut by valley or
    shoulder drops): a piece with species signal whose dominant species is that of its
    neighbour towards the cluster's tallest piece, or of which that neighbour's dominant species
    holds at least :data:`SAME_SPECIES_SHARE`, is marked with the neighbour's id."""
    index = {p.id: i for i, p in enumerate(peaks)}

    def dominant(i):
        return max(signal[i].items(), key=lambda kv: kv[1])[0] if signal[i] else None

    for run in _touching_runs(peaks):
        if len(run) < 2:
            continue
        top = max(range(len(run)), key=lambda k: run[k].height)
        for k, p in enumerate(run):
            if k == top:
                continue
            i = index[p.id]
            own = sum(signal[i].values())
            if own <= 0:
                continue  # no species signal: classified on its own, nothing inherited
            n = run[k + 1] if k < top else run[k - 1]
            dn = dominant(index[n.id])
            if dn is None:
                continue
            if dominant(i) == dn or signal[i].get(dn, 0.0) >= SAME_SPECIES_SHARE * own:
                entries[p.id]["same_species_as"] = n.id


def scope_readings(table: PeakTable, scope: dict) -> dict:
    """Each reading's main percent and count of peaks counted ({reading: {main_percent,
    n_counted}}), and ``main_percent_same_species``: the primary reading's main peak with the
    pieces chained to it by ``same_species_as`` (counted in the primary) merged into it."""
    per = scope["peaks"]
    out = {}
    for reading in READINGS:
        counted = [p for p in table.peaks if reading in per[p.id]["counted_in"]]
        total = sum(p.area for p in counted)
        main = max(counted, key=lambda p: p.area) if counted else None
        out[reading] = {"main_percent": (100.0 * main.area / total if main is not None
                                         and total > 0 else None),
                        "n_counted": len(counted)}
    primary = scope["primary"]
    counted = [p for p in table.peaks if primary in per[p.id]["counted_in"]]
    total = sum(p.area for p in counted)
    main = max(counted, key=lambda p: p.area) if counted else None
    same = None
    if main is not None and total > 0:
        chain = {main.id}
        grew = True
        while grew:
            grew = False
            for p in counted:
                if p.id not in chain and per[p.id]["same_species_as"] in chain:
                    chain.add(p.id)
                    grew = True
        same = 100.0 * sum(p.area for p in counted if p.id in chain) / total
    return {"readings": out, "main_percent_same_species": same}


def reading_percents(purity: dict) -> dict[str, dict[int, float]]:
    """Each reading's area % per peak id, from a scoped purity's rows (results.json's
    ``purity``): {reading: {peak id: %}} over the rows the reading counts."""
    rows = purity.get("rows") or []
    out = {}
    for reading in READINGS:
        counted = [r for r in rows if reading in (r.get("counted_in") or ())]
        total = sum(float(r["area"]) for r in counted)
        out[reading] = {r["id"]: (100.0 * float(r["area"]) / total if total > 0 else 0.0)
                        for r in counted}
    return out


#: the amount bases, as results.json names them (``basis``) and species.csv (``amount_basis``)
BASIS_BASE, BASIS_MERGED = "base form", "all forms"


def ms_purity(species: list[Species], main: Species | None = None, merged: bool = False,
              accounts: dict | None = None) -> dict:
    """Share of deconvolved ion signal belonging to the main species, base forms compared
    (:func:`lcmsdeconv.features.annotate.impurity_table` says why). A species marked as another's
    adduct form is no species of its own here: its signal counts in the all-forms total only.

    Both readings are given: ``main_percent_base`` (base forms) and ``main_percent_merged`` (each
    listed species' merged amount, its adduct forms counted in but those the guards keep out,
    :func:`lcmsdeconv.features.annotate.merged_amount_guards`); ``main_percent`` is the primary
    one, the merged where ``merged`` (``basis`` says which). The main species is the largest base
    form either way."""
    from ..features.annotate import form_accounts

    if not species:
        return {"main_percent": 0.0, "n_species": 0}
    listed = listed_species(species)
    total = sum(s.base_intensity for s in listed)
    if main is None:
        main = max(listed, key=lambda s: s.base_intensity)
    accounts = form_accounts(species) if accounts is None else accounts
    total_merged = sum(accounts[id(s)].merged for s in listed if id(s) in accounts)
    base_pct = 100.0 * main.base_intensity / total if total > 0 else 0.0
    acc = accounts.get(id(main))
    merged_pct = (100.0 * acc.merged / total_merged if acc is not None and total_merged > 0
                  else 0.0)
    return {
        "main_percent": merged_pct if merged else base_pct,
        "main_mass": main.mass,
        "main_mass_type": main.mass_type,
        "n_species": len(listed),
        "base_intensity": total,
        "total_intensity": sum(s.total_intensity for s in species),
        "main_percent_base": base_pct,
        "main_percent_merged": merged_pct,
        "basis": BASIS_MERGED if merged else BASIS_BASE,
    }


def potency(area: float, calibration: Calibration, sample_amount: float | None = None,
            dilution: float = 1.0) -> dict:
    """Amount (and % of nominal when a sample amount is given) from a calibrated area."""
    amt = calibration.amount(area)
    out = {"area": area, "amount": amt, "unit": calibration.amount_unit,
           "calibration": calibration.to_dict()}
    if amt is not None:
        amt = amt * dilution
        out["amount"] = amt
        if sample_amount:
            out["percent_of_nominal"] = 100.0 * amt / sample_amount
    return out
