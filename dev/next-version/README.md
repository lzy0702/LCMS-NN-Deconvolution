# Next version: work in development

**Status: a record. Nothing in this directory is part of the package.** The work it describes was
paused on 2026-12-07 and taken up again on 2026-12-09; the fold/split fix and the decoder rule are
now in `src/` as method settings (`linking.isobaric_decoder_evidence`,
`deconvolution.restrain_network_votes`), with tests, and were measured again there (the results
equal the prototypes'; see `docs/changes.md`, "In development: the next version"). The reader
fixes, the peptide method and training recipe v6 are in `src/` too. `prototype.diff` is kept as
the record of what was measured here; it was written against 0.1.3 (commit cc41c38) and no
longer applies to this branch.

## What is here

| path | what | state |
| --- | --- | --- |
| `prototype.diff` | the prototypes as a diff against `src/lcmsdeconv` of 0.1.3 (commit cc41c38); superseded by the settings now in `src/`, and no longer applies | scratch code, switched by environment variables and private settings, defaults unchanged; not reviewed, no tests |
| `tools/` | the scripts that ran the measurements and built the tables | written for one machine's scratch directory (`$SP`, `$UPLOADS`); a record, not runnable as they are |
| `reports/REPORT.md` | the measurements, items 1-7, with commands | items 1-6 spot-checked, item 7 checked against the score and trace files |
| `reports/item8_screen_unreviewed.md` | item 8, step 1: the two runs that hold the lost species, with the fold/split prototypes | not reviewed |
| `reports/rda_score/`, `reports/*.md` | scores and summary tables behind the report | as the report |
| `reports/logs/` | which jobs ran and with which settings | 58 of item 8's 63 queued jobs finished; their raw outputs are not kept here |
| `detection_plan.md` | a four-phase plan for detecting more (benchmark, trace test, calibrated score, trained judge), with the phase 1 baseline of 2026-12-14 and notes from this branch | a plan; phase 1 measured outside this branch, nothing else built |
| `diagnosis/` | why the v5 networks report more than the comb: the diagnosis, its independent check, the classification of the reports, and a training recipe that was designed and found wanting | checked independently once |

## The prototypes in `prototype.diff`

- **Decoder rule for network predictors** (settings `vote_top2_after_z1`, `state_min_top1`,
  `vote_iso_veto`; passed through `PRE014_SETS`): no second-choice vote on a bin whose first choice
  is z = 1; a charge state counts only if a first-choice vote names it; in isotope mode a vote
  whose charge differs from the isotope reader's is dropped.
- **Fold and split with the decoder's evidence** (`PRE014_U`, digits 1, 2, 3):
  U1, an excess the profile test finds in a parent's adduct column that fails only the count of
  confirmed charge states is split out when a decoder-found species was folded into that column;
  U2, the same when the template fit moved a decoder candidate with enough voted charge states
  onto the parent; U3, with such evidence the co-eluting sources the excess is attributed to are
  bounded by what their forms can hold.
- **Variants measured and not recommended**: the fold correlation limit (`PRE014_FOLD_R`; 0.90 keeps
  the species but sits 0.007 from it), the state rule above a share of the vote weight
  (`PRE014_S1_SHARE`), first-choice votes only ("h"), a background cut at 0.5.
- **Zero-signal rule** (`deconvolution.drop_no_signal`): a species whose main charge state has no
  scan with signal around its apex is dropped. Removes at most 3 reports per configuration on the
  four public runs, no true species.

## Where the measurements stand

- The decoder rule lowers the reports not confirmed on the four public runs (GW5 96 -> 78, GC5
  89 -> 82) and loses no paper, SI or traced species, but each network loses one reviewed species
  of Confidential sample 1 in one run. That species is lost in `fold_adduct_forms`, not in the
  decoder, and 0.1.3 loses it too (the comb in one run, GW5 in the other).
- With U1+U2+U3 the species is reported in both runs by the comb, both networks and every decoder
  configuration tried (`reports/item8_screen_unreviewed.md`). Not yet known: what the prototypes
  add or lose on the other nine runs, the public runs and the synthetic presets, where true adduct
  forms must stay folded.

## To continue

1. Score item 8 on all 11 runs, the four public runs and the synthetic presets (rerun the jobs
   of `reports/logs/queue8.txt`; about 100 s each).
2. If no reviewed row or true species is lost and true adduct forms stay folded: write U1-U3 and
   the decoder rule into the package as method options with tests, and measure again.
3. Peptide support and the retraining recipe are not started. `diagnosis/design.json` and
   `diagnosis/dx-verify.json` hold the last recipe draft and what was wrong with it.

## Decisions of 2026-12-07 on the public data

- **Peptide data**: the 37 full-profile Agilent runs (`MAA-01-NNN_MS_<date>`, converted from
  Zenodo 15198131) are the main peptide data for development and scoring. The other converted
  files (the smaller Agilent runs, the centroided Waters and Mendeley runs) are secondary. Not
  started; one of the 37 files is fetched.
- **siRNA product reported about 19 Da low** (Zenodo 18592075): diagnosed and fixed on
  2026-12-09. The fix is in the source (`deconv/decode.py`, `dedupe_adduct_candidates`) with its
  tests, measured with the comb on the two 2D-LC runs, the four public runs, the 11 runs of
  Confidential sample 1 and four synthetic presets; not measured with the networks. Cause and
  numbers: `public_oligonucleotide_data.md` and `docs/changes.md`.
- **Charge states, two prototypes** (2026-12-10; in the package since the same day, see
  section 5 of the note and `docs/changes.md`): for spectra without
  resolved isotope peaks, comparing the envelopes of the charge states in the neutral-mass
  domain; and a theoretical isotope pattern as the reference of the test. Method, numbers and
  limits: `charge_state_checks.md`.
- **Single charge state** (user's note, 2026-12-10): in manual interpretation a species with one
  charge state is usually not taken into the final result (multiply charged analytes; small
  molecules excepted). Nothing is dropped on this ground. Measured: `charge_state_checks.md`, section 4
  (dropping such species would lose 7 species the papers list, so they can be marked, not
  dropped). Agreed by the user on 2026-12-10: such species are marked and listed in a table of
  their own, the envelope comparison and the check against theory go into the package, all for
  listing and marking only.
  Also agreed that day: the mark counts confirmed charge states, not listed ones; a
  theoretical pattern as the fallback reference is recorded and not implemented for now
  (`charge_state_checks.md`, section 5).
- **Paper and deposit correspond** (checked 2026-12-09: UV peak areas, acquisition settings,
  retention times, masses; the differences are listed in `public_oligonucleotide_data.md`). The
  2D-LC runs can serve as reference data with Tables S2 and S4 as the expected species.

## Planned: processing speed (agreed 2026-12-10)

Agreed with the user on 2026-12-10: speeding up the processing goes into the next version.

Acceptance (user's ruling of 2026-12-10): the results must not change in substance. The species
list, the charge states and the assignments stay the same; masses, amounts and scores may differ
in the last digits of the floating-point value (a different order of additions, another
implementation of `exp`), and nothing more. The first step (plain numpy changes) is still
expected to be bit-identical; the tolerance is for the compiled kernels of the second step.
Checked by the full tests and by comparing results before and after on the public runs.

What was measured (0.1.3 at e914257, one core, comb network v6, CPU):

- One public peptide run (Agilent Q-TOF, mzMLb of 1.5 GB, 708 scans, 289 million points,
  about 408 000 points per scan): reading 25 to 30 s, processing 265 s. Of the processing,
  the network is about 36 s (18 calls). The rest is numpy work on whole arrays, single-threaded:
  refining candidate masses about 98 s (`deconv/decode.py` `refine_candidate_masses` and
  `_mean_shift`, 17 881 calls; `deconv/refine.py` `_refine_mass`, 167 calls of 0.28 s, most of
  it sorting, converting and clipping the whole frame again), summing and resampling frames
  about 85 s (`core/profile.py` `_sweep`, `local_spacing`, `sample_widths`; `nn/grid.py`), noise
  estimate 7 s, NNLS 6 s, features 6 s.
- A GPU (T4) makes the network 5 to 7 times faster and the whole run only 1.08 to 1.14 times
  faster on these files, so the GPU is not the lever here.
- One public oligonucleotide run (Orbitrap, 589 scans, 2.9 million points): processing 91 s, of
  which the network 41 s (40 calls) and a whole-grid `argsort` in
  `nn/infer.py` `ChargePredictor._predict_whole` 12 s; `isotopes_contradict_charge` 6 s.

Where the time can be saved without changing results:

- keep the sort order and the union axis of a frame once per frame instead of rebuilding them
  for every candidate;
- do the per-candidate work (`_refine_mass`, `_mean_shift`, `isotopes_contradict_charge`) on the
  local m/z window of the candidate, not on the whole frame;
- in `_predict_whole`, replace the whole-grid `argsort` by a partial selection where only the
  top bins are used;
- reading is about a tenth of the total and is bounded by gzip decompression in HDF5; it is not
  a target.

A profile kit for Windows (drag a file onto a `.bat`; machine data, fixed small tests, read and
process times, a sampled breakdown by function) was given to the user on 2026-12-10 to measure
several machines; its results decide the order of the items above. The kit is not in the
repository.

### Results of the profile kit on four Windows machines (2026-12-10)

0.1.3 at e914257, Python 3.14, comb network v6 on the CPU, one run per machine and file. The
species lists were identical on all four machines for each file (same result digest).

Public peptide run (Agilent Q-TOF, profile, 708 scans, 289 million points; 75 species), seconds:

| CPU | cores | read | process | of which network | rest |
|---|---|---|---|---|---|
| Core Ultra 7 270K Plus (desktop) | 24 | 14.7 | 167.6 | 27.2 | 140.4 |
| Xeon w5-3535X (virtual machine) | 32 | 19.8 | 231.9 | 18.7 | 213.2 |
| Core Ultra 7 258V (laptop, balanced power plan) | 8 | 24.6 | 262.2 | 25.8 | 236.4 |
| Core Ultra 9 185H (laptop, 5 GB of memory free at the start) | 16 | 23.7 | 274.2 | 23.3 | 250.9 |

Public oligonucleotide run of Zenodo 21958692 (timsTOF, centroided, 2002 scans, 10.5 million
points, method `iprp_neg_oligo`; 399 species in 58 regions, results not evaluated), seconds:

| CPU | process | of which network (111 calls) |
|---|---|---|
| Core Ultra 7 270K Plus | 161.7 | 62.4 |
| Xeon w5-3535X | 179.6 | 45.7 |
| Core Ultra 7 258V | 217.2 | 75.0 |
| Core Ultra 9 185H | 225.9 | 64.9 |

What this says for the plan:

- The time follows the speed of one core, not the number of cores: 32 cores are slower than 24,
  8 cores about equal 16. Outside the network calls one core works and the others idle.
- Profile data (peptide run), share of the processing on the fastest machine: summing and
  resampling 35 % (`core/profile.py` 43.8 s, `nn/grid.py` 15.6 s), refining candidate masses
  28 % (`deconv/decode.py` 27.6 s, `deconv/refine.py` 19.8 s; `_refine_mass` alone 17 to 45 s
  across the machines), network 16 %. The same order on all four machines.
- Centroided oligonucleotide run: network 26 to 39 %, then `_mean_shift` (16 to 24 s),
  `ChargePredictor._predict_whole` (11 to 22 s, mostly one `argsort`),
  `isotopes_contradict_charge` (11 to 17 s), `smooth_mass_histogram` (7 to 10 s).
- Reading is 15 to 25 s for the 1.5 GB file, nearly all of it decompression; a second read with
  the file in the system cache saves only 2 to 6 s.
- To add to the items above: processing regions in parallel (9 regions in the peptide run, 58 in
  the oligonucleotide run; the machines have 8 to 32 cores). To be measured: whether threads
  suffice (the numpy sorts and searches release the interpreter lock) or processes are needed,
  the memory this costs, and that results stay identical.

### Compiled kernels (numba), measured 2026-12-10

`deconv/decode.py` `_mean_shift` as it is against the same loop compiled with numba 0.68.1
(synthetic frame of 408 000 sorted points, 4000 starts): 242 against 44 microseconds a call with
a window of about 170 points (5.5 times), 205 against 104 with about 840 points (2.0 times). The
positions differ by at most 1e-9 and are bit-identical in 12 or 13 of 4000 calls: numpy sums
pairwise and has its own `exp`, the compiled loop adds in order.

Order of work:

1. Plain numpy, bit-identical: sort a frame once and keep the order (`_refine_mass` sorts and
   clips the whole frame again for every component), per-candidate work on the local window, a
   partial selection instead of the whole-grid `argsort` in `_predict_whole`; regions in
   parallel.
2. numba for the loops of many small array operations (`_mean_shift`,
   `isotopes_contradict_charge` and the like), optional as in the synthesis code: without numba
   the numpy path runs. Results within the tolerance above.
3. The summing and resampling code (`core/profile.py`) is vectorised already; compiling it as it
   is gains nothing. It needs another algorithm (merging the scans, which are sorted, instead of
   sorting all pieces; fused loops without temporaries). Not measured.

Not suitable: PyPy (numpy, h5py and onnxruntime are missing or slower there). Cython, C or Rust
extensions would be as fast as numba but need a build for every platform and Python version,
where the package is pure Python today.

## Planned: instrument kind and resolving power (agreed 2026-12-10)

Agreed with the user: the resolving power is measured on the run and can be used in place of the
method's number, and the user can state the instrument kind (quadrupole, ToF, Orbitrap, FT-ICR)
and the resolving power by hand. Not started.

What there is today (commit e914257):

- `instrument.kind` is `tof`, `orbitrap` or `fticr`. The kind decides how the resolving power
  changes with m/z (constant, m/z^-0.5, m/z^-1) and whether charges are read from the isotope
  spacing by default (Orbitrap and FT-ICR). There is no kind for a quadrupole and no code that is
  particular to one instrument model: the Waters RDa is `kind: tof` with its own numbers
  (resolving power 15 000 at m/z 800, a monoisotopic mass from 1.5 peak widths of isotope
  spacing instead of 2.0, the lock mass). The other settings in which `rda_iprp_neg_oligo`
  differs from `iprp_neg_oligo` belong to the experiment (tripropylamine adducts, the +177 unit,
  the split of isobaric forms, UV, integration), not to the instrument.
- `instrument.resolution` comes from the method file and is used for the template peak shapes,
  the mass refinement windows, the decision on a monoisotopic mass, the tolerance between
  neighbouring masses and the networks' isotope channels. It can be changed only in the method
  file; the command line has `--mono-min-spacing-fwhm` and nothing for kind or resolving power.
- The width of the isotope peaks is already measured on every species that has a monoisotopic
  reading, as a ratio to the method's model (`process.run_peak_width`, the median over the
  run's species). It serves one purpose: above 1.4 the run gets a warning and no monoisotopic
  mass. The ratio is not written to `results.json` and is not fed back.

To do:

1. **Measure and record.** For every profile run, measure the peak width on peaks that are
   isolated, not saturated and resolved to single isotope peaks (the lock-mass ion and singly
   charged background ions are the best), fit the kind's law, and write the result to
   `results.json` and the report: the resolving power and the m/z it holds at, the number of
   peaks behind it, and its ratio to the method's number. A run warning where the two differ by
   more than a limit to be set from data.
2. **`instrument.resolution: auto`** uses the measured value. A number in the method stays a
   number (a validated method keeps fixed settings); the bundled methods keep theirs until the
   measurement is shown to be at least as good on the reference runs.
3. **By hand.** Kind and resolving power as command-line options of `process` (and of the
   desktop application's method form), over the method file's values, recorded in the results
   like every other override.
4. **A quadrupole kind.** A quadrupole at unit resolution has a peak width that is constant in
   m/z (about 0.6-0.7 Da), so its resolving power rises with m/z (exponent +1) and isotope
   peaks stand apart only for singly charged ions. What this means for the grid step, the
   templates, the monoisotopic rule and the charge estimators is to be worked out; the networks
   were not trained on such spectra, so the comb is the estimator until a network is measured.
   No quadrupole run is at hand: public data are needed before anything can be claimed.

Limits known in advance:

- Centroided data cannot be measured; kind and resolving power then come from the method or
  from the user.
- An envelope whose isotope peaks are not resolved has the width of the envelope, not of the
  instrument, and must not enter the measurement; a saturated peak reads wide (a Gaussian
  clipped at a quarter of its apex reads 1.7 times as wide).
- Results change with the measured value, which is why it is recorded with them.

5. **Instrument and experiment as two blocks** (agreed 2026-12-10). A method file is put
   together from an instrument block (kind, resolving power, lock mass, saturation, the limit
   for a monoisotopic mass) and an experiment block (compound class, adducts, chromatography,
   integration, UV), so that one experiment can be run on another instrument without copying
   the method. The bundled methods are split accordingly; a method file written as today must
   still load.

Open: whether the RDa still needs its own limit of 1.5 peak widths once the resolving power is
measured on the run. Quadrupole data: the user will look for it later.

## Planned: finding more of what is there (agreed 2026-12-10)

Where the misses are, from the 11 runs of Confidential sample 1 with v6 window (92 reviewed rows,
26 not found; rows looked at one by one, causes mostly not yet established):

| kind | rows | examples | state |
| --- | --- | --- | --- |
| no report anywhere near | 13 | n-1 (7784 Da) in five runs at 1.3-3.4 %; early eluters at 7893 Da (four rows) and 7034 Da (two rows) at 0.6-0.9 % | the step that loses them is not known |
| beside a much stronger species (within 0.3 min; 16-42 Da or +177 Da away) | 8 | the phosphodiester form 16 Da below the main species (3.5 % and 2.7 %); a product of 4.0 % at the API's mass + 177 Da | the last one checked: it is listed as the API's +177.16 form beside its parent; the others not checked |
| at the mass of a reported species, or within 2 Da of one | 5 | a second chromatographic peak of the same mass (two rows); 1.6-2.1 Da from a co-eluting species (three rows) | known, not built |

On the synthetic presets v6 window finds 82 % of the detectable species of 10 % and more, 66 % of
those of 1-10 % and 35 % of those of 0.1-1 %. The four public Orbitrap runs are at 49 of 49 and
measure no further gain.

Order of work agreed with the user (the first item after the test package is delivered):

1. Trace the 13 rows without a report to the step that loses them (charge estimate, decoder,
   evidence test, area limit); one suspect on record is the evidence test rejecting everything
   in a region that holds only weak species.
2. A targeted search from what the user states: from the sequence or composition, the masses of
   the expected impurities (n-1, n+1, phosphodiester, depurination, adduct families), each tested
   on its extracted-ion trace with a lower limit.
3. A search led by UV: under every integrated UV peak without an MS species, the scans are
   searched again with relaxed limits.
4. Species beside a strong one: retention-time difference and charge distribution decide between
   an adduct form and a species of its own; what stays undecided is marked for review and not
   counted into the parent. The +177 unit gets a retention-time condition.
5. A second chromatographic peak of one mass reported on its own; two components fitted where
   the mass drifts across a peak.
6. A separate table for candidates with weak evidence, for the review by a model that reads
   figures and then by a person.

Retraining the networks again is not first: v6 found one or two rows more than v5.

### Item 1: where the 13 rows are lost (traced 2026-12-10)

Each of the 11 runs was processed again (v6 window, fold/split fix on) with the stages of
`deconvolve_spectrum` recorded for every region around a missed row; where a candidate was
dropped, the test that dropped it was asked again with one condition relaxed at a time. Species
counts of the traced runs equal those of the scored runs.

| step that loses the row | rows | which |
| --- | --- | --- |
| `drop_shared_evidence` after an accepted fit | 3 | n-1 (7784 Da) in runs 3, 9 and 10 (1.3 %, 3.4 %, 1.9 %): two charge states pass the gate and the fit is accepted at 7784.7 Da, then 86-96 % of the fitted intensity counts as shared, because the component's "+2 TPAO" columns lie 0.15-0.19 m/z from the base columns of the co-eluting hydrolysed API (8104.8 Da), whose coefficients are 5-6 times larger |
| the co-elution test of the candidate gate | 2 | n-1 in run 4 (1.9 %) and 7035 Da in run 7 (0.9 %): three or four charge states pass once the test is off |
| the gate, one charge state only | 3 | 7893.5 Da in runs 1 and 11 (0.6 %), 7034 Da in run 8 (0.6 %) |
| the gate, no single condition rescues it | 3 | n-1 in run 2 (1.5 %), 7892-7894 Da in runs 7 and 8 (0.8-0.9 %) |
| no votes for the mass in any region | 2 | 7382 Da in run 8 (0.9 %), the depurination product in run 10 (0.7 %) |

The same two rules lose rows of the other kinds as well: the co-elution test rejects the
phosphodiester forms of 3.5 % and 2.7 % (runs 2 and 8), the API + H2S form of 1.5 % (run 5) and
two "+32" products; shared evidence drops three more accepted fits whose adduct columns fall on
the base or adduct columns of a stronger neighbour.

What follows for the work:

- `drop_shared_evidence` judges a component on all its columns, adduct columns included. A
  component whose own (base) columns still span two charge states after the shared adduct
  columns are set aside should stay. This is the cheapest change and concerns the largest row
  (3.4 %).
- The co-elution test compares every state with the strongest one. A subset of states that
  co-elute with each other should be enough.
- One-state candidates need the targeted search below; relaxing the gate alone would let
  everything through.
- The two rows without votes are for the search from stated masses (item 2).

Each change is to be built as a method setting and measured on all sets before a default moves.

### Looking for further charge states from one confirmed state (proposed by the user 2026-12-10)

Case: the 3206.4 Da species of the public IP-HILIC NC run (apex 10.52 min, 0.1 % of the base).
Its charge 3 is beyond doubt: seven isotope peaks 0.334 m/z apart, 12-20 thousand counts per scan
at the tallest peak. The species is reported today only because second-choice votes of the network happen
to fall on charges 2 and 4; with the vote restraint on, one state is left and the method's
two-state rule removes it.

Looked for at the positions the charge-3 isotope peaks predict (± 8 ppm), scan by scan:

| | charge 2 | charge 4 |
| --- | --- | --- |
| recorded points at 5 predicted positions in the 10 scans of the peak | 5, all in the 5 apex scans | 2 |
| expected from 400 control positions nearby (0.25-0.35 % hold a point) | 0.06-0.18 | 0.05-0.18 |
| the same positions in 12 scans after the peak | 0 | 2 |
| heights of the points | 2.8-3.6 thousand | 1.8-2.0 thousand |
| lowest peak heights the instrument recorded near these m/z | 2.3-2.9 thousand | 1.6-2.0 thousand |

The neighbouring species at 9.54 min (monoisotopic mass 1.00 Da higher, ten times stronger) shows
charge 2 at 11 % and charge 4 at 7 % of charge 3 in every scan. At that proportion charge 2 of
the 3206.4 Da species is about 2 thousand counts at its tallest isotope peak: just under what
the instrument records, so only single points of single scans come through. In the region's
summed spectrum these points stand 1.0 m/z apart (positions M, M+2 and M+4 hold points, M+1 and
M+3 none), which a blind reading takes for charge 1. Charge 2 is therefore present and can be
shown, but only by a search that knows where to look; charge 4 cannot be told from chance.

Plan (a method setting, off until measured):

1. Start from a state confirmed by resolved isotope spacing, including candidates that have
   only this state.
2. Template: the measured isotope peaks of that state and its elution profile.
3. For the neighbouring charges, count the recorded points at the predicted positions within the
   species' own peak, scan by scan, against the occupancy of control positions nearby (this
   holds for data the instrument cuts below a limit); for profiles without such a cut, a
   template-weighted sum against the noise. Points must lie in the scans of the peak.
4. A state found this way is marked as found by the targeted search and counts towards the
   two-state rule; a candidate left with one state stays listed apart.
5. Measure together with the vote restraint on all sets: the restraint removes accidental
   votes, the search puts back the states that are really there.

### The three settings, built and measured (2026-12-10)

Built as `deconvolution.shared_evidence_own_columns` (S), `deconvolution.coelution_subset` (C)
and `deconvolution.targeted_charge_search` (T), all off by default. Confidential sample 1 was
processed on the local machine only, the public runs on a rented CPU machine. Window-view v6
network, bundled methods, fold/split fix on.

Confidential sample 1 (11 runs, 92 reviewed rows; scorer of the reviewed table):

| settings | rows found | with identify-only forms | reports | matched | adduct forms | duplicates | outside the table |
| --- | --- | --- | --- | --- | --- | --- | --- |
| none | 66 | 66 | 101 | 61 | 17 | 1 | 22 |
| S | 69 | 69 | 103 | 63 | 15 | 1 | 24 |
| C | 68 | 69 | 101 | 62 | 17 | 2 | 20 |
| S and C | 71 | 72 | 103 | 63 | 16 | 2 | 22 |

Two counts of the rows found are listed (decided 2026-12-11). "Rows found" is the scorer's:
a reviewed row is found by a report. "With identify-only forms" also counts a row that a
species listed apart under an identify-only adduct form (+177.16 and its combinations; such a
species is no report) answers within the same tolerances (1.5 Da, the row's retention-time
tolerance). The scorer writes both.

- S finds the n-1 impurity in runs 3, 9 and 10 (7784.6-7784.7 Da; 0.35 %, 1.50 % and 1.03 %
  against 1.3 %, 3.4 % and 1.9 % in the table: its two-adduct forms, which lie on the
  neighbour's envelopes, are no longer counted). No row is lost. Two reports come (7787.4 Da
  at 12.80 min in run 3, 0.56 %, 2.6 Da from the n-1 species beside it; 8086.9 Da at 13.10 min
  in run 11, 1.08 %) and two go (8620.6 Da in run 3, 8587.0 Da in run 11).
- C finds the phosphodiester form in runs 2 and 8, the API + H2S form in run 5 and the 7034 Da
  early eluter in run 7. Two rows found before no longer score, both through what follows the
  gate, not through the gate:
  - run 5, 8296.5 Da (2.5 %): still reported (8296.33 Da at 13.35 min), but the newly found
    8119.98 Da species at 13.32 min now takes it as its +177.16 form (0.81 Da off the form's
    mass, half the parent's amount), and the scorer does not match adduct forms to rows;
  - run 6, the phosphodiester form at 8247.85 Da (2.0 %): it was reported by the split from the
    main species' +TPAO form. With more species in the fit the candidate holds 9 % of the form
    in place of 14 %, under the split's 10 % limit, and is only named in a note on the parent.
  Amounts move where a species found anew shares envelopes with one found before: in run 1 the
  8236.3 Da row goes from 6.26 % to 2.97 % (table 8.0 %) beside a new report of 6.23 % at the
  same mass 0.1 Da away, which the scorer counts as a duplicate; in run 8 the phosphodiester
  form's all-forms amount is 10.1 % (table 2.7 %; base form 3.0 %), its sodium forms holding
  ions that follow the main species' profile.
- T is for resolved isotope peaks and does not act here: two runs processed with it give the
  same species, amounts, charge states and flags.

Four public Orbitrap runs (analysis windows; 20 species of the paper and 29 of its SI; A is
`restrain_network_votes`; "one state" counts whole runs):

| estimator, settings | reports | paper + SI | confirmed by trace | not confirmed | marked one state |
| --- | --- | --- | --- | --- | --- |
| v6 window, none | 298 | 49 of 49 | 136 | 97 | 102 |
| v6 window, S | 300 | 49 | 138 | 97 | |
| v6 window, C | 300 | 49 | 136 | 99 | |
| v6 window, T | 318 | 49 | 135 | 116 | 57 |
| v6 window, S C T | 322 | 49 | 137 | 118 | 59 |
| v6 window, A | 271 | 48 | 132 | 79 | 91 |
| v6 window, A T | 308 | 49 | 136 | 106 | 51 |
| comb, none | 232 | 49 | 116 | 59 | 68 |
| comb, T | 240 | 49 | 116 | 67 | 31 |
| comb, S C T | 243 | 49 | 118 | 68 | 32 |

- T in the isotope-peak test: 103 states of 99 species confirmed by the count (v6 window;
  comb 82 states of 79 species). Recorded points per state: 4 to 50, median 12, on 5 to 48 %
  of the slots; expected by chance 0.3 (median); p from 1e-4 down to 1e-98, median 1e-13.
  Among them the charge-2 state of the 3206.4 Da species (5 points of 60 slots, 0.4 expected).
- T at the gate: 26 reports added and 6 gone with v6 window (8 added with the comb). Of the 26,
  21 are not confirmed by their extracted-ion traces; four are 0.1 % of the base or more
  (7173.3 Da at 16.51 min, 0.59 %, IP-HILIC GalNAc; 6851.1 Da and 6762.0 Da at 19.2 min, 0.64 %
  and 0.38 %, IP-RPLC GalNAc; a +3Na form). They are classified in the next section.
- A with T: the 3206.4 Da species is found again, as planned. But T adds 43 reports
  beside A's list and 6 go; 29 of the 43 are not confirmed: 308 reports and 106 not confirmed
  against 271 and 79 with A alone. The pair as built does not give A's cleaner list with nothing lost.

Synthetic presets (seven presets, twelve seeds each, 84 runs; a report counts as matched when it
is a species of the truth; the last four columns are the detectable species found, by amount):

| estimator, settings | reports | matched | precision | 10 % and more (228) | 1-10 % (145) | 0.1-1 % (144) | 0.01-0.1 % (59) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| v6 window, none | 620 | 360 | 0.581 | 188 | 95 | 51 | 22 |
| v6 window, S | 650 | 367 | 0.565 | 188 | 95 | 57 | 22 |
| v6 window, C | 621 | 360 | 0.580 | 188 | 95 | 51 | 22 |
| v6 window, S C T | 660 | 368 | 0.558 | 188 | 95 | 57 | 22 |
| v6 window, A | 533 | 363 | 0.681 | 188 | 96 | 52 | 23 |
| v6 window, A T | 538 | 364 | 0.677 | 188 | 96 | 52 | 23 |
| comb, none | 586 | 350 | 0.597 | 189 | 94 | 44 | 19 |
| comb, S C T | 611 | 355 | 0.581 | 189 | 95 | 48 | 19 |

- S finds six more of the species of 0.1-1 % and adds 30 reports, of which 7 are species of
  the truth: 14 of the 30 on the `oligo_rda` preset (2 matched), 5 each on the centroided
  oligonucleotide and the protein presets (1 matched each). On synthetic data a charge
  misreading can have base envelopes of its own at two measured states more often than the
  real runs showed (two reports more on each real set).
- C changes one report in 84 runs.
- T changes little here (two to five reports, one matched): the synthetic runs do not hold the
  many weak ions the real Orbitrap runs do.
- A keeps what it showed before: 87 reports fewer and three species more.

Open before any of the three can be a default: the four points below, of which the first
three were worked through the same day (next section) and the peptide runs the day after.

1. C: keep the two rows.
2. T at the gate: classify the added reports.
3. S: find what tells its unmatched synthetic reports from the n-1 rows it keeps.
4. The peptide runs (36) with all three.

### The open points of the three settings, worked through (2026-12-10)

**C, row of run 5 (8296.5 Da, 2.5 %): no change to the package.** The species is still
reported, at 8296.33 Da and 13.35 min, and listed as the +177.16 form of the 8119.98 Da species
that C finds 0.03 min away (176.35 Da apart, 0.49 of that species' amount). A closer mass
condition is not supported: the eleven +177.16 forms read apart average +177.24 Da with a
standard deviation of 0.49 Da, so 0.9 Da off is under two standard deviations; the other
marked forms in these runs lie 176.8-177.3 Da from their parents, folded ones 176.3-178.4 Da.
A retention-time condition gives nothing: marked forms elute 0.03-0.13 min from their
parents. The masses do not decide either: product + H2O is 8296.03 Da and (API + 2 O) +
177.3 is 8296.2 Da, and without C a second 8296.12 Da feature at 13.58 min is already folded
into the 8118.92 Da species at 13.60 min. What changes is how the row is counted: the scorer
does not match a species listed apart as an adduct form to a reviewed row. Counting a species
that is listed under an identify-only form as found, this is the only row of the 92 that
differs: C 68 becomes 69, S and C 71 becomes 72. Both counts are listed from here on. The
species that answers the row holds one confirmed charge state (`no_second_charge_state`).

**C, row of run 6 (phosphodiester form, 8247.85 Da, 2.0 %): the form floor is a setting.** The
split's candidate failed one condition, 10 % of its form (`MIN_FORM_SHARE`): 8.9 % with C
against 14.4 % without, at 0.52 % and 0.72 % of the run, z 27.9 and 25.2. The form's amount is
what the column holds, the parent's +TPAO form, the excess itself and 2750-2950 counts that
follow a co-eluting 8070.8 Da species, so the share moves with the fit. What the floor stops,
over the 44 results of Confidential sample 1 (none, S, C, S and C) and the 12 synthetic
`oligo_rda` runs (none, S, C, S C T): this row, and in two synthetic runs excesses of
0.01-0.04 % of the run that the run floor (0.5 %) stops as well. Every other split or
candidate holds 23 % of its form or more on the real runs, 15 % on the synthetic ones. `linking.isobaric_min_form_percent` (10 as before) now sets it. Run 6 processed again
with the floor at 0 (the other ten runs hold no candidate under 10 %, so they are as before):

| settings | floor 10: rows found | with identify-only forms | floor 0: rows found | with identify-only forms |
| --- | --- | --- | --- | --- |
| none | 66 | 66 | 66 (run 6 identical) | 66 |
| C | 68 | 69 | 69 | 70 |
| S and C | 71 | 72 | 72 | 73 |

The row comes back at 8248.54 Da, 13.88 min; the scorer reads 0.26 % for it (0.49 % without
C, 2.0 % in the table). One other split of run 6 (8582.5 Da, itself listed as the +2TPAO form of the
product, no report) returns to a candidate: part of its excess now goes to the split species,
and the rest is 0.34 % of the run. Reports 101 and 103 as before.

**T at the gate: the 26 added reports (v6 window, public runs).**

| what | reports | not confirmed by trace |
| --- | --- | --- |
| a further charge state confirmed by the search in the isotope-peak test | 16 | 15 |
| two states by the ordinary isotope-peak test | 2 | 1 |
| one charge state, listed apart with the one-state species | 7 | 5 |
| a report of the list without T, moved 0.07 min | 1 | 0 |

- The 16: 5 to 21 recorded points where 0.2-0.7 are expected (one at 21 where 8.5 are
  expected, p 9e-5, the weakest), amounts 0.003-0.64 % of the base. The two largest are in
  the IP-RPLC GalNAc run at the main species' retention time: main + 57.0 Da (0.64 %) and
  main - 32.1 Da (0.38 %), the latter beside main - 16 Da at 3.7 %, a second
  sulfur-to-oxygen exchange. "Not confirmed" is the harness's extracted-ion check, which
  such weak species seldom pass; under the charge-state rule these are two-state species.
- The 7 at one state include the largest addition without a second state (7173.3 Da at
  16.51 min, 0.59 %, main + 379.3 Da, IP-HILIC GalNAc) and one report of the list without T
  that moved 0.22 min (4701.8 Da). They are marked and listed apart as
  any one-state species is, so the table of weak evidence asked for in point 2 exists.
- The 6 reports that go: two are the moved reports' old places; one-state 3554.0 Da (0.001 %);
  a +3Na form (4907.0 Da, 0.26 %) whose amount the moved 4899.7 Da report now holds; and two
  that were confirmed by their traces, 6672.9 Da (0.03 %, two confirmed states) and 5976.3 Da
  (0.005 %, one). In place of 6672.9 Da the list holds 6414.9 Da at the same retention time
  (0.009 %, its charge-3 state confirmed by the search with 10 points where 0.26 are
  expected), with adduct columns (+2K, +DIPEA+K, +2DIPEA+K) that take 72 % of its forms:
  6414.9 + 2 DIPEA is 6673.4 Da. A species admitted on a weak state has taken a stronger,
  confirmed report as its adduct form.
- With A, T adds 43 reports: 29 with a state the search confirmed, 14 without.

Decision: no gate rule tied to A and no new table. What is to mend before T can be a default
is the last case: a species the targeted search admits should not take as its adduct form a
species that was reported without it (the shared-evidence rule S judges the opposite
direction: S, C and T together lose the same two reports).

**S: what its added synthetic reports are.** With S the 84 synthetic runs hold 44 species the
runs without S do not (within 0.05 Da and 0.06 min): 10 are species of the truth, 34 are not.

| | species of the truth (10) | others (34) |
| --- | --- | --- |
| one charge state, listed apart | 3 | 20 |
| two or more confirmed charge states | 7 | 14 |
| base form under 0.4 of the species' own forms | 0 | 12 |
| base form 0.4 or more | 10 | 22 |

- The one-state mark takes 20 of the 34 out of the main list, and 3 of the 10 true ones with
  them (as it does everywhere: 163 one-state species without S, 44 of them true).
- The base form's share of the species' own forms: 0.49-1.0 for the true ones, under 0.4 for
  12 of the others (0.04-0.38). On Confidential sample 1 the three n-1 rows S gains have 0.45,
  0.88 and 0.88, and of its other additions one non-report has 0.29. A limit of 0.4 would
  drop 12 of 34 and keep every true species measured, with a margin of 0.05 to the weakest
  reviewed row: too thin to build on these numbers.
- The amount relative to the strongest co-eluting species (0.0004-0.08), the number of charge
  states and the mass difference to that species do not separate them. Ten of the 14 others with two confirmed states lie 40-2400 Da above
  the strongest species at their retention time, most on the oligonucleotide presets. A
  likely separator, which the results do not record, is how much of such a species' base
  envelopes the neighbour's adduct ladder explains.

Decision: S stays a setting; no limit added. The next step for S, if taken up, is to record
per kept component how much of its base envelopes' signal the stronger species' adduct
columns can explain, and measure that on the same runs.

### The peptide runs with the three settings (2026-12-11)

The 36 scored peptide runs (profile QTOF, `qtof_rplc_pos_peptide`, v6 window), each with S,
with C and with all three; none and T alone on two runs as a check. Without a setting the two
runs reproduce the earlier records species for species; T alone changes nothing there (the
scans are recorded without a cut, so the search makes no statement).

| settings | target found | at rank 1 | read by monoisotopic mass | species | with monoisotopic mass: explained | without: explained (by chance) |
| --- | --- | --- | --- | --- | --- | --- |
| none | 36 | 33 | 35 | 2488 | 483 of 554 | 643 of 1934 (212) |
| S | 36 | 33 | 35 | 2490 | 486 of 557 | 641 of 1933 (211) |
| C | 36 | 32 | 34 | 2541 | 485 of 555 | 654 of 1986 (215) |
| S C T | 36 | 32 | 34 | 2541 | 486 of 556 | 649 of 1985 (213) |

- **S** changes little: 7 species come (1 explained), 5 go (none explained), no target changes,
  one species of 0.3 % changes its amount by more than 1.5 times.
- **C** brings 179 species (36 explained) and takes 126 (25 explained): 53 more species, in all 13
  more explained where chance gives 3 more. 19 species found both ways change their amount by
  more than 1.5 times.
- **C loses the target's amount in one run (023).** The target (2689.10 Da, the main peak)
  keeps 7 % of its amount, loses charge states 6 and 7 and its monoisotopic reading, and
  falls to rank 4. The amount is held by a candidate C admits: 2654.76 Da at the same
  retention time, with no amount in its base form (0 of 2.0e6), whose +2NH4 column is the
  target's base form. In the spectra the candidate has peaks of its own: an isotope cluster
  at 0.6 % of the target's height, 34.04-34.06 Da below the target on three isotope peaks
  (2 NH3 are 34.05 Da), with the target's elution profile: the target less two NH3. Read the
  other way round, "candidate + 2 NH4" lands on every isotope peak of the target, so the two
  columns are the same signal and the fit is free to give it to either. The candidate is folded as the +Na+NH4 form of an unknown species
  of 2615.24 Da (base form 0.6 % of its forms), which becomes the run's largest species (all forms). A
  second case of the kind is small (run 017, 2.2 % of the top). Without C the candidate fails
  the co-elution test and the target holds its amount.

This is the defect the targeted search showed on the Orbitrap runs, in a stronger form: a
candidate that only a relaxed gate admits takes a species reported without it as an adduct
form. Decision: none of the three becomes a default. S is harmless on the peptide runs and
stays a setting for the reasons above. C and T need the same mend first: a candidate admitted
by the relaxed co-elution test or by the targeted search must not hold, in an adduct column,
the base form of a species that passes the ordinary gate (and a candidate whose base form
stays empty in the fit is no species).

### The mend for candidates of the relaxed tests (2026-12-11)

Traced on the whole run 023 with C (a 5.4-6.4 min cut does not show the fault: with the cut's
masses the last step below lands inside its tolerance). The region of the main peak
(5.65-6.52 min, 53 scans) was saved as it is deconvolved and replayed with changed code.

How the fault comes about, step by step:

1. **The gate.** With C the candidate at 2654.75 Da (score 3999; the peptide less two NH3)
   passes on a co-eluting subset of its charge states. Without C it fails.
2. **The candidates' adduct dedupe.** The lighter of two candidates an adduct ladder apart is
   taken for the base form of both. The candidate at 2672.04 Da (score 32010; the peptide
   less one NH3, 7 % of its height) is one NH4 above 2654.75 Da and becomes its +NH4 form. The
   peptide itself (score 528794) is protected in the first pass only because it is among the
   strongest candidates of the region (`hold`).
3. **The fit.** The peptide is fitted first (1.09e8 in its base form) and leaves a remainder
   on its envelopes (the class's isotope pattern does not match it exactly). The candidate's
   +2NH4 column fits that remainder: 4.5e7 of the component's 6.2e7, against 1.2e6 in its base
   form (1.9 %).
4. **The rule against coincident adduct columns** takes such a column away when the
   component's mass plus the adduct lies within 0.5 Da of a stronger component's mass. The
   candidate's mass is measured at 2654.76 Da, 0.26 Da below where its templates sit
   (2655.02 Da), and the peptide's at 2689.37 Da at that point (reported 2689.10 Da, where
   its templates sit): 0.54 Da apart by the masses, 0.01 Da by the templates. The column
   stays.
5. **The per-scan fit** then holds two columns on the same signal, the peptide's base form and
   the candidate's +2NH4, and gives 93 % to the candidate's; the base form of the candidate,
   under 2 % of its forms, has no column there at all.

Without C the same region shows the weakness in a milder form: the loss of one NH3
(2672.06 Da) is fitted, takes the peptide's remainder in its +NH4 column and is dropped whole
by the shared-evidence rule, so the 7 % form is not reported at all; and the species at
2632.06 Da (57.04 Da below the peptide, a glycine deletion by its mass) is reported as the +NH4
form of a species 17.0 Da below it (2615.24 Da, base form under 10 % of its forms).
An ammonia-loss ladder downwards and an ammonium ladder upwards are the same masses; that is
a question of its own (below), not part of this mend.

The mend, built (all of it applies only to candidates the gate marks, so nothing changes
without C or T):

- The gate marks a candidate that passes only on a co-eluting subset (C) or on one state and
  the targeted search (T): `Candidate.relaxed`, carried to `Component.relaxed`. A candidate at
  the same mass that passed without takes the mark away.
- **Dedupe**: an unmarked candidate is not made the adduct form of a marked one below it; both
  stay candidates. A marked candidate an adduct ladder above an unmarked one is its adduct
  form as before. The same in the merge of fitted components by adduct mass.
- **Fit order**: marked candidates are fitted after the unmarked ones of the pass, whatever
  their scores, on what those leave.
- **Coincident adduct columns**: for a marked component the comparison is also made where the
  templates sit; a column on the base form of an unmarked component is taken away whichever
  of the two the fit made stronger; and the component is dropped when its base form is left
  with less than 2 % of its fitted forms (`refine.RELAXED_MIN_BASE`, the share below which the
  per-scan fit builds no column).

Measured so far:

- Run 023 with C, whole run: the target is found at rank 1, 1.88e6 (as without C), read by its
  monoisotopic mass (+3.07 ppm), charge states 1 to 7. Against the run without C one species
  is gone (unexplained) and none comes; the two "explained" species C had brought there
  before (the target's +K form listed apart and a double incorporation) were products of the
  fault and are gone.

- Confidential sample 1 (11 runs, 92 reviewed rows; 66 found and 101 reports without a
  setting): C 68 -> 70 rows found (71 counting species listed under an identify-only form),
  reports 101 -> 100; S and C 71 -> 73 (74), reports 103 -> 105. With the form floor at 0 the
  same counts (before the mend 69 and 72): the floor no longer decides a row. The two rows
  regained are in run 6, the phosphodiester (8247.85 Da, 2.0 %) and the product + 32
  (8295.08 Da, 1.4 %): before the mend a candidate of the relaxed test held 8296.22 Da as a
  folded +177.16 form and gave 8264.05 Da 28 % in +TPAO (now 91 % base form). One duplicate
  report less in run 1. Against no setting, C with the mend loses one row as a species of
  its own (run 5, 8296.33 Da at 13.35 min, listed as the marked +177.16 form of the 8119.98 Da
  species C brings, which is twice as strong); it counts in the identify-only score.
- The four public Orbitrap runs: without a setting and with C nothing changes against before
  the mend (49 of 49 literature species; 298 and 300 species). With T, and with S, C and T,
  the 6672.93 Da species of the IP-RPLC GalNAc run that T had lost is reported again
  (EIC-confirmed; the 6414.93 Da candidate that had taken it is gone), three reports not
  confirmed fewer there (36 -> 33), species 318 -> 317 and 322 -> 321; the 5976.33 Da species
  (one confirmed charge state, 0.005 %) is still not reported with T.

- The 36 peptide runs (C; S, C and T; window-view v6): the target is first in 33 runs, as
  without a setting (before the mend 32: run 023 is back from rank 4 to 1, its amount 13.5
  times what the fault had left it, with the monoisotopic reading and charge states 1 to 7).
  The three runs where it is not first (028, 032, 061) are those of the run without a
  setting. Species 2541 -> 2540 with C (2488 without a setting), explained among those with a
  monoisotopic mass 486 of 556 (485 of 555); with S, C and T 2540 and 488 of 559 (486 of
  556). Across 21 runs 32 species come and 33 go (13 and 19 of them explained, mostly weak
  deletion products), and 8 of 2508 matched species change their amount by more than 1.5
  times (five of them in runs 021 and 023).
- The synthetic presets (84 sets): C 621 -> 622 reports with 360 matched as before; S, C and
  T 660 reports and 368 matched, unchanged; the recall of every tier is the same. The mend
  loses no synthetic species.

With that the mend is measured on every data set; no default is moved by it (the settings it
acts under stay off).

Open question the trace raised, not decided: in a peptide method with ammonium among the
adducts, a species and its in-source loss of ammonia are 17.03 Da apart, exactly an ammonium
ladder, and the dedupe takes the lighter one for the base form. Without any setting the run
reports the 2632.06 Da species under the mass of the form 17.0 Da below it. Options: treat a loss of NH3 or H2O
as a form below the species (a "loss" state the fit knows), or keep the stronger member of
such a pair as the species whenever the lighter one is much weaker (the `hold` rule, for all
candidates and passes).

#### Splitting the shared signal by each species' own peaks (run 023, 2026-12-11)

Question put after the figure of the fault: the positions of the peptide's base form and of
"candidate + 2 NH4" coincide peak by peak and the two elution profiles have one shape, but the
absolute heights differ widely; can a split by those resolve it? Measured:

- In the spectra, at the apex and charge 4 (monoisotopic peaks): peptide 100 %, its loss of
  one NH3 8.9 % (profile correlation with the peptide 0.998), of two NH3 0.85 % (0.983); its
  own ammonium forms +NH4 0.47 % and +2NH4 0.18 %. An ammonium form of the candidate at the
  peptide's own ratio would hold about 0.002 % of the peptide's signal; the fit of the fault
  gave it 93 %.
- Neither m/z nor the elution profile can split two columns on the same peaks; the amounts of
  each species' own base-form peaks can. `shared_evidence_own_columns` is that split: the
  adduct columns a stronger species holds are taken from the weaker one, which stays on its
  base columns. The saved region replayed with the mend, `coelution_subset` and
  `shared_evidence_own_columns`: after the region's fit the peptide holds 1.086e8 in its base
  form as before, the loss of one NH3 9.18e6 (8.5 %) and the candidate 6.7e5 (0.62 %), each on
  its own base columns.
- The per-scan fit then loses the candidate for another reason: `TemplateBank` builds columns
  for the 20 strongest components of a region only (`max_components=20`, not a method
  setting), and this region has 32. With the limit lifted the region reports the peptide at
  1.783e6 (base form 1.747e6), the loss of one NH3 at 1.66e5 (base form 7.9 % of the
  peptide's) and the loss of two at 2.07e4 (base form 0.71 %): the heights the spectra show.
- Not resolved by this: the 2632.06 Da species is still listed under 2615.24 Da with 58 % of
  its amount in +NH4 (the open question above). The same measure answers it: the peptide's own
  +NH4 is 0.5 % of its base form in this region, this component's is 8.6 times its base
  form. A bound on an adduct column from the component's base form and the adduct ratio of
  the region's strongest species would turn that pair round (2632.06 Da the species,
  2615.24 Da its loss of NH3, 12 % of it against the peptide's 8.9 %).

To decide: the per-scan limit as a method value (it acts without any setting, in every
crowded region), and the bound on adduct columns from the region's strongest species; both
change results on every data set and would be measured on all of them first.

#### The bound and the limit, built as settings (2026-12-11)

Decided by the user: such judgements are written as constraints and fixed logic, not trained
into the network. Built, both off (or unchanged) by default:

- `deconvolution.quantify_max_components` (20): the per-scan limit.
- `deconvolution.adduct_ratio_bound` (0 = off) and `adduct_ratio_floor` (1):
  `refine.bound_adduct_columns`, run after the region's fit and before the shared-evidence
  rule. It is a re-ownership of fitted columns, not a constraint inside the solve: the
  matrix is not changed and nothing is fitted again. A bound inside the solve (one column
  per species with the adduct ratios tied) was not built: it needs the ratios before the
  fit, and the first fit is what measures them.

How the rule came to its present form, each step measured on Confidential sample 1 (11 runs,
`isobaric_decoder_evidence` on, bound 10, limit 200) and replayed on the peptide region:

1. Every form over the bound became a species at the form's mass. Peptide region: as wanted
   (19 species). Confidential sample 1, five runs: the n-1 found in two more runs, but
   species made from the flank of the main species' envelope (a "+Na" form 6 Da above a
   species 12 to 40 times stronger, reported at 2 to 5 %) and from columns that sat on the
   main species' base form.
2. A new species only on signal of its own (no other component holding as much within two
   envelope sigmas, or ten times as much within four), columns on a stronger species'
   envelopes left out. One run: six species of one charge state at 0.01 to 0.18 %.
3. Two charge states of its own. Six runs: the 5 % report 6 Da above the main species stayed
   (the main species holds 12 times its amount: at the edge of the flank test's factor of
   ten).
4. No species where the isotope peaks of the state are not resolved (spacing under four peak
   widths). A mass a few daltons from a stronger species cannot be told from its flank
   without them. This is the form built. Peptide region: unchanged from step 2 (19 species).

Confidential sample 1 with the form built (rows found of 92, reports; before: 66, 101): 68,
108. Gained: the n-1 in three runs (reviewed 1.3, 3.4, 1.9 %; its "+2 ion-pair" columns held
the main species' base form and are left out, so it keeps its base form: what
`shared_evidence_own_columns` does by another path). Lost as a report: the depurination row
of run 6 (reviewed 1.3 %), which the isobaric split had reported from the "+2Na" form of the
unconjugated species at 0.97 %; the bound keeps a neighbouring component (8105.38 Da, 3.4 Da
from that form, itself a new report at 1.3 % with one charge state) and the split's excess
falls to 0.42 %, under its 0.5 % floor: listed as a candidate. Reports not explained 22 to
28; in one run a second species 2.6 Da from the n-1. Note for run 6: the product there is
the unconjugated species plus 177.2 Da, the mass of its "+Na+TPAO" form; the bound counts
8.1e6 of that form with the product, where the fit had left it with the unconjugated
species.

Limit alone on Confidential sample 1: identical on all 11 runs (no region over 20 species).

Reading: on data without resolved isotope peaks and with a heavy adduct load the bound is
not the setting (`shared_evidence_own_columns` with `coelution_subset` and the mend: 73 rows,
105 reports, none lost). It was built for the peptide case.

Public data (v6 window; bound 10 with the limit at 200, and the limit alone beside it):

| data | no setting | limit 200 | bound + limit 200 |
|---|---|---|---|
| four Orbitrap runs: literature species | 49 of 49 | 49 of 49 | 49 of 49 |
| four Orbitrap runs: reports | 298 | 301 | 311 |
| synthetic sets (84): reports / matched | 620 / 360 | not run | 644 / 367 |
| synthetic species found, 1-10 % / 0.1-1 % | 95 / 51 | not run | 95 / 57 |
| peptide runs (36): target found / first | 36 / 33 | (7 runs) 7 / 7 | 36 / 33 |
| peptide runs (36): species | 2488 | (7 runs) 556 to 933 | 4665 (the 7 runs: 1113) |
| peptides, with monoisotopic mass: explained | 483 of 554 | (7 runs) 116 of 139 | 515 of 609 |
| peptides, without: explained (by chance) | 643 of 1934 (212) | (7 runs) 253 of 794 (108) | 1220 of 4056 (507) |

- Limit alone, Orbitrap runs: three new reports of 0.0005 to 0.005 % (one confirmed by its
  extracted-ion trace), nothing gone, no amount moved by a tenth.
- Bound with limit, Orbitrap runs: the IP-HILIC conjugate run goes from 17 to 21 species:
  six new reports, among them 4.75 % (6914.06 Da), 1.93 % (6930.17 Da) and 1.86 %
  (7071.43 Da), two reports gone (7012.43 Da at 1.02 %, 7071.43 Da at 0.60 %) and 6951.21 Da from 1.49 to
  3.54 %; in the IP-HILIC unconjugated run the sodium ladder is reported at other members
  (+3Na at 6.29 % where +2Na stood at 4.37 %). The IP-RPLC runs gain seven and six reports
  under 0.02 % and lose three under 0.06 %.
- Synthetic: the 1-10 % count is the same by one lost (RDa preset, 16 to 15) and one gained
  (polymer preset, 14 to 15). A lost synthetic species is a failure of the hard gate; which of
  the two settings loses it was not separated (the limit alone was not run on the sets).
- Peptides: the three runs whose target is not first (028 at rank 4, 032 at 5, 061 at 26)
  stay as they are. The limit of 20 acts as a floor in crowded regions: without it a run
  reports two thirds more species (556 to 933 on seven runs), of which, without a
  monoisotopic mass, 18 % are explained beyond chance (23 % before).

Reading: neither moves a default. The bound moves percent-level amounts on adduct-rich
Orbitrap data and stays a setting for the case it was built on; the limit is what keeps a
crowded peptide run's list short, and a species lost to it (the recall test below) is the
price. A limit by signal rather than by count is the open point.

#### Missing isotope peaks judged by the strength of the signal (proposed by the user 2026-12-11)

The chance that some isotope peaks of a cluster are missing grows as the signal weakens;
take it in as a soft rule. Now the isotope-peak test asks for signal at 60 % of the strong
reference peaks and a height correlation of 0.7 whatever the strength: a strong state may
miss a peak it could not have missed, a weak one is rejected for gaps that chance explains.

Form of the rule (fixed logic, nothing trained):

- per expected isotope peak a probability of being seen, from its expected height (the
  state's scale times the reference's relative height), the floor and the noise;
- the chance of signal at a position where no peak is predicted, measured in the same
  spectrum at decoy combs between the predicted peaks;
- evidence = the log-likelihood ratio of the pattern seen, "a state of this strength"
  against "chance". It has to be this ratio and not a relaxed limit: a weak cluster with
  gaps is also what noise looks like, and a relaxed limit alone would add false positives;
- a missing peak that a state of this strength would have shown almost surely contradicts
  the state however many others are seen.

Step 1, built: the reading is listed with every state the test compares (`strength`,
`expected_found`, `chance`, `evidence`, `sure_missing`; `charge_check._evidence`), no
verdict uses it. Synthetic check: a state at 1.3 times the floor shows 0.40 of its strong
peaks, the reading expects 0.43, and the fixed limit rejects it; a strong state without its
tallest peak passes the fixed share (0.8) and is named by `sure_missing`.

Where it would act (four public Orbitrap runs, window-view v6, no setting): 294 species
tested by isotope peaks; 599 states not confirmed, 305 of them on the two fixed limits (225
on the share, 80 on the heights), 96 of those with a trace that peaks with the species and
follows the reference; 114 species with one confirmed state, 55 of them with such a state.

Step 2, the values read off the public runs (the four Orbitrap runs and seven peptide runs
measured for the per-scan limit; `tools/iso_reading.py`). Species tested by isotope peaks on the
Orbitrap runs: 49 of the literature, 133 the EIC check confirms, 87 it does not, 28 others.

| species | verdict now | states | evidence, median | a "sure" peak missing | reading would pass (3 or more, none missing) |
| --- | --- | --- | --- | --- | --- |
| literature and EIC confirmed | confirmed | 170 | 17 to 19 | 18 | 149 |
| | rejected on the share | 135 | -0.1 to -0.7 | 20 | 11 |
| | rejected on the heights | 44 | 16 to 17 | 12 | 31 |
| EIC not confirmed | confirmed | 19 | 9.5 | 0 | 18 |
| | rejected on the share | 69 | -0.4 | 13 | 8 |
| | rejected on the heights | 31 | 13 | 12 | 17 |

Three things show. The reading agrees with the fixed share on most of what it rejects, and what
it would let through is no likelier a known species (11 of 135) than an unconfirmed one (8 of
69). A state rejected on its heights has signal at every position (evidence as high as a
confirmed state's): the reading counts presence, not heights, and cannot replace that limit.
And the "sure" missing peak falls on confirmed states of known species (18 of 170) and on none
of the unconfirmed species' 19: the model was too sure. In states of known species whose trace
follows the reference, the share of strong peaks found against the share expected was 0.72
against 0.90 at 2 to 4 floors, 0.90 against 0.99 at 4 to 10, 0.97 against 1.00 at 10 to 30.

On the peptide runs (Q-TOF) 882 of 4081 tested states carry a reading at all (the others have
no noise value), and in 532 of those the chance sits at its upper limit of 0.9, so that a
confirmed state has evidence of 0.4 to 0.8: nothing can be read there (below).

Step 3, the chance of seeing a peak measured (`tools/iso_dilution.py`). The reference state of a
known species is the gauge: along the species' elution (1.5 min before the apex to 3 min after)
a weaker confirmed state's isotope peaks are expected at gauge x (the state's share at the
apex) x the reference pattern, wherever the gauge stands 30 times above the limit with all its
strong peaks seen. Twelve species per run, the four Orbitrap runs.

Against the floor of the summed scans (three sigma of one noise value read on the middle scan;
`tools/iso_dilution_floor.py`):

| expected height / floor | seen: IP-RPLC conjugate | IP-RPLC NC | IP-HILIC conjugate | IP-HILIC NC | first model |
| --- | --- | --- | --- | --- | --- |
| 1 to 1.5 | 0.34 | 0.22 | 0.33 | 0.20 | 0.70 |
| 2 to 3 | 0.53 | 0.33 | 0.13 | 0.69 | 0.98 |
| 5 to 10 | 0.79 | 0.73 | 0.66 | 1.00 | 1.00 |
| 10 to 30 | 0.91 | 0.79 | 0.90 | 1.00 | 1.00 |

The best fit of the model's own form puts the floor at 2.0, 2.6, 5.2 and 2.2 times the one
used: no one value serves. The instrument thresholds each scan, and the smallest peak tops a
scan stores (5th percentile) run from 143 to 14 648 within the IP-RPLC conjugate run, 142 to
34 387, 291 to 36 091 and 267 to 42 050 within the others (the threshold follows the injection
time: high where much elutes); within a scan it moves by half over the m/z range. Scan by scan
against the scan's own threshold (the 5th percentile of the peak tops stored within 100 Th):

| expected height / scan threshold | stored: IP-RPLC conjugate | IP-RPLC NC | IP-HILIC conjugate | IP-HILIC NC |
| --- | --- | --- | --- | --- |
| 0.6 to 1 | 0.37 | 0.23 | 0.32 | 0.11 |
| 1 to 1.5 | 0.48 | 0.46 | 0.50 | 0.53 |
| 2 to 3 | 0.85 | 0.82 | 0.87 | 0.82 |
| 3 to 5 | 0.98 | 0.96 | 1.00 | 1.00 |
| 5 and more | 1.00 | 1.00 | 1.00 | 1.00 |
| peaks | 2308 | 1503 | 210 | 290 |

One curve: half stored at 1.1, 1.1, 1.1 and 1.4 thresholds (a logistic in the log of the
height, steepness 2.0 to 3.5). The height of a stored peak scatters around its expected height
by 0.09 to 0.23 of it at 10 to 30 thresholds, 0.06 to 0.12 at 30 to 100, 0.03 to 0.08 at 100 to
1000 (robust sd, the gauge state's own peaks in one scan): as the square root of the height, as
ion statistics would have it, not the constant 25 % first assumed. The floor the verdict uses is
not what rejects: counting every stored point as signal changes 6 of the 818 verdicts (three
states of EIC-confirmed species, two of unconfirmed ones, one other).

Built from it (`charge_check._evidence`, still listed only): where the scans are thresholded
the reading is made scan by scan. A scan stores a peak expected at x thresholds with the chance
1 / (1 + (1.1 / x)^2.5); a peak is seen where any of the summed scans stores it, each scan
holding the share of the species its reference state shows; the state's scale is the one whose
expected summed heights, each scan counted with its chance of storing the peak, fit those seen
(least squares reads low near the threshold, where most scans leave a peak out); a decoy
position counts where a peak top stands at half the height expected beside it. Every state of
the four runs read again with it (`tools/iso_reread.py`): in known species whose trace follows
the reference, 0.64 of the strong peaks found against 0.72 expected at 1 to 2 thresholds, 0.89
against 0.92 at 2 to 4, 0.99 against 0.99 at 4 to 10; a "sure" peak missing in 2 of the 170
confirmed states of known species (18 before) and none of the unconfirmed species' 19.

As a verdict it would still not separate: at evidence of 3 or more with no sure peak missing it
passes 167 of the 170 confirmed states of known species, and of the share-rejected states whose
trace follows the reference 16 of 24 in known species and 11 of 14 in species the EIC check does
not confirm. A weak state of a species nobody can confirm looks, on its isotope peaks, like a
weak state of a real one. So the idea holds as physics (the chance of a missing peak is now
measured, and the reading stops contradicting real states) and does not hold as a way to admit
more states by itself: step (4), a verdict from the reading, is not taken. What the reading is
good for is the review: `expected_found` beside `found` tells a reviewer whether the gaps of a
rejected state are what its strength explains, and `sure_missing` names a strong state that
lacks a peak it must have.

Q-TOF peptide runs (four read): a counting detector, 69 to 92 % of a scan's points above zero,
125 000 to 144 000 peak tops in a scan. A peak "expected" at 0.1 to 0.6 of the scan's smallest
tops is found 97 to 100 % of the time, at 30 to 150 times the expected height: nearly every
position holds a few counts, and presence says nothing. No reading is made there (the first
form remains where a noise value exists, and says little). A reading for such scans would set
the heights at the predicted positions against the local baseline; not built.

Open: scans with a true noise floor (no public run has them; the first form stays, marked
provisional); the baseline reading for counting detectors; whether the fixed share should use
`expected_found` to mark, not to admit ("gaps as expected at this strength") in the review
tables. Not covered: spectra without resolved isotope peaks (the envelope comparison has its
own limits; the same idea would apply to them separately).


### Digital spike-in on the public Orbitrap runs (test set passed on by the user 2026-12-11)

A test set made outside this branch: a generator (spikegen 0.2.0) writes species of known
composition into a real profile run (isotope pattern from the composition; peak shape, sampling
grid, calibration offset and stored-point threshold measured on the file; ion counts drawn from
a Poisson distribution; the instrument's threshold applied again to the points it adds), and
the package (0.1.3 at e914257, comb and v6 window) processes the result. Three runs of Zenodo
14927266 (IP-RPLC conjugate, IP-HILIC NC, IP-HILIC conjugate), three spikes each (eluting
before, after and with the main species), seven levels from 2 % to 0.01 % of the main species'
base form by area, 102 runs. Its findings, checked here against the code and by repeating two
cases on this machine (the 0.2 % IP-RPLC file regenerated from the raw file with the set's
scripts gives the set's truth table to the digit):

- **Amounts hold.** Spikes found at 2 % to 0.2 % read 0.94 to 1.10 of the amount written in,
  masses within 30 ppm. Repeated here at 0.2 %: 0.213 % and 0.193 % of the main species' base
  form for 0.2016 % and 0.1969 % written in. (The table's % is a share of all species' base
  forms, as designed; a recovery is read against the main species' amount.)
- **A spike eluting on its own may lie in no region.** In the IP-HILIC conjugate run the 2 %
  spikes 1.2 min before and 1.1 min after the main species are in no region; repeated here,
  with the same regions. The floor is not what stops them: the spikes raise the ion current by
  5.0 and 4.3 times the trace's noise where the floor is 3, but on a background of 2e7 that is
  +16 % and +12 %, and the integrator opens no peak there. Two things make the case harder
  than a real impurity of that amount: the spike is written as the base form alone, and the
  main species' base form is 44 % of its fitted signal in this run, so an impurity with the
  same adduct habit would raise the ion current 2.3 times as much. The base-peak trace cannot
  help (the spike is never the base peak; the trace is unchanged). An analysis window brings
  the 2 % spikes back, and in the NC run costs two other spikes at 0.2 % (the open question of
  how a window changes what is found inside it).
- **One loss ascribed to the regions is the shared-evidence rule.** The IP-RPLC spike eluting
  before the main species (6488.62 Da, 18.0 min) is found at 2 % and 0.5 % and not at 0.2 %
  and below. The provenance record of the repeat: its candidate (6488.40 Da) is dropped at
  `shared_evidence` and given to the n-1 (A) species at 6448.70 Da (18.71 min, same region
  17.34-18.89 min), whose +K form at 6486.79 Da lies 1.8 Da from the spike. Neither the
  shared-evidence rule on a component's own columns with the co-elution subset, nor the profile
  split with or without the decoder's evidence brings it back. At 2 % the ion current splits
  the region at 18.47 min and the spike has a region of its own.
- **With the main species the limit is the stored threshold.** A spike at 0.1 % that co-elutes
  keeps 80 %, 11 % and 3 % of its area in the three runs after the threshold: its isotope
  peaks lie below what the instrument stores in scans the main species fills. That is read off
  the data and does not rest on the ion count.
- **The ion count is known to within a factor of a few, not better.** The set derives the
  intensity of one charge from the AGC target and the total ion current the file states; its
  conversion script states the sum of the profile points, 3.95 times the sum of peak heights
  on this grid, while the value is used per peak height. Stored threshold times injection time
  at the apex (taking the window's shortest injection time for the apex scan) is near one
  value in the three files (7460, 8220, 4750), as one instrument would give; in charges by the set's values it is 24.9, 17.9 and 2.4. The spread touches the
  scatter of weak isotope peaks, not the threshold losses above.
- **v6 window finds one level more than the comb** on the NC run (0.05 % against 0.2 % and
  0.1 % for the spikes eluting on their own), the same elsewhere.

What the set shows about the isotope reading (above): the co-eluting 0.2 % spike, a species
known to be there, reads at 5- "found 0.43, strength 12.9, expected 1.0, four peaks missing
that should be certain, evidence -19.9". The reading takes its floor from the noise of the
summed apex scans; the instrument drops points scan by scan, before any sum. A verdict from
the reading as built would speak against true weak species beside a strong one. Spiked files
are the labelled series step (3) needs.

Taken into the plan:

1. Regions from mass traces beside the ion current's peaks (a method setting, off by default),
   so that a species whose own trace rises a hundredfold is not lost for raising the ion
   current by a tenth. **Built** as `regions.mass_traces` (see below).
2. A candidate is given to a stronger species' adduct column only if its ions elute with that
   species. **Built** as `deconvolution.shared_evidence_elution`, off by default (see below).
   The isotope comb, first meant to be the test, does not separate the measured case: the
   1.8 Da between the spike and the +K form are average masses; monoisotopic, the spike
   (6484.238) lies 1.994 Da above the form (6482.244), 0.013 Da from two isotope spacings, so
   the two share one comb and differ by where the envelope's centre is.
3. Spiked files as the recall test of each new setting (a run of this kind takes about a
   minute here), with several seeds per level at the edge of detection, and the count of
   reports that are not spikes compared with the unspiked run.
4. For the generator: adduct forms at the main species' measured ratios; the intensity of one
   charge anchored to the stored threshold; ToF data need their own check before the
   confidential runs are spiked (on this machine only).

**The elution test of the shared-evidence rule (item 2).** In the region of the lost spike
(17.34-18.89 min, 32 scans) the trace of its 3- window (m/z 2161.87 +- 0.8) has two peaks: its
own at 18.01 min and the +K form of the n-1 (A) species at 18.71 min, under which the window's
apex lies. Against the n-1 species' own trace the window correlates at 0.54, above the 0.5 the
co-elution tests ask for, so a correlation does not tell the two apart; taking the species'
profile out by least squares leaves 64 % of the window's trace, with its apex at 18.01 min.
The rule as built: for a component the shared-evidence rule would drop, each envelope a
stronger envelope holds is tested against the elution profiles of all stronger components
with an envelope there (their strongest envelopes' traces, fitted together, non-negative); an
envelope with half or more of its trace left, in three or more scans in a row around the apex
of what is left, is the component's own; the 80 % rule is then applied to what remains
shared. Judged against the first holder only, the same file gained a second report (6673.05 Da
at 18.71 min: two stronger species hold its 4- envelope, the first elutes at 18.89 min and
not with the window's ions, the second elutes with them); judged against all holders it does
not. A run makes 47 such tests, and takes 30.5 s against 29.8 s.

| IP-RPLC conjugate run, spike 1.2 min before the main species | 0.2 % | 0.1 % | 0.05 % |
|---|---|---|---|
| default | lost | lost | lost |
| `shared_evidence_elution` | 6488.82 Da, 0.185 % | 6488.21 Da, 0.100 % | lost |
| other species changed against the default | none | none | none |

(Amounts as a share of the main species' base form; 0.2008 %, 0.1003 % and 0.0497 % were
written in. With a quarter of the trace as the limit instead of half, nothing more is found and two
of the three files gain a duplicate report, so half stays.) At 0.1 % the mass is read 0.41 Da
low and the species is not named: its envelope is fitted together with the +K form's.

**The elution test on Confidential sample 1, and what it took to make it safe there.** As
first built (above), the test changed the 11 runs for the worse: 65 of 92 reviewed rows
against 66 (a 2.0 % row of run 6 lost), 104 reports against 101, among the new ones a
7.25 % report in run 3 and four in run 11; with `shared_evidence_own_columns` and
`coelution_subset`, 71 rows against 73. Traced on the scans, the columns it had judged to
elute on their own were of four kinds, none of them a species eluting apart:

- the flank of something eluting before the region (what was left peaked at the region's
  first scan), and a bump of three scans on a background lasting eighteen (run 3: one column
  of each kind kept a component of 7 %);
- a second reading of a species the region already holds (run 6). The stronger reading was not
  among the references: its strongest column was an adduct column lying on another species
  (the product is that species plus 177.2 Da), and that column's trace shows the other
  species' elution, eight scans earlier. Kept, the second reading took the 2.0 % row's signal;
- ion forms of the main species that the adduct list does not hold, on a main peak whose own
  trace is twice as wide as its neighbours' (run 11: masses 163 Da below and 20 Da above the
  main species, their bands within the main species' peak but 6 to 10 scans after its
  apex). The main species has no column at their m/z, so it was not a reference;
- a merged component's columns beyond the adduct list's limits (+3 and more of an adduct):
  the rule places them at the base form's m/z, so nine columns were judged by one window.

The rule now (fixed logic; `refine.own_elution_share`, `refine.drop_shared_evidence`):

1. every stronger component of the region is a reference, by the trace of its strongest
   *base* column, whether or not it has a column at the tested m/z;
2. what is left of a window's trace must be a band apart from all of them: its apex where
   no reference stands at a tenth of its own apex or more; not at the region's first or last
   scan; no wider than twice the widest reference; and at a tenth of its apex no more than
   three times as wide as at half of it;
3. a column whose label the adduct list cannot place is not tested, and one beyond the
   list's limits is tested at its own m/z;
4. where a component's columns show different bands, only the largest set that shows one
   band counts.

| Confidential sample 1 (11 runs, v6 window) | reviewed rows found | reports | not explained |
|---|---|---|---|
| no setting | 66 of 92 | 101 | 22 |
| elution test as first built | 65 | 104 | 23 |
| elution test, rule above | 66 | 101 | 22 |
| own columns + co-eluting subset | 73 | 105 | 24 |
| the same with the elution test as first built (and mass traces) | 71 | 104 | 26 |
| the same with the elution test, rule above | 73 | 105 | 24 |

With the rule above the 11 runs are the same as without the setting, species for species:
on this data nothing the shared-evidence rule drops elutes apart from every stronger species.
The spike that the test was built for is found as before (comb: 0.2 % read at 0.92 of what
was written in, 0.1 % at 0.99; v6 window: 0.91 and 0.98; both tables of the recall test
below come out the same with the rule above, cell for cell). A version that also asked for two
charge states showing one band lost the 0.1 % spike (one of its envelopes passes), so one
column is enough. What the rule gives up: a species that co-elutes with any stronger species
of its region stays with the default (dropped where its envelopes lie on stronger ones).
Found on the way and left as it is, since it changes what the default does: outside the
elution test the shared-evidence rule still places a merged component's columns beyond the
adduct list's limits at the base form's m/z. The four public Orbitrap runs with the
rule above are the same as without the setting (298 reports, the 49 literature species, none
new or gone). The 84 synthetic sets are the same too (620 reports, 360 matched, every preset
and tier as without it), and the 37 public peptide runs (2566 species, none new or gone, every
amount and adduct share the same). So on every set measured the setting changes nothing but
the spike it was built for.

**Decided by the user (2026-12-11):** `shared_evidence_elution` is on by default;
`regions.mass_traces` is on in the bundled oligonucleotide methods and stays off in the
peptide method (and in a method that does not name it) until the floor of its chromatogram
has been lowered and measured again on the peptide runs. Both were measured one at a time.

The two together, the package with the new defaults against the one just before, on this
machine (whole runs, no analysis window, so the report counts are not those of the windowed
scores above):

| four public Orbitrap runs | before | with the two defaults |
|---|---|---|
| comb: regions / reports | 82 / 237 | 87 / 238 |
| window-view v6: regions / reports | 82 / 306 | 87 / 309 |
| species gone / amounts moved by a tenth | - | 0 / 0 (both estimators) |

New with the comb: 4541.64 Da at 11.39 min (0.014 % of the run's strongest, charge states 3
and 4; the one confirmed by its extracted-ion trace above). New with the network: the same,
1607.20 Da at 1.95 min (0.002 %, one charge state) and 868.03 Da at 3.25 min (0.003 %, one
charge state). Run time: 91 to 97 s for the four with the comb, 662 to 675 s with the
network. Synthetic oligonucleotide sets (IP-RP,
IP-RP centroided, Orbitrap, RDa; seeds 1000-1005; network): 212 reports and 132 matched
before and after, every run the same.

| Confidential sample 1, 11 runs | before | with the two defaults |
|---|---|---|
| window-view v6: rows found / regions / species | 66 of 92 / 368 / 177 | 66 of 92 / 416 / 179 |
| comb: rows found / regions / species | 63 of 92 / 368 / 979 | 63 of 92 / 416 / 999 |
| species gone / amounts moved by a tenth | - | 0 / 0 (both estimators) |

The network's two new species are the two rows of the mass-trace region named above; they
were there with `regions.mass_traces` alone, so the elution test adds nothing to them. The
comb's twenty are those two (0.70 % and 0.49 % of the main species by its reading) and 18 at
0.03 % or less, 17 of them of 25 to 40 kDa: the comb's high-mass readings of lighter ions,
which the impurity table's 0.1 % floor keeps out of a report. Run time for the 11 runs: 30
to 34 min with the network, 3.0 to 3.3 min with the comb (summed over the runs; the two
network sets were not run under the same load).

**Regions from mass traces (item 1).** The scans are binned into channels 1 m/z wide; each
channel's background (the median over one-minute blocks, the lowest of a block and its two
neighbours) and five times its noise are taken off, a point counts only as far as the scans
before and after it stand there too, and the channels are summed. In the IP-HILIC conjugate
run that chromatogram has a noise of 2.6e4 where the ion current has 6.5e5, and takes 0.3 s
to make. The integrator reads it with the method's settings; peaks whose apex lies in no
region become regions under the same two floors, the tallest first up to
`regions.max_mass_trace_regions` (10), two widths at half height either side of the apex
(the integrator's own bounds run far out on a trace that is zero between bands) and no
further than the regions beside them.

| IP-HILIC conjugate run | default | `regions.mass_traces` |
|---|---|---|
| unspiked: regions / species / time | 11 / 13 / 11 s | 14 / 13, the same / 14 s |
| 2 % spikes: before (15.2 min), after (17.5 min) | in no region | 2.04 % of 1.99 %; 1.66 % of 2.00 % |
| 2 % file: other reports | - | one more (6590.8 Da at 15.32 min, 0.21 %, one charge state) |
| 0.5 % spikes | in no region | in no region |

The three regions the unspiked run gains (1.88-2.31, 2.91-3.54 and 10.48-11.48 min) give no
species. The spike after the main species reads low because its region begins at 17.41 min,
where the ion current's last region ends, inside the spike's band. At 0.5 % the spikes' peak
in the chromatogram is 0.07 % of the tallest, under the method's 0.1 % floor
(`regions.min_rel_height`); the noise floor (three times 2.6e4) lies at 0.026 %. Whether the
relative floor should be its own, lower value for this chromatogram is left for the
measurement on all sets. Measured so far (v6 window): Confidential sample 1, the 11 runs score
the same with the setting (66 of 92 rows) and keep every species at its amount; one run gains
two impurity rows at 9.25 and 9.53 min, where the MS shows its sample beginning to elute
(4226.54 Da, 0.33 %, charge states 4-5; 4437.57 Da, 0.23 %, charge states 4-6), in a region
the mass traces add. (An earlier form of this paragraph said "species for species": the
score's report count, 101, does not move, and the species lists had not been compared.) The four public
Orbitrap runs keep their 49 literature species and go from 298 to 300 reports (4541.64 Da at
11.39 min, 0.023 %, confirmed by its extracted-ion trace, in the IP-HILIC unconjugated run;
1607.20 Da at 1.95 min, 0.005 %, in the IP-HILIC conjugate run), nothing gone and no amount
moved by a tenth. The synthetic sets (84) go from 620 to 624 reports and from 360 to 361
matched, no tier lower: six of the seven presets are the same, the centroided IP-RP set gains
four reports, one of them a true species of 10 % or more (17 to 18 of 24).

Public peptide runs (37, Q-TOF full profile; the baseline is the same network and method
without the setting):

| | default | `regions.mass_traces` |
|---|---|---|
| regions / species | 286 / 2566 | 346 / 2985 |
| baseline species at the same mass and time | - | 2564 of 2566 |
| target peptide found / first (36 scored runs) | 36 / 33 | 36 / 33 |
| with a monoisotopic mass: explained | 483 of 554 | 536 of 631 |
| without: explained (by chance) | 643 of 1934 (212) | 715 of 2257 (235) |
| peak memory, mean of the runs | 7.7 GB (another arm, same machine) | 7.7 GB |

The two baseline species not at their place (1691.93 Da at 8.68 min, 0.3 % of the run's
strongest; 897.45 Da at 8.86 min, 0.07 %) are read from a new region 0.1 to 0.2 min earlier,
0.16 and 0.23 Da away, both with an atypical envelope. Of the 421 new species 51 are 1 % or
more of their run's strongest, 162 have two or more confirmed charge states and 79 a
monoisotopic mass. The largest is 3141.44 Da at 7.05 min (15 % of its run's strongest, four
confirmed charge states), in a run that goes from five regions to seven. Among the new, 53
of 77 with a monoisotopic mass are explained and 72 of 323 without (23 more by chance): on
these runs the 60 further regions (1.6 a run) give 400 species in the scored runs, of which
about two thirds are not explained by the peptide's expected impurities (explained species
rise by 11 %, unexplained by 20 %). So on full-profile peptide data the setting is not a
default as it stands; the floor of the chromatogram (below) is what to look at first. Also to
settle before any default: the chromatogram
is built on a scans x channels table in double precision with three working copies (a
3000-scan run over 3000 m/z takes about 0.3 GB for a moment; a run of 36 000 scans would
take 2-3 GB), which single precision and channel blocks would cut to a fraction.

**The recall test (item 3).** `dev/digital-spike/` holds the generator, unchanged, and
`recall.py`: for each level and seed one spiked file, processed with every arm (a method
file, optionally with settings changed) and scored against the truth table and against the
same arm's result on the unspiked run. First run, the IP-RPLC conjugate run with the three
spikes of the test set, one seed (two files, three arms, 223 s with two jobs at a time); a
cell is found / files, with the recovery (reported over written amount):

| arm | level | 1.2 min before | 1.13 min after | co-eluting | reports not in the unspiked run | species of the unspiked run gone |
|---|---|---|---|---|---|---|
| default | 0.2 % | 0/1 | 1/1 (1.07) | 1/1 (1.00) | 0 | 2 |
| default | 0.1 % | 0/1 | 1/1 (1.18) | 1/1 (0.98) | 0 | 1 |
| `shared_evidence_elution` | 0.2 % | 1/1 (0.92) | 1/1 (1.07) | 1/1 (1.00) | 0 | 2 |
| `shared_evidence_elution` | 0.1 % | 1/1 (0.99) | 1/1 (1.18) | 1/1 (0.98) | 0 | 1 |
| with `regions.mass_traces` as well | 0.2 % | 1/1 (0.92) | 1/1 (1.07) | 1/1 (1.00) | 0 | 2 |
| with `regions.mass_traces` as well | 0.1 % | 1/1 (0.99) | 1/1 (1.18) | 1/1 (0.98) | 0 | 1 |

Mass traces change nothing here: all three spikes lie in regions the ion current finds.
(The arms are the test set's method for this run, which names no network: the comb. The
tables of items 1 and 2 above are with that method too.)

The last column is what the earlier comparisons (one setting against the default on the same
file) could not show: with the spikes written in, every arm, the default among them, loses
weak reports of the unspiked run: 6474.81 Da at 18.89 min (0.040 % of the main species; named
n-1 (2'-OMe C) by its mass, 2.1 Da above the n-1 (C) species whose apex is the same scan) in
both files, and 6672.93 Da at 18.71 min (0.030 %, EIC-confirmed in the public-run scoring) at
0.2 %. Traced for the first, with the window-view v6 network, which loses it too (and keeps
the second): it is read in the main species' region, whose scans are the same in both files
(18.89-20.00 min). The co-eluting spike, written 10.2 Da below it and five times as strong,
moves the pick of the candidate from 6474.71 to 6473.77 Da, one isotope spacing down, with
the same charge states and nearly the same score (3198, 3149), and the candidate picked there
does not pass the gate. So a real species can cost a weak neighbour within its envelope's
reach its report by shifting where the neighbour is picked; nothing about regions is
involved. What the spike does to the regions is separate: the spike before the main species
joins two peaks of the ion current (17.34-17.75 and 17.75-18.89 min) into one region, which is
where the second report lies. Open: whether the gate should try a candidate one isotope
spacing either side of its pick before it rejects it (a fixed rule, to be measured on all
sets like the others).

The same test with the window-view v6 network (89 species in the unspiked run; default and
`shared_evidence_elution`; a report read 0.6 to 1.5 Da from where the unspiked run has it
counts as moved, not as lost and new):

| arm | level | 1.2 min before | 1.13 min after | co-eluting | new | gone | mass moved |
|---|---|---|---|---|---|---|---|
| default | 0.2 % | 0/1 | 1/1 (1.03) | 1/1 (1.00) | 2 | 2 | 1 |
| default | 0.1 % | 0/1 | 1/1 (1.10) | 1/1 (0.97) | 0 | 0 | 1 |
| `shared_evidence_elution` | 0.2 % | 1/1 (0.91) | 1/1 (1.03) | 1/1 (1.00) | 3 | 2 | 1 |
| `shared_evidence_elution` | 0.1 % | 1/1 (0.98) | 1/1 (1.10) | 1/1 (0.97) | 0 | 1 | 1 |

The setting finds the spike at both levels with this network too. What else differs from the
default: at 0.2 % one more report without a base-form amount (6547.43 Da at 17.65 min); at
0.1 % the 5976.33 Da species at 18.62 min (0.005 %) is gone. Traced: the elution test does
not judge that species at all. Its region has 23 components without the setting and 24 with
it (the spike, now kept), the per-scan fit builds columns for the 20 strongest
(`quantify_max_components`), and the species falls from that list; with the limit at 200 it
is reported with the same amount (4.56e3). So keeping one more species in a full region costs
the weakest its amount, under any setting that keeps more: a reason of its own to raise the
limit (measured on the public runs, above: lifted, a peptide run reports two thirds more
species). The other differences are the default's
too: at 0.2 % the 6474.81 Da report (above) and one of 0.003 % are gone, two reports under
0.004 % are new, and one report of 0.018 % is read 0.69 Da lower in both files.

## Planned: in-source losses of peptides and the NH4 type (agreed 2026-12-14)

Measuring `adducts.evidence_from_run` on the peptide runs showed a peptide read as the +NH4 form
of its own ammonia loss: -NH3 (17.0265 Da) and +NH4 (in place of H+, 17.0265 Da) cancel exactly,
so the fit can give the peptide's signal to a "species" 17.03 Da lighter as that species' +NH4
form. Runs 027, 028, 031 and 032 hold peptides of one composition (2241.14 Da monoisotopic, four
sequences), run 036 another (3252.80 Da). Mass traces from the profile scans (z 2-6, six
isotope windows each):

- **M-NH3 elutes as the peptide does.** Its trace is 6, 19, 10, 8 and 3 % of the peptide's at
  the apex, peaks in the same scan, correlates with the peptide's trace at r 0.99-1.00 within
  0.4 min of the apex, and follows its tail and its smaller peaks (028's at 7.0 min, 032's two
  peaks). No M-NH3 peak elutes apart within 1.5 min. The N-termini are M, W, D, A and Y (no
  pyroglutamate), and the share differs between runs of the same composition (6-19 %): an
  in-source loss of the peptide, not a product in the sample. With MS1 only, a product that
  co-eluted exactly could not be told apart.
- **The peptide has no NH4 adduct in these runs.** For the 2241 Da peptide the trace at M+17.03
  does not follow it (r -0.2 to 0.2; its own small peak elutes 0.2-0.3 min earlier, likely the
  isotopes of an M+H2O species in the same windows); 036 shows 0.8 % that does follow. The NH4
  "evidence" in these runs is the M / M-NH3 pair.
- **What the software reports.** Without the new settings the loss is a species of its own in
  027, 031 and 032 (4.1, 2.7 and 1.5 % of the run, scored as "modified target" and counted as
  explained) and the trap itself in 028 (the peptide 2.6 %, the "species" at 2225.74 Da 34.6 %
  with 84 % in "+NH4"). With `evidence_from_run` NH4 is fitted in every region and the trap
  spreads: 027 from 44.6 to 5.1 %, 031 from 41.7 to 2.1 %. Run 023's case above (the peptide
  less two NH3 holding the peptide as its +2NH4 form) is the same coincidence.

Peptides fragment in the source readily (the scorer's "source fragment" class counts b ions as
well). Three items, each measured on all sets before any default (peptide runs, synthetic
presets, oligonucleotide sets):

1. **The peptide method fits no NH4 by default.** `qtof_rplc_pos_peptide` excludes NH4 from the
   rplc list; a method for ammonium buffers includes it.
2. **In-source losses are the species' own.** An envelope at -17.03 (NH3) or -18.01 Da (H2O),
   and their sums, whose trace follows a species' trace (the elution test the mass-trace
   regions use) is that species' in-source loss: folded into its amount and named, or listed
   apart as "in-source -NH3", never a species of its own, and never the parent of the species
   through an NH4 column. The same question for b and y ions of the target.
   The user's rule for the cases where masses cancel (2026-12-14, verbatim): "这类质量抵消的案例如果不是独立的峰，而是和其它峰有相似的EIC迹线，应当优先视作源内裂解"
   (where a loss and an adduct shift cancel, and the lighter envelope is no peak of its own but
   has an extracted-ion trace like another peak's, read it first as in-source fragmentation of
   that peak). So the order of readings is: a peak of its own (its trace peaks apart from every
   stronger species') is a species; one whose trace follows a stronger species' is that
   species' in-source loss; reading the stronger species as the lighter one's adduct form comes
   last and only where the adduct itself is evidenced on species that elute apart.
   The user, after asking a colleague who works on peptides (2026-12-15, verbatim): "我向多肽专业的同事求证了，多肽的主峰确实容易出现强烈的源内裂解，占比会相当高，故我认为之前算法出现将正常的主成分判定为源内裂解产物的加合物是可能的"
   (a peptide's main peak readily fragments in the source, and the share can be high, so the
   earlier reading of a normal main component as an adduct of its own in-source product is a
   failure the data can produce). For this rule it means the loss is not always the weaker
   envelope: which of a co-eluting pair 17.03 or 18.01 Da apart is the parent is decided by
   mass, not by strength. The heavier one is the parent, since a loss only takes mass away,
   and "follows a stronger species' trace" above reads "follows the heavier species' trace"
   for these pairs. Its share can be large, so whether it is folded into the parent's amount
   or listed apart changes the parent's amount; that choice stays the user's.
3. **Scoring.** Rows that are in-source losses or fragments of a reported species are counted
   as such, not as explained impurities.
4. **A stated composition of the main component checks and breaks ties; it decides nothing
   else.** The user (2026-12-14, verbatim): "要能正确判断主峰的类型，我认为这种情况下给出期望中主成分的组成可能会有帮助。但这对于主峰质量不正确的情况（比如我们遇到过某些payload-linker由于linker非常活泼，在分析中完全水解或者与流动相中的组分反应了），可能构成误导（还好我们这些样品发生了预期外的反应后，质量显著地改变了）"
   (a stated composition can help to judge the main peak's type, but where the main peak's
   mass is not the expected one, as with payload-linkers whose linker hydrolysed completely or
   reacted with the mobile phase, it can mislead). Notes for a later build, not implemented:
   - It never moves a measured result: not a mass, a monoisotopic pick, a charge, a fold or a
     split. It chooses only between readings that explain the same ions equally well (-NH3
     with +NH4 above, run 023's -2NH3 with +2NH4), and only where the reading it favours has
     a species measured on its own within the mass tolerance of the expected one. In the NH4
     cases above the traces decide without it (item 2); the composition adds a check that
     the expected species is the main peak.
   - Where no species lies at the expected mass, the report says "expected main component not
     found", lists the strongest species' differences from it with the explanations the
     modification table offers (hydrolysis +18.011 Da and so on), and renames nothing.
   - A difference near a whole number of isotope spacings is not used: hydrolysis (+18.011)
     and +NH4 (+17.027) differ by 0.984 Da, oxidation (+15.995) and +NH4 by 1.03 Da, and
     deamidation is +0.984 Da itself; where isotopes are not resolved (RDa oligonucleotides,
     ToF proteins) an average mass or a monoisotopic pick may be off by about 1 Da. Such a
     case is marked "isotope pick or chemical change, not told apart".
   - Series derived from the composition (the target list of `detection_plan.md`, phase 2:
     n-1, n+1, PO, depurination, adducts; missing residues, protecting groups, oxidation for
     peptides) are offsets from the main species as measured. The stated composition checks
     the main species and does not move the series; where the main species is not at its
     expected mass the series follow the measured one and the report says so.

   `quant.main_species: mass:<value>` already names the main species for quantitation; a
   sequence or formula field would extend it under these rules. This keeps the earlier
   decision that the theoretical reference is recorded and not built for now.

## Planned: detecting more, in four phases (proposed 2026-12-14)

A plan made in a separate working session and passed on by the user on 2026-12-14, with the
first phase's baseline measured there the same day: `detection_plan.md`. Phase 1 turns the
recall test of `dev/digital-spike/` into a standing benchmark (measured: the two defaults of
2026-12-11 take the recorded spikes from 21 to 25 of 41 with the comb and from 24 to 28 of 41
with the window-view v6 network, the gain all theirs; no literature species lost); phase 2
tests candidates on per-scan traces; phase 3 replaces the fixed gates by a score calibrated
with decoys; phase 4, optional, trains a judge. Notes from this branch are in that file,
marked as such.
