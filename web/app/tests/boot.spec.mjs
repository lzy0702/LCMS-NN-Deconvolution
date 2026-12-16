// End-to-end test of the built offline page in headless Chromium (Playwright), from file://.
//
// Build the folder first (see web/app/README.md), then run from the repository root:
//
//   PLAYWRIGHT_MODULE=<path to playwright/index.mjs> node --test web/app/tests/boot.spec.mjs
//
// What it does:
//   1. makes a synthetic run with the repository's own program (lcmsdeconv synth) and processes
//      it natively with a bundled method (lcmsdeconv process);
//   2. writes a small harness page into the built folder (_harness.html: the page's CSP, boot.js
//      and bridge.js only, so it does not depend on the user interface files) and opens it from
//      file://; every request outside file:, blob: and data: is recorded and refused;
//   3. boots Pyodide from the packed assets, opens the run (a File made in the page from the
//      file's bytes), processes it with the same bundled method and compares the result with the
//      native run: the species count, the species masses and the identified adduct forms (the
//      same forms, amounts within 1e-6 relative) must agree; results.json (timings left out,
//      adduct forms in one order) is compared field by field and its differences listed
//      (Pyodide forms the fit's Gram matrix in another summation order than native BLAS, so
//      numbers may differ in their last digits);
//   4. checks the View worker: it holds the run as opened, and once process:done has fired the run
//      as processing read it (source 'processed'); its chromatograms, EIC, spectrum and scan
//      queries; the 2D maps (m/z and neutral mass, LCMS.view.heatmap) and the TIC without
//      background ions (LCMS.view.tic: suggestions and a trace), with their times; the heartbeat
//      during processing; the results.json export, the download fallback of LCMS.saveFile (a
//      Chinese file name; the extension added to a name without one), and cancel (terminate and
//      reboot; a request sent right after the cancel waits until the fresh worker has the run
//      open again);
//   5. opens a small Waters mzMLb file (written with the repository's test helper, its mzML
//      document under 128 KiB) and compares the run with the native reader's;
//   6. on a second page: the module worker route made to fail after it has started (its boot
//      message spoiled), so that the classic route must take over; and a cancel while the
//      engine boots, which must reject the request waiting for that boot;
//   7. prints the folder size, the asset load, boot and processing times and the memory used
//      (wasm heap, page JS heap, and the resident memory of the browser's processes, sampled
//      every second while processing).
// The last test needs no built folder: bridge.js from the sources with a stand-in Python worker
// (the same messages, no Pyodide) and the View worker as the build packs it (heatmap_core.js,
// tic_core.js, spectrum_core.js, viewworker.js). It checks the order of the processed store and process:done, a
// view query waiting for a store on its way, the newest-only channel of LCMS.view.heatmap, the
// stall watch (engine:stalled / engine:resumed; a hidden page's time does not count), the restart
// after E_MEM (results:dropped) and a run that cannot be opened again after a cancel (run:closed).
//
// Environment:
//   APP_DIST           built folder (default: web/app/dist)
//   PLAYWRIGHT_MODULE  path or name of the playwright module (default: "playwright")
//   BOOT_PRESET        synth preset (default oligo) and BOOT_METHOD the bundled method
//                      (default iprp_neg_oligo)
//   BOOT_KEEP          keep the temporary folder (prints its path)
//   BOOT_SKIP_CANCEL   skip the cancel tests
//   BOOT_SKIP_ROUTES   skip the second page (route fallback, cancel while booting)

import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..', '..');
const DIST = path.resolve(process.env.APP_DIST || path.join(REPO, 'web', 'app', 'dist'));
const PRESET = process.env.BOOT_PRESET || 'oligo';
const METHOD = process.env.BOOT_METHOD || 'iprp_neg_oligo';
const LCMS = path.join(REPO, '.venv', 'bin', 'lcmsdeconv');
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');

const NO_DIST = fs.existsSync(path.join(DIST, 'assets', 'manifest.js')) ? '' :
  `no built folder at ${DIST}; run web/build_app.py first or set APP_DIST`;
function needDist() { if (NO_DIST) throw new Error(NO_DIST); }

function log(...a) { console.log('#', ...a); }
function mb(n) { return Math.round(n / 1e5) / 10; }

const CSP = "default-src 'none'; script-src 'self' file: blob: data: 'wasm-unsafe-eval' 'unsafe-eval'; " +
  "worker-src blob: data:; connect-src blob: data:; img-src blob: data:; font-src blob: data:; " +
  "style-src 'self' file: 'unsafe-inline'; base-uri 'none'; form-action 'none'";
const HARNESS = `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${CSP}">
<title>lcmsdeconv 引擎测试</title></head>
<body><input id="f" type="file"><input id="u" type="file">
<script src="src/boot.js"></script>
<script src="src/bridge.js"></script>
</body></html>
`;

function folderSize(dir) {
  let n = 0, size = 0;
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) { const r = folderSize(p); n += r.n; size += r.size; }
    else if (e.name !== '_harness.html') { n++; size += fs.statSync(p).size; }
  }
  return { n, size };
}

// resident memory of the browser: every process below this test's own (the browser Playwright
// started and its children; ps on Linux and macOS). Shared pages count once per process, so
// this is an upper bound.
function browserRssMb() {
  try {
    const rows = execFileSync('ps', ['-eo', 'pid=,ppid=,rss='], { encoding: 'utf8' })
      .trim().split('\n').map((l) => l.trim().split(/\s+/).map(Number));
    const kids = new Map();
    for (const [p, pp] of rows) { if (!kids.has(pp)) kids.set(pp, []); kids.get(pp).push(p); }
    const rss = new Map(rows.map(([p, , r]) => [p, r]));
    let total = 0;
    const todo = [...(kids.get(process.pid) || [])];
    while (todo.length) { const p = todo.pop(); total += rss.get(p) || 0; todo.push(...(kids.get(p) || [])); }
    return Math.round(total / 1024);
  } catch (e) { return null; }
}

// results.json as compared: timings (and an engine block) left out, and the identified adduct
// forms in one order (parent mass, adduct): they are listed in the order the fit met them, which
// the last digits of the fit can change (natively too, with another BLAS summation order)
function normaliseResults(text) {
  const d = JSON.parse(text);
  delete d.timings;
  delete d.engine;
  const forms = d.adduct_forms && d.adduct_forms.forms;
  if (Array.isArray(forms)) forms.sort((a, b) => formKey(a).localeCompare(formKey(b)));
  return JSON.stringify(d, null, 2);
}

function formKey(f) {
  return `${Number(f.parent_mass).toFixed(3).padStart(12, '0')} ${f.adduct} ${f.how}`;
}

// every difference between two parsed JSON values: numbers as {where, a, b, rel}, anything
// else as a text line
function jsonDiff(a, b, where = '', out = []) {
  if (typeof a !== typeof b || Array.isArray(a) !== Array.isArray(b) || (a === null) !== (b === null)) {
    out.push(`${where || '/'}: ${JSON.stringify(a)?.slice(0, 120)} != ${JSON.stringify(b)?.slice(0, 120)}`);
    return out;
  }
  if (a && typeof a === 'object') {
    const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
    for (const k of keys) jsonDiff(a[k], b[k], `${where}/${k}`, out);
    return out;
  }
  if (typeof a === 'number' && typeof b === 'number') {
    if (a !== b && !(Number.isNaN(a) && Number.isNaN(b))) {
      const rel = Math.abs(a - b) / Math.max(Math.abs(a), Math.abs(b), 1e-300);
      out.push({ where, a, b, rel });
    }
    return out;
  }
  if (a !== b) out.push(`${where}: ${JSON.stringify(a).slice(0, 120)} != ${JSON.stringify(b).slice(0, 120)}`);
  return out;
}

const WORK = fs.mkdtempSync(path.join(os.tmpdir(), 'lcms-boot-'));
const summary = { preset: PRESET, method: METHOD };

test('native reference run', () => {
  needDist();
  const env = { ...process.env, OMP_NUM_THREADS: '2', OPENBLAS_NUM_THREADS: '2' };
  let t = Date.now();
  execFileSync('nice', ['-n', '10', LCMS, 'synth', '--preset', PRESET, '--minutes', '1.0', '--peaks', '2',
    '--rate', '2', '--seed', '1', '--out', path.join(WORK, 'synth')], { env, stdio: 'pipe' });
  summary.synth_s = (Date.now() - t) / 1000;
  const method = path.join(REPO, 'src', 'lcmsdeconv', 'configs', `${METHOD}.yaml`);
  t = Date.now();
  execFileSync('nice', ['-n', '10', LCMS, 'process', path.join(WORK, 'synth', 'run.mzML'), '--method', method,
    '--out', path.join(WORK, 'native'), '--no-report', '--quiet'], { env, stdio: 'pipe' });
  summary.native_process_s = (Date.now() - t) / 1000;
  summary.run_mb = mb(fs.statSync(path.join(WORK, 'synth', 'run.mzML')).size);
  assert.ok(fs.existsSync(path.join(WORK, 'native', 'results.json')));
  // a Waters mzMLb run (function 1 and a lockspray function), and the native reader's RunInfo
  const py = `
import json, sys, warnings
from pathlib import Path
warnings.simplefilter("ignore")
sys.path.insert(0, sys.argv[1])
from test_io_mzmlb import _scans, _write
import h5py
from lcmsdeconv.web.api import Session
p = _write(Path(sys.argv[2]), _scans())
with h5py.File(p, "r") as h5:
    xml_bytes = int(h5["mzML"].shape[0])
info = Session().open_run(str(p))
keep = ("n_scans", "rt_range", "mz_range", "polarities", "ms_levels", "waters_functions")
print(json.dumps({"xml_bytes": xml_bytes, "info": {k: info.get(k) for k in keep}}))
`;
  const out = execFileSync(path.join(REPO, '.venv', 'bin', 'python'), ['-c', py, path.join(REPO, 'tests'),
    path.join(WORK, 'waters run.mzMLb')], { env, encoding: 'utf8' });
  summary.mzmlb_native = JSON.parse(out.trim().split('\n').pop());
});

test('the built page boots Pyodide from file://, processes the run as the native program does', async () => {
  needDist();
  const size = folderSize(DIST);
  summary.folder = { files: size.n, mb: mb(size.size) };
  fs.writeFileSync(path.join(DIST, '_harness.html'), HARNESS);
  // a UTF-8 locale: under the C locale Chromium on Linux saves a download with a Chinese
  // name as "download" (Windows and macOS keep the name)
  const env = { ...process.env };
  if (!/utf-?8/i.test(env.LC_ALL || env.LANG || '')) env.LC_ALL = env.LANG = 'C.UTF-8';
  const browser = await chromium.launch({ env });
  const context = await browser.newContext({ acceptDownloads: true });
  const outside = [];
  const protocols = new Set();
  const allowed = (u) => /^(file|blob|data):/.test(u);
  context.on('request', (r) => { protocols.add(new URL(r.url()).protocol); if (!allowed(r.url())) outside.push(r.url()); });
  await context.route('**/*', (route) => {
    const u = route.request().url();
    if (allowed(u)) return route.continue();
    outside.push(u);
    return route.abort();
  });
  const page = await context.newPage();
  const pageErrors = [];
  const consoleErrors = [];
  page.on('pageerror', (e) => pageErrors.push(String(e)));
  page.on('console', (m) => {
    if (m.type() === 'error') consoleErrors.push(m.text().slice(0, 300));
    else if (m.text().startsWith('[lcms]')) log(m.text().slice(0, 300));
  });
  try {
    const t0 = Date.now();
    await page.goto(pathToFileURL(path.join(DIST, '_harness.html')).href);
    await page.evaluate(() => {
      const t0 = performance.now();
      const say = (name) => (e) => console.log('[lcms] ' + Math.round(performance.now() - t0) + ' ms ' + name + ' ' +
        JSON.stringify(e).slice(0, 200));
      ['boot:ready', 'boot:error', 'run:opened', 'process:progress', 'process:error'].forEach((n) => window.LCMS.bus.on(n, say(n)));
      let last = '';
      window.LCMS.bus.on('boot:progress', (e) => {
        const k = e.stage + ' ' + (e.text_zh || '');
        if (e.stage === 'engine' && k !== last) { last = k; say('boot:progress')(e); }
      });
    });
    const assets = await page.evaluate(() => window.LCMS.assets.ready.then((r) => r.stats));
    summary.assets = { wall_ms: Date.now() - t0, ...assets };
    log('assets', JSON.stringify(summary.assets));
    assert.equal(assets.verified, true, 'parts checked with SHA-256');

    // boot
    const boot = await page.evaluate(async () => {
      const events = [];
      window.LCMS.bus.on('boot:progress', (e) => events.push(e));
      const t = performance.now();
      const r = await window.LCMS.api.boot();
      return { ms: Math.round(performance.now() - t), r, stages: events.length };
    });
    summary.boot = { ms: boot.ms, worker_ms: boot.r.boot_ms, route: boot.r.route, versions: boot.r.versions };
    log('boot', JSON.stringify(summary.boot));
    assert.equal(boot.r.route, 'module', 'the data: module worker route works on file://');
    assert.ok(!boot.r.versions.api_error, 'lcmsdeconv.web.api imports: ' + (boot.r.versions.api_error || ''));
    assert.match(boot.r.versions.python, /^3\.14/);

    // methods, open, process
    const methods = await page.evaluate(() => window.LCMS.api.methods());
    const names = methods.map((m) => m.name);
    log('methods', names.join(', '));
    assert.ok(names.includes(METHOD), `bundled method ${METHOD} listed`);
    const run = fs.readFileSync(path.join(WORK, 'synth', 'run.mzML'));
    await page.setInputFiles('#f', { name: 'run.mzML', mimeType: 'application/xml', buffer: run });
    const opened = await page.evaluate(async () => {
      const V = window.LCMS.view;
      let atOpened = null;
      const on = () => { atOpened = { ready: V.ready(), source: V.info() && V.info().source }; };
      window.LCMS.bus.on('run:opened', on);
      const t = performance.now();
      const info = await window.LCMS.api.openRun(document.getElementById('f').files[0]);
      window.LCMS.bus.off('run:opened', on);
      return { ms: Math.round(performance.now() - t), info, at_opened: atOpened };
    });
    summary.open_ms = opened.ms;
    log('open', opened.ms, 'ms', JSON.stringify({ n_scans: opened.info.n_scans, rt: opened.info.rt_range, mz: opened.info.mz_range }));
    assert.ok(opened.info.n_scans > 0);
    assert.deepEqual(opened.at_opened, { ready: true, source: 'opened' }, 'at run:opened the View worker holds the run (ready() and info() synchronous)');
    // the View worker holds the run as opened, with the 2D map, TIC and spectrum modules packed in
    const openedView = await page.evaluate(() => window.LCMS.view.whenLoaded().then((i) => ({ source: i.source, scans: i.scans, modules: i.modules })));
    summary.view_opened = openedView;
    assert.equal(openedView.source, 'opened');
    assert.equal(openedView.scans, opened.info.n_scans);
    assert.deepEqual(openedView.modules, { heatmap: true, tic: true, spectrum: true },
                     'heatmap_core.js, tic_core.js and spectrum_core.js in the View worker');

    let peakRss = 0;
    const rssTimer = setInterval(() => { peakRss = Math.max(peakRss, browserRssMb() || 0); }, 1000);
    const res = await page.evaluate(async (name) => {
      const m = (await window.LCMS.api.methods()).find((x) => x.name === name);
      const progress = [];
      const busEvents = [];
      window.LCMS.bus.on('process:progress', (e) => busEvents.push(e));
      // what a page reads when process:done fires: the processed store, also for a 2D map asked then
      const atDone = {};
      window.LCMS.bus.on('process:done', () => {
        atDone.sync = { ready: window.LCMS.view.ready(), source: window.LCMS.view.info() && window.LCMS.view.info().source };
        atDone.source = window.LCMS.view.whenLoaded().then((i) => i.source);
        atDone.map = window.LCMS.view.heatmap({ id: 5, kind: 'mz', polarity: null, t0: 0, t1: 1e9, y0: 0, y1: 1e5, nx: 50, ny: 50, yscale: 'linear', agg: 'sum' })
          .then((mp) => ({ id: mp.id, scans_used: mp.scans_used }), (e) => ({ error: e }));
      });
      const t = performance.now();
      const bundle = await window.LCMS.api.process({ methodYaml: m.yaml, overrides: {} }, (ev) => progress.push(ev));
      const ms = Math.round(performance.now() - t);
      window.__bundle = bundle;
      const sp = bundle.species || {};
      const viewAfter = await window.LCMS.view.whenLoaded();
      return {
        at_done: { sync: atDone.sync, source: await atDone.source, map: await atDone.map },
        view_after: { source: viewAfter.source, scans: viewAfter.scans },
        ms, progress, bus: busEvents.length, schema: bundle.schema,
        n_species: Object.keys(sp).length, n_rows: (bundle.rows || []).length,
        masses: Object.values(sp).map((s) => s.mass),
        results: bundle.files && bundle.files['results.json'],
        files: Object.keys(bundle.files || {}),
        first: Object.values(sp)[0] || null,
        stats: window.LCMS.api.stats(),
        js_heap: performance.memory ? performance.memory.usedJSHeapSize : null
      };
    }, METHOD).finally(() => clearInterval(rssTimer));
    summary.process = { ms: res.ms, progress_events: res.progress.length, n_species: res.n_species, files: res.files,
      heartbeat: res.stats.health.heartbeat, beats: res.stats.health.beats, longest_gap_ms: res.stats.health.longest_gap_ms,
      viewstore_ms: res.stats.viewstore_ms,
      at_done: res.at_done, view_after: res.view_after };
    summary.memory = { wasm_heap_mb: mb(res.stats.heap_bytes || 0), main_js_heap_mb: mb(res.js_heap || 0), browser_rss_mb: browserRssMb(), browser_rss_peak_mb: peakRss };
    log('process', JSON.stringify(summary.process));
    log('memory', JSON.stringify(summary.memory));
    assert.equal(res.schema, 'lcmsdeconv.web.bundle/1');
    assert.ok(res.progress.length > 0, 'progress events while Python runs');
    assert.equal(res.bus, res.progress.length, 'process:progress events on the bus');
    assert.equal(res.at_done.source, 'processed', 'at process:done the View worker holds the processed run');
    assert.deepEqual(res.at_done.sync, { ready: true, source: 'processed' }, 'and LCMS.view.info() says so at once');
    assert.equal(res.at_done.map.id, 5, 'a 2D map asked at process:done answers, with its id');
    assert.equal(res.at_done.map.scans_used, res.view_after.scans, 'and reads the processed run');
    assert.ok(res.stats.health.heartbeat && res.stats.health.heartbeat.hooked.length > 0,
      'the heartbeat is hooked on the fit: ' + JSON.stringify(res.stats.health.heartbeat));
    assert.ok(res.stats.health.beats > 0, 'heartbeats while the fit runs');
    assert.equal(res.stats.health.stalled, false);

    // against the native run
    const nativeText = fs.readFileSync(path.join(WORK, 'native', 'results.json'), 'utf8');
    const native = JSON.parse(nativeText);
    assert.ok(res.results, 'results.json text in the bundle');
    const web = JSON.parse(res.results);
    summary.compare = { native_species: native.species.length, web_species: web.species.length, bundle_species: res.n_species };
    assert.equal(web.species.length, native.species.length, 'species count');
    assert.equal(res.n_species, native.species.length, 'bundle species count');
    const nm = native.species.map((s) => s.mass).sort((a, b) => a - b);
    const wm = web.species.map((s) => s.mass).sort((a, b) => a - b);
    const worst = nm.reduce((w, m, i) => Math.max(w, Math.abs(m - wm[i]) / m), 0);
    summary.compare.max_mass_rel_diff = worst;
    assert.ok(worst <= 1e-6, `species masses within 1e-6 relative (worst ${worst})`);
    // the same adduct forms, with the same amounts
    const forms = (r) => new Map(((r.adduct_forms || {}).forms || []).map((f) => [formKey(f), f.amount]));
    const nf = forms(native), wf = forms(web);
    assert.deepEqual([...wf.keys()].sort(), [...nf.keys()].sort(), 'the same adduct forms');
    const worstForm = [...nf].reduce((w, [k, v]) => Math.max(w, Math.abs(v - wf.get(k)) / Math.max(Math.abs(v), 1e-300)), 0);
    summary.compare.adduct_forms = nf.size;
    summary.compare.max_form_amount_rel_diff = worstForm;
    assert.ok(worstForm <= 1e-6, `adduct form amounts within 1e-6 relative (worst ${worstForm})`);
    const a = normaliseResults(nativeText), b = normaliseResults(res.results);
    summary.compare.results_json_identical = a === b;
    if (a !== b) {
      // Pyodide forms the fit's Gram matrix in another order than native BLAS: numbers then
      // differ in the last digits; anything else (a form kept or not) is listed for a person
      const diffs = jsonDiff(JSON.parse(a), JSON.parse(b));
      const nums = diffs.filter((d) => typeof d === 'object');
      const big = nums.filter((d) => d.rel > 1e-9);
      summary.compare.numbers_differing = nums.length;
      summary.compare.max_number_rel_diff = nums.reduce((w, d) => Math.max(w, d.rel), 0);
      summary.compare.other_differences = big.map((d) => `${d.where}: ${d.a} != ${d.b} (rel ${d.rel.toExponential(2)})`)
        .concat(diffs.filter((d) => typeof d !== 'object')).slice(0, 40);
    }
    log('compare', JSON.stringify(summary.compare));

    // View worker
    const view = await page.evaluate(async (sp) => {
      const V = window.LCMS.view;
      const out = {};
      let t = performance.now();
      const ch = await V.chromatograms();
      out.chrom = ch.map((c) => ({ key: c.key, kind: c.kind, n: c.t.length, t: c.t.constructor.name }));
      out.chrom_ms = Math.round(performance.now() - t);
      const st = (sp && sp.view && sp.view.states && sp.view.states[0]) || null;
      if (st) {
        t = performance.now();
        const e = await V.eic(st.mz_lo, st.mz_hi, { polarity: sp.polarity });
        out.eic_ms = Math.round((performance.now() - t) * 10) / 10;
        let imax = 0;
        for (let i = 1; i < e.y.length; i++) if (e.y[i] > e.y[imax]) imax = i;
        out.eic = { n: e.t.length, apex_rt: e.t[imax], type: e.y.constructor.name };
        out.apex = sp.rt_apex;
        // the bundle's own EIC of that state, made in Python from the same scans
        const be = st.eic;
        if (be && be.t && be.t.length) {
          let bmax = 0;
          for (let i = 1; i < be.y.length; i++) if (be.y[i] > be.y[bmax]) bmax = i;
          out.bundle_eic_apex = be.t[bmax];
        }
        const w = sp.view.rt_window || [sp.rt_start, sp.rt_end];
        t = performance.now();
        const s = await V.spectrum(w[0], w[1], { polarity: sp.polarity, maxPoints: 4000 });
        out.spectrum_ms = Math.round((performance.now() - t) * 10) / 10;
        let smax = 0;
        for (let i = 1; i < s.y.length; i++) if (s.y[i] > s.y[smax]) smax = i;
        out.spectrum = { n: s.mz.length, scans: s.scans, top_mz: s.mz[smax] };
        t = performance.now();
        const full = await V.spectrum(-1e9, 1e9, { maxPoints: 20000 });
        out.full_spectrum = { n: full.mz.length, scans: full.scans, ms: Math.round((performance.now() - t) * 10) / 10 };
        const sc = await V.scanAt(sp.rt_apex, { polarity: sp.polarity });
        out.scan = { index: sc.index, rt: sc.rt, n: sc.mz.length };
      }
      return out;
    }, res.first);
    summary.view = view;
    log('view', JSON.stringify(view));
    assert.ok(view.chrom.length > 0, 'chromatograms');
    assert.equal(view.chrom[0].t, 'Float64Array');
    assert.ok(view.eic && view.eic.n > 0, 'EIC');
    assert.ok(Math.abs(view.eic.apex_rt - view.apex) < 0.2, 'EIC apex near the species apex');
    assert.ok(view.spectrum.n > 0 && view.spectrum.scans > 0, 'spectrum');
    assert.ok(view.full_spectrum.n <= 20000, 'spectrum cut down to maxPoints');
    assert.ok(view.scan.n > 0, 'scan');

    // 2D maps and the TIC without background ions, in the View worker
    const maps = await page.evaluate(async (masses) => {
      const V = window.LCMS.view;
      const info = await V.whenLoaded();
      const pol = info.polarities.length === 1 ? info.polarities[0] : null;
      const base = { polarity: pol, t0: info.rt_range[0], t1: info.rt_range[1], yscale: 'linear', agg: 'sum' };
      const out = { polarity: pol };
      const ms = (t) => Math.round((performance.now() - t) * 10) / 10;
      let t = performance.now();
      const mz = await V.heatmap({ ...base, id: 21, kind: 'mz', y0: info.mz_range[0], y1: info.mz_range[1], nx: 1200, ny: 700 });
      out.mz = { ms: ms(t), core_ms: mz.ms, id: mz.id, nx: mz.nx, ny: mz.ny, grid: mz.grid.constructor.name, cells: mz.grid.length,
        nonzero: mz.nonzero, scans_used: mz.scans_used, max: mz.max };
      t = performance.now();
      const mzLog = await V.heatmap({ ...base, id: 22, kind: 'mz', y0: info.mz_range[0], y1: info.mz_range[1], nx: 1200, ny: 700, yscale: 'log', agg: 'max' });
      out.mz_again = { ms: ms(t), core_ms: mzLog.ms, nonzero: mzLog.nonzero };
      const lo = Math.min(...masses), hi = Math.max(...masses);
      t = performance.now();
      const neu = await V.heatmap({ ...base, id: 23, kind: 'neutral', y0: Math.max(100, lo * 0.7), y1: hi * 1.3, nx: 600, ny: 700,
        zmin: 1, zmax: 40, evidenceFloor: 0.05, singleCharge: false });
      // the brightest row of the neutral map, against the species' masses
      const rows = new Float64Array(neu.ny);
      for (let r = 0; r < neu.ny; r++) for (let c = 0; c < neu.nx; c++) rows[r] += neu.grid[r * neu.nx + c];
      let best = 0;
      for (let r = 1; r < neu.ny; r++) if (rows[r] > rows[best]) best = r;
      const mass = neu.y0 + (best + 0.5) * (neu.y1 - neu.y0) / neu.ny;
      const near = masses.reduce((w, m) => Math.min(w, Math.abs(m - mass) / m), Infinity);
      out.neutral = { ms: ms(t), core_ms: neu.ms, id: neu.id, nx: neu.nx, ny: neu.ny, coarsened: neu.coarsened, groups: neu.groups,
        brightest_mass: Math.round(mass * 10) / 10, nearest_species_rel: near };
      t = performance.now();
      const sug = await V.tic({ op: 'suggest', polarity: pol, opts: { bundle: window.__bundle } });
      out.suggest = { ms: ms(t), core_ms: sug.ms, is_array: Array.isArray(sug), n: sug.length,
        first: sug[0] ? { mz: sug[0].mz, share: sug[0].share, label: sug[0].label || null } : null };
      const entries = sug.length ? sug.slice(0, 3).map((x) => x.entry) : [{ mz: info.mz_range[0] + 1, tol: 0.5, tol_unit: 'Da' }];
      t = performance.now();
      const tr = await V.tic({ op: 'trace', polarity: pol, entries, kind: 'tic' });
      out.trace = { ms: ms(t), core_ms: tr.ms, n: tr.t.length, type: tr.t.constructor.name, removed_share: tr.removed_share, windows: tr.windows.length };
      try { await V.tic({ op: 'trace', polarity: pol, entries: [{ mz: 'x' }] }); out.bad_entry = 'accepted'; } catch (e) { out.bad_entry = e.code + ' ' + e.message_zh; }
      return out;
    }, res.masses);
    summary.maps = maps;
    log('maps', JSON.stringify(maps));
    assert.equal(maps.mz.id, 21, 'the request id comes back');
    assert.equal(maps.mz.grid, 'Float32Array');
    assert.equal(maps.mz.cells, maps.mz.nx * maps.mz.ny);
    assert.ok(maps.mz.nonzero > 0 && maps.mz.scans_used > 0, 'the m/z map has signal');
    assert.equal(maps.neutral.id, 23);
    assert.ok(maps.neutral.nearest_species_rel < 0.02, 'the neutral map is brightest near a species mass: ' + JSON.stringify(maps.neutral));
    assert.ok(maps.suggest.is_array && typeof maps.suggest.core_ms === 'number', 'suggestions as an array with .ms');
    assert.equal(maps.trace.type, 'Float64Array');
    assert.ok(maps.trace.n > 0 && maps.trace.removed_share >= 0, 'TIC trace without the windows');
    assert.match(maps.bad_entry, /^E_INPUT /, 'a bad entry answers E_INPUT');

    // export
    const exp = await page.evaluate(async () => {
      const r = await window.LCMS.api.exportFile('results_json', { review: {}, options: {} });
      return { filename: r.filename, mime: r.mime, type: r.bytes.constructor.name, text: new TextDecoder().decode(r.bytes) };
    });
    summary.export = { filename: exp.filename, mime: exp.mime, type: exp.type };
    assert.equal(exp.type, 'Uint8Array');
    assert.equal(exp.text, res.results, 'exported results.json is the bundle\'s');

    // saveFile falls back to a download where no dialog is allowed (headless: no user gesture)
    const [dl] = await Promise.all([
      page.waitForEvent('download', { timeout: 15000 }),
      page.evaluate(() => { window.LCMS.config = { noSavePicker: true }; return window.LCMS.saveFile('<svg xmlns="http://www.w3.org/2000/svg"/>', '谱图.svg', 'image/svg+xml'); })
    ]);
    summary.save_download = dl.suggestedFilename();
    assert.equal(dl.suggestedFilename(), '谱图.svg');
    // a name without an extension: the returned name is the one the file is saved under
    const [dl2, ret2] = await Promise.all([
      page.waitForEvent('download', { timeout: 15000 }),
      page.evaluate(() => window.LCMS.saveFile(new Blob(['x'], { type: 'image/png' }), '', 'image/png'))
    ]);
    summary.save_unnamed = { returned: ret2.name, saved: dl2.suggestedFilename() };
    assert.equal(ret2.name, 'lcmsdeconv-export.png');
    assert.equal(dl2.suggestedFilename(), ret2.name);

    if (!process.env.BOOT_SKIP_CANCEL) {
      const c = await page.evaluate(async (name) => {
        const m = (await window.LCMS.api.methods()).find((x) => x.name === name);
        let first = null;
        const pr = window.LCMS.api.process({ methodYaml: m.yaml }, (ev) => { if (!first) { first = ev; window.LCMS.api.cancel(); } });
        let err = null;
        try { await pr; } catch (e) { err = e; }
        const t = performance.now();
        const again = await window.LCMS.api.methods();
        // the reopened run can be processed again
        const views = window.LCMS.view.ready();
        return { code: err && err.code, zh: err && err.message_zh, reboot_ms: Math.round(performance.now() - t), methods: again.length, view_kept: views };
      }, METHOD);
      summary.cancel = c;
      log('cancel', JSON.stringify(c));
      assert.equal(c.code, 'E_CANCELLED');
      assert.ok(c.methods > 0, 'a fresh worker answers after cancel');
      assert.ok(c.view_kept, 'the View worker keeps the run');

      // a request sent at once after a cancel needs the run: it must wait for the reopen
      const quick = await page.evaluate(async () => {
        const events = [];
        window.LCMS.bus.on('boot:ready', () => events.push('boot:ready'));
        window.LCMS.bus.on('boot:warning', (e) => events.push('boot:warning ' + e.message_zh));
        window.LCMS.api.cancel();
        const t = performance.now();
        try {
          const vs = await window.LCMS.api.call('viewstore', {});
          return { ok: true, scans: vs.rt.length, ms: Math.round(performance.now() - t), events };
        } catch (e) {
          return { ok: false, code: e.code, zh: e.message_zh, events };
        }
      });
      summary.cancel_then_call = quick;
      log('cancel then call', JSON.stringify(quick));
      assert.ok(quick.ok, 'a call right after cancel finds the run open: ' + JSON.stringify(quick));
      assert.equal(quick.scans, opened.info.n_scans);
      assert.deepEqual(quick.events, ['boot:ready']);
    }

    // a Waters mzMLb run whose mzML document is smaller than Python 3.14's read buffer
    const nat = summary.mzmlb_native;
    await page.setInputFiles('#f', { name: 'waters run.mzMLb', mimeType: 'application/octet-stream',
      buffer: fs.readFileSync(path.join(WORK, 'waters run.mzMLb')) });
    const mzb = await page.evaluate(async () => {
      try {
        const info = await window.LCMS.api.openRun(document.getElementById('f').files[0]);
        const vi = await window.LCMS.view.whenLoaded();
        const keep = ['n_scans', 'rt_range', 'mz_range', 'polarities', 'ms_levels', 'waters_functions'];
        return { info: Object.fromEntries(keep.map((k) => [k, info[k] === undefined ? null : info[k]])), view_scans: vi && vi.scans };
      } catch (e) { return { error: e }; }
    });
    summary.mzmlb = { xml_bytes: nat.xml_bytes, web: mzb, native: nat.info };
    log('mzMLb', JSON.stringify(summary.mzmlb));
    assert.ok(nat.xml_bytes < 131072, 'the mzML document is smaller than the read buffer');
    assert.ok(!mzb.error, 'the mzMLb file opens: ' + JSON.stringify(mzb.error));
    assert.deepEqual(mzb.info, nat.info, 'the same RunInfo as the native reader');
    assert.equal(mzb.view_scans, nat.info.n_scans, 'the View worker holds the scans read');

    summary.outside_requests = outside;
    summary.protocols = [...protocols].sort();
    summary.page_errors = pageErrors;
    summary.console_errors = consoleErrors.slice(0, 10);
    assert.deepEqual(outside, [], 'no request outside file:, blob: and data:');
    assert.deepEqual(pageErrors, [], 'no page errors');
    assert.deepEqual(consoleErrors, [], 'no console errors');
  } finally {
    await browser.close();
    fs.rmSync(path.join(DIST, '_harness.html'), { force: true });
  }
});

test('the classic route takes over when Pyodide fails on the module route; a cancel while booting rejects the waiting call',
  { skip: !!process.env.BOOT_SKIP_ROUTES }, async () => {
    needDist();
    fs.writeFileSync(path.join(DIST, '_harness.html'), HARNESS);
    const browser = await chromium.launch();
    const page = await browser.newPage();
    const pageErrors = [];
    page.on('pageerror', (e) => pageErrors.push(String(e)));
    // the data: (module) worker starts and says hello, but its boot message lacks the wheel
    // list, so Pyodide's start fails inside the worker (not an asset error)
    await page.addInitScript(() => {
      const W = window.Worker;
      window.Worker = function (url, opts) {
        const w = new W(url, opts);
        if (String(url).startsWith('data:')) {
          const post = w.postMessage.bind(w);
          w.postMessage = (m, t) => post(m && m.t === 'boot' ? { ...m, plan: { ...m.plan, wheels: null } } : m, t);
        }
        return w;
      };
      window.Worker.prototype = W.prototype;
    });
    try {
      await page.goto(pathToFileURL(path.join(DIST, '_harness.html')).href);
      const r = await page.evaluate(async () => {
        const L = window.LCMS;
        const errors = [];
        L.bus.on('boot:error', (e) => errors.push(e.message_zh));
        let t = performance.now();
        const n = (await L.api.methods()).length;
        const fallback = { methods: n, ms: Math.round(performance.now() - t), errors: errors.slice() };
        Object.assign(fallback, (({ route, route_errors }) => ({ route, route_errors }))(L.api.stats()));
        // cancel during the boot that the first cancel starts: the call waiting for it settles
        L.api.cancel();
        t = performance.now();
        const waiting = L.api.methods().then((m) => ({ ok: m.length }), (e) => ({ code: e.code }));
        await new Promise((res) => setTimeout(res, 1500));
        L.api.cancel();
        const first = await Promise.race([waiting, new Promise((res) => setTimeout(() => res('pending'), 10000))]);
        const firstMs = Math.round(performance.now() - t);
        const after = await L.api.methods().then((m) => m.length, (e) => e.code);
        return { fallback, cancel_while_booting: { first, first_ms: firstMs, after, errors } };
      });
      summary.routes = r;
      log('routes', JSON.stringify(r));
      assert.equal(r.fallback.route, 'classic', 'booted on the classic route');
      assert.ok(r.fallback.methods > 0);
      assert.equal(r.fallback.route_errors[0].route, 'module');
      assert.deepEqual(r.fallback.errors, [], 'no boot:error when the second route boots');
      assert.deepEqual(r.cancel_while_booting.first, { code: 'E_CANCELLED' }, 'the call waiting for the boot is rejected');
      assert.ok(r.cancel_while_booting.after > 0, 'the next boot answers');
      assert.deepEqual(pageErrors, [], 'no page errors');
    } finally {
      await browser.close();
      fs.rmSync(path.join(DIST, '_harness.html'), { force: true });
    }
  });

// ------------------------------------------------------------------ bridge.js with a stand-in engine
// The Python worker's messages without Pyodide: hello, boot -> progress and ready, and per call
// the events, view stores and replies pyworker.js posts, each stamped with the worker's clock.
// process with method_yaml "mem" fails with E_MEM, "fatal" with a fatal E_PY (Pyodide itself
// failed); "quiet:<ms>" goes silent that long first. open_run of a file named ...noreopen... fails
// when it is the reopen after a restart; ...badstore... posts a store without its arrays.
const FAKE_PY = String.raw`'use strict';
function stamp() { return Math.round((performance.timeOrigin + performance.now()) * 10) / 10; }
function post(m, tr) { m.at = stamp(); self.postMessage(m, tr || []); }
function store(n, source) {
  const per = 40, rt = new Float64Array(n), pol = new Int8Array(n).fill(1), off = new Uint32Array(n + 1);
  const mz = new Float64Array(n * per), inten = new Float32Array(n * per);
  for (let i = 0; i < n; i++) {
    rt[i] = 0.1 + 0.05 * i;
    off[i + 1] = (i + 1) * per;
    for (let j = 0; j < per; j++) { mz[i * per + j] = 400 + 25 * j + 0.001 * i; inten[i * per + j] = 1000 + 500 * Math.sin(i / 3 + j); }
  }
  return { rt, pol, off, mz, inten, kind: 'centroid', source,
    chrom: [{ key: 'tic:1', name: 'TIC+', kind: 'tic', unit: 'counts', polarity: 1, t: rt.slice(), y: new Float64Array(n).fill(1) }] };
}
function postStore(id, n, source) {
  const s = store(n, source);
  post({ t: 'viewstore', id, source, store: s }, [s.rt.buffer, s.pol.buffer, s.off.buffer, s.mz.buffer, s.inten.buffer]);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function call(m) {
  const a = m.args || {}, name = (a.file && a.file.name) || '';
  const ok = (value) => post({ t: 'reply', id: m.id, ok: true, value });
  const bad = (code, zh) => post({ t: 'reply', id: m.id, ok: false, error: { code, message: code, message_zh: zh, detail: 'stand-in' } });
  if (m.op === 'methods') return ok([{ name: 'stand-in', yaml: 'name: stand-in' }]);
  if (m.op === 'open_run') {
    if (a._no_viewstore && /noreopen/.test(name)) return bad('E_READ', '文件无法读取');
    if (/badstore/.test(name)) post({ t: 'viewstore', id: m.id, source: 'opened', store: { kind: 'centroid', chrom: [] } });
    else if (!a._no_viewstore) postStore(m.id, 50, 'opened');
    return ok({ name, n_scans: 50 });
  }
  if (m.op === 'process') {
    const y = String(a.method_yaml || '');
    post({ t: 'event', id: m.id, kind: 'progress', ev: { text: 'reading the run' } });
    if (y === 'mem') { await sleep(50); return bad('E_MEM', '内存不足'); }
    if (y === 'fatal') {
      await sleep(50);
      return post({ t: 'reply', id: m.id, ok: false, error: { code: 'E_PY', message: 'RuntimeError: unreachable', message_zh: '处理引擎发生内部错误。', detail: 'stand-in', fatal: true } });
    }
    const q = /^quiet:(\d+)/.exec(y);
    if (q) await sleep(Number(q[1]));
    post({ t: 'beat' });
    post({ t: 'beat' });
    postStore(m.id, 40, 'processed');
    post({ t: 'event', id: m.id, kind: 'progress', ev: { text: 'after the store' } });
    await sleep(200);
    return ok({ schema: 'stand-in', species: {} });
  }
  if (m.op === 'slow') { await sleep(Number(a.ms || 1000)); return ok({ slow: true }); }
  return ok({ op: m.op });
}
self.onmessage = (e) => {
  const m = e.data || {};
  if (m.t === 'boot') {
    post({ t: 'progress', stage: 'engine', done: 1, total: 1 });
    post({ t: 'ready', versions: { python: 'stand-in' }, beat: { hooked: ['weighted_nnls'] } });
  } else if (m.t === 'call') call(m);
};
post({ t: 'hello' });
`;

function fakeHarness(dir) {
  const src = path.join(REPO, 'web', 'app', 'src');
  // the View worker as web/build_app.py packs it
  const view = ['heatmap_core.js', 'tic_core.js', 'spectrum_core.js', 'viewworker.js'].map((f) => fs.readFileSync(path.join(src, f), 'utf8')).join('\n;\n');
  const js = (text) => JSON.stringify(text).replace(/<\//g, '<\\/');
  const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>bridge 测试</title></head><body>
<script>
window.LCMS = { config: { stallMs: 1500, stallCheckMs: 100 } };
var SRC = { 'worker-py': ${js(FAKE_PY)}, 'worker-view': ${js(view)} };
window.LCMS.assets = {
  ready: Promise.resolve({ stats: {} }),
  load: function () { return this.ready; },
  manifest: function () { return { build: 'stand-in', boot: { workers: { python: 'worker-py', view: 'worker-view' } }, assets: {} }; },
  text: function (id) { return Promise.resolve(SRC[id]); },
  stats: function () { return {}; }
};
</script>
<script src="${pathToFileURL(path.join(src, 'bridge.js')).href}"></script>
</body></html>`;
  const f = path.join(dir, 'bridge_harness.html');
  fs.writeFileSync(f, html);
  return pathToFileURL(f).href;
}

// in the page: the events of the bus recorded with their time, a hidden/visible switch, a File
const FAKE_SETUP = () => {
  const L = window.LCMS;
  window.T0 = performance.now();
  window.EV = [];
  ['boot:ready', 'boot:warning', 'run:opened', 'run:closed', 'process:done', 'process:error', 'results:dropped',
    'engine:stalled', 'engine:resumed'].forEach((n) => L.bus.on(n, (e) => window.EV.push({ n, ms: Math.round(performance.now() - window.T0), e })));
  let hidden = false;
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => (hidden ? 'hidden' : 'visible') });
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
  window.setHidden = (h) => { hidden = h; document.dispatchEvent(new Event('visibilitychange')); };
  window.fileNamed = (name) => new File([new Uint8Array(16)], name);
  window.names = () => window.EV.map((x) => x.n);
  window.until = (name, ms = 10000) => new Promise((res, rej) => {
    const t = setInterval(() => { const x = window.EV.find((v) => v.n === name); if (x) { clearInterval(t); res(x); } }, 20);
    setTimeout(() => { clearInterval(t); rej(new Error('no ' + name)); }, ms);
  });
  window.mapReq = (id, extra) => Object.assign({ id, kind: 'mz', polarity: null, t0: 0, t1: 10, y0: 300, y1: 1500, nx: 80, ny: 60, yscale: 'linear', agg: 'sum' }, extra || {});
};

test('bridge.js with a stand-in engine: processed store before process:done, 2D map and TIC queries, stall watch, E_MEM restart, run closed', async () => {
  const dir = fs.mkdtempSync(path.join(WORK, 'bridge-'));
  const url = fakeHarness(dir);
  const browser = await chromium.launch();
  const problems = [];
  async function fresh() {
    const page = await browser.newPage({ viewport: { width: 800, height: 600 }, deviceScaleFactor: 1 });
    page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
    page.on('console', (m) => { if (m.type() === 'error') problems.push('console: ' + m.text()); });
    await page.goto(url);
    await page.evaluate(FAKE_SETUP);
    return page;
  }
  const out = {};
  try {
    // the decision alone (ms): idle, hidden, silent long enough, visible only lately, "keep waiting"
    let page = await fresh();
    out.decide = await page.evaluate(() => {
      const d = window.LCMS.api.decideStall;
      const base = { busy: true, now: 10000, lastAt: 0, visibleSince: 0, ackAt: 0, thresholdMs: 1500 };
      return {
        idle: d({ ...base, busy: false }).stalled,
        hidden: d({ ...base, visibleSince: null }).stalled,
        silent: d(base).stalled,
        visible_lately: d({ ...base, visibleSince: 9000 }).stalled,
        counted_lately: d({ ...base, visibleSince: 9000 }).counted_ms,
        acknowledged: d({ ...base, ackAt: 9500 }).stalled,
        quiet: d({ ...base, visibleSince: 9000 }).quiet_ms
      };
    });
    assert.deepEqual(out.decide, { idle: false, hidden: false, silent: true, visible_lately: false, counted_lately: 1000, acknowledged: false, quiet: 10000 });

    // processed store, in order; a query sent while it is on its way waits for it; ids; channel
    out.order = await page.evaluate(async () => {
      const L = window.LCMS, V = L.view, r = {};
      const sync = () => ({ ready: V.ready(), source: V.info() && V.info().source, scans: V.info() && V.info().scans });
      L.bus.on('run:opened', () => { r.at_opened = sync(); });
      L.bus.on('process:done', () => { r.at_done_sync = sync(); });
      const openP = L.api.openRun(window.fileNamed('run.mzML'));
      r.while_opening = V.ready();
      await openP;
      r.opened = (await V.whenLoaded()).scans;
      r.opened_map = (await V.heatmap(window.mapReq(1))).scans_used;
      let during = null, atDone = null;
      L.bus.on('process:done', () => { atDone = Promise.all([V.whenLoaded().then((i) => i.source), V.heatmap(window.mapReq(3)).then((m) => [m.id, m.scans_used])]); });
      await L.api.process({ methodYaml: 'name: stand-in' }, (ev) => {
        if (ev.text === 'after the store' && !during) during = V.heatmap(window.mapReq(2)).then((m) => [m.id, m.scans_used]);
      });
      r.during = await during;
      r.at_done = await atDone;
      r.info = V.info().source;
      // only the newest of a channel: the second waiting request is replaced by the third
      r.unknown_tic = await V.tic({ op: 'nope' }).then(() => 'answered', (e) => [e.code, e.message_zh]);
      const a = V.heatmap(window.mapReq(10, { channel: 'tab' }));
      const b = V.heatmap(window.mapReq(11, { channel: 'tab' })).then((m) => m.id, (e) => e.code);
      const c = V.heatmap(window.mapReq(12, { channel: 'tab' }));
      r.channel = [(await a).id, await b, (await c).id];
      // across channels: two in the worker, then the waiting one of lowest priority, then the oldest
      const done = [];
      const q = (id, channel, priority) => V.heatmap(window.mapReq(id, { channel, priority })).then((m) => done.push(m.id));
      await Promise.all([q(20, 'p1'), q(21, 'p2'), q(22, 'p3', 2), q(23, 'p4', 2), q(24, 'p5', 0), q(25, 'p6')]);
      r.priority = done;
      const sug = await V.tic({ op: 'suggest', polarity: 1, opts: { minPresence: 0.5, bundle: { species: { 1: { polarity: 1, view: { states: [{ mz_lo: 420, mz_hi: 430, eic: { t: [1], y: [1] } }] } } } } } });
      r.suggest = { is_array: Array.isArray(sug), ms: typeof sug.ms, n: sug.length };
      const tr = await V.tic({ op: 'trace', polarity: 1, windows: [{ lo: 399, hi: 401 }] });
      r.trace = { n: tr.t.length, removed: Math.round(tr.removed_share * 1000) / 1000 };
      r.health = L.api.health();
      return r;
    });
    log('stand-in order', JSON.stringify(out.order));
    assert.equal(out.order.opened, 50);
    assert.equal(out.order.while_opening, false, 'ready() is false while a run is being opened');
    assert.deepEqual(out.order.at_opened, { ready: true, source: 'opened', scans: 50 }, 'run:opened: the View worker holds the run');
    assert.deepEqual(out.order.at_done_sync, { ready: true, source: 'processed', scans: 40 }, 'process:done: it holds the processed run');
    assert.deepEqual(out.order.unknown_tic, ['E_INPUT', '未知的 TIC 查询：nope']);
    assert.equal(out.order.opened_map, 50);
    assert.deepEqual(out.order.during, [2, 40], 'a query sent while the processed store is on its way reads it');
    assert.deepEqual(out.order.at_done, ['processed', [3, 40]], 'at process:done the processed store answers');
    assert.equal(out.order.info, 'processed');
    assert.deepEqual(out.order.channel, [10, 'E_STALE', 12]);
    assert.deepEqual(out.order.priority, [20, 21, 24, 25, 22, 23], 'in sight (0) first, then the default (1), then out of sight (2), each oldest first');
    assert.deepEqual(out.order.suggest, { is_array: true, ms: 'number', n: out.order.suggest.n });
    assert.ok(out.order.suggest.n > 0, 'the stand-in run has background channels');
    assert.equal(out.order.trace.n, 40);
    assert.equal(out.order.health.beats, 2);
    assert.deepEqual(out.order.health.heartbeat, { hooked: ['weighted_nnls'] });

    // stall while visible: engine:stalled after the threshold, engine:resumed with the next message
    out.visible = await page.evaluate(async () => {
      window.EV.length = 0;
      const t = performance.now();
      await window.LCMS.api.process({ methodYaml: 'quiet:2600' });
      return { ms: Math.round(performance.now() - t), ev: window.EV.filter((x) => /^engine:/.test(x.n)).map((x) => ({ n: x.n, ms: x.ms, counted: x.e.counted_ms, op: x.e.op })) };
    });
    log('stall, visible', JSON.stringify(out.visible));
    assert.deepEqual(out.visible.ev.map((x) => x.n), ['engine:stalled', 'engine:resumed']);
    assert.equal(out.visible.ev[0].op, 'process');
    assert.ok(out.visible.ev[0].counted >= 1500, 'counted past the threshold');
    await page.close();

    // hidden most of the time: no stall although the engine is silent longer than the threshold
    page = await fresh();
    out.hidden = await page.evaluate(async () => {
      const L = window.LCMS;
      await L.api.openRun(window.fileNamed('run.mzML'));
      window.setHidden(true);
      setTimeout(() => window.setHidden(false), 2200);
      const t = performance.now();
      await L.api.process({ methodYaml: 'quiet:3000' });
      return { ms: Math.round(performance.now() - t), names: window.names().filter((n) => /^engine:/.test(n)) };
    });
    log('stall, hidden then shown', JSON.stringify(out.hidden));
    assert.ok(out.hidden.ms >= 3000);
    assert.deepEqual(out.hidden.names, [], 'hidden time does not count');
    await page.close();
    // hidden, then shown and still silent: the stall comes a threshold after the page is shown
    // (a fresh page: the threshold grows with the longest silence seen, 4 x 3 s by now)
    page = await fresh();
    out.shown = await page.evaluate(async () => {
      const L = window.LCMS;
      await L.api.openRun(window.fileNamed('run.mzML'));
      window.EV.length = 0;
      window.T0 = performance.now();
      window.setHidden(true);
      let shownAt = null;
      setTimeout(() => { shownAt = Math.round(performance.now() - window.T0); window.setHidden(false); }, 1200);
      await L.api.process({ methodYaml: 'quiet:4200' });
      const st = window.EV.find((x) => x.n === 'engine:stalled');
      return { shown_at: shownAt, stalled_at: st && st.ms, quiet: st && st.e.quiet_ms, counted: st && st.e.counted_ms, names: window.names() };
    });
    log('stall, shown later', JSON.stringify(out.shown));
    assert.ok(out.shown.stalled_at >= out.shown.shown_at + 1400, 'the stall counts from the moment the page was shown');
    assert.ok(out.shown.quiet > out.shown.counted, 'hidden time is in the quiet time, not in the counted time');
    assert.deepEqual(out.shown.names.filter((n) => /^engine:/.test(n)), ['engine:stalled', 'engine:resumed']);
    // "keep waiting" counts again from now
    out.keep = await page.evaluate(() => window.LCMS.api.keepWaiting());
    assert.equal(out.keep.stalled, false);

    // E_MEM: the call fails, the others waiting fail too, results:dropped, a fresh worker with the run
    out.mem = await page.evaluate(async () => {
      const L = window.LCMS;
      await L.api.openRun(window.fileNamed('run.mzML'));
      window.EV.length = 0;
      const slow = L.api.call('slow', { ms: 3000 }).then(() => 'ok', (e) => e.code);
      const err = await L.api.process({ methodYaml: 'mem' }).then(() => null, (e) => e.code);
      await window.until('boot:ready');
      const again = await L.api.call('echo', {}).then((v) => v.op, (e) => e.code);
      const view = (await L.view.heatmap(window.mapReq(31))).scans_used;
      return { err, slow: await slow, names: window.names(), dropped: (window.EV.find((x) => x.n === 'results:dropped') || {}).e, again, view };
    });
    log('E_MEM', JSON.stringify(out.mem));
    assert.equal(out.mem.err, 'E_MEM');
    assert.equal(out.mem.slow, 'E_MEM', 'a call waiting on the old worker fails with the same code');
    assert.equal(out.mem.dropped.reason, 'E_MEM');
    assert.equal(out.mem.dropped.code, 'E_MEM');
    assert.equal(out.mem.dropped.op, 'process');
    assert.match(out.mem.dropped.message_zh, /内存不足/);
    assert.deepEqual(out.mem.names, ['results:dropped', 'process:error', 'boot:ready']);
    assert.equal(out.mem.again, 'echo', 'the fresh worker answers');
    assert.equal(out.mem.view, 50, 'the View worker keeps its run');

    // a store the View worker cannot read: openRun still resolves, the queries say why
    out.badstore = await page.evaluate(async () => {
      const L = window.LCMS, V = L.view;
      const info = await L.api.openRun(window.fileNamed('badstore.mzML'));
      return { opened: info.n_scans, ready: V.ready(), info: V.info(),
        query: await V.heatmap(window.mapReq(40)).then(() => 'answered', (e) => [e.code, e.message_zh]) };
    });
    log('unreadable store', JSON.stringify(out.badstore));
    assert.deepEqual(out.badstore, { opened: 50, ready: false, info: null,
      query: ['E_PY', '原始数据视图未能载入，自由浏览与二维图暂不可用。'] });

    // a fatal error of Pyodide in a run that cannot be opened again: results dropped, run closed
    out.fatal = await page.evaluate(async () => {
      const L = window.LCMS;
      await L.api.openRun(window.fileNamed('noreopen-fatal.mzML'));
      window.EV.length = 0;
      const err = await L.api.process({ methodYaml: 'fatal' }).then(() => null, (e) => e.code);
      await window.until('boot:ready');
      const find = (n) => (window.EV.find((x) => x.n === n) || {}).e;
      return { err, names: window.names(), dropped: find('results:dropped'), closed: find('run:closed') };
    });
    log('fatal', JSON.stringify(out.fatal));
    assert.equal(out.fatal.err, 'E_PY');
    assert.deepEqual(out.fatal.names, ['results:dropped', 'process:error', 'boot:warning', 'run:closed', 'boot:ready']);
    assert.equal(out.fatal.dropped.reason, 'fatal');
    assert.equal(out.fatal.dropped.code, 'E_PY');
    assert.equal(out.fatal.closed.after, 'fatal');

    // a run that cannot be opened again after a cancel: boot:warning and run:closed, once
    out.closed = await page.evaluate(async () => {
      const L = window.LCMS;
      await L.api.openRun(window.fileNamed('noreopen.mzML'));
      window.EV.length = 0;
      await L.api.cancel();
      const closed = await window.until('run:closed');
      await window.until('boot:ready');
      await L.api.cancel();
      await new Promise((r) => setTimeout(r, 300));
      await L.api.methods();
      return { closed: closed.e, names: window.names() };
    });
    log('run closed', JSON.stringify(out.closed));
    assert.equal(out.closed.closed.reason, 'reopen_failed');
    assert.equal(out.closed.closed.after, 'cancel');
    assert.match(out.closed.closed.message_zh, /重新选择文件/);
    assert.deepEqual(out.closed.names, ['boot:warning', 'run:closed', 'boot:ready', 'boot:ready']);
    await page.close();
    assert.deepEqual(problems, [], 'no page or console errors');
    summary.stand_in = out;
  } finally {
    await browser.close();
  }
});

test('summary', () => {
  console.log('SUMMARY ' + JSON.stringify(summary, null, 1));
  if (process.env.BOOT_KEEP) log('kept', WORK); else fs.rmSync(WORK, { recursive: true, force: true });
});
