// Tests of the background-ion list in the page (regions.tic_exclude) in headless Chromium from
// file://: the table editor of the settings row (rows, m/z ranges, presets, background-ion
// suggestions, JSON text, clearing), the free viewer's 「从 TIC 中排除此离子」, the TIC switch
// (全部离子 / 已排除背景离子 / 两者) computed from the opened run and read from a result, the
// list reaching LCMS.api.process, the per-row errors in Chinese (local and from the engine), and
// the keyboard on the 保存图片 menu.
//
//   LANG=C.UTF-8 PLAYWRIGHT_MODULE=<path to playwright/index.mjs> node --test web/app/tests/tic_ui.spec.mjs
//
// The page runs with its development stand-in for the engine (?mock=1: src/mock_api.js and
// tests/fixtures/mock_data.js, made by fixtures/ensure_fixtures.mjs when missing; with
// LCMS_FIXTURES=skip and the file missing those tests are skipped and say so; the page's docs.js
// is tests/fixtures/docs_fixture.js, made from the current web/app/docs/*.md). The example runs
// hold no background ions, so the suggestion test hands the page a run of its own
// (LCMS.heatmapStore, which the stand-in's TIC queries read first) with constant ions in it.
//
// Environment:
//   PLAYWRIGHT_MODULE  path or name of the playwright module (default: "playwright")
//   UI_WORK_DIR        folder for the assembled page (default: the system temp folder)
//   TIC_UI_SHOTS       when set, screenshots (light and dark, 1366 wide) of the editor and the
//                      viewer's TIC are written there

import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { ensureFixture, fixtureSkip } from './fixtures/ensure_fixtures.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const APP = path.resolve(HERE, '..');
const HARNESS = pathToFileURL(path.join(HERE, 'plots_harness.html')).href;
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const SHOTS = process.env.TIC_UI_SHOTS || '';
const VIEW = { width: 1366, height: 900 };
const NO_FIXTURE = fixtureSkip('mock_data');
const KEY = 'regions.tic_exclude';

function pageTest(name, opts, fn) {
  if (typeof opts === 'function') { fn = opts; opts = {}; }
  return test(name, NO_FIXTURE ? { ...opts, skip: NO_FIXTURE } : opts, fn);
}

/** The built folder's layout, assembled from the sources (as ui.spec.mjs does). */
function makeSite(workDir = process.env.UI_WORK_DIR || os.tmpdir()) {
  fs.mkdirSync(workDir, { recursive: true });
  const dir = fs.mkdtempSync(path.join(workDir, 'lcms-tic-'));
  for (const f of ['index.html', 'app.css']) fs.copyFileSync(path.join(APP, 'src', f), path.join(dir, f));
  for (const d of ['src', 'tests']) fs.symlinkSync(path.join(APP, d), path.join(dir, d), 'dir');
  if (fs.existsSync(path.join(APP, 'vendor'))) fs.symlinkSync(path.join(APP, 'vendor'), path.join(dir, 'vendor'), 'dir');
  fs.copyFileSync(ensureFixture('docs'), path.join(dir, 'docs.js'));   // the current pages, as the build makes docs.js
  const html = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
  for (const m of html.matchAll(/<(?:script|link)[^>]+(?:src|href)="([^"]+)"/g)) {
    const p = path.join(dir, m[1]);
    if (!fs.existsSync(p)) { fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, ''); }
  }
  return dir;
}

let browser, site, url;
before(async () => {
  browser = await chromium.launch();
  if (!NO_FIXTURE) { site = makeSite(); url = pathToFileURL(path.join(site, 'index.html')).href; }
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
});
after(async () => {
  if (browser) await browser.close();
  if (site) fs.rmSync(site, { recursive: true, force: true });
});

async function openPage(scheme = 'light') {
  const ctx = await browser.newContext({ viewport: VIEW, deviceScaleFactor: 1, colorScheme: scheme, locale: 'zh-CN' });
  const page = await ctx.newPage();
  const errors = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', (e) => errors.push('pageerror: ' + (e.stack || e.message)));
  await page.goto(url + '?mock=1&fast=1');
  await page.waitForFunction(() => window.LCMS && LCMS.ui && LCMS.ui.shell && LCMS.ui.shell.current);
  await page.waitForFunction(() => LCMS.ui.process.state.engine === 'ready' && document.querySelectorAll('#method-select option').length > 0);
  // every tic:exclude-changed the page emits, as the listeners see it
  await page.evaluate(() => {
    window._ticEvents = [];
    LCMS.bus.on('tic:exclude-changed', (p) => window._ticEvents.push({
      entries: p.entries, all: p.all, invalid: p.invalid,
      pos: p.windows ? p.windows(1) : null, neg: p.windows ? p.windows(-1) : null }));
  });
  return { page, ctx, errors };
}
/** Open a stand-in data file (the example run whose name it holds) and show the list's row. */
async function openRun(page, name) {
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.setInputFiles('#file-run', { name, mimeType: 'application/xml', buffer: Buffer.from('<mzML/> stand-in ' + name) });
  await page.waitForSelector('#run-info-card');
  await page.waitForFunction((k) => !LCMS.ui.process.state.settingsLoading && document.querySelector(`.set-row[data-key="${k}"] .tx`), KEY);
  await showRow(page);
}
async function showRow(page) {
  await page.evaluate((k) => {
    const r = document.querySelector(`.set-row[data-key="${k}"]`);
    for (let d = r.closest('details'); d; d = d.parentElement && d.parentElement.closest('details')) d.open = true;
    r.scrollIntoView({ block: 'center' });
  }, KEY);
}
const list = (page) => page.evaluate(() => LCMS.ui.settings.ticExclude());
const lastEvent = (page) => page.evaluate(() => window._ticEvents[window._ticEvents.length - 1] || null);
const errRows = (page) => page.evaluate(() => Array.from(document.querySelectorAll('.tx tr.tx-err:not([hidden])'))
  .map((tr) => ({ i: Number(tr.dataset.i), text: tr.textContent })));
async function shot(page, locator, name) {
  if (!SHOTS) return;
  await page.waitForTimeout(150);
  await locator.screenshot({ path: path.join(SHOTS, name + '.png') });
}

pageTest('the table: add, edit and delete rows and an m/z range; each change sets the store and emits the event', async () => {
  const { page, ctx, errors } = await openPage();
  await openRun(page, 'demo_protein.mzML');   // positive ions only
  await page.evaluate(() => { window._ticEvents.length = 0; });
  assert.match(await page.locator('.tx tr.tx-empty').textContent(), /不从 TIC 中排除任何离子/);

  // a new row: m/z to fill in, ± 0.05 Da, the run's polarity, one isotope peak
  await page.click('#tx-add');
  await page.waitForSelector('#tx-0-mz');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'tx-0-mz', 'the new row\'s m/z has the focus');
  assert.deepEqual(await list(page), [{ mz: null, tol: 0.05, tol_unit: 'Da', polarity: 'positive', charge: 1, isotopes: 1 }]);
  await page.waitForFunction(() => document.querySelector('.tx tr.tx-err:not([hidden])'));
  assert.match((await errRows(page))[0].text, /mz 须为大于 0 的 m\/z，尚未填写/);
  assert.ok((await page.evaluate(() => LCMS.ui.settings.invalid())).includes('regions.tic_exclude'), 'an invalid list blocks processing');
  assert.deepEqual(await page.evaluate(() => LCMS.store.ticExclude), [], 'the store holds the valid entries only');

  // fill in the m/z: Tab moves on (the table is kept), the error goes, the windows are sent
  await page.fill('#tx-0-mz', '102.12773');
  await page.keyboard.press('Tab');
  await page.waitForFunction(() => !document.querySelector('.tx tr.tx-err:not([hidden])'));
  assert.equal(await page.evaluate(() => document.activeElement.id), 'tx-0-tol', 'Tab goes to the next cell');
  assert.deepEqual(await page.evaluate(() => LCMS.ui.settings.invalid()), []);
  let ev = await lastEvent(page);
  assert.equal(ev.entries.length, 1);
  assert.equal(ev.pos.length, 2, 'the ion and its 13C peak');
  assert.ok(Math.abs(ev.pos[0].lo - 102.07773) < 1e-9 && Math.abs(ev.pos[0].hi - 102.17773) < 1e-9);
  assert.ok(Math.abs(ev.pos[1].lo - (102.12773 + 1.0033548378 - 0.05)) < 1e-9);
  assert.deepEqual(ev.neg, [], 'a positive entry gives no window for negative scans');
  assert.equal((await page.evaluate(() => LCMS.store.ticExclude)).length, 1);

  // the unit: the tolerance is converted at the row's m/z, the window kept
  await page.selectOption('#tx-0-tol_unit', 'ppm');
  assert.equal(await page.inputValue('#tx-0-tol'), '490');
  let l = await list(page);
  assert.equal(l[0].tol_unit, 'ppm');
  assert.equal(l[0].tol, 490);
  // polarity, isotope peaks and name
  await page.selectOption('#tx-0-polarity', 'negative');
  ev = await lastEvent(page);
  assert.deepEqual(ev.pos, []);
  assert.equal(ev.neg.length, 2);
  await page.selectOption('#tx-0-isotopes', '0');
  await page.fill('#tx-0-label', 'TEA');
  await page.keyboard.press('Tab');
  l = await list(page);
  assert.deepEqual(l[0], { mz: 102.12773, tol: 490, tol_unit: 'ppm', polarity: 'negative', charge: 1, isotopes: 0, label: 'TEA' });

  // an m/z range, first the wrong way round: a Chinese error on its own line
  await page.click('#tx-add-range');
  await page.waitForSelector('#tx-1-mz_min');
  await page.fill('#tx-1-mz_min', '200');
  await page.keyboard.press('Tab');
  await page.fill('#tx-1-mz_max', '150');
  await page.keyboard.press('Tab');
  await page.waitForFunction(() => document.querySelector('.tx tr.tx-err[data-i="1"]:not([hidden])'));
  let er = await errRows(page);
  assert.equal(er.length, 1);
  assert.match(er[0].text, /mz_min（200）须小于 mz_max（150）/);
  assert.match(er[0].text, /entry 2: mz_min \(200\) must be below mz_max \(150\)/, 'the English original is shown too');
  assert.ok(await page.evaluate(() => document.getElementById('tx-1-mz_min').classList.contains('bad')));
  assert.equal((await lastEvent(page)).entries.length, 1, 'the invalid range is not sent');
  await page.fill('#tx-1-mz_max', '250');
  await page.keyboard.press('Tab');
  await page.waitForFunction(() => !document.querySelector('.tx tr.tx-err:not([hidden])'));
  ev = await lastEvent(page);
  assert.equal(ev.entries.length, 2);
  assert.deepEqual(ev.pos, [{ lo: 200, hi: 250 }], 'the range, for positive scans (the run\'s polarity)');
  assert.equal(ev.neg.length, 1, 'the TEA entry, for negative scans');
  assert.match(await page.locator('.tx .tx-sum').textContent(), /共 2 条/);
  assert.match(await page.locator(`.set-row[data-key="${KEY}"] .set-label`).textContent(), /●/, 'marked as changed');

  // delete the first row: the focus stays on the 删除 now in its place
  await page.click('#tx-0-del');
  await page.waitForFunction(() => LCMS.ui.settings.ticExclude().length === 1);
  assert.equal(await page.evaluate(() => document.activeElement.id), 'tx-0-del');
  assert.deepEqual(await list(page), [{ mz_min: 200, mz_max: 250, polarity: 'positive' }]);
  assert.equal((await lastEvent(page)).entries.length, 1);
  // 恢复 puts back the method's (empty) list
  await page.click(`.set-row[data-key="${KEY}"] .set-meta button`);
  await page.waitForFunction(() => LCMS.ui.settings.ticExclude().length === 0);
  assert.deepEqual((await lastEvent(page)).entries, []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

pageTest('presets: with additives named, the ions of the others come last and are marked', async () => {
  const { page, ctx, errors } = await openPage();
  await openRun(page, 'demo_oligo.mzML');      // negative ions only
  await page.evaluate(() => LCMS.ui.settings.set('deconvolution.adducts.additives', ['TPA', 'HFIP']));
  await page.click('#tx-presets');
  await page.waitForSelector('.tx-panel [data-preset="d5"]');
  const rows = await page.$$eval('.tx-panel tbody tr', (trs) => trs.map((tr) => ({
    key: tr.querySelector('button').dataset.preset, unused: tr.dataset.unused === '1', text: tr.textContent })));
  const unused = rows.filter((r) => r.unused).map((r) => r.key);
  // TEA, DIPEA, TBA, DMCHA, DHMA, TFA, formate, acetate are given by no additive named; TPA and
  // HFIP's are, and the siloxanes and plasticisers by none at all
  assert.deepEqual(unused.sort(), ['acetate', 'acetate2', 'dhma', 'dipea', 'dmcha', 'formate', 'formate2',
    'tba', 'tea', 'tea_dimer', 'tfa', 'tfa2'].sort());
  assert.ok(!rows.find((r) => r.key === 'tpa').unused && !rows.find((r) => r.key === 'd5').unused);
  const firstUnused = rows.findIndex((r) => r.unused);
  assert.ok(rows.slice(firstUnused).every((r) => r.unused), 'the unused ones last');
  assert.match(rows.find((r) => r.key === 'tea').text, /方法未选用此添加剂/);
  assert.match(rows[0].text, /^HFIP/, 'the run\'s polarity first');
  assert.deepEqual(errors, []);
  await ctx.close();
});

pageTest('presets: 加入 adds every entry of a preset; the JSON text; clearing empties the list', async () => {
  const { page, ctx, errors } = await openPage();
  await openRun(page, 'demo_oligo.mzML');      // negative ions only
  await page.click('#tx-presets');
  await page.waitForSelector('.tx-panel [data-preset="d5"]');
  assert.equal(await page.getAttribute('#tx-presets', 'aria-expanded'), 'true');
  // the run's polarity first
  const first = await page.evaluate(() => document.querySelector('.tx-panel tbody tr td').textContent);
  assert.match(first, /^HFIP/);
  await page.click('.tx-panel [data-preset="d5"]');
  await page.waitForFunction(() => LCMS.ui.settings.ticExclude().length === 2);
  let l = await list(page);
  assert.deepEqual(l.map((e) => e.label), ['siloxane D5', 'siloxane D5 M+4'], 'both entries of the preset');
  assert.deepEqual(l.map((e) => e.mz), [371.10123, 375.09795]);
  assert.ok(l.every((e) => e.tol === 0.05 && e.tol_unit === 'Da' && e.polarity === 'positive'));
  await page.waitForFunction(() => document.querySelector('.tx-panel [data-preset="d5"]')?.disabled === true);
  assert.equal(await page.textContent('.tx-panel [data-preset="d5"]'), '已加入');
  await page.click('.tx-panel [data-preset="hfip"]');
  await page.waitForFunction(() => LCMS.ui.settings.ticExclude().length === 3);
  const ev = await lastEvent(page);
  assert.equal(ev.entries.length, 3);
  assert.ok(ev.neg.length >= 1 && ev.pos.length >= 2);
  // the same preset again adds nothing (the API says why)
  const again = await page.evaluate(() => LCMS.ui.settings.addTicExclude([{ mz: 166.99371, tol: 0.05, tol_unit: 'Da', polarity: 'negative' }]));
  assert.equal(again.added, 0);
  assert.match(again.reason_zh, /已在“从 TIC 中排除的离子”中（第 3 条：HFIP）/);

  // the JSON text: shows the list; a bad text says so and changes nothing; a list replaces it
  await page.click('#tx-json-btn');
  await page.waitForSelector('#tx-json');
  assert.deepEqual(JSON.parse(await page.inputValue('#tx-json')), await list(page));
  await page.fill('#tx-json', '[{"mz": 1');
  await page.click('#tx-json-apply');
  await page.waitForSelector('.tx-panel .error-text');
  assert.match(await page.textContent('.tx-panel .error-text'), /不是有效的 JSON/);
  assert.equal((await list(page)).length, 3);
  await page.fill('#tx-json', '[{"mz": 112.98559, "tol": 0.05, "tol_unit": "Da", "polarity": "negative", "isotopes": 1, "label": "TFA"}, {"mz": 0}]');
  await page.click('#tx-json-apply');
  await page.waitForFunction(() => LCMS.ui.settings.ticExclude().length === 2 && document.querySelector('.tx tr.tx-err[data-i="1"]:not([hidden])'));
  assert.match((await errRows(page))[0].text, /mz 须为大于 0 的 m\/z，收到 0/);
  assert.equal((await lastEvent(page)).entries.length, 1, 'only the valid entry is used');

  // 清空 asks once more
  await page.click('#tx-clear');
  assert.equal(await page.textContent('#tx-clear'), '确认清空？');
  assert.equal((await list(page)).length, 2);
  await page.click('#tx-clear');
  await page.waitForFunction(() => LCMS.ui.settings.ticExclude().length === 0);
  assert.deepEqual(await page.evaluate(() => LCMS.store.ticExclude), []);
  assert.deepEqual((await lastEvent(page)).entries, []);
  assert.deepEqual(await page.evaluate(() => LCMS.ui.settings.getOverrides()['regions.tic_exclude']), undefined, 'the method\'s empty list again: no override');
  assert.deepEqual(errors, []);
  await ctx.close();
});

// A run of 120 positive scans over 0.5-3.5 min with constant background ions (TEA [M+H]+, an
// unnamed channel at 150.0, siloxane D5 and its M+4 peak) and one sample ion at 800.4 that
// elutes in a quarter of the run; every ion three profile points 0.01 apart.
function backgroundStore() {
  const n = 120, rt = [], pol = [], off = [0], mz = [], inten = [];
  const bg = [[102.12773, 5e4], [150.0, 2e4], [371.10123, 3e4], [375.09795, 6e3]];
  for (let i = 0; i < n; i++) {
    const t = 0.5 + 3 * i / (n - 1);
    rt.push(t); pol.push(1);
    const ions = bg.map(([m, a], k) => [m, a * (1 + 0.05 * Math.sin(i * 0.7 + k))]);
    const s = 4e5 * Math.exp(-((t - 2) ** 2) / (2 * 0.15 ** 2));
    if (s > 50) ions.push([800.4, s]);
    ions.sort((a, b) => a[0] - b[0]);
    for (const [m, a] of ions) for (const [d, f] of [[-0.01, 0.3], [0, 1], [0.01, 0.3]]) { mz.push(m + d); inten.push(a * f); }
    off.push(mz.length);
  }
  return { rt, pol, off, mz, inten };
}

pageTest('background-ion suggestions: channels in >= 90 % of the scans with CV <= 0.5, preset names, 加入', async () => {
  const { page, ctx, errors } = await openPage();
  await openRun(page, 'demo_protein.mzML');
  await page.evaluate((s) => {
    LCMS.heatmapStore = { rt: Float64Array.from(s.rt), pol: Int8Array.from(s.pol), off: Uint32Array.from(s.off),
                          mz: Float64Array.from(s.mz), inten: Float32Array.from(s.inten) };
  }, backgroundStore());
  await page.click('#tx-suggest');
  await page.waitForSelector('.tx-panel table.tx-suggestions tbody tr');
  const rows = await page.evaluate(() => Array.from(document.querySelectorAll('.tx-panel table.tx-suggestions tbody tr'))
    .map((tr) => Array.from(tr.cells).map((c) => c.textContent)));
  const mzs = rows.map((r) => Number(r[0]));
  assert.ok(mzs.some((m) => Math.abs(m - 102.1277) < 0.01), 'TEA is suggested: ' + mzs);
  assert.ok(mzs.some((m) => Math.abs(m - 150.0) < 0.01), 'the unnamed channel is suggested');
  assert.ok(mzs.some((m) => Math.abs(m - 371.101) < 0.01), 'D5 is suggested');
  assert.ok(!mzs.some((m) => Math.abs(m - 800.4) < 0.5), 'the eluting sample ion is not');
  const tea = rows.find((r) => Math.abs(Number(r[0]) - 102.1277) < 0.01);
  assert.equal(tea[1], '正离子');
  assert.match(tea[5], /^TEA/);
  assert.equal(rows.find((r) => Math.abs(Number(r[0]) - 150) < 0.01)[5], '未知');
  assert.ok(rows.every((r) => Number(r[2].replace(' %', '')) >= 90), 'presence >= 90 %');
  assert.ok(rows.every((r) => Number(r[3]) <= 0.5), 'CV <= 0.5');
  assert.match(await page.textContent('.tx-panel'), /至少 90 % 的扫描中出现、强度变异系数不超过 0\.5/);
  // 加入 on D5 adds the preset's entries (the M+4 one too)
  const k = rows.findIndex((r) => Math.abs(Number(r[0]) - 371.101) < 0.01);
  await page.click(`.tx-panel [data-suggest="${k}"]`);
  await page.waitForFunction(() => LCMS.ui.settings.ticExclude().length >= 2);
  const l = await list(page);
  assert.deepEqual(l.map((e) => e.label), ['siloxane D5', 'siloxane D5 M+4']);
  await page.waitForFunction((i) => document.querySelector(`.tx-panel [data-suggest="${i}"]`)?.disabled === true, k);
  // the unnamed channel: one entry, its own width in ppm
  const u = rows.findIndex((r) => Math.abs(Number(r[0]) - 150) < 0.01);
  await page.click(`.tx-panel [data-suggest="${u}"]`);
  await page.waitForFunction(() => LCMS.ui.settings.ticExclude().length === 3);
  const e3 = (await list(page))[2];
  assert.equal(e3.tol_unit, 'ppm');
  assert.ok(Math.abs(e3.mz - 150) < 0.01 && e3.polarity === 'positive');
  if (SHOTS) {
    for (const scheme of ['light', 'dark']) {
      await page.emulateMedia({ colorScheme: scheme });
      await page.evaluate(() => LCMS.ui.plots && LCMS.ui.plots.refreshTheme && LCMS.ui.plots.refreshTheme());
      await shot(page, page.locator(`.set-row[data-key="${KEY}"]`), 'tic_suggest_' + scheme);
    }
  }
  assert.deepEqual(errors, []);
  await ctx.close();
});

pageTest('suggestions after processing leave out the species\' charge-state windows; 查找 keeps the keyboard focus', async () => {
  const { page, ctx, errors } = await openPage();
  await openRun(page, 'demo_protein.mzML');
  await page.click('#btn-process');
  await page.waitForFunction(() => LCMS.store.bundle, null, { timeout: 60000 });
  // the bundle's species are an object keyed by id; a run whose every scan holds TEA and one
  // species' charge-state ion (as a long-eluting main component would)
  const st = await page.evaluate(() => {
    const sp = Object.values(LCMS.store.bundle.species).find((s) => s.view && s.view.states && s.view.states.length);
    const s0 = sp.view.states[0];
    const n = 120, rt = [], pol = [], off = [0], mz = [], inten = [];
    for (let i = 0; i < n; i++) {
      rt.push(0.5 + i * 0.025); pol.push(1);
      const ions = [[102.12773, 5e4], [s0.mz, 8e4]].sort((a, b) => a[0] - b[0]);
      for (const [m, a] of ions) for (const [d, f] of [[-0.01, 0.3], [0, 1], [0.01, 0.3]]) { mz.push(m + d); inten.push(a * f * (1 + 0.05 * Math.sin(i))); }
      off.push(mz.length);
    }
    LCMS.heatmapStore = { rt: Float64Array.from(rt), pol: Int8Array.from(pol), off: Uint32Array.from(off),
                          mz: Float64Array.from(mz), inten: Float32Array.from(inten) };
    // what the page asks the view for
    window._ticCalls = [];
    const tic = LCMS.view.tic;
    LCMS.view.tic = function (req) {
      if (req && req.op === 'suggest') window._ticCalls.push({ polarity: req.polarity, bundle: !!(req.opts && req.opts.bundle) });
      return tic.apply(this, arguments);
    };
    return { isArray: Array.isArray(LCMS.store.bundle.species), mz: s0.mz };
  });
  assert.equal(st.isArray, false, 'species keyed by id, as in a real result');
  await page.evaluate(() => LCMS.ui.shell.show('process'));   // processing shows the results
  await showRow(page);
  await page.click('#tx-suggest');
  await page.waitForSelector('.tx-panel table.tx-suggestions tbody tr');
  const mzs = await page.evaluate(() => Array.from(document.querySelectorAll('.tx-panel table.tx-suggestions tbody tr')).map((tr) => Number(tr.cells[0].textContent)));
  assert.ok(mzs.some((m) => Math.abs(m - 102.1277) < 0.01), 'TEA is suggested: ' + mzs);
  assert.ok(!mzs.some((m) => Math.abs(m - st.mz) < 0.5), 'the species\' own ion is not suggested: ' + mzs);
  assert.match(await page.textContent('.tx-panel .tx-ph'), /已除去处理结果中各物种电荷态的 m\/z 窗口/);
  assert.deepEqual(await page.evaluate(() => window._ticCalls), [{ polarity: 1, bundle: true }]);

  // 重新查找 by keyboard: the panel is drawn again and the button keeps the focus
  await page.focus('#tx-suggest-run');
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => window._ticCalls.length === 2 && document.querySelector('.tx-panel table.tx-suggestions') &&
    !document.querySelector('#tx-suggest-run[aria-disabled]'));
  assert.equal(await page.evaluate(() => document.activeElement.id), 'tx-suggest-run');
  // 应用 in the JSON text by keyboard keeps the focus too
  await page.click('#tx-json-btn');
  await page.waitForSelector('#tx-json');
  await page.fill('#tx-json', '[{"mz": 102.12773, "tol": 0.05, "tol_unit": "Da", "polarity": "positive", "isotopes": 1, "label": "TEA"}]');
  await page.focus('#tx-json-apply');
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => LCMS.ui.settings.ticExclude().length === 1 && document.activeElement && document.activeElement.id === 'tx-json-apply');
  assert.deepEqual(errors, []);
  await ctx.close();
});

/** Wait until the viewer's spectrum is drawn and no longer replaced, then click its tallest peak. */
async function clickTallestPeak(page) {
  await page.waitForFunction(() => document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] canvas') &&
    /扫描 #/.test(document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t').textContent));
  for (let attempt = 0; attempt < 5; attempt++) {
    await page.evaluate(() => new Promise((res) => {
      let last = LCMS.ui.viewer.plots().spectrum, quiet = 0;
      const tick = () => {
        const now = LCMS.ui.viewer.plots().spectrum;
        quiet = now === last ? quiet + 1 : 0; last = now;
        if (quiet >= 4) res(); else setTimeout(tick, 100);
      };
      tick();
    }));
    const over = page.locator('#viewer-root .lp-plot[data-plot="spectrum"] .u-over').first();
    await over.scrollIntoViewIfNeeded();
    const peak = await page.evaluate(() => {
      const p = LCMS.ui.viewer.plots().spectrum, xs = p.table[0], ys = p.table[1];
      let b = 0; for (let i = 1; i < ys.length; i++) if (ys[i] > ys[b]) b = i;
      return { x: xs[b], left: p.u.valToPos(xs[b], 'x'), top: p.u.valToPos(ys[b] * 0.5, 'y') };
    });
    const box = await over.boundingBox();
    await page.mouse.click(box.x + peak.left, box.y + peak.top);
    try {
      await page.waitForFunction(() => LCMS.ui.viewer.pick(), null, { timeout: 2000 });
      return peak.x;
    } catch (e) { /* the spectrum was drawn again under the click: once more */ }
  }
  throw new Error('no peak could be picked on the spectrum');
}
const ticState = (page, where) => page.evaluate((w) => {
  const p = w === 'viewer' ? LCMS.ui.viewer.plots().chrom : LCMS.ui.plots.all().find((x) => !x.destroyed && x.spec.id === 'tic' && x.el.closest('#review-plots'));
  if (!p) return null;
  const sum = (a) => Array.from(a || []).reduce((s, v) => s + v, 0);
  return { labels: p.spec.series.map((s) => s.label), sums: p.spec.series.map((s) => sum(s.y)), subtitle: p.spec.subtitle,
           tools: Array.from(p.el.querySelectorAll('[data-tool^="tic-"]')).map((b) => b.dataset.tool + ':' + b.getAttribute('aria-pressed')) };
}, where);

pageTest('free viewer: 从 TIC 中排除此离子 adds the clicked peak; the TIC switch computes and redraws', async () => {
  const { page, ctx, errors } = await openPage();
  await openRun(page, 'demo_oligo.mzML');
  await page.evaluate(() => { window._ticEvents.length = 0; LCMS.ui.shell.show('viewer'); });
  // no list: no switch on the TIC
  await page.waitForSelector('#viewer-root .lp-plot[data-plot="tic"] canvas');
  assert.deepEqual((await ticState(page, 'viewer')).tools, []);
  assert.equal(await page.isVisible('#viewer-root [data-ctl="pick"]'), false, 'no peak chosen yet');
  const mz = await clickTallestPeak(page);
  assert.match(await page.textContent('#viewer-root [data-ctl="pick"]'), new RegExp('m/z ' + mz.toFixed(4).replace('.', '\\.') + '（负离子）'));
  await page.click('#viewer-root [data-ctl="tic-exclude-peak"]');
  await page.waitForFunction(() => LCMS.ui.settings.ticExclude().length === 1);
  const e = (await list(page))[0];
  assert.deepEqual({ ...e, mz: undefined }, { mz: undefined, tol: 0.05, tol_unit: 'Da', polarity: 'negative', charge: 1, isotopes: 1, label: 'm/z ' + mz.toFixed(4) });
  assert.ok(Math.abs(e.mz - mz) < 1e-5);
  assert.match(await page.textContent('#viewer-root [data-ctl="pick"]'), /已加入“从 TIC 中排除的离子”（第 1 条/);
  const ev = await lastEvent(page);
  assert.equal(ev.entries.length, 1);
  assert.equal(ev.neg.length, 2);
  // the same peak again: said, not added
  await page.click('#viewer-root [data-ctl="tic-exclude-peak"]');
  await page.waitForFunction(() => /已在/.test(document.querySelector('#viewer-root [data-ctl="pick"]').textContent));
  assert.equal((await list(page)).length, 1);

  // the TIC switch: computed from the opened run, both traces at first
  await page.waitForFunction(() => document.querySelector('#viewer-root .lp-plot[data-plot="tic"] [data-tool="tic-both"][aria-pressed="true"]'));
  let s = await ticState(page, 'viewer');
  assert.deepEqual(s.labels, ['TIC（全部离子）', 'TIC（已排除背景离子）']);
  assert.ok(s.sums[1] < s.sums[0] && s.sums[1] > 0, 'the excluded TIC is lower');
  assert.match(s.subtitle, /已排除背景离子（去除 [\d.]+ % 的离子流） · 按当前排除列表从数据计算（尚未重新处理）/);
  await shot(page, page.locator('#viewer-root .lp-plot[data-plot="tic"]').first(), 'viewer_tic_both_light');
  await page.click('#viewer-root .lp-plot[data-plot="tic"] [data-tool="tic-all"]');
  s = await ticState(page, 'viewer');
  assert.deepEqual(s.labels, ['TIC（全部离子）']);
  assert.deepEqual(s.tools, ['tic-all:true', 'tic-excluded:false', 'tic-both:false']);
  await page.click('#viewer-root .lp-plot[data-plot="tic"] [data-tool="tic-excluded"]');
  s = await ticState(page, 'viewer');
  assert.deepEqual(s.labels, ['TIC（已排除背景离子）']);
  assert.equal(await page.evaluate(() => LCMS.ui.plots.tic.mode()), 'excluded');
  // the list emptied: the switch goes
  await page.evaluate(() => LCMS.ui.settings.setTicExclude([]));
  await page.waitForFunction(() => !document.querySelector('#viewer-root .lp-plot[data-plot="tic"] [data-tool^="tic-"]'));
  s = await ticState(page, 'viewer');
  assert.deepEqual(s.labels, ['TIC']);
  await page.evaluate(() => LCMS.ui.plots.tic.setMode('both'));
  assert.deepEqual(errors, []);
  await ctx.close();
});

pageTest('the list reaches LCMS.api.process; the engine\'s refusals show on their rows in Chinese', async () => {
  const { page, ctx, errors } = await openPage();
  await openRun(page, 'demo_protein.mzML');
  await page.click('#tx-presets');
  await page.click('.tx-panel [data-preset="tea"]');
  await page.waitForFunction(() => LCMS.ui.settings.ticExclude().length === 1);
  const want = await list(page);
  await page.evaluate(() => {
    window._calls = [];
    const real = LCMS.api.process;
    window._realProcess = real;
    LCMS.api.process = function (opts) { window._calls.push(JSON.parse(JSON.stringify(opts))); return real.apply(this, arguments); };
  });
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  await page.click('#btn-process');
  await page.waitForFunction(() => LCMS.store.bundle && window._calls.length === 1, null, { timeout: 20000 });
  const sent = await page.evaluate(() => window._calls[0]);
  assert.deepEqual(sent.overrides['regions.tic_exclude'], want);
  // after processing the review's TIC offers the switch too (computed: the stand-in's result has
  // no excluded trace of its own)
  await page.evaluate(() => LCMS.ui.shell.show('results'));
  const sid = await page.evaluate(() => { const r = document.querySelector('#species-table tbody tr[data-sid]'); return r && r.dataset.sid; });
  assert.ok(sid, 'the result lists species');
  await page.click(`#species-table tbody tr[data-sid="${sid}"]`);
  await page.waitForFunction(() => LCMS.ui.plots.all().some((p) => !p.destroyed && p.spec.id === 'tic' && p.el.closest('#review-plots') &&
    p.el.querySelector('[data-tool="tic-both"]')), null, { timeout: 10000 });
  const rs = await ticState(page, 'review');
  assert.deepEqual(rs.labels, ['TIC（全部离子）', 'TIC（已排除背景离子）']);
  assert.match(rs.subtitle, /尚未重新处理/, 'the stand-in\'s result has no excluded trace: computed from the run');

  // the engine refuses: each error on its row, the list's on the entry's own line
  await page.evaluate(() => {
    LCMS.api.process = function (opts) {
      window._calls.push(JSON.parse(JSON.stringify(opts)));
      return Promise.reject({ code: 'E_METHOD', message: 'regions.tic_exclude: entry 1: tol 6 Da is above the limit of 5 Da',
        message_zh: 'regions.tic_exclude：第 1 条：容差 6 Da 超过上限 5 Da',
        detail: { errors: [
          { key: 'regions.tic_exclude', message_zh: 'regions.tic_exclude：第 1 条：容差 6 Da 超过上限 5 Da', message_en: 'regions.tic_exclude: entry 1: tol 6 Da is above the limit of 5 Da' },
          { key: 'deconvolution.mass_range', message_zh: 'deconvolution.mass_range：起点须小于终点', message_en: 'deconvolution.mass_range: the start must be below the end' }] } });
    };
    LCMS.ui.shell.show('process');
  });
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  await page.click('#btn-process');
  await page.waitForFunction(() => document.querySelector('.tx tr.tx-err[data-i="0"]:not([hidden])'));
  const er = await errRows(page);
  assert.equal(er.length, 1);
  assert.match(er[0].text, /^处理程序：容差 6 Da 超过上限 5 Da/);
  assert.match(er[0].text, /entry 1: tol 6 Da is above the limit of 5 Da/);
  assert.ok(await page.evaluate(() => document.getElementById('tx-0-tol').classList.contains('bad')));
  const other = await page.evaluate(() => {
    const r = document.querySelector('.set-row[data-key="deconvolution.mass_range"] .set-err');
    return r && r.textContent;
  });
  assert.match(other || '', /^处理程序：起点须小于终点/);
  assert.deepEqual(Object.keys(await page.evaluate(() => LCMS.ui.settings.engineErrors())).sort(), ['deconvolution.mass_range', 'regions.tic_exclude']);
  // an edit of the list clears what the engine said of it
  await showRow(page);
  await page.fill('#tx-0-tol', '0.1');
  await page.keyboard.press('Tab');
  await page.waitForFunction(() => !document.querySelector('.tx tr.tx-err:not([hidden])'));
  assert.deepEqual(Object.keys(await page.evaluate(() => LCMS.ui.settings.engineErrors())), ['deconvolution.mass_range']);
  // processing again starts from a clean slate
  await page.evaluate(() => {
    LCMS.api.process = function (opts) { window._calls.push(JSON.parse(JSON.stringify(opts))); return window._realProcess.apply(this, arguments); };
  });
  await page.click('#btn-process');
  await page.waitForFunction(() => window._calls.length === 3 && Object.keys(LCMS.ui.settings.engineErrors()).length === 0, null, { timeout: 20000 });
  assert.equal((await page.evaluate(() => window._calls[2])).overrides['regions.tic_exclude'][0].tol, 0.1);
  assert.deepEqual(errors.filter((x) => !/E_METHOD|容差 6 Da/.test(x)), []);
  await ctx.close();
});

// ------------------------------------------------------------------ the plots test page
async function openHarness(mode, extra = '') {
  const ctx = await browser.newContext({ viewport: { width: 1366, height: 768 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const problems = [];
  page.on('console', (m) => { if (m.type() === 'error') problems.push(m.text()); });
  page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
  await page.goto(`${HARNESS}?mode=${mode}${extra}`);
  await page.waitForFunction(() => window.HARNESS && window.HARNESS.ready, null, { timeout: 15000 });
  return { page, ctx, problems };
}

test('the result\'s own excluded TIC (tic_excluded:<pol>) is offered in the review; a changed list says so', async () => {
  const { page, ctx, problems } = await openHarness('review');
  await page.click('#review-list button');
  await page.waitForFunction(() => LCMS.ui.plots.all().some((p) => !p.destroyed && p.spec.id === 'tic' && p.el.closest('#review-plots') && p.u));
  assert.deepEqual((await ticState(page, 'review')).tools, [], 'no excluded trace, no list: no switch');
  // the same result, now with an excluded TIC of its own (70 % of the TIC)
  await page.evaluate(() => {
    const b = JSON.parse(JSON.stringify(LCMS.store.bundle, (k, v) => (ArrayBuffer.isView(v) ? Array.from(v) : v)));
    const tic = b.chromatograms.find((c) => c.kind === 'tic');
    b.chromatograms.push({ key: 'tic_excluded:-1', name: 'TIC-', name_zh: 'TIC−（已排除背景离子）', kind: 'tic', unit: tic.unit, polarity: -1,
      t: tic.t.slice(), y: tic.y.map((v) => v * 0.7), excluded: true, tic_exclude: { windows: 1, removed_share: 0.3 } });
    const entries = [{ mz: 166.99371, tol: 0.05, tol_unit: 'Da', polarity: 'negative', charge: 1, isotopes: 0, label: 'HFIP' }];
    b.tic_exclude = { entries, polarities: { '-': { windows: 1, removed_share: 0.3, mz_windows: [{ lo: 166.94371, hi: 167.04371 }] } } };
    window._entries = entries;
    HARNESS.loadBundle(b);
  });
  await page.click('#review-list button');
  await page.waitForFunction(() => LCMS.ui.plots.all().some((p) => !p.destroyed && p.spec.id === 'tic' && p.el.closest('#review-plots') &&
    p.el.querySelector('[data-tool="tic-both"]')));
  let s = await ticState(page, 'review');
  assert.deepEqual(s.labels, ['TIC（全部离子）', 'TIC（已排除背景离子）']);
  assert.ok(Math.abs(s.sums[1] / s.sums[0] - 0.7) < 1e-9, 'the result\'s own trace');
  assert.match(s.subtitle, /已排除背景离子（去除 30\.0 % 的离子流）$/);
  await page.click('#review-plots .lp-plot[data-plot="tic"] [data-tool="tic-excluded"]');
  s = await ticState(page, 'review');
  assert.deepEqual(s.labels, ['TIC（已排除背景离子）']);
  // the page's list equal to the result's: the result's trace, no note
  await page.evaluate(() => { LCMS.store.ticExclude = window._entries; LCMS.bus.emit('tic:exclude-changed', { entries: window._entries }); });
  await page.waitForTimeout(100);
  assert.doesNotMatch((await ticState(page, 'review')).subtitle, /重新处理/);
  // another list (nothing to compute it from on this page): the result's trace, said to be the old one
  await page.evaluate(() => {
    const other = [{ mz: 334.99469, tol: 0.05, tol_unit: 'Da', polarity: 'negative' }];
    LCMS.store.ticExclude = other;
    LCMS.bus.emit('tic:exclude-changed', { entries: other });
  });
  await page.waitForFunction(() => /重新处理后更新/.test(LCMS.ui.plots.all().find((p) => !p.destroyed && p.spec.id === 'tic' && p.el.closest('#review-plots')).spec.subtitle));
  await page.evaluate(() => LCMS.ui.plots.tic.setMode('both'));
  assert.deepEqual(problems, []);
  await ctx.close();
});

test('保存图片 ▾ by keyboard: Enter opens on the first format, arrows move, Escape closes and returns', async () => {
  const { page, ctx, problems } = await openHarness('unit');
  await page.evaluate(() => {
    const d = document.createElement('div');
    document.getElementById('unit-root').appendChild(d);
    const xs = Array.from({ length: 50 }, (_, i) => i / 10);
    window._kp = LCMS.ui.plots.create(d, { id: 'eic', title: 'EIC', x: { label: '保留时间', unit: 'min' }, series: [{ label: 'A', x: xs, y: xs.map((x) => Math.sin(x) + 1) }] });
  });
  const btn = '#unit-root [data-tool="save-image"]';
  const active = () => page.evaluate(() => {
    const a = document.activeElement;
    return a ? (a.dataset.export || a.dataset.tool || a.tagName) : null;
  });
  await page.focus(btn);
  await page.keyboard.press('Enter');
  await page.waitForSelector('#unit-root .lp-menu[role="menu"]');
  assert.equal(await page.getAttribute(btn, 'aria-expanded'), 'true');
  assert.equal(await active(), 'svg', 'the first format has the focus');
  await page.keyboard.press('ArrowDown');
  assert.equal(await active(), 'png');
  await page.keyboard.press('ArrowDown');
  assert.equal(await active(), 'svg', 'the arrows wrap');
  await page.keyboard.press('End');
  assert.equal(await active(), 'png');
  await page.keyboard.press('Home');
  assert.equal(await active(), 'svg');
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#unit-root .lp-menu').count(), 0, 'Escape closes the menu');
  assert.equal(await active(), 'save-image', 'and gives the focus back to the button');
  assert.equal(await page.getAttribute(btn, 'aria-expanded'), 'false');
  // ArrowUp on the button opens on the last format; Enter there saves and comes back
  await page.keyboard.press('ArrowUp');
  await page.waitForSelector('#unit-root .lp-menu');
  assert.equal(await active(), 'png');
  const n = await page.evaluate(() => window.HARNESS.saved.length);
  await page.keyboard.press('Enter');
  await page.waitForFunction((k) => window.HARNESS.saved.length > k, n);
  assert.match(await page.evaluate(() => window.HARNESS.saved[window.HARNESS.saved.length - 1].filename), /\.png$/);
  assert.equal(await page.locator('#unit-root .lp-menu').count(), 0);
  assert.equal(await active(), 'save-image');
  // Space opens it too; Tab closes it
  await page.keyboard.press(' ');
  await page.waitForSelector('#unit-root .lp-menu');
  await page.keyboard.press('Tab');
  assert.equal(await page.locator('#unit-root .lp-menu').count(), 0, 'Tab closes the menu');
  assert.deepEqual(problems, []);
  await ctx.close();
});

pageTest('screenshots of the editor and the viewer\'s TIC (light and dark), when TIC_UI_SHOTS is set', { skip: !SHOTS && 'TIC_UI_SHOTS not set' }, async () => {
  for (const scheme of ['light', 'dark']) {
    const { page, ctx, errors } = await openPage(scheme);
    await openRun(page, 'demo_protein.mzML');
    await page.click('#tx-presets');
    await page.click('.tx-panel [data-preset="tea"]');
    await page.click('.tx-panel [data-preset="d6"]');
    await page.click('#tx-presets');
    await page.click('#tx-add');
    await page.fill('#tx-3-mz', '-1');
    await page.keyboard.press('Tab');
    await page.waitForFunction(() => document.querySelector('.tx tr.tx-err:not([hidden])'));
    await showRow(page);
    await shot(page, page.locator(`.set-row[data-key="${KEY}"]`), 'tic_editor_' + scheme);
    await page.evaluate(() => { LCMS.ui.settings.setTicExclude(LCMS.ui.settings.ticExclude().slice(0, 3)); LCMS.ui.shell.show('viewer'); });
    await page.waitForFunction(() => document.querySelector('#viewer-root .lp-plot[data-plot="tic"] [data-tool="tic-both"]'));
    await clickTallestPeak(page);
    const tic = page.locator('#viewer-root .lp-plot[data-plot="tic"]').first();
    await tic.scrollIntoViewIfNeeded();
    await shot(page, tic, 'viewer_tic_' + scheme);
    await shot(page, page.locator('#viewer-root [data-ctl="pick"]'), 'viewer_pick_' + scheme);
    assert.deepEqual(errors, []);
    await ctx.close();
  }
});
