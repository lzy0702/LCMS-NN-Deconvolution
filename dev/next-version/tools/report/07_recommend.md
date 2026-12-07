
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
