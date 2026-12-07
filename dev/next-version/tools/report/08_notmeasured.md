
## Not measured, and why

- **A+bg50 on the RDa runs** (item 4 asked for base, A and h). Its effect on a reviewed TOF data set is
  unknown; this is the reason it is not the recommendation.
- **Base on RDa runs 3 to 11 with this directory's code**: the validation's stored results were used;
  identity was checked on runs 1 and 2 for both networks only.
- **The capacity tools under the decoder rules, in the tools' own sense**: they cannot be, they score
  the network alone (item 3). The rule estimators are an addition and model A and h, not bg50.
  `synth_env.py` was not run.
- **A zero-signal rule with a threshold above zero scans** (fewer than 2 or 3 scans with signal): only
  the number of reports it would remove was counted, not whether a true species would be lost.
- **The comb with h or bg50**: both act on a network's output.
- **Timing of A+bg50**, and timing on a TOF run: item 6 asked for A and h on one RPLC and one HILIC
  run (both Orbitrap, isotope mode, where the reader pass is paid).
- Whether the three "real, unconfirmable" network-only reports that h removes per network (item 1) are
  real: no reference exists for them.

## Disagreements with earlier numbers

None in any count: every earlier number that was re-measured came out the same (public runs base, A,
h per run and report for report; synthetic base and A per preset and band; RDa base on the two runs
rerun; the capacity table of `bars8.md`). Two earlier statements need a qualifier:

1. "Singly charged background among network-only reports: 9 -> 1 and 6 -> 1 under A" holds for the measure
   stage's class; under dx-class's classifier the same reports are 15 -> 2 and 11 -> 4 (item 1).
2. The verifier's list of zero-signal copies includes GC5-A 5269.21 Da at 26.00 min (IPRPLC_NC); its
   main state has signal in one scan of 13, so a rule that asks for no scan at all keeps it (item 5).

And one result that was not known before: mode h lowers precision on the isotope-mode synthetic
preset (item 2), and on real isotope-resolved envelopes it hands the decoder the isotope reader's
reading, wrong votes included, where A hands it silence (item 3).
