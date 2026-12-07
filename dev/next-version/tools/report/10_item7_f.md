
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
