
## Item 2. Synthetic runs: precision and detectable recall by abundance band

`benchmark_synth.make_run` / `_score` (as dx-decoder's `dxsynth.py`), seeds 1000-1003 pooled, merged
scoring; oligo_iprp, oligo_iprp_centroid and oligo_rda are TOF presets (isotope veto and reader
inactive: A = second-choice and first-choice-state rules, h = first-choice votes only),
oligo_orbitrap is the isotope-mode preset. "earlier" is dx-decoder's `out_synth` (TOF presets) and
dx-verify's `syn_orb_*` (oligo_orbitrap); every cell that existed agrees (base and A, all four
presets, both networks and the comb where it was run).

