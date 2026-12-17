"""Elemental formulas for a measured mass, and the elements an isotope pattern points to.

:func:`candidates` enumerates the formulas within a mass tolerance under element limits the user
sets (C, H, N, O, P, S and the halogens by default; B, Si, Se and metals only where chosen),
filters them by the valence and element-ratio rules of Kind & Fiehn's "Seven Golden Rules"
(BMC Bioinformatics 2007, 8:105; https://doi.org/10.1186/1471-2105-8-105) and ranks them by how
well their isotope pattern matches the one observed and by mass error. :func:`element_hints`
reads an observed pattern alone: the elements whose isotopes explain it (Cl and Br at M+2, B at
M-1, S, Si and Se, and the metals with their many isotopes) better than carbon, hydrogen,
nitrogen and oxygen do.

Masses follow the package's convention (:func:`lcmsdeconv.chem.elements.monoisotopic_mass`): the
"monoisotopic" mass sums each element's most abundant isotope (11B, 106Pd, 195Pt), which is not
always the lightest peak of the cluster. An observed pattern is given as intensities by nominal
offset from the peak whose mass was measured (offset 0); :func:`candidates` also tries each other
strong peak of the cluster as the formula's monoisotopic one, so that a boron compound whose 10B
peak was read as the monoisotopic one is still found, with its mass error taken against the mass
the formula predicts for the peak measured.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from .elements import ISOTOPES, lightest_mass, monoisotopic_mass
from .formula import Formula
from .isotopes import _Dist, _element_dist

#: the elements searched unless the user says otherwise
DEFAULT_ELEMENTS = ("C", "H", "N", "O", "P", "S", "F", "Cl", "Br", "I")
#: the elements a user may add: boron and silicon (boronic esters, silyl protecting and activating
#: groups), selenium, the alkali and alkaline-earth metals and the catalyst and reagent metals
OPTIONAL_ELEMENTS = ("B", "Si", "Se", "Li", "Na", "K", "Mg", "Al", "Ti", "Cr", "Mn", "Fe", "Co",
                     "Ni", "Cu", "Zn", "Mo", "Ru", "Rh", "Pd", "Ag", "Sn", "Os", "Ir", "Pt", "Au")
#: the metals among them: no valence rule holds for a coordination compound, so a formula
#: holding one is not tested for a whole ring-and-double-bond count
METALS = frozenset({"Li", "Na", "K", "Mg", "Ca", "Al", "Ti", "Cr", "Mn", "Fe", "Co", "Ni", "Cu",
                    "Zn", "Mo", "Ru", "Rh", "Pd", "Ag", "Sn", "Os", "Ir", "Pt", "Au", "Gd"})
#: the most atoms of an element a formula holds unless the user sets another limit (C, H, N and
#: O are bounded by the mass and the ratio rules); a metal: :data:`MAX_METAL_ATOMS`
MAX_ATOMS = {"N": 20, "O": 30, "P": 3, "S": 4, "F": 9, "Cl": 4, "Br": 3, "I": 3, "B": 2,
             "Si": 4, "Se": 1}
MAX_METAL_ATOMS = 1
#: the valences the ring-and-double-bond count uses
VALENCE = {"C": 4, "Si": 4, "H": 1, "F": 1, "Cl": 1, "Br": 1, "I": 1, "N": 3, "P": 3, "B": 3,
           "O": 2, "S": 2, "Se": 2}
#: Kind & Fiehn's element ratios to carbon (rule 4 for hydrogen, rule 5 for the others): the
#: common range, which 99.7 % of their database's formulas fall in, and the extended range (99.99
#: %). A formula outside the extended range is dropped; one outside the common range is kept,
#: noted and ranked below those inside it
RATIO_COMMON = {"H": (0.2, 3.1), "N": (0.0, 1.3), "O": (0.0, 1.2), "P": (0.0, 0.3),
                "S": (0.0, 0.8), "F": (0.0, 1.5), "Cl": (0.0, 0.8), "Br": (0.0, 0.8),
                "Si": (0.0, 0.5)}
RATIO_EXTENDED = {"H": (0.1, 6.0), "N": (0.0, 4.0), "O": (0.0, 3.0), "P": (0.0, 2.0),
                  "S": (0.0, 3.0), "F": (0.0, 6.0), "Cl": (0.0, 2.0), "Br": (0.0, 2.0),
                  "Si": (0.0, 1.0)}
#: the nominal offsets an observed pattern is compared over
OFFSETS = tuple(range(-4, 7))
#: a peak of the cluster at least this share of its strongest is tried as the monoisotopic one
ANCHOR_MIN_SHARE = 0.1
#: the narrowest and widest spacing of one nominal isotope step among the elements here (10B to
#: 11B, 0.9964 Da; 18O to 16O halved, 1.0021; 13C, 1.0034)
STEP_RANGE = (0.9960, 1.0040)
#: more element combinations than this are not enumerated (the element limits are too wide)
MAX_COMBINATIONS = 500_000
#: candidate pairs checked at once (memory)
_CHUNK = 1_000_000
#: ranking: the isotope match (0-1) less these per unit of |ppm| / tolerance and per ratio rule
#: kept only in its extended range
PPM_WEIGHT = 0.1
NOTE_WEIGHT = 0.05


@dataclass
class Candidate:
    """One formula for a mass: its neutral formula, monoisotopic mass, mass error (ppm, measured
    against the mass the formula predicts for the peak measured), ring and double bond count
    (None where it holds a metal), isotope match (0-1, None without an observed pattern), the
    nominal offset of the formula's monoisotopic peak from the peak measured (``anchor``), the
    ranking score and the ratio rules it keeps only in their extended range."""

    formula: str
    mono_mass: float
    ppm: float
    rdbe: float | None
    isotope_match: float | None = None
    anchor: int = 0
    score: float = 0.0
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"formula": self.formula, "mono_mass": round(self.mono_mass, 6),
                "ppm": round(self.ppm, 3), "rdbe": self.rdbe,
                "isotope_match": (None if self.isotope_match is None
                                  else round(self.isotope_match, 4)),
                "anchor": self.anchor, "score": round(self.score, 4), "notes": list(self.notes)}


def element_set(extra: Iterable[str] = (), base: Iterable[str] = DEFAULT_ELEMENTS,
                exclude: Iterable[str] = ()) -> tuple[str, ...]:
    """The elements to search: ``base`` and ``extra``, less ``exclude``, always with C and H, in
    a fixed order (C, H, N, O, then the others as given). Raises ValueError for an element the
    isotope table does not hold."""
    excluded = set(exclude) - {"C", "H"}
    out: list[str] = []
    for el in ["C", "H", *base, *extra]:
        if el not in ISOTOPES or el == "D":
            raise ValueError(f"unknown element {el!r}")
        if el not in out and el not in excluded:
            out.append(el)
    head = [el for el in ("C", "H", "N", "O") if el in out]
    return tuple(head + [el for el in out if el not in head])


def rdbe(counts: Mapping[str, float]) -> float | None:
    """Rings plus double bonds, 1 + sum of n (v - 2) / 2 over the elements' valences; None for a
    formula holding a metal or an element without a valence here."""
    if any(el not in VALENCE for el, n in counts.items() if n):
        return None
    return 1.0 + sum(n * (VALENCE[el] - 2) for el, n in counts.items()) / 2.0


def _ratio_breaks(counts: Mapping[str, float], ranges: Mapping[str, tuple[float, float]]
                  ) -> list[str]:
    c = counts.get("C", 0)
    if c <= 0:
        return ["no carbon"]
    out = []
    for el, (lo, hi) in ranges.items():
        r = counts.get(el, 0) / c
        if r < lo - 1e-9 or r > hi + 1e-9:
            out.append(f"{el}/C {r:.2f}")
    return out


def hnops_breaks(counts: Mapping[str, float]) -> bool:
    """Kind & Fiehn's rule 6: the element-count limits where several of N, O, P and S occur
    together, which the formulas of known compounds keep."""
    n, o, p, s = (counts.get(el, 0) for el in ("N", "O", "P", "S"))
    if n > 1 and o > 1 and p > 1 and s > 1 and not (n < 10 and o < 20 and p < 4 and s < 3):
        return True
    if n > 3 and o > 3 and p > 3 and not (n < 11 and o < 22 and p < 6):
        return True
    if o > 1 and p > 1 and s > 1 and not (o < 14 and p < 3 and s < 3):
        return True
    if p > 1 and s > 1 and n > 1 and not (p < 3 and s < 3 and n < 4):
        return True
    return n > 6 and o > 6 and s > 6 and not (n < 19 and o < 14 and s < 8)


def formula_text(counts: Mapping[str, float]) -> str:
    """Hill order: C, H, then the others alphabetically."""
    els = [el for el, n in counts.items() if n]
    head = [el for el in ("C", "H") if el in els] if "C" in els else []
    order = head + sorted(el for el in els if el not in head)
    return "".join(el + ("" if counts[el] == 1 else str(int(counts[el]))) for el in order)


@lru_cache(maxsize=8192)
def _power(el: str, n: int) -> _Dist:
    return _element_dist(el).power(n, 1e-12)


def nominal_pattern(formula: Formula | str | Mapping[str, float]
                    ) -> tuple[dict[int, float], dict[int, float]]:
    """A formula's isotope pattern by nominal offset from its monoisotopic peak (the cluster
    holding its monoisotopic mass): the intensities, summing to 1, and the cluster masses. The
    same as :func:`lcmsdeconv.chem.isotopes.isotope_pattern`, with each element's share cached,
    since the formulas a search scores share them."""
    if isinstance(formula, str):
        formula = Formula(formula)
    counts = {el: int(round(n)) for el, n in formula.items() if n > 0}
    total = _Dist.delta()
    base = 0.0
    k0 = 0
    for el, n in sorted(counts.items()):
        total = total.convolve(_power(el, n), 1e-12)
        base += n * lightest_mass(el)
        k0 += n * int(round(monoisotopic_mass(el) - lightest_mass(el)))
    p = total.p / total.p.sum()
    with np.errstate(invalid="ignore", divide="ignore"):
        centroid = np.where(total.p > 0, total.q / np.where(total.p > 0, total.p, 1.0), 0.0)
    return ({i - k0: float(a) for i, a in enumerate(p) if a >= 1e-6},
            {i - k0: float(base + centroid[i]) for i, a in enumerate(p) if a >= 1e-6})


def pattern_match(observed: Mapping[int, float], theory: Mapping[int, float],
                  offsets: Iterable[int] = OFFSETS) -> float:
    """How alike two patterns are over ``offsets``: one less the total variation distance of the
    two, each normalized to sum 1 over those offsets (1 the same, 0 nothing shared)."""
    ks = list(offsets)
    o = np.array([max(float(observed.get(k, 0.0)), 0.0) for k in ks])
    t = np.array([max(float(theory.get(k, 0.0)), 0.0) for k in ks])
    if o.sum() <= 0 or t.sum() <= 0:
        return 0.0
    return float(1.0 - 0.5 * np.abs(o / o.sum() - t / t.sum()).sum())


def anchors(observed: Mapping[int, float] | None, max_up: int | None = None) -> list[int]:
    """The offsets tried as the monoisotopic peak: 0, then every other peak of at least
    :data:`ANCHOR_MIN_SHARE` of the strongest, nearest first. A peak above the one measured is
    tried only up to ``max_up`` steps (the most by which the formulas searched can hold isotopes
    lighter than their most abundant ones: 10B, 6Li and the metals' lighter isotopes)."""
    if not observed:
        return [0]
    top = max(observed.values(), default=0.0)
    out = [k for k, v in observed.items() if top > 0 and v >= ANCHOR_MIN_SHARE * top and k
           and (max_up is None or k <= max_up)]
    return [0] + sorted(out, key=lambda k: (abs(k), k))


def _light_steps(el: str) -> int:
    """Nominal steps from an element's lightest isotope up to its most abundant one."""
    return int(round(monoisotopic_mass(el) - lightest_mass(el)))


def candidates(mass: float, elements: Iterable[str] = DEFAULT_ELEMENTS, tol_ppm: float = 5.0,
               observed: Mapping[int, float] | None = None,
               max_atoms: Mapping[str, int] | None = None,
               fixed: Mapping[str, Iterable[int] | int] | None = None,
               max_results: int = 10) -> tuple[list[Candidate], int]:
    """The formulas of neutral mass ``mass`` (the monoisotopic one measured) within ``tol_ppm``,
    built of ``elements``, best first, and how many there were in all.

    Each element's count is bounded by ``max_atoms`` (default :data:`MAX_ATOMS`, one atom of a
    metal), by the mass, and for hydrogen and the heteroatoms by Kind & Fiehn's extended ratio
    ranges; ``fixed`` restricts an element to the counts given (a count or a list of counts).
    A formula without a metal must have a whole, non-negative ring and double bond count (rule 2)
    and keep rule 6's limits; one outside the common ratio ranges is kept with a note.

    With ``observed`` (intensities by nominal offset from the peak measured), every peak of at
    least :data:`ANCHOR_MIN_SHARE` of the strongest is also tried as the formula's monoisotopic
    peak; each formula is scored by :func:`pattern_match` against the pattern re-centred on its
    monoisotopic peak. The score is the match less :data:`PPM_WEIGHT` per unit of |ppm| /
    ``tol_ppm`` and :data:`NOTE_WEIGHT` per note; without a pattern the match counts as 1.
    """
    elements = element_set(base=elements)
    caps = dict(MAX_ATOMS) | dict(max_atoms or {})
    found: dict[str, Candidate] = {}
    tol = mass * tol_ppm * 1e-6
    max_up = sum(_light_steps(el) * int(caps.get(el, MAX_METAL_ATOMS if el in METALS else 0))
                 for el in elements if _light_steps(el))
    for anchor in anchors(observed, max_up):
        # the formula's monoisotopic peak lies ``anchor`` nominal steps from the peak measured
        lo_step, hi_step = sorted((anchor * STEP_RANGE[0], anchor * STEP_RANGE[1]))
        centre = mass + 0.5 * (lo_step + hi_step)
        half = 0.5 * (hi_step - lo_step) + tol
        shifted = {k - anchor: v for k, v in observed.items()} if observed else None
        for counts in _enumerate(centre, half, elements, caps, fixed or {}):
            f = Formula(counts)
            mono = f.mono_mass
            pattern = None
            if anchor:
                pattern, masses = nominal_pattern(f)
                predicted = masses.get(-anchor)
                if predicted is None:
                    continue
            else:
                predicted = mono
            ppm = (mass - predicted) / predicted * 1e6
            if abs(ppm) > tol_ppm:
                continue
            notes = _ratio_breaks(counts, RATIO_COMMON)
            r = rdbe(counts)
            cand = Candidate(formula_text(counts), mono, ppm, r, anchor=anchor, notes=notes)
            if shifted is not None:
                if pattern is None:
                    pattern, _ = nominal_pattern(f)
                cand.isotope_match = pattern_match(shifted, pattern)
            cand.score = ((1.0 if cand.isotope_match is None else cand.isotope_match)
                          - PPM_WEIGHT * abs(ppm) / tol_ppm - NOTE_WEIGHT * len(notes))
            prev = found.get(cand.formula)
            if prev is None or cand.score > prev.score:
                found[cand.formula] = cand
    ranked = sorted(found.values(), key=lambda c: (-c.score, abs(c.ppm), c.formula))
    return ranked[:max_results], len(ranked)


def _grid(ranges: list[np.ndarray]) -> list[np.ndarray]:
    if not ranges:
        return []
    return [g.ravel() for g in np.meshgrid(*ranges, indexing="ij")]


def _enumerate(target: float, tol: float, elements: tuple[str, ...], caps: Mapping[str, int],
               fixed: Mapping[str, Iterable[int]]) -> list[dict[str, int]]:
    """Every formula of ``elements`` within ``tol`` Da of ``target`` that keeps the hard rules.

    C, N and O are laid out on one grid and the other elements (but H) on another; a formula's
    hydrogen count is what the mass leaves. A point of the first grid matches a combination of
    the second where the mass left is within ``tol`` of a whole number of hydrogens, which the
    first grid's masses, sorted by their remainder modulo the hydrogen mass, find by a search
    rather than by trying every pair."""
    m = {el: monoisotopic_mass(el) for el in elements}

    def allowed(el: str) -> np.ndarray:
        cap = caps.get(el, MAX_METAL_ATOMS if el in METALS else None)
        top = int((target + tol) // m[el])
        top = top if cap is None else min(int(cap), top)
        r = np.arange(max(top, 0) + 1, dtype=np.int64)
        if el in fixed:
            want = fixed[el]
            want = [want] if isinstance(want, (int, np.integer)) else want
            r = np.array(sorted({int(n) for n in want} & set(r.tolist())), dtype=np.int64)
        return r

    core_els = [el for el in ("C", "N", "O") if el in elements]
    rare = [el for el in elements if el not in ("C", "H", "N", "O")]
    core = dict(zip(core_els, _grid([allowed(el) for el in core_els])))
    c = core["C"]
    zero = np.zeros_like(c)
    cmass = sum(core[el] * m[el] for el in core_els)
    keep = ((c >= 1) & (cmass <= target + tol)
            & (core.get("N", zero) <= RATIO_EXTENDED["N"][1] * c)
            & (core.get("O", zero) <= RATIO_EXTENDED["O"][1] * c))
    core = {el: a[keep] for el, a in core.items()}
    cmass = cmass[keep]
    if not len(cmass):
        return []
    ranges = [allowed(el) for el in rare]
    n_combos = int(np.prod([len(r) for r in ranges])) if ranges else 1
    if n_combos > MAX_COMBINATIONS:
        raise ValueError(f"{n_combos} element combinations: narrow the element limits")
    rcols = dict(zip(rare, _grid(ranges)))
    rmass = sum((rcols[el] * m[el] for el in rare), np.zeros(n_combos))
    rkeep = rmass <= target + tol
    rcols = {el: a[rkeep] for el, a in rcols.items()}
    left_t = target - rmass[rkeep]

    mh = m["H"]
    res = np.mod(cmass, mh)
    order = np.argsort(res, kind="stable")
    ext = np.concatenate([res[order], res[order] + mh])
    lo = np.mod(left_t - tol, mh)
    start = np.searchsorted(ext, lo, side="left")
    counts = np.searchsorted(ext, lo + 2.0 * tol, side="right") - start
    n_core = len(cmass)
    cn = core.get("N", np.zeros_like(core["C"]))
    edges = np.concatenate([[0], np.cumsum(counts)])
    out: list[dict[str, int]] = []
    b0 = 0
    while b0 < len(counts):
        # as many combinations as keep the pairs checked at once under the chunk size
        b1 = max(int(np.searchsorted(edges, edges[b0] + _CHUNK, side="right")) - 1, b0 + 1)
        idx = np.arange(b0, min(b1, len(counts)))
        b0 = int(idx[-1]) + 1
        cnt = counts[idx]
        total = int(cnt.sum())
        if not total:
            continue
        bi = np.repeat(idx, cnt)
        pos = start[bi] + (np.arange(total) - np.repeat(np.cumsum(cnt) - cnt, cnt))
        ci = order[pos % n_core]
        left = left_t[bi] - cmass[ci]
        h = np.rint(left / mh).astype(np.int64)
        cc = core["C"][ci]
        ok = (h >= RATIO_EXTENDED["H"][0] * cc) & (h <= RATIO_EXTENDED["H"][1] * cc)
        ok &= np.abs(left - h * mh) <= tol
        # twice the ring and double bond count: even and not negative without a metal
        dbl = 2 + 2 * cc - h + cn[ci]
        metal = np.zeros(total, dtype=bool)
        for el in rare:
            k = rcols[el][bi]
            v = VALENCE.get(el)
            if v is None:
                metal |= k > 0
            else:
                dbl = dbl + k * (v - 2)
            ratio = RATIO_EXTENDED.get(el)
            if ratio is not None:
                ok &= k <= ratio[1] * cc
        ok &= metal | ((dbl >= 0) & (dbl % 2 == 0))
        for j in np.flatnonzero(ok):
            b, i = int(bi[j]), int(ci[j])
            f = {el: int(core[el][i]) for el in core_els}
            f["H"] = int(h[j])
            f |= {el: int(rcols[el][b]) for el in rare}
            f = {el: k for el, k in f.items() if k}
            if not hnops_breaks(f):
                out.append(f)
    return out


# ------------------------------------------------------------------ element hints
#: the elements an isotope pattern can point to, and the most atoms of each tried; a metal is
#: tried only where the user named it (one atom unless the limits say otherwise), since the
#: patterns of one Ni or Cu and of one Cl are alike at the resolution of most spectra
HINT_ELEMENTS = {"Cl": 6, "Br": 4, "S": 4, "B": 3, "Si": 4, "Se": 2}
#: a hint is given where the element's pattern matches the observed one at least this well ...
HINT_MIN_MATCH = 0.9
#: ... and this much better than carbon, hydrogen, nitrogen and oxygen alone
HINT_MIN_GAIN = 0.05
#: the CHNO composition the hints build their reference patterns from, per carbon (about that of
#: small-molecule drugs)
_REFERENCE = {"C": 1.0, "H": 1.3, "N": 0.15, "O": 0.2}
_REFERENCE_MASS = sum(n * monoisotopic_mass(el) for el, n in _REFERENCE.items())
#: M+1 per carbon (13C)
C13_SHARE = 0.0107 / 0.9893


def _reference_formula(mass: float, extra: Mapping[str, int]) -> Formula:
    """A CHNO formula of about ``mass`` holding the atoms ``extra``."""
    left = max(mass - sum(n * monoisotopic_mass(el) for el, n in extra.items()), 12.0)
    k = left / _REFERENCE_MASS
    counts = {el: max(int(round(n * k)), 1 if el == "C" else 0) for el, n in _REFERENCE.items()}
    for el, n in extra.items():
        counts[el] = counts.get(el, 0) + n
    return Formula(counts)


def element_hints(observed: Mapping[int, float], mass: float,
                  elements: Iterable[str] = tuple(HINT_ELEMENTS)) -> dict:
    """The elements an observed isotope pattern points to.

    The pattern (intensities by nominal offset from the peak whose mass was measured) is compared
    with the patterns of CHNO formulas of the same mass (:func:`_reference_formula`), without and
    with 1 to N atoms of each element of ``elements`` (N: :data:`HINT_ELEMENTS`), the formula's
    monoisotopic peak placed on each strong peak of the cluster in turn. An element is a hint
    where its best count matches at least :data:`HINT_MIN_MATCH` and :data:`HINT_MIN_GAIN` better
    than CHNO alone. Returns ``{"chno_match", "hints": [{"element", "count", "match", "anchor"}]}``
    (best first), with the carbon count the M+1 peak suggests (``carbon_estimate``, which N, S and
    Si raise a little) and the M+2 share of M (``m2_ratio``) where offset 0 is measured.
    """
    if max(observed.values(), default=0.0) <= 0:
        return {"chno_match": None, "hints": []}
    tried = anchors(observed)

    def best(extra: Mapping[str, int]) -> tuple[float, int]:
        out = (0.0, 0)
        for a in tried:
            ref = _reference_formula(mass + a, extra)
            shifted = {k - a: v for k, v in observed.items()}
            score = pattern_match(shifted, nominal_pattern(ref)[0])
            if score > out[0] + 1e-12:
                out = (score, a)
        return out

    chno, _ = best({})
    hints = []
    for el in elements:
        if el not in ISOTOPES:
            continue
        scored = [(best({el: n}), n) for n in range(1, int(HINT_ELEMENTS.get(el, 1)) + 1)]
        (score, anchor), n = max(scored, key=lambda t: t[0][0])
        if score >= HINT_MIN_MATCH and score - chno >= HINT_MIN_GAIN:
            hints.append({"element": el, "count": n, "match": round(score, 4), "anchor": anchor})
    hints.sort(key=lambda h: -h["match"])
    out: dict = {"chno_match": round(chno, 4), "hints": hints}
    m0 = float(observed.get(0, 0.0))
    if m0 > 0:
        if 1 in observed:
            out["carbon_estimate"] = int(round(float(observed[1]) / m0 / C13_SHARE))
        if 2 in observed:
            out["m2_ratio"] = round(float(observed[2]) / m0, 4)
    return out


def observed_pattern(mz: np.ndarray, intensity: np.ndarray, mono_mz: float, z: int,
                     fwhm: float, offsets: Iterable[int] = OFFSETS) -> dict[int, float]:
    """The intensity at each nominal offset from ``mono_mz`` in a spectrum: the sum within
    ``mono_mz + k / z`` plus or minus (0.004 |k| + 1.5 peak widths) / z, at most a third of an
    isotope step (the spacings of the isotopes here lie within 0.004 Da per step of 1.0).
    Normalized to the strongest offset."""
    mz = np.asarray(mz, dtype=float)
    y = np.asarray(intensity, dtype=float)
    out: dict[int, float] = {}
    for k in offsets:
        centre = mono_mz + k / z
        half = min((0.004 * abs(k) + 1.5 * fwhm) / z, 0.33 / z)
        lo = np.searchsorted(mz, centre - half)
        hi = np.searchsorted(mz, centre + half, side="right")
        out[k] = float(np.sum(y[lo:hi]))
    top = max(out.values(), default=0.0)
    return {k: (v / top if top > 0 else 0.0) for k, v in out.items()}
