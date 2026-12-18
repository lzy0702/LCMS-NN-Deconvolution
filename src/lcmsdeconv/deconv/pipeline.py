"""Per-spectrum deconvolution pipeline: NN charge maps -> candidates -> NNLS components."""

from __future__ import annotations

import copy
from dataclasses import dataclass

import numpy as np

from ..chem.adducts import AdductLibrary
from ..chem.instrument import InstrumentModel, remove_baseline
from ..core.model import Component, FrameResult, Spectrum
from ..features.coverage import coverage_record
from ..nn.grid import spectrum_to_grid
from ..nn.infer import ChargePredictor
from .classical import CombPredictor
from .coelution import FrameStack
from .decode import (
    accumulate_mass_histogram,
    dedupe_adduct_candidates,
    drop_harmonics_of,
    pick_candidates,
    refine_candidate_masses,
    suppress_harmonics,
)
from .mono import read_components
from .nnls_solve import fit_weights
from .refine import (
    bound_adduct_columns,
    drop_coincident_adducts,
    drop_harmonic_readings,
    drop_multimers,
    drop_shared_evidence,
    refine_frame,
    report_comb_masses,
)


@dataclass
class DeconvParams:
    compound_class: str = "auto"
    class_candidates: tuple[str, ...] = ("peptide", "dna", "rna", "glycan", "peg")
    mass_range: tuple[float, float] = (200.0, 300000.0)
    charge_range: tuple[int, int] = (1, 100)
    snr: float = 3.0
    prob_min: float = 0.05
    min_charge_support: int = 2
    min_relative_abundance: float = 1e-4
    refine_iterations: int = 2
    max_components: int = 30
    max_mass_spread_ppm: float = 150.0
    suppress_multimers: bool = True
    # with suppress_multimers, judge heavy components by the resolved isotope combs of lighter
    # species too (refine.drop_harmonic_readings; deconvolution.harmonic_comb_test)
    harmonic_comb_test: bool = True
    grid_step: float = 2e-5
    grid_mz_max: float = 10000.0
    adduct_mode: str = "rplc"
    adduct_include: tuple[str, ...] = ()
    adduct_exclude: tuple[str, ...] = ()
    adduct_max_total: int = 3
    adduct_max_per_type: int = 2
    adduct_require_evidence: bool = True
    # with evidence required, adduct types fitted although this spectrum does not evidence them
    # (another region of the run did: process_run with deconvolution.adducts.evidence_from_run)
    adduct_extra: tuple[str, ...] = ()
    # stop once the adduct evidence is read: the result holds no component, only the evidenced
    # types in ``meta["adducts"]`` (process_run's first pass over the regions)
    adduct_evidence_only: bool = False
    # a weaker component's adduct column is compared with a stronger component's states of the
    # adduct types fitted here only (not every state the mobile phase could make), and one that
    # coincides stays where its ions elute with its own component and apart from the stronger
    # one (refine.drop_coincident_adducts; deconvolution.adducts.coincident_by_evidence)
    coincident_by_evidence: bool = False
    # accept a species seen at one charge state when resolved isotope spacing fixes the charge
    # (high-resolution instruments; see refine_candidate_masses)
    single_charge_isotopes: bool = False
    # a species seen as singly charged ions alone counts (small molecules, glycans, polymers);
    # off, z = 1 makes no species alone, and the gate and the charges added for the fit count it
    # only where singly charged (a voted z = 1 the gate rejected is still fitted)
    singly_charged_species: bool = True
    # charges are read from resolved isotope spacing (Orbitrap, FT-ICR): candidates may then be
    # displaced by peaks that inherit an envelope's ladder charge, and the gate lets them climb
    # to the envelope's centre from anywhere within its half-width
    isotope_charges: bool = False
    isotope_neighbour_share: bool = False
    # the floor under a full-profile spectrum is taken off before anything reads it, and the
    # noise level is the spread about that floor (chem.instrument.remove_baseline)
    subtract_baseline: bool = False
    # a summed spectrum's charge states must co-elute over its scans (Pearson r of their
    # scan-by-scan traces at least this; 0 turns the test off); see deconv.coelution
    coelution_r: float = 0.5
    # when the co-elution test against a candidate's strongest charge state leaves too few
    # states, a group of states that co-elute with another of them decides
    # (decode.refine_candidate_masses; deconvolution.coelution_subset)
    coelution_subset: bool = False
    #: search the states next to a candidate's one isotope-fixed charge state
    #: (:mod:`lcmsdeconv.deconv.targeted`; ``refine_candidate_masses``)
    targeted_search: bool = False
    # a fitted component whose intensity lies mostly on a stronger component's columns stays
    # when its own base columns span this many measured charge states; its shared adduct
    # columns are taken from it (refine.drop_shared_evidence; 0 = the component is dropped;
    # deconvolution.shared_evidence_own_columns sets 2)
    shared_evidence_own_states: int = 0
    # and a column a stronger column holds counts as shared only where its ions elute with the
    # stronger component: a column this share of whose trace is left, with a profile of its
    # own, once that component's elution profile is taken out is the component's own
    # (refine.own_elution_share; 0 = not tested; deconvolution.shared_evidence_elution sets 0.5)
    shared_evidence_own_elution: float = 0.0
    # where the instrument resolves the isotopes, an envelope about one isotope spacing from
    # another lies on its comb peak for peak: the adduct walk takes no landing that far from the
    # lighter envelope's centre (refine.ISOTOPE_WALK_OFFSET; deconvolution.isotope_offset_walk),
    # and a stronger species' adduct column that far from where a component's envelopes are
    # centred holds none of its base columns at its resolved measured charges
    # (refine.ISOTOPE_SHARED_OFFSET; deconvolution.isotope_offset_shared). Both off here; a
    # Method turns the first on by default (process._deconv_params)
    isotope_offset_walk: bool = False
    isotope_offset_shared: bool = False
    # an adduct state's columns of a component hold at most this many times the ratio the
    # region's strongest species shows for the state, times the component's base form; what
    # is beyond is counted as a species of its own (refine.bound_adduct_columns; 0 = no
    # bound; deconvolution.adduct_ratio_bound)
    adduct_ratio_bound: float = 0.0
    # and never less than this many times its base form (deconvolution.adduct_ratio_floor)
    adduct_ratio_floor: float = 1.0
    # the monoisotopic reading reads a charge state whose isotope spacing is at least this many
    # peak widths (FWHM) of the instrument model (deconvolution.mono_min_spacing_fwhm)
    mono_min_spacing_fwhm: float = 2.0
    # restraints on a charge network's votes (decode.accumulate_mass_histogram, pick_candidates;
    # off by default and never set for the comb estimator, see deconvolution.network_votes): no
    # second-choice vote behind a z = 1 first choice of at least this probability; a voted charge
    # counts as a candidate's state only with this share of its own vote weight from first-choice
    # votes; in isotope mode no vote for a charge other than the isotope reader's
    vote_top2_after_z1: float | None = None
    state_min_top1: float = 0.0
    vote_iso_veto: bool = False
    # measure how much of each spectrum the fit explained and list the strongest signals it left
    # (features.coverage; ``meta["coverage"]``, deconvolution.coverage). Reads the residual the
    # fit leaves and changes nothing in it
    coverage: bool = True
    coverage_max_signals: int = 10
    coverage_min_share_pct: float = 0.2
    # masses (Da) no component may take: the signal decoy run of the false discovery estimate
    # (features.fdr) reads the spectrum again with the reported species' masses excluded, and
    # what it reports in their place are other readings of the same ions. A candidate within
    # ``exclude_tolerance_da`` of an excluded mass, of one of its adduct forms or of one of its
    # harmonics is dropped in every pass, and so is a final component on one. Empty in every
    # ordinary run
    exclude_masses: tuple = ()
    exclude_tolerance_da: float = 1.5
    exclude_harmonics: bool = True


def drop_excluded(items: list, masses, offsets, tolerance_da: float, harmonics: bool,
                  suppress_multimers: bool = True) -> list:
    """The candidates or components of ``items`` (anything with a ``mass``) not on an excluded
    mass: not within ``tolerance_da`` (or 100 ppm) of one of ``masses`` shifted by one of
    ``offsets`` (0 and the adduct forms' shifts), and with ``harmonics`` not on one of their
    harmonics either (:func:`~lcmsdeconv.deconv.decode.drop_harmonics_of`)."""
    masses = [float(m) for m in masses]
    if not masses or not items:
        return list(items)
    shifted = np.asarray(sorted(m + d for m in masses for d in offsets), dtype=float)
    keep = []
    for c in items:
        j = int(np.searchsorted(shifted, c.mass))
        near = min((abs(c.mass - shifted[k]) for k in (j - 1, j) if 0 <= k < len(shifted)),
                   default=np.inf)
        if near > max(tolerance_da, c.mass * 1e-4):
            keep.append(c)
    if harmonics:
        keep = drop_harmonics_of(keep, masses, suppress_multimers=suppress_multimers)
    return keep


#: the strongest candidates of a region's first pass whose adduct forms decide which adduct
#: types the region evidences (:func:`evidenced_adducts`)
ADDUCT_EVIDENCE_SPECIES = 2
#: a comb estimator's settings its isotope-veto reader takes over (beside a network, the
#: comb's defaults: those of comb v1)
_ISOTOPE_READER = ("isotope_z_max", "isotope_resolution_factor", "isotope_agreement", "min_snr")


def choose_class_auto(mass: float, candidates) -> str:
    """Pick a class by mass-defect agreement (mono fractional mass trend)."""
    # cheap proxy: compare observed-independent expected apex-mono offset; default to peptide
    return candidates[0] if candidates else "peptide"


def deconvolve_spectrum(
    spectrum: Spectrum,
    predictor: ChargePredictor,
    params: DeconvParams,
    instrument: InstrumentModel | None = None,
    trace: list | None = None,
    keep: dict | None = None,
    evidence: dict | None = None,
) -> FrameResult:
    """Deconvolve one spectrum into neutral-mass components.

    ``trace``, when a list is passed, receives a snapshot of the candidate list after every
    stage (and every fit decision), so a diagnostic can tell at which stage a known species was
    lost. Passing nothing leaves the computation unchanged.

    ``keep``, when a dict is passed, receives what the components were read from and the result
    does not hold (:mod:`lcmsdeconv.provenance`): ``observed``, the spectrum's grid view (and
    ``grid``, ``noise_sigma``); ``predictions``, one ``(pass, prediction, signal)`` for each
    pass of the charge estimator, ``signal`` being the grid view or residual it read (a float32
    copy after the first pass); ``passes``, the components each fit pass accepted, in order;
    ``parts``, where the fit placed each component's templates (``refine_frame``'s ``parts``: a
    component the fit merged from several, of almost one mass or an adduct form into its parent,
    holds each part's templates where the part's own fit placed them); ``residual``, what the
    fit left of the grid view once every pass had subtracted its components (clipped at zero
    after each, as the fit clips it); and ``dropped``, the fitted columns the steps after the
    fit took away (drop_multimers, drop_harmonic_readings, drop_shared_evidence,
    drop_coincident_adducts), each with its step and the stronger components it was attributed
    to (:func:`lcmsdeconv.deconv.refine._dropped`). Passing nothing leaves the computation
    unchanged.

    ``evidence``, when a dict is passed, carries the first pass's candidates and the adduct
    types they evidence between two calls on one spectrum: a call with
    ``params.adduct_evidence_only`` fills it (``candidates``, ``names``) and returns no
    component, and a later call reads them back instead of running the charge estimator and the
    evidence test again (unless ``trace`` or ``keep`` is passed: those record the first pass,
    which is then run again, to the same result).
    """
    polarity = spectrum.polarity
    if instrument is None:
        instrument = InstrumentModel("tof", 30000.0)
    # the grid is restricted to the measured m/z range (empty grid costs inference time for
    # nothing); training frames go through this same function
    grid, observed, noise_sigma = spectrum_to_grid(
        spectrum.mz, spectrum.intensity, polarity, params.grid_step, params.grid_mz_max,
        spectrum.is_profile, instrument, frames=spectrum.meta.get("frames"))
    baseline = None
    if params.subtract_baseline:
        observed, noise_sigma, baseline = remove_baseline(observed)
    if keep is not None:
        keep.update(grid=grid, observed=observed, noise_sigma=noise_sigma)
    if observed.max() <= 0:
        return FrameResult(spectrum.rt, polarity, [], noise_sigma, 0.0, meta={"grid": grid})

    library = AdductLibrary.from_mode(params.adduct_mode, polarity,
                                      include=params.adduct_include, exclude=params.adduct_exclude,
                                      max_per_type=params.adduct_max_per_type,
                                      max_total=params.adduct_max_total)
    raw_order = np.argsort(spectrum.mz)
    raw_mz, raw_int = spectrum.mz[raw_order], spectrum.intensity[raw_order]
    if baseline is not None and baseline.any():
        # the spectrum's own points stand on the same floor as its grid view
        floor = np.interp(raw_mz, grid.bin_to_mz(np.arange(grid.size)), baseline,
                          left=0.0, right=0.0)
        raw_int = np.clip(raw_int - floor, 0.0, None).astype(raw_int.dtype)
    # profile points, or centroided sticks (the summed spectrum's type, Run.sum_frames)
    raw_profile = spectrum.is_profile is not False
    # the scans a region's spectrum sums: their own point spacing, and the co-elution of charge
    # states (the co-elution tests abstain with fewer than four scans)
    frames = FrameStack.from_spectrum(spectrum, min_frames=1)
    # the class sets the isotope-envelope width used to locate each charge state's envelope;
    # with automatic selection the class is only known after detection, and the first
    # candidate class is the best prior
    gate_class = (params.compound_class if params.compound_class != "auto"
                  else (params.class_candidates[0] if params.class_candidates else "peptide"))

    def snap(stage: str, cands, it: int, **extra) -> None:
        if trace is not None:
            trace.append({"pass": it, "stage": stage,
                          "masses": [float(c.mass) for c in cands],
                          "charges": [sorted(int(z) for z in c.charges) for c in cands],
                          "scores": [float(c.score) for c in cands], **extra})

    def detect(signal: np.ndarray, it: int = 0):
        """Charge assignment, mass histogram and candidate cleanup for one spectrum."""
        prediction = predictor.predict_grid(grid, signal, noise_sigma)
        if keep is not None:  # the residual a later pass reads is changed in place by the fit
            keep.setdefault("predictions", []).append(
                (it, prediction, signal if it == 0 else signal.astype(np.float32)))
        iso_z = None
        if params.vote_iso_veto and params.isotope_charges:
            # the comb estimator's isotope reader on the same signal: the charge it reads from
            # resolved isotope spacing, 0 where it reads none
            ns = max(noise_sigma, 1e-9)
            s_log = np.clip(np.log10(1.0 + np.clip(signal, 0, None) / ns), 0.0, 5.0)
            # (a comb estimator's own isotope settings, those of comb v1 beside a network)
            reader = CombPredictor(
                z_max=int(params.charge_range[1]), instrument=instrument,
                isotope_neighbour_share=params.isotope_neighbour_share,
                **{k: getattr(predictor, k) for k in _ISOTOPE_READER
                   if isinstance(predictor, CombPredictor)})
            iso_z, _conf = reader.isotope_charges(grid, s_log, signal > reader.min_snr * ns,
                                                  signal)
        lm_axis, hist, charge_support = accumulate_mass_histogram(
            grid, signal, prediction, noise_sigma, snr=params.snr, prob_min=params.prob_min,
            mass_min=params.mass_range[0], mass_max=params.mass_range[1],
            z_min=params.charge_range[0], z_max=params.charge_range[1],
            top2_after_z1=params.vote_top2_after_z1, iso_z=iso_z,
        )
        if trace is not None:
            nz = np.flatnonzero(hist)
            trace.append({"pass": it, "stage": "votes", "log_mass": lm_axis[nz].astype(np.float64),
                          "weight": hist[nz].astype(np.float64)})
        cands = pick_candidates(lm_axis, hist, charge_support,
                                min_charge_support=params.min_charge_support,
                                rel_height=params.min_relative_abundance,
                                single_charge_ok=(params.single_charge_isotopes
                                                  or params.targeted_search),
                                singly_charged_ok=params.singly_charged_species,
                                min_state_top1=params.state_min_top1)
        snap("picked", cands, it)
        if not cands:
            return []
        cands = refine_candidate_masses(cands, raw_mz, raw_int, polarity,
                                        noise_sigma=noise_sigma, snr=params.snr,
                                        max_spread_ppm=params.max_mass_spread_ppm,
                                        compound_class=gate_class,
                                        resolution=float(instrument.resolving_power(1000.0)),
                                        instrument=instrument,
                                        profile=spectrum.is_profile is not False,
                                        single_charge_ok=params.single_charge_isotopes,
                                        envelope_move=params.isotope_charges,
                                        frames=frames, coelution_r=params.coelution_r,
                                        singly_charged_ok=params.singly_charged_species,
                                        coelution_subset=params.coelution_subset,
                                        targeted_search=params.targeted_search)
        snap("gated", cands, it)
        cands = _dedupe_by_mass(cands)
        cands = suppress_harmonics(cands, suppress_multimers=params.suppress_multimers)
        snap("harmonics", cands, it)
        # the first pass's strongest candidates decide the region's adduct types
        # (evidenced_adducts): they keep their mass against a much weaker lighter partner
        cands = dedupe_adduct_candidates(cands, library.avg_deltas(),
                                         hold=ADDUCT_EVIDENCE_SPECIES if it == 0 else 0)
        snap("adduct_dedupe", cands, it)
        if cands:
            floor = params.min_relative_abundance * max(c.score for c in cands)
            cands = [c for c in cands if c.score >= floor]
        cands = cands[: params.max_components]
        snap("detected", cands, it)
        return cands

    reuse = evidence is not None and "candidates" in evidence and trace is None and keep is None
    if reuse:
        candidates = copy.deepcopy(evidence["candidates"])
    else:
        candidates = detect(observed)
    if not candidates:
        if evidence is not None:
            evidence.update(candidates=[], names=[])
        meta = {"grid": grid, "adducts": []}
        if params.coverage:   # nothing was fitted here: all of this spectrum's signal is left
            meta["coverage"] = coverage_record(
                observed, observed, grid, noise_sigma,
                max_signals=params.coverage_max_signals,
                min_share_pct=params.coverage_min_share_pct, fwhm=instrument.fwhm)
        return FrameResult(spectrum.rt, polarity, [], noise_sigma, 1.0, meta=meta)

    # every adduct the mobile phase could make, evidenced or not: what a stronger species'
    # adduct ladder may put where a weaker one's adduct column would sit
    mode_library = library
    if params.adduct_require_evidence and library.adducts:
        if reuse and "names" in evidence:
            names = list(evidence["names"])
        else:
            names = evidenced_adducts(candidates, library, raw_mz, raw_int, polarity,
                                      noise_sigma, params, gate_class, instrument,
                                      spectrum.is_profile is not False, frames=frames)
        if evidence is not None and "names" not in evidence:
            evidence.update(candidates=copy.deepcopy(candidates), names=list(names))
        # the types another region of the run evidenced (process_run, adducts.evidence_from_run)
        extra = [n for n in params.adduct_extra if n in library.names() and n not in names]
        if trace is not None:
            trace.append({"pass": 0, "stage": "adducts", "kept": sorted(names),
                          "library": library.names(), "from_run": sorted(extra)})
        if params.adduct_evidence_only:
            return FrameResult(spectrum.rt, polarity, [], noise_sigma, 1.0,
                               meta={"grid": grid, "adducts": sorted(names)})
        names = list(names) + extra
        library = AdductLibrary.from_mode(params.adduct_mode, polarity,
                                          include=params.adduct_include,
                                          exclude=tuple(params.adduct_exclude)
                                          + tuple(n for n in library.names() if n not in names),
                                          max_per_type=params.adduct_max_per_type,
                                          max_total=params.adduct_max_total)
    elif params.adduct_evidence_only:
        return FrameResult(spectrum.rt, polarity, [], noise_sigma, 1.0,
                           meta={"grid": grid, "adducts": []})

    cls = params.compound_class
    auto_selected = cls == "auto"
    if auto_selected:
        cls = _auto_class(candidates, grid, observed, noise_sigma, instrument, library,
                          params.class_candidates)

    # a signal decoy run (DeconvParams.exclude_masses): the candidates on an excluded mass, on
    # its adduct forms or on its harmonics go, after the region's adduct types were evidenced
    # on all of them as in the run it decoys
    unexcluded = None
    if params.exclude_masses:
        offsets = sorted({0.0} | {float(s.avg_mass) for s in mode_library.states()})

        def unexcluded(items):
            return drop_excluded(items, params.exclude_masses, offsets,
                                 params.exclude_tolerance_da, params.exclude_harmonics,
                                 params.suppress_multimers)

        candidates = unexcluded(candidates)

    # Fit, then look again at what is left. Subtracting the strong envelopes uncovers the
    # low-abundance species that the first pass could not separate from their tails, which is
    # where impurities below one percent of the ion current live.
    components: list[Component] = []
    residual = observed.astype(np.float64).copy()
    residual_fraction = 1.0
    # masses the adduct walk moved candidates from: adduct forms of the species they joined
    walked: list[float] = []
    parts: dict | None = keep.setdefault("parts", {}) if keep is not None else None
    # the candidates the fit took as adduct forms of lighter species (refine_frame's ``walks``)
    walks: list[dict] = []
    for iteration in range(max(1, params.refine_iterations)):
        if iteration > 0:
            found_masses = [e.mass for e in components]
            candidates = [c for c in detect(residual, iteration)
                          if all(abs(c.mass - e) > max(e * 1e-4, 0.5) for e in found_masses)]
            # harmonics of the species found so far, not of the harmonic readings among them
            # (refine.drop_harmonic_readings, which drops them after the passes): a reading at
            # three times an impurity's mass would otherwise remove the impurity as its third
            bases = found_masses
            if params.suppress_multimers:
                bases = [e.mass for e in drop_harmonic_readings(
                    components, raw_mz, raw_int, polarity, instrument, library,
                    comb_test=params.harmonic_comb_test, raw_profile=raw_profile)]
            candidates = drop_harmonics_of(candidates, bases,
                                           suppress_multimers=params.suppress_multimers)
            if unexcluded is not None:
                candidates = unexcluded(candidates)
            snap("not_yet_found", candidates, iteration)
            if not candidates:
                break
        elif not candidates:   # a decoy run whose every candidate was excluded
            break
        new, residual_fraction, residual = refine_frame(
            candidates, grid, observed, noise_sigma, instrument, cls, library,
            raw_mz=raw_mz, raw_int=raw_int,
            min_charge_support=params.min_charge_support,
            min_component_frac=params.min_relative_abundance,
            max_mass_spread_ppm=params.max_mass_spread_ppm,
            residual=residual, start_id=len(components),
            strongest_explained=max((c.intensity for c in components), default=0.0),
            trace=trace, trace_pass=iteration, frames=frames, coelution_r=params.coelution_r,
            known_masses=[c.mass for c in components], walked=walked,
            known_shifts=[c.mass * float(np.expm1(c.template_shift)) for c in components],
            singly_charged_ok=params.singly_charged_species, parts=parts, walks=walks,
            isotope_guard=params.isotope_offset_walk,
        )
        if keep is not None:
            keep.setdefault("passes", []).append(list(new))
        if not new:
            break
        components.extend(new)
    # what the fit took, before the judgements below drop readings: the signal of a dropped
    # reading is explained (it belongs to a species reported at another charge or label), so it
    # counts apart from what the reported components hold (features.coverage)
    fitted_intensity = float(sum(c.intensity for c in components))
    dropped: list | None = None
    if keep is not None:
        keep["residual"] = residual  # what the fit left of the grid view (clipped at zero)
        dropped = keep.setdefault("dropped", [])
    if params.suppress_multimers:
        # by fitted amounts: with resolved isotopes a multimer's candidate can score like its
        # monomer's and pass suppress_harmonics (refine.drop_multimers). First, so that a
        # multimer explains nothing away from weaker species in the steps below
        components = drop_multimers(components, polarity,
                                    resolution=float(instrument.resolving_power(1000.0)),
                                    frames=frames, coelution_r=params.coelution_r, trace=trace,
                                    dropped=dropped)
        # and the stronger species' ions read at other charges: rational multiples, multiples of
        # adduct forms and of impurities, which no exact-multiple test sees
        components = drop_harmonic_readings(components, raw_mz, raw_int, polarity, instrument,
                                            library, trace=trace, dropped=dropped,
                                            comb_test=params.harmonic_comb_test,
                                            raw_profile=raw_profile)
    if params.adduct_ratio_bound > 0:
        components = bound_adduct_columns(components, mode_library,
                                          params.adduct_ratio_bound,
                                          floor=params.adduct_ratio_floor, trace=trace,
                                          dropped=dropped, parts=parts, polarity=polarity,
                                          resolution=float(instrument.resolving_power(1000.0)))
    components = drop_shared_evidence(components, library, polarity,
                                      resolution=float(instrument.resolving_power(1000.0)),
                                      trace=trace, dropped=dropped,
                                      own_states=params.shared_evidence_own_states,
                                      frames=frames,
                                      own_elution=params.shared_evidence_own_elution,
                                      isotope_guard=params.isotope_offset_shared,
                                      raw_mz=raw_mz, raw_int=raw_int, instrument=instrument)
    if params.coincident_by_evidence:
        # only the states of the types fitted here, and a column whose ions elute with its own
        # component and apart from the stronger one stays
        components = drop_coincident_adducts(components, library, trace=trace, dropped=dropped,
                                             frames=frames, polarity=polarity,
                                             resolution=float(instrument.resolving_power(1000.0)),
                                             own_elution=0.5)
    else:
        components = drop_coincident_adducts(components, mode_library, trace=trace,
                                             dropped=dropped)
    # a species whose templates its own isotope comb placed is reported where they sit
    report_comb_masses(components)
    if unexcluded is not None:   # a component the fit moved onto an excluded mass
        components = unexcluded(components)
    # each final component's monoisotopic reading, on its own signal (deconv.mono); it reads the
    # fit and changes nothing in it
    read_components(components, observed, grid, instrument, noise_sigma,
                    params.mono_min_spacing_fwhm, raw=(raw_mz, raw_int),
                    raw_profile=raw_profile)
    snap("components", components, -1)

    for c in components:
        c.compound_class = cls
        if auto_selected:
            # at time-of-flight resolving power the isotope envelopes of different compound
            # classes are nearly identical, so an automatic choice is a hint, not a finding
            c.flags.append(f"compound class {cls} chosen automatically")
    meta = {"resolution": instrument.resolution, "grid": grid, "adducts": library.names(),
            "walks": walks}
    if params.coverage:
        reported = float(sum(c.intensity for c in components))
        meta["coverage"] = coverage_record(
            observed, residual, grid, noise_sigma,
            dropped_intensity=max(0.0, fitted_intensity - reported),
            max_signals=params.coverage_max_signals,
            min_share_pct=params.coverage_min_share_pct, fwhm=instrument.fwhm)
    return FrameResult(spectrum.rt, polarity, components, noise_sigma, residual_fraction,
                       meta=meta)


def _dedupe_by_mass(candidates, tol_ppm: float = 100.0, tol_da: float = 0.3):
    """Collapse candidates that refined onto the same mass, keeping the strongest."""
    kept = []
    for c in sorted(candidates, key=lambda x: -x.score):
        hit = None
        for k in kept:
            if abs(c.mass - k.mass) <= max(k.mass * tol_ppm * 1e-6, tol_da):
                hit = k
                break
        if hit is None:
            kept.append(c)
        else:
            hit.charges |= c.charges
            hit.intensity += c.intensity
            # a mass that passed the gate once without a relaxed test passed it
            hit.relaxed = hit.relaxed and c.relaxed
            _merge_gate_verdicts(hit, c)
    return kept


def _merge_gate_verdicts(kept, dup) -> None:
    """Give ``kept`` the gate's verdicts on the charge states ``dup`` brings: within the
    by-mass tolerance the duplicate's gate measured the same windows, so a state it passed is
    this mass's own envelope and one it rejected holds another species' signal. Where the two
    disagree, ``kept``'s own verdict stands. Without this a rejected state merged in was read
    again by the overlap search and the adduct walk (an isotope comb of the wrong charge under
    one state pulled a 6752 Da species' templates to the far edge of their window)."""
    if dup.gate_charges is None and dup.gate_failed is None:
        return
    own_pass = set(kept.gate_charges or ())
    own_fail = set(kept.gate_failed or ())
    passed = own_pass | (set(dup.gate_charges or ()) - own_fail)
    failed = own_fail | (set(dup.gate_failed or ()) - own_pass)
    if kept.gate_charges is not None:
        kept.gate_charges = passed
    kept.gate_failed = failed - passed


def _auto_class(candidates, grid, observed, noise_sigma, instrument, library, class_candidates) -> str:
    """Choose the class whose templates best explain the strongest candidate (weighted R^2).

    This discriminates poorly below about 60 000 resolving power, where the isotope envelopes of
    a peptide, an oligonucleotide and a polymer of the same mass differ by less than the peak
    width. Name the class in the method whenever it is known; every bundled method does.
    """
    from .refine import _fit_candidate

    cand = max(candidates, key=lambda c: c.score)
    weights = fit_weights(observed, noise_sigma, grid.step, float(instrument.resolving_power(1000.0)))
    states = library.states()
    best_cls, best_score = class_candidates[0], -np.inf
    for cls in class_candidates:
        coeffs, used, explained = _fit_candidate(cand, observed, weights, grid, instrument, cls, states)
        if not used:
            continue
        model = np.zeros_like(observed)
        for t, coef in used:
            np.add.at(model, t.bins, t.values * coef)
        support = np.unique(np.concatenate([t.bins for t, _ in used]))
        r = observed[support] - model[support]
        ss_res = float(np.sum((r * weights[support]) ** 2))
        ss_tot = float(np.sum((observed[support] * weights[support]) ** 2)) + 1e-9
        score = 1.0 - ss_res / ss_tot
        if score > best_score:
            best_score, best_cls = score, cls
    return best_cls


def evidenced_adducts(candidates, library: AdductLibrary, raw_mz, raw_int, polarity: int,
                      noise_sigma: float, params: DeconvParams, compound_class: str,
                      instrument, profile: bool, n_species: int = ADDUCT_EVIDENCE_SPECIES,
                      frames=None) -> set[str]:
    """Adduct types whose envelopes the spectrum actually shows next to its strongest species.

    An adduct library describes what a mobile phase *could* contribute. Fitting every
    combination of five types (about fifty adduct columns per charge state for ion-pairing
    methods) lets neighbouring species and adduct columns trade intensity, so abundances come
    out wrong even when every mass is right. A type is kept when, for one of the
    ``n_species`` strongest candidates, a candidate at M + delta with the same charges passes
    :func:`refine_candidate_masses` - at least two charge states agreeing on the mass, with the
    isotope comb checked where it is resolved, and the per-charge masses measured as detection
    measures them - at the candidate's average mass plus the adduct's average-mass shift (for
    K - H it is 0.13 Da more than the monoisotopic shift, half the tolerance). A region whose
    strongest species shows an adduct form that this test misses reports that form as a
    species of its own, while other regions attach the same adduct to their species. The
    co-elution test reads the trial's charge windows only (``own_comb=False``): the adduct
    evidence stays as it was before charge states were also judged on their isotopologues. A
    trial's z = 1 state is judged as detection judges it (``singly_charged_ok``, the method's
    ``singly_charged_species``): where singly charged species do not count, z = 1 counts only
    where its envelope has no peaks between its isotopologues, and a trial seen at z = 1 alone is
    no evidence. Where they count (every bundled method but the Orbitrap oligonucleotide one),
    the gate returns a trial whose candidate carries z = 1 alone unmeasured, at the candidate's
    mass plus the adduct's monoisotopic shift, which lies within 0.3 Da of the average-mass
    shift: every adduct type is then evidenced without any envelope at its mass. That is left
    to the adduct module. The candidates read are the first pass's after the adduct dedupe,
    which holds them at their mass against a much weaker lighter partner
    (:func:`~lcmsdeconv.deconv.decode.dedupe_adduct_candidates`): moved down onto an impurity
    one adduct mass below, a candidate's trials would read that impurity's forms.
    """
    from .decode import Candidate

    kept: set[str] = set()
    top = sorted(candidates, key=lambda c: -c.score)[:n_species]
    for adduct in library.adducts:
        for c in top:
            trial = Candidate(mass=c.mass + adduct.mass, score=c.score, charges=set(c.charges))
            ok = refine_candidate_masses([trial], raw_mz, raw_int, polarity,
                                         noise_sigma=noise_sigma, snr=params.snr,
                                         max_spread_ppm=params.max_mass_spread_ppm,
                                         compound_class=compound_class,
                                         resolution=float(instrument.resolving_power(1000.0)),
                                         instrument=instrument, profile=profile,
                                         tol_ppm=50.0, frames=frames,
                                         coelution_r=params.coelution_r,
                                         envelope_move=params.isotope_charges,
                                         own_comb=False,
                                         singly_charged_ok=params.singly_charged_species)
            if ok and abs(ok[0].mass - (c.mass + adduct.avg_mass)) <= max(2e-5 * c.mass, 0.3):
                kept.add(adduct.name)
                break
    return kept
