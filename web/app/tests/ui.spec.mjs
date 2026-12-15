// End-to-end tests of the page in headless Chromium (Playwright), on file://, with the
// development stand-in for the engine (?mock=1: src/mock_api.js and tests/fixtures/mock_data.js).
//
//   node --test web/app/tests/ui.spec.mjs
//
// The page's scripts are referenced as the built folder lays them out (src/..., vendor/...,
// docs.js), so the test assembles that layout in a temporary folder: index.html and app.css
// copied, src/, vendor/ and tests/ linked, docs.js from tests/fixtures/docs_fixture.js.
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

const HERE = path.dirname(fileURLToPath(import.meta.url));
const APP = path.resolve(HERE, '..');
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const SHOTS = process.env.UI_SHOTS || '';
const VIEW = { width: 1366, height: 768 };

function log(...a) { console.log('#', ...a); }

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

async function saveDownload(page, trigger) {
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 15000 }), trigger()]);
  const p = path.join(downloads, dl.suggestedFilename());
  await dl.saveAs(p);
  return p;
}

// ---------------------------------------------------------------------------------- tests
test('the page loads without errors, with its tabs, status bar and no outside request', async () => {
  const { page, ctx, errors, outside } = await openPage();
  const tabs = await page.$$eval('#tabs [role=tab]', (els) => els.map((e) => e.textContent));
  assert.deepEqual(tabs, ['处理', '结果', '审阅', '自由浏览', '报告与导出', '说明']);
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

test('process flow: file, method, settings, progress, results', async () => {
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

test('settings: typed controls, checks, overrides', async () => {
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

test('a cancelled run says so and the page stays usable', async () => {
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

test('species table: filters change the counts, sorting orders the rows', async () => {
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

test('review keyboard flow changes the store and survives a reload (autosave)', async () => {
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

test('review file: save, clear, load back', async () => {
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

test('sample information computes through the engine and matches the species', async () => {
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

test('documentation: contents, search and deep links', async () => {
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

test('reports and exports: preview and every download', async () => {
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

test('screenshots of every tab at 1366 x 768', { skip: !SHOTS }, async () => {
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
  if (errors.length) log('errors:', errors);
  assert.deepEqual(errors, []);
  await ctx.close();
});
