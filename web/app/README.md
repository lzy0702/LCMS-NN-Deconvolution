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
refused, from a `blob:` URL as a classic worker) and the View worker from a `blob:` URL.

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
give the same bytes.

The psims wheel is repacked without `gno.obo.gz` and `go.obo.gz` (22 MB of vocabularies
lcmsdeconv does not read); the change is noted in the wheel (`SLIMMED.txt`).

## Test

    PLAYWRIGHT_MODULE=<path to playwright/index.mjs> node --test web/app/tests/boot.spec.mjs

The test makes a synthetic run (`lcmsdeconv synth`), processes it natively and in the page
(from file://, through a small harness page with the page's CSP, `boot.js` and `bridge.js`),
compares the results (species count, masses, `results.json` text without timings), checks the
View worker's queries, the export and cancel, refuses and reports every request outside
`file:`, `blob:` and `data:`, and prints the folder size, boot time, processing time and memory.

## API (for the user interface)

See the shared contract for the full shapes. In short:

```js
await LCMS.api.boot();                         // {versions, boot_ms, route}
const methods = await LCMS.api.methods();      // [{name, title, title_zh, yaml}]
const info = await LCMS.api.openRun(file, {uvCsv, aliases, assumePolarity});
const bundle = await LCMS.api.process({methodYaml, overrides}, (ev) => show(ev.text));
const {filename, mime, bytes} = await LCMS.api.exportFile('xlsx', {review, options});
await LCMS.saveFile(bytes, filename, mime);    // also Blob or string, e.g. an SVG or PNG of a plot
const eic = await LCMS.view.eic(mzLo, mzHi, {polarity, rtRange});
const sp = await LCMS.view.spectrum(rtLo, rtHi, {polarity, mzRange, maxPoints});
LCMS.api.cancel();                             // stops Python at once; a fresh worker reopens the run
```
