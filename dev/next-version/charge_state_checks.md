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
