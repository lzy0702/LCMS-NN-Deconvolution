# Public data: analyst, software and literature compared (interim)

Chinese translation: `public_eval_interim.zh.md`.

Interim report: the samples a simulated manual interpretation (SMI) covers.
The full report, over all 145 public-run jobs, follows when the batch finishes.

## What is compared

Three readings of the same raw files:

* **Literature** — the species the paper and its supporting information name. These are the
  truth tables of `dev/next-version/public_oligonucleotide_data.md` and the harness truth CSVs
  (D2, D3, D5, D6), the Table 1 / Fig. S19-S21 list of the Thermo paper, the figure species of
  the Zenodo 2D-LC paper, and the target sequences of the peptide set.
* **SMI** — a simulated manual interpretation: the analyst reads the chromatogram, picks
  retention-time windows, sums the scans of each window, reads charge states from isotope
  spacing, converts to neutral mass and assigns each mass from the sample's known chemistry
  (sequence, end groups, reagents). The analyst is allowed the sample's chemistry and nothing
  from the literature result: no impurity table, no paper figure, no software output.
  Every window read and every row written is recorded, with the wall-clock time it took.
* **Software** — `lcmsdeconv` 0.1.3 run twice per file: `def`, the bundled method preset for
  that instrument class plus the sample's known chemistry (the same knowledge the analyst had),
  and `best`, that method with one or two per-set settings tuned. The two methods differ as
  follows:

  | set | `best` differs from `def` by |
  |---|---|
  | D2 let-7 | `deconvolution.mass_range` 1500-10000 -> 1500-7300 |
  | D3 oligo map | `deconvolution.adducts.exclude` [] -> ['DIPEA']; `integration.tic.baseline_penetration` -> redraw |
  | D5 PXD033334 | `regions.source` tic -> fixed |
  | D6 PXD070755 | `integration.tic.baseline_penetration` -> redraw |

## How the three are scored against each other

* Recall is counted over **truth compositions**, not truth rows: truth rows that share a
  monoisotopic mass (isomeric loci of the same digest product) count once, for the analyst and
  for the software alike (`public_eval/tools/win_recall.py` applies the software's own
  `matches.csv`/`missed_truth.csv` through the same grouping the SMI matcher uses).
* Where the analyst read only part of a run, the comparison is made **in window**: only truth
  rows that elute inside the windows read are counted, for both columns. The whole-run number
  is given beside it so the cost of reading only part of a run is visible.
* A truth row the analyst recorded only as an adduct, end-group or dimer form (+Na, +K, 5'-p,
  -H2O, 2M) counts as reached, and the count of such rows is given; the software's scorer
  already folds its own adduct forms the same way.
* Masses: monoisotopic at 10 ppm with an RT margin of 0.4-0.5 min for the harness truth sets;
  average mass at 1.0 Da for the two literature-figure sets, whose published values are average
  masses. Rows the analyst recorded with a monoisotopic mass only (a lone charge state, no
  isotope fit) get an average mass estimated from the mono/avg ratio of the same file's other
  rows; the stricter count, without that estimate, is given too.
  The software's own scorer keeps the harness settings of each set (5-10 ppm, RT margin
  0.3-1.0 min, isotope-offset matches allowed).
  *Correction (added with the full report):* the software counts in the results table below
  therefore include isotope-offset matches, 0-3 rows per run, which the analyst's counts do
  not; see "Correction to the interim report" in `public_eval_full.md`.
* The analyst's tables, the timing log and the scoring scripts used here are in
  `public_eval/` beside this report. The harness truth tables themselves are built from the
  public deposits listed in `dev/next-version/public_oligonucleotide_data.md` and are not
  in the repository.

## Results

Recall is "truth compositions reached". `def` and `best` are the two software methods;
`win` counts only the retention-time windows the analyst read, `all` the whole run.

| set | run | analyst rows | analyst, win | analyst, all | def, win | def, all | best, win | best, all |
|---|---|---|---|---|---|---|---|---|
| Thermo | IPRPLC_NC | 34 | - | paper 4/4, SI 14/14 | - | paper 4/4, SI 14/14 | - | - |
| Thermo | IPRPLC_GalNAc | 21 | - | paper 5/5 | - | paper 5/5 | - | - |
| Thermo | IPHILIC_NC | 29 | - | paper 4/5, SI 15/15 | - | paper 5/5, SI 15/15 | - | - |
| Thermo | IPHILIC_GalNAc | 10 | - | paper 6/6 | - | paper 6/6 | - | - |
| Zenodo 2D-LC | ASO | 20 | - | **9/9** | - | 7/9 | - | - |
| Zenodo 2D-LC | siRNA_AS | 24 | - | **8/9** | - | 7/9 | - | - |
| D2 | Synthetic_let7 | 78 | - | 34/37 | - | **37/37** | - | **37/37** |
| D3 oligo map | 20220525_WRMnew_B | 35 | 9/37 | - | **24/37** | 238/366 | 18/37 | **255/366** |
| D5 | ClucU1-RNase4-1 | 14 | 11/36 | 11/119 | 28/36 | 96/119 | **30/36** | **105/119** |
| D5 | Epo-EpomoU-RNaseT1-1 | 15 | 7/12 | 7/48 | 6/12 | 28/48 | **12/12** | **42/48** |
| D5 | PfizerVaccinem1Y-RNase4 | 17 | 5/53 | 5/152 | 25/53 | 83/152 | **29/53** | **100/152** |
| D6 | digestedIle_T1_10_AA_1 | 7 | 2/6 | 2/9 | 3/6 | **5/9** | 3/6 | **5/9** |
| D6 | NIST_T1_250ng_1 | 2 | 0/7 | 0/92 | 0/7 | **20/92** | 0/7 | **20/92** |
| D6 | Ile_HDV_UTP_R4_2 | 9 | 2/6 | 3/11 | 4/6 | 7/11 | **5/6** | **8/11** |
| peptide | Barstar 053 | 35 | - | target, +1.7 ppm | - | target, +3.0 ppm | - | - |
| peptide | GLP-1 017 | 22 | - | target, -0.05 ppm | - | target, +2.3 ppm | - | - |
| peptide | MYC 027 | 23 | - | target, +3.2 ppm | - | target, +2.6 ppm | - | - |

The analyst's Thermo numbers are the looser count (average mass
within 1.0 Da, with an estimated average for rows read from a lone charge state). The strict
count, average mass only and within 0.6 Da, is IPRPLC_NC paper 3/4 + SI 10/14,
IPHILIC_NC 4/5 + 12/15, IPHILIC_GalNAc 4/6, IPRPLC_GalNAc 5/5 - i.e. four of the analyst's
"finds" rest on the estimate or on a mass read 0.6-1.0 Da off.

### What each reading has that the other lacks

* **The analyst beats the software on the two 2D-LC runs** (ASO 9/9 against 7/9,
  siRNA_AS 8/9 against 7/9). Three species the analyst reached are missing from the software's
  list, and they split into two distinct failures:
  - *A form hidden inside a peak the software did report.* ASO's PO form (-16 Da, 14.2 min)
    sits where the software reported other species (6794.02, 6447.96 and 6751.27 at 14.19)
    but not that mass. The analyst, summing the window's scans and reading the isotope
    pattern, split the shoulder from the main form; the fit did not.
  - *Nothing reported there at all.* ASO's -GalNAc species at 30.2 min and siRNA's
    unassigned 7852 Da at 34.7 min are both at the start of the 2D fraction, and the software
    reported no species within the match window of either - a region-finding loss at the
    leading edge of a heart cut, not a deconvolution loss.

  One species is missed by both: the siRNA product's second 1D peak at 19.4 min (the analyst
  reported the product once, at 18.8; the software has 7643.61 at 19.37 and no 7662.9).
* **The software beats the analyst wherever a window is crowded.** In the five one-minute
  windows of the D3 oligo map the analyst reached 9 of 37 compositions and the software 24;
  over the whole 240-minute run the software reached 238-255 of 366. A dense RNase digest
  window holds 20-40 co-eluting products; by hand, only the strongest handful can be read.
* **A long window the analyst skipped is simply lost.** On the BNT162b2 and NIST runs the
  analyst read one or four windows and left the rest; the truth tables hold 152 and 92
  compositions. No amount of care inside a window compensates.
* **A shared blind spot.** In the NIST window at 21.3 min neither reading reached any of the
  7 truth compositions. The window is a dense mixture at low level; both the analyst's summed
  spectrum and the software's fit come back with masses that match nothing in the table.
* **The `best` method is not uniformly better.** It gains on D5 (Epo 6/12 -> 12/12 in window,
  28/48 -> 42/48 whole run; Cluc 96 -> 105) and on D6 HDV (7/11 -> 8/11), and it gains on the
  D3 run as a whole (238 -> 255 compositions), but inside the five D3 windows it *loses* six
  species the default found - five late-eluting 19-23-mers at 216-222 min and one BPF
  19-mer - with "no report within the tolerance" as the reason. Excluding the DIPEA adduct
  and redrawing the TIC baseline helps the run average and hurts the crowded late windows.

### Review burden

The software reports many more rows than the analyst writes down, and most of the extra rows
are not explained by the sample's known chemistry:

| run | analyst rows (unassigned) | software species | of which not classified by mass |
|---|---|---|---|
| IPRPLC_NC | 34 (8) | 93 | 75 |
| IPHILIC_NC | 29 (3) | 66 | 41 |
| IPRPLC_GalNAc | 21 (4) | 64 (+2 adduct forms) | 57 |
| IPHILIC_GalNAc | 10 (2) | 13 | 7 |

Over all 15 SMI files the analyst wrote 395 rows, of which 87 are unassigned and 31 uncertain,
so 277 carry an assignment. The software's output on the same files is several times larger
and needs the same kind of judgement applied to it - which is what the web front end's
judgement column and the charge-state marks are for.

### The extended truth (tier C) and the overlap of the two readings

The harness truth tables carry a third tier beside the scored A (MS2-confirmed) and B
(named by the paper or its SI): tier C, which is either a sub-threshold identification
("audit only: never reaches the hyperscore 150 cutoff") or a computed expectation from
`enum_products.py` ("computed expectation, not observed"). Tier C is not evidence that a
species is in the file, but it is the list of what a chemist would call plausible, so it
is the right backdrop for asking *where the two readings differ*.

| run (scope) | truth A+B+C | analyst | software def | both | analyst only | software only |
|---|---|---|---|---|---|---|
| Synthetic_let7 (whole run) | 166 | 73 | 94 (best 97) | 58 | 15 | 36 |
| D3 WRMnew (5 windows) | 42 | 9 | 25 (best 18) | 9 | 0 | 16 |
| digestedIle_T1_10_AA_1 (1 window) | 6 | 2 | 3 | 2 | 0 | 1 |
| NIST_T1_250ng_1 (1 window) | 14 | 0 | 1 | 0 | 0 | 1 |
| Ile_HDV_UTP_R4_2 (1 window) | 6 | 2 | 4 (best 5) | 2 | 0 | 2 |

On the D3 and D6 runs of this table the analyst's reading is a subset of the software's
(the D5 runs are compared below, against the software's list). Only on let-7 does the
analyst hold compositions the software does not - 15 of them - and they are a coherent
group: members of the 3'- and 5'-truncation ladders, one depurination (abasic) form and the
n+1 (+G) form. Those are exactly the rows tier C marks as
"computed expectation, not observed", so the analyst's reading of them rests on their own
isotope-pattern evidence rather than on the literature; they are candidates for a look at
the raw data, not confirmed misses. (All 15: 13 members of the 3'-OH / 3'-p / 3'-cP and
5'-p truncation ladders, one depurination and one n+1 (+G).)

The 36 compositions on the software's side of the same comparison are a different mixture,
and 9 of them carry real evidence the paper discarded: they are tier C because the dataset's
own NASE search identified them *below* its hyperscore 150 cutoff, not because nobody has
seen them. Three more are the tier B species the analyst missed (above), and the other 24
are enumerated expectations - 16 members of the 5' truncation ladder, 2 phosphorylated,
3 cyanoethyl, 2 deaminated and one insertion form. On this run,
therefore, the software recovers nine species the published search saw and dropped, and the
analyst recovers fifteen that only an enumeration predicts.

Measured against the software's species list directly, without any truth table
(`public_eval/tools/smi_vs_software.py`), the analyst's rows split as follows. Two
conventions make the count fair: an analyst row that is the +Na/+K form of a species the
software reports counts as agreement, since the software folds its adduct forms into the
base species; and where the analyst wrote only a monoisotopic mass while the software
reports an average mass (above a few kDa the methods report average mass, decision D4),
the analyst's mass is converted with the file's own average/mono ratio (RNA 4.6e-4) and
compared within 1.5 Da. Without the second convention the D5 and let-7 agreement looks
far lower than it is (BNT162b2 1/17 instead of 10/17).

| run | analyst rows the software also reports, def | best |
|---|---|---|
| IPRPLC_NC | 29/34 | - |
| IPRPLC_GalNAc | 18/21 | - |
| IPHILIC_NC | 23/29 | - |
| IPHILIC_GalNAc | 8/10 | - |
| ASO | 16/20 | - |
| siRNA_AS | 21/24 | - |
| Synthetic_let7 | 69/78 | 70/78 |
| D3 WRMnew | 30/35 | 29/35 |
| D5 ClucU1-RNase4-1 | 11/14 | 13/14 |
| D5 Epo-EpomoU-RNaseT1-1 | 8/15 | **15/15** |
| D5 PfizerVaccinem1Y-RNase4 | 10/17 | 9/17 |
| peptide Barstar | 17/35 | - |
| peptide GLP-1 | 9/22 | - |
| peptide MYC | 11/23 | - |

What the analyst holds that the default method does not report falls into four groups:

* **Large digest products in a late window.** All seven Epo rows the default misses sit in
  the 15.3 min window and weigh 7.1-8.0 kDa (A9C6G1U6 3'p, A10C6G1U6 3'p, A9C6G1U7 3'p,
  A7C3G2U12 3'p with one missed cleavage, three unassigned). The `best` method reports all
  of them, and its only change for this set is `regions.source` tic -> fixed: the default's
  TIC regions do not reach this window's large products. The BNT162b2 rows the software
  misses are the same kind - 8.3-18 kDa products at 14.4-19.0 min, most of them unassigned
  by the analyst too - and there neither method reports them.
* **Base-loss and abasic forms** of the let-7 product (-uracil, -guanine, -uracil +H2O),
  two 3'-p truncations and two dimers of short pieces. These are in-source or solution
  forms that the analyst lists as separate rows; the software has no rule for them.
* **A recurring metal adduct** the analyst noted on nearly every let-7 species (Co -2H,
  +56.92 Da, 5-15%). The let-7 method does not list cobalt among its adducts.
* **Peptide synthesis by-products** - the largest gap. The analyst wrote 35, 22 and 23 rows for
  Barstar, GLP-1 and MYC and the software reports only 17, 9 and 11 of them; the missed rows are the
  target's -H2O and +2O forms, single and double deletions (des-D5, des-R4, des-Ala,
  des-Tyr29, des-Phe/Glu, des-Cys10 ...), protecting groups left on (tBu, Fmoc, Boc), a C-terminal
  piece and a dimer. The -H2O / -NH3 losses are taken up in the peptide section below.

In the other direction the software's list is several times longer than the analyst's on
every run; on the digest runs that is mostly genuine coverage (see the truth recall above),
on the Thermo and peptide runs it is mostly rows no chemistry explains.

## Peptides

Three crude synthetic peptides from the public Agilent Q-TOF deposit (full-profile `_MS` runs):
a shuffled barstar 16-mer (053), a shuffled GLP-1 30-mer (017) and a shuffled MYC 20-mer (027),
all C-terminal amides. The deposit gives each run's sequence and nothing else, so there is no
impurity table to score against. Instead every reported mass is compared with what a resin
synthesis of that sequence can leave behind - deletions, truncations (C-terminal pieces),
double incorporations, retained protecting groups and the usual modifications - and the same
candidate list, shifted by a few daltons, estimates how many matches chance alone would give.
The analyst's masses and the software's species go through the same classifier.

| | Barstar 053 | GLP-1 017 | MYC 027 |
|---|---|---|---|
| target, analyst | found, +1.7 ppm | found, -0.05 ppm | found, +3.2 ppm |
| target, software | found, rank 1, +3.0 ppm, z 1-4 | found, rank 1, +2.3 ppm, z 2-9 | found, rank 1, +2.6 ppm, z 1-8 |
| analyst rows (windows read) | 34 (7) | 22 (3) | 23 (3) |
| analyst rows explained by the synthesis | **30/34** | **18/22** | **20/23** |
| software species | 59 | 61 | 37 |
| software species explained | 25/59 | 36/61 | 19/37 |
| ... of which with a monoisotopic mass | 14 (of 15 with one) | 2 (of 2) | 9 (of 9) |
| software matches chance alone gives | 2.2 | 11.6 | 2.0 |
| analyst rows the software also reports | 17/35 | 9/22 | 11/23 |

(The agreement row counts every analyst row, including the one Barstar row without a mass;
the classifier rows count only rows with one.)

* **Both readings find every target**, the software ranking it first each time. The software's
  mass errors (+2.3 to +3.0 ppm) are within the instrument's usual accuracy and a little larger
  than the analyst's on two of the three.
* **The analyst's rows are mostly explicable; the software's half of them are not.** 86% of
  the analyst's masses (68/79) are a known synthesis by-product of the sequence, against 42%,
  59% and 51% of the software's species. Nothing the analyst wrote down matches the shifted
  (decoy) list.
* **The software gives a monoisotopic mass for very few peptide species** - 15 of 59, 2 of 61
  and 9 of 37 - although the method is set to report one beside the average mass wherever the
  isotopes are resolved, and on this instrument model that holds up to about 22.6 kDa
  (1.00336 x 45 000 / 2.0), far above every species here. Where it does give one, the species
  is nearly always explained (25 of 26). The rest are matched by average mass within 0.3 Da
  against a list of 3 000-7 500 candidates, and that is where chance enters: for GLP-1 a
  shifted list matches 11.6 of the 34 average-only matches, so about a third of them carry no
  information. Why the monoisotopic reading is withheld on 75-97% of these species has not
  been traced yet. The analyst read every mass from resolved isotope peaks, which is what makes
  their rows so much more specific.
* **What only the analyst has** are the by-products the software's peptide method does not
  list as species of their own: target -H2O (aspartimide), +2O, deletions next to the main
  peak, tBu-, Fmoc- or Boc-retained forms, acetyl-capped C-terminal pieces, b-ion-like in-source
  pieces, the target's dimer, and a few non-peptide masses (612.48, 1011.05). 24 of these 43
  rows sit in the analyst's window around the target itself, i.e. under or beside the main
  peak. The in-source losses among them (-H2O, -NH3, b-ion-like pieces) are what the planned
  peptide item on in-source losses is about: reporting them as forms of the species they come
  from rather than dropping or listing them apart.
* **What only the software has** is breadth, of uneven value. Across the three runs 126 software
  species have no counterpart among the analyst's rows (43, 55 and 28); 80 of them elute outside
  every window the analyst read. 71 of the 126 are not explained by the synthesis, and of the 55
  that are, 26 are triple or quadruple deletions matched by average mass alone - the kind of
  match a shifted candidate list also makes most easily. The coverage of minor species away from
  the main peak is real, but each such row needs checking before it is believed.
* **Cost.** 945 s and 5.9 GB peak memory (Barstar), 663 s and 6.9 GB (GLP-1), 356 s and 6.6 GB
  (MYC). These are 1.5-1.6 GB full-profile files (708 scans of about 450 000 points each). The
  analyst's reading of all three took 14 min 52 s.

### Time

| reading | run(s) | wall clock | what it covers |
|---|---|---|---|
| analyst | IPRPLC_NC | 5 min 32 s | whole run |
| analyst | IPRPLC_GalNAc | 1 min 50 s | whole run |
| analyst | IPHILIC_NC | 2 min 26 s | whole run |
| analyst | IPHILIC_GalNAc | 1 min 25 s | whole run |
| analyst | ASO | 2 min 46 s | both dimensions |
| analyst | siRNA_AS | 3 min 49 s | both dimensions |
| analyst | Synthetic_let7 | 7 min 20 s | whole run |
| analyst | D3 WRMnew | 5 min 01 s | 5 one-minute windows of 240 min |
| analyst | 3 D5 runs | 5 min 07 s | 2-4 windows each |
| analyst | 3 D6 runs | 2 min 25 s | 1 window each |
| analyst | 3 peptide runs | 14 min 52 s | 13 windows over 3 runs |
| software | Thermo, per run | 29-89 s | whole run |
| software | Zenodo, per run | 53-87 s | whole run, both dimensions |
| software | let-7 | 140 s (def), 141 s (best) | whole run |
| software | D3 WRMnew | 1170 s (def), 1425 s (best) | whole 240-min run |
| software | D5, per run | 241-586 s | whole run |
| software | D6, per run | 106-241 s | whole run |
| software | peptide, per run | 356-945 s, 5.9-6.9 GB peak memory | whole run |

Two cautions on these numbers. First, the analyst column is a *simulated* interpretation: the
reading is done with scripted scan summing and an isotope-spacing reader, so its wall clock is
the agent's, not a bench analyst's. A person doing the same work - picking windows in the
chromatogram software, summing scans, reading spacings, computing neutral masses and
matching them against a digest table - takes far longer than these minutes; treat the column
as a lower bound on manual effort and an upper bound on manual coverage. Second, the two
columns do not cover the same thing: the analyst's minutes buy a few windows, the software's
minutes buy the whole run. On the D3 oligo map that is 5 minutes for 9 compositions against
19.5 minutes for 238.

The peptide runs are the one place where the software's cost is itself a finding: 356-945 s
and 5.9-6.9 GB peak memory per run, against 29-89 s for the Thermo oligo runs. The `_MS`
files are large - 708 full-profile scans of about 450 000 points each, 1.5-1.6 GB a file - so
part of the cost is input size; where the rest goes has not been profiled yet.

## What this says about the software

* On a well-characterised sample read end to end, the software matches or beats a careful
  manual reading: Thermo paper species 20/20 against the analyst's 19/20 (and 16/20 under the
  strict mass rule), SI-listed 29/29 against 29/29 (22/29 strict), let-7 37/37 against 34/37.
* Where the analyst can only sample a long run, the software's advantage is large and grows
  with run length and window crowding (D3, D5, D6).
* Where the analyst wins, the cause is specific and fixable, not general: a form inside a peak
  the fitter did not split, and a species at the leading edge of a 2D heart cut that the
  region finder never offered.
* Reading a lone charge state by hand costs about 1 Da at 6-7 kDa; four of the analyst's
  Thermo finds depend on that slack. The software's average-mass output is better than a hand
  read in exactly that case, which supports the dual average/monoisotopic output (decision D4).

### Items this comparison adds to the next version

1. **Region finding at the leading edge of a 2D fraction.** ASO 30.2 min and siRNA_AS 34.7 min
   are missed with no report nearby. Check whether the heart-cut boundary suppresses the
   region, and whether `regions.window_trace`/`regions.source` should treat a fraction start
   like a run start.
2. **A -16 Da form inside the main peak** (ASO PO at 14.2 min). The 0.1.3 split of isobaric
   species by RT profile does not cover a neighbour 16 Da below the main form inside the same
   peak; a shoulder test on the mass trace is needed.
3. **`best` is not a safe default.** On the D3 windows it loses six species the default finds.
   Any setting promoted from `best` to the default needs a per-window check, not just a
   whole-run average.
4. **Peptide cost** (356-945 s and 5.9-6.9 GB peak memory per 13-minute full-profile run of
   1.5-1.6 GB) belongs in the speed work, not only the oligonucleotide path.
5. **Monoisotopic masses for peptides.** The peptide method gives a monoisotopic mass for only
   26 of 157 species on these three runs although every one is far below the method's own
   resolved-isotope limit; the rest are matched by average mass, where chance matches are
   common. Find which test withholds the reading and whether it is right to.

## Status of the batch behind this report

This interim report covers the 25 jobs over the 17 runs the analyst read. The public batch
is 145 jobs over 94 runs: D2 (1 run), D3 (5), D5 (32) and D6 (13) under both methods, the
four Thermo and two Zenodo runs under the default method, and 37 peptide runs under the
peptide method. When this was written all 108 oligonucleotide jobs had finished without a
failure and the peptide jobs were still running. The full report will add:

* every run of the batch, scored against its truth where the set has one;
* the `def`/`best` comparison over all runs, so the D3 window finding above can be checked
  for a pattern;
* quantitation (percent of the main component) against the papers' own tables where they
  give one;
* the per-run cost table, which decides whether the peptide path needs work before release.
