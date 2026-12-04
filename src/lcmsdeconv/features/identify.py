"""What identifying an adduct form reported apart shares between the run-level fold
(:func:`lcmsdeconv.features.link.fold_adduct_forms`) and the marking
(:func:`lcmsdeconv.features.annotate.mark_adduct_forms`): a mass difference matched to an adduct
state as read or one isotope off, the class modifications that make a state ambiguous, and the
amount bound of a method's identify-only states.

A species reported apart is an adduct form of a stronger co-eluting species when their mass
difference is an adduct state's shift. Three things can make that reading wrong, and each has a
rule here:

- the form's mass read one isotope off: a weak form's envelope blends with its neighbours', and
  its average mass can come out a dalton from where it is (a sodium form 1.05 Da light), outside
  the tolerance of a form read well. The difference is then also tested one isotope step
  (:data:`ISOTOPE_STEP`) up and down (:func:`read_off_window`); a match as read, to any co-eluting
  parent, always comes first;
- a modification of the species' class with the same shift, read up to one isotope off
  (:func:`ambiguity`): an ammonium form (+17.03 Da) lies 0.03 Da from an oxidised impurity
  (+15.99 Da) read one isotope heavy, and a fit cannot tell the two apart. Such a state is
  ambiguous: a form identified at it is kept out of its parent's merged amount, and a species that
  matches it only one isotope off is not identified;
- a species too strong for an adduct form of its parent: a method's identify-only states are
  identified only up to an amount bound (:func:`state_bound`), the species' amount counted with
  the parent's columns at its mass that the parent's own ladder does not explain
  (:func:`unexplained_columns`): a conjugate co-eluting with its parent two daltons below one of
  the parent's adduct states is fitted partly as that column, and what is reported apart reads a
  fraction of it.
"""

from __future__ import annotations

from functools import lru_cache

from ..chem.adducts import ADDUCTS, AdductState
from ..chem.modifications import Modification, annotate_delta

#: one isotope step (13C - 12C, Da): how far a form's mass read one isotope off lies from its state
ISOTOPE_STEP = 1.00336

#: an identify-only state of one unit is identified only where the form's base amount is at most
#: this share of its parent's base form; the forms of the +177.16 Da unit identified on real runs
#: read 0.026-0.343 of their parent's base form (composition fits 0.03-0.28): 1.46 times the
#: largest. A conjugate stronger than half its parent is no adduct form of it
R_MAX_UNIT = 0.5

#: a combination's bound is this many times what independent attachment predicts, the product
#: of its parent's own single steps; and a fitted column of two or more adduct units counts into
#: its species' merged amount only within this many times that prediction (independent
#: attachments give falling or constant steps; amine ladders rise up to 1.3 times; a blend of
#: two species in one column about 2 times)
LADDER_FACTOR = 3.0


def class_modifications(delta: float, cls: str | None, tolerance: float,
                        mass_type: str = "average") -> list[Modification]:
    """The modifications of the class ``cls`` (those listed for it, not for any class only) whose
    delta, or a multiple of a repeating one's, explains ``delta`` within ``tolerance``, the
    closest first: the check 0.1.2's fold and marking make before they identify a form."""
    if not cls:
        return []
    return [m for m in annotate_delta(delta, cls, tolerance=tolerance, mass_type=mass_type,
                                      multiple_tolerance=1.0) if cls in m.classes]


def ambiguity(shift: float, cls: str | None, tolerance: float,
              mass_type: str = "average") -> tuple[Modification, int] | None:
    """The class modification an adduct state of ``shift`` (Da) cannot be told from: the one
    whose delta lies within ``tolerance`` of the shift read as is or one isotope off
    (|shift - delta - k ISOTOPE_STEP| <= tolerance, k = 0, +1, -1), and that k; where several
    do, one matched as read first (as :func:`match_state` ranks), then the closest; None where
    none does."""
    return _ambiguity(round(float(shift), 9), cls, round(float(tolerance), 9), mass_type)


@lru_cache(maxsize=4096)
def _ambiguity(shift: float, cls: str | None, tolerance: float, mass_type: str):
    best = None
    for k in (0, 1, -1):
        for m in class_modifications(shift - k * ISOTOPE_STEP, cls, tolerance, mass_type):
            err = abs(shift - k * ISOTOPE_STEP - m.delta_for(mass_type))
            if best is None or (k != 0, err) < (best[1] != 0, best[2]):
                best = (m, k, err)
    return None if best is None else (best[0], best[1])


def ambiguous_text(label: str, mod: Modification, k: int) -> str:
    """Why a state is ambiguous: "+NH4 form or oxidation impurity read one isotope off"."""
    return f"{label} form or {mod.name} impurity" + (" read one isotope off" if k else "")


def read_off_text(k: int) -> str:
    """A form read ``k`` isotopes off its state, as the records and flags write it ("+1.00 Da")."""
    return f"{k * ISOTOPE_STEP:+.2f} Da"


#: the flag of a form identified one isotope off its state
READ_OFF_FLAG = "form read one isotope off"


def read_off_window(tolerance: float) -> float:
    """The window of a match one isotope off: the state's tolerance, at most half an isotope
    step, so that it reaches the next tooth of the comb and never two (where the tolerance is
    wider than half a step, as for forms read apart at 8 kDa and time-of-flight resolving power,
    the match as read already covers a form one isotope off)."""
    return min(float(tolerance), 0.5 * ISOTOPE_STEP)


def match_state(delta: float, shifts, tolerances, read_off: bool = True
                ) -> list[tuple[int, int, float]]:
    """The states a mass difference ``delta`` matches: (index into ``shifts``, k, error) for each
    state whose shift lies within its tolerance of ``delta`` as read (k = 0), and, with
    ``read_off``, of ``delta`` read one isotope off (k = +1: the form read heavy, -1: light; within
    :func:`read_off_window` of the tolerance, and only beyond the tolerance as read), closest
    first, every k = 0 match before any other."""
    out = []
    for i, (shift, tol) in enumerate(zip(shifts, tolerances)):
        err = abs(delta - shift)
        if err <= tol:
            out.append((i, 0, err))
        elif read_off:
            w = read_off_window(tol)
            for k in (1, -1):
                e = abs(delta - k * ISOTOPE_STEP - shift)
                if e <= w:
                    out.append((i, k, e))
    out.sort(key=lambda m: (m[1] != 0, m[2]))
    return out


def state_units(state: AdductState, region_names) -> tuple[dict[str, int], dict[str, int]]:
    """A state's identify-only units and its region adducts, by name and count: the adducts the
    regions fit (``region_names``: the method's mode library with its include), and those they
    do not, other than solvents (water: a unit's form with water is still one unit)."""
    units: dict[str, int] = {}
    region: dict[str, int] = {}
    names = set(region_names)
    for n, k in state.counts:
        if n in names:
            region[n] = region.get(n, 0) + k
        elif getattr(ADDUCTS.get(n), "category", "other") != "solvent":
            units[n] = units.get(n, 0) + k
    return units, region


def state_bound(state: AdductState, region_names, steps: dict[str, float]) -> float:
    """The largest share of its parent's base form a form at the identify-only state ``state``
    may hold (its base amount over the parent's): :data:`R_MAX_UNIT` for one unit (with water or
    alone); for a combination, :data:`LADDER_FACTOR` times the product of the parent's own single
    steps, ``steps`` (by adduct name: the parent's amount under that adduct alone over its base
    form; a unit without a measured step counts :data:`R_MAX_UNIT`, a region adduct without
    one 0)."""
    units, region = state_units(state, region_names)
    if not region and sum(units.values()) == 1:
        return R_MAX_UNIT
    bound = LADDER_FACTOR
    for n, k in units.items():
        r = steps.get(n)
        bound *= (R_MAX_UNIT if r is None else r) ** k
    for n, k in region.items():
        bound *= float(steps.get(n) or 0.0) ** k
    return bound


def unexplained_columns(parent, parent_mass: float, position: float, cls: str | None,
                        mass_type: str = "average") -> list[tuple[str, float]]:
    """The region-fitted adduct columns of ``parent`` that its own ladder does not explain and
    whose position lies within one isotope-envelope sigma of ``position``, as (label, amount).

    A column of two or more adducts is unexplained where the parent has no column of one of its
    single adducts, or holds more than :data:`LADDER_FACTOR` times what its single steps predict
    (the base amount times the product of each adduct's step): the ladder rule of the merged
    amount's guard (:func:`lcmsdeconv.features.annotate.merged_amount_guards`). Columns that forms
    folded into the parent brought are not the region's. Positions are ``parent_mass`` plus the
    state's shift on ``mass_type`` masses; sigma is the class's
    (:func:`lcmsdeconv.features.annotate.envelope_sigma`). A co-eluting species within one sigma
    of such a column can have been fitted partly as it (a conjugate 2.1 Da below the parent's
    +K+TPAO position), so the amount bound counts these columns with the species it judges."""
    from ..chem.adducts import label_counts
    from .annotate import envelope_sigma

    base = parent.base_intensity
    if not base > 0:
        return []
    total = parent.total_intensity
    amounts = {lab: fr * total for lab, fr in parent.adduct_fractions().items()}
    brought: dict[str, float] = {}
    for r in parent.folded_forms:
        for lab, v in r.labels.items():
            brought[lab] = brought.get(lab, 0.0) + v
    single: dict[str, float] = {}
    for lab, v in amounts.items():
        cnt = label_counts(lab)
        if len(cnt) == 1 and cnt[0][1] == 1:
            single[cnt[0][0]] = single.get(cnt[0][0], 0.0) + v
    sigma = envelope_sigma(position, cls)
    out = []
    for lab, v in amounts.items():
        if lab == "base":
            continue
        own = v - brought.get(lab, 0.0)
        st = AdductState.from_label(lab)
        if st.total < 2 or not own > 1e-9 * total:
            continue
        shift = st.avg_mass if mass_type == "average" else st.mass
        if abs(parent_mass + shift - position) > sigma:
            continue
        if all(single.get(n, 0.0) > 0 for n, _k in st.counts):
            pred = base
            for n, k in st.counts:
                pred *= (single[n] / base) ** k
            if own <= LADDER_FACTOR * pred:
                continue
        out.append((lab, own))
    return out


def bound_text(label: str, parent_mass: float, share: float, columns=()) -> str:
    """The flag of a species at an identify-only state's position above the amount bound
    (``columns``: the labels of the parent's unexplained columns counted with it)."""
    counted = (f", counting the parent's {', '.join(columns)} beyond its ladder" if columns
               else "")
    return (f"at the {label} position of {parent_mass:.2f} Da ({share:.2f} of its base form"
            f"{counted}): too strong for an adduct form")
