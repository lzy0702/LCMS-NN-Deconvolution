# Public data: analyst, software and literature compared (full report)

Chinese translation: `public_eval_full.zh.md`.

Full report over every public-run job. The interim report (`public_eval_interim.md`, beside
this one) compares the simulated manual interpretation (SMI) with the software on the 17 runs
the analyst read; this report adds the software's results on all 94 public runs and sets them
against the literature. The SMI comparison is summarised here, not repeated.

## What was run

`lcmsdeconv` 0.1.3 on a Colab CPU runtime (public data only), with the methods of the interim
report: `def`, the bundled method preset for the instrument class plus the sample's known
chemistry, and `best`, that method with one or two per-set settings changed (the table of
differences is in the interim report).

| set | deposit | paper | runs | methods | jobs |
|---|---|---|---|---|---|
| Thermo | Zenodo 14927266: GalNAc-conjugated and unconjugated PS 16-mer ASO, IP-RPLC and IP-HILIC, spiked impurities | Anal. Chem. 2025, doi 10.1021/acs.analchem.5c01407 | 4 | `def` | 4 |
| Zenodo 2D-LC | Zenodo 18592075: ASO and siRNA antisense strand, heart-cut 2D-LC | Anal. Chem. 2026, doi 10.1021/acs.analchem.6c04162 | 2 | `def` | 2 |
| D2 | PRIDE PXD012094: synthetic let-7, unmodified and 2'-O-Me-U 21-mers 1:1 | Nat. Commun. 2020, doi 10.1038/s41467-020-14665-7 | 1 | `def`, `best` | 2 |
| D3 | Dryad doi 10.5061/dryad.xpnvx0kk9: RNase T1 oligonucleotide map of BNT162b2 constructs | Sci. Rep. 2023, doi 10.1038/s41598-023-36193-2 | 5 | `def`, `best` | 10 |
| D5 | PRIDE PXD033334: RNase 4 and T1 maps of Fluc, Cluc, EPO (U, m1Y, mo5U) and BNT162b2-sequence mRNA | Nucleic Acids Res. 2022, doi 10.1093/nar/gkac632 | 32 | `def`, `best` | 64 |
| D6 | PRIDE PXD070755: nano-flow HILIC without ion pairing; tRNA and NIST FLuc mRNA digests | Nucleic Acids Res. 2026, doi 10.1093/nar/gkag691 | 13 | `def`, `best` | 26 |
| peptides | crude synthetic peptides, Agilent Q-TOF `_MS` runs (`dev/next-version/public_peptide_data.md`) | - | 37 | peptide method | 37 |
| **total** | | | **94** | | **145** |

Only results derived from these deposits are given here (counts, ratios, mass errors,
timings), each set cited by its deposit and paper; no raw data and no truth table is in the
repository.

All 145 jobs finished without a failure.

## Reading conventions

* **Recall** is counted over truth rows (tiers A and B of the harness truth tables), each
  matched at its exact monoisotopic mass at the harness tolerance of its set (5-10 ppm) and
  within the set's retention-time margin. A row reached only one or two isotope peaks off is
  listed by the scorer as an offset match and is **not** counted here.
* The interim report counted truth **compositions** (rows that share a mass counted once) and,
  for the analyst comparison, only inside the analyst's windows, so the same run carries
  different numbers in the two reports: WRMnew `def` is 238 of 366 compositions in the
  interim report and 326 of 538 rows here.
* **Explained** is the share of reported species the scorer can place: a truth row, an adduct
  or end-group form of one, an isotope offset, a harmonic or multimer, or a digest product
  outside the depositors' search. The rest - including lower masses that merely co-elute with
  a stronger species - count as unexplained.
* Peptide runs have no truth table beyond the target sequence; they are scored as in the
  interim report (target found, its rank and mass error; the other species explained by the
  synthesis chemistry or by chance).
* Run names are those of the deposits; peptide runs are named by their number and family.

## Correction to the interim report

The software counts in the interim report's results table include isotope-offset matches:
`win_recall.py` reads the scorer's `matches.csv`, which lists offset matches beside exact
ones. The analyst's counts do not include them. The effect is 0-3 rows per run; for example
the BNT162b2 m1Y RNase 4 run, `def` 83/152 in the interim table, is 81 exact + 2 offset
matches, and `best` 100/152 is 98 + 2. No conclusion of the interim report changes. This
report counts exact matches only.

## Oligonucleotides against the literature

| set | runs | truth rows | `def` | `best` | species reported `def` / `best` | explained `def` / `best` |
|---|---|---|---|---|---|---|
| Thermo (paper / SI species) | 4 | 20 + 29 | **20 + 29** | - | 236 | see the interim report |
| Zenodo 2D-LC (figure species) | 2 | 18 | 14 | - | 154 | - |
| D2 let-7 | 1 | 37 | **37** | **37** | 360 / 370 | 46% / 49% |
| D3 oligo map, original construct | 3 | 1420 | 960 (68%) | **987 (70%)** | 3914 / 4318 | 41% / 37% |
| D3 oligo map, Delta and Omicron | 2 | 442 | **423 (96%)** | 420 (95%) | 2895 / 3150 | 30% / 27% |
| D5 mRNA digests (PXD033334) | 32 | 2941 | 1873 (64%) | **2358 (80%)** | 11818 / 15695 | 32% / 33% |
| D6 RNA digests (PXD070755) | 13 | 351 | **135 (38%)** | 132 (38%) | 3304 / 2509 | 12% / 12% |

The Thermo and Zenodo rows are the per-run results already given in the interim report (these
two sets were run with the default method only; the Thermo count leaves out the two
adduct-form rows of IPRPLC_GalNAc). Every other row is new here. "Species reported" counts
the species rows the scorer reads (a few rows outside its range are left out); adduct-form
rows are not counted.

### D3: the oligonucleotide map

| run | construct | truth rows | `def` | `best` |
|---|---|---|---|---|
| 20220525_WRMnew_B | original | 538 | 326 | **342** |
| 20220525_WRMold_B | original | 441 | **335** | 317 |
| 20220525_WRMold2_B | original | 441 | 299 | **328** |
| 20220525_Delta_B | Delta | 225 | **216** | 213 |
| 20220525_Omicron_B | Omicron | 217 | 207 | 207 |

The two variant runs are nearly complete (96%); the three runs of the original construct
reach about two thirds of a much longer table. `best` (DIPEA left out of the adduct list,
the TIC baseline redrawn under clusters) moves single runs by up to 29 rows in either
direction - +16 and +29 on two original runs, -18 on the third, -3 on Delta - so the
change is not a better setting, only a different one. The interim report's window-level
finding (six late-eluting species lost by `best` in the WRMnew windows) is one instance of
that.

### D5: mRNA digests

`best` (fixed retention-time regions instead of regions found on the TIC) reaches more
truth rows than `def` on **all 32 runs**, 2358 against 1873 in total:

| construct | enzyme | runs | truth rows | `def` | `best` |
|---|---|---|---|---|---|
| Cluc mRNA (U depleted) | RNase 4 | 6 | 691 | 460 | 585 |
| Fluc mRNA | RNase 4 | 3 | 302 | 240 | 262 |
| Fluc mRNA | RNase T1 | 3 | 207 | 148 | 165 |
| Epo mRNA, U | RNase 4 | 2 | 138 | 60 | 121 |
| Epo mRNA, U | RNase T1 | 2 | 78 | 35 | 60 |
| Epo mRNA, m1Y | RNase 4 | 2 | 163 | 87 | 135 |
| Epo mRNA, m1Y | RNase T1 | 2 | 81 | 52 | 64 |
| Epo mRNA, mo5U | RNase 4 | 2 | 156 | 109 | 138 |
| Epo mRNA, mo5U | RNase T1 | 2 | 94 | 56 | 84 |
| BNT162b2 sequence, U | RNase 4 | 2 | 384 | 236 | 276 |
| BNT162b2 sequence, U | RNase T1 | 2 | 152 | 95 | 108 |
| BNT162b2 (m1Y) | RNase 4 | 2 | 319 | 141 | 201 |
| BNT162b2 (m1Y) | RNase T1 | 2 | 176 | 154 | 159 |

589 rows are reached by `best` and missed by `def` (104 go the other way). They are not
confined to one mass range: 225 are below 3 kDa, 276 at 3-6 kDa, 72 at 6-10 kDa and 16
above. For 242 of them the default method reported no species at all within half a
minute of the row's elution - stretches the TIC regions did not cover - and for the other
347 it reported species close by in time but not that mass. The first part is a region
finding loss; the second says that the fixed regions also change what the fit sees (wider
regions, different scan sums). The cost is time: `best` took 2.4 h of wall clock for the 32
runs against 1.75 h (median 274 s against 185 s a run) and reports a third more species.

### D6: RNA digests (PXD070755)

| sample | enzyme | runs | truth rows | `def` | `best` |
|---|---|---|---|---|---|
| NIST FLuc mRNA | RNase 4 | 1 | 66 | **31** | 26 |
| NIST FLuc mRNA | RNase T1 | 1 | 92 | 20 | 20 |
| NIST FLuc mRNA | colicin E5 | 1 | 99 | 34 | 34 |
| Ile tRNA | RNase 4 | 1 | 16 | 9 | **12** |
| Ile tRNA | RNase T1 | 1 | 9 | 5 | 5 |
| Ile tRNA | colicin E5 | 1 | 20 | 10 | 10 |
| Ile tRNA, HDV construct | RNase 4 | 2 | 17 | 12 | **13** |
| Ile tRNA, HDV construct | colicin E5 | 2 | 11 | **6** | 5 |
| Phe tRNA | RNase 4 | 1 | 10 | 2 | 2 |
| Phe tRNA | RNase T1 | 1 | 1 | **1** | 0 |
| Phe tRNA | colicin E5 | 1 | 10 | 5 | 5 |

D6 is the weakest set: 38% of the truth rows, and only 12% of the reports explained. The
modified nucleosides are not the cause - 336 of the 351 truth rows carry none (5 of the
other 15 are found). What the missed rows share is weak evidence and low mass:

* recall follows the depositors' own MS2 evidence: 12 of 68 rows identified by a single
  spectrum (18%), 37 of 103 by two to four (36%), 43 of 72 by five or more (60%), and 43 of
  the 108 rows taken from the paper's Table S8;
* below 2 kDa only 7 of 51 rows are found (3 lie under the method's 1 kDa floor); 2-5 kDa
  reaches 98 of 239 and above 5 kDa 30 of 61;
* rows ending in 3'-phosphate are found less often (25 of 101) than 2',3'-cyclic phosphate
  rows (104 of 243).

Of the 216 missed rows, 139 have no report within the tolerance, 40 a report just outside
it and 16 the mass at another retention time; 21 are held elsewhere (adduct columns,
isotope offsets, a neighbouring truth row). On the other side, 1193 of the 3201 rows the
scorer cannot place are lower masses co-eluting with a species at least five times
stronger - in-source fragment candidates by elution alone - and 1733 have no explanation.
The truth here lists only what the depositors' search identified (q <= 0.01) and Table S8,
so part of those 1733 may be real digest products the search did not look for; the scorer
cannot tell. `best` (TIC baseline redrawn) cuts the report count by a quarter
(3304 -> 2509) and changes recall by -7/+4 rows across five runs - again a different
setting rather than a better one.

## `def` against `best`: which settings should move

| set | `best` differs by | runs better / worse / equal | net truth rows | species reported | wall clock |
|---|---|---|---|---|---|
| D2 | mass range 1500-10000 -> 1500-7300 | 0 / 0 / 1 | 0 | +3% | same |
| D3 | DIPEA out of the adduct list; TIC baseline redrawn | 2 / 2 / 1 | +45 -21 = **+24** | +10% | +12% |
| D5 | fixed retention-time regions instead of TIC regions | **32 / 0 / 0** | +589 -104 = **+485** | +33% | +38% |
| D6 | TIC baseline redrawn | 2 / 3 / 8 | +4 -7 = **-3** | -24% | -2% |

Only one change is a gain on every run: D5's fixed regions. The D5 runs are digests with
species spread over the whole gradient, and the TIC region finder leaves stretches of them
uncovered (242 of the 589 rows gained lie where `def` reported nothing within half a
minute). The two other changes move runs both ways by tens of rows. So:

* **Fixed regions for digest maps.** Offer fixed retention-time regions as the setting of a
  digest-map preset rather than changing the region source for every method; the Thermo,
  Zenodo and peptide runs were not run with it, so its effect there is unknown. Before
  that, find which of the 347 rows gained *near* a `def` report come from the different scan
  sums rather than from coverage, because that part says the region boundaries themselves
  change the fit.
* **No change from the D3 and D6 arms.** Leaving DIPEA out and redrawing the TIC baseline are
  per-run choices; neither should become a default, and the D3 window result in the interim
  report (six species lost in the late WRMnew windows) is the kind of loss an average hides.

## Quantitation

Two literature values can be checked.

* **let-7 (D2)**: the U21 and Um21 strands were mixed 1:1 by preparation. The software gives
  U21 : Um21 = 0.652 (`def`) and 0.657 (`best`) from the base forms. A preparation ratio is
  not a measurement - the two strands may ionise differently, and the ratio depends on how the
  late tail of each peak is handled - so this says the two methods agree with each other, not
  that either is wrong by a third.
* **Uncapped 5' end of BNT162b2 (D3)**: the paper shows the uncapped 5' piece (ppp-AG) as a
  trace beside the capped one (cap-AG) and states that the majority is capped; it gives no
  percentage. The intensity scales of its Fig. 3 panels put uncapped at 3.2%, 2.1% and 1.8%
  of capped (original, Delta, Omicron) - signal maxima, so an order of magnitude, not an
  amount. The software reports ppp-AG beside cap-AG on only two of the five runs, WRMnew
  (1.71% of cap-AG) and WRMold2 (0.92%), the same order; on WRMold, Delta and Omicron there
  is no ppp-AG report within the tolerance, so no ratio. Missing this trace form on three
  runs is the finding, a detection item to trace.

## Mass accuracy

Median error of the monoisotopic mass of matched rows (`def`), with the interquartile range:

| set | median | IQR |
|---|---|---|
| D2 let-7 | -0.63 ppm | 2.8 ppm |
| D3 oligo map | -0.02 ppm | 1.27 ppm (1211 rows) |
| D5 mRNA digests | -0.85 ppm | 1.32 ppm |
| D6 RNA digests | +2.4 ppm | 3.4 ppm |

D2, D3 and D5 are within 1 ppm. D6's +2.4 ppm matches the deposit's own calibration offset
(the truth notes record run biases of that size, e.g. +3.3 ppm on the Ile T1 run), which the
method does not correct (no lock mass is set).
Rows matched by average mass (large species without a monoisotopic reading) have medians of
-3 to -11 ppm.

## Peptides: all 37 runs

The 37 full-profile `_MS` runs of the Agilent Q-TOF peptide deposit are seven families of
shuffled sequences - every member of a family has the same composition and so the same
target mass - from a 16-mer at 1.76 kDa to 30-mers at 3.30 kDa, all C-terminal amides. They
were scored as the three runs of the interim report: the target must be reported, every other
species is compared with what a resin synthesis of that sequence can leave behind, and the
same candidate list shifted by a few daltons estimates the matches chance alone would give.

| peptide | residues | runs | species per run (median) | target rank 1 | target error, ppm (median) | explained | chance alone | monoisotopic mass given | wall clock per run (median) | peak memory |
|---|---|---|---|---|---|---|---|---|---|---|
| shuffled barstar | 16 | 5 | 79 | 5/5 | +2.9 | 43% | 5% | 33% | 287 s | 6.0 GB |
| shuffled hGH | 16 | 4 | 74.5 | 3/4 | +2.9 | 48% | 7% | 29% | 200 s | 6.0 GB |
| shuffled MYC 123-143 | 20 | 5 | 70 | 3/5 | +2.3 | 53% | 8% | 26% | 281 s | 7.3 GB |
| shuffled PCP-4 C-term | 20 | 6 | 43 | 6/6 | +2.7 | 50% | 5% | 27% | 182 s | 6.4 GB |
| shuffled NBDY 28-mer | 28 | 5 | 50 | 5/5 | +2.8 | 46% | 4% | 22% | 192 s | 8.0 GB |
| shuffled GHRH | 29 | 6 | 37.5 | 6/6 | +2.0 | 51% | 13% | 12% | 222 s | 8.6 GB |
| shuffled GLP-1 | 30 | 5 | 61 | 5/5 | +2.3 | 55% | 19% | 11% | 262 s | 7.3 GB |

"Explained" and "chance alone" are shares of all species reported; "monoisotopic mass given"
is the share of species for which the software reports one beside the average mass.
Run 062 (shuffled hGH) has no sequence in the peptide table and is not scored; its largest
species is an average mass of 1816.08 Da, 0.03 Da from the family's common target mass, and the
Fmoc-retained target is second (71% of the largest).

* **The target is found on all 36 scored runs** and is first in the list on 33. On two
  shuffled MYC runs it is fourth and fifth (028 and 032, at 21% and 70% of the largest
  species). On hGH 061 the largest species is the Fmoc-retained target (+2.5 ppm), the
  second (60%) an average mass 1.05 Da below the target's with no monoisotopic reading, and
  the target itself is 22nd at 1.7% by average mass; that looks like the main peak read 1 Da
  low, but it was not traced. Where the target has a monoisotopic mass (34 runs) the error is
  +1.9 to +3.6 ppm, median +2.6 ppm, positive on every run: a calibration offset of the
  deposit's instrument, not scatter. GHRH 035 and hGH 061 give only an average mass for it.
* **Half the species are explained (1098 of 2228, 49%), and the share chance alone gives grows
  with length**: 4-8% of the species of the 16- to 28-mers, 13% for GHRH and 19% for GLP-1. Most
  of the long peptides' matches are made by average mass against a dense candidate list at
  3.3 kDa (GHRH: 32 of 134 explained species by monoisotopic mass; GLP-1: 33 of 188), so on
  those two families explained minus chance is the better measure (38% and 36%).
* **Monoisotopic masses stay rare** (522 of 2228 species, 23%) and get rarer with length:
  29-33% of the species of the 16-mers, 26-27% of the 20-mers, 22% for NBDY and 11-12% for
  the 29- and 30-mers, all far below the method's own resolved-isotope limit (about 22.6 kDa).
  The interim report's item on monoisotopic masses for peptides therefore applies to every
  run, and it is the main reason the peptide lists are less specific than the oligonucleotide
  ones.
* **Cost**: the 34 runs of the peptide batch took 136-341 s each (median 226 s) at four jobs
  at a time, 2.1 h in all; the three analyst runs, which ran beside the oligonucleotide batch,
  took 356-945 s. Peak memory is 5.6-8.6 GB on every run (the three files measured for the
  interim report are 1.5-1.6 GB), so on a quiet machine the peptide cost is mainly memory.

## Analyst and software (summary of the interim report)

The interim report reads 17 runs by hand (simulated) and compares row by row. Its findings:

* **Whole runs of well-characterised samples**: the software matches or beats the analyst -
  Thermo paper species 20/20 against 19/20 (16/20 under the strict mass rule), SI species
  29/29 against 29/29 (22/29 strict), let-7 37/37 against 34/37.
* **Long runs the analyst can only sample** (D3, D5, D6): the software's coverage is far
  larger, and this report shows how far: 960-987 of 1420 rows on the three original-construct
  oligo maps and 1873-2358 of 2941 on the D5 digests, where the analyst read one to five
  windows in each of the few runs it covered.
* **Where the analyst wins**: the two 2D-LC runs (ASO 9/9 against 7/9, siRNA_AS 8/9 against
  7/9) - species at the leading edge of a heart-cut fraction that no region covered, and a
  -16 Da form inside the main peak - and the peptide by-products, which the analyst assigns
  (86% of the analyst's rows explained) and the software mostly lists without an explanation.
* **Review burden**: the software's list is several times the analyst's on every run; on the
  digest runs that is mostly genuine coverage, on the Thermo and peptide runs mostly rows no
  chemistry explains.

## Cost

All jobs ran on one Colab CPU runtime (8 vCPU, high memory), seven oligonucleotide jobs at a
time and then four peptide jobs at a time, so the wall clock of a job includes contention.

| set | jobs | wall clock, sum | median per run | longest | peak memory |
|---|---|---|---|---|---|
| Thermo | 4 | 0.07 h | 64 s | 89 s | 0.53 GB |
| Zenodo 2D-LC | 2 | 0.04 h | 70 s | 87 s | 0.46 GB |
| D2 `def` / `best` | 1 / 1 | 140 s / 141 s | - | - | 0.40 GB |
| D3 `def` / `best` | 5 / 5 | 1.71 h / 1.92 h | 1174 s / 1425 s | 1438 s / 1453 s | 2.85 / 2.86 GB |
| D5 `def` / `best` | 32 / 32 | 1.75 h / 2.42 h | 185 s / 274 s | 630 s / 586 s | 0.54 / 0.50 GB |
| D6 `def` / `best` | 13 / 13 | 0.80 h / 0.78 h | 169 s / 202 s | 607 s / 594 s | 1.73 / 3.56 GB |
| peptides | 37 | 2.66 h | 233 s | 945 s | 8.60 GB |

The longest D5 jobs (586-630 s) are the analyst's runs, which ran in a separate lane beside
the batch; the batch's own D5 jobs took at most 315 s (`def`) and 343 s (`best`).

The same holds for the peptides: the three analyst runs (356-945 s) ran beside the
oligonucleotide batch, the other 34 afterwards at four at a time (136-341 s). Peak memory, not
wall clock, separates the peptide runs from the oligonucleotide ones: 5.6-8.6 GB on every
peptide run against at most 3.6 GB on any oligonucleotide run.

## What the full run says about the software

* **Characterised samples read end to end** (Thermo, let-7): every literature species is found
  (20 + 29 of 49, 37 of 37), which is the interim report's conclusion and holds on the full
  batch.
* **Long digest maps** (D3, D5): two thirds to four fifths of the truth rows on runs with
  hundreds to thousands of species, 96% on the two smaller variant maps, at the mass accuracy
  of the instrument (median within 1 ppm). This is coverage no manual reading reaches.
* **Weak spots** are specific: stretches of a run the TIC region finder does not cover (D5),
  small and weak digest products (D6, below 2 kDa and single-spectrum identifications), trace
  and hidden forms (ppp-AG missing on three of five D3 runs; the 2D-LC cases of the interim
  report), and a long tail of unexplained reports (on D6, more than a third of them are lower
  masses co-eluting with a much stronger species).
* **`best` is not a better default**: only D5's fixed regions help on every run; the D3 and D6
  changes move runs both ways.
* **Peptides**: the target is found on all 36 runs with a sequence, first on 33, within
  +1.9 to +3.6 ppm; but only 23% of the species carry a monoisotopic mass, and on the 29- and
  30-mers a large part of the average-mass matches is what chance alone gives.

### Items for the next version

The interim report's five items stand (region finding at the leading edge of a 2D fraction;
the -16 Da form inside the main peak; `best` is not a safe default; peptide cost; monoisotopic
masses for peptides). The full batch adds:

6. **Region coverage on digest maps.** Offer fixed retention-time regions in a digest-map
   preset (D5: +485 rows over 32 runs, all runs better). Separate the coverage gain (242 rows
   with no `def` report within half a minute) from the gain near existing reports (347), which
   says the region boundaries change the fit itself.
7. **Small digest products.** D6 finds 7 of 51 rows below 2 kDa; check the 1 kDa mass floor
   and the one-charge-state handling for short pieces, and why 3'-phosphate pieces are found
   less often than cyclic-phosphate ones (25% against 43%).
8. **In-source fragments as a family.** 1193 of D6's unexplained reports are lower masses
   co-eluting with a species at least five times stronger. A family rule like the adduct fold
   (mass difference to a co-eluting parent that is a sequence-consistent fragment) could turn
   those that are real fragments into marked rows instead of unexplained ones.
9. **Trace 5' forms.** ppp-AG is reported on two of the five D3 runs (0.9% and 1.7% of
   cap-AG, the order the paper's figure shows); trace the three runs where it is missing.
10. **Peptide memory.** Every peptide run peaks at 5.6-8.6 GB; with the jobs four at a time
    the wall clock is 136-341 s a run, so the interim report's peptide cost item is mainly a
    memory item.
11. **Average mass of the main peak.** On hGH 061 the second-largest species, with no
    monoisotopic reading, sits 1.05 Da below the target and the target itself is listed at
    1.7%; trace this together with the interim report's item on monoisotopic masses for
    peptides.

