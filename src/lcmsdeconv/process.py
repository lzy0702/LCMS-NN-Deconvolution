"""End-to-end processing of an LC-MS run: deconvolve, link, integrate, quantify."""

from __future__ import annotations

import copy
import dataclasses
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .chem.additives import resolve as resolve_additives
from .chem.adducts import AdductLibrary
from .chrom.integrate import integrate_chromatogram, integration_warnings
from .chrom.tic import (
    WARN_SHARE,
    TicRun,
    all_ions_key,
    excluded_traces,
    method_entries,
    method_windows,
    range_trace,
    removed_warning,
)
from .chrom.tic import record as tic_exclude_record
from .core.method import (
    MASS_TYPES,
    Method,
    analysis_window,
    rt_window_setting,
    rt_window_text,
    window_bounds,
)
from .core.model import Chromatogram, PeakTable, Run, Species
from .core.polarity import PolarityError, select_polarities  # noqa: F401  (PolarityError: public)
from .deconv.pipeline import DeconvParams, deconvolve_spectrum
from .features.annotate import annotate_species, identified_adduct_forms, impurity_table
from .features.coverage import attach_species, run_coverage
from .features.link import (
    _is_flat,
    fold_adduct_forms,
    link_species,
    merge_adjacent_species,
    merge_boundary_pieces,
    merge_species_across_polarity,
    set_aside_later_elutions,
)
from .features.quantify import TemplateBank
from .features.regions import MASS_TRACE_ONLY_FLAG, Region, find_regions, source_noise
from .io.lockmass import lock_mass_corrected
from .nn.grid import LogMzGrid
from .nn.infer import ChargePredictor  # noqa: F401  (public re-export)
from .quant.purity import (
    HUMP_WITH_SPECIES,
    Calibration,
    area_percent_purity,
    fit_calibration,
    hump_species_warning,
    ms_purity,
    potency,
    scope_readings,
    uv_ms_delay,
    uv_scope,
)
from .quant.saturation import SaturationReport, analyze_saturation
from .review import review_status


@dataclass
class ProcessResult:
    run_name: str
    method: Method
    species: list[Species] = field(default_factory=list)
    regions: list[Region] = field(default_factory=list)
    peak_tables: dict[str, PeakTable] = field(default_factory=dict)
    chromatograms: dict[str, Chromatogram] = field(default_factory=dict)
    impurities: list[dict] = field(default_factory=list)
    purity: dict[str, Any] = field(default_factory=dict)
    potency: dict[str, Any] = field(default_factory=dict)
    saturation: SaturationReport | None = None
    warnings: list[str] = field(default_factory=list)
    timings: dict[str, float] = field(default_factory=dict)
    #: the analysis window as the method sets it ([start, end] minutes, None for an open end),
    #: None when the whole run was analysed
    rt_window: list[float | None] | None = None
    #: what became of the blank run's UV trace (:func:`lcmsdeconv.chrom.blank.subtract_blank`):
    #: subtracted or not and why; None where no blank was supplied, and then left out of the
    #: summary
    uv_blank: dict | None = None
    #: the UV-to-MS delay used and where it came from (:func:`uv_delay_setting`); not written
    #: (the purity's scope records it)
    uv_delay: dict | None = field(default=None, repr=False)
    #: the ion traces the UV purity's scope reads the ion excess on (the TIC of the method's m/z
    #: range, per polarity, whole run); not written
    ion_traces: list = field(default_factory=list, repr=False)
    #: the UV purity's scope per UV peak (:func:`lcmsdeconv.quant.purity.uv_scope`) where the
    #: method sets one; not written (its rows and ``purity.scope`` are)
    uv_scope: dict | None = field(default=None, repr=False)
    #: the UV trace's integration warnings (:func:`lcmsdeconv.chrom.integrate.integration_warnings`)
    #: by trace name, as ``warnings`` holds them: :func:`reintegrate` replaces them with those of
    #: the trace's new table; not written
    integration_warnings: dict = field(default_factory=dict, repr=False)
    #: the lock-mass correction applied (:func:`lcmsdeconv.io.lockmass.lock_mass_corrected`)
    lock_mass: dict | None = None
    #: how many name-alias pairs the run and the method were aliased with
    #: (:mod:`lcmsdeconv.aliases`); recorded in the summary when there were any, never their text
    alias_pairs: int = 0
    #: where each species was read from (:class:`lcmsdeconv.provenance.Provenance`): only with
    #: ``process_run(..., provenance=True)``, else None
    provenance: Any = None
    #: the run's counts of the isotope-peak test of charge states
    #: (:func:`lcmsdeconv.features.charge_check.check_charge_states`); None where it was not run,
    #: and then left out of the summary
    charge_check: dict | None = None
    #: the species flagged because no second charge state of theirs is confirmed
    #: (:func:`lcmsdeconv.features.charge_check.flag_no_second_charge_state`): their number, their
    #: share of the signal and the mass below which none is flagged; None where the flag is off
    no_second_charge_state: dict | None = None
    #: the run's scans without a polarity tag, how they lie among the tagged ones and the polarity
    #: stated for them, where (:func:`lcmsdeconv.core.polarity.select_polarities`); None where
    #: every scan is tagged, and then left out of the summary
    polarity: dict | None = None
    #: the lcmsdeconv version and the effective values of the settings 0.1.3 added
    #: (:func:`software_block`); the method's own where empty
    software: dict = field(default_factory=dict)
    #: every adduct form the run identified, with its parent
    #: (:func:`lcmsdeconv.features.annotate.identified_adduct_forms`)
    adduct_forms: list[dict] = field(default_factory=list)
    #: whether the primary amounts count the adduct forms into their parents
    #: (``quant.merge_adduct_forms``), and what set it: "method", "option" (the command line's
    #: --merge-adduct-forms / --no-merge-adduct-forms, process_run's argument) or "desktop
    #: application" (:func:`set_primary_basis`)
    adduct_forms_merged: bool = False
    adduct_forms_merge_from: str = "method"
    #: the method's identify-only states the run used (those whose adducts' requirements some
    #: region evidenced), as their labels
    identify_only_active: list[str] = field(default_factory=list)
    #: each listed species' amounts by form (:func:`lcmsdeconv.features.annotate.form_accounts`,
    #: guards applied), by ``id()`` of the species; not written
    form_accounts: Any = field(default=None, repr=False)
    #: the profile tests of :func:`lcmsdeconv.features.isobaric.split_isobaric_forms` with what
    #: became of each (its log, with the species themselves); not written
    isobaric_log: list = field(default_factory=list, repr=False)
    #: results.json's ``adduct_profile_checks`` (every test whose outcome is not "below", and the
    #: ladder steps: :func:`lcmsdeconv.features.isobaric.checks`) and ``noise`` (the run's gain
    #: and scan correlation the tests read), where the split ran
    adduct_profile_checks: list | None = None
    noise: dict | None = None
    #: whether species isobaric with an adduct form were split from it
    #: (``linking.split_isobaric_forms``), what set it ("method", "option": --no-isobaric-split,
    #: process_run's argument), and how the split species are shown (``view``: "split", or "as
    #: forms" where :func:`set_split_view` shows them as part of their parent's form); None where
    #: the method does not turn it on and nothing else set it
    isobaric_split: dict | None = None
    #: the adduct types the run evidenced, by polarity ("+", "-"), which every region may then
    #: fit (``deconvolution.adducts.evidence_from_run``; any region's, or with ``evidence_scope``
    #: "main" the main region's); None where that is off
    adduct_evidence_run: dict | None = None
    #: signal at a species' mass plus an adduct state of the types the run evidences that elutes
    #: with it and that no reported species or form accounts for
    #: (:func:`lcmsdeconv.features.adduct_check.unattributed_adduct_signal`); None where
    #: ``deconvolution.adducts.unattributed_check`` is off
    unattributed_adduct_signal: list | None = None
    #: lower masses that elute with a species at least insource_min_ratio times stronger:
    #: candidate in-source fragments (:func:`lcmsdeconv.features.insource.insource_candidates`),
    #: marked only; None where ``linking.insource_candidates`` is off
    insource_candidates: dict | None = None
    #: the fitted adduct columns whose reading did not follow their species' elution, taken out
    #: (``linking.trim_untracked_forms``,
    #: :func:`lcmsdeconv.features.isobaric.trim_untracked_forms`): columns tested, columns
    #: trimmed and one record each; None where that is off
    form_trim: dict | None = None
    #: how much of each region's spectrum the reported species explain, and the strongest
    #: signals the fit left (``deconvolution.coverage``,
    #: :func:`lcmsdeconv.features.coverage.run_coverage`): the run's signal-weighted shares, the
    #: region that left the most, and one record per region with its unexplained signals; None
    #: where the setting is off or no region carried signal, and then left out of the summary
    spectrum_coverage: dict | None = None
    #: the signal decoy estimate of the species list's false discoveries, where the method asks
    #: for it (``deconvolution.decoy_fdr``; :func:`lcmsdeconv.features.fdr.decoy_record`): the
    #: run's estimate, each species' q-value and the strongest decoys. Experimental
    decoy_fdr: dict | None = None
    #: the run's MS2 and higher scans with the species each was taken from (``ms2.read``,
    #: :func:`lcmsdeconv.features.ms2.record`): how many scans of each level and activation the
    #: file holds, how many were linked, the linked scans by species and the strongest unlinked
    #: ones; None where the file holds none or the setting is off, and then left out of the
    #: summary. The fragments themselves are not deconvolved or annotated
    ms2: dict | None = None
    #: candidate formulas, the elements each isotope pattern points to and the co-eluting dimers
    #: of the small-molecule species (``small_molecule.formula_search``,
    #: :func:`lcmsdeconv.features.small_molecule.record`); None where the run holds no
    #: small-molecule species or the setting is off. Hints only: no amount changes
    small_molecule: dict | None = None
    #: the oligomer series of a polymer among the species (``polymer``,
    #: :func:`lcmsdeconv.features.polymer.analyze`): each series' unit, end group, chain-length
    #: distribution and average masses, and the Kendrick mass defect plot's points; None where
    #: no polymer was named and the scan found none, and then left out of the summary
    polymer: dict | None = None
    #: the species whose isotope pattern shows a co-eluting form one dalton heavier (a deamidated
    #: form, a C-terminal acid beside its amide, a deaminated cytidine), with that form's share of
    #: the species as the pattern reads (:func:`lcmsdeconv.deconv.mono.plus1_rows`); None where
    #: there is none, and then left out of the summary. The species keeps the whole area
    isotope_blends: list | None = None
    #: the ions left out of the total ion current (``regions.tic_exclude``,
    #: :func:`lcmsdeconv.chrom.tic.record`): the entries used and, per polarity, the windows
    #: applied and the share of the run's ion current they left out; None where the method lists
    #: none, and then left out of the summary
    tic_exclude: dict | None = None

    def species_eic(self, species: Species) -> Chromatogram:
        return Chromatogram(species.time, species.intensity,
                            f"m {species.mass:.2f}", "deic", "counts")

    def summary(self) -> dict:
        head = {"run": self.run_name, "method": self.method.name,
                "software": self.software or software_block(
                    self.method, merge_adduct_forms=bool(self.adduct_forms_merged))}
        if self.alias_pairs:
            head["alias_pairs"] = self.alias_pairs
        return head | {
            "n_species": len(self.species),
            "n_regions": len(self.regions),
            "rt_window": self.rt_window,
            "lock_mass": self.lock_mass,
        } | ({"polarity": self.polarity} if self.polarity is not None else {}) | (
            {"tic_exclude": self.tic_exclude} if self.tic_exclude is not None else {}) | {
            "species": [s.to_dict() for s in self.species],
            "impurities": self.impurities,
            "adduct_forms": self.adduct_forms_block(),
        } | ({"adduct_profile_checks": self.adduct_profile_checks}
             if self.adduct_profile_checks is not None else {}) | (
            {"noise": self.noise} if self.adduct_profile_checks is not None else {}) | (
            {"isobaric_split": self.isobaric_split} if self.isobaric_split is not None
            else {}) | ({"uv_blank": self.uv_blank} if self.uv_blank is not None else {}) | (
            {"charge_check": self.charge_check} if self.charge_check is not None else {}) | (
            {"no_second_charge_state": self.no_second_charge_state}
            if self.no_second_charge_state is not None else {}) | (
            {"adduct_evidence_run": self.adduct_evidence_run}
            if self.adduct_evidence_run is not None else {}) | (
            {"form_trim": self.form_trim} if self.form_trim is not None else {}) | (
            {"unattributed_adduct_signal": self.unattributed_adduct_signal}
            if self.unattributed_adduct_signal is not None else {}) | (
            {"insource_candidates": self.insource_candidates}
            if self.insource_candidates is not None else {}) | (
            {"spectrum_coverage": self.spectrum_coverage}
            if self.spectrum_coverage is not None else {}) | (
            {"decoy_fdr": self.decoy_fdr} if self.decoy_fdr is not None else {}) | (
            {"ms2": self.ms2} if self.ms2 is not None else {}) | (
            {"small_molecule": self.small_molecule}
            if self.small_molecule is not None else {}) | (
            {"polymer": self.polymer} if self.polymer is not None else {}) | (
            {"isotope_blends": self.isotope_blends} if self.isotope_blends else {}) | {
            # the stages after processing (a figure-reading model, then an analyst): not yet made
            "review": review_status(),
            "purity": self.purity,
            "potency": self.potency,
            "saturation": self.saturation.to_dict() if self.saturation else None,
            "peak_tables": {k: [p.to_dict() for p in v.peaks] for k, v in self.peak_tables.items()},
            "warnings": self.warnings,
            "timings": self.timings,
        }

    def adduct_forms_block(self) -> dict:
        """results.json's ``adduct_forms``: the merge choice and what set it, the primary amount
        basis, the identify-only states the run used and every adduct form it identified."""
        from .quant.purity import BASIS_BASE, BASIS_MERGED

        return {"merged": bool(self.adduct_forms_merged), "set_by": self.adduct_forms_merge_from,
                "basis": BASIS_MERGED if self.adduct_forms_merged else BASIS_BASE,
                "identify_only_active": list(self.identify_only_active),
                "n_forms": len(self.adduct_forms),
                "forms": self.adduct_forms}


#: the start of the run warning that adduct forms are listed, not merged
MERGE_HINT = "adduct forms identified and listed beside their parents, not merged into them: "


def merge_hint(forms: list[dict]) -> str | None:
    """The run warning where identified adduct forms are listed beside their parents, not merged
    into them: how many and how to merge them; None where the run identified none."""
    if not forms:
        return None
    n = {how: sum(1 for f in forms if f.get("how") == how)
         for how in ("fitted", "folded", "marked")}
    parts = [f"{n['fitted']} fitted with their species"] if n["fitted"] else []
    if n["folded"]:
        parts.append(f"{n['folded']} reported apart and counted with them")
    if n["marked"]:
        parts.append(f"{n['marked']} listed apart")
    total = len(forms)
    return (f"{total} {MERGE_HINT}{', '.join(parts)}. The primary % of each species is its "
            "base form's; to count the forms into their parents (the all-forms %), set "
            "quant.merge_adduct_forms: true in the method, pass --merge-adduct-forms, or tick "
            "'Merge adduct forms into their parents' in the desktop application. Both percents "
            "are always written (percent_base, percent_merged; adduct_forms.csv lists the forms)")


def set_primary_basis(result: ProcessResult, merged: bool, set_by: str | None = None) -> None:
    """Make the merged (all forms) or the base-form amounts ``result``'s primary ones without
    reprocessing: each impurity row's ``percent`` and the MS purity's ``main_percent`` take the
    reading chosen, ``result.adduct_forms_merged`` records it (and ``set_by`` what set it), as
    does the ``software`` block's effective ``merge_adduct_forms``, and the run warning that forms
    are listed unmerged is there only where they are."""
    from .quant.purity import BASIS_BASE, BASIS_MERGED

    result.adduct_forms_merged = bool(merged)
    if set_by is not None:
        result.adduct_forms_merge_from = set_by
    settings = (result.software or {}).get("settings")
    if isinstance(settings, dict):  # results.json's effective setting follows the choice
        settings["merge_adduct_forms"] = bool(merged)
    for row in result.impurities:
        if "percent_merged" in row and "percent_base" in row:
            row["percent"] = row["percent_merged"] if merged else row["percent_base"]
    ms = (result.purity or {}).get("ms") or {}
    if "main_percent_merged" in ms:
        ms["main_percent"] = ms["main_percent_merged"] if merged else ms["main_percent_base"]
        ms["basis"] = BASIS_MERGED if merged else BASIS_BASE
    result.warnings[:] = [w for w in result.warnings if MERGE_HINT not in w]
    hint = None if merged else merge_hint(result.adduct_forms)
    if hint:
        result.warnings.append(hint)


def set_split_view(result: ProcessResult, as_forms: bool, set_by: str | None = None) -> None:
    """Show the species split from an adduct form by their elution profile
    (:func:`lcmsdeconv.features.isobaric.split_isobaric_forms`) as part of their parent's form, or
    as species again, without reprocessing (the desktop application's box): each split species
    is made, or is no longer, its parent's form under the label it was split from, and the
    impurity table, the run's list of adduct forms and the MS purity are read again;
    ``result.isobaric_split["view"]`` ("as forms" or "split") records it, and ``set_by`` what
    set it. The split itself, its checks and the species' traces are not changed."""
    from .features.annotate import identified_adduct_forms, merged_amount_guards

    block = result.isobaric_split
    split = [s for s in result.species if s.isobaric_with is not None]
    if block is None or not split:
        return
    for s in split:
        if as_forms:
            if not s.isobaric_record.get("view_saved"):
                s.isobaric_record["view_saved"] = (s.adduct_form_of, s.adduct_form)
            s.adduct_form_of, s.adduct_form = s.isobaric_with
        elif s.isobaric_record.get("view_saved"):
            s.adduct_form_of, s.adduct_form = s.isobaric_record.pop("view_saved")
    block["view"] = "as forms" if as_forms else "split"
    if set_by is not None:
        block["view_set_by"] = set_by
    accounts = merged_amount_guards(result.species)
    result.form_accounts = accounts
    floor = result.method.quant.impurity_floor_pct
    for s in result.species:
        s.annotations = []
        s.name = ""
    annotate_species(result.species)
    result.impurities = impurity_table(result.species, floor_pct=floor,
                                       merged=result.adduct_forms_merged, accounts=accounts)
    result.adduct_forms = identified_adduct_forms(result.species, accounts)
    if (result.purity or {}).get("ms") is not None and result.species:
        result.purity["ms"] = ms_purity(result.species, merged=result.adduct_forms_merged,
                                        accounts=accounts)


def merge_setting(value) -> bool:
    """``quant.merge_adduct_forms`` checked: true or false."""
    if not isinstance(value, bool):
        raise ValueError(f"quant.merge_adduct_forms must be true or false, not {value!r}")
    return value


def identify_only_states(method: Method, evidenced: dict, polarities) -> dict[int, list]:
    """The method's identify-only states (``deconvolution.adducts.identify_only``) a run uses, by
    polarity: those every adduct of which applies to the polarity and is evidenced (a cation, or
    an adduct of the method's library some region of the run fitted) or, not one the regions fit,
    has its requirements (``Adduct.requires``) evidenced. Labels are written in the library's
    order ("+TPAO+177.16")."""
    from .chem.adducts import ADDUCTS, AdductState

    d = method.deconvolution.adducts
    used = resolve_additives(d)  # with the method's additives: theirs, and their impurity profiles
    labels = list(used.identify_only)
    out: dict[int, list] = {}
    for pol in polarities:
        names = AdductLibrary.from_mode(d.mode, pol, include=used.include,
                                        exclude=used.exclude).names()
        have = evidenced.get(pol, set())
        states: list = []
        for label in labels:
            st = AdductState.from_label(label, names)
            ok = bool(st.counts)
            for n, _k in st.counts:
                a = ADDUCTS.get(n)
                if a is None or (a.polarity and a.polarity != pol):
                    ok = False
                elif n in names:
                    ok = ok and (a.category == "cation" or n in have)
                else:
                    ok = ok and all(r in have for r in a.requires)
            if ok and st not in states:
                states.append(st)
        out[pol] = states
    return out


def _isotope_mode(method: Method) -> bool:
    """Whether the charge estimator reads charges from resolved isotope spacing.

    ``deconvolution.isotope_charges`` decides; unset, it is on for Orbitrap and FT-ICR
    instruments.
    """
    iso = getattr(method.deconvolution, "isotope_charges", None)
    if iso is None:
        inst = method.instrument
        iso = inst is not None and inst.kind in ("orbitrap", "fticr")
    return bool(iso)


#: the flag of a species the method asked a monoisotopic mass of and that has none
MONO_FLAG = "monoisotopic mass not read, average mass reported: "
#: the run warning of a method whose deconvolution.mass_type says auto
AUTO_WARNING = ("deconvolution.mass_type auto is read as average (as before 0.1.3); set mono "
                "for monoisotopic primary masses")


def mass_type_setting(value, warnings: list | None = None) -> str:
    """The method's ``deconvolution.mass_type`` as processing reads it: average, mono or auto
    (:data:`lcmsdeconv.core.method.MASS_TYPES`); any other value is read as average, with a
    warning: a method file written before 0.1.3 loads whatever it says, as 0.1.2 did (nothing
    read the setting then), while one written by 0.1.3 is refused where it is loaded
    (:func:`lcmsdeconv.core.method.mass_type_check`)."""
    v = str(value if value is not None else "average")
    if v in MASS_TYPES:
        return v
    if warnings is not None:
        warnings.append(f"deconvolution.mass_type {v!r} is not average, mono or auto; the "
                        "average mass is reported")
    return "average"


#: a species of less than this share of the run's strongest counts that much less in the run's
#: peak width (:func:`run_peak_width`)
RUN_WIDTH_FULL_SHARE = 0.01


def run_peak_width(species) -> float | None:
    """The run's isotope peak width over the method's instrument model's: the median of its
    species' readings' widths (:func:`lcmsdeconv.deconv.mono.peak_width_ratio`), each species
    once: a saturated main species' clipped peaks read wide (a Gaussian clipped at a quarter of
    its apex reads 1.7 times as wide), and one species must not decide for the run. A species of
    less than :data:`RUN_WIDTH_FULL_SHARE` of the strongest one's amount counts in proportion
    to its amount: a trace species read on another's isotope peaks (a 1+ reading among a 3+
    ion's peaks reads three model widths) must not decide either, as it would in a run of two
    species. None where none was measured (centroided data)."""
    rows = [(float(s.mono["width"]), max(_amount(s), 0.0)) for s in species
            if s.mono and s.mono.get("width") is not None]
    if not rows:
        return None
    top = max(a for _w, a in rows)
    if not top > 0:
        return float(np.median([w for w, _a in rows]))
    rows.sort()
    weights = np.array([min(1.0, a / (RUN_WIDTH_FULL_SHARE * top)) for _w, a in rows])
    cum = np.cumsum(weights)
    half = 0.5 * float(cum[-1])
    # the weighted median: the mean of the two middle widths where the halves meet exactly, as
    # the plain median of an even count of equal weights
    i = int(np.searchsorted(cum, half - 1e-12 * cum[-1]))
    if abs(float(cum[i]) - half) <= 1e-9 * float(cum[-1]) and i + 1 < len(rows):
        return 0.5 * (rows[i][0] + rows[i + 1][0])
    return float(rows[i][0])


def _amount(s) -> float:
    """A species' amount: the sum of its charge states' intensities."""
    return float(sum(float(v) for v in (getattr(s, "charges", None) or {}).values()))


def apply_mass_type(species, mass_type: str, warnings: list | None = None,
                    run_width: float | None = None, context=None) -> float | None:
    """Set each species' two masses and its primary one: ``mass_average`` (its mass as read),
    ``mass_mono`` (the monoisotopic mass its pieces' readings name,
    :func:`lcmsdeconv.deconv.mono.combine`, where it is consistent with the average mass,
    :func:`lcmsdeconv.deconv.mono.consistent`; else None, with ``mass_mono_reason``) and
    ``mass``: under ``average`` and ``auto`` the average mass (``auto`` as before 0.1.3, with a
    run warning), under ``mono`` the monoisotopic mass where there is one and the average mass
    elsewhere, flagged with the reason. Where the run's isotope peaks are wider than the
    instrument model allows (``run_width``, default :func:`run_peak_width` of ``species``; pass
    the run's for species made after its own were read), the method overstates the resolving
    power and no reading stands; and a reading on the isotope pattern of a co-eluting species of
    ``context`` (default ``species``) is withheld with its partner's
    (:func:`lcmsdeconv.deconv.mono.isotope_families`). Calling it again gives the same result.
    Returns the run's width."""
    from .deconv.mono import (
        PIECES_FLAG,
        RULE,
        combine,
        consistent,
        isotope_families,
        reason_text,
    )

    mass_type = mass_type_setting(mass_type, warnings)
    if mass_type == "auto" and warnings is not None and AUTO_WARNING not in warnings:
        warnings.append(AUTO_WARNING)
    pieces_flag = PIECES_FLAG.split("{")[0]
    for s in species:
        s.flags = [f for f in s.flags
                   if not (f.startswith(MONO_FLAG) or f.startswith(pieces_flag))]
        if s.mono_readings:
            s.mono = combine(s.mono_readings)
        if s.mass_type != "mono" or s.mass_average is None:  # mass is the average mass
            s.mass_average = float(s.mass)
        r = s.mono or {}
        mono = float(r["mass"]) if r.get("decision") == "mono" and r.get("mass") is not None else None
        if mono is not None and not consistent(s.mass_average, mono, s.compound_class):
            s.mono, mono = dict(r, decision="inconsistent", mass_read=mono, mass=None), None
        s.mass_mono = mono
    if run_width is None:
        run_width = run_peak_width(species)
    if run_width is not None and run_width > RULE["max_width"]:
        for s in species:
            if s.mass_mono is not None:
                s.mono = dict(s.mono or {}, decision="resolution", mass_read=s.mass_mono, mass=None)
                s.mass_mono = None
    # a molecule whose isotopes the class does not describe can be reported as several species,
    # its isotopologues', each reading its own lowest peak: none of them says which is the
    # monoisotopic one
    families = isotope_families(species, context)
    for s in species:
        if id(s) in families:
            s.mono = dict(s.mono or {}, decision="isotope_family", mass_read=s.mass_mono,
                          mass=None, family=families[id(s)])
            s.mass_mono = None
    for s in species:
        r = s.mono or {}
        s.mass_mono_reason = (None if s.mass_mono is not None
                              else reason_text(r.get("decision") or "not_read"))
        if mass_type == "mono" and s.mass_mono is not None:
            s.mass, s.mass_type = s.mass_mono, "mono"
            # the pieces' spread is a caveat on the monoisotopic mass: a flag where that mass is
            # the primary one; under average the provenance's reading keeps it
            if r.get("flag"):
                s.flags.append(r["flag"])
        else:
            if s.mass_type == "mono":  # made primary by an earlier call
                s.mass, s.mass_type = s.mass_average, "average"
            if mass_type == "mono":
                s.flags.append(MONO_FLAG + s.mass_mono_reason)
    return run_width


def form_masses(species, mass_type: str, run_width: float | None) -> None:
    """The masses of the adduct forms folded into ``species`` (their records): the average mass
    as read, the monoisotopic mass where the form's own readings name one consistent with it (not
    where the run's isotope peaks are too wide, as for the species,
    :func:`apply_mass_type`), and the primary one ``mass_type`` names."""
    from .deconv.mono import RULE, combine, consistent

    mass_type = mass_type_setting(mass_type)
    wide = run_width is not None and run_width > RULE["max_width"]
    for s in species:
        for r in s.folded_forms:
            if r.mass_average is None:
                r.mass_average = r.mass
            reading = combine(r.mono_readings) if r.mono_readings else None
            mono = (float(reading["mass"]) if reading and reading.get("decision") == "mono"
                    and reading.get("mass") is not None else None)
            if mono is not None and (wide or not consistent(r.mass_average, mono,
                                                             s.compound_class)):
                mono = None
            r.mass_mono = mono
            if mass_type == "mono" and mono is not None:
                r.mass, r.mass_type = mono, "mono"
            else:
                r.mass, r.mass_type = r.mass_average, "average"


def run_width_warning(run_width: float | None, instrument) -> str | None:
    """The run warning where the run's isotope peaks are wider than the method's instrument model
    allows (:func:`run_peak_width`): no monoisotopic mass is then reported."""
    from .deconv.mono import RULE

    if run_width is None or not run_width > RULE["max_width"]:
        return None
    return (f"the run's isotope peaks are {run_width:.1f} times as wide as the method's "
            f"instrument model says (resolution {instrument.resolution:g} at m/z "
            f"{instrument.mz_ref:g}): no monoisotopic mass is reported; check "
            "instrument.resolution")


def software_block(method: Method, assume_polarity: str | None = None,
                   merge_adduct_forms: bool | None = None,
                   split_isobaric_forms: bool | None = None) -> dict:
    """results.json's ``software``: the lcmsdeconv version that processed the run, the version
    that wrote the method file (None for a file written before 0.1.3 or a method made in code),
    and the effective values of the settings 0.1.3 added (``assume_polarity``: the statement
    used, the option's or else the method's; ``merge_adduct_forms`` and
    ``split_isobaric_forms`` likewise), and ``window_trace`` where the method sets an analysis
    window (without one it acts on nothing, and the block is as it was before the setting)."""
    from . import __version__

    d = method.deconvolution
    statement = (assume_polarity if assume_polarity is not None
                 else getattr(method.acquisition, "assume_polarity", None))
    mass_type = mass_type_setting(getattr(d, "mass_type", "average"))
    merged = (merge_adduct_forms if merge_adduct_forms is not None
              else bool(getattr(method.quant, "merge_adduct_forms", False)))
    split = (split_isobaric_forms if split_isobaric_forms is not None
             else bool(getattr(method.linking, "split_isobaric_forms", False)))
    block = {"lcmsdeconv": __version__, "method_written_by": getattr(method, "written_by", None),
             "settings": {
                # the primary mass used: auto is read as average
                "mass_type": "average" if mass_type == "auto" else mass_type,
                "mono_min_spacing_fwhm": float(getattr(d, "mono_min_spacing_fwhm", 2.0)),
                "assume_polarity": statement,
                "identify_only": list(resolve_additives(d.adducts).identify_only),
                "merge_adduct_forms": bool(merged),
                "identify_read_off": bool(getattr(method.linking, "identify_read_off", False)),
                "mark_evidenced_only": bool(getattr(method.linking, "mark_evidenced_only",
                                                    False)),
                "harmonic_comb_test": bool(getattr(d, "harmonic_comb_test", True)),
                "split_isobaric_forms": bool(split),
                "isobaric_min_percent": float(getattr(method.linking, "isobaric_min_percent",
                                                      0.5)),
                "isobaric_min_form_percent": float(getattr(
                    method.linking, "isobaric_min_form_percent", 10.0)),
                "isobaric_decoder_evidence": bool(getattr(
                    method.linking, "isobaric_decoder_evidence", False)),
                "restrain_network_votes": bool(getattr(d, "restrain_network_votes", False)),
                "shared_evidence_own_columns": bool(getattr(
                    d, "shared_evidence_own_columns", False)),
                "shared_evidence_elution": bool(getattr(d, "shared_evidence_elution", False)),
                "isotope_offset_walk": bool(getattr(d, "isotope_offset_walk", True)),
                "isotope_offset_shared": bool(getattr(d, "isotope_offset_shared", False)),
                "regions_mass_traces": bool(getattr(method.regions, "mass_traces", False)),
                "coelution_subset": bool(getattr(d, "coelution_subset", False)),
                "adduct_ratio_bound": float(getattr(d, "adduct_ratio_bound", 0.0)),
                "adduct_ratio_floor": float(getattr(d, "adduct_ratio_floor", 1.0)),
                "adduct_evidence_from_run": bool(getattr(d.adducts, "evidence_from_run", False)),
                "adduct_evidence_scope": str(getattr(d.adducts, "evidence_scope", "all")),
                "coincident_by_evidence": bool(getattr(d.adducts, "coincident_by_evidence",
                                                       False)),
                "unattributed_check": bool(getattr(d.adducts, "unattributed_check", False)),
                "trim_untracked_forms": bool(getattr(method.linking, "trim_untracked_forms",
                                                     False)),
                "quantify_max_components": int(getattr(d, "quantify_max_components", 20)),
                "targeted_charge_search": bool(getattr(d, "targeted_charge_search", False)),
                "charge_isotope_check": bool(getattr(d, "charge_isotope_check", True)),
                "charge_isotope_ppm": float(getattr(d, "charge_isotope_ppm", 10.0)),
                "second_charge_state_flag": bool(getattr(d, "second_charge_state_flag", True)),
                "second_charge_state_min_mass": float(getattr(d, "second_charge_state_min_mass",
                                                           2000.0)),
                "isotope_neighbour_share": bool(getattr(d, "isotope_neighbour_share", False)),
                "subtract_baseline": bool(getattr(d, "subtract_baseline", False)),
                "uv_purity_scope": uv_purity_scope_setting(method),
            }}
    if analysis_window(method) is not None:
        block["settings"]["window_trace"] = window_trace_setting(method)
    used = resolve_additives(d.adducts)
    if used.additives:
        # the additives the method names and what each gave: the adducts the fit may use, the
        # states only identified, the TIC background ions; and the reagent adducts of the mode
        # they left out (absent where the method names none: the block is as before the setting)
        block["settings"]["additives"] = [dict(a) for a in used.additives]
        block["settings"]["adducts_left_out"] = [n for n in used.exclude
                                                 if n not in (d.adducts.exclude or ())]
    return block


def uv_purity_scope_setting(method: Method) -> str:
    """The UV purity's primary reading as processing reads ``quant.uv_purity_scope``: all,
    sample or ms (another value of a file written before 0.1.3: all)."""
    from .core.method import UV_PURITY_SCOPES, choice_read

    return choice_read(getattr(method.quant, "uv_purity_scope", "all"), UV_PURITY_SCOPES)


def window_trace_setting(method: Method) -> str:
    """The trace a windowed run's regions are found on as processing reads
    ``regions.window_trace``: run or window (another value of a file written before 0.1.3:
    run)."""
    from .core.method import WINDOW_TRACES, choice_read

    return choice_read(getattr(method.regions, "window_trace", "run"), WINDOW_TRACES)


#: the restraints on a charge network's votes that ``deconvolution.restrain_network_votes`` sets
#: (:class:`~lcmsdeconv.deconv.pipeline.DeconvParams`)
NETWORK_VOTE_RULE = {"vote_top2_after_z1": 0.0, "state_min_top1": 1e-9, "vote_iso_veto": True}


def _deconv_params(method: Method) -> DeconvParams:
    d = method.deconvolution
    return DeconvParams(
        compound_class=d.compound_class,
        class_candidates=tuple(d.class_candidates),
        mass_range=(float(d.mass_range[0]), float(d.mass_range[1])),
        charge_range=(int(d.charge_range[0]), int(d.charge_range[1])),
        snr=d.snr_threshold,
        prob_min=float(d.nn_probability_min),
        min_charge_support=d.min_charge_support,
        suppress_multimers=d.suppress_multimers,
        harmonic_comb_test=bool(getattr(d, "harmonic_comb_test", True)),
        min_relative_abundance=d.min_relative_abundance,
        refine_iterations=d.refine_iterations,
        max_components=d.max_components,
        grid_step=d.grid_step,
        adduct_mode=d.adducts.mode,
        adduct_include=resolve_additives(d.adducts).include,
        adduct_exclude=resolve_additives(d.adducts).exclude,
        adduct_max_total=d.adducts.max_total,
        adduct_max_per_type=d.adducts.max_per_type,
        adduct_require_evidence=getattr(d.adducts, "require_evidence", True),
        coincident_by_evidence=bool(getattr(d.adducts, "coincident_by_evidence", False)),
        single_charge_isotopes=bool(getattr(d, "single_charge", False)),
        singly_charged_species=bool(getattr(d, "singly_charged_species", True)),
        isotope_charges=_isotope_mode(method),
        isotope_neighbour_share=bool(getattr(d, "isotope_neighbour_share", False)),
        subtract_baseline=bool(getattr(d, "subtract_baseline", False)),
        coelution_r=float(getattr(d, "coelution_r", 0.5)),
        coelution_subset=bool(getattr(d, "coelution_subset", False)),
        targeted_search=bool(getattr(d, "targeted_charge_search", False)),
        shared_evidence_own_states=2 if getattr(d, "shared_evidence_own_columns", False) else 0,
        shared_evidence_own_elution=(0.5 if getattr(d, "shared_evidence_elution", False)
                                     else 0.0),
        isotope_offset_walk=bool(getattr(d, "isotope_offset_walk", True)),
        isotope_offset_shared=bool(getattr(d, "isotope_offset_shared", False)),
        adduct_ratio_bound=float(getattr(d, "adduct_ratio_bound", 0.0)),
        adduct_ratio_floor=float(getattr(d, "adduct_ratio_floor", 1.0)),
        mono_min_spacing_fwhm=float(getattr(d, "mono_min_spacing_fwhm", 2.0)),
        coverage=bool(getattr(d, "coverage", True)),
        coverage_max_signals=int(getattr(d, "coverage_max_signals", 10)),
        coverage_min_share_pct=float(getattr(d, "coverage_min_share_pct", 0.2)),
    )


def process_run(
    run: Run,
    method: Method | None = None,
    predictor: ChargePredictor | None = None,
    model_path: str | None = None,
    progress=None,
    trace: list | None = None,
    aliases=None,
    provenance: bool = False,
    assume_polarity: str | None = None,
    merge_adduct_forms: bool | None = None,
    split_isobaric_forms: bool | None = None,
    uv_blank=None,
    exclude_masses: tuple = (),
) -> ProcessResult:
    """Process one run end to end.

    ``trace``, when a list is passed, receives one record per deconvolved region holding the
    stage-by-stage candidate snapshots of :func:`deconvolve_spectrum` and the species linked
    from it. :mod:`lcmsdeconv.diagnostics` turns that into a per-species loss attribution.

    ``aliases`` (:class:`lcmsdeconv.aliases.Aliases`), where given with pairs, makes the result
    show NEW for OLD in every name: the run and the method are processed as aliased copies
    (:meth:`~lcmsdeconv.aliases.Aliases.alias_run`, and
    :meth:`~lcmsdeconv.aliases.Aliases.alias_method` with ``run``, so that the method's trace
    references name the same traces as before; ``run`` and ``method`` themselves are left as
    they were), and ``result.alias_pairs`` counts the pairs. A run and method aliased already
    are passed without it (aliasing twice can differ from aliasing once).

    With ``acquisition.lock_mass_mz`` set, the scans' m/z are first corrected against the run's
    lockspray scans (:func:`lcmsdeconv.io.lockmass.lock_mass_corrected`; ``run`` itself is left
    as it was, and a run corrected already is not corrected again). With ``regions.rt_window``
    set, everything is then analysed within that window only: regions, TIC and UV integration,
    saturation, purity and content; ``result.chromatograms`` keep the whole traces for display.
    The regions' relative floors are taken within the window, their noise floor on the whole
    run's trace.

    With ``provenance``, ``result.provenance`` records where each species was read from: its
    regions and scans, the components of the regions' summed spectra its mass and amount come
    from, their charge states' m/z windows and the signal in them, the pieces merged into it and
    its per-scan trace (:mod:`lcmsdeconv.provenance`). It is kept from what the processing makes
    anyway and changes nothing else; without it nothing is kept or computed for it.

    The scans processed are those of the method's polarity (``acquisition.polarity``; auto and
    both: every polarity the run has). The polarity of every MS scan must be tagged in the file
    or stated: scans the file gives no polarity tag take the polarity ``assume_polarity`` states
    (positive, negative, or cycle: each the polarity of its position in the run's
    polarity-switching cycle; default: the method's ``acquisition.assume_polarity``), and
    ``result.polarity`` records them. :class:`lcmsdeconv.core.polarity.PolarityError` is raised,
    before anything is processed, where the run has such scans and nothing states their
    polarity, where the run's tags contradict the statement, where the method's polarity has no
    scans in the run, where the run has no MS scans and no UV trace, and for a polarity setting
    that is not one of its values (:func:`lcmsdeconv.core.polarity.select_polarities`). A run
    with no MS scans but a UV trace has the trace integrated alone, with a warning.

    Every adduct form the run identifies is listed with its parent (``result.adduct_forms``), and
    every species carries its base-form amount and its merged amount (its forms counted in, but
    those the guards keep out). ``merge_adduct_forms`` (default: the method's
    ``quant.merge_adduct_forms``) chooses which is the primary percent; it changes no processing
    step (:func:`set_primary_basis` switches a result afterwards). Where the forms are listed
    unmerged, a run warning says how many and how to merge them.

    Where the method's ``linking.split_isobaric_forms`` is on (``split_isobaric_forms``, where
    given, overrides it for this run: the command line's --no-isobaric-split), every identified
    adduct form is tested against its parent's elution profile, and a species isobaric with it is
    split from it (:func:`lcmsdeconv.features.isobaric.split_isobaric_forms`); the forms are then
    marked again, and ``result.adduct_profile_checks``, ``result.noise`` and
    ``result.isobaric_split`` record the tests, the run's noise and the setting.

    ``uv_blank`` (default: the method's ``acquisition.uv_blank``; False: none, whatever the
    method sets): a blank run, as a file path (mzML, mzMLb, or a CSV/TXT UV trace:
    :func:`lcmsdeconv.io.mzml.read_uv_blank`), a :class:`Run` or a :class:`Chromatogram`,
    aliased with ``aliases`` like the run. Its UV trace (the one named as the run's UV channel,
    else its first) is subtracted from the run's before the UV is integrated where the two
    coincide on the run's baseline segments within the trace's noise
    (:func:`lcmsdeconv.chrom.blank.subtract_blank`); ``result.uv_blank`` records what was
    decided and why, and a run warning says where it was not subtracted. Where the method sets
    ``quant.uv_purity_scope`` sample or ms, the UV purity is read three ways
    (:func:`lcmsdeconv.quant.purity.uv_scope`), with the UV-to-MS delay of
    :func:`uv_delay_setting`.

    The method's ``deconvolution.charge_carrier`` (default H, the proton) is the ion that carries
    each charge throughout (:func:`lcmsdeconv.chem.adducts.use_carrier`); every species records
    the carrier of its polarity (``Species.charge_carrier``).
    """
    from .chem.adducts import CARRIER_IONS, use_carrier

    method = method or Method()
    carrier = getattr(method.deconvolution, "charge_carrier", "H") or "H"
    # a file written before 0.1.3 is loaded unchecked: an unknown carrier is read as H
    unknown = carrier if carrier not in CARRIER_IONS else None
    with use_carrier("H" if unknown else carrier):
        result = _process_run(run, method, predictor, model_path, progress, trace, aliases,
                              provenance, assume_polarity, merge_adduct_forms,
                              split_isobaric_forms, uv_blank, exclude_masses)
    if unknown:
        result.warnings.append(
            f"deconvolution.charge_carrier {unknown!r} is not one of "
            f"{', '.join(CARRIER_IONS)}: read as H (the proton)")
    return result


def _process_run(
    run: Run,
    method: Method,
    predictor: ChargePredictor | None,
    model_path: str | None,
    progress,
    trace: list | None,
    aliases,
    provenance: bool,
    assume_polarity: str | None,
    merge_adduct_forms: bool | None,
    split_isobaric_forms: bool | None,
    uv_blank,
    exclude_masses: tuple,
) -> ProcessResult:
    """:func:`process_run` with the method's charge carrier in use."""
    method = method or Method()
    # the blank as given, before aliasing (a path names the file as it is)
    blank = (None if uv_blank is False else uv_blank if uv_blank is not None
             else getattr(method.acquisition, "uv_blank", None))
    t_start = time.perf_counter()
    if aliases:  # the method with the run as read: its trace references follow the traces
        run, method = aliases.alias_run(run), aliases.alias_method(method, run)
    # the run as given (aliased), which a decoy run reads again (features.fdr)
    run_given = run
    result = ProcessResult(run_name=run.name, method=method,
                           alias_pairs=len(aliases) if aliases else 0)
    # what reading the method file changed (a file written before 0.1.3)
    result.warnings.extend(getattr(method, "load_warnings", None) or ())
    merged = merge_setting(merge_adduct_forms if merge_adduct_forms is not None
                           else getattr(method.quant, "merge_adduct_forms", False))
    result.adduct_forms_merged = merged
    result.adduct_forms_merge_from = "option" if merge_adduct_forms is not None else "method"
    split_on = (bool(split_isobaric_forms) if split_isobaric_forms is not None
                else bool(getattr(method.linking, "split_isobaric_forms", False)))
    result.software = software_block(method, assume_polarity, merged, split_on)
    if split_isobaric_forms is not None or split_on:
        result.isobaric_split = {
            "on": split_on, "set_by": "option" if split_isobaric_forms is not None else "method",
            "min_percent": float(getattr(method.linking, "isobaric_min_percent", 0.5)),
            "min_form_percent": float(getattr(method.linking, "isobaric_min_form_percent",
                                              10.0)),
            "view": "split"}
    # the untagged scans given their stated polarity, and the polarities processed: refused
    # (PolarityError) before anything is processed
    stated = (assume_polarity, "option") if assume_polarity is not None else (
        getattr(method.acquisition, "assume_polarity", None), "method")
    selection = select_polarities(run, method.acquisition.polarity, *stated)
    run, polarities = selection.run, selection.polarities
    result.polarity = selection.record
    result.warnings.extend(selection.warnings)
    run = _lock_mass(run, method, result)
    window = analysis_window(method)
    result.rt_window = None if window is None else rt_window_setting(method.regions.rt_window)
    # what is analysed: the scans and traces within the analysis window
    view = run if window is None else run.windowed(*window)
    if window is not None and not view.spectra:
        span = (f"{min(s.rt for s in run.spectra):.2f}-{max(s.rt for s in run.spectra):.2f} min"
                if run.spectra else "no time")
        result.warnings.append(f"the analysis window ({rt_window_text(result.rt_window)}) "
                               f"holds no MS scans; the run's scans span {span}")
    elif window is not None:  # scans in the window, but none of a polarity processed
        for pol in polarities:
            if not view.frames(pol):
                rts = [s.rt for s in run.frames(pol)]
                name = "positive" if pol > 0 else "negative"
                result.warnings.append(
                    f"the analysis window ({rt_window_text(result.rt_window)}) holds no {name} "
                    f"scans; the run's {name} scans span {min(rts):.2f}-{max(rts):.2f} min")
    instrument = method.instrument
    params = _deconv_params(method)
    if exclude_masses:  # a signal decoy run: no species may take these masses (features.fdr)
        params = dataclasses.replace(params, exclude_masses=tuple(float(m)
                                                                  for m in exclude_masses))

    if predictor is None:
        from .deconv.classical import make_predictor

        predictor = make_predictor(model_path or method.deconvolution.model,
                                   providers=list(method.deconvolution.providers),
                                   z_max=int(method.deconvolution.charge_range[1]),
                                   instrument=instrument if _isotope_mode(method) else None,
                                   isotope_neighbour_share=params.isotope_neighbour_share)
    if getattr(predictor, "iso_channels", False) and getattr(predictor, "instrument", None) is None:
        # a network's isotope-charge input channels need the instrument whether or not the comb
        # reads isotope charges: its kind decides whether they are read (as in training), its
        # resolving power what they read
        predictor.instrument = instrument
    if isinstance(predictor, ChargePredictor):
        # what a network that reads its isotope channels by the method needs to know of it
        predictor.isotope_mode = _isotope_mode(method)
        predictor.isotope_neighbour_share = params.isotope_neighbour_share
    # what read the charges: the comb's version and settings, or the network's file and SHA-256
    from .provenance import describe_estimator

    reader = describe_estimator(predictor)[0]
    # a network's file name stays out of results.json: provenance.json gives it, aliased
    reader.pop("file", None)
    result.software["charge_reader"] = reader
    if (getattr(method.deconvolution, "restrain_network_votes", False)
            and isinstance(predictor, ChargePredictor)):
        # a charge network's votes, restrained (never the comb estimator's: its second choices
        # and its isotope reading are one estimate)
        params = dataclasses.replace(params, **NETWORK_VOTE_RULE)
    recorder = None
    if provenance:
        from .provenance import Recorder

        recorder = Recorder(view, predictor, instrument, params, aliases=aliases,
                            per_scan=bool(method.deconvolution.quantify_frames))

    # the whole traces are kept for display; those within the window are integrated
    uv_in = None
    # an attached UV file, else the method's channel, else the first UV trace (Run.processing_uv)
    uv = run.processing_uv(method.acquisition.uv_channel)
    if uv is not None:
        if blank is not None:
            uv = _subtract_uv_blank(result, method, uv, blank, window, aliases)
        result.chromatograms[uv.name] = uv
        uv_in = uv if window is None else uv.sliced(*window)
    elif blank is not None:
        name = _blank_file_name(blank)
        result.uv_blank = {"subtracted": False, "reason": "the run has no UV trace",
                           "file": aliases.apply(name) if aliases and name else name}
    tics_in: dict[str, Chromatogram] = {}

    all_species: list[Species] = []
    evidenced: dict[int, set[str]] = {}
    run_evidence = bool(getattr(method.deconvolution.adducts, "evidence_from_run", False)
                        and params.adduct_require_evidence)
    if run_evidence:
        result.adduct_evidence_run = {}
    # the boundaries two regions share (polarity, time) and the scan spacing, by polarity
    boundaries: list[tuple[int, float]] = []
    # the decoder candidates the fit took as adduct forms of lighter species, by region: the
    # decoder's evidence for the profile split (linking.isobaric_decoder_evidence)
    walks: list[dict] = []
    # what share of each region's spectrum the fit explained, and the signals it left
    # (:mod:`lcmsdeconv.features.coverage`; deconvolution.coverage)
    coverage_regions: list[dict] = []
    steps: dict[int, float] = {}
    sid = 0
    # the ions the method leaves out of the ion current, by polarity (none: every ion counts)
    tic_entries = method_entries(method)
    tic_windows = {pol: method_windows(method, pol) for pol in polarities}
    window_trace = window_trace_setting(method)
    tic_traces = {}
    for pol in polarities:
        key = f"TIC{'+' if pol > 0 else '-'}"
        exclude = tic_windows[pol]
        if tic_entries:
            # the TIC with the windows left out, and beside it the TIC of every ion
            tic_traces[pol] = excluded_traces(run.frames(pol), exclude, pol)
            result.chromatograms[key] = tic_traces[pol].chromatogram("tic")
            result.chromatograms[all_ions_key(key)] = tic_traces[pol].all_ions()
            tics_in[key] = (result.chromatograms[key] if window is None
                            else result.chromatograms[key].sliced(*window))
        else:
            result.chromatograms[key] = run.tic(pol)
            tics_in[key] = result.chromatograms[key] if window is None else view.tic(pol)
        # within a window the relative floors are the window's, but the noise is the whole run's:
        # a window crowded with peaks reads a higher noise on its own trace; the peaks are read on
        # the whole run's trace too (regions.window_trace "run"), where the window's ends do not
        # move the baseline under them
        noise = (None if window is None else
                 source_noise(run, method.regions.source, pol, tic_exclude=exclude or None))
        regions = find_regions(view, method.regions.source, pol, method.regions.window_min,
                               method.regions.margin_min, method.regions.min_frames,
                               integration=method.integration_for("tic"),
                               min_snr=getattr(method.regions, "min_snr", 10.0),
                               min_rel_height=getattr(method.regions, "min_rel_height", 0.002),
                               noise=noise,
                               mass_traces=(int(getattr(method.regions,
                                                        "max_mass_trace_regions", 10))
                                            if getattr(method.regions, "mass_traces", False)
                                            else 0),
                               tic_exclude=exclude or None,
                               trace_run=run if window is not None and window_trace == "run"
                               else None)
        if window is not None:
            # a region's scans lie within the window; its margin may not
            for r in regions:
                r.start, r.end = max(r.start, window[0]), min(r.end, window[1])
        result.regions.extend(regions)
        # a boundary two regions share is drawn at the valley between their bands
        rts = np.array([f.rt for f in view.frames(pol)])
        step = float(np.median(np.diff(rts))) if rts.size > 1 else 0.0
        steps[pol] = step
        # the adduct types any region evidences may be fitted in every region: a first pass reads
        # each region's evidence (kept, with its first-pass candidates, for the second)
        run_params, first = params, {}
        if run_evidence:
            t_ev = time.perf_counter()
            per_region: list[tuple[float, set[str]]] = []
            ev_params = dataclasses.replace(params, adduct_evidence_only=True)
            for ri, region in enumerate(regions):
                if progress:
                    progress(f"reading adduct evidence in region {region.id}")
                first[ri] = {}
                fr0 = deconvolve_spectrum(region.summed(view), predictor, ev_params, instrument,
                                          evidence=first[ri])
                per_region.append((max((float(c.intensity) for c in first[ri].get("candidates")
                                        or ()), default=0.0), set(fr0.meta.get("adducts", ()))))
            types = run_adduct_types(per_region, str(getattr(method.deconvolution.adducts,
                                                             "evidence_scope", "all")))
            run_params = dataclasses.replace(params, adduct_extra=tuple(sorted(types)))
            result.adduct_evidence_run["+" if pol > 0 else "-"] = sorted(types)
            result.timings["adduct_evidence_s"] = (result.timings.get("adduct_evidence_s", 0.0)
                                                   + time.perf_counter() - t_ev)
        for ri, region in enumerate(regions):
            shared = (ri > 0 and region.start - regions[ri - 1].end <= 0.5 * step,
                      ri + 1 < len(regions) and regions[ri + 1].start - region.end <= 0.5 * step)
            if shared[0]:
                boundaries.append((pol, float(region.start)))
            if progress:
                progress(f"deconvolving region {region.id} ({region.start:.2f}-{region.end:.2f} min)")
            summed = region.summed(view)
            region_trace: list | None = [] if trace is not None else None
            keep: dict | None = {} if recorder is not None else None
            fr = deconvolve_spectrum(summed, predictor, run_params, instrument,
                                     trace=region_trace, keep=keep, evidence=first.pop(ri, None))
            walks.extend({"region": region.id, "start": float(region.start),
                          "end": float(region.end), "polarity": pol, **w}
                         for w in fr.meta.get("walks", ()))
            if trace is not None:
                trace.append({"region": region.id, "start": region.start, "end": region.end,
                              "polarity": pol, "stages": region_trace, "species": []})
            evidenced.setdefault(pol, set()).update(fr.meta.get("adducts", ()))
            cov = fr.meta.get("coverage")
            if cov:   # how much of this region's spectrum the fit explained, and what is left
                coverage_regions.append({"region": int(region.id), "polarity": int(pol),
                                         "start": float(region.start), "end": float(region.end),
                                         "rt": float(region.rt), **cov})
            if not fr.components:
                if recorder is not None:
                    recorder.region(region, shared, summed, fr, keep)
                continue
            grid = fr.meta.get("grid") or LogMzGrid(50.0, params.grid_mz_max, params.grid_step, pol)
            library = AdductLibrary.from_mode(params.adduct_mode, pol,
                                              include=params.adduct_include,
                                              exclude=params.adduct_exclude,
                                              max_per_type=params.adduct_max_per_type,
                                              max_total=params.adduct_max_total)
            bank = TemplateBank(fr.components, grid, instrument, library,
                                max_components=int(getattr(
                                    method.deconvolution, "quantify_max_components", 20)))
            frame_results = []
            if method.deconvolution.quantify_frames:
                for spec in region.frames:
                    frame_results.append(bank.quantify(spec))
            else:
                frame_results = [fr]
            members: list | None = [] if recorder is not None else None
            sp = link_species(frame_results, method.linking.mass_tolerance_ppm,
                              method.linking.mass_tolerance_da, method.linking.min_frames,
                              method.linking.max_gap_frames, method.linking.noise_peak_ratio,
                              region_id=region.id, start_id=sid,
                              flat_test=not method.deconvolution.quantify_frames,
                              shared_edges=shared, members=members)
            n_linked = len(sp)
            if method.deconvolution.quantify_frames and sp:
                # the context frames only judge flatness: the whole run's, beyond the window too
                sp = _drop_flat_species(sp, bank, run, region, pol, method)
            # ids are numbered over every linked track: count the dropped ones too
            sid += n_linked + 1
            all_species.extend(sp)
            if trace is not None:
                trace[-1]["species"] = [{"mass": s.mass, "rt_apex": s.rt_apex} for s in sp]
            if recorder is not None:
                recorder.region(region, shared, summed, fr, keep, sp, members)
                keep = members = None  # the region's grid view and estimator output, let go

    # a species' adduct forms count with it however each region's decoder reported them: cation
    # adducts (sodium, potassium, ammonium: every electrospray run has them), and the mobile
    # phase's amines, acids and solvents where some region of the run evidenced them (their
    # clusters lie within a dalton of an oligonucleotide's n+1). Region pieces are folded before they
    # are merged: a form reported apart in one region is judged against its parent's piece in
    # that region, and the merge then keeps one reading per scan. A weak form's average mass is
    # read to a few tenths of a dalton (potassium forms 0.4-0.5 Da light on the IP-RPLC runs),
    # and from envelopes of width M / R to a few such widths
    fold_libraries = {}
    for pol in polarities:
        lib = AdductLibrary.from_mode(params.adduct_mode, pol, include=params.adduct_include,
                                      exclude=params.adduct_exclude,
                                      max_per_type=params.adduct_max_per_type,
                                      max_total=params.adduct_max_total)
        if params.adduct_require_evidence:
            lib = AdductLibrary([a for a in lib.adducts if a.category == "cation"
                                 or a.name in evidenced.get(pol, set())],
                                lib.max_per_type, lib.max_total)
        fold_libraries[pol] = lib
    # the method's identify-only states (never fitted as columns), where the run evidences what
    # their adducts require; and the one-isotope-off identification (linking.identify_read_off)
    read_apart = identify_only_states(method, evidenced, polarities)
    result.identify_only_active = list(dict.fromkeys(
        st.label for pol in polarities for st in read_apart.get(pol, ())))
    read_off = bool(getattr(method.linking, "identify_read_off", False))
    apart_ppm = 2.5e6 / max(float(instrument.resolving_power(1000.0)), 1.0)
    merges: list | None = [] if recorder is not None else None
    all_species = fold_adduct_forms(
        all_species, fold_libraries, tolerance_da=0.6, tolerance_ppm=apart_ppm, log=merges,
        read_apart_states=read_apart, read_off=read_off)
    all_species = merge_adjacent_species(all_species, method.linking.mass_tolerance_ppm,
                                         method.linking.mass_tolerance_da, log=merges)
    # a piece of a band that its region read up to a dalton off, and, where the method sets them
    # aside, the main species found again later in the run (its tail beyond its band, the column
    # wash): judged by their isotopes, read in the scans themselves
    same = _same_molecule(view, instrument, params.compound_class)
    all_species = merge_boundary_pieces(all_species, boundaries, same, steps,
                                        method.linking.mass_tolerance_ppm,
                                        method.linking.mass_tolerance_da, log=merges)
    if getattr(method.linking, "set_aside_later_elutions", False):
        all_species = set_aside_later_elutions(all_species, same, steps,
                                               method.linking.mass_tolerance_ppm,
                                               method.linking.mass_tolerance_da, log=merges)
    if len(polarities) > 1:
        all_species = merge_species_across_polarity(all_species, log=merges)
    # every species' average mass, its monoisotopic mass where its pieces' readings name it, and
    # the one the method reports (deconvolution.mass_type): after every merge, all of which
    # compare average masses
    mass_type = getattr(method.deconvolution, "mass_type", "average")
    run_width = apply_mass_type(all_species, mass_type, result.warnings)
    form_masses(all_species, mass_type, run_width)
    width_warning = run_width_warning(run_width, instrument)
    if width_warning:
        result.warnings.append(width_warning)
    all_species.sort(key=lambda s: -s.base_intensity)
    result.species = all_species

    # co-eluting adduct ladders: a species 1-4 adducts of the method's library above a stronger
    # species it co-elutes with is that species' adduct form, not an impurity; the impurity table
    # and MS purity count it with its parent. The library: the adducts the run evidences, as the
    # fold's (linking.mark_evidenced_only), else the method's mode adducts and 'include'; with
    # the identify-only states, within the tolerance of a form read apart
    from .features.annotate import mark_adduct_forms, merged_amount_guards

    region_names = AdductLibrary.from_mode(params.adduct_mode, 0, include=params.adduct_include,
                                           exclude=params.adduct_exclude).names()
    mark_library = (fold_libraries if getattr(method.linking, "mark_evidenced_only", False)
                    else AdductLibrary.from_mode(params.adduct_mode, 0,
                                                 include=params.adduct_include,
                                                 exclude=params.adduct_exclude))
    mark_kw = {"read_apart_states": read_apart, "read_apart_tolerance": (0.6, apart_ppm),
               "read_off": read_off, "region_names": region_names}
    mark_adduct_forms(all_species, mark_library, **mark_kw)
    if split_on and method.deconvolution.quantify_frames:
        # real species isobaric with an identified adduct form (a fitted or folded column, or a
        # species marked as a form): told apart by elution profile, then the forms marked again
        all_species = _split_isobaric(all_species, result, method, view, instrument, polarities,
                                      fold_libraries, read_apart, region_names, mass_type,
                                      run_width,
                                      decoder_walks=(walks if getattr(
                                          method.linking, "isobaric_decoder_evidence", False)
                                          else None))
        if any(s.isobaric_with is not None for s in all_species):
            all_species.sort(key=lambda s: -s.base_intensity)
            result.species = all_species
            mark_adduct_forms(all_species, mark_library, **mark_kw)
    elif split_on:
        result.warnings.append("linking.split_isobaric_forms needs "
                               "deconvolution.quantify_frames: no adduct form was tested")
    if getattr(method.linking, "trim_untracked_forms", False):
        # a fitted form's reading that does not follow its species' elution (a stronger
        # neighbour's tail or envelope read in the column): taken out, attributed to no species
        if method.deconvolution.quantify_frames:
            result.form_trim = _trim_forms(all_species, result, region_names)
        else:
            result.warnings.append("linking.trim_untracked_forms needs "
                                   "deconvolution.quantify_frames: no adduct form was tested")
    # which adduct forms each species' merged amount leaves out (contested, ambiguous)
    accounts = merged_amount_guards(all_species)
    result.form_accounts = accounts

    if coverage_regions:  # what share of each region's spectrum the reported species explain
        attach_species(coverage_regions, all_species)
        run_cov = run_coverage(coverage_regions)
        if run_cov is not None:
            result.spectrum_coverage = run_cov | {"regions": coverage_regions}

    if tic_entries:  # what the windows left out, and a warning where it is most of the signal
        result.tic_exclude = tic_exclude_record(tic_entries, tic_traces)
        for pol, tr in tic_traces.items():
            if tr.removed_share > WARN_SHARE:
                result.warnings.append(removed_warning(tr.removed_share, pol))

    # deconvolved EICs and their integration
    deic_settings = method.integration_for("deic")
    for s in all_species[: method.report.max_species_plots * 4]:
        ch = result.species_eic(s)
        result.chromatograms[ch.name] = ch
        table = integrate_chromatogram(ch, deic_settings, name=ch.name)
        if len(table):
            result.peak_tables[ch.name] = table

    # UV / TIC integration (within the analysis window) and purity
    if uv is not None:
        uv_settings = method.integration_for("uv")
        result.peak_tables[uv.name] = integrate_chromatogram(uv_in, uv_settings, uv.name)
        warns = integration_warnings(uv_in, uv_settings, result.peak_tables[uv.name])
        result.integration_warnings[uv.name] = warns
        for w in warns:
            if w not in result.warnings:
                result.warnings.append(w)
    for key, ch in tics_in.items():
        result.peak_tables[key] = integrate_chromatogram(ch, method.integration_for("tic"), key)

    # the UV-to-MS delay (the method's constant, or its volume over the flow, or this run's) and
    # the ion traces the UV purity's scope reads (none where the window holds no MS scans)
    scoped = uv is not None and uv_purity_scope_setting(method) != "all" and bool(view.spectra)
    result.uv_delay = uv_delay_setting(method, run, uv_in, result.species, window,
                                       estimate=scoped)
    for w in result.uv_delay.pop("warnings", []):
        if w not in result.warnings:
            result.warnings.append(w)
    if scoped:
        result.ion_traces = _ion_traces(run, method, polarities, result, tic_windows)

    # area-% purity and potency from the purity signal's peak table
    _purity_and_potency(result, method)

    # which charge states are each species' own, by its isotope peaks: decides what the tables
    # list and mark, never an amount
    if all_species and getattr(method.deconvolution, "charge_isotope_check", True):
        from .features.charge_check import check_charge_states

        result.charge_check = check_charge_states(
            all_species, view, instrument,
            float(getattr(method.deconvolution, "charge_isotope_ppm", 10.0)),
            targeted=bool(getattr(method.deconvolution, "targeted_charge_search", False)))
        result.timings["charge_check_s"] = result.charge_check.pop("seconds")
    # a species without a second confirmed charge state is marked and listed apart, never dropped
    if all_species and getattr(method.deconvolution, "second_charge_state_flag", True):
        from .features.charge_check import flag_no_second_charge_state

        result.no_second_charge_state = flag_no_second_charge_state(
            all_species, float(getattr(method.deconvolution, "second_charge_state_min_mass", 2000.0)))

    # a species no TIC or UV peak shows, found from mass traces alone, is marked: whether it
    # counts toward the total is the analyst's call
    if all_species:
        mark_mass_trace_species(all_species, result)
    # signal at a species' adduct masses that nothing reported accounts for: listed only
    if all_species and getattr(method.deconvolution.adducts, "unattributed_check", False):
        from .features.adduct_check import unattributed_adduct_signal

        t_un = time.perf_counter()
        libs = {pol: AdductLibrary([a for a in fold_libraries[pol].adducts
                                    if a.name in evidenced.get(pol, set())], 1, 1)
                for pol in polarities}
        result.unattributed_adduct_signal = unattributed_adduct_signal(all_species, view,
                                                                       instrument, libs)
        result.timings["unattributed_check_s"] = time.perf_counter() - t_un

    # lower masses eluting with a much stronger species: candidate in-source fragments, marked
    # only (no species dropped, merged or counted differently)
    if all_species and getattr(method.linking, "insource_candidates", True):
        from .features.insource import insource_candidates

        lk = method.linking
        result.insource_candidates = insource_candidates(
            all_species, float(getattr(lk, "insource_min_ratio", 5.0)),
            float(getattr(lk, "insource_rt_tol", 0.05)), float(getattr(lk, "insource_min_r", 0.7)))

    # a co-eluting form one dalton heavier, read off each species' isotope teeth; marked only
    if all_species:
        from .deconv.mono import plus1_rows

        result.isotope_blends = plus1_rows(all_species) or None

    # small molecules: candidate formulas from the mass and isotope pattern, the elements the
    # pattern points to, and the co-eluting dimers; hints only
    sm = getattr(method, "small_molecule", None)
    if (all_species and sm is not None and sm.formula_search
            and any(s.compound_class == "small_molecule" for s in all_species)):
        result.small_molecule = _small_molecule_record(all_species, view, instrument, sm)
        result.timings["small_molecule_s"] = result.small_molecule.pop("seconds", 0.0)
        for w in result.small_molecule.get("warnings", []):
            if w not in result.warnings:
                result.warnings.append(w)

    if all_species:
        annotate_species(all_species)
        result.impurities = impurity_table(all_species, floor_pct=method.quant.impurity_floor_pct,
                                           merged=merged, accounts=accounts)
        result.adduct_forms = identified_adduct_forms(all_species, accounts)
    hint = None if merged else merge_hint(result.adduct_forms)
    if hint:
        result.warnings.append(hint)

    # the ion that carried each species' charges; then the oligomer series of a polymer among
    # the species (read from them; no species changes)
    from .chem.adducts import active_carrier

    for s in result.species:
        s.charge_carrier = active_carrier(s.polarity)
    pm = getattr(method, "polymer", None)
    if result.species and pm is not None:
        result.polymer = _polymer_record(result.species, pm, result.warnings)
        if result.polymer is not None:
            result.timings["polymer_s"] = result.polymer.pop("seconds", 0.0)
            _drop_oligomer_insource(result)

    # saturation
    peaks_for_sat = []
    for key, tab in result.peak_tables.items():
        if key.startswith("TIC"):
            peaks_for_sat = tab.peaks
            break
    sat_settings = method.saturation
    if (result.uv_delay or {}).get("delay_from") == "volume":
        # the delay the instrument's plumbing gives, where the method states the volume
        sat_settings = dataclasses.replace(sat_settings,
                                           uv_delay_min=result.uv_delay["delay_min"])
    # the MS/UV response ratio read on the ion current the TIC peaks were integrated on
    sat_run = view if not tic_entries else TicRun(view, tic_windows)
    result.saturation = analyze_saturation(sat_run, peaks_for_sat, sat_settings,
                                           polarities[0] if len(polarities) == 1 else None, uv_in)
    if result.saturation and result.saturation.messages:
        result.warnings.extend(result.saturation.messages)

    # the file's MS2 and higher scans, each linked to the species its isolation window held
    ms2_scans = run_given.meta.get("ms2") or []
    if ms2_scans and getattr(method, "ms2", None) is not None and method.ms2.read:
        from .features.ms2 import record as ms2_record

        m2 = method.ms2
        in_window = ([s for s in ms2_scans if window[0] <= s.rt <= window[1]]
                     if window is not None else ms2_scans)
        result.ms2 = ms2_record(
            in_window, all_species,
            isolation_half_width_mz=float(m2.isolation_half_width_mz),
            rt_tolerance_min=float(m2.rt_tolerance_min),
            min_elution_fraction=float(m2.min_elution_fraction),
            max_scans_listed=int(m2.max_scans_listed))

    # the false discovery estimate: the run read again with every species' mass excluded
    if all_species and not exclude_masses and getattr(method.deconvolution, "decoy_fdr", False):
        result.decoy_fdr = _decoy_fdr(run_given, method, predictor, all_species,
                                      assume_polarity, merge_adduct_forms, split_isobaric_forms)
        result.timings["decoy_fdr_s"] = result.decoy_fdr.get("seconds", 0.0)

    if recorder is not None:
        result.provenance = recorder.finish(result, merges)
    result.timings["total_s"] = time.perf_counter() - t_start
    return result


def _drop_oligomer_insource(result) -> None:
    """In-source fragment candidates that are an oligomer of a polymer series beside a stronger
    co-eluting oligomer (both series members): a polymer's chains co-elute by the dozen, and the
    shorter ones are the sample's, not fragments. They leave the candidates; their count is
    ``insource_candidates.polymer_oligomers``."""
    block = result.insource_candidates
    if not isinstance(block, dict) or not block.get("candidates"):
        return
    members = {sid for s in (result.polymer or {}).get("series") or []
               for r in s.get("members") or [] for sid in r.get("species") or []}
    keep = [c for c in block["candidates"]
            if not (c.get("id") in members and c.get("parent") in members)]
    if len(keep) < len(block["candidates"]):
        block["polymer_oligomers"] = len(block["candidates"]) - len(keep)
        block["candidates"] = keep


def _polymer_record(species, settings, warnings: list) -> dict | None:
    """The polymer series record (:func:`lcmsdeconv.features.polymer.analyze`) under the
    method's ``polymer`` settings; settings it cannot read give a warning and no record."""
    from .core.method import polymer_settings_check
    from .features.polymer import analyze

    try:
        polymer_settings_check(settings)
    except ValueError as e:
        warnings.append(f"polymer settings: {e}; no polymer series were read")
        return None
    t0 = time.perf_counter()
    out = analyze(species, settings)
    if out is not None:
        out["seconds"] = time.perf_counter() - t0
    return out


def _small_molecule_record(species, view, instrument, sm) -> dict:
    """The small-molecule record (:func:`lcmsdeconv.features.small_molecule.record`) under the
    method's ``small_molecule`` settings; settings it cannot read give a record with a warning
    and no formulas."""
    from .features.small_molecule import parse_elements, parse_limits, record

    try:
        elements = parse_elements(sm.elements) or None
        extra = parse_elements(sm.extra_elements)
        caps, fixed = parse_limits(sm.element_limits)
    except ValueError as e:
        return {"species": [], "dimers": [], "n_species": 0, "n_with_candidates": 0,
                "warnings": [f"small_molecule settings: {e}; no formula was proposed"],
                "notes_zh": [], "seconds": 0.0}
    kw = {} if elements is None else {"elements": elements}
    return record(species, view, instrument, extra_elements=extra, max_atoms=caps,
                  fixed=fixed, tol_ppm=float(sm.tol_ppm), max_mass=float(sm.max_mass),
                  max_species=int(sm.max_species), max_candidates=int(sm.max_candidates),
                  dimer_check=bool(sm.dimer_check),
                  dimer_rt_tolerance_min=float(sm.dimer_rt_tolerance_min), **kw)


def _decoy_fdr(run: Run, method: Method, predictor, species, assume_polarity,
               merge_adduct_forms, split_isobaric_forms) -> dict:
    """The signal decoy record of a processed run (:mod:`lcmsdeconv.features.fdr`): the run is
    processed again with every mass its species took excluded, and with the steps that only
    mark or list species (charge-state test, coverage, in-source and adduct-signal lists) off,
    since the decoys are compared by their deconvolution score alone."""
    from .deconv.pipeline import DeconvParams, drop_excluded
    from .features.fdr import decoy_record, excluded_masses

    t0 = time.perf_counter()
    decoy_method = copy.deepcopy(method)
    d = decoy_method.deconvolution
    d.decoy_fdr = False
    d.coverage = False
    d.charge_isotope_check = False
    d.second_charge_state_flag = False
    d.adducts.unattributed_check = False
    decoy_method.linking.insource_candidates = False
    if getattr(decoy_method, "small_molecule", None) is not None:
        decoy_method.small_molecule.formula_search = False
    if getattr(decoy_method, "polymer", None) is not None:
        decoy_method.polymer = type(decoy_method.polymer)(scan=False)
    if getattr(decoy_method, "ms2", None) is not None:
        decoy_method.ms2.read = False
    masses = excluded_masses(species)
    decoy = process_run(run, decoy_method, predictor, assume_polarity=assume_polarity,
                        merge_adduct_forms=merge_adduct_forms,
                        split_isobaric_forms=split_isobaric_forms, uv_blank=False,
                        exclude_masses=masses)
    # a decoy whose linked mass still lands on an excluded one (the frames' readings averaged)
    decoys = drop_excluded(decoy.species, masses, [0.0], DeconvParams.exclude_tolerance_da, True)
    return decoy_record(species, decoys, seconds=time.perf_counter() - t0)


def run_adduct_types(per_region, scope: str = "all") -> set[str]:
    """The adduct types a run evidences, from each region's (strongest candidate's intensity,
    evidenced types): with ``scope`` "all" the types any region shows, with "main" those of the
    region whose strongest candidate is the run's strongest (none where no region has one)."""
    if scope == "main":
        best = max(per_region, key=lambda p: p[0], default=(0.0, set()))
        return set(best[1]) if best[0] > 0 else set()
    if scope != "all":
        raise ValueError(f"adducts.evidence_scope must be 'all' or 'main', not {scope!r}")
    return set().union(*(t for _i, t in per_region))


def mark_mass_trace_species(species: list[Species], result: ProcessResult) -> int:
    """Flag (:data:`MASS_TRACE_ONLY_FLAG`) each species of ``species`` whose region a peak of the
    mass-trace chromatogram opened where the method's region trace shows none
    (``Region.found_by``); a mark made again replaces it. Returns how many were flagged. No
    amount or species changes. A small UV peak there does not lift the mark: on run 6 of
    Confidential sample 1 the UV trace integrates peaks of 0.13 % and 0.11 % at the apexes of
    two such species, which an analyst reading the chromatograms passes over all the same."""
    found = {(int(r.polarity), int(r.id)): r.found_by for r in result.regions}
    n = 0
    for s in species:
        if MASS_TRACE_ONLY_FLAG in s.flags:
            s.flags.remove(MASS_TRACE_ONLY_FLAG)
        if found.get((int(s.polarity), int(s.region_id))) == "mass traces":
            s.flags.append(MASS_TRACE_ONLY_FLAG)
            n += 1
    return n


def _lock_mass(run: Run, method: Method, result: ProcessResult) -> Run:
    """The run whose scans are analysed: corrected against its lockspray scans where the method
    sets ``acquisition.lock_mass_mz`` (once: a run corrected already keeps its correction), as
    read otherwise. The correction applied is recorded in ``result.lock_mass`` and anything that
    stopped it in ``result.warnings``."""
    lock = getattr(method.acquisition, "lock_mass_mz", None)
    if lock is None:
        result.lock_mass = run.meta.get("lock_mass")
        return run
    # the ratio's time is weighted over the scans analysed (the window), not a front or wash
    run, result.lock_mass, warnings = lock_mass_corrected(run, float(lock),
                                                          rt_range=analysis_window(method))
    result.warnings.extend(warnings)
    return run


def _purity_table_name(result: ProcessResult, method: Method) -> str | None:
    """The peak table the area-% purity and the potency are read from: the UV trace's where
    ``quant.purity_signal`` is uv and the run has one, the table so named where there is one,
    else the first TIC's; None where there is none."""
    signal = method.quant.purity_signal
    uv = next((k for k, ch in result.chromatograms.items() if ch.kind == "uv"), None)
    if signal == "uv" and uv is not None and uv in result.peak_tables:
        return uv
    if signal in result.peak_tables:
        return signal
    return next((k for k in result.peak_tables if k.startswith("TIC")), None)


def _calibration(method: Method) -> Calibration:
    cal_cfg = method.quant.calibration
    if cal_cfg.mode == "external" and cal_cfg.levels:
        return fit_calibration(cal_cfg.levels, cal_cfg.weighting, cal_cfg.force_zero,
                               cal_cfg.amount_unit)
    if cal_cfg.mode == "response_factor":
        return Calibration("response_factor", cal_cfg.response_factor, 0.0, 0.0,
                           amount_unit=cal_cfg.amount_unit)
    return Calibration("none")


def _purity_and_potency(result: ProcessResult, method: Method) -> None:
    """``result.purity`` (area-% purity of the purity signal's peak table, with the MS purity of
    ``result.species``) and ``result.potency`` (from the table's largest peak, where the method
    calibrates), as the result's peak tables now stand. Where the method scopes the UV purity
    (``quant.uv_purity_scope`` sample or ms: :func:`_uv_purity_scope`), every UV peak is listed
    with the readings that count it, the purity and the potency follow the primary reading's
    counted peaks, and ``purity["scope"]`` says how it was decided."""
    name = _purity_table_name(result, method)
    table = result.peak_tables.get(name) if name is not None else None
    scope = None
    result.uv_scope = None
    if table is not None:
        scope = _uv_purity_scope(result, method, name, table)
        pur = area_percent_purity(table, scope=scope)
        result.purity = pur.to_dict()
        if scope is not None:
            result.purity["scope"] = _scope_block(result, method, table, scope)
        result.purity["ms"] = (ms_purity(result.species, merged=result.adduct_forms_merged,
                                         accounts=result.form_accounts)
                               if result.species else {})
    cal = _calibration(method)
    result.potency = {}
    if cal.mode != "none" and table is not None and len(table):
        if scope is None:
            main = max(table.peaks, key=lambda p: p.area)
        else:  # the primary reading's main peak
            main = next((p for p in table.peaks if p.id == result.purity["main_peak_id"]), None)
        if main is not None:
            result.potency = potency(main.area, cal, method.quant.sample_amount)


#: the warning where the UV peak with the most species signal is not counted in the primary
#: reading (only a solvent event can do that)
TOP_PEAK_NOT_COUNTED = "the UV peak with the most species signal"


def _uv_purity_scope(result: ProcessResult, method: Method, name: str, table) -> dict | None:
    """The UV purity's scope (:func:`lcmsdeconv.quant.purity.uv_scope`) where the method sets
    ``quant.uv_purity_scope`` sample or ms and the purity table is a UV trace's; None otherwise
    (every peak counts, as in 0.1.2), and where the run, or its analysis window, holds no MS
    scans (a run warning says so).
    It reads the UV trace within the analysis window, the delay of ``result.uv_delay``, the ion
    traces of ``result.ion_traces``, and, where no UV peak holds species signal, the width of
    the largest TIC peak as the hump rule's reference. The run warns where the UV peak with the
    most species signal is not counted in the primary reading, and where peaks ruled a hump
    carry the sample's species (:func:`lcmsdeconv.quant.purity.hump_species_warning`)."""
    q = method.quant
    primary = uv_purity_scope_setting(method)
    chrom = result.chromatograms.get(name)
    if primary == "all" or chrom is None or chrom.kind != "uv":
        return None
    if not result.ion_traces and not result.species:
        where = "the run has" if result.rt_window is None else "the analysis window holds"
        msg = f"the UV purity's scope needs MS scans; {where} none: every UV peak counts"
        if msg not in result.warnings:
            result.warnings.append(msg)
        return None
    bounds = window_bounds(result.rt_window)
    uv = chrom if bounds is None else chrom.sliced(*bounds)
    delay = (result.uv_delay or {}).get("delay_min")
    tics = [t for k, t in result.peak_tables.items() if k.startswith("TIC") and len(t)]
    tic_width = max((max(t.peaks, key=lambda p: p.area).width_half for t in tics), default=0.0)
    scope = uv_scope(table, result.species, uv, delay, result.ion_traces,
                     float(method.integration_for("uv").peak_width),
                     float(q.uv_ms_min_response), float(q.uv_hump_width),
                     float(q.uv_zone_margin), primary, float(tic_width))
    result.uv_scope = scope
    ref = scope.get("reference_peak")
    # the scope's warnings, as this table gives them (a re-integration reads them again)
    result.warnings[:] = [w for w in result.warnings
                          if TOP_PEAK_NOT_COUNTED not in w and HUMP_WITH_SPECIES not in w]
    if ref is not None and primary not in scope["peaks"][ref]["counted_in"]:
        p = next(p for p in table.peaks if p.id == ref)
        result.warnings.append(
            f"{TOP_PEAK_NOT_COUNTED} ({p.rt:.2f} min) is not counted in the UV purity's "
            f"{primary} reading: {scope['peaks'][ref]['reasons'][primary]}")
    hump = hump_species_warning(table, scope, float(q.uv_ms_min_response))
    if hump is not None:
        result.warnings.append(hump)
    return scope


def _scope_block(result: ProcessResult, method: Method, table, scope: dict) -> dict:
    """results.json's ``purity.scope``: the primary reading, each reading's main percent and
    count, the same-species reading, the delay and where it came from, the zone and the rules'
    settings."""
    q = method.quant
    delay = result.uv_delay or {}
    readings = scope_readings(table, scope)
    out = {"primary": scope["primary"], "readings": readings["readings"],
           "main_percent_same_species": readings["main_percent_same_species"],
           "delay_min": delay.get("delay_min"), "delay_from": delay.get("delay_from"),
           "delay_estimate_min": delay.get("delay_estimate_min")}
    for key in ("delay_volume_ul", "flow_ml_min", "flow_from"):
        if delay.get(key) is not None:
            out[key] = delay[key]
    return out | {"zone": scope["zone"], "zone_margin": float(q.uv_zone_margin),
                  "min_relative_response": float(q.uv_ms_min_response),
                  "hump_width": float(q.uv_hump_width),
                  "hump_reference": scope["hump_reference"]}


#: a flow rate's unit, as the reader names it, in mL/min
_FLOW_UNITS = {"uL/min": 1e-3, "mL/min": 1.0, "nL/min": 1e-6}
#: the file's and the method's flow rates may differ by this share before a warning
FLOW_TOLERANCE = 0.05


def _file_flow(run: Run, window) -> tuple[float | None, str | None]:
    """The run's flow rate (mL/min) from a flow-rate trace in its file: the median over the
    analysed span; (None, why) where it has none with a known unit."""
    flows = [c for c in run.chromatograms.values() if c.kind == "flow"]
    if not flows:
        return None, None
    for ch in flows:
        scale = _FLOW_UNITS.get(getattr(ch, "unit", ""))
        if scale is None:
            continue
        part = ch if window is None else ch.sliced(*window)
        y = np.asarray(part.intensity if part.time.size else ch.intensity, dtype=float)
        y = y[np.isfinite(y)]
        if y.size and float(np.median(y)) > 0:
            return float(np.median(y)) * scale, None
    return None, "the file's flow-rate trace has no unit lcmsdeconv knows"


def uv_delay_setting(method: Method, run: Run, uv, species, window=None,
                     estimate: bool = True) -> dict:
    """The UV-to-MS delay (minutes, positive where the UV lags the MS; the UV maps onto the MS
    axis as UV time - delay) and where it came from: ``saturation.uv_delay_min`` where set
    ("method"); else ``acquisition.uv_ms_delay_ul`` over the flow rate, delay = -volume / flow
    ("volume"), the flow read from a flow-rate trace in the file (its median over the analysed
    span) or else ``acquisition.flow_rate_ml_min``; else, where ``estimate``, this run's own
    (:func:`lcmsdeconv.quant.purity.uv_ms_delay`, "estimate", with a warning). With
    ``estimate`` the run's estimate is read beside a constant too, and a warning given where
    they differ by more than half the UV peak width. Returns {delay_min, delay_from,
    delay_estimate_min, delay_volume_ul, flow_ml_min, flow_from, warnings}."""
    acq = method.acquisition
    out = {"delay_min": None, "delay_from": None, "delay_estimate_min": None,
           "delay_volume_ul": None, "flow_ml_min": None, "flow_from": None, "warnings": []}
    volume = getattr(acq, "uv_ms_delay_ul", None)
    stated = getattr(method.saturation, "uv_delay_min", None)
    if volume is not None:
        out["delay_volume_ul"] = float(volume)
        file_flow, why = _file_flow(run, window)
        method_flow = getattr(acq, "flow_rate_ml_min", None)
        if file_flow is not None:
            out["flow_ml_min"], out["flow_from"] = file_flow, "file"
            if method_flow and abs(file_flow - method_flow) > FLOW_TOLERANCE * method_flow:
                out["warnings"].append(
                    f"the file's flow rate ({file_flow:.4g} mL/min) differs from the method's "
                    f"acquisition.flow_rate_ml_min ({method_flow:.4g}) by more than "
                    f"{100 * FLOW_TOLERANCE:.0f} %: the file's is used for the UV-to-MS delay")
        elif method_flow:
            out["flow_ml_min"], out["flow_from"] = float(method_flow), "method"
        if out["flow_ml_min"] is None and stated is None:
            out["warnings"].append(
                "acquisition.uv_ms_delay_ul is set but the flow rate is unknown ("
                + (why + "; " if why else "the file holds no flow-rate trace; ")
                + "acquisition.flow_rate_ml_min is null): the UV-to-MS delay is "
                + ("estimated from this run" if estimate else "not set"))
    if stated is not None:
        out["delay_min"], out["delay_from"] = float(stated), "method"
    elif out["flow_ml_min"]:
        out["delay_min"] = -(float(volume) / 1000.0) / out["flow_ml_min"]
        out["delay_from"] = "volume"
    if not estimate:
        return out
    est = uv_ms_delay(species, uv) if uv is not None and species else None
    out["delay_estimate_min"] = est
    half = 0.5 * float(method.integration_for("uv").peak_width)
    if out["delay_min"] is None:
        if est is not None:
            out["delay_min"], out["delay_from"] = float(est), "estimate"
            out["warnings"].append(
                f"the UV-to-MS delay was estimated from this run ({est:+.3f} min): set the "
                "instrument's volume between the UV detector and the ion source "
                "(acquisition.uv_ms_delay_ul) with the flow rate (acquisition.flow_rate_ml_min, "
                "where the file carries no flow-rate trace), or saturation.uv_delay_min")
        else:
            out["delay_min"], out["delay_from"] = 0.0, "none"
            out["warnings"].append(
                "the UV-to-MS delay could not be estimated from this run (no species signal "
                "near the UV trace's peaks) and the method sets none: 0 is used")
    elif est is not None and abs(est - out["delay_min"]) > half:
        out["warnings"].append(
            f"the UV-to-MS delay estimated from this run ({est:+.3f} min) differs from the "
            f"method's ({out['delay_min']:+.3f} min, from "
            + ("saturation.uv_delay_min" if out["delay_from"] == "method"
               else "acquisition.uv_ms_delay_ul and the flow rate")
            + ") by more than half a peak width: check the setting")
    return out


def _ion_traces(run: Run, method: Method, polarities, result: ProcessResult,
                tic_windows: dict | None = None) -> list:
    """The ion traces the UV purity's scope reads the ion excess on: per polarity processed,
    the TIC of the method's m/z range (``deconvolution.mz_range``) over the whole run (the TIC
    itself where the range is open), with the ions of ``regions.tic_exclude`` left out
    (``tic_windows``, by polarity)."""
    lo, hi = (list(getattr(method.deconvolution, "mz_range", None) or [None, None]) + [None,
                                                                                    None])[:2]
    out = []
    for pol in polarities:
        if lo is None and hi is None:
            key = f"TIC{'+' if pol > 0 else '-'}"
            out.append(result.chromatograms.get(key) or run.tic(pol))
        elif (tic_windows or {}).get(pol):
            out.append(range_trace(run.frames(pol), -np.inf if lo is None else float(lo),
                                   np.inf if hi is None else float(hi), tic_windows[pol]))
        else:
            out.append(run.eic(-np.inf if lo is None else float(lo),
                               np.inf if hi is None else float(hi), pol))
    return out


def _blank_file_name(blank) -> str | None:
    """A blank's file name as recorded (None for a trace given as such)."""
    from pathlib import Path

    if isinstance(blank, Chromatogram):
        return None
    if isinstance(blank, Run):
        return Path(blank.source).name if blank.source else blank.name
    return Path(str(blank)).name


def _blank_run(blank, aliases=None):
    """The blank as a :class:`Run` (a path read: :func:`lcmsdeconv.io.mzml.read_uv_blank`) or
    a :class:`Chromatogram`, aliased with ``aliases``."""
    if isinstance(blank, Chromatogram):
        return aliases.alias_chromatogram(blank) if aliases else blank
    if not isinstance(blank, Run):
        from .io.mzml import read_uv_blank

        blank = read_uv_blank(blank)
    return aliases.alias_run(blank) if aliases else blank


def _blank_trace(blank, name: str) -> Chromatogram | None:
    """The blank's UV trace: the one named ``name`` (the run's UV channel), else its first; a
    blank that could not be read raises ValueError with the reason."""
    if isinstance(blank, Chromatogram):
        return blank
    if blank.meta.get("read_error"):
        raise ValueError(blank.meta["read_error"])
    traces = blank.uv_traces()
    return next((c for c in traces if c.name == name), traces[0] if traces else None)


def _subtract_uv_blank(result: ProcessResult, method: Method, uv: Chromatogram, blank, window,
                       aliases=None) -> Chromatogram:
    """The run's UV trace less the blank's where they coincide on the run's baseline segments
    (:func:`lcmsdeconv.chrom.blank.subtract_blank`), else the run's own with a warning;
    ``result.uv_blank`` records it."""
    from .chrom.blank import subtract_blank

    blank = _blank_run(blank, aliases)
    try:
        trace = _blank_trace(blank, uv.name)
        why = "the blank holds no UV trace"
    except ValueError as exc:  # a file that could not be read: integrated without it, and said so
        trace, why = None, f"the blank could not be read ({exc})"
    if trace is None:
        result.uv_blank = {"subtracted": False, "reason": why}
    else:
        settings = method.integration_for("uv")
        first = integrate_chromatogram(uv if window is None else uv.sliced(*window), settings,
                                       uv.name)
        uv, result.uv_blank = subtract_blank(uv, trace, first.peaks,
                                             float(settings.peak_width), window)
    result.uv_blank["file"] = _blank_file_name(blank)
    if not result.uv_blank["subtracted"]:
        how = ("valley to valley" if method.integration_for("uv").baseline_all_valleys
               else "on the straight (common) baseline")
        result.warnings.append(f"UV blank not subtracted: {result.uv_blank['reason']}; the UV "
                               f"trace is integrated {how}")
    return uv


def integration_kind(chrom: Chromatogram) -> str:
    """The integration settings a trace is integrated with: "uv", "deic" or "tic"."""
    return chrom.kind if chrom.kind in ("uv", "deic") else "tic"


def reintegrate(result: ProcessResult, name: str, method: Method | None = None
                ) -> PeakTable | None:
    """Integrate the trace ``name`` of ``result`` again (the GUI's re-integrate button), with
    ``method``'s integration settings for its kind (default: the result's own method).

    As :func:`process_run` does, a TIC or UV trace is integrated within the analysis window the
    result was processed with (``result.rt_window``; ``result.chromatograms`` hold the whole
    traces, for display), a deconvolved trace whole. The table replaces the result's, and where
    it is the purity signal's, the area-% purity and the potency are read from it again (with
    the quantitation settings the result was processed with), so the report agrees with it. A UV
    trace's integration warnings in ``result.warnings`` are replaced by its new table's.
    Returns the table; None where the result holds no trace ``name``.
    """
    chrom = result.chromatograms.get(name)
    if chrom is None:
        return None
    kind = integration_kind(chrom)
    bounds = window_bounds(result.rt_window)
    if bounds is not None and kind in ("tic", "uv"):
        chrom = chrom.sliced(*bounds)
    settings = (method or result.method).integration_for(kind)
    table = integrate_chromatogram(chrom, settings, name)
    result.peak_tables[name] = table
    if kind == "uv":
        old = result.integration_warnings.get(name, [])
        result.warnings[:] = [w for w in result.warnings if w not in old]
        warns = integration_warnings(chrom, settings, table)
        result.integration_warnings[name] = warns
        for w in warns:
            if w not in result.warnings:
                result.warnings.append(w)
    if name == _purity_table_name(result, result.method):
        _purity_and_potency(result, result.method)
    return table


def _split_isobaric(all_species, result, method, view, instrument, polarities, fold_libraries,
                    read_apart, region_names, mass_type, run_width, decoder_walks=None):
    """:func:`lcmsdeconv.features.isobaric.split_isobaric_forms` on the run's species, with the
    run's adduct states (the fold's libraries: cations and the adducts some region evidenced,
    and the identify-only states the run uses) and a band reader on its scans; the split species'
    masses set as the others' (:func:`apply_mass_type`, :func:`run_width` the run's). Records the
    checks and the run's noise in ``result``. Returns the species."""
    from .chem.adducts import ADDUCTS
    from .features.isobaric import checks, noise_block, split_isobaric_forms

    states = sorted({st.avg_mass for pol in polarities for st in fold_libraries[pol].states()
                     if st.counts}
                    | {st.avg_mass for pol in polarities for st in read_apart.get(pol, ())})
    steps = {a.name: a.avg_mass for pol in polarities for a in fold_libraries[pol].adducts}
    for pol in polarities:  # the identify-only units the run uses walk too
        for st in read_apart.get(pol, ()):
            a = ADDUCTS.get(st.counts[0][0]) if st.total == 1 else None
            if a is not None:
                steps.setdefault(a.name, a.avg_mass)
    t0 = time.perf_counter()
    n_before = len(all_species)
    log = result.isobaric_log
    out = split_isobaric_forms(
        all_species, reader=_band_reader(view, instrument, steps), log=log,
        names=region_names, library_states=states,
        min_percent=float(getattr(method.linking, "isobaric_min_percent", 0.5)),
        min_form_share=float(getattr(method.linking, "isobaric_min_form_percent", 10.0)) / 100.0,
        decoder_walks=decoder_walks)
    new = out[n_before:]
    if new:
        apply_mass_type(new, mass_type, None, run_width=run_width, context=out)
    result.adduct_profile_checks = checks(log)
    result.noise = noise_block(log)
    if result.isobaric_split is not None:
        result.isobaric_split.update(
            n_tests=sum(1 for r in log if r.get("form") is not None
                        and r.get("outcome") != "ladder" and not r.get("by_profile")),
            n_split=sum(1 for r in log if r.get("outcome") == "split"),
            n_candidates=sum(1 for r in log if r.get("outcome") == "candidate"))
    result.timings["isobaric_s"] = time.perf_counter() - t0
    return out


def _trim_forms(all_species, result, region_names) -> dict:
    """:func:`lcmsdeconv.features.isobaric.trim_untracked_forms` on the run's species: the
    columns tested and trimmed, one record per trimmed column (the species' id and mass, the
    form, its share of the species' core, its amount before and the amount taken out, the
    bands)."""
    from .features.isobaric import trim_untracked_forms

    t0 = time.perf_counter()
    recs = trim_untracked_forms(all_species, names=region_names)
    cut = [r for r in recs if r.get("outcome") == "trimmed"]
    result.timings["form_trim_s"] = time.perf_counter() - t0
    return {"n_tested": sum(1 for r in recs if r.get("form") is not None),
            "n_trimmed": len(cut),
            "forms": [{"species": int(r["parent"].id), "mass": float(r["parent"].mass),
                       "form": r["form"], "share": float(r["share"]),
                       "amount_before": float(r["amount_before"]),
                       "amount_removed": float(r["amount_removed"]),
                       "bands": [dict(b) for b in r["bands"]]} for r in cut]}


#: how far an envelope's tallest isotope lies from its average mass, at most, in envelope sigmas,
#: where the band reader looks for it (each charge state's window)
READER_WINDOW_SIGMAS = 0.5
#: the most positions of a spectrum the confirmation's chance level is read at (on a regular
#: stride), and the fewest it needs
CHANCE_MAX_POSITIONS = 4000
CHANCE_MIN_POSITIONS = 300
#: positions x avoided envelopes compared at once (memory)
CHANCE_CHUNK = 1 << 21


def _height_null(mz: np.ndarray, inten: np.ndarray, half: float, avoid: np.ndarray,
                 max_positions: int = CHANCE_MAX_POSITIONS) -> np.ndarray:
    """The band reader's height statistic (the tallest point within ``half`` of a position less
    the median of the points within three times ``half``) at positions ``2 half`` apart over the
    spectrum (``mz`` sorted; at most ``max_positions`` of them, on a regular stride), leaving
    out the positions whose surroundings reach an interval of ``avoid`` (rows ``(lo, hi)``) and
    those whose window holds no point: what the statistic reads where no envelope was looked
    for."""
    if mz.size < 8 or not half > 0:
        return np.empty(0)
    k_n = int((mz[-1] - mz[0]) // (2.0 * half))
    if k_n < 4:
        return np.empty(0)
    edges = np.searchsorted(mz, mz[0] + 2.0 * half * np.arange(k_n + 1))
    pos = np.arange(1, k_n - 1)  # a window's surroundings are the segments either side of it
    centre = mz[0] + 2.0 * half * pos + half
    if avoid.size:
        mid = 0.5 * (avoid[:, 0] + avoid[:, 1])
        reach = 3.0 * half + 0.5 * (avoid[:, 1] - avoid[:, 0])
        keep = np.ones(centre.size, dtype=bool)
        step = max(1, CHANCE_CHUNK // max(centre.size, 1))  # a crowded run lists many envelopes
        for a in range(0, mid.size, step):
            near = np.abs(centre[:, None] - mid[None, a:a + step])
            keep &= ~np.any(near < reach[None, a:a + step], axis=1)
        pos, centre = pos[keep], centre[keep]
    pos = pos[edges[pos + 1] > edges[pos]]
    if pos.size > max_positions:
        pos = pos[np.linspace(0, pos.size - 1, max_positions).round().astype(int)]
    if not pos.size:
        return np.empty(0)
    top = np.maximum.reduceat(inten, edges[:-1].clip(0, inten.size - 1))[pos]
    lo, hi = edges[pos - 1], edges[pos + 2]
    width = int((hi - lo).max())
    idx = lo[:, None] + np.arange(width)[None, :]
    vals = np.where(idx < hi[:, None], inten[np.minimum(idx, inten.size - 1)], np.nan)
    return top - np.nanmedian(vals, axis=1)


def _band_reader(run: Run, instrument, steps: dict[str, float]):
    """``read(parent, mass, band, listed, share=None)`` for
    :func:`lcmsdeconv.features.isobaric.split_isobaric_forms`: on the scans of the time ``band``
    summed (each band's sum made once), with the parent's charge states,

    - ``"mass"``: the average mass read at ``mass`` (:func:`lcmsdeconv.deconv.refine._refine_mass`,
      each charge state's envelope located within one envelope width), or None. A species split
      off an adduct form was read with that form's template, which can lie a dalton or two off
      its own envelope;
    - ``"lighter"``: (label, lighter mass, height ratio) where an envelope one or two adduct steps
      lighter (``steps``: name -> average-mass shift) is present on as many charge states and at
      least as tall, and no listed envelope (``listed``: ``(mass, charge states, species id)`` of
      the species eluting there, of their adduct columns and of the species marked as their
      forms) lies within three envelope sigmas of it: the excess is then that unlisted species'
      adduct form (a base form is the strongest member of its ladder - the rule
      :func:`lcmsdeconv.deconv.refine._recenter_base` walks by), else None;
    - ``"confirm"``: the charge states on which the summed spectrum shows ions at the mass read
      above what the parent's form predicts there (its base form's height on that charge state
      times ``share``, the share of its base form the parent's profile predicts for the form
      over the band; each height the tallest point of the envelope's window above the median of
      its surroundings, so that a baseline counts in neither), by the state's chance level and
      by :data:`lcmsdeconv.features.isobaric.CONFIRM_REL` of that prediction. The chance level
      is :data:`lcmsdeconv.features.isobaric.CONFIRM_FACTOR` times the
      :data:`lcmsdeconv.features.isobaric.CONFIRM_QUANTILE` quantile of the same height
      statistic, with the state's window, at positions of the summed spectrum off the listed
      envelopes (:func:`_height_null`): the parent's (its base form, its adduct columns and the
      masses read, at its charge states) and the co-eluting species' (``listed``, at their own
      charge states, but those within three envelope sigmas of the mass asked or read, which
      are the test's own). Pure noise passes it on about one state in 1000; on a crowded
      spectrum, ions no list holds raise it. A charge state whose window a co-eluting listed
      envelope overlaps (2.5 envelope sigmas either side) is not counted: those ions are that
      species'. ``{"charges", "n", "expected", "level", "overlapped"}``: ``expected`` the
      states on which the form's prediction itself stands above the chance level (a species
      holding at least as much of the band as the form shows its ions there too), ``level``
      each state's reading less the prediction over its chance level, ``overlapped`` the states
      not counted. A real species shows its ions on all its charge states together; another
      envelope overlapping one state does not."""
    from .chem.adducts import AdductState, carrier_mass
    from .chem.instrument import estimate_noise_sigma
    from .core.model import Component
    from .deconv.decode import envelope_geometry
    from .deconv.refine import _refine_mass
    from .features.isobaric import CONFIRM_FACTOR, CONFIRM_QUANTILE, CONFIRM_REL

    res = float(instrument.resolving_power(1000.0)) if instrument is not None else 30000.0
    cache: dict = {}

    def summed(polarity, band):
        key = (polarity, round(float(band[0]), 6), round(float(band[1]), 6))
        if key not in cache:
            frames = run.frames(polarity, band)
            if not frames:
                cache[key] = None
            else:
                sp = run.sum_frames(frames)
                order = np.argsort(sp.mz)
                mz = np.asarray(sp.mz, dtype=float)[order]
                inten = np.clip(np.asarray(sp.intensity, dtype=float)[order], 0.0, None)
                cache[key] = (mz, inten, estimate_noise_sigma(inten)) if mz.size else None
        return cache[key]

    def window(mass, z, cls, polarity):
        """The centre and half-width (m/z) of the envelope's window at charge ``z``."""
        env_sigma, offset = envelope_geometry(mass, cls)
        c = (mass + offset + z * carrier_mass(polarity)) / z
        return c, max(READER_WINDOW_SIGMAS * env_sigma / z, c / max(res, 1.0))

    def height(mz, inten, mass, z, cls, polarity, local=False):
        """The tallest point of the envelope's window at charge ``z`` (above the median of the
        window's surroundings, with ``local``)."""
        c, half = window(mass, z, cls, polarity)
        lo, hi = np.searchsorted(mz, [c - half, c + half])
        if hi <= lo:
            return 0.0
        h = float(inten[lo:hi].max())
        if local:
            a, b = np.searchsorted(mz, [c - 3.0 * half, c + 3.0 * half])
            h -= float(np.median(inten[a:b])) if b > a else 0.0
        return h

    def heights(mz, inten, mass, charges, cls, polarity, thr):
        hits, total = 0, 0.0
        for z in charges:
            h = height(mz, inten, mass, z, cls, polarity)
            if h > thr:
                hits += 1
                total += h
        return hits, total

    def read(parent: Species, m: float, band, listed=(), share=None) -> dict:
        out = {"mass": None, "lighter": None,
               "confirm": {"charges": [], "n": 0, "expected": [], "level": {}, "overlapped": []}}
        got = summed(parent.polarity, band) if parent.charges else None
        if got is None:
            return out
        mz, inten, noise = got
        cls = parent.compound_class
        env_sigma, _off = envelope_geometry(m, cls)
        width = 2.354820045 * float(np.sqrt(env_sigma ** 2
                                            + (m / max(res, 1.0) / 2.354820045) ** 2))
        comp = Component(mass=m, intensity=1.0, charges=dict(parent.charges), compound_class=cls)
        _refine_mass(comp, mz, inten, parent.polarity, tol_ppm=width / m * 1e6, resolution=res)
        m2 = float(comp.mass) if abs(comp.mass - m) <= width else m
        out["mass"] = m2 if abs(comp.mass - m) <= width else None
        zs = [z for z, _v in sorted(parent.charges.items(), key=lambda kv: -kv[1])[:12]]
        # the confirmation: the ions at the mass read, less the parent's form predicted there,
        # against the chance level of the reading off the envelopes the species list holds
        if share is not None:
            over = float(np.exp(-0.5 * ((m2 - m) / max(env_sigma, 1e-9)) ** 2))
            own = {float(parent.mass), float(m), m2} | {
                float(parent.mass) + AdductState.from_label(lab).avg_mass
                for lab, y in (parent.adduct_intensity or {}).items()
                if lab != "base" and float(np.max(y, initial=0.0)) > 0}

            def extent(mass_o, z_o):  # an envelope's extent, 2.5 sigmas either side
                sig_o = envelope_geometry(mass_o, cls)[0]
                c_o, _h = window(mass_o, z_o, cls, parent.polarity)
                return c_o - 2.5 * sig_o / z_o, c_o + 2.5 * sig_o / z_o

            spans = [extent(mass_o, z) for mass_o in own for z in parent.charges]
            # the co-eluting species' envelopes (their adduct columns, the species marked as
            # their forms), at their own charge states: their ions are no evidence for the
            # excess, so the chance level is read off them too and a state whose window one of
            # them overlaps is not counted; those within three envelope sigmas of the mass asked
            # or read are the test's own
            other = np.asarray([extent(mass_o, int(z_o)) for mass_o, zs_o, qid in listed
                                if qid != parent.id and abs(mass_o - m) > 3.0 * env_sigma
                                and abs(mass_o - m2) > 3.0 * env_sigma
                                for z_o in zs_o if int(z_o) > 0],
                               dtype=float).reshape(-1, 2)
            avoid = np.concatenate([np.asarray(spans, dtype=float).reshape(-1, 2), other])
            level, ok, expected, overlapped = {}, [], [], []
            for z in zs:  # heights above their surroundings: a baseline is no species
                c, half = window(m2, z, cls, parent.polarity)
                if np.any((other[:, 0] < c + half) & (other[:, 1] > c - half)):
                    overlapped.append(int(z))
                    continue
                null = _height_null(mz, inten, half, avoid)
                if null.size < CHANCE_MIN_POSITIONS:
                    continue
                thr = CONFIRM_FACTOR * float(np.quantile(null, CONFIRM_QUANTILE))
                if not thr > 0:
                    continue
                hb = height(mz, inten, parent.mass, z, cls, parent.polarity, local=True)
                hc = height(mz, inten, m2, z, cls, parent.polarity, local=True)
                pred = max(share * hb * over, 0.0)
                level[int(z)] = (hc - pred) / thr
                if pred >= thr:
                    expected.append(int(z))
                # above the chance level, and by a part of the parent's form there: the band is
                # where the excess holds at least half the form's reading, so a species' ions
                # stand at least as high as the form's on its charge states; a strong form
                # predicted a few percent low stands far above the chance level
                if hc - pred >= thr and hc - pred >= CONFIRM_REL * pred:
                    ok.append(int(z))
            out["confirm"] = {"charges": ok, "n": len(ok), "expected": expected, "level": level,
                              "overlapped": overlapped}
        thr = 3.0 * noise
        hits0, h0 = heights(mz, inten, m2, zs, cls, parent.polarity, thr)
        if hits0 < 2 or h0 <= 0:
            return out
        best = None
        for lab, d in steps.items():
            for n_ in (1, 2):
                ml = m2 - n_ * d
                if ml <= 0 or any(abs(ml - x[0]) <= 3.0 * env_sigma for x in listed):
                    continue
                hits, h = heights(mz, inten, ml, zs, cls, parent.polarity, thr)
                if (hits >= max(2, int(round(0.6 * hits0))) and h >= h0
                        and (best is None or h > best[2] * h0)):
                    best = (f"+{n_ if n_ > 1 else ''}{lab}", ml, h / h0)
        out["lighter"] = best
        return out

    return read


def _same_molecule(run: Run, instrument, compound_class: str, min_margin: float = 0.02,
                   max_charges: int = 3):
    """``same(a, band_a, b, band_b)``: whether species ``a``, read in the scans of the time band
    ``band_a``, and ``b``, read in those of ``band_b``, are one molecule by their resolved
    isotopes: the class's pattern fits both best on one tooth of the isotope comb
    (:func:`lcmsdeconv.deconv.refine.tooth_position`, over ``b``'s strongest charge states),
    each better than one tooth away by ``min_margin``: then the average mass ``b``'s band puts the
    molecule at, else None. Where the isotopes are not resolved, a band holds no signal or a fit
    is no better than its neighbouring tooth, the answer is no."""
    from .deconv.refine import tooth_position

    def same(a: Species, band_a, b: Species, band_b) -> float | None:
        if instrument is None:
            return None
        zs = [z for z, v in sorted(b.charges.items(), key=lambda kv: -kv[1]) if v > 0][:max_charges]
        cls = b.compound_class or a.compound_class or compound_class
        if not zs or not cls or cls == "auto":
            return None
        m = 0.5 * (a.mass + b.mass)
        ta = tooth_position(m, zs, run.frames(a.polarity, band_a), instrument, cls)
        tb = tooth_position(m, zs, run.frames(b.polarity, band_b), instrument, cls)
        if ta is None or tb is None or min(ta[1], tb[1]) < min_margin:
            return None
        return tb[0] if abs(ta[0] - tb[0]) <= 0.5 else None

    return same


def _drop_flat_species(species, bank, run, region, polarity, method, context_min: float = 0.3):
    """Drop species whose trace, seen with some chromatographic context, does not fall away.

    Chemical background stays up across the whole run; a real species elutes. Judging that
    inside one region fails when a broad band is split into several regions, because the trace
    then stays up at both edges of each. The trace is therefore extended by one region width
    (at least ``context_min``) of quantified frames on either side before testing.
    """
    width = max(region.end - region.start, context_min)
    before = run.frames(polarity, (region.start - width, region.start - 1e-9))
    after = run.frames(polarity, (region.end + 1e-9, region.end + width))
    if not before and not after:
        return species
    ctx_before = [bank.quantify(f) for f in before]
    ctx_after = [bank.quantify(f) for f in after]
    tol_ppm, tol_da = method.linking.mass_tolerance_ppm, method.linking.mass_tolerance_da

    def amount(fr, mass):
        return sum(c.intensity for c in fr.components
                   if abs(c.mass - mass) <= max(mass * tol_ppm * 1e-6, tol_da))

    kept = []
    for s in species:
        trace = np.concatenate([[amount(fr, s.mass) for fr in ctx_before], s.intensity,
                                [amount(fr, s.mass) for fr in ctx_after]])
        if trace.size > 6 * method.linking.min_frames and _is_flat(trace, method.linking.noise_peak_ratio):
            continue
        kept.append(s)
    return kept
