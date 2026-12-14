"""Signal at a species' adduct masses that nothing reported accounts for: a listing for a reader.

A region's adduct evidence is read on its two strongest species (``evidenced_adducts``), so a
weak species that elutes away from the main peak can carry an adduct form that its region's fit
has no column for: on the RDa runs a 4437.57 Da impurity held a quarter of its signal in its
TPAO form, which no reported row showed. This module looks, for every reported species, at its
mass plus one unit of each adduct type the run evidences, at each of its charge states, over
the scans where it elutes, and lists the states whose trace follows the species' own and holds
a share of its signal, where no reported species, fitted column or folded form sits. Nothing is
changed: no amount, mass or species.
"""

from __future__ import annotations

import numpy as np

from ..chem.adducts import AdductLibrary, AdductState, carrier_mass

#: a state is listed where the adduct window's signal over the species' band (above the band's
#: edges) is at least this share of the base envelope's at the same charge state
UNATTRIBUTED_MIN_SHARE = 0.05
#: and its scan-by-scan trace follows the base envelope's: Pearson r at least this
UNATTRIBUTED_MIN_R = 0.7
#: the species' band: the scans where its trace stands at this share of its apex or more,
#: widened by half its width on either side for the edges the background is read on
UNATTRIBUTED_BAND = 0.05


def _sigma(mass: float, compound_class: str) -> float:
    from ..deconv.decode import envelope_geometry

    try:
        return float(envelope_geometry(mass, compound_class or "peptide")[0])
    except Exception:  # an unknown class: the peptide envelope's width
        return float(envelope_geometry(mass, "peptide")[0])


def _band(s) -> tuple[float, float] | None:
    """The species' elution band in minutes, widened (None where its trace is empty)."""
    t, y = np.asarray(s.time, float), np.asarray(s.intensity, float)
    if t.size == 0 or not np.any(y > 0):
        return None
    on = np.flatnonzero(y >= UNATTRIBUTED_BAND * y.max())
    a, b = float(t[on[0]]), float(t[on[-1]])
    pad = max(0.5 * (b - a), 0.0)
    return a - pad, b + pad


def _sums(frames, lo: float, hi: float) -> np.ndarray:
    out = np.empty(len(frames))
    for i, f in enumerate(frames):
        a, b = np.searchsorted(f.mz, [lo, hi])
        out[i] = float(np.sum(f.intensity[a:b], dtype=np.float64))
    return out


def _above_edges(y: np.ndarray) -> np.ndarray:
    """``y`` less the level at its band's edges (the lower median of its first and last three
    scans), clipped at zero."""
    k = min(3, max(1, y.size // 4))
    edge = min(float(np.median(y[:k])), float(np.median(y[-k:])))
    return np.clip(y - edge, 0.0, None)


def _labels(s) -> set[str]:
    """The adduct forms ``s`` already carries: its fitted columns and its folded forms."""
    out = set()
    for lab, y in (s.adduct_intensity or {}).items():
        if lab and lab != "base" and np.any(np.asarray(y) > 0):
            out.add(lab)
    for rec in getattr(s, "folded_forms", ()) or ():
        out.add(rec.adduct)
    return out


def unattributed_adduct_signal(species: list, run, instrument, libraries: dict[int, AdductLibrary],
                               tolerance_da: float = 0.6) -> list[dict]:
    """The listing: one record per species and adduct type with at least one state listed.

    ``libraries`` holds, by polarity, the adduct types the run evidences (one unit of each is
    looked at). ``run`` is the analysed run (its window's scans). A species reported as another
    one's adduct form is not looked at itself. A state is left out where the window lies on an
    envelope of a reported species that elutes in the band (its base form or a fitted or folded
    form, at any of its charge states), and the type is left out where a reported species lies
    within ``tolerance_da`` of the mass looked at, or the species already carries that form.
    Records: ``id``, ``mass`` (the species' average mass), ``rt_apex``, ``adduct``,
    ``adduct_mass`` (average), ``share`` (the listed states' adduct signal over their base
    signal) and ``states`` ([{``z``, ``mz``, ``share``, ``r``}]).
    """
    out: list[dict] = []
    resolution = max(float(instrument.resolving_power(1000.0)), 1.0)
    frames_by_pol: dict[int, tuple[list, np.ndarray]] = {}
    bands = {id(s): _band(s) for s in species}
    for s in species:
        if s.adduct_form_of is not None or not s.charges:
            continue
        pol = int(s.polarity)
        lib = libraries.get(pol)
        band = bands[id(s)]
        if lib is None or not lib.adducts or band is None:
            continue
        if pol not in frames_by_pol:
            fr = [f for f in run.frames(pol) if f.ms_level == 1 and f.mz.size]
            frames_by_pol[pol] = (fr, np.array([f.rt for f in fr], dtype=float))
        fr, rts = frames_by_pol[pol]
        sel = np.flatnonzero((rts >= band[0]) & (rts <= band[1]))
        if sel.size < 4:
            continue
        scans = [fr[i] for i in sel]
        carrier = carrier_mass(pol)
        mass = float(s.mass_average if s.mass_average is not None else s.mass)
        sigma = _sigma(mass, s.compound_class)
        have = _labels(s)
        # the envelopes of reported species that elute in the band, (m/z, half-width)
        held: list[tuple[float, float]] = []
        near: list[float] = []
        for k in species:
            bk = bands[id(k)]
            if k.polarity != s.polarity or bk is None or bk[1] < band[0] or bk[0] > band[1]:
                continue
            km = float(k.mass_average if k.mass_average is not None else k.mass)
            near.append(km)
            ks = _sigma(km, k.compound_class)
            labs = {"base"} | _labels(k)
            for lab in labs:
                st = lib.state_of(lab) if lab != "base" else AdductState()
                shift = st.avg_mass if st is not None else None
                if shift is None:
                    continue
                for z in k.charges:
                    z = int(z)
                    if z <= 0:
                        continue
                    mz = (km + shift + z * carrier) / z
                    held.append((mz, max(2.0 * ks / z, mz / resolution)))
        for a in lib.adducts:
            st = AdductState(((a.name, 1),))
            label = st.label
            if label in have:
                continue
            target = mass + st.avg_mass
            if any(abs(km - target) <= tolerance_da for km in near):
                continue
            states = []
            for z in sorted(int(z) for z, v in s.charges.items() if v > 0 and int(z) > 0):
                mz = (target + z * carrier) / z
                hw = max(2.0 * sigma / z, mz / resolution)
                if any(abs(mz - hm) <= hw + hh for hm, hh in held):
                    continue
                bmz = (mass + z * carrier) / z
                base = _above_edges(_sums(scans, bmz - hw, bmz + hw))
                add = _above_edges(_sums(scans, mz - hw, mz + hw))
                if base.sum() <= 0 or add.sum() <= 0 or base.std() <= 0 or add.std() <= 0:
                    continue
                share = float(add.sum() / base.sum())
                r = float(np.corrcoef(base, add)[0, 1])
                if share >= UNATTRIBUTED_MIN_SHARE and r >= UNATTRIBUTED_MIN_R:
                    states.append({"z": z, "mz": round(mz, 4), "share": round(share, 4),
                                   "r": round(r, 3), "_add": float(add.sum()),
                                   "_base": float(base.sum())})
            if not states:
                continue
            share = sum(x.pop("_add") for x in states) / sum(x.pop("_base") for x in states)
            out.append({"id": int(s.id), "mass": round(mass, 4), "rt_apex": round(float(s.rt_apex), 4),
                        "adduct": label, "adduct_mass": round(target, 4),
                        "share": round(float(share), 4), "states": states})
    return out


def unattributed_text(rec: dict) -> str:
    """One line of the listing for a table or a flag."""
    zs = ", ".join(f"{x['z']}" for x in rec["states"])
    return (f"{rec['adduct']} ({rec['adduct_mass']:.2f} Da) at charge {zs}: "
            f"{100.0 * rec['share']:.0f} % of the base form's signal there, eluting with it")
