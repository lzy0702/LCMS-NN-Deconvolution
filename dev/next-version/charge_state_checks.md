# Charge states: two prototypes measured on 2026-12-10

The package tests the listed charge states isotope peak by isotope peak where the isotope peaks
are resolved (`lcmsdeconv.features.charge_check`; numbers in
`public_oligonucleotide_data.md`). Two questions came after it. Neither prototype is in the
package; the scripts were run from a scratch directory against the package's outputs.

## 1. Spectra without resolved isotope peaks: comparing the envelopes of the charge states

**Data.** Runs 1, 4 and 8 of Confidential sample 1 (time-of-flight, IP-RP, negative mode; the
main component near 8.2 kDa), processed with the comb. All of their species are "not tested:
isotope peaks not resolved" in the package.

**Method.** Each fitted charge state's summed apex spectrum (scans within 0.05 min) is moved to
the neutral-mass domain, x = (m/z + 1.007276)·z − M. On a time-of-flight instrument a peak is
then equally wide at every charge (M/R), so the envelopes of two states of one species should
lie on each other. The profiles are put on a 0.05 Da grid over ±45 Da and smoothed with a
Gaussian of σ = 0.6 Da: at 8 kDa the isotope peaks are half resolved (0.55 Da wide, 1 Da apart),
so the raw profile ripples and its apex jumps by whole daltons from state to state. Each state
is compared with the species' strongest gate-listed state:

- `r_core`: Pearson correlation of the smoothed profiles within ±8 Da;
- `d_cen`: difference of the centroids (the part above 20 % of the top);
- `w_ratio`: ratio of the widths;
- `r_trace`, apex: the trace of a ±2.5 Da window against the reference state's over ±0.3 min,
  and whether it peaks within 0.12 min of the species.

Decoys are the same windows at ±61.37, ±97.37 and ±131.37 Da from the species' mass.

**Result.** 523 states have signal in their window at the apex (151 gate-listed and 253
fitted-only states have none), with 1461 decoys.

| | gate-listed | fitted only | decoy |
|---|---|---|---|
| `r_core`, median | 0.86 | 0.22 | −0.10 |
| \|`d_cen`\|, median (Da) | 0.48 | 2.69 | 4.20 |
| `w_ratio`, median | 1.01 | 0.76 | 0.45 |
| `r_trace`, median | 0.22 | 0.13 | 0.00 |

With the draft criteria (`r_core` ≥ 0.9, \|`d_cen`\| ≤ 1 Da, `w_ratio` 0.67 to 1.5, `r_trace` ≥ 0.7
and the apex):

| apex height | gate-listed | fitted only | decoy |
|---|---|---|---|
| ≥ 500 counts | 66 of 86 | 0 of 26 | 0 of 96 |
| < 500 counts | 15 of 211 | 1 of 200 | 1 of 1365 |

- Where a state has enough signal the comparison separates as sharply as the decoys allow. The
  main component (8235.94 Da, 61.9 %): every listed state has `r_core` 0.98 to 1.00, \|`d_cen`\| ≤
  0.19 Da, `w_ratio` 0.94 to 1.05 and `r_trace` 0.89 to 0.99.
- A weak state cannot be read: 196 of the 211 weak gate-listed states fail, most on the trace
  (its median is 0.22), and that says nothing about whether the ion is there. Such a state has
  to be "not tested: signal too weak", not "not confirmed".
- One hump carries little shape. The discrimination rests on where the hump is (the centroid),
  how wide it is (an ion of another charge z′ read at z has its width scaled by z/z′) and the
  trace. The correlation over the whole ±45 Da window is not specific: neighbours a few daltons
  away dominate it.
- What it finds beyond the main component: at 8413.08 Da (4 %) z = 10 agrees while the
  gate-listed z = 6 and 7 sit 2.4 to 2.6 Da high with `r_core` 0.5 (another co-eluting compound a
  few daltons heavier at low charge), and the fitted z = 13 is a narrow peak (`w_ratio` 0.20).
- Limits: adduct proportions change with charge, so only the core of the envelope is compared;
  the thresholds are a draft set on three runs of one sample; an Orbitrap's peak width in the
  mass domain grows with charge, so the width measure needs the instrument's law there.

## 2. A theoretical isotope pattern as the reference

The reference of both tests is measured: the species' strongest state. The question was whether
a pattern computed from a composition would do better. The pattern used here is the class's
average composition at the species' mass (`class_isotope_pattern(mass, "ps_rna")`), not an exact
formula.

**A. Unresolved envelopes (the three runs above).** The theoretical pattern, each isotope peak
M/15 000 wide, smoothed as the measured profiles, replaces the reference state; the reference
state itself can then be tested.

| apex height | states | shape passes, measured reference | shape passes, theory | with trace: measured | with trace: theory |
|---|---|---|---|---|---|
| gate-listed, ≥ 500 | 86 | 69 | 75 | 66 | 71 |
| gate-listed, < 500 | 211 | 53 | 13 | 15 | 10 |
| fitted only, ≥ 500 | 26 | 4 | 5 | 0 | 0 |
| fitted only, < 500 | 200 | 4 | 4 | 1 | 1 |

Decoys against theory: 1 of 1085 passes the shape (0 of 86 with ≥ 500 counts). The reference
states themselves against theory: 9 of 9 with ≥ 2000 counts pass (`r_core` median 0.99, \|`d_cen`\|
0.10 Da, `w_ratio` 1.04), 13 of 25 between 500 and 2000, 1 of 225 below 500 (median width a
sixth of the theoretical one: spikes, not envelopes).

**B. Resolved isotope peaks (the six public Orbitrap runs, 361 tested species).** The reference
state's peak heights against the theoretical ones, the isotope index of the tallest peak fitted
within ±2:

- Pearson correlation: median 0.96; 312 of 361 at ≥ 0.9, 5 below 0.7. Not flagged as atypical:
  median 0.97 (294 of 309 at ≥ 0.9); flagged: median 0.87 (18 of 52 at ≥ 0.9).
- Even the main components (67 to 81 % of the signal) reach only 0.96 to 0.97, while their own
  states agree with each other at 0.97 to 1.00: on this instrument a clean measured state is a
  better height reference than the class pattern.
- The fitted index differs from the one the reported average mass implies in 156 of 361
  species (−2: 14, −1: 73, +1: 62, +2: 7).

The other states tested against theoretical heights at the template's own peaks (984 states
with at least four template peaks and signal): 283 pass both ways, 40 only against the measured
reference, 19 only against theory; 642 fail both. The changes are near the threshold (medians
0.82 against 0.57 for the first group, 0.58 against 0.74 for the second) and were not read by
eye. Against every theoretical peak of at least 8 % (more points, among them the low tails) 65
more states pass and 7 fewer: a looser test, not better evidence.

**Reading.**

- Theory does not replace a clean measured reference where isotope peaks are resolved: the
  verdicts agree for 94 % of the states and the measured reference fits the other states
  better (median shape 0.90 against 0.87 on the same peaks).
- It adds three things the measured reference cannot give: a test of the reference state itself
  and of species with one charge state (today "not tested"); a second, independent sign of a
  disturbed reference (49 species below 0.9, against 52 flagged by tops and purity, 34 in
  both); and a noise-free reference for unresolved envelopes (71 against 66 of the 86 strong
  listed states, no more decoys or fitted-only states).
- An exact formula for the main component was not measured. What it would add over the class
  pattern is the absolute position of every isotope peak (the index is then not fitted), which
  bears on the mass more than on whether a charge state is there; the main component's states
  are also the ones least in doubt. For impurities no formula is known; the class pattern, or
  the main component's formula with the mass difference applied, is what there is.

## 3. The same two prototypes on more samples (2026-12-10)

Asked for before deciding whether either goes into the package. Nothing was tuned: the criteria
are the draft ones of section 1.

### All 11 runs of Confidential sample 1

The 11 runs hold six different main components (8086.7, 8104.8, 8235.9, 8249.9, 8264.0 and
8278.0 Da), all of one family and on one instrument. Counts of states that pass (profile,
centroid, width, trace and apex), runs 1, 4, 8 and the other eight apart:

| | runs 1, 4, 8 | the other eight | all 11 |
|---|---|---|---|
| gate-listed, ≥ 500 counts | 66 of 86 | 221 of 301 | 287 of 387 (74 %) |
| gate-listed, < 500 counts | 15 of 211 | 27 of 553 | 42 of 764 |
| fitted only, ≥ 500 counts | 0 of 26 | 6 of 74 | 6 of 100 |
| fitted only, < 500 counts | 1 of 200 | 6 of 672 | 7 of 872 |
| decoy, ≥ 500 counts | 0 of 96 | 5 of 391 | 5 of 487 |
| decoy, < 500 counts | 1 of 1365 | 6 of 4685 | 7 of 6050 |

- The eight new runs behave as the first three did (73 % against 77 % of the strong listed
  states).
- The five strong decoys that pass are one case: the window 131.37 Da above a 7972.2 Da species
  of run 3 lies 1.2 Da from that run's main component (8104.8 Da, same retention time), at five
  charges. A decoy that falls on a real compound is not a false pass.
- The six strong fitted-only states that pass are states the decoder's gate had left out and
  that look real: three of an 8423.4 Da species of run 9 (2400 to 3500 counts, profile 0.94 to
  0.99, trace 0.92 to 0.96), and one each of four other species.

With the theoretical envelope as the reference, all 11 runs: strong listed states 301 of 387
(78 %, against 74 %), weak listed 37 of 764, strong fitted-only 11 of 100, weak fitted-only 8 of
872; strong decoys 5 of 437 on shape alone. The reference states themselves against theory: 45
of 47 with ≥ 2000 counts, 40 of 80 between 500 and 2000, 7 of 828 below 500.

### Four other compounds, with a truth the comparison does not see

The six public Orbitrap runs (two 5.2 and 6.8 kDa oligonucleotides in two chromatographic modes,
an antisense strand, an siRNA strand) were read as if their isotope peaks were not resolved:
each state's apex spectrum, in the mass domain, was blurred to a peak width of M/15 000. The
reference is the strongest state the decoder's gate listed; the truth is the isotope-peak test
on the resolved scans.

| truth by the isotope-peak test | states with signal | pass |
|---|---|---|
| confirmed | 334 | 263 (79 %) |
| not confirmed | 1041 (162 more have an empty window) | 40 (3.8 %) |
| decoy windows | 6855 | 5 |

- Of the states the comparison passes, 13 % (40 of 303) are ones the isotope peaks reject:
  envelopes of the right place and width whose isotope peaks do not fit. That is what cannot be
  seen without resolved isotope peaks, and it is the floor of this method's errors on these
  samples.
- The real states that fail do so on the profile (53 of 71); the height relative to the
  reference matters little here (78 %, 82 % and 76 % pass above 10 %, between 2 and 10 % and
  below 2 % of the reference), because these scans are thresholded and carry no noise floor. A
  time-of-flight run does carry one, which is why the weak states of the RDa runs cannot be
  read.
- The profile threshold trades the two errors: at 0.85, 270 of the confirmed and 58 of the
  rejected states pass; at 0.95, 226 and 14.
- The reference the comparison picked is the isotope test's own reference in 342 of 361 species,
  a confirmed state in 14 and a rejected one in 5.

### What was not tested

No real run without resolved isotope peaks of another compound class (a protein, a larger
oligonucleotide) or from another instrument is at hand. A synthetic protein run was not used:
the renderer shares the assumptions of the comparison.

## 4. Species left with one charge state

Note from the user (2026-12-10): in manual interpretation a species with a single charge state
is usually not taken into the final result (for multiply charged analytes; small molecules
excepted). Measured against that rule, nothing changed in the package:

**Six public Orbitrap runs (isotope-peak test, 361 tested species).**

| | one confirmed state | two or more |
|---|---|---|
| found real by the earlier check of every report | 90 (2.9 % of the signal) | 216 (96.3 %) |
| not found real | 40 (0.6 %) | 15 (0.1 %) |
| listed in the papers | 7 | 57 |

Dropping the single-state species would remove 40 of the 55 reports not found real, and with
them 7 species the papers list: a PO form at 6777.2 Da (0.03 %), 4512.8 and 3207.5 Da of the
HILIC run, the deamination products at 6794.9 Da (1.9 %) and 6795.1 Da (0.46 %), a GalNAc-loss
product at 6590.7 Da (0.74 %) and an n−1 at 6448.0 Da (0.14 %). Several of them sit within a
dalton of a larger co-eluting species whose peaks disturb their other states. Under the rule
that no true species may be lost they can be marked, not dropped.

**The 11 runs of Confidential sample 1 (envelope comparison, 979 reports).**

| | reports | share of the signal |
|---|---|---|
| two or more mutually consistent states | 84 | 94.4 % |
| one state, the reference ≥ 500 counts | 56 | 3.6 % |
| one state, the reference < 500 counts | 815 | 1.9 % |
| one fitted state, or out of range | 24 | 0.1 % |

Eight reports per run on average carry 94 % of the signal with two or more consistent states;
the 815 reports whose strongest state is below 500 counts are the ones a reader would not take
up.

## 5. What went into the package (2026-12-10)

Agreed by the user after sections 3 and 4: the envelope comparison for spectra without resolved
isotope peaks, theory as a check of the reference, and a mark and a table of their own for
species without a second confirmed charge state; all three for listing and marking only.

- The envelope comparison is `features.charge_check._check_envelopes`, with the draft criteria.
  Two things differ from the prototype. The core, the centroid limit and the trace window scale
  with the sd of the smoothed envelope (2.75 sd, a third of an sd, 0.85 sd; 8, 1 and 2.5 Da at
  8 kDa), so that the 16 kDa species of these runs are no longer read in a window made for
  8 kDa. And "too weak" has a definition a run can be asked for: the scans of these runs are
  whole counts with zeros suppressed (61 to 65 % of a scan's points are positive, the smallest
  is 1), so there is no noise floor to measure; a top under 500 counts of the summed scans has a
  counting noise above 4.5 % of itself, and the same ratio (22.4) is asked of scans with a
  noise floor. How much of the envelope holds signal was tried as the measure and separates
  worse than the height.
- A fallback to a theoretical reference was not built. Where the measured reference is strong
  and unlike theory (42 species, 3.1 % of the signal), testing the strong states against the
  theoretical envelope instead changes 3 of 48 verdicts (2 more pass, 1 fewer); where it agrees
  with theory, 21 more and 4 fewer of 418.
  Ruling of the user (2026-12-10): recorded, not to be implemented for now. If it is taken up
  later, the place is `_check_envelopes` and `check_species`, where the reference is chosen;
  the case it would serve is a reference state that is strong and fails the check against
  theory, and the measurement to repeat is the one above.
- The first version of the mark counted the states a species is listed with. On these runs
  that marked 20 of 979 reports, because a state too weak to test stays listed as the decoder
  left it. The mark now counts confirmed states (`confirmed_states`): 914 of 979 reports are
  listed apart and the main table keeps 65 with 93.9 % of the signal. On the six Orbitrap runs
  127 of 366 are listed apart, among them the 7 literature species of section 4.
  Counting confirmed states instead of listed ones was agreed by the user on 2026-12-10.
- Ruling of the user (2026-12-10): no mass limit for peptides. The bundled peptide method sets
  `second_charge_state_min_mass` to 0; the default of the other methods stays 2000 Da.
