// End-to-end test of the charge networks in the built offline page (headless Chromium,
// Playwright, file://).
//
// Build the folder with the networks first (web/build_app.py --ort DIR --networks DIR; see
// web/app/README.md), then run from the repository root:
//
//   NET_MODELS=<folder with ladder_v6_*.onnx and .json> PLAYWRIGHT_MODULE=<playwright/index.mjs> \
//     node --test web/app/tests/network.spec.mjs
//
// What it does:
//   1. makes a small synthetic run with the repository's own program (lcmsdeconv synth) and
//      processes it natively with a bundled method and each network (lcmsdeconv process --model);
//   2. boots the page from the packed assets (the harness page of boot.spec.mjs: the page's CSP,
//      boot.js and bridge.js; every request outside file:, blob: and data: is refused), checks
//      that the boot plan lists both networks and that Python registered them;
//   3. processes the run in the page with deconvolution.model set to each network and compares
//      the species with the native run's: the same count and masses within 2 ppm (onnxruntime-web
//      sums in another order than the native onnxruntime, so a bin whose two likeliest charges
//      are near a tie can swap them; the comb view's logits differ by some 1e-5, the window
//      view's by up to a few hundredths), and the processed method names the network;
//   4. checks that a network the page does not pack is refused with E_METHOD, as a setting and
//      written into the method, and prints the time each network took (onnxruntime-web and the
//      network are loaded at their first use).
//
// Environment:
//   APP_DIST           built folder (default: web/app/dist)
//   NET_MODELS         folder holding the networks for the native runs (required)
//   NET_PRESET         synth preset (default protein) and NET_METHOD the bundled method
//                      (default rplc_pos_protein)
//   NET_VIEWS          comma-separated networks to run (default ladder_v6_comb,ladder_v6_window)
//   NET_KEEP           keep the temporary folder (prints its path)
//   PLAYWRIGHT_MODULE  path or name of the playwright module (default: "playwright")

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
const MODELS = process.env.NET_MODELS ? path.resolve(process.env.NET_MODELS) : null;
const PRESET = process.env.NET_PRESET || 'protein';
const METHOD = process.env.NET_METHOD || 'rplc_pos_protein';
const NETS = (process.env.NET_VIEWS || 'ladder_v6_comb,ladder_v6_window').split(',').filter(Boolean);
const LCMS = path.join(REPO, '.venv', 'bin', 'lcmsdeconv');
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');

function manifestOf(dir) {
  const f = path.join(dir, 'assets', 'manifest.js');
  if (!fs.existsSync(f)) return null;
  const text = fs.readFileSync(f, 'utf8');
  return JSON.parse(text.slice(text.indexOf('=') + 1).trim().replace(/;$/, ''));
}
const MANIFEST = manifestOf(DIST);
const SKIP = !MANIFEST ? `no built folder at ${DIST}; run web/build_app.py first or set APP_DIST`
  : !(MANIFEST.boot.networks || []).length ? `${DIST} was built without networks (--ort, --networks)`
    : !MODELS ? 'NET_MODELS is not set (the networks for the native runs)' : '';

function log(...a) { console.log('#', ...a); }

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

// the species as (mass, charge states) sorted by mass, from results.json
function speciesOf(results) {
  const d = typeof results === 'string' ? JSON.parse(results) : results;
  const list = Array.isArray(d.species) ? d.species : Object.values(d.species || {});
  return list.map((s) => Number(s.mass)).filter(Number.isFinite).sort((a, b) => a - b);
}

// masses of a and b paired within ppm; returns {matched, onlyA, onlyB, worstPpm}
function pairMasses(a, b, ppm) {
  const used = new Set();
  const onlyA = [];
  let worst = 0, matched = 0;
  for (const m of a) {
    let best = -1, bestD = Infinity;
    b.forEach((x, i) => {
      if (used.has(i)) return;
      const d = Math.abs(x - m) / m * 1e6;
      if (d < bestD) { bestD = d; best = i; }
    });
    if (best >= 0 && bestD <= ppm) { used.add(best); matched++; worst = Math.max(worst, bestD); }
    else onlyA.push(m);
  }
  const onlyB = b.filter((_, i) => !used.has(i));
  return { matched, onlyA, onlyB, worstPpm: worst };
}

const WORK = fs.mkdtempSync(path.join(os.tmpdir(), 'lcms-net-'));
const native = {};

test('native runs with each network', { skip: SKIP || false }, () => {
  const env = { ...process.env, OMP_NUM_THREADS: '2', OPENBLAS_NUM_THREADS: '2' };
  execFileSync('nice', ['-n', '10', LCMS, 'synth', '--preset', PRESET, '--minutes', '1.0', '--peaks', '2',
    '--rate', '2', '--seed', '1', '--out', path.join(WORK, 'synth')], { env, stdio: 'pipe' });
  const method = path.join(REPO, 'src', 'lcmsdeconv', 'configs', `${METHOD}.yaml`);
  for (const name of NETS) {
    const t = Date.now();
    execFileSync('nice', ['-n', '10', LCMS, 'process', path.join(WORK, 'synth', 'run.mzML'), '--method', method,
      '--model', path.join(MODELS, `${name}.onnx`), '--out', path.join(WORK, name), '--no-report', '--quiet'],
    { env, stdio: 'pipe' });
    native[name] = { s: (Date.now() - t) / 1000,
      masses: speciesOf(fs.readFileSync(path.join(WORK, name, 'results.json'), 'utf8')) };
    log('native', name, native[name].s, 's,', native[name].masses.length, 'species');
  }
});

test('the page runs each packed network as the native program does', { skip: SKIP || false }, async () => {
  fs.writeFileSync(path.join(DIST, '_harness.html'), HARNESS);
  const browser = await chromium.launch();
  const context = await browser.newContext();
  const outside = [];
  const allowed = (u) => /^(file|blob|data):/.test(u);
  await context.route('**/*', (route) => {
    const u = route.request().url();
    if (allowed(u)) return route.continue();
    outside.push(u);
    return route.abort();
  });
  const page = await context.newPage();
  const pageErrors = [];
  page.on('pageerror', (e) => pageErrors.push(String(e)));
  try {
    await page.goto(pathToFileURL(path.join(DIST, '_harness.html')).href);
    await page.evaluate(() => window.LCMS.assets.ready);
    const boot = await page.evaluate(async () => {
      const r = await window.LCMS.api.boot();
      const M = window.LCMS.assets.manifest();
      return { versions: r.versions, plan: M.boot.networks.map((n) => n.name), ort: M.boot.ort,
        jspi: typeof WebAssembly.Suspending === 'function' };
    });
    log('boot', JSON.stringify({ networks: boot.versions.networks, plan: boot.plan, ort: boot.ort, jspi: boot.jspi }));
    assert.deepEqual(boot.plan.slice().sort(), ['ladder_v6_comb', 'ladder_v6_window']);
    assert.deepEqual((boot.versions.networks || []).slice().sort(), boot.plan.slice().sort(),
      'Python registered the packed networks');
    assert.ok(boot.jspi, 'this Chromium has JSPI');

    const run = fs.readFileSync(path.join(WORK, 'synth', 'run.mzML'));
    await page.setInputFiles('#f', { name: 'run.mzML', mimeType: 'application/xml', buffer: run });
    await page.evaluate(() => window.LCMS.api.openRun(document.getElementById('f').files[0]));

    // the network as a settings override, or (inYaml) written into the method itself
    const proc = (model, inYaml) => page.evaluate(async ({ name, model, inYaml }) => {
      const m = (await window.LCMS.api.methods()).find((x) => x.name === name);
      const progress = [];
      const t = performance.now();
      try {
        const yaml = inYaml ? m.yaml.replace(/^(\s+model:) null$/m, `$1 ${model}`) : m.yaml;
        if (inYaml && yaml === m.yaml) throw new Error('no "model: null" line in the method');
        const bundle = await window.LCMS.api.process({ methodYaml: yaml, overrides: inYaml ? {} : { 'deconvolution.model': model } },
          (ev) => progress.push(ev));
        return { ms: Math.round(performance.now() - t), results: bundle.files['results.json'], yaml: bundle.method.yaml,
          network_events: progress.filter((e) => e && e.stage === 'network').length };
      } catch (e) {
        return { error: { code: e.code, message: e.message, message_zh: e.message_zh } };
      }
    }, { name: METHOD, model, inYaml: !!inYaml });

    for (const name of NETS) {
      const r = await proc(name);
      assert.ok(!r.error, `${name}: ${JSON.stringify(r.error)}`);
      const d = JSON.parse(r.results);
      const masses = speciesOf(d);
      const p = pairMasses(native[name].masses, masses, 2);
      log('page', name, r.ms, 'ms,', masses.length, 'species; native', native[name].masses.length,
        JSON.stringify({ matched: p.matched, only_native: p.onlyA, only_page: p.onlyB, worst_ppm: +p.worstPpm.toFixed(3) }));
      assert.match(r.yaml, new RegExp(`^\\s+model: ${name}$`, 'm'), `the method records deconvolution.model ${name}`);
      assert.equal(masses.length, native[name].masses.length, `${name}: species count as natively`);
      assert.equal(p.matched, masses.length, `${name}: every species mass within 2 ppm of the native one`);
    }

    // a network this page does not pack: as a setting (not one of the choices), and named in
    // the method file (not packed: the comb or the packed networks are offered)
    const bad = await proc('ladder_v5_comb');
    log('refused', JSON.stringify(bad.error));
    assert.equal(bad.error && bad.error.code, 'E_METHOD');
    const badYaml = await proc('ladder_v5_comb', true);
    log('refused', JSON.stringify(badYaml.error));
    assert.equal(badYaml.error && badYaml.error.code, 'E_METHOD');
    assert.match(badYaml.error.message_zh || '', /峰梳估计器/);

    assert.deepEqual(outside, [], 'no request outside file:, blob: and data:');
    assert.deepEqual(pageErrors, []);
  } finally {
    await browser.close();
    fs.rmSync(path.join(DIST, '_harness.html'), { force: true });
  }
});

test('clean up', () => {
  if (process.env.NET_KEEP) log('kept', WORK);
  else fs.rmSync(WORK, { recursive: true, force: true });
});
