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
//   4. checks the View worker's chromatograms, EIC, spectrum and scan queries, the results.json
//      export, the download fallback of LCMS.saveFile (a Chinese file name; the extension added
//      to a name without one), and cancel (terminate and reboot; a request sent right after the
//      cancel waits until the fresh worker has the run open again);
//   5. opens a small Waters mzMLb file (written with the repository's test helper, its mzML
//      document under 128 KiB) and compares the run with the native reader's;
//   6. on a second page: the module worker route made to fail after it has started (its boot
//      message spoiled), so that the classic route must take over; and a cancel while the
//      engine boots, which must reject the request waiting for that boot;
//   7. prints the folder size, the asset load, boot and processing times and the memory used
//      (wasm heap, page JS heap, and the resident memory of the browser's processes, sampled
//      every second while processing).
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

if (!fs.existsSync(path.join(DIST, 'assets', 'manifest.js'))) {
  throw new Error(`no built folder at ${DIST}; run web/build_app.py first or set APP_DIST`);
}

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
      const t = performance.now();
      const info = await window.LCMS.api.openRun(document.getElementById('f').files[0]);
      return { ms: Math.round(performance.now() - t), info };
    });
    summary.open_ms = opened.ms;
    log('open', opened.ms, 'ms', JSON.stringify({ n_scans: opened.info.n_scans, rt: opened.info.rt_range, mz: opened.info.mz_range }));
    assert.ok(opened.info.n_scans > 0);

    let peakRss = 0;
    const rssTimer = setInterval(() => { peakRss = Math.max(peakRss, browserRssMb() || 0); }, 1000);
    const res = await page.evaluate(async (name) => {
      const m = (await window.LCMS.api.methods()).find((x) => x.name === name);
      const progress = [];
      const busEvents = [];
      window.LCMS.bus.on('process:progress', (e) => busEvents.push(e));
      const t = performance.now();
      const bundle = await window.LCMS.api.process({ methodYaml: m.yaml, overrides: {} }, (ev) => progress.push(ev));
      const ms = Math.round(performance.now() - t);
      const sp = bundle.species || {};
      return {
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
    summary.process = { ms: res.ms, progress_events: res.progress.length, n_species: res.n_species, files: res.files };
    summary.memory = { wasm_heap_mb: mb(res.stats.heap_bytes || 0), main_js_heap_mb: mb(res.js_heap || 0), browser_rss_mb: browserRssMb(), browser_rss_peak_mb: peakRss };
    log('process', JSON.stringify(summary.process));
    log('memory', JSON.stringify(summary.memory));
    assert.equal(res.schema, 'lcmsdeconv.web.bundle/1');
    assert.ok(res.progress.length > 0, 'progress events while Python runs');
    assert.equal(res.bus, res.progress.length, 'process:progress events on the bus');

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
  } finally {
    await browser.close();
    fs.rmSync(path.join(DIST, '_harness.html'), { force: true });
  }
});

test('the classic route takes over when Pyodide fails on the module route; a cancel while booting rejects the waiting call',
  { skip: !!process.env.BOOT_SKIP_ROUTES }, async () => {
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

test('summary', () => {
  console.log('SUMMARY ' + JSON.stringify(summary, null, 1));
  if (process.env.BOOT_KEEP) log('kept', WORK); else fs.rmSync(WORK, { recursive: true, force: true });
});
