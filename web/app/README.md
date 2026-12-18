# lcmsdeconv offline web page (prototype)

The browser version of lcmsdeconv: one folder that a lab PC opens from file:// (double-click
`index.html` in Edge or Chrome). The unchanged lcmsdeconv Python code runs in Pyodide
(CPython compiled to WebAssembly) inside a Web Worker; nothing is installed and nothing leaves
the machine.

## Layout

| Path | What it is |
|---|---|
| `src/index.html`, `src/app.css` | the page: seven tabs (处理, 结果, 审阅, 自由浏览, 二维图, 报告与导出, 说明), status bar, engine notices; every colour is a token of `app.css` (light and dark values) |
| `src/ui/theme.js` | light / dark appearance (跟随系统 · 浅色 · 深色); loaded first in `<head>`, so `<html data-theme>` is set before the first paint |
| `src/ui/store.js` | event bus (`LCMS.bus`), shared helpers, the page state: run, result, review (kept apart from the result), filters, the browser draft of the review |
| `src/ui/shell.js` | tabs, deep links, shortcuts, toasts, the error dialog and the engine notices (a quiet engine, a run the restarted engine could not open again, results dropped) |
| `src/ui/helppanel.js` | the option help (`LCMS.help`): the "?" button of every option (`LCMS.help.trigger(id)`, `data-help`) and the panel at the right edge it opens (`#help-panel`): name, key, what the option does, facts (for a settings row: current, method and default value, type, unit, range, choices), when to change it, and the start of the documentation section with a link to it; docked beside the tabs from a 1200 px wide window, over the page below that; Esc, × or the same "?" closes it. Pages without it (the test harnesses) show no "?" |
| `src/ui/helptext.js` | the texts of the options outside the settings rows (`LCMS.helpText`, keyed by help id); the settings rows' texts come from the engine's settings registry (`settings_meta.py`) |
| `src/ui/tour.js` | the operation guide overlay (`LCMS.tour`, 操作说明): the 「操作说明」 button of the top bar, ? or F1 dim the current tab and ring and number every control group or plot area that has a gesture, with a card "gesture = effect" beside it (small items: the number only, the card on pointing), a bar at the bottom and a list that also names the items scrolled out of view or waiting for a step; 「详细说明」 opens the option help or the documentation section; below 900 px numbers and the list only; Esc, ? or a click on the dimmed page closes it |
| `src/ui/tourtext.js` | the overlay's texts and anchors (`LCMS.tourText`): one entry per control group or plot area of a tab (selector, prerequisite, 1-4 lines), data only; a new control needs a new entry here, not a change of `tour.js` |
| `src/ui/*.js` | the other page modules: settings, sample information, processing, filters, results and review panel, exports, documentation, plots (`plots.js`, `plotexport.js`, `review.js`, `viewer.js`) and the 2D map (`heatmap.js`) |
| `src/heatmap_core.js` | 2D map computation (m/z × time and neutral mass × time) and the species colours; pure, used by the page and packed into the View worker |
| `src/tic_core.js` | TIC without background ions (`regions.tic_exclude` windows, traces, suggestions); pure, used by the page and packed into the View worker |
| `src/bgsub_core.js` | 扣背景 in the viewer: a background spectrum taken off a spectrum (profile by interpolation, centroid within a tolerance); pure, used by the page |
| `src/spectrum_core.js` | a species' average spectrum computed again from the run for a zoomed m/z range (`LCMS.view.sumSpectrum`, the engine's `views.average_spectrum`); pure, packed into the View worker and loaded by `mock_api.js` |
| `src/boot.js` | loads `assets/manifest.js` and the packed chunks, checks every part's SHA-256, keeps the assets as Blobs (`LCMS.assets`) |
| `src/bridge.js` | `LCMS.api` (the Python worker, with its stall watch), `LCMS.view` (the View worker), `LCMS.saveFile` |
| `src/pyworker.js` | the Python worker: starts Pyodide from the asset bytes, installs the wheels, mounts the user's files read-only (WORKERFS at `/in`), runs `lcmsdeconv.web.worker_entry`; runs a packed charge network with onnxruntime-web when Python asks for it (`lcmsNet`, see `lcmsdeconv.web.networks`) |
| `src/net_core.js` | the two likeliest charges of a charge network's output per bin (softmax over the ion classes, ties to the lower charge); pure, packed into the Python worker |
| `src/viewworker.js` | the View worker: EIC, spectrum, species spectrum, scan, chromatogram, 2D map and TIC queries on the run's raw arrays |
| `src/mock_api.js` | a stand-in for the engine, loaded only with `?mock=1` (development and the page tests; it reads `tests/fixtures/mock_data.js`) |
| `vendor/` | uPlot |
| `docs/*.md` | the Chinese documentation, turned into `docs.js` at build time |
| `docs/figures/` | pictures the pages show (put into `docs.js` as data: URLs); the example spectra of `docs/judgements.md` (`judge_<anchor>.png`) are drawn by `scripts/plot_judgement_examples.py` |
| `wheels.json` | pinned inputs: Pyodide 314.0.8 (core files' SHA-256), its wheels (checked against the pinned `pyodide-lock.json`), the PyPI wheels (URL and SHA-256), onnxruntime-web 1.31.1 (two files' SHA-256) and the v6 charge networks (SHA-256 of each `.onnx` and sidecar `.json`) |
| `third_party/onnxruntime-web/` | onnxruntime's `LICENSE` and `ThirdPartyNotices.txt` (v1.31.1), copied into `THIRD_PARTY.txt` when the build packs onnxruntime-web |
| `tests/` | the tests (below), their test pages and `tests/fixtures/` (test data and the scripts that make it) |
| `dist/` | the built folder (not committed) |

The worker sources are packed as assets: file:// cannot start a worker from a file, so
`bridge.js` starts the Python worker from a `data:` URL as a module worker (or, where that is
refused, from a `blob:` URL as a classic worker) and the View worker from a `blob:` URL. When
the module worker starts but Pyodide fails to boot in it, the classic route is tried once more
(not after damaged assets, error code `E_ASSETS`, nor after a cancel). The View worker's packed
source is `heatmap_core.js`, `tic_core.js` and `spectrum_core.js` followed by `viewworker.js`;
the page loads the first two itself (before `src/ui/heatmap.js`).

`LCMS.api.cancel()` terminates the Python worker and boots a fresh one, which opens the last
run again before it takes requests: a call made right after a cancel waits for both. A cancel
while the engine is still starting rejects the calls waiting for it with `E_CANCELLED`. A call
that fails with `E_MEM` (or a failure of Pyodide itself) restarts the worker the same way and
emits `results:dropped`; when the fresh worker cannot open the run again, `run:closed` follows.
The page drops the result it shows in both cases; the review (verdicts, comments, notes,
sample information) is held apart from the result and stays.

## Build

Inputs: the Pyodide 314.0.8 npm package folder (`pyodide-314.0.8.tgz` unpacked), a folder with
Pyodide's own wheels of that release (numpy, scipy, pandas, lxml, h5py, pyyaml, sqlalchemy,
matplotlib and their dependencies, as listed in `wheels.json`) and the pinned PyPI wheels.
Every file is checked against its pinned SHA-256; with `--cache DIR --download` a missing PyPI
wheel is fetched from PyPI (and only from there) into a new sub-folder of `DIR`. For the charge
networks, also the onnxruntime-web 1.31.1 npm package folder (`onnxruntime-web-1.31.1.tgz`
unpacked; `dist/ort.wasm.bundle.min.mjs` and `dist/ort-wasm-simd-threaded.wasm` are packed) and a
folder holding `ladder_v6_window` and `ladder_v6_comb` (`.onnx` with the sidecar `.json`, as the
GPU package exports them); without `--ort` and `--networks` the page reads charges with the comb
estimator only.

    .venv/bin/python -I web/build_app.py --pyodide PYODIDE_DIR --wheels WHEEL_DIR [--wheels DIR ...] \
        [--cache DIR --download] [--font FONT.ttc | --no-font] \
        [--ort ORT_DIR --networks NETWORK_DIR] [--out web/app/dist]

`--pyodide` may be given as `LCMS_PYODIDE_DIR`, the wheel folders as `LCMS_WHEEL_DIRS`
(separated by the system's path separator), `--ort` as `LCMS_ORT_DIR` and `--networks` as
`LCMS_NETWORK_DIR`. An existing output folder is replaced only when it
holds nothing but a previous build.

The build packs into `dist/assets/` (gzip where it saves at least 5 %, base64, parts of 4 MB):
the Pyodide core, the wheels, a wheel of lcmsdeconv made from the working tree (without the
network models), the CJK font for the Word/PDF exports (a subset made by
`web/tools/font_subset.py` where present), the worker sources and, with `--ort` and
`--networks`, onnxruntime-web and the two networks (the boot plan lists them under `ort` and
`networks`, each network with its sidecar; the worker loads them at their first use). It copies
the user interface (`index.html`, `app.css`, `src/**/*.js` except the worker sources and
`net_core.js`, `vendor/`),
writes `docs.js` from `docs/*.md` (plus `docs/isotope_offset_guards.zh.md`), `README.txt`,
`THIRD_PARTY.txt` and `BUILD_INFO.json`, and prints the sizes. Every link between documentation
pages must name a page and heading that exist; `BUILD_INFO.json` lists under
`doc_link_problems` the links, files and pictures that do not. The same inputs give the same
bytes (the font subset is made with `SOURCE_DATE_EPOCH` fixed, so fontTools does not stamp it
with the time of the build).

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
is replaced.

### Agreement with the native program

The page computes with other arithmetic than the native program, so its results agree closely
but not bit for bit. In the page the Gram matrix is summed as a sparse product, numpy has no
BLAS and WebAssembly brings its own math library: sums come out in another order and differ in
their last bits. The native program's own order is not fixed either: OpenBLAS picks its kernels
by CPU and thread count, which is why `tests/test_native_unchanged.py` compares its digests only
where the arithmetic canaries match the machine they were recorded on. Measured on nine
synthetic runs (oligonucleotide, protein, peptide, mzMLb; the page's `results.json` export
against `lcmsdeconv process`, species matched by mass):

- Masses agree to 6e-11 Da or better (7e-13 Da on one peptide run). Compared field by field
  (`results.json` and `species.csv`), the six runs without a threshold case agreed in every
  number to 8.5e-10 relative or better, apart from the residue rows of the mass-trace peak
  tables (last point).
- A decision that sits on its threshold can go the other way, and then more than the last bits
  differ. On one peptide run the page made one candidate more than the native program at a step
  near its threshold; that candidate is not listed in the end. Ids follow the order candidates
  are found, so the listed species had the same masses and amounts (to 2e-11 relative) but each
  later id was one higher in the page (7 of 10 species), also where a text quotes an id (an
  adduct form "on the envelope of 7" in the page, "of 6" natively). On two other runs two weak
  neighbours (4142.79 and 3819.27 Da) swapped ids, and the amount of 4142.79 Da (its
  `total_intensity`, area and percent) differed by 0.48 % (area 14.63 in the page, 14.56
  natively). Every percent is a share of the same total, so every other percent of those two
  runs, the main species' included, differed as well, by about 1e-6 relative. A weak species or
  form listed by only one of the two was not seen on these runs, but is possible.
- A deconvolved mass trace's peak table can differ by more than the last bits. It can have one
  row more or fewer (`m 2320.60`: 3 rows in the page, 2 natively; `m 15914.39`: 6 and 5): the
  extra row is a piece of zero or residue area (about 1e-14) that a valley split leaves, and the
  rows after it are shifted by one, so their codes do not line up row by row. On the run with
  the extra candidate, the first peak of `m 1805.05` started at 1.388 min in the page and at
  0.500 min natively (same area), and `m 1244.52` differed slightly in area and in the start of
  its first peak. The page does not show these tables (it shows the UV and TIC peak tables
  only); these rows appear only in the `results.json` export. The native program writes such
  residue rows as well (24 of the 227 peak rows of the native golden runs, 15 of them of height
  0), and which of them appear depends on the last bits of the trace, so a floor on their height
  would change native outputs.

A native run with `install_speedups()` differs from a plain one only in the last digits (up to
2e-11 Da on the default synthetic oligonucleotide run) and keeps every id: the threshold cases
come from the page's arithmetic as a whole, not from the replaced functions alone. Forms the fit
meets in another order are listed in that order. Ids therefore do not cross-reference a page
report with a native one; compare species by mass and retention time. Review verdicts, comments,
notes and the inclusion choices are matched to species the same way, by polarity, mass and
retention time, not by id (`lcmsdeconv.report.final.checked_review`, `S.reconcile()` in
`src/ui/store.js`, described for users in `docs/export.md#review-matching`), so a different
numbering does not move them to another species.

## mzMLb in Pyodide

pyteomics' mzMLb byte stream (`pyteomics.mzmlb.HDF5ByteBuffer._read`) moves its offset by the
bytes asked for, not by those returned. `io.BufferedReader` believes the raw stream's `tell()`,
and Python 3.14 (natively and in Pyodide) reads in 128 KiB blocks: when the mzML document fits
in one block, the reader's idea of its buffer is off by the overshoot and the XML parser, sent
back to the start, reads from the middle of the document ("Start tag expected"). lcmsdeconv
opens every mzMLb file, natively and in the page, through `lcmsdeconv.io.mzmlb`, a subclass of
pyteomics' stream whose reads move by the bytes returned; pyteomics itself is not patched.
`worker_entry.boot` reports `reader_fixes: ["HDF5ByteBuffer._read"]` in the versions while the
installed pyteomics' own stream overshoots.

## Measured

On the test run (synthetic oligonucleotide, 120 scans, 13.4 MB mzML; 4-core Linux VM, headless
Chromium): the folder is 68 MB in 73 files; the assets load and are checked in 0.4–0.5 s;
Pyodide and lcmsdeconv start in 12–13 s; opening the run takes 1.1 s; processing 31–40 s
(native: 17–23 s); the wasm heap is 196 MB, the browser's processes peak at 1.9 GB resident.

## Test

Run the browser tests from the repository root under a UTF-8 locale (under the C locale
Chromium saves a download with a Chinese name as `download`), with Playwright's module:

    export LANG=C.UTF-8 PLAYWRIGHT_MODULE=<path to playwright/index.mjs>
    node --test web/app/tests/ui.spec.mjs        # the page with ?mock=1: every tab, review, exports, engine notices
    node --test web/app/tests/theme.spec.mjs     # light and dark: tokens, contrast, plots, printing
    node --test web/app/tests/plots.spec.mjs     # review plots and free viewer with pinned spectra (plots_harness.html)
    node --test web/app/tests/spectrum_zoom.spec.mjs  # zoomed spectrum computed again (review, free viewer)
    node --test web/app/tests/heatmap.spec.mjs   # the 2D map (heatmap_harness.html) and its page tab
    node --test web/app/tests/tic_ui.spec.mjs    # background ions left out of the TIC: settings editor, viewer, TIC switch
    node --test web/app/tests/help.spec.mjs      # the option help: a "?" for every option, the panel docked and over the page, keys, contrast
    node --test web/app/tests/tour.spec.mjs      # the operation guide overlay: every tab and state, layout at three widths, keys, contrast, every control covered
    node --test web/app/tests/boot.spec.mjs      # the built folder: Pyodide end to end (build first)
    NET_MODELS=DIR node --test web/app/tests/network.spec.mjs  # the built folder's charge networks against native runs
    node web/app/tests/heatmap_core.test.mjs     # 2D map computation, plain Node
    node web/app/tests/tic_core.test.mjs         # TIC exclusion, plain Node, compared with the Python side
    node web/app/tests/bgsub_core.test.mjs       # background subtraction, plain Node
    node web/app/tests/spectrum_core.test.mjs    # species spectrum, plain Node, compared with the Python side
    node web/app/tests/compare_core.test.mjs     # result comparison: settings, matching, table, plain Node
    node web/app/tests/net_core.test.mjs         # a network's two likeliest charges, plain Node, compared with the Python side
    node web/app/tests/report_template_core.test.mjs  # report templates, plain Node, compared with the Python side
    node --test web/app/tests/fixtures.test.mjs  # when the generated test data are made again

The plots harness (`tests/plots_harness.html?mode=review|viewer|unit`) draws a synthetic run made
in the page itself; `&pols=2` gives it scans of both polarities in turn and `&kind=centroid`
centroid scans (the pinned spectra's polarity and stick cases in plots.spec).

The page tests read generated data that is not kept in the repository:
`tests/fixtures/mock_data.js` (the `?mock=1` data, about 11 MB, made by
`fixtures/make_mock_data.py` from two small synthetic runs), `tests/fixtures/heatmap_fixture.js`
(the 2D map's test run, about 1.4 MB, made by `fixtures/make_heatmap_fixture.py`) and
`tests/fixtures/docs_fixture.js` (the documentation as the build makes it, made by
`fixtures/make_docs_fixture.py`). A spec that needs a missing file makes it through
`tests/fixtures/ensure_fixtures.mjs` (about half a minute, the same bytes every time; specs
running at the same time wait for each other):

    import { ensureFixture, fixtureSkip } from './fixtures/ensure_fixtures.mjs';
    const NO_FIXTURE = fixtureSkip('mock_data');   // or 'heatmap': '' once the file is there

`make_mock_data.py` sets `FIXTURE_FORMAT` and writes it in the file's first line; a `mock_data.js`
of another format (left from an older checkout) is made again. Raise the number when the data the
tests read change shape. `mock_data.js` and `heatmap_fixture.js` are also made again when a file of
the package (`src/lcmsdeconv`) or their script changed since they were made: the digest of those
files is kept next to each (`<file>.inputs`), so that bundles and settings rows (with their help
texts) never lag behind the package.

`PYTHON` names the interpreter that has the package's dependencies (default: this working tree's
`.venv`), `LCMS_FIXTURES=skip` skips the tests whose file is missing (or of another format)
instead of making it and uses one made from other package files as it is, and
`LCMS_FIXTURE_TIMEOUT_S` bounds the wait. `docs_fixture.js` needs only the standard library and
takes well under a second; the first `ensureFixture('docs')` of each test process makes it again
from the current `docs/*.md`, so the tests always see the pages as they are (with
`LCMS_FIXTURES=skip` an existing file is used as it is, and a missing one is still made).

`boot.spec.mjs` makes a synthetic run (`lcmsdeconv synth`), processes it natively and in the
page (from file://, through a small harness page with the page's CSP, `boot.js` and
`bridge.js`), compares the results (species count, masses and adduct forms must agree;
`results.json` without timings is compared field by field and its differences listed), checks
the View worker's queries (also the 2D maps and the TIC queries), the export, `LCMS.saveFile`'s
download fallback (and the name it returns), cancel (and a call sent right after it), a small
Waters mzMLb file against the native reader, and on a second page the fallback to the classic
worker route and a cancel while the engine starts; it refuses and reports every request outside
`file:`, `blob:` and `data:`, and prints the folder size, boot time, processing time and
memory. Without a built folder (`APP_DIST`, default `web/app/dist`) those tests fail with the
reason; its last test needs no build (the bridge with a stand-in Python worker: the order of
the processed store and `process:done`, the stall watch, `results:dropped`, `run:closed`).
`BOOT_SKIP_CANCEL=1` and `BOOT_SKIP_ROUTES=1` leave out the cancel checks and the second page.

`network.spec.mjs` needs a folder built with `--ort` and `--networks` and the same networks in
`NET_MODELS` for the native runs: it processes a small synthetic protein run natively
(`lcmsdeconv process --model`) and in the page with `deconvolution.model` set to each network,
and compares the species (count, masses within 2 ppm); it also checks that both networks are in
the boot plan and registered by Python, that the method records the network, and that a network
the page does not pack is refused with `E_METHOD`. `NET_VIEWS` picks the networks.

## API (for the user interface)

See the shared contract for the full shapes. In short:

```js
await LCMS.api.boot();                         // {versions, boot_ms, route}
const methods = await LCMS.api.methods();      // [{name, title, title_zh, yaml}]
const info = await LCMS.api.openRun(file, {uvCsv, aliases, assumePolarity});
const bundle = await LCMS.api.process({methodYaml, overrides}, (ev) => show(ev.text));
const t = await LCMS.api.target(spec);         // the sample's computed values (see docs/sample.md)
const lib = await LCMS.api.targetLibrary();    // residue codes, spacers, end groups, notations
const rows = await LCMS.api.targetRows(text, {backbone, linkageConvention, endGroups, massKind});
                                               // rows pasted from a paper's table: name, sequence,
                                               // the table's mass and the computed values per row
const {filename, mime, bytes} = await LCMS.api.exportFile('xlsx', {review, options});
await LCMS.saveFile(bytes, filename, mime);    // also Blob or string, e.g. an SVG or PNG of a plot;
                                               // {saved: true, method, name} (name as saved, the type's
                                               // extension added to a name without one) or
                                               // {saved: false, cancelled: true}
const eic = await LCMS.view.eic(mzLo, mzHi, {polarity, rtRange});
const sp = await LCMS.view.spectrum(rtLo, rtHi, {polarity, mzRange, maxPoints, channel});
                                               // channel (optional): one query of it in the worker at a time
const part = await LCMS.view.sumSpectrum({polarity, rt, scans, mzRange, lo, hi, maxPoints, channel});
                                               // a species' spectrum (view.spectrum's rt, scans, mz_range)
                                               // for [lo, hi]: {mz, y, gaps, complete, points, scans, range, ms}
const map = await LCMS.view.heatmap({id, kind: 'mz', polarity, t0, t1, y0, y1, nx, ny,
                                     yscale: 'linear', agg: 'sum'});   // grid: Float32Array
const tic = await LCMS.view.tic({op: 'trace', polarity, entries, kind: 'tic'});
LCMS.view.ready(); LCMS.view.info();           // synchronous: the store the View worker holds
LCMS.api.health(); LCMS.api.keepWaiting();     // the stall watch; 继续等待 counts again from now
LCMS.api.cancel();                             // stops Python at once; a fresh worker reopens the run
```

Errors reject with `{code, message, message_zh, detail}`; besides the contract's codes,
`E_ASSETS` means the folder's packed files are missing, damaged or from another build,
`E_STALE` that a view query was replaced by a newer one on the same channel, and `E_MISMATCH`
that `sumSpectrum` found another number of scans in the time range than the result names
(`detail: {expected, found}`; the page then keeps the result's points). Events besides the
contract's: `boot:warning {message_zh, detail}` (the assets could not be checked because the
page is not a secure context, the raw-data view was not updated, or a run could not be opened
again), `run:closed {reason, after, message_zh, detail}`, `results:dropped {reason, code, op,
message_zh}`, `engine:stalled {op, quiet_ms, counted_ms, threshold_ms, last_text, message_zh}`
and `engine:resumed {op, quiet_ms}`. The page shows the last four as a notice under the top bar
(`src/ui/shell.js`). The 2D map tab listens to `heatmap:show {species_id?, kind?}` (the review
panel's 「在二维图中查看」) and emits `viewer:goto` and `species:select {species_id, source:
'heatmap'}`; it reads the ions left out of the TIC from `LCMS.store.ticExclude` (the valid
`regions.tic_exclude` entries the settings panel holds; null before a method is shown, then the
result's `tic_exclude.entries`), and asks again on `tic:exclude-changed {entries, windows(polarity),
all, invalid}`, which the settings panel emits. The free viewer pins the spectrum it shows on `viewer:pin`
(the key P on its tab) and keeps the pinned spectra in the review (`viewer_pins`, through
`LCMS.store.pins()` and `setPins()`). The option help panel emits `help:changed {id, open,
docked}` when it opens, shows another option, closes or moves between docked and over the page.
