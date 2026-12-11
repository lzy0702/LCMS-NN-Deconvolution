#!/usr/bin/env python3
"""spikegen: digital spike-in of low-abundance species into profile MS1 mzML.

Method (see the public data list doc, "数字加标步骤"):
  * impurity signal is generated, not scaled from the main envelope:
    isotope distribution from elemental composition, peak shape measured on
    the base file, ion counts sampled from a Poisson distribution at the
    target level;
  * points that the instrument drops below its noise threshold are rebuilt on
    the instrument's own sampling grid, and the same threshold is applied
    after injection;
  * a truth table is written next to the output.

Levels are area ratios by default (level_basis "area"): the impurity's integrated signal
(over m/z and time, summed over the configured charges) is level x the main's, as measured
on the base file; level_realised is the area injected; level_area_kept is what survives the noise threshold.
An optional pass (calibrate_area, off by default) re-injects once with the level scaled so
that the kept area matches the target instead.
level_basis "height" keeps the 0.1.x behaviour (per-charge apex-height ratio).

Only numpy and lxml are needed.  Run `python3 spikegen.py config.json`
or `python3 spikegen.py --inspect config.json`.
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import math
import re
import sys
import zlib
from dataclasses import dataclass, field

import numpy as np
from lxml import etree

__version__ = "0.2.0"

PROTON = 1.007276466621
ELECTRON = 0.000548579909

# (mass, abundance) per isotope, IUPAC/NIST values
ISOTOPES = {
    "H": [(1.00782503207, 0.999885), (2.0141017778, 0.000115)],
    "C": [(12.0, 0.9893), (13.0033548378, 0.0107)],
    "N": [(14.0030740048, 0.99636), (15.0001088982, 0.00364)],
    "O": [(15.99491461956, 0.99757), (16.99913170, 0.00038), (17.9991610, 0.00205)],
    "F": [(18.99840322, 1.0)],
    "Na": [(22.9897692809, 1.0)],
    "Si": [(27.9769265325, 0.92223), (28.976494700, 0.04685), (29.97377017, 0.03092)],
    "P": [(30.97376163, 1.0)],
    "S": [(31.97207100, 0.9499), (32.97145876, 0.0075), (33.96786690, 0.0425), (35.96708076, 0.0001)],
    "Cl": [(34.96885268, 0.7576), (36.96590259, 0.2424)],
    "K": [(38.96370668, 0.932581), (39.96399848, 0.000117), (40.96182576, 0.067302)],
    "B": [(10.0129370, 0.199), (11.0093054, 0.801)],
    "Br": [(78.9183371, 0.5069), (80.9162906, 0.4931)],
    "I": [(126.904473, 1.0)],
}

# Named deltas that need no table.  Values are formula changes.
PRESET_DELTAS = {
    "none": "",
    "PS_to_PO": "S-1O1",           # -15.977
    "PO_to_PS": "S1O-1",
    "deamination": "N-1H-1O1",     # C->U, MeC->T, +0.984
    "Na": "Na1H-1",                # +21.982
    "K": "K1H-1",                  # +37.956
    "oxidation": "O1",
    "H2O_loss": "H-2O-1",
}

# averagine units (residue compositions, water removed)
AVERAGINE = {
    "protein": {"C": 4.9384, "H": 7.7583, "N": 1.3577, "O": 1.4773, "S": 0.0417},
    "dna": {"C": 9.75, "H": 12.25, "N": 3.75, "O": 6.0, "P": 1.0},
    "rna": {"C": 9.5, "H": 11.75, "N": 3.75, "O": 7.0, "P": 1.0},
    "dna_ps": {"C": 9.75, "H": 12.25, "N": 3.75, "O": 5.0, "P": 1.0, "S": 1.0},
    "rna_ps": {"C": 9.5, "H": 11.75, "N": 3.75, "O": 6.0, "P": 1.0, "S": 1.0},
}

# ------------------------------------------------------------------ formulas

_FORMULA_TOKEN = re.compile(r"([A-Z][a-z]?)(-?\d*)")


def parse_formula(text: str) -> dict:
    """'C10H12N5O6P', 'S-1O1', 'OC2H4' -> {element: count}; counts may be negative."""
    text = (text or "").strip()
    if text in ("", "N/A", "NA", "-"):
        return {}
    pos, out = 0, {}
    for m in _FORMULA_TOKEN.finditer(text):
        if m.start() != pos:
            raise ValueError(f"cannot parse formula {text!r}")
        pos = m.end()
        el, n = m.group(1), m.group(2)
        if el not in ISOTOPES:
            raise ValueError(f"unknown element {el!r} in {text!r}")
        out[el] = out.get(el, 0) + (int(n) if n not in ("", "-") else (-1 if n == "-" else 1))
    if pos != len(text):
        raise ValueError(f"cannot parse formula {text!r}")
    return {k: v for k, v in out.items() if v != 0}


def add_formula(a: dict, b: dict, sign: int = 1) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = out.get(k, 0) + sign * v
    return {k: v for k, v in out.items() if v != 0}


def formula_str(f: dict) -> str:
    order = ["C", "H"] + sorted(k for k in f if k not in ("C", "H"))
    return "".join(f"{k}{f[k]}" for k in order if k in f and f[k] != 0)


def mono_mass(f: dict) -> float:
    return sum(ISOTOPES[k][0][0] * v for k, v in f.items())


def avg_mass(f: dict) -> float:
    return sum(sum(m * a for m, a in ISOTOPES[k]) * v for k, v in f.items())


def averagine_formula(kind: str, avg_target: float) -> dict:
    unit = AVERAGINE[kind]
    unit_avg = sum(sum(m * a for m, a in ISOTOPES[k]) * v for k, v in unit.items())
    n = avg_target / unit_avg
    f = {k: int(round(v * n)) for k, v in unit.items()}
    # adjust H to match the target average mass
    hm = sum(m * a for m, a in ISOTOPES["H"])
    f["H"] += int(round((avg_target - avg_mass(f)) / hm))
    return f


def isotope_pattern(f: dict, max_bins: int = 400, min_rel: float = 1e-5):
    """Aggregated isotope distribution: (masses, probs) per nominal shift.
    Mass of each bin is the abundance-weighted mean of the fine structure."""
    p = np.array([1.0])
    pm = np.array([0.0])
    for el, n in f.items():
        if n < 0:
            raise ValueError(f"negative count for {el} in {formula_str(f)}")
        if n == 0:
            continue
        iso = ISOTOPES[el]
        m0 = iso[0][0]
        width = int(round(iso[-1][0] - m0)) + 1
        ep = np.zeros(width)
        epm = np.zeros(width)
        for m, a in iso:
            k = int(round(m - m0))
            ep[k] += a
            epm[k] += a * m
        # exponentiation by squaring on (p, p*m) pairs
        rp, rpm = np.array([1.0]), np.array([0.0])
        bp, bpm = ep, epm
        e = n
        while e:
            if e & 1:
                rp, rpm = _conv_pair(rp, rpm, bp, bpm, max_bins)
            e >>= 1
            if e:
                bp, bpm = _conv_pair(bp, bpm, bp, bpm, max_bins)
        p, pm = _conv_pair(p, pm, rp, rpm, max_bins)
    keep = p >= p.max() * min_rel
    last = np.nonzero(keep)[0].max() + 1
    p, pm = p[:last], pm[:last]
    masses = np.where(p > 0, pm / np.where(p > 0, p, 1), 0.0)
    return masses, p / p.sum()


def _conv_pair(pa, pma, pb, pmb, max_bins):
    p = np.convolve(pa, pb)[:max_bins]
    pm = (np.convolve(pma, pb) + np.convolve(pa, pmb))[:max_bins]
    return p, pm


# ------------------------------------------------------------------ delta table

def load_delta_table(path: str) -> dict:
    """Read a table such as Transformation_synONIM.txt:
    ID  name...  Plus_Formula  Minus_Formula  Delta.AVG.MW  Delta.MONO.MW
    Whitespace separated; the name may contain spaces.  Formula = plus - minus,
    with H corrected when the listed mono delta implies it (adduct rows list
    Na but mean Na-H).  Returns {name: {"formula": dict, "mono": float, "id": str}}."""
    out = {}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for ln, line in enumerate(fh):
            tok = line.replace("\\_", "_").split()
            if len(tok) < 6:
                continue
            try:
                mono_listed = float(tok[-1])
                float(tok[-2])
            except ValueError:
                continue  # header
            ident, plus, minus = tok[0], tok[-4], tok[-3]
            name = " ".join(tok[1:-4])
            try:
                f = add_formula(parse_formula(plus), parse_formula(minus), -1)
            except ValueError as exc:
                warn(f"delta table line {ln + 1}: {exc}; row skipped")
                continue
            calc = mono_mass(f)
            d = mono_listed - calc
            note = ""
            if abs(d) > 0.005:
                nh = int(round(d / ISOTOPES["H"][0][0]))
                if nh != 0 and abs(d - nh * ISOTOPES["H"][0][0]) < 0.005:
                    f = add_formula(f, {"H": nh})
                    note = f"H{nh:+d} added to match listed mono delta"
                else:
                    note = f"formula gives {calc:.5f}, table lists {mono_listed:.5f}"
                    warn(f"delta table '{name}': {note}")
            out[name] = {"formula": f, "mono": mono_listed, "id": ident, "note": note}
    return out


def resolve_delta(spec, table: dict | None) -> tuple[dict, str]:
    """Delta spec: preset name, table row name or ID, or a signed formula like 'S-1O1'.
    A list sums several (e.g. ['PS_to_PO', 'PS_to_PO'])."""
    if isinstance(spec, list):
        f, names = {}, []
        for s in spec:
            g, n = resolve_delta(s, table)
            f = add_formula(f, g)
            names.append(n)
        return f, "+".join(names)
    s = str(spec)
    if s in PRESET_DELTAS:
        return parse_formula(PRESET_DELTAS[s]), s
    if table:
        if s in table:
            return dict(table[s]["formula"]), s
        for name, row in table.items():
            if row["id"] == s:
                return dict(row["formula"]), name
    return parse_formula(s), s


# ------------------------------------------------------------------ mzML io

NS_CV = {
    "mz": "MS:1000514", "int": "MS:1000515",
    "f64": "MS:1000523", "f32": "MS:1000521",
    "zlib": "MS:1000574", "nocomp": "MS:1000576",
    "profile": "MS:1000128", "centroid": "MS:1000127",
    "mslevel": "MS:1000511", "rt": "MS:1000016",
    "neg": "MS:1000129", "pos": "MS:1000130",
    "tic": "MS:1000285", "bpi": "MS:1000505", "bpmz": "MS:1000504",
    "lowmz": "MS:1000528", "highmz": "MS:1000527",
}
NUMPRESS = {"MS:1002312", "MS:1002313", "MS:1002314", "MS:1002746", "MS:1002747", "MS:1002748"}
_PARSER = etree.XMLParser(huge_tree=True, remove_blank_text=False)


def iter_blocks(path, chunk=1 << 24):
    """Yield ('text', bytes) and ('spectrum', bytes) pieces of an mzML file
    without loading it whole.  Spectrum elements in mzML never nest."""
    start_tag, end_tag = b"<spectrum ", b"</spectrum>"
    buf = b""
    with open(path, "rb") as fh:
        eof = False
        while True:
            if not eof and len(buf) < chunk:
                data = fh.read(chunk)
                if data:
                    buf += data
                else:
                    eof = True
            i = buf.find(start_tag)
            if i < 0:
                if eof:
                    if buf:
                        yield "text", buf
                    return
                keep = len(start_tag)
                if len(buf) > keep:
                    yield "text", buf[:-keep]
                    buf = buf[-keep:]
                data = fh.read(chunk)
                if data:
                    buf += data
                else:
                    eof = True
                continue
            if i:
                yield "text", buf[:i]
                buf = buf[i:]
            j = buf.find(end_tag)
            while j < 0:
                data = fh.read(chunk)
                if not data:
                    raise ValueError("unterminated <spectrum> element")
                buf += data
                j = buf.find(end_tag)
            j += len(end_tag)
            yield "spectrum", buf[:j]
            buf = buf[j:]


def _local(el):
    return etree.QName(el).localname


def _cv(el):
    return {c.get("accession"): c for c in el if isinstance(c.tag, str) and _local(c) == "cvParam"}


@dataclass
class Spectrum:
    index: int
    native_id: str
    rt_min: float
    ms_level: int
    profile: bool
    polarity: str | None
    mz: np.ndarray | None = None
    inten: np.ndarray | None = None
    inj_ms: float | None = None   # ion injection time (ms), if the file gives it
    tic: float | None = None      # total ion current as the file states it


def parse_spectrum(block: bytes, decode: bool) -> tuple[Spectrum, etree._Element]:
    el = etree.fromstring(block, _PARSER)
    cv = _cv(el)
    ms_level = int(cv[NS_CV["mslevel"]].get("value")) if NS_CV["mslevel"] in cv else 1
    profile = NS_CV["profile"] in cv
    pol = "negative" if NS_CV["neg"] in cv else ("positive" if NS_CV["pos"] in cv else None)
    rt = float("nan")
    for scan in el.iter():
        if isinstance(scan.tag, str) and _local(scan) == "cvParam" and scan.get("accession") == NS_CV["rt"]:
            rt = float(scan.get("value"))
            unit = (scan.get("unitName") or "").lower()
            if unit.startswith("second") or scan.get("unitAccession") == "UO:0000010":
                rt /= 60.0
            break
    inj = None
    for c in el.iter():
        if isinstance(c.tag, str) and _local(c) == "cvParam" and c.get("accession") == "MS:1000927":
            try:
                inj = float(c.get("value"))
                if (c.get("unitName") or "").lower().startswith("second") or c.get("unitAccession") == "UO:0000010":
                    inj *= 1000.0
            except (TypeError, ValueError):
                inj = None
            break
    tic = float(cv["MS:1000285"].get("value")) if "MS:1000285" in cv else None
    sp = Spectrum(int(el.get("index")), el.get("id"), rt, ms_level, profile, pol, inj_ms=inj, tic=tic)
    if decode:
        arrays = _binary_arrays(el)
        sp.mz = arrays["mz"][1]
        sp.inten = arrays["int"][1]
    return sp, el


def _binary_arrays(el):
    out = {}
    for bda in el.iter():
        if not (isinstance(bda.tag, str) and _local(bda) == "binaryDataArray"):
            continue
        cv = _cv(bda)
        kind = "mz" if NS_CV["mz"] in cv else ("int" if NS_CV["int"] in cv else None)
        if kind is None:
            continue
        if NUMPRESS & set(cv):
            raise ValueError("numpress-compressed mzML is not supported; convert without numpress")
        dtype = np.float64 if NS_CV["f64"] in cv else np.float32
        comp = NS_CV["zlib"] in cv
        binel = next(c for c in bda if isinstance(c.tag, str) and _local(c) == "binary")
        raw = base64.b64decode(binel.text or b"")
        if comp:
            raw = zlib.decompress(raw)
        arr = np.frombuffer(raw, dtype=np.dtype(dtype).newbyteorder("<")).astype(np.float64)
        out[kind] = (bda, arr, dtype, comp, binel)
    if "mz" not in out or "int" not in out:
        raise ValueError("spectrum lacks m/z or intensity array")
    return out


def write_arrays(el, mz, inten):
    arrays = _binary_arrays(el)
    for kind, values in (("mz", mz), ("int", inten)):
        bda, _, dtype, comp, binel = arrays[kind]
        raw = np.asarray(values, dtype=np.dtype(dtype).newbyteorder("<")).tobytes()
        if comp:
            raw = zlib.compress(raw)
        txt = base64.b64encode(raw).decode("ascii")
        binel.text = txt
        bda.set("encodedLength", str(len(txt)))
        if bda.get("arrayLength") is not None:
            bda.set("arrayLength", str(len(values)))
    el.set("defaultArrayLength", str(len(mz)))
    cv = _cv(el)
    if len(inten):
        ib = int(np.argmax(inten))
        updates = {"tic": float(np.sum(inten)), "bpi": float(inten[ib]), "bpmz": float(mz[ib]),
                   "lowmz": float(mz[0]), "highmz": float(mz[-1])}
        for key, val in updates.items():
            acc = NS_CV[key]
            if acc in cv:
                cv[acc].set("value", repr(val))
    return etree.tostring(el)


# ------------------------------------------------------------------ peak models

def fit_power(x, y):
    """y = a * x^c by least squares on logs; returns (a, c)."""
    lx, ly = np.log(x), np.log(y)
    c, la = np.polyfit(lx, ly, 1)
    return math.exp(la), c


def fit_power_fixed(x, y, c):
    return float(np.exp(np.median(np.log(y) - c * np.log(x)))), c


def local_peak(mz, inten, center, tol):
    """Apex near center: returns (mu, sigma, height, contiguous) or None.
    Log-parabola through the max and its neighbours (Gaussian apex)."""
    lo, hi = np.searchsorted(mz, center - tol), np.searchsorted(mz, center + tol)
    if hi - lo < 1:
        return None
    i = lo + int(np.argmax(inten[lo:hi]))
    if i == 0 or i == len(mz) - 1:
        return None
    y0, y1, y2 = inten[i - 1], inten[i], inten[i + 1]
    g0, g1 = mz[i] - mz[i - 1], mz[i + 1] - mz[i]
    if min(y0, y1, y2) <= 0 or y1 < y0 or y1 < y2 or max(g0, g1) > 1.6 * min(g0, g1):
        return float(mz[i]), float("nan"), float(y1), False
    l0, l1, l2 = math.log(y0), math.log(y1), math.log(y2)
    x0, x1, x2 = mz[i - 1], mz[i], mz[i + 1]
    # parabola in log space, general spacing
    d = (x0 - x1) * (x0 - x2) * (x1 - x2)
    a = (x2 * (l1 - l0) + x1 * (l0 - l2) + x0 * (l2 - l1)) / d
    b = (x2 * x2 * (l0 - l1) + x1 * x1 * (l2 - l0) + x0 * x0 * (l1 - l2)) / d
    if a >= 0:
        return float(x1), float("nan"), float(y1), False
    mu = -b / (2 * a)
    sigma = math.sqrt(-1 / (2 * a))
    h = math.exp(l1 - a * (x1 - mu) ** 2)
    if not (x0 <= mu <= x2) or h > 2 * y1:
        return float(x1), float("nan"), float(y1), False
    return float(mu), float(sigma), float(h), True


@dataclass
class InstrumentModel:
    fwhm_a: float
    fwhm_c: float
    spacing_a: float
    spacing_c: float
    shape_x: np.ndarray
    shape_y: np.ndarray
    ppm_offset: float
    intensity_per_charge: float
    q_source: str
    notes: list = field(default_factory=list)
    it_ref: float | None = None    # injection time (ms) at which intensity_per_charge holds

    def sigma(self, mz):
        return self.fwhm_a * np.power(mz, self.fwhm_c) / 2.3548200450309493

    def spacing(self, mz):
        return self.spacing_a * np.power(mz, self.spacing_c)

    def shape(self, u):
        """Measured apex-normalised peak shape at offset u (in sigma units)."""
        return np.interp(u, self.shape_x, self.shape_y, left=0.0, right=0.0)

    def resolution_at(self, mz):
        return mz / (self.fwhm_a * mz ** self.fwhm_c)


def estimate_spacing(scans, exponent=None):
    """Point spacing law of the profile grid, spacing = a * mz^c.
    With a known exponent (Orbitrap 1.5: uniform in frequency; TOF 0.5:
    uniform in flight time) only a is fitted, from the smallest gaps, which
    are the contiguous runs between dropped stretches."""
    if exponent is not None:
        r = []
        for sp in scans:
            if len(sp.mz) < 50:
                continue
            d = np.diff(sp.mz)
            mid = (sp.mz[1:] + sp.mz[:-1]) / 2
            ok = d > 0
            r.append(d[ok] / np.power(mid[ok], exponent))
        r = np.concatenate(r)
        lo = np.quantile(r, 0.05)
        a = float(np.median(r[r <= 1.3 * lo]))
        return a, float(exponent)
    xs, ys = [], []
    for sp in scans:
        mz = sp.mz
        if len(mz) < 50:
            continue
        d = np.diff(mz)
        mid = (mz[1:] + mz[:-1]) / 2
        edges = np.quantile(mid, np.linspace(0, 1, 21))
        for lo, hi in zip(edges[:-1], edges[1:]):
            sel = (mid >= lo) & (mid < hi) & (d > 0)
            if sel.sum() >= 20:
                xs.append(np.median(mid[sel]))
                ys.append(np.quantile(d[sel], 0.1))
    if len(xs) < 3:
        raise ValueError("too few profile points to infer the sampling grid")
    return fit_power(np.array(xs), np.array(ys))


def estimate_threshold(mz, inten, window=20.0):
    """Local noise threshold: lowest non-zero intensity in m/z windows.
    Orbitrap profile data keep only points above a threshold, so the floor of
    what is stored is the threshold.  Returns a function m/z -> threshold."""
    nz = inten > 0
    if nz.sum() < 10:
        return lambda x: np.zeros_like(np.asarray(x, float))
    m, y = mz[nz], inten[nz]
    edges = np.arange(m[0], m[-1] + window, window)
    cx, cy = [], []
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = (m >= lo) & (m < hi)
        if sel.sum() >= 20:
            cx.append((lo + hi) / 2)
            cy.append(np.quantile(y[sel], 0.01))
    if not cx:
        g = float(np.quantile(y, 0.01))
        return lambda x: np.full_like(np.asarray(x, float), g)
    cx, cy = np.array(cx), np.array(cy)
    return lambda x: np.interp(x, cx, cy)


def ion_mz(mass, z, polarity):
    return (mass - z * PROTON) / z if polarity == "negative" else (mass + z * PROTON) / z


# ------------------------------------------------------------------ main logic

@dataclass
class Config:
    raw: dict

    def __getitem__(self, k):
        return self.raw[k]

    def get(self, k, d=None):
        return self.raw.get(k, d)


def warn(msg):
    print(f"warning: {msg}", file=sys.stderr)


def info(msg):
    print(msg, file=sys.stderr)


def load_target_scans(cfg, window=None) -> list[Spectrum]:
    rt_lo, rt_hi = window if window is not None else cfg["rt_window"]
    pol = cfg.get("polarity")
    out, skipped_centroid = [], 0
    for kind, blk in iter_blocks(cfg["input"]):
        if kind != "spectrum":
            continue
        sp, _ = parse_spectrum(blk, decode=False)
        if sp.ms_level != 1 or not (rt_lo <= sp.rt_min <= rt_hi):
            continue
        if pol and sp.polarity and sp.polarity != pol:
            continue
        if not sp.profile:
            skipped_centroid += 1
            continue
        sp, _ = parse_spectrum(blk, decode=True)
        order = np.argsort(sp.mz, kind="stable")
        sp.mz, sp.inten = sp.mz[order], sp.inten[order]
        out.append(sp)
    if skipped_centroid:
        warn(f"{skipped_centroid} centroid MS1 spectra in the window were left alone")
    if len(out) < 3:
        raise SystemExit("fewer than 3 profile MS1 spectra in rt_window")
    out.sort(key=lambda s: s.rt_min)
    return out


def main_species(cfg):
    m = cfg["main"]
    if "formula" in m:
        f = parse_formula(m["formula"])
    elif "averagine" in m:
        f = averagine_formula(m["averagine"], float(m["avg_mass"]))
        warn(f"main formula from averagine: {formula_str(f)}")
    else:
        raise SystemExit("main needs 'formula' or 'averagine' + 'avg_mass'")
    return f


def measure_species(scans, masses, probs, charges, polarity, tol_fn, min_p=0.02):
    """Peak heights of a species' isotopes in each scan.
    Returns heights[t, z, k] (nan when not found) and fits list."""
    sel = np.nonzero(probs >= probs.max() * min_p)[0]
    H = np.full((len(scans), len(charges), len(sel)), np.nan)
    fits = []
    for t, sp in enumerate(scans):
        for zi, z in enumerate(charges):
            for kj, k in enumerate(sel):
                c = ion_mz(masses[k], z, polarity)
                r = local_peak(sp.mz, sp.inten, c, tol_fn(c))
                if r is None:
                    continue
                mu, sig, h, contig = r
                H[t, zi, kj] = h
                fits.append((t, z, k, c, mu, sig, h, contig))
    return H, sel, fits


def build_instrument(cfg, scans, f_main, charges):
    pol = cfg.get("polarity", "negative")
    analyzer = cfg.get("analyzer", "orbitrap")
    masses, probs = isotope_pattern(f_main)
    notes = []

    # 1. first pass with a wide window to get peak widths and calibration
    H, sel, fits = measure_species(scans, masses, probs, charges, pol, lambda c: c * 30e-6)
    good = [x for x in fits if x[7] and np.isfinite(x[5]) and x[6] > 0]
    if len(good) < 10:
        raise SystemExit("main species peaks not found; check formula, charges, polarity, rt_window")
    good.sort(key=lambda x: -x[6])
    top = good[: max(10, len(good) // 3)]
    mz_c = np.array([x[4] for x in top])
    fwhm = np.array([x[5] * 2.3548200450309493 for x in top])
    ppm = np.array([(x[4] - x[3]) / x[3] * 1e6 for x in top])
    ppm_offset = float(np.median(ppm))
    fixed_c = cfg.get("fwhm_exponent", {"orbitrap": 1.5, "tof": 1.0, "fticr": 2.0}.get(analyzer))
    if fixed_c is None or len(np.unique(np.round(mz_c))) < 3:
        fa, fc = fit_power_fixed(mz_c, fwhm, fixed_c if fixed_c is not None else 1.0)
    else:
        fa, fc = fit_power_fixed(mz_c, fwhm, float(fixed_c))
    sp_c = cfg.get("spacing_exponent", {"orbitrap": 1.5, "tof": 0.5, "fticr": 2.0}.get(analyzer))
    sa, sc = estimate_spacing(scans, sp_c)
    model = InstrumentModel(fa, fc, sa, sc, np.array([-5.0, 0.0, 5.0]), np.array([0.0, 1.0, 0.0]),
                            ppm_offset, float("nan"), "", notes)
    # 2. measured peak shape: average of normalised strong isotope peaks
    xs, ys = [], []
    for (t, z, k, c, mu, sig, h, contig) in top[:200]:
        sp = scans[t]
        s = model.sigma(mu)
        lo, hi = np.searchsorted(sp.mz, mu - 5 * s), np.searchsorted(sp.mz, mu + 5 * s)
        xs.append((sp.mz[lo:hi] - mu) / s)
        ys.append(sp.inten[lo:hi] / h)
    xs, ys = np.concatenate(xs), np.concatenate(ys)
    bins = np.arange(-5.0, 5.0001, 0.1)
    cent = (bins[:-1] + bins[1:]) / 2
    shape = np.exp(-cent ** 2 / 2)
    idx = np.digitize(xs, bins) - 1
    for b in range(len(cent)):
        v = ys[idx == b]
        if len(v) >= 5:
            shape[b] = np.median(v)
    # keep the measured core, Gaussian tails where the data are thin or noisy
    core = np.abs(cent) <= 3.0
    shape = np.where(core, shape, np.exp(-cent ** 2 / 2))
    shape = np.clip(shape, 0, None)
    shape /= shape[np.argmin(np.abs(cent))] if shape[np.argmin(np.abs(cent))] > 0 else 1
    model.shape_x, model.shape_y = cent, shape
    gauss_dev = float(np.max(np.abs(shape[core] - np.exp(-cent[core] ** 2 / 2))))
    notes.append(f"peak shape: max deviation from Gaussian within ±3σ = {gauss_dev:.3f} of apex")

    # 3. intensity per elementary charge (height units)
    its = [s.inj_ms for s in scans if s.inj_ms and s.inj_ms > 0]
    if cfg.get("injection_time_scaling", True) and len(its) == len(scans):
        model.it_ref = float(np.median(its))
        notes.append(f"ion injection time {min(its):.3g}–{max(its):.3g} ms in the window; "
                     f"intensity per charge scaled per scan as it_ref/it with it_ref = {model.it_ref:.3g} ms")
    elif cfg.get("injection_time_scaling", True):
        notes.append("no ion injection time in the file: one intensity per charge for every scan")
    q = cfg.get("intensity_per_charge", "auto")
    if q == "agc":
        # AGC fills the trap to a set number of charges; while the scan is AGC-limited
        # (injection time below its maximum) TIC = q_t * charges, and q_t * it_t is constant
        agc = float(cfg["agc_target"])
        it_max = float(cfg.get("max_injection_time_ms", max(its) if its else 0))
        rows = [(s.tic, s.inj_ms) for s in scans if s.tic and s.inj_ms and s.inj_ms < 0.9 * it_max]
        if len(rows) < 3 or model.it_ref is None:
            raise SystemExit("intensity_per_charge 'agc' needs TIC and injection time on AGC-limited scans")
        qit = np.array([t * i / agc for t, i in rows])
        q = float(np.median(qit)) / model.it_ref
        notes.append(f"AGC route: TIC·it/AGC target over {len(rows)} AGC-limited scans = "
                     f"{np.median(qit):.4g} (spread {np.percentile(qit, 10):.3g}–{np.percentile(qit, 90):.3g})")
        Hm, sel2, _ = measure_species(scans, masses, probs, charges, pol,
                                      lambda c: max(1.5 * float(model.sigma(c)), c * 3e-6))
        q_iso, nq = estimate_q(Hm, probs[sel2], charges, model, w=it_weights(scans, model.it_ref))
        notes.append(f"for comparison, isotope-ratio scatter gives {q_iso:.4g} (upper bound)")
        model.q_source = f"AGC target {agc:.3g} charges"
    elif q == "auto":
        Hm, sel2, _ = measure_species(scans, masses, probs, charges, pol,
                                      lambda c: max(1.5 * float(model.sigma(c)), c * 3e-6))
        q, nq = estimate_q(Hm, probs[sel2], charges, model, w=it_weights(scans, model.it_ref))
        if not np.isfinite(q):
            raise SystemExit("could not estimate intensity_per_charge; set it in the config")
        model.q_source = f"estimated from isotope-ratio scatter of the main species ({nq} charge-isotope groups); upper bound for real data"
    else:
        q = float(q)
        model.q_source = "set in config"
    model.intensity_per_charge = float(q)
    return model


def it_weights(scans, it_ref):
    """Orbitrap intensities are normalised to injection time, so one charge gives
    q_ref * it_ref / it_t in scan t.  Returns it_t / it_ref (1 where unknown)."""
    if it_ref is None:
        return np.ones(len(scans))
    return np.array([(s.inj_ms / it_ref) if (s.inj_ms and s.inj_ms > 0) else 1.0 for s in scans])


def estimate_q(H, p, charges, model, min_scans=6, w=None):
    """Heights h = q*z*n with n ~ Poisson.  Within one (scan, z) the isotope
    fractions scatter as var(f_k) = p_k(1-p_k) * q*z / H_total.  Per (z, k) the
    mean fraction is weighted by H_total (removes systematic isotope-ratio
    bias); then sum_t (f - fbar)^2 H_t / (z p(1-p)) / (T-1) is unbiased for q
    under pure counting noise.  Electronic noise, space charge and overlapping
    species add variance, so in real data this is an upper bound on q: fewer
    ions, more counting noise, a conservative spike-in."""
    est = []
    T, Z, K = H.shape
    for zi, z in enumerate(charges):
        h = H[:, zi, :]
        ok = np.all(np.isfinite(h) & (h > 0), axis=1)
        if ok.sum() < min_scans:
            continue
        h = h[ok]
        tot = h.sum(axis=1) * (w[ok] if w is not None else 1.0)
        fr = h / tot[:, None]
        pk = p / p.sum()
        fbar = (fr * tot[:, None]).sum(axis=0) / tot.sum()
        for k in range(K):
            if pk[k] < 0.05:
                continue
            est.append(float(((fr[:, k] - fbar[k]) ** 2 * tot).sum() / (len(tot) - 1) / (z * pk[k] * (1 - pk[k]))))
    if len(est) < 3:
        return float("nan"), 0
    return float(np.mean(est)), len(est)


def main_heights(scans, f_main, charges, model, pol):
    masses, probs = isotope_pattern(f_main)
    tol = lambda c: max(1.5 * float(model.sigma(c)), c * 3e-6)
    shift = lambda c: c * (1 + model.ppm_offset * 1e-6)
    sel = np.nonzero(probs >= probs.max() * 0.02)[0]
    tot = np.zeros((len(scans), len(charges)))
    for t, sp in enumerate(scans):
        for zi, z in enumerate(charges):
            hs, ps = 0.0, 0.0
            for k in sel:
                c = shift(ion_mz(masses[k], z, pol))
                r = local_peak(sp.mz, sp.inten, c, tol(c))
                if r is None:
                    continue
                hs += r[2]
                ps += probs[k]
            tot[t, zi] = hs / ps if ps > 0 else 0.0
    return tot


SHAPE_HALF = 3.0   # integration half-width, in sigma units, for areas


def point_area(mz, inten, lo, hi, model):
    """Integrated intensity of stored points in [lo, hi]: sum of I * local grid spacing.
    Robust to points the instrument dropped (they hold no signal)."""
    a, b = np.searchsorted(mz, lo), np.searchsorted(mz, hi)
    if b <= a:
        return 0.0
    return float(np.sum(inten[a:b] * model.spacing(mz[a:b])))


def main_areas(scans, f_main, charges, model, pol):
    """Main integrated signal per scan and charge (isotopes with p >= 2% of max, each over
    +-SHAPE_HALF sigma, divided by their probability share)."""
    masses, probs = isotope_pattern(f_main)
    sel = np.nonzero(probs >= probs.max() * 0.02)[0]
    shift = lambda c: c * (1 + model.ppm_offset * 1e-6)
    tot = np.zeros((len(scans), len(charges)))
    for t, sp in enumerate(scans):
        for zi, z in enumerate(charges):
            a, ps = 0.0, 0.0
            for k in sel:
                c = shift(ion_mz(masses[k], z, pol))
                w = SHAPE_HALF * float(model.sigma(c))
                a += point_area(sp.mz, sp.inten, c - w, c + w, model)
                ps += probs[k]
            tot[t, zi] = a / ps if ps > 0 else 0.0
    return tot


def shape_integral(model, half=SHAPE_HALF):
    """Integral of the apex-normalised shape over +-half sigma (in sigma units)."""
    u = np.linspace(-half, half, 601)
    return float(np.trapezoid(model.shape(u), u)) if hasattr(np, "trapezoid") else float(np.trapz(model.shape(u), u))


def avoid_check(imp_delta_mono, table, tol):
    if not table:
        return ""
    hits = [name for name, row in table.items() if abs(row["mono"] - imp_delta_mono) <= tol and row["mono"] != 0]
    return ";".join(hits)


def inject_run(cfg, run, scans, f_main, charges, model, Hmain, table, thr_fns, rts_main,
               Amain=None, level_scale=None):
    """scans: every profile MS1 scan the impurities may land in (the rt_window widened by the
    largest rt_shift); Hmain: main per-charge heights on the rt_window scans at rts_main."""
    pol = cfg.get("polarity", "negative")
    rng = np.random.default_rng(run.get("seed", cfg.get("seed", 0)))
    rts = np.array([s.rt_min for s in scans])
    gap_frac = float(cfg.get("gap_noise_sigma_frac", 1 / 3))
    thr_mode = cfg.get("threshold", "auto")
    q_t = model.intensity_per_charge / it_weights(scans, model.it_ref)
    n = len(scans)
    add_points = {t: [] for t in range(n)}   # list of (mu, sigma, height)
    truth = []
    main_mono = mono_mass(f_main)
    basis = "area" if Amain is not None else "height"
    S = shape_integral(model)
    for ii, imp in enumerate(run["impurities"]):
        df, dname = resolve_delta(imp.get("delta", "none"), table)
        fi = add_formula(f_main, df)
        masses, probs = isotope_pattern(fi)
        level = float(imp["level"])
        inj_level = level * (level_scale[ii] if level_scale else 1.0)
        shift_rt = float(imp.get("rt_shift", 0.0))
        zoff = int(imp.get("charge_shift", 0))
        z_list = [z + zoff for z in charges if z + zoff >= 1]
        # elution: main per-z height at t - shift
        ions_total, h_total, h_kept, main_total, scans_hit = 0, 0.0, 0.0, 0.0, 0
        a_total, amain_total = 0.0, 0.0
        base_overlap = 0.0
        for zi, z in enumerate(charges):
            zz = z + zoff
            if zz < 1:
                continue
            shifted = np.interp(rts - shift_rt, rts_main, Hmain[:, zi], left=0.0, right=0.0)
            main_total += float(np.sum(shifted))
            if basis == "area":
                ashift = np.interp(rts - shift_rt, rts_main, Amain[:, zi], left=0.0, right=0.0)
                amain_total += float(np.sum(ashift))
                # isotope-summed height whose integrated signal is inj_level x main's
                ref = ion_mz(masses[int(np.argmax(probs))], zz, pol)
                target = inj_level * ashift / (float(model.sigma(ref)) * S)
            else:
                target = inj_level * shifted
            for t in range(n):
                if target[t] <= 0:
                    continue
                lam = target[t] / (q_t[t] * zz) * probs
                counts = rng.poisson(lam)
                if counts.sum() == 0:
                    continue
                scans_hit += 1
                for k in np.nonzero(counts)[0]:
                    mu0 = ion_mz(masses[k], zz, pol) * (1 + model.ppm_offset * 1e-6)
                    s = float(model.sigma(mu0))
                    mu = mu0 + rng.normal(0.0, s / math.sqrt(counts[k]))
                    h = q_t[t] * zz * counts[k]
                    add_points[t].append((mu, s, h, len(truth)))
                    ions_total += int(counts[k])
                    h_total += h
                    a_total += h * s * S
        # signal already present at the impurity's positions (native species,
        # isotopes of the main peak, adducts...)
        apex_rt = rts_main[int(np.argmax(Hmain.sum(axis=1)))] + shift_rt
        sp = scans[int(np.argmin(np.abs(rts - apex_rt)))]
        apex_main = np.array([np.interp(sp.rt_min - shift_rt, rts_main, Hmain[:, zi], left=0.0, right=0.0)
                              for zi in range(len(charges))]).sum()
        mono_k = int(np.argmax(probs))
        base_h = 0.0
        for zi, z in enumerate(charges):
            zz = z + zoff
            if zz < 1:
                continue
            c = ion_mz(masses[mono_k], zz, pol) * (1 + model.ppm_offset * 1e-6)
            r = local_peak(sp.mz, sp.inten, c, max(1.0 * float(model.sigma(c)), c * 2e-6))
            if r is not None:
                base_h += r[2] / probs[mono_k]
        base_overlap = base_h / max(apex_main, 1e-12)
        dmono = mono_mass(df)
        row = {
            "name": imp.get("name", dname),
            "delta": dname,
            "delta_formula": formula_str(df),
            "delta_mono_da": round(dmono, 5),
            "formula": formula_str(fi),
            "neutral_mono_da": round(mono_mass(fi), 5),
            "neutral_avg_da": round(avg_mass(fi), 4),
            "most_abundant_isotope_da": round(float(masses[mono_k]), 5),
            "level_basis": basis,
            "level_target": level,
            "level_injected": round(inj_level, 8),
            "rt_shift_min": shift_rt,
            "charges": " ".join(str(z) for z in z_list),
            "scans_with_signal": scans_hit,
            "ions_injected": ions_total,
            "level_realised": (round(h_total / main_total, 6) if main_total > 0 else 0.0) if basis == "height"
                              else None,  # area: filled after threshold
            "level_height": round(h_total / main_total, 6) if main_total > 0 else 0.0,
            "level_area_injected": round(a_total / amain_total, 6) if amain_total > 0 else None,
            "level_area_kept": None,
            "height_kept_fraction": None,  # filled after threshold
            "base_signal_at_position_rel_main": round(base_overlap, 6),
            "base_signal_at_position_rel_level": round(base_overlap / level, 3) if level > 0 else None,
            "matches_delta_table": avoid_check(dmono, table, float(cfg.get("avoid_tol_da", 0.01))),
            "_h_total": h_total,
            "_h_kept": 0.0,
            "_a_kept": 0.0,
            "_amain": amain_total,
        }
        if row["base_signal_at_position_rel_level"] and row["base_signal_at_position_rel_level"] > 0.3:
            warn(f"{row['name']}: the base already has signal at this mass "
                 f"({row['base_signal_at_position_rel_level']:.2f}× the injected level at the apex scan); "
                 "recall on this species is confounded")
        truth.append(row)

    # render scan by scan
    new_arrays = {}
    for t, sp in enumerate(scans):
        pts = add_points[t]
        if not pts:
            continue
        mz, base = sp.mz, sp.inten
        regions = sorted((mu - 5 * s, mu + 5 * s) for mu, s, h, i in pts)
        merged = []
        for lo, hi in regions:
            if merged and lo <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], hi)
            else:
                merged.append([lo, hi])
        new_mz = []
        for lo, hi in merged:
            new_mz.append(grid_points(mz, lo, hi, model))
        new_mz = np.concatenate(new_mz) if new_mz else np.array([])
        # keep only new points that are not already on the grid
        if len(new_mz):
            j = np.searchsorted(mz, new_mz)
            left = np.abs(new_mz - mz[np.clip(j - 1, 0, len(mz) - 1)])
            right = np.abs(mz[np.clip(j, 0, len(mz) - 1)] - new_mz)
            near = np.minimum(left, right) < 0.5 * model.spacing(new_mz)
            new_mz = np.unique(new_mz[~near])
        all_mz = np.concatenate([mz, new_mz])
        is_new = np.concatenate([np.zeros(len(mz), bool), np.ones(len(new_mz), bool)])
        all_base = np.concatenate([base, np.zeros(len(new_mz))])
        order = np.argsort(all_mz, kind="stable")
        all_mz, is_new, all_base = all_mz[order], is_new[order], all_base[order]
        inj = np.zeros_like(all_mz)
        inj_by = {}
        apex_idx = []
        for mu, s, h, ti in pts:
            lo, hi = np.searchsorted(all_mz, mu - 5 * s), np.searchsorted(all_mz, mu + 5 * s)
            v = h * model.shape((all_mz[lo:hi] - mu) / s)
            inj[lo:hi] += v
            # only the +-SHAPE_HALF sigma core counts toward area, as for the main
            clo, chi = np.searchsorted(all_mz, mu - SHAPE_HALF * s), np.searchsorted(all_mz, mu + SHAPE_HALF * s)
            inj_by.setdefault(ti, []).append((clo, chi, h, mu, s))
            ai = int(np.clip(np.searchsorted(all_mz, mu), 0, len(all_mz) - 1))
            apex_idx.append((ai, h, ti))
        if thr_mode == "none":
            thr = np.zeros_like(all_mz)
        elif isinstance(thr_mode, (int, float)):
            thr = np.full_like(all_mz, float(thr_mode))
        else:
            thr = thr_fns[t](all_mz)
        empty = is_new | (all_base <= 0)
        noise = np.zeros_like(all_mz)
        if thr_mode != "none":
            noise[empty] = rng.normal(0.0, gap_frac * thr[empty])
        total = all_base + inj + noise
        keep_val = np.where(empty, total >= thr, True)
        final = np.where(empty, np.where(keep_val, total, all_base), all_base + inj)
        drop = is_new & ~keep_val
        for ai, h, ti in apex_idx:
            if not drop[ai]:
                truth[ti]["_h_kept"] += h
        sp_all = model.spacing(all_mz)
        for ti, lst in inj_by.items():
            for clo, chi, h, mu, s in lst:
                seg = slice(clo, chi)
                v = h * model.shape((all_mz[seg] - mu) / s)
                truth[ti]["_a_kept"] += float(np.sum(np.where(drop[seg], 0.0, v) * sp_all[seg]))
        out_mz, out_int = all_mz[~drop], np.clip(final[~drop], 0, None)
        new_arrays[sp.index] = (out_mz, out_int)
    for row in truth:
        row["height_kept_fraction"] = round(row["_h_kept"] / row["_h_total"], 4) if row["_h_total"] else 0.0
        if row["_amain"] > 0:
            row["level_area_kept"] = round(row["_a_kept"] / row["_amain"], 6)
            if row["level_basis"] == "area":
                # the amount injected; what the threshold drops is part of what a
                # deconvolution must cope with, as on a real instrument
                row["level_realised"] = row["level_area_injected"]
    return new_arrays, truth


def grid_points(mz, lo, hi, model):
    """Points of the instrument's sampling grid between lo and hi, phased on
    the nearest stored point.  The grid is uniform in u = mz^(1-c) (log for c=1)."""
    a, c = model.spacing_a, model.spacing_c
    center = (lo + hi) / 2
    j = int(np.clip(np.searchsorted(mz, center), 0, len(mz) - 1))
    if j > 0 and abs(mz[j - 1] - center) < abs(mz[j] - center):
        j -= 1
    ref = mz[j]
    if abs(c - 1) < 1e-6:
        fwd, inv, du = np.log, np.exp, a
    else:
        e = 1 - c
        fwd = lambda x: np.power(x, e)
        inv = lambda u: np.power(u, 1 / e)
        du = abs(e) * a
    u0, ulo, uhi = fwd(ref), fwd(lo), fwd(hi)
    if ulo > uhi:
        ulo, uhi = uhi, ulo
    k0, k1 = math.floor((ulo - u0) / du), math.ceil((uhi - u0) / du)
    if k1 - k0 > 200000:
        raise ValueError("grid region too large; check the spacing model")
    u = u0 + du * np.arange(k0, k1 + 1)
    x = inv(u)
    return np.sort(x[(x >= lo) & (x <= hi)])


def write_output(cfg, run, new_arrays):
    out = run["output"]
    first_text = True
    n_mod = 0
    with open(out, "wb") as fo:
        pending_tail = None
        for kind, blk in iter_blocks(cfg["input"]):
            if kind == "text":
                if first_text:
                    blk = re.sub(rb"<indexedmzML[^>]*>\s*", b"", blk, count=1)
                    first_text = False
                if pending_tail is not None:
                    fo.write(pending_tail)
                pending_tail = blk
                continue
            if pending_tail is not None:
                fo.write(pending_tail)
                pending_tail = None
            m = re.search(rb'\bindex="(\d+)"', blk[:400])
            idx = int(m.group(1)) if m else -1
            if idx in new_arrays:
                el = etree.fromstring(blk, _PARSER)
                mz, inten = new_arrays[idx]
                blk = write_arrays(el, mz, inten)
                n_mod += 1
            fo.write(blk)
        if pending_tail is not None:
            k = pending_tail.find(b"</mzML>")
            if k >= 0 and b"<indexList" in pending_tail[k:]:
                pending_tail = pending_tail[: k + len(b"</mzML>")] + b"\n"
            fo.write(pending_tail)
    return n_mod


def write_truth(path, truth, model, cfg, run, f_main):
    cols = [k for k in truth[0] if not k.startswith("_")] if truth else []
    with open(path, "w", newline="", encoding="utf-8") as fh:
        fh.write(f"# spikegen {__version__}; input={cfg['input']}; output={run['output']}\n")
        fh.write(f"# main={formula_str(f_main)} mono={mono_mass(f_main):.5f} polarity={cfg.get('polarity','negative')}\n")
        fh.write(f"# R(m/z 1000)={model.resolution_at(1000.0):.0f}; FWHM=a*mz^c a={model.fwhm_a:.4g} c={model.fwhm_c:.3f}\n")
        fh.write(f"# grid spacing a={model.spacing_a:.4g} c={model.spacing_c:.3f}; calibration offset {model.ppm_offset:+.2f} ppm applied to injected masses\n")
        fh.write(f"# intensity_per_charge={model.intensity_per_charge:.4g}" + (f" at injection time {model.it_ref:.4g} ms (scaled per scan by it_ref/it)" if model.it_ref else "") + f" ({model.q_source})\n")
        fh.write(f"# threshold={cfg.get('threshold','auto')}; gap noise sigma = {cfg.get('gap_noise_sigma_frac', 1/3):.3g} x threshold; seed={run.get('seed', cfg.get('seed', 0))}\n")
        for n in model.notes:
            fh.write(f"# {n}\n")
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for row in truth:
            w.writerow(row)


def run_all(cfg_path, inspect_only=False):
    with open(cfg_path, encoding="utf-8") as fh:
        cfg = Config(json.load(fh))
    table = load_delta_table(cfg["delta_table"]) if cfg.get("delta_table") else None
    f_main = main_species(cfg)
    charges = list(cfg["main"]["charges"])
    pol = cfg.get("polarity", "negative")
    info(f"main {formula_str(f_main)}  mono {mono_mass(f_main):.4f}  avg {avg_mass(f_main):.4f}")
    scans = load_target_scans(cfg)
    info(f"{len(scans)} profile MS1 scans in {cfg['rt_window'][0]}–{cfg['rt_window'][1]} min")
    model = build_instrument(cfg, scans, f_main, charges)
    info(f"R at m/z 1000 ≈ {model.resolution_at(1000.0):,.0f} (FWHM ∝ m/z^{model.fwhm_c:.2f}); "
         f"grid spacing ∝ m/z^{model.spacing_c:.2f}; calibration {model.ppm_offset:+.2f} ppm")
    info(f"intensity per charge ≈ {model.intensity_per_charge:.4g}"
         + (f" at {model.it_ref:.3g} ms injection time" if model.it_ref else "") + f" ({model.q_source})")
    for n in model.notes:
        info(n)
    lo, hi = cfg["rt_window"]
    shifts = [float(imp.get("rt_shift", 0.0)) for run in cfg.get("runs", []) for imp in run["impurities"]]
    wlo, whi = lo + min([0.0] + shifts), hi + max([0.0] + shifts)
    write_scans = scans if (wlo, whi) == (lo, hi) else load_target_scans(cfg, (wlo, whi))
    if (wlo, whi) != (lo, hi):
        info(f"impurities with rt_shift land in {wlo:.2f}–{whi:.2f} min: {len(write_scans)} scans")
    rts_main = np.array([s.rt_min for s in scans])
    thr_fns = [estimate_threshold(s.mz, s.inten) for s in write_scans]
    t_apex_probe = estimate_threshold(scans[len(scans) // 2].mz, scans[len(scans) // 2].inten)(np.array([1000.0]))[0]
    info(f"stored-point floor (threshold) at m/z 1000, middle scan ≈ {t_apex_probe:.4g}")
    Hmain = main_heights(scans, f_main, charges, model, pol)
    basis = cfg.get("level_basis", "area")
    if basis not in ("area", "height"):
        raise SystemExit("level_basis must be 'area' or 'height'")
    Amain = main_areas(scans, f_main, charges, model, pol) if basis == "area" else None
    in_window = None
    if Amain is not None:
        # how much of the main's signal the rt_window holds (the impurity copies the main's
        # elution inside the window only); measured on the wider write window
        Aw = main_areas(write_scans, f_main, charges, model, pol) if write_scans is not scans else Amain
        in_window = float(Amain.sum() / Aw.sum()) if Aw.sum() > 0 else None
        if in_window is not None:
            info(f"rt_window holds {in_window:.1%} of the main's signal within {wlo:.2f}–{whi:.2f} min"
                 + ("; widen rt_window if the main's tails matter" if in_window < 0.97 else ""))
    info(f"level basis: {basis}" + (f"; peak area = {shape_integral(model):.3f} x height x sigma within ±{SHAPE_HALF:g} sigma" if Amain is not None else ""))
    zsum = Hmain.sum(axis=0)
    info("main height share by charge: " + ", ".join(
        f"{z}:{v / zsum.sum():.2f}" for z, v in zip(charges, zsum)))
    if inspect_only:
        return
    for run in cfg["runs"]:
        arrays, truth = inject_run(cfg, run, write_scans, f_main, charges, model, Hmain, table, thr_fns,
                                   rts_main, Amain)
        if Amain is not None and cfg.get("calibrate_area", False):
            # one re-injection, same seed, level scaled so the area kept after the threshold
            # matches the target (the threshold drops low points of weak peaks)
            scale = [(row["level_target"] / row["level_area_kept"]) if row["level_area_kept"] else 1.0
                     for row in truth]
            scale = [min(max(x, 0.5), 3.0) for x in scale]
            arrays, truth = inject_run(cfg, run, write_scans, f_main, charges, model, Hmain, table, thr_fns,
                                       rts_main, Amain, scale)
        n_mod = write_output(cfg, run, arrays)
        for row in truth:
            row["main_signal_in_rt_window"] = None if in_window is None else round(in_window, 4)
            row["level_vs_whole_main"] = (None if in_window is None or row["level_realised"] is None
                                          else round(row["level_realised"] * in_window, 6))
        write_truth(run["truth"], truth, model, cfg, run, f_main)
        info(f"{run['output']}: {n_mod} spectra changed; truth → {run['truth']}")
        for row in truth:
            info(f"  {row['name']}: target {row['level_target']:.4%} ({row['level_basis']}), realised {row['level_realised']:.4%}, "
                 f"height ratio {row['level_height']:.4%}, "
                 f"{row['ions_injected']} ions, kept after threshold {row['height_kept_fraction']:.1%}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config")
    ap.add_argument("--inspect", action="store_true", help="estimate the instrument model only; write nothing")
    a = ap.parse_args(argv)
    run_all(a.config, a.inspect)


if __name__ == "__main__":
    main()
