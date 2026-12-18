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

import math
from dataclasses import dataclass, field
from functools import lru_cache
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


#: repeat units: ethylene oxide, propylene oxide, lactide (one lactic acid), glycolide (one
#: glycolic acid), caprolactone, glycerol
EO, PO, LA, GA, CL, GLY = "C2H4O", "C3H6O", "C3H4O2", "C2H2O2", "C6H10O2", "C3H6O2"

#: the series a training frame's polymer is drawn from (recipe v7): name, end group (the chain
#: less its repeat units) and repeat units. Lactide with glycolide (PLGA) is left out, glycolide
#: with it, so that the polymer series check's PLGA stays a series no network has seen.
TRAINING_SERIES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("PEG", "H2O", (EO,)),
    ("mPEG", "CH4O", (EO,)),
    ("PEG dimethyl ether", "C2H6O", (EO,)),
    ("PPG", "H2O", (PO,)),
    ("poloxamer", "H2O", (EO, PO)),
    ("PLA", "H2O", (LA,)),
    ("PCL", "H2O", (CL,)),
    ("polyglycerol", "H2O", (GLY,)),
    ("POE sorbitan", "C6H12O5", (EO,)),
    ("POE sorbitan monolaurate", "C18H34O6", (EO,)),
    ("POE sorbitan monooleate", "C24H44O6", (EO,)),
    ("POE isosorbide monooleate", "C24H42O5", (EO,)),
)

#: the charge carriers of a training frame's polymer ions, the first carrying every charge and
#: each other one charge of its share of the ions (:func:`_adducts`), and how often each is drawn
TRAINING_CARRIERS: tuple[tuple[float, dict[str, float]], ...] = (
    (0.35, {"NH4": 0.85, "H": 0.15}),
    (0.20, {"H": 1.0}),
    (0.15, {"Na": 0.7, "H": 0.3}),
    (0.15, {"NH4": 0.7, "Na": 0.2, "H": 0.1}),
    (0.15, {"H": 0.6, "Na": 0.25, "K": 0.15}),
)

#: a training polymer ion's lowest m/z times its charge: charge states of an oligomer below it
#: are left out (a 300 Da oligomer is not seen doubly charged)
TRAINING_MIN_MZ = 180.0


def negative_binomial_counts(mean: float, shape: float) -> dict[int, float]:
    """A chain-length distribution broader than :func:`poisson_counts` (a Poisson whose mean
    varies as a gamma distribution of ``shape``: variance ``mean + mean**2 / shape``), oligomers
    under :data:`MIN_SHARE` of the strongest left out."""
    sd = np.sqrt(mean + mean * mean / shape)
    n = np.arange(0, int(mean + 8 * sd + 5) + 1)
    p_succ = shape / (shape + mean)
    logp = np.array([math.lgamma(k + shape) - math.lgamma(shape) - math.lgamma(k + 1)
                     for k in n]) + shape * np.log(p_succ) + n * np.log(1.0 - p_succ)
    p = np.exp(logp - logp.max())
    return {int(k): float(v) for k, v in zip(n, p) if v >= MIN_SHARE}


@lru_cache(maxsize=8192)
def _oligomer(end: str, units: tuple[str, ...], comp: tuple[int, ...]):
    f = Formula(end)
    for u, k in zip(units, comp):
        f = f + Formula(u) * int(k)
    return isotope_pattern(f, 1e-5)


def _training_counts(rng: np.random.Generator, end: str, units: tuple[str, ...]
                     ) -> dict[tuple[int, ...], float]:
    """A series' compositions: a mean mass log-uniform over 400-6 000 Da (4 000 for two units),
    lengths spread as a Poisson distribution in half the series and broader in the other half
    (:func:`negative_binomial_counts`, shape 3-40)."""
    end_mass = Formula(end).avg_mass
    unit_mass = [Formula(u).avg_mass for u in units]
    top = 6000.0 if len(units) == 1 else 4000.0
    mass = float(np.exp(rng.uniform(np.log(400.0), np.log(top))))
    broad = bool(rng.random() < 0.5)
    shape = float(np.exp(rng.uniform(np.log(3.0), np.log(40.0))))

    def counts(mean: float) -> dict[int, float]:
        mean = max(mean, 2.0)
        return negative_binomial_counts(mean, shape) if broad else poisson_counts(mean)

    if len(units) == 1:
        return single_counts(counts((mass - end_mass) / unit_mass[0]))
    frac = float(rng.uniform(0.2, 0.8))  # the first unit's share of the units
    per = (mass - end_mass) / (frac * unit_mass[0] + (1 - frac) * unit_mass[1])
    a, b = counts(frac * per), counts((1 - frac) * per)
    top_w = max(a.values()) * max(b.values())
    return {(i, j): wa * wb / top_w for (i, wa), (j, wb) in product(a.items(), b.items())
            if wa * wb / top_w >= MIN_SHARE}


def sample_training_series(rng: np.random.Generator, base_intensity: float, z_max: int
                           ) -> list[ComponentInstance]:
    """The polymer of a training frame (recipe v7): one to three series of
    :data:`TRAINING_SERIES` (a further series shares the first one's units six times in ten,
    as mPEG beside PEG or the polysorbate's esters do), every oligomer a component of its own.

    Each series has its own charge density (one charge per 400-1 500 Da at the centre of its
    envelope, :func:`_charges`, no charge state below m/z :data:`TRAINING_MIN_MZ`), its amount
    (the first 1, a further one 0.05-1, log-uniform) and the frame's charge carriers
    (:data:`TRAINING_CARRIERS`); the strongest oligomer of the first series has
    ``base_intensity``."""
    n_series = 1 + int(rng.random() < 0.45) + int(rng.random() < 0.2)
    weights = np.array([w for w, _ in TRAINING_CARRIERS])
    carriers = TRAINING_CARRIERS[int(rng.choice(len(weights), p=weights / weights.sum()))][1]
    first = TRAINING_SERIES[int(rng.integers(len(TRAINING_SERIES)))]
    same = [s for s in TRAINING_SERIES if s[2] == first[2] and s is not first]
    chosen = [first]
    for _ in range(n_series - 1):
        if same and rng.random() < 0.6:
            chosen.append(same[int(rng.integers(len(same)))])
        else:
            chosen.append(TRAINING_SERIES[int(rng.integers(len(TRAINING_SERIES)))])
    out: list[ComponentInstance] = []
    for k, (name, end, units) in enumerate(chosen):
        amount = 1.0 if k == 0 else float(np.exp(rng.uniform(np.log(0.05), 0.0)))
        z_per_da = 1.0 / float(np.exp(rng.uniform(np.log(400.0), np.log(1500.0))))
        counts = _training_counts(rng, end, units)
        top = max(counts.values())
        for comp, w in sorted(counts.items()):
            if not sum(comp):
                continue
            pat = _oligomer(end, units, comp)
            mass = float(pat.average_mass)
            zs = {z: f for z, f in _charges(mass, z_per_da, z_max).items()
                  if mass / z >= TRAINING_MIN_MZ}
            if not zs:
                zs = {1: 1.0}
            total = sum(zs.values())
            zs = {z: f / total for z, f in zs.items()}
            c = Compound(mass, "polymer", pat, name=f"{name} {comp}")
            out.append(ComponentInstance(c, base_intensity * amount * w / top, zs,
                                         _adducts(zs, carriers)))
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
