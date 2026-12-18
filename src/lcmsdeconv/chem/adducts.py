"""Charge carriers and adduct library.

Convention: the neutral mass M refers to the fully protonated/deprotonated species. An
"adduct state" adds a mass delta at constant charge: cation-for-proton exchanges (Na-H, K-H,
NH4-H) and neutral adducts (amines, acids, solvents). Multiply-charged polymer ions carried by
z sodium ions are therefore represented as the z-fold Na-H adduct state of a proton-charged
ion, which keeps a single m/z convention: m/z = (M + delta + z * polarity * m_p) / z.

A method can name another charge carrier (``deconvolution.charge_carrier``): an ammonium,
sodium, potassium or lithium ion in place of the proton in positive mode, a chloride, formate or
acetate ion in place of the lost proton in negative mode. The carrier is then the m/z offset
(m/z = M / z + carrier), so ions carried by z NH4+ ions read the neutral mass at every charge
(:func:`carrier_mass`, :func:`use_carrier`).
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import combinations_with_replacement

from .elements import ELECTRON_MASS, PROTON_MASS
from .formula import Formula


@dataclass(frozen=True)
class Adduct:
    """An adduct: its name, its composition (``formula``) and where it applies. An adduct known by
    its mass shift only, its composition unknown, has no formula and gives its shifts in
    ``mono_shift`` and ``avg_shift`` (with ``avg_shift_sd``, the uncertainty of the average shift);
    such an adduct is named by its mass ("177.16"), and a label writes two of it "+2×177.16"."""

    name: str
    formula: Formula | None
    category: str = "cation"  # cation | amine | acid | solvent | other
    polarity: int = 0  # 0 = both, +1 positive only, -1 negative only
    aliases: tuple[str, ...] = ()
    #: the adducts a run must evidence for this one to be identified (an identify-only adduct,
    #: ``deconvolution.adducts.identify_only``: a product of a mobile-phase reagent is evidence of
    #: nothing where the reagent is absent)
    requires: tuple[str, ...] = ()
    #: the shifts of an adduct whose composition is unknown (``formula`` None)
    mono_shift: float | None = None
    avg_shift: float | None = None
    avg_shift_sd: float | None = None

    @property
    def mass(self) -> float:
        return self.formula.mono_mass if self.mono_shift is None else float(self.mono_shift)

    @property
    def avg_mass(self) -> float:
        """The adduct's shift of an average mass (K - H is 0.13 Da more than its
        monoisotopic shift: potassium is 6.7 % 41K)."""
        return self.formula.avg_mass if self.avg_shift is None else float(self.avg_shift)

    @property
    def composition_known(self) -> bool:
        return self.formula is not None


def _f(s: str) -> Formula:
    return Formula(s)


ADDUCTS: dict[str, Adduct] = {}


def register_adduct(a: Adduct) -> Adduct:
    ADDUCTS[a.name] = a
    for al in a.aliases:
        ADDUCTS.setdefault(al, a)
    return a


for _a in [
    Adduct("Na", _f("Na") - _f("H"), "cation", 0, ("sodium",)),
    Adduct("K", _f("K") - _f("H"), "cation", 0, ("potassium",)),
    Adduct("NH4", _f("NH3"), "cation", 0, ("ammonium",)),
    Adduct("Li", _f("Li") - _f("H"), "cation", 0),
    Adduct("Ca", _f("Ca") - _f("H2"), "cation", 0),
    Adduct("Fe", _f("Fe") - _f("H3"), "cation", 0),
    Adduct("TEA", _f("C6H15N"), "amine", -1, ("triethylamine",)),
    Adduct("DIPEA", _f("C8H19N"), "amine", -1, ("octylamine",)),
    Adduct("DEA", _f("C4H11N"), "amine", -1, ("diethylamine",)),
    # ion-pairing amines with the formula of another (hexylamine and N,N-dimethylbutylamine are
    # C6H15N as TEA is, dibutylamine C8H19N as DIPEA, dibutylmethylamine C9H21N as TPA): named
    # apart, so that the forms of a run are labelled by the reagent its method names
    # (deconvolution.adducts.additives); mass cannot tell them apart, and two adducts of one mass
    # in a library are one column, named by the first
    Adduct("HA", _f("C6H15N"), "amine", -1, ("hexylamine",)),
    Adduct("DMBA", _f("C6H15N"), "amine", -1, ("N,N-dimethylbutylamine",)),
    Adduct("DBA", _f("C8H19N"), "amine", -1, ("dibutylamine",)),
    Adduct("DBMA", _f("C9H21N"), "amine", -1, ("dibutylmethylamine",)),
    Adduct("DHMA", _f("C13H29N"), "amine", -1, ("dihexylmethylamine",)),
    # dipropylamine, a dealkylation product of tripropylamine (C6H15N as TEA)
    Adduct("DPA", _f("C6H15N"), "amine", -1, ("dipropylamine",)),
    Adduct("TBA", _f("C12H27N"), "amine", -1, ("tributylamine",)),
    # tributylamine N-oxide: a form 201.35 Da above every major species of the public IP-RPLC
    # runs (tributylammonium acetate; docs/benchmarks.md) matches it, by its mass only. In no
    # mode's defaults and never fitted as an adduct column: orbitrap_iprp_neg_oligo lists it in
    # deconvolution.adducts.identify_only, where its forms reported apart are identified
    Adduct("TBAO", _f("C12H27NO"), "amine", -1, ("tributylamine N-oxide",)),
    # tripropylamine ion pairing (with HFIP): the amine, and its N-oxide (an oxidised amine,
    # 15.995 Da heavier), which can decorate a species with a ladder of several
    Adduct("TPA", _f("C9H21N"), "amine", -1, ("tripropylamine",)),
    Adduct("TPAO", _f("C9H21NO"), "amine", -1, ("TPA N-oxide", "tripropylamine N-oxide")),
    Adduct("DMCHA", _f("C8H17N"), "amine", -1, ("N,N-dimethylcyclohexylamine",)),
    # the N-oxides of the other tertiary ion-pairing amines (each 15.995 Da above its amine),
    # the products of a stored amine's oxidation; identify-only states of the reagents that give
    # them (chem/additives.py), never fitted by default
    Adduct("TEAO", _f("C6H15NO"), "amine", -1, ("triethylamine N-oxide",)),
    Adduct("DIPEAO", _f("C8H19NO"), "amine", -1, ("DIPEA N-oxide",)),
    Adduct("DMBAO", _f("C6H15NO"), "amine", -1, ("N,N-dimethylbutylamine N-oxide",)),
    Adduct("DBMAO", _f("C9H21NO"), "amine", -1, ("dibutylmethylamine N-oxide",)),
    Adduct("DMCHAO", _f("C8H17NO"), "amine", -1, ("N,N-dimethylcyclohexylamine N-oxide",)),
    Adduct("DHMAO", _f("C13H29NO"), "amine", -1, ("dihexylmethylamine N-oxide",)),
    Adduct("HFIP", _f("C3H2F6O"), "solvent", -1),
    Adduct("HFMIP", _f("C4H4F6O"), "solvent", -1, ("hexafluoro-2-methyl-2-propanol",)),
    Adduct("TFA", _f("C2HF3O2"), "acid", 0, ("trifluoroacetate", "trifluoroacetic acid")),
    Adduct("DFA", _f("C2H2F2O2"), "acid", 0, ("difluoroacetate", "difluoroacetic acid")),
    Adduct("PFPA", _f("C3HF5O2"), "acid", 0, ("pentafluoropropionic acid",)),
    Adduct("HFBA", _f("C4HF7O2"), "acid", 0, ("heptafluorobutyric acid",)),
    Adduct("formate", _f("CH2O2"), "acid", 0, ("HCOOH", "FA")),
    Adduct("acetate", _f("C2H4O2"), "acid", 0, ("HOAc", "AcOH")),
    Adduct("propionate", _f("C3H6O2"), "acid", 0, ("propionic acid",)),
    Adduct("HClO4", _f("HClO4"), "acid", 0, ("perchloric acid", "perchlorate")),
    Adduct("HCl", _f("HCl"), "acid", 0),
    Adduct("H3PO4", _f("H3PO4"), "acid", 0),
    Adduct("H2O", _f("H2O"), "solvent", 0, ("water",)),
    Adduct("ACN", _f("C2H3N"), "solvent", 1, ("acetonitrile",)),
    Adduct("MeOH", _f("CH4O"), "solvent", 1, ("methanol",)),
    # Under tripropylamine-HFIP ion pairing a species can also carry forms one and two units of
    # +177.16 Da above it, alone, with water and with the N-oxide (UNIT_177; seen on the runs of
    # one sample, one LC method and one instrument). The unit's composition is unknown: its
    # monoisotopic shift was measured at 177.159 +- 0.006 Da (standard error over five parent
    # species, comb-phase fits over seven charge states, the N-oxide read alongside as the
    # calibrant), which more than one composition fits; its average shift, 177.31 +- 0.05 Da, is
    # that plus the average-minus-monoisotopic offset of the compositions that fit (0.11-0.20 Da),
    # and eleven forms of one unit read apart on the same runs averaged +177.24 Da over their
    # parents (standard error 0.15 Da, standard deviation 0.49 Da). Never fitted as an adduct
    # column: a method lists its states in
    # deconvolution.adducts.identify_only, where its forms reported apart are identified, and
    # only in runs that evidence the N-oxide
    Adduct("177.16", None, "other", -1, requires=("TPAO",), mono_shift=177.159,
           avg_shift=177.31, avg_shift_sd=0.05),
]:
    register_adduct(_a)

#: the name of the +177.16 Da unit of unknown composition (see the registry above)
UNIT_177 = "177.16"


def adduct_label_text(label: str) -> str:
    """A state label as the outputs show it to a reader: as written, with "(composition unknown)"
    after it where it holds an adduct known by its mass shift only ("+177.16 (composition
    unknown)", "+TPAO+177.16 (composition unknown)")."""
    names = [n for n, _ in label_counts(label)]
    unknown = any(n in ADDUCTS and not ADDUCTS[n].composition_known for n in names)
    return f"{label} (composition unknown)" if unknown else label


def _formula_adduct(text: str) -> Adduct:
    """An adduct given as a formula ("C7H17N"), registered so that adduct states, which name
    their adducts, can give their masses. One that adds no mass or takes mass away is refused:
    "Mg-H2" reads as Mg^-1 H^2; an exchange is written with a negative count ("MgH-2")."""
    f = Formula(text)
    mass = float(f.mono_mass)
    if not mass > 0.5:
        raise ValueError(f"adduct {text!r} adds {mass:.4f} Da: an adduct adds mass (write an "
                         "exchange with a negative count, e.g. 'MgH-2' for Mg - 2H)")
    return register_adduct(Adduct(text, f, "other", 0))


#: Default adduct sets per chromatography mode.
MODE_DEFAULTS: dict[str, list[str]] = {
    "rplc": ["Na", "K", "NH4"],
    "rplc_tfa": ["Na", "K", "TFA"],
    "iprp": ["TEA", "DIPEA", "HFIP", "Na", "K"],
    "ip-rplc": ["TEA", "DIPEA", "HFIP", "Na", "K"],
    "hilic": ["NH4", "Na", "K", "formate", "acetate"],
    "ip-hilic": ["TEA", "DIPEA", "NH4", "Na", "K"],
    "nplc": ["Na", "K", "NH4"],
    "sec": ["Na", "K", "NH4"],
    "native": ["Na", "K", "NH4"],
    "polymer": ["Na", "K", "NH4"],
    "none": [],
}


@dataclass(frozen=True)
class AdductState:
    """A combination of adducts, e.g. ((Na, 2), (K, 1))."""

    counts: tuple[tuple[str, int], ...] = ()

    @property
    def mass(self) -> float:
        return sum(ADDUCTS[n].mass * k for n, k in self.counts)

    @property
    def avg_mass(self) -> float:
        return sum(ADDUCTS[n].avg_mass * k for n, k in self.counts)

    @classmethod
    def from_label(cls, label: str, order: list[str] | None = None) -> AdductState:
        """The state a label such as ``+2Na+K`` names ("" or "base" for none); an adduct named by
        its mass is counted with a multiplication sign, ``+2×177.16`` (or ``+2x177.16``)."""
        counts: dict[str, int] = {}
        for name, k in label_counts(label):
            counts[name] = counts.get(name, 0) + k
        return cls._ordered(counts, order)

    def plus(self, other: AdductState, order: list[str] | None = None) -> AdductState:
        """Both states' adducts together."""
        counts = dict(self.counts)
        for n, k in other.counts:
            counts[n] = counts.get(n, 0) + k
        return AdductState._ordered(counts, order)

    @classmethod
    def _ordered(cls, counts: dict[str, int], order: list[str] | None) -> AdductState:
        rank = {n: i for i, n in enumerate(order or [])}
        return cls(tuple(sorted(counts.items(), key=lambda t: (rank.get(t[0], len(rank)), t[0]))))

    @property
    def total(self) -> int:
        return sum(k for _, k in self.counts)

    @property
    def label(self) -> str:
        if not self.counts:
            return ""
        return "".join(f"+{_count_text(k, n)}{n}" for n, k in self.counts)

    def __str__(self) -> str:
        return self.label or "base"

    def as_dict(self) -> dict[str, int]:
        return {n: k for n, k in self.counts}


#: an adduct named by its mass ("177.16"), and a count of one ("2×177.16", "2x177.16")
_MASS_NAME = re.compile(r"\d+\.\d+")
_MASS_COUNT = re.compile(r"(\d+)[×x](\d+\.\d+)")


def _count_text(k: int, name: str) -> str:
    """How a label writes a count of ``k`` of adduct ``name``: nothing for one, the number
    before the name for more, with a multiplication sign where the name is a mass."""
    if k <= 1:
        return ""
    return f"{k}×" if _MASS_NAME.fullmatch(name) else str(k)


def label_counts(label: str) -> list[tuple[str, int]]:
    """The (adduct, count) pairs a state label names, in the label's order ("+2Na+K": Na 2, K 1;
    "+TPAO+2×177.16": TPAO 1, 177.16 2); "" and "base" name none."""
    out: list[tuple[str, int]] = []
    for tok in (label or "").split("+"):
        if not tok or tok == "base":
            continue
        m = _MASS_COUNT.fullmatch(tok)
        if m:
            out.append((m.group(2), int(m.group(1))))
            continue
        if _MASS_NAME.fullmatch(tok):
            out.append((tok, 1))
            continue
        i = 0
        while i < len(tok) and tok[i].isdigit():
            i += 1
        out.append((tok[i:], int(tok[:i]) if i else 1))
    return out


#: the charge carriers a method may name (``deconvolution.charge_carrier``): the polarity each
#: applies to (0: both) and the formula of the ion (its mass less an electron for a cation, plus
#: one for an anion). "H" is the proton, or the proton lost in negative mode
CARRIER_IONS: dict[str, tuple[int, str]] = {
    "H": (0, "H"),
    "NH4": (1, "NH4"),
    "Na": (1, "Na"),
    "K": (1, "K"),
    "Li": (1, "Li"),
    "Cl": (-1, "Cl"),
    "formate": (-1, "CHO2"),
    "acetate": (-1, "C2H3O2"),
}
#: how the outputs name each carrier
CARRIER_ZH: dict[str, str] = {
    "H": "H+（负离子模式为失去 H+）", "NH4": "NH4+", "Na": "Na+", "K": "K+", "Li": "Li+",
    "Cl": "Cl−", "formate": "HCOO−", "acetate": "CH3COO−",
}
#: the carrier in use for each polarity (:func:`use_carrier`)
_ACTIVE: dict[int, str] = {1: "H", -1: "H"}


def carrier_names() -> list[str]:
    return list(CARRIER_IONS)


def carrier_polarity(name: str) -> int:
    """The polarity a carrier applies to (0 for "H": both)."""
    return CARRIER_IONS[name][0]


def _carrier_ion_mass(name: str) -> float:
    pol, formula = CARRIER_IONS[name]
    m = Formula(formula).mono_mass
    return float(m - ELECTRON_MASS if pol > 0 else m + ELECTRON_MASS)


def active_carrier(polarity: int) -> str:
    """The carrier in use for ``polarity``'s scans."""
    return _ACTIVE[1 if polarity >= 0 else -1]


def carrier_mass(polarity: int, carrier: str | None = None) -> float:
    """Signed m/z offset of the charge carrier, m/z = M / z + carrier: +proton for positive,
    -proton for negative, unless a carrier is in use for the polarity (:func:`use_carrier`) or
    named in ``carrier``: then that ion's mass (NH4+ 18.0338; Cl- 34.9694). A carrier of the
    other polarity leaves the proton."""
    sign = 1 if polarity >= 0 else -1
    name = carrier if carrier else _ACTIVE[sign]
    if name == "H" or name not in CARRIER_IONS or CARRIER_IONS[name][0] != sign:
        return PROTON_MASS * sign
    return _carrier_ion_mass(name)


@contextmanager
def use_carrier(name: str | None):
    """Use ``name`` as the charge carrier of its polarity's scans inside the block ("H" or None:
    the proton for both). Unknown names raise ValueError."""
    name = name or "H"
    if name not in CARRIER_IONS:
        raise ValueError(f"unknown charge carrier {name!r}: one of {', '.join(CARRIER_IONS)}")
    before = dict(_ACTIVE)
    pol = CARRIER_IONS[name][0]
    _ACTIVE.update({1: "H", -1: "H"})
    if pol:
        _ACTIVE[pol] = name
    try:
        yield
    finally:
        _ACTIVE.clear()
        _ACTIVE.update(before)


def mz_from_mass(mass: float, z: int, polarity: int = 1, adduct_mass: float = 0.0) -> float:
    return (mass + adduct_mass + z * carrier_mass(polarity)) / z


def mass_from_mz(mz: float, z: int, polarity: int = 1, adduct_mass: float = 0.0) -> float:
    return z * (mz - carrier_mass(polarity)) - adduct_mass


@dataclass
class AdductLibrary:
    adducts: list[Adduct] = field(default_factory=list)
    max_per_type: int = 3
    max_total: int = 4

    @classmethod
    def from_mode(
        cls,
        mode: str = "rplc",
        polarity: int = 0,
        include: tuple[str, ...] | list[str] = (),
        exclude: tuple[str, ...] | list[str] = (),
        max_per_type: int = 3,
        max_total: int = 4,
    ) -> AdductLibrary:
        names = list(MODE_DEFAULTS.get(mode.lower(), MODE_DEFAULTS["rplc"]))
        for n in include:
            if n not in names:
                names.append(n)
        names = [n for n in names if n not in set(exclude)]
        adducts = []
        for n in names:
            a = ADDUCTS.get(n)
            if a is None:
                a = _formula_adduct(n)
            if polarity and a.polarity and a.polarity != polarity:
                continue
            # under another positive carrier (NH4+, Na+) a cation-for-proton exchange is no
            # adduct of the carried ion: ions carried by other cations are species of their own
            if (a.category == "cation" and polarity >= 0 and _ACTIVE[1] != "H"):
                continue
            # one with the mass of an adduct already listed is that adduct (a formula "NH3" is
            # NH4, "C6H15N" is TEA): two columns of one mass would trade intensity
            if any(x.name == a.name or abs(x.mass - a.mass) < 1e-3 for x in adducts):
                continue
            adducts.append(a)
        return cls(adducts, max_per_type, max_total)

    def names(self) -> list[str]:
        return [a.name for a in self.adducts]

    def states(self, max_total: int | None = None, max_types_mixed: int = 2) -> list[AdductState]:
        """All adduct states up to ``max_total`` adducts (mixing at most ``max_types_mixed`` types)."""
        max_total = self.max_total if max_total is None else max_total
        states = {AdductState()}
        names = self.names()
        for total in range(1, max_total + 1):
            for combo in combinations_with_replacement(names, total):
                types = set(combo)
                if len(types) > max_types_mixed:
                    continue
                counts = tuple(sorted(((n, combo.count(n)) for n in types), key=lambda t: names.index(t[0])))
                if any(k > self.max_per_type for _, k in counts):
                    continue
                states.add(AdductState(counts))
        return sorted(states, key=lambda s: (s.total, s.mass))

    def state_of(self, label: str) -> AdductState | None:
        """The state a column label names - a state of the library, or a combination of its
        adduct types beyond its limits, as the columns of a component merged with its adduct
        form carry (+3K where at most two of a type are listed) - or None for an adduct the
        library does not hold."""
        st = AdductState.from_label(label, self.names())
        names = set(self.names())
        return st if all(n in names for n, _ in st.counts) else None

    def deltas(self) -> dict[str, float]:
        return {a.name: a.mass for a in self.adducts}

    def avg_deltas(self) -> dict[str, float]:
        """Each adduct's shift of an average mass, for comparing average masses."""
        return {a.name: a.avg_mass for a in self.adducts}
