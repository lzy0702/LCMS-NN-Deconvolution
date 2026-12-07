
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

