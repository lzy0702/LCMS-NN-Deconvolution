"""Sample product-related impurities and unrelated contaminants for a main compound."""

from __future__ import annotations

import numpy as np

from ..chem.classes import class_isotope_pattern
from ..chem.formula import Formula
from ..chem.isotopes import isotope_pattern
from .compounds import ClassConfig, peptide_formula, sample_compound
from .spec import Compound

# Class-specific mass deltas (Da) that generate a realistic impurity.
_DELTAS: dict[str, list[tuple[str, float]]] = {
    "peptide": [
        ("oxidation", 15.9949), ("dioxidation", 31.9898), ("deamidation", 0.9840),
        ("water loss", -18.0106), ("C-term Lys loss", -128.0949), ("+Hex (glycation)", 162.0528),
        ("-Hex", -162.0528), ("-Fuc", -146.0579), ("succinimide", -18.0106),
        ("pyroGlu", -17.0265), ("+Na-H clip", 21.9819),
    ],
    "dna": [
        ("n-1 (dT)", -304.0460), ("n-1 (dC)", -289.0464), ("n+1 (dA)", 313.0576),
        ("depurination", -135.0545), ("+cyanoethyl", 53.0266), ("-H2O", -18.0106),
    ],
    "rna": [
        ("n-1 (U)", -306.0253), ("n-1 (C)", -305.0413), ("n+1 (A)", 329.0525),
        ("PS->PO", -15.9772), ("+cyanoethyl", 53.0266), ("2'-OMe", 14.0157),
    ],
    "ps_dna": [
        ("PS->PO", -15.9772), ("n-1 (dT)", -304.0460), ("depurination", -135.0545),
        ("+cyanoethyl", 53.0266), ("2x PS->PO", -31.9544),
    ],
    "ps_rna": [
        ("PS->PO", -15.9772), ("n-1 (U)", -306.0253), ("+cyanoethyl", 53.0266),
    ],
    "glycan": [
        ("-Hex", -162.0528), ("+Hex", 162.0528), ("+HexNAc", 203.0794),
        ("+NeuAc", 291.0954), ("sulfation", 79.9568),
    ],
    "peg": [("+unit", 44.0262), ("-unit", -44.0262), ("+2 units", 88.0524)],
    "ppg": [("+unit", 58.0419), ("-unit", -58.0419)],
    "plga": [("+lactide", 72.0211), ("+glycolide", 58.0055)],
    "small_molecule": [
        ("oxidation", 15.9949), ("+H2O", 18.0106), ("-H2O", -18.0106),
        ("demethylation", -14.0157), ("+2H", 2.0157),
    ],
}


def _class_deltas(cls: str) -> list[tuple[str, float]]:
    return _DELTAS.get(cls, _DELTAS["peptide"])


#: what a solid-phase synthesis and its cleavage leave on a chain: (name, gained, lost, the
#: residues one of which the chain must hold; "" for any chain)
SPPS_MODIFICATIONS = (
    ("oxidation", "O", "", "MWC"), ("water loss", "", "H2O", "DESTN"),
    ("ammonia loss", "", "NH3", "NQ"), ("+tBu", "C4H8", "", "STYDECW"),
    ("+trifluoroacetyl", "C2F3O", "H", ""), ("piperidide", "C5H11N", "H2O", "D"),
    ("+acetyl", "C2H2O", "", ""), ("+Pbf", "C13H16O3S", "", "R"),
)
#: how often each kind of synthesis impurity is drawn
SPPS_KINDS = (("deletion", 0.35), ("truncation", 0.25), ("double incorporation", 0.10),
              ("modification", 0.30))


def sample_spps_impurities(
    rng: np.random.Generator,
    parent: Compound,
    parent_id: int,
    max_impurities: int = 12,
    abundance_range: tuple[float, float] = (1e-4, 1e-1),
) -> list[tuple[Compound, float]]:
    """The impurities of a peptide made on a resin (``parent.meta["sequence"]``, an amide).

    A deletion lacks one residue (a failed coupling); a truncation is a C-terminal piece, since
    the chain grows from the C-terminus, acetylated in three of ten cases (capping); a double
    incorporation carries one residue twice; a modification is one of
    :data:`SPPS_MODIFICATIONS` on the full chain, where the chain holds a residue that takes
    it. Each has the isotope pattern of its own composition, and carries its own chain
    (``meta["sequence"]``, and ``meta["capped"]`` where its N-terminus is acetylated), from
    which it takes its charges (:func:`lcmsdeconv.synth.charge.peptide_charge_shape`).
    Abundances as :func:`sample_impurities`.
    """
    seq = list(parent.meta["sequence"])
    kinds = [k for k, _w in SPPS_KINDS]
    weights = np.array([w for _k, w in SPPS_KINDS])
    n = int(min(rng.poisson(4), max_impurities))
    out: list[tuple[Compound, float]] = []
    used: set[str] = set()
    for _ in range(n):
        kind = kinds[int(rng.choice(len(kinds), p=weights / weights.sum()))]
        at = int(rng.integers(len(seq)))
        chain, capped = seq, False
        if kind == "deletion":
            chain = seq[:at] + seq[at + 1:]
            label, formula = f"des-{seq[at]}{at + 1}", peptide_formula(chain, True)
            key = f"des-{seq[at]}"
        elif kind == "truncation":
            first = int(rng.integers(1, max(2, len(seq) - 2)))
            capped = bool(rng.random() < 0.3)
            chain = seq[first:]
            formula = peptide_formula(chain, True)
            if capped:
                formula = formula + Formula("C2H2O")
            label = key = f"{'Ac-' if capped else ''}{first + 1}-{len(seq)}"
        elif kind == "double incorporation":
            chain = seq[:at] + [seq[at]] + seq[at:]
            label, formula = f"+{seq[at]}", peptide_formula(chain, True)
            key = label
        else:
            name, gain, loss, needs = SPPS_MODIFICATIONS[int(rng.integers(len(SPPS_MODIFICATIONS)))]
            if needs and not set(needs) & set(seq):
                continue
            formula = peptide_formula(seq, True)
            if gain:
                formula = formula + Formula(gain)
            if loss:
                formula = formula - Formula(loss)
            label = key = name
            capped = name == "+acetyl"
        abundance = float(np.exp(rng.uniform(np.log(abundance_range[0]), np.log(abundance_range[1]))))
        if key in used or len(seq) < 4:
            continue
        used.add(key)
        pat = isotope_pattern(formula, 1e-4)
        comp = Compound(pat.average_mass, parent.compound_class, pat, name=f"{parent.name} [{label}]",
                        parent_id=parent_id, kind="impurity",
                        meta={"delta": pat.average_mass - parent.mass, "spps": kind,
                              "synthesis": "spps", "sequence": "".join(chain),
                              "capped": capped})
        out.append((comp, abundance))
    return out


def sample_impurities(
    rng: np.random.Generator,
    parent: Compound,
    parent_id: int,
    max_impurities: int = 12,
    abundance_range: tuple[float, float] = (1e-4, 1e-1),
) -> list[tuple[Compound, float]]:
    """Return (impurity compound, relative abundance) pairs for ``parent``.

    Abundances are relative to the parent (=1.0), log-uniform in ``abundance_range``. A peptide
    made by solid-phase synthesis (``parent.meta["synthesis"] == "spps"``) gets that
    synthesis's impurities (:func:`sample_spps_impurities`).
    """
    if parent.meta.get("synthesis") == "spps" and parent.meta.get("sequence"):
        return sample_spps_impurities(rng, parent, parent_id, max_impurities, abundance_range)
    deltas = _class_deltas(parent.compound_class)
    n = int(min(rng.poisson(4), max_impurities))
    out: list[tuple[Compound, float]] = []
    used: set[float] = set()
    for _ in range(n):
        name, dm = deltas[int(rng.integers(len(deltas)))]
        if abs(dm) < 1e-6:
            continue
        mult = 1 if rng.random() > 0.25 else int(rng.integers(2, 4))
        dm_total = dm * mult
        new_mass = parent.mass + dm_total
        if new_mass < 100 or round(dm_total, 3) in used:
            continue
        used.add(round(dm_total, 3))
        pat = class_isotope_pattern(new_mass, parent.compound_class).shifted(
            new_mass - class_isotope_pattern(new_mass, parent.compound_class).average_mass
        )
        abundance = float(np.exp(rng.uniform(np.log(abundance_range[0]), np.log(abundance_range[1]))))
        label = f"{name}" if mult == 1 else f"{mult}x {name}"
        comp = Compound(new_mass, parent.compound_class, pat, name=f"{parent.name} [{label}]",
                        parent_id=parent_id, kind="impurity", meta={"delta": dm_total})
        out.append((comp, abundance))
    return out


def sample_contaminant(
    rng: np.random.Generator, classes: list[ClassConfig]
) -> tuple[Compound, float]:
    """An unrelated co-eluting compound at low abundance."""
    from .compounds import choose_class

    comp = sample_compound(rng, choose_class(rng, classes))
    comp.kind = "contaminant"
    ab = float(np.exp(rng.uniform(np.log(1e-3), np.log(1.0))))
    return comp, ab
