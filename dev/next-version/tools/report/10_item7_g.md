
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
