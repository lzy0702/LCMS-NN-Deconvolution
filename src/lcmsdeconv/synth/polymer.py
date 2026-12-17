"""Synthetic polymer runs: chain-length distributions carried by cations.

A polymer sample is one or more series (:class:`Chain`): an end-group formula, one or two repeat
units and a distribution of their counts. Every oligomer is rendered at the charges its mass
favours, each charge carried by the main carrier (an ammonium ion by default) and a share of the
ions with one charge carried by another ion (a proton, a sodium ion): the spectra an
electrospray source gives of PEG, poloxamer or polysorbate in an ammonium buffer. The runs test
the charge carrier (``deconvolution.charge_carrier``) and the polymer series analysis
(:mod:`lcmsdeconv.features.polymer`); scripts/polymer_series_check.py measures the latter on them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product

import numpy as np

from ..chem.adducts import AdductLibrary, AdductState
from ..chem.formula import Formula
from ..chem.instrument import InstrumentModel
from ..chem.isotopes import isotope_pattern
from ..core.model import Run, Spectrum
from .chromatography import RUN_GAIN, _threshold_profile, emg
from .render import ComponentInstance, Scene, build_sticks, render_profile
from .spec import Compound

#: an oligomer below this share of its chain's strongest is left out
MIN_SHARE = 2e-3


@dataclass
class Chain:
    """One series: ``end`` (the formula of the chain less its repeat units: H2O for a
    dihydroxy PEG), ``units`` (one or two repeat-unit formulas) and ``counts``, the relative
    amount of each composition (a tuple of unit counts, one per unit). ``amount`` scales the
    whole series; each oligomer elutes at ``rt`` plus ``rt_per_unit`` times its distance in
    units from the series' mean length."""

    name: str
    end: str
    units: tuple[str, ...]
    counts: dict[tuple[int, ...], float]
    amount: float = 1.0
    rt: float = 2.0
    rt_per_unit: float = 0.0
    compound_class: str = "peg"
    meta: dict = field(default_factory=dict)


def poisson_counts(mean: float, lo: int = 0, hi: int | None = None) -> dict[int, float]:
    """A Poisson distribution of chain lengths about ``mean`` (as anionic or step-growth
    polymerisations give), oligomers under :data:`MIN_SHARE` of the strongest left out."""
    hi = int(mean + 8 * np.sqrt(max(mean, 1.0)) + 5) if hi is None else hi
    n = np.arange(max(0, lo), hi + 1)
    logp = n * np.log(max(mean, 1e-9)) - mean - np.array([np.sum(np.log(np.arange(1, k + 1)))
                                                         for k in n])
    p = np.exp(logp - logp.max())
    return {int(k): float(v) for k, v in zip(n, p) if v >= MIN_SHARE}


def copolymer_counts(mean_a: float, mean_b: float) -> dict[tuple[int, int], float]:
    """Two independent Poisson distributions (a random copolymer's composition spread)."""
    a, b = poisson_counts(mean_a), poisson_counts(mean_b)
    top = max(a.values()) * max(b.values())
    out = {}
    for (i, wa), (j, wb) in product(a.items(), b.items()):
        w = wa * wb / top
        if w >= MIN_SHARE:
            out[(i, j)] = w
    return out


def single_counts(counts: dict[int, float]) -> dict[tuple[int], float]:
    return {(int(k),): float(v) for k, v in counts.items()}


def oligomers(chain: Chain) -> list[dict]:
    """Every oligomer of ``chain``: its composition, formula, masses and share of the chain."""
    units = [Formula(u) for u in chain.units]
    total = sum(chain.counts.values())
    mean = sum(sum(c) * w for c, w in chain.counts.items()) / total
    out = []
    for comp, w in sorted(chain.counts.items()):
        f = Formula(chain.end)
        for u, k in zip(units, comp):
            f = f + u * int(k)
        pat = isotope_pattern(f, 1e-5)
        out.append({"series": chain.name, "composition": tuple(int(k) for k in comp),
                    "n": int(sum(comp)), "formula": f, "mono_mass": float(pat.mono_mass),
                    "average_mass": float(pat.average_mass), "share": float(w / total),
                    "rt": chain.rt + chain.rt_per_unit * (sum(comp) - mean),
                    "pattern": pat})
    return out


def _charges(mass: float, z_per_da: float, z_max: int) -> dict[int, float]:
    z0 = max(1.0, mass * z_per_da)
    width = max(0.8, 0.22 * z0)
    w = {z: float(np.exp(-(z - z0) ** 2 / (2 * width ** 2))) for z in range(1, z_max + 1)}
    w = {z: v for z, v in w.items() if v >= 0.03}
    s = sum(w.values())
    return {z: v / s for z, v in w.items()}


def _state(main: str, z: int, alt: str | None) -> AdductState:
    """The adduct state (relative to the protonated ion) of an ion whose ``z`` charges are all
    carried by ``main``, or all but one, carried by ``alt``."""
    counts: dict[str, int] = {}
    n_main = z - (1 if alt is not None else 0)
    if main != "H" and n_main:
        counts[main] = n_main
    if alt is not None and alt != "H":
        counts[alt] = counts.get(alt, 0) + 1
    return AdductState(tuple(sorted(counts.items())))


def _adducts(charges: dict[int, float], carriers: dict[str, float]) -> dict:
    names = list(carriers)
    main = names[0]
    tot = sum(carriers.values())
    out = {}
    for z in charges:
        st: dict[AdductState, float] = {}
        for name in names:
            frac = carriers[name] / tot
            s = _state(main, z, None if name == main else name)
            st[s] = st.get(s, 0.0) + frac
        out[z] = st
    return out


def render_polymer_run(chains: list[Chain], instrument: InstrumentModel,
                       rng: np.random.Generator, carriers: dict[str, float] | None = None,
                       height: float = 2e6, sigma: float = 0.06, rate_hz: float = 2.0,
                       z_per_da: float = 1.0 / 700.0, z_max: int = 12,
                       mz_range: tuple[float, float] = (150.0, 3000.0),
                       name: str = "polymer") -> tuple[Run, list[dict]]:
    """A run of ``chains``, every charge carried by ``carriers``' first ion (NH4 by default) and
    each other one carrying one charge of its share of the ions ({"NH4": 0.85, "H": 0.15}).
    Returns the run and every oligomer rendered (:func:`oligomers`, with ``amount``: its share of
    the chain times the chain's amount)."""
    carriers = dict(carriers or {"NH4": 0.85, "H": 0.15})
    olig = []
    for ch in chains:
        for o in oligomers(ch):
            o["amount"] = o["share"] * ch.amount
            o["compound_class"] = ch.compound_class
            olig.append(o)
    top = max(o["amount"] for o in olig)
    olig = [o for o in olig if o["amount"] >= MIN_SHARE * top]
    library = AdductLibrary.from_mode("none", 0, max_per_type=z_max + 1, max_total=z_max + 2)
    rts = [o["rt"] for o in olig]
    times = np.arange(min(rts) - 1.0, max(rts) + 1.0, 1.0 / (60.0 * rate_hz))
    axis = instrument.profile_axis(mz_range[0], mz_range[1])
    placed = []
    for o in olig:
        c = Compound(o["average_mass"], o["compound_class"], o["pattern"],
                     name=f"{o['series']} {o['composition']}")
        zs = _charges(o["average_mass"], z_per_da, z_max)
        placed.append((c, zs, _adducts(zs, carriers), emg(times, o["rt"], sigma, 0.0),
                       o["amount"]))
    spectra = []
    for i, t in enumerate(times):
        comps = [ComponentInstance(c, height * amt * float(prof[i]), zs, ad)
                 for c, zs, ad, prof, amt in placed if height * amt * prof[i] > 1e-3]
        if comps:
            prof_spec = render_profile(build_sticks(Scene(comps, 1, library)), axis, instrument)
        else:
            prof_spec = np.zeros(axis.size)
        prof_spec = rng.poisson(np.clip(prof_spec / RUN_GAIN, 0, None)).astype(np.float64)
        prof_spec = prof_spec * RUN_GAIN + np.abs(rng.normal(0, 1.5, axis.size))
        mz, inten = _threshold_profile(axis, prof_spec, 8.0)
        spectra.append(Spectrum(mz, inten.astype(np.float32), float(t), 1, 1, f"scan={i + 1}",
                                i, True))
    for o in olig:
        o.pop("pattern", None)
        o["formula"] = str(o["formula"])
    return Run(spectra, {}, name=name, source="synthetic",
               meta={"mode": "polymer", "esi_mode": "positive"}), olig
