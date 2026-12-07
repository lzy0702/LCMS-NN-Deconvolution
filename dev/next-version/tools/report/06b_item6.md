
- **Neither rule costs run time.** A is 14-23 % faster than base (ratios 0.86, 0.86, 0.85, 0.77), h
  4-17 % faster (0.94, 0.87, 0.96, 0.83): the extra pass of the isotope reader over each region costs
  less than the candidates the rule removes save downstream. The spread of the three runs of one
  configuration is up to 8 s (IPHILIC_GalNAc GW5 base 39.6-47.5 s; IPRPLC_GalNAc GC5 base 52.6-61.6 s),
  so differences of a few seconds between A and h on the HILIC run are inside the noise; base against
  A is outside it on the RPLC run for both networks (every A run faster than every base run).
- The species counts per configuration are those of item 1's runs (reported 87 / 80 / 74 for GW5 and
  84 / 81 / 75 for GC5 on IPRPLC_GalNAc), a check that the timed configurations are the ones meant.
- Not timed: A+bg50, a TOF run, and the cost split by stage (`process_run` reports only its total).
