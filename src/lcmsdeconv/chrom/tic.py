"""Leave background ions out of the total ion current (``regions.tic_exclude``).

A mobile phase's additives and the system's contaminants (ion-pairing amines and HFIP clusters,
TFA, formate and acetate clusters, siloxanes, plasticisers) give ions that are there in every
scan. They raise the TIC's baseline and, with the spray's scan-to-scan wobble, its noise, which
hides small chromatographic peaks. The method's ``regions.tic_exclude`` lists m/z windows whose
ions are left out of the sum; :func:`lcmsdeconv.process.process_run` then finds regions on,
integrates and reads the UV purity's ion excess on what remains. The spectra the deconvolution
reads are never changed.

An entry is a mapping, in one of two forms::

    {mz: 166.9937, tol: 10, tol_unit: ppm, polarity: negative, charge: 1, isotopes: 1,
     label: HFIP}                       # mz +/- tol, and its isotope peaks k * 1.0033548/charge
    {mz_min: 100.0, mz_max: 103.5, polarity: both, label: ...}            # an m/z range

The isotope peaks sit at the 13C spacing. Ions with Si, S, Cl or Br have their M+2 and later
peaks up to some 10 mDa lower (a siloxane's M+2 and M+3: 8 and 11 mDa), outside a window of a
few ppm: give such ions a tolerance in Da (the suggestions use 0.05 Da).

:func:`tic_exclude_setting` checks and completes a list of them (the method loader calls it),
:func:`windows` turns them into the m/z windows of one polarity (merged; both ends included),
and :func:`excluded_traces` computes the TIC (and the BPC) with those windows left out, together
with the TIC of every ion. The browser's ``web/app/src/tic_core.js`` computes the same windows
from the same entries (a test compares the two).

:data:`ADDITIVE_IONS` lists common background ions of LC-MS mobile phases as suggestions, their
m/z computed here from their formulas (:func:`additive_ions`); no method gets them unasked.
:func:`excluded_chromatograms` gives a result's excluded TICs in the form of the run's traces
(:func:`lcmsdeconv.views.run_chromatograms`) for a page to show beside the TIC of every ion.
"""

from __future__ import annotations

import math
import numbers
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..chem.elements import C13_C12_DIFF, ELECTRON_MASS
from ..core.model import Chromatogram, Spectrum

#: the setting's name, as messages give it
KEY = "regions.tic_exclude"
#: the keys of an entry's two forms (``label`` optional in both)
POINT_KEYS = ("mz", "tol", "tol_unit", "polarity", "charge", "isotopes", "label")
RANGE_KEYS = ("mz_min", "mz_max", "polarity", "label")
ENTRY_KEYS = frozenset(POINT_KEYS) | frozenset(RANGE_KEYS)
#: what a point entry leaves out is taken as
POINT_DEFAULTS: dict[str, Any] = {"tol": 10.0, "tol_unit": "ppm", "polarity": "both",
                                  "charge": 1, "isotopes": 0}
TOL_UNITS = ("ppm", "Da")
POLARITIES = ("both", "positive", "negative")
#: the limits the entries are checked against
MAX_ENTRIES = 200
MAX_TOL = {"ppm": 1000.0, "Da": 5.0}
MAX_ISOTOPES = 3
MAX_CHARGE = 10
MAX_LABEL = 80
#: the spacing of an entry's isotope peaks (13C - 12C, Da) per unit charge
ISOTOPE_SPACING = C13_C12_DIFF
#: a run warning where the windows leave out more than this share of a polarity's ion current
WARN_SHARE = 0.5
#: the key of the trace of every ion in ``ProcessResult.chromatograms`` ("TIC+" + this)
ALL_IONS_SUFFIX = " (all ions)"


# ------------------------------------------------------------------ the entries
def _real(v) -> float | None:
    """``v`` as a finite float, else None (true/false are no numbers)."""
    if isinstance(v, bool) or not isinstance(v, numbers.Real):
        return None
    v = float(v)
    return v if math.isfinite(v) else None


def _whole(v) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, numbers.Integral):
        return int(v)
    if isinstance(v, numbers.Real) and math.isfinite(float(v)) and float(v) == int(v):
        return int(v)
    return None


def _unit(v) -> str | None:
    if not isinstance(v, str):
        return None
    return {"ppm": "ppm", "da": "Da"}.get(v.strip().lower())


def _polarity(v) -> str | None:
    if not isinstance(v, str):
        return None
    v = v.strip().lower()
    return v if v in POLARITIES else None


def entry_errors(value) -> list[tuple[int | None, str, str]]:
    """What is wrong with ``value`` as ``regions.tic_exclude``: (entry index from 0, or None for
    the list itself; English; Chinese) per fault, empty when it may be used."""
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        return [(None, f"must be a list of entries, not {value!r}",
                 f"须为条目列表，收到 {value!r}")]
    out: list[tuple[int | None, str, str]] = []
    if len(value) > MAX_ENTRIES:
        out.append((None, f"holds {len(value)} entries; at most {MAX_ENTRIES}",
                    f"共 {len(value)} 条，最多 {MAX_ENTRIES} 条"))
    for i, e in enumerate(value):
        n = f"entry {i + 1}"
        zn = f"第 {i + 1} 条"
        if not isinstance(e, dict):
            out.append((i, f"{n} must be a mapping such as {{mz: 166.9937, tol: 10}}, not {e!r}",
                        f"{zn}须为 {{mz: m/z, tol: 容差}} 这样的映射，收到 {e!r}"))
            continue
        unknown = sorted(str(k) for k in e if k not in ENTRY_KEYS)
        if unknown:
            out.append((i, f"{n} has unknown keys {', '.join(unknown)} (known: "
                           f"{', '.join(sorted(ENTRY_KEYS))})",
                        f"{zn}有未知的键 {'、'.join(unknown)}（可用：{'、'.join(sorted(ENTRY_KEYS))}）"))
        is_range = "mz_min" in e or "mz_max" in e
        if is_range:
            mixed = sorted(k for k in ("mz", "tol", "tol_unit", "charge", "isotopes") if k in e)
            if mixed:
                out.append((i, f"{n} is a range (mz_min, mz_max) and cannot also hold "
                               f"{', '.join(mixed)}",
                            f"{zn}是范围（mz_min、mz_max），不能同时有 {'、'.join(mixed)}"))
            lo, hi = _real(e.get("mz_min")), _real(e.get("mz_max"))
            if lo is None or lo <= 0:
                out.append((i, f"{n}: mz_min must be an m/z above 0, not {e.get('mz_min')!r}",
                            f"{zn}：mz_min 须为大于 0 的 m/z，收到 {e.get('mz_min')!r}"))
            if hi is None or hi <= 0:
                out.append((i, f"{n}: mz_max must be an m/z above 0, not {e.get('mz_max')!r}",
                            f"{zn}：mz_max 须为大于 0 的 m/z，收到 {e.get('mz_max')!r}"))
            if lo is not None and hi is not None and lo > 0 and hi > 0 and not lo < hi:
                out.append((i, f"{n}: mz_min ({lo:g}) must be below mz_max ({hi:g})",
                            f"{zn}：mz_min（{lo:g}）须小于 mz_max（{hi:g}）"))
        else:
            mz = _real(e.get("mz"))
            if mz is None or mz <= 0:
                out.append((i, f"{n}: mz must be an m/z above 0, not {e.get('mz')!r}",
                            f"{zn}：mz 须为大于 0 的 m/z，收到 {e.get('mz')!r}"))
            unit = _unit(e.get("tol_unit", POINT_DEFAULTS["tol_unit"]))
            if unit is None:
                out.append((i, f"{n}: tol_unit must be ppm or Da, not {e.get('tol_unit')!r}",
                            f"{zn}：tol_unit 须为 ppm 或 Da，收到 {e.get('tol_unit')!r}"))
            tol = _real(e.get("tol", POINT_DEFAULTS["tol"]))
            if tol is None or tol <= 0:
                out.append((i, f"{n}: tol must be a tolerance above 0, not {e.get('tol')!r}",
                            f"{zn}：tol 须为大于 0 的容差，收到 {e.get('tol')!r}"))
            elif unit is not None and tol > MAX_TOL[unit]:
                out.append((i, f"{n}: tol {tol:g} {unit} is above the limit of "
                               f"{MAX_TOL[unit]:g} {unit}",
                            f"{zn}：容差 {tol:g} {unit} 超过上限 {MAX_TOL[unit]:g} {unit}"))
            z = _whole(e.get("charge", POINT_DEFAULTS["charge"]))
            if z is None or not 1 <= z <= MAX_CHARGE:
                out.append((i, f"{n}: charge must be a whole number from 1 to {MAX_CHARGE}, not "
                               f"{e.get('charge')!r}",
                            f"{zn}：charge 须为 1 到 {MAX_CHARGE} 的整数，收到 {e.get('charge')!r}"))
            k = _whole(e.get("isotopes", POINT_DEFAULTS["isotopes"]))
            if k is None or not 0 <= k <= MAX_ISOTOPES:
                out.append((i, f"{n}: isotopes must be a whole number from 0 to {MAX_ISOTOPES}, "
                               f"not {e.get('isotopes')!r}",
                            f"{zn}：isotopes 须为 0 到 {MAX_ISOTOPES} 的整数，收到 "
                            f"{e.get('isotopes')!r}"))
        if _polarity(e.get("polarity", "both")) is None:
            out.append((i, f"{n}: polarity must be both, positive or negative, not "
                           f"{e.get('polarity')!r}",
                        f"{zn}：polarity 须为 both、positive 或 negative，收到 {e.get('polarity')!r}"))
        label = e.get("label")
        if label is not None and (not isinstance(label, str) or len(label) > MAX_LABEL):
            out.append((i, f"{n}: label must be a text of at most {MAX_LABEL} characters",
                        f"{zn}：label 须为不超过 {MAX_LABEL} 个字符的文字"))
    return out


def tic_exclude_setting(value) -> list[dict[str, Any]]:
    """``regions.tic_exclude`` checked and completed: a list of entries, each with every key of
    its form (a point entry's missing keys at :data:`POINT_DEFAULTS`; ``label`` only where given
    and not empty), numbers as numbers, ``tol_unit`` written ppm or Da and ``polarity`` in lower
    case. None is the empty list. Raises ValueError (the first fault, in English) otherwise."""
    errors = entry_errors(value)
    if errors:
        raise ValueError(f"{KEY}: {errors[0][1]}")
    out: list[dict[str, Any]] = []
    for e in value or ():
        if "mz_min" in e or "mz_max" in e:
            d: dict[str, Any] = {"mz_min": float(e["mz_min"]), "mz_max": float(e["mz_max"]),
                                 "polarity": _polarity(e.get("polarity", "both"))}
        else:
            d = {"mz": float(e["mz"]), "tol": float(e.get("tol", POINT_DEFAULTS["tol"])),
                 "tol_unit": _unit(e.get("tol_unit", POINT_DEFAULTS["tol_unit"])),
                 "polarity": _polarity(e.get("polarity", "both")),
                 "charge": _whole(e.get("charge", POINT_DEFAULTS["charge"])),
                 "isotopes": _whole(e.get("isotopes", POINT_DEFAULTS["isotopes"]))}
        label = e.get("label")
        if isinstance(label, str) and label.strip():
            d["label"] = label.strip()
        out.append(d)
    return out


def _applies(entry: dict, polarity: int | None) -> bool:
    pol = entry.get("polarity", "both")
    return polarity is None or pol == "both" or (pol == "positive") == (polarity > 0)


def entry_windows(entry: dict) -> list[tuple[float, float]]:
    """The m/z windows of one checked entry (:func:`tic_exclude_setting`), unmerged: a range
    entry's range; a point entry's m/z and each of its isotope peaks k = 1..isotopes at
    m/z + k * :data:`ISOTOPE_SPACING` / charge, each +/- the tolerance (ppm of that peak's own
    m/z, or Da)."""
    if "mz_min" in entry:
        return [(float(entry["mz_min"]), float(entry["mz_max"]))]
    mz, tol, z = float(entry["mz"]), float(entry["tol"]), int(entry["charge"])
    out = []
    for k in range(int(entry["isotopes"]) + 1):
        c = mz + k * ISOTOPE_SPACING / z
        h = c * tol * 1e-6 if entry["tol_unit"] == "ppm" else tol
        out.append((c - h, c + h))
    return out


def merge_windows(wins) -> list[tuple[float, float]]:
    """Windows sorted and merged where they overlap or touch (both ends are included), so that
    no m/z lies in two of them."""
    out: list[list[float]] = []
    for lo, hi in sorted((float(a), float(b)) for a, b in wins):
        if out and lo <= out[-1][1]:
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi])
    return [(a, b) for a, b in out]


def windows(entries, polarity: int | None = None) -> list[tuple[float, float]]:
    """The m/z windows ``entries`` (``regions.tic_exclude``; checked here) leave out of the ion
    current of ``polarity`` (+1 or -1; None: every entry, whatever its polarity), merged
    (:func:`merge_windows`). An m/z is left out where lo <= m/z <= hi."""
    wins = []
    for e in tic_exclude_setting(entries):
        if _applies(e, polarity):
            wins.extend(entry_windows(e))
    return merge_windows(wins)


def windows_json(entries, polarity: int | None = None) -> list[dict[str, float]]:
    """:func:`windows` as ``[{"lo": .., "hi": ..}]`` (what ``LCMSTic.windows`` returns)."""
    return [{"lo": lo, "hi": hi} for lo, hi in windows(entries, polarity)]


def method_entries(method) -> list[dict]:
    """The method's ``regions.tic_exclude`` (empty where it has none)."""
    return list(getattr(getattr(method, "regions", None), "tic_exclude", None) or ())


def method_windows(method, polarity: int | None) -> list[tuple[float, float]]:
    """The windows the method leaves out of the ion current of ``polarity`` (empty: none)."""
    entries = method_entries(method)
    return windows(entries, polarity) if entries else []


# ------------------------------------------------------------------ the traces
def _bounds(wins) -> tuple[np.ndarray, np.ndarray]:
    a = np.array([w[0] for w in wins], dtype=float)
    b = np.array([w[1] for w in wins], dtype=float)
    return a, b


def kept_sums(spec: Spectrum, lo: np.ndarray, hi: np.ndarray,
              base_peak: bool = False) -> tuple[float, float, float | None]:
    """A scan's ion current with the windows [lo[i], hi[i]] (merged: disjoint) left out, its ion
    current over every ion (as :attr:`Spectrum.tic` sums it), and, with ``base_peak``, its
    tallest point outside the windows (0 where none is left). A scan no window touches keeps its
    own sums exactly."""
    y = spec.intensity
    total = float(np.sum(y, dtype=np.float64))
    if not lo.size or not y.size:
        return total, total, (spec.base_peak if base_peak else None)
    a = np.searchsorted(spec.mz, lo, side="left")
    b = np.searchsorted(spec.mz, hi, side="right")
    hit = np.flatnonzero(b > a)
    if not hit.size:
        return total, total, (spec.base_peak if base_peak else None)
    removed = 0.0
    for j in hit:
        removed += float(np.sum(y[a[j]:b[j]], dtype=np.float64))
    bp = None
    if base_peak:
        keep = np.ones(y.size, dtype=bool)
        for j in hit:
            keep[a[j]:b[j]] = False
        bp = float(np.max(y[keep])) if keep.any() else 0.0
    return max(0.0, total - removed), total, bp


@dataclass
class ExcludedTraces:
    """The ion current of a run's scans of one polarity with the windows left out (``tic``),
    over every ion (``tic_all``, as :meth:`Run.tic` gives it), and with ``bpc`` the base peak
    outside the windows; ``time`` the scans' times (min)."""

    polarity: int | None
    windows: list[tuple[float, float]]
    time: np.ndarray
    tic: np.ndarray
    tic_all: np.ndarray
    bpc: np.ndarray | None = None
    #: each scan's ion current without the windows, by ``id`` of the Spectrum
    by_scan: dict[int, float] = field(default_factory=dict, repr=False)

    @property
    def removed_share(self) -> float:
        """The share of the ion current (summed over the scans) the windows leave out."""
        total = float(np.sum(self.tic_all))
        return 0.0 if total <= 0 else max(0.0, 1.0 - float(np.sum(self.tic)) / total)

    def chromatogram(self, kind: str = "tic") -> Chromatogram:
        """The trace with the windows left out, as :meth:`Run.tic` / :meth:`Run.bpc` name theirs
        ("TIC" / "BPC"); ``meta["tic_exclude"]`` holds the number of windows and the share left
        out."""
        meta = {"tic_exclude": {"windows": len(self.windows),
                                "removed_share": self.removed_share}}
        if kind == "bpc":
            if self.bpc is None:
                raise ValueError("these traces were computed without the base peak")
            return Chromatogram(self.time.copy(), self.bpc.copy(), "BPC", "bpc", meta=meta)
        return Chromatogram(self.time.copy(), self.tic.copy(), "TIC", "tic", meta=meta)

    def all_ions(self) -> Chromatogram:
        """The TIC of every ion (equal to :meth:`Run.tic`), named "TIC (all ions)"."""
        return Chromatogram(self.time.copy(), self.tic_all.copy(), "TIC" + ALL_IONS_SUFFIX,
                            "tic", meta={"all_ions": True})


def excluded_traces(frames: list[Spectrum], wins, polarity: int | None = None,
                    bpc: bool = False) -> ExcludedTraces:
    """The traces of ``frames`` with ``wins`` left out (:class:`ExcludedTraces`): ``wins`` a list
    of merged windows (:func:`windows`) for every scan, or ``{polarity: windows}`` for scans of
    either polarity. One pass over the scans."""
    by_pol = wins if isinstance(wins, dict) else None
    bounds = ({p: _bounds(w) for p, w in by_pol.items()} if by_pol is not None
              else _bounds(wins))
    empty = (np.zeros(0), np.zeros(0))
    n = len(frames)
    t = np.empty(n)
    kept = np.empty(n)
    every = np.empty(n)
    base = np.empty(n) if bpc else None
    by_scan: dict[int, float] = {}
    for i, f in enumerate(frames):
        lo, hi = bounds.get(f.polarity, empty) if by_pol is not None else bounds
        k, tot, bp = kept_sums(f, lo, hi, base_peak=bpc)
        t[i], kept[i], every[i] = f.rt, k, tot
        if base is not None:
            base[i] = bp
        by_scan[id(f)] = k
    listed = (sorted({w for ws in by_pol.values() for w in ws}) if by_pol is not None
              else list(wins))
    return ExcludedTraces(polarity, listed, t, kept, every, base, by_scan)


def range_trace(frames: list[Spectrum], mz_lo: float, mz_hi: float, wins) -> Chromatogram:
    """The ion current of ``frames`` within [mz_lo, mz_hi] (as :meth:`Run.eic` sums it) with the
    windows ``wins`` left out."""
    lo, hi = _bounds(wins)
    t = np.array([f.rt for f in frames])
    y = np.empty(len(frames))
    for i, s in enumerate(frames):
        a = np.searchsorted(s.mz, mz_lo)
        b = np.searchsorted(s.mz, mz_hi, side="right")
        v = float(np.sum(s.intensity[a:b], dtype=np.float64))
        if lo.size and b > a:
            wa = np.searchsorted(s.mz, np.maximum(lo, mz_lo), side="left")
            wb = np.searchsorted(s.mz, np.minimum(hi, mz_hi), side="right")
            for j in np.flatnonzero(wb > wa):
                v -= float(np.sum(s.intensity[wa[j]:wb[j]], dtype=np.float64))
            v = max(0.0, v)
        y[i] = v
    return Chromatogram(t, y, f"EIC {mz_lo:.3f}-{mz_hi:.3f}", "eic",
                        meta={"tic_exclude": {"windows": int(lo.size)}})


class TicRun:
    """A run read through its excluded ion current: :meth:`tic` (and :meth:`bpc`) give the
    traces with the windows left out, everything else is the run's own. For code that reads a
    run's TIC (the saturation check) where the method leaves ions out."""

    def __init__(self, run, wins_by_pol: dict[int, list[tuple[float, float]]]):
        self._run = run
        self._wins = wins_by_pol

    def __getattr__(self, name):
        return getattr(self._run, name)

    def _traces(self, polarity, bpc=False) -> ExcludedTraces:
        frames = self._run.frames(polarity)
        wins = self._wins if polarity is None else self._wins.get(polarity, [])
        return excluded_traces(frames, wins, polarity, bpc=bpc)

    def tic(self, polarity: int | None = None) -> Chromatogram:
        return self._traces(polarity).chromatogram("tic")

    def bpc(self, polarity: int | None = None) -> Chromatogram:
        return self._traces(polarity, bpc=True).chromatogram("bpc")


# ------------------------------------------------------------------ the record
def all_ions_key(key: str) -> str:
    """The key of the trace of every ion beside the TIC ``key`` ("TIC+" -> "TIC+ (all ions)")."""
    return key + ALL_IONS_SUFFIX


def record(entries: list[dict], traces: dict[int, ExcludedTraces]) -> dict[str, Any]:
    """results.json's ``tic_exclude``: the entries used and, per polarity processed ("+"/"-"),
    the windows applied and the share of the run's ion current they left out."""
    return {"entries": [dict(e) for e in entries],
            "polarities": {("+" if pol > 0 else "-"): {
                "windows": len(tr.windows),
                "removed_share": round(tr.removed_share, 6)}
                for pol, tr in sorted(traces.items(), key=lambda x: -x[0])}}


#: the key of a polarity's TIC with the windows left out among the run's traces
#: (:func:`excluded_chromatograms`; :func:`lcmsdeconv.views.run_chromatograms` keys the TIC of
#: every ion ``tic:<polarity>``)
EXCLUDED_KEY = "tic_excluded:{polarity}"


def excluded_chromatograms(result) -> list[dict[str, Any]]:
    """The TIC of each polarity processed with the method's windows left out, shaped as
    :func:`lcmsdeconv.views.run_chromatograms` shapes the run's traces (``key``, ``name``,
    ``kind`` "tic", ``unit``, ``polarity``, ``t`` and ``y`` float64 arrays) to be listed after
    them: ``key`` ``tic_excluded:<polarity>`` (:data:`EXCLUDED_KEY`), ``name`` "TIC+ (background
    left out)" with ``name_zh``, ``excluded`` True and ``tic_exclude`` the number of windows and
    the share of the ion current they left out. These are the traces the result's TIC peak
    tables were integrated on. Empty where the result left no ion out (``result.tic_exclude``
    None)."""
    if not getattr(result, "tic_exclude", None):
        return []
    out = []
    for pol in (1, -1):
        name = f"TIC{'+' if pol > 0 else '-'}"
        ch = result.chromatograms.get(name)
        info = (ch.meta or {}).get("tic_exclude") if ch is not None else None
        if not info:
            continue
        out.append({"key": EXCLUDED_KEY.format(polarity=pol),
                    "name": f"{name} (background left out)",
                    "name_zh": f"{name}（已排除背景离子）",
                    "kind": "tic", "unit": ch.unit, "polarity": pol,
                    "t": np.asarray(ch.time, dtype=float),
                    "y": np.asarray(ch.intensity, dtype=float),
                    "excluded": True,
                    "tic_exclude": {"windows": int(info["windows"]),
                                    "removed_share": round(float(info["removed_share"]), 6)}})
    return out


def removed_warning(share: float, polarity: int) -> str:
    """The run warning where the windows leave out more than :data:`WARN_SHARE` of a polarity's
    ion current."""
    name = "positive" if polarity > 0 else "negative"
    return (f"{KEY} leaves out {share * 100:.1f} % of the {name} ion current: the regions, the "
            "TIC peaks and the UV purity's ion excess are read on what remains; check that no "
            "window covers the sample's own ions")


# ------------------------------------------------------------------ suggestions
@dataclass(frozen=True)
class AdditiveIon:
    """A background ion common in LC-MS: ``n`` molecules of ``formula`` with ``adduct`` added
    (an element formula; a leading '-' takes atoms away), charge ``charge`` (+1 or -1);
    ``label`` the short name an exclusion entry gets."""

    key: str
    label: str
    name: str
    name_zh: str
    formula: str
    n: int
    adduct: str
    charge: int
    ion: str

    def _ion(self):
        from ..chem.formula import Formula

        f = Formula(self.formula) * self.n
        if self.adduct.startswith("-"):
            f = f - Formula(self.adduct[1:])
        elif self.adduct:
            f = f + Formula(self.adduct)
        return f

    @property
    def ion_formula(self) -> str:
        return self._ion().hill()

    @property
    def mz(self) -> float:
        """The monoisotopic m/z: (the ion's monoisotopic mass - charge * electron) / |charge|."""
        return (float(self._ion().mono_mass) - self.charge * ELECTRON_MASS) / abs(self.charge)

    @property
    def polarity(self) -> str:
        return "positive" if self.charge > 0 else "negative"

    def isotope_peaks(self, floor: float = 0.01) -> list[float]:
        """The m/z offsets from the monoisotopic peak of the ion's isotope peaks 0, 1, ... up to
        the last one that reaches ``floor`` of the monoisotopic peak, each at its own mass in the
        ion's isotope pattern (silicon's 29Si and 30Si put a siloxane's M+2 and M+3 8-11 mDa
        below the 13C spacing)."""
        from ..chem.isotopes import isotope_pattern

        pat = isotope_pattern(self._ion())
        ab = np.asarray(pat.abundances, dtype=float)
        m = np.asarray(pat.masses, dtype=float)
        if not ab.size or ab[0] <= 0:
            return [0.0]
        rel = ab / ab[0]
        last = max((j for j in range(len(rel)) if rel[j] >= floor), default=0)
        return [float(m[j] - m[0]) / abs(self.charge) for j in range(last + 1)]

    def isotopes(self, floor: float = 0.01) -> int:
        """How many isotope peaks after the monoisotopic one its first entry leaves out: those up
        to the last that reaches ``floor`` of it (:meth:`isotope_peaks`), at most
        :data:`MAX_ISOTOPES`."""
        return min(len(self.isotope_peaks(floor)) - 1, MAX_ISOTOPES)

    def entries(self, tol: float = 0.05, tol_unit: str = "Da",
                floor: float = 0.01) -> list[dict[str, Any]]:
        """The ``regions.tic_exclude`` entries that leave the ion out with each of its isotope
        peaks up to the last that reaches ``floor`` of the monoisotopic one: the first at the
        monoisotopic m/z (five decimals) with up to :data:`MAX_ISOTOPES` isotope peaks; where the
        pattern reaches further (the siloxanes: M+4, and M+5 from D7 on), one more entry per
        further :data:`MAX_ISOTOPES` + 1 peaks, at the pattern's own mass of its first peak and
        labelled "<label> M+k". An entry places its isotope peaks at the 13C spacing; with
        ``tol`` 0.05 Da that holds the siloxanes' own peaks too (11 mDa off at most)."""
        offs = self.isotope_peaks(floor)
        mono = self.mz
        out = []
        for k0 in range(0, len(offs), MAX_ISOTOPES + 1):
            out.append({"mz": round(mono + offs[k0], 5), "tol": tol, "tol_unit": tol_unit,
                        "polarity": self.polarity, "charge": abs(self.charge),
                        "isotopes": min(MAX_ISOTOPES, len(offs) - 1 - k0),
                        "label": self.label if k0 == 0 else f"{self.label} M+{k0}"})
        return out


#: a suggestion's tolerance: +/- 0.05 Da covers a profile peak at a resolving power of about
#: 10 000 up to m/z 600 (two standard deviations either side) and is harmless where the data
#: are centroided or better resolved: only the TIC is read without it
SUGGESTED_TOL = 0.05
SUGGESTED_TOL_UNIT = "Da"

#: common background ions of LC-MS mobile phases and systems, both polarities (suggestions
#: only). Isomers share an m/z: triethylamine, hexylamine and N,N-dimethylbutylamine are C6H15N;
#: DIPEA and dibutylamine C8H19N; tripropylamine and dibutylmethylamine C9H21N. Which additives
#: give each (lcmsdeconv.chem.additives) is in :func:`additive_ions`' ``additives``.
ADDITIVE_IONS: tuple[AdditiveIon, ...] = (
    # positive: ion-pairing and buffer amines, protonated
    AdditiveIon("tea", "TEA", "triethylamine (also hexylamine, N,N-dimethylbutylamine: C6H15N)",
                "三乙胺（己胺、N,N-二甲基丁胺同为 C6H15N）", "C6H15N", 1, "H", 1, "[M+H]+"),
    AdditiveIon("tea_dimer", "TEA 2M+H", "triethylamine, proton-bound dimer",
                "三乙胺质子化二聚体", "C6H15N", 2, "H", 1, "[2M+H]+"),
    AdditiveIon("dipea", "DIPEA", "N,N-diisopropylethylamine (also dibutylamine: C8H19N)",
                "N,N-二异丙基乙胺（二丁胺同为 C8H19N）", "C8H19N", 1, "H", 1, "[M+H]+"),
    AdditiveIon("tba", "TBA", "tributylamine", "三丁胺", "C12H27N", 1, "H", 1, "[M+H]+"),
    AdditiveIon("tpa", "TPA", "tripropylamine (also dibutylmethylamine: C9H21N)",
                "三丙胺（二丁基甲胺同为 C9H21N）", "C9H21N", 1, "H", 1, "[M+H]+"),
    AdditiveIon("dmcha", "DMCHA", "N,N-dimethylcyclohexylamine", "N,N-二甲基环己胺", "C8H17N",
                1, "H", 1, "[M+H]+"),
    AdditiveIon("dhma", "DHMA", "dihexylmethylamine", "二己基甲胺", "C13H29N", 1, "H", 1,
                "[M+H]+"),
    # positive: cyclic siloxanes (column bleed, septa, room air), protonated
    AdditiveIon("d5", "siloxane D5", "decamethylcyclopentasiloxane", "十甲基环五硅氧烷",
                "C10H30O5Si5", 1, "H", 1, "[M+H]+"),
    AdditiveIon("d6", "siloxane D6", "dodecamethylcyclohexasiloxane", "十二甲基环六硅氧烷",
                "C12H36O6Si6", 1, "H", 1, "[M+H]+"),
    AdditiveIon("d7", "siloxane D7", "tetradecamethylcycloheptasiloxane", "十四甲基环七硅氧烷",
                "C14H42O7Si7", 1, "H", 1, "[M+H]+"),
    AdditiveIon("d8", "siloxane D8", "hexadecamethylcyclooctasiloxane", "十六甲基环八硅氧烷",
                "C16H48O8Si8", 1, "H", 1, "[M+H]+"),
    # positive: plasticisers
    AdditiveIon("dbp", "DBP", "dibutyl phthalate", "邻苯二甲酸二丁酯", "C16H22O4", 1, "H", 1,
                "[M+H]+"),
    AdditiveIon("dehp", "DEHP", "bis(2-ethylhexyl) phthalate", "邻苯二甲酸二(2-乙基己基)酯",
                "C24H38O4", 1, "H", 1, "[M+H]+"),
    AdditiveIon("dehp_na", "DEHP+Na", "bis(2-ethylhexyl) phthalate, sodiated",
                "邻苯二甲酸二(2-乙基己基)酯钠加合离子", "C24H38O4", 1, "Na", 1, "[M+Na]+"),
    # negative: HFIP and its clusters
    AdditiveIon("hfip", "HFIP", "hexafluoroisopropanol", "六氟异丙醇", "C3H2F6O", 1, "-H", -1,
                "[M-H]-"),
    AdditiveIon("hfip2", "HFIP 2M-H", "hexafluoroisopropanol dimer", "六氟异丙醇二聚体",
                "C3H2F6O", 2, "-H", -1, "[2M-H]-"),
    AdditiveIon("hfip3", "HFIP 3M-H", "hexafluoroisopropanol trimer", "六氟异丙醇三聚体",
                "C3H2F6O", 3, "-H", -1, "[3M-H]-"),
    # negative: acids
    AdditiveIon("tfa", "TFA", "trifluoroacetic acid", "三氟乙酸", "C2HF3O2", 1, "-H", -1,
                "[M-H]-"),
    AdditiveIon("tfa2", "TFA 2M-H", "trifluoroacetic acid dimer", "三氟乙酸二聚体", "C2HF3O2", 2,
                "-H", -1, "[2M-H]-"),
    AdditiveIon("formate", "formate", "formic acid", "甲酸", "CH2O2", 1, "-H", -1, "[M-H]-"),
    AdditiveIon("formate2", "formate 2M-H", "formic acid dimer", "甲酸二聚体", "CH2O2", 2, "-H",
                -1, "[2M-H]-"),
    AdditiveIon("acetate", "acetate", "acetic acid", "乙酸", "C2H4O2", 1, "-H", -1, "[M-H]-"),
    AdditiveIon("acetate2", "acetate 2M-H", "acetic acid dimer", "乙酸二聚体", "C2H4O2", 2, "-H",
                -1, "[2M-H]-"),
)


def additive_ions(tol: float = SUGGESTED_TOL, tol_unit: str = SUGGESTED_TOL_UNIT) -> list[dict]:
    """:data:`ADDITIVE_IONS` as JSON for the page: key, names, formulas, ion notation, charge,
    polarity, monoisotopic m/z (full precision), ``peaks`` the isotope peaks after the
    monoisotopic one that reach 1 % of it, ``isotopes`` those the first entry covers
    (:meth:`AdditiveIon.isotopes`), ``entries`` the ``regions.tic_exclude`` entries (m/z to five
    decimals, the suggested tolerance) that leave the ion and all those isotope peaks out
    (:meth:`AdditiveIon.entries`: one entry, two for the siloxanes), and ``entry`` the first of
    them. Adding an ion means adding all of its ``entries``. ``additives``: the keys of the
    mobile-phase additives that give the ion (:mod:`lcmsdeconv.chem.additives`; empty for the
    ions of no additive, the siloxanes and plasticisers): where a method names its additives,
    the page offers the ions of the others last and leaves them out of its suggestions."""
    from ..chem.additives import ADDITIVES, _parts

    given: dict[str, list[str]] = {}
    for ad in ADDITIVES.values():
        for part in _parts(ad):
            for k in part.background:
                if ad.key not in given.setdefault(k, []):
                    given[k].append(ad.key)
    out = []
    for a in ADDITIVE_IONS:
        entries = a.entries(tol, tol_unit)
        out.append({"key": a.key, "label": a.label, "name": a.name, "name_zh": a.name_zh,
                    "formula": a.formula, "ion": a.ion, "ion_formula": a.ion_formula,
                    "charge": a.charge, "polarity": a.polarity, "mz": a.mz,
                    "peaks": len(a.isotope_peaks()) - 1, "isotopes": entries[0]["isotopes"],
                    "entries": entries, "entry": dict(entries[0]),
                    "additives": given.get(a.key, [])})
    return out
