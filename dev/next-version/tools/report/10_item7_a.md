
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

