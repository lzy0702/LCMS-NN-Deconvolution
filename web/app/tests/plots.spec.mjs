// Tests of the plots (plots.js, plotexport.js, review.js, viewer.js) in headless Chromium from file://.
//
//   PLAYWRIGHT_MODULE=<path to playwright/index.mjs> node --test web/app/tests/plots.spec.mjs
//
// Environment:
//   PLAYWRIGHT_MODULE  path or name of the playwright module (default: "playwright")
//   LCMS_SAMPLE_DIR    folder with bundle_<kind>.json and viewstore_<kind>.json made by
//                      lcmsdeconv.web.api.Session from synthetic runs; the sample-bundle tests are
//                      skipped without it
//   PLOTS_SHOT_DIR     when set, screenshots of the review plots and the free viewer at 1366x768
//                      are written there
//
// The test page (plots_harness.html) draws a synthetic run made in the page itself, or a sample
// bundle handed to it, or (when web/app/src/mock_api.js exists) the page's own example data.

import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const HARNESS = pathToFileURL(path.join(HERE, 'plots_harness.html')).href;
const SAMPLE = process.env.LCMS_SAMPLE_DIR || '';
const SHOTS = process.env.PLOTS_SHOT_DIR || '';
const MOCK_API = path.join(HERE, '..', 'src', 'mock_api.js');
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');

let browser;
before(async () => { browser = await chromium.launch(); });
after(async () => { if (browser) await browser.close(); });

function sample(kind, what) {
  const f = path.join(SAMPLE, `${what}_${kind}.json`);
  return SAMPLE && fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, 'utf8')) : null;
}

// Opens the test page; returns {page, problems} where problems collects console errors.
async function open(mode, extra = '') {
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 } });
  const page = await context.newPage();
  const problems = [];
  page.on('console', (m) => { if (m.type() === 'error') problems.push('console: ' + m.text()); });
  page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
  await page.goto(`${HARNESS}?mode=${mode}${extra}`);
  await page.waitForFunction(() => window.HARNESS && window.HARNESS.ready, null, { timeout: 15000 });
  return { page, problems, close: () => context.close() };
}
async function noProblems(t) {
  const errs = await t.page.evaluate(() => window.HARNESS.errors);
  assert.deepEqual(t.problems.concat(errs), [], 'no console errors');
}
// box of a plot's drawing area (the uPlot .u-over) inside the element matching `sel`
async function overBox(page, sel) {
  const over = page.locator(`${sel} .u-over`).first();
  await over.scrollIntoViewIfNeeded();
  return over.boundingBox();
}
async function drag(page, box, f0, f1, opts = {}) {
  const y = box.y + box.height * 0.5;
  if (opts.shift) await page.keyboard.down('Shift');
  await page.mouse.move(box.x + box.width * f0, y);
  await page.mouse.down();
  for (let k = 1; k <= 6; k++) await page.mouse.move(box.x + box.width * (f0 + (f1 - f0) * k / 6), y);
  await page.mouse.up();
  if (opts.shift) await page.keyboard.up('Shift');
}
async function lastSaved(page) { return page.evaluate(() => window.HARNESS.saved[window.HARNESS.saved.length - 1] || null); }
async function exportFrom(page, plotSel, kind) {
  const n = await page.evaluate(() => window.HARNESS.saved.length);
  if (kind === 'csv') await page.click(`${plotSel} [data-tool="export-csv"]`);
  else {
    await page.click(`${plotSel} [data-tool="save-image"]`);
    await page.click(`${plotSel} [data-export="${kind}"]`);
  }
  await page.waitForFunction((k) => window.HARNESS.saved.length > k && window.HARNESS.saved[k].size != null &&
                             (window.HARNESS.saved[k].text != null || window.HARNESS.saved[k].base64 != null), n, { timeout: 10000 });
  return lastSaved(page);
}
async function selectSpecies(page, id) {
  await page.click(`[data-species="${id}"]`);
  await page.waitForFunction(() => document.querySelector('#review-plots .lp-plot[data-plot="spectrum"] canvas'));
}

test('plots draw with no point, one point, lines and sticks', async () => {
  const t = await open('unit');
  const r = await t.page.evaluate(() => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const box = () => { const d = document.createElement('div'); root.appendChild(d); return d; };
    const empty = P.create(box(), { id: 'tic', title: '空', x: { label: '保留时间', unit: 'min' }, series: [] });
    const one = P.create(box(), { id: 'eic', title: '单点', x: { label: '保留时间', unit: 'min' },
                                  series: [{ label: 'A', x: [1.5], y: [10] }] });
    const xs = Array.from({ length: 5000 }, (_, i) => i / 100), ys = xs.map((x) => Math.exp(-((x - 25) ** 2) / 4));
    const line = P.create(box(), { id: 'tic', title: '曲线', x: { label: '保留时间', unit: 'min' }, series: [{ label: 'TIC', x: xs, y: ys }] });
    const sticks = P.create(box(), { id: 'spectrum', title: '棒状谱', x: { label: 'm/z' },
                                     series: [{ label: '质谱', x: [100, 101, 102.5], y: [5, 9, 2], style: 'sticks' }] });
    const ex = LCMS.ui.plotexport;
    return {
      emptyShown: getComputedStyle(empty.el.querySelector('.lp-empty')).display !== 'none',
      emptySvg: ex.plotToSVG(empty).includes('无数据'), emptyCsv: ex.plotToCSV(empty).split('\r\n').filter(Boolean).length,
      oneRange: one.getXRange(), oneCsv: ex.plotToCSV(one).split('\r\n').filter(Boolean).length,
      oneSvgCircle: ex.plotToSVG(one).includes('<circle'),
      lineLen: line.u.data[0].length, sticksSvg: (ex.plotToSVG(sticks).match(/class="series"/g) || []).length,
      canvases: root.querySelectorAll('canvas').length,
    };
  });
  assert.ok(r.emptyShown && r.emptySvg, 'empty plot says 无数据');
  assert.equal(r.emptyCsv, 1, 'empty CSV has a header only');
  assert.ok(r.oneRange[0] < 1.5 && r.oneRange[1] > 1.5, 'one point is inside the x range');
  assert.equal(r.oneCsv, 2);
  assert.ok(r.oneSvgCircle, 'one point is drawn as a dot');
  assert.equal(r.lineLen, 5000);
  assert.equal(r.sticksSvg, 1);
  assert.equal(r.canvases, 4);
  await noProblems(t);
  await t.close();
});

test('drag zooms, double-click and 重置缩放 reset; the review RT plots zoom together', async () => {
  const t = await open('review');
  const { page } = t;
  await selectSpecies(page, 1);
  const tic = '#review-plots .lp-plot[data-plot="tic"]';
  const range = (id) => page.evaluate((k) => LCMS.ui.review.plots()[k].getXRange(), id);
  const home = await range('tic');
  const box = await overBox(page, tic);
  await drag(page, box, 0.3, 0.6);
  const z = await range('tic');
  assert.ok(z[1] - z[0] < (home[1] - home[0]) * 0.5, `zoomed: ${z} from ${home}`);
  const ze = await range('eic');
  assert.ok(Math.abs(ze[0] - z[0]) < 1e-9 && Math.abs(ze[1] - z[1]) < 1e-9, 'EIC follows the TIC zoom');
  await page.mouse.dblclick(box.x + box.width / 2, box.y + box.height / 2);
  const back = await range('tic');
  assert.ok(Math.abs(back[0] - home[0]) < 1e-9 && Math.abs(back[1] - home[1]) < 1e-9, 'double-click goes back to the species range');
  await page.click(`${tic} [data-tool="reset-zoom"]`);
  const full = await range('tic');
  assert.ok(full[1] - full[0] > home[1] - home[0], 'a second reset shows the whole run');
  // a state chip zooms the spectrum to the state's window
  await page.click('#review-plots .rv-chip[data-z="7"]');
  const sr = await range('spectrum');
  const win = await page.evaluate(() => LCMS.store.bundle.species['1'].view.states.find((s) => s.z === 7));
  assert.ok(sr[0] <= win.mz_lo && sr[1] >= win.mz_hi && sr[1] - sr[0] < 3, `spectrum zoomed to z=7: ${sr}`);
  await noProblems(t);
  await t.close();
});

test('SVG, PNG and CSV export of the review plots', async () => {
  const t = await open('review');
  const { page } = t;
  await selectSpecies(page, 1);
  const eic = '#review-plots .lp-plot[data-plot="eic"]';
  const svg = await exportFrom(page, eic, 'svg');
  assert.match(svg.filename, /\.svg$/);
  assert.match(svg.filename, /_eic\.svg$/);
  const parsed = await page.evaluate((text) => {
    const doc = new DOMParser().parseFromString(text, 'image/svg+xml');
    return { error: !!doc.querySelector('parsererror'), root: doc.documentElement.nodeName,
             series: doc.querySelectorAll('path.series').length, font: doc.documentElement.getAttribute('font-family'),
             w: +doc.documentElement.getAttribute('width'), h: +doc.documentElement.getAttribute('height') };
  }, svg.text);
  assert.equal(parsed.error, false, 'SVG is well-formed XML');
  assert.equal(parsed.root, 'svg');
  assert.ok(parsed.series >= 2, 'series paths present');
  assert.match(parsed.font, /Microsoft YaHei/);
  for (const word of ['保留时间 (min)', '强度', 'z=6', '反卷积 EIC']) assert.ok(svg.text.includes(word), `SVG has ${word}`);

  const png = await exportFrom(page, eic, 'png');
  assert.match(png.filename, /_eic\.png$/);
  const img = await page.evaluate(async (b64) => {
    const bin = atob(b64), bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const bmp = await createImageBitmap(new Blob([bytes], { type: 'image/png' }));
    return { sig: Array.from(bytes.slice(0, 8)), w: bmp.width, h: bmp.height };
  }, png.base64);
  assert.deepEqual(img.sig, [137, 80, 78, 71, 13, 10, 26, 10], 'PNG signature');
  assert.equal(img.w, parsed.w * 2, 'PNG is twice the SVG width');
  assert.equal(img.h, parsed.h * 2, 'PNG is twice the SVG height');

  // CSV of the TIC at a zoom: header with units, one row per point in the visible range
  const tic = '#review-plots .lp-plot[data-plot="tic"]';
  await drag(page, await overBox(page, tic), 0.2, 0.7);
  const csv = await exportFrom(page, tic, 'csv');
  assert.match(csv.filename, /_tic\.csv$/);
  const lines = csv.text.replace(/^﻿/, '').split('\r\n').filter(Boolean);
  assert.equal(lines[0], '保留时间 (min),TIC (counts)');
  const expected = await page.evaluate(() => {
    const p = LCMS.ui.review.plots().tic, xs = p.table[0], r = p.getXRange();
    return xs.filter((x) => x >= r[0] && x <= r[1]).length;
  });
  assert.equal(lines.length - 1, expected, 'one CSV row per visible point');
  // the spectrum's SVG carries the comb labels
  const spec = await exportFrom(page, '#review-plots .lp-plot[data-plot="spectrum"]', 'svg');
  assert.ok(spec.text.includes('class="sticks"') && spec.text.includes('z=7'), 'comb drawn in the SVG');
  await noProblems(t);
  await t.close();
});

test('theoretical envelope appears when 样品信息 is set', async () => {
  const t = await open('review');
  const { page } = t;
  await selectSpecies(page, 1);
  assert.equal(await page.evaluate(() => LCMS.ui.review.envelope()), null, 'no envelope without a sample');
  await page.evaluate(() => {
    const sp = LCMS.store.bundle.species['1'];
    LCMS.store.setSample({ kind: 'mass', mass: sp.mass_mono, mass_kind: 'mono', name: '目标分子' });
  });
  await page.waitForFunction(() => LCMS.ui.review.envelope() && LCMS.ui.review.envelope().bars.length > 0);
  const env = await page.evaluate(() => {
    const e = LCMS.ui.review.envelope(), sp = LCMS.store.bundle.species['1'];
    const listed = sp.view.states.filter((s) => s.status === 'listed');
    const inWin = e.bars.filter((b) => listed.some((s) => b.x >= s.mz_lo - 1 && b.x <= s.mz_hi + 1)).length;
    return { n: e.bars.length, inWin, label: e.label, shift: e.shift };
  });
  assert.ok(env.n > 0 && env.inWin === env.n, 'bars sit at the listed states');
  assert.equal(env.shift, 0);
  assert.match(env.label, /理论同位素包络/);
  const svg = await exportFrom(page, '#review-plots .lp-plot[data-plot="spectrum"]', 'svg');
  assert.ok(svg.text.includes('class="envelope"'), 'envelope in the SVG');
  assert.ok(svg.text.includes('理论同位素包络'), 'envelope in the SVG legend');
  // a related species (n-1, about 5 % lighter): the pattern is moved to its mass to compare the shape
  await selectSpecies(page, 2);
  await page.waitForFunction(() => /平移/.test((LCMS.ui.review.envelope() || {}).label || ''));
  // a species of another size (about half the mass): no envelope, and the strip says why
  await selectSpecies(page, 3);
  await page.waitForFunction(() => /相差/.test(document.querySelector('#review-plots .rv-env').textContent));
  assert.equal(await page.evaluate(() => LCMS.ui.review.envelope()), null);
  await noProblems(t);
  await t.close();
});

test('notes: 添加标注, the A shortcut event, the list and zoom to a note', async () => {
  const t = await open('review');
  const { page } = t;
  await selectSpecies(page, 1);
  const eic = '#review-plots .lp-plot[data-plot="eic"]';
  await page.click(`${eic} [data-tool="add-note"]`);
  const box = await overBox(page, eic);
  await page.mouse.click(box.x + box.width * 0.55, box.y + box.height * 0.5);
  await page.fill(`${eic} .lp-prompt input`, '疑似共洗脱');
  await page.press(`${eic} .lp-prompt input`, 'Enter');
  await page.waitForFunction(() => LCMS.store.review.notes.length === 1);
  const n1 = await page.evaluate(() => LCMS.store.review.notes[0]);
  assert.equal(n1.scope, 'species');
  assert.equal(n1.species_id, 1);
  assert.equal(n1.plot, 'eic');
  assert.equal(typeof n1.x, 'number');
  assert.equal(n1.text, '疑似共洗脱');
  // a range note by dragging in note mode
  const spec = '#review-plots .lp-plot[data-plot="spectrum"]';
  await page.click(`${spec} [data-tool="add-note"]`);
  await drag(page, await overBox(page, spec), 0.4, 0.5);
  await page.fill(`${spec} .lp-prompt input`, '加合物？');
  await page.press(`${spec} .lp-prompt input`, 'Enter');
  await page.waitForFunction(() => LCMS.store.review.notes.length === 2);
  const n2 = await page.evaluate(() => LCMS.store.review.notes[1]);
  assert.equal(n2.plot, 'spectrum');
  assert.ok(Array.isArray(n2.x) && n2.x[0] < n2.x[1], 'range note');
  // 'note:new' at the cursor of the plot under the mouse
  const tic = '#review-plots .lp-plot[data-plot="tic"]';
  const tb = await overBox(page, tic);
  await page.mouse.move(tb.x + tb.width * 0.3, tb.y + tb.height * 0.5);
  await page.evaluate(() => LCMS.bus.emit('note:new', {}));
  await page.fill(`${tic} .lp-prompt input`, '基线抬高');
  await page.press(`${tic} .lp-prompt input`, 'Enter');
  await page.waitForFunction(() => LCMS.store.review.notes.length === 3);
  const n3 = await page.evaluate(() => LCMS.store.review.notes[2]);
  assert.equal(n3.plot, 'tic');
  const svg = await exportFrom(page, eic, 'svg');
  assert.ok(svg.text.includes('疑似共洗脱') && svg.text.includes('基线抬高'), 'RT notes drawn on the EIC export');
  // the list shows the notes; clicking one zooms to it
  assert.equal(await page.locator('#review-plots .rv-notes li').count(), 3);
  await page.click('#review-plots .rv-notes li[data-note="' + n1.id + '"]');
  const r = await page.evaluate(() => LCMS.ui.review.plots().eic.getXRange());
  assert.ok(r[0] < n1.x && r[1] > n1.x, 'zoomed to the note');
  // delete
  await page.click('#review-plots .rv-notes li[data-note="' + n3.id + '"] .rv-del');
  await page.waitForFunction(() => LCMS.store.review.notes.length === 2);
  await noProblems(t);
  await t.close();
});

test('free viewer: scan on click, averaged spectrum on Shift+drag, EIC from a peak and from m/z, goto', async () => {
  const t = await open('viewer');
  const { page } = t;
  await page.waitForFunction(() => document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] canvas'));
  const chrom = '#viewer-root .lp-plot[data-plot="tic"]';
  const box = await overBox(page, chrom);
  await page.mouse.click(box.x + box.width * 0.4, box.y + box.height * 0.5);
  await page.waitForFunction(() => /扫描 #/.test(document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t').textContent));
  await drag(page, box, 0.45, 0.5, { shift: true });
  await page.waitForFunction(() => /显示用平均谱/.test(document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t').textContent));
  const r = await page.evaluate(() => LCMS.ui.viewer.plots().chrom.getXRange());
  const full = await page.evaluate(() => LCMS.ui.viewer.plots().chrom.fullXRange());
  assert.ok(Math.abs(r[0] - full[0]) < 1e-9 && Math.abs(r[1] - full[1]) < 1e-9, 'Shift+drag does not zoom');
  // click the tallest peak of the spectrum
  const peak = await page.evaluate(() => {
    const p = LCMS.ui.viewer.plots().spectrum, xs = p.table[0], ys = p.table[1];
    let b = 0; for (let i = 1; i < ys.length; i++) if (ys[i] > ys[b]) b = i;
    return { x: xs[b], left: p.u.valToPos(xs[b], 'x'), top: p.u.valToPos(ys[b] * 0.5, 'y') };
  });
  const sb = await overBox(page, '#viewer-root .lp-plot[data-plot="spectrum"]');
  await page.mouse.click(sb.x + peak.left, sb.y + peak.top);
  await page.waitForFunction(() => LCMS.ui.viewer.eics().length === 1);
  const eics = () => page.evaluate(() => LCMS.ui.viewer.eics().map((e) => ({ mz: e.mz, lo: e.lo, hi: e.hi, n: e.y.length })));
  const e1 = (await eics())[0];
  assert.ok(Math.abs(e1.mz - peak.x) / peak.x < 1e-4, `EIC at the peak: ${e1.mz} vs ${peak.x}`);
  assert.ok(e1.n > 0);
  await page.fill('#viewer-root [data-ctl="eic-mz"]', '928.1');
  await page.fill('#viewer-root [data-ctl="eic-tol"]', '0.05');
  await page.selectOption('#viewer-root [data-ctl="eic-unit"]', 'Da');
  await page.click('#viewer-root [data-ctl="eic-add"]');
  await page.waitForFunction(() => LCMS.ui.viewer.eics().length === 2);
  const e2 = (await eics())[1];
  assert.ok(Math.abs(e2.lo - 928.05) < 1e-9 && Math.abs(e2.hi - 928.15) < 1e-9);
  assert.equal(await page.locator('#viewer-root .vw-eic').count(), 2);
  const csv = await exportFrom(page, '#viewer-root .lp-plot[data-plot="eic"]', 'csv');
  assert.equal(csv.text.replace(/^﻿/, '').split('\r\n')[0].split(',').length, 3, 'two EIC columns');
  // species overlay
  await page.check('#viewer-root [data-ctl="species-overlay"]');
  const marks = await page.evaluate(() => LCMS.ui.viewer.plots().chrom.spec.markers.length);
  assert.ok(marks >= 1, 'species marked on the chromatogram');
  // goto from elsewhere
  await page.evaluate(() => LCMS.bus.emit('viewer:goto', { rt: 9.2, mz: 1082.95 }));
  await page.waitForFunction(() => LCMS.ui.viewer.eics().length === 3);
  const g = await page.evaluate(() => LCMS.ui.viewer.plots().chrom.getXRange());
  assert.ok(Math.abs(g[0] - 8.2) < 1e-6 && Math.abs(g[1] - 10.2) < 1e-6, `goto range ${g}`);
  // a viewer note
  await page.click(`${chrom} [data-tool="add-note"]`);
  const b2 = await overBox(page, chrom);
  await page.mouse.click(b2.x + b2.width * 0.5, b2.y + b2.height * 0.5);
  await page.fill(`${chrom} .lp-prompt input`, '杂质');
  await page.press(`${chrom} .lp-prompt input`, 'Enter');
  await page.waitForFunction(() => LCMS.store.review.notes.some((n) => n.scope === 'viewer' && n.text === '杂质'));
  assert.equal(await page.locator('#viewer-root .vw-notes li').count(), 1);
  if (SHOTS) {
    fs.mkdirSync(SHOTS, { recursive: true });
    await page.evaluate(() => document.getElementById('viewer-root').scrollTo(0, 0));
    await page.screenshot({ path: path.join(SHOTS, 'viewer_synthetic.png') });
  }
  await noProblems(t);
  await t.close();
});

for (const kind of ['oligo', 'protein']) {
  test(`sample bundle (${kind}): every species draws, exports and the viewer reads the run`, { skip: !sample(kind, 'bundle') && 'LCMS_SAMPLE_DIR not set' }, async () => {
    const bundle = sample(kind, 'bundle'), vs = sample(kind, 'viewstore');
    const t = await open('review', '&store=1');
    const { page } = t;
    await page.evaluate(([b, v]) => window.HARNESS.loadBundle(b, v), [bundle, vs]);
    const ids = bundle.species_order || Object.keys(bundle.species);
    for (const id of ids) {
      await selectSpecies(page, id);
      const info = await page.evaluate(() => {
        const ps = LCMS.ui.review.plots();
        return Object.fromEntries(Object.entries(ps).map(([k, p]) => [k, p.table[0].length]));
      });
      assert.ok(info.tic > 0 && info.spectrum > 0, `species ${id} draws: ${JSON.stringify(info)}`);
    }
    await selectSpecies(page, ids[0]);
    const svg = await exportFrom(page, '#review-plots .lp-plot[data-plot="spectrum"]', 'svg');
    assert.ok(!(await page.evaluate((s) => !!new DOMParser().parseFromString(s, 'image/svg+xml').querySelector('parsererror'), svg.text)));
    const png = await exportFrom(page, '#review-plots .lp-plot[data-plot="eic"]', 'png');
    assert.ok(png.size > 1000);
    // the theoretical envelope of the main species placed at its listed states
    const main = bundle.species[String(ids[0])];
    await page.evaluate((m) => LCMS.store.setSample({ kind: 'mass', mass: m, mass_kind: 'average', name: '主成分' }), main.mass_average || main.mass);
    await page.waitForFunction(() => LCMS.ui.review.envelope() !== null, null, { timeout: 5000 }).catch(() => {});
    if (SHOTS) {
      fs.mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({ path: path.join(SHOTS, `review_${kind}.png`) });
    }
    // the free viewer on the same run
    const v = await open('viewer', '&store=1');
    await v.page.evaluate(([b, s]) => window.HARNESS.loadBundle(b, s), [bundle, vs]);
    await v.page.waitForFunction(() => /扫描 #/.test((document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t') || {}).textContent || ''));
    const n = await v.page.evaluate(() => LCMS.ui.viewer.plots().chrom.table[0].length);
    assert.equal(n, bundle.run.n_scans);
    if (SHOTS) await v.page.screenshot({ path: path.join(SHOTS, `viewer_${kind}.png`) });
    await noProblems(v);
    await v.close();
    await noProblems(t);
    await t.close();
  });
}

for (const run of ['oligo', 'protein']) {
  test(`the page's example data (?mock=1, ${run}) draws in the review and the viewer`, { skip: !fs.existsSync(MOCK_API) && 'web/app/src/mock_api.js not there' }, async () => {
    const t = await open('review', `&mock=1&fast=1&mockrun=${run}`);
    const { page } = t;
    const ids = await page.evaluate(() => {
      const b = LCMS.store && LCMS.store.bundle;
      return b ? (b.species_order || Object.keys(b.species)).map(String) : [];
    });
    assert.ok(ids.length > 0, 'example bundle loaded');
    for (const id of ids) {
      await selectSpecies(page, id);
      const info = await page.evaluate(() => Object.fromEntries(Object.entries(LCMS.ui.review.plots()).map(([k, p]) => [k, p.table[0].length])));
      assert.ok(info.tic > 0 && info.eic > 0 && info.spectrum > 0, `species ${id} draws: ${JSON.stringify(info)}`);
    }
    await selectSpecies(page, ids[0]);
    // the theoretical envelope from the stand-in engine's target calculation
    const main = await page.evaluate((id) => LCMS.store.bundle.species[id], ids[0]);
    await page.evaluate((m) => LCMS.store.setSample({ kind: 'mass', mass: m, mass_kind: 'average', name: '主成分' }), main.mass_average || main.mass);
    await page.waitForFunction(() => LCMS.ui.review.envelope() !== null, null, { timeout: 5000 });
    const svg = await exportFrom(page, '#review-plots .lp-plot[data-plot="spectrum"]', 'svg');
    assert.ok(svg.text.includes('class="envelope"'), 'envelope in the saved SVG');
    // a mass alone has no isotope pattern: the expected m/z of each listed state is marked instead
    assert.match(await page.evaluate(() => LCMS.ui.review.envelope().label), /预期 m\/z/);
    // a formula far from the species' mass: no envelope, and the strip says why
    await page.evaluate(() => LCMS.store.setSample({ kind: 'formula', formula: 'C10H13N5O4', name: '示例分子式' }));
    await page.waitForFunction(() => /相差/.test((document.querySelector('#review-plots .rv-env') || {}).textContent || ''), null, { timeout: 5000 });
    // back to the mass, for the screenshot
    await page.evaluate((m) => LCMS.store.setSample({ kind: 'mass', mass: m, mass_kind: 'average', name: '主成分' }), main.mass_average || main.mass);
    await page.waitForFunction(() => LCMS.ui.review.envelope() !== null, null, { timeout: 5000 });
    if (SHOTS) {
      fs.mkdirSync(SHOTS, { recursive: true });
      await page.screenshot({ path: path.join(SHOTS, `review_example_${run}.png`) });
    }
    await noProblems(t);
    await t.close();
    const v = await open('viewer', `&mock=1&fast=1&mockrun=${run}`);
    await v.page.waitForFunction(() => /扫描 #/.test((document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t') || {}).textContent || ''), null, { timeout: 10000 });
    const n = await v.page.evaluate(() => LCMS.ui.viewer.plots().chrom.table[0].length);
    assert.ok(n > 0, 'chromatogram drawn');
    if (SHOTS) await v.page.screenshot({ path: path.join(SHOTS, `viewer_example_${run}.png`) });
    await noProblems(v);
    await v.close();
  });
}
