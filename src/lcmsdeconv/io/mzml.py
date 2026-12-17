"""Streaming mzML and mzMLb reader built on pyteomics."""

from __future__ import annotations

import re
import warnings
from collections import Counter
from pathlib import Path

import numpy as np

from ..core.model import Chromatogram, Run, Spectrum
from .thermo import filter_polarity, word_polarity

# a Waters native ID: "function=N process=P scan=S"
_WATERS_FUNCTION = re.compile(r"(?:^|\s)function=(\d+)(?=\s|$)")

#: a Waters function not read is the lockspray when its scans span at most this many m/z (their
#: declared scan window, else their data): the RDa scans 10 m/z round the lock mass, an MS function
#: hundreds or thousands
LOCKSPRAY_MAX_SPAN = 100.0

# the chromatogram types of the PSI-MS CV (MS:1000626 and its children) and the kind each is read
# as: the LC's own sensors, which are not detector traces, then optical detectors (uv), then ion
# currents
_CHROMATOGRAM_TYPES = {
    "pressure chromatogram": "pressure",
    "flow rate chromatogram": "flow",
    "temperature chromatogram": "temperature",
    "electromagnetic radiation chromatogram": "uv",
    "absorption chromatogram": "uv",
    "emission chromatogram": "uv",
    "total ion current chromatogram": "tic",
    "basepeak chromatogram": "bpc",
    "selected ion current chromatogram": "eic",
    "selected ion monitoring chromatogram": "eic",
    "selected reaction monitoring chromatogram": "eic",
    "consecutive reaction monitoring chromatogram": "eic",
    "precursor ion current chromatogram": "eic",
    "ion current chromatogram": "tic",
}
#: the activation terms of the PSI-MS CV and the short name each is read as
#: (:func:`precursor_record`); a scan whose activation holds several of them is named after all
#: of them ("ETD+HCD" is read as EThcD, "ETD+CID" as ETciD)
_ACTIVATION_TERMS = {
    "collision-induced dissociation": "CID",
    "low-energy collision-induced dissociation": "CID",
    "trap-type collision-induced dissociation": "CID",
    "in-source collision-induced dissociation": "ISCID",
    "beam-type collision-induced dissociation": "HCD",
    "higher energy beam-type collision-induced dissociation": "HCD",
    "electron transfer dissociation": "ETD",
    "negative electron transfer dissociation": "NETD",
    "electron capture dissociation": "ECD",
    "electron-transfer/higher-energy collision dissociation": "EThcD",
    "photodissociation": "PD",
    "ultraviolet photodissociation": "UVPD",
    "infrared multiphoton dissociation": "IRMPD",
    "blackbody infrared radiative dissociation": "BIRD",
    "pulsed q dissociation": "PQD",
    "surface-induced dissociation": "SID",
}
#: activations that together have a name of their own
_ACTIVATION_PAIRS = {("ETD", "HCD"): "EThcD", ("CID", "ETD"): "ETciD"}
#: the activation energy terms read, in the order they are read (the first the scan states)
_ENERGY_TERMS = ("collision energy", "percent collision energy", "activation energy",
                 "supplemental collision energy",
                 "supplemental collision energy in percent of the collision energy")
#: the energy terms whose value is a percentage (normalized collision energy), not eV
_ENERGY_PERCENT = frozenset({
    "percent collision energy", "supplemental collision energy in percent of the collision energy",
})

_SENSOR_KINDS = ("pressure", "flow", "temperature")
_SENSOR_NAMES = (
    ("pressure", re.compile(r"\bpressure\b")),
    ("flow", re.compile(r"\bflow\b")),
    ("temperature", re.compile(r"\btemp(?:erature)?\b")),
)
# a time array's unit (its UO accession) per minute
_PER_MINUTE = {"UO:0000028": 60000.0, "UO:0000010": 60.0, "UO:0000031": 1.0, "UO:0000032": 1 / 60}
# a sensor chromatogram's value array where it has no intensity array (PSI-MS), and the unit its
# values are in where the array names none (the term's has_units)
_SENSOR_ARRAYS = {"flow rate array": "UO:0000271", "pressure array": None,
                  "temperature array": None}
# the units a chromatogram's values are written in, by UO accession (others: "counts", as before)
_VALUE_UNITS = {"UO:0000271": "uL/min"}

# what the XML of an mzMLb file is checked for before it is parsed
_DTD_MARKUP = re.compile(rb"<!(?:DOCTYPE|ENTITY)", re.IGNORECASE)
_XML_ENCODING = re.compile(rb"""\bencoding\s*=\s*["']([^"']*)["']""")
_ASCII_ENCODINGS = frozenset(
    {"utf-8", "utf8", "us-ascii", "ascii", "iso-8859-1", "iso_8859-1", "latin-1", "latin1"})


class UnsafeXMLError(ValueError):
    """An mzMLb file's XML declares a DOCTYPE or an ENTITY, or hides its markup from the check."""


def _first_scan(sc: dict) -> dict:
    """The first scan element of a spectrum's scan list ({} where it has none)."""
    try:
        first = sc["scanList"]["scan"][0]
    except (KeyError, IndexError, TypeError):
        return {}
    return first if isinstance(first, dict) else {}


def _polarity_tag(sc: dict) -> int | None:
    """The polarity a spectrum's record states, None where it states none: the PSI-MS terms
    "positive scan" / "negative scan" on the spectrum (a referenceable parameter group it names
    included) or else on its scan element; else a "scan polarity" or (obsolete) "polarity"
    parameter valued positive, negative, + or -; else the sign of a Thermo filter string."""
    scan = _first_scan(sc)
    for record in (sc, scan):
        if "positive scan" in record:
            return 1
        if "negative scan" in record:
            return -1
    for record in (sc, scan):
        for key in ("scan polarity", "polarity"):
            tag = word_polarity(record.get(key))
            if tag is not None:
                return tag
    return filter_polarity(scan.get("filter string") or sc.get("filter string"))


def _polarity(scan: dict) -> int:
    """A spectrum's polarity: its tag, +1 where it has none (``Spectrum.polarity_tagged``)."""
    tag = _polarity_tag(scan)
    return 1 if tag is None else tag


def _rt_minutes(scan: dict) -> float:
    sl = scan.get("scanList", {})
    scans = sl.get("scan", [{}])
    s0 = scans[0] if scans else {}
    t = s0.get("scan start time")
    if t is None:
        t = scan.get("scan start time", 0.0)
    unit = getattr(t, "unit_info", None)
    val = float(t) if t is not None else 0.0
    if unit and "second" in str(unit).lower():
        val /= 60.0
    return val


def _is_mzmlb(path: str | Path) -> bool:
    return Path(path).suffix.lower() == ".mzmlb"


def _check_mzmlb_xml(path: Path, block: int = 1 << 22) -> None:
    """Refuse an mzMLb file whose mzML document declares a DOCTYPE or an ENTITY.

    mzML has neither. A document type is where XML declares entities, which make a parser expand
    text (nested, exponentially) or read other files, so the XML of an mzMLb file, which may come
    from anywhere, is searched for both before any parser reads it. The search reads bytes, so
    the document must also be in an encoding whose markup is ASCII (UTF-8 or Latin-1, as mzML
    writers make it): one in UTF-16 or UTF-7 could hide its declarations from it.
    """
    import h5py

    with h5py.File(path, "r") as h5:
        xml = h5.get("mzML")
        if not isinstance(xml, h5py.Dataset) or xml.ndim != 1 or xml.dtype.itemsize != 1:
            raise ValueError(f"{path}: no mzML document (mzMLb keeps it as the byte dataset 'mzML')")
        n = int(xml.shape[0])
        head = np.asarray(xml[: min(n, 4096)]).tobytes()
        head = head[3:] if head.startswith(b"\xef\xbb\xbf") else head
        encoding = "utf-8"  # what XML without a declared encoding is read as
        if head.startswith(b"<?xml"):
            end = head.find(b"?>")
            found = _XML_ENCODING.search(head[:end]) if end >= 0 else None
            if end < 0:
                encoding = ""  # a declaration too long to read here could name any encoding
            elif found:
                encoding = found.group(1).decode("latin-1").lower()
        # UTF-16 and UTF-32 start with a byte order mark or a NUL byte next to the '<'
        if (encoding not in _ASCII_ENCODINGS or b"\x00" in head[:4]
                or not head.lstrip(b" \t\r\n").startswith(b"<")):
            raise UnsafeXMLError(f"{path}: its mzML document is not UTF-8 or Latin-1 XML; not read")
        tail = b""
        for start in range(0, n, block):
            text = tail + np.asarray(xml[start:start + block]).tobytes()
            if _DTD_MARKUP.search(text):
                raise UnsafeXMLError(f"{path}: its mzML document declares a DOCTYPE or an ENTITY, "
                                     "which mzML never does; not read")
            tail = text[-8:]


def _open_reader(path: Path):
    """pyteomics' reader of an mzML file, or of an mzMLb file once its XML has passed the check.

    An mzMLb file is opened with :func:`lcmsdeconv.io.mzmlb.open_reader` (pyteomics' MzMLb with
    a byte stream that stays where it read to, and offset indexes that may be missing). The
    mzMLb reader leaves its data arrays as records that read and decode them when asked
    (:func:`_decoded`), so only the arrays kept are read from the HDF5 file. Each reader is
    given the PSI-MS vocabulary saved with the package (:mod:`lcmsdeconv.io.vocabularies`),
    through which a term the saved copy lacks is read rather than failing the file: without
    one, pyteomics 5 has psims fetch it from purl.obolibrary.org.
    """
    from .vocabularies import reader_vocabulary

    if _is_mzmlb(path):
        from .mzmlb import open_reader

        _check_mzmlb_xml(path)
        # MzMLb passes cv on to the mzML parser it reads the document with
        return open_reader(path, decode_binary=False, cv=reader_vocabulary())
    from . import quiet_psims

    quiet_psims()
    from pyteomics import mzml

    # what mzml.read(path) makes, with the vocabulary: read() takes a cv but does not pass it on
    return mzml.MzML(str(path), read_schema=False, iterative=True, use_index=False, dtype=None,
                     huge_tree=False, decode_binary=True, cv=reader_vocabulary())


def _decoded(array) -> np.ndarray:
    """A data array, decoded if pyteomics left it as a record."""
    if isinstance(array, np.ndarray):
        return array
    decode = getattr(array, "decode", None)
    return decode() if callable(decode) else np.asarray(array)


def _waters_function(native_id) -> int | None:
    m = _WATERS_FUNCTION.search(str(native_id or ""))
    return int(m.group(1)) if m else None


def _declared_span(sc: dict) -> float | None:
    """The m/z span of a scan's declared scan window, None when it declares none."""
    try:
        window = sc["scanList"]["scan"][0]["scanWindowList"]["scanWindow"][0]
        span = float(window["scan window upper limit"]) - float(window["scan window lower limit"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return span if span >= 0 else None


def _other_functions(found: list, chosen: int) -> dict[int, tuple[float, list]]:
    """The Waters functions other than ``chosen``, in the order they first appear: {N: (span,
    [(position, declared span, scan), ...])}. A function's span is the median of its scans'
    declared windows, else the data of its first scan, so a wide function (MSE's high-energy
    scans) is never decoded here."""
    by_function: dict[int, list] = {}
    for fn, i, span, item in found:
        if fn is not None and fn != chosen:
            by_function.setdefault(fn, []).append((i, span, item))
    out: dict[int, tuple[float, list]] = {}
    for fn, scans in by_function.items():
        spans = [s for _i, s, _item in scans if s is not None]
        if spans:
            span = float(np.median(spans))
        else:
            i, _s, item = scans[0]
            first = item if isinstance(item, Spectrum) else _spectrum(item, i)
            span = float(first.mz[-1] - first.mz[0]) if first.mz.size else 0.0
        out[fn] = (span, scans)
    return out


def _lockspray(others: dict[int, tuple[float, list]]) -> list[tuple[float, np.ndarray, np.ndarray]]:
    """The scans of the Waters functions not read (:func:`_other_functions`) that span at most
    LOCKSPRAY_MAX_SPAN m/z, as (rt in minutes, m/z, intensity) in time order."""
    kept: list[Spectrum] = []
    for span, scans in others.values():
        if span > LOCKSPRAY_MAX_SPAN:
            continue
        kept.extend(item if isinstance(item, Spectrum) else _spectrum(item, i)
                    for i, _s, item in scans)
    kept.sort(key=lambda s: s.rt)
    return [(float(s.rt), s.mz, s.intensity) for s in kept]


def _tags(items) -> dict[str, int]:
    """Scans (Spectrum objects, or mzMLb records, whose tags are read without decoding their
    arrays) counted by polarity tag, as :meth:`lcmsdeconv.core.model.Run.polarity_tags`."""
    out = {"positive": 0, "negative": 0, "untagged": 0}
    for item in items:
        if isinstance(item, Spectrum):
            tag = item.polarity if item.polarity_tagged else None
        else:
            tag = _polarity_tag(item)
        out["untagged" if tag is None else "positive" if tag > 0 else "negative"] += 1
    return out


def _function_polarities(spectra: list[Spectrum], chosen: int,
                         others: dict[int, tuple[float, list]]) -> dict[int, dict[str, int]]:
    """The polarity tags of the MS scans of each Waters MS function, the function read
    (``chosen``) and those not read that are no lockspray (wider than LOCKSPRAY_MAX_SPAN m/z),
    as {N: {"positive": P, "negative": N, "untagged": U}} in function order; {} where they tell
    nothing the function read does not: a Waters run keeps each polarity of a polarity-switching
    acquisition in a function of its own, and only one function is read. Given where another MS
    function holds a tagged polarity the function read has no tagged scan of, or where the
    function read has scans without a tag and there is another MS function (which may hold the
    other polarity)."""
    ms = {fn: _tags(item for _i, _s, item in scans)
          for fn, (span, scans) in others.items() if span > LOCKSPRAY_MAX_SPAN}
    if not ms:
        return {}
    mine = _tags(spectra)
    lacking = [w for w in ("positive", "negative") if not mine[w]]
    if not mine["untagged"] and not any(tags[w] for tags in ms.values() for w in lacking):
        return {}
    return dict(sorted({chosen: mine, **ms}.items()))


def _activation(act: dict) -> tuple[str, float | None, bool]:
    """The activation of one precursor: its short name (:data:`_ACTIVATION_TERMS`; "unknown"
    where the scan names none), the energy the scan states and whether that energy is a
    percentage of the instrument's (a normalized collision energy) rather than eV."""
    names = sorted({short for term, short in _ACTIVATION_TERMS.items() if term in act})
    name = _ACTIVATION_PAIRS.get(tuple(names), "+".join(names)) if names else "unknown"
    for term in _ENERGY_TERMS:
        if term in act:
            try:
                return name, float(act[term]), term in _ENERGY_PERCENT
            except (TypeError, ValueError):
                break
    return name, None, False


def activation_terms(name: str | None) -> tuple[str, ...]:
    """The PSI-MS terms a short activation name stands for (:data:`_ACTIVATION_TERMS` read the
    other way round, the names of :data:`_ACTIVATION_PAIRS` split again); () for "unknown" and
    for a name no term matches, which is written without an activation term."""
    if not name or name == "unknown":
        return ()
    shorts = next((pair for pair, joint in _ACTIVATION_PAIRS.items() if joint == name), None)
    shorts = shorts or tuple(name.split("+"))
    out = []
    for short in shorts:
        term = next((t for t, s in _ACTIVATION_TERMS.items() if s == short), None)
        if term is not None:
            out.append(term)
    return tuple(out)


def precursor_record(sc: dict) -> dict | None:
    """What a scan states about the precursor it was taken from, or None where it states none
    (an MS1 scan, or a Waters MSE high-energy scan, which names no precursor).

    ``mz`` is the selected ion's m/z (the isolation window's target where no ion is named),
    ``charge`` its charge state and ``intensity`` its peak intensity in the precursor scan, each
    None where the scan states it not. ``isolation`` is the window the instrument isolated,
    [low m/z, high m/z] from its target and offsets, None where the scan states no window.
    ``activation`` is the dissociation method's short name, ``energy`` the energy stated for it
    and ``energy_percent`` whether that is a normalized collision energy (:func:`_activation`).
    ``scan_id`` is the native ID of the precursor scan (``spectrumRef``), None where it is not
    stated. Only the first precursor of a scan is read.
    """
    lst = sc.get("precursorList") or {}
    precursors = lst.get("precursor") if isinstance(lst, dict) else None
    if not precursors:
        return None
    pre = precursors[0]
    ions = (pre.get("selectedIonList") or {}).get("selectedIon") or [{}]
    ion = ions[0] if isinstance(ions, list) and ions else {}
    window = pre.get("isolationWindow") or {}
    target = window.get("isolation window target m/z")
    lower = window.get("isolation window lower offset")
    upper = window.get("isolation window upper offset")
    isolation = None
    if target is not None:
        lo = float(target) - float(lower if lower is not None else 0.0)
        hi = float(target) + float(upper if upper is not None else 0.0)
        isolation = [lo, hi]
    mz = ion.get("selected ion m/z", target)
    charge = ion.get("charge state")
    name, energy, percent = _activation(pre.get("activation") or {})
    return {
        "mz": None if mz is None else float(mz),
        "charge": None if charge is None else int(charge),
        "intensity": (None if ion.get("peak intensity") is None
                      else float(ion["peak intensity"])),
        "isolation": isolation,
        "activation": name,
        "energy": energy,
        "energy_percent": percent,
        "scan_id": pre.get("spectrumRef"),
    }


def _spectrum(sc: dict, position: int) -> Spectrum:
    mz = np.asarray(_decoded(sc["m/z array"]), dtype=np.float64)
    # single precision, as the Thermo reader gives it and as mzML's 32-bit arrays hold it
    it = np.asarray(_decoded(sc["intensity array"]), dtype=np.float32)
    order = np.argsort(mz)
    mz, it = mz[order], it[order]
    centroided = "centroid spectrum" in sc
    profile = "profile spectrum" in sc
    is_prof = True if profile else (False if centroided else None)
    tag = _polarity_tag(sc)
    pre = precursor_record(sc)
    return Spectrum(
        mz=mz,
        intensity=it,
        rt=_rt_minutes(sc),
        polarity=1 if tag is None else tag,
        ms_level=sc.get("ms level", 1),
        scan_id=str(sc.get("id", position)),
        index=position,
        is_profile=is_prof,
        meta={} if pre is None else {"precursor": pre},
        polarity_tagged=tag is not None,
    )


def _choose_function(counts: dict[int, int], function: int | None, name: str,
                     ms_level: int) -> int | None:
    """The Waters function whose scans are kept; None when no scan carries a function number."""
    if function is not None:
        function = int(function)
        if function not in counts:
            seen = (f"its MS{ms_level} scans by function: {counts}" if counts
                    else "its scan IDs carry no Waters function numbers")
            raise ValueError(f"{name}: no MS{ms_level} scans of Waters function {function} ({seen})")
        return function
    if not counts:
        return None
    # the most scans; on a tie the lowest number (in MSE data the low-energy function)
    return min(counts, key=lambda n: (-counts[n], n))


def read_mzml(path: str | Path, ms_level: int = 1, load_chromatograms: bool = True,
              function: int | None = None, with_ms2: bool = False) -> Run:
    """Read an mzML or mzMLb file into a :class:`Run` (MS frames of one level + chromatograms).

    A ``.mzMLb`` file (any case of the suffix; mzML in HDF5, as ProteoWizard writes it) is read
    with pyteomics' MzMLb once its XML has passed :func:`_check_mzmlb_xml`, and the arrays of
    the scans kept are the only ones read.

    Waters native IDs read ``function=N process=P scan=S``. A Waters run holds its MS
    function(s) and a lockspray reference function (a few scans of a narrow window round the
    lock mass) whose scans are interleaved with theirs and must not enter the run. When scans
    carry function numbers, those of one function are kept: ``function`` if given, else the
    function with the most scans of ``ms_level`` (on a tie the lowest number, in MSE data the
    low-energy function), and ``run.meta`` records ``{"waters_functions": {N: scans of ms_level,
    ...}, "function": N}``. A ``function`` the run has no scans of raises ValueError. Scans
    without a function number are kept as before. ``Spectrum.index`` counts the scans kept from
    0; ``scan_id`` is the native ID. The scans of the functions not read whose scan window is
    narrow (at most LOCKSPRAY_MAX_SPAN m/z: the lockspray, a few scans) are kept apart in
    ``run.meta["lockspray"]`` as (rt in minutes, m/z array, intensity array) in time order, for
    the lock-mass correction (:mod:`lcmsdeconv.io.lockmass`); the key is absent when there are
    none. ``run.meta["waters_polarities"]`` gives the polarity tags of the MS scans of each MS
    function (the lockspray left out) where another function holds a polarity the function read
    lacks, as a polarity-switching acquisition does (:func:`_function_polarities`); it is
    absent otherwise.

    With ``with_ms2``, the run's scans of a higher MS level are read in the same pass and kept
    apart in ``run.meta["ms2"]``, in file order, each with what it states about its precursor in
    ``Spectrum.meta["precursor"]`` (:func:`precursor_record`) and its Waters function number, if
    any, in ``meta["function"]``; the key is absent where the file holds none. They are not part
    of ``run.spectra``, so nothing that reads the run sees them unless it asks for them
    (:mod:`lcmsdeconv.features.ms2` links them to the species deconvolved from the MS1 scans).
    Every function's MS2 scans are kept, the lockspray's included where it has any, since the
    functions' roles differ from acquisition to acquisition.

    UV/PDA traces stored as chromatograms are picked up; UV stored as spectra with a
    non-MS spectrum type is ignored here (rare in practice).
    """
    path = Path(path)
    lazy = _is_mzmlb(path)
    found: list[tuple[int | None, int, float | None, Spectrum | dict]] = []
    ms2: list[Spectrum] = []
    with _open_reader(path) as reader:
        for i, sc in enumerate(reader):
            if "m/z array" not in sc:
                continue
            level = int(sc.get("ms level", 1) or 1)
            if level != ms_level:
                if with_ms2 and level > 1:
                    higher = _spectrum(sc, i)
                    fn = _waters_function(sc.get("id"))
                    if fn is not None:
                        higher.meta["function"] = fn
                    ms2.append(higher)
                continue
            # an mzMLb scan is decoded once it is known to be kept
            found.append((_waters_function(sc.get("id")), i, _declared_span(sc),
                          sc if lazy else _spectrum(sc, i)))
        counts = dict(sorted(Counter(fn for fn, _i, _w, _s in found if fn is not None).items()))
        chosen = _choose_function(counts, function, path.name, ms_level)
        spectra: list[Spectrum] = []
        for fn, i, _w, item in found:
            if fn is not None and fn != chosen:
                continue
            s = item if isinstance(item, Spectrum) else _spectrum(item, i)
            s.index = len(spectra)
            spectra.append(s)
        others = _other_functions(found, chosen) if counts else {}
        lockspray = _lockspray(others)
        polarities = _function_polarities(spectra, chosen, others) if counts else {}
    meta = {"waters_functions": counts, "function": chosen} if counts else {}
    if lockspray:
        meta["lockspray"] = lockspray
    if polarities:
        meta["waters_polarities"] = polarities
    if ms2:
        meta["ms2"] = ms2
    chroms: dict[str, Chromatogram] = {}
    if load_chromatograms:
        chroms = _read_chromatograms(path)
    return Run(spectra=spectra, chromatograms=chroms, name=path.stem, source=str(path), meta=meta)


def _array_unit(record: dict, array: str) -> str | None:
    """The unit accession of a data array (pyteomics keeps it on the array's key)."""
    key = next((k for k in record if k == array), None)
    return getattr(key, "unit_accession", None)


def _chromatogram_kind(ch: dict, name: str) -> str:
    """tic, bpc, eic or uv (any optical detector), or pressure, flow or temperature.

    The chromatogram's type term decides; without one, its name. The last three are the LC's own
    sensors (pump pressure, flow rate, column temperature), not detector traces, also when only
    the name says so.
    """
    typed = next((kind for term, kind in _CHROMATOGRAM_TYPES.items() if term in ch), None)
    if typed in _SENSOR_KINDS:
        return typed
    low = name.lower()
    for kind, pattern in _SENSOR_NAMES:
        if pattern.search(low):
            return kind
    if typed is not None:
        return typed
    kind = "tic"
    if "sic" in low or "selected ion" in low or "eic" in low:
        kind = "eic"
    if "uv" in low or "pda" in low or "dad" in low:
        kind = "uv"
    return kind


def read_chromatograms(path: str | Path) -> dict[str, Chromatogram]:
    """The chromatograms of an mzML or mzMLb file (its scans are not read), times in minutes: a
    blank run's UV trace (:func:`lcmsdeconv.process.process_run`'s ``uv_blank``)."""
    return _read_chromatograms(Path(path))


def read_uv_blank(path: str | Path) -> Run:
    """A blank run's traces (:func:`lcmsdeconv.process.process_run`'s ``uv_blank``) as a
    :class:`Run` with no scans, named after the file: an mzML or mzMLb file's chromatograms
    (:func:`read_chromatograms`), or a two-column CSV/TXT/TSV UV trace (:func:`read_uv_csv`).
    It never raises: a file that cannot be read gives a run with no traces whose
    ``meta["read_error"]`` says why, which processing records (the run's UV trace is then
    integrated without the blank)."""
    path = Path(path)
    chroms: dict[str, Chromatogram] = {}
    meta: dict = {}
    try:
        if not path.is_file():
            raise FileNotFoundError("no such file")
        suffix = path.suffix.lower()
        if suffix in (".csv", ".txt", ".tsv"):
            ch = read_uv_csv(path)
            chroms = {ch.name: ch}
        elif suffix == ".raw":
            raise ValueError("a .raw file is not read as a UV blank: convert it to mzML")
        else:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                chroms = read_chromatograms(path)
            if caught and not chroms:
                raise ValueError(str(caught[0].message))
    except Exception as exc:
        meta["read_error"] = f"{type(exc).__name__}: {exc}"
    return Run([], chroms, path.stem, str(path), meta)


def _read_chromatograms(path: Path) -> dict[str, Chromatogram]:
    """The chromatograms of an mzML or mzMLb file, times in minutes.

    A chromatogram's values are its intensity array, or, for the LC's sensors, the flow rate
    (in uL/min where the array names no unit, as PSI-MS has it), pressure or temperature array
    it holds instead; ``unit`` names a flow rate's unit ("uL/min"), and is "counts" otherwise.
    A chromatogram that cannot be read ends the reading with those read so far, and a warning
    says so; an mzMLb file whose XML is refused raises :class:`UnsafeXMLError`.
    """
    path = Path(path)
    out: dict[str, Chromatogram] = {}
    try:
        with _open_reader(path) as reader, warnings.catch_warnings():
            # pyteomics says so for every mzMLb file whose chromatogram index is empty or absent
            warnings.filterwarnings("ignore", message="Non-indexed iterator created")
            for ch in reader.iterfind("chromatogram"):
                t = ch.get("time array")
                y = ch.get("intensity array")
                array, implied = "intensity array", None
                if y is None:
                    array = next((a for a in _SENSOR_ARRAYS if ch.get(a) is not None), None)
                    if array is not None:
                        y, implied = ch.get(array), _SENSOR_ARRAYS[array]
                if t is None or y is None:
                    continue
                name = str(ch.get("id", "chromatogram"))
                per_minute = _PER_MINUTE.get(_array_unit(ch, "time array"), 1.0)
                unit = _VALUE_UNITS.get(_array_unit(ch, array) or implied, "counts")
                out[name] = Chromatogram(
                    np.asarray(_decoded(t), dtype=float) / per_minute,
                    np.array(_decoded(y), dtype=float), name, _chromatogram_kind(ch, name),
                    unit,
                )
    except UnsafeXMLError:
        raise
    except Exception as exc:
        warnings.warn(f"{path.name}: its chromatograms after the first {len(out)} were not read "
                      f"({type(exc).__name__}: {exc})", stacklevel=2)
        return out
    return out


def read_uv_csv(path: str | Path, name: str = "UV", time_col: int = 0, value_col: int = 1,
                time_unit: str = "min") -> Chromatogram:
    """Read a two-column CSV/TXT UV trace (time, absorbance)."""
    import pandas as pd

    path = Path(path)
    sep = "\t" if path.suffix.lower() in (".tsv", ".txt") else ","
    try:
        df = pd.read_csv(path, sep=sep, engine="python", comment="#")
        t = df.iloc[:, time_col].to_numpy(dtype=float)
        y = df.iloc[:, value_col].to_numpy(dtype=float)
    except Exception:
        arr = np.loadtxt(path)
        t, y = arr[:, time_col], arr[:, value_col]
    if time_unit.startswith("s"):
        t = t / 60.0
    return Chromatogram(t, y, name, "uv", "AU")


#: the name an attached UV file's trace takes where the run's file holds a trace named "UV"
ATTACHED_UV_NAME = "UV (CSV)"


def attach_uv_csv(run, path: str | Path) -> Chromatogram:
    """Read the UV file ``path`` (:func:`read_uv_csv`) and attach it to ``run`` as the UV trace
    processing integrates (:meth:`lcmsdeconv.core.model.Run.processing_uv`): marked
    ``meta["attached"]`` and put first among the run's traces, so that it holds over the
    file's own UV traces and the method's ``acquisition.uv_channel``. It is named "UV"; where
    the file holds a trace of that name, which is kept, ":data:`ATTACHED_UV_NAME`". A trace
    attached before is replaced. Returns the trace."""
    ch = read_uv_csv(path)
    ch.meta["attached"] = True
    kept = {k: c for k, c in run.chromatograms.items() if not c.meta.get("attached")}
    if ch.name in kept:
        ch.name = ATTACHED_UV_NAME
        n = 2
        while ch.name in kept:
            ch.name = f"{ATTACHED_UV_NAME} ({n})"
            n += 1
    run.chromatograms.clear()
    run.chromatograms.update({ch.name: ch, **kept})
    return ch
