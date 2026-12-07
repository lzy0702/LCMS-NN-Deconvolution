## Item 2. Synthetic runs, seeds 1000-1003 pooled (merged scoring)

| preset | est | config | reports | matched | unmatched | precision | det. recall >=10% | det. recall 1-10% | det. recall 0.1-1% | det. recall 0.01-0.1% | earlier (reports, matched; det. recall) | agrees |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| oligo_orbitrap | gw5 | base | 23 | 19 | 4 | 0.826 | 8/8 | 7/7 | 2/6 | 2/2 | dx-verify: 23, 19; 8/8 7/7 2/6 2/2 | yes |
| oligo_orbitrap | gw5 | A | 23 | 20 | 3 | 0.870 | 8/8 | 7/7 | 3/6 | 2/2 | dx-verify: 23, 20; 8/8 7/7 3/6 2/2 | yes |
| oligo_orbitrap | gw5 | h | 28 | 20 | 8 | 0.714 | 8/8 | 7/7 | 3/6 | 2/2 | - | - |
| oligo_orbitrap | gw5 | Abg50 | 23 | 20 | 3 | 0.870 | 8/8 | 7/7 | 3/6 | 2/2 | - | - |
| oligo_orbitrap | gc5 | base | 22 | 19 | 3 | 0.864 | 8/8 | 7/7 | 2/6 | 2/2 | dx-verify: 22, 19; 8/8 7/7 2/6 2/2 | yes |
| oligo_orbitrap | gc5 | A | 23 | 20 | 3 | 0.870 | 8/8 | 7/7 | 3/6 | 2/2 | dx-verify: 23, 20; 8/8 7/7 3/6 2/2 | yes |
| oligo_orbitrap | gc5 | h | 29 | 20 | 9 | 0.690 | 8/8 | 7/7 | 3/6 | 2/2 | - | - |
| oligo_orbitrap | gc5 | Abg50 | 24 | 20 | 4 | 0.833 | 8/8 | 7/7 | 3/6 | 2/2 | - | - |
| oligo_orbitrap | comb | base | 27 | 19 | 8 | 0.704 | 8/8 | 7/7 | 2/6 | 2/2 | - | - |
| oligo_orbitrap | comb | A | 30 | 20 | 10 | 0.667 | 8/8 | 7/7 | 3/6 | 2/2 | - | - |
| oligo_iprp | gw5 | base | 23 | 15 | 8 | 0.652 | 7/8 | 5/7 | 2/6 | 1/2 | dx-decoder: 23, 15; 7/8 5/7 2/6 1/2 | yes |
| oligo_iprp | gw5 | A | 20 | 15 | 5 | 0.750 | 7/8 | 5/7 | 2/6 | 1/2 | dx-decoder: 20, 15; 7/8 5/7 2/6 1/2 | yes |
| oligo_iprp | gw5 | h | 20 | 15 | 5 | 0.750 | 7/8 | 5/7 | 2/6 | 1/2 | - | - |
| oligo_iprp | gw5 | Abg50 | 19 | 15 | 4 | 0.789 | 7/8 | 5/7 | 2/6 | 1/2 | - | - |
| oligo_iprp | gc5 | base | 25 | 15 | 10 | 0.600 | 7/8 | 5/7 | 2/6 | 1/2 | dx-decoder: 25, 15; 7/8 5/7 2/6 1/2 | yes |
| oligo_iprp | gc5 | A | 20 | 15 | 5 | 0.750 | 7/8 | 5/7 | 2/6 | 1/2 | dx-decoder: 20, 15; 7/8 5/7 2/6 1/2 | yes |
| oligo_iprp | gc5 | h | 21 | 15 | 6 | 0.714 | 7/8 | 5/7 | 2/6 | 1/2 | - | - |
| oligo_iprp | gc5 | Abg50 | 20 | 15 | 5 | 0.750 | 7/8 | 5/7 | 2/6 | 1/2 | - | - |
| oligo_iprp | comb | base | 26 | 15 | 11 | 0.577 | 7/8 | 5/7 | 2/6 | 1/2 | dx-decoder: 26, 15; 7/8 5/7 2/6 1/2 | yes |
| oligo_iprp | comb | A | 21 | 15 | 6 | 0.714 | 7/8 | 5/7 | 2/6 | 1/2 | dx-decoder: 21, 15; 7/8 5/7 2/6 1/2 | yes |
| oligo_iprp_centroid | gw5 | base | 32 | 14 | 18 | 0.438 | 7/8 | 5/7 | 2/6 | 0/2 | dx-decoder: 32, 14; 7/8 5/7 2/6 0/2 | yes |
| oligo_iprp_centroid | gw5 | A | 21 | 14 | 7 | 0.667 | 7/8 | 5/7 | 2/6 | 0/2 | dx-decoder: 21, 14; 7/8 5/7 2/6 0/2 | yes |
| oligo_iprp_centroid | gw5 | h | 21 | 14 | 7 | 0.667 | 7/8 | 5/7 | 2/6 | 0/2 | - | - |
| oligo_iprp_centroid | gw5 | Abg50 | 20 | 14 | 6 | 0.700 | 7/8 | 5/7 | 2/6 | 0/2 | - | - |
| oligo_iprp_centroid | gc5 | base | 28 | 14 | 14 | 0.500 | 7/8 | 5/7 | 2/6 | 0/2 | dx-decoder: 28, 14; 7/8 5/7 2/6 0/2 | yes |
| oligo_iprp_centroid | gc5 | A | 20 | 14 | 6 | 0.700 | 7/8 | 5/7 | 2/6 | 0/2 | dx-decoder: 20, 14; 7/8 5/7 2/6 0/2 | yes |
| oligo_iprp_centroid | gc5 | h | 21 | 14 | 7 | 0.667 | 7/8 | 5/7 | 2/6 | 0/2 | - | - |
| oligo_iprp_centroid | gc5 | Abg50 | 20 | 14 | 6 | 0.700 | 7/8 | 5/7 | 2/6 | 0/2 | - | - |
| oligo_iprp_centroid | comb | base | 25 | 14 | 11 | 0.560 | 7/8 | 5/7 | 2/6 | 0/2 | dx-decoder: 25, 14; 7/8 5/7 2/6 0/2 | yes |
| oligo_iprp_centroid | comb | A | 22 | 14 | 8 | 0.636 | 7/8 | 5/7 | 2/6 | 0/2 | dx-decoder: 22, 14; 7/8 5/7 2/6 0/2 | yes |
| oligo_rda | gw5 | base | 57 | 31 | 26 | 0.544 | 21/28 | 3/10 | 7/13 | 0/0 | dx-decoder: 57, 31; 21/28 3/10 7/13 0/0 | yes |
| oligo_rda | gw5 | A | 51 | 31 | 20 | 0.608 | 21/28 | 3/10 | 7/13 | 0/0 | dx-decoder: 51, 31; 21/28 3/10 7/13 0/0 | yes |
| oligo_rda | gw5 | h | 50 | 31 | 19 | 0.620 | 21/28 | 3/10 | 7/13 | 0/0 | - | - |
| oligo_rda | gw5 | Abg50 | 49 | 31 | 18 | 0.633 | 21/28 | 3/10 | 7/13 | 0/0 | - | - |
| oligo_rda | gc5 | base | 55 | 31 | 24 | 0.564 | 21/28 | 3/10 | 7/13 | 0/0 | dx-decoder: 55, 31; 21/28 3/10 7/13 0/0 | yes |
| oligo_rda | gc5 | A | 50 | 31 | 19 | 0.620 | 21/28 | 3/10 | 7/13 | 0/0 | dx-decoder: 50, 31; 21/28 3/10 7/13 0/0 | yes |
| oligo_rda | gc5 | h | 50 | 31 | 19 | 0.620 | 21/28 | 3/10 | 7/13 | 0/0 | - | - |
| oligo_rda | gc5 | Abg50 | 46 | 31 | 15 | 0.674 | 21/28 | 3/10 | 7/13 | 0/0 | - | - |
| oligo_rda | comb | base | 36 | 27 | 9 | 0.750 | 21/28 | 2/10 | 4/13 | 0/0 | dx-decoder: 36, 27; 21/28 2/10 4/13 0/0 | yes |
| oligo_rda | comb | A | 44 | 28 | 16 | 0.636 | 21/28 | 3/10 | 4/13 | 0/0 | dx-decoder: 44, 28; 21/28 3/10 4/13 0/0 | yes |

## Item 5 (synthetic). Zero-signal rule on the same runs: reports dropped and matched true species lost (rule at any point > 0 / at a point above 3 sigma of the scan's noise estimate)

| preset | est | config | reports | dropped, any point | true species lost | dropped, 3 sigma | true species lost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| oligo_orbitrap | gw5 | base | 23 | 0 | 0 | 0 | 0 |
| oligo_orbitrap | gw5 | A | 23 | 0 | 0 | 0 | 0 |
| oligo_orbitrap | gc5 | base | 22 | 0 | 0 | 0 | 0 |
| oligo_orbitrap | gc5 | A | 23 | 0 | 0 | 0 | 0 |
| oligo_orbitrap | comb | base | 27 | 0 | 0 | 0 | 0 |
| oligo_orbitrap | comb | A | 30 | 0 | 0 | 0 | 0 |
| oligo_iprp | gw5 | base | 23 | 0 | 0 | 0 | 0 |
| oligo_iprp | gw5 | A | 20 | 0 | 0 | 0 | 0 |
| oligo_iprp | gc5 | base | 25 | 0 | 0 | 0 | 0 |
| oligo_iprp | gc5 | A | 20 | 0 | 0 | 0 | 0 |
| oligo_iprp | comb | base | 26 | 2 | 0 | 2 | 0 |
| oligo_iprp | comb | A | 21 | 0 | 0 | 0 | 0 |
| oligo_iprp_centroid | gw5 | base | 32 | 1 | 0 | 1 | 0 |
| oligo_iprp_centroid | gw5 | A | 21 | 0 | 0 | 0 | 0 |
| oligo_iprp_centroid | gc5 | base | 28 | 0 | 0 | 0 | 0 |
| oligo_iprp_centroid | gc5 | A | 20 | 0 | 0 | 0 | 0 |
| oligo_iprp_centroid | comb | base | 25 | 0 | 0 | 0 | 0 |
| oligo_iprp_centroid | comb | A | 22 | 0 | 0 | 0 | 0 |
| oligo_rda | gw5 | base | 57 | 2 | 0 | 2 | 0 |
| oligo_rda | gw5 | A | 51 | 0 | 0 | 0 | 0 |
| oligo_rda | gc5 | base | 55 | 1 | 0 | 1 | 0 |
| oligo_rda | gc5 | A | 50 | 1 | 0 | 1 | 0 |
| oligo_rda | comb | base | 36 | 1 | 0 | 1 | 0 |
| oligo_rda | comb | A | 44 | 2 | 0 | 2 | 0 |
