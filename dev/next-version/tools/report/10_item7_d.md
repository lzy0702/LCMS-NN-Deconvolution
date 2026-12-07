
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

