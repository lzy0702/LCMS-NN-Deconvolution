
The rule as prototyped (`process.no_signal_species` in the private copy, off by default): for each
species, the main state is the charge with the largest share; its m/z is (M - z x 1.00728)/z in
negative mode; the species is dropped when none of the scans within +-0.25 min of its apex holds a
point within 1.2/z Th of that m/z, provided at least 3 scans lie in the window and the m/z is inside
the scan range. On thresholded Thermo profile data "a point" is any stored point. On data with a noise
floor everywhere (synthetic, Waters) that test rarely fires, so the synthetic runs were also counted
with "a point above 3 sigma of the scan's noise estimate".

- Public runs: the rule removes **0 to 3 reports per method and configuration** (comb base 0, comb A 1;
  GW5 base 2, A 3, h 0, A+bg50 2; GC5 base 3, A 0, h 0, A+bg50 0), every one of them a report not
  confirmed, and **no paper, SI or traced species is lost** anywhere. The verifier's examples are
  among them (IPRPLC_NC 4841.99 Da at 26.00 and 26.54 min, 5565.07 Da at 26.46 min).
- The verifier's GC5-A example, 5269.21 Da at 26.00 min in IPRPLC_NC, is **not** removed: its main
  state (z = 4) has signal in 1 of 13 scans, not in none. Counting the reports not confirmed by scans
  with signal at the main state (0 / 1 / 2 / 3 or more): GW5 base 2/1/4/89, A 3/0/0/75, h 0/1/1/72,
  A+bg50 2/0/0/65; GC5 base 3/1/2/83, A 0/3/1/78, h 0/1/1/71, A+bg50 0/1/0/75; comb base 0/0/0/58, comb A
  1/1/1/69. A rule "fewer than 2 (or 3) scans" would remove those too; whether it loses a true species was
  not measured (the per-species scan counts of the true species were not stored).
- Synthetic runs (table above): 0 to 2 reports dropped per preset, predictor and configuration, the
  same with either test, none of them a matched true species.

The rule is safe on everything measured and small: it is a clean-up of at most three reports per
configuration over four runs, not a substitute for a decoder rule.

