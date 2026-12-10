"""A peak-level test of the charge states listed with a species.

The fit gives an amount to every charge state at which signal lies in a species' window, and the
decoder's gate confirms a state by its envelope as a whole. Neither looks at single isotope
peaks, so a state can be listed whose window holds another compound's ions. This test reads the
species' own isotope peaks at its strongest listed charge state (the reference: the peaks of its
summed apex spectrum that lie on one comb of spacing 1/z) and asks of every other fitted state
whether the same neutral isotope masses show there: signal at the m/z they predict, with heights
like the reference's, on a trace that peaks with the species and follows the reference's trace.

It changes which states tables list as the species' own (:meth:`Species.listed_charges`) and
marks a reference envelope that does not look like one species. It changes no amount, mass or
species. Where it cannot be made (isotopes not resolved, centroided scans, no reference with
three peaks on a comb) the states stay as the decoder's gate left them.

The thresholds were set by hand on six public oligonucleotide runs against a reading of six
cases by eye; at decoy masses none of 4738 states passed (dev/next-version notes).
"""
from __future__ import annotations

import time
from typing import Any

import numpy as np

from ..chem.adducts import carrier_mass

#: spacing of the isotope peaks of a neutral species (Da)
ISO = 1.00335
#: the reference spectrum: the scans within this of the species' apex, summed (min)
SPECTRUM_HALF_MIN = 0.05
#: the trace of a tested state must peak within this of the species' apex, and be the highest
#: point within ``APEX_LOCAL_MIN`` of that peak (min)
APEX_WITHIN_MIN = 0.12
APEX_LOCAL_MIN = 0.2
#: the traces are compared over this either side of the apex (min)
TRACE_HALF_MIN = 0.3
#: reference peaks: local maxima at least this share of the tallest, within ``COMB_OFF`` of a
#: whole number of isotope spacings from the tallest; at least ``TEMPLATE_MIN_PEAKS`` of them
TEMPLATE_MIN_REL = 0.08
COMB_OFF = 0.15
TEMPLATE_MIN_PEAKS = 3
#: a tested state must show signal at this share of the reference peaks of relative height
#: ``STRONG_REL`` or more
STRONG_REL = 0.3
FOUND_MIN = 0.6
#: its heights at the predicted m/z must correlate with the reference's (Pearson, four peaks or
#: more; with three, the cosine)
SHAPE_MIN = 0.7
COSINE_MIN = 0.9
#: and its trace with the reference's
TRACE_R_MIN = 0.7
#: a second top of the reference envelope counts where it stands this far (relative height)
#: above the dip before it
TOP_STEP = 0.15
#: below this share of the reference window's peak height on the comb, the envelope is marked
PURITY_MIN = 0.7
#: isotope peaks count as resolved where their spacing is this many peak widths (FWHM) or more:
#: baseline-resolved, so that each top is one isotope peak (at two widths a 7 kDa species on a
#: time-of-flight instrument of 15 000 was tested and its real states failed)
RESOLVED_FWHM = 4.0
#: how many of the listed states are tried as the reference, strongest first
REFERENCE_TRIES = 3
#: the flag of a species whose reference envelope has several tops or peaks off the comb
ATYPICAL_FLAG = "atypical_envelope"

REFERENCE, CONFIRMED, NOT_CONFIRMED, UNTESTED = "reference", "confirmed", "not confirmed", "untested"


def _half_window(mass: float) -> float:
    """Half width (Da, neutral) of the window the reference peaks are read in."""
    return 3.0 + 0.5 * min(1.0, mass / 5000.0)


def _maxima(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if x.size < 3:
        return np.zeros(0), np.zeros(0)
    pk = np.flatnonzero((y[1:-1] > y[:-2]) & (y[1:-1] >= y[2:])) + 1
    return x[pk], y[pk]


def envelope_tops(heights) -> int:
    """The number of tops of an envelope given as peak heights relative to the tallest, in mass
    order: a top counts where the heights fall ``TOP_STEP`` or more after rising as much. One
    species has one (a pattern of chlorine or bromine has more)."""
    tops = 0
    lowest = cur = 0.0
    for v in [float(h) for h in heights] + [0.0]:
        if v > cur:
            cur = v
        elif cur - v >= TOP_STEP and cur - lowest >= TOP_STEP:
            tops += 1
            lowest = cur = v
        if v < lowest:
            lowest = cur = v
    return tops


class _Scans:
    """The MS1 scans of one polarity, as the test reads them."""

    def __init__(self, run, polarity: int):
        self.run = run
        self.frames = [f for f in run.frames(polarity) if f.ms_level == 1 and f.mz.size]
        self.t = np.array([f.rt for f in self.frames], dtype=float)
        self.profile = bool(self.frames) and all(f.is_profile is True for f in self.frames)
        if self.frames:
            # the widest extent any scan shows: a thresholded scan starts at its first ion, not
            # at the start of the scan range
            self.mz_min = float(min(f.mz[0] for f in self.frames))
            self.mz_max = float(max(f.mz[-1] for f in self.frames))
        else:
            self.mz_min = self.mz_max = 0.0
        # a thresholded scan is zero between its peaks; a full profile has a noise floor, read
        # on one scan (0 where the scans are thresholded)
        self.sigma = 0.0
        if self.frames:
            from ..chem.instrument import estimate_noise_sigma

            mid = self.frames[len(self.frames) // 2].intensity
            if np.mean(mid > 0) > 0.9:
                self.sigma = estimate_noise_sigma(mid)

    def around(self, rt: float) -> np.ndarray:
        """The scans within ``SPECTRUM_HALF_MIN`` of ``rt`` (the nearest one where none is)."""
        idx = np.flatnonzero(np.abs(self.t - rt) <= SPECTRUM_HALF_MIN)
        return idx if idx.size else np.array([int(np.argmin(np.abs(self.t - rt)))])

    def window(self, idx: np.ndarray, lo: float, hi: float) -> tuple[np.ndarray, np.ndarray]:
        """The scans ``idx`` summed between the m/z ``lo`` and ``hi``: m/z and intensity. Only
        the window is summed: a full-profile scan holds some 10^5 points."""
        s = self.run.sum_frames([self.frames[i].sliced(lo, hi) for i in idx])
        x = np.asarray(s.mz, dtype=float)
        y = np.asarray(s.intensity, dtype=float)
        if x.size > 1 and np.any(np.diff(x) < 0):
            o = np.argsort(x, kind="stable")
            x, y = x[o], y[o]
        return x, y

    def comb_trace(self, p: np.ndarray, rt: float, tol: float) -> tuple[np.ndarray, np.ndarray]:
        """Per scan within reach of ``rt``, the summed heights at the m/z ``p`` (each the tallest
        point within ``tol``, relative)."""
        idx = np.flatnonzero(np.abs(self.t - rt) <= TRACE_HALF_MIN + APEX_LOCAL_MIN)
        y = np.zeros(idx.size)
        lo, hi = p * (1.0 - tol), p * (1.0 + tol)
        for k, i in enumerate(idx):
            f = self.frames[i]
            a = np.searchsorted(f.mz, lo)
            b = np.searchsorted(f.mz, hi)
            for u, v in zip(a, b):
                if v > u:
                    y[k] += float(f.intensity[u:v].max())
        return self.t[idx], y


def _heights(x: np.ndarray, y: np.ndarray, p: np.ndarray, tol: float) -> np.ndarray:
    out = np.zeros(p.size)
    a = np.searchsorted(x, p * (1.0 - tol))
    b = np.searchsorted(x, p * (1.0 + tol))
    for i, (u, v) in enumerate(zip(a, b)):
        if v > u:
            out[i] = y[u:v].max()
    return out


def _template(x, y, mass: float, z: int, carrier: float):
    """The species' isotope peaks at charge ``z``: neutral masses, relative heights, the share
    of the window's peak height on the comb and the envelope's tops; None with fewer than
    ``TEMPLATE_MIN_PEAKS`` on one comb."""
    c = mass / z + carrier
    w = _half_window(mass) / z
    a, b = np.searchsorted(x, [c - w, c + w])
    px, py = _maxima(x[a:b], y[a:b])
    if px.size < TEMPLATE_MIN_PEAKS:
        return None
    keep = py >= TEMPLATE_MIN_REL * py.max()
    px, py = px[keep], py[keep]
    k = (px - px[int(np.argmax(py))]) * z / ISO
    on = np.abs(k - np.round(k)) <= COMB_OFF
    purity = float(py[on].sum() / py.sum())
    px, py = px[on], py[on]
    if px.size < TEMPLATE_MIN_PEAKS:
        return None
    h = py / py.max()
    return (px - carrier) * z, h, purity, envelope_tops(h)


def _test_state(scans: _Scans, x, y, floor, masses, heights, z: int, carrier: float, rt: float,
                t_ref, y_ref, tol: float) -> dict[str, Any]:
    p = masses / z + carrier
    o = _heights(x, y, p, tol)
    strong = heights >= STRONG_REL
    found = float(np.mean(o[strong] > floor))
    pearson = cosine = None
    if o.any():
        cosine = float((o * heights).sum() / (np.linalg.norm(o) * np.linalg.norm(heights)))
        if o.size >= 4 and o.std() > 0 and heights.std() > 0:
            pearson = float(np.corrcoef(o, heights)[0, 1])
    # how much of the peak height around the predicted positions lies on them
    a, b = np.searchsorted(x, [p.min() - 0.3 / z, p.max() + 0.3 / z])
    px, py = _maxima(x[a:b], y[a:b])
    purity = 0.0
    if px.size and py.sum() > 0:
        d = np.min(np.abs(px[:, None] - p[None, :]) / p[None, :], axis=1)
        purity = float(py[d <= tol].sum() / py.sum())
    t, tr = scans.comb_trace(p, rt, tol)
    m = np.abs(t - rt) <= TRACE_HALF_MIN
    r = 0.0
    if m.sum() >= 3 and tr[m].std() > 0 and y_ref[m].std() > 0:
        r = float(np.corrcoef(tr[m], y_ref[m])[0, 1])
    near_apex = np.abs(t - rt) <= APEX_WITHIN_MIN
    apex = False
    if near_apex.any():
        ia = int(np.argmax(np.where(near_apex, tr, -1.0)))
        apex = bool(tr[ia] > 0 and tr[ia] >= 0.999 * tr[np.abs(t - t[ia]) <= APEX_LOCAL_MIN].max())
    shape_ok = (pearson >= SHAPE_MIN) if pearson is not None else (
        cosine is not None and cosine >= COSINE_MIN)
    if not o.any():
        reason = "no signal at the m/z its isotope peaks predict"
    elif found < FOUND_MIN:
        reason = "signal at fewer than 60 % of the strong isotope peaks"
    elif not shape_ok:
        reason = "peak heights unlike the reference state's"
    elif not apex:
        reason = "its trace does not peak with the species"
    elif r < TRACE_R_MIN:
        reason = "its trace does not follow the reference state's"
    else:
        reason = ""
    return {"status": NOT_CONFIRMED if reason else CONFIRMED, "reason": reason,
            "found": round(found, 3),
            "shape": None if (pearson if pearson is not None else cosine) is None
            else round(pearson if pearson is not None else cosine, 3),
            "shape_by": "pearson" if pearson is not None else "cosine",
            "purity": round(purity, 3), "trace_r": round(r, 3), "apex": apex}


def _untested(species, reason: str) -> dict[str, Any]:
    return {"status": UNTESTED, "reason": reason, "reference_charge": None, "states": {}}


def check_species(species, scans: _Scans, instrument, tolerance_ppm: float = 10.0) -> dict:
    """The test's record for one species (see the module text):

    ``{"status": "tested" | "untested", "reason", "reference_charge", "template_peaks",
    "envelope_tops", "template_purity", "atypical_envelope", "tolerance_ppm", "states"}``,
    ``states`` mapping each fitted charge state to ``{"status": "reference" | "confirmed" |
    "not confirmed" | "untested", "reason", "found", "shape", "shape_by", "purity", "trace_r",
    "apex"}`` (the measures only for a tested state)."""
    fitted = sorted(int(z) for z, v in species.charges.items() if v > 0)
    if len(fitted) < 2:
        return _untested(species, "one charge state")
    if not scans.frames:
        return _untested(species, "no scans of its polarity")
    if not scans.profile:
        return _untested(species, "centroided scans")
    carrier = carrier_mass(species.polarity)
    mass = float(species.mass_average if species.mass_average is not None else species.mass)
    rt = float(species.rt_apex)
    tol = float(tolerance_ppm) * 1e-6
    idx = scans.around(rt)
    # the level below which a point of the summed scans is no signal
    floor = 3.0 * scans.sigma * float(np.sqrt(idx.size))

    def centre(z: int) -> tuple[float, float]:
        return mass / z + carrier, _half_window(mass) / z

    def resolved(z: int) -> bool:
        return instrument is None or ISO / z >= RESOLVED_FWHM * float(instrument.fwhm(centre(z)[0]))

    def in_range(z: int) -> bool:
        c, w = centre(z)
        return scans.mz_min + w <= c <= scans.mz_max - w

    spectra: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def spectrum(z: int) -> tuple[np.ndarray, np.ndarray]:
        """The summed scans around the species' window at charge ``z``."""
        if z not in spectra:
            c, w = centre(z)
            pad = w + 0.35 / z + 2.0 * tol * c
            spectra[z] = scans.window(idx, c - pad, c + pad)
        return spectra[z]

    gate = species.confirmed_charges
    cands = [z for z in fitted if (gate is None or z in gate) and in_range(z)] or [
        z for z in fitted if in_range(z)]
    cands = [z for z in cands if resolved(z)]
    if not cands:
        return _untested(species, "isotope peaks not resolved")

    def height(z: int) -> float:
        c, w = centre(z)
        x, y = spectrum(z)
        a, b = np.searchsorted(x, [c - w, c + w])
        return float(y[a:b].max()) if b > a else 0.0

    ref = tpl = None
    for z in sorted(cands, key=height, reverse=True)[:REFERENCE_TRIES]:
        tpl = _template(*spectrum(z), mass, z, carrier)
        if tpl is not None:
            ref = z
            break
    if ref is None:
        return _untested(species, "no reference state with three isotope peaks on one comb")
    masses, heights, purity, tops = tpl
    t_ref, y_ref = scans.comb_trace(masses / ref + carrier, rt, tol)
    states: dict[int, dict] = {ref: {"status": REFERENCE, "reason": ""}}
    for z in fitted:
        if z == ref:
            continue
        p = masses / z + carrier
        if p.min() < scans.mz_min or p.max() > scans.mz_max:
            states[z] = {"status": UNTESTED, "reason": "outside the scan range"}
        elif not resolved(z):
            states[z] = {"status": UNTESTED, "reason": "isotope peaks not resolved"}
        else:
            states[z] = _test_state(scans, *spectrum(z), floor, masses, heights, z, carrier, rt,
                                    t_ref, y_ref, tol)
    return {"status": "tested", "reason": "", "reference_charge": int(ref),
            "template_peaks": int(masses.size), "envelope_tops": int(tops),
            "template_purity": round(purity, 3),
            "atypical_envelope": bool(tops >= 2 or purity < PURITY_MIN),
            "tolerance_ppm": float(tolerance_ppm), "states": states}


def check_charge_states(species_list, run, instrument, tolerance_ppm: float = 10.0) -> dict:
    """Run the test on every species of ``species_list`` against the scans of ``run`` (the
    analysis window's), set each one's ``charge_check`` record and the ``ATYPICAL_FLAG`` flag,
    and return the run's counts: ``{"tested", "untested", "states_confirmed",
    "states_not_confirmed", "states_untested", "atypical_envelopes", "tolerance_ppm",
    "seconds"}``. Amounts, masses and species are not touched."""
    t0 = time.perf_counter()
    scans: dict[int, _Scans] = {}
    out = {"tested": 0, "untested": 0, "states_confirmed": 0, "states_not_confirmed": 0,
           "states_untested": 0, "atypical_envelopes": 0, "tolerance_ppm": float(tolerance_ppm)}
    for s in species_list:
        pol = int(s.polarity)
        if pol not in scans:
            scans[pol] = _Scans(run, pol)
        rec = check_species(s, scans[pol], instrument, tolerance_ppm)
        s.charge_check = rec
        if ATYPICAL_FLAG in s.flags:
            s.flags.remove(ATYPICAL_FLAG)
        if rec["status"] != "tested":
            out["untested"] += 1
            continue
        out["tested"] += 1
        for st in rec["states"].values():
            if st["status"] == CONFIRMED:
                out["states_confirmed"] += 1
            elif st["status"] == NOT_CONFIRMED:
                out["states_not_confirmed"] += 1
            elif st["status"] == UNTESTED:
                out["states_untested"] += 1
        if rec["atypical_envelope"]:
            out["atypical_envelopes"] += 1
            s.flags.append(ATYPICAL_FLAG)
    out["seconds"] = round(time.perf_counter() - t0, 3)
    return out


def check_text(record: dict | None) -> str:
    """One line for tables: how the listed charge states of a species were decided."""
    if not record:
        return ""
    if record.get("status") != "tested":
        return f"not tested: {record.get('reason')}" if record.get("reason") else "not tested"
    text = f"isotope peaks, reference z = {record['reference_charge']}"
    if record.get("atypical_envelope"):
        tops = record.get("envelope_tops", 1)
        text += (f"; reference envelope has {tops} tops" if tops >= 2
                 else "; reference envelope has peaks off its comb")
    return text
