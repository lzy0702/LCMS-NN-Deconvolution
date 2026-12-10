# The v6 networks, scored (2026-12-10)

`ladder_v6_window` and `ladder_v6_comb` are the two charge networks trained with recipe v6
(`docs/training.md`): the window view and the comb view, as GW5 and GC5 of recipe v5. They were
scored with the package at commit e914257 (version string 0.1.3, the source of this branch) and
the bundled methods. Public data were processed on a rented 8-core machine, the runs of
Confidential sample 1 on the development machine only.

Names below: **U** is `linking.isobaric_decoder_evidence` (on in `rda_iprp_neg_oligo`), **A** is
`deconvolution.restrain_network_votes` (off in every bundled method). "base" is a method as
bundled.

## 1. Synthetic presets and the four public Orbitrap runs, methods as bundled

Seven synthetic presets, seeds 1000-1003 (4 runs each) and 3000-3007 (8 runs each), and the four
public Thermo runs of Zenodo 14927266 with the paper's 20 species and the 29 further elutions of
its Supporting Information as truth. Scores on the basis `windowed_merged` (reports inside the
mass window; an adduct form the software folds is no report of its own). F1 (precision /
recall):

| estimator | synthetic 3000-3007 | synthetic 1000-1003 | public runs | truth found | reports / false positives |
| --- | --- | --- | --- | --- | --- |
| comb | 0.548 (0.54 / 0.56) | 0.715 (0.73 / 0.70) | 0.835 (0.72 / 1.00) | 49 of 49 | 230 / 65 |
| GW5 | 0.543 (0.51 / 0.58) | 0.683 (0.65 / 0.72) | 0.764 (0.63 / 0.98) | 48 of 49 | 292 / 109 |
| GC5 | 0.540 (0.52 / 0.56) | 0.690 (0.66 / 0.72) | 0.778 (0.65 / 0.98) | 48 of 49 | 288 / 102 |
| v6 window | 0.554 (0.54 / 0.57) | 0.696 (0.67 / 0.72) | 0.769 (0.62 / 1.00) | 49 of 49 | 296 / 111 |
| v6 comb | 0.548 (0.53 / 0.57) | 0.692 (0.66 / 0.72) | 0.782 (0.64 / 1.00) | 49 of 49 | 285 / 102 |

Per preset, seeds 3000-3007, F1:

| estimator | protein_tof | peptide_qtof | oligo_iprp | polymer | oligo_orbitrap | oligo_rda | oligo_iprp_centroid |
| --- | --- | --- | --- | --- | --- | --- | --- |
| comb | 0.506 | 0.775 | 0.405 | 0.747 | 0.424 | 0.593 | 0.344 |
| GW5 | 0.626 | 0.741 | 0.351 | 0.723 | 0.543 | 0.523 | 0.323 |
| GC5 | 0.602 | 0.652 | 0.372 | 0.738 | 0.537 | 0.538 | 0.333 |
| v6 window | 0.656 | 0.768 | 0.358 | 0.732 | 0.571 | 0.510 | 0.348 |
| v6 comb | 0.614 | 0.775 | 0.362 | 0.714 | 0.561 | 0.517 | 0.333 |

- The v6 networks find the species the v5 networks lose on the public runs (3206.4 Da in the
  IP-HILIC run of the NC mix) with the methods as bundled, and report as many species outside
  the truth as the v5 networks do.
- On the synthetic presets each v6 network scores within 0.04 of its v5 counterpart (a preset
  has 4 or 8 runs; one species moves F1 by about 0.02), with two gains beyond that: v6 comb on
  `peptide_qtof` of seeds 3000-3007 (0.775 as the comb, GC5 0.652) and v6 window on `polymer`
  of seeds 1000-1003 (0.789, GW5 0.714, comb 0.811).

## 2. Reports not confirmed on the public runs, with and without A

Counted as in `pubsum.md` (the paper's and SI's species, eight traced species, and the reports
the raw-data check does not confirm), over the four runs:

| estimator | setting | reports | not confirmed | traced species found | look-alike reports |
| --- | --- | --- | --- | --- | --- |
| GW5 | base | 292 | 96 | 7 of 8 | 28 |
| GW5 | A | 273 | 78 | 7 of 8 | 12 |
| GC5 | base | 288 | 89 | 7 of 8 | 22 |
| GC5 | A | 275 | 82 | 7 of 8 | 13 |
| v6 window | base | 296 | 96 | 8 of 8 | 26 |
| v6 window | A | 269 | 78 | 7 of 8 | 13 |
| v6 comb | base | 285 | 87 | 8 of 8 | 18 |
| v6 comb | A | 276 | 83 | 7 of 8 | 13 |

"Look-alike" is the sum of the classes singly charged background, harmonic, isotope error and
noise or artifact of the classification of every unconfirmed report against the raw scans
(method as in `pclass.md`). The classes of the v6 networks:

| class | v6 window base | v6 window A | v6 comb base | v6 comb A |
| --- | --- | --- | --- | --- |
| singly charged background | 16 | 4 | 13 | 4 |
| harmonic | 3 | 0 | 1 | 2 |
| isotope error | 0 | 0 | 0 | 0 |
| noise or artifact | 7 | 9 | 4 | 7 |
| adduct form not identified | 6 | 6 | 6 | 6 |
| split or shoulder | 7 | 7 | 7 | 7 |
| real, not confirmable | 55 | 51 | 55 | 56 |
| other | 2 | 1 | 1 | 1 |
| all not confirmed | 96 | 78 | 87 | 83 |

The traced species that A loses with both v6 networks is 3206.4 Da in the IP-HILIC run of the
NC mix: the species the v5 networks miss with and without A.

## 3. Confidential sample 1 (11 runs, 92 reviewed rows), U on

Rows of the reviewed table found; reports outside the table (identified adduct forms /
duplicates / unexplained):

| run | rows | comb | GW5 | GW5 A | v6 window | v6 window A | GC5 | GC5 A | v6 comb | v6 comb A |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 12 | 10; 3 (1/0/2) | 11; 3 (2/0/1) | 11; 2 (2/0/0) | 11; 3 (2/0/1) | 11; 4 (2/0/2) | 11; 3 (2/0/1) | 11; 3 (2/0/1) | 11; 3 (2/0/1) | 11; 3 (2/0/1) |
| 2 | 6 | 3; 1 (0/0/1) | 3; 2 (1/0/1) | 3; 1 (1/0/0) | 3; 3 (0/0/3) | 3; 1 (1/0/0) | 3; 2 (0/0/2) | 3; 1 (1/0/0) | 3; 3 (0/0/3) | 3; 1 (0/0/1) |
| 3 | 5 | 4; 1 (1/0/0) | 4; 1 (1/0/0) | 4; 2 (2/0/0) | 4; 2 (2/0/0) | 4; 1 (1/0/0) | 4; 2 (1/0/1) | 4; 2 (1/0/1) | 4; 3 (1/0/2) | 4; 2 (2/0/0) |
| 4 | 5 | 3; 0 (0/0/0) | 3; 2 (1/0/1) | 3; 3 (2/0/1) | 3; 1 (0/0/1) | 3; 2 (1/0/1) | 3; 3 (2/0/1) | 3; 2 (1/0/1) | 3; 1 (0/0/1) | 3; 2 (1/0/1) |
| 5 | 12 | 11; 2 (1/0/1) | 11; 5 (2/0/3) | 11; 3 (2/0/1) | 11; 6 (3/0/3) | 11; 3 (2/0/1) | 11; 4 (2/0/2) | 11; 5 (2/0/3) | 10; 4 (2/0/2) | 10; 3 (2/0/1) |
| 6 | 12 | 10; 6 (2/0/4) | 9; 13 (6/0/7) | 9; 11 (4/0/7) | 10; 9 (2/0/7) | 11; 11 (4/0/7) | 10; 13 (4/0/9) | 10; 11 (3/0/8) | 10; 12 (2/0/10) | 10; 11 (2/0/9) |
| 7 | 12 | 8; 4 (2/1/1) | 8; 4 (2/1/1) | 8; 4 (2/1/1) | 8; 6 (2/1/3) | 8; 4 (1/1/2) | 8; 5 (2/1/2) | 8; 5 (2/1/2) | 8; 6 (2/1/3) | 8; 3 (1/1/1) |
| 8 | 10 | 5; 2 (1/0/1) | 5; 2 (1/0/1) | 5; 2 (1/0/1) | 5; 2 (1/0/1) | 5; 2 (1/0/1) | 5; 2 (1/0/1) | 5; 2 (1/0/1) | 5; 2 (1/0/1) | 5; 2 (1/0/1) |
| 9 | 4 | 3; 2 (2/0/0) | 3; 3 (2/0/1) | 3; 4 (2/0/2) | 3; 3 (2/0/1) | 3; 3 (2/0/1) | 3; 2 (1/0/1) | 3; 2 (1/0/1) | 3; 3 (1/0/2) | 3; 3 (2/0/1) |
| 10 | 6 | 3; 0 (0/0/0) | 3; 0 (0/0/0) | 3; 0 (0/0/0) | 3; 1 (1/0/0) | 3; 0 (0/0/0) | 3; 1 (1/0/0) | 3; 0 (0/0/0) | 3; 1 (1/0/0) | 3; 1 (1/0/0) |
| 11 | 8 | 4; 1 (0/0/1) | 5; 3 (1/0/2) | 5; 4 (2/0/2) | 5; 4 (2/0/2) | 5; 3 (1/0/2) | 5; 2 (0/0/2) | 5; 4 (1/0/3) | 5; 4 (1/0/3) | 5; 2 (1/0/1) |
| rows found of 92 | | 64 | 65 | 65 | 66 | 67 | 66 | 66 | 65 | 65 |
| reports | | 83 | 99 | 97 | 101 | 97 | 102 | 99 | 104 | 94 |
| outside the table | | 22 | 38 | 36 | 40 | 34 | 39 | 37 | 42 | 33 |
| unexplained | | 11 | 18 | 15 | 22 | 17 | 22 | 21 | 28 | 17 |
| strict F1 | | 0.715 | 0.658 | 0.665 | 0.656 | 0.687 | 0.664 | 0.669 | 0.647 | 0.677 |

- **v6 window** finds every row GW5 finds and one more in run 6 (a row of 2.0 %); with A it
  finds a second one there (1.4 %), which the comb misses too. No row is lost in any run.
- **v6 comb** loses a row of 2.5 % in run 5 that the comb, GW5, GC5 and v6 window all find, with
  and without A. With A it also loses the 2.0 % row of run 6 and gains the 1.4 % row.

## 4. Synthetic peptides on a Q-TOF (public, 36 runs)

The 37 full-profile runs of Zenodo 15198131 with the bundled `qtof_rplc_pos_peptide` method,
scored as in `docs/benchmarks.md`, "Synthetic peptides on a Q-TOF" (the target must be reported;
every other species is compared with what a synthesis of the sequence can leave). One run (062)
has no entry in the record's lab book and is not scored. The comb rows are the runs of the same
files on the development machine; five of them were repeated on the rented machine with the
same number of species in each.

| peptide | estimator | runs | target found | at rank 1 | monoisotopic error, ppm (runs) | species | with monoisotopic mass: explained | without: explained (by chance) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Shuffled GLP-1 | comb | 5 | 5 | 5 | +2.1 to +2.4 (5) | 342 | 33 of 39 | 154 of 303 (66) |
| Shuffled GLP-1 | v6 window | 5 | 5 | 5 | +2.1 to +2.4 (5) | 334 | 35 of 42 | 151 of 292 (70) |
| Shuffled GLP-1 | v6 comb | 5 | 5 | 5 | +2.1 to +2.4 (5) | 329 | 33 of 37 | 150 of 292 (70) |
| Shuffled NBDY 28mer | comb | 5 | 5 | 5 | +2.6 to +3.6 (5) | 258 | 51 of 57 | 68 of 201 (10) |
| Shuffled NBDY 28mer | v6 window | 5 | 5 | 5 | +2.6 to +3.6 (5) | 276 | 54 of 62 | 63 of 214 (13) |
| Shuffled NBDY 28mer | v6 comb | 5 | 5 | 5 | +2.6 to +3.6 (5) | 237 | 54 of 62 | 58 of 175 (10) |
| Shuffled MYC 123-143 | comb | 5 | 5 | 3 | +2.1 to +2.6 (5) | 343 | 82 of 88 | 101 of 255 (28) |
| Shuffled MYC 123-143 | v6 window | 5 | 5 | 3 | +2.1 to +2.6 (5) | 376 | 91 of 98 | 102 of 278 (33) |
| Shuffled MYC 123-143 | v6 comb | 5 | 5 | 3 | +2.1 to +2.6 (5) | 349 | 85 of 89 | 106 of 260 (35) |
| Shuffled GHRH | comb | 6 | 6 | 6 | +1.9 to +2.4 (5) | 265 | 32 of 32 | 102 of 233 (34) |
| Shuffled GHRH | v6 window | 6 | 6 | 6 | +1.9 to +2.5 (6) | 310 | 36 of 41 | 110 of 269 (37) |
| Shuffled GHRH | v6 comb | 6 | 6 | 6 | +1.9 to +2.5 (6) | 255 | 33 of 35 | 113 of 220 (37) |
| Shuffled PCP-4 C-terminus | comb | 6 | 6 | 6 | +2.2 to +3.4 (6) | 277 | 68 of 74 | 71 of 203 (14) |
| Shuffled PCP-4 C-terminus | v6 window | 6 | 6 | 6 | +2.2 to +3.4 (6) | 357 | 69 of 76 | 76 of 281 (17) |
| Shuffled PCP-4 C-terminus | v6 comb | 6 | 6 | 6 | +2.2 to +3.4 (6) | 338 | 69 of 74 | 74 of 264 (14) |
| Shuffled barstar | comb | 5 | 5 | 5 | +2.6 to +3.2 (5) | 464 | 130 of 152 | 70 of 312 (24) |
| Shuffled barstar | v6 window | 5 | 5 | 5 | +2.6 to +3.2 (5) | 525 | 126 of 153 | 77 of 372 (21) |
| Shuffled barstar | v6 comb | 5 | 5 | 5 | +2.6 to +3.1 (5) | 521 | 120 of 152 | 78 of 369 (23) |
| Shuffled hGH | comb | 4 | 4 | 3 | +2.7 to +3.3 (3) | 279 | 69 of 80 | 66 of 199 (20) |
| Shuffled hGH | v6 window | 4 | 4 | 3 | +2.7 to +3.3 (3) | 310 | 72 of 82 | 64 of 228 (20) |
| Shuffled hGH | v6 comb | 4 | 4 | 3 | +2.7 to +3.3 (3) | 311 | 73 of 85 | 68 of 226 (19) |
| all | comb | 36 | 36 | 33 | +1.9 to +3.6 (34) | 2228 | 465 of 522 | 632 of 1706 (197) |
| all | v6 window | 36 | 36 | 33 | +1.9 to +3.6 (35) | 2488 | 483 of 554 | 643 of 1934 (212) |
| all | v6 comb | 36 | 36 | 33 | +1.9 to +3.6 (35) | 2340 | 467 of 534 | 647 of 1806 (208) |

- The target is reported in all 36 runs by the three estimators, first in the same 33. In the
  other three a side product is stronger: two MYC runs (target fourth and fifth) and hGH run
  061, where the match is weak (22nd to 26th, under 2 % of the strongest species) and has only
  an average mass, 0.24 Da below the sequence's; that match is not a firm one.
- The networks give a monoisotopic mass to a few more species (554 and 534 against 522), of
  which the same share is explained (87 %, comb 89 %); chance explains under one of them.
- v6 window reports 12 % more species than the comb and v6 comb 5 % more, nearly all in the
  tier with an average mass only, where one species in three is explained and a third of those
  by chance.
- Time and memory on the rented machine were measured with three runs at a time and are not
  comparable with the figures of `docs/benchmarks.md`.

## 5. Which part of A loses 3206.4 Da

A sets three restraints on a network's votes (`process.NETWORK_VOTE_RULE`): no second-choice
vote on a bin whose first choice is z = 1; a charge state counts only if a first-choice vote
names it; a vote whose charge differs from the isotope reader's is dropped. The IP-HILIC run of
the NC mix was processed with v6 window and each subset of the three (development machine,
species of the whole run):

| restraints | species | 3206.4 Da |
| --- | --- | --- |
| none (base) | 87 | reported, charge states 2 to 5 |
| no second choice after z = 1 | 79 | lost |
| first-choice vote for a state | 79 | lost |
| isotope veto | 80 | lost |
| first-choice vote and isotope veto | 75 | lost |
| no second choice and isotope veto | 75 | lost |
| no second choice and first-choice vote | 78 | lost |
| all three (A) | 75 | lost |

Each restraint alone loses the species, so no part of A can be left out to keep it. In this run
the species stands on second-choice votes and on votes the isotope reader contradicts.

## 6. Against the acceptance of 2026-12-07

The acceptance: no true species lost (a hard gate); look-alike reports at most half of the v5
networks' (window 14, comb 11); real species that cannot be confirmed are listed apart.

| network | setting | true species | look-alike reports |
| --- | --- | --- | --- |
| v6 window | base | none lost: every row and species GW5 finds, one more row of Confidential sample 1 and 3206.4 Da | 26, over the cap of 14 |
| v6 window | A | no row of Confidential sample 1 lost (two more than GW5); 3206.4 Da is lost against v6 window base, as GW5 loses it in both settings | 13, within the cap |
| v6 comb | base | loses a row of 2.5 % of Confidential sample 1 that every other estimator finds | 18, over the cap of 11 |
| v6 comb | A | loses that row, a row of 2.0 % and 3206.4 Da | 13, over the cap |

- v6 comb fails the hard gate in both settings.
- v6 window meets the hard gate without A and then reports as many look-alikes as GW5 does
  today; with A it meets the cap and gives up 3206.4 Da, which no network setting before v6
  found and the comb finds. Measured against what GW5 reports today, v6 window with A loses
  nothing and halves the look-alikes; measured against v6 window without A, it loses one
  species.

**Decided by the user on 2026-12-10: the network is v6 window, with A off**
(`deconvolution.restrain_network_votes` stays false in every bundled method; it remains a
setting). v6 comb is not taken further.
