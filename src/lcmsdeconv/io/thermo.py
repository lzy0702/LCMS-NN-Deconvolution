"""Read Thermo Fisher ``.raw`` files directly, through the open-source ``opentfraw`` parser.

``opentfraw`` (Apache-2.0, pure Rust with Python bindings) reads raw-file format versions 8 to
66 without Thermo's .NET libraries, so this works on Linux and macOS as well as Windows. It is an
optional dependency: ``pip install lcmsdeconv[thermo]``. Profile scans are read as profile data;
centroid-only scans as centroids.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from ..core.model import Run, Spectrum


def filter_polarity(filter_string) -> int | None:
    """The polarity a Thermo scan filter states: its standalone "+" or "-" (``FTMS - p NSI Full
    ms [...]``, ``ITMS + c ESI ...``, ``+ c APCI ...``), looked for before its first bracket (a
    mass range such as ``[500.00 - 600.00]`` holds a minus of its own); None when it has none."""
    for token in str(filter_string or "").split():
        if token.startswith("["):
            break
        if token in ("+", "-"):
            return 1 if token == "+" else -1
    return None


def word_polarity(value) -> int | None:
    """+1 or -1 for a polarity written as a word or sign ("positive", "Negative", "+", "-",
    "pos", "neg"), or as a signed number; None for anything else (empty, "any", 0)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return 1 if value > 0 else -1 if value < 0 else None
    if isinstance(value, str):
        v = value.strip().lower()
        if v == "+" or v.startswith("pos"):
            return 1
        if v == "-" or v.startswith("neg"):
            return -1
    return None


def _polarity_tag(meta: dict) -> int | None:
    """The polarity of a scan's metadata (opentfraw's ``polarity``), else of its filter string;
    None when neither states one."""
    tag = word_polarity(meta.get("polarity"))
    return tag if tag is not None else filter_polarity(meta.get("filter_string"))


def _polarity(meta: dict) -> int:
    """A scan's polarity: its tag, +1 where it has none (``Spectrum.polarity_tagged`` says so)."""
    tag = _polarity_tag(meta)
    return 1 if tag is None else tag


def read_thermo_raw(path: str | Path, ms_level: int = 1, prefer_profile: bool = True) -> Run:
    """Read the MS1 scans of a Thermo ``.raw`` file into a :class:`Run`."""
    try:
        import opentfraw
    except ImportError as exc:  # pragma: no cover - exercised only without the extra
        raise ImportError("Reading Thermo .raw files needs the 'opentfraw' package: "
                          "pip install lcmsdeconv[thermo] (or convert to mzML with msconvert)") from exc

    path = Path(path)
    raw = opentfraw.RawFile(str(path))
    spectra: list[Spectrum] = []
    for scan in range(raw.first_scan, raw.last_scan + 1):
        meta = raw.scan(scan)
        if int(meta.get("ms_level", 1) or 1) != ms_level:
            continue
        profile = prefer_profile and str(meta.get("scan_mode", "")).lower() == "profile"
        mz, inten = raw.profile(scan) if profile else raw.peaks(scan)
        mz = np.asarray(mz, dtype=np.float64)
        inten = np.asarray(inten, dtype=np.float32)  # as the file holds it, and as mzML is read
        order = np.argsort(mz)
        tag = _polarity_tag(meta)
        spectra.append(Spectrum(
            mz=mz[order], intensity=inten[order],
            rt=float(meta.get("retention_time", 0.0)), polarity=1 if tag is None else tag,
            ms_level=ms_level, scan_id=f"scan={scan}", index=len(spectra), is_profile=profile,
            meta={"filter": meta.get("filter_string", ""),
                  "low_mz": meta.get("low_mz"), "high_mz": meta.get("high_mz")},
            polarity_tagged=tag is not None,
        ))
    info = {"instrument": getattr(raw, "instrument_model", ""), "format": "thermo-raw"}
    return Run(spectra, {}, name=path.stem, source=str(path), meta=info)
