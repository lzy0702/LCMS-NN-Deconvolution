# LCMS-NN-Deconvolution

Neural-network deconvolution, adduct merging, extracted-ion chromatogram building,
chromatographic integration and quantitation for LC-ESI-MS of macromolecules.

The multiply-charged electrospray envelope in every MS frame is deconvolved to neutral-mass
species by a 1D convolutional network working on a logarithmic m/z grid, then refined by
weighted non-negative least squares. Deconvolved species are traced across retention time into
extracted-ion chromatograms, adduct forms are identified with their base species, with per-adduct
fractions reported (and merged into them on request), ionisation and detector saturation are
flagged against the UV trace, and peaks are integrated with Agilent-CDS-style integration events
for purity and potency.

The model is trained entirely on synthesized data. Nothing is downloaded at run time: the model
ships inside the package, as do the vocabularies used to read and write mzML (below), and
inference runs on ONNX Runtime with its telemetry off, so the software runs offline on ordinary
lab PCs with no discrete GPU.

## What it handles

- **Sample types**: peptides and proteins including monoclonal antibodies, DNA and RNA
  oligonucleotides including phosphorothioates, glycans, synthetic polymers (PEG, PPG, PLGA),
  small molecules, and conjugates.
- **Impurities** from 0.01 % to 10 % of the ion current, annotated against a library of
  class-specific modifications (oxidation, deamidation, lysine clipping, glycoforms, n−1 and
  n+1 deletions, depurination, phosphorothioate conversion, end-group variants and more).
- **Adduct forms**: every adduct form identified (fitted with its species, reported apart and
  counted with it, or listed apart) is listed with its parent and amount; every species carries
  its base-form and its all-forms percent, and the forms are merged into their parents on request
  (`--merge-adduct-forms`; `docs/usage.md`, "Adduct forms: identified, merged on request").
  States a method identifies but never fits (`deconvolution.adducts.identify_only`: the forms of a
  +177.16 Da unit for `rda_iprp_neg_oligo`, a +201.35 Da form for `orbitrap_iprp_neg_oligo`) are
  identified only where the species co-elute and up to an amount bound; a species isobaric with
  another's adduct form is split from it by its elution profile (`rda_iprp_neg_oligo`;
  `--no-isobaric-split`); and heavy components that the isotope combs show to be readings of a
  lighter species' ions at other charges are not reported.
- **Masses**: every species' average mass and, where the isotopes are resolved and the
  monoisotopic peak is read reliably, its monoisotopic mass, with the reason where it is not
  (`docs/usage.md`, "Monoisotopic and average masses"). What changed since 0.1.2, and how to
  migrate method files: `docs/changes.md`.
- **Instruments**: LC-ESI-ToF primarily, with resolution models for Orbitrap and FT-ICR;
  positive, negative, or polarity switching within a run. Every MS scan's polarity must be tagged
  in the file or stated: a run whose file gives some scans no polarity tag (some converters leave
  it out) stops with exit code 3 and names the remedy, `--assume-polarity positive`, `negative`
  or, for a polarity-switching run, `cycle` (`docs/usage.md`, "Polarity").
- **Chromatography**: reversed phase, normal phase, HILIC, size exclusion, and ion-pairing
  reversed phase or HILIC, each with its own adduct library (sodium, potassium and ammonium
  under normal reversed phase; triethylamine, di-isopropylethylamine, hexafluoroisopropanol,
  trifluoroacetate, formate or acetate under ion pairing).
- **Saturation**: flat-topped detector frames, and peaks where the MS response compresses at
  the apex relative to its own flanks while the UV response stays linear.

## Install

```bash
python -m venv .venv
.venv/bin/pip install -e ".[gui]"            # add [train] for PyTorch, [dev] for tests
```

For an offline machine, build a wheelhouse on a connected one (`pip download`) and install with
`pip install --no-index --find-links wheelhouse lcmsdeconv`.

Reading mzML and mzMLb needs the PSI-MS controlled vocabulary, and writing mzML the Units of
Measurement Ontology as well: pyteomics (5 and later) otherwise fetches PSI-MS from
purl.obolibrary.org for every file it reads, and psims both for the first file a process writes.
The package carries copies, used for every read and write: PSI-MS 4.2.18 and UO
releases/2026-10-12, both CC BY 4.0, in `src/lcmsdeconv/data/cv/` (its `README.md` gives their
sources, checksums and attribution). A term a file uses that the saved PSI-MS lacks (one added
to PSI-MS later) is read with a warning instead of failing the file, and
`python scripts/refresh_vocabularies.py` replaces the copies with the current releases.

ONNX Runtime's telemetry stays off unless you set `ORT_DISABLE_TELEMETRY=0`. Its Linux build
records a device ID under `~/.cache/Microsoft` and can contact its telemetry server unless that
variable is 1 when it loads: lcmsdeconv sets it when it is imported, unless it is set already.
Its Windows build does not read the variable; its telemetry, an event trace, is switched off by
`onnxruntime.disable_telemetry_events()`, which lcmsdeconv calls when it loads ONNX Runtime. A
program that imports `onnxruntime` before `lcmsdeconv` must set the variable itself, and one that
runs ONNX Runtime itself rather than through lcmsdeconv loads it with
`lcmsdeconv.nn.infer.import_onnxruntime()`, which does both.

Thermo `.raw` files are read directly with the `[thermo]` extra (the open-source `opentfraw`
parser, no vendor libraries); other vendor formats need converting to mzML or mzMLb
(`msconvert --mzMLb`) first. From a Waters run (scan IDs `function=N process=P scan=S`) one
function is read: the one with the most MS1 scans, on a tie the lowest number (the low-energy
function of MSE), which leaves out the lockspray reference scans; `--waters-function N` picks
another.

## Use

```bash
lcmsdeconv methods                                     # list bundled methods
lcmsdeconv synth --preset protein --out runs/demo      # a synthetic run with ground truth
lcmsdeconv process runs/demo/run.mzML --method rplc_pos_protein --out results/
lcmsdeconv report results/ --open
lcmsdeconv gui                                         # desktop application
```

`process` writes `results.json`, `species.csv`, a peak table per integrated signal, and a
self-contained `report.html`, which escapes run, method and trace names, so they show as written.
It exits with 0 when the run was processed, 3 on a polarity error, 2 on a usage error and 1 on any
other error (`docs/usage.md`, "Exit codes"). `--rt-window START END` analyses part of the run only
(the scans, the TIC and the UV trace, each on its own time axis), and `--uv-blank FILE` subtracts a
blank run's UV trace where it coincides with the run's baseline (`docs/usage.md`, "Analysis
window" and "UV blank"). Where the method sets `quant.uv_purity_scope` to `sample` or `ms` (the
bundled `rda_iprp_neg_oligo` sets `sample`), the UV purity is read three ways, side by side: every
UV peak (`all`, 0.1.2's reading), every peak but those the run's MS evidence shows not to be the
sample's (`sample`: the void, a column wash, a UV-only hump) and only the peaks that carry the
sample's species (`ms`); the method's `quant.uv_purity_scope` makes one primary (`docs/usage.md`,
"UV purity: which peaks count"). With the default, `all`, every UV peak counts and the purity's
rows are written as in 0.1.2 (its numbers change with the new UV integration, `docs/changes.md`).
What `results.json` and `species.csv` hold, in their order: `docs/usage.md`, "What each file
holds".

Names can be hidden. `--alias OLD=NEW` (`--alias 123456=保密项目1` for a project number), a file
of such pairs (`--alias-file`), or the file the environment variable `LCMSDECONV_ALIAS_FILE` names
makes every output and message of `process`, `gui`, `report`, `evaluate` and `synth` show NEW
wherever a run, trace or method name, or a path, holds OLD; the files keep their names on disk,
numbers are never touched, and `process` checks the files it wrote, and what else its `--out`
holds, for any OLD left. The pairs are given at run time, none is built in (`docs/usage.md`,
"Name aliases", which also covers setting them up on Windows; `train`, `export-onnx` and
`methods` take none).

```python
from lcmsdeconv.core.method import Method
from lcmsdeconv.io.mzml import read_mzml
from lcmsdeconv.process import process_run

result = process_run(read_mzml("run.mzML"), Method.load("rplc_pos_protein"))
for s in result.species[:5]:
    print(f"{s.mass:10.2f} Da  RT {s.rt_apex:.2f}  {s.adduct_fractions()}")
```

## Provenance

`--provenance` (`process_run(..., provenance=True)`) traces every reported mass back to what it
was read from, and writes it beside the other outputs, which stay as they are:

```bash
lcmsdeconv process run.mzML -m rplc_pos_protein -o results/ --provenance
```

- `provenance.json` (schema `lcmsdeconv.provenance`, with a version): per species, the region(s)
  and scans it came from (retention-time range, scan IDs, shared boundaries); the pieces it was
  joined from, with the charges each was linked with, and the step that joined each (adduct fold,
  neighbouring reading of one band, boundary piece, later elution set aside); the component of the
  region-summed spectrum its mass comes from (its fit pass and id, mass, template shift, score,
  spread, and where the fit placed each part of a component it merged from parts); per charge
  state the theoretical m/z, the envelope's m/z window (99.5 % of its template's area) and the
  template's whole support the fit read, the signal the region's scans measured in the window,
  the fitted templates, what they leave unexplained or overshoot, what the fit itself left there
  and what it fitted and then dropped; its adduct-form columns; the charge estimator (comb, or the
  network's file and SHA-256, with its reading of each assigned charge on the envelope's bins);
  and its trace per scan. Run-level: the regions (with what each fit dropped and why), the
  lock-mass correction, the analysis window, and the SHA-256 of the `results.json` written with
  it.
- `evidence/species-<id>-<mass>.png`: the region-summed spectrum with the species' charge-state
  windows shaded and numbered and its fitted templates over the signal (its adduct forms folded in
  from the same region beside them), its strongest charge states close up, and its trace over the
  scans with its apex and each piece's (the 300 largest species); its title is also kept as text
  in the file, for the leak check of name aliases.
- `provenance.html`: an index of the species linking their figures.

Without the flag nothing is collected or written for it. Collecting it took up to about a second
per run on the runs measured (the most where adduct columns abound, as in the synthetic
oligonucleotide preset), drawing about 0.2 s per figure; `docs/usage.md`, "Provenance", gives the
schema field by field, how to read a figure, and the cost.

## Training

The recommended charge network is **LadderNet**, which reads every candidate charge's ladder at
its exact offsets on the log m/z grid and starts as the comb estimator. To train it on your own
NVIDIA GPU, follow **`gpu_training/README.md`**: installation, a GPU check, the whole-spectrum
recipe in its two views (a fixed window, and a ladder that reads a spectrum of any length whole)
with isotope-charge channels, pausing and resuming at any time, and what to send back.

```bash
bash gpu_training/setup_linux.sh        # Windows: gpu_training\setup_windows.bat
bash gpu_training/train_all.sh          # Windows: gpu_training\train_all.bat
python scripts/eval_charge_bins.py runs/ladder_v4_window.onnx runs/ladder_v4_comb.onnx
```

Training data is synthesized on the fly, so there is no dataset to obtain and no epoch repeats.
See `docs/training.md` for both networks (LadderNet and the original U-Net), the checks run
before long trainings, and how to target an integrated GPU or NPU through the OpenVINO and
DirectML execution providers.

Setting `model: comb` in a method selects a deterministic charge estimator that needs no model
at all. It is what the package uses until a trained network beats it on real data: the CPU-trained
LadderNets read charges better per bin on synthetic spectra but report more junk on the real runs
(`docs/benchmarks.md`). It makes the package usable immediately and is the baseline any model
should beat.

To score trained networks against that baseline on your own computer, follow
**`bench/README.md`**: one setup and one command run the four Thermo runs of the validation
(`docs/validation.md`) and the network bars of `docs/training.md` for the comb and every network
found (DirectML on a Windows GPU, else the processor), and write a summary and a zip to send back.

## Diagnostics

Before improving a model, find the stage that loses species. `lcmsdeconv.diagnostics` provides a
perfect per-bin charge oracle (the ceiling of everything downstream of the network), a confused
oracle that mislabels charge envelopes at a chosen rate (how good the network must be), one-to-one
scoring, classification of false species, and attribution of every missed species to the stage
where it was lost, recorded by `process_run(run, method, trace=[])`:

```bash
python scripts/benchmark_synth.py --runs 4 --predictor oracle     # ceiling with perfect charges
python scripts/benchmark_synth.py --runs 4 --predictor comb       # the deterministic estimator
python scripts/benchmark_synth.py --runs 4 --predictor confused:0.8
python scripts/benchmark_synth.py --runs 4 --predictor models/charge_unet_cpu.onnx
```

`docs/lessons.md` explains why these tools come first: it distils the record of a parallel
three-month effort at the same problem, what went wrong there, and what that changed here.

## Documentation

| Document | Contents |
| --- | --- |
| `docs/lessons.md` | lessons from a parallel neural-network effort and the fixes they led to here |
| `docs/architecture.md` | the logarithmic m/z transform, the network, decoding, refinement, the across-time pipeline |
| `docs/usage.md` | methods, settings, adducts, reading the output, provenance, saturation warnings, name aliases |
| `docs/isotope_offset_guards.md` | the two guards that keep a weak species one isotope from a stronger species' adduct form from being read as that form: how each works, where it acts, what it changes, the trace records |
| `docs/isotope_offset_guards.zh.md` | the same guide in Chinese (同位素偏移守卫) |
| `docs/integration_events.md` | every integration event, baseline codes, how valley clusters are integrated |
| `docs/synthetic_data.md` | what is simulated and why labels cannot drift from features |
| `docs/training.md` | GPU training, model sizes, ONNX deployment, offline installation |
| `docs/validation.md` | benchmarks, public-data checks, known limitations |
| `docs/server_version.md` | design of a server version behind IIS: the same page over HTTP, runs read from configured folders, jobs processed on the server - and the questions to answer before it is written |
| `docs/iwsp_transformer.md` | design of a transformer with hand-written weights for 2D deconvolution (interpretable weight-space programming), with the real-run measurements behind it (`scripts/iwsp_probes/`) |

## Validation

Four real Orbitrap runs of a GalNAc-conjugated phosphorothioate oligonucleotide and its impurities,
published with known compositions (Tutiš et al., Anal. Chem. 2025, 97, 15717,
https://doi.org/10.1021/acs.analchem.5c01407), are scored against the paper's species: of 20 known
species the original code found 2 among 87 reports; the current code, since vendor-thresholded
profiles are resampled correctly, the decoder was recalibrated for it, every species' amount is
made the same way and weak species' templates are placed by their own isotope comb, finds all 20,
and all 29 of the impurity elutions its Supporting Information lists (five IP-RPLC shortmers among
them read 0.52-0.75 Da light of their own isotopologues), among 250 reports, with masses within
about 0.1 Da of theory for the main species and base-form impurity shares within 0.88-1.19 of
extracted-ion references for 19 of the 24 impurities in the amounts table (two of them references
read on the species' own isotopologues; `docs/benchmarks.md`, `scripts/validate_oligo_runs.py`).
Public spectra are used only for validation, never for training.
Bovine serum albumin and the alcohol dehydrogenase tetramer are recovered within 1 % of their
literature masses from public native mass spectra. On synthetic data with known truth, a 17 kDa
protein carrying a 10 % sodium adduct is recovered to 0.2 ppm with the adduct fraction measured at
12 %, and the integrator reproduces analytic Gaussian areas exactly for isolated peaks and
conserves the total area of a valley-split cluster. Run `python scripts/fetch_public_data.py` to
enable the public-data tests and `python scripts/benchmark_synth.py` for the synthetic benchmark.

Known limitations are listed in `docs/validation.md`; the most important is that an adduct whose
mass is within about 1 Da of a modification cannot be separated from it at modest resolving
power, so such species are flagged rather than silently merged.

## Licence

MIT (`LICENSE`). The PSI-MS and UO vocabularies in `src/lcmsdeconv/data/cv/` are CC BY 4.0
(attribution, and the citation the PSI-MS maintainers ask for, in their `README.md`), so the
package declares `MIT AND CC-BY-4.0`.
