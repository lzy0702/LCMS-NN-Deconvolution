"""Polymer series: oligomer ladders found among the species, their end groups and distributions.

The oligomers of one series differ by whole repeat units, so their masses share one remainder
modulo the unit's mass. :func:`analyze` groups the species by that remainder (their average
masses, which every species has), keeps the groups that form a ladder of consecutive chain
lengths, and compares each ladder's end mass (its mass at n = 0) with the end groups of the
polymer named (:mod:`lcmsdeconv.chem.polymer_library`), within the tolerance; where the members
have monoisotopic masses, those must agree too. Ions read with one charge carried by another ion
(a proton in place of an ammonium ion: 17.027 Da below) form a ladder of their own; where the
ladder of the same end group read with the method's carrier is found, it is named as a form of
that series and counted into its distribution.

Each series gets its chain-length distribution and, from the species' amounts, the number- and
weight-average masses (Mn = sum(A M) / sum(A), Mw = sum(A M^2) / sum(A M)), the dispersity Mw /
Mn and the average chain lengths. The amounts are mass-spectrometric signal: electrospray
responds unequally to chain lengths and charge states, so these are the averages of what the
spectra show, not of the sample as light scattering or SEC would give them.

A copolymer or a substituted chain (two units: poloxamer EO/PO, PLGA LA/GA, hydroxyethyl starch
Glc/HE) is read species by species: the counts of the two units that, with an end group, give
the species' mass within the tolerance; a species that several compositions fit is listed as
ambiguous and left out of the averages.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..chem import polymer_library as PL
from ..chem.adducts import CARRIER_IONS, carrier_mass
from ..core.method import split_words

#: the scan for series of the common units looks at species up to this mass (Da): heavier
#: oligomers are seldom resolved one from the next
SCAN_MAX_MASS = 20000.0

#: the other cations a chain's charge may be carried by
_ALT_CATIONS = ("H", "NH4", "Na", "K")
_ION_NAME = {"H": "H+", "NH4": "NH4+", "Na": "Na+", "K": "K+", "Li": "Li+"}


@dataclass
class _Sp:
    id: int
    mass: float              # average mass
    mono: float | None
    amount: float
    rt: float
    carrier: str


def _get(s, key, default=None):
    if isinstance(s, dict):
        return s.get(key, default)
    return getattr(s, key, default)


def _inputs(species) -> list[_Sp]:
    """The species the series are read from: all but those marked as another's adduct form
    (counted with their parent), with an average mass and a positive amount."""
    out = []
    for s in species:
        if _get(s, "adduct_form_of") is not None:
            continue
        avg = _get(s, "mass_average")
        if avg is None:
            avg = _get(s, "mass")
        amount = _get(s, "total_intensity")
        if amount is None:
            amount = float(sum((_get(s, "charges") or {}).values()))
        rt = _get(s, "rt_apex")
        if avg is None or amount is None or not float(amount) > 0:
            continue
        rt = float(rt) if rt is not None else float("nan")
        mono = _get(s, "mass_mono")
        out.append(_Sp(int(_get(s, "id")), float(avg), None if mono is None else float(mono),
                       float(amount), rt, _get(s, "charge_carrier", "H") or "H"))
    return out


def _tol(mass, tol_da: float, tol_ppm: float):
    return np.maximum(tol_da, tol_ppm * 1e-6 * np.abs(mass))


def _circ(a, b, u: float):
    d = np.abs(np.asarray(a) - b) % u
    return np.minimum(d, u - d)


def ladders(sps: list[_Sp], u: float, tol_da: float, tol_ppm: float, min_members: int,
            max_gap: int) -> list[list[tuple[_Sp, int]]]:
    """The ladders of unit mass ``u`` among ``sps``: lists of (species, k), k the chain length
    relative to the ladder's lightest length, with at least ``min_members`` distinct lengths and
    no gap of more than ``max_gap`` missing lengths. Seeded from the strongest species down; a
    species joins one ladder at most."""
    if not sps:
        return []
    mass = np.array([s.mass for s in sps])
    amount = np.array([s.amount for s in sps])
    rem = mass % u
    tol = _tol(mass, tol_da, tol_ppm)
    free = np.ones(len(sps), bool)
    out = []
    for i in np.argsort(-amount):
        if not free[i]:
            continue
        near = free & (_circ(rem, rem[i], u) <= np.maximum(tol, tol[i]))
        if near.sum() < min_members:
            continue
        # the ladder's own remainder: its members' amount-weighted circular mean, and the
        # members again about it
        ang = 2 * np.pi * rem[near] / u
        w = amount[near]
        centre = (math.atan2(float(np.sum(w * np.sin(ang))), float(np.sum(w * np.cos(ang))))
                  % (2 * np.pi)) * u / (2 * np.pi)
        near = free & (_circ(rem, centre, u) <= tol)
        if not near[i]:
            continue
        idx = np.flatnonzero(near)
        k = np.rint((mass[idx] - mass[i]) / u).astype(int)
        lengths = sorted(set(k.tolist()))
        lo = hi = 0
        while True:
            nxt = [x for x in lengths if hi < x <= hi + max_gap + 1]
            if not nxt:
                break
            hi = max(nxt)
        while True:
            prv = [x for x in lengths if lo - max_gap - 1 <= x < lo]
            if not prv:
                break
            lo = min(prv)
        keep = (k >= lo) & (k <= hi)
        if len(set(k[keep].tolist())) < min_members:
            continue
        members = [(sps[j], int(kk - lo)) for j, kk in zip(idx[keep], k[keep])]
        out.append(sorted(members, key=lambda t: t[0].mass))
        free[idx[keep]] = False
    return out


def _forms(carrier: str) -> list[tuple[str, float, str]]:
    """(id, shift of the neutral mass read, Chinese name) of the ion forms of a chain read under
    ``carrier``: itself (0), and one charge carried by each other common cation (the cations
    only for a cation carrier)."""
    out = [("", 0.0, "")]
    if CARRIER_IONS.get(carrier, (0,))[0] < 0:
        return out
    here = carrier_mass(1, carrier)
    for alt in _ALT_CATIONS:
        if alt == carrier:
            continue
        out.append((alt, carrier_mass(1, alt) - here,
                    f"一个电荷由 {_ION_NAME[alt]} 代替 {_ION_NAME.get(carrier, carrier)} 携带"))
    return out


def _candidates(pol_ids: list[str], extra: list[str], scan: bool) -> list[tuple[str, PL.EndGroup]]:
    """(polymer id, end group) to compare with: the polymers' (in a scan, their usual ones only,
    not the polysorbates' esters) and those the settings add."""
    out: list[tuple[str, PL.EndGroup]] = []
    for pid in pol_ids:
        if scan and pid.startswith("polysorbate"):
            continue
        out.extend((pid, e) for e in PL.POLYMERS[pid].ends if not scan or e.rank <= 1)
    out.extend(("", PL.end_group(x)) for x in extra)
    return out


def _end_record(pid: str, e: PL.EndGroup) -> dict:
    mono, avg = PL.end_masses(e)
    return {"id": e.id, "formula": e.formula, "name_zh": e.name_zh, "mass": mono,
            "mass_average": avg, "polymer": pid or None}


def _min_n(e: PL.EndGroup) -> int:
    return 3 if e.id.startswith("cyclic") else 0


def _match_ladder(lad, u: float, u_mono: float, cands, settings) -> list[dict]:
    """The end groups (and ion forms) a ladder's masses fit, best first: the usual end group
    first, then the closest monoisotopic fit, then the closest average one."""
    tol_da, tol_ppm = float(settings.mass_tolerance_da), float(settings.mass_tolerance_ppm)
    mono_ppm = float(settings.mono_tolerance_ppm)
    w = np.array([s.amount for s, _ in lad])
    m0 = float(np.sum(w * np.array([s.mass - k * u for s, k in lad])) / np.sum(w))
    top = max(s.mass for s, _ in lad)
    out = []
    for pid, e in cands:
        e_mono, e_avg = PL.end_masses(e)
        for fid, shift, fname in _forms(lad[0][0].carrier):
            x = (m0 - e_avg - shift) / u
            n0 = int(round(x))
            if abs(x - n0) * u > float(_tol(top, tol_da, tol_ppm)):
                continue
            if n0 < _min_n(e):
                continue
            res = [s.mono - (e_mono + shift + (n0 + k) * u_mono) for s, k in lad
                   if s.mono is not None]
            if res:
                lim = [max(0.01, mono_ppm * 1e-6 * s.mono) for s, _ in lad if s.mono is not None]
                if np.median(np.abs(res)) > np.median(lim):
                    continue
            out.append({"pid": pid, "end": e, "n0": n0, "form": fid, "form_zh": fname,
                        "shift": shift, "residual": abs(x - n0) * u,
                        "mono_rms": float(np.sqrt(np.mean(np.square(res)))) if res else None})
    out.sort(key=lambda d: (d["end"].rank, d["mono_rms"] if d["mono_rms"] is not None else 9.0,
                            d["residual"]))
    return out


def _rows(lad, n0: int | None) -> list[dict]:
    """A ladder's members by chain length: the species of one length together (isomers, or one
    oligomer split in two), amount-weighted mass, the apex of the strongest."""
    by_k: dict[int, list[_Sp]] = {}
    for s, k in lad:
        by_k.setdefault(k, []).append(s)
    rows = []
    for k in sorted(by_k):
        ss = by_k[k]
        a = sum(s.amount for s in ss)
        mono = [s for s in ss if s.mono is not None]
        rows.append({"k": k, "n": (n0 + k) if n0 is not None else None,
                     "species": [s.id for s in sorted(ss, key=lambda s: -s.amount)],
                     "mass": sum(s.mass * s.amount for s in ss) / a,
                     "mass_mono": (sum(s.mono * s.amount for s in mono)
                                   / sum(s.amount for s in mono)) if mono else None,
                     "amount": a, "rt": max(ss, key=lambda s: s.amount).rt})
    return rows


def _single_unit(sps, unit: str, pol_ids, extra, settings, min_members: int, scan: bool):
    uf = PL.unit_formula(unit)
    u, u_mono = float(uf.avg_mass), float(uf.mono_mass)
    cands = _candidates(pol_ids, extra, scan)
    found = []
    for lad in ladders(sps, u, float(settings.mass_tolerance_da),
                       float(settings.mass_tolerance_ppm), min_members, int(settings.max_gap)):
        m = _match_ladder(lad, u, u_mono, cands, settings)
        found.append({"lad": lad, "own": [d for d in m if not d["form"]],
                      "alt": [d for d in m if d["form"]]})
    # the series read with the carrier, by their best own end group; a ladder whose masses are
    # one charge's other carrier on such a series' end group is a form of it, unless its own
    # reading is a polymer's usual end group
    mains: dict[tuple, int] = {}
    for i, f in enumerate(found):
        if f["own"]:
            best = f["own"][0]
            mains.setdefault((best["pid"], best["end"].id), i)
    series = []
    for i, f in enumerate(found):
        best, form_of = (f["own"][0] if f["own"] else None), None
        if best is None or best["end"].rank > 0:
            for d in f["alt"]:
                j = mains.get((d["pid"], d["end"].id))
                if j is not None and j != i:
                    best, form_of = d, j
                    break
        lad = f["lad"]
        w = np.array([s.amount for s, _ in lad])
        m0 = float(np.sum(w * np.array([s.mass - k * u for s, k in lad])) / np.sum(w))
        entry = {"unit": PL.unit_label(unit), "unit_formula": uf.hill(), "unit_mass": u_mono,
                 "unit_mass_average": u, "carrier": lad[0][0].carrier,
                 "end_mass_mod_unit": m0 % u, "members": _rows(lad, best["n0"] if best else None),
                 "_form_of": form_of, "_index": i}
        if best:
            entry["end_group"] = _end_record(best["pid"], best["end"])
            entry["polymer"] = best["pid"] or None
            if best["form"]:
                entry["ion_form"] = best["form"]
                entry["ion_form_zh"] = best["form_zh"]
                entry["ion_form_shift"] = best["shift"]
            entry["mono_rms"] = best["mono_rms"]
            entry["alternatives"] = [
                {"end_group": d["end"].name_zh, "formula": d["end"].formula,
                 "polymer": d["pid"] or None} for d in f["own"] if d is not best][:5]
        series.append(entry)
    return series


def _copolymer(sps, units: tuple[str, str], pol_ids, extra, settings, min_members: int):
    f1, f2 = PL.unit_formula(units[0]), PL.unit_formula(units[1])
    u1, u2 = float(f1.avg_mass), float(f2.avg_mass)
    m1, m2 = float(f1.mono_mass), float(f2.mono_mass)
    tol_da, tol_ppm = float(settings.mass_tolerance_da), float(settings.mass_tolerance_ppm)
    mono_ppm = float(settings.mono_tolerance_ppm)
    cands = _candidates(pol_ids, extra, False)
    groups: dict[tuple, dict] = {}
    for s in sps:
        use_mono = s.mono is not None
        a1, a2 = (m1, m2) if use_mono else (u1, u2)
        tol = (max(0.01, mono_ppm * 1e-6 * s.mono) if use_mono
               else float(_tol(s.mass, tol_da, tol_ppm)))
        sols = []
        for pid, e in cands:
            e_mono, e_avg = PL.end_masses(e)
            for fid, shift, fname in _forms(s.carrier):
                m = (s.mono - e_mono if use_mono else s.mass - e_avg) - shift
                if m < -tol:
                    continue
                for b in range(0, int(max(m, 0.0) // a2) + 1):
                    rest = m - b * a2
                    a = int(round(rest / a1))
                    if a < 0 or abs(rest - a * a1) > tol or a + b < max(1, _min_n(e)):
                        continue
                    sols.append((fid != "", e.rank, abs(rest - a * a1), pid, e, fid, fname,
                                 shift, a, b))
        if not sols:
            continue
        sols.sort(key=lambda t: t[:3])
        best = sols[0]
        same = {(t[8], t[9]) for t in sols if (t[4].id, t[5]) == (best[4].id, best[5])}
        key = (best[3], best[4].id, best[5])
        g = groups.setdefault(key, {"pid": best[3], "end": best[4], "form": best[5],
                                    "form_zh": best[6], "shift": best[7], "rows": [],
                                    "ambiguous": [], "carrier": s.carrier})
        if len(same) > 1:
            g["ambiguous"].append({"species": [s.id], "mass": s.mass, "amount": s.amount,
                                   "compositions": [list(c) for c in sorted(same)[:6]]})
        else:
            g["rows"].append({"species": [s.id], "composition": [best[8], best[9]],
                              "n": best[8] + best[9], "mass": s.mass, "mass_mono": s.mono,
                              "amount": s.amount, "rt": s.rt})
    out = []
    for g in groups.values():
        if len(g["rows"]) < min_members:
            continue
        rows = sorted(g["rows"], key=lambda r: r["mass"])
        a = np.array([r["amount"] for r in rows])
        c = np.array([r["composition"] for r in rows], float)
        mean = (c * a[:, None]).sum(axis=0) / a.sum()
        wt1 = float(np.sum(a * c[:, 0] * u1) / np.sum(a * (c[:, 0] * u1 + c[:, 1] * u2)))
        entry = {"unit": f"{PL.unit_label(units[0])}+{PL.unit_label(units[1])}",
                 "units": [PL.unit_label(units[0]), PL.unit_label(units[1])],
                 "unit_formula": f"{f1.hill()}+{f2.hill()}", "unit_mass": [m1, m2],
                 "unit_mass_average": [u1, u2], "carrier": g["carrier"],
                 "end_group": _end_record(g["pid"], g["end"]), "polymer": g["pid"] or None,
                 "members": rows, "ambiguous": g["ambiguous"],
                 "mean_composition": [float(mean[0]), float(mean[1])],
                 "unit1_weight_fraction": wt1, "_form_of": None, "_index": len(out)}
        if g["form"]:
            entry["ion_form"] = g["form"]
            entry["ion_form_zh"] = g["form_zh"]
            entry["ion_form_shift"] = g["shift"]
        out.append(entry)
    return out


def _stats(rows: list[dict], with_n: bool) -> dict:
    a = np.array([r["amount"] for r in rows], float)
    m = np.array([r["mass"] for r in rows], float)
    tot = float(a.sum())
    if not tot > 0:
        return {}
    mn = float(np.sum(a * m) / tot)
    mw = float(np.sum(a * m * m) / np.sum(a * m))
    out = {"mn": mn, "mw": mw, "dispersity": mw / mn if mn > 0 else None,
           "mass_peak": float(m[int(np.argmax(a))])}
    if with_n:
        n = np.array([r["n"] for r in rows], float)
        out["dpn"] = float(np.sum(a * n) / tot)
        out["dpw"] = float(np.sum(a * n * m) / np.sum(a * m))
    return out


def _rt_slope(rows: list[dict]) -> float | None:
    """The retention time's slope over the chain length (min per unit; least squares)."""
    pts = [(r["n"] if r.get("n") is not None else r.get("k", 0), r["rt"]) for r in rows
           if r.get("rt") is not None and math.isfinite(r["rt"])]
    if len(pts) < 3:
        return None
    x, y = np.array(pts, float).T
    if np.ptp(x) == 0:
        return None
    return float(np.polyfit(x, y, 1)[0])


def _finish(entry: dict, total: float) -> None:
    rows = entry["members"]
    with_n = all(r.get("n") is not None for r in rows)
    entry.update(_stats(rows, with_n))
    entry["n_lengths"] = len(rows)
    entry["n_species"] = sum(len(r["species"]) for r in rows)
    if with_n:
        ns = [r["n"] for r in rows]
        entry["n_min"], entry["n_max"] = int(min(ns)), int(max(ns))
        entry["n_peak"] = int(max(rows, key=lambda r: r["amount"])["n"])
    if "composition" not in rows[0]:
        ks = sorted({r["n"] if with_n else r["k"] for r in rows})
        entry["gaps"] = (ks[-1] - ks[0] + 1) - len(ks)
    entry["rt_slope"] = _rt_slope(rows)
    entry["amount"] = float(sum(r["amount"] for r in rows))
    entry["share_pct"] = 100.0 * entry["amount"] / total if total > 0 else None


def _fold_forms(series: list[dict]) -> None:
    """Each series' ``with_forms``: its distribution and averages with the members of its form
    series counted in by chain length (their masses read as the carrier's form's)."""
    for s in series:
        if not s["forms"]:
            continue
        by_n: dict[int, dict] = {r["n"]: {"n": r["n"], "mass": r["mass"], "amount": r["amount"],
                                          "species": list(r["species"])} for r in s["members"]}
        for j in s["forms"]:
            f = series[j]
            for r in f["members"]:
                d = by_n.setdefault(r["n"], {"n": r["n"], "mass": r["mass"] - f["ion_form_shift"],
                                             "amount": 0.0, "species": []})
                d["amount"] += r["amount"]
                d["species"] = d["species"] + list(r["species"])
        rows = [by_n[n] for n in sorted(by_n)]
        s["with_forms"] = {"members": [{"n": d["n"], "amount": d["amount"],
                                        "species": d["species"]} for d in rows],
                           "amount": float(sum(d["amount"] for d in rows)),
                           **_stats(rows, True)}


def kmd_points(sps: list[_Sp], unit: str, series: list[dict]) -> dict:
    """The Kendrick mass defect of every species on ``unit``'s scale (KM = M x round(U) / U,
    KMD = round(KM) - KM; the monoisotopic mass where the species has one): a series' members
    share a KMD, one row of the plot. Points: [species id, mass, KMD, amount, series id]."""
    u = float(PL.unit_formula(unit).mono_mass)
    nominal = round(u)
    owner = {sid: s["id"] for s in series for r in s["members"] for sid in r["species"]}
    pts = []
    for s in sps:
        m = s.mono if s.mono is not None else s.mass
        km = m * nominal / u
        pts.append([s.id, m, float(round(km) - km), s.amount, owner.get(s.id)])
    return {"unit": PL.unit_label(unit), "points": pts}


def analyze(species, settings) -> dict | None:
    """The polymer series among ``species`` (Species or their dicts) by ``settings``
    (:class:`lcmsdeconv.core.method.PolymerSettings`): those of the polymer named or of the
    units given; else, with ``settings.scan``, those of the common units
    (:func:`lcmsdeconv.chem.polymer_library.scan_units`) up to :data:`SCAN_MAX_MASS`. None where
    nothing was asked and the scan found nothing."""
    all_sps = _inputs(species)
    pol = PL.polymer(settings.polymer)
    units = split_words(settings.units)
    extra = split_words(settings.end_groups)
    asked = pol is not None or bool(units)
    if not asked and not settings.scan:
        return None
    total = float(sum(s.amount for s in all_sps))
    series: list[dict] = []
    if asked:
        use = units or list(pol.units)
        want = [PL.unit_formula(x) for x in use]
        pol_ids = [pol.id] if pol else [p.id for p in PL.POLYMERS.values()
                                        if [PL.unit_formula(x) for x in p.units] == want]
        min_members = int(settings.min_members)
        if len(use) == 1:
            series = _single_unit(all_sps, use[0], pol_ids, extra, settings, min_members, False)
        else:
            series = _copolymer(all_sps, (use[0], use[1]), pol_ids, extra, settings, min_members)
        kmd_unit = use[0]
    else:
        min_members = int(settings.scan_min_members)
        left = [s for s in all_sps if s.mass <= SCAN_MAX_MASS]
        kmd_unit = None
        for unit in PL.scan_units():
            uf = PL.unit_formula(unit)
            pol_ids = [p.id for p in PL.POLYMERS.values()
                       if len(p.units) == 1 and PL.unit_formula(p.units[0]) == uf]
            got = _single_unit(left, unit, pol_ids, extra, settings, min_members, True)
            for s in got:
                s["_index"] = (unit, s["_index"])
                if s["_form_of"] is not None:
                    s["_form_of"] = (unit, s["_form_of"])
            if got:
                kmd_unit = kmd_unit or unit
                series.extend(got)
                used = {sid for s in got for r in s["members"] for sid in r["species"]}
                left = [s for s in left if s.id not in used]
        if not series:
            return None
    for s in series:
        _finish(s, total)
    # strongest first; the form links follow the new order
    series.sort(key=lambda s: -s["amount"])
    new_id = {s["_index"]: i for i, s in enumerate(series)}
    merge = bool(settings.merge_ion_forms)
    for i, s in enumerate(series):
        s["id"] = i
        s.pop("_index")
        j = s.pop("_form_of")
        s["form_of"] = new_id.get(j) if (j is not None and merge) else None
        s["forms"] = []
    for s in series:
        if s["form_of"] is not None:
            series[s["form_of"]]["forms"].append(s["id"])
    _fold_forms(series)
    for s in series:
        for r in s["members"]:
            if r.get("n") is not None:
                r.pop("k", None)
    return {"polymer": pol.id if pol else None, "polymer_zh": pol.name_zh if pol else None,
            "note_zh": (pol.note_zh or None) if pol else None,
            "units": units or (list(pol.units) if pol else list(PL.scan_units())),
            "scan": not asked, "series": series,
            "kmd": kmd_points(all_sps, kmd_unit, series) if kmd_unit else None,
            "settings": {"mass_tolerance_da": float(settings.mass_tolerance_da),
                         "mass_tolerance_ppm": float(settings.mass_tolerance_ppm),
                         "mono_tolerance_ppm": float(settings.mono_tolerance_ppm),
                         "min_members": min_members, "max_gap": int(settings.max_gap),
                         "merge_ion_forms": merge}}
