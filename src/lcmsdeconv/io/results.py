"""Persist processing results (JSON summary, HDF5 frame detail, CSV tables).

:func:`write_outputs` writes what ``lcmsdeconv process`` writes for a processed run.
"""

from __future__ import annotations

import hashlib
import json
import os
import unicodedata
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

import numpy as np


def _json_default(o: Any):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if is_dataclass(o) and not isinstance(o, type):
        return asdict(o)
    raise TypeError(f"Not JSON serializable: {type(o)}")


def save_json(obj: Any, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=_json_default), encoding="utf-8")
    return path


def results_sha256(result) -> str:
    """The SHA-256 of the ``results.json`` :func:`write_outputs` writes for ``result``: of the
    bytes :func:`save_json` writes for its summary (its text with the platform's line ends, in
    UTF-8)."""
    text = json.dumps(result.summary(), indent=2, default=_json_default)
    return hashlib.sha256(text.replace("\n", os.linesep).encode("utf-8")).hexdigest()


def load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_frames_h5(frame_results, path: str | Path) -> Path:
    import h5py

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(path, "w") as h:
        for i, fr in enumerate(frame_results):
            g = h.create_group(f"frame_{i:06d}")
            g.attrs["rt"] = fr.rt
            g.attrs["polarity"] = fr.polarity
            g.attrs["noise_sigma"] = fr.noise_sigma
            g.attrs["residual_fraction"] = fr.residual_fraction
            if fr.components:
                g.create_dataset("mass", data=np.array([c.mass for c in fr.components]))
                g.create_dataset("intensity", data=np.array([c.intensity for c in fr.components]))
    return path


# ------------------------------------------------------------------ what `process` writes
def write_outputs(result, outdir: str | Path, report: bool = True,
                  plots: bool | None = None, provenance: bool | None = None,
                  aliases=None) -> list[Path]:
    """Write a processed run's outputs into ``outdir`` as ``lcmsdeconv process`` does:
    ``results.json`` (:meth:`~lcmsdeconv.process.ProcessResult.summary`), ``species.csv`` (where
    there are impurity rows), a ``peaks_<name>.csv`` per peak table (:func:`csv_names`) and, with
    ``report``, ``report.html`` (with plots unless ``plots`` is False; default: the method's
    ``report.plots``); then, with ``provenance``, ``provenance.json`` (which names the
    results.json written here by its SHA-256), ``provenance.html`` and the evidence figures under
    ``evidence/`` (:func:`lcmsdeconv.provenance.write_provenance`; default: where the result
    holds provenance, ``process_run(..., provenance=True)``). ``aliases``
    (:class:`lcmsdeconv.aliases.Aliases`) are applied to the provenance's texts that do not come
    with the run and the method (the network's file name), as for a run and a method aliased
    already; nothing else is changed by them. Returns the files written, in that order."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    written = [save_json(result.summary(), outdir / "results.json")]
    written += write_csvs(result, outdir)
    if report:
        from ..report.html import build_report

        if plots is None:
            plots = result.method.report.plots
        written.append(build_report(result, outdir / "report.html", plots=plots))
    if provenance is None:
        provenance = getattr(result, "provenance", None) is not None
    if provenance:
        from ..provenance import write_provenance

        sha = hashlib.sha256(written[0].read_bytes()).hexdigest()
        written += write_provenance(result, outdir, aliases=aliases, results_sha256=sha)
    return written


#: species.csv columns added in 0.1.3, written after the 0.1.2 columns (id ... flags):
#: both masses (monoisotopic and average), then both amounts and the forms counted in each
#: (adduct forms), then ``amount_basis``, the basis of the primary ``percent`` ("base form" or
#: "all forms"), and last, where the run split a species from an adduct form,
#: :data:`SPECIES_CSV_ISOBARIC`
SPECIES_CSV_ADDED = ("mass_type", "mass_average", "mass_mono", "mass_mono_reason", "delta_type",
                     "area_merged", "percent_base", "percent_merged", "n_adduct_forms",
                     "n_forms_kept_out")


#: species.csv's columns after ``amount_basis``: the charge states the fit gave an amount that
#: are not the species' own (``charges`` lists the confirmed ones), their share of the fitted
#: amount, and how the listing was decided (the isotope-peak test with its reference state, or
#: why it was not made)
SPECIES_CSV_CHARGES = ("charges_unconfirmed", "unconfirmed_charge_share", "charge_check")


def isobaric_with_text(v) -> str:
    """A row's ``isobaric_with`` as species.csv writes it: "+TPAO form of species 3" (empty
    where the species was not split from a form)."""
    if not isinstance(v, dict):
        return ""
    return f"{v.get('adduct_form')} form of species {v.get('species')}"


#: species.csv's columns after ``isobaric_with``, where the run split a species: the amount of
#: the form a species was split from, before and after the split (empty for the other rows)
ISOBARIC_AMOUNT_COLUMNS = {"isobaric_form_amount_before": "form_amount_before",
                           "isobaric_form_amount_after": "form_amount_after"}

#: species.csv's last columns, where the run split a species from an adduct form (the isobaric
#: split)
SPECIES_CSV_ISOBARIC = ("isobaric_with", *ISOBARIC_AMOUNT_COLUMNS)


def isobaric_amounts(v) -> dict:
    """A row's ``isobaric_with`` amounts as species.csv's :data:`ISOBARIC_AMOUNT_COLUMNS`."""
    return {col: (v.get(key) if isinstance(v, dict) else None)
            for col, key in ISOBARIC_AMOUNT_COLUMNS.items()}


#: adduct_forms.csv's columns (:func:`write_adduct_forms_csv`)
ADDUCT_FORMS_CSV = ("parent_id", "parent_mass", "form_id", "adduct", "mass", "mass_mono", "rt",
                    "how", "amount", "amount_base", "share_of_parent", "percent_merged",
                    "kept_out", "read_off", "flags")


def write_csvs(result, outdir: str | Path) -> list[Path]:
    """species.csv (where there are impurity rows), adduct_forms.csv (where the run identified
    adduct forms) and a peaks_<name>.csv per peak table; returns the files written."""
    import pandas as pd

    from ..quant.purity import BASIS_BASE, BASIS_MERGED

    outdir = Path(outdir)
    written = []
    if result.impurities:
        basis = BASIS_MERGED if getattr(result, "adduct_forms_merged", False) else BASIS_BASE
        rows = []
        for r in result.impurities:
            # the 0.1.2 columns in their places (id ... flags), then the ones 0.1.3 added
            rows.append({k: v for k, v in r.items() if k not in ("adducts", "flags")
                         and k not in SPECIES_CSV_ADDED and k not in SPECIES_CSV_ISOBARIC
                         and k not in SPECIES_CSV_CHARGES}
                        | {"adducts": "; ".join(f"{k} {v*100:.2f}%" for k, v in r["adducts"].items()),
                           "flags": "; ".join(r["flags"])}
                        | {k: r[k] for k in SPECIES_CSV_ADDED if k in r}
                        | ({"amount_basis": basis} if "percent_base" in r else {})
                        | {k: r[k] for k in SPECIES_CSV_CHARGES if k in r}
                        | (({"isobaric_with": isobaric_with_text(r["isobaric_with"])}
                            | isobaric_amounts(r["isobaric_with"]))
                           if "isobaric_with" in r else {}))
        pd.DataFrame(rows).to_csv(outdir / "species.csv", index=False)
        written.append(outdir / "species.csv")
    forms = write_adduct_forms_csv(result, outdir)
    if forms is not None:
        written.append(forms)
    for name, safe in csv_names(list(result.peak_tables)).items():
        path = outdir / f"peaks_{safe}.csv"
        result.peak_tables[name].to_dataframe().to_csv(path, index=False)
        written.append(path)
    return written


def write_adduct_forms_csv(result, outdir: str | Path) -> Path | None:
    """adduct_forms.csv: one row per adduct form the run identified
    (``result.adduct_forms``): its parent (id, mass), its own id (empty for a fitted column), the
    adduct state, its masses and apex, how it was identified (fitted, folded, marked), its
    amounts, its share of its parent's all forms, the points it adds to its parent's merged
    percent, why the merged amount leaves it out ("contested: ...", "ambiguous: ...") and whether
    it was read one isotope off. None (nothing written) where the run identified none."""
    import pandas as pd

    forms = getattr(result, "adduct_forms", None) or []
    if not forms:
        return None
    rows = [{"parent_id": f.get("parent"), "parent_mass": f.get("parent_mass"),
             "form_id": f.get("id"), "adduct": f.get("adduct"), "mass": f.get("mass"),
             "mass_mono": f.get("mass_mono"), "rt": f.get("rt_apex"), "how": f.get("how"),
             "amount": f.get("amount"), "amount_base": f.get("amount_base"),
             "share_of_parent": f.get("share_of_parent"),
             "percent_merged": f.get("percent_merged"), "kept_out": f.get("kept_out") or "",
             "read_off": (f"one isotope off ({f['read_off']})" if f.get("read_off") else ""),
             "flags": "; ".join(f.get("flags") or ())} for f in forms]
    path = Path(outdir) / "adduct_forms.csv"
    df = pd.DataFrame(rows, columns=list(ADDUCT_FORMS_CSV))
    df["form_id"] = df["form_id"].astype("Int64")
    df.to_csv(path, index=False)
    return path


#: the longest name part of a peak table's CSV, in UTF-8 bytes (a file name may hold 255)
CSV_PART_BYTES = 100


def csv_names(names: list[str]) -> dict[str, str]:
    """The file name part of each peak table's CSV (``peaks_<part>.csv``): the table's name in
    Unicode's composed form (NFC) with any character but letters, digits, '-', '_' and '.' made
    '_', a name longer than CSV_PART_BYTES cut short and ended with 8 hex digits of its hash.
    Where two names come out the same, also apart from case (one file on Windows and macOS), the
    first keeps it and the others get '_2', '_3', ... added, so no table overwrites another."""
    def key(part: str) -> str:
        return unicodedata.normalize("NFC", part.casefold())

    safe = {n: _csv_part(n) for n in names}
    taken = {key(s) for s in safe.values()}
    out: dict[str, str] = {}
    used: set[str] = set()
    for n in names:
        part = safe[n]
        if key(part) in used:
            k = 2
            while key(f"{part}_{k}") in taken:
                k += 1
            part = f"{part}_{k}"
            taken.add(key(part))
        used.add(key(part))
        out[n] = part
    return out


def _csv_part(name: str) -> str:
    part = "".join(c if c.isalnum() or c in "-_." else "_"
                   for c in unicodedata.normalize("NFC", name))
    data = part.encode("utf-8")
    if len(data) <= CSV_PART_BYTES:
        return part
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]
    return data[:CSV_PART_BYTES - 9].decode("utf-8", "ignore") + "_" + digest
