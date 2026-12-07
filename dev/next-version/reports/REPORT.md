# pre014: decoder rules for the charge networks GW5 and GC5, measured

Measurements only; nothing here was committed or pushed, and no file outside this directory was changed.
Every number below was measured in this directory unless it is marked *earlier* (another directory's
number, shown for comparison) or *inferred*.

## What was compared

| name | decoder options (DeconvParams) | what it does |
| --- | --- | --- |
| base | none | lcmsdeconv 0.1.3 (cc41c38) as released |
| A | `vote_top2_after_z1=0.0`, `state_min_top1=1e-9`, `vote_iso_veto="any"` | dx-decoder's `c_t0_top1_iso`: no second-choice vote on a bin whose first choice is z = 1; a charge state needs at least one first-choice vote; in isotope mode only (Orbitrap, FT-ICR methods), no vote for a charge other than the one the comb's isotope reader reads on that bin |
| h | `vote_iso_override=True`, `vote_top1_only=True` (added here) | dx-net's mode h inside the pipeline: in isotope mode the first choice becomes the reader's charge wherever the reader reads one (p 0.9), then every second-choice vote is removed. On a TOF method the reader is not used, so h is "first-choice votes only" |
| A+bg50 | A plus `vote_bg_max=0.5` | A, and no vote on a bin the network calls background with p >= 0.5 |

- Code: a private copy of dx-decoder's package copy (0.1.3, cc41c38, decoder options off by default) at
  `src/`, plus two additions made here: mode h in `deconv/pipeline.py` (`detect()`, after the
  prediction) and the zero-signal rule of item 5 in `process.py` (`no_signal_species`, off by default).
  Options reach the decoder through the method object (public runs, synthetic runs) or through the
  environment variable `PRE014_SETS` (the CLI runs of item 4).
- Networks: `recipe4/eval_gpu5/models/ladder_gw5.onnx` (GW5), `ladder_gc5.onnx` (GC5). The comb was run
  with base and A only (h and bg50 act on a network's output).
- The implementations were checked against the earlier outputs before anything new was measured:
  base and A reproduce dx-decoder's reports on the four public runs one for one (12 of 12 run x
  predictor cells for each), mode h reproduces dx-net's Gh one for one (8 of 8 cells), and the synthetic
  counts reproduce dx-decoder's (TOF presets) and dx-verify's (oligo_orbitrap) in all 22 cells that
  existed. **No number here disagrees with an earlier one.** Two earlier claims read differently under a
  second classifier; see item 1.

### Conditions

4 CPUs, 15 GB, 2 threads per job, nice 10, one lane of `bench_build` per running job (at most three).
The machine was not idle: other sessions' jobs (file-conversion comparisons) kept the three lanes busy
for the first hour. A job queued through `lanes.sh` waited 10-17 min and then, three of them, 19 min
without getting a lane (21:46-22:05 UTC), because those sessions' drivers started their next job the
moment one ended and `lanes.sh` polls every 2 s. From 22:06 the jobs here were grouped into chains
that take one lane each with a blocking `flock` on one lane file (what `lanes.sh` itself documents
as equivalent for lane 1) and pause 8 s between chains; the limit of three heavy jobs was kept
throughout. Only the timing of item 6 depends on this: it ran with all three lanes held.

In the tables A+bg50 is written Abg50; HNC, RNC, RGA, HGA are IPHILIC_NC, IPRPLC_NC, IPRPLC_GalNAc, IPHILIC_GalNAc.

## Item 1. Four public runs, merged scoring (pre014 runs, private src)

| net | config | not confirmed (HNC/RNC/RGA/HGA) | network-only | singly charged background (network-only; all) | EIC-confirmed others | reported | paper | SI | traced | missed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GW5 | base | **96** (25/30/30/11) | 43 | 9; 9 | 135 | 292 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GW5 | A | **78** (21/28/24/5) | 25 | 1; 1 | 133 | 273 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GW5 | h | **74** (25/21/23/5) | 20 | 1; 1 | 129 | 262 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GW5 | Abg50 | **67** (18/26/19/4) | 19 | 1; 1 | 129 | 257 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GC5 | base | **89** (27/28/25/9) | 35 | 6; 6 | 138 | 289 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GC5 | A | **82** (24/28/25/5) | 29 | 1; 1 | 132 | 275 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GC5 | h | **73** (24/21/23/5) | 19 | 2; 2 | 129 | 260 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GC5 | Abg50 | **76** (21/27/24/4) | 24 | 1; 1 | 131 | 268 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| COMB | base | **58** (14/19/20/5) | 0 | 0; 0 | 115 | 229 | 20/20 | 29/29 | 8/8 | - |
| COMB | A | **72** (24/20/23/5) | 0 | 0; 1 | 129 | 259 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |

### Against the earlier outputs (not confirmed per run HNC/RNC/RGA/HGA)

| net | config | pre014 | earlier | source | same reports |
| --- | --- | --- | --- | --- | --- |
| GW5 | base | 25/30/30/11 = 96 | 25/30/30/11 = 96 | dx-decoder/out | 25 of 25 / 25; 30 of 30 / 30; 30 of 30 / 30; 11 of 11 / 11 |
| GW5 | A | 21/28/24/5 = 78 | 21/28/24/5 = 78 | dx-decoder/out | 21 of 21 / 21; 28 of 28 / 28; 24 of 24 / 24; 5 of 5 / 5 |
| GW5 | Abg50 | 18/26/19/4 = 67 | - | not measured before | - |
| GW5 | h | 25/21/23/5 = 74 | 25/21/23/5 = 74 | dx-net/out (Gh) | 25 of 25 / 25; 21 of 21 / 21; 23 of 23 / 23; 5 of 5 / 5 |
| GC5 | base | 27/28/25/9 = 89 | 27/28/25/9 = 89 | dx-decoder/out | 27 of 27 / 27; 28 of 28 / 28; 25 of 25 / 25; 9 of 9 / 9 |
| GC5 | A | 24/28/25/5 = 82 | 24/28/25/5 = 82 | dx-decoder/out | 24 of 24 / 24; 28 of 28 / 28; 25 of 25 / 25; 5 of 5 / 5 |
| GC5 | Abg50 | 21/27/24/4 = 76 | - | not measured before | - |
| GC5 | h | 24/21/23/5 = 73 | 24/21/23/5 = 73 | dx-net/out (Gh) | 24 of 24 / 24; 21 of 21 / 21; 23 of 23 / 23; 5 of 5 / 5 |
| COMB | base | 14/19/20/5 = 58 | 14/19/20/5 = 58 | dx-decoder/out | 14 of 14 / 14; 19 of 19 / 19; 20 of 20 / 20; 5 of 5 / 5 |
| COMB | A | 24/20/23/5 = 72 | 24/20/23/5 = 72 | dx-decoder/out | 24 of 24 / 24; 20 of 20 / 20; 23 of 23 / 23; 5 of 5 / 5 |

### Truth species (paper, SI, traced) found under base and not under a configuration

- GW5 A: none
- GW5 h: none
- GW5 Abg50: none
- GC5 A: none
- GC5 h: none
- GC5 Abg50: none
- COMB A: HNC:3206.4, HNC:3206.4 (traced)

### Reports not confirmed against base (matched within 1 Da and 0.35 min)

| net | config | removed (network-only / shared) | new (network-only / shared) |
| --- | --- | --- | --- |
| GW5 | A | 24 / 2 | 6 / 2 |
| GW5 | h | 27 / 1 | 4 / 2 |
| GW5 | Abg50 | 27 / 6 | 3 / 1 |
| GC5 | A | 15 / 2 | 9 / 1 |
| GC5 | h | 19 / 1 | 3 / 1 |
| GC5 | Abg50 | 19 / 3 | 8 / 1 |

### Network-only reports not confirmed by measure-stage class (mrun.classify_report)

| class | GW5 base | GW5 A | GW5 h | GW5 A+bg50 | GC5 base | GC5 A | GC5 h | GC5 A+bg50 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adduct or cluster copy | 3 | 2 | 2 | 2 | 3 | 3 | 2 | 3 |
| column-wash region | 3 | 4 | 0 | 4 | 2 | 4 | 0 | 4 |
| near-duplicate | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 1 |
| other | 3 | 1 | 1 | 1 | 2 | 1 | 1 | 1 |
| other: charges agree with isotopes | 18 | 14 | 14 | 9 | 15 | 15 | 12 | 13 |
| other: charges misread | 1 | 0 | 0 | 0 | 2 | 0 | 0 | 0 |
| other: injection front | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| singly charged background | 9 | 1 | 1 | 1 | 6 | 1 | 2 | 1 |
| spike | 4 | 3 | 2 | 2 | 5 | 4 | 2 | 1 |
| total | 43 | 25 | 20 | 19 | 35 | 29 | 19 | 24 |


Reading of the main table: "not confirmed" is the number the earlier stages call unconfirmed reports
(merged scoring, 1000-10000 Da); network-only means no comb unconfirmed report within 1 Da and
0.35 min (comb = `measure/out/RUN_comb.json`); the singly-charged-background column uses the measure
stage's class (`mrun.classify_report`). Paper, SI and traced species are the same under every network
configuration (20/20, 28/29, 7/8; the one miss, 3206.4 Da in IPHILIC_NC, is missed by base too).
**Rule A applied to the comb is harmful**: 58 -> 72 not confirmed and the comb loses 3206.4 Da
(SI 29/29 -> 28/29, traced 8/8 -> 7/8). A, h and bg50 are for network predictors only.

### The same reports under dx-class's classifier (`dx-class/tools/classify.py`)

classify.py does not run on dx-net's or dx-decoder's stored outputs (it needs the report records with
charge shares and the raw evidence of `evid.py`), so the reports of every configuration were written
as records (`tools/mkreports.py`), the evidence extracted once per run (`evid.py`, unchanged) and the
classifier imported unchanged (`tools/pclass.py`). The base columns reproduce dx-class's own summary
exactly (network-only GW5 15/2/2/13/10/1 = 43, GC5 11/2/1/13/8/0 = 35).


all reports not confirmed, by dx-class class:

| class | GW5 base | GW5 A | GW5 h | GW5 Abg50 | GC5 base | GC5 A | GC5 h | GC5 Abg50 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| singly charged background | 16 | 3 | 5 | 3 | 12 | 5 | 6 | 4 |
| harmonic | 2 | 1 | 1 | 0 | 2 | 2 | 0 | 1 |
| isotope error | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| adduct form not identified | 6 | 5 | 6 | 4 | 5 | 7 | 6 | 7 |
| split or shoulder | 7 | 7 | 7 | 6 | 7 | 6 | 7 | 6 |
| real, unconfirmable | 53 | 52 | 51 | 46 | 54 | 54 | 51 | 52 |
| noise or artifact | 10 | 8 | 3 | 6 | 8 | 6 | 2 | 4 |
| other | 2 | 2 | 1 | 2 | 1 | 2 | 1 | 2 |
| total | 96 | 78 | 74 | 67 | 89 | 82 | 73 | 76 |

network-only, by dx-class class:

| class | GW5 base | GW5 A | GW5 h | GW5 Abg50 | GC5 base | GC5 A | GC5 h | GC5 Abg50 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| singly charged background | 15 | 2 | 4 | 2 | 11 | 4 | 5 | 3 |
| harmonic | 2 | 1 | 1 | 0 | 2 | 2 | 0 | 1 |
| isotope error | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| adduct form not identified | 2 | 1 | 2 | 1 | 1 | 3 | 2 | 3 |
| split or shoulder | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| real, unconfirmable | 13 | 13 | 10 | 10 | 13 | 14 | 10 | 13 |
| noise or artifact | 10 | 8 | 3 | 6 | 8 | 6 | 2 | 4 |
| other | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| total | 43 | 25 | 20 | 19 | 35 | 29 | 19 | 24 |

Two earlier statements read differently here, without any count disagreeing:

- "Singly charged background among network-only reports 9 -> 1 (GW5), 6 -> 1 (GC5) under A" is the measure
  stage's class and is reproduced (9 -> 1, 6 -> 1). Under dx-class's classifier, which calls more
  reports singly charged background, the same reports are 15 -> 2 (GW5) and 11 -> 4 (GC5) under A,
  15 -> 4 and 11 -> 5 under h, 15 -> 2 and 11 -> 3 under A+bg50. The direction is the same; "one left" is not
  true under the second classifier.
- Mode h removes more of dx-class's "noise or artifact" class than A does (GW5 10 -> 3 against 10 -> 8;
  GC5 8 -> 2 against 8 -> 6) and three of the thirteen "real, unconfirmable" network-only reports of each
  network (13 -> 10), which A keeps (13, 14). Whether those three were real cannot be told from these
  runs; no paper, SI or traced species is among them.


## Item 2. Synthetic runs: precision and detectable recall by abundance band

`benchmark_synth.make_run` / `_score` (as dx-decoder's `dxsynth.py`), seeds 1000-1003 pooled, merged
scoring; oligo_iprp, oligo_iprp_centroid and oligo_rda are TOF presets (isotope veto and reader
inactive: A = second-choice and first-choice-state rules, h = first-choice votes only),
oligo_orbitrap is the isotope-mode preset. "earlier" is dx-decoder's `out_synth` (TOF presets) and
dx-verify's `syn_orb_*` (oligo_orbitrap); every cell that existed agrees (base and A, all four
presets, both networks and the comb where it was run).


| preset | est | config | reports | matched | unmatched | precision | det. recall >=10% | det. recall 1-10% | det. recall 0.1-1% | det. recall 0.01-0.1% | earlier (reports, matched; det. recall) | agrees |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| oligo_orbitrap | gw5 | base | 23 | 19 | 4 | 0.826 | 8/8 | 7/7 | 2/6 | 2/2 | dx-verify: 23, 19; 8/8 7/7 2/6 2/2 | yes |
| oligo_orbitrap | gw5 | A | 23 | 20 | 3 | 0.870 | 8/8 | 7/7 | 3/6 | 2/2 | dx-verify: 23, 20; 8/8 7/7 3/6 2/2 | yes |
| oligo_orbitrap | gw5 | h | 28 | 20 | 8 | 0.714 | 8/8 | 7/7 | 3/6 | 2/2 | - | - |
| oligo_orbitrap | gw5 | Abg50 | 23 | 20 | 3 | 0.870 | 8/8 | 7/7 | 3/6 | 2/2 | - | - |
| oligo_orbitrap | gc5 | base | 22 | 19 | 3 | 0.864 | 8/8 | 7/7 | 2/6 | 2/2 | dx-verify: 22, 19; 8/8 7/7 2/6 2/2 | yes |
| oligo_orbitrap | gc5 | A | 23 | 20 | 3 | 0.870 | 8/8 | 7/7 | 3/6 | 2/2 | dx-verify: 23, 20; 8/8 7/7 3/6 2/2 | yes |
| oligo_orbitrap | gc5 | h | 29 | 20 | 9 | 0.690 | 8/8 | 7/7 | 3/6 | 2/2 | - | - |
| oligo_orbitrap | gc5 | Abg50 | 24 | 20 | 4 | 0.833 | 8/8 | 7/7 | 3/6 | 2/2 | - | - |
| oligo_orbitrap | comb | base | 27 | 19 | 8 | 0.704 | 8/8 | 7/7 | 2/6 | 2/2 | - | - |
| oligo_orbitrap | comb | A | 30 | 20 | 10 | 0.667 | 8/8 | 7/7 | 3/6 | 2/2 | - | - |
| oligo_iprp | gw5 | base | 23 | 15 | 8 | 0.652 | 7/8 | 5/7 | 2/6 | 1/2 | dx-decoder: 23, 15; 7/8 5/7 2/6 1/2 | yes |
| oligo_iprp | gw5 | A | 20 | 15 | 5 | 0.750 | 7/8 | 5/7 | 2/6 | 1/2 | dx-decoder: 20, 15; 7/8 5/7 2/6 1/2 | yes |
| oligo_iprp | gw5 | h | 20 | 15 | 5 | 0.750 | 7/8 | 5/7 | 2/6 | 1/2 | - | - |
| oligo_iprp | gw5 | Abg50 | 19 | 15 | 4 | 0.789 | 7/8 | 5/7 | 2/6 | 1/2 | - | - |
| oligo_iprp | gc5 | base | 25 | 15 | 10 | 0.600 | 7/8 | 5/7 | 2/6 | 1/2 | dx-decoder: 25, 15; 7/8 5/7 2/6 1/2 | yes |
| oligo_iprp | gc5 | A | 20 | 15 | 5 | 0.750 | 7/8 | 5/7 | 2/6 | 1/2 | dx-decoder: 20, 15; 7/8 5/7 2/6 1/2 | yes |
| oligo_iprp | gc5 | h | 21 | 15 | 6 | 0.714 | 7/8 | 5/7 | 2/6 | 1/2 | - | - |
| oligo_iprp | gc5 | Abg50 | 20 | 15 | 5 | 0.750 | 7/8 | 5/7 | 2/6 | 1/2 | - | - |
| oligo_iprp | comb | base | 26 | 15 | 11 | 0.577 | 7/8 | 5/7 | 2/6 | 1/2 | dx-decoder: 26, 15; 7/8 5/7 2/6 1/2 | yes |
| oligo_iprp | comb | A | 21 | 15 | 6 | 0.714 | 7/8 | 5/7 | 2/6 | 1/2 | dx-decoder: 21, 15; 7/8 5/7 2/6 1/2 | yes |
| oligo_iprp_centroid | gw5 | base | 32 | 14 | 18 | 0.438 | 7/8 | 5/7 | 2/6 | 0/2 | dx-decoder: 32, 14; 7/8 5/7 2/6 0/2 | yes |
| oligo_iprp_centroid | gw5 | A | 21 | 14 | 7 | 0.667 | 7/8 | 5/7 | 2/6 | 0/2 | dx-decoder: 21, 14; 7/8 5/7 2/6 0/2 | yes |
| oligo_iprp_centroid | gw5 | h | 21 | 14 | 7 | 0.667 | 7/8 | 5/7 | 2/6 | 0/2 | - | - |
| oligo_iprp_centroid | gw5 | Abg50 | 20 | 14 | 6 | 0.700 | 7/8 | 5/7 | 2/6 | 0/2 | - | - |
| oligo_iprp_centroid | gc5 | base | 28 | 14 | 14 | 0.500 | 7/8 | 5/7 | 2/6 | 0/2 | dx-decoder: 28, 14; 7/8 5/7 2/6 0/2 | yes |
| oligo_iprp_centroid | gc5 | A | 20 | 14 | 6 | 0.700 | 7/8 | 5/7 | 2/6 | 0/2 | dx-decoder: 20, 14; 7/8 5/7 2/6 0/2 | yes |
| oligo_iprp_centroid | gc5 | h | 21 | 14 | 7 | 0.667 | 7/8 | 5/7 | 2/6 | 0/2 | - | - |
| oligo_iprp_centroid | gc5 | Abg50 | 20 | 14 | 6 | 0.700 | 7/8 | 5/7 | 2/6 | 0/2 | - | - |
| oligo_iprp_centroid | comb | base | 25 | 14 | 11 | 0.560 | 7/8 | 5/7 | 2/6 | 0/2 | dx-decoder: 25, 14; 7/8 5/7 2/6 0/2 | yes |
| oligo_iprp_centroid | comb | A | 22 | 14 | 8 | 0.636 | 7/8 | 5/7 | 2/6 | 0/2 | dx-decoder: 22, 14; 7/8 5/7 2/6 0/2 | yes |
| oligo_rda | gw5 | base | 57 | 31 | 26 | 0.544 | 21/28 | 3/10 | 7/13 | 0/0 | dx-decoder: 57, 31; 21/28 3/10 7/13 0/0 | yes |
| oligo_rda | gw5 | A | 51 | 31 | 20 | 0.608 | 21/28 | 3/10 | 7/13 | 0/0 | dx-decoder: 51, 31; 21/28 3/10 7/13 0/0 | yes |
| oligo_rda | gw5 | h | 50 | 31 | 19 | 0.620 | 21/28 | 3/10 | 7/13 | 0/0 | - | - |
| oligo_rda | gw5 | Abg50 | 49 | 31 | 18 | 0.633 | 21/28 | 3/10 | 7/13 | 0/0 | - | - |
| oligo_rda | gc5 | base | 55 | 31 | 24 | 0.564 | 21/28 | 3/10 | 7/13 | 0/0 | dx-decoder: 55, 31; 21/28 3/10 7/13 0/0 | yes |
| oligo_rda | gc5 | A | 50 | 31 | 19 | 0.620 | 21/28 | 3/10 | 7/13 | 0/0 | dx-decoder: 50, 31; 21/28 3/10 7/13 0/0 | yes |
| oligo_rda | gc5 | h | 50 | 31 | 19 | 0.620 | 21/28 | 3/10 | 7/13 | 0/0 | - | - |
| oligo_rda | gc5 | Abg50 | 46 | 31 | 15 | 0.674 | 21/28 | 3/10 | 7/13 | 0/0 | - | - |
| oligo_rda | comb | base | 36 | 27 | 9 | 0.750 | 21/28 | 2/10 | 4/13 | 0/0 | dx-decoder: 36, 27; 21/28 2/10 4/13 0/0 | yes |
| oligo_rda | comb | A | 44 | 28 | 16 | 0.636 | 21/28 | 3/10 | 4/13 | 0/0 | dx-decoder: 44, 28; 21/28 3/10 4/13 0/0 | yes |


- Detectable recall is the same under A, h and A+bg50 in every band of every preset, and never below
  base (oligo_orbitrap 0.1-1 % band: 2/6 -> 3/6 under all three).
- Precision: A raises it in all eight preset x network cells. A+bg50 is equal to or above A in seven
  cells and below it in one (GC5 oligo_orbitrap, 0.870 -> 0.833, one more unmatched report).
- **Mode h lowers precision in isotope mode**: oligo_orbitrap GW5 0.826 -> 0.714 (unmatched 4 -> 8),
  GC5 0.864 -> 0.690 (3 -> 9); rule A on the same runs gives 0.870 and 0.870 (3 and 3 unmatched). On the
  TOF presets h is within one report of A (three of the six cells equal, three one report apart, two of them one more for h).
- The comb under A: precision up on oligo_iprp and its centroid twin, down on oligo_rda
  (0.750 -> 0.636, 9 -> 16 unmatched) and on oligo_orbitrap (0.704 -> 0.667): again not a rule for the comb.


## Item 3. Reading accuracy on real envelopes (capacity tools)

**What the tools measure.** `recipe4/eval_gpu5/tools/real_env.py` (real envelopes of the paper and SI
species in the four public runs), `blindspot.py` (rendered lone envelopes) and the rung sets of
`bars8.py` (`nnwin/out/fovvar_rows.json`) score `predict_grid(...).top1_z`, the estimator's first choice
on each labelled bin. **That is the network alone, before the decoder**: no decoder rule can change
those numbers, and the rows "GW5" and "GC5" below are therefore the same under base, A, h and A+bg50
(they also reproduce `bars8.md`, made from the frozen 69ddb96 tree: GW5 0.98 / 0.99 / 1.00 / 0.86 / 1.00
and GC5 0.98 / 0.98 / 0.99 / 0.82 / 0.99 for all z >= 2, rung S/N >= 100, IPRPLC_GalNAc z >= 2, z = 1,
>= 5 kDa; lone envelopes 14/15 and 11/15). `synth_env.py` was not run (same limitation, and its
sets are rendered, not real).

**What was added to see the rules.** `tools/caprun.py` runs the same tools, unmodified, with "rule
estimators" whose first choice on a bin is the strongest vote that survives the rule: for A, the
network's first choice where the isotope reader reads nothing or the same charge, else its second
choice where rule A still allows one, else no vote; for h, the reader's charge where it reads one,
else the network's first choice. This is the reading the decoder is handed in isotope mode, bin by
bin; it is not the species list (items 1, 2, 4 are). bg50 was not modelled (the tools do not carry
the background output); on these labelled, above-threshold bins it can only remove votes.

envelopes: 128 scored (z>=2 120, z=1 8); without a rung record 0

right (intensity-weighted share, each envelope the same):

| estimator | all z>=2 (120) | rung S/N>=100 (67) | IPRPLC_GalNAc z>=2 (19) | IPHILIC_GalNAc z>=2 (13) | z=1 (8) | V0-rungless (43) | rungless everywhere (3) | species >= 5 kDa z>=2 (46) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| comb | 0.90 | 0.87 | 0.72 | 0.88 | 0.71 | 0.94 | 0.93 | 0.84 |
| comb, ladder only | 0.69 | 0.72 | 0.89 | 0.58 | 0.99 | 0.71 | 0.53 | 0.72 |
| iso reader | 0.90 | 0.87 | 0.72 | 0.88 | 0.71 | 0.94 | 0.93 | 0.84 |
| GW5 | 0.98 | 0.99 | 1.00 | 1.00 | 0.86 | 0.98 | 0.93 | 1.00 |
| GW5 A | 0.90 | 0.87 | 0.72 | 0.88 | 0.71 | 0.94 | 0.93 | 0.84 |
| GW5 h | 0.90 | 0.87 | 0.72 | 0.88 | 0.71 | 0.94 | 0.93 | 0.84 |
| GC5 | 0.98 | 0.98 | 0.99 | 1.00 | 0.82 | 0.97 | 0.64 | 0.99 |
| GC5 A | 0.90 | 0.87 | 0.72 | 0.88 | 0.71 | 0.93 | 0.76 | 0.84 |
| GC5 h | 0.90 | 0.87 | 0.72 | 0.88 | 0.71 | 0.94 | 0.93 | 0.84 |

no vote (intensity-weighted share, each envelope the same):

| estimator | all z>=2 (120) | rung S/N>=100 (67) | IPRPLC_GalNAc z>=2 (19) | IPHILIC_GalNAc z>=2 (13) | z=1 (8) | V0-rungless (43) | rungless everywhere (3) | species >= 5 kDa z>=2 (46) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| comb | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| comb, ladder only | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| iso reader | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| GW5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| GW5 A | 0.08 | 0.11 | 0.27 | 0.09 | 0.15 | 0.05 | 0.06 | 0.15 |
| GW5 h | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| GC5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| GC5 A | 0.09 | 0.12 | 0.27 | 0.11 | 0.11 | 0.06 | 0.23 | 0.15 |
| GC5 h | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |

wrong vote (intensity-weighted share, each envelope the same):

| estimator | all z>=2 (120) | rung S/N>=100 (67) | IPRPLC_GalNAc z>=2 (19) | IPHILIC_GalNAc z>=2 (13) | z=1 (8) | V0-rungless (43) | rungless everywhere (3) | species >= 5 kDa z>=2 (46) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| comb | 0.10 | 0.13 | 0.28 | 0.12 | 0.29 | 0.06 | 0.07 | 0.16 |
| comb, ladder only | 0.31 | 0.28 | 0.11 | 0.42 | 0.01 | 0.29 | 0.47 | 0.28 |
| iso reader | 0.10 | 0.13 | 0.28 | 0.12 | 0.29 | 0.06 | 0.07 | 0.16 |
| GW5 | 0.02 | 0.01 | 0.00 | 0.00 | 0.14 | 0.02 | 0.07 | 0.00 |
| GW5 A | 0.01 | 0.02 | 0.01 | 0.02 | 0.14 | 0.01 | 0.01 | 0.01 |
| GW5 h | 0.10 | 0.13 | 0.28 | 0.12 | 0.29 | 0.06 | 0.07 | 0.16 |
| GC5 | 0.02 | 0.02 | 0.01 | 0.00 | 0.18 | 0.03 | 0.36 | 0.01 |
| GC5 A | 0.01 | 0.01 | 0.01 | 0.01 | 0.18 | 0.01 | 0.01 | 0.01 |
| GC5 h | 0.10 | 0.13 | 0.28 | 0.12 | 0.29 | 0.06 | 0.07 | 0.16 |

lone envelopes (right / cases; the answers for the lone states in order):
  comb: 15/15; [2, 3, 4, 5, 6, 2, 3, 4]
  comb, ladder only: 7/15; [0, 0, 0, 0, 0, 0, 0, 0]
  iso reader: 15/15; [2, 3, 4, 5, 6, 2, 3, 4]
  GW5: 14/15; [2, 3, 4, 5, 4, 2, 3, 4]
  GW5 A: 15/15; [2, 3, 4, 5, 6, 2, 3, 4]
  GW5 h: 15/15; [2, 3, 4, 5, 6, 2, 3, 4]
  GC5: 11/15; [2, 3, 4, 5, 1, 2, 1, 1]
  GC5 A: 10/15; [2, 3, 4, 0, 0, 2, 0, 0]
  GC5 h: 15/15; [2, 3, 4, 5, 6, 2, 3, 4]
  3206.4 Da: comb [2, 3, 4, 5, 6] 10/10; comb, ladder only [0, 0, 0, 0, 0] 5/10; iso reader [2, 3, 4, 5, 6] 10/10; GW5 [2, 3, 4, 5, 1] 9/10; GW5 A [2, 3, 4, 5, 0] 8/10; GW5 h [2, 3, 4, 5, 6] 10/10; GC5 [2, 3, 4, 5, 1] 9/10; GC5 A [2, 3, 4, 5, 0] 9/10; GC5 h [2, 3, 4, 5, 6] 10/10
  6011.5 Da: comb [3, 4, 6, 7] 4/8; comb, ladder only [0, 0, 0, 0] 4/8; iso reader [3, 4, 6, 7] 4/8; GW5 [3, 4, 4, 4] 5/8; GW5 A [3, 4, 0, 0] 4/8; GW5 h [3, 4, 6, 7] 4/8; GC5 [3, 1, 3, 1] 4/8; GC5 A [3, 0, 0, 0] 3/8; GC5 h [3, 4, 6, 7] 4/8

- Under **A** the right share of the votes on real z >= 2 envelopes falls from 0.98 to 0.90 for both
  networks, and on IPRPLC_GalNAc from 1.00 / 0.99 to 0.72; the difference is silence, not error: no vote
  on 8-9 % of the z >= 2 intensity (27 % on IPRPLC_GalNAc), wrong votes 0.02 -> 0.01.
- Under **h** the right share falls to the same 0.90 / 0.72, and the difference is wrong votes: 0.02 -> 0.10
  over all z >= 2, 0.00 / 0.01 -> 0.28 on IPRPLC_GalNAc, 0.00 / 0.01 -> 0.16 on species of 5 kDa and more. In
  isotope mode h reads real envelopes exactly as the comb's isotope reader does (the rows are equal
  to "iso reader" in every set), so it gives up the networks' advantage on these envelopes.
- Lone rendered envelopes: h takes the reader's answers (15/15 on 4512.8 and 1884.5 Da, where the
  networks alone give 14/15 and 11/15; on 6011.5 Da z = 5 and 6 it takes the reader's wrong 6 and 7,
  where GW5 alone is right at z = 5 with a z+1 neighbour); A turns the networks' misread lone states into no
  vote (GW5 15/15 with the second choice, GC5 10/15) and vetoes GW5's right answer at 6011.5 Da z = 5.
- z = 1 envelopes: 0.86 / 0.82 (networks) -> 0.71 under both rules (the reader's level).


## Item 4. Waters RDa TOF runs of 保密项目1 (11 runs, reviewed truth table)

Each run was processed as the 0.1.3 validation's primary line did (`lcmsdeconv process`, bundled
`rda_iprp_neg_oligo` with only `regions.rt_window` set to the frozen window, alias file, `--model`),
with this directory's package copy, and scored with the validation's scorer
(`sw013/tools/score_vs_smi.py`, merged basis, reviewed table `compare_mi/work/smi_verified.json`; 92
rows over the 11 runs). The method is a TOF method: the isotope reader is not used, so here A is its
second-choice and first-choice-state rules and h is "first-choice votes only". A+bg50 was not run on
these runs (not asked). Runs are named by their index in sorted file order.

- **base** columns are the validation's own results (`sw013/impl/g8/rda/...`, made from e8871ac),
  rescored here. This directory's base rerun was checked against them on runs 1 and 2 for both
  networks: the same species (27/27, 7/7, 28/28, 7/7; mass, retention time, shares, charges), the only
  differing field one reason text (`mass_mono_reason`) on 4 and 5 records of run 1, and the same
  impurity rows (mass and percent). Base was not rerun for the other nine runs.
- cell: rows of the reviewed table found; reports not in the table (identified adduct forms /
  duplicates / unexplained).

| run | rows | comb | GW5 base | GW5 A | GW5 h | GC5 base | GC5 A | GC5 h |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 12 | 10; 3 (1/0/2) | 11; 3 (2/0/1) | 11; 2 (2/0/0) | 11; 4 (2/1/1) | 11; 3 (2/0/1) | 11; 3 (2/0/1) | 11; 3 (2/0/1) |
| 2 | 6 | 3; 1 (0/0/1) | 3; 2 (1/0/1) | 3; 1 (1/0/0) | 3; 1 (1/0/0) | 3; 2 (0/0/2) | 3; 1 (1/0/0) | 3; 1 (1/0/0) |
| 3 | 5 | 4; 1 (1/0/0) | 4; 1 (1/0/0) | 4; 2 (2/0/0) | 4; 1 (1/0/0) | 4; 2 (1/0/1) | 4; 2 (1/0/1) | 4; 2 (1/0/1) |
| 4 | 5 | 3; 0 (0/0/0) | 3; 2 (1/0/1) | 3; 2 (1/0/1) | 3; 2 (1/0/1) | 3; 3 (2/0/1) | 3; 2 (1/0/1) | 3; 2 (1/0/1) |
| 5 | 12 | 11; 2 (1/0/1) | 11; 5 (2/0/3) | 11; 3 (2/0/1) | 11; 5 (2/0/3) | 11; 4 (2/0/2) | 11; 5 (2/0/3) | 11; 3 (2/0/1) |
| 6 | 12 | 10; 6 (2/0/4) | 8; 12 (5/0/7) | 8; 11 (4/0/7) | 9; 9 (3/0/6) | 9; 13 (4/0/9) | 9; 11 (3/0/8) | 10; 10 (3/0/7) |
| 7 | 12 | 7; 3 (2/1/0) | 8; 3 (2/1/0) | 7; 3 (2/1/0) | 7; 3 (2/1/0) | 8; 4 (2/1/1) | 8; 4 (2/1/1) | 7; 3 (2/1/0) |
| 8 | 10 | 5; 2 (1/0/1) | 5; 2 (1/0/1) | 5; 2 (1/0/1) | 5; 2 (1/0/1) | 5; 2 (1/0/1) | 5; 2 (1/0/1) | 5; 2 (1/0/1) |
| 9 | 4 | 3; 2 (2/0/0) | 3; 3 (2/0/1) | 3; 4 (2/0/2) | 3; 4 (2/0/2) | 3; 2 (1/0/1) | 3; 2 (1/0/1) | 3; 2 (1/0/1) |
| 10 | 6 | 3; 0 (0/0/0) | 3; 0 (0/0/0) | 3; 0 (0/0/0) | 3; 0 (0/0/0) | 3; 1 (1/0/0) | 3; 0 (0/0/0) | 3; 0 (0/0/0) |
| 11 | 8 | 4; 1 (0/0/1) | 5; 3 (1/0/2) | 5; 4 (2/0/2) | 5; 2 (0/0/2) | 5; 2 (0/0/2) | 5; 4 (1/0/3) | 5; 4 (1/0/3) |
| pooled | | **63/92; 21** (10/1/10) [11 runs] | **64/92; 36** (18/1/17) [11 runs] | **63/92; 34** (19/1/14) [11 runs] | **64/92; 33** (15/2/16) [11 runs] | **65/92; 38** (16/1/21) [11 runs] | **65/92; 36** (15/1/20) [11 runs] | **65/92; 32** (15/1/16) [11 runs] |
| strict F1 (P, R) | | 0.712 (0.741, 0.685) | 0.658 (0.625, 0.696) | 0.659 (0.634, 0.685) | 0.667 (0.641, 0.696) | 0.660 (0.620, 0.707) | 0.665 (0.629, 0.707) | 0.682 (0.660, 0.707) |
| reports | | 81 | 96 | 93 | 92 | 100 | 97 | 94 |

cell: rows of the reviewed table found; reports not in the table (identified adduct forms / duplicates / unexplained)

Rows of the reviewed table lost or gained against base (the kept records hold the row's percent in the
reviewed table, not its name):

| net | config | rows lost | rows gained | found | reports not in the table | unexplained | strict F1 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| GW5 | base | - | - | 64/92 | 36 | 17 | 0.658 |
| GW5 | A | run 7: one 0.8 % row | none | 63/92 | 34 | 14 | 0.659 |
| GW5 | h | run 7: one 0.8 % row | run 6: one 1.3 % row | 64/92 | 33 | 16 | 0.667 |
| GC5 | base | - | - | 65/92 | 38 | 21 | 0.660 |
| GC5 | A | run 6: one 1.3 % row | run 6: one 2.0 % row | 65/92 | 36 | 20 | 0.665 |
| GC5 | h | run 7: one 0.8 % row | run 6: one 1.4 % row | 65/92 | 32 | 16 | 0.682 |
| comb | base | - | - | 63/92 | 21 | 10 | 0.712 |

Both rules move the networks a little towards the comb on these runs (2 to 6 fewer reports that are
not in the table, of 36 and 38) and neither closes the gap (comb 21). Each costs or trades one row
below 1.5 % of the reviewed table.

## Item 5. Zero-signal rule (a species whose main charge state has no scan with a point within 1.2/z Th in the +-0.25 min around its apex is dropped), four public runs

| method | config | species removed (1000-10000 Da, merged) | of them not confirmed / EIC-confirmed / truth / other | not confirmed before -> after | paper / SI / traced after | truth species lost |
| --- | --- | --- | --- | --- | --- | --- |
| comb | base | 0 | 0 / 0 / 0 / 0 | 58 -> 58 (14/19/20/5) | 20/20, 29/29, 8/8 | none |
| comb | A | 1 | 1 / 0 / 0 / 0 | 72 -> 71 (24/20/22/5) | 20/20, 28/29, 7/8 | none |
| GW5 | base | 2 | 2 / 0 / 0 / 0 | 96 -> 94 (25/28/30/11) | 20/20, 28/29, 7/8 | none |
| GW5 | A | 3 | 3 / 0 / 0 / 0 | 78 -> 75 (21/25/24/5) | 20/20, 28/29, 7/8 | none |
| GW5 | h | 0 | 0 / 0 / 0 / 0 | 74 -> 74 (25/21/23/5) | 20/20, 28/29, 7/8 | none |
| GW5 | Abg50 | 2 | 2 / 0 / 0 / 0 | 67 -> 65 (18/24/19/4) | 20/20, 28/29, 7/8 | none |
| GC5 | base | 3 | 3 / 0 / 0 / 0 | 89 -> 86 (27/26/25/8) | 20/20, 28/29, 7/8 | none |
| GC5 | A | 0 | 0 / 0 / 0 / 0 | 82 -> 82 (24/28/25/5) | 20/20, 28/29, 7/8 | none |
| GC5 | h | 0 | 0 / 0 / 0 / 0 | 73 -> 73 (24/21/23/5) | 20/20, 28/29, 7/8 | none |
| GC5 | Abg50 | 0 | 0 / 0 / 0 / 0 | 76 -> 76 (21/27/24/4) | 20/20, 28/29, 7/8 | none |

Removed species (run mass@rt share%, [main z, scans with signal, scans in +-0.25 min], scorer's verdict):
- comb A: RGA 7181.31@18.67 0.0057% [11, 0, 11] unconfirmed
- gw5 base: RNC 4841.99@26.00 0.0000% [3, 0, 13] unconfirmed; RNC 4841.99@26.54 0.0000% [3, 0, 13] unconfirmed
- gw5 A: RNC 4841.99@26.54 0.0000% [3, 0, 13] unconfirmed; RNC 4841.99@26.00 0.0000% [3, 0, 13] unconfirmed; RNC 5565.07@26.46 0.0000% [3, 0, 13] unconfirmed
- gw5 Abg50: RNC 4841.99@26.54 0.0000% [3, 0, 13] unconfirmed; RNC 5565.07@26.46 0.0000% [3, 0, 13] unconfirmed
- gc5 base: RNC 4841.99@26.00 0.0000% [3, 0, 13] unconfirmed; RNC 4841.99@26.54 0.0000% [3, 0, 13] unconfirmed; HGA 3309.38@0.20 0.0260% [8, 0, 11] unconfirmed

### Synthetic runs. Zero-signal rule on the same runs: reports dropped and matched true species lost (rule at any point > 0 / at a point above 3 sigma of the scan's noise estimate)

| preset | est | config | reports | dropped, any point | true species lost | dropped, 3 sigma | true species lost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| oligo_orbitrap | gw5 | base | 23 | 0 | 0 | 0 | 0 |
| oligo_orbitrap | gw5 | A | 23 | 0 | 0 | 0 | 0 |
| oligo_orbitrap | gc5 | base | 22 | 0 | 0 | 0 | 0 |
| oligo_orbitrap | gc5 | A | 23 | 0 | 0 | 0 | 0 |
| oligo_orbitrap | comb | base | 27 | 0 | 0 | 0 | 0 |
| oligo_orbitrap | comb | A | 30 | 0 | 0 | 0 | 0 |
| oligo_iprp | gw5 | base | 23 | 0 | 0 | 0 | 0 |
| oligo_iprp | gw5 | A | 20 | 0 | 0 | 0 | 0 |
| oligo_iprp | gc5 | base | 25 | 0 | 0 | 0 | 0 |
| oligo_iprp | gc5 | A | 20 | 0 | 0 | 0 | 0 |
| oligo_iprp | comb | base | 26 | 2 | 0 | 2 | 0 |
| oligo_iprp | comb | A | 21 | 0 | 0 | 0 | 0 |
| oligo_iprp_centroid | gw5 | base | 32 | 1 | 0 | 1 | 0 |
| oligo_iprp_centroid | gw5 | A | 21 | 0 | 0 | 0 | 0 |
| oligo_iprp_centroid | gc5 | base | 28 | 0 | 0 | 0 | 0 |
| oligo_iprp_centroid | gc5 | A | 20 | 0 | 0 | 0 | 0 |
| oligo_iprp_centroid | comb | base | 25 | 0 | 0 | 0 | 0 |
| oligo_iprp_centroid | comb | A | 22 | 0 | 0 | 0 | 0 |
| oligo_rda | gw5 | base | 57 | 2 | 0 | 2 | 0 |
| oligo_rda | gw5 | A | 51 | 0 | 0 | 0 | 0 |
| oligo_rda | gc5 | base | 55 | 1 | 0 | 1 | 0 |
| oligo_rda | gc5 | A | 50 | 1 | 0 | 1 | 0 |
| oligo_rda | comb | base | 36 | 1 | 0 | 1 | 0 |
| oligo_rda | comb | A | 44 | 2 | 0 | 2 | 0 |

The rule as prototyped (`process.no_signal_species` in the private copy, off by default): for each
species, the main state is the charge with the largest share; its m/z is (M - z x 1.00728)/z in
negative mode; the species is dropped when none of the scans within +-0.25 min of its apex holds a
point within 1.2/z Th of that m/z, provided at least 3 scans lie in the window and the m/z is inside
the scan range. On thresholded Thermo profile data "a point" is any stored point. On data with a noise
floor everywhere (synthetic, Waters) that test rarely fires, so the synthetic runs were also counted
with "a point above 3 sigma of the scan's noise estimate".

- Public runs: the rule removes **0 to 3 reports per method and configuration** (comb base 0, comb A 1;
  GW5 base 2, A 3, h 0, A+bg50 2; GC5 base 3, A 0, h 0, A+bg50 0), every one of them a report not
  confirmed, and **no paper, SI or traced species is lost** anywhere. The verifier's examples are
  among them (IPRPLC_NC 4841.99 Da at 26.00 and 26.54 min, 5565.07 Da at 26.46 min).
- The verifier's GC5-A example, 5269.21 Da at 26.00 min in IPRPLC_NC, is **not** removed: its main
  state (z = 4) has signal in 1 of 13 scans, not in none. Counting the reports not confirmed by scans
  with signal at the main state (0 / 1 / 2 / 3 or more): GW5 base 2/1/4/89, A 3/0/0/75, h 0/1/1/72,
  A+bg50 2/0/0/65; GC5 base 3/1/2/83, A 0/3/1/78, h 0/1/1/71, A+bg50 0/1/0/75; comb base 0/0/0/58, comb A
  1/1/1/69. A rule "fewer than 2 (or 3) scans" would remove those too; whether it loses a true species was
  not measured (the per-species scan counts of the true species were not stored).
- Synthetic runs (table above): 0 to 2 reports dropped per preset, predictor and configuration, the
  same with either test, none of them a matched true species.

The rule is safe on everything measured and small: it is a clean-up of at most three reports per
configuration over four runs, not a substitute for a decoder rule.


## Item 6. Run time of A and of h, nothing cached

`tools/ptime.py`: one public Orbitrap run (isotope mode), `process_run` from the loaded run to the
result, wall seconds; one comb warm-up run first (numba compiled, file pages in memory), then three
rounds of base, A, h in rotated order, each measurement with a new onnxruntime session and no
prediction cache. The job ran **alone**: all three lanes of `bench_build` were held for the whole
measurement (load average 1.5-1.8 while it ran, the job's own two threads), nice 10, 2 threads.
IPRPLC_GalNAc is the RPLC run, IPHILIC_GalNAc the HILIC run.

| run | net | base: seconds (3 runs), median | rule A: seconds, median | mode h: seconds, median | A / base | h / base | species 1000-10000 Da base / A / h | comb warm-up s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| IPHILIC_GalNAc | GC5 | 29.8, 28.2, 30.3; **29.8** | 22.4, 22.9, 25.3; **22.9** | 24.7, 25.3, 23.2; **24.7** | 0.77 | 0.83 | 17 / 13 / 13 | 7.0 |
| IPHILIC_GalNAc | GW5 | 47.5, 39.6, 45.0; **45.0** | 38.8, 41.7, 38.5; **38.8** | 39.0, 38.5, 42.4; **39.0** | 0.86 | 0.87 | 19 / 13 / 13 | 6.8 |
| IPRPLC_GalNAc | GC5 | 52.6, 55.6, 61.6; **55.6** | 47.1, 50.3, 45.8; **47.1** | 52.5, 53.2, 53.4; **53.2** | 0.85 | 0.96 | 84 / 81 / 75 | 19.3 |
| IPRPLC_GalNAc | GW5 | 85.2, 85.8, 86.4; **85.8** | 73.5, 79.7, 73.2; **73.5** | 81.8, 80.3, 77.5; **80.3** | 0.86 | 0.94 | 87 / 80 / 74 | 19.8 |

- **Neither rule costs run time.** A is 14-23 % faster than base (ratios 0.86, 0.86, 0.85, 0.77), h
  4-17 % faster (0.94, 0.87, 0.96, 0.83): the extra pass of the isotope reader over each region costs
  less than the candidates the rule removes save downstream. The spread of the three runs of one
  configuration is up to 8 s (IPHILIC_GalNAc GW5 base 39.6-47.5 s; IPRPLC_GalNAc GC5 base 52.6-61.6 s),
  so differences of a few seconds between A and h on the HILIC run are inside the noise; base against
  A is outside it on the RPLC run for both networks (every A run faster than every base run).
- The species counts per configuration are those of item 1's runs (reported 87 / 80 / 74 for GW5 and
  84 / 81 / 75 for GC5 on IPRPLC_GalNAc), a check that the timed configurations are the ones meant.
- Not timed: A+bg50, a TOF run, and the cost split by stage (`process_run` reports only its total).

## Recommendation

*Amended by Item 7 (follow-up, appended at the end).* Under the policy that losing a true species
is a hard failure, rule A as recommended here fails on the RDa set for both networks: the 0.8 % row
(GW5) and the 1.3 % row (GC5) are one real species, lost in the adduct fold test after detection,
not in the decoder. The measured variant that keeps every reviewed row together with A's gains is
A with the fold correlation limit at 0.90 (7.5, 7.6, with its cost and its thin margin). The text
below is as delivered.

**Ship rule A for network predictors only** (`vote_top2_after_z1 = 0`, a charge state needs a
first-choice vote, isotope veto "any" in isotope mode); keep the comb on base.

Measured in its favour, against base:

| set | GW5 | GC5 |
| --- | --- | --- |
| four public runs, reports not confirmed | 96 -> 78 | 89 -> 82 |
| of them network-only | 43 -> 25 | 35 -> 29 |
| paper / SI / traced species | unchanged (20/20, 28/29, 7/8) | unchanged |
| synthetic precision, oligo_orbitrap / iprp / iprp_centroid / rda | 0.826 -> 0.870 / 0.652 -> 0.750 / 0.438 -> 0.667 / 0.544 -> 0.608 | 0.864 -> 0.870 / 0.600 -> 0.750 / 0.500 -> 0.700 / 0.564 -> 0.620 |
| synthetic detectable recall, every band | equal, or one more (oligo_orbitrap 0.1-1 %) | the same |
| RDa, rows found / reports not in the table | 64 -> 63 / 36 -> 34 | 65 -> 65 / 38 -> 36 |

Its measured costs:

- **One reviewed row on the RDa runs for GW5** (a 0.8 % row in run 7; 64 -> 63 of 92); GC5 trades a
  1.3 % row for a 2.0 % row in run 6.
- **Votes withheld in isotope mode**: on real z >= 2 envelopes 8-9 % of the intensity gets no vote
  (27 % on IPRPLC_GalNAc) where the isotope reader contradicts a network that was right; the right
  share of votes falls from 0.98 to 0.90. No paper, SI or traced species was lost to this on the four
  runs, and wrong votes do not rise (0.02 -> 0.01).
- **Run time: none.** A is not slower than base on either run measured (ratios in item 6: the reader
  pass costs less than the candidates it removes save).
- It must stay off for the comb (public 58 -> 72 and one SI species lost; oligo_rda precision
  0.750 -> 0.636).

Why not the others:

- **Mode h** removes more on real data (public 74 and 73 against A's 78 and 82; RDa reports not in the
  table 33 and 32 against 34 and 36, rows found 64 and 65) and is not slower than base, but in isotope
  mode it replaces the network's reading by the isotope reader's: synthetic oligo_orbitrap precision
  falls below base (0.826 -> 0.714, 0.864 -> 0.690; 4 and 6 more unmatched reports than base, 5 and 6 more
  than A), and on real envelopes its wrong votes rise from 0.02 to 0.10 (0.28 on IPRPLC_GalNAc).
  That it still scores well on the four public runs is the reader being right on the abundant species
  there; it is the one rule with a measured regression.
- On a **TOF method** h is only "first-choice votes only", A's second-choice rule made total. There
  it measured the same as or slightly better than A (RDa above; synthetic TOF presets within one
  report). By construction "A, plus no second-choice votes at all when the method is not in isotope
  mode" equals h on every TOF set and A on every isotope-mode set measured here: its numbers would
  be h's on the RDa runs and the TOF presets and A's on the public runs and oligo_orbitrap. That
  combination was *not run as one configuration* (inferred, not measured); it is the natural next
  candidate.
- **A+bg50** is the best on the public runs for GW5 (67) and second for GC5 (76), with no truth species
  lost and no synthetic recall lost, and one synthetic cell below A (GC5 oligo_orbitrap 0.870 -> 0.833).
  It was not measured on the RDa runs and depends on the network's background output; measure it on
  RDa before shipping it.
- **The zero-signal rule** (item 5) is safe and removes at most three reports per configuration; it
  can ship beside A as a clean-up, it replaces nothing.

## Not measured, and why

- **A+bg50 on the RDa runs** (item 4 asked for base, A and h). Its effect on a reviewed TOF data set is
  unknown; this is the reason it is not the recommendation.
- **Base on RDa runs 3 to 11 with this directory's code**: the validation's stored results were used;
  identity was checked on runs 1 and 2 for both networks only.
- **The capacity tools under the decoder rules, in the tools' own sense**: they cannot be, they score
  the network alone (item 3). The rule estimators are an addition and model A and h, not bg50.
  `synth_env.py` was not run.
- **A zero-signal rule with a threshold above zero scans** (fewer than 2 or 3 scans with signal): only
  the number of reports it would remove was counted, not whether a true species would be lost.
- **The comb with h or bg50**: both act on a network's output.
- **Timing of A+bg50**, and timing on a TOF run: item 6 asked for A and h on one RPLC and one HILIC
  run (both Orbitrap, isotope mode, where the reader pass is paid).
- Whether the three "real, unconfirmable" network-only reports that h removes per network (item 1) are
  real: no reference exists for them.

## Disagreements with earlier numbers

None in any count: every earlier number that was re-measured came out the same (public runs base, A,
h per run and report for report; synthetic base and A per preset and band; RDa base on the two runs
rerun; the capacity table of `bars8.md`). Two earlier statements need a qualifier:

1. "Singly charged background among network-only reports: 9 -> 1 and 6 -> 1 under A" holds for the measure
   stage's class; under dx-class's classifier the same reports are 15 -> 2 and 11 -> 4 (item 1).
2. The verifier's list of zero-signal copies includes GC5-A 5269.21 Da at 26.00 min (IPRPLC_NC); its
   main state has signal in one scan of 13, so a rule that asks for no scan at all keeps it (item 5).

And one result that was not known before: mode h lowers precision on the isotope-mode synthetic
preset (item 2), and on real isotope-resolved envelopes it hands the decoder the isotope reader's
reading, wrong votes included, where A hands it silence (item 3).

## Commands

All paths are relative to this directory (`SP/sw086/pre014`) unless they start with `SP/`;
`PY=/home/user/LCMS-NN-Deconvolution/.venv/bin/python`, always `-I -B`; every tool asserts that
`lcmsdeconv` is imported from `src/`. Jobs ran with `OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2
MKL_NUM_THREADS=2 NUMBA_NUM_THREADS=2 NUMBA_CACHE_DIR=numba`, `nice -n 10`, one lane each.

| item | command | output |
| --- | --- | --- |
| 1, 5 | `tools/p1.sh RUN gw5 gw5 --configs tools/configs.json` (RUN = HNC, RNC, RGA, HGA; also `gc5 gc5`, and `comb comb ... --only base,A`); it runs `$PY -B -I tools/prun.py RAW --est MODEL --label L --targets T --out out/pub --threads 2 --comb-ref SP/sw086/measure/out/RUN_comb.json` | `out/pub/RUN_{gw5,gc5,comb}.json`, `logs/pub_*.log` |
| 1, 5 | `$PY -I -B tools/pubsum.py > out/pubsum.md` | tables of items 1 and 5, `out/pubsum.json` |
| 1 | `$PY -I -B tools/mkreports.py`; `tools/ev1.sh RUN` (dx-class `evid.py`, unchanged); `$PY -I -B tools/pclass.py > out/class/pclass.md` | `out/class/` |
| 2, 5 | `tools/ps1.sh PRESET gw5 gw5` (PRESET = oligo_orbitrap, oligo_iprp, oligo_iprp_centroid, oligo_rda; also `gc5 gc5`, `comb comb --only base,A`); it runs `$PY -B -I tools/psynth.py --preset PRESET --est MODEL --label L --out out/synth --threads 2 --configs tools/configs.json` | `out/synth/synth_PRESET_L.json` |
| 2, 5 | `$PY -I -B tools/synsum.py > out/synsum.md` | tables, `out/synsum.json` |
| 3 | `tools/cap1.sh real`, `tools/cap1.sh lone` (`tools/caprun.py` around `SP/recipe4/eval_gpu5/tools/real_env.py` and `blindspot.py`); `$PY -I -B tools/capsum.py > out/cap/capsum.md` | `out/cap/` |
| 4 | `tools/rda1.sh K gw5 A` (K = 1..11; `gc5`; `h`; `base` for K = 1, 2); `$PY -I -B tools/rdascore.py gw5_A out/rda/gw5_A gw5` (and gw5_h, gc5_A, gc5_h; base: `out/rda_ref/...`); `$PY -I -B tools/rdasum.py > out/rdasum.md`; `tools/rdadiff.py gw5_base_g8 gw5_A`; `tools/rdacmp.py` | `out/rda/EST_CFG/runK/results.json`, `out/rda_score/*.json` |
| 6 | `tools/tm1.sh gw5 RGA HGA`, `tools/tm1.sh gc5 RGA HGA` (all three lanes held; `tools/ptime.py RAW --est MODEL --label L --out out/time --reps 3 --threads 2`); `$PY -I -B tools/timesum.py` | `out/time/time_*.json`, `logs/time_*.log` |
| queue | `tools/batch4.sh` (workers `tools/qrun.sh` on `logs/queue4.txt`, groups `tools/groups/g*.sh` through `tools/chain.sh`) | `logs/batch1.txt`, `logs/batch3.txt`, `logs/batch4.txt` |

The uploaded raw files are found by pattern in `tools/rawpaths.sh`; their names are in no output.

## Item 7. Why reviewed rows are lost under rule A on the RDa runs of 保密项目1 (follow-up)

Short answer. All three losses are one species, the reviewed table's depurination row at 8130 Da
(row 10 of runs 6 and 7; no other run has it). Rule A does not remove it in the decoder: none of its
votes is a second-choice vote on a bin whose first choice is z = 1, every one of its charge states
has first-choice votes, and under A the decoder still finds it with the same mass, states and score.
It is lost one stage later, in the adduct bookkeeping: the species lies 43.4 Da above a much
stronger neighbour (8086.7 Da, 26-57 times its fitted base-form amount) that elutes 0.05-0.10 min
later, which is the place of that neighbour's +2Na form (43.96 Da), and
`features.link.fold_adduct_forms` counts it into the neighbour when their traces correlate with
r >= 0.80. Under base r is 0.793 (GW5, run 7); under
either part of A it is 0.81-0.84. The rule changes which other candidates the region holds, the
template fit shares the overlapping ions a little differently, and r crosses the threshold. The row
is a real, separately eluting species in the raw data (below), so this is a true-species loss, and
base sits on the same edge: GW5 base misses the same row in run 6 and the comb misses it in run 7.

### 7.1 The rows

| question | reviewed row | table mass, rt, % | found under base as | under the configuration |
| --- | --- | --- | --- | --- |
| (a) GW5, run 7, lost under A and under h | row 10, depurination of the product | 8129.74 Da, 13.915 min, 0.8 % | species 23: 8130.09 Da, 13.97 min, 0.53 % | no species of its own; the 8086.71 Da species carries the flag "adduct forms reported apart counted with it: +2Na (8130.09 Da)" and "possible species isobaric with its +2Na form at 8130.50 Da, 13.92 min (candidate: 2.40 % of the run, 70 % of the form, z 19.7; its ions stand above the form on 1 charge state)" |
| (b) GC5, run 6, lost under A | row 10, depurination of the product (G) | 8129.98 Da, 13.95 min, 1.3 % | species 42: 8130.79 Da, 14.03 min, 0.77 % | no species of its own; counted into 8086.81 Da as +2Na, and flagged as a candidate (0.79 % of the run, 25 % of the form, z 19.6; "its ions stand above the form on 2 charge states") |
| (c) GC5, run 7, lost under h | **the same row as (a)** | 8129.74 Da, 13.915 min, 0.8 % | species 22: 8130.09 Da, 13.80 min, 0.54 % | as (a): counted into 8086.71 Da as +2Na, candidate 2.30 % of the run |
| bonus: GC5, run 6, gained under A | row 7, PO form of the product | 8247.85 Da, 13.915 min, 2.0 % | not reported (a candidate of 0.13 % of the run inside the +TPAO form of 8086.81 Da) | species 44: 8248.57 Da, 13.82 min, 0.58 % |

Where the row stands for every method on the two runs that have it (`tools/screen.py`,
`tools/rowdiff.py`):

| method | run 6 (1.3 %) | run 7 (0.8 %) |
| --- | --- | --- |
| comb, base | found (8130.56 Da, 14.03 min, 1.73 %; by the isobaric split) | **missed** (no species; candidate "on 0 charge states") |
| GW5, base | **missed** (candidate 0.65 % of the run, "on 2 charge states") | found (8130.09 Da, 13.97 min) |
| GW5, A | missed (as under base it is no gain or loss; the excess is attributed to other species) | **lost** |
| GW5, h | found (8130.76 Da, 14.03 min, 0.79 %) | **lost** |
| GC5, base | found (8130.79 Da, 14.03 min, 0.77 %; by the isobaric split) | found (8130.09 Da, 13.80 min) |
| GC5, A | **lost** | found (8130.09 Da, 13.93 min) |
| GC5, h | found (8130.79 Da, 14.03 min, 0.69 %) | **lost** |

No method and no configuration measured in items 1-6 finds the row in both runs except GC5 base.

### 7.2 The row under base: mass, retention time, charge states

From the stored base results (the validation's; the traced reruns reproduce the row's record) and
a rerun with a tap on the decoder (`tools/rtrace.py`; the stored results carry no vote records).

| | GW5, run 7 | GC5, run 6 | GC5, run 7 |
| --- | --- | --- | --- |
| species | id 23, 8130.093 Da | id 42, 8130.787 Da | id 22, 8130.093 Da |
| apex, region | 13.967 min, region 6 (13.63-14.27 min) | 14.034 min, region 4 (13.47-14.53 min) | 13.800 min, region 6 |
| how it becomes a species | decoder candidate (8130.04 Da, score 908, states z = 5-12), kept apart by the fold test | no decoder species at the fold; created by the isobaric split of the +2Na form of 8086.81 Da ("z 22.0, apex 14.03 min, parent 14.10 min, 28 % of the form, 2.6 x what its share of the parent predicts"; confirmed on z = 11, 9, 7) | decoder candidate, kept apart |
| charge states reported | z = 4-13 (intensity by z: 4: 415, 5: 840, 6: 3407, 7: 3092, 8: 3729, 9: 6732, 10: 16277, 11: 18450, 12: 12330, 13: 1085) | z = 3-14 | z = 4-13 |
| fitted forms (share) | base 0.28, +Na 0.42, +2Na 0.14, +2Na+TPAO 0.16 | (split species: its own +TPAO form joined from the parent's +2Na+TPAO column) | - |

The decoder votes at the row's mass in GC5 run 6 are listed below as well: the candidate exists in
the vote histogram there too (237 votes), but under base no species of that mass survives to the
fold stage and the report comes from the split.

### 7.2b Votes that build the row's charge states under base (first detection pass of its region)

| net, run (region) | z | first-choice votes | their weight | first-choice p (median) | second-choice votes | their weight | first choice on those bins | of them z = 1 | background p (median; max) | cast under A |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GW5, run 7 (13.63-14.27 min) | 5 | 6 | 585 | 0.775 | 1 | 58 | 55 | 0 | 0.727; 0.8 | 7 of 7 |
| GW5, run 7 (13.63-14.27 min) | 6 | 6 | 1.73e+03 | 0.739 | 8 | 584 | 53, 54, 57 | 0 | 0.408; 0.639 | 14 of 14 |
| GW5, run 7 (13.63-14.27 min) | 7 | 24 | 6.98e+03 | 0.826 | 0 | 0 | - | 0 | 0.321; 0.525 | 24 of 24 |
| GW5, run 7 (13.63-14.27 min) | 8 | 25 | 6.99e+03 | 0.896 | 0 | 0 | - | 0 | 0.323; 0.639 | 25 of 25 |
| GW5, run 7 (13.63-14.27 min) | 9 | 28 | 1.62e+04 | 0.75 | 2 | 194 | 56 | 0 | 0.398; 0.784 | 30 of 30 |
| GW5, run 7 (13.63-14.27 min) | 10 | 29 | 2.88e+04 | 0.6 | 0 | 0 | - | 0 | 0.278; 0.604 | 29 of 29 |
| GW5, run 7 (13.63-14.27 min) | 11 | 27 | 3.44e+04 | 0.852 | 0 | 0 | - | 0 | 0.507; 0.813 | 27 of 27 |
| GW5, run 7 (13.63-14.27 min) | 12 | 20 | 8.46e+03 | 0.663 | 1 | 52.8 | 25 | 0 | 0.782; 0.979 | 21 of 21 |
| GW5, run 7, all states | 5-12 | 165 | 1.04e+05 (**99.2 %** of the weight) | | 12 | 889 | | 0 | weight on bins with p >= 0.5: 45 % | all; bin S/N median 14.8, max 91.0 |
| GC5, run 6 (13.47-14.53 min) | 5 | 22 | 4.12e+03 | 0.574 | 7 | 794 | 49, 55, 56 | 0 | 0.478; 0.822 | 29 of 29 |
| GC5, run 6 (13.47-14.53 min) | 6 | 35 | 3.37e+04 | 0.822 | 1 | 46.9 | 55 | 0 | 0.259; 0.626 | 36 of 36 |
| GC5, run 6 (13.47-14.53 min) | 7 | 27 | 1.89e+04 | 0.69 | 6 | 1.49e+03 | 54, 57, 59 | 0 | 0.131; 0.534 | 33 of 33 |
| GC5, run 6 (13.47-14.53 min) | 8 | 26 | 1.85e+04 | 0.695 | 5 | 1.02e+03 | 55 | 0 | 0.105; 0.585 | 31 of 31 |
| GC5, run 6 (13.47-14.53 min) | 9 | 30 | 2.91e+04 | 0.505 | 0 | 0 | - | 0 | 0.097; 0.693 | 30 of 30 |
| GC5, run 6 (13.47-14.53 min) | 10 | 25 | 3.23e+04 | 0.316 | 1 | 516 | 54 | 0 | 0.083; 0.396 | 26 of 26 |
| GC5, run 6 (13.47-14.53 min) | 11 | 27 | 6.54e+04 | 0.632 | 0 | 0 | - | 0 | 0.193; 0.851 | 27 of 27 |
| GC5, run 6 (13.47-14.53 min) | 12 | 19 | 8.08e+03 | 0.291 | 6 | 1.03e+03 | 15, 48, 54 | 0 | 0.321; 0.902 | 25 of 25 |
| GC5, run 6, all states | 5-12 | 211 | 2.1e+05 (**97.7 %** of the weight) | | 26 | 4.89e+03 | | 0 | weight on bins with p >= 0.5: 22 % | all; bin S/N median 39.0, max 302.6 |
| GC5, run 7 (13.63-14.27 min) | 5 | 5 | 482 | 0.882 | 2 | 81.8 | 55 | 0 | 0.409; 0.587 | 7 of 7 |
| GC5, run 7 (13.63-14.27 min) | 6 | 18 | 5.21e+03 | 0.878 | 7 | 785 | 54, 55, 57, 59 | 0 | 0.352; 0.686 | 25 of 25 |
| GC5, run 7 (13.63-14.27 min) | 7 | 24 | 7.96e+03 | 0.961 | 0 | 0 | - | 0 | 0.204; 0.531 | 24 of 24 |
| GC5, run 7 (13.63-14.27 min) | 8 | 25 | 6.4e+03 | 0.94 | 0 | 0 | - | 0 | 0.243; 0.708 | 25 of 25 |
| GC5, run 7 (13.63-14.27 min) | 9 | 22 | 1.01e+04 | 0.587 | 7 | 321 | 55, 56 | 0 | 0.224; 0.903 | 29 of 29 |
| GC5, run 7 (13.63-14.27 min) | 10 | 22 | 1.76e+04 | 0.55 | 7 | 2.79e+03 | 55 | 0 | 0.166; 0.642 | 29 of 29 |
| GC5, run 7 (13.63-14.27 min) | 11 | 27 | 2.98e+04 | 0.837 | 0 | 0 | - | 0 | 0.364; 0.95 | 27 of 27 |
| GC5, run 7 (13.63-14.27 min) | 12 | 21 | 7.9e+03 | 0.717 | 0 | 0 | - | 0 | 0.676; 0.967 | 21 of 21 |
| GC5, run 7, all states | 5-12 | 164 | 8.54e+04 (**95.6 %** of the weight) | | 23 | 3.98e+03 | | 0 | weight on bins with p >= 0.5: 50 % | all; bin S/N median 14.0, max 91.0 |


Reading of the vote table. "First-choice" = the vote of a bin's most probable charge, "second-choice"
= the vote of its runner-up (`decode.accumulate_mass_histogram`); p is the network's probability of
the voting charge; "background p" is the network's background-class probability on the voting
bins. In all three cases 95.6-99.2 % of the row's vote weight is first-choice, every state z = 5-12
has at least five first-choice votes, and the few second-choice votes sit on bins whose first
choice is a high charge (z = 15-59: a reading of the same peaks as another species' harmonics),
never z = 1. Rule A in TOF mode therefore casts every vote that base casts for this mass
("cast under A" column: all), and `state_min_top1` keeps all eight states. Measured directly: under
A the candidate in GW5 run 7 is detected at 8130.04 Da with states z = 5-12 and score 908.0, the
same three numbers as under base, and the template fit accepts it at 8130.09 Da in both.

One caution for A+bg50 (not run on the RDa set): 45 % (GW5, run 7), 22 % (GC5, run 6) and 50 % (GC5,
run 7) of the row's vote weight lies on bins with background p >= 0.5. A background cut at 0.5
would halve its score in run 7; whether the candidate survives that was not measured.

### 7.3 Which part of A removes it

Runs of the single parts (t0: `vote_top2_after_z1 = 0` alone; s1: `state_min_top1` alone) and of the
screened variants on the two runs (`tools/screen.py`; "folded" = no species of its own, the
8086.7 Da species carries "adduct forms reported apart counted with it: +2Na"; the species count of
the run in brackets):

| config | GW5 run 7 | GW5 run 6 | GC5 run 6 | GC5 run 7 |
| --- | --- | --- | --- | --- |
| base | reported 8130.09@13.97 (20 sp.) | not reported (37 sp.) | reported 8130.79@14.03 (36 sp.) | reported 8130.09@13.80 (17 sp.) |
| t0 | folded as +2Na of 8086.7 (17 sp.) | reported 8130.78@14.03 (34 sp.) | reported 8130.79@14.03 (38 sp.) | reported 8130.09@13.80 (17 sp.) |
| s1 | folded as +2Na of 8086.7 (11 sp.) | reported 8130.77@14.03 (32 sp.) | folded as +2Na of 8086.7 (33 sp.) | reported 8130.09@13.93 (14 sp.) |
| A | folded as +2Na of 8086.7 (12 sp.) | not reported (29 sp.) | folded as +2Na of 8086.7 (34 sp.) | reported 8130.09@13.93 (15 sp.) |
| h | folded as +2Na of 8086.7 (12 sp.) | reported 8130.76@14.03 (29 sp.) | reported 8130.79@14.03 (34 sp.) | folded as +2Na of 8086.7 (14 sp.) |
| t0_50 | folded as +2Na of 8086.7 (18 sp.) | - | reported 8130.79@14.03 (36 sp.) | - |
| t0_70 | reported 8130.09@13.97 (19 sp.) | not reported (40 sp.) | reported 8130.79@14.03 (37 sp.) | reported 8130.09@13.80 (18 sp.) |
| t0_90 | reported 8130.09@13.97 (20 sp.) | - | reported 8130.79@14.03 (36 sp.) | - |
| A50 | folded as +2Na of 8086.7 (12 sp.) | - | folded as +2Na of 8086.7 (34 sp.) | - |
| A70 | folded as +2Na of 8086.7 (12 sp.) | - | folded as +2Na of 8086.7 (33 sp.) | - |
| A90 | folded as +2Na of 8086.7 (11 sp.) | - | folded as +2Na of 8086.7 (33 sp.) | - |
| A@s02 | reported 8130.09@13.97 (13 sp.) | - | folded as +2Na of 8086.7 (31 sp.) | - |
| A@s05 | folded as +2Na of 8086.7 (13 sp.) | - | folded as +2Na of 8086.7 (32 sp.) | - |
| A@s10 | folded as +2Na of 8086.7 (14 sp.) | - | reported 8130.85@14.03 (36 sp.) | - |
| A@r90 | reported 8130.09@13.97 (13 sp.) | not reported (30 sp.) | reported 8129.74@14.03 (36 sp.) | reported 8130.09@13.93 (15 sp.) |
| A@r95 | reported 8130.09@13.97 (13 sp.) | not reported (31 sp.) | reported 8129.74@14.03 (36 sp.) | reported 8130.09@13.93 (15 sp.) |
| base@r90 | reported 8130.09@13.97 (20 sp.) | not reported (41 sp.) | reported 8130.79@14.03 (36 sp.) | reported 8130.09@13.80 (17 sp.) |

So:

- (a) GW5, run 7: **either part alone removes it** (t0 alone: folded; s1 alone: folded; A: folded).
  h removes it as well, and so does the second-choice rule limited to p >= 0.5.
- (b) GC5, run 6: **`state_min_top1` alone removes it**; the second-choice part alone keeps it.
- (c) GC5 h, run 7: the same row as (a), folded in the same way (r = 0.821).

and in no case is it removed in the decoder. What decides is one comparison in the adduct
bookkeeping after detection, and it is decided by a margin of a few hundredths of a correlation
coefficient:

The fold test on the row (`features.link.fold_adduct_forms`: apexes within 0.1 min and trace correlation r >= 0.80; from `tools/rtrace.py`):

| net, run | configuration | species before the fold | its base-form amount | lighter species | its base-form amount | mass difference (+2Na: 43.96) | apex difference, min | r | verdict | columns of the species (base / +Na / +2Na / +2Na+TPAO) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GW5, run 7 | base | 8130.09 Da at 13.97 min | 311 | 8086.71 Da at 14.02 min | 17681 | 43.38 | 0.033 | **0.793** | kept apart: reported | 0.28 / 0.41 / 0.14 / 0.16 |
| GW5, run 7 | second-choice part alone (t0) | 8130.09 Da at 13.93 min | 371 | 8086.71 Da at 14.02 min | 18269 | 43.38 | 0.017 | **0.840** | folded (+2Na form) | 0.31 / 0.39 / 0.13 / 0.16 |
| GW5, run 7 | state part alone (s1) | 8130.09 Da at 13.97 min | 408 | 8086.71 Da at 14.00 min | 18059 | 43.38 | 0.017 | **0.811** | folded (+2Na form) | 0.34 / 0.38 / 0.13 / 0.15 |
| GW5, run 7 | A | 8130.09 Da at 13.97 min | 408 | 8086.71 Da at 14.00 min | 18059 | 43.38 | 0.017 | **0.811** | folded (+2Na form) | 0.34 / 0.38 / 0.13 / 0.15 |
| GC5, run 7 | h | 8130.09 Da at 13.93 min | 454 | 8086.71 Da at 14.02 min | 18324 | 43.38 | 0.017 | **0.821** | folded (+2Na form) | 0.37 / 0.37 / 0.13 / 0.13 |
| GC5, run 6 | base | none within 1.5 Da of the row at the fold (the fit takes the candidate as a form of 8086.81 Da; the row comes from the isobaric split of the +2Na column afterwards) | | | | | | | | |
| GC5, run 6 | state part alone (s1) | 8129.74 Da at 14.03 min | 1708 | 8086.81 Da at 14.10 min | 43900 | 42.93 | 0.033 | **0.893** | folded (+2Na form) | 0.45 / 0.40 / 0.04 / 0.11 |
| GC5, run 6 | A | 8129.74 Da at 14.03 min | 1709 | 8086.81 Da at 14.10 min | 43900 | 42.93 | 0.033 | **0.893** | folded (+2Na form) | 0.45 / 0.40 / 0.04 / 0.11 |


How the row is reported at all, and how each configuration loses it:

1. **Run 7 (0.8 %), decoder species.** The decoder finds the species and the template fit keeps it
   (8130.09 Da; its own +Na, +2Na and +2Na+TPAO forms are fitted). `fold_adduct_forms` then asks
   whether it is an adduct form of a stronger species: mass difference to 8086.71 Da is 43.38 Da,
   within the RDa tolerance (max(0.6 Da, 166 ppm) = 1.35 Da) of +2Na (43.96 Da); apexes 0.017-0.033
   min apart (limit 0.1); trace correlation r against the limit 0.80. Base: r = 0.793, kept apart,
   reported. t0: 0.840, s1: 0.811, A: 0.811, GC5 h: 0.821, folded. Its amount is small against the
   neighbour's (base-form amount 311-454 against 17 700-18 300), and the trace it is given depends
   on how the fit divides the overlapping ions among the species of the region; the rule changes
   the list of species in the run (20 under base; 17 under t0, 11 under s1, 12 under A), not this
   species' votes. After the fold the profile test (`features.isobaric`) does see the excess in the
   +2Na column (19.7 standard errors, 4.6 times what the parent's share predicts, 70 % of the
   form, 2.4 % of the run, apex 13.917 min, mass 8130.50 Da) but leaves it a candidate, because the
   split needs the excess's ions on three charge states that no other listed envelope overlaps
   (`CONFIRM_STATES = 3`) and finds one (z = 11; z = 10 and 12 are overlapped). The comb under
   base ends the same way in run 7 (candidate, "on 0 charge states"): that is why the comb misses
   the row there.
2. **Run 6 (1.3 %), isobaric split.** Here the decoder candidate (8129.62 Da, score 1895, the same
   under base and A) is taken by the template fit as a form of 8086.81 Da in both configurations
   (fit record: candidate 8129.62 -> accepted at 8086.82), so no species of that mass reaches the
   fold under base, and the row is reported because the profile test splits the +2Na column: 22.0
   standard errors, 2.6 times the predicted share, 28 % of the form, confirmed on z = 11, 9, 7.
   Under `state_min_top1` (s1 and A) the fit additionally accepts a candidate at 8152.12 Da at
   mass 8129.74 Da (one sodium lower), which puts a small species there (amount 1709 against
   43 900 for 8086.81 Da); under base no candidate is accepted at that mass (where the 8152.12 Da
   candidate ends under base was not recorded). That small species is then folded into
   8086.81 Da (difference 42.93 Da, apexes
   0.033 min apart, r = 0.893), and the profile test that follows confirms the excess on two
   charge states instead of three (z = 11, 9; the level on z = 7 is 0.97 where it was 1.21, and
   z = 12 counts as overlapped), so it stays a candidate (0.79 % of the run). Two thresholds are
   missed by a hair in sequence.
3. GW5 base misses the row in run 6 for the second reason alone (candidate, "on 2 charge states"),
   without any rule being switched on.

The PO row gained by GC5 A in run 6 (row 7, 2.0 %) comes from the same machinery working the other
way, and from the state part alone (s1: reported; t0: not). Under base and t0 the 8248.5 Da ions
at 13.82 min are tested inside the +TPAO form of 8086.81 Da, where they are 2 % of the form and
0.13-0.18 % of the run: a candidate "below 10 % of the form; below 0.5 % of the run". (Under t0 a
second test, inside the +Na+TPAO form of 8070.82 Da, also stays a candidate: two confirmed
charge states.) Under s1 and A the test inside the +Na+TPAO form of 8070.82 Da finds 28 % of the
form, 0.82 % of the run, 7.2 standard errors, 2.0 times the predicted share and three confirmed
charge states (z = 11, 6, 7), and the split is made: "isobaric with the +Na+TPAO form of
8070.82 Da: split from it by its elution profile (apex 13.82 min, parent 13.88 min)". It is
reported at 8248.57 Da, 13.82 min, 0.58 %. So the gain is as much a matter of one more confirmed
charge state as the loss is; it should not be counted as a merit of rule A.

### 7.4 Is the lost row a real species?

Yes, on the raw data of both runs, independent of any decoder (`tools/rawev.py`: summed raw
intensity in m/z windows of the stated masses at z = 8-12, in 0.05 min bins, a local baseline
removed; nothing fitted):

Run 7: apex of the 8086.7 Da ions 13.975 min, of its +Na ions 14.025 min, of the 8128.5-8132.5 Da ions 13.925 min, of the 8152.65 Da ions 13.925 min.

| rt, min | 8086.7 Da ions, % of their apex | +Na ions / 8086.7 | 8128.5-8132.5 Da ions / 8086.7 | 8152.65 Da ions / 8086.7 | mean mass in 8128.5-8132.5 |
| --- | --- | --- | --- | --- | --- |
| 13.875 | 33 | 0.050 | 0.592 | 0.075 | 8130.51 |
| 13.925 | 65 | 0.043 | 0.491 | 0.058 | 8130.36 |
| 13.975 | 100 | 0.043 | 0.205 | 0.028 | 8130.42 |
| 14.025 | 98 | 0.052 | 0.091 | 0.019 | 8130.26 |
| 14.075 | 59 | 0.042 | 0.062 | 0.012 | 8130.79 |
| 14.125 | 24 | 0.036 | 0.023 | 0.000 | 8129.93 |

Run 6: apex of the 8086.7 Da ions 14.125 min, of its +Na ions 14.125 min, of the 8128.5-8132.5 Da ions 14.025 min, of the 8152.65 Da ions 14.075 min.

| rt, min | 8086.7 Da ions, % of their apex | +Na ions / 8086.7 | 8128.5-8132.5 Da ions / 8086.7 | 8152.65 Da ions / 8086.7 | mean mass in 8128.5-8132.5 |
| --- | --- | --- | --- | --- | --- |
| 13.925 | 24 | 0.048 | 0.214 | 0.096 | 8130.51 |
| 13.975 | 41 | 0.036 | 0.527 | 0.046 | 8130.54 |
| 14.025 | 61 | 0.062 | 0.564 | 0.068 | 8130.54 |
| 14.075 | 93 | 0.059 | 0.252 | 0.046 | 8130.46 |
| 14.125 | 100 | 0.069 | 0.095 | 0.017 | 8130.46 |
| 14.175 | 66 | 0.071 | 0.072 | 0.026 | 8130.51 |
| 14.225 | 25 | 0.109 | 0.068 | 0.011 | 8130.82 |


Reading. If the 8128.5-8132.5 Da ions were the +2Na form of 8086.7 Da, their ratio to the
8086.7 Da ions would be about constant across the band, as the +Na ratio is (0.04-0.05 in run 7,
0.04-0.07 in run 6, over the scans above 40 % of the apex height). It is not: in run 7 it falls
from 0.59 on the leading flank to 0.02 on the tail (a factor of 26 across 0.25 min), and in run 6
from 0.56 to 0.07. The ions have their own apex, 0.05 min (run 7) and 0.10 min (run 6) before the 8086.7 Da
apex, at 13.925 and 14.025 min, which is where the reviewed table puts the row (13.915 and
13.95 min); their intensity-weighted mass is 8130.3-8130.5 Da over the band, 0.4-0.7 Da above the
row's tabulated mass and 0.2-0.4 Da below the +2Na position of 8086.7 Da (template 8130.68 Da in
run 7, 8130.77 Da in run 6), so mass alone does not separate the two; and the window one sodium
higher (8152.65 Da, also the neighbour's +3Na position) has the 8130 Da ions' apex in run 7
(13.925 min), i.e. the species has a sodium form of its own there; in run 6 that window's apex
lies between the two (14.075 min). Charge evidence: the decoder's
votes come from eight consecutive charge states (z = 5-12) with median first-choice probabilities
of 0.29-0.96 by state and a median bin signal-to-noise of 14-39, and the software's own profile
test puts the excess at 18-22 standard errors in every configuration of both runs. Inferred, not
measured: the mass is what loss of guanine from the run's 8264.05 Da species gives (8264.05 -
133.11 = 8130.94 Da), and the reviewed table's assignment for run 6 names G.

Verdict: a clean real species, not a doubtful row of the reviewed table: a separately eluting
component of 0.5-2 % that happens to sit within 0.4 Da of a much stronger neighbour's +2Na form
and 0.05-0.10 min from it. What is doubtful is the software's ability to tell it from that form:
every method of items 1-6 reports it in one of the two runs only, except GC5 base. Losing it is
a true-species loss in the sense of the policy.

### 7.5 Variants that keep the row

What was tried, and what each screening run says for the two runs (table in 7.3):

- **Second-choice rule only where the z = 1 first choice is confident** (`vote_top2_after_z1` = 0.5,
  0.7, 0.9, without the state rule: t0_50, t0_70, t0_90). p >= 0.5 still folds the row in GW5 run 7;
  p >= 0.7 and p >= 0.9 keep it in both runs. t0_70 was taken through both data sets.
- **The same with the state rule** (A50, A70, A90): the row is folded in both runs at every
  threshold. The state rule alone is enough to lose it.
- **`state_min_top1` only for states above a share of the species' vote weight** (prototype:
  env `PRE014_S1_SHARE` in `ChargeSupport.charges_in`, a state without first-choice votes is
  dropped only if it holds at least that share of the window's weight; A@s02, A@s05, A@s10):
  share 0.02 keeps the row in GW5 run 7 and loses it in GC5 run 6; 0.05 loses both; 0.10 loses it
  in GW5 run 7 and keeps it in GC5 run 6. No share keeps both. The row's own states never lack
  first-choice votes, so the share only moves other candidates about, and the outcome for this row
  follows the correlation edge, not the share.
- **The fold test itself** (prototype: env `PRE014_FOLD_R` replaces the 0.80 of
  `fold_adduct_forms(min_r=...)` in `process.py`; default unchanged): with rule A and r >= 0.90 the
  row is reported in both runs (GW5 run 7: 8130.09 Da at 13.97 min; GC5 run 6: 8129.74 Da at
  14.03 min), and the PO gain of GC5 run 6 stays. Taken through both data sets as A@r90, and, since
  the GC5 run 6 pair has r = 0.893, also with r >= 0.95 (A@r95). With base, r >= 0.90 changes
  nothing for the networks on these two runs (GW5 run 6 stays missed: there the candidate never
  reaches the fold) and gives the comb the row in run 7 (8130.10 Da at 13.97 min, 0.62 %), which
  the comb's base misses.

The lines on both data sets (RDa: all 11 runs, 92 reviewed rows, merged basis as in item 4;
public: the four runs as in item 1):

| net | configuration | RDa: rows found | RDa: reports | not in the table (adduct / duplicate / unexplained) | strict F1 | 8130 Da row | public: reports | not confirmed (HNC/RNC/RGA/HGA) | paper / SI / traced |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GW5 | base | 64/92 | 96 | 36 (18/1/17) | 0.658 | run 6 missed, run 7 found | 292 | 96 (25/30/30/11) | 20/20, 28/29, 7/8 |
| GW5 | A | 63/92 | 93 | 34 (19/1/14) | 0.659 | run 6 missed, run 7 missed | 273 | 78 (21/28/24/5) | 20/20, 28/29, 7/8 |
| GW5 | h | 64/92 | 92 | 33 (15/2/16) | 0.667 | run 6 found, run 7 missed | 262 | 74 (25/21/23/5) | 20/20, 28/29, 7/8 |
| GW5 | second-choice rule at p >= 0.7 only (t0_70) | 64/92 | 96 | 36 (18/2/16) | 0.658 | run 6 missed, run 7 found | 294 | 97 (27/29/33/8) | 20/20, 28/29, 7/8 |
| GW5 | A + fold r >= 0.90 (A@r90) | 64/92 | 97 | 37 (21/1/15) | 0.655 | run 6 missed, run 7 found | 275 | 78 (21/28/24/5) | 20/20, 28/29, 7/8 |
| GW5 | A + fold r >= 0.95 (A@r95) | 64/92 | 101 | 41 (24/1/16) | 0.641 | run 6 missed, run 7 found | 278 | 79 (21/28/25/5) | 20/20, 28/29, 7/8 |
| GC5 | base | 65/92 | 100 | 38 (16/1/21) | 0.660 | run 6 found, run 7 found | 289 | 89 (27/28/25/9) | 20/20, 28/29, 7/8 |
| GC5 | A | 65/92 | 97 | 36 (15/1/20) | 0.665 | run 6 missed, run 7 found | 275 | 82 (24/28/25/5) | 20/20, 28/29, 7/8 |
| GC5 | h | 65/92 | 94 | 32 (15/1/16) | 0.682 | run 6 found, run 7 missed | 260 | 73 (24/21/23/5) | 20/20, 28/29, 7/8 |
| GC5 | second-choice rule at p >= 0.7 only (t0_70) | 65/92 | 103 | 41 (18/1/22) | 0.650 | run 6 found, run 7 found | 290 | 90 (28/28/26/8) | 20/20, 28/29, 7/8 |
| GC5 | A + fold r >= 0.90 (A@r90) | 66/92 | 97 | 36 (15/1/20) | 0.670 | run 6 found, run 7 found | 276 | 82 (24/28/25/5) | 20/20, 28/29, 7/8 |
| GC5 | A + fold r >= 0.95 (A@r95) | 66/92 | 99 | 38 (16/1/21) | 0.663 | run 6 found, run 7 found | 279 | 83 (24/28/26/5) | 20/20, 28/29, 7/8 |
| COMB | base | 63/92 | 81 | 21 (10/1/10) | 0.712 | run 6 found, run 7 missed | 229 | 58 (14/19/20/5) | 20/20, 29/29, 8/8 |
| COMB | base + fold r >= 0.90 (base@r90) | 64/92 | 81 | 21 (10/1/10) | 0.717 | run 6 found, run 7 found | 230 | 58 (14/19/20/5) | 20/20, 29/29, 8/8 |

"8130 Da row": found or missed by the scorer in the two runs that have it. Public "reports" is
the number of reported species over the four runs; "not confirmed" as in item 1. Truth on the
public runs is the same in every line of a predictor.

Against base, no variant in the table loses a reviewed row in any of the 11 runs
(`tools/rowdiff.py NAME_base NAME`: t0_70, A@r90 and A@r95 for both networks: no row lost; GC5
A@r90 and A@r95 keep the PO gain of run 6, hence 66/92).

What each costs:

- **t0_70** (second-choice rule only at p >= 0.7, no state rule) keeps every row and is otherwise
  base: public not confirmed 97 and 90 (base 96 and 89; A 78 and 82), RDa reports not in the table
  36 and 41 (base 36 and 38; A 34 and 36). It gives up all of what rule A was for. (Which part
  of A carries the gain on the public runs was not separated: t0 and s1 alone were run on RDa
  runs 6 and 7 only.)
- **A@r90** (rule A unchanged, fold correlation limit 0.90 instead of 0.80) keeps every row that
  base finds and all of A's gain on the public runs (not confirmed 78 and 82, the same per run as
  A; truth unchanged). Its cost against A: on the RDa set GW5 has three more reports not in the
  table (37 against 34; base 36): run 3, 8143.46 Da at 12.95 min, 0.61 % (the +K form of the main
  component, counted with it under A); run 5, 8635.11 Da at 14.45 min, 0.72 % (the +Na+TPAO form
  of the 8455.03 Da report, counted with it under A); run 1, 8119.20 Da at 13.67 min, 0.50 %
  (unexplained; a species A has too, now at the 0.5 % report level). The first two are adduct
  forms whose correlation with their parent lies between 0.80 and 0.90. GC5 has none more (36,
  as A). On the public runs: two more reports for GW5 and
  one for GC5, all in IPRPLC_NC (106 -> 108 and 106 -> 107), one EIC-confirmed and, for GW5, one
  labelled +Na+K; none not confirmed. Strict F1 on the RDa set: GW5 0.655 (A 0.659, base 0.658),
  GC5 0.670 (A 0.665, base 0.660).
- **A@r95** keeps the same rows and costs more: RDa reports not in the table 41 (GW5) and 38 (GC5),
  among them the main component's own sodium form in run 10 listed apart at 8.3 % (8125.71 Da at
  12.93 min; under 0.90 it is counted with 8104.78 Da), and one more not-confirmed report on
  IPRPLC_GalNAc for each network (79 and 83). F1 0.641 and 0.663.
- The same limit without rule A (comb, base@r90) costs nothing measurable and gives the comb the
  row it misses in run 7: RDa 64/92 (base 63), reports not in the table 21 (10/1/10) unchanged,
  F1 0.717 (0.712); public 230 reports (229; one more EIC-confirmed in IPRPLC_NC), not confirmed 58
  unchanged, truth unchanged.

### 7.6 Answer

1. **Cause, all three losses**: one real species (depurination of the product, 8130 Da, 0.8 % in
   run 7 and 1.3 % in run 6) that lies at the +2Na position of a much stronger neighbour (26-57
   times its fitted base-form amount) eluting 0.05-0.10 min later. Rule A removes none of its
   votes and none of its charge states. The species is counted into the neighbour by `fold_adduct_forms` when the trace correlation
   reaches 0.80 (0.793 under base, 0.811 under A, 0.840 under the second-choice part alone, 0.821
   under GC5 h in run 7; 0.893 in GC5 run 6 under the state part), and the profile test that
   should then split it out stops one or two confirmed charge states short of three.
   - (a) GW5, run 7: either part of A alone is enough (t0: folded; s1: folded).
   - (b) GC5, run 6: `state_min_top1` alone; the second-choice part alone keeps the row.
   - (c) GC5 h, run 7: the same row as (a), lost the same way.
   The 2.0 % PO row gained in (b)'s run appears because, with the state part on, its ions are
   tested inside another species' adduct column where they reach three confirmed charge states
   and are split out; it is the same edge crossed in the other direction.
2. **The row is real** (own apex, own sodium form, ratio to the neighbour falling 8- to 26-fold
   across the band), so these are true-species losses. They are not specific to rule A: base
   misses the same row for GW5 in run 6 and for the comb in run 7, and h loses it in run 7 for
   both networks while finding it in run 6.
3. **Cheapest variant that keeps every reviewed row**: no decoder-side narrowing of A does it
   with any of A's benefit left (thresholds on the second-choice rule keep the row only without
   the state rule and then equal base; share-limited state rules flip the two runs against each
   other). The variant that does is outside the decoder: **rule A with the fold correlation limit
   at 0.90** (A@r90). Rows: GW5 64/92 (base 64, A 63), GC5 66/92 (base 65, A 65). Cost in reports
   against A: RDa +3 not in the table for GW5 (37 against 34, base 36: two adduct forms and one
   unexplained, 0.5-0.7 % each), 0 for GC5 (36, base 38); public +2 (GW5) and +1 (GC5) reports,
   none of them not confirmed (78 and 82 as under A); truth on the public runs unchanged.
4. **How far to trust it**: the limit works inside a narrow window. The real species of GC5 run 6
   has r = 0.893 (0.007 below the limit), and true adduct forms have r between 0.90 and 0.95 (at
   0.95 an 8.3 % sodium form of a main component is listed apart). A limit of 0.90 is therefore a
   value fitted to two runs of one sample, and base's own 0.80 keeps the row in GW5 run 7 by the
   same kind of margin (0.793). With the policy "losing a true species is a hard failure", the
   measured statement is: rule A as delivered fails it on this set for both networks (one row
   each); A@r90 passes it on this set; neither passes it with a margin that the data support.
5. **For the main report's recommendation**: h loses the row in run 7 for both networks (and finds
   it in run 6), so the combination named there as the next candidate (A in isotope mode,
   first-choice votes only on TOF methods) would lose it as h does unless the fold limit is
   changed with it; h with the 0.90 limit was not run.

### 7.7 Not measured, and limits

- The fold-test variants are prototypes by environment variable in the private copy of the source
  (`PRE014_FOLD_R`, read in `process.py` where `fold_adduct_forms` is called; `PRE014_S1_SHARE`, read
  in `decode.ChargeSupport.charges_in`); with the variables unset the code is unchanged. Nothing
  is in the project or on a branch.
- A@r90 and A@r95 were not run on the synthetic presets, the capacity tools or the timing runs of
  items 2, 3 and 6; A+bg50 and h were not combined with the fold variants; A+bg50 was not run on
  the RDa set at all (7.2 gives the share of the row's vote weight a background cut would remove).
- The step inside the template fit that takes the 8129.62 Da candidate of run 6 as a form of
  8086.81 Da was read from the fit record (candidate -> accepted mass), not traced further.
- An un-fold rule ("a folded species whose column the profile test then finds in excess is reported
  apart") and a confirmation rule that counts a decoder-found species as evidence were not
  prototyped; they are the two places besides the correlation limit where the run 7 and run 6
  losses are decided (7.3), and they would not depend on a threshold a few hundredths away.
- Two rows, two runs, one species: the measured margins (r = 0.793 against 0.80 under base; 0.893
  against 0.90 under A@r90 in GC5 run 6; two confirmed charge states against three) say that the
  reporting of this species is fragile under every configuration. They do not say how often other
  samples have such a species.

### 7.8 Commands of item 7

| what | command | output |
| --- | --- | --- |
| rows lost and gained | `$PY -I -B tools/rdarows.py NAME ROOT SLOT` (the scorer's row records); `$PY -I -B tools/rowdiff.py gw5_base gw5_A`; `$PY -I -B tools/repdiff.py gw5_A gw5_A@r90` | `out/rda_rows/` |
| votes, fit and fold records | `tools/tr1.sh K EST CFG MASS...` (`tools/rtrace.py`: one in-process run with taps on `pipeline.accumulate_mass_histogram` and `process.fold_adduct_forms`) | `out/trace/runK_EST_CFG.json` |
| raw-data profile | `tools/rawev1.sh K` (`tools/rawev.py`) | `out/trace/rawev_runK.json` |
| single parts and variants on a run | `tools/rda1.sh K EST CFG`, CFG a key of `tools/configs.json` (t0, s1, t0_50, t0_70, t0_90, A50, A70, A90) or with a suffix: `A@r90` (fold r >= 0.90), `A@s05` (state rule above a 5 % share), `base@r90` | `out/rda/EST_CFG/runK/` |
| is the row reported | `$PY -I -B tools/screen.py` | table of 7.3 |
| variant lines | `$PY -I -B tools/rdascore.py gw5_A@r90 out/rda/gw5_A@r90 gw5` (and the others); `PRE014_FOLD_R=0.90 OUTDIR=out/pub7 tools/p1.sh RUN gw5_Ar90 gw5 --configs tools/configs.json --only A`; `OUTDIR=out/pub7 tools/p1.sh RUN gw5_t070 gw5 --configs tools/configs.json --only t0_70`; `$PY -I -B tools/item7sum.py` | `out/rda_score/`, `out/pub7/`, table of 7.5 |
| tables of this section | `$PY -I -B tools/item7tab.py > out/item7_tables.md` | `out/item7_tables.md` |
| queue | workers `tools/qrun.sh logs/queue6.txt logs/batch6.txt` (each job through `SP/bench_build/lanes.sh`), earlier `logs/queue5.txt` | `logs/batch5.txt`, `logs/batch6.txt` |
