"""MS2 (and higher) scans: what the file states about each precursor, and which deconvolved
species its isolation window held.

This is the data layer of the MS2 work. Nothing here deconvolves or annotates fragments: what
it gives is, per scan, the precursor the file states (:func:`lcmsdeconv.io.mzml.precursor_record`)
and the species the instrument can have isolated at that retention time, so that a later stage
has somewhere to start. A scan is linked to a species when

* their polarities agree,
* the scan's isolation window overlaps the m/z span of one of the species' charge states (its
  isotope envelope, :func:`ion_span`, with the species' adduct forms counted as their own ions),
* and the species was eluting at the scan's retention time (its deconvolved trace reaches
  ``min_elution_fraction`` of its apex there, within ``rt_tolerance_min`` of where it does).

Several species can meet all three at once: a 2 m/z window on a 10-charge protein holds every
isobar and adduct form near it. The strongest is reported as the scan's species and the others
as its ``alternatives``, so that nothing downstream reads the link as an identification.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from ..chem.adducts import AdductState, carrier_mass
from ..core.model import Species, Spectrum

#: the standard deviation of a molecule's isotope envelope, in Da, as sigma = ENVELOPE_SIGMA *
#: sqrt(mass): averagine carries 0.0444 carbon per Da and 13C is 1.07% of carbon, so the number
#: of heavy isotopes has variance ~4.7e-4 * mass; the other heavy isotopes (2H, 15N, 18O, 34S)
#: widen it a little, which the three sigma of :func:`ion_span` cover
ENVELOPE_SIGMA = 0.0217

#: how far beyond three sigma of the envelope a charge state's ions are still looked for (m/z):
#: the instrument's window is stated at its centre and the peaks have width of their own
ION_SPAN_PAD_MZ = 0.1

#: how many other species a scan's link lists
MAX_ALTERNATIVES = 3


def ion_span(mass_average: float, mass_mono: float | None, z: int, polarity: int,
             adduct_mass: float = 0.0) -> tuple[float, float]:
    """The m/z span the ions of a species of this mass and charge state occupy: its isotope
    envelope, three sigma wide on each side of the average mass (:data:`ENVELOPE_SIGMA`) and
    extended down to the monoisotopic mass where that is known and lower, plus
    :data:`ION_SPAN_PAD_MZ`.

    ``adduct_mass`` is the mass an adduct form carries over the neutral species (the average-mass
    shift, since the span is built round the average mass).
    """
    carrier = carrier_mass(polarity)
    spread = 3.0 * ENVELOPE_SIGMA * math.sqrt(max(mass_average, 1.0))
    lo_mass, hi_mass = mass_average - spread, mass_average + spread
    if mass_mono is not None and mass_mono < lo_mass:
        lo_mass = mass_mono
    lo = (lo_mass + adduct_mass + z * carrier) / z - ION_SPAN_PAD_MZ
    hi = (hi_mass + adduct_mass + z * carrier) / z + ION_SPAN_PAD_MZ
    return (lo, hi)


def scan_window(scan: Spectrum, half_width_mz: float) -> tuple[float, float] | None:
    """The m/z the scan's precursor was isolated from: the window the file states, else the
    selected ion's m/z with ``half_width_mz`` on each side; None where the scan states no
    precursor at all (a Waters MSE high-energy scan)."""
    rec = scan.meta.get("precursor")
    if not rec:
        return None
    window = rec.get("isolation")
    if window and window[1] > window[0]:
        return (float(window[0]), float(window[1]))
    mz = rec.get("mz")
    if mz is None:
        return None
    # a window stated with no offsets (target only) is as wide as one that is not stated at all
    return (float(mz) - half_width_mz, float(mz) + half_width_mz)


def _elution(species: Species, rt: float, rt_tolerance_min: float) -> tuple[float, float]:
    """The species' deconvolved signal at ``rt`` and its share of its apex; (0, 0) outside the
    span its trace covers, widened by ``rt_tolerance_min``."""
    t, y = species.time, species.intensity
    if t.size == 0 or y.size == 0:
        return (0.0, 0.0)
    if rt < t[0] - rt_tolerance_min or rt > t[-1] + rt_tolerance_min:
        return (0.0, 0.0)
    apex = float(np.max(y))
    if apex <= 0:
        return (0.0, 0.0)
    signal = float(np.interp(rt, t, y))
    return (signal, signal / apex)


def _adduct_shifts(species: Species) -> dict[str, float]:
    """Each form of the species that carries signal, with the average mass its adducts add
    ("base": 0); a label whose adducts cannot be read is left out."""
    out = {"base": 0.0}
    for label, trace in species.adduct_intensity.items():
        if label in out:
            continue
        if trace is None or not np.any(np.asarray(trace) > 0):
            continue
        try:
            out[label] = AdductState.from_label(label).avg_mass
        except KeyError:  # an adduct no library of this run holds
            continue
    return out


def _candidates(scan: Spectrum, window: tuple[float, float], species: list[Species],
                rt_tolerance_min: float, min_elution_fraction: float) -> list[dict]:
    """Every (species, charge state, form) whose ions the window held while the species was
    eluting, strongest first."""
    out: list[dict] = []
    for sp in species:
        if sp.polarity != scan.polarity:
            continue
        signal, fraction = _elution(sp, scan.rt, rt_tolerance_min)
        if fraction < min_elution_fraction:
            continue
        average = sp.mass_average if sp.mass_average is not None else sp.mass
        shifts = _adduct_shifts(sp)
        best: dict | None = None
        for z in sorted(sp.charges):
            for label, shift in shifts.items():
                lo, hi = ion_span(average, sp.mass_mono, int(z), sp.polarity, shift)
                if window[0] > hi or window[1] < lo:
                    continue
                centre = (lo + hi) / 2
                delta = abs((window[0] + window[1]) / 2 - centre)
                if best is None or delta < best["delta_mz"]:
                    best = {"species": sp.id, "charge": int(z), "form": label,
                            "mass": float(sp.mass), "delta_mz": float(delta),
                            "signal": signal, "elution_fraction": float(fraction)}
        if best is not None:
            out.append(best)
    out.sort(key=lambda c: (-c["signal"], c["delta_mz"]))
    return out


def link_scans(scans: list[Spectrum], species: list[Species], *,
               isolation_half_width_mz: float = 1.0, rt_tolerance_min: float = 0.1,
               min_elution_fraction: float = 0.05) -> list[dict]:
    """One record per scan: what the file states about its precursor and the species its
    isolation window held while they eluted (the strongest as ``species``, the others as
    ``alternatives``).

    ``how`` says what the link rests on: "isolation window" where the file stated one,
    "precursor m/z" where the window was taken from the selected ion's m/z and
    ``isolation_half_width_mz``, "no precursor stated" where the scan names none (then nothing is
    linked), and "no species isolated" where the window held no eluting species.
    """
    out: list[dict] = []
    for scan in scans:
        rec = scan.meta.get("precursor") or {}
        window = scan_window(scan, isolation_half_width_mz)
        row: dict[str, Any] = {
            "scan": scan.scan_id,
            "rt": float(scan.rt),
            "ms_level": int(scan.ms_level),
            "polarity": int(scan.polarity),
            "precursor_mz": rec.get("mz"),
            "precursor_charge": rec.get("charge"),
            "isolation": list(window) if window else None,
            "activation": rec.get("activation", "unknown"),
            "energy": rec.get("energy"),
            "energy_percent": bool(rec.get("energy_percent")),
            "precursor_scan": rec.get("scan_id"),
            "n_peaks": int(scan.mz.size),
            "tic": scan.tic,
            "species": None,
            "how": "no precursor stated",
        }
        if "function" in scan.meta:
            row["function"] = int(scan.meta["function"])
        if window is not None:
            isolation = rec.get("isolation")
            stated = bool(isolation and isolation[1] > isolation[0])
            cands = _candidates(scan, window, species, rt_tolerance_min, min_elution_fraction)
            row["how"] = ("isolation window" if stated else "precursor m/z") if cands \
                else "no species isolated"
            if cands:
                first = cands[0]
                row |= {"species": first["species"], "species_charge": first["charge"],
                        "species_mass": first["mass"], "form": first["form"],
                        "delta_mz": first["delta_mz"],
                        "elution_fraction": first["elution_fraction"]}
                others = cands[1:1 + MAX_ALTERNATIVES]
                if others:
                    row["alternatives"] = [
                        {"species": c["species"], "charge": c["charge"], "form": c["form"],
                         "delta_mz": c["delta_mz"]} for c in others]
                    row["n_alternatives"] = len(cands) - 1
        out.append(row)
    return out


def _counts(values) -> dict[str, int]:
    """Values counted, most first (keys as strings, for JSON)."""
    out: dict[str, int] = {}
    for v in values:
        key = str(v)
        out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))


def _per_species(links: list[dict], max_scans_listed: int) -> list[dict]:
    """The linked scans grouped by species, the species with the most scans first; each lists at
    most ``max_scans_listed`` of its scans, the strongest first, while counting all of them."""
    groups: dict[int, list[dict]] = {}
    for row in links:
        if row["species"] is not None:
            groups.setdefault(int(row["species"]), []).append(row)
    out = []
    for sid, rows in groups.items():
        rows = sorted(rows, key=lambda r: -r["tic"])
        out.append({
            "species": sid,
            "n_scans": len(rows),
            "charges": _counts(r["species_charge"] for r in rows),
            "levels": _counts(r["ms_level"] for r in rows),
            "activations": _counts(r["activation"] for r in rows),
            "rt_range": [min(r["rt"] for r in rows), max(r["rt"] for r in rows)],
            "scans": [_scan_row(r) for r in rows[:max_scans_listed]],
        })
    out.sort(key=lambda g: (-g["n_scans"], g["species"]))
    return out


def _scan_row(row: dict) -> dict:
    """A scan as a species' list and the unlinked list hold it (the keys that say which scan it
    is and what was isolated)."""
    keep = ("scan", "rt", "ms_level", "precursor_mz", "precursor_charge", "isolation",
            "activation", "energy", "energy_percent", "precursor_scan", "n_peaks", "tic",
            "species_charge", "form", "delta_mz", "elution_fraction", "alternatives",
            "n_alternatives", "how", "function")
    return {k: row[k] for k in keep if k in row}


def record(scans: list[Spectrum], species: list[Species], *,
           isolation_half_width_mz: float = 1.0, rt_tolerance_min: float = 0.1,
           min_elution_fraction: float = 0.05, max_scans_listed: int = 20) -> dict:
    """The run's MS2 record for results.json: how many scans of each level and activation the
    file holds, how many were linked to a species, the linked scans grouped by species, and the
    strongest scans that were not linked.

    The counts cover every scan; the lists are capped at ``max_scans_listed`` entries each (per
    species, and for the unlinked), the strongest first.
    """
    links = link_scans(scans, species, isolation_half_width_mz=isolation_half_width_mz,
                       rt_tolerance_min=rt_tolerance_min,
                       min_elution_fraction=min_elution_fraction)
    linked = [r for r in links if r["species"] is not None]
    no_precursor = [r for r in links if r["how"] == "no precursor stated"]
    unlinked = [r for r in links if r["species"] is None and r["how"] != "no precursor stated"]
    widths = [r["isolation"][1] - r["isolation"][0] for r in links if r["isolation"]]
    out: dict[str, Any] = {
        "n_scans": len(links),
        "levels": _counts(r["ms_level"] for r in links),
        "activations": _counts(r["activation"] for r in links),
        "polarities": _counts(r["polarity"] for r in links),
        "n_linked": len(linked),
        "n_unlinked": len(unlinked),
        "n_without_precursor": len(no_precursor),
        "n_species_with_scans": len({r["species"] for r in linked}),
        "isolation_width_mz": float(np.median(widths)) if widths else None,
        "species": _per_species(links, max_scans_listed),
        "unlinked_strongest": [_scan_row(r) for r in
                               sorted(unlinked, key=lambda r: -r["tic"])[:max_scans_listed]],
    }
    out["notes_zh"] = _notes_zh(out)
    return out


def _notes_zh(rec: dict) -> list[str]:
    """What the record says, in Chinese, for the run's summary and the report."""
    notes = [f"文件中有 {rec['n_scans']} 张二级及以上谱图"
             f"（{'、'.join(f'MS{k} {v} 张' for k, v in rec['levels'].items())}），"
             f"其中 {rec['n_linked']} 张关联到 {rec['n_species_with_scans']} 个组分。"]
    acts = "、".join(f"{k} {v} 张" for k, v in rec["activations"].items())
    if acts:
        notes.append(f"碎裂方式：{acts}。")
    if rec["n_unlinked"]:
        notes.append(f"{rec['n_unlinked']} 张谱图的隔离窗内没有正在洗脱的已报告组分"
                     "（前体太弱、未被报告，或洗脱时间不符），最强的列在 unlinked_strongest。")
    if rec["n_without_precursor"]:
        notes.append(f"{rec['n_without_precursor']} 张谱图没有给出前体信息"
                     "（如 Waters MSE 的高能通道），本版不按共洗脱关联它们。")
    notes.append("关联只说明该组分的离子落在隔离窗内且当时在洗脱，不是碎片层面的确证；"
                 "一个隔离窗可能同时含多个组分，其余的列在每张谱图的 alternatives 中。")
    return notes
