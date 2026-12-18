"""Processing method (parameters) with YAML persistence.

A method mirrors what a chromatography data system stores: instrument description,
deconvolution settings, adduct library, region discovery, per-signal integration events,
quantitation and reporting options.

A method file written by lcmsdeconv 0.1.3 or later carries the version that wrote it
(``lcmsdeconv_version``, its first key: :meth:`Method.to_yaml`). A file without it was written
before 0.1.3 and is read as 0.1.2 read it where a setting's meaning changed
(:func:`migration_warnings`); docs/changes.md, "Migrating from 0.1.2".
"""

from __future__ import annotations

import dataclasses
import math
import numbers
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

import yaml

from ..chem.instrument import InstrumentModel


@dataclass
class IntegrationEvent:
    """A timed integration event (Agilent-style)."""

    time: float
    event: str
    value: float | str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"time": self.time, "event": self.event, "value": self.value}


@dataclass
class IntegrationSettings:
    #: the slope threshold: > 0 is a threshold set by hand, in the trace's units per minute (1.0
    #: means very different things on an AU trace and on a counts trace); 0 reads it from the
    #: trace's noise (five robust deviations of its derivative; ``slope_noise`` says where). The
    #: UV's defaults differ (:data:`UV_DEFAULTS`)
    slope_sensitivity: float = 1.0
    peak_width: float = 0.1  # minutes (expected width at half height)
    area_reject: float = 0.0
    height_reject: float = 0.0
    area_pct_reject: float = 0.0
    #: off | drop | tangent: drop cuts a shoulder off its peak with a vertical drop line where the
    #: flank's slope eases by at least the slope threshold and steepens again by as much (code S,
    #: flag "shoulder"); tangent is read as drop
    shoulders: str = "off"
    tangent_skim_mode: str = "standard"  # standard | exponential | old_exponential | new_exponential
    tail_skim_height_ratio: float = 0.0  # parent/child height ratio above which the child is skimmed (0 = off)
    front_skim_height_ratio: float = 0.0
    skim_valley_ratio: float = 20.0  # % of child height the valley must exceed to skim
    baseline_all_valleys: bool = False
    detect_negative_peaks: bool = False
    fixed_peak_width: bool = False
    max_area: float = 0.0
    max_height: float = 0.0
    area_unit: str = "signal*s"
    timed_events: list[IntegrationEvent] = field(default_factory=list)
    #: where a peak ends. "slope" (as in 0.1.2): at the first point after the apex where the slope
    #: falls within the slope threshold, which on a noisy trace comes just before each valley's
    #: bottom, so touching peaks are each integrated on a baseline of their own. "settled": only
    #: where the slope stays within the threshold for one peak width; a trace that rises again
    #: before that has passed a valley: a drop line inside one cluster under one straight
    #: baseline (baseline_all_valleys: true gives valley-to-valley instead)
    peak_end: str = "slope"
    #: peaks lower than this many times the trace's point noise (the robust spread of its first
    #: differences) are not reported; 0 = off
    height_snr_reject: float = 0.0
    #: where slope_sensitivity is 0 (automatic), the derivative noise it is read from: "trace"
    #: (as in 0.1.2: over the whole integrated span) or "blocks" (per minute, the median block),
    #: which the void, a column wash or a crowded cluster inside the span do not raise. The UV's
    #: default is "blocks" (:data:`UV_DEFAULTS`)
    slope_noise: str = "trace"
    #: the slope detection reads: "bunched" (as in 0.1.2: the trace averaged over a quarter of a
    #: peak width, differentiated point to point) or "savgol" (a Savitzky-Golay derivative of
    #: order 2 over half a peak width, for evenly sampled traces); apexes, valleys and peak
    #: starts are read on the bunched trace either way
    derivative: str = "bunched"
    #: where a drop-line cluster's straight baseline runs through the signal: "keep" (the
    #: default: one straight line from the cluster's first start to its last end, whatever it
    #: cuts through) or "redraw". On a trace whose slope never settles (a counts TIC with
    #: slope_sensitivity set by hand to a value its noise dwarfs) one cluster can span the whole
    #: window, and a peak lying wholly under that line gets a negative height and is dropped,
    #: while the others' areas depend on where the window starts and ends. "redraw" acts only on
    #: a cluster whose line lies more than the trace's point noise above every point of some
    #: piece: there the baseline is redrawn through the valleys the line cuts through (code P),
    #: the other valleys keep their drop lines, and a piece that stands less than three times
    #: the point noise above its own valley-to-valley line is not reported (a shoulder piece
    #: always is). Every other cluster is integrated as with "keep" (chrom/integrate.py:
    #: _redrawn_cluster). Left out of a method file while "keep" (omit_default), so a method
    #: that leaves it there is written as before the setting existed
    baseline_penetration: str = field(default="keep", metadata={"omit_default": True})


@dataclass
class AdductSettings:
    mode: str = "rplc"
    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    max_per_type: int = 3
    max_total: int = 4
    max_types_mixed: int = 2
    min_fraction_report: float = 0.005
    #: keep only adduct types the spectrum shows: an adduct type stays in the fit when an
    #: envelope at M + delta of the strongest species passes the same consistency gate as a
    #: species would (two charge states, isotope comb where resolved)
    require_evidence: bool = True
    #: with ``require_evidence``, an adduct type that some region of the run evidences may be
    #: fitted in every region of the run, the fit deciding how much of it each species holds. A
    #: region's evidence is read on its two strongest species: a weaker species away from the
    #: main peak gets no adduct column of a type only the main peak's region shows, and its
    #: adduct forms are then fitted to nothing or read as species of their own. Costs a first
    #: pass over the regions (the charge estimator and the evidence test). Off by default
    evidence_from_run: bool = False
    #: with ``evidence_from_run``, which regions' evidence counts: "all" (the types any region
    #: shows) or "main" (the types the region of the run's strongest species shows: a type one
    #: small region reads, a solvent cluster say, is then not fitted in every other region)
    evidence_scope: str = "all"
    #: an adduct column of a weaker species that lies within half a dalton of a stronger
    #: species' adduct state is given to the stronger species. With this on, only the states of
    #: the types the region fits count (not every state the mode's list could make: 58 states of
    #: six types put some state within half a dalton of a tenth of all masses), and a column
    #: that coincides still stays where its ions elute with its own species and apart from the
    #: stronger one (refine.drop_coincident_adducts). Off by default
    coincident_by_evidence: bool = False
    #: list, for each reported species, signal at its mass plus an adduct state of the types the
    #: run evidences, at its charge states, that elutes with it and that no reported species or
    #: adduct form accounts for (results.json's ``unattributed_adduct_signal``; the report's
    #: table of the same name). A listing for a reader: no amount, mass or species changes. Off
    #: by default
    unattributed_check: bool = False
    #: adduct states never fitted as adduct columns, only identified at the run level: a species
    #: reported apart at a stronger co-eluting species' mass plus one of these states is that
    #: species' adduct form (folded, or marked), within the tolerance of a form read apart and only
    #: up to an amount bound (one unit: half the parent's base form; a combination: three times
    #: what the parent's own steps predict); a state is used only in a run that evidences what its
    #: adducts require (``identify_only_active`` in results.json). State labels as the outputs
    #: write them ("+177.16", "+TPAO+177.16", "+2×177.16"; also "+2x177.16"), checked where the
    #: method is loaded. Empty in every bundled method but rda_iprp_neg_oligo
    identify_only: list[str] = field(default_factory=list)
    #: the mobile-phase additives the separation used (ion-pairing amines, acids,
    #: fluoro-alcohols, salts; keys of lcmsdeconv.chem.additives.ADDITIVES, or a reagent of the
    #: method's own as "NAME=FORMULA"). Named, they replace the mode's reagent adducts with
    #: theirs (the mode's cations stay; include and exclude apply after them) and add their
    #: impurity profiles to identify_only (an amine's N-oxide, its dealkylation product, the
    #: +177.16 Da unit's forms for TPA). Empty: the mode's adducts, as before the setting
    #: (left out of a method file while empty)
    additives: list[str] = field(default_factory=list, metadata={"omit_empty": True})


@dataclass
class DeconvSettings:
    mass_range: list[float] = field(default_factory=lambda: [200.0, 300000.0])
    charge_range: list[int] = field(default_factory=lambda: [1, 100])
    mz_range: list[float | None] = field(default_factory=lambda: [None, None])
    compound_class: str = "auto"
    class_candidates: list[str] = field(default_factory=lambda: ["peptide", "dna", "rna", "glycan", "peg"])
    #: which of a species' two masses is its primary ``mass`` (annotation and impurity deltas,
    #: adduct forms, sorting, the report's first mass column). Both are always reported: the
    #: average mass (``mass_average``) and, where the isotopes are resolved and the monoisotopic
    #: peak is read reliably, the monoisotopic mass (``mass_mono``; else null with
    #: ``mass_mono_reason``). ``average`` (the default) and ``auto`` (read as average, as before
    #: 0.1.3, with a run warning): the average mass; ``mono``: the monoisotopic mass where it is
    #: read, the average mass (flagged with the reason) elsewhere. A method file written before
    #: 0.1.3 (no ``lcmsdeconv_version``) that says mono is read as average, with a warning: mono
    #: had no effect then. Any other value is refused where a file written by 0.1.3 is loaded
    #: (:func:`mass_type_check`), and read as average, with a run warning, in a file written
    #: before 0.1.3 (:func:`lcmsdeconv.process.apply_mass_type`)
    mass_type: str = "average"
    #: the monoisotopic reading reads a charge state whose isotopes are resolved: their spacing
    #: (1.00336 / z) at least this many peak widths (FWHM) of the instrument model at its m/z.
    #: At 2.0 a tooth's window (half a spacing either side) holds 98 % of its peak, at 1.5 92 %.
    #: On a time-of-flight instrument this is a mass limit, 1.00336 R / k: resolving power
    #: 15 000 reads to 7.5 kDa at 2.0 and to 10 kDa at 1.5 (``--mono-min-spacing-fwhm``)
    mono_min_spacing_fwhm: float = 2.0
    #: the ion that carries each charge (:data:`lcmsdeconv.chem.adducts.CARRIER_IONS`): H (the
    #: proton; in negative mode the proton lost), or in positive mode NH4, Na, K or Li, in
    #: negative mode Cl, formate or acetate. Ions carried by z ammonium ions, [M+zNH4]z+, read
    #: the neutral mass M at every charge only where NH4 is named: a polymer or polysorbate in
    #: an ammonium buffer. A carrier of one polarity leaves the other's scans protonated; under
    #: a positive carrier other than H the cation adducts (Na, K, NH4, Li, Ca, Fe) are not
    #: fitted as adducts: ions carried by another cation are species of their own, which the
    #: polymer series analysis names as forms of their series
    charge_carrier: str = "H"
    adducts: AdductSettings = field(default_factory=AdductSettings)
    min_relative_abundance: float = 1e-4
    snr_threshold: float = 3.0
    model: str | None = None  # path to ONNX model; None = bundled default
    providers: list[str] = field(default_factory=lambda: ["CPUExecutionProvider"])
    per_frame_nn: bool = False
    #: read charges from resolved isotope spacing in the comb estimator. None = automatic: on
    #: for Orbitrap and FT-ICR instruments, off for time-of-flight, where isotopes of low charge
    #: states are only marginally resolved and the evidence cost precision on synthetic runs
    isotope_charges: bool | None = None
    #: an isotope-spacing reading also needs the neighbouring peak to hold an isotope peak's
    #: share of the signal on the linear scale: the tail or ringing of a strong peak in a
    #: full-profile spectrum (a few per cent of its height) is otherwise read as the isotope
    #: peak of the largest charge the instrument resolves
    isotope_neighbour_share: bool = False
    #: take the floor under each spectrum off before it is read (its rolling median over 2 % of
    #: the m/z), and take the noise level from the spread about that floor. For full-profile
    #: spectra, which hold signal at every point; a thresholded spectrum has no floor and is
    #: read as without this
    subtract_baseline: bool = False
    #: also accept a species seen at a single charge state (z >= 2) when the measured spacing
    #: of its resolved isotopes fixes that charge. Off by default: on four real Orbitrap
    #: oligonucleotide runs it found 2 more of 20 known species (impurities that ion-pairing
    #: HILIC leaves at one charge state) but added about 16 reports no extracted-ion check
    #: could confirm; see docs/benchmarks.md
    single_charge: bool = False
    #: a species seen only as singly charged ions counts (small molecules, glycans, polymers).
    #: Off for the Orbitrap oligonucleotide method, whose range reaches 800 Da and z = 1: its
    #: species of 0.8-2.5 kDa show z = 1 beside z = 2. z = 1 then makes no species alone (in
    #: the candidate pick, the gate or the fit), and the gate, the charges added for the fit
    #: and the adduct evidence count it only where its envelope has no peaks between its
    #: isotopologues (an envelope of any charge fills a z = 1 comb); the pick counts every z = 1
    #: vote beside another charge, and a voted z = 1 the gate rejected is still fitted. The
    #: time-of-flight oligonucleotide method, from 1 kDa and z = 2, keeps the default
    singly_charged_species: bool = True
    #: the charge states of a species must co-elute over the scans of a region: the Pearson
    #: correlation of their scan-by-scan intensity traces at least this (0 = no test; a
    #: multimer then goes only as a harmonic reading, refine.drop_multimers). Above the noise
    #: of vendor-thresholded data this, not the noise threshold, is what tells a species from a
    #: charge ladder assembled from other ions; see docs/benchmarks.md
    coelution_r: float = 0.5
    #: restrain a charge network's votes (never the comb estimator's): no second-choice vote on
    #: a bin whose first choice is z = 1; a charge counts as one of a candidate's states only if
    #: a first-choice vote names it; and where charges are read from resolved isotopes
    #: (``isotope_charges``) no vote for a charge other than the isotope reader's. A network's
    #: second choices and its votes against the isotope reading are where most of its reports
    #: that look like species and are not come from; see docs/benchmarks.md
    restrain_network_votes: bool = False
    #: a fitted species most of whose intensity lies on a stronger species' envelopes is
    #: normally dropped as a charge misreading. With this on it stays when its own base
    #: envelopes, which no stronger envelope holds, span two measured charge states; the adduct
    #: envelopes it shares are left out of it. Meant for a weak species whose adduct ladder
    #: falls on a co-eluting neighbour's envelopes (refine.drop_shared_evidence)
    shared_evidence_own_columns: bool = False
    #: the same rule takes a species for a misreading when its envelopes lie on a stronger
    #: species' (an impurity 2 Da above another impurity's potassium form shares its isotope
    #: comb). With this on, a species the rule would drop is tested on the region's scans
    #: first: an envelope whose ions elute apart from the stronger species (half or more of
    #: its trace is left, with a profile of its own, once the stronger species' elution
    #: profile is taken out) is its own and not counted as shared
    #: (refine.own_elution_share). On by default: on every data set measured it changes
    #: nothing but such a species
    shared_evidence_elution: bool = True
    #: where the instrument resolves the isotopes, an envelope about one isotope spacing from
    #: another lies on its isotope comb peak for peak, and only where each is centred tells the
    #: two apart. With this on, the adduct walk does not move a candidate onto a lighter species
    #: whose envelope is centred four fifths of a spacing or more from where the walk lands
    #: (refine._recenter_base). On by default: on every data set measured it takes away no
    #: species that can be scored and takes false reports away on the synthetic oligonucleotide
    #: runs (docs/isotope_offset_guards.md)
    isotope_offset_walk: bool = True
    #: with this on, a stronger species' adduct column at the same charge whose form lies half a
    #: spacing to one and a half spacings from where a weaker species' resolved envelopes are
    #: centred does not hold the weaker one's base columns at its resolved measured charges
    #: (refine.drop_shared_evidence). Meant for a weak species one isotope off an adduct form of
    #: a co-eluting neighbour; off by default, as it also lets forms of stronger species through
    #: (docs/isotope_offset_guards.md)
    isotope_offset_shared: bool = False
    #: the charge states of a candidate must co-elute with its strongest one (``coelution_r``).
    #: With this on, when that leaves too few states, a group of states that co-elute with
    #: another of them is enough: beside a much stronger neighbour the strongest state's window
    #: can be the one that holds the neighbour's ions (decode.refine_candidate_masses)
    coelution_subset: bool = False
    #: an adduct column of a fitted species holds at most this many times the ratio of that
    #: adduct state to the base form in the region's strongest species, times the species'
    #: own base form (and never less than ``adduct_ratio_floor`` times its base form); what
    #: a state holds beyond that is counted as a species of its own at that mass. 0 (the
    #: default) sets no bound; 10 is the value measured (refine.bound_adduct_columns)
    adduct_ratio_bound: float = 0.0
    #: what an adduct state may hold of its species' base form under ``adduct_ratio_bound``
    #: whatever the region's strongest species shows: 1 lets a state reach its base form
    adduct_ratio_floor: float = 1.0
    #: from one charge state that resolved isotope spacing fixes, search the states next to it
    #: where its isotope peaks would be recorded, scan by scan, against control positions
    #: (:mod:`lcmsdeconv.deconv.targeted`): a candidate seen at that one state passes the gate
    #: with a state found so, and the isotope-peak test confirms a sparse state it finds.
    #: Thresholded scans with resolved isotope peaks only
    targeted_charge_search: bool = False
    #: test the charge states of each species at the level of its isotope peaks
    #: (:mod:`lcmsdeconv.features.charge_check`): the peaks of its strongest listed state must
    #: show at every other state, within ``charge_isotope_ppm``, with like heights and on a
    #: trace that follows. A state that fails is listed apart (``charges_unconfirmed``), and a
    #: species whose reference envelope has several tops is flagged. Decides only what tables
    #: list and mark: no amount, mass or species changes. Where no state has resolved isotope
    #: peaks the states' envelopes are compared instead; not made where scans are centroided
    charge_isotope_check: bool = True
    charge_isotope_ppm: int | float = 10.0
    #: flag a species of which no second charge state is confirmed
    #: (``no_second_charge_state``) and list it in a table of its own in the report: a reader
    #: of multiply charged analytes would usually not take it into a result. Species lighter
    #: than ``second_charge_state_min_mass`` (Da) and those of the class ``small_molecule`` are
    #: not flagged. No species is dropped and no amount changes
    second_charge_state_flag: bool = True
    second_charge_state_min_mass: int | float = 2000.0
    refine_iterations: int = 2
    nn_probability_min: int | float = 0.05
    min_charge_support: int = 2
    suppress_multimers: bool = True
    #: with ``suppress_multimers``, judge heavy components also by the isotope combs of lighter
    #: species (refine.drop_harmonic_readings): where the instrument resolves a lighter species'
    #: isotopes but not a heavier component's (at a time-of-flight resolving power of 15 000 an
    #: 8 kDa oligonucleotide's isotopologues are 1.9 peak widths apart, a 16 kDa species' 0.9), a
    #: column of the heavier one that shows such a comb is the lighter species' ion read at
    #: another charge, and a component whose fit lies mostly there is dropped, with or without a
    #: stronger partner. Only columns whose isotopes the instrument does not resolve (spacing
    #: under two peak widths) are judged so: on a time-of-flight instrument components heavier
    #: than 1.00336 R / 2 (7.5 kDa at R 15 000, 15 kDa at 30 000), on an Orbitrap heavy species
    #: (orbitrap_topdown's model: above about 19-30 kDa, at m/z 2000-800). false keeps 0.1.2's
    #: judgement
    harmonic_comb_test: bool = True
    grid_step: float = 2e-5
    max_components: int = 200
    quantify_frames: bool = True
    #: the per-scan fit of a region holds its strongest components only, this many; the
    #: others are fitted in the region's summed spectrum and not reported
    #: (features.quantify.TemplateBank)
    quantify_max_components: int = 20
    #: measure how much of each region's spectrum the reported species explain, and list the
    #: strongest signals the fit left (:mod:`lcmsdeconv.features.coverage`;
    #: ``spectrum_coverage`` in the results). It reads the residual the fit already computes:
    #: nothing is fitted again, no species is added and no amount changes. The list is what to
    #: read when an impurity is missing from the result
    coverage: bool = True
    #: at most this many unexplained signals per region, the strongest first
    coverage_max_signals: int = 10
    #: and only those holding at least this share of the region's signal (%)
    coverage_min_share_pct: float = 0.2
    #: estimate the species list's false discoveries from signal decoys: the run is processed a
    #: second time with every species' mass excluded, and what that reading reports instead are
    #: counted against the species at or above each score (:mod:`lcmsdeconv.features.fdr`;
    #: ``decoy_fdr`` in the results). Experimental and off: it doubles the processing time, and
    #: on synthetic runs its estimate is within about 0.1-0.3 of the true proportion
    decoy_fdr: bool = False


@dataclass
class RegionSettings:
    source: str = "tic"  # tic | uv | fixed
    window_min: float = 0.5  # used for fixed windows or when no peaks are found
    margin_min: float = 0.05
    min_frames: int = 2
    #: a chromatographic peak becomes a region when it stands this many times above the trace's
    #: noise (the oligonucleotide methods use 3: a 2 % impurity eluting on its own makes a TIC
    #: peak about four times the noise)
    min_snr: float = 10.0
    #: and stands this share of the tallest peak's height (a guard against ripple on the tails of
    #: the main peak). The oligonucleotide methods use 0.1 %: on three of the four real runs their
    #: noise floor of 3 lies higher (0.17-0.49 % of the tallest peak) and decides; on the IP-RPLC
    #: conjugate run it lies at 0.076 %, and the 0.1 % floor binds
    min_rel_height: float = 0.002
    #: also make regions from mass traces. The ion current sums every ion: on a high background
    #: a species that rises a hundredfold in its own mass channels can raise the sum by a tenth
    #: and open no peak. With this on, peaks of the mass-trace chromatogram (what rises above
    #: each 1 m/z channel's own background, summed; features.regions.mass_trace_chromatogram)
    #: whose apex lies in no region become regions too, under the same two floors. Off here;
    #: the bundled oligonucleotide methods turn it on (on full-profile peptide data most of
    #: what it adds is unexplained)
    mass_traces: bool = False
    #: at most this many such regions in a run, the tallest peaks first
    max_mass_trace_regions: int = 10
    #: the analysis window, [start, end] in minutes (either may be null: from the run's start, to
    #: its end); null analyses the whole run. Regions are found and deconvolved only within it, and
    #: the TIC and UV traces are integrated, and purity and content computed, only within it: the
    #: way to leave out an injection front and a column wash (e.g. [2, 30])
    rt_window: list[float | None] | None = None
    #: with an analysis window, the trace its regions are found on: "run" (the default) or
    #: "window". The integrator draws the baseline of a run of valley-joined peaks from its first
    #: start to its last end; on a counts TIC whose slope never settles that is one straight line
    #: from the trace's first point to its last, so where the trace is cut decides every height
    #: beneath it. With "window" the trace cut to the window is integrated: a window that starts
    #: where the ion current stands higher lowers every peak in it, and a band near the height
    #: floor loses its region (the IP-RPLC NC run's 3206.4 Da shortmer of the SI, found without a
    #: window, was not found with the window [1.85, 24.9]). With "run" the whole run's trace is
    #: integrated and its peaks whose apex lies within the window become the regions, so a peak
    #: is found within a window as it is without one. Either way the relative floors are taken on
    #: the peaks within the window, the noise on the whole run's trace, and the regions end at the
    #: window's ends; the mass-trace regions (mass_traces) and the TIC and UV peak tables are read
    #: within the window. No effect without a window. Left out of a method file while "run"
    #: (omit_default)
    window_trace: str = field(default="run", metadata={"omit_default": True})
    #: ions left out of the total ion current: m/z windows, each {mz, tol, tol_unit (ppm|Da),
    #: polarity (both|positive|negative), charge, isotopes (0-3), label} or {mz_min, mz_max,
    #: polarity, label} (lcmsdeconv.chrom.tic). A mobile phase's additives (ion-pairing amines,
    #: HFIP clusters, TFA, formate) and contaminants (siloxanes) are there in every scan and lift
    #: the TIC's baseline and noise; left out, small peaks stand clear. Regions on the TIC (and
    #: the BPC), the TIC peak tables and the UV purity's ion trace read what remains; the
    #: spectra the deconvolution reads are not changed. Empty (the default): every ion counts,
    #: as before. Unlike every other setting, the method file leaves it out while it is empty
    #: (Method.to_dict, to_yaml), so that the bundled methods and every output stay as they were
    tic_exclude: list[dict] = field(default_factory=list, metadata={"omit_empty": True})


def rt_window_setting(value: Any) -> list[float | None] | None:
    """``regions.rt_window`` checked: None, or [start, end] in minutes where either may be None
    (open) and start < end. Raises ValueError otherwise."""
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"regions.rt_window must be [start, end] in minutes (either may be "
                         f"null) or null for the whole run, not {value!r}")
    out: list[float | None] = []
    for v in value:
        if v is None:
            out.append(None)
            continue
        if isinstance(v, bool) or not isinstance(v, numbers.Real) or v != v:
            raise ValueError(f"regions.rt_window: {v!r} is no time in minutes")
        out.append(float(v))
    if out[0] is not None and out[1] is not None and not out[0] < out[1]:
        raise ValueError(f"regions.rt_window: the start ({out[0]:g} min) must come before the "
                         f"end ({out[1]:g} min)")
    return out


def rt_window_text(window) -> str:
    """An analysis window [start, end] (minutes, None for an open end) as text."""
    start, end = window
    return (("from the start" if start is None else f"from {start:g} min") + " "
            + ("to the end" if end is None else f"to {end:g} min"))


def window_bounds(window) -> tuple[float, float] | None:
    """An analysis window [start, end] (minutes, None for an open end; checked as
    :func:`rt_window_setting` checks it) as (start, end), open ends at -inf and +inf; None for no
    window, or one open at both ends."""
    w = rt_window_setting(window)
    if w is None or w == [None, None]:
        return None
    return (-float("inf") if w[0] is None else w[0], float("inf") if w[1] is None else w[1])


def analysis_window(method: Method) -> tuple[float, float] | None:
    """The method's analysis window as (start, end) minutes, open ends at -inf and +inf; None
    when it analyses the whole run."""
    return window_bounds(getattr(method.regions, "rt_window", None))


@dataclass
class LinkSettings:
    mass_tolerance_ppm: float = 30.0
    mass_tolerance_da: float = 0.5
    min_frames: int = 2
    max_gap_frames: int = 2
    noise_peak_ratio: float = 3.0  # EIC max/median below which a species is chemical noise
    #: name the main species' later elutions in its flags instead of reporting them as species:
    #: a species of its mass at most a twentieth of it, starting more than 0.2 min after its
    #: band and the same molecule by its resolved isotopes - the tail it leaves past its band and
    #: its re-elution when the column is washed (NC of the IP-RPLC NC run, reported again at
    #: 20.0 and 25.4 min) - and the forms leaving the column with it
    #: (:func:`lcmsdeconv.features.link.set_aside_later_elutions`). Off by default: an isomer
    #: eluting later at that share (an isoAsp or disulfide-scrambled protein variant, a branched
    #: polymer beside a linear one) is set aside the same way. The oligonucleotide methods turn
    #: it on
    set_aside_later_elutions: bool = False
    #: identify an adduct form reported apart whose mass difference to its parent matches an
    #: adduct state only one isotope off (a weak form's envelope blends with its neighbours', and
    #: its mass can read a dalton off): within the state's tolerance, at most half an isotope step,
    #: and only where no co-eluting species matches a state as read; never where a modification
    #: of the class explains the difference as well (the pair is flagged ambiguous instead).
    #: Off in every bundled method: on the synthetic benchmark it took a true impurity for an
    #: amine form of a stronger species read one isotope off
    identify_read_off: bool = False
    #: mark adduct forms listed apart (features.annotate.mark_adduct_forms) with the adducts the
    #: run evidences (cations, the adducts some region fitted, the identify-only states), as the
    #: run-level fold does, rather than every adduct of the method's mode: an adduct the run never
    #: showed (an amine of another mobile phase) names no real species as a form. Off in every
    #: bundled method: on the synthetic benchmark it left weak amine forms of a mobile phase that
    #: holds the amine unmarked, where no region evidenced it
    mark_evidenced_only: bool = False
    #: tell a real species apart from the adduct form of a co-eluting species it is isobaric with,
    #: by elution profile (:func:`lcmsdeconv.features.isobaric.split_isobaric_forms`; needs
    #: deconvolution.quantify_frames): an identified adduct form whose share of its parent rises
    #: on one flank beyond the scans' noise and beyond what pure forms show (1.5 times what the
    #: parent's share predicts there), with its ions on three or more charge states, is split into
    #: a species of its own (``isobaric_with`` names the form); smaller or unconfirmed excesses
    #: stay in the form as candidates, named in the parent's flags. ``--no-isobaric-split`` turns
    #: it off for one run. Off by default; rda_iprp_neg_oligo turns it on
    split_isobaric_forms: bool = False
    #: a split below this share (%) of the run's listed species (base forms) stays a candidate
    isobaric_min_percent: float = 0.5
    #: ... and so does a split below this share (%) of the amount its form's column holds. That
    #: amount counts the split itself and whatever co-eluting species put into the column, so the
    #: share of one and the same species moves with what else the fit holds; 0 leaves the run's
    #: share (``isobaric_min_percent``) as the only floor
    isobaric_min_form_percent: float = 10.0
    #: with ``split_isobaric_forms``: where the ions of an excess stand above the form on fewer
    #: than three charge states, the decoder's own finding confirms it instead - a species it
    #: found on three charge states or more that was counted into that form, or a candidate with
    #: as many voted charge states that the fit took as that form - and the co-eluting species
    #: the excess could come from then take no more of it than their forms can hold. Without it
    #: a species lying at the mass of a stronger neighbour's adduct form can stay counted into
    #: that neighbour
    isobaric_decoder_evidence: bool = False
    #: take out of each fitted adduct column the reading that does not follow its species'
    #: elution (:func:`lcmsdeconv.features.isobaric.trim_untracked_forms`; needs
    #: deconvolution.quantify_frames): an excess over the parent's share, by the split's bars,
    #: edge included - the isotope tail or envelope of a stronger species eluting nearby, read
    #: in a weak species' column. What is taken out is attributed to no species; the parent's
    #: flags say how much of the form it was. Off by default
    trim_untracked_forms: bool = False
    #: mark lower masses that elute with a much stronger species of their polarity as candidate
    #: in-source fragments (:func:`lcmsdeconv.features.insource.insource_candidates`): the
    #: parent at least ``insource_min_ratio`` times stronger, heavier by more than 1.5 Da, its
    #: apex within ``insource_rt_tol`` min and its trace following the candidate's (Pearson r
    #: at least ``insource_min_r`` where both traces have the scans). Marks only: nothing is
    #: dropped, merged or counted differently. On by default
    insource_candidates: bool = True
    insource_min_ratio: float = 5.0
    insource_rt_tol: float = 0.05
    insource_min_r: float = 0.7


@dataclass
class Ms2Settings:
    """Reading the MS2 (and higher) scans a run holds and linking each to a species.

    The data layer only: fragments are neither deconvolved nor annotated
    (:mod:`lcmsdeconv.features.ms2`).
    """

    #: read the file's MS2 and higher scans and link them to the species (results.json's ``ms2``).
    #: They are read in the same pass as the MS1 scans and are not deconvolved, so a run with none
    #: costs nothing; off leaves the file's MS2 scans unread
    read: bool = True
    #: half the width (m/z) of the precursor window assumed where a scan states its selected ion
    #: but no isolation window; a stated window is used as stated
    isolation_half_width_mz: float = 1.0
    #: how far outside a species' elution (min) a scan may lie and still be linked to it
    rt_tolerance_min: float = 0.1
    #: the share of its apex a species' deconvolved trace must reach at the scan's retention time
    min_elution_fraction: float = 0.05
    #: how many scans each species lists in the record, and how many of the unlinked scans are
    #: listed; the counts cover every scan whatever this is
    max_scans_listed: int = 20


@dataclass
class SmallMoleculeSettings:
    """Candidate formulas, element hints and dimer marks for small-molecule species
    (:mod:`lcmsdeconv.features.small_molecule`). Every result is a hint and changes no amount."""

    #: propose formulas for the small-molecule species from their monoisotopic mass and isotope
    #: pattern, and name the elements the pattern points to (results.json's ``small_molecule``)
    formula_search: bool = True
    #: the elements every formula may hold, separated by spaces or commas
    elements: str = "C H N O P S F Cl Br I"
    #: elements the sample may also hold: B and Si (boronic esters, silyl protecting and
    #: activating groups), Se, and the metals of catalysts and reagents (Pd, Ru, Rh, Ni, Cu, Fe,
    #: Zn, Sn, Pt, Ir, ...). A metal named here is also the only kind the isotope hints try
    extra_elements: str = ""
    #: prior knowledge of the counts: "Cl:2, Pd:1" sets the most atoms of an element, "B:1-1"
    #: the range its count lies in (exactly one boron). The defaults: N 20, O 30, P 3, S 4, F 9,
    #: Cl 4, Br 3, I 3, B 2, Si 4, Se 1, one atom of a metal
    element_limits: str = ""
    #: the mass error a formula may have (ppm of the monoisotopic mass)
    tol_ppm: float = 5.0
    #: no formula is proposed for a species above this monoisotopic mass (Da)
    max_mass: float = 1200.0
    #: how many species (the strongest first) are searched
    max_species: int = 30
    #: how many formulas each species lists
    max_candidates: int = 5
    #: mark a species twice the mass of a co-eluting one (plus Na, K or NH4 in place of H) as its
    #: non-covalent dimer ([2M+H]+)
    dimer_check: bool = True
    #: how far apart (min) the apexes of a dimer and its monomer may lie
    dimer_rt_tolerance_min: float = 0.05


@dataclass
class PolymerSettings:
    """Oligomer series of a polymer among the species: their units, end groups, chain-length
    distributions and average masses (:mod:`lcmsdeconv.features.polymer`). Every result is read
    from the species and changes none of them."""

    #: the polymer the sample holds, by id or name (peg, ppg, poloxamer, pvp, pla, plga, pcl,
    #: polysorbate20, polysorbate80, maltodextrin, hes, hp_beta_cd, hp_gamma_cd, sbe_beta_cd,
    #: me_beta_cd, pdms, poly_a; :data:`lcmsdeconv.chem.polymer_library.POLYMERS`): its units
    #: and end groups are those looked for. None: none named
    polymer: str | None = None
    #: repeat units looked for, by id (EO, PO, VP, LA, GA, CL, Glc, DMS, ...) or formula, separated
    #: by spaces or commas: one for a homopolymer, two for a copolymer; in place of the polymer's
    units: str = ""
    #: end groups to compare the series with besides the polymer's, by formula (CH4O) or mass in
    #: Da, separated by spaces or commas
    end_groups: str = ""
    #: with no polymer or units named, look for series of the common units (EO, PO, VP, LA, GA,
    #: CL, Glc, DMS) all the same: a polymer excipient or a contamination (PEG, PPG, silicone)
    scan: bool = True
    #: the fewest chain lengths a series of a named polymer has
    min_members: int = 4
    #: the fewest chain lengths a series the scan finds has
    scan_min_members: int = 5
    #: the chain lengths a series may skip and stay one series
    max_gap: int = 2
    #: how far a species' average mass may lie from its series' (Da, or ppm of the mass where
    #: that is more)
    mass_tolerance_da: float = 0.05
    mass_tolerance_ppm: float = 30.0
    #: how far the monoisotopic masses may lie from an end group's series (ppm; 0.01 Da at least)
    mono_tolerance_ppm: float = 10.0
    #: count the series read with one charge carried by another ion (a proton in place of an
    #: ammonium ion) into the distribution of their series
    merge_ion_forms: bool = True


@dataclass
class CalibrationSettings:
    mode: str = "none"  # none | external | response_factor
    levels: list[list[float]] = field(default_factory=list)  # [[amount, area], ...]
    weighting: str = "none"  # none | 1/x | 1/x2
    force_zero: bool = False
    response_factor: float = 1.0
    amount_unit: str = "mg/mL"


@dataclass
class QuantSettings:
    purity_signal: str = "uv"  # uv | tic | deic
    impurity_floor_pct: float = 0.01
    main_species: str = "largest"  # largest | mass:<value>
    calibration: CalibrationSettings = field(default_factory=CalibrationSettings)
    sample_amount: float | None = None
    #: false lists the identified adduct forms beside their parents and gives each species'
    #: base-form percent as the primary; true counts them into their parents: the primary
    #: percent is the all-forms share (forms the guards keep out excepted). Both percents are
    #: always written (``--merge-adduct-forms`` / ``--no-merge-adduct-forms`` set it for a run)
    merge_adduct_forms: bool = False
    #: which UV peaks count in the UV area-% purity (purity_signal uv): "all" (as in 0.1.2: every
    #: peak of the UV table, the solvent-flagged excepted; rows and keys as 0.1.2 wrote them),
    #: "sample" (every peak except those shown not to be the sample's: a solvent event, outside
    #: the sample's elution without its species, a broad hump without them, no ions over the
    #: peak's span) or "ms" (only peaks whose species signal per unit of UV area reaches
    #: uv_ms_min_response of the strongest). With sample or ms all three readings are written,
    #: this one primary (:func:`lcmsdeconv.quant.purity.uv_scope`)
    uv_purity_scope: str = "all"
    #: the species-signal floor: a UV peak's deconvolved species signal per unit of UV area, as a
    #: share of that of the UV peak holding the most
    uv_ms_min_response: float = 0.02
    #: a run of touching UV peaks wider at half height than this many reference widths, without
    #: the sample's species or wholly outside its elution, is a broad hump (a column wash), not a
    #: peak; the species such a run carries do not set the sample's elution; 0 = off
    uv_hump_width: float = 0.0
    #: the sample's elution: from the first to the last apex of the species of at least 0.1 %
    #: (those of a broad hump left out), widened by this many peak widths
    #: (integration.uv.peak_width) on each side
    uv_zone_margin: float = 13.0


#: quant.uv_purity_scope's values
UV_PURITY_SCOPES = ("all", "sample", "ms")
#: regions.window_trace's values, the default first
WINDOW_TRACES = ("run", "window")


@dataclass
class SaturationSettings:
    esi_ratio_drop: float = 0.25
    flat_top_fraction: float = 0.2
    detector_level: float | None = None
    #: the UV-to-MS delay in minutes, positive where the UV trace lags the MS (an MS downstream of
    #: the UV detector gives a negative delay); None: from acquisition.uv_ms_delay_ul and the flow
    #: rate where both are known, else estimated from the run
    uv_delay_min: float | None = None


@dataclass
class ReportSettings:
    title: str | None = None
    plots: bool = True
    max_species_plots: int = 12


#: deconvolution.mass_type's values: which of a species' two masses is its primary ``mass``
#: (:func:`lcmsdeconv.process.apply_mass_type`); auto is read as average
MASS_TYPES = ("average", "mono", "auto")


def mass_type_check(value: Any) -> str:
    """``deconvolution.mass_type`` of a method file written by 0.1.3 or later checked: average,
    mono or auto, written so. Raises ValueError otherwise. A file written before 0.1.3 loads
    whatever it says, as 0.1.2 did (it read the setting nowhere); processing reads another value
    as average, with a warning (:func:`lcmsdeconv.process.mass_type_setting`)."""
    if not isinstance(value, str) or value not in MASS_TYPES:
        raise ValueError(f"deconvolution.mass_type must be average, mono or auto, written so "
                         f"(lower case), not {value!r}")
    return value


def charge_carrier_check(value: Any) -> str:
    """``deconvolution.charge_carrier`` checked: one of the carriers
    (:data:`lcmsdeconv.chem.adducts.CARRIER_IONS`), written so. Raises ValueError otherwise."""
    from ..chem.adducts import CARRIER_IONS

    if not isinstance(value, str) or value not in CARRIER_IONS:
        raise ValueError(f"deconvolution.charge_carrier must be one of "
                         f"{', '.join(CARRIER_IONS)}, written so, not {value!r}")
    return value


def split_words(text: Any) -> list[str]:
    """A setting's list written as text: its words, separated by spaces or commas."""
    return [w for w in str(text or "").replace(",", " ").split() if w]


def polymer_settings_check(p: PolymerSettings) -> None:
    """The ``polymer`` settings checked: a polymer that :mod:`lcmsdeconv.chem.polymer_library`
    knows (or none), at most two units, each a unit id or a formula, end groups each a formula or
    a mass. Raises ValueError otherwise."""
    from ..chem import polymer_library as PL

    if p.polymer and PL.polymer(p.polymer) is None:
        raise ValueError(f"polymer.polymer must be one of {', '.join(PL.POLYMERS)} (or empty), "
                         f"not {p.polymer!r}")
    units = split_words(p.units)
    if len(units) > 2:
        raise ValueError(f"polymer.units names one unit or two, not {len(units)}")
    for u in units:
        try:
            f = PL.unit_formula(u)
        except (ValueError, KeyError) as exc:
            raise ValueError(f"polymer.units: {u!r} is neither a unit nor a formula") from exc
        if not f.mono_mass > 1.0:
            raise ValueError(f"polymer.units: {u!r} has no mass")
    for e in split_words(p.end_groups):
        try:
            PL.end_group(e)
        except (ValueError, KeyError) as exc:
            raise ValueError(f"polymer.end_groups: {e!r} is neither a formula nor a mass") from exc


def mono_spacing_setting(value: Any) -> float:
    """``deconvolution.mono_min_spacing_fwhm`` (or ``--mono-min-spacing-fwhm``) checked: a number
    of peak widths above zero. Raises ValueError otherwise."""
    if (isinstance(value, bool) or not isinstance(value, numbers.Real) or not value > 0
            or value == float("inf")):
        raise ValueError(f"deconvolution.mono_min_spacing_fwhm must be a number of peak widths "
                         f"(FWHM) above 0, e.g. 2.0, not {value!r}")
    return float(value)


def isobaric_min_percent_setting(value: Any) -> float:
    """``linking.isobaric_min_percent`` checked: a share of the run (%), 0 or more."""
    if (isinstance(value, bool) or not isinstance(value, numbers.Real)
            or not math.isfinite(float(value)) or float(value) < 0):
        raise ValueError(f"linking.isobaric_min_percent must be a share of the run in % (0 or "
                         f"more, e.g. 0.5), not {value!r}")
    return float(value)


def isobaric_min_form_percent_setting(value: Any) -> float:
    """``linking.isobaric_min_form_percent`` checked: a share of the form (%), 0 to 100."""
    if (isinstance(value, bool) or not isinstance(value, numbers.Real)
            or not math.isfinite(float(value)) or not 0 <= float(value) <= 100):
        raise ValueError(f"linking.isobaric_min_form_percent must be a share of the form in % "
                         f"(0 to 100, e.g. 10), not {value!r}")
    return float(value)


def identify_only_setting(value: Any) -> list[str]:
    """``deconvolution.adducts.identify_only`` checked: a list of adduct state labels ("+177.16",
    "+TPAO+177.16", "+2×177.16"), each naming at least one adduct, every adduct one the registry
    holds (or a formula, registered as for ``include``). Raises ValueError otherwise."""
    from ..chem.adducts import ADDUCTS, AdductState, _formula_adduct, label_counts

    if value is None:
        return []
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise ValueError(f"deconvolution.adducts.identify_only must be a list of adduct states "
                         f"such as ['+177.16', '+TPAO+177.16'], not {value!r}")
    out = []
    for label in value:
        if not isinstance(label, str) or not label_counts(label):
            raise ValueError(f"deconvolution.adducts.identify_only: {label!r} names no adduct "
                             "state (write it as the outputs do, e.g. '+177.16' or '+2Na+K')")
        for name, k in label_counts(label):
            if k < 1:
                raise ValueError(f"deconvolution.adducts.identify_only: {label!r}")
            if name not in ADDUCTS:
                try:
                    _formula_adduct(name)
                except Exception as exc:
                    raise ValueError(f"deconvolution.adducts.identify_only: {label!r}: no adduct "
                                     f"{name!r} is known") from exc
        AdductState.from_label(label)
        out.append(label)
    return out


#: integration settings with a fixed set of values: the values, the first one the default
INTEGRATION_CHOICES = {
    "peak_end": ("slope", "settled"),
    "slope_noise": ("trace", "blocks"),
    "shoulders": ("off", "drop", "tangent"),
    "derivative": ("bunched", "savgol"),
    "baseline_penetration": ("keep", "redraw"),
}


def choice_setting(value: Any, key: str, choices: tuple[str, ...]) -> str:
    """A setting with a fixed set of values checked (any case; YAML's unquoted off, read as false,
    is "off" where "off" is one of them). Raises ValueError otherwise."""
    if value is False and "off" in choices:
        return "off"
    v = value.strip().lower() if isinstance(value, str) else value
    if v not in choices:
        raise ValueError(f"{key} must be one of {', '.join(choices)}, not {value!r}")
    return v


def choice_read(value: Any, choices: tuple[str, ...]) -> str:
    """How processing reads a setting with a fixed set of values: the value (any case), or the
    first (the default) where it is none of them. A method file written before 0.1.3 loads any
    text, as 0.1.2 did; one written by 0.1.3 or later is checked (:func:`keyword_settings_check`)."""
    if value is False and "off" in choices:
        return "off"
    v = value.strip().lower() if isinstance(value, str) else value
    return v if v in choices else choices[0]


def keyword_settings_check(method: Method) -> None:
    """The keyword settings of a method file written by 0.1.3 or later checked: each integration
    signal's ``peak_end``, ``slope_noise``, ``shoulders``, ``derivative`` and
    ``baseline_penetration`` (:data:`INTEGRATION_CHOICES`), ``quant.uv_purity_scope`` and
    ``regions.window_trace``. Raises ValueError otherwise."""
    for signal, settings in (method.integration or {}).items():
        for key, choices in INTEGRATION_CHOICES.items():
            setattr(settings, key, choice_setting(getattr(settings, key),
                                                  f"integration.{signal}.{key}", choices))
    method.quant.uv_purity_scope = choice_setting(method.quant.uv_purity_scope,
                                                  "quant.uv_purity_scope", UV_PURITY_SCOPES)
    method.regions.window_trace = choice_setting(method.regions.window_trace,
                                                 "regions.window_trace", WINDOW_TRACES)


def number_setting(value: Any, key: str, minimum: float | None = 0.0,
                   optional: bool = False, positive: bool = False) -> float | None:
    """A numeric setting checked: a finite number, at least ``minimum`` (above 0 with
    ``positive``), or null where ``optional``. Raises ValueError otherwise."""
    if value is None and optional:
        return None
    if (isinstance(value, bool) or not isinstance(value, numbers.Real)
            or not math.isfinite(float(value))
            or (minimum is not None and float(value) < minimum)
            or (positive and not float(value) > 0)):
        bound = (" above 0" if positive else f" of at least {minimum:g}" if minimum is not None
                 else "")
        raise ValueError(f"{key} must be a number{bound}{' or null' if optional else ''}, "
                         f"not {value!r}")
    return float(value)


#: acquisition.polarity's values: the scans processed (auto and both: every polarity the run has)
POLARITIES = ("auto", "positive", "negative", "both")
#: acquisition.assume_polarity's values besides null: the polarity of the scans the file tags
#: with none, or ``cycle``, each the polarity of its position in the run's polarity-switching cycle
ASSUMED_POLARITIES = ("positive", "negative", "cycle")


def polarity_setting(value: Any) -> str:
    """``acquisition.polarity`` checked: auto, positive, negative or both, written exactly so
    (lower case, no spaces); null (the key left empty) is auto, as lcmsdeconv 0.1.2 read it.
    Raises ValueError otherwise: 0.1.2 processed any other value as auto, so a value it read
    that way is refused rather than read as something else. Checked where a run is processed,
    not where a method is loaded: a method file holding another value loads as before."""
    if value is None:
        return "auto"
    if not isinstance(value, str) or value not in POLARITIES:
        raise ValueError(f"acquisition.polarity must be auto, positive, negative or both, "
                         f"written so (lower case), or null for auto; not {value!r}")
    return value


class PolaritySettingError(ValueError):
    """A polarity statement (``acquisition.assume_polarity``) that is not one of its values: a
    polarity error, which the command line reports with exit code 3, as it does
    :class:`lcmsdeconv.core.polarity.PolarityError`, also where it stops a method file loading."""


def assume_polarity_setting(value: Any) -> str | None:
    """``acquisition.assume_polarity`` (or ``--assume-polarity``) checked: null, positive,
    negative or cycle (any case). Raises :class:`PolaritySettingError` (a ValueError)
    otherwise."""
    if value is None:
        return None
    v = value.strip().lower() if isinstance(value, str) else value
    if v not in ASSUMED_POLARITIES:
        raise PolaritySettingError(f"acquisition.assume_polarity must be positive, negative, "
                                   f"cycle or null, not {value!r}")
    return v


@dataclass
class AcquisitionSettings:
    polarity: str = "auto"  # auto | positive | negative | both
    # name of UV chromatogram to use; None = first; an attached UV file holds over it
    # (lcmsdeconv.core.model.Run.processing_uv)
    uv_channel: str | None = None
    #: the lockspray reference's m/z (Waters runs; e.g. 554.2615, Leu-enkephalin [M-H]-). Set,
    #: every MS scan's m/z is divided by one ratio, observed / reference, the reference read in
    #: the run's lockspray scans and interpolated to the TIC-weighted mean retention time of its
    #: MS scans (within the analysis window, where one is set), so that the scans keep one shared
    #: m/z axis
    #: (:func:`lcmsdeconv.io.lockmass.lock_mass_corrected`); null: no correction
    lock_mass_mz: float | None = None
    #: the polarity of the scans the file gives none (no polarity tag: some converters leave it
    #: out). null: none is stated, and a run with such scans is not processed
    #: (:class:`lcmsdeconv.core.polarity.PolarityError`; the command line exits with code 3);
    #: positive or negative states theirs; cycle gives each the polarity of its position in the
    #: run's polarity-switching cycle. Refused where the run's tags contradict it
    #: (:func:`lcmsdeconv.core.polarity.select_polarities`); where every scan is tagged it is not
    #: used (scans the file tags keep theirs). lcmsdeconv 0.1.3 and later; 0.1.2 and earlier
    #: ignore the key and read untagged scans as positive
    assume_polarity: str | None = None
    #: the volume (microlitres) between the UV detector's flow cell and the ion source, a constant
    #: of the instrument's plumbing (positive where the MS is downstream of the UV, as usual). With
    #: the flow rate it gives the UV-to-MS delay, delay (min) = -volume (uL) / (1000 x flow
    #: (mL/min)) (saturation.uv_delay_min, where set, is used instead); null: the delay is
    #: estimated from each run, with a warning
    uv_ms_delay_ul: float | None = None
    #: the LC flow rate (mL/min) where the file carries no flow-rate trace (a trace in the file is
    #: used first)
    flow_rate_ml_min: float | None = None
    #: a blank run (the same LC method, no sample): an mzML or mzMLb file, or a two-column CSV/TXT
    #: UV trace (time in minutes, absorbance), its path absolute or relative to the method file's
    #: folder (:meth:`Method.from_yaml`; to the working directory where it is set otherwise). Its
    #: UV trace is subtracted from the sample's before the UV is integrated, where it was recorded
    #: over the analysed span and coincides with the sample's trace on the sample's baseline
    #: segments within the trace's noise (after an RT shift and an offset); otherwise the UV is
    #: integrated as without it, and results.json says why (``uv_blank``). ``--uv-blank FILE``
    #: sets it for a run (a relative path read from the working directory)
    uv_blank: str | None = None


#: the key a method file names the lcmsdeconv version that wrote it by (its first key)
VERSION_KEY = "lcmsdeconv_version"

#: the UV's integration settings where a method leaves them out: its slope threshold read from
#: the trace's noise, per block. They hold for a method made in code, for one without an
#: ``integration`` block or whose ``integration`` block has no ``uv`` block, and for a ``uv``
#: block that leaves them out, in a method file written by 0.1.3 or later; one written before
#: 0.1.3 is read as 0.1.2 read it (:func:`uv_defaults`)
UV_DEFAULTS = {"slope_sensitivity": 0.0, "slope_noise": "blocks"}


def default_uv_settings() -> IntegrationSettings:
    """The default method's ``uv`` block: :data:`UV_DEFAULTS`, a peak width of 0.1 min."""
    return IntegrationSettings(peak_width=0.1, **UV_DEFAULTS)


#: the warning of a method file written before 0.1.3 that says mass_type: mono
MONO_MIGRATION_WARNING = (
    "deconvolution.mass_type mono had no effect before lcmsdeconv 0.1.3, and this method file was "
    "written before 0.1.3 (it carries no lcmsdeconv_version): it is read as average, the masses "
    "0.1.2 reported. To make monoisotopic masses primary, add 'lcmsdeconv_version: 0.1.3' to the "
    "file (Method.to_yaml writes it) and keep mass_type: mono")


@dataclass
class Method:
    name: str = "default"
    description: str = ""
    instrument: InstrumentModel = field(default_factory=InstrumentModel)
    acquisition: AcquisitionSettings = field(default_factory=AcquisitionSettings)
    deconvolution: DeconvSettings = field(default_factory=DeconvSettings)
    regions: RegionSettings = field(default_factory=RegionSettings)
    linking: LinkSettings = field(default_factory=LinkSettings)
    ms2: Ms2Settings = field(default_factory=Ms2Settings)
    small_molecule: SmallMoleculeSettings = field(default_factory=SmallMoleculeSettings)
    polymer: PolymerSettings = field(default_factory=PolymerSettings)
    integration: dict[str, IntegrationSettings] = field(
        default_factory=lambda: {
            "tic": IntegrationSettings(slope_sensitivity=0.0, peak_width=0.1),
            "uv": default_uv_settings(),
            "deic": IntegrationSettings(slope_sensitivity=0.0, peak_width=0.1),
        }
    )
    quant: QuantSettings = field(default_factory=QuantSettings)
    saturation: SaturationSettings = field(default_factory=SaturationSettings)
    report: ReportSettings = field(default_factory=ReportSettings)
    #: the lcmsdeconv version that wrote the method file (its ``lcmsdeconv_version``); None for a
    #: file written before 0.1.3, or a method made in code. Not a setting
    written_by: str | None = field(default=None, compare=False, repr=False,
                                   metadata={"setting": False})
    #: what reading the method file changed or noted (:func:`migration_warnings`);
    #: :func:`lcmsdeconv.process.process_run` adds them to the run's warnings. Not a setting
    load_warnings: list[str] = field(default_factory=list, compare=False, repr=False,
                                     metadata={"setting": False})

    # ------------------------------------------------------------- (de)serialization
    def to_dict(self) -> dict[str, Any]:
        """The method as a method file holds it: ``lcmsdeconv_version`` (this package's version)
        first, then every setting."""
        from .. import __version__

        return {VERSION_KEY: __version__} | _to_plain(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Method:
        """A method from a method file's content. Where it carries no ``lcmsdeconv_version`` it
        was written before 0.1.3, and is read as 0.1.2 read it (:func:`migration_warnings`,
        :func:`uv_defaults`); where it does, its ``deconvolution.mass_type`` must be one of
        :data:`MASS_TYPES` (:func:`mass_type_check`)."""
        m = _from_plain(cls, d)
        version = d.get(VERSION_KEY) if isinstance(d, dict) else None
        m.written_by = None if version is None else str(version)
        uv_defaults(m, d)
        if m.written_by is not None:
            mass_type_check(m.deconvolution.mass_type)
            keyword_settings_check(m)
            charge_carrier_check(m.deconvolution.charge_carrier)
            polymer_settings_check(m.polymer)
        m.load_warnings = [] if m.written_by is not None else migration_warnings(m, d or {})
        return m

    def to_yaml(self, path: str | Path | None = None) -> str:
        """The method as YAML (written to ``path`` where given), ``lcmsdeconv_version`` first."""
        text = yaml.safe_dump(self.to_dict(), sort_keys=False, allow_unicode=True)
        if path is not None:
            Path(path).write_text(text, encoding="utf-8")
        return text

    @classmethod
    def from_yaml(cls, path: str | Path) -> Method:
        """A method from a method file. A relative ``acquisition.uv_blank`` names a file in the
        method file's folder, whatever the working directory, and is held with that folder (the
        outputs record the blank's file name only)."""
        path = Path(path)
        d = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        m = cls.from_dict(d)
        blank = m.acquisition.uv_blank
        if blank is not None and not Path(blank).is_absolute():
            m.acquisition.uv_blank = str(path.absolute().parent / blank)
        return m

    @classmethod
    def load(cls, path_or_name: str | Path | None) -> Method:
        """Load a method from a file path or from the bundled templates by name."""
        if path_or_name is None:
            return cls()
        p = Path(path_or_name)
        if p.exists():
            return cls.from_yaml(p)
        bundled = bundled_method_path(str(path_or_name))
        if bundled is not None:
            return cls.from_yaml(bundled)
        raise FileNotFoundError(f"Method not found: {path_or_name}")

    def integration_for(self, signal: str) -> IntegrationSettings:
        if signal in self.integration:
            return self.integration[signal]
        return self.integration.get("tic", IntegrationSettings())


def bundled_method_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "configs"


def bundled_method_path(name: str) -> Path | None:
    d = bundled_method_dir()
    for cand in (d / name, d / f"{name}.yaml", d / f"{name}.yml"):
        if cand.exists():
            return cand
    return None


def bundled_methods() -> list[str]:
    d = bundled_method_dir()
    return sorted(p.stem for p in d.glob("*.yaml")) if d.exists() else []


def uv_defaults(method: Method, d: dict) -> None:
    """The UV's integration settings a method file ``d`` leaves out, set in ``method`` (read from
    ``d``). A file written by 0.1.3 or later reads :data:`UV_DEFAULTS` for those its ``uv`` block
    leaves out; one without an ``integration`` block has the default method's ``uv`` block (the
    same), and so has one whose ``integration`` block has no ``uv`` block (not the ``tic`` block,
    which :meth:`Method.integration_for` falls back to). One written before 0.1.3 reads 0.1.2's: a
    ``uv`` block without a slope threshold is 1.0 by hand (IntegrationSettings' default), none at
    all (no ``integration`` block) reads it from the noise, an ``integration`` block without a
    ``uv`` block gives the UV the ``tic`` block's settings, and the noise is read over the whole
    trace (``slope_noise`` trace)."""
    uv = method.integration.get("uv")
    if uv is None:
        if method.written_by is not None:
            method.integration["uv"] = default_uv_settings()
        return
    blocks = d.get("integration") if isinstance(d, dict) else None
    has_uv = isinstance(blocks, dict) and "uv" in blocks
    given = blocks["uv"] if has_uv and isinstance(blocks["uv"], dict) else {}
    if method.written_by is not None:
        if has_uv:
            for key, value in UV_DEFAULTS.items():
                if key not in given:
                    setattr(uv, key, value)
    elif "slope_noise" not in given:
        uv.slope_noise = "trace"


# ------------------------------------------------------------------ files written before 0.1.3
#: the bundled methods that integrated the UV with a slope threshold of 1.0 (signal units per
#: minute) in 0.1.2; 0.1.3 reads theirs from the trace's noise (slope_sensitivity 0)
UV_SLOPE_METHODS_0_1_2 = ("hilic_glycan", "iprp_neg_oligo", "orbitrap_iprp_neg_oligo",
                          "rda_iprp_neg_oligo", "rplc_pos_protein", "sec_native",
                          "small_molecule_switching")

#: settings whose value a bundled method changed in 0.1.3: (the methods, the value their 0.1.2
#: file had). A copy saved by 0.1.2 holds the old value, which missing_bundled_settings cannot see
CHANGED_IN_0_1_3 = {
    "integration.uv.slope_sensitivity": (UV_SLOPE_METHODS_0_1_2, 1.0),
    "integration.uv.peak_width": (("rda_iprp_neg_oligo",), 0.2),
    "integration.uv.shoulders": (("rda_iprp_neg_oligo",), "off"),
}


def migration_warnings(method: Method, d: dict) -> list[str]:
    """Read a method file written before 0.1.3 (``d``, its content without
    ``lcmsdeconv_version``) as 0.1.2 read it: ``deconvolution.mass_type: mono``, which had no
    effect then, is read as average (``method`` is changed). Returns the warnings: that one, and,
    where the file's name is a bundled method's, the settings the bundled method now sets that
    the file lacks (it gets their defaults, not the bundled values, and so none of what the
    bundled method changed since) and those it holds at the value the bundled method changed in
    0.1.3 (:data:`CHANGED_IN_0_1_3`)."""
    out = []
    if method.deconvolution.mass_type == "mono":
        method.deconvolution.mass_type = "average"
        out.append(MONO_MIGRATION_WARNING)
    name = d.get("name") if isinstance(d, dict) else None
    path = bundled_method_path(name) if isinstance(name, str) and name else None
    if path is not None and path.stem == name:
        bundled = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        missing = missing_bundled_settings(d, bundled)
        changed = changed_bundled_settings(d, bundled, name)
        if missing or changed:
            parts = []
            if missing:
                parts.append(f"lacks settings the bundled {name} now has: {', '.join(missing)}; "
                             "it is read with their defaults")
            if changed:
                parts.append(f"holds the 0.1.2 value of settings the bundled {name} changed in "
                             f"0.1.3: {', '.join(changed)}")
            out.append("this method file was written before lcmsdeconv 0.1.3 (it carries no "
                       f"lcmsdeconv_version) and {'; it also '.join(parts)}; copy them from the "
                       "bundled method to use 0.1.3's changes (docs/changes.md, 'Migrating from "
                       "0.1.2')")
    return out


def changed_bundled_settings(d: dict, bundled: dict, name: str) -> list[str]:
    """The settings of :data:`CHANGED_IN_0_1_3` for the bundled method ``name`` that the method
    file ``d`` holds at their 0.1.2 value while the bundled file ``bundled`` holds another, as
    "path old (now new)"."""
    out = []
    for dotted, (methods, old) in CHANGED_IN_0_1_3.items():
        if name not in methods:
            continue
        here, now = d, bundled
        for key in dotted.split("."):
            here = here.get(key) if isinstance(here, dict) else None
            now = now.get(key) if isinstance(now, dict) else None
        if here is not None and _same_setting(here, old) and not _same_setting(now, old):
            out.append(f"{dotted} {old} (now {now})")
    return out


def missing_bundled_settings(d: dict, bundled: dict) -> list[str]:
    """The settings (dotted paths; a whole block where the file lacks all of it) that the
    bundled method file ``bundled`` sets to other than the values a method file written before
    0.1.3 is read with where it lacks them, and the method file ``d`` lacks. Those values are the
    default method's as 0.1.2 read it (:func:`uv_defaults`), and IntegrationSettings' defaults
    within a signal's block the file has."""
    defaults = Method.from_dict({}).to_dict()
    signal = _to_plain(IntegrationSettings())
    out: list[str] = []

    def walk(b, f, dflt, prefix):
        for k, v in b.items():
            if k == VERSION_KEY:
                continue
            here = dflt.get(k) if isinstance(dflt, dict) else None
            if not isinstance(f, dict) or k not in f:
                if not (isinstance(dflt, dict) and k in dflt and _same_setting(here, v)):
                    out.append(prefix + str(k))
            elif isinstance(v, dict):
                walk(v, f[k], signal if prefix == "integration." else here, f"{prefix}{k}.")

    walk(bundled, d, defaults, "")
    return out


def _same_setting(a: Any, b: Any) -> bool:
    """Two setting values as a method file gives them (numbers compared as numbers)."""
    if (isinstance(a, numbers.Real) and isinstance(b, numbers.Real) and not isinstance(a, bool)
            and not isinstance(b, bool)):
        return float(a) == float(b)
    return a == b


# ------------------------------------------------------------------ helpers
def _to_plain(obj: Any) -> Any:
    if isinstance(obj, InstrumentModel):
        return obj.to_dict()
    if is_dataclass(obj) and not isinstance(obj, type):
        # a setting marked omit_empty (regions.tic_exclude) is left out while it is empty, one
        # marked omit_default (integration.*.baseline_penetration, regions.window_trace) while
        # it holds its default
        return {f.name: _to_plain(getattr(obj, f.name)) for f in fields(obj)
                if f.metadata.get("setting", True)
                and not (f.metadata.get("omit_empty") and not getattr(obj, f.name))
                and not (f.metadata.get("omit_default") and getattr(obj, f.name) == f.default)}
    if isinstance(obj, dict):
        return {k: _to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_plain(v) for v in obj]
    return obj


def _from_plain(cls: type, d: Any) -> Any:
    if d is None:
        return cls()
    if cls is InstrumentModel:
        return InstrumentModel.from_dict(d)
    if is_dataclass(cls):
        kwargs = {}
        for f in fields(cls):
            if f.name not in d or not f.metadata.get("setting", True):
                continue
            v = d[f.name]
            kwargs[f.name] = _convert_field(cls, f, v)
        return cls(**kwargs)
    return d


def _convert_field(cls: type, f: dataclasses.Field, v: Any) -> Any:
    name = f.name
    if cls is Method:
        mapping = {
            "instrument": InstrumentModel,
            "acquisition": AcquisitionSettings,
            "deconvolution": DeconvSettings,
            "regions": RegionSettings,
            "linking": LinkSettings,
            "ms2": Ms2Settings,
            "small_molecule": SmallMoleculeSettings,
            "polymer": PolymerSettings,
            "quant": QuantSettings,
            "saturation": SaturationSettings,
            "report": ReportSettings,
        }
        if name in mapping:
            return _from_plain(mapping[name], v)
        if name == "integration":
            return {k: _from_plain(IntegrationSettings, sv) for k, sv in (v or {}).items()}
    if cls is RegionSettings and name == "rt_window":
        return rt_window_setting(v)
    if cls is RegionSettings and name == "tic_exclude":
        from ..chrom.tic import tic_exclude_setting

        return tic_exclude_setting(v)
    if cls is RegionSettings and name == "mass_traces":
        if not isinstance(v, bool):
            raise ValueError(f"regions.mass_traces must be true or false, not {v!r}")
        return v
    if cls is RegionSettings and name == "max_mass_trace_regions":
        if isinstance(v, bool) or not isinstance(v, numbers.Integral) or v < 1:
            raise ValueError(f"regions.max_mass_trace_regions must be a whole number of 1 or "
                             f"more, not {v!r}")
        return int(v)
    if cls is AcquisitionSettings and name == "assume_polarity":
        return assume_polarity_setting(v)
    if cls is AcquisitionSettings and name == "uv_ms_delay_ul":
        return number_setting(v, "acquisition.uv_ms_delay_ul", minimum=None, optional=True)
    if cls is AcquisitionSettings and name == "flow_rate_ml_min":
        return number_setting(v, "acquisition.flow_rate_ml_min", optional=True, positive=True)
    if cls is AcquisitionSettings and name == "uv_blank":
        if v is not None and (not isinstance(v, str) or not v.strip()):
            raise ValueError(f"acquisition.uv_blank must be a file path or null, not {v!r}")
        return v
    if cls is IntegrationSettings and name == "height_snr_reject":
        return number_setting(v, "integration.height_snr_reject")
    if cls is QuantSettings and name in ("uv_ms_min_response", "uv_hump_width",
                                         "uv_zone_margin"):
        return number_setting(v, f"quant.{name}")
    if cls is SaturationSettings and name == "uv_delay_min":
        return number_setting(v, "saturation.uv_delay_min", minimum=None, optional=True)
    if cls is AcquisitionSettings and name == "lock_mass_mz":
        if v is None:
            return None
        if isinstance(v, bool) or not isinstance(v, numbers.Real) or not v > 0:
            raise ValueError(f"acquisition.lock_mass_mz must be an m/z (e.g. 554.2615) or null, "
                             f"not {v!r}")
        return float(v)
    if cls is DeconvSettings and name == "adducts":
        return _from_plain(AdductSettings, v)
    if cls is AdductSettings and name == "identify_only":
        return identify_only_setting(v)
    if cls is AdductSettings and name == "additives":
        from ..chem.additives import additives_setting

        return additives_setting(v)
    if cls is DeconvSettings and name == "mono_min_spacing_fwhm":
        return mono_spacing_setting(v)
    if cls is QuantSettings and name == "calibration":
        return _from_plain(CalibrationSettings, v)
    if cls is QuantSettings and name == "merge_adduct_forms":
        if not isinstance(v, bool):
            raise ValueError(f"quant.merge_adduct_forms must be true or false, not {v!r}")
        return v
    if cls is DeconvSettings and name == "harmonic_comb_test":
        if not isinstance(v, bool):
            raise ValueError(f"deconvolution.harmonic_comb_test must be true or false, not {v!r}")
        return v
    if cls is DeconvSettings and name == "charge_isotope_check":
        if not isinstance(v, bool):
            raise ValueError(f"deconvolution.charge_isotope_check must be true or false, "
                             f"not {v!r}")
        return v
    if cls is DeconvSettings and name == "second_charge_state_flag":
        if not isinstance(v, bool):
            raise ValueError(f"deconvolution.second_charge_state_flag must be true or false, "
                             f"not {v!r}")
        return v
    if cls is DeconvSettings and name == "adduct_ratio_bound":
        if (isinstance(v, bool) or not isinstance(v, numbers.Real) or v < 0
                or v == float("inf")):
            raise ValueError(f"deconvolution.adduct_ratio_bound must be 0 (no bound) or a "
                             f"factor above 0, e.g. 10, not {v!r}")
        return float(v)
    if cls is DeconvSettings and name == "adduct_ratio_floor":
        if (isinstance(v, bool) or not isinstance(v, numbers.Real) or not v > 0
                or v == float("inf")):
            raise ValueError(f"deconvolution.adduct_ratio_floor must be a factor above 0, "
                             f"e.g. 1, not {v!r}")
        return float(v)
    if cls is DeconvSettings and name == "quantify_max_components":
        if isinstance(v, bool) or not isinstance(v, numbers.Integral) or v < 1:
            raise ValueError(f"deconvolution.quantify_max_components must be a whole number "
                             f"of 1 or more, e.g. 20, not {v!r}")
        return int(v)
    if cls is DeconvSettings and name == "second_charge_state_min_mass":
        if (isinstance(v, bool) or not isinstance(v, numbers.Real) or v < 0
                or v == float("inf")):
            raise ValueError(f"deconvolution.second_charge_state_min_mass must be a mass in Da, "
                             f"0 or more, e.g. 2000, not {v!r}")
        return float(v)
    if cls is DeconvSettings and name == "charge_isotope_ppm":
        if (isinstance(v, bool) or not isinstance(v, numbers.Real) or not v > 0
                or v == float("inf")):
            raise ValueError(f"deconvolution.charge_isotope_ppm must be a tolerance in ppm "
                             f"above 0, e.g. 10, not {v!r}")
        return float(v)
    if cls is DeconvSettings and name in ("restrain_network_votes",
                                          "shared_evidence_own_columns",
                                          "shared_evidence_elution", "coelution_subset",
                                          "targeted_charge_search", "isotope_offset_walk",
                                          "isotope_offset_shared"):
        if not isinstance(v, bool):
            raise ValueError(f"deconvolution.{name} must be true or false, not {v!r}")
        return v
    if cls is LinkSettings and name in ("identify_read_off", "mark_evidenced_only",
                                        "split_isobaric_forms", "isobaric_decoder_evidence",
                                        "trim_untracked_forms"):
        if not isinstance(v, bool):
            raise ValueError(f"linking.{name} must be true or false, not {v!r}")
        return v
    if cls is LinkSettings and name == "isobaric_min_percent":
        return isobaric_min_percent_setting(v)
    if cls is LinkSettings and name == "isobaric_min_form_percent":
        return isobaric_min_form_percent_setting(v)
    if cls is IntegrationSettings and name == "timed_events":
        out = []
        for ev in v or []:
            if isinstance(ev, IntegrationEvent):
                out.append(ev)
            elif isinstance(ev, dict):
                out.append(IntegrationEvent(float(ev.get("time", 0.0)), str(ev.get("event", "")), ev.get("value")))
            elif isinstance(ev, (list, tuple)) and len(ev) >= 2:
                out.append(IntegrationEvent(float(ev[0]), str(ev[1]), ev[2] if len(ev) > 2 else None))
        return out
    return v
