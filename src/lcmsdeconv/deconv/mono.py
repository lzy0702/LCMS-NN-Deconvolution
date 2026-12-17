"""Monoisotopic masses of components whose isotopes the instrument resolves.

A species is always reported with its average mass; this module reads its monoisotopic mass
where the data allow it (docs/usage.md, "Monoisotopic and average masses"). The monoisotopic mass
is IUPAC's: the molecule built from the most abundant isotope of each element
(:attr:`lcmsdeconv.chem.formula.Formula.mono_mass`), the lowest-mass peak of the pattern for
CHNOPS and most elements, not for boron, iron, selenium or platinum.

A component's templates are the class's isotope pattern placed at its template mass. Where the
instrument resolves the isotopes of a charge state (their spacing, 1.00336 / z, is at least
``min_spacing_fwhm`` peak widths of the method's instrument model), the component's own base-form
signal there (the region's grid view less every fitted template but this component's base-form
ones) is cut into one window per tooth of the comb, the comb's phase and coherence are read off
that signal, and the tooth areas are compared with the class pattern placed at integer offsets of
up to ``MAX_SHIFT`` teeth from the template's own. :func:`tooth_evidence` keeps what was read (per
charge state: each tooth's area, its noise variance and its centroid, and the width of the
comb's tallest peak on the profile), and :func:`decide` names the tooth the molecule's
monoisotopic peak sits on, or the first guard (:data:`RULE`) that refuses it. The species then
combines its pieces' readings (:func:`combine`) and checks the result against its own average
mass (:func:`consistent`; :func:`lcmsdeconv.process.apply_mass_type`).
"""

from __future__ import annotations

import numpy as np

from ..chem.adducts import AdductState, carrier_mass
from ..chem.classes import class_isotope_pattern
from .templates import build_template

#: the 13C - 12C spacing (Da)
ISOTOPE_DA = 1.0033548
#: tooth offsets tried either side of the template's own
MAX_SHIFT = 3

#: the decision's settings (:func:`decide`)
RULE = {
    "min_share": 0.01,      # class pattern's monoisotopic peak, of its tallest isotopologue
    "min_snr": 5.0,         # predicted monoisotopic tooth over its windows' noise
    "rel_err": 0.25,        # relative error of a class-pattern tooth (composition), chi-square
    "floor_err": 0.02,      # ... and an error of this share of the pattern's tallest tooth
    "min_margin": 9.0,      # chi-square of either neighbouring offset over the best one
    "min_present": 0.7,     # the monoisotopic tooth holds this share of its prediction
    "max_present": 2.0,     # ... and at most this
    "below_frac": 0.5,      # the tooth below holds less than this times what a pick one tooth
                            # too high would put there (the class's a0 / a1 of the prediction)
    "min_agree": 0.75,      # share of the read intensity whose charge states name the tooth
    "single_min_share": 0.5,  # one resolved charge state: class mono share at least this
    "min_ratio01": 0.5,     # the first two teeth's ratio over the class's: at least this ...
    "max_ratio01": 2.0,     # ... and at most this (a blend of two species a dalton apart)
    "lowest_sigmas": 5.0,   # the lowest significant tooth, recorded (not a guard): this many
    "lowest_frac": 0.02,    # noise sigmas and this share of the tallest tooth
    "max_overlap": 1.0,     # other components' templates at the monoisotopic tooth and the one
                            # below, of its prediction
    "centroid_share": 0.5,  # the mass is the monoisotopic peak's own centroid where the class's
    "centroid_snr": 20.0,   # monoisotopic share and the peak's S/N are at least these; else the
                            # comb's position for it (its phase read on every tooth)
    # the offset fit may move the class's monoisotopic tooth by min_n .. max_n teeth ("offset"
    # beyond): +1 for a molecule lighter in heavy isotopes than its class (phosphodiester DNA
    # under ps_rna), -1 for one heavier (chlorine, bromine, copper, sulfur-rich peptides, an
    # average mass read half a dalton heavy); -1 is refused where the class is its family's
    # heaviest (CompoundClass.isotope_ceiling: the phosphorothioates): there it is two species a
    # dalton apart, or an average mass a blend pulled up
    "min_n": -1,
    "max_n": 1,
    "ceiling": True,        # no offset -1 under an isotope-ceiling class
    "below2_frac": 0.3,     # a tooth two or three below the pick holding this share of the pick's
    "below2_snr": 5.0,      # area at this S/N: a pattern rising in two-dalton steps ("below2")
    "min_coherence": 0.2,   # the own signal's comb coherence over the resolved windows ("incoherent")
    "max_width": 1.4,       # the comb's tallest peak's FWHM over the model's ("resolution")
}

#: a reading's monoisotopic mass may differ from its species' average mass minus the class's
#: offset by at most this (Da) ("inconsistent", :func:`consistent`)
MAX_INCONSISTENCY_DA = 1.2

#: isotope families (:func:`isotope_families`): where the class pattern (a CHNOPS average) does
#: not describe a molecule's isotopes (chlorine, bromine, sulfur, metals), the fit reports the
#: heavier (or lighter) isotopologues it cannot explain as species of their own, and each reads
#: its own lowest peak as "monoisotopic", whole isotope steps off the molecule's. A reading is
#: withheld where a co-eluting species' reading lies up to ``FAMILY_STEPS`` nominal daltons
#: from it, within the mass differences the isotopes of the elements give per nominal dalton
#: (``FAMILY_STEP_DA``: 10B to 11B 0.99637 Da, 12C to 13C 1.00336 Da; 37Cl - 35Cl is 1.99705 Da,
#: 81Br - 79Br 1.99795, 34S - 32S 1.99580) and ``FAMILY_TOL_DA`` + ``FAMILY_TOL_PPM``: a
#: deamidation (0.98402 Da), a reduction (+H2, 2.01565 Da) or two dalton-apart species read as
#: one (the guards' business) lie outside. Only below ``FAMILY_MAX_MASS``: in a heavier molecule
#: the carbon-13 envelope outweighs one heavy atom's isotopes (at 5 kDa its M+2 is 2.8 times its
#: M, a chlorine adds 0.32) and no isotopologue is reported apart, while a deamidated form's
#: reading, a few ppm off, could fall in the band
FAMILY_STEPS = 2
FAMILY_STEP_DA = (0.99637, 1.00336)
FAMILY_TOL_DA = 0.002
FAMILY_TOL_PPM = 0.5
FAMILY_MAX_MASS = 3000.0
#: ... where the two co-elute (apexes within this, min: an isotopologue has its molecule's trace)
FAMILY_APEX_MIN = 0.1
#: ... and the other carries at least this share of the species' base-form amount (at its form)
FAMILY_FLOOR = 0.02
#: of such a pair the heavier reading is refused, and the lighter one too unless the heavier
#: carries less than this share of its amount: then the lighter one is the molecule and the
#: heavier its isotopologue (one chlorine, sulfur, copper, nickel), whereas where an element's
#: monoisotopic isotope is not its lightest (lithium, boron, iron, selenium, platinum) the
#: heavier member, the monoisotopic one, is the stronger (for one atom of the element)
FAMILY_KEEP_LIGHTER = 0.4
#: a reading is refused ("isotopologue", :func:`isotopologue_below`) where the summed spectrum
#: holds, one or two such isotope steps below its monoisotopic peak at a resolved charge state,
#: a peak of at least this share of that peak's height: the species is then a heavier
#: isotopologue of a molecule there (whether reported or not: an impurity's adduct form, say)
ISOTOPOLOGUE_MIN_SHARE = 0.3


def class_pattern(tmass: float, compound_class: str):
    """The pattern :func:`~lcmsdeconv.deconv.templates.build_template` places at ``tmass``:
    (pattern, neutral tooth masses as templated)."""
    pat = class_isotope_pattern(tmass, compound_class, threshold=1e-3)
    return pat, pat.masses + (tmass - pat.average_mass)


def resolved_charges(mass: float, charges, instrument, polarity: int,
                     min_spacing_fwhm: float) -> list[int]:
    """The charge states (with a fitted intensity) whose isotope spacing is at least
    ``min_spacing_fwhm`` peak widths (FWHM) at their m/z."""
    if instrument is None:
        return []
    carrier = carrier_mass(polarity)
    out = []
    for z, v in charges.items():
        z = int(z)
        if z < 1 or not v > 0:
            continue
        mz = (mass + z * carrier) / z
        fwhm = mz / max(float(instrument.resolving_power(mz)), 1.0)
        if ISOTOPE_DA / z >= min_spacing_fwhm * fwhm:
            out.append(z)
    return sorted(out)


def _model(c, grid, instrument, base_only: bool):
    """Component ``c``'s fitted columns added up on the grid at its template mass (only its
    base-form columns with ``base_only``): (first bin, values)."""
    tmass = c.mass * float(np.exp(c.template_shift))
    temps = []
    for (z, lab), coef in c.columns.items():
        if not coef > 0:
            continue
        base = not lab or lab == "base"
        if base_only and not base:
            continue
        st = AdductState() if base else AdductState.from_label(lab)
        t = build_template(tmass, int(z), grid, instrument, c.compound_class,
                           adduct_mass=st.mass, adduct_label=st.label)
        if t is not None:
            temps.append((t, float(coef)))
    if not temps:
        return 0, np.zeros(0)
    lo = min(int(t.bins.min()) for t, _ in temps)
    y = np.zeros(max(int(t.bins.max()) for t, _ in temps) - lo + 1)
    for t, v in temps:
        y[t.bins - lo] += t.values * v
    return lo, y


def _add(target: np.ndarray, lo: int, y: np.ndarray, sign: float = 1.0) -> None:
    a, b = max(0, lo), min(target.size, lo + y.size)
    if b > a:
        target[a:b] += sign * y[a - lo:b - lo]


class OwnSignal:
    """A component's own base-form signal on the grid, and what the other components' fitted
    templates put there, read on a window of bins at a time (:meth:`window`): the sum of every
    component's model is built once per region, and each component's signal only where its teeth
    are read."""

    def __init__(self, observed: np.ndarray, total: np.ndarray, base, full):
        self.observed, self.total = observed, total
        self.base, self.full = base, full  # (first bin, values) of the component's models

    def window(self, b0: int, b1: int) -> tuple[np.ndarray, np.ndarray]:
        """(own, others) on bins ``b0`` .. ``b1 - 1``: the grid view less every fitted template
        but the component's base-form ones, and every other component's fitted templates, each
        clipped at zero. A stronger species' comb under this one's teeth leaves its misfit in
        the own signal; ``others`` says where."""
        own = self.observed[b0:b1] - self.total[b0:b1]
        _add(own, self.base[0] - b0, self.base[1])
        np.clip(own, 0.0, None, out=own)
        others = self.total[b0:b1].copy()
        _add(others, self.full[0] - b0, self.full[1], -1.0)
        np.clip(others, 0.0, None, out=others)
        return own, others


def read_components(components, observed: np.ndarray, grid, instrument, noise_sigma: float,
                    min_spacing_fwhm: float = 2.0, rule: dict | None = None,
                    raw=None, raw_profile: bool = True) -> None:
    """Attach a monoisotopic reading (``c.mono``, a dict: :func:`decide`, with the evidence it
    was decided on under ``"evidence"``) to every component of a region, on the region's grid
    view ``observed``. ``raw``, the region's summed spectrum (m/z sorted, intensity), gives each
    tooth's centroid on its points within +-1.5 peak widths of the comb (else only the grid's
    whole-window centroid is read) and, on profile data (``raw_profile``), the width of the
    comb's tallest peak."""
    if not components:
        return
    observed = np.asarray(observed)
    total = np.zeros(grid.size)
    models = []
    for c in components:
        full = _model(c, grid, instrument, base_only=False)
        _add(total, *full)
        models.append((_model(c, grid, instrument, base_only=True), full))
    for c, (base, full) in zip(components, models):
        ev = tooth_evidence(c, OwnSignal(observed, total, base, full), grid, instrument,
                            noise_sigma, min_spacing_fwhm, raw=raw, raw_profile=raw_profile)
        c.mono = decide(ev, rule)
        c.mono["evidence"] = ev
        if c.mono["decision"] == "mono" and raw is not None and raw[0] is not None:
            below = isotopologue_below(c.mono["mass"], ev.get("states") or {}, raw, instrument,
                                       grid.polarity)
            if below is not None:
                c.mono.update(decision="isotopologue", mass_read=c.mono["mass"], mass=None,
                              isotopologue=below)


def isotopologue_below(mass: float, states, raw, instrument, polarity: int) -> dict | None:
    """Whether the summed spectrum ``raw`` (m/z sorted, intensity) holds, one or two isotope steps
    of the elements below the monoisotopic peak read at ``mass`` (``FAMILY_STEP_DA`` per nominal
    dalton, +- ``FAMILY_TOL_DA`` + ``FAMILY_TOL_PPM``), a peak at least
    ``ISOTOPOLOGUE_MIN_SHARE`` of that peak's height, summed over the reading's charge states
    ``states``: then the reading names a heavier isotopologue of a molecule there, not a
    molecule's monoisotopic peak. Returns {"steps", "share", "step_da"} of the first such peak,
    else None (always above ``FAMILY_MAX_MASS``). A peak a reduction (+H2) or a deamidation
    (+0.984) below lies outside the band, and its centroid says so."""
    rmz, rint = (np.asarray(raw[0], dtype=float), np.asarray(raw[1], dtype=float))
    if not rmz.size or not states or not mass <= FAMILY_MAX_MASS:
        return None
    carrier = carrier_mass(polarity)
    lo, hi = FAMILY_STEP_DA
    tol = FAMILY_TOL_DA + FAMILY_TOL_PPM * 1e-6 * mass

    def peak(z: int, m0: float, m1: float, fw: float):
        """The tallest point of the m/z window of neutral masses m0 .. m1 (widened by a peak
        width) and its centroid as a neutral mass (points within half a width of it)."""
        a, b = np.searchsorted(rmz, [(m0 + z * carrier) / z - fw, (m1 + z * carrier) / z + fw])
        if b <= a:
            return 0.0, None
        k = a + int(np.argmax(rint[a:b]))
        h = float(rint[k])
        if not h > 0:
            return 0.0, None
        c0, c1 = np.searchsorted(rmz, [rmz[k] - 0.5 * fw, rmz[k] + 0.5 * fw])
        w = np.clip(rint[c0:c1], 0.0, None)
        cen = float(np.sum(w * rmz[c0:c1]) / w.sum()) if w.sum() > 0 else float(rmz[k])
        return h, z * cen - z * carrier

    own_h = 0.0
    found = {1: [0.0, 0.0], 2: [0.0, 0.0]}  # steps: [height, height-weighted neutral mass]
    for z in states:
        z = int(z)
        fw = float(instrument.fwhm((mass + z * carrier) / z))
        own_h += peak(z, mass, mass, 0.5 * fw)[0]
        for k in (1, 2):
            h, cen = peak(z, mass - k * hi - tol, mass - k * lo + tol, fw)
            if cen is not None and h > 0:
                found[k][0] += h
                found[k][1] += h * cen
    if not own_h > 0:
        return None
    for k in (1, 2):
        h, mom = found[k]
        if not h >= ISOTOPOLOGUE_MIN_SHARE * own_h:
            continue
        step = mass - mom / h
        if k * lo - tol <= step <= k * hi + tol:
            return {"steps": k, "share": h / own_h, "step_da": step}
    return None


def peak_width_ratio(rmz, rint, mz_t: float, instrument, core_fwhm: float = 1.5):
    """The FWHM of the raw peak nearest ``mz_t`` over the instrument model's FWHM there: the
    tallest profile point within +-``core_fwhm`` model widths of ``mz_t`` (the comb's position,
    which the grid's bins can put up to a peak width off on an Orbitrap) is the apex, and the
    width is read at the half-maximum crossings within +-``core_fwhm`` model widths of the apex
    (linear interpolation; shape-independent, unlike a second moment, which reads a Lorentzian of
    the model's FWHM 1.4 times as wide). ``2 * core_fwhm`` where a crossing lies beyond that;
    None where the apex has fewer than 5 points about it or no signal."""
    fw = float(instrument.fwhm(mz_t))
    hw = core_fwhm * fw
    lo_i, hi_i = np.searchsorted(rmz, [mz_t - hw, mz_t + hw])
    if hi_i <= lo_i:
        return None
    seg = np.asarray(rint[lo_i:hi_i], dtype=float)
    k0 = lo_i + int(np.argmax(seg))
    top = float(rint[k0])
    if not top > 0:
        return None
    apex = float(rmz[k0])
    lo_i, hi_i = np.searchsorted(rmz, [apex - hw, apex + hw])
    if hi_i - lo_i < 5:
        # few points about the apex: a vendor-thresholded weak peak (not measured), or a profile
        # sampled more coarsely than the model's peak width, the points either side of the apex
        # part of one broad peak (a resolving power the model overstates: measured on them)
        n_pts = len(rmz)
        if not 0 < k0 < n_pts - 1:
            return None
        dl, dr = apex - float(rmz[k0 - 1]), float(rmz[k0 + 1]) - apex
        yl, yr = float(rint[k0 - 1]), float(rint[k0 + 1])
        if not (max(dl, dr) > 0.5 * fw and max(dl, dr) <= 2.0 * hw
                and min(yl, yr) >= 0.1 * top):
            return None
        lo_i, hi_i = np.searchsorted(rmz, [apex - 2.0 * hw, apex + 2.0 * hw])
        lo_i, hi_i = max(0, lo_i - 1), min(n_pts, hi_i + 1)
    x = np.asarray(rmz[lo_i:hi_i], dtype=float)
    y = np.clip(np.asarray(rint[lo_i:hi_i], dtype=float), 0.0, None)
    k = k0 - lo_i
    half = 0.5 * top
    i = k
    while i > 0 and y[i - 1] > half:
        i -= 1
    if i == 0:
        return 2.0 * core_fwhm
    left = x[i - 1] + (half - y[i - 1]) * (x[i] - x[i - 1]) / (y[i] - y[i - 1])
    j = k
    while j < y.size - 1 and y[j + 1] > half:
        j += 1
    if j == y.size - 1:
        return 2.0 * core_fwhm
    right = x[j] + (y[j] - half) * (x[j + 1] - x[j]) / (y[j] - y[j + 1])
    return float(min((right - left) / fw, 2.0 * core_fwhm))


#: the least amount of a charge state, as a share of the species' strongest, for its isotopes to
#: be read for the monoisotopic mass
MIN_STATE_SHARE = 0.02


def tooth_evidence(c, signal: OwnSignal, grid, instrument, noise_sigma: float,
                   min_spacing_fwhm: float = 2.0, raw=None, core_fwhm: float = 1.5,
                   raw_profile: bool = True) -> dict:
    """What the component's own signal (``signal``, :class:`OwnSignal`) holds at the teeth of its
    comb, per resolved charge state: each tooth's area (``o``), its noise variance (``var``), its
    signal's centroid as a neutral mass (``cen``), the other components' templates there
    (``x``), the summed spectrum's centroid and amount within ``core_fwhm`` peak widths of the
    tooth (``cen_raw``, ``a_raw``) and the width of the comb's tallest peak (``width``); the teeth
    (``T``, neutral masses: the class pattern's own teeth at the template mass, extended
    ``MAX_SHIFT`` spacings either way and moved by the comb's phase ``delta``), the comb's
    coherence and the class pattern (``a``, normalized to its tallest isotopologue, at
    ``MAX_SHIFT`` .. ``MAX_SHIFT + len(a) - 1``)."""
    tmass = c.mass * float(np.exp(c.template_shift))
    pat, teeth = class_pattern(tmass, c.compound_class)
    a = pat.abundances / max(float(pat.abundances.max()), 1e-300)
    ev = {"template_mass": float(tmass), "class": c.compound_class, "share": float(a[0]),
          "a": [float(x) for x in a], "states": {}, "delta": None, "T": None,
          "template_mono": float(teeth[0])}
    zs = resolved_charges(tmass, c.charges, instrument, grid.polarity, min_spacing_fwhm)
    # a charge state that holds a few per cent of the strongest one's amount says nothing of the
    # monoisotopic peak that the strong ones do not, and its window holds mostly other signal:
    # the fit gives every charge it is offered some of a full-profile spectrum's floor
    top = max((float(v) for v in c.charges.values()), default=0.0)
    zs = [z for z in zs if float(c.charges.get(z, 0.0)) >= MIN_STATE_SHARE * top]
    ev["resolved"] = zs
    ev["fitted_states"] = sorted(int(z) for z, v in c.charges.items() if v > 0)
    if not zs:
        return ev
    k = int(np.argmax(a))
    spacing = (float(np.mean(np.diff(teeth[max(0, k - 2): k + 3]))) if teeth.size > 2
               else ISOTOPE_DA)
    lo_ext = teeth[0] - spacing * np.arange(MAX_SHIFT, 0, -1)
    hi_ext = teeth[-1] + spacing * np.arange(1, MAX_SHIFT + 1)
    allteeth = np.concatenate([lo_ext, teeth, hi_ext])
    L = allteeth.size
    p_t = complex(np.sum(a * np.exp(2j * np.pi * teeth / spacing)))
    total = 0j
    # the comb coherence of the own signal: |sum w e^(2 pi i m / spacing)| / sum w over the
    # resolved windows (1 for a comb of narrow peaks at the spacing; exp(-3.56 / r^2) for Gaussian
    # peaks at r peak widths apart; near 0 for a signal on no comb of this spacing)
    num_c, den_c = 0j, 0.0
    windows = {}
    for z in zs:
        u0 = np.log(max(allteeth[0] - 0.5 * spacing, 1.0) / z)
        u1 = np.log((allteeth[-1] + 0.5 * spacing) / z)
        b0 = max(0, int(np.ceil((u0 - grid.u_min) / grid.step)))
        b1 = min(grid.size, int(np.ceil((u1 - grid.u_min) / grid.step)))
        if b1 - b0 < 3:
            continue
        m = z * np.exp(grid.u_min + np.arange(b0, b1) * grid.step)
        w, oth = signal.window(b0, b1)
        if not w.sum() > 0:
            continue
        windows[z] = (m, w, oth)
        ph = complex(np.sum(w * np.exp(2j * np.pi * m / spacing)))
        total += ph * np.conj(p_t)
        num_c += ph
        den_c += float(w.sum())
    if not windows or abs(total) <= 0:
        return ev
    ev["coherence"] = float(abs(num_c) / den_c) if den_c > 0 else 0.0
    delta = float(np.angle(total)) / (2.0 * np.pi) * spacing
    T = allteeth + delta
    edges = np.concatenate([T - 0.5 * spacing, [T[-1] + 0.5 * spacing]])
    ev.update({"delta": delta, "T": [float(x) for x in T], "spacing": spacing, "L": L,
               "noise_sigma": float(noise_sigma)})
    for z, (m, w, oth) in windows.items():
        idx = np.searchsorted(edges, m, side="right") - 1
        ok = (idx >= 0) & (idx < L)
        o = np.bincount(idx[ok], weights=w[ok], minlength=L)[:L]
        x = np.bincount(idx[ok], weights=oth[ok], minlength=L)[:L]
        om = np.bincount(idx[ok], weights=(w * m)[ok], minlength=L)[:L]
        nb = np.maximum(np.bincount(idx[ok], minlength=L)[:L], 1)
        with np.errstate(invalid="ignore", divide="ignore"):
            cen = np.where(o > 0, om / np.where(o > 0, o, 1.0), np.nan)
        carrier = carrier_mass(grid.polarity)
        mz_c = (tmass + z * carrier) / z
        # each tooth's centroid on the summed spectrum's own points, within core_fwhm peak
        # widths of the comb: a peak further off (another species' in the same window) is left out
        cen_raw, a_raw = [None] * L, [0.0] * L
        width = None
        if (raw is not None and raw[0] is not None and len(raw[0]) and raw_profile
                and o[MAX_SHIFT:MAX_SHIFT + a.size].max() > 0):
            # the FWHM of the raw peak at the tallest own tooth among the class's teeth, against
            # the model's: half-maximum crossings within +-core_fwhm model widths of its apex
            it = MAX_SHIFT + int(np.argmax(o[MAX_SHIFT:MAX_SHIFT + a.size]))
            width = peak_width_ratio(raw[0], raw[1], (T[it] + z * carrier) / z, instrument,
                                     core_fwhm)
        if raw is not None and raw[0] is not None and len(raw[0]):
            rmz, rint = raw
            for i in range(L):
                mz_t = (T[i] + z * carrier) / z
                hw = core_fwhm * float(instrument.fwhm(mz_t))
                lo_i, hi_i = np.searchsorted(rmz, [mz_t - hw, mz_t + hw])
                if hi_i > lo_i:
                    w_i = np.clip(np.asarray(rint[lo_i:hi_i], dtype=float), 0.0, None)
                    if w_i.sum() > 0:
                        cen_raw[i] = float(np.sum(w_i * z * (np.asarray(rmz[lo_i:hi_i]) - carrier))
                                           / w_i.sum())
                        a_raw[i] = float(w_i.sum())
        ev["states"][int(z)] = {"o": [float(v) for v in o], "x": [float(v) for v in x],
                                "cen_raw": cen_raw, "a_raw": a_raw, "width": width,
                                "var": [float(x) for x in (noise_sigma ** 2) * nb],
                                "cen": [None if not np.isfinite(x) else float(x) for x in cen],
                                "fitted": float(c.charges.get(z, 0.0)),
                                "spacing_fwhm": float(ISOTOPE_DA / z / float(instrument.fwhm(mz_c)))}
    return ev


def _fit_offsets(o: np.ndarray, var: np.ndarray, shape: np.ndarray, rel_err: float,
                 floor: float = 0.0):
    """Per offset n (-MAX_SHIFT .. MAX_SHIFT): the scale of the class pattern moved by n teeth
    and the chi-square of the tooth areas against it, the noise variance widened by
    ``rel_err`` of the prediction (a composition the class does not describe exactly) and by
    ``floor`` of the pattern's tallest tooth (signal the pattern does not predict at all: a
    minor co-eluting species, a peak's tail in the next window)."""
    shifts = list(range(-MAX_SHIFT, MAX_SHIFT + 1))
    chis, scales = [], []
    for n in shifts:
        p = np.roll(shape, n)
        den = float(np.sum(p * p / var))
        s = max(0.0, float(np.sum(p * o / var)) / den) if den > 0 else 0.0
        v = var + (rel_err * s * p) ** 2 + (floor * s * float(p.max())) ** 2
        r = o - s * p
        chis.append(float(np.sum(r * r / v)))
        scales.append(s)
    return shifts, np.array(chis), np.array(scales)


#: the class pattern's error per tooth in the +1 Da blend fit (:func:`plus1_blend`), of the
#: tooth's prediction: the composition the class does not describe exactly
PLUS1_PATTERN_ERR = 0.02


def plus1_blend(areas: np.ndarray, var: np.ndarray, pattern: np.ndarray, mi: int,
                pattern_err: float = PLUS1_PATTERN_ERR) -> tuple[float, float] | None:
    """The share of a co-eluting form one tooth heavier in the summed tooth areas, and its
    standard error: ``areas`` fitted from the monoisotopic tooth ``mi`` up as the class
    ``pattern`` (placed on its teeth) plus the same pattern moved up one tooth, weighted by the
    noise ``var`` widened by ``pattern_err`` of each tooth's prediction. A deamidated form
    (+0.984 Da), a C-terminal acid beside its amide or a cytidine deaminated to uridine puts its
    peaks 0.02 Da from the parent's next isotope peaks, which no resolving power of these methods
    separates: the parent's pattern is then too heavy at every tooth above its monoisotopic one.
    None where fewer than three teeth are predicted or the fit has no amount."""
    P = np.asarray(pattern, dtype=float)
    Q = np.zeros_like(P)
    Q[1:] = P[:-1]
    sel = (np.arange(P.size) >= mi) & ((P > 0) | (Q > 0))
    if int(sel.sum()) < 3:
        return None
    o, v = np.asarray(areas, dtype=float)[sel], np.asarray(var, dtype=float)[sel]
    A = np.vstack([P[sel], Q[sel]]).T
    s0 = float(np.sum(A[:, 0] * o) / max(float(np.sum(A[:, 0] ** 2)), 1e-300))
    w = 1.0 / np.maximum(v + (pattern_err * max(s0, 0.0) * A[:, 0]) ** 2, 1e-300)
    M = A.T @ (A * w[:, None])
    try:
        cov = np.linalg.inv(M)
    except np.linalg.LinAlgError:
        return None
    x = cov @ (A.T @ (o * w))
    dof = max(1, int(sel.sum()) - 2)
    chi = float(np.sum(w * (o - A @ x) ** 2))
    cov = cov * max(1.0, chi / dof)
    tot = float(x[0] + x[1])
    if not np.isfinite(tot) or tot <= 0:
        return None
    f = float(x[1] / tot)
    g = np.array([-x[1] / tot ** 2, x[0] / tot ** 2])
    se = float(np.sqrt(max(float(g @ cov @ g), 0.0)))
    return f, se


def decide(ev: dict, rule: dict | None = None) -> dict:
    """The monoisotopic reading the evidence supports: ``decision`` "mono" with ``mass`` (the
    monoisotopic tooth, ``mass_centroid`` its signal's centroid), or the reason none is named,
    with the measures it was decided on."""
    rule = RULE if rule is None else {**RULE, **rule}
    out = {"decision": None, "mass": None, "share": ev.get("share"), "class": ev.get("class"),
           "states": sorted(int(z) for z in ev.get("states", {}))}
    if not ev.get("resolved"):
        out["decision"] = "unresolved"
        return out
    if not ev.get("states"):
        out["decision"] = "no_signal"
        return out
    a = np.asarray(ev["a"], dtype=float)
    L = int(ev["L"])
    shape = np.zeros(L)
    shape[MAX_SHIFT:MAX_SHIFT + a.size] = a
    T = np.asarray(ev["T"], dtype=float)
    per = {}
    chi = None
    for z, st in ev["states"].items():
        o, var = np.asarray(st["o"], dtype=float), np.asarray(st["var"], dtype=float)
        shifts, chis, scales = _fit_offsets(o, var, shape, rule["rel_err"], rule["floor_err"])
        per[int(z)] = {"o": o, "var": var, "chis": chis, "scales": scales,
                       "cen": np.array([np.nan if x is None else x for x in st["cen"]]),
                       "w": float(st["fitted"])}
        chi = chis if chi is None else chi + chis
    shifts = list(range(-MAX_SHIFT, MAX_SHIFT + 1))
    j = int(np.argmin(chi))
    n = shifts[j]
    mi = MAX_SHIFT + n
    neigh = [chi[i] for i in (j - 1, j + 1) if 0 <= i < len(shifts)]
    margin = float(min(neigh) - chi[j]) if neigh else 0.0
    areas = sum(p["o"] for p in per.values())
    V = sum(p["var"] for p in per.values())
    S = sum(p["scales"][j] for p in per.values())
    pred = S * np.roll(shape, n)
    pm = float(pred[mi])
    sig = float(np.sqrt(V[mi]))
    a1 = float(a[1]) if a.size > 1 else 0.0
    present = float(areas[mi] / pm) if pm > 0 else 0.0
    below = float(areas[mi - 1]) if mi >= 1 else 0.0
    # what a pick one tooth too high would leave below: the true monoisotopic peak, a0 / a1 of
    # the tooth taken for it (the class's ratio)
    below_expect = pm * (float(a[0]) / a1) if a1 > 0 else pm
    # the teeth two and three below the pick: where a pattern rises in steps of two daltons (Cl,
    # Br, Se, ...) the true monoisotopic peak sits there, and the class (a CHNOPS average) does
    # not predict it
    below2, below2_snr = 0.0, 0.0
    for t in (mi - 2, mi - 3):
        if t >= 0 and areas[mi] > 0:
            rel_t = float(areas[t] / areas[mi])
            if rel_t > below2:
                below2 = rel_t
                below2_snr = float(areas[t] / np.sqrt(V[t])) if V[t] > 0 else 0.0
    wsum = sum(p["w"] for p in per.values()) or 1.0
    agree = sum(p["w"] for p in per.values() if shifts[int(np.argmin(p["chis"]))] == n) / wsum
    # the lowest significant tooth of the summed areas, walking down from the predicted apex
    top = mi + int(np.argmax(a))
    thr = np.maximum(rule["lowest_sigmas"] * np.sqrt(V), rule["lowest_frac"] * float(areas[top]))
    low = top
    while low - 1 >= 0 and areas[low - 1] >= thr[low - 1]:
        low -= 1
    X = sum(np.asarray(ev["states"][z].get("x") or np.zeros(L), dtype=float)
            for z in ev["states"])
    overlap = max(float(X[t]) for t in (mi - 1, mi) if 0 <= t < L) / pm if pm > 0 else 0.0
    cen = sum(np.nan_to_num(p["cen"][mi]) * p["o"][mi] for p in per.values())
    cen = float(cen / areas[mi]) if areas[mi] > 0 else None
    # the monoisotopic peak's centroid on the summed spectrum's points near the comb, where read
    craw = [(st.get("cen_raw") or [None] * L)[mi] for st in ev["states"].values()]
    wraw = [(st.get("a_raw") or [0.0] * L)[mi] for st in ev["states"].values()]
    if any(c_ is not None and w_ > 0 for c_, w_ in zip(craw, wraw)):
        num_ = sum(c_ * w_ for c_, w_ in zip(craw, wraw) if c_ is not None and w_ > 0)
        cen = float(num_ / sum(w_ for c_, w_ in zip(craw, wraw) if c_ is not None and w_ > 0))
    # where each tooth's signal sits against the comb (Da, intensity-weighted over the states),
    # and the monoisotopic tooth's against the strong teeth's: a species 0.98 Da lighter (a
    # deamidated form's parent, a water loss beside a pyro-Glu) puts its peaks 0.02 Da off it
    num = sum(np.where(np.isfinite(p["cen"]), p["cen"] - T, 0.0) * p["o"] for p in per.values())
    with np.errstate(invalid="ignore", divide="ignore"):
        dev = np.where(areas > 0, num / np.where(areas > 0, areas, 1.0), np.nan)
    idx = np.arange(L)
    strong = (areas >= 10.0 * np.sqrt(V)) & (idx != mi) & (areas >= 0.05 * float(areas.max()))
    ref = float(np.sum(dev[strong] * areas[strong]) / np.sum(areas[strong])) if strong.any() else 0.0
    off_comb = float(dev[mi] - ref) if np.isfinite(dev[mi]) else None
    apex = int(np.argmax(np.where(np.arange(L) >= mi, areas, -1.0)))
    # the first two teeth's ratio against the class's (a blend of two species a dalton apart
    # puts the lighter one's monoisotopic peak under the heavier one's comb)
    ratio01 = None
    if mi + 1 < L and a.size > 1 and a[0] > 0 and areas[mi] > 0:
        if areas[mi] >= 5.0 * np.sqrt(V[mi]) and areas[mi + 1] >= 5.0 * np.sqrt(V[mi + 1]):
            ratio01 = float((areas[mi + 1] / areas[mi]) / (a[1] / a[0]))
    # a co-eluting form one dalton heavier, by the teeth's shape (:func:`plus1_blend`)
    blend = plus1_blend(areas, V, np.roll(shape, n), mi)
    # reduced chi-square of the chosen offset over the teeth the pattern predicts
    used = int(np.count_nonzero(np.roll(shape, n) > 0))
    chi_red = float(chi[j]) / max(1, used * len(per) - len(per))
    own_peak = (cen is not None and float(a[0]) >= rule["centroid_share"]
                and (pm / sig if sig > 0 else 0.0) >= rule["centroid_snr"])
    out.update({
        "mass": float(cen if own_peak else T[mi]), "mass_comb": float(T[mi]),
        "mass_centroid": cen, "mass_from": "centroid" if own_peak else "comb",
        "n": int(n), "chi": float(chi[j]),
        "margin": margin, "mono_snr": float(pm / sig) if sig > 0 else 0.0,
        "present": present, "below": float(below / pm) if pm > 0 else 0.0,
        "below_rel": float(below / below_expect) if below_expect > 0 else 0.0,
        "agree": float(agree), "lowest": int(low - MAX_SHIFT), "n_states": len(per),
        "overlap": float(overlap), "off_comb": off_comb, "apex_teeth": int(apex - mi),
        "ratio01": ratio01, "chi_red": chi_red,
        "plus1_share": None if blend is None else blend[0],
        "plus1_se": None if blend is None else blend[1],
        "per_state": {int(z): int(shifts[int(np.argmin(p["chis"]))]) for z, p in per.items()},
        "below2": below2, "below2_snr": below2_snr,
        "coherence": ev.get("coherence"), "width": _width(ev),
        # the teeth about the one taken for the monoisotopic peak, summed over the charge
        # states: their mass, area and prediction, and where their signal sits against the comb
        "teeth": [{"tooth": int(t - mi), "mass": float(T[t]), "area": float(areas[t]),
                   "predicted": float(pred[t]),
                   "offset": None if not np.isfinite(dev[t]) else float(dev[t])}
                  for t in range(max(0, mi - MAX_SHIFT), min(L, mi + MAX_SHIFT + 1))],
    })
    out["decision"] = _verdict(out, rule)
    if out["decision"] != "mono":
        out["mass_read"], out["mass"] = out["mass"], None
    return out


def _width(ev: dict):
    """The resolved states' peak-width ratios (:func:`peak_width_ratio`), their median weighted
    by each state's fitted intensity; None where none was measured (centroided data)."""
    pairs = sorted((float(st["width"]), float(st.get("fitted") or 0.0) or 1e-12)
                   for st in (ev.get("states") or {}).values() if st.get("width") is not None)
    if not pairs:
        return None
    half = 0.5 * sum(w for _v, w in pairs)
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= half:
            return v
    return pairs[-1][0]


def _ceiling(compound_class) -> bool:
    """Whether the class is its family's heaviest in heavy isotopes (no offset -1 under it)."""
    from ..chem.classes import get_class

    try:
        return bool(get_class(compound_class).isotope_ceiling) if compound_class else False
    except KeyError:
        return False


def _verdict(r: dict, rule: dict) -> str:
    if r["share"] < rule["min_share"]:
        return "share"
    if r["mono_snr"] < rule["min_snr"]:
        return "weak"
    if r.get("width") is not None and r["width"] > rule["max_width"]:
        return "resolution"
    if r.get("coherence") is not None and r["coherence"] < rule["min_coherence"]:
        return "incoherent"
    if r["n_states"] < 2 and r["share"] < rule["single_min_share"]:
        return "one_state"
    if r["margin"] < rule["min_margin"]:
        return "ambiguous"
    # charge states that name different teeth before the offset they name: a reading whose
    # states disagree says nothing of which tooth is the monoisotopic one
    if r["agree"] < rule["min_agree"]:
        return "disagree"
    if not rule["min_n"] <= r["n"] <= rule["max_n"] or (
            rule["ceiling"] and r["n"] < 0 and _ceiling(r.get("class"))):
        return "offset"
    if r["overlap"] > rule["max_overlap"]:
        return "overlap"
    if not rule["min_present"] <= r["present"] <= rule["max_present"]:
        return "absent"
    if r.get("ratio01") is not None and not rule["min_ratio01"] <= r["ratio01"] <= rule["max_ratio01"]:
        return "ratio"
    if r["below_rel"] >= rule["below_frac"]:
        return "below"
    if r.get("below2", 0.0) >= rule["below2_frac"] and r.get("below2_snr", 0.0) >= rule["below2_snr"]:
        return "below2"
    return "mono"


#: a co-eluting form one dalton heavier is reported (:func:`plus1_rows`) where the blend fit
#: gives it at least this share of the species ...
PLUS1_MIN_SHARE = 0.05
#: ... and this many standard errors
PLUS1_MIN_Z = 3.0
#: ... on a reading that reached these decisions (the pattern was read; "absent" and "ratio"
#: are what a blend of two similar amounts does to the monoisotopic reading)
PLUS1_DECISIONS = ("mono", "absent", "ratio")


def plus1_rows(species) -> list[dict]:
    """The species whose isotope teeth show a co-eluting form one dalton heavier
    (:func:`plus1_blend`): ``{"id", "share", "se", "decision", "mass_mono", "mass_read"}``, in
    the species' order. The species keeps the whole area; ``share`` is the heavier form's part
    of it as its pattern reads."""
    out = []
    for s in species:
        r = getattr(s, "mono", None) or {}
        f, se = r.get("plus1_share"), r.get("plus1_se")
        if f is None or se is None or r.get("decision") not in PLUS1_DECISIONS:
            continue
        if f < PLUS1_MIN_SHARE or f < PLUS1_MIN_Z * se:
            continue
        out.append({"id": int(s.id), "share": round(float(f), 4), "se": round(float(se), 4),
                    "decision": r.get("decision"), "mass_mono": s.mass_mono,
                    "mass_read": r.get("mass") if r.get("mass") is not None
                    else r.get("mass_read")})
    return out


#: what results.json, provenance and the report keep of a reading
SUMMARY_KEYS = ("decision", "mass", "mass_read", "mass_from", "class", "share", "mono_snr", "present",
                "below", "below_rel", "below2", "below2_snr", "ratio01", "agree", "margin", "overlap",
                "coherence", "width", "states", "n", "lowest", "pieces", "spread_ppm", "family",
                "isotopologue", "plus1_share", "plus1_se")


def summary(r: dict | None) -> dict | None:
    """The reading as the outputs give it (plain numbers)."""
    if not r:
        return None
    out = {}
    for k in SUMMARY_KEYS:
        v = r.get(k)
        if isinstance(v, (np.floating, np.integer)):
            v = v.item()
        if isinstance(v, list):
            v = [int(x) for x in v]
        out[k] = v
    return out


def reason_text(decision: str) -> str:
    """Why a reading gave no monoisotopic mass, as ``mass_mono_reason`` and a flag say it (the
    reason code itself where it has no text)."""
    return {
        "unresolved": "the isotopes are not resolved at its charge states",
        "no_signal": "no signal of its own at its resolved charge states",
        "share": "its monoisotopic peak is below 1 % of the tallest isotopologue",
        "weak": "its monoisotopic peak is too weak against the noise",
        "one_state": "one resolved charge state, and the monoisotopic peak is not the tallest "
                     "or second-tallest isotopologue",
        "ambiguous": "the isotope pattern fits one isotope higher or lower almost as well",
        "overlap": "a stronger species' isotopes coincide with its monoisotopic peak",
        "disagree": "its charge states put the monoisotopic peak on different isotopes",
        "absent": "the isotope taken for the monoisotopic peak holds too little or too much",
        "ratio": "its first two isotopes do not stand in the class pattern's ratio (two species "
                 "a dalton apart?)",
        "below": "the isotope below the one taken for the monoisotopic peak holds signal",
        "pieces_disagree": "its pieces put the monoisotopic peak on different isotopes",
        "offset": "the isotope pattern fits two or more isotopes away from where the class puts "
                  "the monoisotopic peak, or one lower where no molecule of the class can be that "
                  "heavy in isotopes (two species a dalton apart?)",
        "below2": "an isotope two or three below the one taken for the monoisotopic peak holds "
                  "signal (a halogen or metal pattern the class does not describe)",
        "incoherent": "its signal does not sit on the isotope comb of its charge: a wrong charge, "
                      "or a resolving power the method overstates",
        "resolution": f"its isotope peaks are more than {RULE['max_width']:g} times as wide as "
                      "the method's instrument model says (another species' peaks under them, or "
                      "a resolving power the method overstates)",
        "inconsistent": "its monoisotopic and average masses disagree",
        "form_coincides": "an adduct form of a stronger co-eluting species sits on its "
                          "monoisotopic peak",
        "isotope_family": "its isotope pattern is split between it and a co-eluting species one or "
                          "two daltons away (an element whose isotopes the class does not "
                          "describe, such as chlorine, bromine, sulfur or a metal): which peak is "
                          "the monoisotopic one cannot be told",
        "isotopologue": "the summed spectrum holds a peak one or two isotope steps below the one "
                        "taken for the monoisotopic peak (a heavier isotopologue of another "
                        "molecule, such as its chlorine-37 or bromine-81 form?)",
        "not_read": "no monoisotopic reading was made for it",
        "split": "split from an adduct form by its elution profile: no monoisotopic reading "
                 "was made for it",
    }.get(decision, decision)


#: a piece's reading counts in its species' consensus where it carries at least this share of the
#: strongest piece's weight of its polarity (amounts of the two polarities are not comparable)
PIECE_MIN_WEIGHT = 0.1
#: named readings of one tooth are averaged where they lie within this of the strongest one
#: (ppm, and at least ``PIECE_SAME_DA``); further apart, the strongest piece's mass stands and the
#: species is flagged
PIECE_SAME_PPM = 10.0
PIECE_SAME_DA = 0.01
#: the flag of a species whose pieces read one tooth further apart than that
PIECES_FLAG = "its pieces read the monoisotopic peak {ppm:.0f} ppm apart"


def _piece(item):
    """(reading, weight, polarity) of a ``mono_readings`` entry ((reading, weight) or with its
    polarity)."""
    r, w = item[0], float(item[1])
    pol = int(item[2]) if len(item) > 2 and item[2] is not None else 0
    return r, w, pol


def combine(readings) -> dict | None:
    """One species' reading from its pieces' (``[(reading, weight[, polarity])]``: the components
    linked into it and the pieces merged with it, each with its amount).

    A piece counts where its weight is at least ``PIECE_MIN_WEIGHT`` of the strongest piece of its
    polarity; the others stay in the provenance's pieces and change nothing. Where no counted
    reading names the monoisotopic peak, the strongest piece's reading (its reason) stands. Where
    a counted reading with a mass (named or refused) lies on another tooth than the strongest
    named one (the anchor), the species has none ("pieces_disagree"). Else the mass is the
    weighted mean of the counted named readings within ``PIECE_SAME_PPM`` (at least
    ``PIECE_SAME_DA``) of the anchor; where a counted named reading of the same tooth lies further
    off, the anchor's mass stands and the reading carries a ``flag``."""
    items = [_piece(x) for x in readings or () if x and x[0]]
    if not items:
        return None
    wmax: dict[int, float] = {}
    for _r, w, pol in items:
        wmax[pol] = max(wmax.get(pol, 0.0), w)
    rel = [(r, (w / wmax[pol]) if wmax[pol] > 0 else 0.0) for r, w, pol in items]
    top = max(rel, key=lambda x: x[1])[0]
    counted = [(r, w) for r, w in rel if w >= PIECE_MIN_WEIGHT]
    named = [(r, w) for r, w in counted
             if r.get("decision") == "mono" and r.get("mass") is not None]
    if not named:
        return top
    anchor, _wa = max(named, key=lambda x: x[1])
    m0 = float(anchor["mass"])
    for r, _w in counted:
        m = r.get("mass") if r.get("mass") is not None else r.get("mass_read")
        if m is not None and abs(float(m) - m0) > 0.5:
            out = dict(anchor)
            out.update({"decision": "pieces_disagree", "mass_read": m0, "mass": None,
                        "pieces": len(counted)})
            return out
    tol = max(PIECE_SAME_PPM * 1e-6 * m0, PIECE_SAME_DA)
    near = [(r, w) for r, w in named if abs(float(r["mass"]) - m0) <= tol]
    far = [abs(float(r["mass"]) - m0) / m0 * 1e6 for r, w in named
           if abs(float(r["mass"]) - m0) > tol]
    out = dict(anchor)
    if far:
        out.update({"mass": m0, "pieces": len(named), "spread_ppm": float(max(far)),
                    "flag": PIECES_FLAG.format(ppm=max(far))})
        return out
    wsum = sum(max(w, 1e-300) for _r, w in near)
    out.update({"mass": float(sum(float(r["mass"]) * max(w, 1e-300) for r, w in near) / wsum),
                "pieces": len(near)})
    return out


def isotope_families(species, context=None) -> dict[int, dict]:
    """The species of ``species`` whose monoisotopic reading lies on the isotope pattern of
    another species of ``context`` (default ``species``; any polarity: masses are neutral) that
    co-elutes with it, below ``FAMILY_MAX_MASS``: their readings (``mass_mono``, or the tooth a
    refused reading named), or the other's reading plus one of its fitted adduct states, lie
    1 .. ``FAMILY_STEPS`` nominal daltons apart within the isotope steps of the elements
    (``FAMILY_STEP_DA``), and the other
    carries at least ``FAMILY_FLOOR`` of the species' base-form amount there. Neither reading of
    such a pair can say for sure which peak is the molecule's monoisotopic one (the class pattern
    does not describe its isotopes): the heavier member is returned, and the lighter one unless
    the heavier carries less than ``FAMILY_KEEP_LIGHTER`` of its amount, ``{id(species):
    {"species_id", "mass", "state", "steps"}}`` naming the other and the position it was
    compared at."""
    from ..chem.adducts import AdductState

    context = list(species if context is None else context)
    refs = []
    for p in context:
        r = p.mono or {}
        m = p.mass_mono if p.mass_mono is not None else r.get("mass_read")
        if m is None:
            continue
        refs.append((p, float(m), float(p.base_intensity), "base", float(p.rt_apex)))
        total = float(p.total_intensity)
        for lab, f in p.adduct_fractions().items():
            if lab in ("", "base") or not f > 0:
                continue
            try:
                shift = float(AdductState.from_label(lab).mass)
            except (KeyError, ValueError):
                continue
            refs.append((p, float(m) + shift, total * float(f), lab, float(p.rt_apex)))
    lo, hi = FAMILY_STEP_DA
    out: dict[int, dict] = {}
    for s in species:
        if s.mass_mono is None or not float(s.mass_mono) <= FAMILY_MAX_MASS:
            continue
        m, rt, own = float(s.mass_mono), float(s.rt_apex), float(s.base_intensity)
        tol = FAMILY_TOL_DA + FAMILY_TOL_PPM * 1e-6 * m
        for p, pos, amount, lab, rt_p in refs:
            if p is s or not abs(rt_p - rt) <= FAMILY_APEX_MIN:
                continue
            d = m - pos
            k = next((k for k in range(1, FAMILY_STEPS + 1)
                      if k * lo - tol <= abs(d) <= k * hi + tol), 0)
            # the heavier member of a pair is refused; the lighter one unless the heavier is
            # clearly the weaker (its isotopologue)
            if k and amount >= (FAMILY_FLOOR if d > 0 else FAMILY_KEEP_LIGHTER) * own:
                out[id(s)] = {"species_id": int(p.id), "mass": pos, "state": lab, "steps": k}
                break
    return out


def consistent(mass_average: float, mass_mono: float, compound_class: str) -> bool:
    """Whether a monoisotopic mass fits its species' own average mass: lighter than it, and
    within ``MAX_INCONSISTENCY_DA`` of it less the class's average-minus-monoisotopic offset (the
    class composition error of a right reading stays under 0.9 Da on the synthetic sets)."""
    from ..chem.classes import mono_to_average_offset

    if not mass_mono < mass_average:
        return False
    try:
        off = mono_to_average_offset(mass_average, compound_class or "peptide")
    except KeyError:
        off = mono_to_average_offset(mass_average, "peptide")
    return abs((mass_average - mass_mono) - off) <= MAX_INCONSISTENCY_DA
