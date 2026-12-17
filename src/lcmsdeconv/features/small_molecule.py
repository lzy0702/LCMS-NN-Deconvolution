"""Small-molecule species: their isotope patterns, the elements those point to, candidate
formulas, and the dimers ([2M+H]+, [2M+Na]+, ...) that co-elute with a species.

For each small-molecule species with a monoisotopic mass (strongest first, at most
``max_species``) :func:`record` reads the isotope pattern of its strongest charge state on the
scans round its apex (:func:`lcmsdeconv.chem.formula_search.observed_pattern`), asks which
elements the pattern points to (:func:`~lcmsdeconv.chem.formula_search.element_hints`: Cl and Br
at M+2, B at M-1, S, Si, Se and the metals the user named) and lists the formulas of its mass
built of the elements searched (:func:`~lcmsdeconv.chem.formula_search.candidates`), ranked by
isotope match and mass error. An element the pattern points to that the search leaves out is
named, so the user can add it.

A species whose mass is twice another's (plus a sodium, potassium or ammonium in place of a
proton) and that co-elutes with it is marked a non-covalent dimer of it: the cluster ion an
electrospray source forms at high concentration, not an impurity of the sample. It is marked
only: nothing is dropped or merged.

Every result here is a hint: a mass and an isotope pattern leave several formulas open, and a
formula leaves the structure open. The notes say so, and that a small molecule's MS response
depends on its structure, so its amount is read on the UV (or another general detector).
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping

import numpy as np

from ..chem import formula_search as fs
from ..chem.adducts import carrier_mass
from ..chem.elements import ISOTOPES

#: the scans read round a species' apex for its isotope pattern
PATTERN_OFFSETS = tuple(range(-3, 7))
#: an offset of the pattern under this many noise levels of the summed scans counts as nothing
PATTERN_NOISE_LEVELS = 3.0
#: a pattern whose strongest peak is under this many noise levels is too weak to score formulas
PATTERN_MIN_SNR = 10.0
#: the resolving power assumed where the method states no instrument
DEFAULT_FWHM_MZ = 0.01
#: a lighter isotope peak is taken into the cluster while it holds this share of its tallest
#: (10B: a quarter of 11B per boron; 6Li and the metals' light isotopes)
LIGHT_PEAK_SHARE = 0.03
#: below this resolving power the masses are too coarse for a formula (a unit-resolution
#: quadrupole): only the element hints are given
MIN_RESOLUTION_FOR_FORMULA = 10000.0
#: species whose apexes lie this close (min) and whose masses within 5 Da are read as one
#: isotope cluster
CLUSTER_RT_MIN = 0.05
#: the dimer forms: what a dimer's neutral mass is above twice its monomer's, as read by a
#: deconvolution that takes every ion for a protonated (or deprotonated) one
DIMER_FORMS = {1: (("[2M+H]+", 0.0), ("[2M+Na]+", 21.981944), ("[2M+NH4]+", 17.026549),
                   ("[2M+K]+", 37.955882)),
               -1: (("[2M-H]-", 0.0), ("[2M+Cl]-", 35.976678), ("[2M+HCOO]-", 46.005479),
                    ("[2M+CH3COO]-", 60.021129))}
#: the adduct ions a small molecule's species can be reported apart as (where the run's adduct
#: marking did not take them as forms): what such a species' mass is above its molecule's
ADDUCT_IONS = {1: (("[M+NH4]+", 17.026549), ("[M+Na]+", 21.981944), ("[M+K]+", 37.955882),
                   ("[M+CH3CN+H]+", 41.026549)),
               -1: (("[M+Cl]-", 35.976678), ("[M+HCOO]-", 46.005479),
                    ("[M+CH3COO]-", 60.021129))}
#: Chinese notes the record carries
NOTE_FORMULAS_ZH = ("分子式候选按质量误差、Kind & Fiehn 的规则（不饱和度、元素比例）和同位素分布打分；"
                    "同一质量常有多个分子式，候选只是提示，结构需要二级谱或对照品确认。")
NOTE_RESPONSE_ZH = ("小分子的质谱响应随结构变化很大，杂质含量以 UV（或其它通用检测）为准，"
                    "质谱面积百分比只作参考。")


def parse_elements(text: str | Iterable[str] | None) -> list[str]:
    """The element symbols in ``text`` (separated by spaces, commas or "、"), in order, each
    once. Raises ValueError for a symbol the isotope table does not hold."""
    if text is None:
        return []
    items = text if not isinstance(text, str) else (
        text.replace("，", ",").replace("、", ",").replace(";", ",").replace(" ", ",").split(","))
    out: list[str] = []
    for it in items:
        el = str(it).strip()
        if not el:
            continue
        if el not in ISOTOPES or el == "D":
            raise ValueError(f"unknown element {el!r}")
        if el not in out:
            out.append(el)
    return out


def parse_limits(text: str | Mapping | None) -> tuple[dict[str, int], dict[str, list[int]]]:
    """Element limits from ``"Cl:2, Pd:1, B:1-1"``: the most atoms of each (``Cl:2``), or the
    range its count must lie in (``B:1-1`` exactly one boron, ``Br:1-2``). Returns
    ``(max_atoms, fixed)``; raises ValueError for text it cannot read."""
    if not text:
        return {}, {}
    if isinstance(text, Mapping):
        items = [f"{k}:{v}" for k, v in text.items()]
    else:
        items = [t for t in str(text).replace("，", ",").replace("、", ",").replace(";", ",")
                 .split(",") if t.strip()]
    caps: dict[str, int] = {}
    fixed: dict[str, list[int]] = {}
    for it in items:
        el, sep, rng = (s.strip() for s in it.partition(":"))
        if not sep or el not in ISOTOPES:
            raise ValueError(f"cannot read the element limit {it.strip()!r}")
        lo_s, dash, hi_s = rng.partition("-")
        try:
            lo, hi = (int(lo_s), int(hi_s)) if dash else (0, int(lo_s))
        except ValueError:
            raise ValueError(f"cannot read the element limit {it.strip()!r}") from None
        if lo < 0 or hi < lo:
            raise ValueError(f"cannot read the element limit {it.strip()!r}")
        caps[el] = hi
        if dash:
            fixed[el] = list(range(lo, hi + 1))
    return caps, fixed


def _strongest_charge(species) -> int:
    charges = {int(z): float(v) for z, v in (species.charges or {}).items() if v > 0}
    return max(charges, key=lambda z: (charges[z], -z)) if charges else 1


def _amount(species) -> float:
    y = np.asarray(species.intensity, dtype=float)
    return float(y.sum()) if y.size else 0.0


def _sums(x: np.ndarray, y: np.ndarray, centre: float, z: int, fwhm: float,
          offsets: Iterable[int]) -> dict[int, tuple[float, float]]:
    """Per nominal offset from ``centre``: the summed intensity within the offset's window
    (:func:`~lcmsdeconv.chem.formula_search.observed_pattern`'s) and its tallest point."""
    out = {}
    for k in offsets:
        c = centre + k / z
        half = min((0.004 * abs(k) + 1.5 * fwhm) / z, 0.33 / z)
        a, b = np.searchsorted(x, [c - half, c + half])
        out[k] = ((float(y[a:b].sum()), float(y[a:b].max())) if b > a else (0.0, 0.0))
    return out


def _centroid(x: np.ndarray, y: np.ndarray, near: float, fwhm: float) -> float:
    """The intensity-weighted m/z of the points within one peak width of the tallest point
    within 1.5 peak widths of ``near``."""
    a, b = np.searchsorted(x, [near - 1.5 * fwhm, near + 1.5 * fwhm])
    if b <= a:
        return near
    top = a + int(np.argmax(y[a:b]))
    a2, b2 = np.searchsorted(x, [x[top] - fwhm, x[top] + fwhm])
    w = y[a2:b2]
    return float(np.sum(x[a2:b2] * w) / np.sum(w)) if np.sum(w) > 0 else float(x[top])


def measured_pattern(species, scans, instrument, mono_mz: float | None = None,
                     offsets: Iterable[int] = PATTERN_OFFSETS) -> dict:
    """The isotope pattern of ``species``' strongest charge state on the scans round its apex
    (``scans``: :class:`lcmsdeconv.features.charge_check._Scans` of its polarity).

    The pattern is read from ``mono_mz`` where given (the species' monoisotopic reading); else
    from the lightest peak of its cluster: the tallest peak within reach of its average mass,
    then each peak one isotope step lighter while it holds at least :data:`LIGHT_PEAK_SHARE` of
    the tallest (so a boron compound starts at its 10B peak and a dibromo compound at its
    79Br2 peak). Offsets under :data:`PATTERN_NOISE_LEVELS` noise levels count as 0.

    Returns ``{"pattern", "status", "z", "mono_mz", "mass", "fwhm"}``: ``pattern`` (share of the
    strongest offset) is None where there are no scans or the peak is too weak, and ``status``
    says why; "measured" otherwise. ``mass`` is the neutral mass of the peak read as offset 0."""
    z = _strongest_charge(species)
    carrier = carrier_mass(species.polarity)
    out = {"pattern": None, "status": "", "z": z, "mono_mz": None, "mass": None, "fwhm": None}
    if not scans.frames:
        out["status"] = "no scans"
        return out
    mass = float(species.mass_average if species.mass_average is not None else species.mass)
    centre = mass / z + carrier if mono_mz is None else float(mono_mz)
    idx = scans.around(float(species.rt_apex))
    lo, hi = min(offsets) - 2, max(offsets) + 2
    x, y = scans.window(idx, centre + (lo - 0.5) / z, centre + (hi + 0.5) / z)
    if not x.size or not np.any(y > 0):
        out["status"] = "no signal"
        return out
    fwhm = float(instrument.fwhm(centre)) if instrument is not None else DEFAULT_FWHM_MZ
    out["fwhm"] = fwhm
    noise = float(scans.sigma) * float(np.sqrt(max(len(idx), 1)))
    if mono_mz is None:
        # the tallest peak within reach of the average mass, then lighter steps while they hold
        a, b = np.searchsorted(x, [centre - 3.5 / z, centre + 3.5 / z])
        if b <= a:
            out["status"] = "no signal"
            return out
        top_mz = float(x[a + int(np.argmax(y[a:b]))])
        tallest = float(y[a:b].max())
        k = 0
        while k > lo + 1:
            h = _sums(x, y, top_mz, z, fwhm, (k - 1,))[k - 1][1]
            if h < LIGHT_PEAK_SHARE * tallest or h <= PATTERN_NOISE_LEVELS * noise:
                break
            k -= 1
        mono_mz = _centroid(x, y, top_mz + k / z, fwhm)
    sums = _sums(x, y, float(mono_mz), z, fwhm, offsets)
    top = max(v[1] for v in sums.values())
    if top <= 0 or (noise > 0 and top < PATTERN_MIN_SNR * noise):
        out["status"] = "too weak"
        return out
    floor = PATTERN_NOISE_LEVELS * noise
    total = max(v[0] for v in sums.values())
    pattern = {k: (v[0] / total if v[1] > floor else 0.0) for k, v in sums.items()}
    if pattern.get(0, 0.0) <= 0:
        out["status"] = "no monoisotopic peak"
        return out
    out.update(pattern=pattern, status="measured", mono_mz=float(mono_mz),
               mass=(float(mono_mz) - carrier) * z)
    return out


def clusters(species, rt_tolerance_min: float = 0.05, reach_da: float = 5.0
             ) -> tuple[list, dict[int, int]]:
    """The co-eluting species of one isotope cluster: each species whose apex lies within
    ``rt_tolerance_min`` of a stronger one's and whose mass is within ``reach_da`` of it (its
    chlorine-37 or bromine-81 isotopologue, read as a species of its own where the pattern is
    not the class's) joins the strongest. Returns the leaders (strongest first) and the leader
    of each member, by id."""
    ranked = sorted(species, key=_amount, reverse=True)
    leaders: list = []
    member_of: dict[int, int] = {}

    def mass(s) -> float:
        return float(s.mass_average if s.mass_average is not None else s.mass)

    for s in ranked:
        for lead in leaders:
            if (lead.polarity == s.polarity
                    and abs(float(lead.rt_apex) - float(s.rt_apex)) <= rt_tolerance_min
                    and abs(mass(lead) - mass(s)) <= reach_da):
                member_of[s.id] = lead.id
                break
        else:
            leaders.append(s)
    return leaders, member_of


def _shown_pattern(pattern: Mapping[int, float] | None) -> dict[str, float] | None:
    if not pattern:
        return None
    return {str(k): round(float(v), 4) for k, v in sorted(pattern.items()) if v > 0}


def _pairs(entries: Iterable[Mapping], forms: Mapping[int, tuple], factor: float,
           rt_tolerance_min: float, tol_ppm: float) -> list[dict]:
    """The entries whose monoisotopic mass is ``factor`` times another's plus a form's shift
    within ``tol_ppm``, whose apex lies within ``rt_tolerance_min`` of it, in the same polarity:
    one row per entry (its closest partner)."""
    pool = [e for e in entries if e.get("mass_mono") is not None]
    out = []
    for d in pool:
        best = None
        for m in pool:
            if m is d or m["polarity"] != d["polarity"] or m["mass_mono"] >= d["mass_mono"]:
                continue
            if abs(float(m["rt"]) - float(d["rt"])) > rt_tolerance_min:
                continue
            for form, shift in forms[1 if d["polarity"] >= 0 else -1]:
                expected = factor * float(m["mass_mono"]) + shift
                ppm = (float(d["mass_mono"]) - expected) / expected * 1e6
                if abs(ppm) <= tol_ppm and (best is None or abs(ppm) < abs(best["ppm"])):
                    best = {"id": d["id"], "of": m["id"], "form": form, "ppm": round(ppm, 2),
                            "rt": d["rt"], "of_rt": m["rt"]}
        if best is not None:
            out.append(best)
    return out


def dimers(entries: Iterable[Mapping], rt_tolerance_min: float = 0.05,
           tol_ppm: float = 10.0) -> list[dict]:
    """The species whose monoisotopic mass is twice another's plus a dimer form's shift
    (:data:`DIMER_FORMS`) within ``tol_ppm`` and whose apex lies within ``rt_tolerance_min`` of
    it, in the same polarity. ``entries`` are :func:`record`'s species entries (``id``,
    ``polarity``, ``rt``, ``mass_mono``). Returns ``{"id", "of", "form", "ppm", "rt",
    "of_rt"}``, one per dimer (its closest monomer, ``of``)."""
    return _pairs(entries, DIMER_FORMS, 2.0, rt_tolerance_min, tol_ppm)


def adduct_ions(entries: Iterable[Mapping], rt_tolerance_min: float = 0.05,
                tol_ppm: float = 10.0) -> list[dict]:
    """The species that are another co-eluting species' adduct ion (:data:`ADDUCT_IONS`:
    [M+NH4]+, [M+Na]+, ...) read as a molecule of their own, in :func:`dimers`' layout: their
    formulas are those of the molecule and the adduct together."""
    return _pairs(entries, ADDUCT_IONS, 1.0, rt_tolerance_min, tol_ppm)


def record(species, run, instrument, *, elements: Iterable[str] = fs.DEFAULT_ELEMENTS,
           extra_elements: Iterable[str] = (), max_atoms: Mapping[str, int] | None = None,
           fixed: Mapping[str, Iterable[int]] | None = None, tol_ppm: float = 5.0,
           max_mass: float = 1200.0, max_species: int = 30, max_candidates: int = 5,
           dimer_check: bool = True, dimer_rt_tolerance_min: float = 0.05) -> dict:
    """The small-molecule record of a run (see the module text): ``{"elements", "tol_ppm",
    "max_mass", "n_species", "n_with_candidates", "species": [...], "cluster_members",
    "dimers": [...], "adduct_ions": [...], "suggested_elements", "notes_zh", "seconds"}``.

    The small-molecule species (no adduct form of another) are grouped by :func:`clusters`;
    each cluster is read once, on its strongest species, and the others are listed in
    ``cluster_members`` ({member id: its cluster's species id}). Each entry of ``species``:
    ``id``, ``name``, ``rt``, ``polarity``, ``charge``, ``mass_mono`` and ``mass_source``
    ("species": the species' monoisotopic reading; "isotope peaks": the lightest peak of its
    cluster, where the species has none), ``members``, ``pattern`` (share of the strongest offset
    by nominal offset), ``pattern_status``, ``hints``
    (:func:`~lcmsdeconv.chem.formula_search.element_hints`), ``chno_match``,
    ``carbon_estimate``, ``m2_ratio``, ``not_searched`` (hinted elements the search leaves out),
    ``candidates`` (:meth:`~lcmsdeconv.chem.formula_search.Candidate.to_dict`), ``n_candidates``,
    ``best``, ``reason`` (why no formula is listed, else "") and ``reason_code`` ("no_mono",
    "above_max", "low_resolution", "too_many", "none_within" or ""), and ``dimer_of`` or ``adduct_of``
    ({"id", "form", "ppm"}) where :func:`dimers` or :func:`adduct_ions` found it one."""
    from .charge_check import _Scans

    t0 = time.perf_counter()
    els = fs.element_set(extra=list(extra_elements), base=list(elements))
    caps = dict(max_atoms or {})
    # the metals named are the only ones the hints try (their patterns are alike)
    hint_els = list(fs.HINT_ELEMENTS) + [el for el in els if el in fs.METALS]
    pool = [s for s in species if s.compound_class == "small_molecule"
            and s.adduct_form_of is None]
    leaders, member_of = clusters(pool, CLUSTER_RT_MIN)
    scans_by_pol: dict[int, object] = {}
    entries = []
    for s in leaders[:max(int(max_species), 0)]:
        pol = 1 if s.polarity >= 0 else -1
        entry = {"id": s.id, "name": s.name, "rt": round(float(s.rt_apex), 3),
                 "polarity": pol, "charge": _strongest_charge(s), "mass_mono": None,
                 "mass_source": "", "members": [k for k, v in member_of.items() if v == s.id],
                 "pattern": None, "pattern_status": "", "hints": [], "not_searched": [],
                 "candidates": [], "n_candidates": 0, "best": None, "reason": "",
                 "reason_code": ""}
        entries.append(entry)
        if pol not in scans_by_pol:
            scans_by_pol[pol] = _Scans(run, pol)
        z = entry["charge"]
        mono_mz = (None if s.mass_mono is None
                   else float(s.mass_mono) / z + carrier_mass(pol))
        read = measured_pattern(s, scans_by_pol[pol], instrument, mono_mz)
        pattern = read["pattern"]
        entry["pattern"] = _shown_pattern(pattern)
        entry["pattern_status"] = read["status"]
        if s.mass_mono is not None:
            mass, entry["mass_source"] = float(s.mass_mono), "species"
        elif read["mass"] is not None:
            mass, entry["mass_source"] = float(read["mass"]), "isotope peaks"
        else:
            entry["reason"] = s.mass_mono_reason or "no monoisotopic mass"
            entry["reason_code"] = "no_mono"
            continue
        entry["mass_mono"] = round(mass, 5)
        if mass > max_mass:
            entry["reason"] = f"above {max_mass:g} Da"
            entry["reason_code"] = "above_max"
            continue
        if pattern is not None:
            h = fs.element_hints(pattern, mass, hint_els)
            entry["hints"] = h["hints"]
            entry["chno_match"] = h["chno_match"]
            for key in ("carbon_estimate", "m2_ratio"):
                if key in h:
                    entry[key] = h[key]
            entry["not_searched"] = [x["element"] for x in h["hints"] if x["element"] not in els]
        mz = mass / z + carrier_mass(pol)
        if instrument is not None and float(instrument.resolving_power(mz)) < \
                MIN_RESOLUTION_FOR_FORMULA:
            entry["reason"] = "resolving power too low for a formula"
            entry["reason_code"] = "low_resolution"
            continue
        try:
            top, n = fs.candidates(mass, els, tol_ppm, observed=pattern, max_atoms=caps,
                                   fixed=fixed, max_results=max_candidates)
        except ValueError as e:  # the limits leave too many combinations
            entry["reason"] = str(e)
            entry["reason_code"] = "too_many"
            continue
        entry["candidates"] = [c.to_dict() for c in top]
        entry["n_candidates"] = n
        entry["best"] = top[0].formula if top else None
        if not top:
            entry["reason"] = "no formula within the tolerance"
            entry["reason_code"] = "none_within"
    suggested: dict[str, list] = {}
    for e in entries:
        for el in e["not_searched"]:
            suggested.setdefault(el, []).append(e["id"])
    found_dimers = dimers(entries, dimer_rt_tolerance_min) if dimer_check else []
    dimer_ids = {d["id"] for d in found_dimers}
    found_adducts = ([a for a in adduct_ions(entries, dimer_rt_tolerance_min)
                      if a["id"] not in dimer_ids] if dimer_check else [])
    by_id = {e["id"]: e for e in entries}
    for row, key in [(d, "dimer_of") for d in found_dimers] + [(a, "adduct_of")
                                                              for a in found_adducts]:
        by_id[row["id"]][key] = {"id": row["of"], "form": row["form"], "ppm": row["ppm"]}
    notes = [NOTE_FORMULAS_ZH, NOTE_RESPONSE_ZH]
    if member_of:
        notes.append(f"{len(member_of)} 个组分与更强的共洗脱组分质量相差不到 5 Da，按同一同位素簇"
                     "（如其 37Cl、81Br 同位素体）读取，只在簇的最强组分下给出分子式；若其中有真实的"
                     "共洗脱杂质，请结合色谱和二级谱判断。")
    for el, ids in suggested.items():
        notes.append(f"同位素分布提示组分 {'、'.join(str(i) for i in ids)} 含 {el}，但搜索的元素里没有 "
                     f"{el}；如样品可能含 {el}，请在小分子设置的元素中加入。")
    if found_adducts:
        notes.append(f"{len(found_adducts)} 个组分与质量小一个加合物（NH4+、Na+、K+ 等）的组分共洗脱，"
                     "可能是该组分的加合离子被当作独立分子读出：其分子式候选是分子与加合物之和。")
    if found_dimers:
        notes.append(f"{len(found_dimers)} 个组分与质量一半的组分共洗脱，按非共价二聚体（如 [2M+H]+）"
                     "标记：这是电喷雾源在高浓度下形成的簇离子，不是样品中的杂质；只标记，不删除。")
    return {"elements": list(els), "tol_ppm": float(tol_ppm), "max_mass": float(max_mass),
            "n_species": len(entries),
            "n_with_candidates": sum(1 for e in entries if e["candidates"]),
            "species": entries, "cluster_members": {str(k): v for k, v in member_of.items()},
            "dimers": found_dimers, "adduct_ions": found_adducts,
            "suggested_elements": {el: ids for el, ids in suggested.items()},
            "notes_zh": notes, "seconds": round(time.perf_counter() - t0, 3)}
