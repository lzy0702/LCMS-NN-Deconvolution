"""Lower masses that elute with a much stronger species: candidates for in-source fragments.

An ion that breaks in the source, after the column, leaves the column with the molecule it came
from: its trace follows the parent's scan by scan, at a lower mass. On the RNA digests of
PXD070755 more than a third of the reports no truth row explains are lower masses co-eluting with
a species at least five times stronger (``dev/next-version/reports/public_eval_full.md``). This
module lists, for every species, the strongest species of its polarity that is

* at least ``min_ratio`` times stronger (summed deconvolved signal of all forms),
* heavier by more than :data:`MIN_DELTA_DA` (an isotope read off is not a fragment),
* at its retention time: the apexes at most ``rt_tol`` min apart,
* and eluting the same way: the two deconvolved traces correlate (Pearson r over the weaker
  species' band) at ``min_r`` or more, where both have enough scans there.

Where the mass difference matches a common neutral loss of the class (water, ammonia, a
nucleobase, a phosphate, a sugar) the loss is named. Adduct forms are neither candidates nor
parents, and a species the fit marks as a possible harmonic is left to that judgement. Elution
alone cannot tell a fragment from a co-eluting impurity of lower mass, so nothing is changed: no
species is dropped, merged or counted differently; the listing only marks.
"""

from __future__ import annotations

import math

import numpy as np

from ..chem.formula import Formula

#: a lower mass is a candidate only where it is lighter than its parent by more than this (Da)
MIN_DELTA_DA = 1.5
#: the weaker species' band the traces are compared over: where its trace stands at this share of
#: its apex or more
BAND_SHARE = 0.05
#: the traces are compared only on at least this many scans of the band
MIN_POINTS = 4
#: a named loss matches within max(LOSS_TOL_DA, LOSS_TOL_PPM of the parent's mass) for
#: monoisotopic masses, and within max(LOSS_TOL_AVG_DA, LOSS_TOL_AVG_PPM) for average masses
LOSS_TOL_DA = 0.02
LOSS_TOL_PPM = 20.0
LOSS_TOL_AVG_DA = 0.1
LOSS_TOL_AVG_PPM = 60.0

_COMMON = (("H2O", "H2O"),)
_NUCLEIC = (("A", "C5H5N5"), ("G", "C5H5N5O"), ("C", "C4H5N3O"), ("U", "C4H4N2O2"),
            ("T", "C5H6N2O2"), ("A+H2O", "C5H7N5O"), ("G+H2O", "C5H7N5O2"),
            ("C+H2O", "C4H7N3O2"), ("U+H2O", "C4H6N2O3"), ("T+H2O", "C5H8N2O3"),
            ("HPO3", "HPO3"), ("H3PO4", "H3PO4"))
#: the neutral losses named per compound class: (name, formula); a base given by its letter
LOSSES: dict[str, tuple[tuple[str, str], ...]] = {
    "peptide": _COMMON + (("NH3", "NH3"), ("H2O+NH3", "H5NO"), ("CO2", "CO2")),
    "dna": _COMMON + _NUCLEIC,
    "rna": _COMMON + _NUCLEIC,
    "ps_dna": _COMMON + _NUCLEIC,
    "ps_rna": _COMMON + _NUCLEIC,
    "glycan": _COMMON + (("Hex", "C6H10O5"), ("HexNAc", "C8H13NO5"), ("dHex", "C6H10O4"),
                         ("NeuAc", "C11H17NO8")),
}


def _losses(compound_class: str) -> list[tuple[str, float, float]]:
    """(name, monoisotopic mass, average mass) of the losses named for a class."""
    out = []
    for name, formula in LOSSES.get(str(compound_class or ""), _COMMON):
        f = Formula.parse(formula)
        out.append((name, f.mono_mass, f.avg_mass))
    return out


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _masses(child, parent) -> tuple[str, float, float] | None:
    """The two masses compared: monoisotopic where both have one, else average where both have
    one, else the main masses where they are of one type ("mono", "average" or "main")."""
    for kind, attr in (("mono", "mass_mono"), ("average", "mass_average")):
        a, b = _num(getattr(child, attr, None)), _num(getattr(parent, attr, None))
        if a is not None and b is not None:
            return kind, a, b
    a, b = _num(getattr(child, "mass", None)), _num(getattr(parent, "mass", None))
    if a is None or b is None:
        return None
    if (getattr(child, "mass_type", None) or None) != (getattr(parent, "mass_type", None) or None):
        return None
    kind = "mono" if getattr(child, "mass_type", "") == "mono" else "average"
    return kind, a, b


def named_loss(delta: float, parent_mass: float, kind: str, compound_class: str) -> str | None:
    """The common neutral loss of the class the mass difference ``delta`` (parent minus fragment,
    Da) matches, or None."""
    if kind == "mono":
        tol = max(LOSS_TOL_DA, LOSS_TOL_PPM * 1e-6 * parent_mass)
    else:
        tol = max(LOSS_TOL_AVG_DA, LOSS_TOL_AVG_PPM * 1e-6 * parent_mass)
    best, best_err = None, None
    for name, mono, avg in _losses(compound_class):
        err = abs(delta - (mono if kind == "mono" else avg))
        if err <= tol and (best_err is None or err < best_err):
            best, best_err = name, err
    return best


def _band(t: np.ndarray, y: np.ndarray) -> tuple[float, float] | None:
    if t.size == 0 or not np.any(y > 0):
        return None
    keep = y >= BAND_SHARE * float(np.max(y))
    return float(t[keep].min()), float(t[keep].max())


def profile_r(child, parent) -> float | None:
    """Pearson r of the two deconvolved traces over the weaker species' band (the parent's trace
    read at the weaker one's scans); None where either has too few scans there."""
    tc, yc = np.asarray(child.time, float), np.asarray(child.intensity, float)
    tp, yp = np.asarray(parent.time, float), np.asarray(parent.intensity, float)
    if tc.size < MIN_POINTS or tp.size < 2 or tc.shape != yc.shape or tp.shape != yp.shape:
        return None
    band = _band(tc, yc)
    if band is None:
        return None
    inside = (tc >= band[0]) & (tc <= band[1]) & (tc >= tp.min()) & (tc <= tp.max())
    if int(inside.sum()) < MIN_POINTS:
        return None
    order = np.argsort(tp)
    a = yc[inside]
    b = np.interp(tc[inside], tp[order], yp[order])
    if float(np.std(a)) <= 0.0 or float(np.std(b)) <= 0.0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def _amount(s) -> float:
    v = _num(getattr(s, "total_intensity", None))
    return v if v is not None and v > 0 else 0.0


def insource_candidates(species: list, min_ratio: float = 5.0, rt_tol: float = 0.05,
                        min_r: float = 0.7) -> dict:
    """The candidates of a run's ``species`` (see the module's docstring), as results.json
    writes them: ``{"min_ratio", "rt_tol", "min_r", "candidates": [...]}``, one record per
    candidate: ``id``, ``parent``, ``mass`` and ``parent_mass`` (the kind ``mass_kind``
    compares: "mono" or "average"), ``delta`` (the candidate's mass minus the parent's, Da),
    ``ratio`` (the parent's signal over the candidate's), ``rt`` and ``parent_rt`` (apexes, min),
    ``profile_r`` (None where the traces could not be compared) and ``loss`` (the named neutral
    loss, or None)."""
    pool = [s for s in species
            if getattr(s, "adduct_form_of", None) is None and _amount(s) > 0
            and _num(getattr(s, "rt_apex", None)) is not None]
    out = []
    for c in pool:
        if "possible_harmonic" in (getattr(c, "flags", None) or ()):
            continue
        ac, rc = _amount(c), float(c.rt_apex)
        best = None
        for p in pool:
            if p is c or int(getattr(p, "polarity", 0) or 0) != int(getattr(c, "polarity", 0) or 0):
                continue
            ratio = _amount(p) / ac
            if ratio < min_ratio or abs(float(p.rt_apex) - rc) > rt_tol:
                continue
            m = _masses(c, p)
            if m is None or m[2] - m[1] <= MIN_DELTA_DA:
                continue
            r = profile_r(c, p)
            if r is not None and r < min_r:
                continue
            if best is None or _amount(p) > _amount(best[0]):
                best = (p, m, ratio, r)
        if best is None:
            continue
        p, (kind, mc, mp), ratio, r = best
        out.append({
            "id": int(c.id), "parent": int(p.id), "mass_kind": kind,
            "mass": round(mc, 4), "parent_mass": round(mp, 4), "delta": round(mc - mp, 4),
            "ratio": round(float(ratio), 2), "rt": round(rc, 4),
            "parent_rt": round(float(p.rt_apex), 4),
            "profile_r": None if r is None else round(r, 3),
            "loss": named_loss(mp - mc, mp, kind,
                               getattr(p, "compound_class", "") or getattr(c, "compound_class", ""))})
    out.sort(key=lambda x: x["id"])
    return {"min_ratio": float(min_ratio), "rt_tol": float(rt_tol), "min_r": float(min_r),
            "candidates": out}
