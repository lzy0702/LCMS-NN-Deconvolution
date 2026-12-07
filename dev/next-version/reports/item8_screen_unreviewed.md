# Item 8, step 1: runs 6 and 7 of Confidential sample 1 (not reviewed)

Read out of the finished runs with `tools/screen8.py` when the work was paused. Nobody has checked
these numbers against the traces; the full-set, public-run and synthetic lines of item 8 were not scored.

| method | prototype | run 6: 8130 Da row | run 6: PO row (8247.85 Da) | run 6 species | run 7: 8130 Da row | run 7: PO row (8246.49 Da) | run 7 species |
| --- | --- | --- | --- | --- | --- | --- | --- |
| COMB base | none | 8130.56@14.03 (split, reader) | 8248.60@13.88 (split, reader) | 99 | **no** | **no** | 156 |
| COMB base | U1 | 8130.56@14.03 (split, reader) | 8248.60@13.88 (split, reader) | 99 | 8130.35@13.92 (split, U1) | **no** | 157 |
| COMB base | U2 | 8130.56@14.03 (split, reader) | 8248.60@13.88 (split, reader) | 99 | **no** | 8248.47@13.77 (split, U2) | 157 |
| COMB base | U1+U2 | 8130.56@14.03 (split, reader) | 8248.60@13.88 (split, reader) | 99 | 8130.35@13.92 (split, U1) | 8248.47@13.77 (split, U2) | 158 |
| COMB base | U1+U2+U3 | 8130.56@14.03 (split, reader) | 8248.60@13.88 (split, reader) | 99 | 8130.35@13.92 (split, U1) | 8248.47@13.77 (split, U2) | 158 |
| GW5 base | none | **no** | **no** | 37 | 8130.09@13.97 (decoder species) | **no** | 20 |
| GW5 base | U1 | **no** | **no** | 37 | 8130.09@13.97 (decoder species) | **no** | 20 |
| GW5 base | U2 | 8130.78@14.03 (split, U2) | **no** | 38 | 8130.09@13.97 (decoder species) | 8248.47@13.77 (split, U2) | 21 |
| GW5 base | U1+U2 | 8130.78@14.03 (split, U2) | **no** | 38 | 8130.09@13.97 (decoder species) | 8248.47@13.77 (split, U2) | 21 |
| GW5 base | U1+U2+U3 | 8130.76@14.03 (split, reader) | **no** | 38 | 8130.09@13.97 (decoder species) | 8248.47@13.77 (split, U2) | 21 |
| GW5 A | none | **no** | **no** | 29 | **no** | **no** | 12 |
| GW5 A | U1 | **no** | **no** | 29 | 8130.50@13.93 (split, U1) | **no** | 13 |
| GW5 A | U2 | **no** | **no** | 29 | **no** | 8248.48@13.77 (split, U2) | 13 |
| GW5 A | U1+U2 | **no** | **no** | 29 | 8130.50@13.93 (split, U1) | 8248.48@13.77 (split, U2) | 14 |
| GW5 A | U1+U2+U3 | 8130.82@14.03 (split, reader) | **no** | 30 | 8130.50@13.93 (split, U1) | 8248.48@13.77 (split, U2) | 14 |
| GC5 base | none | 8130.79@14.03 (split, reader) | **no** | 36 | 8130.09@13.80 (decoder species) | **no** | 17 |
| GC5 base | U1 | 8130.79@14.03 (split, reader) | **no** | 36 | 8130.09@13.80 (decoder species) | **no** | 17 |
| GC5 base | U2 | 8130.79@14.03 (split, reader) | **no** | 36 | 8130.09@13.80 (decoder species) | 8248.45@13.77 (split, U2) | 18 |
| GC5 base | U1+U2 | 8130.79@14.03 (split, reader) | **no** | 36 | 8130.09@13.80 (decoder species) | 8248.45@13.77 (split, U2) | 18 |
| GC5 base | U1+U2+U3 | 8130.80@14.03 (split, reader) | 8248.61@13.85 (split, reader) | 37 | 8130.09@13.80 (decoder species) | 8248.45@13.77 (split, U2) | 18 |
| GC5 A | none | **no** | 8248.57@13.82 (split, reader) | 34 | 8130.09@13.93 (decoder species) | **no** | 15 |
| GC5 A | U1 | 8130.79@14.03 (split, U1) | 8248.57@13.82 (split, reader) | 35 | 8130.09@13.93 (decoder species) | **no** | 15 |
| GC5 A | U2 | 8130.79@14.03 (split, U2) | 8248.57@13.82 (split, reader) | 35 | 8130.09@13.93 (decoder species) | 8248.47@13.77 (split, U2) | 16 |
| GC5 A | U1+U2 | 8130.79@14.03 (split, U1) | 8248.57@13.82 (split, reader) | 35 | 8130.09@13.93 (decoder species) | 8248.47@13.77 (split, U2) | 16 |
| GC5 A | U1+U2+U3 | 8130.80@14.03 (split, reader) | 8248.57@13.82 (split, reader) | 35 | 8130.09@13.93 (decoder species) | 8248.47@13.77 (split, U2) | 16 |
| GC5 h | none | 8130.79@14.03 (split, reader) | **no** | 34 | **no** | **no** | 14 |
| GC5 h | U1 | 8130.79@14.03 (split, reader) | **no** | 34 | 8130.51@13.93 (split, U1) | **no** | 15 |
| GC5 h | U2 | 8130.79@14.03 (split, reader) | **no** | 34 | **no** | 8248.48@13.77 (split, U2) | 15 |
| GC5 h | U1+U2 | 8130.79@14.03 (split, reader) | **no** | 34 | 8130.51@13.93 (split, U1) | 8248.48@13.77 (split, U2) | 16 |
| GC5 h | U1+U2+U3 | 8130.78@14.03 (split, reader) | **no** | 34 | 8130.51@13.93 (split, U1) | 8248.48@13.77 (split, U2) | 16 |
