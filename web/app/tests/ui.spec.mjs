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
// copied, src/, vendor/ and tests/ linked, docs.js from tests/fixtures/docs_fixture.js.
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
import { fixtureSkip } from './fixtures/ensure_fixtures.mjs';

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
  const docs = process.env.UI_REAL_DOCS === '1' && fs.existsSync(realDocs) ? realDocs : path.join(APP, 'tests', 'fixtures', 'docs_fixture.js');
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
  assert.deepEqual(tabs, ['处理', '结果', '审阅', '自由浏览', '二维图', '报告与导出', '说明']);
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
  // the help of a row opens; its 说明 link names a page of the documentation
  await page.click('#settings-root .set-row .qbtn');
  assert.equal(await page.isVisible('#settings-root .set-help'), true);
  await shot(page, '02_process_settings');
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

uiTest('documentation: contents, search and deep links', async () => {
  const { page, ctx, errors } = await openPage();
  await waitReady(page);
  await page.click('#tab-docs');
  await page.waitForSelector('#docs-article');
  const pages = await page.$$eval('#docs-pages > li > a', (a) => a.length);
  assert.ok(pages >= 1);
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
