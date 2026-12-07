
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

