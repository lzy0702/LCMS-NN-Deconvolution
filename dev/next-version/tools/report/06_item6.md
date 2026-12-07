
## Item 6. Run time of A and of h, nothing cached

`tools/ptime.py`: one public Orbitrap run (isotope mode), `process_run` from the loaded run to the
result, wall seconds; one comb warm-up run first (numba compiled, file pages in memory), then three
rounds of base, A, h in rotated order, each measurement with a new onnxruntime session and no
prediction cache. The job ran **alone**: all three lanes of `bench_build` were held for the whole
measurement (load average 1.5-1.8 while it ran, the job's own two threads), nice 10, 2 threads.
IPRPLC_GalNAc is the RPLC run, IPHILIC_GalNAc the HILIC run.

