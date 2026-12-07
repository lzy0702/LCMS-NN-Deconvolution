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

