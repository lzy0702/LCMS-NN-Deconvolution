"""mzML writer (psims) used by the synthetic generator and result export."""

from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np

from ..core.model import Run

# the PSI-MS chromatogram type written for each kind (others are written as total ion current)
_CHROMATOGRAM_TYPES = {
    "uv": "electromagnetic radiation chromatogram",
    "bpc": "basepeak chromatogram",
    "eic": "selected ion current chromatogram",
    "pressure": "pressure chromatogram",
    "flow": "flow rate chromatogram",
    "temperature": "temperature chromatogram",
}


def _precursor(rec: dict | None, written: set[str]) -> dict | None:
    """One scan's precursor as psims takes it, from the record the reader gives
    (:func:`lcmsdeconv.io.mzml.precursor_record`); None where the scan has none.

    The isolation window is written as a target with equal offsets on each side, so a window read
    as [low, high] is written round its middle. ``spectrum_reference`` is written only for a
    precursor scan already in the file (``written``), since mzML's reference must resolve.
    """
    if not rec:
        return None
    from .mzml import activation_terms

    out: dict = {"activation": list(activation_terms(rec.get("activation")))}
    if rec.get("energy") is not None:
        term = ("percent collision energy" if rec.get("energy_percent")
                else "collision energy")
        out["activation"].append({term: float(rec["energy"])})
    for key, value in (("mz", rec.get("mz")), ("intensity", rec.get("intensity")),
                       ("charge", rec.get("charge"))):
        if value is not None:
            out[key] = value
    window = rec.get("isolation")
    if window:
        half = (float(window[1]) - float(window[0])) / 2
        out["isolation_window"] = [half, (float(window[0]) + float(window[1])) / 2, half]
    ref = rec.get("scan_id")
    if ref in written:
        out["spectrum_reference"] = ref
    return out


def write_mzml(run: Run, path: str | Path, include_chromatograms: bool = True) -> Path:
    """Write ``run`` as mzML with psims, its vocabularies (PSI-MS, UO) the copies saved with
    the package (:func:`lcmsdeconv.io.vocabularies.make_mzml_writer`), whose versions the file's
    ``<cvList>`` names: psims would otherwise fetch both from purl.obolibrary.org. A file that
    could not be written whole is removed."""
    path = Path(path)
    fh = open(path, "wb")
    try:
        _write(run, fh, include_chromatograms)
    except BaseException:
        fh.close()
        path.unlink(missing_ok=True)
        raise
    return path


def _write(run: Run, fh, include_chromatograms: bool) -> None:
    from .vocabularies import make_mzml_writer

    higher = any(s.ms_level > 1 for s in run.spectra)
    contents = ["MS1 spectrum"] + (["MSn spectrum"] if higher else [])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with make_mzml_writer(fh, close=True) as out:
            out.controlled_vocabularies()
            out.file_description(file_contents=contents)
            out.software_list([{"id": "lcmsdeconv", "params": ["lcmsdeconv"]}])
            with out.run(id=run.name or "run"):
                n = len(run.spectra)
                written: set[str] = set()
                with out.spectrum_list(count=n):
                    for s in run.spectra:
                        # a scan the file read gave no polarity is written without one
                        pol = (None if not s.polarity_tagged
                               else "positive scan" if s.polarity >= 0 else "negative scan")
                        centroided = s.is_profile is False
                        kind = "MSn spectrum" if s.ms_level > 1 else "MS1 spectrum"
                        params = [kind, {"ms level": s.ms_level}]
                        if pol is not None:
                            params.append(pol)
                        params.append("centroid spectrum" if centroided else "profile spectrum")
                        scan_no = s.index + 1 if s.index >= 0 else 1
                        scan_id = f"scan={scan_no}"
                        out.write_spectrum(
                            s.mz.astype(np.float64),
                            s.intensity.astype(np.float32),
                            id=scan_id,
                            polarity=pol,
                            centroided=centroided,
                            scan_start_time=s.rt,
                            params=params,
                            precursor_information=_precursor(s.meta.get("precursor"), written),
                        )
                        written.add(scan_id)
                chroms = list(run.chromatograms.values()) if include_chromatograms else []
                if chroms:
                    with out.chromatogram_list(count=len(chroms)):
                        for c in chroms:
                            ctype = _CHROMATOGRAM_TYPES.get(c.kind, "total ion current chromatogram")
                            out.write_chromatogram(
                                c.time.astype(np.float64),
                                c.intensity.astype(np.float32),
                                id=c.name,
                                chromatogram_type=ctype,
                                time_unit="minute",
                            )
