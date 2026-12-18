// End-to-end tests of the page in headless Chromium (Playwright), on file://, with the
// development stand-in for the engine (?mock=1: src/mock_api.js and tests/fixtures/mock_data.js).
//
//   node --test web/app/tests/ui.spec.mjs
//
// tests/fixtures/mock_data.js (about 11 MB, not kept in the repository) is made when it is missing
// (fixtures/ensure_fixtures.mjs runs fixtures/make_mock_data.py: two small synthetic runs processed
// by the package, about half a minute; PYTHON names the interpreter). With LCMS_FIXTURES=skip and
// the file missing every test here is skipped and says so.
//
// The page's scripts are referenced as the built folder lays them out (src/..., vendor/...,
// docs.js), so the test assembles that layout in a temporary folder: index.html and app.css
// copied, src/, vendor/ and tests/ linked, docs.js from tests/fixtures/docs_fixture.js (made from
// the current web/app/docs/*.md as web/build_app.py builds docs.js, by fixtures/ensure_fixtures.mjs).
//
// Run it under a UTF-8 locale (LANG=C.UTF-8): without one, headless Chromium names a download
// whose name holds Chinese text just "download".
//
// Environment:
//   PLAYWRIGHT_MODULE  path or name of the playwright module (default: "playwright")
//   UI_WORK_DIR        folder for the assembled page and the downloads (default: the system temp folder)
//   UI_SHOTS           folder for screenshots of every tab at 1366 x 768 (none when unset)
//   UI_REAL_DOCS=1     use the built web/app/dist/docs.js instead of the fixture documentation

import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { ensureFixture, fixtureSkip } from './fixtures/ensure_fixtures.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const APP = path.resolve(HERE, '..');
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const SHOTS = process.env.UI_SHOTS || '';
const VIEW = { width: 1366, height: 768 };
const FIXTURE = path.join(APP, 'tests', 'fixtures', 'mock_data.js');
const NO_FIXTURE = fixtureSkip('mock_data');   // '' once FIXTURE is there (made when missing)

function log(...a) { console.log('#', ...a); }

/** test(), skipped with the reason when the development data is missing. */
function uiTest(name, opts, fn) {
  if (typeof opts === 'function') { fn = opts; opts = {}; }
  return test(name, NO_FIXTURE ? { ...opts, skip: NO_FIXTURE } : opts, fn);
}

/** The built folder's layout, assembled from the sources. Returns the folder. */
export function makeSite(workDir = process.env.UI_WORK_DIR || os.tmpdir()) {
  fs.mkdirSync(workDir, { recursive: true });
  const dir = fs.mkdtempSync(path.join(workDir, 'lcms-ui-'));
  for (const f of ['index.html', 'app.css']) fs.copyFileSync(path.join(APP, 'src', f), path.join(dir, f));
  fs.symlinkSync(path.join(APP, 'src'), path.join(dir, 'src'), 'dir');
  fs.symlinkSync(path.join(APP, 'tests'), path.join(dir, 'tests'), 'dir');
  if (fs.existsSync(path.join(APP, 'vendor'))) fs.symlinkSync(path.join(APP, 'vendor'), path.join(dir, 'vendor'), 'dir');
  else {
    fs.mkdirSync(path.join(dir, 'vendor', 'uplot'), { recursive: true });
    fs.writeFileSync(path.join(dir, 'vendor', 'uplot', 'uPlot.iife.min.js'), '');
    fs.writeFileSync(path.join(dir, 'vendor', 'uplot', 'uPlot.min.css'), '');
  }
  const realDocs = path.join(APP, 'dist', 'docs.js');
  const docs = process.env.UI_REAL_DOCS === '1' && fs.existsSync(realDocs) ? realDocs : ensureFixture('docs');
  fs.copyFileSync(docs, path.join(dir, 'docs.js'));
  // page scripts not written yet are stood in for by empty files, so that the page loads
  const html = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
  for (const m of html.matchAll(/<(?:script|link)[^>]+(?:src|href)="([^"]+)"/g)) {
    const p = path.join(dir, m[1]);
    if (!fs.existsSync(p)) {
      log('missing (stood in by an empty file):', m[1]);
      fs.mkdirSync(path.dirname(p), { recursive: true });
      fs.writeFileSync(p, '');
    }
  }
  return dir;
}

let browser, site, url, downloads;

before(async () => {
  if (NO_FIXTURE) { log(NO_FIXTURE); return; }
  site = makeSite();
  url = pathToFileURL(path.join(site, 'index.html')).href;
  downloads = path.join(site, '_downloads');
  fs.mkdirSync(downloads, { recursive: true });
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  browser = await chromium.launch();
  log('page', url);
});
after(async () => {
  if (browser) await browser.close();
  if (site && !process.env.UI_KEEP) fs.rmSync(site, { recursive: true, force: true });
});

/** A fresh page; collects console errors, page errors and requests that leave file:/blob:/data:. */
async function openPage(query = '?mock=1&fast=1', context = null) {
  const ctx = context || await browser.newContext({ viewport: VIEW, acceptDownloads: true, locale: 'zh-CN' });
  const page = await ctx.newPage();
  const errors = [];
  const outside = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text() + ' @ ' + JSON.stringify(m.location())); });
  page.on('pageerror', (e) => errors.push('pageerror: ' + (e.stack || e.message)));
  page.on('request', (r) => { if (!/^(file|blob|data):/.test(r.url())) outside.push(r.url()); });
  await page.goto(url + query);
  await page.waitForFunction(() => window.LCMS && LCMS.ui && LCMS.ui.shell && LCMS.ui.shell.current);
  return { page, ctx, errors, outside };
}

async function waitReady(page) {
  await page.waitForFunction(() => LCMS.ui.process.state.engine === 'ready' && document.querySelectorAll('#method-select option').length > 0);
  await page.waitForFunction(() => !LCMS.ui.process.state.settingsLoading && document.querySelectorAll('#settings-root .set-row').length > 0);
}

/** Choose a (stand-in) data file and process it with the selected method. */
async function processRun(page, name = 'demo_oligo.mzML') {
  await waitReady(page);
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.setInputFiles('#file-run', { name, mimeType: 'application/xml', buffer: Buffer.from('<mzML/> stand-in ' + name) });
  await page.waitForSelector('#run-info-card');
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  await page.click('#btn-process');
  await page.waitForFunction(() => LCMS.store.bundle && LCMS.ui.shell.current === 'results', null, { timeout: 20000 });
  await page.waitForSelector('#species-table tbody tr[data-sid]');
}

async function shot(page, name) {
  if (!SHOTS) return;
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(SHOTS, name + '.png') });
}

/** Waits until the 二维图 tab holds a map (of `kind` when given) and asks for no other: the map
 *  view debounces its requests by 120 ms. */
async function settleMap(page, kind = null) {
  await page.waitForTimeout(170);
  await page.waitForFunction((k) => {
    const i = LCMS.ui.shell.heatmap.inst;
    const m = i && i.getMap();
    return !!m && !i.state.busy && i.stats.responses === i.stats.requests && (!k || m.kind === k);
  }, kind, { timeout: 20000 });
  await page.waitForTimeout(30);
}
const mapOf = (page) => page.evaluate(() => {
  const m = LCMS.ui.shell.heatmap.inst.getMap();
  return m && { kind: m.kind, nonzero: m.nonzero, max: m.max, t0: m.t0, t1: m.t1, y0: m.y0, y1: m.y1, excluded_windows: m.excluded_windows || 0 };
});
/** RGB of a pixel of the 二维图 canvas (canvas pixels; the tests run at device scale 1). */
const mapPixel = (page, x, y) => page.evaluate(([px, py]) =>
  Array.from(document.querySelector('#heatmap-root [data-role=map]').getContext('2d').getImageData(px, py, 1, 1).data.slice(0, 3)), [x, y]);

/** Collects the toasts shown from now on in window.__toasts ({text, kind}); they leave after a few seconds. */
async function recordToasts(page) {
  await page.evaluate(() => {
    window.__toasts = [];
    new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((n) => {
      if (n.classList && n.classList.contains('toast')) {
        window.__toasts.push({ text: n.textContent, kind: Array.from(n.classList).filter((c) => c !== 'toast')[0] || '' });
      }
    }))).observe(document.getElementById('toasts'), { childList: true });
  });
}
const toasts = (page) => page.evaluate(() => window.__toasts.slice());

/** Records the payloads of the named bus events in window.__ev[name]. */
async function recordEvents(page, names) {
  await page.evaluate((ns) => {
    window.__ev = window.__ev || {};
    ns.forEach((n) => { window.__ev[n] = []; LCMS.bus.on(n, (p) => window.__ev[n].push(JSON.parse(JSON.stringify(p === undefined ? null : p)))); });
  }, names);
}
const eventsOf = (page, name) => page.evaluate((n) => window.__ev[n].slice(), name);

async function saveDownload(page, trigger) {
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 15000 }), trigger()]);
  const p = path.join(downloads, dl.suggestedFilename());
  await dl.saveAs(p);
  return p;
}

// ---------------------------------------------------------------------------------- tests
uiTest('the page loads without errors, with its tabs, status bar and no outside request', async () => {
  const { page, ctx, errors, outside } = await openPage();
  const tabs = await page.$$eval('#tabs [role=tab]', (els) => els.map((e) => e.textContent));
  assert.deepEqual(tabs, ['处理', '结果', '审阅', '自由浏览', '二维图', '报告与导出', '结果对比', '说明']);
  await waitReady(page);
  assert.match(await page.textContent('#st-engine'), /就绪/);
  assert.equal(await page.isVisible('#pane-process'), true);
  // keyboard: Alt+2 shows the results tab
  await page.keyboard.press('Alt+2');
  assert.equal(await page.evaluate(() => LCMS.ui.shell.current), 'results');
  assert.match(await page.textContent('#results-empty'), /尚无结果/);
  await page.keyboard.press('Alt+1');
  await shot(page, '01_process_empty');
  assert.deepEqual(errors, []);
  assert.deepEqual(outside, []);
  await ctx.close();
});

uiTest('process flow: file, method, settings, progress, results', async () => {
  const { page, ctx, errors } = await openPage('?mock=1');   // normal speed: the progress can be seen
  await waitReady(page);
  await page.setInputFiles('#file-run', { name: 'demo_oligo.mzML', mimeType: 'application/xml', buffer: Buffer.from('x') });
  await page.waitForSelector('#run-info-card');
  assert.match(await page.textContent('#run-info-card'), /180 次/);
  // a method with settings; one bool switched on is listed as a change
  const methods = await page.$$eval('#method-select option', (o) => o.map((x) => x.value));
  assert.ok(methods.includes('iprp_neg_oligo'));
  await page.selectOption('#method-select', 'iprp_neg_oligo');
  await waitReady(page);
  const boolRow = await page.$('#settings-root .set-row input[type=checkbox]');
  await boolRow.evaluate((el) => el.closest('label').click());
  await page.waitForFunction(() => /已修改 1 项/.test(document.querySelector('.set-count').textContent));
  const ov = await page.evaluate(() => Object.assign({}, LCMS.ui.settings.getOverrides(), LCMS.ui.settings.getRunOptions()));
  assert.equal(Object.keys(ov).length, 1);
  // the "?" of a row opens its explanation in the side panel (key, the program's default, a
  // link to the documentation); Esc closes it again
  const q = page.locator('#settings-root .set-row .qbtn[data-help^="setting:"]').first();
  const key = (await q.getAttribute('data-help')).slice('setting:'.length);
  await q.click();
  await page.waitForSelector('#help-panel:not([hidden])');
  assert.equal(await q.getAttribute('aria-expanded'), 'true');
  const helpText = await page.textContent('#help-panel');
  assert.ok(helpText.includes(key), 'the panel names the key ' + key);
  assert.ok(helpText.includes('默认值'), 'the panel lists the program default');
  assert.equal(await page.locator('#settings-root .set-help').count(), 0);
  await shot(page, '02_process_settings');
  await page.keyboard.press('Escape');
  await page.waitForSelector('#help-panel', { state: 'hidden' });
  assert.equal(await q.getAttribute('aria-expanded'), 'false');
  // reset puts the method's value back
  await page.click('.set-reset-all');
  await page.waitForFunction(() => /与方法相同/.test(document.querySelector('.set-count').textContent));
  await page.click('#btn-process');
  await page.waitForFunction(() => document.getElementById('process-progress-text') && /已用/.test(document.getElementById('process-progress-text').textContent));
  await shot(page, '03_process_running');
  const midText = await page.textContent('#process-progress-text');
  assert.match(midText, /最近进度/);
  await page.waitForFunction(() => LCMS.ui.shell.current === 'results', null, { timeout: 20000 });
  const n = await page.evaluate(() => Object.keys(LCMS.store.bundle.species).length);
  const rows = await page.$$eval('#species-table tbody tr[data-sid]:not(.form-row)', (r) => r.length);
  assert.ok(n > 3);
  assert.equal(rows, await page.evaluate(() => LCMS.store.rows().filter((r) => !r.form_row).length));
  assert.match(await page.textContent('#st-progress'), /处理完成/);
  await shot(page, '04_results');
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('settings: the charge reader loads a comb profile file and a network', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  const row = '#settings-root .set-row[data-key="deconvolution.model"]';
  await page.waitForSelector(row + ' #btn-load-comb', { state: 'attached' });
  // the comb versions are on the list; a profile file adds its version and chooses it
  const comb = JSON.stringify({ format: 'lcmsdeconv-comb', format_version: 1, version: 'v0-test',
    date: '2026-01-01', summary_zh: '测试用', settings: { min_snr: 3 } });
  await page.setInputFiles('#file-comb-profile', { name: 'comb_v0.json', mimeType: 'application/json', buffer: Buffer.from(comb) });
  await page.waitForFunction(() => LCMS.ui.settings.values()['deconvolution.model'] === 'comb@v0-test');
  assert.match(await page.textContent(row), /已载入峰梳 v0-test/);
  assert.match(await page.textContent(row + ' select'), /v0-test（载入的峰梳文件）/);
  assert.equal((await page.evaluate(() => LCMS.ui.settings.getOverrides()))['deconvolution.model'], 'comb@v0-test');
  // a file that is not a profile: the row says so, the choice stays
  await page.setInputFiles('#file-comb-profile', { name: 'x.json', mimeType: 'application/json', buffer: Buffer.from('{"a": 1}') });
  await page.waitForFunction((r) => /format 不是/.test(document.querySelector(r).textContent), row);
  assert.equal(await page.evaluate(() => LCMS.ui.settings.values()['deconvolution.model']), 'comb@v0-test');
  // a network needs its sidecar: alone it is refused, with it the network is chosen
  await page.setInputFiles('#file-network', [{ name: 'ladder_v9_comb.onnx', mimeType: 'application/octet-stream', buffer: Buffer.from([1, 2, 3]) }]);
  await page.waitForFunction((r) => /\.json 侧车文件/.test(document.querySelector(r).textContent), row);
  await page.setInputFiles('#file-network', [
    { name: 'ladder_v9_comb.onnx', mimeType: 'application/octet-stream', buffer: Buffer.from([1, 2, 3]) },
    { name: 'ladder_v9_comb.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({ view: 'comb', z_max: 100, in_ch: 8 })) }]);
  await page.waitForFunction(() => LCMS.ui.settings.values()['deconvolution.model'] === 'ladder_v9_comb');
  assert.match(await page.textContent(row), /已载入网络 ladder_v9_comb/);
  assert.ok(await page.$eval(row + ' #btn-save-comb', (b) => b.disabled));
  await shot(page, '02c_settings_charge_reader');
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('settings: the mobile-phase additives are ticked by role, with reagents of the method\'s own', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  await page.selectOption('#method-select', 'iprp_neg_oligo');
  await waitReady(page);
  const KEY = 'deconvolution.adducts.additives';
  const row = `#settings-root .set-row[data-key="${KEY}"]`;
  await page.waitForSelector(row + ' .add-ed input[data-additive="TPA"]', { state: 'attached' });
  // grouped by role: amines, fluoro-alcohols, acids, salts; none ticked in a bundled method
  const roles = await page.$$eval(row + ' .add-role-name', (els) => els.map((e) => e.textContent));
  assert.deepEqual(roles, ['离子对试剂（胺）', '氟代醇', '酸', '盐（缓冲盐）', '其他']);
  assert.equal(await page.$$eval(row + ' .add-ed input[type=checkbox]:checked', (els) => els.length), 0);
  assert.match(await page.textContent(row), /未选：按「流动相（加合物）模式」的加合物/);
  for (const k of ['TPA', 'HFIP', 'DHMA']) await page.$eval(`${row} input[data-additive="${k}"]`, (b) => b.click());
  await page.waitForFunction((k) => (LCMS.ui.settings.getOverrides()[k] || []).length === 3, KEY);
  // in the list's order, not the order ticked
  assert.deepEqual((await page.evaluate(() => LCMS.ui.settings.getOverrides()))[KEY], ['TPA', 'DHMA', 'HFIP']);
  // a reagent of the method's own as NAME=FORMULA; a malformed one marks the field
  await page.$eval(row + ' .add-ed input[type=text]', (t) => { t.value = 'TEHA=C8H19N'; t.dispatchEvent(new Event('change')); });
  await page.waitForFunction((k) => (LCMS.ui.settings.getOverrides()[k] || []).includes('TEHA=C8H19N'), KEY);
  assert.deepEqual(await page.evaluate(() => LCMS.ui.settings.invalid()), []);
  await page.$eval(row + ' .add-ed input[type=text]', (t) => { t.value = 'not a formula!'; t.dispatchEvent(new Event('change')); });
  await page.waitForFunction((k) => LCMS.ui.settings.invalid().includes(k), KEY);
  assert.ok(await page.$eval(row + ' .add-ed input[type=text]', (t) => t.classList.contains('bad')));
  await page.$eval(row + ' .add-ed input[type=text]', (t) => { t.value = ''; t.dispatchEvent(new Event('change')); });
  await page.waitForFunction(() => LCMS.ui.settings.invalid().length === 0);
  assert.match(await page.textContent(row), /已选 3 种/);
  assert.match(await page.textContent('#settings-root .set-changed-list'), /流动相添加剂：（无） → TPA, DHMA, HFIP/);
  await page.$eval(row, (r) => { r.closest('details').open = true; r.scrollIntoView({ block: 'center' }); });
  await shot(page, '02d_settings_additives');
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('settings: typed controls, checks, overrides', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  await page.selectOption('#method-select', 'iprp_neg_oligo');
  await waitReady(page);
  const rowSel = (key) => '#settings-root .set-row[data-key="' + key + '"]';
  const keys = await page.evaluate(() => LCMS.ui.settings.rows().map((r) => r.key));
  // the polarity of unmarked scans is chosen with the data file, not twice
  assert.ok(!keys.includes('cli.assume_polarity'));
  await page.click('label.switch:has-text("显示高级设置")');
  await page.evaluate(() => document.querySelectorAll('#settings-root details').forEach((d) => { d.open = true; }));
  // a range with open ends: one end only
  if (keys.includes('deconvolution.mz_range')) {
    await page.fill(rowSel('deconvolution.mz_range') + ' input >> nth=0', '400');
    await page.press(rowSel('deconvolution.mz_range') + ' input >> nth=0', 'Tab');
    assert.deepEqual(await page.evaluate(() => LCMS.ui.settings.values()['deconvolution.mz_range']), [400, null]);
  }
  // an integer range: a fraction and an inverted range are refused, start blocked
  if (keys.includes('deconvolution.charge_range')) {
    const a = rowSel('deconvolution.charge_range') + ' input >> nth=0';
    const b = rowSel('deconvolution.charge_range') + ' input >> nth=1';
    await page.fill(a, '2.5'); await page.press(a, 'Tab');
    assert.match(await page.textContent(rowSel('deconvolution.charge_range')), /需要整数/);
    await page.fill(a, '50'); await page.press(a, 'Tab');
    assert.match(await page.textContent(rowSel('deconvolution.charge_range')), /起点须小于终点/);
    assert.ok((await page.evaluate(() => LCMS.ui.settings.invalid())).includes('deconvolution.charge_range'));
    await page.click(rowSel('deconvolution.charge_range') + ' button:has-text("恢复")');
    assert.deepEqual(await page.evaluate(() => LCMS.ui.settings.invalid()), []);
  }
  // JSON: invalid text is marked, valid text is kept as data
  const jsonKey = keys.find((k) => /timed_events$/.test(k));
  if (jsonKey) {
    const ta = rowSel(jsonKey) + ' textarea';
    await page.fill(ta, '[{"time": 1.2,');
    await page.press(ta, 'Tab');
    assert.ok((await page.evaluate(() => LCMS.ui.settings.invalid())).includes(jsonKey));
    await page.fill(ta, '[{"time": 1.2, "event": "solvent_peak", "value": null}]');
    await page.press(ta, 'Tab');
    assert.deepEqual((await page.evaluate((k) => LCMS.ui.settings.getOverrides()[k], jsonKey)), [{ time: 1.2, event: 'solvent_peak', value: null }]);
  }
  // a list of names stays a list of strings
  if (keys.includes('deconvolution.adducts.include')) {
    const t = rowSel('deconvolution.adducts.include') + ' input';
    await page.fill(t, 'Na, K，TEA');
    await page.press(t, 'Tab');
    assert.deepEqual(await page.evaluate(() => LCMS.ui.settings.values()['deconvolution.adducts.include']), ['Na', 'K', 'TEA']);
  }
  // the run switches go as process() options, the method values as overrides
  await page.selectOption(rowSel('cli.merge_adduct_forms') + ' select', { label: '合并' });
  assert.deepEqual(await page.evaluate(() => LCMS.ui.settings.getRunOptions()), { mergeAdductForms: true });
  assert.ok(!('cli.merge_adduct_forms' in await page.evaluate(() => LCMS.ui.settings.getOverrides())));
  await shot(page, '02b_settings_advanced');
  await page.click('.set-reset-all');
  assert.deepEqual(await page.evaluate(() => LCMS.ui.settings.changed()), []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('a cancelled run says so and the page stays usable', async () => {
  const { page, ctx, errors } = await openPage('?mock=1');
  await waitReady(page);
  await page.setInputFiles('#file-run', { name: 'demo_oligo.mzML', mimeType: 'application/xml', buffer: Buffer.from('x') });
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  await page.click('#btn-process');
  await page.waitForFunction(() => !document.getElementById('btn-cancel').disabled);
  await page.click('#btn-cancel');
  await page.waitForFunction(() => /已取消/.test(document.getElementById('process-bar').textContent));
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  // a file the engine cannot read shows the Chinese message with the details behind it
  await page.setInputFiles('#file-run', { name: 'broken.mzML', mimeType: 'application/xml', buffer: Buffer.from('x') });
  await page.waitForFunction(() => /数据文件无法读取/.test(document.getElementById('run-info').textContent));
  assert.match(await page.textContent('#run-info'), /代码 code: E_READ/);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('species table: filters change the counts, sorting orders the rows', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_protein.mzML');
  const count = () => page.$$eval('#species-table tbody tr[data-sid]:not(.form-row)', (r) => r.length);
  const total = await count();
  assert.ok(total >= 5, 'species rows: ' + total);
  assert.match(await page.textContent('#flt-counts'), new RegExp('显示 ' + total + ' / ' + total));
  // min percent
  await page.fill('#flt-minPct', '5');
  await page.waitForFunction((t) => document.querySelectorAll('#species-table tbody tr[data-sid]:not(.form-row)').length < t, total);
  const fewer = await count();
  const expect = await page.evaluate(() => LCMS.store.rows().filter((r) => !r.form_row && LCMS.ui.filters.primaryPct(r) >= 5).length);
  assert.equal(fewer, expect);
  assert.match(await page.textContent('#flt-counts'), new RegExp('显示 ' + fewer + ' / ' + total));
  // the judgement level filter: only rows with a warn or problem judgement
  await page.fill('#flt-minPct', '');
  await page.selectOption('#flt-level', 'warn');
  await page.waitForTimeout(400);
  const warnRows = await count();
  const expWarn = await page.evaluate(() => LCMS.store.rows().filter((r) => !r.form_row && ['warn', 'problem'].includes(LCMS.ui.filters.levelOf(r))).length);
  assert.equal(warnRows, expWarn);
  await page.click('#flt-reset');
  await page.waitForFunction((t) => document.querySelectorAll('#species-table tbody tr[data-sid]:not(.form-row)').length === t, total);
  // text search by mass
  const mass = await page.evaluate(() => LCMS.store.rows().find((r) => !r.form_row).mass);
  await page.fill('#flt-text', String(Math.round(mass)));
  await page.waitForFunction(() => document.querySelectorAll('#species-table tbody tr[data-sid]:not(.form-row)').length >= 1);
  await page.waitForTimeout(300);
  assert.ok(await count() < total);
  await page.fill('#flt-text', '');
  await page.waitForTimeout(300);
  // sorting by RT: ascending, then descending, then the original order
  const rts = () => page.$$eval('#species-table tbody tr[data-sid]:not(.form-row) td.c-rt', (t) => t.map((x) => Number(x.textContent)));
  const orig = await rts();
  await page.click('#species-table thead th[data-key="rt"]');
  const asc = await rts();
  assert.deepEqual(asc, [...orig].sort((a, b) => a - b));
  await page.click('#species-table thead th[data-key="rt"]');
  const desc = await rts();
  assert.deepEqual(desc, [...orig].sort((a, b) => b - a));
  await page.click('#species-table thead th[data-key="rt"]');
  assert.deepEqual(await rts(), orig);
  // keyboard: arrow down and Enter open the review of that species
  await page.focus('#species-table tbody tr[data-sid]');
  await page.keyboard.press('ArrowDown');
  const sid = await page.evaluate(() => document.activeElement.dataset.sid);
  await page.keyboard.press('Enter');
  assert.equal(await page.evaluate(() => LCMS.ui.shell.current), 'review');
  assert.equal(String(await page.evaluate(() => LCMS.store.selected)), sid);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('in-source fragment candidates: filter, batch verdict with undo, links to the parent', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_protein.mzML');
  const count = () => page.$$eval('#species-table tbody tr[data-sid]:not(.form-row)', (r) => r.length);
  const total = await count();
  const cands = await page.evaluate(() => LCMS.store.rows().filter((r) => !r.form_row && LCMS.ui.filters.isInsource(r)).map((r) => r.species_id));
  assert.ok(cands.length >= 2, 'candidates in the protein run: ' + cands.length);
  assert.ok(await page.isVisible('#flt-insource'));
  assert.match(await page.textContent('#flt-insource'), new RegExp('只看候选（' + cands.length + '）'));
  // only the candidates, then all but them
  await page.selectOption('#flt-insource', 'only');
  await page.waitForFunction((n) => document.querySelectorAll('#species-table tbody tr[data-sid]:not(.form-row)').length === n, cands.length);
  const shown = await page.$$eval('#species-table tbody tr[data-sid]:not(.form-row)', (r) => r.map((x) => Number(x.dataset.sid)));
  assert.deepEqual([...shown].sort((a, b) => a - b), [...cands].sort((a, b) => a - b));
  await page.selectOption('#flt-insource', 'hide');
  await page.waitForFunction((n) => document.querySelectorAll('#species-table tbody tr[data-sid]:not(.form-row)').length === n, total - cands.length);
  await page.selectOption('#flt-insource', 'only');
  await page.waitForFunction((n) => document.querySelectorAll('#species-table tbody tr[data-sid]:not(.form-row)').length === n, cands.length);
  // one of them reviewed already: skipped by default, changed when asked
  const first = cands[0];
  await page.evaluate((id) => LCMS.store.setDecision(id, 'confirmed'), first);
  await page.click('#flt-batch');
  await page.waitForSelector('#error-dialog[open] #batch-apply');
  assert.ok(await page.isDisabled('#batch-apply'), 'nothing chosen yet');
  await page.selectOption('#batch-verdict', 'rejected');
  assert.equal((await page.textContent('#batch-apply')).trim(), '应用到 ' + (cands.length - 1) + ' 个物种');
  await page.uncheck('#batch-skip');
  assert.equal((await page.textContent('#batch-apply')).trim(), '应用到 ' + cands.length + ' 个物种');
  await page.check('#batch-skip');
  await page.selectOption('#batch-include', 'false');
  await page.click('#batch-apply');
  await page.waitForSelector('#error-dialog:not([open])', { state: 'attached' });
  const states = () => page.evaluate((ids) => ids.map((id) => { const d = LCMS.store.decision(id); return d ? [d.verdict || null, d.include_in_total === undefined ? null : d.include_in_total] : [null, null]; }), cands);
  const after = await states();
  assert.deepEqual(after[0], ['confirmed', null], 'the reviewed one is left as it was');
  for (const s of after.slice(1)) assert.deepEqual(s, ['rejected', false]);
  // species the filters hide are not touched
  const others = await page.evaluate((ids) => LCMS.store.rows().filter((r) => !r.form_row && !ids.includes(r.species_id))
    .filter((r) => { const d = LCMS.store.decision(r.species_id); return d && d.verdict; }).length, cands);
  assert.equal(others, 0);
  // 撤销 in the toast puts them back
  await page.waitForSelector('#batch-undo');
  assert.match(await page.textContent('#toasts'), new RegExp('已对 ' + (cands.length - 1) + ' 个物种设定：否决，不计入总量'));
  await page.click('#batch-undo');
  const undone = await states();
  assert.deepEqual(undone[0], ['confirmed', null]);
  for (const s of undone.slice(1)) assert.deepEqual(s, [null, null]);
  // cancel changes nothing
  await page.click('#flt-batch');
  await page.waitForSelector('#error-dialog[open] #batch-verdict');
  await page.selectOption('#batch-verdict', 'uncertain');
  await page.keyboard.press('Escape');
  await page.waitForSelector('#error-dialog:not([open])', { state: 'attached' });
  assert.deepEqual(await states(), undone);
  // the review panel links a candidate to its parent and back
  const cand = cands[1];
  const parent = await page.evaluate((id) => LCMS.store.species(id).judgements.find((j) => j.code === 'INSOURCE_CANDIDATE').params.parent, cand);
  await page.selectOption('#flt-insource', 'all');
  await page.evaluate((id) => { LCMS.ui.results.select(id); LCMS.ui.shell.show('review'); }, cand);
  await page.waitForSelector('#review-judgements button[data-goto="' + parent + '"]');
  assert.match(await page.textContent('#review-judgements button[data-goto="' + parent + '"]'), new RegExp('转到母体 #' + parent));
  await page.click('#review-judgements button[data-goto="' + parent + '"]');
  await page.waitForFunction((p) => String(LCMS.store.selected) === String(p), parent);
  await page.waitForSelector('#review-judgements button[data-goto="' + cand + '"]');
  assert.equal((await page.textContent('#review-judgements button[data-goto="' + cand + '"]')).trim(), '#' + cand);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('结果对比: results saved with different settings, compared, kept, exported and loaded again', async () => {
  const ctx = await browser.newContext({ viewport: VIEW, acceptDownloads: true, locale: 'zh-CN' });
  let { page, errors } = await openPage('?mock=1&fast=1', ctx);
  await processRun(page, 'demo_protein.mzML');
  const sets = () => page.evaluate(() => LCMS.ui.compare.sets().map((s) => ({ label: s.label, name: s.name, n: s.species.length })));
  await page.click('#results-add-compare');
  assert.deepEqual((await sets()).map((s) => s.label), ['A']);
  await page.waitForFunction(() => /已加入结果对比：A/.test(document.getElementById('toasts').textContent));
  // the same result again: refused, said
  await page.click('#results-add-compare');
  await page.waitForFunction(() => /已在结果对比中（A/.test(document.getElementById('toasts').textContent));
  assert.equal((await sets()).length, 1);
  // a setting changed, processed again, saved from the page itself
  await page.evaluate(() => { LCMS.ui.shell.show('process'); LCMS.ui.settings.set('linking.insource_min_ratio', 3); });
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  await page.click('#btn-process');
  await page.waitForFunction(() => LCMS.ui.shell.current === 'results' && LCMS.store.bundle && LCMS.store.bundle.cli.overrides['linking.insource_min_ratio'] === 3);
  await page.click('#tab-compare');
  await page.click('#cmp-add');
  assert.deepEqual((await sets()).map((s) => s.label), ['A', 'B']);
  assert.match((await sets())[1].name, /改动 1 项设置/);
  const row = await page.$$eval('#cmp-settings tbody tr[data-key="linking.insource_min_ratio"] td', (td) => td.map((x) => x.textContent.trim()));
  assert.equal(row.length, 3);
  assert.match(row[0], /linking\.insource_min_ratio/);
  assert.deepEqual(row.slice(1), ['5', '3']);
  const n = (await sets())[0].n;
  assert.match(await page.textContent('#cmp-overview-text'), new RegExp('共 ' + n + ' 个物种，其中 ' + n + ' 个在所选 2 组结果中都有'));
  assert.equal(await page.$('#cmp-overlap'), null, 'the pairs table only with three or more');
  // a third result: one species fewer, one more, an amount moved by 2.5 points
  await page.evaluate(() => {
    const s = JSON.parse(JSON.stringify(LCMS.ui.compare.sets()[0]));
    s.id = 'third'; s.key = 'third'; s.name = '第三组';
    s.species.sort((a, b) => b.pct - a.pct);
    s.species[0].pct += 2.5;
    s.species.pop();
    s.species.push({ ...s.species[0], id: 99, mass: 12345.6, mass_average: 12345.6, mass_mono: null, pct: 0.4, name: 'extra' });
    const r = LCMS.ui.compare.importData({ schema: 'lcmsdeconv.web.compare/1', sets: [s] });
    if (r.added !== 1) throw new Error('not added');
  });
  await page.waitForSelector('#cmp-overlap');
  assert.deepEqual((await sets()).map((s) => s.label), ['A', 'B', 'C']);
  const over = await page.$$eval('#cmp-overview tbody tr', (tr) => tr.map((r) => [...r.querySelectorAll('td')].slice(2).map((x) => Number(x.textContent))));
  assert.deepEqual(over, [[n, n - 1, 0], [n, n - 1, 0], [n, n - 1, 1]]);
  const count = () => page.$$eval('#cmp-table tbody tr', (r) => r.length);
  assert.equal(await count(), n + 1);
  await page.selectOption('#cmp-view', 'some');
  await page.waitForFunction(() => document.querySelectorAll('#cmp-table tbody tr').length === 2);
  await page.selectOption('#cmp-view', 'diff');
  await page.waitForFunction(() => document.querySelectorAll('#cmp-table tbody tr').length === 3);
  assert.equal(await page.$$eval('#cmp-table .cmp-chg', (x) => x.length), 1, 'the 2.5-point change stands out');
  await page.fill('#cmp-dpct', '3');
  await page.press('#cmp-dpct', 'Enter');
  await page.waitForFunction(() => document.querySelectorAll('#cmp-table tbody tr').length === 2);
  // the reference: C; B left out of the comparison; A renamed
  await page.check('#cmp-sets input.cmp-ref[data-id="third"]');
  await page.waitForFunction(() => /参照/.test(document.querySelector('#cmp-table thead th.cmp-refcol').textContent) &&
    document.querySelector('#cmp-table thead th.cmp-refcol .cmp-label').textContent === 'C');
  const bId = await page.evaluate(() => LCMS.ui.compare.sets()[1].id);
  await page.uncheck('#cmp-sets input.cmp-use[data-id="' + bId + '"]');
  await page.waitForFunction(() => document.querySelectorAll('#cmp-table thead th.cmp-set').length === 2);
  const aName = page.locator('#cmp-sets input.cmp-name').first();
  await aName.fill('方法原设置');
  await aName.press('Enter');
  await page.waitForFunction(() => LCMS.ui.compare.sets()[0].name === '方法原设置');
  // CSV of the rows shown
  await page.selectOption('#cmp-view', 'all');
  await page.waitForFunction((k) => document.querySelectorAll('#cmp-table tbody tr').length === k, n + 1);
  const csv = await saveDownload(page, () => page.click('#cmp-csv'));
  assert.match(path.basename(csv), /_结果对比\.csv$/);
  const lines = fs.readFileSync(csv, 'utf8').replace(/^\ufeff/, '').trim().split(/\r\n/);
  assert.equal(lines.length, n + 2);
  assert.match(lines[0], /^组,极性,质量 \(Da\),质量类型,RT \(min\),名称,出现于,A 物种编号,/);
  // the comparison file, the page reloaded (kept in the browser), all deleted, the file loaded
  const file = await saveDownload(page, () => page.click('#cmp-save'));
  assert.match(path.basename(file), /\.compare\.json$/);
  assert.equal(JSON.parse(fs.readFileSync(file, 'utf8')).sets.length, 3);
  // a species of the result shown (B, chosen again) opens in 审阅
  await page.check('#cmp-sets input.cmp-use[data-id="' + bId + '"]');
  await page.waitForSelector('#cmp-table button.cmp-open');
  const sid = await page.$eval('#cmp-table button.cmp-open', (b) => b.dataset.sid);
  await page.click('#cmp-table button.cmp-open');
  await page.waitForFunction((s) => LCMS.ui.shell.current === 'review' && String(LCMS.store.selected) === s, sid);
  assert.deepEqual(errors, []);
  await page.close();
  ({ page, errors } = await openPage('?mock=1&fast=1#compare', ctx));
  await page.waitForSelector('#cmp-sets');
  assert.deepEqual((await sets()).map((s) => s.name), ['方法原设置', (await sets())[1].name, '第三组']);
  assert.equal(await page.evaluate(() => LCMS.ui.compare.state().ref), 'third');
  assert.equal(await page.inputValue('#cmp-dpct'), '3');
  assert.ok(await page.isChecked('#cmp-sets input.cmp-use[data-id="' + bId + '"]'));
  assert.ok(await page.isDisabled('#cmp-add'), 'no result shown after the reload');
  await page.click('#cmp-clear');
  await page.click('#error-dialog button.primary');
  await page.waitForSelector('#cmp-empty');
  assert.equal((await sets()).length, 0);
  await page.setInputFiles('#file-compare', file);
  await page.waitForFunction(() => LCMS.ui.compare.sets().length === 3);
  await page.waitForFunction(() => /已载入 3 组结果/.test(document.getElementById('toasts').textContent));
  // loading it again adds nothing
  await page.setInputFiles('#file-compare', file);
  await page.waitForFunction(() => /已载入 0 组结果；3 组已在对比中/.test(document.getElementById('toasts').textContent));
  await page.click('#cmp-sets button.cmp-del[data-id="third"]');
  await page.waitForFunction(() => LCMS.ui.compare.sets().length === 2);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('review keyboard flow changes the store and survives a reload (autosave)', async () => {
  const ctx = await browser.newContext({ viewport: VIEW, acceptDownloads: true });
  let { page, errors } = await openPage('?mock=1&fast=1', ctx);
  await processRun(page, 'demo_oligo.mzML');
  await page.evaluate(() => LCMS.ui.shell.show('review'));
  await page.waitForFunction(() => LCMS.store.selected !== null);
  const ids = await page.evaluate(() => LCMS.ui.results.reviewIds());
  assert.equal(await page.evaluate(() => LCMS.store.selected), ids[0]);
  await page.locator('#rl-items').focus();
  // 1 confirms and moves to the next species
  await page.keyboard.press('1');
  assert.equal(await page.evaluate((id) => LCMS.store.decision(id).verdict, ids[0]), 'confirmed');
  assert.equal(await page.evaluate(() => LCMS.store.selected), ids[1]);
  // 2 rejects; a rejected species is not counted by default
  await page.keyboard.press('2');
  assert.equal(await page.evaluate((id) => LCMS.store.decision(id).verdict, ids[1]), 'rejected');
  assert.equal(await page.evaluate((id) => LCMS.store.effectiveInclude(id), ids[1]), false);
  // K goes back; T counts it after all; 0 clears the verdict
  await page.keyboard.press('k');
  assert.equal(await page.evaluate(() => LCMS.store.selected), ids[1]);
  await page.keyboard.press('t');
  assert.equal(await page.evaluate((id) => LCMS.store.decision(id).include_in_total, ids[1]), true);
  await page.keyboard.press('3');
  assert.equal(await page.evaluate((id) => LCMS.store.decision(id).verdict, ids[1]), 'uncertain');
  assert.equal(await page.evaluate(() => LCMS.store.selected), ids[2]);
  // J / ArrowDown and K / ArrowUp move; Enter writes a comment, Esc leaves it
  await page.keyboard.press('j');
  assert.equal(await page.evaluate(() => LCMS.store.selected), ids[3]);
  await page.keyboard.press('2');
  await page.keyboard.press('k');
  assert.equal(await page.evaluate(() => LCMS.store.selected), ids[3]);
  await page.keyboard.press('0');
  assert.equal(await page.evaluate((id) => (LCMS.store.decision(id) || {}).verdict || null, ids[3]), null);
  await page.keyboard.press('ArrowUp');
  await page.keyboard.press('ArrowUp');
  await page.keyboard.press('k');
  assert.equal(await page.evaluate(() => LCMS.store.selected), ids[0]);
  await page.keyboard.press('Enter');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'review-comment');
  await page.keyboard.type('主峰，同位素清楚');
  await page.keyboard.press('Escape');
  assert.equal(await page.evaluate((id) => LCMS.store.decision(id).comment, ids[0]), '主峰，同位素清楚');
  // per-charge-state verdict by mouse
  await page.click('#review-panel .states-table button[data-v="rejected"]');
  const charges = await page.evaluate((id) => LCMS.store.decision(id).charges, ids[0]);
  assert.equal(Object.values(charges)[0], 'rejected');
  // N asks the plot code for a note; without one listening a text note goes in
  const hasPlots = await page.evaluate(() => LCMS.bus.has('note:new'));
  if (!hasPlots) {
    await page.keyboard.press('n');
    await page.fill('#review-note-text', '肩峰');
    await page.keyboard.press('Enter');
    assert.equal(await page.evaluate((id) => LCMS.store.notesFor(id).length, ids[0]), 1);
  } else {
    // the plot code asks for the text at the cursor of a review plot
    await page.keyboard.press('n');
    await page.waitForSelector('#review-plots .lp-prompt input');
    await page.fill('#review-plots .lp-prompt input', '肩峰');
    await page.keyboard.press('Enter');
    await page.waitForFunction((id) => LCMS.store.notesFor(id).length === 1, ids[0]);
    assert.equal(await page.evaluate((id) => LCMS.store.notesFor(id)[0].text, ids[0]), '肩峰');
    assert.match(await page.textContent('#review-notes'), /肩峰/);
  }
  await shot(page, '05_review');
  assert.match(await page.textContent('#save-state'), /未保存到文件/);
  const before = JSON.parse(await page.evaluate(() => LCMS.store.serialise()));
  await page.evaluate(() => LCMS.store.flushAutosave());
  assert.deepEqual(errors, []);
  // reload, open and process the same file again: the draft comes back
  await page.close();
  ({ page, errors } = await openPage('?mock=1&fast=1', ctx));
  await processRun(page, 'demo_oligo.mzML');
  const after = JSON.parse(await page.evaluate(() => LCMS.store.serialise()));
  assert.deepEqual(after.decisions, before.decisions);
  assert.equal(after.notes.length, before.notes.length);
  await page.waitForFunction(() => Array.from(document.querySelectorAll('.toast')).some((t) => /已恢复/.test(t.textContent)));
  // the table shows the verdict marks
  assert.ok(await page.$('#species-table tbody tr.rejected') === null);
  assert.equal(await page.$$eval('#species-table .vmark.v-confirmed', (x) => x.length), 1);
  // another file has its own (empty) review
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.setInputFiles('#file-run', { name: 'other_oligo.mzML', mimeType: 'application/xml', buffer: Buffer.from('another file') });
  await page.waitForFunction(() => LCMS.store.runInfo && LCMS.store.runInfo.name === 'other_oligo');
  assert.equal(await page.evaluate(() => Object.keys(LCMS.store.review.decisions).length), 0);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('review file: save, clear, load back', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_oligo.mzML');
  const ids = await page.evaluate(() => LCMS.ui.results.reviewIds());
  await page.evaluate((ids) => {
    LCMS.store.setDecision(ids[0], 'confirmed');
    LCMS.store.setDecision(ids[2], 'uncertain');
    LCMS.store.setComment(ids[2], '需复核');
    LCMS.store.setInclude(ids[3], false);
    LCMS.store.setAnalyst('ZS');
    LCMS.store.addNote({ scope: 'viewer', plot: 'tic', x: [1.2, 1.4], text: '杂质' });
  }, ids);
  await page.evaluate(() => LCMS.ui.shell.show('export'));
  const file = await saveDownload(page, () => page.click('#btn-save-review'));
  assert.match(path.basename(file), /\.review\.json$/);
  const saved = JSON.parse(fs.readFileSync(file, 'utf8'));
  assert.equal(saved.schema, 'lcmsdeconv.web.review/1');
  assert.equal(saved.decisions[String(ids[0])].verdict, 'confirmed');
  assert.equal(saved.decisions[String(ids[2])].comment, '需复核');
  assert.equal(saved.decisions[String(ids[3])].include_in_total, false);
  assert.equal(saved.reviewer, 'ZS');
  assert.equal(saved.notes.length, 1);
  assert.ok(saved.run.fingerprint);
  await page.waitForFunction(() => /审阅已保存/.test(document.getElementById('save-state').textContent));
  // a new, empty review (confirmed in the page's dialog)
  await page.click('text=新建空白审阅');
  await page.click('#error-dialog button.primary');
  await page.waitForFunction(() => Object.keys(LCMS.store.review.decisions).length === 0);
  // load the file back
  await page.setInputFiles('#file-review', file);
  await page.waitForFunction(() => Object.keys(LCMS.store.review.decisions).length === 3);
  const back = JSON.parse(await page.evaluate(() => LCMS.store.serialise()));
  assert.deepEqual(back.decisions, saved.decisions);
  assert.deepEqual(back.notes, saved.notes);
  assert.match(await page.textContent('#review-file-msg'), /已载入/);
  // a file of another run loads with a warning
  const other = Object.assign({}, saved, { run: Object.assign({}, saved.run, { fingerprint: 'sha256:other' }) });
  const otherPath = path.join(downloads, 'other.review.json');
  fs.writeFileSync(otherPath, JSON.stringify(other));
  await page.setInputFiles('#file-review', otherPath);
  await page.click('#error-dialog button.primary');   // replaces the current decisions
  await page.waitForFunction(() => /指纹与当前打开的运行不同/.test(document.getElementById('review-file-msg').textContent));
  // not a review file: an error in Chinese
  const bad = path.join(downloads, 'bad.review.json');
  fs.writeFileSync(bad, JSON.stringify({ schema: 'something else' }));
  await page.setInputFiles('#file-review', bad);
  await page.click('#error-dialog button.primary');
  await page.waitForFunction(() => /无法载入审阅文件/.test(document.getElementById('error-dialog').textContent));
  await page.click('#error-dialog button.primary');
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('processing again: review entries follow their species by mass and RT, not by id; one with no species is kept apart', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_oligo.mzML');
  const before = await page.evaluate(() => {
    const S = LCMS.store;
    const ids = Object.keys(S.bundle.species).sort((a, b) => a - b);
    const [a, c] = [ids[0], ids[1]];
    S.setDecision(a, 'confirmed');
    S.setComment(a, '主成分');
    S.setDecision(c, 'rejected');
    S.addNote({ scope: 'species', species_id: Number(a), plot: 'eic', x: 1.0, text: '峰顶' });
    return { ids, a, c, mass: S.bundle.species[a].mass, anchored: !!S.decision(a).species, key: S.decision(a).result };
  });
  assert.ok(before.ids.length >= 3, 'three species at least');
  assert.ok(before.anchored, 'a decision records the species it was made on');
  // the "same run processed again" with other settings: ids in reverse order, species c gone
  const after = await page.evaluate(({ ids, c }) => {
    const S = LCMS.store;
    const nb = JSON.parse(JSON.stringify(S.bundle));
    const perm = {};
    ids.forEach((k, i) => { perm[k] = ids[ids.length - 1 - i]; });
    const map = (k) => (k === null || k === undefined ? k : Number(perm[String(k)]));
    nb.species = {};
    ids.filter((k) => k !== c).forEach((k) => { nb.species[perm[k]] = Object.assign({}, S.bundle.species[k], { id: Number(perm[k]) }); });
    const fix = (rows) => rows.filter((r) => String(r.species_id) !== c && String(r.parent_id) !== c)
      .map((r) => Object.assign({}, r, r.form_row ? { parent_id: map(r.parent_id) } : { id: map(r.id), species_id: map(r.species_id) }));
    nb.rows = fix(nb.rows || []);
    if (nb.rows_by_basis) Object.keys(nb.rows_by_basis).forEach((k) => { nb.rows_by_basis[k] = fix(nb.rows_by_basis[k]); });
    nb.species_order = (nb.species_order || []).filter((k) => String(k) !== c).map(map);
    nb.method = Object.assign({}, nb.method, { yaml: (nb.method.yaml || '') + '\n# another setting\n' });
    window.__rematch = [];
    LCMS.bus.on('review:rematched', (r) => window.__rematch.push(r && { moved: r.moved.length, unmatched: r.unmatched }));
    S.setBundle(nb);
    LCMS.bus.emit('process:done', { bundle: nb });
    return { perm, rm: window.__rematch.slice(), dec: S.review.decisions, notes: S.review.notes, unmatched: S.review.unmatched,
             key: S.resultKey() };
  }, before);
  const na = after.perm[before.a];
  assert.notEqual(na, before.a, 'the species got another id');
  assert.equal(after.dec[na].verdict, 'confirmed', 'the verdict followed its species');
  assert.equal(after.dec[na].comment, '主成分');
  assert.equal(after.dec[na].species.mass, before.mass);
  assert.equal(after.dec[na].result, before.key, 'it still says which processing it was made on');
  assert.notEqual(after.key, before.key);
  for (const [k, d] of Object.entries(after.dec)) if (k !== na) assert.ok(!d.verdict, `no verdict moved to #${k}`);
  assert.equal(after.notes.filter((n) => n.scope === 'species').length, 1);
  assert.equal(String(after.notes.find((n) => n.scope === 'species').species_id), na, 'the note followed too');
  assert.equal(after.unmatched.length, 1, 'the decision on the species now missing is kept apart');
  assert.equal(after.unmatched[0].decision.verdict, 'rejected');
  assert.equal(String(after.unmatched[0].former_id), before.c);
  assert.deepEqual(after.rm.at(-1), { moved: 1, unmatched: 1 });
  // the 结果 page says so, with the entry and its buttons
  await page.waitForSelector('#results-review-match-unmatched');
  assert.match(await page.textContent('#results-review-match-unmatched'), /1 项审阅结论或标注未能对应到本次结果中的物种/);
  assert.match(await page.textContent('#results-review-match'), /#\d+ → #\d+/);
  // the 需关注 / 已审 counts and the export summary agree with the store: one reviewed species
  const counts = await page.evaluate(() => LCMS.ui.filters.apply(null, LCMS.store.defaultFilters()).counts);
  assert.equal(counts.reviewed, 1);
  // give it to a species picked in 审阅 (the page asks first)
  const target = String(after.perm[before.ids[2]]);
  await page.evaluate((t) => LCMS.bus.emit('species:select', { species_id: Number(t) }), target);
  await page.waitForSelector(`#results-review-match-unmatched button[data-um="0"]`);
  assert.match(await page.textContent('#results-review-match-unmatched button[data-um="0"]'), new RegExp('#' + target));
  await page.click('#results-review-match-unmatched button[data-um="0"]', { force: true });
  await page.click('#error-dialog button.primary');
  await page.waitForFunction(() => LCMS.store.review.unmatched.length === 0);
  assert.equal(await page.evaluate((t) => LCMS.store.decision(t).verdict, target), 'rejected');
  await page.waitForFunction(() => !document.getElementById('results-review-match-unmatched'));
  // the review file keeps the records; loaded into the original result, the entries go back
  const saved = JSON.parse(await page.evaluate(() => LCMS.store.serialise()));
  assert.ok(saved.decisions[na].species && saved.result && Array.isArray(saved.unmatched));
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('sample information computes through the engine and matches the species', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  await page.selectOption('#sample-kind', 'formula');
  await page.fill('#sample-formula', 'C10H13N5O4');
  await page.waitForFunction(() => document.getElementById('sample-mono') && /267\.09/.test(document.getElementById('sample-mono').textContent));
  assert.equal((await page.textContent('#sample-formula-out')).trim(), 'C10H13N5O4');
  assert.equal(await page.evaluate(() => LCMS.store.sample.formula), 'C10H13N5O4');
  // an error in the input is shown in Chinese
  await page.fill('#sample-formula', 'C10Xx3');
  await page.waitForFunction(() => /无法计算理论值/.test(document.getElementById('sample-result').textContent));
  // a nucleic acid by sequence with PS linkages
  await page.selectOption('#sample-kind', 'oligo_sequence');
  await page.fill('#sample-sequence', 'A*C*G*T*ACGT');
  await page.waitForFunction(() => /8 nt · PS 4/.test(document.getElementById('sample-seqinfo').textContent));
  await page.waitForFunction(() => document.getElementById('sample-average'));
  await shot(page, '06_sample');
  // the expected mass of the main species: after processing it is matched
  await processRun(page, 'demo_oligo.mzML');
  const main = await page.evaluate(() => LCMS.store.species(LCMS.store.rows()[0].species_id));
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.selectOption('#sample-kind', 'mass');
  await page.fill('#sample-mass', String(main.mass.toFixed(2)));
  await page.waitForFunction(() => LCMS.store.match && LCMS.store.match.matches.length > 0);
  assert.equal(await page.evaluate(() => LCMS.store.match.best), main.id);
  await page.waitForSelector('#sample-matches li');
  // the table marks it and the filter keeps only it
  await page.evaluate(() => LCMS.ui.shell.show('results'));
  await page.click('label:has(#flt-onlyTarget)');
  await page.waitForFunction(() => document.querySelectorAll('#species-table tbody tr[data-sid]:not(.form-row)').length === 1);
  assert.ok(await page.$('#species-table .tmark'));
  await page.click('label:has(#flt-onlyTarget)');
  // the sample is kept in the review
  assert.equal(JSON.parse(await page.evaluate(() => LCMS.store.serialise())).sample.kind, 'mass');
  assert.deepEqual(errors, []);
  await ctx.close();
});

// a stand-in antibody: a heavy chain that ends in Lys and starts with Glu (so the related forms
// hold the C-terminal Lys and the pyroGlu variants) and a light chain with a Met (oxidation)
const P_HEAVY = 'EVQLVESGGGLVQPGGSLRK';
const P_LIGHT = 'DIQMTQSPSSLSASVGDRVT';

uiTest('a protein target: chains, glycoform combinations and the payload (DAR) distribution', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  await processRun(page, 'demo_oligo.mzML');
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.selectOption('#sample-kind', 'protein');
  await page.waitForSelector('#sample-chains .ch-row');
  const num = async (sel) => Number((await page.textContent(sel)).replace(/[, ]/g, ''));
  const ch = (n, cls) => `#sample-chains .ch-row:nth-of-type(${n}) ${cls}`;
  await page.fill(ch(1, '.ch-name'), '重链');
  await page.fill(ch(1, '.ch-seq'), P_HEAVY);
  await page.fill(ch(1, '.ch-copies'), '2');
  await page.fill(ch(1, '.ch-sites'), '1');
  await page.click('#sample-chain-add');
  await page.waitForFunction(() => document.querySelectorAll('#sample-chains .ch-row').length === 2);
  await page.fill(ch(2, '.ch-name'), '轻链');
  await page.fill(ch(2, '.ch-seq'), P_LIGHT);
  await page.fill(ch(2, '.ch-copies'), '2');
  await page.waitForFunction(() => /4 条、80 个残基/.test(document.getElementById('sample-result').textContent));
  await page.waitForSelector('#sample-average');
  // two glycosylation sites (one on each heavy chain): the related forms hold the combinations,
  // and taking the glycans off lowers the mass by exactly two G0F residues
  assert.match(await page.textContent('#sample-result'), /糖型 G0F\/G1F/);
  const glyco = { avg: await num('#sample-average'), mono: await num('#sample-mono') };
  await page.selectOption('#sample-glycostate', 'none');
  await page.waitForFunction((m) => {
    const e = document.getElementById('sample-average');
    return e && Number(e.textContent.replace(/,/g, '')) < m - 1000;
  }, glyco.avg);
  const bare = { avg: await num('#sample-average'), mono: await num('#sample-mono') };
  // G0F = HexNAc4Hex3Fuc1: 1444.5339 monoisotopic, 1445.33 average
  assert.ok(Math.abs(glyco.mono - bare.mono - 2 * 1444.5339) < 0.01, `${glyco.mono} − ${bare.mono}`);
  assert.ok(Math.abs(glyco.avg - bare.avg - 2 * 1445.333) < 0.05, `${glyco.avg} − ${bare.avg}`);
  await page.selectOption('#sample-glycostate', 'glycosylated');
  await page.waitForFunction((m) => {
    const e = document.getElementById('sample-average');
    return e && Math.abs(Number(e.textContent.replace(/,/g, '')) - m) < 0.01;
  }, glyco.avg);
  // the glycoforms listed are the user's: unticking one drops its combinations
  await page.click('#sample-glycans > summary');
  await page.waitForSelector('#sample-gl-G1F');
  assert.match(await page.textContent('#sample-glycans > summary'), /列出的糖型（7 种）/);
  await page.click('#sample-gl-G1F');
  await page.waitForFunction(() => !/糖型 G0F\/G1F/.test(document.getElementById('sample-result').textContent));
  assert.match(await page.textContent('#sample-glycans > summary'), /列出的糖型（6 种）/);
  await page.click('#sample-gl-G1F');
  await page.waitForFunction(() => /糖型 G0F\/G1F/.test(document.getElementById('sample-result').textContent));
  // an ADC payload: DAR 1…n, each also with the first few glycoforms
  await page.click('#sample-payload > summary');
  await page.waitForSelector('#sample-payload-value');
  await page.fill('#sample-payload-value', 'C47H62N4O13S');
  await page.fill('#sample-maxdar', '4');
  await page.waitForFunction(() => /DAR 4/.test(document.getElementById('sample-result').textContent));
  assert.match(await page.textContent('#sample-result'), /DAR 2：偶联 2 个载荷（主糖型 G0F\/G0F）/);
  await shot(page, '06b_protein');
  // a payload mass that puts DAR 1 on the heaviest species: the match gives the DAR and
  // glycoform distributions
  const species = await page.evaluate(() => LCMS.store.rows().filter((r) => !r.form_row)
    .map((r) => LCMS.store.species(r.species_id)).map((s) => ({ id: s.id, mass: s.mass, kind: s.mass_type })));
  const big = species.slice().sort((a, b) => b.mass - a.mass)[0];
  const base = await num(big.kind === 'mono' ? '#sample-mono' : '#sample-average');
  assert.ok(big.mass > base + 1000, `${big.mass} vs ${base}`);
  await page.selectOption('#sample-payload-attach', 'none');
  await page.selectOption('#sample-payload-kind', 'mass');
  await page.fill('#sample-payload-value', (big.mass - base).toFixed(3));
  await page.waitForFunction(() => LCMS.store.match && LCMS.store.match.dar);
  await page.waitForSelector('#sample-dar');
  const dar = await page.evaluate(() => LCMS.store.match.dar);
  assert.ok(dar.distribution.some((x) => x.n === 1), JSON.stringify(dar.distribution));
  assert.ok(dar.average > 0 && dar.average <= 4, String(dar.average));
  assert.match(await page.textContent('#sample-result'), /载荷分布（DAR）：平均 /);
  assert.ok(await page.$('#sample-glycodist'), '糖型分布');
  assert.match(await page.textContent('#sample-glycodist'), /G0F\/G0F/);
  // the sample is kept in the review file, chains and all
  const saved = JSON.parse(await page.evaluate(() => LCMS.store.serialise()));
  assert.equal(saved.sample.kind, 'protein');
  assert.equal(saved.sample.chains.length, 2);
  assert.equal(saved.sample.chains[0].copies, 2);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('documentation: contents, search and deep links', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  await page.click('#tab-docs');
  await page.waitForSelector('#docs-article');
  const pages = await page.$$eval('#docs-pages > li > a', (a) => a.length);
  assert.ok(pages >= 1);
  // the pages as the build makes them now (docs_fixture.js is made from web/app/docs/*.md on every
  // run): every page there, and the build's rewrites applied (no links to files left out of the page)
  if (process.env.UI_REAL_DOCS !== '1') {
    const md = fs.readdirSync(path.join(APP, 'docs')).filter((f) => f.endsWith('.md')).map((f) => f.slice(0, -3));
    const ids = await page.evaluate(() => LCMS.ui.docs.pages().map((p) => p.id));
    assert.deepEqual(md.filter((id) => !ids.includes(id)), [], 'pages of web/app/docs missing from the documentation');
    assert.ok(ids.includes('heatmap') && ids.includes('tic_exclude') && ids.includes('isotope_offset_guards'), ids.join(' '));
    // a link the build does not rewrite would be left as a file name in plain text (a doc-source
    // span) or, for the English original, as a link of the page to itself
    const left = await page.evaluate(() => LCMS.ui.docs.pages().flatMap((p) => {
      const html = p.html || '', out = [];
      for (const m of html.matchAll(/<span class="doc-source" data-source="([^"]*)"/g)) {
        if (p.id === 'isotope_offset_guards' || /(^|\/)(changes|detection_plan|usage|isotope_offset_guards)\.md\b/.test(m[1])) out.push(p.id + ': ' + m[1]);
      }
      for (const m of html.matchAll(/<a\b([^>]*)>/g)) {
        const doc = /\bdata-doc="([^"]*)"/.exec(m[1]);
        if (doc && doc[1] === p.id && !/\bdata-anchor="[^"]+"/.test(m[1])) out.push(p.id + ': a link to itself');
      }
      return out;
    }));
    assert.deepEqual(left, [], 'links the build rewrites');
  }
  await page.fill('#docs-search', '电荷');
  await page.waitForSelector('.docs-search-results li');
  await shot(page, '09_docs');
  // a judgement code leads to its section ("代码 `CODE`" under a heading)
  const target = await page.evaluate(() => LCMS.ui.docs.anchorForCode('CHARGE_UNCONFIRMED'));
  assert.match(target, /^judgements#./);
  const [tPage, tAnchor] = target.split('#');
  // a deep link from the address
  await page.goto(url + '?mock=1&fast=1#doc:' + target);
  await page.waitForFunction((p) => document.querySelector('#docs-article') && document.querySelector('#docs-article').dataset.page === p, tPage);
  assert.equal(await page.evaluate(() => LCMS.ui.shell.current), 'docs');
  await page.waitForFunction((a) => { const h = document.getElementById(a); return h && h.classList.contains('flash'); }, tAnchor);
  // a link in a page's text opens the other page
  const from = await page.evaluate(() => (LCMS.ui.docs.pages().find((p) => p.id !== 'judgements' && /data-doc="judgements|judgements\.md/.test(p.html || '')) || {}).id);
  if (from) {
    await page.evaluate((id) => LCMS.ui.docs.open(id), from);
    await page.click('#docs-article a[data-doc^="judgements"]');
    await page.waitForFunction(() => document.querySelector('#docs-article').dataset.page === 'judgements');
  }
  // a judgement's 说明 link in the review panel opens the section of its code
  await processRun(page, 'demo_oligo.mzML');
  const sid = await page.evaluate(() => Object.values(LCMS.store.bundle.species).find((s) => (s.judgements || []).length).id);
  await page.evaluate((id) => { LCMS.bus.emit('species:select', { species_id: id }); LCMS.ui.shell.show('review'); }, sid);
  const link = await page.getAttribute('#review-judgements a[data-doc]', 'data-doc');
  await page.click('#review-judgements a[data-doc]');
  assert.equal(await page.evaluate(() => LCMS.ui.shell.current), 'docs');
  assert.equal(await page.evaluate(() => document.querySelector('#docs-article').dataset.page), link.split('#')[0]);
  assert.ok(await page.evaluate((a) => !!document.getElementById(a), link.split('#')[1]), 'anchor of ' + link);
  assert.equal(await page.$('#docs-missing'), null);
  // every judgement code of the sample runs has its section
  const missing = await page.evaluate(() => {
    const codes = new Set();
    Object.values(LCMS.store.bundle.species).forEach((s) => (s.judgements || []).forEach((j) => codes.add(j.code)));
    (LCMS.store.bundle.run_judgements || []).forEach((j) => codes.add(j.code));
    return [...codes].filter((c) => !LCMS.ui.docs.anchorForCode(c));
  });
  assert.deepEqual(missing, []);
  // a settings row's 说明 link
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  const sdoc = await page.getAttribute('#settings-root .set-row a[data-doc]', 'data-doc');
  await page.click('#settings-root .set-row a[data-doc]');
  assert.equal(await page.evaluate(() => document.querySelector('#docs-article').dataset.page), sdoc.split('#')[0]);
  assert.equal(await page.$('#docs-missing'), null);
  // an unknown page says so
  await page.evaluate(() => LCMS.ui.docs.open('nosuchpage#x'));
  await page.waitForFunction(() => /没有找到说明/.test(document.getElementById('docs-content').textContent));
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('reports and exports: preview and every download', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_oligo.mzML');
  const ids = await page.evaluate(() => LCMS.ui.results.reviewIds());
  await page.evaluate((ids) => { LCMS.store.setDecision(ids[1], 'rejected'); LCMS.store.setDecision(ids[0], 'confirmed'); }, ids);
  await page.click('#tab-export');
  await page.waitForSelector('#final-table tbody tr');
  assert.match(await page.textContent('#final-summary'), /确认 1/);
  assert.match(await page.textContent('#final-summary'), /否决 1/);
  // the recomputed percent leaves the rejected species out and sums to 100 over the rest
  const pf = await page.evaluate(() => LCMS.ui.exporter.refresh().then((r) => r.rows.filter((x) => x.row_kind === 'species').map((x) => [x.species_id, x.percent_final])));
  const rej = pf.find((x) => x[0] === ids[1]);
  assert.equal(rej[1], null);
  const sum = pf.reduce((a, x) => a + (x[1] || 0), 0);
  assert.ok(Math.abs(sum - 100) < 1e-6, 'sum ' + sum);
  assert.match(await page.textContent('#export-unreviewed'), /未审/);
  await shot(page, '08_export');
  const kinds = ['final_csv', 'xlsx', 'docx', 'pdf', 'final_json', 'results_json', 'species_csv'];
  for (const k of kinds) {
    const f = await saveDownload(page, () => page.click('#exp-' + k));
    assert.ok(fs.statSync(f).size > 0, k);
    if (k === 'final_csv') {
      const t = fs.readFileSync(f, 'utf8');
      assert.equal(t.charCodeAt(0), 0xfeff);
      assert.match(t, /审阅结论/);
    }
  }
  await page.waitForFunction(() => /已导出/.test(document.getElementById('export-msg').textContent));
  // options are passed on
  const opts = await page.evaluate(() => LCMS.ui.exporter.options());
  assert.equal(opts.species_pages, 'default');
  await page.selectOption('#exp-species', 'confirmed');
  assert.deepEqual(await page.evaluate(() => LCMS.ui.exporter.options().species_pages), [ids[0]]);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('report templates: a new one edited, saved, chosen for the reports, saved to a file, read back, deleted; kept over a reload', async () => {
  const { page, ctx, errors } = await openPage();
  await page.evaluate(() => localStorage.removeItem('lcmsdeconv.web.report-templates'));
  await processRun(page, 'demo_oligo.mzML');
  await page.click('#tab-export');
  await page.waitForSelector('#tpl-card');
  // the built-in template: nothing to delete, the title box empty with the template's title shown
  assert.equal(await page.inputValue('#tpl-select'), '');
  assert.equal(await page.isDisabled('#tpl-del'), true);
  assert.equal(await page.inputValue('#exp-title'), '');
  assert.equal(await page.getAttribute('#exp-title', 'placeholder'), 'LC-MS 去卷积结果与审阅报告');
  assert.equal(await page.evaluate(() => 'template' in LCMS.ui.exporter.options()), false);

  // a new template: the editor takes the page's place
  await page.click('#tpl-new');
  await page.waitForSelector('#tpl-editor');
  assert.equal(await page.$('.export-grid'), null);
  assert.equal(await page.inputValue('#tpl-name'), '新模板');
  await page.fill('#tpl-name', '实验室报告');
  await page.fill('#tpl-title', '{运行} 报告');
  // a placeholder goes in at the caret of the field last clicked
  await page.click('#tpl-footer');
  await page.press('#tpl-footer', 'End');
  await page.click('.tpl-ph[data-name="报告日期"]');
  assert.equal(await page.inputValue('#tpl-footer'), '{运行} · lcmsdeconv 报告{报告日期}');
  await page.click('#tpl-info-add');
  await page.fill('#tpl-info .tpl-info-label', '批号');
  await page.fill('#tpl-info .tpl-info-value', '123456');
  await page.fill('#tpl-signatures', '编制、审核');
  await page.selectOption('#tpl-numbering', 'arabic');
  await page.click('#tpl-sections li[data-id="review"] .tpl-sec-up');
  await page.uncheck('#tpl-sections li[data-id="notes"] .tpl-sec-on');
  await page.fill('#tpl-sections li[data-id="summary"] .tpl-sec-head', '概要');
  await page.uncheck('#tpl-columns li[data-id="comment"] .tpl-col-on');
  await page.click('#tpl-columns li[data-id="verdict"] .tpl-col-up');
  // the preview follows: the title filled, the sections numbered in their new order
  await page.waitForFunction(() => /4\. 审阅结论与备注/.test(document.getElementById('tpl-preview').textContent));
  const pv = await page.textContent('#tpl-preview');
  assert.match(pv, /demo_oligo 报告/);
  assert.match(pv, /1\. 样品信息与理论值2\. 概要3\. 色谱图与峰表4\. 审阅结论与备注5\. 物种结果（最终）/);
  assert.doesNotMatch(pv, /人工标注/);
  assert.match(pv, /批号123456/);
  assert.match(pv, /编制/);
  assert.equal(await page.textContent('#tpl-warn'), '');
  // a name taken by the built-in template is refused
  await page.fill('#tpl-name', '默认模板');
  await page.click('#tpl-save');
  assert.match(await page.textContent('#tpl-err'), /内置模板的名称/);
  await page.fill('#tpl-name', '实验室报告');
  await page.click('#tpl-save');
  await page.waitForSelector('#tpl-card');
  assert.equal(await page.$('#tpl-editor'), null);
  assert.equal(await page.inputValue('#tpl-select'), '实验室报告');
  assert.equal(await page.getAttribute('#exp-title', 'placeholder'), '{运行} 报告');

  // the template goes with the report options
  const tpl = await page.evaluate(() => LCMS.ui.exporter.options().template);
  assert.equal(tpl.schema, 'lcmsdeconv.report-template/1');
  assert.equal(tpl.name, '实验室报告');
  assert.equal(tpl.numbering, 'arabic');
  assert.deepEqual(tpl.sections.map((x) => x.id + (x.include ? '' : '-')),
    ['sample', 'summary', 'chromatograms', 'review', 'species', 'judgements', 'species_pages', 'notes-', 'method']);
  assert.equal(tpl.sections[1].heading, '概要');
  assert.deepEqual(tpl.species_columns, ['id', 'name', 'mass', 'rt', 'area', 'percent_software', 'percent_final', 'charges',
    'verdict', 'judgement', 'include', 'target']);
  assert.deepEqual(tpl.info, [{ label: '批号', value: '123456' }]);
  assert.deepEqual(tpl.signatures, ['编制', '审核']);
  assert.equal(tpl.footer_text, '{运行} · lcmsdeconv 报告{报告日期}');
  // a Word report asked with it; an unknown placeholder in the title is pointed out afterwards
  await page.evaluate(() => {
    const api = LCMS.api, f = api.exportFile;
    window.__exported = [];
    api.exportFile = (kind, args) => { window.__exported.push([kind, args.options]); return f.call(api, kind, args); };
  });
  await page.fill('#exp-title', '{运形} 报告');
  await saveDownload(page, () => page.click('#exp-docx'));
  await page.waitForSelector('#export-tpl-unknown');
  assert.match(await page.textContent('#export-tpl-unknown'), /\{运形\}/);
  const sent = await page.evaluate(() => window.__exported);
  assert.equal(sent[0][0], 'docx');
  assert.equal(sent[0][1].template.name, '实验室报告');
  assert.equal(sent[0][1].title, '{运形} 报告');
  await page.fill('#exp-title', '');

  // saved to a file and read back: the name taken, it gets a number
  const file = await saveDownload(page, () => page.click('#tpl-export'));
  assert.equal(path.basename(file), '实验室报告.report-template.json');
  const saved = JSON.parse(fs.readFileSync(file, 'utf8'));
  assert.deepEqual(saved, tpl);
  await page.setInputFiles('#file-template', file);
  await page.waitForFunction(() => document.getElementById('tpl-select').value === '实验室报告（2）');
  assert.match(await page.textContent('#tpl-msg'), /已导入报告模板「实验室报告（2）」（已有同名模板，改名）/);
  // a file of another kind is refused and said so
  await page.setInputFiles('#file-template', { name: 'other.json', mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({ schema: 'something-else/1', name: 'x' })) });
  await page.waitForFunction(() => /不是报告模板/.test(document.getElementById('tpl-msg').textContent));
  assert.deepEqual(await page.evaluate(() => LCMS.ui.reportTemplate.names()), ['实验室报告', '实验室报告（2）']);
  // unknown keys are read without them, and listed
  await page.setInputFiles('#file-template', { name: 'mine.report-template.json', mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({ title: 'T', colour: 'red', numbering: 'roman' })) });
  await page.waitForFunction(() => document.getElementById('tpl-select').value === 'mine');
  const msg = await page.textContent('#tpl-msg');
  assert.match(msg, /'colour'/);
  assert.match(msg, /'roman'/);

  // editing an existing one: a change asks before it is dropped
  await page.click('#tpl-edit');
  await page.waitForSelector('#tpl-editor');
  assert.match(await page.textContent('#tpl-editor h2'), /编辑报告模板「mine」/);
  await page.fill('#tpl-header', 'QC');
  await page.click('#tpl-cancel');
  await page.click('#error-dialog button:not(.primary)');   // 继续编辑
  assert.ok(await page.$('#tpl-editor'));
  await page.click('#tpl-cancel');
  await page.click('#error-dialog button.primary');         // 放弃
  await page.waitForSelector('#tpl-card');
  assert.equal(await page.evaluate(() => LCMS.ui.reportTemplate.current().header_text), '');
  // deleted (asked first): the reports go back to the built-in template
  await page.click('#tpl-del');
  await page.click('#error-dialog button.primary');
  await page.waitForFunction(() => document.getElementById('tpl-select').value === '');
  assert.deepEqual(await page.evaluate(() => LCMS.ui.reportTemplate.names()), ['实验室报告', '实验室报告（2）']);
  await page.selectOption('#tpl-select', '实验室报告');
  // kept over a reload, with the one chosen
  await page.reload();
  await page.waitForFunction(() => window.LCMS && LCMS.ui && LCMS.ui.reportTemplate);
  assert.deepEqual(await page.evaluate(() => LCMS.ui.reportTemplate.names()), ['实验室报告', '实验室报告（2）']);
  assert.equal(await page.evaluate(() => LCMS.ui.reportTemplate.current().name), '实验室报告');
  assert.equal(await page.evaluate(() => LCMS.ui.exporter.options().template.numbering), 'arabic');
  await page.evaluate(() => localStorage.removeItem('lcmsdeconv.web.report-templates'));
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('review keys leave focused buttons and the plot menus alone', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page);
  await page.click('#tab-review');
  await page.waitForFunction(() => LCMS.store.selected !== null);
  const sel = () => page.evaluate(() => LCMS.store.selected);
  const active = () => page.evaluate(() => document.activeElement && document.activeElement.id);
  // Enter on 「下一个」 goes to the next species once and keeps the focus there
  const ids = await page.evaluate(() => LCMS.ui.results.reviewIds());
  const s0 = await sel();
  await page.focus('#review-next');
  await page.keyboard.press('Enter');
  await page.waitForTimeout(150);
  assert.equal(await sel(), ids[ids.indexOf(s0) + 1]);
  assert.equal(await active(), 'review-next');
  // Enter on 「确认」 records the verdict, not a note
  const s1 = await sel();
  await page.focus('#verdict-confirmed');
  await page.keyboard.press('Enter');
  await page.waitForTimeout(150);
  assert.equal(await page.evaluate((id) => (LCMS.store.decision(id) || {}).verdict, s1), 'confirmed');
  assert.equal(await active(), 'verdict-confirmed');
  // arrows on a focused button do not change the species (confirming went on to the next); letters still do
  const s2 = await sel();
  await page.focus('#include-true');
  await page.keyboard.press('ArrowDown');
  assert.equal(await sel(), s2);
  await page.keyboard.press('j');
  assert.notEqual(await sel(), s2);
  // the plots' 「保存图片 ▾」 opens its menu with Enter, and an item downloads with Enter
  const save = page.locator('#review-plots button', { hasText: '保存图片' }).first();
  if (await save.count()) {
    await save.focus();
    await page.keyboard.press('Enter');
    await page.waitForTimeout(200);
    assert.equal(await page.evaluate(() => Array.from(document.querySelectorAll('#review-plots [role=menu]'))
      .filter((m) => m.offsetParent !== null).length), 1);
    // (the menu does not take the focus itself: focus its first item, then Enter)
    await page.locator('#review-plots [role=menu] button:visible', { hasText: 'SVG' }).first().focus();
    const svg = await saveDownload(page, () => page.keyboard.press('Enter'));
    assert.match(fs.readFileSync(svg, 'utf8').slice(0, 200), /<svg|<\?xml/);
    await page.waitForFunction(() => /已保存图片/.test(document.getElementById('toasts').textContent));
    // and as PNG from the same menu
    await save.click();
    const png = await saveDownload(page, () => page.locator('#review-plots [role=menu] button:visible', { hasText: 'PNG' }).first().click());
    assert.deepEqual([...fs.readFileSync(png).subarray(0, 4)], [0x89, 0x50, 0x4e, 0x47]);
  } else log('no 保存图片 button in the review plots: menu keys not checked');
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('Chinese input (IME): the note and the settings search keep their box while composing', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page);
  await page.click('#tab-review');
  await page.waitForFunction(() => LCMS.store.selected !== null);
  const cdp = await ctx.newCDPSession(page);
  await page.focus('#review-comment');
  await page.evaluate(() => { window.__box = document.getElementById('review-comment'); });
  await cdp.send('Input.imeSetComposition', { text: 'shen', selectionStart: 4, selectionEnd: 4 });
  await page.waitForTimeout(700);   // past the note's save delay
  assert.deepEqual(await page.evaluate(() => ({ same: window.__box === document.getElementById('review-comment'),
    stored: (LCMS.store.decision(LCMS.store.selected) || {}).comment || '' })), { same: true, stored: '' });
  await cdp.send('Input.insertText', { text: '肩峰' });
  await page.waitForTimeout(700);
  await cdp.send('Input.imeSetComposition', { text: 'qing', selectionStart: 4, selectionEnd: 4 });
  await page.waitForTimeout(700);
  await cdp.send('Input.insertText', { text: '清楚' });
  await page.waitForTimeout(700);
  assert.deepEqual(await page.evaluate(() => ({ same: window.__box === document.getElementById('review-comment'),
    value: document.getElementById('review-comment').value,
    stored: (LCMS.store.decision(LCMS.store.selected) || {}).comment })), { same: true, value: '肩峰清楚', stored: '肩峰清楚' });
  await page.click('#tab-process');
  await page.focus('#set-search');
  await page.evaluate(() => { window.__box = document.getElementById('set-search'); });
  await cdp.send('Input.imeSetComposition', { text: 'dian', selectionStart: 4, selectionEnd: 4 });
  await page.waitForTimeout(500);
  await cdp.send('Input.insertText', { text: '电荷' });
  await page.waitForTimeout(500);
  assert.deepEqual(await page.evaluate(() => ({ same: window.__box === document.getElementById('set-search'),
    value: document.getElementById('set-search').value,
    focused: document.activeElement === document.getElementById('set-search') })), { same: true, value: '电荷', focused: true });
  assert.ok(await page.$$eval('#settings-root .set-row', (r) => r.length) > 0);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('sample sequences go to the engine as typed, with PS count and extra formula', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  const spec = () => page.evaluate(() => LCMS.store.sample);
  await page.selectOption('#sample-kind', 'peptide_sequence');
  for (const seq of ['H-Asp-Arg-Val-OH', 'Ac-DRVYIHPF-NH2', '1 DRVYIHPF 8']) {
    await page.fill('#sample-sequence', seq);
    await page.waitForFunction((v) => LCMS.store.sample && LCMS.store.sample.sequence === v, seq);
  }
  await page.fill('#sample-extra', 'C2H4O');
  await page.waitForFunction(() => LCMS.store.sample && LCMS.store.sample.extra_formula === 'C2H4O');
  await page.waitForFunction(() => /Da/.test(document.getElementById('sample-result').textContent));
  // a conjugate or linker group: the library's options, the count, and what the engine is told
  await page.click('#sample-cj-add');
  await page.waitForFunction(() => document.querySelectorAll('#sample-conjugates select option').length > 2);
  await page.selectOption('#sample-conjugates select', 'aeea');
  await page.fill('#sample-conjugates input[type="number"]', '2');
  await page.waitForFunction(() => LCMS.store.sample && LCMS.store.sample.conjugates
    && LCMS.store.sample.conjugates.length === 1 && LCMS.store.sample.conjugates[0].count === 2);
  assert.deepEqual(await page.evaluate(() => LCMS.store.sample.conjugates), [{ id: 'aeea', count: 2 }]);
  await page.waitForFunction(() => /缀合/.test(document.getElementById('sample-result').textContent));
  await page.click('#sample-conjugates button');
  await page.waitForFunction(() => LCMS.store.sample && !LCMS.store.sample.conjugates);
  await page.selectOption('#sample-kind', 'oligo_sequence');
  await page.fill('#sample-sequence', 'acgt-acgt');
  await page.fill('#sample-ps', '3');
  await page.waitForFunction(() => LCMS.store.sample && LCMS.store.sample.ps_count === 3);
  const s = await spec();
  assert.equal(s.sequence, 'acgt-acgt');
  assert.equal(s.kind, 'oligo_sequence');
  await page.waitForFunction(() => /PS 3/.test(document.getElementById('sample-seqinfo').textContent));
  assert.deepEqual(errors, []);
  await ctx.close();
});

// Rows of a paper's table as pasted (four rows of Table S1 of an IP-HILIC study of model PS oligonucleotides):
// a title, the header, the rows and the footnote that says '*' marks PO linkages.
const TABLE_S1 = `Table S1. Model oligonucleotides.
Name Sequence (5'→3') Avg. MW (Da)
FLP GalNAc dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC 6793.98
PO GalNAc dG dMeC dA dT dT dMeC dT dA *dA dT dA dG dMeC dA dG dMeC 6777.92
NC dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC 5162.25
8-mer oC fA oA *oG *oU *fC *fG *dT 2,601.80
* PO linkage; all other linkages are phosphorothioate (PS).`;
const NC_SEQ = 'dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC';
const textOf = (page, sel) => page.evaluate((s) => { const e = document.querySelector(s); return e ? e.textContent : ''; }, sel);

uiTest('nucleic-acid notation: what * marks, residue codes as read, an undefined code', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  const spec = () => page.evaluate(() => LCMS.store.sample);
  await page.selectOption('#sample-kind', 'oligo_sequence');
  assert.equal(await page.inputValue('#sample-linkage'), 'star_ps');
  assert.ok(await page.$('#sample-ps'));
  // a row of the table as written there: '*' marks PO, every other linkage is PS
  await page.selectOption('#sample-linkage', 'star_po');
  assert.equal(await page.$('#sample-ps'), null, 'no PS count under * = PO');
  assert.ok(await page.$('#sample-ps-note'));
  await page.fill('#sample-sequence', NC_SEQ);
  await page.waitForFunction(() => /16 nt · PS 15 个 · PO 0 个/.test(document.getElementById('sample-seqinfo').textContent));
  await page.waitForFunction(() => document.getElementById('sample-average') && document.getElementById('sample-average').textContent === '5,162.28');
  const s = await spec();
  assert.equal(s.linkage_convention, 'star_po');
  assert.equal(s.sequence, NC_SEQ);
  assert.ok(!('ps_count' in s));
  // the reading: a chip per residue, the linkages, and the codes with what they stand for
  assert.equal(await page.$$eval('#sample-seqchips .sq-chip', (x) => x.length), 16);
  assert.equal(await page.$$eval('#sample-seqchips .sq-link.ps', (x) => x.length), 15);
  const legend = await page.$$eval('#sample-residues tbody tr', (rows) => rows.map((r) => Array.from(r.cells).map((c) => c.textContent)));
  const mec = legend.find((r) => /^dMeC/.test(r[0]));
  assert.ok(mec && /5-甲基/.test(mec[1]) && mec[3] === '4', JSON.stringify(legend));
  await shot(page, '06b_sample_tokens');
  // the 8-mer: 2'-OMe, 2'-F and DNA residues; under * = PO two PS, five PO
  await page.fill('#sample-sequence', 'oC fA oA *oG *oU *fC *fG *dT');
  await page.waitForFunction(() => /8 nt · PS 2 个 · PO 5 个/.test(document.getElementById('sample-seqinfo').textContent));
  await page.waitForFunction(() => (document.getElementById('sample-formula-out') || {}).textContent === 'C81H102F3N30O48P7S2');
  // the same text under * = PS
  await page.selectOption('#sample-linkage', 'star_ps');
  await page.waitForFunction(() => /8 nt · PS 5 个 · PO 2 个/.test(document.getElementById('sample-seqinfo').textContent));
  assert.ok(!('linkage_convention' in await spec()));
  // a code that is neither a residue nor a defined end group: said under the sequence, marked in the reading
  await page.fill('#sample-sequence', 'dG dX dA');
  await page.waitForFunction(() => /无法计算理论值/.test(document.getElementById('sample-result').textContent));
  await page.waitForFunction(() => /dX/.test((document.querySelector('[data-msg="sequence"] .m-error') || {}).textContent || ''));
  assert.match(await textOf(page, '.sq-unknown'), /dX/);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('nucleic-acid end groups by SMILES, by formula, and a name in the sequence', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  const spec = () => page.evaluate(() => LCMS.store.sample);
  await page.selectOption('#sample-kind', 'oligo_sequence');
  await page.fill('#sample-sequence', 'ACGT');
  await page.waitForFunction(() => (document.getElementById('sample-formula-out') || {}).textContent === 'C39H50N15O22P3');
  // 5′: a new definition by SMILES ('*' is the oligo's terminal oxygen)
  assert.equal(await page.$('#sample-5p option[value="__new__"]'), null, 'a new definition has its own button');
  await page.click('#sample-5p-new');
  await page.waitForSelector('.eg-bound .eg-row[data-name="Mod5"]');
  assert.match(await textOf(page, '.eg-row[data-name="Mod5"] .eg-hint'), /\* = 寡核苷酸末端的氧/);
  await page.fill('.eg-row[data-name="Mod5"] .eg-value', '*P(=O)(O)OCCCCCCN');
  // 3′: by the formula of R
  await page.click('#sample-3p-new');
  await page.waitForSelector('.eg-row[data-name="Mod3"]');
  await page.selectOption('.eg-row[data-name="Mod3"] .eg-type', 'r_formula');
  await page.fill('.eg-row[data-name="Mod3"] .eg-value', 'C3H7O');
  await page.waitForFunction(() => (document.getElementById('sample-formula-out') || {}).textContent === 'C48H70N16O26P4');
  let s = await spec();
  assert.equal(s.five_prime, 'Mod5');
  assert.equal(s.three_prime, 'Mod3');
  assert.deepEqual(s.end_groups, { Mod5: { smiles: '*P(=O)(O)OCCCCCCN' }, Mod3: { r_formula: 'C3H7O' } });
  assert.match(await textOf(page, '.eg-row[data-name="Mod5"] [data-msg]'), /净增 C6H14NO3P/);
  assert.match(await textOf(page, '#sample-seqchips'), /Mod5.*Mod3/);
  // a SMILES the engine cannot read: said under that definition
  await page.fill('.eg-row[data-name="Mod5"] .eg-value', '*P(=O)(O)OCCC(');
  await page.waitForFunction(() => document.querySelector('.eg-row[data-name="Mod5"] [data-msg] .m-error'));
  await page.fill('.eg-row[data-name="Mod5"] .eg-value', '*P(=O)(O)OCCCCCCN');
  await page.waitForFunction(() => (document.getElementById('sample-formula-out') || {}).textContent === 'C48H70N16O26P4');
  // removing a definition gives the end back its hydroxyl
  await page.click('.eg-row[data-name="Mod5"] .eg-del');
  await page.waitForFunction(() => LCMS.store.sample && LCMS.store.sample.five_prime === 'OH');
  assert.equal(await page.inputValue('#sample-5p'), 'OH');
  await page.click('.eg-row[data-name="Mod3"] .eg-del');
  // a name at the 5′ end of the sequence, defined from the message under it: by SMILES, then by formula
  await page.selectOption('#sample-linkage', 'star_po');
  await page.fill('#sample-sequence', 'GalNAc ' + NC_SEQ);
  await page.waitForSelector('.eg-define[data-name="GalNAc"]');
  await page.click('.eg-define[data-name="GalNAc"]');
  await page.waitForSelector('#sample-endgroups .eg-row[data-name="GalNAc"]');
  assert.equal(await page.evaluate(() => document.activeElement.classList.contains('eg-value')), true);
  await page.fill('.eg-row[data-name="GalNAc"] .eg-value', '*P(=O)(O)OCCCCCCOC1OC(CO)C(O)C(O)C1NC(C)=O');
  await page.waitForFunction(() => /净增 C14H26NO9P/.test(document.querySelector('.eg-row[data-name="GalNAc"] [data-msg]').textContent));
  await page.waitForFunction(() => (document.getElementById('sample-formula-out') || {}).textContent === 'C174H231N61O87P16S15');
  await page.selectOption('.eg-row[data-name="GalNAc"] .eg-type', 'net_formula');
  await page.fill('.eg-row[data-name="GalNAc"] .eg-value', 'C14H26NO9P');
  await page.waitForFunction(() => LCMS.store.sample.end_groups && LCMS.store.sample.end_groups.GalNAc.net_formula === 'C14H26NO9P');
  await page.waitForFunction(() => (document.getElementById('sample-formula-out') || {}).textContent === 'C174H231N61O87P16S15');
  s = await spec();
  assert.deepEqual(s.end_groups, { GalNAc: { net_formula: 'C14H26NO9P' } });
  assert.equal(s.five_prime, 'OH');
  assert.match(await textOf(page, '#sample-residues'), /5′ 端 GalNAc/);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('rows pasted from a paper table: pick one, * as the footnote says, the paper mass beside the computed', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  const spec = () => page.evaluate(() => LCMS.store.sample);
  await page.selectOption('#sample-kind', 'oligo_sequence');
  assert.equal(await page.inputValue('#sample-linkage'), 'star_ps');
  await page.click('#sample-paste > summary');
  await page.fill('#sample-paste-text', TABLE_S1);
  await page.click('#sample-paste-parse');
  await page.waitForSelector('#sample-paste-rows tbody tr');
  const names = await page.$$eval('#sample-paste-rows tbody tr', (rows) => rows.map((r) => r.cells[2].textContent));
  assert.deepEqual(names, ['FLP', 'PO', 'NC', '8-mer']);
  assert.match(await textOf(page, '#sample-paste-conv'), /表注.*磷酸二酯（PO）/);
  assert.match(await textOf(page, '#sample-paste-out'), /表头/);
  // NC: name, sequence and the table's mass go into the form; * is switched to PO
  await page.click('.paste-use[data-i="2"]');
  await page.waitForFunction(() => document.getElementById('sample-refcmp'));
  assert.equal(await page.inputValue('#sample-name'), 'NC');
  assert.equal(await page.inputValue('#sample-sequence'), NC_SEQ);
  assert.equal(await page.inputValue('#sample-linkage'), 'star_po');
  assert.equal(await page.inputValue('#sample-refmass'), '5162.25');
  assert.equal(await page.inputValue('#sample-refkind'), 'average');
  assert.match(await textOf(page, '#sample-refcmp'), /5,162\.25.*\+0\.03 Da.*相符/);
  assert.match(await textOf(page, '#sample-paste-msg'), /已按表格改为/);
  let s = await spec();
  assert.equal(s.reference_mass, 5162.25);
  assert.equal(s.linkage_convention, 'star_po');
  // FLP: its GalNAc gets a definition row with the mass the table implies for it; NC is the same
  // sequence without GalNAc, so the two rows' difference gives it (1631.73, as the docs derive it)
  await page.click('.paste-use[data-i="0"]');
  await page.waitForSelector('.eg-row[data-name="GalNAc"] .eg-implied');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'sample-sequence', 'the focus goes to the sequence');
  assert.match(await textOf(page, '.eg-row[data-name="GalNAc"]'), /第 3 行与第 5 行的质量差/);
  await page.waitForFunction(() => document.querySelector('.eg-row[data-name="GalNAc"] [data-msg] .m-error'));
  await page.click('.eg-row[data-name="GalNAc"] .eg-implied');
  await page.waitForFunction(() => /相符/.test((document.getElementById('sample-refcmp') || {}).textContent || ''));
  assert.doesNotMatch(await textOf(page, '#sample-refcmp'), /不是独立/);
  s = await spec();
  assert.equal(s.name, 'FLP');
  assert.equal(s.end_groups.GalNAc.mass, 1631.73);
  assert.equal(s.end_groups.GalNAc.mass_kind, 'average');
  assert.equal(await page.textContent('#sample-mono'), '—', 'an end group given by its mass alone: no monoisotopic mass');
  await shot(page, '06c_sample_paste');
  // a table that does not say what * marks: the choice in the form is kept, and the page says so
  await page.selectOption('#sample-linkage', 'star_ps');
  await page.fill('#sample-paste-text', 'X1 dA*dC dG dT\nX2 dT dT');
  await page.click('#sample-paste-parse');
  await page.waitForFunction(() => /没有说明/.test((document.getElementById('sample-paste-conv') || {}).textContent || ''));
  await page.click('.paste-use[data-i="0"]');
  await page.waitForFunction(() => LCMS.store.sample && LCMS.store.sample.name === 'X1');
  assert.equal(await page.inputValue('#sample-linkage'), 'star_ps');
  assert.match(await textOf(page, '#sample-paste-msg'), /保留当前选择/);
  assert.equal(await page.inputValue('#sample-refmass'), '');
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('sample with notation and end groups: kept in the review and its draft; an earlier sample loads unchanged', async () => {
  const ctx = await browser.newContext({ viewport: VIEW, acceptDownloads: true });
  let { page, errors } = await openPage('?mock=1&fast=1', ctx);
  await processRun(page, 'demo_oligo.mzML');
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.selectOption('#sample-kind', 'oligo_sequence');
  await page.selectOption('#sample-linkage', 'star_po');
  await page.fill('#sample-sequence', 'GalNAc dG dMeC dA *dT');
  await page.click('.eg-define[data-name="GalNAc"]');
  await page.selectOption('.eg-row[data-name="GalNAc"] .eg-type', 'mass');
  await page.fill('.eg-row[data-name="GalNAc"] .eg-value', '1631.70');
  await page.click('#sample-3p-new');
  await page.selectOption('.eg-row[data-name="Mod3"] .eg-type', 'r_formula');
  await page.fill('.eg-row[data-name="Mod3"] .eg-value', 'C3H7O');
  await page.fill('#sample-refmass', '3200');
  await page.selectOption('#sample-refkind', 'average');
  await page.waitForFunction(() => LCMS.store.sample && LCMS.store.sample.reference_mass === 3200 &&
    LCMS.store.sample.end_groups && LCMS.store.sample.end_groups.Mod3 && LCMS.store.sample.end_groups.Mod3.r_formula === 'C3H7O');
  const want = {
    kind: 'oligo_sequence', sequence: 'GalNAc dG dMeC dA *dT', five_prime: 'OH', three_prime: 'Mod3',
    linkage_convention: 'star_po',
    end_groups: { GalNAc: { mass: 1631.7, mass_kind: 'average' }, Mod3: { r_formula: 'C3H7O' } },
    reference_mass: 3200, reference_mass_kind: 'average',
  };
  assert.deepEqual(await page.evaluate(() => LCMS.store.sample), want);
  assert.deepEqual(JSON.parse(await page.evaluate(() => LCMS.store.serialise())).sample, want);
  // the review file holds it
  await page.evaluate(() => LCMS.ui.shell.show('export'));
  const file = await saveDownload(page, () => page.click('#btn-save-review'));
  const saved = JSON.parse(fs.readFileSync(file, 'utf8'));
  assert.deepEqual(saved.sample, want);
  // the draft brings the form back after a reload
  await page.evaluate(() => LCMS.store.flushAutosave());
  assert.deepEqual(errors, []);
  await page.close();
  ({ page, errors } = await openPage('?mock=1&fast=1', ctx));
  await processRun(page, 'demo_oligo.mzML');
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.waitForFunction(() => document.getElementById('sample-linkage') && document.getElementById('sample-linkage').value === 'star_po');
  assert.equal(await page.inputValue('#sample-sequence'), 'GalNAc dG dMeC dA *dT');
  assert.equal(await page.inputValue('.eg-row[data-name="GalNAc"] .eg-type'), 'mass');
  assert.equal(await page.inputValue('.eg-row[data-name="GalNAc"] .eg-value'), '1631.7');
  assert.equal(await page.inputValue('#sample-3p'), 'Mod3');
  assert.equal(await page.inputValue('.eg-bound .eg-row[data-name="Mod3"] .eg-value'), 'C3H7O');
  assert.equal(await page.inputValue('#sample-refmass'), '3200');
  await page.waitForSelector('#sample-refcmp');
  assert.deepEqual(await page.evaluate(() => LCMS.ui.sample.spec()), want);
  assert.deepEqual(await page.evaluate(() => LCMS.store.sample), want);
  // a sample saved before these fields existed loads as it was, and stays so
  for (const old of [
    { kind: 'oligo_sequence', name: '旧样品', sequence: 'A*C*G*T*ACGT', backbone: 'dna', five_prime: 'OH', three_prime: 'phosphate' },
    { kind: 'oligo_sequence', sequence: 'acgt-acgt', backbone: 'dna', five_prime: 'OH', three_prime: 'OH', ps_count: 3 },
    { kind: 'oligo_composition', composition: { A: 2, C: 1 }, backbone: 'dna', five_prime: 'OH', three_prime: 'OH', ps_count: 1 },
  ]) {
    await page.evaluate((o) => {
      const obj = JSON.parse(LCMS.store.serialise());
      obj.sample = o;
      LCMS.store.loadReview(obj);
    }, old);
    await page.waitForFunction((o) => document.getElementById('sample-kind').value === o.kind &&
      document.getElementById('sample-average') && LCMS.store.targetResult && LCMS.store.targetResult.ok, old);
    await page.waitForTimeout(450);   // longer than the form's debounce: nothing rewrites the sample
    assert.deepEqual(await page.evaluate(() => LCMS.ui.sample.spec()), old);
    assert.deepEqual(await page.evaluate(() => LCMS.store.sample), old);
    assert.equal(await page.$$eval('.eg-row', (x) => x.length), 0);
    if (old.kind === 'oligo_sequence') assert.equal(await page.inputValue('#sample-linkage'), 'star_ps');
  }
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('sample form: backbone left to the notation, case and * hints, names for the controls, a composition with residue codes', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  const spec = () => page.evaluate(() => LCMS.store.sample);
  await page.selectOption('#sample-kind', 'oligo_sequence');
  // no backbone unless one is chosen: the engine reads it from the notation
  assert.equal(await page.inputValue('#sample-backbone'), '');
  assert.ok(await page.$('#sample-backbone-auto'));
  await page.fill('#sample-sequence', 'ACGtacgt');
  await page.waitForFunction(() => LCMS.store.sample && LCMS.store.sample.sequence === 'ACGtacgt');
  assert.ok(!('backbone' in await spec()));
  await page.waitForSelector('#sample-casehint');
  assert.match(await textOf(page, '#sample-casehint'), /大小写混用.*2′-OMe.*LNA/);
  await page.selectOption('#sample-backbone', 'dna');
  await page.waitForFunction(() => LCMS.store.sample.backbone === 'dna');
  // one '*' among many linkages under '* = PS': the page says how it is read and offers the switch
  await page.fill('#sample-sequence', 'dG*dMeC dA dT dT dMeC');
  await page.waitForSelector('#sample-convhint');
  assert.match(await textOf(page, '#sample-convhint'), /只有 1 个 '\*'.*其余 4 个连接按磷酸二酯/);
  await page.click('#sample-to-starpo');
  await page.waitForFunction(() => LCMS.store.sample.linkage_convention === 'star_po');
  assert.equal(await page.$('#sample-convhint'), null);
  // every control has a name
  for (const id of ['sample-linkage', 'sample-sequence', 'sample-5p', 'sample-3p', 'sample-backbone']) {
    assert.ok(await page.$eval('#' + id, (e) => e.labels.length > 0 || !!e.getAttribute('aria-label')), id);
  }
  await page.selectOption('#sample-linkage', 'star_ps');
  await page.waitForFunction(() => LCMS.store.sample.linkage_convention !== 'star_po');
  await page.waitForSelector('#sample-ps');
  assert.ok(await page.$eval('#sample-ps', (e) => !!e.getAttribute('aria-label')));
  await page.waitForSelector('#sample-seqchips');
  assert.equal(await page.$eval('#sample-seqchips', (e) => e.getAttribute('role')), 'group');
  // a composition with residue codes: the codes go in their own field and stay in the sample
  await page.selectOption('#sample-kind', 'oligo_composition');
  await page.fill('#sample-comp-A', '5');
  await page.fill('#sample-comp-other', 'dMeC 4');
  await page.waitForFunction(() => LCMS.store.sample && LCMS.store.sample.composition && LCMS.store.sample.composition.dMeC === 4);
  assert.deepEqual((await spec()).composition, { A: 5, dMeC: 4 });
  await page.waitForFunction(() => (document.getElementById('sample-formula-out') || {}).textContent === 'C90H117N37O47P8');
  const saved = { kind: 'oligo_composition', composition: { A: 5, G: 4, T: 3, dMeC: 4 }, backbone: 'dna', five_prime: 'OH', three_prime: 'OH', ps_count: 11 };
  await page.evaluate((o) => { const obj = JSON.parse(LCMS.store.serialise()); obj.sample = o; LCMS.store.loadReview(obj); }, saved);
  await page.waitForFunction(() => document.getElementById('sample-comp-other') && document.getElementById('sample-comp-other').value === 'dMeC 4');
  await page.fill('#sample-name', 'mix');
  await page.waitForFunction(() => LCMS.store.sample && LCMS.store.sample.name === 'mix');
  assert.deepEqual((await spec()).composition, saved.composition);
  // a sample saved with a PS count beside '* = PO': the stored sample drops it, as the form does
  const po = { kind: 'oligo_sequence', sequence: 'dA*dC dG dT', backbone: 'dna', five_prime: 'OH', three_prime: 'OH', ps_count: 3, linkage_convention: 'star_po' };
  await page.evaluate((o) => { const obj = JSON.parse(LCMS.store.serialise()); obj.sample = o; LCMS.store.loadReview(obj); }, po);
  await page.waitForFunction(() => LCMS.store.sample && LCMS.store.sample.linkage_convention === 'star_po' && !('ps_count' in LCMS.store.sample));
  assert.deepEqual(await spec(), Object.fromEntries(Object.entries(po).filter(([k]) => k !== 'ps_count')));
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('sample end groups: the new button, keyboard focus, numbers as typed, builtin names, messages at the 3′ field, the preview of a failure', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  const spec = () => page.evaluate(() => LCMS.store.sample);
  await page.selectOption('#sample-kind', 'oligo_sequence');
  await page.fill('#sample-sequence', 'dG*dA*dC');
  await page.waitForFunction(() => (document.getElementById('sample-formula-out') || {}).textContent);
  // the arrow keys only choose in the 5′ list: no definition appears
  await page.focus('#sample-5p');
  for (let i = 0; i < 12; i++) await page.keyboard.press('ArrowDown');
  assert.equal(await page.$$eval('.eg-row', (x) => x.length), 0);
  await page.selectOption('#sample-5p', 'OH');
  // a 5′ definition left empty: the reading still shows, the end marked
  await page.click('#sample-5p-new');
  await page.waitForSelector('.eg-bound .eg-row[data-name="Mod5"]');
  await page.waitForFunction(() => /无法计算理论值/.test(document.getElementById('sample-result').textContent));
  await page.waitForSelector('#sample-seqpreview .sq-failed .sq-badend');
  assert.match(await textOf(page, '#sample-seqpreview .sq-failed'), /Mod5.*dG.*dA.*dC/);
  // a mass typed with a unit, a minus sign or a decimal comma reads as the number
  await page.selectOption('.eg-row[data-name="Mod5"] .eg-type', 'mass');
  await page.fill('.eg-row[data-name="Mod5"] .eg-value', '1631.73 Da');
  await page.waitForFunction(() => LCMS.store.sample.end_groups && LCMS.store.sample.end_groups.Mod5.mass === 1631.73);
  await page.fill('.eg-row[data-name="Mod5"] .eg-value', '1631,7');
  await page.waitForFunction(() => LCMS.store.sample.end_groups.Mod5.mass === 1631.7);
  await page.fill('#sample-refmass', '2,229.40 Da');
  await page.waitForFunction(() => LCMS.store.sample.reference_mass === 2229.4);
  await page.fill('#sample-refmass', '');
  // a builtin name is not taken as a definition's name
  await page.fill('.eg-row[data-name="Mod5"] .eg-name', 'p');
  await page.waitForSelector('.eg-row .eg-badname');
  assert.equal((await spec()).five_prime, 'Mod5');
  await page.focus('#sample-sequence');
  await page.waitForFunction(() => !document.querySelector('.eg-badname'));
  assert.equal(await page.inputValue('.eg-bound .eg-name'), 'Mod5');
  // deleting a definition keeps the focus in the list
  await page.click('#sample-eg-add');
  await page.click('#sample-eg-add');
  const keys = await page.$$eval('#sample-endgroups .eg-row', (x) => x.map((r) => r.getAttribute('data-key')));
  assert.equal(keys.length, 2);
  await page.focus('#sample-eg-' + keys[0] + '-del');
  await page.keyboard.press('Enter');
  await page.waitForFunction((k) => document.activeElement && document.activeElement.id === 'sample-eg-' + k + '-name', keys[1]);
  await page.focus('#sample-eg-' + keys[1] + '-del');
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.activeElement && document.activeElement.id === 'sample-eg-add');
  // a library end group at the wrong end: the message (which names it 'Amino-C6') under the 3′ field
  const lib = { kind: 'oligo_sequence', sequence: 'dG*dA*dC', five_prime: 'OH', three_prime: 'amino_c6' };
  await page.evaluate((o) => { const obj = JSON.parse(LCMS.store.serialise()); obj.sample = o; LCMS.store.loadReview(obj); }, lib);
  await page.waitForFunction(() => /'Amino-C6' 只能用于/.test((document.querySelector('[data-msg="3p"]') || {}).textContent || ''));
  assert.doesNotMatch(await textOf(page, '[data-msg="sequence"]'), /只能用于/);
  // given by an alias at its end: chosen as the library entry (no second option), the alias on the chip
  await page.evaluate(() => { const obj = JSON.parse(LCMS.store.serialise()); obj.sample = { kind: 'oligo_sequence', sequence: 'dG*dA*dC', five_prime: 'Amino-C6', three_prime: 'OH' }; LCMS.store.loadReview(obj); });
  await page.waitForFunction(() => /Amino-C6/.test((document.querySelector('#sample-seqchips .sq-end') || {}).textContent || ''));
  assert.equal(await page.inputValue('#sample-5p'), 'amino_c6');
  assert.equal(await page.$$eval('#sample-5p option', (o) => o.filter((x) => x.value === 'Amino-C6').length), 0);
  assert.equal((await spec()).five_prime, 'Amino-C6');
  // a long sequence shows both ends; the legend names a code that can be typed
  await page.fill('#sample-sequence', Array(250).fill('dA').join(' ') + ' oC');
  await page.waitForFunction(() => document.querySelectorAll('#sample-seqchips .sq-chip:not(.sq-end)').length === 120);
  assert.match(await textOf(page, '#sample-seqchips .sq-more'), /中间 131 个/);
  assert.match(await page.$$eval('#sample-seqchips .sq-chip:not(.sq-end)', (x) => x[x.length - 1].textContent), /oC/);
  const legend = await page.$$eval('#sample-residues tbody tr', (rows) => rows.map((r) => r.cells[0].textContent));
  assert.ok(legend.includes('oC'), JSON.stringify(legend));
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('pasted rows: mass kind and * chosen in the box, messages by case, a mass derived from the same row marked', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  await page.selectOption('#sample-kind', 'oligo_sequence');
  await page.click('#sample-paste > summary');
  await page.fill('#sample-paste-text', 'FLP GalNAc dG*dA*dC 1300.00\nX2 GalNAc dG dA dC 1300.00');
  await page.click('#sample-paste-parse');
  await page.waitForSelector('#sample-paste-rows tbody tr');
  assert.match(await textOf(page, '#sample-paste-kindnote'), /平均质量比较（表头没有说明，默认）/);
  assert.equal(await page.$eval('#sample-paste-use-0', (b) => b.getAttribute('aria-label')), '使用第 1 行 FLP');
  await page.selectOption('#sample-paste-kind', 'mono');
  await page.waitForFunction(() => /单同位素质量比较（所选）/.test((document.getElementById('sample-paste-kindnote') || {}).textContent || ''));
  await page.selectOption('#sample-paste-kind', 'average');
  await page.selectOption('#sample-paste-convsel', 'star_ps');
  await page.waitForFunction(() => /按所选的/.test((document.getElementById('sample-paste-conv') || {}).textContent || ''));
  // the implied mass of a row without a partner: the comparison it makes is not independent
  await page.click('#sample-paste-use-0');
  await page.waitForSelector('.eg-row[data-name="GalNAc"] .eg-implied');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'sample-sequence');
  await page.click('.eg-row[data-name="GalNAc"] .eg-implied');
  await page.waitForFunction(() => /不是独立的比较/.test((document.getElementById('sample-refcmp') || {}).textContent || ''));
  assert.doesNotMatch(await textOf(page, '#sample-refcmp'), /相符/);
  // the marker of the row used goes once the sequence is edited
  assert.match(await textOf(page, '#sample-paste-use-0'), /已填入/);
  await page.fill('#sample-sequence', 'GalNAc dG*dA*dT');
  await page.waitForFunction(() => /使用此行/.test(document.getElementById('sample-paste-use-0').textContent));
  // a row without '*' read as '* = PS': the derived mass rests on that reading, said so
  await page.click('#sample-paste-use-1');
  await page.waitForFunction(() => /已在“端基定义”中定义（只给质量）/.test((document.getElementById('sample-paste-msg') || {}).textContent || ''));
  assert.match(await textOf(page, '#sample-paste-msg'), /没有 PS 连接/);
  assert.equal(await page.$('.eg-row[data-name="GalNAc"] .eg-implied') !== null, true, 'a mass row may take the new value');
  await page.selectOption('.eg-row[data-name="GalNAc"] .eg-type', 'smiles');
  await page.fill('.eg-row[data-name="GalNAc"] .eg-value', '*P(=O)(O)OCCCCCCN');
  await page.waitForFunction(() => !document.querySelector('.eg-row[data-name="GalNAc"] .eg-implied'));
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('reading the data again drops the shown results and keeps the review; inputs wait while processing', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page);
  await page.evaluate(() => LCMS.store.setDecision(LCMS.ui.results.reviewIds()[0], 'confirmed'));
  await page.click('#tab-process');
  await page.setInputFiles('#file-uv', { name: 'uv.csv', mimeType: 'text/csv', buffer: Buffer.from('time,abs\n0.5,1\n1.0,2\n') });
  await page.waitForFunction(() => !LCMS.store.bundle && LCMS.store.stale);
  assert.equal(await page.evaluate(() => Object.keys(LCMS.store.review.decisions).length), 1);
  assert.match(await page.textContent('#run-chip'), /需重新处理/);
  await page.click('#tab-results');
  assert.match(await page.textContent('#results-empty'), /原处理结果已清除/);
  await page.click('#tab-export');
  await page.waitForFunction(() => /原处理结果已清除/.test(document.getElementById('export-preview').textContent));
  assert.equal(await page.evaluate(() => Array.from(document.querySelectorAll('#export-buttons button'))
    .filter((b) => !b.disabled).map((b) => b.textContent).join('|')), '');
  // process again: results back, the note gone; every input waits while it runs
  await page.click('#tab-process');
  await page.evaluate(() => { window.__opens = 0; const o = LCMS.api.openRun; LCMS.api.openRun = function () { window.__opens++; return o.apply(this, arguments); }; });
  await page.click('#btn-process');
  await page.waitForFunction(() => LCMS.ui.process.busy);
  assert.deepEqual(await page.evaluate(() => ['assume-polarity', 'file-run', 'btn-choose-run', 'file-uv', 'file-alias']
    .filter((id) => !document.getElementById(id).disabled)), []);
  await page.evaluate(() => { const s = document.getElementById('assume-polarity'); s.disabled = false; s.value = 'negative'; s.dispatchEvent(new Event('change')); });
  await page.waitForFunction(() => LCMS.store.bundle && LCMS.ui.shell.current === 'results', null, { timeout: 20000 });
  assert.equal(await page.evaluate(() => window.__opens), 0);
  assert.equal(await page.evaluate(() => LCMS.store.stale), null);
  assert.equal(await page.evaluate(() => document.getElementById('assume-polarity').disabled), false);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('one species count everywhere; 判别意见 in view; Ctrl+S right after typing keeps the note', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_protein.mzML');
  const listed = await page.$$eval('#species-table tbody tr[data-sid]:not(.form-row)', (r) => r.length);
  const text = await page.textContent('#results-count');
  assert.match(text, new RegExp('^' + listed + ' 个物种'));
  assert.match(await page.textContent('#st-progress'), new RegExp(listed + ' 个物种'));
  assert.match(await page.textContent('#run-chip'), new RegExp(listed + ' 个物种'));
  const r = await page.evaluate(() => document.querySelector('#species-table th[data-key="_judge"]').getBoundingClientRect().right);
  assert.ok(r <= 1366, '判别意见 header ends at ' + r);
  await page.click('#tab-review');
  await page.waitForFunction(() => LCMS.store.selected !== null);
  await page.focus('#review-comment');
  await page.keyboard.type('峰形正常');
  const file = await saveDownload(page, () => page.keyboard.press('Control+s'));
  const saved = JSON.parse(fs.readFileSync(file, 'utf8'));
  assert.ok(Object.values(saved.decisions).some((d) => d.comment === '峰形正常'), JSON.stringify(saved.decisions));
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('a review file that is not JSON gets a Chinese message; a result with no species says so', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page);
  await page.click('#tab-export');
  await page.setInputFiles('#file-review', { name: 'bad.review.json', mimeType: 'application/json', buffer: Buffer.from('{"decisions": {') });
  await page.waitForFunction(() => document.getElementById('error-dialog').open);
  assert.match(await page.textContent('#error-dialog'), /不是有效的审阅文件（JSON 格式错误/);
  await page.click('#error-dialog a[data-doc]');
  assert.equal(await page.evaluate(() => document.getElementById('error-dialog').open), false);
  assert.equal(await page.evaluate(() => LCMS.ui.shell.current), 'docs');
  await page.evaluate(() => {
    const b = JSON.parse(JSON.stringify(LCMS.store.bundle));
    b.species = {}; b.rows = []; b.rows_by_basis = { base: [], merged: [] }; b.species_order = [];
    LCMS.store.setBundle(b);
    LCMS.bus.emit('process:done', { bundle: b });
  });
  await page.click('#tab-export');
  await page.waitForFunction(() => /本次处理未报告任何物种/.test(document.getElementById('export-unreviewed').textContent));
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('the stand-in engine answers as the real one: processed view, 2D map, TIC, saveFile, E_MEM, stall, a run not opened again', async () => {
  const { page, ctx, errors, outside } = await openPage();
  await waitReady(page);
  const r = await page.evaluate(async () => {
    const L = window.LCMS, V = L.view, out = {}, ev = [];
    ['process:done', 'process:error', 'results:dropped', 'engine:stalled', 'engine:resumed', 'boot:warning', 'run:closed']
      .forEach((n) => L.bus.on(n, () => ev.push(n)));
    const file = (name) => new File([new Uint8Array(8)], name);
    const yaml = (await L.api.methods())[0].yaml;
    L.bus.on('run:opened', () => { const i = V.info(); out.at_opened = { ready: V.ready(), source: i && i.source, mz_range: !!(i && i.mz_range && i.mz_range[1] > i.mz_range[0]) }; });
    await L.api.openRun(file('demo_protein.mzML'));
    out.opened = (await V.whenLoaded()).source;
    let atDone = null;
    L.bus.on('process:done', () => { if (!atDone) atDone = V.whenLoaded().then((i) => i.source); });
    await L.api.process({ methodYaml: yaml });
    out.at_done = await atDone;
    const info = await V.whenLoaded();
    const map = await V.heatmap({ id: 4, kind: 'mz', polarity: null, t0: info.rt_range[0], t1: info.rt_range[1], y0: 400, y1: 3000,
      nx: 200, ny: 100, yscale: 'linear', agg: 'sum' });
    out.map = { id: map.id, grid: map.grid.constructor.name, signal: map.nonzero > 0 };
    const sug = await V.tic({ op: 'suggest', polarity: null, opts: { bundle: L.store.bundle } });
    out.suggest = Array.isArray(sug) && typeof sug.ms === 'number';
    out.bad = await V.tic({ op: 'trace', polarity: null, entries: [{ mz: -1 }] }).then(() => 'accepted', (e) => e.code);
    out.save = await L.saveFile('x', '说明.txt', 'text/plain');
    out.save_names = [(await L.saveFile('x', 'a:b', 'text/plain')).name, (await L.saveFile('x', '', 'image/png')).name];
    // cancelled at its second progress step
    let cancelling = null;
    const running = L.api.process({ methodYaml: yaml }, (ev) => { if (ev.i === 2 && !cancelling) cancelling = L.api.cancel(); })
      .then(() => 'processed', (e) => [e.code, e.message_zh]);
    out.cancelled = await running;
    await cancelling;
    ev.length = 0;
    await L.api.openRun(file('demo_oom.mzML'));
    out.mem = await L.api.process({ methodYaml: yaml }).then(() => null, (e) => e.code);
    await new Promise((res) => setTimeout(res, 400));
    out.mem_events = ev.splice(0);
    await L.api.openRun(file('demo_stall.mzML'));
    await L.api.process({ methodYaml: yaml });
    out.stall_events = ev.splice(0);
    await L.api.openRun(file('demo_noreopen.mzML'));
    await L.api.cancel();
    out.after_closed = await L.api.process({ methodYaml: yaml }).then(() => 'processed', (e) => e.code);
    out.closed_events = ev.splice(0);
    out.health = L.api.health().busy;
    return out;
  });
  log('stand-in engine', JSON.stringify(r));
  assert.equal(r.opened, 'opened');
  assert.deepEqual(r.at_opened, { ready: true, source: 'opened', mz_range: true }, 'ready() and info() (with mz_range) at run:opened, as with the View worker');
  assert.deepEqual(r.save_names, ['a_b.txt', 'lcmsdeconv-export.png'], 'file names made as bridge.js makes them');
  assert.deepEqual(r.cancelled, ['E_CANCELLED', '已取消']);
  assert.equal(r.at_done, 'processed', 'the processed run is in the view at process:done');
  assert.deepEqual(r.map, { id: 4, grid: 'Float32Array', signal: true });
  assert.ok(r.suggest, 'TIC suggestions: an array with .ms');
  assert.equal(r.bad, 'E_INPUT');
  assert.deepEqual(r.save, { saved: true, method: 'download', name: '说明.txt' });
  assert.equal(r.mem, 'E_MEM');
  assert.deepEqual(r.mem_events, ['results:dropped', 'process:error']);
  assert.deepEqual(r.stall_events, ['engine:stalled', 'engine:resumed', 'process:done']);
  assert.deepEqual(r.closed_events, ['boot:warning', 'run:closed', 'process:error']);
  assert.equal(r.after_closed, 'E_INPUT', 'no run in the engine after run:closed');
  assert.equal(r.health, false);
  assert.deepEqual(outside, []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

const rgbOfHex = (hex) => { const m = /^#([0-9a-f]{6})$/i.exec(String(hex).trim()); return m ? [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16)) : null; };

uiTest('二维图: made on its first visit; the m/z map and the neutral-mass map; a theme switch redraws it', async () => {
  const { page, ctx, errors, outside } = await openPage();
  await waitReady(page);
  assert.equal(await page.evaluate(() => LCMS.ui.shell.heatmap.inst), null, 'nothing made before the tab is shown');
  await recordEvents(page, ['tab:show']);
  // no run open: the tab says what to do
  await page.click('#tab-heatmap');
  assert.deepEqual(await eventsOf(page, 'tab:show'), [{ name: 'heatmap' }]);
  await page.waitForFunction(() => LCMS.ui.shell.heatmap.inst && LCMS.ui.shell.heatmap.inst.state.noRun);
  assert.equal(await page.isVisible('#pane-heatmap'), true);
  assert.match(await page.textContent('#heatmap-root'), /尚未打开数据文件/);
  // Alt+5 is the 二维图 tab, Alt+6 报告与导出
  await page.keyboard.press('Alt+6');
  assert.equal(await page.evaluate(() => LCMS.ui.shell.current), 'export');
  await page.keyboard.press('Alt+5');
  assert.equal(await page.evaluate(() => LCMS.ui.shell.current), 'heatmap');
  await processRun(page, 'demo_protein.mzML');
  await page.click('#tab-heatmap');
  await settleMap(page, 'mz');
  const mz = await mapOf(page);
  assert.ok(mz.nonzero > 100 && mz.max > 0, 'm/z map has signal: ' + JSON.stringify(mz));
  const listed = await page.evaluate(() => LCMS.ui.shell.heatmap.inst.state.species.length);
  assert.ok(listed > 3, 'species of the result on the map: ' + listed);
  assert.equal(await page.$$eval('#heatmap-root [data-role=legend] li[data-species]', (l) => l.length), listed);
  // the neutral-mass map
  await page.selectOption('#heatmap-root [data-ctl=kind]', 'neutral');
  await settleMap(page, 'neutral');
  const neu = await mapOf(page);
  assert.ok(neu.nonzero > 10 && neu.max > 0, 'neutral-mass map has signal: ' + JSON.stringify(neu));
  assert.match(await page.textContent('#heatmap-root [data-role=status]'), /中性质量图 \d+ × \d+ 格/);
  await shot(page, '12b_heatmap_neutral');
  // 深色 in the top bar: the map draws on the dark plot surface with the dark species colours, and back
  const surface = () => page.evaluate(() => LCMS.ui.shell.heatmap.inst.state.theme.surface);
  const light = rgbOfHex(await surface());
  assert.deepEqual(await mapPixel(page, 3, 3), light, 'light plot surface');
  const draws0 = await page.evaluate(() => LCMS.ui.shell.heatmap.inst.stats.draws);
  const lightColors = await page.evaluate(() => LCMS.ui.shell.heatmap.inst.colors());
  await page.selectOption('#theme-select', 'dark');
  await page.waitForFunction(() => LCMS.ui.shell.heatmap.inst.state.theme.name === 'dark');
  await page.waitForTimeout(100);
  const dark = rgbOfHex(await surface());
  assert.notDeepEqual(dark, light);
  assert.deepEqual(await mapPixel(page, 3, 3), dark, 'dark plot surface');
  assert.ok(await page.evaluate(() => LCMS.ui.shell.heatmap.inst.stats.draws) > draws0, 'drawn again');
  const darkColors = await page.evaluate(() => LCMS.ui.shell.heatmap.inst.colors());
  assert.deepEqual(darkColors, await page.evaluate(() => LCMS.ui.shell.heatmap.inst.colors('dark')), 'species colours of the dark theme');
  assert.notDeepEqual(darkColors, lightColors);
  await shot(page, '12c_heatmap_neutral_dark');
  await page.selectOption('#theme-select', 'light');
  await page.waitForFunction(() => LCMS.ui.shell.heatmap.inst.state.theme.name === 'light');
  await page.waitForTimeout(100);
  assert.deepEqual(await mapPixel(page, 3, 3), light, 'light plot surface again');
  assert.deepEqual(await page.evaluate(() => LCMS.ui.shell.heatmap.inst.colors()), lightColors);
  assert.deepEqual(outside, []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('「在二维图中查看」 zooms the 二维图 to the species; a species picked on the map is picked in 结果 and 审阅; a click on the map opens 自由浏览', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_protein.mzML');
  await recordEvents(page, ['heatmap:show', 'species:select', 'viewer:goto']);
  await page.click('#tab-review');
  await page.waitForFunction(() => LCMS.store.selected !== null && document.getElementById('review-heatmap'));
  const sid = await page.evaluate(() => LCMS.store.selected);
  assert.equal(await page.evaluate(() => LCMS.ui.shell.heatmap.inst), null, 'the 二维图 tab not visited yet');
  assert.deepEqual(await page.$$eval('#review-heatmap-kind option', (o) => o.map((x) => x.value)), ['mz', 'neutral']);
  // the neutral-mass map, from a map not made yet
  await page.selectOption('#review-heatmap-kind', 'neutral');
  await page.click('#review-heatmap');
  assert.deepEqual(await eventsOf(page, 'heatmap:show'), [{ species_id: sid, kind: 'neutral' }]);
  await page.waitForFunction(() => LCMS.ui.shell.current === 'heatmap');
  // the focus goes with the user into the map (no ring after a mouse click)
  assert.deepEqual(await page.evaluate(() => [document.activeElement.matches('#heatmap-root .hm-plot'), document.activeElement.matches(':focus-visible')]), [true, false]);
  await settleMap(page, 'neutral');
  let v = await page.evaluate(() => LCMS.ui.shell.heatmap.inst.getView());
  let sp = await page.evaluate((id) => LCMS.ui.shell.heatmap.inst.state.species.find((s) => String(s.id) === String(id)), sid);
  assert.equal(v.kind, 'neutral');
  assert.equal(String(await page.evaluate(() => LCMS.ui.shell.heatmap.inst.state.selected)), String(sid));
  assert.ok(Math.abs(v.y0 - sp.mass * 0.9) < 1e-6 * sp.mass && Math.abs(v.y1 - sp.mass * 1.1) < 1e-6 * sp.mass, 'mass range around the species: ' + JSON.stringify(v));
  assert.ok(v.t0 <= sp.rt_apex && sp.rt_apex <= v.t1, 'its apex in view');
  // another species, on the m/z map (made by now): its charge states in view
  await page.click('#tab-review');
  const sid2 = await page.evaluate(() => LCMS.ui.results.reviewIds().find((id) => String(id) !== String(LCMS.store.selected)));
  await page.click('#review-list .rl-item[data-sid="' + sid2 + '"]');
  await page.waitForFunction((id) => String(LCMS.store.selected) === String(id), sid2);
  assert.equal(await page.$eval('#review-heatmap-kind', (s) => s.value), 'neutral', 'the kind chosen stays');
  await page.selectOption('#review-heatmap-kind', 'mz');
  // by keyboard this time: Enter on the button; the focus lands on the map area, with its ring
  await page.focus('#review-heatmap');
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => LCMS.ui.shell.current === 'heatmap');
  const kbd = await page.evaluate(() => {
    const a = document.activeElement;
    return { plot: a.matches('#heatmap-root .hm-plot'), ring: a.matches(':focus-visible') && getComputedStyle(a).outlineStyle };
  });
  assert.deepEqual(kbd, { plot: true, ring: 'solid' });
  await settleMap(page, 'mz');
  v = await page.evaluate(() => LCMS.ui.shell.heatmap.inst.getView());
  sp = await page.evaluate((id) => LCMS.ui.shell.heatmap.inst.state.species.find((s) => String(s.id) === String(id)), sid2);
  const mzs = ((sp.view && sp.view.states) || []).map((s) => s.mz);
  assert.equal(v.kind, 'mz');
  assert.equal(String(await page.evaluate(() => LCMS.ui.shell.heatmap.inst.state.selected)), String(sid2));
  assert.ok(mzs.length > 0, 'charge states of the species');
  assert.ok(v.y0 <= Math.min(...mzs) && Math.max(...mzs) <= v.y1, 'its charge states in view: ' + JSON.stringify(v));
  assert.ok(v.t0 <= sp.rt_apex && sp.rt_apex <= v.t1, 'its apex in view');
  await shot(page, '12a_heatmap_species');
  // a name in the map's legend: species:select from the map; 结果 and 审阅 follow
  const sid3 = await page.evaluate((ids) => LCMS.ui.shell.heatmap.inst.state.species.map((s) => s.id).find((id) => !ids.map(String).includes(String(id))), [sid, sid2]);
  await page.click('#heatmap-root li[data-species="' + sid3 + '"] button.hm-name');
  const sel = await eventsOf(page, 'species:select');
  assert.deepEqual(sel[sel.length - 1], { species_id: sid3, id: sid3, source: 'heatmap' });
  assert.equal(String(await page.evaluate(() => LCMS.store.selected)), String(sid3));
  assert.equal(await page.evaluate(() => LCMS.ui.shell.current), 'heatmap', 'the tab stays');
  await page.click('#tab-results');
  assert.equal(await page.$eval('#species-table tbody tr.sel', (tr) => tr.dataset.sid), String(sid3));
  await page.click('#tab-review');
  assert.equal(await page.$eval('#review-list .rl-item.sel', (e) => e.dataset.sid), String(sid3));
  // a click on the map (away from the species marks) opens 自由浏览 there
  await page.click('#tab-heatmap');
  await page.click('#heatmap-root [data-ctl=reset]');
  await settleMap(page, 'mz');
  const box = await page.locator('#heatmap-root [data-role=map]').boundingBox();
  const g = await page.evaluate(() => LCMS.ui.shell.heatmap.inst.geometry());
  const full = await page.evaluate(() => LCMS.ui.shell.heatmap.inst.getView());
  await page.mouse.click(box.x + g.left + 6, box.y + g.top + 6);
  await page.waitForFunction(() => LCMS.ui.shell.current === 'viewer');
  const go = await eventsOf(page, 'viewer:goto');
  assert.equal(go.length, 1);
  assert.equal(go[0].source, 'heatmap');
  assert.ok(go[0].rt >= full.t0 && go[0].rt < full.t0 + 0.05 * (full.t1 - full.t0), 'time at the left edge: ' + JSON.stringify(go[0]));
  assert.ok(go[0].mz <= full.y1 && go[0].mz > full.y1 - 0.05 * (full.y1 - full.y0), 'm/z at the top edge');
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('toasts: picture saved, data exported, a cancelled or failed save; a lone engine warning', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_oligo.mzML');
  await page.click('#tab-heatmap');
  await settleMap(page, 'mz');
  await recordToasts(page);
  // 导出数据: the CSV of the view
  const csv = await saveDownload(page, () => page.click('#heatmap-root [data-ctl=export-csv]'));
  assert.match(path.basename(csv), /二维图.*\.csv$/);
  await page.waitForFunction(() => window.__toasts.length >= 1);
  assert.deepEqual(await toasts(page), [{ text: '已导出数据：' + path.basename(csv), kind: 'ok' }]);
  // 保存图片 ▾ → SVG
  const svg = await saveDownload(page, async () => {
    await page.click('#heatmap-root [data-ctl=save-image]');
    await page.click('#heatmap-root [data-export=svg]');
  });
  assert.match(fs.readFileSync(svg, 'utf8'), /^<\?xml[\s\S]*<svg /);
  await page.waitForFunction(() => window.__toasts.length >= 2);
  assert.deepEqual((await toasts(page))[1], { text: '已保存图片：' + path.basename(svg), kind: 'ok' });
  // the save dialog closed without saving: 已取消, nothing written; a failed save says why
  await page.evaluate(() => { window.__save = LCMS.saveFile; LCMS.saveFile = () => Promise.resolve({ saved: false, cancelled: true }); });
  await page.click('#heatmap-root [data-ctl=export-csv]');
  await page.waitForFunction(() => window.__toasts.length >= 3);
  assert.deepEqual((await toasts(page))[2], { text: '已取消，未保存文件', kind: 'info' });
  await page.evaluate(() => { LCMS.saveFile = () => Promise.reject({ code: 'E_IO', message_zh: '磁盘已满' }); });
  await page.click('#heatmap-root [data-ctl=export-csv]');
  await page.waitForFunction(() => window.__toasts.length >= 4);
  assert.deepEqual((await toasts(page))[3], { text: '导出失败：磁盘已满', kind: 'error' });
  await page.evaluate(() => { LCMS.saveFile = window.__save; });
  // boot:warning on its own is a toast (with run:closed right after it, the notice says it instead)
  await page.evaluate(() => LCMS.bus.emit('boot:warning', { message_zh: '无法核对程序文件的完整性', detail: 'test' }));
  await page.waitForFunction(() => window.__toasts.length >= 5);
  assert.deepEqual((await toasts(page))[4], { text: '无法核对程序文件的完整性', kind: 'warn' });
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('engine quiet for long: a calm notice with 继续等待 and 取消, gone when it answers again', async () => {
  const { page, ctx, errors } = await openPage('?mock=1');   // normal speed: the quiet step lasts 1.5 s
  await waitReady(page);
  await page.setInputFiles('#file-run', { name: 'demo_stall.mzML', mimeType: 'application/xml', buffer: Buffer.from('x') });
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  await recordToasts(page);
  await recordEvents(page, ['process:done']);
  // what the notice holds when it comes; a click on a button of it, as soon as it is there
  await page.evaluate(() => {
    window.__stall = [];
    window.__waits = 0;
    const kw = LCMS.api.keepWaiting;
    LCMS.api.keepWaiting = function () { window.__waits++; return kw.apply(this, arguments); };
    LCMS.bus.on('engine:stalled', () => {
      const n = document.getElementById('notice-stall');
      window.__stall.push(n && { text: n.textContent, kind: n.className, buttons: Array.from(n.querySelectorAll('button')).map((b) => b.id + ':' + b.textContent) });
      if (window.__press) { const b = document.getElementById(window.__press); setTimeout(() => b.click(), 0); }
    });
  });
  // 1) no answer from the user: the notice goes when the engine answers again
  await page.click('#btn-process');
  await page.waitForSelector('#notice-stall');
  const st = (await page.evaluate(() => window.__stall))[0];
  assert.match(st.text, /处理引擎已有约 6 分钟没有回应/);
  assert.match(st.text, /正在进行：处理/);
  assert.match(st.text, /最后的进度：.*（reading adduct evidence in region 1）/);
  assert.match(st.kind, /engine-notice notice info/);
  assert.deepEqual(st.buttons, ['notice-stall-wait:继续等待', 'notice-stall-cancel:取消']);
  await shot(page, '18_engine_stalled');
  await page.waitForFunction(() => window.__ev['process:done'].length === 1, null, { timeout: 20000 });
  assert.equal(await page.isVisible('#notice-stall'), false);
  assert.ok((await toasts(page)).some((t) => t.text === '处理引擎已恢复响应' && t.kind === 'ok'));
  // 2) 继续等待: LCMS.api.keepWaiting(), the notice goes, processing goes on
  await page.evaluate(() => { window.__press = 'notice-stall-wait'; window.__toasts.length = 0; });
  await page.click('#tab-process');
  await page.click('#btn-process');
  await page.waitForFunction(() => window.__waits === 1);
  assert.equal(await page.isVisible('#notice-stall'), false);
  await page.waitForFunction(() => window.__ev['process:done'].length === 2, null, { timeout: 20000 });
  assert.equal(await page.evaluate(() => window.__waits), 1);
  assert.ok(!(await toasts(page)).some((t) => t.text === '处理引擎已恢复响应'), 'no toast once the user chose to wait');
  // 3) 取消: the 处理 page's own cancel
  await page.evaluate(() => { window.__press = 'notice-stall-cancel'; });
  await page.click('#tab-process');
  await page.click('#btn-process');
  await page.waitForFunction(() => /已取消/.test(document.getElementById('process-bar').textContent));
  assert.equal(await page.isVisible('#notice-stall'), false);
  assert.equal(await page.evaluate(() => LCMS.ui.process.busy), false);
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('results dropped (out of memory) and a run not opened again: the result goes, the review stays, the page says what to do', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_noreopen.mzML');
  await recordToasts(page);
  const ids = await page.evaluate(() => LCMS.ui.results.reviewIds());
  await page.evaluate((i) => { LCMS.store.setDecision(i[0], 'confirmed'); LCMS.store.setDecision(i[1], 'rejected'); }, ids);
  const review = () => page.evaluate(() => Object.fromEntries(Object.entries(LCMS.store.review.decisions).map(([k, d]) => [k, d.verdict])));
  const kept = await review();
  assert.equal(Object.keys(kept).length, 2);
  // out of memory while exporting: results:dropped, as bridge.js emits it
  await page.evaluate(() => LCMS.bus.emit('results:dropped', { reason: 'E_MEM', code: 'E_MEM', op: 'export',
    message_zh: '内存不足，处理引擎已重新启动。之前的处理结果已清除，请关闭其他标签页或设置分析时间窗后重新处理。' }));
  assert.equal(await page.evaluate(() => LCMS.store.bundle), null);
  assert.deepEqual(await page.evaluate(() => [LCMS.store.dropped.code, LCMS.store.dropped.op]), ['E_MEM', 'export']);
  assert.deepEqual(await review(), kept, 'the review stays');
  assert.match(await page.textContent('#notice-dropped'), /内存不足[\s\S]*审阅结论、备注和标注已保留/);
  assert.equal(await page.$eval('#notice-dropped a[data-doc]', (a) => a.dataset.doc), 'troubleshooting#e_mem');
  await page.click('#tab-results');
  assert.match(await page.textContent('#results-empty'), /内存不足，处理引擎已重新启动：原处理结果已清除[\s\S]*审阅结论、备注和标注已保留/);
  await shot(page, '19_results_dropped');
  await page.click('#notice-dropped-process');
  assert.equal(await page.evaluate(() => LCMS.ui.shell.current), 'process');
  // processing again brings the result back with the review; the notice goes
  await page.click('#btn-process');
  await page.waitForFunction(() => LCMS.store.bundle && LCMS.ui.shell.current === 'results', null, { timeout: 20000 });
  assert.equal(await page.isVisible('#notice-dropped'), false);
  assert.deepEqual(await review(), kept);
  // a cancelled processing restarts the engine, which cannot open this run again: run:closed
  await page.click('#tab-process');
  await page.click('#btn-process');
  await page.waitForFunction(() => !document.getElementById('btn-cancel').disabled);
  // an engine text on the progress line first (its tooltip gives the English original)
  await page.waitForFunction(() => /原文：/.test((document.getElementById('process-progress-text') || {}).title || ''));
  await page.click('#btn-cancel');
  await page.waitForSelector('#notice-closed');
  await page.waitForFunction(() => /需重新读入/.test(document.getElementById('st-run').textContent));
  assert.equal(await page.evaluate(() => LCMS.store.bundle), null);
  assert.deepEqual(await page.evaluate(() => [LCMS.store.runClosed.reason, LCMS.store.runClosed.after]), ['reopen_failed', 'cancel']);
  assert.ok(await page.evaluate(() => LCMS.store.runInfo && LCMS.store.fingerprint), 'the run information stays');
  assert.deepEqual(await review(), kept, 'the review stays');
  const closed = await page.textContent('#notice-closed');
  assert.match(closed, /数据文件未能重新打开[\s\S]*「自由浏览」和「二维图」仍可查看[\s\S]*审阅结论、备注和标注已保留/);
  assert.deepEqual(await page.$$eval('#notice-closed button:not(.en-close)', (b) => b.map((x) => x.id)), ['notice-closed-reopen', 'notice-closed-process']);
  assert.match(await page.textContent('#run-chip'), /需重新读入/);
  assert.ok(!(await toasts(page)).some((t) => /未能重新打开/.test(t.text)), 'the warning before run:closed is not a toast as well');
  // the process page: 开始处理 waits for the file to be read in again, and says so
  await page.click('#tab-process');
  assert.equal(await page.isDisabled('#btn-process'), true, '开始处理 disabled while the engine holds no run');
  assert.match(await page.getAttribute('#btn-process', 'title'), /需重新读入数据文件/);
  assert.match(await page.textContent('#process-bar .ready-list'), /需重新读入数据/);
  assert.match(await page.textContent('#run-closed-note'), /未能重新打开这个数据文件[\s\S]*重新读入数据文件/);
  assert.match(await page.textContent('#process-progress'), /处理已取消/);
  assert.doesNotMatch(await page.getAttribute('#process-progress-text', 'title'), /原文/, 'no engine text behind 处理已取消');
  await page.click('#tab-results');
  assert.match(await page.textContent('#results-empty'), /数据文件未能重新打开：原处理结果已清除，请重新读入数据文件后再处理[\s\S]*去「处理」页重新读入数据/);
  await shot(page, '20_run_closed');
  // 重新读入数据文件: the same file again; the notice goes, the review is the same
  await page.click('#notice-closed-reopen');
  await page.waitForFunction(() => !document.getElementById('notice-closed') && !LCMS.store.runClosed, null, { timeout: 10000 });
  assert.doesNotMatch(await page.textContent('#st-run'), /需重新读入/);
  assert.deepEqual(await review(), kept);
  // the pages now ask for processing only, no longer for the file
  const again = await page.textContent('#results-empty');
  assert.match(again, /数据文件已重新读入：原处理结果已清除，请重新处理。[\s\S]*审阅结论、备注和标注已保留[\s\S]*去「处理」页重新处理/);
  assert.doesNotMatch(again, /未能重新打开/);
  assert.match(await page.getAttribute('#st-progress', 'title'), /数据文件已重新读入/);
  assert.match(await page.textContent('#run-chip'), /需重新处理/);
  await page.click('#tab-process');
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  assert.equal(await page.$('#run-closed-note'), null, 'the run information no longer asks for the file');
  assert.doesNotMatch(await page.textContent('#process-bar .ready-list'), /需重新读入数据/);
  await page.click('#btn-process');
  await page.waitForFunction(() => LCMS.store.bundle && LCMS.ui.shell.current === 'results', null, { timeout: 20000 });
  assert.deepEqual(await review(), kept);
  // reading the file in again clears the result: '处理完成' is no longer said
  await page.click('#tab-process');
  assert.match(await page.textContent('#process-progress'), /处理完成/);
  await page.evaluate(() => LCMS.ui.process.openFile('已重新读入数据文件'));
  await page.waitForFunction(() => !LCMS.store.bundle && !document.getElementById('btn-process').disabled);
  assert.doesNotMatch(await page.textContent('#process-progress'), /处理完成/);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('out of memory, and the restarted engine cannot open the run again: the notice keeps the memory reason and its link', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_noreopen.mzML');
  const ids = await page.evaluate(() => LCMS.ui.results.reviewIds());
  await page.evaluate((i) => LCMS.store.setDecision(i[0], 'confirmed'), ids);
  const review = () => page.evaluate(() => Object.fromEntries(Object.entries(LCMS.store.review.decisions).map(([k, d]) => [k, d.verdict])));
  const kept = await review();
  const RUN_CLOSED = '处理引擎已重新启动，但数据文件未能重新打开，请重新选择文件。';
  // the events in the order bridge.js sends them after E_MEM when the fresh engine cannot open the run
  await page.evaluate((zh) => {
    LCMS.bus.emit('results:dropped', { reason: 'E_MEM', code: 'E_MEM', op: 'export',
      message_zh: '内存不足，处理引擎已重新启动。之前的处理结果已清除，请关闭其他标签页或设置分析时间窗后重新处理。' });
    LCMS.bus.emit('boot:warning', { message_zh: zh, detail: 'FileNotFoundError' });
    LCMS.bus.emit('run:closed', { reason: 'reopen_failed', after: 'E_MEM', message_zh: zh, detail: 'FileNotFoundError' });
    LCMS.bus.emit('boot:ready', { versions: { mock: true } });
  }, RUN_CLOSED);
  assert.equal(await page.isVisible('#notice-dropped'), false, 'one notice: the closed one');
  assert.match(await page.textContent('#notice-closed .en-text'), /^内存不足，处理引擎已重新启动。[\s\S]*数据文件也未能重新打开[\s\S]*「自由浏览」和「二维图」仍可查看[\s\S]*审阅结论、备注和标注已保留/);
  assert.equal(await page.$eval('#notice-closed a[data-doc]', (a) => a.dataset.doc), 'troubleshooting#e_mem');
  assert.equal(await page.textContent('#notice-closed a[data-doc]'), '内存不足时怎么办');
  assert.deepEqual(await page.evaluate(() => [LCMS.store.runClosed.after, LCMS.store.runClosed.cause]), ['E_MEM', 'E_MEM']);
  await page.click('#tab-results');
  assert.match(await page.textContent('#results-empty'), /^内存不足，处理引擎已重新启动，但数据文件未能重新打开：原处理结果已清除，请重新读入数据文件后再处理。/);
  assert.deepEqual(await review(), kept);
  await shot(page, '21_mem_run_closed');
  // a later restart (a cancel) that cannot open the run again says nothing about memory
  await page.evaluate((zh) => LCMS.bus.emit('run:closed', { reason: 'reopen_failed', after: 'cancel', message_zh: zh }), RUN_CLOSED);
  assert.equal(await page.evaluate(() => LCMS.store.runClosed.cause), null);
  assert.match(await page.textContent('#notice-closed .en-text'), /^处理引擎已重新启动，但数据文件未能重新打开/);
  assert.equal(await page.$('#notice-closed a[data-doc]'), null);
  // the stand-in engine's own sequence: out of memory while processing, then the run is not opened
  // again (its run:closed says after: 'cancel'; the results:dropped of the same restart gives the cause)
  await page.click('#notice-closed-reopen');
  await page.waitForFunction(() => !document.getElementById('notice-closed'), null, { timeout: 10000 });
  await page.click('#tab-process');
  await page.setInputFiles('#file-run', { name: 'demo_oom_noreopen.mzML', mimeType: 'application/xml', buffer: Buffer.from('<mzML/> stand-in') });
  await page.waitForFunction(() => /oom/.test((LCMS.store.runInfo && (LCMS.store.runInfo.name || LCMS.store.runInfo.file)) || ''));
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  await page.click('#btn-process');
  await page.waitForSelector('#notice-closed', { timeout: 20000 });
  assert.deepEqual(await page.evaluate(() => [LCMS.store.runClosed.after, LCMS.store.runClosed.cause]), ['cancel', 'E_MEM']);
  assert.match(await page.textContent('#notice-closed .en-text'), /^内存不足[\s\S]*数据文件也未能重新打开/);
  assert.equal(await page.$eval('#notice-closed a[data-doc]', (a) => a.dataset.doc), 'troubleshooting#e_mem');
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('the top bar keeps the eight tabs, the run chip and 外观 in view on narrower windows', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_protein_with_a_long_file_name.mzML');
  for (const width of [1366, 1280, 1100, 1024, 900]) {
    await page.setViewportSize({ width, height: 768 });
    await page.waitForTimeout(100);
    const m = await page.evaluate(() => {
      const r = (s) => document.querySelector(s).getBoundingClientRect();
      const tabs = [...document.querySelectorAll('#tabs [role=tab]')].map((t) => t.getBoundingClientRect());
      return { sw: document.scrollingElement.scrollWidth, vw: innerWidth, chip: r('#run-chip').width,
               theme: r('#theme-select').right, tabsRight: Math.max(...tabs.map((b) => b.right)), tabs: tabs.length };
    });
    assert.equal(m.sw, m.vw, width + ' px: no sideways scroll');
    assert.ok(m.chip >= 85, width + ' px: run chip readable (' + m.chip + ' px)');
    assert.ok(m.theme <= m.vw && m.tabsRight <= m.vw, width + ' px: 外观 and the tabs in view');
    assert.equal(m.tabs, 8);
  }
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('ions left out of the TIC: the list in the settings reaches the store and the 二维图', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_oligo.mzML');
  await recordEvents(page, ['tic:exclude-changed']);
  const own = await page.evaluate(() => LCMS.ui.settings.values()['regions.tic_exclude']);
  assert.deepEqual(await page.evaluate(() => LCMS.store.ticExclude), own, 'the method\'s own list');
  await page.click('#tab-heatmap');
  await settleMap(page, 'mz');
  const hide = page.locator('#heatmap-root input[data-ctl=hide-excluded]');
  assert.equal(await hide.isVisible(), own.length > 0, '「隐藏已排除的离子」 only with a list');
  const m0 = await mapOf(page);
  const entries = own.concat([{ mz: Math.round((m0.y0 + m0.y1) / 2), tol: 2, tol_unit: 'Da' }]);
  assert.equal(await page.evaluate((e) => LCMS.ui.settings.set('regions.tic_exclude', e), entries), true);
  assert.deepEqual(await page.evaluate(() => LCMS.store.ticExclude), entries);
  const ev = await eventsOf(page, 'tic:exclude-changed');
  assert.equal(ev.length, 1);
  assert.deepEqual(ev[0].entries, entries);
  await hide.waitFor({ state: 'visible' });
  await hide.check();
  await settleMap(page, 'mz');
  assert.ok((await mapOf(page)).excluded_windows >= 1, 'the map leaves the window out');
  assert.match(await page.textContent('#heatmap-root [data-role=status]'), /已隐藏 \d+ 个排除窗口/);
  // the method's list again: the map follows
  await page.evaluate(() => LCMS.ui.settings.reset('regions.tic_exclude'));
  assert.deepEqual(await page.evaluate(() => LCMS.store.ticExclude), own);
  assert.equal((await eventsOf(page, 'tic:exclude-changed')).length, 2);
  await settleMap(page, 'mz');
  assert.equal(await hide.isVisible(), own.length > 0);
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------------------------ 自由浏览: pinned spectra

/** Chooses a (stand-in) data file without processing it; resolves when the run is open. */
async function openRun(page, name = 'demo_oligo.mzML') {
  await waitReady(page);
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.setInputFiles('#file-run', { name, mimeType: 'application/xml', buffer: Buffer.from('<mzML/> stand-in ' + name) });
  await page.waitForFunction((n) => LCMS.store.runInfo && LCMS.store.runInfo.name === n.replace(/\.mzML$/, ''), name);
  await page.waitForSelector('#run-info-card');
}
/** Shows 自由浏览 and waits for its spectrum (the apex scan) with 固定此谱. */
async function viewerSpectrum(page) {
  await page.evaluate(() => LCMS.ui.shell.show('viewer'));
  await page.waitForSelector('#viewer-root [data-plot="spectrum"] [data-tool="pin"]');
}
/** Two retention times of the shown polarity's TIC, at 30 % and 60 % of the run. */
const twoTimes = (page) => page.evaluate(async () => {
  const c = (await LCMS.view.chromatograms()).filter((x) => x.t && x.t.length)[0];
  return [c.t[Math.floor(c.t.length * 0.3)], c.t[Math.floor(c.t.length * 0.6)]];
});
const pinPanels = (page) => page.evaluate(() => document.querySelectorAll('#viewer-root .lp-plot[data-plot="spectrum-pin"]').length);
const pinChips = (page) => page.evaluate(() => document.querySelectorAll('#viewer-root [data-ctl="pins"] [data-pin]').length);
/** Waits until `n` pins are listed, drawn and read (found). */
async function pinsShown(page, n) {
  await page.waitForFunction((k) => {
    const ps = LCMS.ui.viewer.pins();
    return ps.length === k && ps.every((p) => p.found === true && p.shown) &&
      document.querySelectorAll('#viewer-root .lp-plot[data-plot="spectrum-pin"]').length === k;
  }, n);
}
/** The titles of the pinned panels, top to bottom. */
const pinTitles = (page) => page.evaluate(() =>
  Array.from(document.querySelectorAll('#viewer-root .lp-plot[data-plot="spectrum-pin"] .lp-title .lp-t')).map((t) => t.textContent));

uiTest('自由浏览: P pins the spectrum shown; P in a text field or on another tab does nothing', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_oligo.mzML');
  await viewerSpectrum(page);
  const count = () => page.evaluate(() => LCMS.ui.viewer.pins().length);
  assert.equal(await pinChips(page), 0);
  assert.equal(await page.isVisible('#viewer-root [data-ctl="pins"]'), false, 'no bar without pins');
  // a P typed in the EIC m/z field pins nothing
  await page.click('#viewer-root [data-ctl="eic-mz"]');
  assert.equal(await page.evaluate(() => document.activeElement.getAttribute('data-ctl')), 'eic-mz');
  await page.keyboard.press('p');
  assert.equal(await count(), 0);
  await page.evaluate(() => document.activeElement.blur());
  // P on the page pins the apex scan shown
  await page.keyboard.press('p');
  await pinsShown(page, 1);
  const p1 = (await page.evaluate(() => LCMS.ui.viewer.pins()))[0];
  assert.equal(p1.slot, 1);
  assert.equal(p1.kind, 'scan');
  assert.equal(await pinChips(page), 1);
  assert.match((await pinTitles(page))[0], /^谱 1 · 扫描 #\d+ · RT \d+\.\d{3} min$/);
  assert.match(await page.textContent('#viewer-root [data-ctl="pins"] .vw-pt'), /对比谱图（1\/8）/);
  // the same spectrum again: not pinned twice, the bar says which it is
  await page.keyboard.press('p');
  assert.equal(await count(), 1);
  assert.match(await page.textContent('#viewer-root [data-ctl="pins"] [role="status"]'), /该谱图已固定（谱 1）/);
  // another spectrum shown, but P pressed on another tab: nothing
  const rts = await twoTimes(page);
  await page.evaluate((t) => LCMS.ui.viewer.showScan(t), rts[1]);
  await page.evaluate(() => LCMS.ui.shell.show('results'));
  await page.keyboard.press('p');
  assert.equal(await count(), 1);
  // back on 自由浏览 it pins (the button does the same)
  await page.evaluate(() => LCMS.ui.shell.show('viewer'));
  await page.keyboard.press('P');
  await pinsShown(page, 2);
  assert.deepEqual((await page.evaluate(() => LCMS.ui.viewer.pins())).map((p) => p.slot), [1, 2]);
  // the chromatograms mark both, in their colours
  const marks = await page.evaluate(() => (LCMS.ui.viewer.plots().chrom.spec.sticks || []).filter((s) => s.label === '1' || s.label === '2').length);
  assert.equal(marks, 2);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('自由浏览: pinned spectra stay with the review (draft, file), for their data file only', async () => {
  const ctx = await browser.newContext({ viewport: VIEW, acceptDownloads: true, locale: 'zh-CN' });
  let { page, errors } = await openPage('?mock=1&fast=1', ctx);
  await processRun(page, 'demo_oligo.mzML');
  const ids = await page.evaluate(() => LCMS.ui.results.reviewIds());
  await page.evaluate((id) => LCMS.store.setDecision(id, 'confirmed'), ids[0]);
  await viewerSpectrum(page);
  const rts = await twoTimes(page);
  assert.equal((await page.evaluate(() => LCMS.ui.viewer.pin())).ok, true);
  await page.evaluate((t) => LCMS.ui.viewer.showRange(t[0], t[1]), rts);
  assert.equal((await page.evaluate(() => LCMS.ui.viewer.pin())).ok, true);
  await pinsShown(page, 2);
  // 扣背景 on the range: its background's time range stays with the pin, never its data
  const rangeId = await page.evaluate(() => LCMS.ui.viewer.pins().find((p) => p.kind === 'range').id);
  const bgT = await page.evaluate(async () => {
    const c = (await LCMS.view.chromatograms()).filter((x) => x.t && x.t.length)[0];
    return [c.t[2], c.t[Math.floor(c.t.length * 0.1)]];
  });
  assert.equal((await page.evaluate((a) => LCMS.ui.viewer.setBackground(a[0], { rt0: a[1][1], rt1: a[1][0] }), [rangeId, bgT])).ok, true);
  await page.waitForFunction((id) => LCMS.ui.viewer.pins().some((p) => p.id === id && p.bgApplied), rangeId);
  const made = await page.evaluate(() => LCMS.store.pins());
  assert.deepEqual(made.map((p) => p.kind).sort(), ['range', 'scan']);
  assert.deepEqual(made.find((p) => p.kind === 'range').bg, { rt0: bgT[0], rt1: bgT[1] }, 'stored with rt0 <= rt1');
  assert.equal(made.find((p) => p.kind === 'scan').bg, undefined);
  // the browser's draft holds them
  await page.evaluate(() => LCMS.store.flushAutosave());
  const draft = await page.evaluate(() => JSON.parse(localStorage.getItem('lcmsdeconv.web.review.' + LCMS.store.fingerprint)));
  assert.equal(draft.viewer_pins.length, 2);
  // the review file too: times and polarity, no data
  await page.evaluate(() => LCMS.ui.shell.show('export'));
  const file = await saveDownload(page, () => page.click('#btn-save-review'));
  const saved = JSON.parse(fs.readFileSync(file, 'utf8'));
  assert.equal(saved.viewer_pins.length, 2);
  for (const p of saved.viewer_pins) {
    assert.ok(!('mz' in p) && !('y' in p) && !('rawY' in p), 'no spectrum data in the file');
    assert.ok(p.polarity === 1 || p.polarity === -1);
  }
  assert.deepEqual(saved.viewer_pins.find((p) => p.kind === 'range').bg, { rt0: bgT[0], rt1: bgT[1] });
  // a new page, the same data file opened (not processed): the pins come back, drawn and listed
  await page.close();
  ({ page, errors } = await openPage('?mock=1&fast=1', ctx));
  await openRun(page, 'demo_oligo.mzML');
  // the restore notice counts them
  await page.waitForFunction(() => Array.from(document.querySelectorAll('.toast'))
    .some((t) => /已恢复本机保存的审阅草稿：.*、2 张对比谱图/.test(t.textContent)));
  await page.evaluate(() => LCMS.ui.shell.show('viewer'));
  await pinsShown(page, 2);
  assert.equal(await pinChips(page), 2);
  assert.deepEqual((await page.evaluate(() => LCMS.store.pins())).map((p) => p.id).sort(), made.map((p) => p.id).sort());
  await page.waitForFunction((id) => LCMS.ui.viewer.pins().some((p) => p.id === id && p.bgApplied), rangeId);
  assert.match(await page.textContent(`#viewer-root .vw-pinbox[data-pin="${rangeId}"] .lp-sub`), /已扣除背景 RT/);
  // another data file: none of them
  await openRun(page, 'other_oligo.mzML');
  await page.evaluate(() => LCMS.ui.shell.show('viewer'));
  await page.waitForSelector('#viewer-root [data-plot="spectrum"] [data-tool="pin"]');
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.pins().length), 0);
  assert.equal(await pinPanels(page), 0);
  assert.equal(await page.isVisible('#viewer-root [data-ctl="pins"]'), false);
  // the file loaded while the other data file is open: its decision, not its pins, with the warning
  await page.evaluate(() => LCMS.ui.shell.show('export'));
  await page.setInputFiles('#file-review', file);
  await page.waitForFunction(() => /已载入/.test(document.getElementById('review-file-msg').textContent));
  assert.equal(await page.evaluate(() => Object.keys(LCMS.store.review.decisions).length), 1);
  assert.equal(await page.evaluate(() => LCMS.store.pins().length), 0);
  assert.match(await page.textContent('#review-file-msg'), /2 张对比谱图未载入/);
  assert.equal(await pinPanels(page), 0);
  // back to the first data file (its draft), then 新建空白审阅: the pins go
  await openRun(page, 'demo_oligo.mzML');
  await page.evaluate(() => LCMS.ui.shell.show('viewer'));
  await pinsShown(page, 2);
  await page.evaluate(() => LCMS.ui.shell.show('export'));
  await page.click('text=新建空白审阅');
  await page.waitForSelector('#error-dialog[open]');
  assert.match(await page.textContent('#error-dialog'), /全部结论、标注和对比谱图/);
  await page.click('#error-dialog button.primary');
  await page.waitForFunction(() => LCMS.store.pins().length === 0 && LCMS.ui.viewer.pins().length === 0);
  assert.equal(await pinPanels(page), 0);
  // loading the file brings them back; the message counts them
  await page.setInputFiles('#file-review', file);
  await page.waitForFunction(() => LCMS.store.pins().length === 2);
  assert.match(await page.textContent('#review-file-msg'), /、2 张对比谱图/);
  await page.evaluate(() => LCMS.ui.shell.show('viewer'));
  await pinsShown(page, 2);
  // an invalid entry is left out, with its warning (the file replaces a review with a decision: asked first)
  const bad = Object.assign({}, saved, { viewer_pins: saved.viewer_pins.concat([{ kind: 'scan', polarity: saved.viewer_pins[0].polarity }]) });
  const badPath = path.join(downloads, 'pins_bad.review.json');
  fs.writeFileSync(badPath, JSON.stringify(bad));
  await page.evaluate(() => LCMS.ui.shell.show('export'));
  await page.setInputFiles('#file-review', badPath);
  await page.waitForSelector('#error-dialog[open]');
  assert.match(await page.textContent('#error-dialog'), /2 张对比谱图/, 'the question counts the pins');
  await page.click('#error-dialog button.primary');
  await page.waitForFunction(() => /定义无效/.test(document.getElementById('review-file-msg').textContent));
  assert.match(await page.textContent('#review-file-msg'), /1 条对比谱图的定义无效，已忽略/);
  assert.equal(await page.evaluate(() => LCMS.store.pins().length), 2);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('自由浏览: an invalid pin in the browser draft is counted when the draft comes back; a review file without a data fingerprint warns about its pins', async () => {
  const ctx = await browser.newContext({ viewport: VIEW, acceptDownloads: true, locale: 'zh-CN' });
  let { page, errors } = await openPage('?mock=1&fast=1', ctx);
  await openRun(page, 'demo_oligo.mzML');
  await viewerSpectrum(page);
  assert.equal((await page.evaluate(() => LCMS.ui.viewer.pin())).ok, true);
  await pinsShown(page, 1);
  await page.evaluate(() => LCMS.store.flushAutosave());
  // the draft changed outside the page: a scan pin without its time
  const draft = await page.evaluate(() => {
    const k = 'lcmsdeconv.web.review.' + LCMS.store.fingerprint, d = JSON.parse(localStorage.getItem(k));
    d.viewer_pins.push({ kind: 'scan', polarity: d.viewer_pins[0].polarity });
    localStorage.setItem(k, JSON.stringify(d));
    return d;
  });
  assert.equal(draft.viewer_pins.length, 2);
  await page.close();
  ({ page, errors } = await openPage('?mock=1&fast=1', ctx));
  await recordToasts(page);
  await openRun(page, 'demo_oligo.mzML');
  await page.waitForFunction(() => window.__toasts.some((t) => /已恢复本机保存的审阅草稿/.test(t.text)));
  const restored = (await toasts(page)).find((t) => /已恢复本机保存的审阅草稿/.test(t.text));
  assert.match(restored.text, /、1 张对比谱图；1 条对比谱图的定义无效，已忽略$/);
  assert.equal(restored.kind, 'warn');
  // a review file without the data file's fingerprint: its pins may belong to another run
  const file = path.join(downloads, 'pins_no_fp.review.json');
  fs.writeFileSync(file, JSON.stringify(Object.assign({}, draft, {
    run: Object.assign({}, draft.run, { fingerprint: null }), viewer_pins: draft.viewer_pins.slice(0, 1) })));
  await page.evaluate(() => LCMS.ui.shell.show('export'));
  await page.setInputFiles('#file-review', file);
  await page.waitForFunction(() => document.querySelector('#error-dialog[open]') || /已载入/.test(document.getElementById('review-file-msg').textContent));
  if (await page.isVisible('#error-dialog[open]')) await page.click('#error-dialog button.primary');
  await page.waitForFunction(() => /已载入/.test(document.getElementById('review-file-msg').textContent));
  assert.match(await page.textContent('#review-file-msg'), /没有数据指纹.*其中的对比谱图可能不属于此运行（对比谱图按保留时间记录），请核对。/);
  assert.equal(await page.evaluate(() => LCMS.store.pins().length), 1);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('审阅: 「加入对比」 pins the species\' spectrum in 自由浏览 without leaving the tab; the ninth is refused', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_oligo.mzML');
  await recordToasts(page);
  const ids = await page.evaluate(() => LCMS.ui.results.reviewIds());
  await page.evaluate((id) => { LCMS.ui.shell.show('review'); LCMS.bus.emit('species:select', { species_id: id }); }, ids[0]);
  const btn = '#review-plots .lp-plot[data-plot="spectrum"] [data-tool="pin-compare"]';
  await page.waitForSelector(btn);
  const sub = await page.textContent('#review-plots .lp-plot[data-plot="spectrum"] .lp-title .lp-sub');
  const range = /RT (\d+\.\d+)–(\d+\.\d+) min/.exec(sub);
  assert.ok(range, 'the review spectrum names its RT range: ' + sub);
  await page.click(btn);
  assert.equal(await page.evaluate(() => LCMS.ui.shell.current), 'review', 'the tab stays');
  await page.waitForFunction(() => window.__toasts.some((t) => /已加入自由浏览的对比谱图（谱 1）/.test(t.text)));
  const p = (await page.evaluate(() => LCMS.ui.viewer.pins()))[0];
  assert.equal(p.kind, 'range');
  assert.equal(p.from, 'species');
  assert.ok(p.species && p.species.mass > 0);
  assert.equal(p.rt0.toFixed(2), range[1]);
  assert.equal(p.rt1.toFixed(2), range[2]);
  // the same again: refused, the toast says which it is
  await page.click(btn);
  await page.waitForFunction(() => window.__toasts.some((t) => /该谱图已固定（谱 1）/.test(t.text)));
  // in 自由浏览: 「谱 1 · 物种 … Da」 over the species' RT range
  await page.evaluate(() => LCMS.ui.shell.show('viewer'));
  await pinsShown(page, 1);
  const title = (await pinTitles(page))[0];
  assert.match(title, /^谱 1 · 物种 \d+\.\d{2} Da/);
  // to three decimals, as the other pins' titles and the chips give RT
  assert.ok(title.includes('RT ' + p.rt0.toFixed(3) + '–' + p.rt1.toFixed(3) + ' min 平均'), title);
  // a scan before it, pinned here: the panel made while the tab was hidden has been sized again,
  // and the lowest (with the m/z title) has the same plot area as the one above
  const before = await page.evaluate(async (pol) => {
    const c = (await LCMS.view.chromatograms()).filter((x) => x.t && x.t.length)[0];
    return LCMS.ui.viewer.addPin({ kind: 'scan', rt: c.t[Math.floor(c.t.length / 9)], polarity: pol }).ok;
  }, p.polarity);
  assert.equal(before, true);
  await pinsShown(page, 2);
  const areas = await page.evaluate(() => Array.from(document.querySelectorAll('#viewer-root .lp-plot[data-plot="spectrum-pin"] .u-over')).map((o) => o.clientHeight));
  assert.ok(areas.length === 2 && Math.abs(areas[0] - areas[1]) <= 1, 'same plot area height: ' + areas);
  assert.match((await pinTitles(page))[1], /^谱 1 · 物种/, 'the species pin is the lowest');
  // six more, then the ninth from the review is refused
  const added = await page.evaluate(async (pol) => {
    const c = (await LCMS.view.chromatograms()).filter((x) => x.t && x.t.length)[0];
    const out = [];
    for (let k = 2; k <= 7; k++) out.push(LCMS.ui.viewer.addPin({ kind: 'scan', rt: c.t[Math.floor(c.t.length * k / 9)], polarity: pol }).ok);
    return out;
  }, p.polarity);
  assert.deepEqual(added, [true, true, true, true, true, true]);
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.pins().length), 8);
  await page.evaluate((id) => { LCMS.ui.shell.show('review'); LCMS.bus.emit('species:select', { species_id: id }); }, ids[1]);
  await page.waitForFunction((id) => String(LCMS.store.selected) === String(id), ids[1]);
  await page.waitForSelector(btn);
  await page.waitForTimeout(300);
  await page.click(btn);
  await page.waitForFunction(() => window.__toasts.some((t) => /最多固定 8 张谱图/.test(t.text) && t.kind === 'warn'));
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.pins().length), 8);
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('自由浏览: after processing the spectrum shown and every pin are read again, zoom kept', async () => {
  const { page, ctx, errors } = await openPage();
  await openRun(page, 'demo_oligo.mzML');
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  await viewerSpectrum(page);
  const rts = await twoTimes(page);
  assert.equal((await page.evaluate(() => LCMS.ui.viewer.pin())).ok, true);
  await page.evaluate((t) => LCMS.ui.viewer.showRange(t[0], t[1]), rts);
  assert.equal((await page.evaluate(() => LCMS.ui.viewer.pin())).ok, true);
  await pinsShown(page, 2);
  // zoom the linked spectra: all take the range
  const zoom = await page.evaluate(() => {
    const live = LCMS.ui.viewer.plots().spectrum, r = live.getXRange();
    const lo = r[0] + (r[1] - r[0]) * 0.3, hi = r[0] + (r[1] - r[0]) * 0.5;
    live.setXRange(lo, hi);
    return [lo, hi];
  });
  await page.waitForTimeout(150);
  const ranges = () => page.evaluate(() => [LCMS.ui.viewer.plots().spectrum.getXRange()]
    .concat(Object.values(LCMS.ui.viewer.pinPlots()).map((p) => p.getXRange())));
  const near = (a, b) => Math.abs(a[0] - b[0]) < 1e-6 && Math.abs(a[1] - b[1]) < 1e-6;
  for (const r of await ranges()) assert.ok(near(r, zoom), 'linked zoom ' + r + ' vs ' + zoom);
  // count the readings of the run's data from now on (the first readings only: no channel)
  await page.evaluate(() => {
    window.__reads = [];
    for (const k of ['spectrum', 'scanAt']) {
      const f = LCMS.view[k];
      LCMS.view[k] = function (a, b, c) {
        const o = k === 'spectrum' ? c : b;
        if (!(o && o.channel)) window.__reads.push(k);
        return f.apply(this, arguments);
      };
    }
  });
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.click('#btn-process');
  await page.waitForFunction(() => LCMS.store.bundle && LCMS.ui.shell.current === 'results', null, { timeout: 20000 });
  await page.evaluate(() => LCMS.ui.shell.show('viewer'));
  // the live range, the pinned range (spectrum) and the pinned scan (scanAt)
  await page.waitForFunction(() => window.__reads.filter((k) => k === 'spectrum').length >= 2 &&
    window.__reads.filter((k) => k === 'scanAt').length >= 1, null, { timeout: 15000 });
  await pinsShown(page, 2);
  await page.waitForTimeout(200);
  const reads = await page.evaluate(() => window.__reads.slice());
  log('reads after processing', reads.join(' '));
  for (const r of await ranges()) assert.ok(near(r, zoom), 'zoom kept ' + r + ' vs ' + zoom);
  const titles = await pinTitles(page);
  assert.equal(titles.length, 2);
  assert.ok(titles.some((t) => /^谱 1 · 扫描 #\d+ · RT/.test(t)), titles.join(' | '));
  assert.ok(titles.some((t) => /^谱 2 · 显示用平均谱 · RT .+（\d+ 次扫描）$/.test(t)), titles.join(' | '));
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('手工计算 on 审阅: M and a click pick peaks, a charge series gives the mass; a mass is checked, judged and recorded; notes on the marks go with the review', async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_oligo.mzML');
  // the largest species with listed charge states 12 to 15
  const sp = await page.evaluate(() => {
    const list = Object.values(LCMS.store.bundle.species).filter((s) => [12, 13, 14, 15].every((z) => ((s.view && s.view.states) || []).some((t) => t.z === z && t.mz)));
    list.sort((a, b) => (b.percent || 0) - (a.percent || 0));
    const s = list[0];
    return { id: s.id, mass: s.mass, polarity: s.polarity, states: s.view.states.filter((t) => t.mz).map((t) => ({ z: t.z, mz: t.mz })) };
  });
  await page.evaluate((id) => { LCMS.bus.emit('species:select', { species_id: id }); LCMS.ui.shell.show('review'); }, sp.id);
  await page.waitForSelector('#review-plots [data-plot="spectrum"] [data-tool="manual-pick"]');
  await page.click('#manual-review > summary');
  // M on the page: pick mode on, the spectrum's tool pressed; an M typed in a field does nothing
  await page.evaluate(() => document.activeElement && document.activeElement.blur());
  await page.keyboard.press('m');
  assert.equal(await page.evaluate(() => LCMS.ui.manual.picking('review')), true);
  assert.equal(await page.getAttribute('#review-plots [data-tool="manual-pick"]', 'aria-pressed'), 'true');
  await page.click('#manual-mass-review');
  await page.keyboard.press('m');
  assert.equal(await page.evaluate(() => LCMS.ui.manual.picking('review')), true);
  await page.evaluate(() => document.activeElement.blur());
  // 不分辨: a click at four charge states' m/z picks the apex of each
  await page.click('#manual-review [data-mode="series"]');
  await page.evaluate((st) => {
    const p = LCMS.ui.manual._hosts.review.host.plot();
    for (const t of st) if (t.z >= 12 && t.z <= 15) LCMS.ui.manual.click('review', t.mz, 0, p);
  }, sp.states);
  const r = await page.evaluate(() => ({ peaks: LCMS.ui.manual.api('review').peaks().length, res: LCMS.ui.manual.api('review').result(),
    text: document.getElementById('manual-result-review').textContent }));
  assert.equal(r.peaks, 4);
  assert.deepEqual(r.res.charges, [15, 14, 13, 12], 'peaks in m/z order, the highest m/z the lowest charge');
  assert.ok(Math.abs(r.res.mass - sp.mass) < 3, 'mass ' + r.res.mass + ' against ' + sp.mass);
  assert.match(r.text, /^中性质量 \d+\.\d{3} ± /);
  await page.fill('#manual-note-review', '系列核对');
  await page.click('#manual-record-review');
  let recs = await page.evaluate(() => LCMS.store.manual());
  assert.equal(recs.length, 1);
  assert.equal(recs[0].kind, 'charge');
  assert.equal(recs[0].mode, 'series');
  assert.equal(recs[0].note, '系列核对');
  assert.equal(recs[0].spectrum.kind, 'species');
  assert.equal(recs[0].spectrum.species_id, sp.id);
  // a second click on a picked peak drops it
  await page.evaluate((st) => {
    const p = LCMS.ui.manual._hosts.review.host.plot();
    LCMS.ui.manual.click('review', st.find((t) => t.z === 12).mz, 0, p);
  }, sp.states);
  assert.equal(await page.evaluate(() => LCMS.ui.manual.api('review').peaks().length), 3);
  // 质量核对: the species' mass at z 10-12, its states found near their m/z
  await page.fill('#manual-mass-review', String(sp.mass));
  await page.fill('#manual-z-review', '10-12');
  await page.press('#manual-z-review', 'Enter');
  await page.waitForSelector('#manual-check-review tbody tr[data-z="12"]');
  const near = await page.evaluate(() => LCMS.ui.manual._hosts.review.check.rows.map((x) => ({ z: x.z, mz: x.mz, near: x.nearest })));
  assert.equal(near.length, 3);
  for (const x of near) {
    const want = sp.states.find((t) => t.z === x.z).mz;
    assert.ok(Math.abs(x.mz - want) < 1e-6 * want, 'z=' + x.z + ' m/z ' + x.mz + ' against the state ' + want);
    assert.ok(x.near && Math.abs(x.near.ppm) < 100, 'a peak beside z=' + x.z);
  }
  // 找到 saves a record at once; again clears it (the same record); 未找到 sets it
  const judge = (st) => page.click('#manual-check-review tr[data-z="11"] button[data-status="' + st + '"]');
  await judge('found');
  recs = await page.evaluate(() => LCMS.store.manual());
  assert.equal(recs.length, 2);
  assert.deepEqual([recs[1].kind, recs[1].z, recs[1].status], ['check', 11, 'found']);
  await judge('found');
  await judge('not_found');
  recs = await page.evaluate(() => LCMS.store.manual());
  assert.equal(recs.length, 2);
  assert.equal(recs[1].status, 'not_found');
  // the records table: newest first; its note box saves on change
  await page.waitForSelector('#manual-records-review tbody tr[data-id="' + recs[1].id + '"]');
  assert.equal(await page.getAttribute('#manual-records-review tbody tr:first-child', 'data-id'), recs[1].id);
  await page.fill('#manual-records-review tr[data-id="' + recs[1].id + '"] textarea', '该电荷态被干扰');
  await page.press('#manual-records-review tr[data-id="' + recs[1].id + '"] textarea', 'Tab');
  assert.equal((await page.evaluate(() => LCMS.store.manual()))[1].note, '该电荷态被干扰');
  await page.evaluate(() => document.getElementById('manual-review').scrollIntoView());
  await shot(page, 'manual-review');
  // the CSV of the records
  const csv = await page.evaluate(async () => {
    const keep = LCMS.saveFile;
    let got = null;
    LCMS.saveFile = (text, name) => { got = { text, name }; return Promise.resolve({ saved: true, name }); };
    document.getElementById('manual-csv-review').click();
    await new Promise((res) => setTimeout(res, 50));
    LCMS.saveFile = keep;
    return got;
  });
  assert.match(csv.name, /\.manual\.csv$/);
  const lines = csv.text.replace(/^\ufeff/, '').trim().split('\n');
  assert.equal(lines.length, 3);
  assert.match(lines[0], /^id,created_at,kind,mode,/);
  assert.match(lines[2], /check/);
  assert.match(lines[2], /not_found,该电荷态被干扰$/);
  // notes on the software's marks: a charge state's (Enter saves, Esc keeps), a judgement's, the run's
  const z0 = await page.getAttribute('#review-panel .states-table .mark-note-box', 'data-note');
  await page.click('#review-panel .states-table .mark-note-btn');
  await page.fill('#review-panel .states-table .mark-note-input', '肩峰干扰');
  await page.press('#review-panel .states-table .mark-note-input', 'Enter');
  await page.click('#review-panel .states-table .mark-note-btn');
  await page.fill('#review-panel .states-table .mark-note-input', '不保存');
  await page.press('#review-panel .states-table .mark-note-input', 'Escape');
  let ser = JSON.parse(await page.evaluate(() => LCMS.store.serialise()));
  const dec = ser.decisions[String(sp.id)];
  assert.equal(dec.charge_notes[z0], '肩峰干扰');
  assert.match(await page.textContent('#review-panel .states-table .mark-note-box'), /备注：肩峰干扰/);
  const jcode = await page.evaluate(() => {
    const b = document.querySelector('#review-judgements .mark-note-box');
    return b ? b.getAttribute('data-note') : null;
  });
  assert.ok(jcode, 'the species has judgements');
  {
    await page.click('#review-judgements .mark-note-btn');
    await page.fill('#review-judgements .mark-note-input', '已核对');
    await page.press('#review-judgements .mark-note-input', 'Enter');
  }
  await page.evaluate(() => LCMS.ui.shell.show('results'));
  const rcode = await page.evaluate(() => {
    const b = Array.from(document.querySelectorAll('#run-judgements .mark-note-box')).find((x) => x.getClientRects().length);
    return b ? b.getAttribute('data-note') : null;
  });
  assert.ok(rcode, 'the run has judgements shown');
  {
    await page.click('#run-judgements .mark-note-box[data-note="' + rcode + '"] .mark-note-btn');
    await page.fill('#run-judgements .mark-note-input', '运行层面已知');
    await page.press('#run-judgements .mark-note-input', 'Enter');
    assert.equal(await page.evaluate((c) => LCMS.store.runNote(c), rcode), '运行层面已知');
    await shot(page, 'results-run-notes');
  }
  ser = JSON.parse(await page.evaluate(() => LCMS.store.serialise()));
  assert.equal(ser.manual.length, 2);
  assert.equal(ser.run_notes[rcode], '运行层面已知');
  // the review file again: records and notes come back
  const back = await page.evaluate((j) => {
    LCMS.store.clearReview();
    const n0 = LCMS.store.manual().length;
    const res = LCMS.store.loadReview(j);
    return { n0, manual: res.manual, ok: res.ok, ser: JSON.parse(LCMS.store.serialise()) };
  }, ser);
  assert.equal(back.n0, 0, 'a new blank review has no records');
  assert.equal(back.ok, true);
  assert.equal(back.manual, 2);
  const dec2 = back.ser.decisions[String(sp.id)];
  assert.equal(dec2.charge_notes[z0], '肩峰干扰');
  assert.equal(dec2.judgement_notes[jcode], '已核对');
  assert.equal(back.ser.run_notes[rcode], '运行层面已知');
  assert.deepEqual(errors, []);
  await ctx.close();
});

uiTest('screenshots of every tab at 1366 x 768', { skip: !SHOTS }, async () => {
  const { page, ctx, errors } = await openPage();
  await processRun(page, 'demo_oligo.mzML');
  await page.evaluate(() => {
    const ids = LCMS.ui.results.reviewIds();
    LCMS.store.setDecision(ids[0], 'confirmed');
    LCMS.store.setDecision(ids[2], 'rejected');
  });
  await shot(page, '10_results');
  await page.click('#tab-review');
  await page.waitForTimeout(600);
  await shot(page, '11_review');
  await page.click('#tab-viewer');
  await page.waitForTimeout(600);
  await shot(page, '12_viewer');
  await page.click('#tab-heatmap');
  await settleMap(page, 'mz');
  await shot(page, '12d_heatmap');
  await page.click('#tab-export');
  await page.waitForSelector('#final-table');
  await shot(page, '13_export');
  await page.click('#tab-docs');
  await shot(page, '14_docs');
  await page.click('#tab-process');
  await shot(page, '15_process_after');
  await page.click('#tab-results');
  await page.click('#col-picker summary');
  await shot(page, '16_results_columns');
  await page.click('#col-picker summary');
  await page.click('#tab-process');
  await page.setInputFiles('#file-uv', { name: 'uv.csv', mimeType: 'text/csv', buffer: Buffer.from('time,abs\n0.5,1\n1.0,2\n') });
  await page.waitForFunction(() => LCMS.store.stale);
  await page.click('#tab-results');
  await shot(page, '17_results_stale');
  if (errors.length) log('errors:', errors);
  assert.deepEqual(errors, []);
  await ctx.close();
});

test('toasts: three at most, the oldest going first; the same notice again renews the one shown', async () => {
  const { page, ctx, errors } = await openPage();
  await page.evaluate(() => { for (let i = 1; i <= 6; i++) LCMS.ui.toast('提示 ' + i, 'info', 8000); });
  assert.deepEqual(await page.$$eval('#toasts .toast', (x) => x.map((e) => e.textContent)), ['提示 4', '提示 5', '提示 6']);
  await page.evaluate(() => { LCMS.ui.toast('提示 4', 'ok', 8000); LCMS.ui.toast('提示 4', 'ok', 8000); });
  assert.deepEqual(await page.$$eval('#toasts .toast', (x) => x.map((e) => e.textContent)), ['提示 5', '提示 6', '提示 4']);
  assert.deepEqual(errors, []);
  await ctx.close();
});
