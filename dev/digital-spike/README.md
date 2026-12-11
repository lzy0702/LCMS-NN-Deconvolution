# Digital spike-in: a recall test with known answers

A real sample has no truth table. This folder writes species of known composition into a real
profile run at known amounts, and counts what the package then reports.

- `spikegen.py` (version 0.2.0, with `SPIKEGEN.md`, `example_config.json` and `tests/`): the
  generator. It was written outside this branch and passed on by the user; it is kept here
  unchanged. It reads an mzML profile run, measures the peak width, sampling grid, peak shape,
  calibration offset and stored-point threshold on the file, and writes each impurity as an
  isotope pattern from its composition, with Poisson ion counts, along the main species'
  elution profile (shifted in time where asked), re-applying the threshold to the points it
  adds. A truth table (CSV) states what was written and how much of it stayed above the
  threshold.
- `recall.py`: the test. For each level and seed it makes one spiked file, processes it with
  every arm (a method file, optionally with settings changed), and scores it against the
  truth table and against the same arm's result on the unspiked run: spikes found, their
  recovery, reports that are neither spikes nor in the unspiked run, species of the
  unspiked run that are gone, and reports whose mass moved. `example_recall.json` is the configuration for the public
  IP-RPLC conjugate run (Zenodo 14927266), with the three spikes of the first test set.

```
python dev/digital-spike/recall.py my_recall.json --out runs/recall --jobs 2
```

What the test can and cannot say (see "Digital spike-in on the public Orbitrap runs" in
`dev/next-version/README.md`):

- A spike is the base form alone. A real impurity carries the adduct forms of its main
  species, so it raises the ion current more and is easier to find where regions are found
  from the ion current.
- The amount written in is exact; the ion count behind the isotope peaks' scatter is known to
  within a factor of a few.
- Where a spike co-elutes with the main species, the stored-point threshold of the instrument
  decides how much of it is in the file at all; the truth table states the share kept.
- Use several seeds at the levels where finding turns into not finding.
- Runs under a confidentiality rule are spiked and processed on the machine that holds them,
  and nothing of them goes into this folder.
