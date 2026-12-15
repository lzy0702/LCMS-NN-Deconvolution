# lcmsdeconv offline web page (prototype)

The browser version of lcmsdeconv: one folder that a lab PC opens from file:// (double-click
`index.html` in Edge or Chrome). The unchanged lcmsdeconv Python code runs in Pyodide
(CPython compiled to WebAssembly) inside a Web Worker; nothing is installed and nothing leaves
the machine.

## Layout

| Path | What it is |
|---|---|
| `src/index.html`, `src/app.css`, `src/ui/*.js` | the user interface (classic scripts) |
| `src/boot.js` | loads `assets/manifest.js` and the packed chunks, checks every part's SHA-256, keeps the assets as Blobs (`LCMS.assets`) |
| `src/bridge.js` | `LCMS.api` (the Python worker), `LCMS.view` (the View worker), `LCMS.saveFile` |
| `src/pyworker.js` | the Python worker: starts Pyodide from the asset bytes, installs the wheels, mounts the user's files read-only (WORKERFS at `/in`), runs `lcmsdeconv.web.worker_entry` |
| `src/viewworker.js` | the View worker: EIC, spectrum, scan and chromatogram queries on the run's raw arrays |
| `vendor/` | uPlot |
| `docs/*.md` | the Chinese documentation, turned into `docs.js` at build time |
| `wheels.json` | pinned inputs: Pyodide 314.0.8 (core files' SHA-256), its wheels (checked against the pinned `pyodide-lock.json`) and the PyPI wheels (URL and SHA-256) |
| `tests/boot.spec.mjs` | end-to-end test of the built folder in headless Chromium |
| `dist/` | the built folder (not committed) |

The worker sources are packed as assets: file:// cannot start a worker from a file, so
`bridge.js` starts the Python worker from a `data:` URL as a module worker (or, where that is
refused, from a `blob:` URL as a classic worker) and the View worker from a `blob:` URL. When
the module worker starts but Pyodide fails to boot in it, the classic route is tried once more
(not after damaged assets, error code `E_ASSETS`, nor after a cancel).

`LCMS.api.cancel()` terminates the Python worker and boots a fresh one, which opens the last
run again before it takes requests: a call made right after a cancel waits for both. A cancel
while the engine is still starting rejects the calls waiting for it with `E_CANCELLED`.

## Build

Inputs: the Pyodide 314.0.8 npm package folder (`pyodide-314.0.8.tgz` unpacked), a folder with
Pyodide's own wheels of that release (numpy, scipy, pandas, lxml, h5py, pyyaml, sqlalchemy,
matplotlib and their dependencies, as listed in `wheels.json`) and the pinned PyPI wheels.
Every file is checked against its pinned SHA-256; with `--cache DIR --download` a missing PyPI
wheel is fetched from PyPI (and only from there) into a new sub-folder of `DIR`.

    .venv/bin/python -I web/build_app.py --pyodide PYODIDE_DIR --wheels WHEEL_DIR [--wheels DIR ...] \
        [--cache DIR --download] [--font FONT.ttc | --no-font] [--out web/app/dist]

The build packs into `dist/assets/` (gzip where it saves at least 5 %, base64, parts of 4 MB):
the Pyodide core, the wheels, a wheel of lcmsdeconv made from the working tree (without the
network models: the prototype runs the comb engine), the CJK font for the Word/PDF exports (a
subset made by `web/tools/font_subset.py` where present) and the worker sources. It copies the
user interface, writes `docs.js` from `docs/*.md` (plus `docs/isotope_offset_guards.zh.md`),
`README.txt`, `THIRD_PARTY.txt` and `BUILD_INFO.json`, and prints the sizes. The same inputs
give the same bytes (the font subset is made with `SOURCE_DATE_EPOCH` fixed, so fontTools does
not stamp it with the time of the build).

The psims wheel is repacked without `gno.obo.gz` and `go.obo.gz` (22 MB of vocabularies
lcmsdeconv does not read); the change is noted in the wheel (`SLIMMED.txt`).

## Speed in Pyodide

Pyodide's numpy has no BLAS: `A.T @ A` of the fit's template matrix (about 30 000 × 450) takes
some 100 s there against 0.1 s natively, and a small synthetic run did not finish in 25
minutes. In Pyodide, `worker_entry.boot` therefore replaces
`lcmsdeconv.deconv.nnls_solve.weighted_nnls` and `_weighted_nnls` by copies that form the
Gram matrix as a sparse product (the templates are under 5 % filled) or with scipy's BLAS
(`worker_entry.install_speedups`); everything else is the native code. A copy is installed
only while the original's source still matches the hash it was written against (otherwise
`boot` reports it under `speedups_skipped` and the page is slow but correct). Natively nothing
is replaced. The numbers then differ from the native program's in their last digits (another
summation order; 1e-10 relative or less on the test run), and forms the fit meets in another
order are listed in that order.

## mzMLb in Pyodide

pyteomics' mzMLb byte stream (`pyteomics.mzmlb.HDF5ByteBuffer._read`, 5.0.2) moves its offset
by the bytes asked for, not by those returned. `io.BufferedReader` believes the raw stream's
`tell()`, and Python 3.14 (Pyodide's) reads in 128 KiB blocks: when the mzML document is
smaller than one block, the reader's idea of its buffer is off by the overshoot and the XML
parser, sent back to the start, reads from the middle of the document ("Start tag expected").
Python 3.13 reads 8 KiB blocks and does not meet it. In Pyodide, `worker_entry.boot` installs
a copy that moves the offset by the bytes read (`install_reader_fixes`; only while the
original's source matches the hash it was written against; reported as `reader_fixes` in the
versions). Natively nothing is replaced.

Measured on the test run (synthetic oligonucleotide, 120 scans, 13.4 MB mzML; 4-core Linux
VM, headless Chromium): the folder is 68 MB in 73 files; the assets load and are checked in
0.4–0.5 s; Pyodide and lcmsdeconv start in 12–13 s; opening the run takes 1.1 s; processing
31–40 s (native: 17–23 s); the wasm heap is 196 MB, the browser's processes peak at 1.9 GB
resident.

## Test

    PLAYWRIGHT_MODULE=<path to playwright/index.mjs> node --test web/app/tests/boot.spec.mjs

The test makes a synthetic run (`lcmsdeconv synth`), processes it natively and in the page
(from file://, through a small harness page with the page's CSP, `boot.js` and `bridge.js`),
compares the results (species count, masses and adduct forms must agree; `results.json`
without timings is compared field by field and its differences listed), checks the View
worker's queries, the export, `LCMS.saveFile`'s download fallback (and the name it returns),
cancel (and a call sent right after it), a small Waters mzMLb file against the native reader,
and on a second page the fallback to the classic worker route and a cancel while the engine
starts; it refuses and reports every request outside `file:`, `blob:` and `data:`, and prints
the folder size, boot time, processing time and memory. `BOOT_SKIP_CANCEL=1` and
`BOOT_SKIP_ROUTES=1` leave out the cancel checks and the second page. On Linux it starts Chromium with a UTF-8 locale (under the C locale Chromium saves
a download with a Chinese name as `download`).

## API (for the user interface)

See the shared contract for the full shapes. In short:

```js
await LCMS.api.boot();                         // {versions, boot_ms, route}
const methods = await LCMS.api.methods();      // [{name, title, title_zh, yaml}]
const info = await LCMS.api.openRun(file, {uvCsv, aliases, assumePolarity});
const bundle = await LCMS.api.process({methodYaml, overrides}, (ev) => show(ev.text));
const {filename, mime, bytes} = await LCMS.api.exportFile('xlsx', {review, options});
await LCMS.saveFile(bytes, filename, mime);    // also Blob or string, e.g. an SVG or PNG of a plot;
                                               // {saved, method, name}: name as saved (the type's
                                               // extension added to a name without one)
const eic = await LCMS.view.eic(mzLo, mzHi, {polarity, rtRange});
const sp = await LCMS.view.spectrum(rtLo, rtHi, {polarity, mzRange, maxPoints});
LCMS.api.cancel();                             // stops Python at once; a fresh worker reopens the run
```

Errors reject with `{code, message, message_zh, detail}`; besides the contract's codes,
`E_ASSETS` means the folder's packed files are missing, damaged or from another build. Events
besides the contract's: `boot:warning {message_zh, detail?}` (the assets could not be checked
because the page is not a secure context, or a run could not be reopened after a cancel).
