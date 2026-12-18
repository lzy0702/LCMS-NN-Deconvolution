# Validation

## Synthetic benchmarks

`scripts/benchmark_synth.py` scores the whole chain against known truth and reports mass error,
recall and precision by abundance tier, and adduct-fraction error. Run it with:

```bash
python scripts/benchmark_synth.py --runs 5 --out docs/benchmarks.md
```

`lcmsdeconv evaluate <dir>` scores a single processed directory against its `truth.json`.

Component-level checks that run in the test suite:

| Check | Result |
| --- | --- |
| Isotope patterns against pyteomics | monoisotopic mass agrees to below 2 mDa from small molecules to 100-atom peptides |
| Deconvolution of a 17 kDa protein with 10 % sodium adduct | mass within 0.2 ppm, adduct fraction 12 % against a true 10 %, residual 3.5 % |
| Whole run: 12.3 kDa protein with seven impurities | main mass exact, impurity table populated, 14 s end to end |
| Integrator on analytic Gaussians | isolated peak area exact to 0.00 %, valley cluster total exact to 0.0 % |
| Non-negative least squares through the normal equations | agrees with the direct solve to 2e-10, twelve times faster |
| ONNX export | outputs match PyTorch to about 1e-6 |
| Ionisation saturation | detected on a compressed response, not raised on a linear one |
| Charge estimation without a model | the comb estimator names at least six of eleven charge states of a 20 kDa envelope |
| Impurity recovery, whole run, no trained model | main species exact; three of seven true components recovered, including a 4 % impurity 438 Da below the main |
| A saturated 144 kDa antibody in a two-peak run | found at the correct retention time, 520 ppm high, charge states agreeing to 11 ppm; 180 frames processed in 7.5 s |

## Defects this validation found

Running the pipeline end to end surfaced several defects that unit tests alone had not:

- The elution profile normalized by the maximum of the times passed to it, so evaluating it one
  frame at a time always returned 1.0 and every synthetic run had a flat chromatogram.
- Grid resampling averaged the samples falling in a bin, which makes the result independent of
  how much signal survived vendor thresholding, so deconvolved chromatograms came out flat.
- Candidate charge ranges were unbounded, so one least-squares solve could span sixty charge
  states across the whole grid and take eight seconds.
- Charge misassignment produced candidates at M/n and n*M that were fitted as separate species.
- A heavily adducted species was reported at its adducted mass rather than its base mass.

All are fixed; each has a regression test.

A second round, driven by charge oracles and per-species loss attribution
(`lcmsdeconv.diagnostics`, see `lessons.md`), found more, in the generator and in the decoder:

- The elution profile underflowed to zero when its tail was short against its width, deleting
  about 2 % of synthetic chromatographic peaks from the data while keeping them in the truth.
- A per-charge adduct propensity left the un-adducted form of large proteins at a few percent of
  their signal, so the true mass was nearly invisible.
- Impurities drew charge envelopes unrelated to their parent's; nucleic-acid charge states were
  too low for ion-pairing LC-MS.
- The network was trained on spectra rendered straight onto the grid with the generator's noise
  level, but run on resampled, thresholded, summed profiles with an estimated noise level; the
  comb feature wrapped window edges into each other.
- The region finder dropped chromatographic peaks under 5 % of the tallest, deleting a second
  main component before deconvolution.
- The mass histogram turned every resolved isotopologue into a candidate.
- The consistency gate snapped impurities onto the main component's apex, and one outlying
  charge state could veto a consistent candidate.
- The adduct walk-down compared a base-only fit with a full adduct fit, so it moved main
  components onto weaker neighbours one adduct lighter.
- A species was fitted only over the charges that voted for it, leaving the rest of its envelope
  to be explained as false species.
- Inference imported PyTorch, which only training needs.

A third round followed from resampling vendor-thresholded profiles correctly (`lessons.md`,
section 14), which removed a 40-180-fold inflation of the noise estimate on real Orbitrap
regions and with it what that inflation had hidden:

- A thresholded segment's edge point stood for half the gap beside it, and region sums
  interpolated every scan onto one scan's axis, ramping across its own gaps and dropping what
  lay off that axis.
- On thresholded data some ion stands above the noise near almost every position, so the
  envelope gate's "isotopologue position populated" and "envelope present" passed charge ladders
  of unrelated ions; the comb now needs peaks of the predicted size and the charge states of a
  region's sum must co-elute.
- Least-squares weights taken from each bin's own value scaled the main species to a fifth of its
  envelope (Neyman's chi-square bias); they now come from the local maximum over a peak width.
- The class's average isotope pattern placed resolved isotopologues 0.11 Da off a real product's;
  templates are aligned to the resolved peaks before the fit.
- A weaker species' adduct column could take a stronger one's coinciding adduct (the PS-to-PO
  impurity plus potassium is the main species plus sodium to 0.07 Da).


## Real Orbitrap runs

Four Thermo Q Exactive runs of oligonucleotide mixtures (a GalNAc-conjugated phosphorothioate 16-mer
spiked with 2 % of each of five impurities, and its non-conjugated form spiked with its deaminated
form; ion-pairing reversed phase and ion-pairing HILIC; negative mode, profile at 140k) are read
directly from `.raw` (`lcmsdeconv.io.thermo.read_thermo_raw`). They are the runs of Tutiš et al.,
Anal. Chem. 2025, 97, 15717-15726 (https://doi.org/10.1021/acs.analchem.5c01407), whose Table 1
gives the average masses; `scripts/validate_oligo_runs.py` scores a run against them, and checks
every other report with extracted-ion chromatograms. Of 20 known species the original code found 2
among 87 reports; before the resampling fix the code found 13 among 39 (15 of 20 with
`deconvolution.single_charge`), after it 15, and 15 of 29 SI-listed impurities, among 198 reports,
and the current code finds all 20, and all 29 SI-listed impurity elutions (five IP-RPLC shortmers
among them read 0.52-0.75 Da light of their own isotopologues), among 252 reports, 127 of them
EIC-confirmed and 60 unconfirmed, with base-form amounts within 0.88-1.19 of their references for 19
of the 24 impurities in the amounts table (extracted-ion references, two of them read on the
species' own isotopologues: n-2 under IP-RPLC and 1883.3 under IP-HILIC). Details, mass errors and
what is still wrong are in `benchmarks.md`; the defects these runs exposed, and what the truth table
changed, are in `lessons.md`, sections 11, 14, 15, 16 and 17.

## Public data

No real measurements are used for training. Two public sources are reachable without
authentication and are used only to confirm the software behaves sensibly on real spectra:

| Source | Content | Licence |
| --- | --- | --- |
| [UniDec example data](https://github.com/michaelmarty/UniDec) (`unidec/bin/Example Data`) | native mass spectra of bovine serum albumin, alcohol dehydrogenase, GroEL and lipid nanodiscs, as two-column text | modified BSD |
| [ms_deisotope test data](https://github.com/mobiusklein/ms_deisotope) (`tests/test_data`) | Orbitrap mzML with isotopically resolved MS1 of alpha-1-acid glycoprotein glycopeptides | Apache 2.0 |

`scripts/fetch_public_data.py` downloads them into `data/public/` (git-ignored).

Larger repositories worth using on a connected machine, which the sandbox that produced this
package could not reach:

- MassIVE and PRIDE for intact-protein and top-down LC-MS runs (convert with msconvert).
- The Consortium for Top-Down Proteomics benchmark sample for cross-platform intact-mass data.
- Vendor application notes for oligonucleotide ion-pairing LC-MS, which document the adduct
  patterns the ion-pairing adduct library is built around.

## Decoy estimate of false species

`deconvolution.decoy_fdr` (off by default; `features.fdr`) reads a run a second time with every
reported species' mass excluded, together with its adduct forms and harmonics (1.5 Da or 100 ppm,
whichever is wider), and counts what that reading reports against the species at or above each
deconvolution score: FLASHDeconv's signal decoys (Feroz et al., Proteomics 2026,
doi:10.1002/pmic.70209). `scripts/decoy_fdr_check.py` sets the estimate against the truth of
synthetic runs of four realistic settings, eight seeds each, a species counting as true when it
lies within 1.5 Da (or 100 ppm) and 0.5 min of a true species:

| setting | species | false | decoys | true proportion | estimate | mean per-run difference | true proportion at q <= 0.05 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| protein 12-40 kDa (rplc_pos_protein) | 86 | 48 | 34 | 0.56 | 0.40 | 0.22 | 0.33 (46 species) |
| resin-made peptide 0.8-6 kDa (qtof_rplc_pos_peptide) | 80 | 12 | 4 | 0.15 | 0.05 | 0.11 | 0.12 (74) |
| DNA 4-12 kDa, real-like charges (iprp_neg_oligo) | 67 | 13 | 24 | 0.19 | 0.36 | 0.27 | 0.09 (44) |
| phosphorothioate RNA 4-12 kDa (iprp_neg_oligo) | 65 | 20 | 15 | 0.31 | 0.23 | 0.21 | 0.17 (41) |

The score separates true from false species (area under the curve 0.89 for the proteins, 0.81
for the peptides, 0.66 for the DNA), and the decoys' scores resemble the false species' (0.53-0.62
against them). The counts do not: the estimate is low for proteins, peptides and phosphorothioate RNA and high for DNA,
by 0.1-0.3 per run on average, about what FLASHDeconv's authors report for top-down data. The
false species the decoys miss are those the decoy reading cannot make again because it excludes
their masses: adduct forms reported as species of their own and second readings of a strong
species, which are most of the false species of the protein and peptide runs. The estimate
therefore stays out of reports; the plan's condition for reporting it (agreement on synthetic
data) is not met.

While building the check, a synthetic peptide run drawn with the protein charge model (a 3.2 kDa
peptide up to 18+) lost its main species to its own half-mass reading: the peptide method reads
charges 1-8, so every even charge state above 8 votes for the half mass, and the candidate
cleanup then drops the true mass as that reading's dimer. Real peptides of this size carry far
fewer charges, and the synth command's peptide preset (resin-made peptides, charged by their basic
sites) does not show it; a method whose charge range is narrower than the sample's will.

## Co-eluting impurities: template fit, isotope pattern and extracted ions

`scripts/coelution_quant.py` renders a 2.2 kDa peptide (GLMNVEKTFGSQYRWLAHG, charges 2-4) with
one impurity of it on the `qtof_rplc_pos_peptide` method's analyser (time-of-flight, R 45 000),
no adducts, the impurity's apex at the main peak's or 0.1 min (two peak sigmas) after it, at 1,
5 and 20 % of the main's amount, three noise seeds each. It quantifies the impurity three ways
against the rendered amounts: the chain's template fit (the impurity's area over both species'
areas, where it is reported as a species of its own); the share of a one-dalton-heavier form
that the main species' isotope pattern gives (`isotope_blends`, below); and the usual
extracted-ion quantitation, the most abundant isotopologue of each compound at each charge state
within 10 ppm, summed over the charge states and the run. Shares are of main + impurity, in %
(mean +/- s.d. of the seeds):

| impurity | apex after main (min) | true | template fit (separate species) | runs without it | isotope pattern (+1 Da share) | XIC |
| --- | --- | --- | --- | --- | --- | --- |
| deamidation (N->D, +0.984 Da) | 0 | 0.99 | not reported | 3 | - | 35.96 ± 0.01 |
| deamidation (N->D, +0.984 Da) | 0 | 4.76 | not reported | 3 | 6.37 ± 0.23 (2 of 3 runs) | 36.96 ± 0.01 |
| deamidation (N->D, +0.984 Da) | 0 | 16.67 | not reported | 3 | 16.53 ± 0.45 | 40.03 ± 0.01 |
| deamidation (N->D, +0.984 Da) | 0.1 | 0.99 | not reported | 3 | - | 35.99 ± 0.03 |
| deamidation (N->D, +0.984 Da) | 0.1 | 4.76 | not reported | 3 | - | 36.98 ± 0.02 |
| deamidation (N->D, +0.984 Da) | 0.1 | 16.67 | not reported | 3 | 17.32 ± 0.51 | 40.06 ± 0.04 |
| oxidation (Met, +15.995 Da) | 0 | 0.99 | 1.00 ± 0.00 | 0 | - | 0.97 ± 0.01 |
| oxidation (Met, +15.995 Da) | 0 | 4.76 | 4.81 ± 0.00 | 0 | - | 4.64 ± 0.01 |
| oxidation (Met, +15.995 Da) | 0 | 16.67 | 16.84 ± 0.02 | 0 | - | 16.28 ± 0.04 |
| oxidation (Met, +15.995 Da) | 0.1 | 0.99 | 1.00 ± 0.01 | 0 | - | 0.96 ± 0.01 |
| oxidation (Met, +15.995 Da) | 0.1 | 4.76 | 4.81 ± 0.01 | 0 | - | 4.63 ± 0.02 |
| oxidation (Met, +15.995 Da) | 0.1 | 16.67 | 16.83 ± 0.01 | 0 | - | 16.27 ± 0.01 |
| des-Gly (-57.021 Da) | 0 | 0.99 | 0.99 ± 0.00 | 0 | - | 1.03 ± 0.01 |
| des-Gly (-57.021 Da) | 0 | 4.76 | 4.77 ± 0.01 | 0 | - | 4.93 ± 0.01 |
| des-Gly (-57.021 Da) | 0 | 16.67 | 16.70 ± 0.01 | 0 | - | 17.16 ± 0.02 |
| des-Gly (-57.021 Da) | 0.1 | 0.99 | 0.99 ± 0.01 | 0 | - | 1.02 ± 0.01 |
| des-Gly (-57.021 Da) | 0.1 | 4.76 | 4.78 ± 0.01 | 0 | - | 4.93 ± 0.03 |
| des-Gly (-57.021 Da) | 0.1 | 16.67 | 16.72 ± 0.02 | 0 | - | 17.18 ± 0.01 |

Where the impurity's ions lie apart from the main's (oxidation, a deleted glycine), the template
fit and the extracted ions both recover the amount, the template fit within 0.2 percentage
points. A deamidated form (+0.984 Da) is the case extracted ions cannot handle: each of its
isotope peaks lies 0.019 Da (8.7 ppm at these charges) from one of the parent's, well inside a
peak width (22 ppm at R 45 000), so its extracted ion current is mostly the parent's and reads
36-40 % whatever its amount; a narrower window does not help while the peaks are unresolved. The
chain reports the two as one species. Its isotope teeth then read as the class pattern plus the
same pattern one tooth up (`deconv.mono.plus1_blend`, a least-squares fit from the
monoisotopic tooth up), and the heavier form's share is reported where it is at least 5 % and
three standard errors (judgement `ISOTOPE_PLUS1`, results.json `isotope_blends`): 16.5-17.3 %
for a true 16.7 %, 6.4 % in two runs of three for a true 4.8 %, nothing for 1 %. The
composition the class pattern does not describe exactly biases the share by about one to two
percentage points; a share of a few per cent is a hint, not an amount. The species keeps the
whole area: the share is reported beside it, not subtracted.

Building this example showed that a run of two species could lose every monoisotopic mass to a
trace one: a 1+ reading among the 3+ ion's isotope peaks (0.05 % of the main's amount) reads
three peak widths wide, and the median of two widths then exceeded the resolution guard. The
run's width (`process.run_peak_width`) now counts a species below 1 % of the strongest one's
amount in proportion to its amount.

## Where each method can read a monoisotopic mass

A monoisotopic mass is read only where the isotope spacing of a charge state (1.00336 / z) spans
at least `deconvolution.mono_min_spacing_fwhm` peak widths of the method's instrument model
(`deconv.mono.resolved_charges`). On a flat time-of-flight model that makes a mass limit, the same
for every charge state; on an Orbitrap model, whose resolving power falls with m/z, the limit
depends on the charge states a mass is seen at. Sweeping each shipped method over 0.5-80 kDa with
its own charge range gives the mass up to which at least one charge state qualifies:

| Method | Analyser, R at m/z 1000 | Threshold | Mass range of the method | Monoisotopic up to |
| --- | --- | --- | --- | --- |
| `qtof_rplc_pos_peptide` | TOF, 45 000 | 2.0 | 500 - 12 000 | 22.5 kDa |
| `rplc_pos_protein` | TOF, 30 000 | 2.0 | 2 000 - 200 000 | 15.0 kDa |
| `iprp_neg_oligo` | TOF, 30 000 | 2.0 | 1 000 - 60 000 | 15.0 kDa |
| `iprp_neg_long_rna` | TOF, 30 000 | 2.0 | 5 000 - 50 000 | 15.0 kDa |
| `rda_iprp_neg_oligo` | TOF, 15 000 | 1.5 | 1 000 - 60 000 | 10.0 kDa |
| `orbitrap_topdown` | Orbitrap, 53 666 | 2.0 | 1 000 - 100 000 | 35.0 kDa |

So the peptide method covers its whole mass range with monoisotopic masses, and the protein,
oligonucleotide and top-down methods cover the lower part of theirs and report average masses
above it, which is what the reports state per species. The RDa method's threshold is 1.5 rather
than 2.0 because that instrument's resolving power is flat and low; at 2.0 it would stop at
7.5 kDa.

## Polymer series

`polymer` (`features.polymer`) reads oligomer series from the species list: ladders of the repeat
unit's mass, the end group read from the remainder, then each series' chain-length distribution,
Mn, Mw and dispersity, signal-weighted. `scripts/polymer_series_check.py` renders synthetic runs
of oligomers (`synth.polymer`: isotope envelopes of each oligomer at the charges and carriers
given, a retention-time drift per unit) and processes them with the bundled method, the polymer
named (none for the scan), three seeds each:

```
python scripts/polymer_series_check.py --cases peg_nh4,peg_h,ps80_nh4,poloxamer,plga,ppg_scan --seeds 1-3
```

| setting | series | found | Mn error mean / max | Mw error mean / max | chain lengths read (true) |
| --- | --- | --- | --- | --- | --- |
| PEG + mPEG, NH4+ carried (polymer_nh4_pos) | PEG | 3/3 | 0.02 / 0.04 % | 0.05 / 0.09 % | 8-35 (6-37) |
|  | mPEG | 3/3 | 0.90 / 0.92 % | 0.46 / 0.47 % | 7-27 (4-27) |
| PEG, protonated (polymer_pos) | PEG | 3/3 | 0.03 / 0.07 % | 0.07 / 0.14 % | 15-49 (13-50) |
| polysorbate 80, NH4+ carried | POE sorbitan | 3/3 | 0.02 / 0.02 % | 0.17 / 0.19 % | 8-37 (6-37) |
|  | POE sorbitan monooleate | 3/3 | 0.57 / 0.57 % | 0.83 / 0.83 % | 10-34 (7-36) |
|  | POE isosorbide monooleate | 3/3 | 0.19 / 0.44 % | 0.28 / 0.31 % | 8-35 (8-35) |
| poloxamer EO/PO, NH4+ carried | poloxamer | 3/3 | 3.06 / 3.80 % | 5.28 / 5.99 % | 11-22 (4-31) |
| PLGA LA/GA, protonated | PLGA | 3/3 | 8.51 / 8.54 % | 11.73 / 11.74 % | 11-20 (4-31) |
| PPG, NH4+ carried, polymer not named (scan) | PPG | 3/3 | 2.09 / 2.23 % | 0.68 / 0.88 % | 7-25 (2-25) |

Every NH4+-carried series also had its ions carrying one charge by H+, Na+ or K+ read as ion
forms of it (three per run), not as series of their own. The copolymers' mean compositions were
within 0.35 (poloxamer) and 0.79 (PLGA) units of the truth. The homopolymers' errors come from
the weakest chain lengths at both ends; the copolymers' from the deconvolution itself: a
copolymer has dozens of compositions per chain length whose isotope envelopes overlap every
2 Da or so, and the species list holds only the more abundant of them (29 of 306 oligomers of a
PLGA run, none above 1.4 kDa), so the distribution read is the middle of the true one. The
judgement says so where a series is a copolymer.

The scan was checked against false series on the other synthetic presets (protein, peptide,
oligonucleotide, mixture and small molecule, two seeds each, processed with their default
methods): none reported a polymer series.

## Long RNA (guide RNA, mRNA fragments)

`iprp_neg_long_rna` is `iprp_neg_oligo` with RNA as the compound class, 5 000-50 000 Da, z 5-60
and a 1 Da linking floor. `synth --preset long_rna` renders an 88-111 nt RNA (28-36 kDa) with its
n-1, n+1, cyanoethyl, PS->PO and 2'-O-methyl family at a time-of-flight's resolving power, where
the isotopes are not resolved:

```bash
lcmsdeconv synth --preset long_rna --out runs/lrna --peaks 2 --minutes 5 --seed 1
lcmsdeconv process runs/lrna/run.mzML --method iprp_neg_long_rna --out runs/lrna/out
cp runs/lrna/truth.json runs/lrna/out/ && lcmsdeconv evaluate runs/lrna/out
```

| seed | true masses | true components | species listed | >= 10 % | 1-10 % | below 1 % | median mass error |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 31.2-34.5 kDa | 10 | 26 | 2/2 | 2/4 | 0/3 | 1.6 ppm |
| 2 | 29.9-35.1 kDa | 9 | 11 | 2/2 | 2/5 | 0/2 | 1.0 ppm |
| 3 | 32.8-35.4 kDa | 10 | 8 | 2/2 | 2/2 | 0/6 | 2.4 ppm |

The same three runs read with `iprp_neg_oligo` matched the same components in every tier, but
with median mass errors of 7.2, 6.4 and 4.1 ppm (0.14-0.24 Da at 33 kDa) and listed 14, 7 and 13
species. Naming the compound class is what buys the accuracy, not the charge range: the
oligonucleotide method with RNA as the class and its own z 2-40 reached the same 1.0-2.4 ppm,
and listed 18, 8 and 7 species. The wider charge range is what the upper end of the size range
needs - a 48 kDa fragment carries up to 60 charges over m/z 800-2500 - and at 30-35 kDa it
neither gains nor costs: narrowing it to z 10-50 matched the same components with the same
errors and listed 27, 13 and 8 species.

An earlier version of this table came from runs whose RNA length was drawn without the preset's
lower mass (`synth.compounds.sample_oligo` took only the upper one), so they held species from
a few kDa up; the preset now draws lengths inside its range (`lengths_in_range`), and the table
above is from the corrected runs. The method's findings did not change: the same tiers were
found, and the claim that z 10-50 lost a 1-10 % component did not hold on the corrected runs.

Nothing below 1 % was found at this size, and on two of the three runs the species list holds
more entries than there are true components. Both have the same cause: under an unresolved
30 kDa envelope, a -16 Da (PS->PO) or +329 Da (n+1) form at a few per mille is not separable
from the main species' own envelope, and what the fit leaves over is reported as species a few
hundred daltons from the main one. They are what the review page is for; the decoy estimate
above measures how many to expect.

## Antibody and ADC targets

The protein target kind (chains, glycosylation sites, glycoform combinations, an ADC payload and
its DAR series) is checked by arithmetic, not against a run: no public antibody or ADC data has
been processed with it yet.

- Glycoform masses are the sums of the anhydro monosaccharide residues (HexNAc C8H13NO5, Hex
  C6H10O5, Fuc C6H10O4, NeuAc C11H17NO8, NeuGc C11H17NO9); the library's 18 entries and the
  monoisotopic masses they give (G0F 1444.5339, G1F 1606.5867, G2F 1768.6395, G0 1298.4760,
  Man5 1216.4229, G2FS2 2350.8303) are pinned by `tests/test_target.py`.
- A 148 kDa IgG (two heavy and two light chains, two G0F sites, 16 disulfides) computes in about
  0.2 s with 36 related forms; an ADC on top of it has 92.
- Combinations that cannot be told apart by MS1 are marked on each other: G0F/G2F and G1F/G1F
  are both HexNAc8Hex8Fuc2 and have the same mass, and one Hex (+162.05) is also one glycation.
- The DAR average is the area-weighted mean of the payload counts matched: synthetic species at
  DAR 0, 2, 4, 6 and 8 with areas 5, 30, 40, 20 and 5 give 3.80 exactly. Only species matched
  within the tolerance count, and a reduced antibody's chains are not added up for the user
  (for an IgG the whole molecule's DAR is 2x light + 2x heavy).

## Known limitations

- No model is loaded by default; the deterministic comb estimator is used until one is trained
  and installed as `charge_unet.onnx`. The bundled CPU-trained proof model did not beat the
  estimator (two of seven components against three) and is therefore opt-in. It was trained on
  the old grid-rendered frames, so its features do not match what inference computes.
  A CPU-trained model is a proof of the pipeline, not a production model. Retrain on a GPU (see
  `training.md`) before using the software for decisions: the deconvolution mathematics is
  independent of model quality, but candidate generation is not.
- Mass accuracy degrades under heavy adduction. With a realistic adduct load the main species is
  recovered exactly; with an extreme load (several alkali adducts on most ions) the reported mass
  can sit tens of daltons high, because the mass histogram peaks on an adducted form and the
  base-mass search cannot always walk the whole ladder back. Restricting the adduct library to
  what the mobile phase can actually produce is the practical remedy.
- A genuine dimer and a doubled charge assignment are indistinguishable within one spectrum. The
  `suppress_multimers` setting decides which way to resolve it, and is off for the native and
  size-exclusion methods. Where it is on, a species at n times a stronger one's mass with less
  than 0.6 of its amount is dropped after the fit (`refine.drop_multimers`) as a harmonic reading
  where its own charge states carry under a quarter of its fit, and otherwise where it co-elutes
  with the stronger one over four scans or more: a genuine dimer that co-elutes with its monomer
  over that many scans is dropped too, and one in a region of two or three scans is kept.
- The later-elution set-aside of the oligonucleotide methods (`linking.set_aside_later_elutions`)
  names a same-mass species at under a twentieth of the main species, eluting more than 0.2 min
  after its band, in the main species' flags; an isomer of the main species eluting there would
  be named instead of reported. The other methods leave it off.
- With z = 1 among its charges (the Orbitrap oligonucleotide method, from 800 Da), peaks voted
  for by z = 1 beside another charge state take places in the decoder's list of 200 candidates;
  on one synthetic Orbitrap run of 16 that pushed out a weak main species.
- An adduct whose mass is within about 1 Da of a modification cannot be separated from it at
  modest resolving power. Such species are flagged rather than silently merged.
- Adduct fractions become uncertain when the adduct spacing is below about 0.7 peak widths, which
  happens for sodium on a monoclonal antibody at a resolving power of 10 000.
- A copolymer's oligomer series (PLGA, poloxamer) is read from the species the deconvolution
  resolves, which in a dense copolymer spectrum are its more abundant compositions only; its Mn
  and Mw lean to the middle of the distribution (3-9 % off on synthetic runs, see "Polymer
  series"). A fit of the known compositions to the spectrum would read the whole distribution.
- Thermo `.raw` files are read directly (optional `opentfraw` dependency); other vendor formats
  must be converted to mzML or mzMLb first.
- Under ion-pairing HILIC with triethylammonium acetate, oligonucleotide impurities may carry one
  dominant charge state; once the resampling was fixed their weaker states are seen, but an
  impurity with a single state above the noise is still missed unless
  `deconvolution.single_charge` is on, which accepts it when resolved isotope spacing fixes the
  charge, at the cost of more unconfirmed reports.
- On vendor-thresholded data the decoder separates species from charge ladders of unrelated
  ions by isotope sizes and by the co-elution of charge states, not by the noise level. Species
  seen in only a few scans of a region, or whose charge states share their m/z windows with
  other ions, can be rejected (where the isotopes are resolved, a charge state whose window does
  not co-elute is judged again on the species' own isotopologues); a ladder of ions that co-elute
  (a broad column wash) can still pass where the isotopes are not resolved.
- Abundances of a minor species next to a much stronger one depend on templates matching the
  strong species' resolved isotopologues; with the alignment step and base forms compared, 19 of
  the 24 impurities of the real runs' amounts table lie within 0.88-1.19 of their extracted-ion
  references, and the exceptions reach 1.65 under IP-HILIC (4512.6; PO-NC 1.61, n-2 1.27) and
  1.21 (PO-NC) and 0.84 (1883.3) under IP-RPLC (`benchmarks.md`), where they were off by orders
  of magnitude before.
