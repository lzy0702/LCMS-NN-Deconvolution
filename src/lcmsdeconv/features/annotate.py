"""Annotate deconvolved species relative to the main species of their region."""

from __future__ import annotations

import numpy as np

from ..chem.adducts import AdductState
from ..chem.modifications import annotate_delta
from ..core.model import Species, charge_text
from .charge_check import check_text

#: Tolerance (Da, ppm of the mass, whichever is larger) of a mass difference between two
#: species of one run, by mass type. The difference cancels most of the run's calibration error,
#: so it is tighter than a mass's own: 0.15 Da on the average masses of 5-10 kDa species. The
#: floor keeps the deaminated form of a co-eluting 6.8 kDa oligonucleotide, whose envelope
#: coincides with its parent's but for a dalton and reads 0.12 Da light (docs/benchmarks.md).
DELTA_TOLERANCE = {"mono": (0.05, 12.0), "average": (0.15, 15.0)}

#: A species whose charge states disagree is read less exactly: where its and the main species'
#: mass spreads (combined) exceed the tolerance, a modification is named within them, up to this
#: many ppm (the tolerance before the like-with-like comparison): a PS-to-PO impurity whose
#: envelope overlaps its parent's at time-of-flight resolving power can read a few tenths of a
#: dalton off, and its charge states disagree as much.
SPREAD_CAP_PPM = 40.0

#: the flag a species carries when adduct forms of it are listed apart (mark_adduct_forms)
ADDUCT_FORMS_FLAG = "adduct forms listed apart, counted in its all-forms amount: "


def delta_tolerance(mass: float, mass_type: str = "average", tolerance_da: float | None = None,
                    tolerance_ppm: float | None = None) -> float:
    """The tolerance of a mass difference to a species of ``mass`` (:data:`DELTA_TOLERANCE`
    unless given)."""
    da, ppm = DELTA_TOLERANCE["mono" if mass_type == "mono" else "average"]
    da = da if tolerance_da is None else tolerance_da
    ppm = ppm if tolerance_ppm is None else tolerance_ppm
    return max(da, abs(mass) * ppm * 1e-6)


def _average(s: Species) -> float:
    """A species' average mass (its ``mass`` until :func:`lcmsdeconv.process.apply_mass_type`
    has set ``mass_average``)."""
    return s.mass if s.mass_average is None else s.mass_average


def like_masses(a: Species, b: Species) -> tuple[float, float, str]:
    """Two species' masses of one kind, and the kind: their monoisotopic masses where both
    report one as their primary mass (``mass_type`` mono), else their average masses - never
    one of each."""
    if a.mass_type == "mono" and b.mass_type == "mono":
        return a.mass, b.mass, "mono"
    return _average(a), _average(b), "average"


def adduct_forms(species: list[Species]) -> dict[int, list[Species]]:
    """The species marked as adduct forms (:func:`mark_adduct_forms`), by ``id()`` of their
    parent; a form whose parent is not in ``species`` (or is itself a form) is not one here."""
    by_id = {s.id: s for s in species}
    out: dict[int, list[Species]] = {}
    for s in species:
        if s.adduct_form_of is None:
            continue
        p = by_id.get(s.adduct_form_of)
        if p is None or p is s or p.adduct_form_of is not None:
            continue
        out.setdefault(id(p), []).append(s)
    return out


def listed_species(species: list[Species]) -> list[Species]:
    """The species that are not another listed species' adduct form: the impurity table's."""
    forms = {id(f) for fl in adduct_forms(species).values() for f in fl}
    return [s for s in species if id(s) not in forms]


#: how far a species' band at half height reaches beyond its outermost scans at half height or
#: more, in median scan steps of its trace: the trace crosses half height within one step beyond
#: such a scan, and the apex it is compared with (the highest scan) lies within half a step of the
#: true apex
BAND_SCAN_STEPS = 1.5


def _half_height_span(s: Species) -> tuple[float, float] | None:
    """The species' elution band at half height: from its first to its last scan at half its
    highest scan or more, widened by :data:`BAND_SCAN_STEPS` median scan steps on each side, so
    that sampling alone does not decide the band test. At a scan a second a form on its parent's
    flank can peak one scan beyond the parent's last scan at half height."""
    y = np.asarray(s.intensity, dtype=float)
    if not y.size or not float(y.max()) > 0:
        return None
    idx = np.flatnonzero(y >= 0.5 * float(y.max()))
    t = np.asarray(s.time, dtype=float)
    step = float(np.median(np.diff(t))) if t.size > 1 else 0.0
    dt = BAND_SCAN_STEPS * step if step > 0 else 0.0
    return float(t[idx[0]]) - dt, float(t[idx[-1]]) + dt


def _co_elute(p: Species, s: Species, max_apex_min: float) -> bool:
    """Apexes within ``max_apex_min``, or one region and each apex inside the other's elution
    band at half height (:func:`_half_height_span`: its scans at half height, widened by 1.5 scan
    steps). Overlapping bands alone are not enough: a 4522 Da species of the IP-RPLC
    NC run peaking 0.26 min before a 4264 Da one, at the start of their region, lies two DIPEA
    above it, and its band overlaps the other's at half height."""
    if abs(p.rt_apex - s.rt_apex) <= max_apex_min:
        return True
    if p.region_id < 0 or p.region_id != s.region_id:
        return False
    a, b = _half_height_span(p), _half_height_span(s)
    return (a is not None and b is not None and a[0] <= s.rt_apex <= a[1]
            and b[0] <= p.rt_apex <= b[1])


def mark_adduct_forms(species: list[Species], library, max_n: int = 4,
                      max_apex_min: float = 0.05, tolerance_da: float | None = None,
                      tolerance_ppm: float | None = None, read_apart_states=None,
                      read_apart_tolerance: tuple[float, float] = (0.6, 0.0),
                      read_off: bool = False, region_names=None) -> list[Species]:
    """Mark the species that are adduct forms of a stronger species they co-elute with.

    A region's decoder fits a species' adduct forms as adduct columns of it only for the adducts
    it sees next to the region's strongest species, and up to the method's ``max_per_type`` of
    a kind; :func:`lcmsdeconv.features.link.fold_adduct_forms` folds a form reported apart only
    for cation adducts and adducts some region evidenced, where the two traces correlate. The
    rest stay species of their own and read as impurities: under tripropylamine-HFIP ion pairing
    a species can carry a ladder of tripropylamine N-oxides (159.27 Da each), and one of them was
    named "3x +cyanoethyl".

    A species is an adduct form of a stronger species (base form) of its polarity when its mass is
    the other's plus ``n`` (1 to ``max_n``) times one adduct of ``library`` that applies to the
    polarity (average-mass shifts for average masses, monoisotopic for monoisotopic ones;
    within :func:`delta_tolerance` of the parent's mass), the two co-elute (apexes within
    ``max_apex_min``, or one region and each apex inside the other's band at half height), and no
    modification of the species' class explains the difference within that tolerance as well (a
    report too many is the lesser error; the species is flagged "ambiguous: ..."). Where several
    species qualify, the strongest is the parent; a parent is never itself an adduct form.
    ``library`` is an :class:`~lcmsdeconv.chem.adducts.AdductLibrary` or a dict of them by
    polarity (the run's evidenced adducts, as the fold's).

    ``read_apart_states`` (states, or a dict of them by polarity) are a method's identify-only
    states: whole states, matched within ``read_apart_tolerance`` (Da, ppm of the parent's mass;
    the run-level fold's: their forms are always read apart, from envelopes that blend with their
    neighbours') and only up to the amount bound of
    :func:`lcmsdeconv.features.identify.state_bound` (``region_names``: the adducts the regions
    fit, the method's mode library with its include), the species' base form counted with the
    parent's columns at its mass that the parent's own ladder does not explain
    (:func:`lcmsdeconv.features.identify.unexplained_columns`). With ``read_off`` a difference
    that matches no state of any co-eluting parent as read is also tested one isotope step up and
    down, as the fold does (:func:`lcmsdeconv.features.identify.match_state`), and the ambiguity
    rule applies as there.

    A species split from a parent's adduct form by its elution profile
    (``isobaric_with``, :func:`lcmsdeconv.features.isobaric.split_isobaric_forms`) is never
    made a form of that parent again; it can be another species' form.

    The form keeps its trace and stays in the list, with ``adduct_form_of`` (the parent's id),
    ``adduct_form`` (the adduct state, "+2TPAO") and ``form_match`` (how it was matched) set; the
    parent's flags name its forms. :func:`impurity_table` and
    :func:`lcmsdeconv.quant.purity.ms_purity` leave forms out of the species they compare and
    count them in their parents' all-forms amounts, and :func:`annotate_species` names them.
    Marking again replaces the marks and the flags of the last marking. Returns ``species``.
    """
    from ..chem.adducts import ADDUCTS  # noqa: F401  (the registry the states name)
    from .identify import (
        READ_OFF_FLAG,
        ambiguity,
        ambiguous_text,
        bound_text,
        class_modifications,
        match_state,
        read_off_text,
        state_bound,
        unexplained_columns,
    )

    for s in species:
        s.adduct_form_of, s.adduct_form, s.form_match = None, "", None
        s.flags = [f for f in s.flags
                   if not f.startswith(ADDUCT_FORMS_FLAG) and f not in s.mark_flags]
        s.mark_flags = []

    def lib_of(pol: int):
        return library.get(pol) if isinstance(library, dict) else library

    def extra_of(pol: int):
        st = (read_apart_states.get(pol, ()) if isinstance(read_apart_states, dict)
              else read_apart_states) or ()
        return [x for x in st if x.counts]

    pols = {s.polarity for s in species}
    if not any((lib_of(p) is not None and lib_of(p).adducts) or extra_of(p) for p in pols) \
            or len(species) < 2:
        return species
    base = {id(s): s.base_intensity for s in species}
    names = list(region_names) if region_names is not None else None
    cache: dict[tuple[int, str], tuple] = {}

    def candidates(pol: int, mt: str):
        """The states a form of polarity ``pol`` may be at: n x one adduct, then the read-apart
        states; their shifts (``mt`` masses) and whether each is read apart."""
        key = (pol, mt)
        if key not in cache:
            lib = lib_of(pol)
            adducts = [a for a in (lib.adducts if lib is not None else [])
                       if not (a.polarity and a.polarity != pol)]
            st, shifts, apart = [], [], []
            for a in adducts:
                shift = a.avg_mass if mt == "average" else a.mass
                if not shift > 0:
                    continue
                for n in range(1, max_n + 1):
                    st.append(AdductState(((a.name, n),)))
                    shifts.append(n * shift)
                    apart.append(False)
            have = {frozenset(x.as_dict().items()) for x in st}
            for x in extra_of(pol):
                if frozenset(x.as_dict().items()) in have:
                    continue
                st.append(x)
                shifts.append(x.avg_mass if mt == "average" else x.mass)
                apart.append(True)
            order = names if names is not None else (lib.names() if lib is not None else [])
            # how far above its parent a form of the library may lie (0.1.2's reach, over every
            # adduct of the library)
            every = lib.adducts if lib is not None else []
            reach = (max_n * max(max(a.mass, a.avg_mass) for a in every) + 1.0) if every else 0.0
            cache[key] = (st, np.array(shifts, dtype=float), apart, order, reach)
        return cache[key]

    parents: list[Species] = []
    forms: dict[int, list[Species]] = {}
    units: dict[int, dict[str, float]] = {}  # the one-unit forms marked on each parent
    for s in sorted(species, key=lambda x: -base[id(x)]):
        found = None
        notes: list[str] = []
        as_read = False  # a co-eluting parent matched as read: no match one isotope off
        for phase in (0, 1) if read_off else (0,):
            if phase == 1 and as_read:
                break
            for p in parents:
                if p.polarity != s.polarity or not base[id(p)] > base[id(s)]:
                    continue
                if s.isobaric_with is not None and s.isobaric_with[0] == p.id:
                    continue  # told apart from p's adduct form by its elution profile
                ms, mp, mt = like_masses(s, p)
                delta = ms - mp
                st, shifts, apart, order, reach = candidates(s.polarity, mt)
                if not st or not delta > 0:
                    continue
                tol = delta_tolerance(mp, mt, tolerance_da, tolerance_ppm)
                wide = max(read_apart_tolerance[0], abs(mp) * read_apart_tolerance[1] * 1e-6, tol)
                tols = [wide if a else tol for a in apart]
                matches = [(j, kk) for j, kk, _e in match_state(delta, shifts, tols,
                                                                read_off=phase == 1)
                           if (kk != 0) == (phase == 1) and (apart[j] or delta <= reach)]
                if not matches or not _co_elute(p, s, max_apex_min):
                    continue
                as_read = as_read or phase == 0
                cls = s.compound_class or p.compound_class
                for j, kk in matches:
                    state, t = st[j], tols[j]
                    mods = class_modifications(delta, cls, t, mt)
                    amb = ambiguity(shifts[j], cls, t, mt)
                    if mods or (kk and amb):
                        m = mods[0] if mods else amb[0]
                        notes.append(f"ambiguous: {state.label} form of {p.mass:.2f} Da"
                                     + (" read one isotope off, or its " if kk else " or ")
                                     + f"{m.name} impurity")
                        if not apart[j]:  # the delta tolerance: no other state of this parent
                            break
                        continue
                    label = AdductState.from_label(state.label, order).label
                    if apart[j]:  # an identify-only state: up to its amount bound
                        steps = dict(_steps_of(p))
                        for n, v in units.get(id(p), {}).items():
                            steps[n] = steps.get(n, 0.0) + v / max(base[id(p)], 1e-300)
                        cols = unexplained_columns(p, mp, ms, cls, mt)
                        share = ((base[id(s)] + sum(v for _lab, v in cols))
                                 / max(base[id(p)], 1e-300))
                        if share > state_bound(state, order, steps):
                            notes.append(bound_text(label, p.mass, share,
                                                    [lab for lab, _v in cols]))
                            continue
                    found = (p, label, kk, t, apart[j], delta,
                             "" if amb is None else ambiguous_text(label, *amb))
                    break
                if found is not None:
                    break
            if found is not None:
                break
        if found is None:
            for note in notes:
                if note not in s.flags:
                    s.flags.append(note)
                    s.mark_flags.append(note)
            parents.append(s)
            continue
        p, label, kk, t, is_apart, delta, amb = found
        s.adduct_form_of, s.adduct_form = p.id, label
        s.form_match = {"parent": p.id, "state": label, "delta": float(delta),
                        "tolerance_da": float(t), "read_apart": bool(is_apart),
                        "read_off": read_off_text(kk) if kk else None, "ambiguous": amb or None}
        if kk:
            flag = f"{READ_OFF_FLAG} ({read_off_text(kk)})"
            s.flags.append(flag)
            s.mark_flags.append(flag)
        if is_apart:
            st_ = AdductState.from_label(label)
            if st_.total == 1:
                n = st_.counts[0][0]
                units.setdefault(id(p), {})[n] = units.get(id(p), {}).get(n, 0.0) + base[id(s)]
        forms.setdefault(id(p), []).append(s)
    for p in parents:
        if id(p) in forms:
            p.flags.append(ADDUCT_FORMS_FLAG + ", ".join(
                f"{f.adduct_form} ({f.mass:.2f} Da"
                + (f", read {f.form_match['read_off']})" if f.form_match.get("read_off") else ")")
                for f in sorted(forms[id(p)], key=lambda x: x.mass)))
    return species


def _steps_of(sp: Species) -> dict[str, float]:
    """A species' single adduct steps (:func:`lcmsdeconv.features.link._single_steps`)."""
    from .link import _single_steps

    return _single_steps(sp)


def annotate_species(
    species: list[Species],
    main: Species | None = None,
    tolerance_da: float | None = None,
    relative_tolerance_ppm: float | None = None,
) -> list[Species]:
    """Label each species with its mass delta to the main species and matching modifications.

    Masses are compared like with like (:func:`like_masses`): monoisotopic masses where both
    species report one as their primary mass, with the modifications' monoisotopic deltas, else
    average masses with their average-mass deltas, within :func:`delta_tolerance` of the main
    species' mass. A difference of average masses gets the two species' combined mass spread
    where that is larger, up to :data:`SPREAD_CAP_PPM`; a monoisotopic mass is read on the
    isotope comb and keeps its own tolerance (``tolerance_da`` and ``relative_tolerance_ppm`` set
    the tolerance instead). Where several modifications match, all are named, the closest first
    (a phosphorothioate A and a phosphodiester G residue differ by 0.07 Da). A species marked as
    another's adduct form (:func:`mark_adduct_forms`) is named as that.
    """
    if not species:
        return species
    forms = adduct_forms(species)
    listed = listed_species(species)
    if main is None:
        main = max(listed or species, key=lambda s: s.base_intensity)
    main.annotations.append("main component")
    main.name = main.name or "main"
    for s in listed:
        if s is main:
            continue
        ms, mm, mt = like_masses(s, main)
        delta = ms - mm
        tol = delta_tolerance(mm, mt, tolerance_da, relative_tolerance_ppm)
        if tolerance_da is None and relative_tolerance_ppm is None and mt == "average":
            # the charge states' average masses disagree by their spread; a monoisotopic mass is
            # read on the comb and keeps its own tolerance (0.05 Da / 12 ppm)
            spread = float(np.hypot(s.mass_spread_ppm or 0.0, main.mass_spread_ppm or 0.0))
            tol = max(tol, min(spread, SPREAD_CAP_PPM) * 1e-6 * mm)
        hits = annotate_delta(delta, s.compound_class, tolerance=tol, mass_type=mt)
        s.annotations.append(f"{delta:+.3f} Da vs main"
                             + (" (monoisotopic)" if mt == "mono" else ""))
        if hits:
            s.annotations.append(" or ".join(h.name for h in hits[:3]))
            s.name = s.name or hits[0].name
        elif abs(delta - mm) < max(tol, 40e-6 * mm):
            # a dimer is read on other ions than its monomer, at twice the mass: 40 ppm, as before
            s.annotations.append("dimer of main")
            s.name = s.name or "dimer"
        else:
            s.name = s.name or f"unknown {delta:+.1f} Da"
    for p in listed:
        for f in forms.get(id(p), ()):
            mf, mm, mt = like_masses(f, main)
            f.annotations.append(f"{mf - mm:+.3f} Da vs main"
                                 + (" (monoisotopic)" if mt == "mono" else ""))
            f.annotations.append(f"adduct form of {p.name or 'species'} ({p.mass:.2f} Da): "
                                 f"{f.adduct_form}")
            f.name = f.name or f"{p.name or f'{p.mass:.2f} Da'} {f.adduct_form}"
    return species


def _label_names(label: str) -> list[str]:
    """The adducts a state label names, in the label's order ("+2Na+K": Na, K)."""
    out = []
    for tok in (label or "").split("+"):
        if tok and tok != "base":
            i = 0
            while i < len(tok) and tok[i].isdigit():
                i += 1
            out.append(tok[i:])
    return out


def _all_forms(s: Species, forms: list[Species]) -> tuple[float, dict[str, float]]:
    """``s``'s amount over its adduct forms and those listed apart, and each form's share: a
    form's own adduct columns count as the combined state (+TPAO with a +Na column: +Na+TPAO)."""
    if not forms:
        return s.total_intensity, s.adduct_fractions()
    own = s.adduct_fractions() or {"base": 1.0}
    # labels name their adducts in the library's order: keep it, the parent's own labels as they are
    order: list[str] = []
    for lab in sorted(own, key=lambda x: -len(_label_names(x))):
        order += [n for n in _label_names(lab) if n not in order]
    for f in forms:
        for lab in [f.adduct_form, *f.adduct_fractions()]:
            order += [n for n in _label_names(lab) if n not in order]
    as_written = {frozenset(AdductState.from_label(lab).as_dict().items()): lab for lab in own}
    amounts: dict[str, float] = {}

    def add(state: AdductState, v: float) -> None:
        key = as_written.get(frozenset(state.as_dict().items())) or state.label or "base"
        amounts[key] = amounts.get(key, 0.0) + v

    for lab, v in own.items():
        add(AdductState.from_label(lab, order), v * s.total_intensity)
    for f in forms:
        st = AdductState.from_label(f.adduct_form, order)
        for lab, v in (f.adduct_fractions() or {"base": 1.0}).items():
            add(st.plus(AdductState.from_label(lab, order), order), v * f.total_intensity)
    total = s.total_intensity + sum(f.total_intensity for f in forms)
    tot = sum(amounts.values())
    return total, ({k: v / tot for k, v in amounts.items()} if tot > 0 else {})


#: the flag of a species some of whose adduct forms its merged amount leaves out
KEPT_OUT_FLAG = "adduct forms not counted in its merged amount: "

#: a weaker species' adduct column within this many isotope-envelope sigmas of a stronger
#: co-eluting species' base form is contested (it can hold that species' isotope tail)
ENVELOPE_SIGMAS = 3.0
#: co-elution of the envelope test: apexes within this many minutes (the fold's)
ENVELOPE_APEX_MIN = 0.1

_SIGMA_CACHE: dict[tuple[str, int], float] = {}


def envelope_sigma(mass: float, cls: str | None) -> float:
    """The standard deviation (Da) of the class's isotope envelope at ``mass``: 2.9 Da for an
    8 kDa phosphorothioate, about 1.2 Da at 3 kDa."""
    from ..chem.classes import class_isotope_pattern

    key = (cls or "peptide", int(round(mass / 25.0)))
    if key not in _SIGMA_CACHE:
        try:
            pat = class_isotope_pattern(max(float(mass), 100.0), cls or "peptide")
            w = np.asarray(pat.abundances, dtype=float)
            m = np.asarray(pat.masses, dtype=float)
            mu = float(np.sum(w * m) / np.sum(w))
            _SIGMA_CACHE[key] = float(np.sqrt(np.sum(w * (m - mu) ** 2) / np.sum(w)))
        except Exception:  # a class without a pattern: an averagine-like width
            _SIGMA_CACHE[key] = 0.0314 * float(np.sqrt(max(mass, 1.0)))
    return _SIGMA_CACHE[key]


def _label_amounts(s: Species) -> dict[str, float]:
    """A species' amount under each of its adduct labels, base included (its forms' shares of
    ``total_intensity``, as :func:`impurity_table` has always counted them)."""
    total = s.total_intensity
    fr = s.adduct_fractions()
    if not fr:
        return {"base": total}
    return {k: v * total for k, v in fr.items()}


class FormAccount:
    """What a listed species' amounts are made of: its base form, its identified adduct forms
    (``records``: fitted, folded and marked :class:`~lcmsdeconv.core.model.AdductFormRecord`), its
    all-forms amount (0.1.2's ``area_all_forms``) and its merged amount (all forms but those the
    guards keep out, :func:`merged_amount_guards`)."""

    def __init__(self, species: Species, base: float, all_forms: float, fractions: dict,
                 records: list):
        self.species = species
        self.base = base
        self.all_forms = all_forms
        self.fractions = fractions
        self.records = records

    @property
    def kept_out(self) -> list:
        return [r for r in self.records if r.contested or r.ambiguous]

    @property
    def merged(self) -> float:
        return max(self.all_forms - sum(r.amount for r in self.kept_out), 0.0)

    @property
    def n_forms(self) -> int:
        return sum(1 for r in self.records if r.how in ("folded", "marked"))


def form_accounts(species: list[Species], guards: bool = True) -> dict[int, FormAccount]:
    """Each listed species' :class:`FormAccount`, by ``id()``: its fitted adduct columns (its own
    columns less what its folded forms brought under the same labels), its folded forms (their
    records) and the species marked as its forms; with ``guards``, the columns and forms its merged
    amount leaves out marked ``contested`` or ``ambiguous`` (the merged-amount guards:
    :func:`merged_amount_guards`)."""
    from ..chem.adducts import AdductState
    from ..core.model import AdductFormRecord

    forms = adduct_forms(species)
    listed = listed_species(species)
    out: dict[int, FormAccount] = {}
    for s in listed:
        marked = forms.get(id(s), [])
        all_forms, fractions = _all_forms(s, marked)
        amounts = _label_amounts(s)
        brought: dict[str, float] = {}
        for r in s.folded_forms:
            for lab, v in r.labels.items():
                brought[lab] = brought.get(lab, 0.0) + v
        records: list[AdductFormRecord] = []
        total = max(s.total_intensity, 1e-300)
        avg = _average(s)
        for lab, v in amounts.items():
            if lab == "base":
                continue
            own = v - brought.get(lab, 0.0)
            if not own > 1e-9 * total:
                continue
            st = AdductState.from_label(lab)
            records.append(AdductFormRecord(
                parent=s.id, adduct=lab, how="fitted",
                mass=(s.mass + (st.mass if s.mass_type == "mono" else st.avg_mass)),
                mass_type=s.mass_type, mass_average=avg + st.avg_mass,
                mass_mono=(None if s.mass_mono is None else s.mass_mono + st.mass),
                rt_apex=s.rt_apex, amount=own, amount_base=own, labels={lab: own},
                region_id=s.region_id))
        records += list(s.folded_forms)
        for f in sorted(marked, key=lambda x: x.mass):
            st = AdductState.from_label(f.adduct_form)
            labels: dict[str, float] = {}
            for lab, v in (_label_amounts(f)).items():
                key = st.plus(AdductState.from_label(lab), None).label
                labels[key] = labels.get(key, 0.0) + v
            m = f.form_match or {}
            records.append(AdductFormRecord(
                parent=s.id, adduct=f.adduct_form, how="marked", id=f.id, mass=f.mass,
                mass_type=f.mass_type, mass_average=_average(f), mass_mono=f.mass_mono,
                rt_apex=f.rt_apex, amount=f.total_intensity, amount_base=f.base_intensity,
                labels=labels, charges=dict(f.charges), region_id=f.region_id,
                flags=list(f.flags), pieces=[f.id], delta=m.get("delta"),
                tolerance=m.get("tolerance_da"), read_apart=bool(m.get("read_apart")),
                read_off=m.get("read_off"), ambiguous=m.get("ambiguous") or None))
        out[id(s)] = FormAccount(s, s.base_intensity, all_forms, fractions, records)
    if guards:
        _guard(species, out)
    return out


def _guard(species: list[Species], accounts: dict[int, FormAccount]) -> None:
    """Mark the fitted columns a species' merged amount leaves out (the merged-amount guards):
    contested, beyond its own adduct ladder or on a stronger co-eluting species' envelope, and
    ambiguous with a modification of its class; a folded or marked form identified at an
    ambiguous state carries its ``ambiguous`` already."""
    from ..chem.adducts import AdductState, label_counts
    from .identify import LADDER_FACTOR, ambiguity, ambiguous_text

    for acc in accounts.values():
        s = acc.species
        fitted = [r for r in acc.records if r.how == "fitted"]
        if not fitted:
            continue
        amounts = _label_amounts(s)
        a0 = amounts.get("base", 0.0)
        single = {}
        for lab, v in amounts.items():
            cnt = label_counts(lab)
            if len(cnt) == 1 and cnt[0][1] == 1:
                single[cnt[0][0]] = single.get(cnt[0][0], 0.0) + v
        stronger = [p for p in species
                    if p is not s and p.polarity == s.polarity and p.time.size
                    and p.base_intensity > s.base_intensity
                    and abs(p.rt_apex - s.rt_apex) <= ENVELOPE_APEX_MIN]
        sigma = envelope_sigma(_average(s), s.compound_class)
        tol = delta_tolerance(_average(s), "average")
        for r in fitted:
            st = AdductState.from_label(r.adduct)
            # (a) ladder: a column of two or more adducts within what independent attachment of
            # the species' own single steps predicts, times the ladder factor
            if st.total >= 2 and a0 > 0:
                missing = [n for n, _k in st.counts if not single.get(n, 0.0) > 0]
                if missing:
                    r.contested = (f"beyond its ladder ({r.adduct} without a "
                                   f"+{missing[0]} column)")
                else:
                    pred = a0
                    for n, k in st.counts:
                        pred *= (single[n] / a0) ** k
                    if r.amount > LADDER_FACTOR * pred:
                        steps = " and ".join(f"+{n}" for n, _k in st.counts)
                        r.contested = (f"beyond its ladder ({r.adduct} {r.amount / pred:.1f} x "
                                       f"what {steps} predict)")
            # (a) envelope: a column on a stronger co-eluting species' base form
            if r.contested is None and sigma > 0:
                centre = _average(s) + st.avg_mass
                near = [(abs(centre - _average(p)) / sigma, p) for p in stronger]
                near = [x for x in near if x[0] <= ENVELOPE_SIGMAS]
                if near:
                    dist, p = min(near, key=lambda x: x[0])
                    r.contested = (f"on the envelope of {p.id} ({_average(p):.2f} Da, "
                                   f"{dist:.1f} envelope sigmas)")
            # (b) ambiguous: the column's state is a modification of the class, read as is or
            # one isotope off
            amb = ambiguity(st.avg_mass, s.compound_class, tol)
            if amb is not None:
                r.ambiguous = ambiguous_text(r.adduct, *amb)


def merged_amount_guards(species: list[Species]) -> dict[int, FormAccount]:
    """Decide, for every listed species, which of its adduct forms its merged amount leaves out
    (:func:`form_accounts`), record them in its ``kept_out`` ({"<how> <adduct>": reason}) and flag
    it ("adduct forms not counted in its merged amount: +Na+K (contested), +NH4 (ambiguous)").
    Changes no species, no base amount and no all-forms amount. Calling it again gives the same
    result. Returns the accounts."""
    accounts = form_accounts(species)
    for s in species:
        s.flags = [f for f in s.flags if not f.startswith(KEPT_OUT_FLAG)]
        s.kept_out = {}
    for acc in accounts.values():
        s = acc.species
        items = []
        for r in acc.kept_out:
            why = "contested" if r.contested else "ambiguous"
            s.kept_out[f"{r.how} {r.adduct}" + (f" {r.id}" if r.id is not None else "")] = (
                f"{why}: {r.contested or r.ambiguous}")
            if f"{r.adduct} ({why})" not in items:
                items.append(f"{r.adduct} ({why})")
        if items:
            s.flags.append(KEPT_OUT_FLAG + ", ".join(items))
    return accounts


def identified_adduct_forms(species: list[Species], accounts: dict | None = None) -> list[dict]:
    """Every adduct form the run identified, listed with its parent: the fitted columns of each
    listed species, its folded forms and the species marked as its forms
    (:class:`~lcmsdeconv.core.model.AdductFormRecord` as dicts, parents in the order of
    ``species``), each with ``parent_mass``, ``share_of_parent`` (its amount over the parent's
    all-forms amount), ``percent_merged`` (its amount over the listed species' merged amounts, x
    100: the points it adds to its parent's merged percent; 0 for a form the guards keep out) and
    ``kept_out`` (empty, "contested: ..." or "ambiguous: ...")."""
    accounts = form_accounts(species) if accounts is None else accounts
    total_merged = sum(a.merged for a in accounts.values())
    rows = []
    for s in species:
        acc = accounts.get(id(s))
        if acc is None:
            continue
        for r in acc.records:
            d = r.to_dict()
            kept = ("contested: " + r.contested if r.contested
                    else "ambiguous: " + r.ambiguous if r.ambiguous else "")
            d.update(parent_mass=s.mass, share_of_parent=(r.amount / acc.all_forms
                                                           if acc.all_forms > 0 else 0.0),
                     percent_merged=(0.0 if kept or not total_merged > 0
                                     else 100.0 * r.amount / total_merged),
                     kept_out=kept)
            rows.append(d)
    return rows


def impurity_table(species: list[Species], main: Species | None = None,
                   floor_pct: float = 0.01, merged: bool = False,
                   accounts: dict | None = None) -> list[dict]:
    """Rows of impurity mass, delta, annotation and percentage of the deconvolved signal.

    A species' amount ("area", and the percentage) is its base form, without adducts, and its
    total over every adduct form resolved is given beside it ("area_all_forms"). Which adduct
    forms are resolved depends on the region: each region's decoder fits the adducts it sees
    next to its strongest species, and fitting every adduct everywhere makes near-coincident
    forms of co-eluting species trade signal (PO + K lies 0.09 Da from FLP + Na). All-forms
    totals are therefore not comparable between species of different regions; base forms are
    measured for every species alike. Where the adduct load differs between species - under
    ion pairing with acetate it falls at the main species' own apex - base-form shares
    understate an impurity by the ratio of the two species' adduct loads (up to 1.7 on the
    IP-HILIC NC run, docs/benchmarks.md).

    A species marked as a co-eluting species' adduct form (:func:`mark_adduct_forms`) is no
    impurity: it has no row and no share of the base-form signal, and its amount (all its forms)
    counts in its parent's "area_all_forms" and adduct shares ("adducts").

    Both readings are written: "percent_base" (the base form's share of the listed species' base
    forms, 0.1.2's "percent") and "percent_merged" (the share of "area_merged", the all-forms
    amount less the forms the guards keep out, :func:`merged_amount_guards`); "percent" is the
    primary one, the merged where ``merged``. The rows kept (``floor_pct``, applied to the base
    percent) and the main species (the largest base form) do not depend on the choice.
    Where the run split species from adduct forms by their elution profile, every row carries
    ``isobaric_with`` (the form a species was split from, :meth:`Species.isobaric_with_dict`;
    None for the others).
    """
    if not species:
        return []
    accounts = form_accounts(species) if accounts is None else accounts
    listed = listed_species(species)
    split = any(s.isobaric_with is not None for s in listed)
    if main is None:
        main = max(listed, key=lambda s: s.base_intensity)
    total = sum(s.base_intensity for s in listed)
    total_merged = sum(accounts[id(s)].merged for s in listed if id(s) in accounts)
    rows = []
    for s in sorted(listed, key=lambda x: -x.base_intensity):
        pct = 100.0 * s.base_intensity / total if total > 0 else 0.0
        if pct < floor_pct and s is not main:
            continue
        acc = accounts[id(s)]
        ms, mm, mt = like_masses(s, main)
        pct_merged = 100.0 * acc.merged / total_merged if total_merged > 0 else 0.0
        rows.append({
            "id": s.id,
            "name": s.name or ("main" if s is main else ""),
            "mass": s.mass,
            "delta_vs_main": ms - mm,
            "rt": s.rt_apex,
            "area": s.base_intensity,
            "area_all_forms": acc.all_forms,
            "percent": pct_merged if merged else pct,
            "annotation": "; ".join(s.annotations),
            "adducts": acc.fractions,
            # the states confirmed as the species' own envelopes (Species.listed_charges)
            "charges": charge_text(s.listed_charges()),
            "mass_spread_ppm": s.mass_spread_ppm,
            "flags": list(s.flags),
            # added in 0.1.3, after the 0.1.2 keys so that species.csv's columns keep their places
            "mass_type": s.mass_type,
            "mass_average": _average(s),
            "mass_mono": s.mass_mono,
            "mass_mono_reason": s.mass_mono_reason,
            "delta_type": mt,
            "area_merged": acc.merged,
            "percent_base": pct,
            "percent_merged": pct_merged,
            "n_adduct_forms": acc.n_forms,
            "n_forms_kept_out": len(acc.kept_out),
            # the states the fit gave an amount that are not the species' own envelopes, and
            # their share of the fitted amount
            "charges_unconfirmed": charge_text(s.unconfirmed_charges()),
            "unconfirmed_charge_share": s.unconfirmed_charge_share(),
            # how the listed states were decided (the isotope-peak test, where it was run)
            "charge_check": check_text(s.charge_check),
        })
        if split:  # only where the run split a species from an adduct form
            rows[-1]["isobaric_with"] = s.isobaric_with_dict()
    return rows


def ambiguous_states(method, mass: float = 8000.0) -> list[dict]:
    """The adduct states of ``method`` that a modification of one of its classes (its
    ``compound_class`` and ``class_candidates``) matches as read or one isotope off
    (:func:`lcmsdeconv.features.identify.ambiguity`), for a species of ``mass``: the states of its
    adduct library as fitted columns (the delta tolerance) and its identify-only states as forms
    read apart (the run-level fold's tolerance at the instrument's resolving power). Each entry:
    ``{"class", "state", "as", "modification", "k"}``, ``as`` "fitted" or "read apart". A
    fitted column at such a state is left out of its species' merged amount; a form identified
    at one is listed but left out too, and a species matching one only one isotope off is not
    identified (docs/usage.md lists them per bundled method)."""
    from ..chem.additives import resolve
    from ..chem.adducts import AdductLibrary
    from .identify import ambiguity

    a = method.deconvolution.adducts
    used = resolve(a)  # with the method's additives
    classes = [c for c in dict.fromkeys([method.deconvolution.compound_class,
                                         *method.deconvolution.class_candidates])
               if c and c != "auto"]
    polarity = {"negative": -1, "positive": 1}.get(method.acquisition.polarity, 0)
    lib = AdductLibrary.from_mode(a.mode, polarity, include=used.include, exclude=used.exclude,
                                  max_per_type=a.max_per_type, max_total=a.max_total)
    names = lib.names()
    fitted_tol = delta_tolerance(mass, "average")
    apart_tol = max(0.6, mass * 2.5 / max(float(method.instrument.resolving_power(1000.0)), 1.0))
    out = []
    for cls in classes:
        for st in lib.states():
            if not st.counts:
                continue
            hit = ambiguity(st.avg_mass, cls, fitted_tol)
            if hit is not None:
                out.append({"class": cls, "state": st.label, "as": "fitted",
                            "modification": hit[0].name, "k": hit[1]})
        for label in used.identify_only:
            st = AdductState.from_label(label, names)
            hit = ambiguity(st.avg_mass, cls, apart_tol)
            if hit is not None:
                out.append({"class": cls, "state": st.label, "as": "read apart",
                            "modification": hit[0].name, "k": hit[1]})
    return out
