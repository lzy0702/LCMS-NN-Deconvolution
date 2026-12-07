## Item 1. Four public runs, merged scoring (pre014 runs, private src)

| net | config | not confirmed (HNC/RNC/RGA/HGA) | network-only | singly charged background (network-only; all) | EIC-confirmed others | reported | paper | SI | traced | missed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GW5 | base | **96** (25/30/30/11) | 43 | 9; 9 | 135 | 292 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GW5 | A | **78** (21/28/24/5) | 25 | 1; 1 | 133 | 273 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GW5 | h | **74** (25/21/23/5) | 20 | 1; 1 | 129 | 262 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GW5 | Abg50 | **67** (18/26/19/4) | 19 | 1; 1 | 129 | 257 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GC5 | base | **89** (27/28/25/9) | 35 | 6; 6 | 138 | 289 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GC5 | A | **82** (24/28/25/5) | 29 | 1; 1 | 132 | 275 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GC5 | h | **73** (24/21/23/5) | 19 | 2; 2 | 129 | 260 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| GC5 | Abg50 | **76** (21/27/24/4) | 24 | 1; 1 | 131 | 268 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |
| COMB | base | **58** (14/19/20/5) | 0 | 0; 0 | 115 | 229 | 20/20 | 29/29 | 8/8 | - |
| COMB | A | **72** (24/20/23/5) | 0 | 0; 1 | 129 | 259 | 20/20 | 28/29 | 7/8 | HNC:3206.4 |

### Against the earlier outputs (not confirmed per run HNC/RNC/RGA/HGA)

| net | config | pre014 | earlier | source | same reports |
| --- | --- | --- | --- | --- | --- |
| GW5 | base | 25/30/30/11 = 96 | 25/30/30/11 = 96 | dx-decoder/out | 25 of 25 / 25; 30 of 30 / 30; 30 of 30 / 30; 11 of 11 / 11 |
| GW5 | A | 21/28/24/5 = 78 | 21/28/24/5 = 78 | dx-decoder/out | 21 of 21 / 21; 28 of 28 / 28; 24 of 24 / 24; 5 of 5 / 5 |
| GW5 | Abg50 | 18/26/19/4 = 67 | - | not measured before | - |
| GW5 | h | 25/21/23/5 = 74 | 25/21/23/5 = 74 | dx-net/out (Gh) | 25 of 25 / 25; 21 of 21 / 21; 23 of 23 / 23; 5 of 5 / 5 |
| GC5 | base | 27/28/25/9 = 89 | 27/28/25/9 = 89 | dx-decoder/out | 27 of 27 / 27; 28 of 28 / 28; 25 of 25 / 25; 9 of 9 / 9 |
| GC5 | A | 24/28/25/5 = 82 | 24/28/25/5 = 82 | dx-decoder/out | 24 of 24 / 24; 28 of 28 / 28; 25 of 25 / 25; 5 of 5 / 5 |
| GC5 | Abg50 | 21/27/24/4 = 76 | - | not measured before | - |
| GC5 | h | 24/21/23/5 = 73 | 24/21/23/5 = 73 | dx-net/out (Gh) | 24 of 24 / 24; 21 of 21 / 21; 23 of 23 / 23; 5 of 5 / 5 |
| COMB | base | 14/19/20/5 = 58 | 14/19/20/5 = 58 | dx-decoder/out | 14 of 14 / 14; 19 of 19 / 19; 20 of 20 / 20; 5 of 5 / 5 |
| COMB | A | 24/20/23/5 = 72 | 24/20/23/5 = 72 | dx-decoder/out | 24 of 24 / 24; 20 of 20 / 20; 23 of 23 / 23; 5 of 5 / 5 |

### Truth species (paper, SI, traced) found under base and not under a configuration

- GW5 A: none
- GW5 h: none
- GW5 Abg50: none
- GC5 A: none
- GC5 h: none
- GC5 Abg50: none
- COMB A: HNC:3206.4, HNC:3206.4 (traced)

### Reports not confirmed against base (matched within 1 Da and 0.35 min)

| net | config | removed (network-only / shared) | new (network-only / shared) |
| --- | --- | --- | --- |
| GW5 | A | 24 / 2 | 6 / 2 |
| GW5 | h | 27 / 1 | 4 / 2 |
| GW5 | Abg50 | 27 / 6 | 3 / 1 |
| GC5 | A | 15 / 2 | 9 / 1 |
| GC5 | h | 19 / 1 | 3 / 1 |
| GC5 | Abg50 | 19 / 3 | 8 / 1 |

### Network-only reports not confirmed by measure-stage class (mrun.classify_report)

| class | GW5 base | GW5 A | GW5 h | GW5 A+bg50 | GC5 base | GC5 A | GC5 h | GC5 A+bg50 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| adduct or cluster copy | 3 | 2 | 2 | 2 | 3 | 3 | 2 | 3 |
| column-wash region | 3 | 4 | 0 | 4 | 2 | 4 | 0 | 4 |
| near-duplicate | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 1 |
| other | 3 | 1 | 1 | 1 | 2 | 1 | 1 | 1 |
| other: charges agree with isotopes | 18 | 14 | 14 | 9 | 15 | 15 | 12 | 13 |
| other: charges misread | 1 | 0 | 0 | 0 | 2 | 0 | 0 | 0 |
| other: injection front | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| singly charged background | 9 | 1 | 1 | 1 | 6 | 1 | 2 | 1 |
| spike | 4 | 3 | 2 | 2 | 5 | 4 | 2 | 1 |
| total | 43 | 25 | 20 | 19 | 35 | 29 | 19 | 24 |

## Item 5. Zero-signal rule (a species whose main charge state has no scan with a point within 1.2/z Th in the +-0.25 min around its apex is dropped), four public runs

| method | config | species removed (1000-10000 Da, merged) | of them not confirmed / EIC-confirmed / truth / other | not confirmed before -> after | paper / SI / traced after | truth species lost |
| --- | --- | --- | --- | --- | --- | --- |
| comb | base | 0 | 0 / 0 / 0 / 0 | 58 -> 58 (14/19/20/5) | 20/20, 29/29, 8/8 | none |
| comb | A | 1 | 1 / 0 / 0 / 0 | 72 -> 71 (24/20/22/5) | 20/20, 28/29, 7/8 | none |
| GW5 | base | 2 | 2 / 0 / 0 / 0 | 96 -> 94 (25/28/30/11) | 20/20, 28/29, 7/8 | none |
| GW5 | A | 3 | 3 / 0 / 0 / 0 | 78 -> 75 (21/25/24/5) | 20/20, 28/29, 7/8 | none |
| GW5 | h | 0 | 0 / 0 / 0 / 0 | 74 -> 74 (25/21/23/5) | 20/20, 28/29, 7/8 | none |
| GW5 | Abg50 | 2 | 2 / 0 / 0 / 0 | 67 -> 65 (18/24/19/4) | 20/20, 28/29, 7/8 | none |
| GC5 | base | 3 | 3 / 0 / 0 / 0 | 89 -> 86 (27/26/25/8) | 20/20, 28/29, 7/8 | none |
| GC5 | A | 0 | 0 / 0 / 0 / 0 | 82 -> 82 (24/28/25/5) | 20/20, 28/29, 7/8 | none |
| GC5 | h | 0 | 0 / 0 / 0 / 0 | 73 -> 73 (24/21/23/5) | 20/20, 28/29, 7/8 | none |
| GC5 | Abg50 | 0 | 0 / 0 / 0 / 0 | 76 -> 76 (21/27/24/4) | 20/20, 28/29, 7/8 | none |

Removed species (run mass@rt share%, [main z, scans with signal, scans in +-0.25 min], scorer's verdict):
- comb A: RGA 7181.31@18.67 0.0057% [11, 0, 11] unconfirmed
- gw5 base: RNC 4841.99@26.00 0.0000% [3, 0, 13] unconfirmed; RNC 4841.99@26.54 0.0000% [3, 0, 13] unconfirmed
- gw5 A: RNC 4841.99@26.54 0.0000% [3, 0, 13] unconfirmed; RNC 4841.99@26.00 0.0000% [3, 0, 13] unconfirmed; RNC 5565.07@26.46 0.0000% [3, 0, 13] unconfirmed
- gw5 Abg50: RNC 4841.99@26.54 0.0000% [3, 0, 13] unconfirmed; RNC 5565.07@26.46 0.0000% [3, 0, 13] unconfirmed
- gc5 base: RNC 4841.99@26.00 0.0000% [3, 0, 13] unconfirmed; RNC 4841.99@26.54 0.0000% [3, 0, 13] unconfirmed; HGA 3309.38@0.20 0.0260% [8, 0, 11] unconfirmed
