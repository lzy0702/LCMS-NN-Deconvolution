# SMI timing (wall clock, UTC)
Allowed sample knowledge: component sequences/chemistry (no literature result or impurity tables, no software results).
Thermo NC: dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC, full PS (15 PS), 5'-OH/3'-OH. GalNAc mix: NC + GalNAc conjugate (FLP; conjugate mass +1631.73 avg given by sample docs).

| run | start | end | notes |
|---|---|---|---|
| rpnc | 05:18:40 | 05:24:12 | 35 species, forms and 8 unassigned; 11 tool calls |
| rpga | 05:24:30 | 05:26:20 | 21 rows (9 confident species, 4 weak, 4 unassigned); 4 tool calls |
| hinc | 05:26:30 | 05:28:56 | 30 rows (26 assigned, 3 unassigned); 4 tool calls |
| higa | 05:29:10 | 05:30:35 | 10 rows (8 assigned, 2 unassigned); 4 tool calls |
| aso | 05:30:50 | 05:33:36 | 21 rows (15 assigned, 6 unassigned) incl. 2D; 3 tool calls |
| sirna | 05:33:50 | 05:37:39 | 25 rows (18 assigned by mass difference, 7 unassigned), no sequence used; 4 tool calls |
| let7 | 05:44:40 | 05:52:00 | 77 rows (68 assigned: Um21 product, U21, n+1 G, 3'-cP/3'-p and 5'-OH/5'-p truncation ladders, base loss, dimers, Co/Ni/Na/TEA forms; 9 unassigned); centroid summing added to the tools first (~4 min); note: 10 rows of the truth file were glimpsed before starting (fragment kinds), see report | 10 tool calls |
| d3wrm | 05:52:04 | 05:57:05 | 35 rows in 5 windows (98.0-99.0, 112.0-113.0, 126.5-127.2, 216.75-217.4, 221.35-222.0): 26 assigned to T1 digest products of the construct (isomeric loci listed), 9 unassigned or uncertain; read 92 s; digest table built from the sequence first | 9 tool calls |
| d5 (bnt, epo, cluc) | 05:57:05 | 06:02:12 | bnt 17 rows (5 assigned to the R4 digest of the BNT162b2 sequence, 4 uncertain, 8 unassigned; main 19 min peak of large unresolved products not read); epo 15 rows (9 by composition only, U = mo5U, consistent -1.3 to -1.6 ppm; no sequence); cluc 14 masses, none assignable without the sequence; reads 19 s | 7 tool calls |
| d6 (3 pilots) | 06:02:12 | 06:04:37 | 18 masses in one window per run (ile 7, nist 2, hdv 9); no sequences or modification lists, so only 4 uncertain compositions and 4 Na forms; reads 63 s | 5 tool calls |
| pep (3 runs) | 06:11:36 | 06:26:28 | 80 rows in 13 windows: barstar 053 (7 windows, 33 rows: target at +1.7 ppm, -H2O, +Na, +2O, 8 deletions, tBu/Fmoc-retained forms, b-ions, a C-terminal piece, a PEG contaminant series), GLP-1 017 (3 windows, 22: target at -0.0 ppm, 6 single and 3 double deletions, +Na, -NH3), MYC 027 (3 windows, 23: target at +3.3 ppm, -H2O, +Na, +tBu, deletions, b[1-16/18/19], the dimer, Ac-capped C-terminal pieces); 3 file reads ~5 min of it | 12 tool calls |
- pep start moved from 06:04:37 to 06:11:36: 06:04-06:11:36 went to D3 scoring, not to the peptide reading.
