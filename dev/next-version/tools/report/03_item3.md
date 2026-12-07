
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

