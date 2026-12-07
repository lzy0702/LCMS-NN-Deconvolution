# Next version: work in development

**Status: in development, paused on 2026-12-07. Nothing in this directory is part of the
package.** `src/` on this branch is 0.1.3 plus the training-code changes; it does not contain the
prototypes below. What was decided for the next version is in `docs/changes.md`, "Decided, not
released".

The next version is to bring, together: the fix for species folded into a stronger neighbour's
adduct form, the decoder rule for network predictors (once that fix passes), peptide support, one
intensity type for the Thermo and mzML readers, and retrained networks.

## What is here

| path | what | state |
| --- | --- | --- |
| `prototype.diff` | the prototypes as a diff against `src/lcmsdeconv` of 0.1.3 (commit cc41c38); applies to this branch with `git apply dev/next-version/prototype.diff` | scratch code, switched by environment variables and private settings, defaults unchanged; not reviewed, no tests |
| `tools/` | the scripts that ran the measurements and built the tables | written for one machine's scratch directory (`$SP`, `$UPLOADS`); a record, not runnable as they are |
| `reports/REPORT.md` | the measurements, items 1-7, with commands | items 1-6 spot-checked, item 7 checked against the score and trace files |
| `reports/item8_screen_unreviewed.md` | item 8, step 1: the two runs that hold the lost species, with the fold/split prototypes | not reviewed |
| `reports/rda_score/`, `reports/*.md` | scores and summary tables behind the report | as the report |
| `reports/logs/` | which jobs ran and with which settings | 58 of item 8's 63 queued jobs finished; their raw outputs are not kept here |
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

## Decisions of 2026-12-07 on the public data (recorded, no work started)

- **Peptide data**: the 37 full-profile Agilent runs (`MAA-01-NNN_MS_<date>`, converted from
  Zenodo 15198131) are the main peptide data for development and scoring. The other converted
  files (the smaller Agilent runs, the centroided Waters and Mendeley runs) are secondary.
- **siRNA product reported about 19 Da low** (Zenodo 18592075, `public_oligonucleotide_data.md`):
  the cause is to be found and the defect fixed in the next version. Not diagnosed. One thing
  seen in the 0.1.3 output, not followed up: at 36.8 min the 7644.67 Da species has a fitted +Na
  form at 7666.66 Da holding 0.86 of the parent's amount, so the product's signal may have been
  placed on the sodium column of a base 19 Da below it; the report at 19.4 min (7643.61 Da) has a
  +2K form holding 0.60.
- **Paper and deposit must be shown to correspond** before the 2D-LC runs are used as reference
  data. Done so far, from the numbers already read: the area percentages of the siRNA run's UV
  peak table in the `.cdf` agree with Table S8 of the supporting information (main peak 64.98
  against 65.17 %, second-dimension product 29.93 against 30.01 %, the smaller peaks within
  0.01 %), and the apex times of the MS peaks agree with Tables S7 and S9 (18.75 and 36.81 min;
  14.19 against 14.27 and 31.21 min). Not done: absolute UV areas, the ASO run's table row by
  row (its PO and DA peaks differ in area share from Table S6), the acquisition settings against
  the paper's experimental section, and the masses against the theoretical values from the
  sequences.
- Work stays paused until the user resumes it.
