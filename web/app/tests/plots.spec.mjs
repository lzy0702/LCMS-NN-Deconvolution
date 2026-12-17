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
import { fixtureSkip } from './fixtures/ensure_fixtures.mjs';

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
// Whether a plot's empty-state text is the topmost element at the text's centre. The uPlot canvas
// comes later in the plot's box and is filled with the plot surface, so the text is hidden unless it
// is stacked above it. Hit testing skips elements with pointer-events:none, so the text takes
// pointer events for the check only (that does not change the painting order).
async function emptyOnTop(page, plotSel) {
  return page.evaluate((s) => {
    const e = document.querySelector(s + ' .lp-empty');
    if (!e || getComputedStyle(e).display === 'none') return 'not shown';
    e.scrollIntoView({ block: 'center' });
    const rg = document.createRange();
    rg.selectNodeContents(e);
    const r = rg.getBoundingClientRect(), pe = e.style.pointerEvents;
    e.style.pointerEvents = 'auto';
    const top = document.elementsFromPoint(r.left + r.width / 2, r.top + r.height / 2)[0];
    e.style.pointerEvents = pe;
    return top && (top === e || e.contains(top)) ? 'on top' : 'under ' + (top ? top.className || top.tagName : 'nothing');
  }, plotSel);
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
  assert.equal(await emptyOnTop(t.page, '#unit-root > div:first-child .lp-plot'), 'on top', 'the empty text is drawn above the plot surface');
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

test('notes: 添加标注, the N shortcut event, the list and zoom to a note', async () => {
  const t = await open('review');
  const { page } = t;
  await selectSpecies(page, 1);
  // the hint names the page's key for a note (N)
  assert.match(await page.textContent('#review-plots .rv-notes h4'), /快捷键 N/);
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
  // no EIC yet: the input row only, no empty EIC plot
  assert.equal(await page.locator('#viewer-root .lp-plot[data-plot="eic"]').count(), 0);
  let box = await overBox(page, chrom);
  await page.mouse.click(box.x + box.width * 0.4, box.y + box.height * 0.5);
  await page.waitForFunction(() => /扫描 #/.test(document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t').textContent));
  box = await overBox(page, chrom);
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

test('a double-click only resets the zoom: the click action does not run', async () => {
  const t = await open('viewer');
  const { page } = t;
  await page.waitForFunction(() => LCMS.ui.viewer.plots().spectrum && LCMS.ui.viewer.plots().spectrum.table[0].length > 0);
  await page.evaluate(() => {
    const v = LCMS.view, scanAt = v.scanAt;
    window.__scanCalls = 0;
    v.scanAt = function () { window.__scanCalls++; return scanAt.apply(this, arguments); };
  });
  // on the spectrum: no EIC is added
  const sb = await overBox(page, '#viewer-root .lp-plot[data-plot="spectrum"]');
  await page.mouse.dblclick(sb.x + sb.width * 0.4, sb.y + sb.height * 0.6);
  await page.waitForTimeout(600);
  assert.deepEqual(await page.evaluate(() => LCMS.ui.viewer.eics()), [], 'no EIC from a double-click');
  // on a chromatogram: an averaged spectrum (Shift + drag) stays
  const tic = '#viewer-root .lp-plot[data-plot="tic"]';
  await drag(page, await overBox(page, tic), 0.45, 0.5, { shift: true });
  await page.waitForFunction(() => /显示用平均谱/.test(document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t').textContent));
  const tb = await overBox(page, tic);
  await page.mouse.dblclick(tb.x + tb.width * 0.5, tb.y + tb.height * 0.5);
  await page.waitForTimeout(600);
  assert.equal(await page.evaluate(() => window.__scanCalls), 0, 'no scan read on a double-click');
  assert.match(await page.textContent('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t'), /显示用平均谱/);
  // a single click still shows the scan, once
  await page.mouse.click(tb.x + tb.width * 0.5, tb.y + tb.height * 0.5);
  await page.waitForFunction(() => /扫描 #/.test(document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t').textContent));
  assert.equal(await page.evaluate(() => window.__scanCalls), 1);
  await noProblems(t);
  await t.close();
});

test('free viewer: a scan or a time range whose points all have zero intensity says it has no signal', async () => {
  const t = await open('viewer');
  const { page } = t;
  await page.waitForFunction(() => LCMS.ui.viewer.plots().spectrum && LCMS.ui.viewer.plots().spectrum.table[0].length > 0);
  // a gap of the run: every scan holds two points of zero intensity
  await page.evaluate(() => {
    const zero = () => ({ mz: Float64Array.from([569.941, 569.9455]), y: new Float64Array(2) });
    LCMS.view.scanAt = (rt) => Promise.resolve(Object.assign({ index: 7, rt }, zero()));
    LCMS.view.spectrum = () => Promise.resolve(Object.assign({ scans: 18 }, zero()));
  });
  const sel = '#viewer-root .lp-plot[data-plot="spectrum"]';
  const state = () => page.evaluate((s) => {
    const p = LCMS.ui.viewer.plots().spectrum, e = document.querySelector(s + ' .lp-empty');
    return { n: p.table[0].length, shown: !!e && getComputedStyle(e).display !== 'none', text: e ? e.textContent : '',
             title: document.querySelector(s + ' .lp-t').textContent, svg: LCMS.ui.plotexport.plotToSVG(p) };
  }, sel);
  await page.evaluate(() => LCMS.ui.viewer.showScan(0.5));
  let s = await state();
  assert.match(s.title, /扫描 #7/);
  assert.deepEqual([s.n, s.shown, s.text], [0, true, '该扫描没有信号'], 'single scan of zeros: the message, no flat line');
  assert.equal(await emptyOnTop(page, sel), 'on top', 'the message is drawn above the plot surface');
  assert.ok(s.svg.includes('该扫描没有信号'), 'the exported image says it too');
  await page.evaluate(() => LCMS.ui.viewer.showRange(0.4, 0.6));
  s = await state();
  assert.match(s.title, /显示用平均谱/);
  assert.deepEqual([s.n, s.shown, s.text], [0, true, '该时间范围没有信号'], 'averaged range of zeros');
  assert.equal(await emptyOnTop(page, sel), 'on top', 'the range message is drawn above the plot surface');
  // a click on the empty spectrum takes no peak
  const sb = await overBox(page, sel);
  await page.mouse.click(sb.x + sb.width * 0.5, sb.y + sb.height * 0.5);
  await page.waitForTimeout(500);
  assert.deepEqual(await page.evaluate(() => LCMS.ui.viewer.eics()), [], 'no EIC from a click on an empty spectrum');
  // a scan without any point says the same
  await page.evaluate(() => { LCMS.view.scanAt = (rt) => Promise.resolve({ index: 8, rt, mz: new Float64Array(0), y: new Float64Array(0) }); return LCMS.ui.viewer.showScan(0.7); });
  s = await state();
  assert.deepEqual([s.n, s.shown, s.text], [0, true, '该扫描没有信号']);
  await noProblems(t);
  await t.close();
});

test('free viewer at 1366x768: the spectrum is in view; no open run says so', async () => {
  const t = await open('viewer', '&store=1');
  const { page } = t;
  await page.waitForFunction(() => LCMS.ui.viewer.plots().spectrum && LCMS.ui.viewer.plots().spectrum.table[0].length > 0);
  await page.evaluate(() => document.getElementById('viewer-root').scrollTo(0, 0));
  const over = await page.locator('#viewer-root .lp-plot[data-plot="spectrum"] .u-over').first().boundingBox();
  assert.ok(over && over.y + over.height <= 768, `spectrum inside the window: ${JSON.stringify(over)}`);
  assert.ok(over.height >= 120, `spectrum is tall enough to read: ${over.height}`);
  // no run open (the page's store has none): a hint, not an error, and no empty plots
  await page.evaluate(() => {
    LCMS.store.runInfo = null;
    LCMS.store.bundle = null;
    LCMS.ui.viewer.reset();
    return LCMS.ui.viewer.init();
  });
  const msg = await page.textContent('#viewer-root .vw-msg');
  assert.match(msg, /尚未打开数据文件/);
  assert.equal(await page.locator('#viewer-root .vw-body').isVisible(), false);
  await noProblems(t);
  await t.close();
  // without a store: the data API's "no run open" (E_INPUT) gives the same hint
  const u = await open('viewer');
  await u.page.evaluate(() => {
    LCMS.view.chromatograms = () => Promise.reject({ code: 'E_INPUT', message: 'no run open', message_zh: '尚未打开数据文件' });
    LCMS.ui.viewer.reset();
    return LCMS.ui.viewer.init();
  });
  await u.page.waitForFunction(() => /尚未打开数据文件/.test(document.querySelector('#viewer-root .vw-msg').textContent));
  assert.doesNotMatch(await u.page.textContent('#viewer-root .vw-msg'), /失败/);
  await noProblems(u);
  await u.close();
});

test('another run opened: the review and the viewer drop the previous result', async () => {
  const run2 = { name: '第二个运行', file: 'second.mzML', n_scans: 10, rt_range: [0, 20], mz_range: [500, 2000], polarities: [-1], ms_levels: [1] };
  const t = await open('review', '&store=1');
  const { page } = t;
  await selectSpecies(page, 1);
  await page.evaluate((r) => { LCMS.store.setRun(r); LCMS.bus.emit('run:opened', { runInfo: r }); }, run2);
  await page.waitForFunction(() => document.querySelector('#review-plots .rv-empty'));
  assert.match(await page.textContent('#review-plots .rv-empty'), /尚无结果/);
  assert.deepEqual(await page.evaluate(() => Object.keys(LCMS.ui.review.plots())), []);
  // a species picked from a stale list does not resolve against the old result
  await page.evaluate(() => LCMS.bus.emit('species:select', { species_id: 1 }));
  assert.deepEqual(await page.evaluate(() => Object.keys(LCMS.ui.review.plots())), []);
  await noProblems(t);
  await t.close();

  const v = await open('viewer', '&store=1');
  await v.page.waitForFunction(() => LCMS.ui.viewer.plots().uv);
  assert.match(await v.page.evaluate(() => LCMS.ui.viewer.plots().uv.spec.subtitle), /已按 UV→MS 延迟/);
  await v.page.evaluate((r) => { LCMS.store.setRun(r); LCMS.bus.emit('run:opened', { runInfo: r }); }, run2);
  await v.page.waitForFunction(() => LCMS.ui.viewer.plots().uv && /第二个运行/.test(LCMS.ui.viewer.plots().chrom.spec.fileBase));
  assert.match(await v.page.evaluate(() => LCMS.ui.viewer.plots().uv.spec.subtitle), /无延迟信息/, 'no UV delay of the previous run');
  await v.page.evaluate(() => LCMS.ui.viewer.setSpeciesOverlay(true));
  assert.equal(await v.page.evaluate(() => (LCMS.ui.viewer.plots().chrom.spec.markers || []).length), 0, 'no species of the previous run');
  await noProblems(v);
  await v.close();
});

test('a cancelled save says nothing was saved', async () => {
  const t = await open('review');
  const { page } = t;
  await selectSpecies(page, 1);
  await page.evaluate(() => {
    window.__events = [];
    ['plot:exported', 'plot:export-cancelled'].forEach((n) => LCMS.bus.on(n, (p) => window.__events.push([n, p.kind])));
    LCMS.saveFile = () => Promise.resolve({ saved: false, cancelled: true });
  });
  await page.click('#review-plots .lp-plot[data-plot="tic"] [data-tool="export-csv"]');
  await page.waitForFunction(() => window.__events.length > 0);
  assert.deepEqual(await page.evaluate(() => window.__events), [['plot:export-cancelled', 'csv']]);
  await noProblems(t);
  await t.close();
});

test('a comb label at the right edge is drawn left of its stick, on screen and in the SVG', async () => {
  const t = await open('unit');
  const r = await t.page.evaluate(async () => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const box = document.createElement('div');
    root.appendChild(box);
    const xs = Array.from({ length: 200 }, (_, i) => 100 + i * 0.05), ys = xs.map((x) => 1 + Math.sin(x));
    const plot = P.create(box, { id: 'spectrum', title: '边缘标签', x: { label: 'm/z' }, series: [{ label: '质谱', x: xs, y: ys }],
                                 sticks: [{ x: 101, label: 'z=3', labelAt: 0.1 }, { x: 109.9, label: 'z=10', labelAt: 0.1 }] });
    plot.setXRange(100, 109.95);
    const calls = [];
    const fill = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (text, x, y) {
      if (/^z=/.test(text)) calls.push({ text, x, w: this.measureText(text).width });
      return fill.apply(this, arguments);
    };
    plot.u.redraw(false);
    await new Promise((res) => setTimeout(res, 100));   // uPlot draws on its next commit
    CanvasRenderingContext2D.prototype.fillText = fill;
    const b = plot.u.bbox;
    const z10 = calls.find((c) => c.text === 'z=10'), z3 = calls.find((c) => c.text === 'z=3');
    const stickPx = plot.u.valToPos(109.9, 'x', true), stick3Px = plot.u.valToPos(101, 'x', true);
    const svg = LCMS.ui.plotexport.plotToSVG(plot);
    const doc = new DOMParser().parseFromString(svg, 'image/svg+xml');
    const texts = Array.from(doc.querySelectorAll('g.sticks text')).map((e) => ({ t: e.textContent, x: +e.getAttribute('x') }));
    const lines = Array.from(doc.querySelectorAll('g.sticks line')).map((e) => +e.getAttribute('x1'));
    const right = +doc.documentElement.getAttribute('width');
    return { z10, z3, stickPx, stick3Px, right: b.left + b.width, texts, lines, svgW: right };
  });
  assert.ok(r.z10 && r.z3, 'both labels drawn');
  assert.ok(r.z10.x + r.z10.w <= r.right, `z=10 inside the plot: ${r.z10.x}+${r.z10.w} <= ${r.right}`);
  assert.ok(r.z10.x < r.stickPx, 'z=10 left of its stick');
  assert.ok(r.z3.x > r.stick3Px, 'z=3 right of its stick as usual');
  const t10 = r.texts.find((e) => e.t === 'z=10'), t3 = r.texts.find((e) => e.t === 'z=3');
  assert.ok(t10 && t3, 'labels in the SVG');
  assert.ok(t10.x < Math.max(...r.lines), 'SVG: z=10 left of its stick');
  assert.ok(t3.x > Math.min(...r.lines), 'SVG: z=3 right of its stick');
  await noProblems(t);
  await t.close();
});

test('手工计算 marks: picks and target lines on screen and in the SVG; in range mode a plain drag selects (with its intensity band), Ctrl+drag zooms', async () => {
  const t = await open('unit');
  const { page } = t;
  await page.evaluate(() => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const box = document.createElement('div');
    box.id = 'manual-box';
    root.appendChild(box);
    const xs = Array.from({ length: 400 }, (_, i) => 500 + i * 0.05);
    const ys = xs.map((x) => 10 + 1000 * Math.exp(-((x - 505) ** 2) / 0.02) + 500 * Math.exp(-((x - 512) ** 2) / 0.02));
    window.__sel = [];
    window.__plot = P.create(box, { id: 'spectrum', title: '选峰', x: { label: 'm/z' }, series: [{ label: '质谱', x: xs, y: ys }],
      onRangeSelect: (x0, x1, ev, plot, b) => window.__sel.push({ x0, x1, b }) });
  });
  // the marks: on the canvas and in the SVG
  const r = await page.evaluate(async () => {
    const plot = window.__plot;
    plot.setOverlays({ picks: [{ x: 505, y: 1010, label: '1 单' }, { x: 512, y: 510, label: '2' }],
                       targets: [{ x: 508, label: '✓ z=3 508.000', color: LCMS.ui.plots.COLORS.ok }] });
    const calls = [];
    const fill = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (text) { calls.push(String(text)); return fill.apply(this, arguments); };
    plot.u.redraw(false);
    await new Promise((res) => setTimeout(res, 100));
    CanvasRenderingContext2D.prototype.fillText = fill;
    const svg = LCMS.ui.plotexport.plotToSVG(plot);
    const doc = new DOMParser().parseFromString(svg, 'image/svg+xml');
    return { calls, svgTexts: Array.from(doc.querySelectorAll('g.manual text')).map((e) => e.textContent),
             svgLines: doc.querySelectorAll('g.manual line').length, svgPicks: doc.querySelectorAll('g.manual path, g.manual polygon').length };
  });
  for (const l of ['1 单', '2', '✓ z=3 508.000']) {
    assert.ok(r.calls.includes(l), 'drawn: ' + l);
    assert.ok(r.svgTexts.includes(l), 'in the SVG: ' + l);
  }
  assert.ok(r.svgLines >= 1, 'the target line in the SVG');
  assert.equal(r.svgPicks, 2, 'a mark per pick in the SVG');
  // range mode: a plain drag selects, the view stays; a drag inside the plot gives its intensity band
  await page.evaluate(() => window.__plot.setRangeMode(true));
  const home = await page.evaluate(() => window.__plot.getXRange());
  const box = await overBox(page, '#manual-box');
  await drag2(page, box, 0.2, 0.3, 0.45, 0.8);
  let sel = await page.evaluate(() => window.__sel);
  assert.equal(sel.length, 1, 'one selection');
  assert.ok(sel[0].x1 > sel[0].x0 && sel[0].x0 > home[0], 'the m/z range of the drag');
  assert.ok(sel[0].b && sel[0].b.y1 > sel[0].b.y0, 'the intensity band of the box');
  assert.deepEqual(await page.evaluate(() => window.__plot.getXRange()), home, 'no zoom');
  // Ctrl + drag zooms and selects nothing
  await page.keyboard.down('Control');
  await drag(page, box, 0.2, 0.6);
  await page.keyboard.up('Control');
  sel = await page.evaluate(() => window.__sel);
  assert.equal(sel.length, 1, 'Ctrl+drag selects nothing');
  const z = await page.evaluate(() => window.__plot.getXRange());
  assert.ok(z[1] - z[0] < (home[1] - home[0]) * 0.6, 'Ctrl+drag zooms: ' + z);
  // range mode off: a plain drag zooms again
  await page.evaluate(() => { window.__plot.setRangeMode(false); window.__plot.setXRange(500, 520); });
  await drag(page, box, 0.3, 0.5);
  assert.equal((await page.evaluate(() => window.__sel)).length, 1);
  await noProblems(t);
  await t.close();
});

test('spectrum dots: on sparse data points only, not on the zeros of gaps nor on sticks; the SVG draws them; CSV has the data', async () => {
  const t = await open('unit');
  const r = await t.page.evaluate(async () => {
    const P = LCMS.ui.plots, ex = LCMS.ui.plotexport, root = document.getElementById('unit-root');
    const box = () => { const d = document.createElement('div'); root.appendChild(d); return d; };
    const settle = () => new Promise((res) => setTimeout(res, 80));
    // a profile spectrum of 3000 points in three pieces; the engine lists steps 999 and 1999 as gaps
    const mz = [], y = [];
    for (let i = 0; i < 3000; i++) { mz.push(1000 + i * 0.002 + (i >= 1000 ? 0.5 : 0) + (i >= 2000 ? 0.5 : 0)); y.push(100 + 50 * Math.sin(i / 20)); }
    const ser = P.spectrumSeries('质谱', mz, y, 'profile', { gaps: [999, 1999], full: [[1000, 1001]] });
    const plot = P.create(box(), { id: 'spectrum', title: '谱', x: { label: 'm/z', digits: 4 }, series: [ser] });
    await settle();
    const dense = plot.markerIndices(1);
    const zeros = [];
    plot.table[0].forEach((x, i) => { if (!ser.real[i]) zeros.push([x, plot.table[1][i]]); });
    plot.setXRange(mz[990], mz[1010]);
    await settle();
    const idx = plot.markerIndices(1) || [];
    const shown = [];
    plot.table[0].forEach((x, i) => { if (ser.real[i] && x >= mz[990] && x <= mz[1010]) shown.push(i); });
    const svgDots = (ex.plotToSVG(plot).match(/class="marker"/g) || []).length;
    const csv = ex.plotToCSV(plot).split('\r\n').filter(Boolean).slice(1).map((l) => l.split(',').map(Number));
    const sticks = P.create(box(), { id: 'spectrum', title: '棒', x: { label: 'm/z' },
                                     series: [P.spectrumSeries('质谱', [100, 101, 102.5], [5, 9, 2], 'centroid')] });
    await settle();
    return { dense, zeros, gapEnds: [mz[999], mz[1000], mz[1999], mz[2000]], idx, shown, svgDots, csv, want: mz.slice(990, 1011),
             fullKept: 'full' in ser || 'gaps' in ser, sticks: sticks.markerIndices(1), sticksSvg: (ex.plotToSVG(sticks).match(/class="marker"/g) || []).length };
  });
  assert.equal(r.dense, null, 'no dots where the points are dense');
  assert.equal(r.zeros.length, 4, 'two zeros at each listed gap, none elsewhere');
  assert.ok(r.zeros.every((z) => z[1] === 0));
  assert.ok(r.zeros[0][0] > r.gapEnds[0] && r.zeros[1][0] < r.gapEnds[1] && r.zeros[0][0] < r.zeros[1][0], 'zeros inside the first gap');
  assert.ok(r.zeros[2][0] > r.gapEnds[2] && r.zeros[3][0] < r.gapEnds[3], 'zeros inside the second gap');
  assert.ok(Math.abs(r.zeros[0][0] - r.gapEnds[0] - 0.002) < 1e-9, 'one local step beyond the gap\'s end');
  assert.equal(r.fullKept, false, 'gaps and full are read, not copied onto the series');
  assert.deepEqual(r.idx, r.shown, 'zoomed in: a dot on every data point in view, none on the zeros');
  assert.equal(r.idx.length, 21);
  assert.equal(r.svgDots, r.idx.length, 'the SVG draws the same dots');
  assert.equal(r.csv.length, 21, 'CSV: the data points in view');
  assert.ok(r.csv.every((row, i) => row[0] === r.want[i] && row[1] !== 0), 'CSV: the points as given, no zeros put in');
  assert.equal(r.sticks, null, 'no dots on sticks');
  assert.equal(r.sticksSvg, 0);
  await noProblems(t);
  await t.close();
});

test('zoomed spectrum: more points for the settled view, an older answer dropped, E_STALE ignored, reset brings the overview back', async () => {
  const t = await open('unit');
  const page = t.page;
  await page.evaluate(() => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const box = () => { const d = document.createElement('div'); root.appendChild(d); return d; };
    // the whole average: 40 000 points; the plot gets every 20th
    const X = [], Y = [];
    for (let i = 0; i < 40000; i++) { X.push(800 + i * 0.005); Y.push(1000 + 900 * Math.sin(i / 7)); }
    const bx = X.filter((_, i) => i % 20 === 0), by = Y.filter((_, i) => i % 20 === 0);
    const T = window.T = { X, Y, bx, calls: [], fullCalls: [], none: [], unavailable: [], warned: [] };
    // console warnings are not console errors: recorded here to check that E_STALE says nothing
    const warn = console.warn;
    console.warn = function () { T.warned.push(Array.from(arguments).join(' ')); return warn.apply(console, arguments); };
    T.points = (lo, hi) => { const i0 = X.findIndex((x) => x >= lo); let i1 = i0; while (i1 < X.length && X[i1] <= hi) i1++; return [X.slice(i0, i1), Y.slice(i0, i1)]; };
    T.answer = (k) => { const c = T.calls[k], p = T.points(c.lo, c.hi); c.resolve({ mz: Float64Array.from(p[0]), y: Float64Array.from(p[1]), gaps: new Int32Array(0), complete: true, points: p[0].length }); };
    const ask = (list) => (lo, hi, maxPoints) => new Promise((resolve, reject) => { list.push({ lo, hi, maxPoints, resolve, reject }); });
    const series = () => [P.spectrumSeries('质谱', bx, by, 'profile', { gaps: [] })];
    T.series = series;
    T.plot = P.create(box(), { id: 'spectrum', title: '谱', x: { label: 'm/z', digits: 4 }, series: series(),
                               detail: { fetch: ask(T.calls), full: [], bounds: [800, X[X.length - 1]] } });
    // every point between 850 and 860 is in the series already
    T.whole = P.create(box(), { id: 'spectrum', title: '谱', x: { label: 'm/z', digits: 4 }, series: series(),
                                detail: { fetch: ask(T.fullCalls), full: [[850, 860]], bounds: [800, 1000] } });
    // no run to compute from
    T.noRun = P.create(box(), { id: 'spectrum', title: '谱', x: { label: 'm/z', digits: 4 }, series: series(),
                                detail: { fetch: (lo, hi) => { T.none.push([lo, hi]); return Promise.resolve(null); }, full: [],
                                          onUnavailable: (why) => T.unavailable.push(why) } });
    T.expect = (lo, hi) => {
      const u = T.plot.u, dpr = window.devicePixelRatio || 1, w = hi - lo, cssW = u.bbox.width / dpr;
      const a = Math.max(lo - w / 2, 800), b = Math.min(hi + w / 2, X[X.length - 1]);
      return { lo: bx.filter((x) => x <= a).pop(), hi: bx.find((x) => x >= b), maxPoints: Math.min(60000, Math.max(4000, Math.ceil(8 * cssW * dpr))) };
    };
  });
  const calls = (n) => page.waitForFunction((k) => window.T.calls.length >= k, n, { timeout: 5000 });
  const sleep = (ms) => page.waitForTimeout(ms);

  await page.evaluate(() => T.plot.setXRange(900, 901));
  await calls(1);
  const first = await page.evaluate(() => ({ c: { lo: T.calls[0].lo, hi: T.calls[0].hi, maxPoints: T.calls[0].maxPoints }, want: T.expect(900, 901), st: T.plot.detailState() }));
  assert.deepEqual(first.c, first.want, 'the view and half its width either side, widened to the series\' points; points for 8 per pixel');
  assert.equal(first.st.pending, true);

  // a second zoom before the first answer: the first answer is dropped
  await page.evaluate(() => T.plot.setXRange(950, 951));
  await calls(2);
  await page.evaluate(() => T.answer(0));
  await sleep(50);
  assert.equal(await page.evaluate(() => T.plot.detailState().layer), null, 'an answer to an older view is dropped');
  await page.evaluate(() => T.answer(1));
  await page.waitForFunction(() => T.plot.detailState().layer, null, { timeout: 5000 });
  const two = await page.evaluate(() => {
    const st = T.plot.detailState(), xs = T.plot.table[0];
    const inView = xs.filter((x) => x >= 950 && x <= 951).length;
    const want = T.X.filter((x) => x >= 950 && x <= 951).length;
    const ex = LCMS.ui.plotexport.plotToCSV(T.plot).split('\r\n').filter(Boolean).slice(1).map((l) => l.split(',').map(Number));
    const csvOk = ex.length === want && ex.every((row) => { const i = Math.round((row[0] - 800) / 0.005); return row[0] === T.X[i] && row[1] === T.Y[i]; });
    return { st, lo: T.calls[1].lo, hi: T.calls[1].hi, inView, want, csvOk, csvRows: ex.length,
             outside: xs.filter((x) => x < T.calls[1].lo).length, outsideWant: T.bx.filter((x) => x < T.calls[1].lo).length };
  });
  assert.equal(two.st.layer.lo, two.lo);
  assert.equal(two.st.layer.hi, two.hi);
  assert.equal(two.st.layer.complete, true);
  assert.equal(two.st.pending, false);
  assert.equal(two.inView, two.want, 'every point of the average in view');
  assert.equal(two.outside, two.outsideWant, 'the series\' own points outside the answer stay');
  assert.ok(two.csvOk, `CSV holds the fetched points as given (${two.csvRows} rows, ${two.want} wanted)`);

  // inside the complete answer: nothing more is asked
  await page.evaluate(() => T.plot.setXRange(950.3, 950.6));
  await sleep(400);
  assert.equal(await page.evaluate(() => T.calls.length), 2, 'nothing asked inside a complete answer');

  // a request replaced by a newer one (E_STALE) is ignored: no error, the answer shown stays
  await page.evaluate(() => T.plot.setXRange(970, 971));
  await calls(3);
  await page.evaluate(() => T.calls[2].reject({ code: 'E_STALE', message: 'replaced by a newer request', message_zh: '已被更新的请求取代' }));
  await sleep(50);
  const stale = await page.evaluate(() => T.plot.detailState());
  assert.equal(stale.pending, false);
  assert.equal(stale.unavailable, null);
  assert.equal(stale.layer.lo, two.lo, 'the answer shown stays');
  assert.deepEqual(await page.evaluate(() => T.warned), [], 'E_STALE: no warning either');
  // any other failure is reported as a warning and asked again at the next view
  await page.evaluate(() => T.plot.setXRange(975, 976));
  await calls(4);
  await page.evaluate(() => T.calls[3].reject({ code: 'E_PY', message: 'worker failed' }));
  await page.waitForFunction(() => T.warned.length === 1, null, { timeout: 5000 });
  assert.equal(await page.evaluate(() => T.plot.detailState().unavailable), null);

  // 重置缩放: the series as given again
  const baseLen = await page.evaluate(() => T.plot._baseTable[0].length);
  await page.evaluate(() => T.plot.resetZoom());
  await page.waitForFunction(() => T.plot.detailState().layer === null, null, { timeout: 5000 });
  const reset = await page.evaluate(() => ({ len: T.plot.table[0].length, full: T.plot.fullXRange(), ends: [T.bx[0], T.bx[T.bx.length - 1]] }));
  assert.equal(reset.len, baseLen, 'the overview\'s points after a reset');
  assert.deepEqual(reset.full, reset.ends, 'fullXRange: the series\' own extent');

  // new series drop the answer
  await page.evaluate(() => T.plot.setXRange(930, 931));
  await calls(5);
  await page.evaluate(() => T.answer(4));
  await page.waitForFunction(() => T.plot.detailState().layer, null, { timeout: 5000 });
  await page.evaluate(() => T.plot.update({ series: T.series() }));
  assert.deepEqual(await page.evaluate(() => [T.plot.detailState().layer, T.plot.table[0].length]), [null, baseLen], 'new series: the answer is dropped');

  // a range kept whole asks for nothing; no source says so once
  await page.evaluate(() => { T.whole.setXRange(852, 853); T.noRun.setXRange(852, 853); });
  await sleep(400);
  await page.evaluate(() => T.noRun.setXRange(870, 871));
  await sleep(400);
  const other = await page.evaluate(() => ({ whole: T.fullCalls.length, none: T.none.length, why: T.unavailable, st: T.noRun.detailState() }));
  assert.equal(other.whole, 0, 'nothing asked inside a range kept whole');
  assert.equal(other.none, 1, 'no source: asked once');
  assert.deepEqual(other.why, ['none']);
  assert.equal(other.st.unavailable, 'none');
  await noProblems(t);
  await t.close();
});

test('zoomed spectrum: inside a range kept whole the series\' own points come back from a cut-down answer, and an answer awaited for an earlier view is dropped', async () => {
  const t = await open('unit');
  const page = t.page;
  await page.evaluate(() => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const box = document.createElement('div');
    root.appendChild(box);
    // the series: a point every 0.1 m/z; every point between 850 and 860 is in it (full)
    const bx = [], by = [];
    for (let i = 0; i <= 2000; i++) { bx.push(800 + i * 0.1); by.push(1000 + 900 * Math.sin(i / 3)); }
    const T = window.T = { bx, calls: [] };
    T.plot = P.create(box, { id: 'spectrum', title: '谱', x: { label: 'm/z', digits: 4 },
                             series: [P.spectrumSeries('质谱', bx, by, 'profile', { gaps: [] })],
                             detail: { fetch: (lo, hi, maxPoints) => new Promise((resolve) => { T.calls.push({ lo, hi, maxPoints, resolve }); }),
                                       full: [[850, 860]], bounds: [800, 1000] } });
    // a cut-down answer: a point every 0.05 m/z, other values than the series'
    T.answer = (k) => {
      const c = T.calls[k], mz = [], y = [];
      for (let x = c.lo; x <= c.hi + 1e-9; x += 0.05) { mz.push(x); y.push(7); }
      mz[mz.length - 1] = c.hi;
      c.resolve({ mz: Float64Array.from(mz), y: Float64Array.from(y), gaps: new Int32Array(0), complete: false, points: 10 * mz.length });
    };
    T.inView = (lo, hi) => T.plot.table[0].filter((x) => x >= lo && x <= hi).length;
  });
  const calls = (n) => page.waitForFunction((k) => window.T.calls.length >= k, n, { timeout: 5000 });
  // a wide view around the whole range: its points are fetched, cut down, and drawn over it
  await page.evaluate(() => T.plot.setXRange(840, 870));
  await calls(1);
  await page.evaluate(() => T.answer(0));
  await page.waitForFunction(() => T.plot.detailState().layer, null, { timeout: 5000 });
  const layered = await page.evaluate(() => ({ st: T.plot.detailState(), n: T.inView(852.02, 852.98) }));
  assert.equal(layered.st.layer.complete, false);
  assert.equal(layered.n, 19, 'the answer\'s points over the whole range');
  // inside the whole range: the series' own points again, nothing asked
  await page.evaluate(() => T.plot.setXRange(852, 853));
  await page.waitForFunction(() => T.plot.detailState().layer === null, null, { timeout: 5000 });
  assert.equal(await page.evaluate(() => T.inView(852.02, 852.98)), 9, 'every point of the series in view');
  assert.equal(await page.evaluate(() => T.calls.length), 1);
  // an answer still awaited when the view moves inside the whole range is not drawn
  await page.evaluate(() => T.plot.setXRange(840, 870));
  await calls(2);
  await page.evaluate(() => T.plot.setXRange(852, 853));
  await page.waitForFunction(() => T.plot.detailState().pending === false, null, { timeout: 5000 });
  await page.evaluate(() => T.answer(1));
  await page.waitForTimeout(100);
  const after = await page.evaluate(() => ({ st: T.plot.detailState(), n: T.inView(852.02, 852.98), calls: T.calls.length }));
  assert.equal(after.st.layer, null, 'the late answer is dropped');
  assert.equal(after.n, 9);
  assert.equal(after.calls, 2);
  await noProblems(t);
  await t.close();
});

test('zoomed spectrum: a view only partly inside a range kept whole asks for the cut-down part beside it, and a cut-down answer keeps the series\' own points in that range', async () => {
  const t = await open('unit');
  const page = t.page;
  await page.evaluate(() => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const box = () => { const d = document.createElement('div'); root.appendChild(d); return d; };
    // the whole average: 20 000 points 0.0005 m/z apart; the series holds every one in [900, 901.5]
    // (full) and every 25th elsewhere, as the bundle does outside the charge states' zoom ranges
    const X = [], Y = [];
    for (let i = 0; i < 20000; i++) { X.push(900 + i * 0.0005); Y.push(1000 + 900 * Math.sin(i / 9)); }
    const keep = X.map((x, i) => x <= 901.5 || i % 25 === 0);
    const bx = X.filter((_, i) => keep[i]), by = Y.filter((_, i) => keep[i]);
    const T = window.T = { X, Y, bx, calls: [] };
    // the answer: the points in [lo, hi], cut down to every 3rd (min/max decimation keeps a subset too)
    T.plot = P.create(box(), { id: 'spectrum', title: '谱', x: { label: 'm/z', digits: 4 },
      series: [P.spectrumSeries('质谱', bx, by, 'profile', { gaps: [] })],
      detail: { full: [[900, 901.5]], bounds: [900, 910], fetch: (lo, hi, maxPoints) => {
        T.calls.push([lo, hi, maxPoints]);
        const idx = X.map((_, i) => i).filter((i) => X[i] >= lo && X[i] <= hi && (i % 3 === 0 || X[i] === lo || X[i] === hi));
        return Promise.resolve({ mz: Float64Array.from(idx.map((i) => X[i])), y: Float64Array.from(idx.map((i) => Y[i])),
                                 gaps: new Int32Array(0), complete: false, points: X.filter((x) => x >= lo && x <= hi).length });
      } } });
    // a series cut down everywhere (no full): a zoomed-in answer, then a view three times as wide
    const Z = [], W = [];
    for (let i = 0; i < 200000; i++) { Z.push(900 + i * 0.00005); W.push(1000 + 900 * Math.sin(i / 9)); }
    T.wide = [];
    T.plotB = P.create(box(), { id: 'spectrum2', title: '谱', x: { label: 'm/z', digits: 4 },
      series: [P.spectrumSeries('质谱', Z.filter((_, i) => i % 50 === 0), W.filter((_, i) => i % 50 === 0), 'profile', { gaps: [] })],
      detail: { full: [], bounds: [900, 910], fetch: (lo, hi, mp) => {
        T.wide.push([lo, hi, mp]);
        const idx = Z.map((_, i) => i).filter((i) => Z[i] >= lo && Z[i] <= hi);
        const st = Math.max(1, Math.ceil(idx.length / mp));
        const kept = idx.filter((_, k) => k % st === 0);
        return Promise.resolve({ mz: kept.map((i) => Z[i]), y: kept.map((i) => W[i]), gaps: [], complete: st === 1, points: idx.length });
      } } });
  });
  // 900 .. 903: half of it inside the range kept whole (dense), the other half cut down to 1 in 25
  await page.evaluate(() => T.plot.setXRange(900, 903));
  await page.waitForFunction(() => T.plot.detailState().layer, null, { timeout: 5000 });
  const a = await page.evaluate(() => {
    const xs = T.plot.table[0], inFull = (x) => x >= 900 && x <= 901.5;
    return { calls: T.calls, layer: T.plot.detailState().layer,
             fullShown: xs.filter(inFull).length, fullAll: T.X.filter(inFull).length,
             beside: xs.filter((x) => x > 901.5 && x <= 903).length, besideBefore: T.bx.filter((x) => x > 901.5 && x <= 903).length };
  });
  assert.equal(a.calls.length, 1, 'the cut-down part beside the range kept whole is asked for');
  assert.deepEqual(a.calls[0].slice(0, 2), [900, 904.5], 'the view and half its width either side, within bounds');
  assert.equal(a.layer.complete, false);
  assert.equal(a.fullShown, a.fullAll, 'every point of the range kept whole stays although the answer is cut down');
  assert.ok(a.beside > 2 * a.besideBefore, `more points beside it (${a.besideBefore} -> ${a.beside})`);

  // a cut-down answer for a narrow view, then a view three times as wide: its edges lie outside the
  // answer and are asked for again
  await page.evaluate(() => T.plotB.setXRange(904, 904.5));
  await page.waitForFunction(() => T.plotB.detailState().layer, null, { timeout: 5000 });
  const first = await page.evaluate(() => T.plotB.detailState().layer);
  assert.deepEqual([first.lo, first.hi, first.complete], [903.75, 904.75, false]);
  await page.evaluate(() => T.plotB.setXRange(903.5, 905));
  await page.waitForFunction(() => T.wide.length >= 2, null, { timeout: 5000 });
  await page.waitForFunction(() => T.plotB.detailState().layer.lo < 903.5, null, { timeout: 5000 });
  const b = await page.evaluate(() => ({ wide: T.wide, layer: T.plotB.detailState().layer }));
  assert.deepEqual(b.wide[1].slice(0, 2), [902.75, 905.75], 'asked for the wider view');
  // inside a cut-down answer asked for a view not much wider: nothing more
  await page.evaluate(() => T.plotB.setXRange(903.6, 904.9));
  await page.waitForTimeout(400);
  assert.equal(await page.evaluate(() => T.wide.length), 2, 'nothing asked inside an answer for a view at most 2.5 times as wide');
  await noProblems(t);
  await t.close();
});

test('zoomed spectrum: where the answer meets the series, the gaps of both are kept (a line never crosses empty m/z)', async () => {
  const t = await open('unit');
  const r = await t.page.evaluate(async () => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const d = document.createElement('div'); root.appendChild(d);
    // three measured stretches with empty m/z between (900 .. 900.5 and 902.6 .. 903); the series
    // keeps every 10th point and lists the steps that cross the empty stretches
    const segs = [[830, 900], [900.5, 902.6], [903, 1000]];
    const X = [], Y = [], seg = [], keep = [];
    segs.forEach((s, si) => {
      const n = Math.round((s[1] - s[0]) / 0.01);
      for (let i = 0; i <= n; i++) { X.push(Math.round((s[0] + i * 0.01) * 1e6) / 1e6); Y.push(100 + 50 * Math.sin(X.length / 5)); seg.push(si); keep.push(i % 10 === 0 || i === n); }
    });
    const bi = X.map((_, i) => i).filter((i) => keep[i]);
    const bgaps = []; for (let k = 0; k + 1 < bi.length; k++) if (seg[bi[k]] !== seg[bi[k + 1]]) bgaps.push(k);
    const calls = [];
    const plot = P.create(d, { id: 'spectrum', title: '谱', x: { label: 'm/z', digits: 4 },
      series: [P.spectrumSeries('质谱', bi.map((i) => X[i]), bi.map((i) => Y[i]), 'profile', { gaps: bgaps })],
      detail: { full: [], bounds: [830, 1000], fetch: (lo, hi) => {
        calls.push([lo, hi]);
        const idx = X.map((_, i) => i).filter((i) => X[i] >= lo && X[i] <= hi);
        const g = []; for (let k = 0; k + 1 < idx.length; k++) if (seg[idx[k]] !== seg[idx[k + 1]]) g.push(k);
        return Promise.resolve({ mz: Float64Array.from(idx.map((i) => X[i])), y: Float64Array.from(idx.map((i) => Y[i])), gaps: Int32Array.from(g), complete: true, points: idx.length });
      } } });
    // the view and half its width either side, widened to the series' points: from its first point
    // after the first empty stretch to its last before the second, so that the steps where the answer
    // meets the series are the steps across empty m/z
    plot.setXRange(901.05, 902.05);
    for (let k = 0; k < 60 && !plot.detailState().layer; k++) await new Promise((res) => setTimeout(res, 50));
    const xs = plot.table[0], ys = plot.table[1], empty = [[900, 900.5], [902.6, 903]];
    const crossing = [];
    for (let k = 0; k + 1 < xs.length; k++) {
      empty.forEach((g) => { if (xs[k] <= g[0] + 1e-9 && xs[k + 1] >= g[1] - 1e-9) crossing.push([xs[k], xs[k + 1]]); });
    }
    return { calls, layer: plot.detailState().layer, crossing,
             zeros: empty.map((g) => xs.filter((x, i) => ys[i] === 0 && x > g[0] && x < g[1]).length) };
  });
  assert.deepEqual(r.calls, [[900.5, 902.6]], 'the answer starts and ends on the series\' points next to the empty stretches');
  assert.equal(r.layer.complete, true);
  assert.deepEqual(r.crossing, [], 'no step of the line crosses an empty stretch');
  assert.deepEqual(r.zeros, [2, 2], 'the line goes down to zero at both ends of each empty stretch');
  await noProblems(t);
  await t.close();
});

test('zoomed spectrum: a view holding no point or one point of a cut-down stretch asks for more, and so do sparse points beside a dense cluster; a view drawn from enough points does not', async () => {
  const t = await open('unit');
  const r = await t.page.evaluate(async () => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const sleep = (ms) => new Promise((res) => setTimeout(res, ms));
    // the whole average: a point every 0.001 m/z from 1000 to 1100
    const X = [], Y = [];
    for (let i = 0; i <= 100000; i++) { X.push(1000 + i * 0.001); Y.push(1000 + 900 * Math.sin(i / 7)); }
    const answer = (lo, hi) => {
      const i0 = Math.max(0, Math.ceil((lo - 1000) / 0.001 - 1e-6)), i1 = Math.min(X.length - 1, Math.floor((hi - 1000) / 0.001 + 1e-6));
      const mz = X.slice(i0, i1 + 1), y = Y.slice(i0, i1 + 1);
      return Promise.resolve({ mz, y, gaps: [], complete: true, points: mz.length });
    };
    // a fresh 900 px plot of the series (bx, by), zoomed to [a, b]: the number of fetches
    async function zoom(bx, by, gaps, a, b) {
      const d = document.createElement('div'); d.style.width = '900px'; root.appendChild(d);
      const calls = [];
      const plot = P.create(d, { id: 'spectrum', title: '谱', x: { label: 'm/z', digits: 4 },
        series: [P.spectrumSeries('质谱', bx, by, 'profile', { gaps })],
        detail: { full: [], bounds: [1000, 1100], fetch: (lo, hi) => { calls.push([lo, hi]); return answer(lo, hi); } } });
      await sleep(50);
      plot.setXRange(a, b);
      await sleep(450);
      const out = { calls: calls.length, inView: bx.filter((x) => x >= a && x <= b).length, pxPerUnit: plot.u.bbox.width / (window.devicePixelRatio || 1) / (b - a) };
      plot.destroy(); d.remove();
      return out;
    }
    const pick = (keep) => [X.filter((_, i) => keep(i)), Y.filter((_, i) => keep(i))];
    // cut down to every 400th point (0.4 m/z apart), no step listed as a gap
    const [cx, cy] = pick((i) => i % 400 === 0);
    const out = {};
    out.none = await zoom(cx, cy, [], 1050.05, 1050.3);
    out.one = await zoom(cx, cy, [], 1050.3, 1050.5);
    // every point: a view drawn from several points per pixel asks for nothing
    out.dense = await zoom(X, Y, [], 1050, 1055);
    // a dense cluster (1000 .. 1010) and points 1 m/z or 2.5 m/z apart after it, one view over both
    for (const step of [1, 2.5]) {
      const bx = [], by = [];
      for (let i = 0; i <= 10000; i += 4) { bx.push(X[i]); by.push(Y[i]); }
      for (let k = 1; 1010 + k * step <= 1100; k++) { bx.push(1010 + k * step); by.push(300); }
      out['cluster' + String(step).replace('.', '_')] = await zoom(bx, by, [], 1000, 1099);
    }
    // a thresholded average (peaks 0.25 m/z apart, each measured over 0.12 m/z, nothing measured
    // between) cut down as the result is (of each 40 points the lowest and the highest) with each
    // kept step that crosses unmeasured m/z listed as a gap, as the result lists it: such a step
    // can still have measured points left out
    const TX = [], TY = [], piece = [];
    for (let p = 0; p < 400; p++) {
      for (let k = -15; k <= 15; k++) { TX.push(1000.5 + p * 0.25 + k * 0.004); TY.push(5000 * Math.exp(-0.5 * Math.pow(k / 5, 2)) * (1 + (p % 3))); piece.push(p); }
    }
    const kept = [];
    for (let b0 = 0; b0 < TX.length; b0 += 40) {
      let lo = b0, hi = b0;
      for (let i = b0; i < Math.min(TX.length, b0 + 40); i++) { if (TY[i] < TY[lo]) lo = i; if (TY[i] > TY[hi]) hi = i; }
      if (lo !== hi) kept.push(Math.min(lo, hi), Math.max(lo, hi)); else kept.push(lo);
    }
    const tgaps = [];
    for (let k = 0; k + 1 < kept.length; k++) if (piece[kept[k]] !== piece[kept[k + 1]]) tgaps.push(k);
    // a listed step with a measured peak top left out inside it
    let at = -1;
    for (const k of tgaps) {
      const a = kept[k], b = kept[k + 1];
      let top = 0;
      for (let i = a + 1; i < b; i++) top = Math.max(top, TY[i]);
      if (top > 2000 && TX[b] - TX[a] > 0.2) { at = k; break; }
    }
    const ta = TX[kept[at]], tb = TX[kept[at + 1]];
    const tcalls = [];
    {
      const d = document.createElement('div'); d.style.width = '900px'; root.appendChild(d);
      const plot = P.create(d, { id: 'spectrum', title: '谱', x: { label: 'm/z', digits: 4 },
        series: [P.spectrumSeries('质谱', kept.map((i) => TX[i]), kept.map((i) => TY[i]), 'profile', { gaps: tgaps })],
        detail: { full: [], bounds: [1000, 1100], fetch: (lo, hi) => { tcalls.push([lo, hi]); return new Promise(() => {}); } } });
      await sleep(50);
      plot.setXRange(ta + 0.25 * (tb - ta), ta + 0.75 * (tb - ta));
      await sleep(450);
      plot.destroy(); d.remove();
    }
    let hidden = 0;
    for (let i = 0; i < TX.length; i++) if (TX[i] > ta + 0.25 * (tb - ta) && TX[i] < ta + 0.75 * (tb - ta) && TY[i] > 0) hidden++;
    out.listedGap = { found: at >= 0, calls: tcalls.length, hidden };
    return out;
  });
  assert.equal(r.none.inView, 0);
  assert.equal(r.none.calls, 1, 'no point of the cut-down stretch in view: asked for');
  assert.equal(r.one.inView, 1);
  assert.equal(r.one.calls, 1, 'one point in view: asked for');
  assert.ok(r.dense.inView / (r.dense.pxPerUnit * 5) > 2, `every point, more than 2 per pixel (${r.dense.inView} points)`);
  assert.equal(r.dense.calls, 0, 'drawn from enough points: nothing asked');
  assert.ok(r.cluster1.pxPerUnit * 1 < 16 && r.cluster1.pxPerUnit * 1 > 4, `points about 8 px apart (${r.cluster1.pxPerUnit.toFixed(1)} px)`);
  assert.equal(r.cluster1.calls, 1, 'a stretch of 16 px drawn from 2 points beside a dense cluster: asked for');
  assert.ok(r.cluster2_5.pxPerUnit * 2.5 > 16, 'points more than 16 px apart');
  assert.equal(r.cluster2_5.calls, 1, 'lone points beside a dense cluster: asked for');
  assert.ok(r.listedGap.found && r.listedGap.hidden > 5, 'a listed step with measured points left out inside it');
  assert.equal(r.listedGap.calls, 1, 'a view inside a step listed as a gap of a cut-down stretch is asked for');
  await noProblems(t);
  await t.close();
});

test('zoomed spectrum: inside a cut-down answer asked for a view at most 2.5 times as wide nothing more is asked though its points are sparse; a narrower view asks', async () => {
  const t = await open('unit');
  const page = t.page;
  await page.evaluate(() => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const d = document.createElement('div'); root.appendChild(d);
    const bx = [], by = [];
    for (let i = 0; i <= 200; i++) { bx.push(900 + i * 0.05); by.push(1000 + 900 * Math.sin(i / 3)); }
    const T = window.T = { calls: [] };
    // a cut-down answer: a point every 0.01 m/z (of ten times as many)
    T.plot = P.create(d, { id: 'spectrum', title: '谱', x: { label: 'm/z', digits: 4 },
      series: [P.spectrumSeries('质谱', bx, by, 'profile', { gaps: [] })],
      detail: { full: [], bounds: [900, 910], fetch: (lo, hi) => {
        T.calls.push([lo, hi]);
        const mz = [], y = [];
        for (let x = lo; x <= hi + 1e-9; x += 0.01) { mz.push(x); y.push(500); }
        return Promise.resolve({ mz, y, gaps: [], complete: false, points: 10 * mz.length });
      } } });
    T.perPx = (a, b) => T.plot.table[0].filter((x) => x >= a && x <= b).length / (T.plot.u.bbox.width / (window.devicePixelRatio || 1));
  });
  await page.evaluate(() => T.plot.setXRange(904, 905));
  await page.waitForFunction(() => T.plot.detailState().layer, null, { timeout: 5000 });
  const l = await page.evaluate(() => T.plot.detailState().layer);
  assert.equal(l.complete, false);
  const w = l.hi - l.lo, c = (l.lo + l.hi) / 2;
  // 2.25 times narrower than the answer
  const b = [c - w / 2.25 / 2, c + w / 2.25 / 2];
  await page.evaluate((v) => T.plot.setXRange(v[0], v[1]), b);
  await page.waitForTimeout(450);
  assert.ok(await page.evaluate((v) => T.perPx(v[0], v[1]), b) < 2, 'the answer\'s points in view lie less than 2 per pixel');
  assert.equal(await page.evaluate(() => T.calls.length), 1, 'nothing asked for a view at most 2.5 times narrower than the answer');
  // 3 times narrower
  await page.evaluate((v) => T.plot.setXRange(v[0], v[1]), [c - w / 6, c + w / 6]);
  await page.waitForFunction(() => T.calls.length >= 2, null, { timeout: 5000 });
  await noProblems(t);
  await t.close();
});

test('zoomed spectrum: a plot made wider looks again at the view it shows', async () => {
  const t = await open('unit');
  const page = t.page;
  await page.evaluate(async () => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const d = document.createElement('div'); d.style.width = '600px'; root.appendChild(d);
    // the series: a point every 0.025 m/z
    const bx = [], by = [];
    for (let i = 0; i <= 4000; i++) { bx.push(1000 + i * 0.025); by.push(1000 + 900 * Math.sin(i / 7)); }
    const T = window.T = { d, calls: [] };
    T.plot = P.create(d, { id: 'spectrum', title: '谱', x: { label: 'm/z', digits: 4 },
      series: [P.spectrumSeries('质谱', bx, by, 'profile', { gaps: [] })],
      detail: { full: [], bounds: [1000, 1100], fetch: (lo, hi, maxPoints) => { T.calls.push({ lo, hi, maxPoints }); return new Promise(() => {}); } } });
    await new Promise((res) => setTimeout(res, 50));
    // 2.5 points per pixel at this width
    const cssW = T.plot.u.bbox.width / (window.devicePixelRatio || 1);
    T.view = [1020, 1020 + 2.5 * cssW * 0.025];
    T.plot.setXRange(T.view[0], T.view[1]);
  });
  await page.waitForTimeout(450);
  assert.equal(await page.evaluate(() => T.calls.length), 0, 'enough points at 600 px');
  await page.evaluate(() => { T.d.style.width = '1300px'; });
  await page.waitForFunction(() => T.calls.length >= 1, null, { timeout: 5000 });
  const r = await page.evaluate(() => ({ c: T.calls[0], cssW: T.plot.u.bbox.width / (window.devicePixelRatio || 1), x: T.plot.getXRange(), view: T.view,
                                         want: Math.min(60000, Math.max(4000, Math.ceil(8 * T.plot.u.bbox.width))) }));
  assert.ok(r.cssW > 1100);
  assert.equal(r.c.maxPoints, r.want, 'points for the new width');
  assert.deepEqual(r.x, r.view, 'the view stays');
  await noProblems(t);
  await t.close();
});

test('spectrum dots: none on points crowded on narrow peaks, one on each point of a peak drawn from a few; none on stretches cut down', async () => {
  const t = await open('unit');
  const r = await t.page.evaluate(async () => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const box = () => { const d = document.createElement('div'); d.style.width = '700px'; root.appendChild(d); return d; };
    const settle = () => new Promise((res) => setTimeout(res, 80));
    // one scan as an Orbitrap records it: 8 isotope peaks 0.2 m/z apart, 10 points each 0.0059 apart,
    // the empty stretches between them left out
    const mz = [], y = [];
    for (let p = 0; p < 8; p++) {
      const c = 1355 + p * 0.2;
      for (let k = -5; k < 5; k++) { const x = c + k * 0.0059; mz.push(x); y.push(1000 * Math.exp(-0.5 * Math.pow((x - c) / 0.0098, 2)) * (1 - p * 0.1)); }
    }
    const scan = P.create(box(), { id: 'spectrum', title: '单次扫描', x: { label: 'm/z', digits: 4 }, series: [P.spectrumSeries('单次扫描', mz, y, 'profile')] });
    await settle();
    scan.setXRange(1346, 1366);   // 20 m/z: each peak is about 2 px wide
    await settle();
    const crowded = scan.markerIndices(1);
    scan.setXRange(1355.15, 1355.45);   // one peak and a half: about 13 px between its points
    await settle();
    const few = scan.markerIndices(1) || [];
    const wantFew = [];
    scan.table[0].forEach((x, i) => { if (x >= 1355.15 && x <= 1355.45 && (!scan.spec.series[0].real || scan.spec.series[0].real[i])) wantFew.push(i); });
    // a series cut down outside [1000, 1001] and nothing to fetch from: dots only inside that range
    const X = [], Y = [];
    for (let i = 0; i < 3000; i++) { X.push(999 + i * 0.001); Y.push(100 + 50 * Math.sin(i / 3)); }
    const keep = X.map((x, i) => (x >= 1000 && x <= 1001) || i % 20 === 0);
    const cut = P.create(box(), { id: 'spectrum', title: '谱', x: { label: 'm/z', digits: 4 },
      series: [P.spectrumSeries('质谱', X.filter((_, i) => keep[i]), Y.filter((_, i) => keep[i]), 'profile', { gaps: [] })],
      detail: { full: [[1000, 1001]], bounds: [999, 1002], fetch: () => Promise.resolve(null) } });
    await settle();
    cut.setXRange(999.95, 1000.05);   // about 7 px between the points inside
    for (let k = 0; k < 40 && !cut.detailState().unavailable; k++) await new Promise((res) => setTimeout(res, 50));
    const xs = cut.table[0], dots = (cut.markerIndices(1) || []).map((i) => xs[i]);
    return { crowded, few, wantFew, dotsOutside: dots.filter((x) => x < 1000).length, dotsInside: dots.filter((x) => x >= 1000).length,
             outside: xs.filter((x) => x >= 999.95 && x < 1000).length,
             inside: xs.filter((x) => x >= 1000 && x <= 1000.05).length, unavailable: cut.detailState().unavailable };
  });
  assert.equal(r.crowded, null, 'no dots where the points of a peak lie under 4 px apart');
  assert.ok(r.wantFew.length >= 10);
  assert.deepEqual(r.few, r.wantFew, 'a dot on each data point when they lie far apart');
  assert.equal(r.unavailable, 'none');
  assert.ok(r.outside >= 2, 'points of the cut-down stretch in view');
  assert.equal(r.dotsOutside, 0, 'no dots on the points kept of a cut-down stretch');
  assert.equal(r.dotsInside, r.inside, 'dots on every point where the series holds them all');
  await noProblems(t);
  await t.close();
});

// two animation frames: a y scale set by the plots is applied asynchronously
async function frames(page) { await page.evaluate(() => new Promise((res) => requestAnimationFrame(() => requestAnimationFrame(res)))); }

test('relative y axis: per-cent ticks of the highest point in view, 「100 % = …」 at the top right, the tooltip per cent; CSV and SVG keep the data', async () => {
  const t = await open('unit');
  const page = t.page;
  await page.evaluate(() => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const d = document.createElement('div'); root.appendChild(d);
    const texts = [];
    const fill = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (s) { texts.push(String(s)); return fill.apply(this, arguments); };
    const xs = [], ys = [];
    for (let i = 0; i <= 2000; i++) { const x = 500 + i * 0.5; xs.push(x); ys.push(1000 * Math.exp(-((x - 900) ** 2) / 50) + 250 * Math.exp(-((x - 1200) ** 2) / 50) + 5); }
    window.T = { xs, ys, texts, plot: P.create(d, { id: 'spectrum', title: '谱', x: { label: 'm/z' }, y: { label: '强度', relative: true },
                                                     series: [{ label: '质谱', x: xs, y: ys }] }) };
  });
  await frames(page);
  const read = () => page.evaluate(() => {
    const p = T.plot, u = p.u, r = p.getXRange();
    let max = 0;
    T.xs.forEach((x, i) => { if (x >= r[0] && x <= r[1] && T.ys[i] > max) max = T.ys[i]; });
    const lab = p.yRefLabel(), want = lab && lab.text;
    const svg = LCMS.ui.plotexport.plotToSVG(p);
    const csv = LCMS.ui.plotexport.plotToCSV(p).replace(/^﻿/, '').split('\r\n').filter(Boolean);
    const rows = csv.slice(1).map((l) => l.split(',').map(Number));
    const inView = T.xs.map((x, i) => [x, T.ys[i]]).filter((xy) => xy[0] >= r[0] && xy[0] <= r[1]);
    return { values: u.axes[1]._values.slice(), splits: u.axes[1]._splits.slice(), yRef: p.yRef(), vis: p.visibleMax(), max, top: u.scales.y.max,
             want, fmt: '100 % = ' + LCMS.ui.plots.fmtRef(p.yRef()), drawn: T.texts.includes(want), svgRef: svg.includes('class="yref"') && svg.includes(want.replace(/ /g, ' ')),
             svgTitle: svg.includes('相对强度'), svgTicks: (svg.match(/>100<\/text>/g) || []).length,
             csvHead: csv[0], csvOk: rows.length === inView.length && rows.every((row, i) => row[0] === inView[i][0] && row[1] === inView[i][1]) };
  });
  const a = await read();
  assert.ok(a.values.length >= 3, `ticks ${a.values}`);
  assert.ok(a.values.every((v) => /^\d+$/.test(v) && +v <= 100), `per-cent integers up to 100: ${a.values}`);
  assert.equal(a.values[0], '0');
  assert.equal(a.values[a.values.length - 1], '100', 'the top tick is 100 % (the axis reaches above the highest point)');
  assert.equal(a.yRef, a.vis, 'yRef is the highest point in view');
  assert.ok(Math.abs(a.yRef - a.max) < 1e-9 * a.max, `yRef ${a.yRef} vs max ${a.max}`);
  assert.ok(Math.abs(a.splits[a.splits.length - 1] - a.yRef) < 1e-9 * a.yRef, 'the 100 % tick sits at the highest point');
  assert.ok(a.top > a.yRef, 'room above 100 %');
  assert.equal(a.want, a.fmt, 'the label is 「100 % = 」 and the value to 3 significant digits');
  assert.ok(a.drawn, `「${a.want}」 drawn on the canvas`);
  assert.ok(a.svgRef, 'the SVG has the 100 % value');
  assert.ok(a.svgTitle, 'the SVG y title is 相对强度');
  assert.ok(a.svgTicks >= 1, 'the SVG ticks are per cent');
  assert.ok(/强度/.test(a.csvHead) && !/相对|%/.test(a.csvHead), `CSV header names the data: ${a.csvHead}`);
  assert.ok(a.csvOk, 'CSV holds the data as given');

  // the tooltip adds the per cent
  const box = await overBox(page, '#unit-root .lp-plot');
  await page.mouse.move(box.x + box.width * 0.4, box.y + box.height * 0.5);
  await page.waitForFunction(() => { const e = document.querySelector('#unit-root .lp-tip'); return e && getComputedStyle(e).display !== 'none'; }, null, { timeout: 5000 });
  const tip = await page.evaluate(() => document.querySelector('#unit-root .lp-tip').textContent);
  assert.ok(/（\d+(\.\d)? %）/.test(tip), `tooltip per cent: ${tip}`);
  await page.mouse.move(0, 0);

  // a zoom on the smaller peak: 100 % stands for its height
  await page.evaluate(() => T.plot.setXRange(1150, 1250));
  await frames(page);
  const b = await read();
  assert.ok(b.yRef < a.yRef / 2, `yRef follows the view: ${a.yRef} -> ${b.yRef}`);
  assert.ok(Math.abs(b.yRef - b.max) < 1e-9 * b.max);
  assert.ok(b.drawn, `「${b.want}」 drawn after the zoom`);
  assert.equal(b.values[b.values.length - 1], '100');
  assert.ok(b.csvOk, 'CSV in the zoomed view holds the data as given');
  await noProblems(t);
  await t.close();
});

test('shared y axis: the plots of a key take 0 to 1.16 x the highest point in view among them, in a pass that settles; without it each its own range', async () => {
  const t = await open('unit');
  const page = t.page;
  await page.evaluate(() => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const xs = Array.from({ length: 1001 }, (_, i) => i * 0.1);
    const peak = (h, c) => xs.map((x) => 1 + h * Math.exp(-((x - c) ** 2) / 2));
    const ys = [peak(100, 30), peak(300, 60), peak(50, 30)];
    window.T = { calls: 0, ys, plots: ys.map((y, i) => {
      const d = document.createElement('div'); root.appendChild(d);
      const p = P.create(d, { id: 'spectrum', title: '谱 ' + (i + 1), x: { label: 'm/z' }, y: { label: '强度', shared: 'cmp' }, syncKey: 'cmp-x',
                              series: [{ label: '质谱', x: xs, y }] });
      return p;
    }) };
    T.count = () => T.plots.forEach((p) => {
      const set = p.u.setScale;
      p.u.setScale = function (k) { if (k === 'y') T.calls++; return set.apply(this, arguments); };
    });
    T.read = () => T.plots.map((p) => ({ top: p.u.scales.y.max, vis: p.visibleMax(), min: p.u.scales.y.min }));
  });
  await frames(page);
  const full = await page.evaluate(() => T.read());
  const top0 = 1.16 * Math.max(...full.map((r) => r.vis));
  full.forEach((r, i) => assert.ok(Math.abs(r.top - top0) < 1e-9 * top0 && r.min === 0, `plot ${i + 1}: top ${r.top} vs ${top0}`));
  assert.ok(Math.abs(full[1].vis - 301) < 1e-6);

  await page.evaluate(() => { T.count(); T.plots[0].setXRange(20, 40); });
  await frames(page);
  const z = await page.evaluate(() => ({ r: T.read(), calls: T.calls }));
  const top1 = 1.16 * Math.max(...z.r.map((r) => r.vis));
  assert.ok(Math.abs(top1 - 1.16 * 101) < 1e-6, `the highest point in view among them: ${top1 / 1.16}`);
  z.r.forEach((r, i) => assert.ok(Math.abs(r.top - top1) < 1e-9 * top1, `plot ${i + 1} after the linked zoom: top ${r.top} vs ${top1}`));
  assert.ok(z.calls <= 2 * 3, `y set ${z.calls} times for 3 plots (the pass settles)`);
  await page.waitForTimeout(200);
  assert.equal(await page.evaluate(() => T.calls), z.calls, 'nothing more is set later');

  // back to an own axis: each plot 0 to its own highest point in view and 6 % above
  await page.evaluate(() => T.plots.forEach((p) => p.update({ y: { label: '强度' } })));
  await frames(page);
  const own = await page.evaluate(() => T.read());
  own.forEach((r, i) => assert.ok(Math.abs(r.top - 1.06 * r.vis) < 1e-9 * r.top, `plot ${i + 1} own range: ${r.top} vs ${1.06 * r.vis}`));
  assert.ok(own[0].top !== own[2].top, 'the ranges differ again');
  await noProblems(t);
  await t.close();
});

test('groupReset: 重置缩放 and a double-click take the group to the union of its members\' full ranges; a member made with another syncKey leaves the group', async () => {
  const t = await open('unit');
  const page = t.page;
  await page.evaluate(() => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const line = (a, b) => { const x = [], y = []; for (let v = a; v <= b + 1e-9; v += 0.5) { x.push(v); y.push(10 + Math.sin(v)); } return [{ label: '质谱', x, y }]; };
    const mk = (title, series, extra) => {
      const d = document.createElement('div'); root.appendChild(d);
      return P.create(d, Object.assign({ id: 'spectrum', title, x: { label: 'm/z' }, syncKey: 'grp', groupReset: true, series }, extra || {}));
    };
    window.T = {
      a: mk('甲', line(100, 200)), b: mk('乙', line(150, 300)),
      c: mk('丙', line(0, 1000), { groupReset: false }),   // follows the group, not counted in the union
      d: mk('丁', []),                                     // no data: not counted
    };
    T.ranges = () => ['a', 'b', 'c', 'd'].map((k) => T[k].getXRange());
  });
  await frames(page);
  const members = await page.evaluate(() => ({ group: LCMS.ui.plots.groupOf(T.a).length, byKey: LCMS.ui.plots.groupMembers('grp').length, none: LCMS.ui.plots.groupMembers('').length }));
  assert.deepEqual(members, { group: 4, byKey: 4, none: 0 });

  await page.evaluate(() => T.a.setXRange(160, 170));
  await frames(page);
  assert.deepEqual(await page.evaluate(() => T.ranges()), [[160, 170], [160, 170], [160, 170], [160, 170]], 'a zoom moves the whole group');
  await page.evaluate(() => T.b.resetZoom());
  await frames(page);
  let r = await page.evaluate(() => T.ranges());
  r.forEach((x, i) => assert.deepEqual(x, [100, 300], `plot ${i + 1} at the union after 重置缩放`));

  await page.evaluate(() => T.a.setXRange(120, 130));
  await frames(page);
  const box = await overBox(page, '#unit-root > div:nth-child(2) .lp-plot');
  await page.mouse.dblclick(box.x + box.width * 0.5, box.y + box.height * 0.5);
  await page.waitForFunction(() => T.a.getXRange()[0] === 100, null, { timeout: 5000 });
  r = await page.evaluate(() => T.ranges());
  r.forEach((x, i) => assert.deepEqual(x, [100, 300], `plot ${i + 1} at the union after a double-click`));

  // made again with another key: out of the group
  await page.evaluate(() => { T.c.update({ syncKey: 'alone' }); T.c.setXRange(400, 500); });
  await frames(page);
  const out = await page.evaluate(() => ({ byKey: LCMS.ui.plots.groupMembers('grp').length, inGroup: LCMS.ui.plots.groupOf(T.a).includes(T.c), a: T.a.getXRange(), c: T.c.getXRange() }));
  assert.equal(out.byKey, 3);
  assert.equal(out.inGroup, false);
  assert.deepEqual(out.a, [100, 300], 'a zoom of a plot that left the group does not move the group');
  assert.deepEqual(out.c, [400, 500]);
  await noProblems(t);
  await t.close();
});

test('menuButton: a menu under the button, opened and used by mouse and keys, closed by Escape, Tab and a click elsewhere', async () => {
  const t = await open('unit');
  const page = t.page;
  await page.evaluate(() => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    window.T = { ran: [] };
    const mk = (style) => {
      const host = document.createElement('div');
      host.style.cssText = style;
      root.appendChild(host);
      const btn = P.menuButton('导出 ▾', '导出这些图', [
        { label: '第一项', title: '甲', kind: 'a', run: () => T.ran.push('a') },
        { label: '第二项（较长的文字）', title: '乙', kind: 'b', run: () => T.ran.push('b') },
        { label: '第三项', title: '丙', kind: 'c', run: () => T.ran.push('c') },
      ], { 'data-tool': 'menu-test' }, { menuLabel: '导出的格式' });
      host.appendChild(btn);
      return btn;
    };
    T.right = mk('display:flex;justify-content:flex-end;padding:4px');
    T.left = mk('display:flex;justify-content:flex-start;padding:0;margin-left:-4px');
    T.state = (btn) => {
      const m = btn.parentNode.querySelector('.lp-menu[role="menu"]');
      const f = document.activeElement;
      return { open: !!m, expanded: btn.getAttribute('aria-expanded'), label: m && m.getAttribute('aria-label'),
               focus: f === btn ? 'button' : f && f.getAttribute('data-export'),
               items: m ? Array.from(m.children).map((c) => c.getAttribute('role') + ':' + c.getAttribute('data-export')) : [],
               box: m && m.getBoundingClientRect().toJSON(), btn: btn.getBoundingClientRect().toJSON() };
    };
  });
  const R = '#unit-root > div:nth-child(1) [data-tool="menu-test"]', L = '#unit-root > div:nth-child(2) [data-tool="menu-test"]';
  const state = (which) => page.evaluate((w) => T.state(T[w]), which);

  await page.click(R);
  let s = await state('right');
  assert.equal(s.open, true);
  assert.equal(s.expanded, 'true');
  assert.equal(s.label, '导出的格式');
  assert.deepEqual(s.items, ['menuitem:a', 'menuitem:b', 'menuitem:c']);
  assert.equal(s.focus, 'a', 'the first item has the focus');
  assert.ok(Math.abs(s.box.top - s.btn.bottom) <= 2, `under the button: menu top ${s.box.top}, button bottom ${s.btn.bottom}`);
  assert.ok(Math.abs(s.box.right - s.btn.right) <= 1, 'right-aligned with the button');
  await page.keyboard.press('ArrowDown');
  assert.equal((await state('right')).focus, 'b');
  await page.keyboard.press('End');
  assert.equal((await state('right')).focus, 'c');
  await page.keyboard.press('ArrowDown');
  assert.equal((await state('right')).focus, 'a', 'wraps round');
  await page.keyboard.press('Escape');
  s = await state('right');
  assert.equal(s.open, false);
  assert.equal(s.expanded, 'false');
  assert.equal(s.focus, 'button', 'Escape gives the focus back to the button');
  await page.keyboard.press('ArrowUp');
  assert.equal((await state('right')).focus, 'c', 'ArrowUp opens on the last item');
  await page.keyboard.press('Enter');
  s = await state('right');
  assert.equal(s.open, false);
  assert.equal(s.focus, 'button');
  assert.deepEqual(await page.evaluate(() => T.ran), ['c']);
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Tab');
  assert.equal((await state('right')).open, false, 'Tab closes');

  // mouse: an item runs once; a click elsewhere closes without running
  await page.click(R);
  await page.click(`#unit-root > div:nth-child(1) [data-export="b"]`);
  assert.deepEqual(await page.evaluate(() => T.ran), ['c', 'b']);
  await page.click(R);
  await page.mouse.click(5, 700);
  s = await state('right');
  assert.equal(s.open, false);
  assert.deepEqual(await page.evaluate(() => T.ran), ['c', 'b']);
  await page.click(R);
  await page.click(R);
  assert.equal((await state('right')).open, false, 'a second click on the button closes');

  // a button at the left edge: the menu opens to the right, inside the window
  await page.click(L);
  s = await state('left');
  assert.equal(s.open, true);
  assert.ok(s.box.left >= 0 && Math.abs(s.box.left - s.btn.left) <= 1, `left-aligned with the button: ${s.box.left} vs ${s.btn.left}`);
  await page.keyboard.press('Escape');
  await noProblems(t);
  await t.close();
});

test('stacked export: one SVG of several spectra (own clip ids, one m/z title when the axes are linked), a PNG, one CSV of every panel\'s points', async () => {
  const t = await open('unit');
  const page = t.page;
  await page.evaluate(async () => {
    const P = LCMS.ui.plots, root = document.getElementById('unit-root');
    const mkSeries = (shift, h) => {
      const x = [], y = [];
      for (let i = 0; i < 6000; i++) { x.push(900 + i * 0.05); y.push(h * (1 + Math.sin((i + shift) / 15))); }
      return { x, y };
    };
    const one = mkSeries(0, 100), two = mkSeries(40, 2000);
    window.T = { calls: [] };
    const box = () => { const d = document.createElement('div'); root.appendChild(d); return d; };
    // the first panel draws every 10th point and has more for a zoomed view
    const bx = one.x.filter((_, i) => i % 10 === 0), by = one.y.filter((_, i) => i % 10 === 0);
    T.full = one;
    T.a = P.create(box(), { id: 'spectrum', title: '谱 1', x: { label: 'm/z' }, y: { label: '强度', relative: true }, syncKey: 'stk',
                           series: [P.spectrumSeries('质谱', bx, by, 'profile', { gaps: [] })],
                           detail: { fetch: (lo, hi) => new Promise((res) => {
                             T.calls.push([lo, hi]);
                             const x = [], y = [];
                             one.x.forEach((v, i) => { if (v >= lo && v <= hi) { x.push(v); y.push(one.y[i]); } });
                             res({ mz: Float64Array.from(x), y: Float64Array.from(y), gaps: new Int32Array(0), complete: true, points: x.length });
                           }), full: [], bounds: [900, one.x[one.x.length - 1]] } });
    T.b = P.create(box(), { id: 'spectrum', title: '谱 2', x: { label: 'm/z' }, y: { label: '强度', relative: true }, syncKey: 'stk',
                           series: [P.spectrumSeries('质谱', two.x, two.y, 'profile', { gaps: [] })] });
    T.c = P.create(box(), { id: 'spectrum', title: '谱 3', x: { label: 'm/z' }, y: { label: '强度', relative: true }, syncKey: 'stk',
                           series: [P.spectrumSeries('质谱', [950, 1000, 1050], [5, 9, 2], 'centroid')] });
    T.entries = [{ plot: T.a, key: 1, label: '谱 1 · 扫描 #10', polarity: '负离子' },
                 { plot: T.b, key: 2, label: '谱 2 · 平均谱', polarity: '负离子' },
                 { plot: T.c, key: 3, label: '谱 3, 棒状', polarity: '正离子' }];
  });
  await page.evaluate(() => T.a.setXRange(1000, 1010));
  await page.waitForFunction(() => T.a.detailState().layer, null, { timeout: 5000 });
  await frames(page);
  const r = await page.evaluate(async () => {
    const ex = LCMS.ui.plotexport;
    const linked = ex.stackToSVG(T.entries, { title: '对比谱图', sharedX: true });
    const apart = ex.stackToSVG(T.entries, { title: '对比谱图', sharedX: false });
    const parse = (s) => { const d = new DOMParser().parseFromString(s, 'image/svg+xml'); return d.getElementsByTagName('parsererror').length; };
    const ids = (s) => (s.match(/clipPath id="([^"]+)"/g) || []).map((m) => m.slice(13, -1));
    const csv = ex.stackToCSV(T.entries);
    const lines = csv.replace(/^﻿/, '').split('\r\n').filter(Boolean);
    const per = T.entries.map((e) => ex.csvRows(e.plot));
    const rowsOf = (k) => lines.slice(1).map((l) => l.split(',')).filter((c) => c[0] === String(k));
    const png = await ex.svgToPNG(linked, 2);
    const img = await createImageBitmap(png);
    return {
      svgCount: (linked.match(/<svg[\s>]/g) || []).length, linkedIds: ids(linked), apartIds: ids(apart),
      linkedTitles: (linked.match(/>m\/z<\/text>/g) || []).length, apartTitles: (apart.match(/>m\/z<\/text>/g) || []).length,
      prolog: (linked.match(/<\?xml/g) || []).length, tokens: /var\(--|color-mix/.test(linked + apart), errors: parse(linked) + parse(apart),
      height: +/height="(\d+)"/.exec(linked)[1], apartHeight: +/height="(\d+)"/.exec(apart)[1],
      head: lines[0], rows: lines.length - 1, want: per.reduce((n, p) => n + p.length, 0),
      first: rowsOf(1).map((c) => [+c[3], +c[4]]), firstWant: per[0], label3: rowsOf(3)[0], quoted: lines.find((l) => l.startsWith('3,')),
      ranges: T.entries.map((e) => [...new Set(rowsOf(e.key).map((c) => c.slice(-2).join('|')))]),
      wantRanges: T.entries.map((e) => [e.plot.getXRange().map((v) => String(+v.toFixed(4))).join('|')]),
      // more than 12 significant digits in an m/z or intensity cell
      noisy: lines.slice(1).flatMap((l) => l.split(',').slice(-4, -2))
        .filter((v) => v.replace(/^-?0*\.?0*/, '').replace(/e.*$/, '').replace('.', '').length > 12).length,
      detailRows: T.full.x.filter((x) => x >= 1000 && x <= 1010).length,
      png: { type: png.type, w: img.width, h: img.height },
    };
  });
  assert.equal(r.svgCount, 4, 'the outer svg and one nested svg per panel');
  assert.equal(r.prolog, 1, 'one XML prolog');
  assert.deepEqual(r.linkedIds, ['s0-plotarea', 's1-plotarea', 's2-plotarea'], 'each panel its own clip id');
  assert.deepEqual(r.apartIds, r.linkedIds);
  assert.equal(r.linkedTitles, 1, 'one m/z title when the panels share the axis');
  assert.equal(r.apartTitles, 3, 'one m/z title per panel otherwise');
  assert.ok(r.apartHeight > r.height, 'panels without x labels take less room');
  assert.equal(r.tokens, false, 'no CSS variable or color-mix in the file');
  assert.equal(r.errors, 0, 'the SVG parses');
  assert.equal(r.head, '谱图编号,谱图,极性,m/z,强度,视图 m/z 起,视图 m/z 止');
  assert.equal(r.rows, r.want, 'the CSV rows are each panel\'s rows');
  assert.equal(r.first.length, r.detailRows, 'the first panel\'s rows are its fetched points in view');
  assert.deepEqual(r.first, r.firstWant.map((row) => [+row[0].toPrecision(12), +row[1].toPrecision(12)]),
                   'values as the panel holds them, to 12 significant digits');
  assert.equal(r.noisy, 0, 'no float noise (more than 12 significant digits) in the file');
  assert.deepEqual(r.ranges, r.wantRanges, 'each row names the m/z range in view of its panel');
  assert.match(r.quoted, /^3,"谱 3, 棒状",正离子,1000,9,/, 'a label with a comma is quoted; the polarity as given');
  assert.equal(r.png.type, 'image/png');
  assert.equal(r.png.w, 2 * Math.round(r.png.w / 2));
  assert.ok(r.png.h >= 2 * r.height - 2, `the PNG at twice the size: ${r.png.h} for ${r.height}`);

  // saved through the page's save function, file name from fileBase, one bus event
  const saved = await page.evaluate(async () => {
    const ev = [];
    LCMS.bus.on('plot:exported', (e) => ev.push(e));
    await LCMS.ui.plotexport.saveStack(T.entries, 'csv', { fileBase: 'run 1/对比' });
    await LCMS.ui.plotexport.saveStack(T.entries, 'svg', { fileBase: 'run 1/对比', title: '对比谱图', sharedX: true });
    await LCMS.ui.plotexport.saveStack(T.entries, 'png', { fileBase: 'run 1/对比', sharedX: true });
    return { ev, files: HARNESS.saved.slice(-3).map((s) => [s.filename, s.mime, s.size > 0]) };
  });
  assert.deepEqual(saved.files, [['run_1_对比.csv', 'text/csv', true], ['run_1_对比.svg', 'image/svg+xml', true], ['run_1_对比.png', 'image/png', true]]);
  assert.deepEqual(saved.ev.map((e) => [e.kind, e.plot, e.filename]),
                   [['csv', 'spectrum-stack', 'run_1_对比.csv'], ['svg', 'spectrum-stack', 'run_1_对比.svg'], ['png', 'spectrum-stack', 'run_1_对比.png']]);
  await noProblems(t);
  await t.close();
});

// ------------------------------------------------------------------ pinned spectra (free viewer)
const LIVE = '#viewer-root .lp-plot[data-plot="spectrum"]';
const PINS = '#viewer-root .lp-plot[data-plot="spectrum-pin"]';
const BAR = '#viewer-root .vw-pins[data-ctl="pins"]';
const TIC = '#viewer-root .lp-plot[data-plot="tic"]';
const LIVE_CHANNEL = /^viewer-(spectrum|live-detail)$/;
// the viewer with the synthetic run, its first spectrum drawn; V.* helpers in the page
async function openViewer(extra = '') {
  const t = await open('viewer', extra);
  await t.page.waitForFunction(() => { const p = LCMS.ui.viewer.plots().spectrum; return p && p.table[0].length > 0; }, null, { timeout: 15000 });
  await t.page.evaluate(() => {
    const v = LCMS.ui.viewer;
    const before = (a, b) => (a.el.compareDocumentPosition(b.el) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);
    window.V = {
      live: () => v.plots().spectrum,
      // the pinned panels top to bottom with their definitions
      pins: () => { const pp = v.pinPlots(); return v.pins().filter((d) => pp[d.id]).map((d) => ({ d, p: pp[d.id] })).sort((a, b) => before(a.p, b.p)); },
      all: () => [V.live()].concat(V.pins().map((o) => o.p)),
      range: (p) => p.getXRange().slice(),
      cat: (k) => LCMS.ui.plots.color(LCMS.ui.plots.cssVar('--plot-cat-' + k)),
      marks: (p) => (p ? (p.spec.sticks || []).filter((s) => s.label).map((s) => ({ x: s.x, label: s.label, color: LCMS.ui.plots.color(s.color) })) : null),
    };
  });
  return t;
}
// waits until n pins are listed and read, with a panel for each one shown
async function pinsRead(page, n) {
  await page.waitForFunction((k) => {
    const ps = LCMS.ui.viewer.pins();
    return ps.length === k && ps.every((p) => p.found !== null) &&
      document.querySelectorAll('#viewer-root .lp-plot[data-plot="spectrum-pin"]').length === ps.filter((p) => !p.hidden).length;
  }, n, { timeout: 10000 });
  await frames(page);
}
async function liveTitle(page, re) {
  await page.waitForFunction((s) => new RegExp(s).test(document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t').textContent), re.source, { timeout: 10000 });
}
const pinBox = (id) => `#viewer-root .vw-pinbox[data-pin="${id}"] .lp-plot`;
const near = (a, b, tol = 1e-9) => Math.abs(a - b) <= tol * Math.max(1, Math.abs(a), Math.abs(b));

test('pinned spectra: a scan by 固定此谱 and a range by pin(), in RT order and their slot colours, marked on the RT plots; the live panel follows clicks and names its pin', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.evaluate(() => LCMS.ui.viewer.showScan(8));
  await liveTitle(page, /扫描 #480 /);
  await page.click(`${LIVE} [data-tool="pin"]`);
  await pinsRead(page, 1);
  assert.match(await page.textContent(`${LIVE} .lp-sub`), /已固定为谱 1/);
  assert.equal(await page.isVisible(BAR), true, 'the bar shows');
  assert.match(await page.textContent(BAR), /对比谱图（1\/8）/);

  // a click elsewhere: the live panel follows, the pin stays
  const tb = await overBox(page, TIC);
  await page.mouse.click(tb.x + tb.width * 0.6, tb.y + tb.height * 0.5);
  await page.waitForFunction(() => { const s = document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t').textContent; return /扫描 #/.test(s) && !/扫描 #480 /.test(s); });
  assert.doesNotMatch(await page.textContent(`${LIVE} .lp-sub`), /已固定/);
  assert.equal(await page.locator(PINS).count(), 1);

  // Shift + drag: a range, pinned by pin()
  await drag(page, await overBox(page, TIC), 0.45, 0.5, { shift: true });
  await liveTitle(page, /显示用平均谱/);
  const r2 = await page.evaluate(() => LCMS.ui.viewer.pin());
  assert.equal(r2.ok, true);
  assert.equal(r2.pin.slot, 2);
  assert.equal(r2.pin.kind, 'range');
  await pinsRead(page, 2);
  await page.evaluate(() => LCMS.ui.viewer.addEic(1082.95, 0.05, 'Da'));
  await page.waitForFunction(() => LCMS.ui.viewer.plots().eic && LCMS.ui.viewer.eics().length === 1);
  const s = await page.evaluate(() => {
    const P = LCMS.ui.plots, pl = LCMS.ui.viewer.plots();
    return {
      panels: V.pins().map(({ d, p }) => ({ slot: d.slot, title: p.el.querySelector('.lp-t').textContent, color: P.color(p.spec.series[0].color), want: V.cat(d.slot), n: p.table[0].length })),
      sub: document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-sub').textContent,
      defs: LCMS.ui.viewer.pins().map((d) => ({ slot: d.slot, kind: d.kind, rt: d.rt, rt0: d.rt0, rt1: d.rt1 })),
      c1: V.cat(1), c2: V.cat(2), ink: P.color(P.COLORS.ink),
      traces: ['chrom', 'bpc'].filter((k) => pl[k]).map((k) => P.color(pl[k].spec.series[0].color)),
      rt: ['chrom', 'bpc', 'eic'].filter((k) => pl[k]).map((k) => ({ k, marks: V.marks(pl[k]),
        windows: (pl[k].spec.windows || []).map((w) => ({ x0: w.x0, x1: w.x1, color: P.color(w.color) })) })),
    };
  });
  assert.deepEqual(s.panels.map((x) => x.slot), [1, 2], 'in RT order');
  assert.match(s.panels[0].title, /^谱 1 · 扫描 #480 · RT 8\.000 min/);
  assert.match(s.panels[1].title, /^谱 2 · 显示用平均谱 · RT /);
  s.panels.forEach((x) => { assert.equal(x.color, x.want, `谱 ${x.slot} in --plot-cat-${x.slot}`); assert.ok(x.n > 0); });
  assert.notEqual(s.c1, s.c2);
  assert.ok(s.traces.length >= 1 && s.traces.every((c) => c !== s.c1 && c !== s.c2), `TIC/BPC traces not in a pin's colour: ${s.traces}`);
  assert.match(s.sub, /已固定为谱 2/, 'the live spectrum is pin 2');
  const range = s.defs[1];
  assert.ok(s.rt.length >= 2, 'chromatogram and EIC');
  for (const { k, marks, windows } of s.rt) {
    const m1 = marks.find((m) => m.label === '1'), m2 = marks.find((m) => m.label === '2');
    assert.ok(m1 && near(m1.x, 8) && m1.color === s.c1, `${k}: pin 1 at 8 min in its colour`);
    assert.ok(m2 && m2.color === s.c2 && m2.x >= range.rt0 && m2.x < range.rt1, `${k}: pin 2 labelled inside its range`);
    assert.ok(windows.some((w) => near(w.x0, range.rt0) && near(w.x1, range.rt1) && w.color === s.c2), `${k}: pin 2's window in its colour`);
    assert.ok(windows.some((w) => near(w.x0, range.rt0) && near(w.x1, range.rt1) && w.color === s.ink), `${k}: the live selection is marked as before`);
  }
  await page.evaluate(() => LCMS.ui.viewer.showScan(8));
  await liveTitle(page, /扫描 #480 /);
  assert.match(await page.textContent(`${LIVE} .lp-sub`), /已固定为谱 1/);
  await noProblems(t);
  await t.close();
});

test('pinned spectra: linked m/z — a zoom on one panel moves all, a double-click takes the union of their full ranges, unlink and relink, a new live spectrum opens at the linked range', async () => {
  const t = await openViewer();
  const { page } = t;
  // the scan at 8 min reads 800-1500 only: the panels' full ranges differ
  await page.evaluate(async () => {
    const at = LCMS.view.scanAt;
    LCMS.view.scanAt = function (rt, o) {
      return Promise.resolve(at.call(this, rt, o)).then((r) => {
        if (!r || Math.abs(r.rt - 8) > 1e-9) return r;
        const keep = Array.from(r.mz).map((m, i) => (m >= 800 && m <= 1500 ? i : -1)).filter((i) => i >= 0);
        return Object.assign({}, r, { mz: Float64Array.from(keep.map((i) => r.mz[i])), y: Float64Array.from(keep.map((i) => r.y[i])) });
      });
    };
    await LCMS.ui.viewer.showScan(8);
    LCMS.ui.viewer.pin();
    await LCMS.ui.viewer.showRange(9, 10);
    LCMS.ui.viewer.pin();
    await LCMS.ui.viewer.showScan(12);
  });
  await pinsRead(page, 2);
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.linked()), true, 'linked by default');
  const ids = await page.evaluate(() => V.pins().map((o) => o.d.id));
  const key = await page.evaluate(() => V.live().spec.syncKey);
  assert.ok(key, 'the live panel is in the m/z group');

  await drag(page, await overBox(page, pinBox(ids[1])), 0.3, 0.5);
  await frames(page);
  let r = await page.evaluate(() => V.all().map(V.range));
  assert.ok(r[2][1] - r[2][0] < 600, `pin 2 zoomed: ${r[2]}`);
  r.forEach((x, i) => assert.ok(near(x[0], r[2][0]) && near(x[1], r[2][1]), `panel ${i} at pin 2's range: ${x}`));

  const full = await page.evaluate(() => V.all().map((p) => p.fullXRange()));
  assert.ok(full[1][0] >= 799.99 && full[1][1] <= 1500.01, `pin 1 reads 800-1500: ${full[1]}`);
  const union = [Math.min(...full.map((f) => f[0])), Math.max(...full.map((f) => f[1]))];
  const b1 = await overBox(page, pinBox(ids[0]));
  await page.mouse.dblclick(b1.x + b1.width / 2, b1.y + b1.height / 2);
  await page.waitForFunction((u) => Math.abs(V.pins()[0].p.getXRange()[0] - u[0]) < 1e-6, union, { timeout: 5000 });
  r = await page.evaluate(() => V.all().map(V.range));
  r.forEach((x, i) => assert.ok(near(x[0], union[0]) && near(x[1], union[1]), `panel ${i} at the union ${union}: ${x}`));
  assert.deepEqual(await page.evaluate(() => LCMS.ui.viewer.eics()), [], 'no EIC from the double-click');

  // unlink: every panel made again outside the group; a zoom moves one only
  await page.evaluate(() => { window.OLD = V.all(); });
  await page.uncheck('#viewer-root [data-ctl="pin-link"]');
  await frames(page);
  const un = await page.evaluate((k) => ({ linked: LCMS.ui.viewer.linked(), members: LCMS.ui.plots.groupMembers(k).length,
                                           groups: V.all().map((p) => LCMS.ui.plots.groupOf(p).length), fresh: V.all().every((p, i) => p !== OLD[i]) }), key);
  assert.deepEqual(un, { linked: false, members: 0, groups: [1, 1, 1], fresh: true });
  const before = await page.evaluate(() => V.all().map(V.range));
  await drag(page, await overBox(page, pinBox(ids[1])), 0.3, 0.5);
  await frames(page);
  const after = await page.evaluate(() => V.all().map(V.range));
  assert.deepEqual(after[0], before[0], 'the live panel keeps its range');
  assert.deepEqual(after[1], before[1], 'pin 1 keeps its range');
  assert.ok(after[2][1] - after[2][0] < before[2][1] - before[2][0], 'pin 2 zoomed alone');

  // relink: all take the live panel's range
  await page.check('#viewer-root [data-ctl="pin-link"]');
  await frames(page);
  r = await page.evaluate(() => V.all().map(V.range));
  r.forEach((x, i) => assert.ok(near(x[0], after[0][0]) && near(x[1], after[0][1]), `panel ${i} at the live range after relinking: ${x}`));
  assert.equal(await page.evaluate((k) => LCMS.ui.plots.groupMembers(k).length, key), 3);

  // a new live spectrum opens at the linked range while pins are shown, at its full range without
  await page.evaluate(() => V.live().setXRange(1000, 1100));
  await frames(page);
  await page.evaluate(() => LCMS.ui.viewer.showScan(13));
  await liveTitle(page, /RT 13\.000 min/);
  await frames(page);
  const opened = await page.evaluate(() => V.range(V.live()));
  assert.ok(near(opened[0], 1000) && near(opened[1], 1100), `the new live spectrum at the group range: ${opened}`);
  await page.evaluate(() => LCMS.ui.viewer.clearPins());
  await pinsRead(page, 0);
  await page.evaluate(() => LCMS.ui.viewer.showScan(14));
  await liveTitle(page, /RT 14\.000 min/);
  await frames(page);
  const alone = await page.evaluate(() => ({ r: V.range(V.live()), full: V.live().fullXRange() }));
  assert.ok(near(alone.r[0], alone.full[0]) && near(alone.r[1], alone.full[1]), `without pins at its full range: ${alone.r}`);
  await noProblems(t);
  await t.close();
});

test('pinned spectra: y axes — 相对强度 by default (per-cent ticks, 「100 % = …」, the tooltip per cent), 统一纵轴 (one axis), 绝对强度; CSV keeps the raw intensities', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.evaluate(async () => {
    window.TEXTS = [];
    const f = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (s) { TEXTS.push(String(s)); return f.apply(this, arguments); };
    await LCMS.ui.viewer.showScan(8);
    LCMS.ui.viewer.pin();
    await LCMS.ui.viewer.showRange(9, 10);
    LCMS.ui.viewer.pin();
    await LCMS.ui.viewer.showScan(6.4);
  });
  await pinsRead(page, 2);
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.yMode()), 'rel', '相对强度 by default');
  const rel = () => page.evaluate(() => V.all().map((p) => {
    const label = p.yRefLabel().text;
    return { values: p.u.axes[1]._values.slice(), yRef: p.yRef(), vis: p.visibleMax(), label, drawn: TEXTS.includes(label) };
  }));
  const a = await rel();
  a.forEach((o, i) => {
    assert.ok(o.values.every((v) => /^\d+$/.test(v) && +v <= 100) && o.values[o.values.length - 1] === '100', `panel ${i} ticks ${o.values}`);
    assert.ok(o.yRef > 0 && o.yRef === o.vis, `panel ${i}: yRef is the highest point in view`);
    assert.ok(o.drawn, `panel ${i}: 「${o.label}」 drawn`);
  });
  // CSV of a relative panel: the data's own intensities
  const csv = await page.evaluate(() => {
    const p = V.pins()[0].p, lines = LCMS.ui.plotexport.plotToCSV(p).replace(/^﻿/, '').split('\r\n').filter(Boolean);
    return { head: lines[0], max: Math.max(...lines.slice(1).map((l) => +l.split(',')[1])), yRef: p.yRef() };
  });
  assert.ok(/强度/.test(csv.head) && !/%/.test(csv.head), `CSV header ${csv.head}`);
  assert.ok(near(csv.max, csv.yRef, 1e-9), `raw values: max ${csv.max} = ${csv.yRef}`);
  // the tooltip of a pinned panel
  const ids = await page.evaluate(() => V.pins().map((o) => o.d.id));
  const pb = await overBox(page, pinBox(ids[0]));
  await page.mouse.move(pb.x + pb.width * 0.5, pb.y + pb.height * 0.5);
  await page.waitForFunction((s) => { const e = document.querySelector(s + ' .lp-tip'); return e && getComputedStyle(e).display !== 'none'; }, pinBox(ids[0]), { timeout: 5000 });
  assert.match(await page.textContent(`${pinBox(ids[0])} .lp-tip`), / %）/);
  await page.mouse.move(0, 0);
  // a zoom: 100 % follows the view
  await page.evaluate(() => V.live().setXRange(1080, 1090));
  await frames(page);
  const b = await rel();
  b.forEach((o, i) => assert.ok(o.yRef === o.vis && o.drawn, `panel ${i} after the zoom`));
  assert.ok(b.some((o, i) => o.yRef !== a[i].yRef), 'zooming changes yRef');

  // 统一纵轴: 0 to 1.16 x the highest point in view among them, set in a pass that settles
  await page.click(`${LIVE} [data-tool="y-common"]`);
  await page.waitForFunction(() => LCMS.ui.viewer.yMode() === 'common');
  await frames(page);
  await page.evaluate(() => {
    window.YCALLS = 0;
    V.all().forEach((p) => { const set = p.u.setScale; p.u.setScale = function (k) { if (k === 'y') YCALLS++; return set.apply(this, arguments); }; });
    V.live().setXRange(1000, 1200);
  });
  await frames(page);
  const c = await page.evaluate(() => ({ tops: V.all().map((p) => p.u.scales.y.max), vis: V.all().map((p) => p.visibleMax()), calls: YCALLS, ref: V.all().map((p) => p.yRef()) }));
  const top = 1.16 * Math.max(...c.vis);
  c.tops.forEach((x, i) => assert.ok(near(x, top), `panel ${i}: ${x} vs ${top}`));
  assert.ok(c.calls <= 2 * c.tops.length, `y set ${c.calls} times for ${c.tops.length} panels`);
  assert.deepEqual(c.ref, [null, null, null], 'no 100 % on a common raw axis');

  // 绝对强度: each panel its own range, as before
  await page.click(`${LIVE} [data-tool="y-abs"]`);
  await page.waitForFunction(() => LCMS.ui.viewer.yMode() === 'abs');
  await frames(page);
  const d = await page.evaluate(() => V.all().map((p) => ({ top: p.u.scales.y.max, vis: p.visibleMax() })));
  d.forEach((o, i) => assert.ok(near(o.top, 1.06 * o.vis, 1e-6) || near(o.top, 1.16 * o.vis, 1e-6), `panel ${i}: own range ${o.top} for ${o.vis}`));
  assert.ok(new Set(d.map((o) => o.top)).size > 1, 'the ranges differ');
  await noProblems(t);
  await t.close();
});

test('pinned spectra: zoomed detail of range panels on their own channel; base reads carry none; a replaced request says nothing; scan panels ask nothing; a pin made during a zoom gets its data', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.evaluate(() => {
    const orig = LCMS.view.spectrum.bind(LCMS.view);
    const T = window.T = { calls: [], held: {} };
    LCMS.view.spectrum = (a, b, o) => {
      o = o || {};
      const c = { a, b, channel: o.channel || null, mzRange: o.mzRange ? o.mzRange.slice() : null, priority: o.priority };
      T.calls.push(c);
      if (!o.channel) return orig(a, b, o);
      // as the View worker: a newer request on a channel replaces the one waiting there
      const prev = T.held[o.channel];
      if (prev) prev.reject({ code: 'E_STALE', message: 'replaced by a newer request', message_zh: '已被更新的请求取代' });
      return new Promise((resolve, reject) => {
        T.held[o.channel] = c;
        c.resolve = () => { delete T.held[o.channel]; resolve(orig(a, b, o)); };
        c.reject = (e) => { delete T.held[o.channel]; reject(e); };
      });
    };
    T.detail = () => T.calls.filter((c) => c.channel);
  });
  await page.evaluate(async () => {
    await LCMS.ui.viewer.showRange(9, 10);
    LCMS.ui.viewer.pin();
    LCMS.ui.viewer.addPin({ kind: 'range', rt0: 6.2, rt1: 6.6, polarity: -1 });
    LCMS.ui.viewer.addPin({ kind: 'scan', rt: 8, polarity: -1 });
  });
  await pinsRead(page, 3);
  const base = await page.evaluate(() => T.calls.map((c) => c.channel));
  assert.ok(base.length >= 2 && base.every((c) => c === null), `base reads on the plain queue: ${base}`);
  const rangeIds = await page.evaluate(() => LCMS.ui.viewer.pins().filter((d) => d.kind === 'range').map((d) => d.id));

  // a low window, at the top of the viewer: the pinned panels below are out of sight
  await page.setViewportSize({ width: 1366, height: 560 });
  await page.evaluate(() => { document.getElementById('viewer-root').scrollTop = 0; });
  await frames(page);
  await page.evaluate(() => V.live().setXRange(1000, 1010));
  await page.waitForFunction(() => T.detail().length >= 3, null, { timeout: 5000 });
  await page.waitForTimeout(400);
  const one = await page.evaluate(() => T.detail().map((c) => ({ channel: c.channel, mzRange: c.mzRange, priority: c.priority })));
  // the live panel first (0), a pinned panel by whether it is in sight (0) or not (2)
  const sight = await page.evaluate(() => { const root = document.getElementById('viewer-root').getBoundingClientRect(), o = {};
    document.querySelectorAll('#viewer-root .vw-pinbox').forEach((b) => { const r = b.getBoundingClientRect();
      o['viewer-pin-' + b.getAttribute('data-pin') + '-detail'] = r.bottom > Math.max(root.top, 0) && r.top < Math.min(root.bottom, innerHeight); });
    return o; });
  one.forEach((c) => assert.equal(c.priority, LIVE_CHANNEL.test(c.channel) ? 0 : sight[c.channel] ? 0 : 2, `${c.channel}: priority ${c.priority}`));
  assert.ok(one.some((c) => c.priority === 2), `a panel out of sight waits behind: ${JSON.stringify(one.map((c) => c.priority))}`);
  assert.equal(one.length, 3, 'one detail call per range panel (the live range and two pins), none for the scan');
  const chans = one.map((c) => c.channel).sort();
  assert.ok(chans.filter((c) => LIVE_CHANNEL.test(c)).length === 1, `the live panel's channel: ${chans}`);
  assert.deepEqual(chans.filter((c) => !LIVE_CHANNEL.test(c)), rangeIds.map((id) => `viewer-pin-${id}-detail`).sort());
  one.forEach((c) => assert.ok(c.mzRange[0] <= 995 && c.mzRange[0] > 990 && c.mzRange[1] >= 1015 && c.mzRange[1] < 1020, `the view and half its width either side: ${c.mzRange}`));

  // a second zoom before the answers: the first requests are replaced (E_STALE) without a word
  await page.evaluate(() => V.live().setXRange(1100, 1110));
  await page.waitForFunction(() => T.detail().length >= 6, null, { timeout: 5000 });
  await page.waitForTimeout(100);
  assert.equal(await page.evaluate(() => Object.keys(T.held).length), 3);
  await page.evaluate(() => Object.values(T.held).forEach((c) => c.resolve()));
  await page.waitForFunction(() => V.all().filter((p) => p.detailState && p.detailState().layer).length === 3, null, { timeout: 5000 });
  const layers = await page.evaluate(() => V.all().map((p) => p.detailState().layer && [p.detailState().layer.lo, p.detailState().layer.hi]).filter(Boolean));
  layers.forEach((l) => assert.ok(l[0] <= 1105 && l[1] >= 1105, `a layer for the second view: ${l}`));

  // a pin made while detail requests wait still gets its data
  await page.evaluate(() => V.live().setXRange(1200, 1210));
  await page.waitForFunction(() => Object.keys(T.held).length === 3, null, { timeout: 5000 });
  await page.evaluate(() => LCMS.ui.viewer.addPin({ kind: 'range', rt0: 11, rt1: 11.5, polarity: -1 }));
  await pinsRead(page, 4);
  const made = await page.evaluate(() => LCMS.ui.viewer.pins().find((d) => d.rt0 === 11));
  assert.equal(made.found, true);
  await page.evaluate(() => Object.values(T.held).forEach((c) => c.resolve()));
  await page.waitForTimeout(300);
  assert.equal(await page.locator('#viewer-root .vw-err:visible').count(), 0, 'no error shown');
  await noProblems(t);
  await t.close();
});

test('pinned spectra: 8 at most, a duplicate names its pin, a freed slot and its colour are taken again; hide, × (its note stays), 全部清除; kept in the review', async () => {
  const t = await openViewer('&store=1');
  const { page } = t;
  const r = await page.evaluate(() => [1, 2, 3, 4, 5, 6, 7, 8].map((k) => LCMS.ui.viewer.addPin({ kind: 'scan', rt: k, polarity: -1 })).map((x) => [x.ok, x.pin && x.pin.slot]));
  assert.deepEqual(r, [1, 2, 3, 4, 5, 6, 7, 8].map((k) => [true, k]));
  await pinsRead(page, 8);
  const refused = await page.evaluate(() => [LCMS.ui.viewer.addPin({ kind: 'scan', rt: 3, polarity: -1 }), LCMS.ui.viewer.addPin({ kind: 'scan', rt: 9, polarity: -1 })]);
  assert.equal(refused[0].ok, false);
  assert.match(refused[0].reason_zh, /已固定.*谱 3/, 'a duplicate names its pin');
  assert.equal(refused[1].ok, false);
  assert.match(refused[1].reason_zh, /最多固定 8 张/);
  assert.match(await page.textContent(BAR), /对比谱图（8\/8）/);
  assert.equal(await page.evaluate(() => LCMS.store.pins().length), 8, 'the store holds the pins');

  const id = (slot) => page.evaluate((s) => LCMS.ui.viewer.pins().find((d) => d.slot === s).id, slot);
  // remove 谱 3: the next one takes slot 3 and its colour
  await page.evaluate((i) => LCMS.ui.viewer.removePin(i), await id(3));
  await pinsRead(page, 7);
  const again = await page.evaluate(() => LCMS.ui.viewer.addPin({ kind: 'scan', rt: 9, polarity: -1 }));
  assert.equal(again.pin.slot, 3);
  await pinsRead(page, 8);
  assert.equal(await page.evaluate((i) => LCMS.ui.plots.color(LCMS.ui.viewer.pinPlots()[i].spec.series[0].color) === V.cat(3), again.pin.id), true, '--plot-cat-3');

  // hide 谱 1: no panel, no mark, the slot kept
  const id1 = await id(1);
  await page.uncheck(`${BAR} span.vw-pin[data-pin="${id1}"] [data-ctl="pin-show"]`);
  await pinsRead(page, 8);
  const hid = await page.evaluate((i) => ({ panels: document.querySelectorAll('#viewer-root .lp-plot[data-plot="spectrum-pin"]').length,
                                            def: LCMS.ui.viewer.pins().find((d) => d.id === i), marks: V.marks(LCMS.ui.viewer.plots().chrom).map((m) => m.label) }), id1);
  assert.equal(hid.panels, 7);
  assert.equal(hid.def.hidden, true);
  assert.equal(hid.def.slot, 1);
  assert.ok(!hid.marks.includes('1') && hid.marks.includes('2'), `marks ${hid.marks}`);

  // a note on 谱 2 shows on that panel only, and stays when 谱 2 is removed
  const id2 = await id(2);
  const sel2 = pinBox(id2);
  await page.click(`${sel2} [data-tool="add-note"]`);
  const nb = await overBox(page, sel2);
  await page.mouse.click(nb.x + nb.width * 0.5, nb.y + nb.height * 0.5);
  await page.fill(`${sel2} .lp-prompt input`, '对比标注');
  await page.press(`${sel2} .lp-prompt input`, 'Enter');
  await page.waitForFunction(() => LCMS.store.review.notes.some((n) => n.text === '对比标注'));
  const note = await page.evaluate((i) => ({ n: LCMS.store.review.notes.find((x) => x.text === '对比标注'),
                                             on: Object.entries(LCMS.ui.viewer.pinPlots()).filter(([, p]) => (p.spec.notes || []).some((x) => x.text === '对比标注')).map(([k]) => k),
                                             live: (V.live().spec.notes || []).some((x) => x.text === '对比标注') }), id2);
  assert.equal(note.n.spectrum && note.n.spectrum.kind, 'scan');
  assert.ok(near(note.n.spectrum.rt, 2), 'the note records its spectrum');
  assert.deepEqual(note.on, [id2], 'shown on its panel only');
  assert.equal(note.live, false);
  await page.click(`${BAR} span.vw-pin[data-pin="${id2}"] [data-ctl="pin-remove"]`);
  await pinsRead(page, 7);
  assert.ok(await page.evaluate(() => LCMS.store.review.notes.some((n) => n.text === '对比标注')), 'the note stays');
  assert.ok(await page.locator('#viewer-root .vw-notes li', { hasText: '对比标注' }).count() >= 1, 'listed');

  // 全部清除 (no shell here: no question)
  await page.click(`${BAR} [data-ctl="pins-clear"]`);
  await pinsRead(page, 0);
  assert.equal(await page.isVisible(BAR), false, 'the bar hides');
  assert.deepEqual(await page.evaluate(() => LCMS.store.pins()), []);
  await noProblems(t);
  await t.close();
});

test('pinned spectra: 导出对比 saves the panels shown in one SVG (one m/z title when linked), a PNG and one CSV; the live panel is left out when it is a pin', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.evaluate(async () => {
    await LCMS.ui.viewer.showScan(8);
    LCMS.ui.viewer.pin();
    await LCMS.ui.viewer.showRange(9, 10);
    LCMS.ui.viewer.pin();
  });
  await pinsRead(page, 2);
  const exportBar = async (kind) => {
    const n = await page.evaluate(() => HARNESS.saved.length);
    await page.click(`${BAR} [data-ctl="pins-export"]`);
    await page.click(`${BAR} .lp-menu [data-export="${kind}"]`);
    await page.waitForFunction((k) => HARNESS.saved.length > k && HARNESS.saved[k].size != null && (HARNESS.saved[k].text != null || HARNESS.saved[k].base64 != null), n, { timeout: 10000 });
    return lastSaved(page);
  };
  const svgFacts = (s) => ({ nested: (s.match(/<svg[\s>]/g) || []).length - 1, ids: (s.match(/clipPath id="([^"]+)"/g) || []).map((m) => m.slice(13, -1)),
                             titles: (s.match(/>m\/z<\/text>/g) || []).length, tokens: /var\(--|color-mix/.test(s),
                             swatches: (s.match(/<rect class="swatch"[^>]*fill="([^"]+)"/g) || []).map((m) => /fill="([^"]+)"/.exec(m)[1].toLowerCase()) });
  // the live spectrum is pin 2: left out
  let svg = await exportBar('svg');
  assert.match(svg.filename, /\.svg$/);
  let f = svgFacts(svg.text);
  assert.equal(f.nested, 2, 'the two pins, not the live copy of 谱 2');
  assert.deepEqual(f.ids, ['s0-plotarea', 's1-plotarea']);
  assert.equal(f.titles, 1, 'one m/z title when linked');
  assert.equal(f.tokens, false);
  assert.equal(await page.evaluate((s) => new DOMParser().parseFromString(s, 'image/svg+xml').getElementsByTagName('parsererror').length, svg.text), 0);
  // another live spectrum: three panels
  await page.evaluate(() => LCMS.ui.viewer.showScan(12));
  await liveTitle(page, /RT 12\.000 min/);
  svg = await exportBar('svg');
  f = svgFacts(svg.text);
  assert.equal(f.nested, 3);
  assert.deepEqual(f.ids, ['s0-plotarea', 's1-plotarea', 's2-plotarea']);
  // each pinned panel's title starts with its colour (the live one has none)
  const sw = await page.evaluate(() => V.pins().map((o) => LCMS.ui.plots.resolveColor(o.p.spec.swatch, LCMS.ui.plots.THEME_LIGHT).toLowerCase()));
  assert.deepEqual(f.swatches, sw, 'a swatch of each pin\'s colour (light theme) in the SVG');
  const png = await exportBar('png');
  assert.equal(png.mime, 'image/png');
  const dims = await page.evaluate(async (b64) => { const bm = await createImageBitmap(await (await fetch('data:image/png;base64,' + b64)).blob()); return [bm.width, bm.height]; }, png.base64);
  assert.ok(dims[0] > 200 && dims[1] > 200, `the PNG decodes: ${dims}`);
  const csv = await exportBar('csv');
  const want = await page.evaluate(() => V.all().map((p) => LCMS.ui.plotexport.csvRows(p).length));
  const lines = csv.text.replace(/^﻿/, '').split('\r\n').filter(Boolean);
  assert.equal(lines[0], '谱图编号,谱图,极性,m/z,强度,视图 m/z 起,视图 m/z 止');
  assert.equal(lines.length - 1, want.reduce((a, b) => a + b, 0), 'the rows of every panel');
  assert.ok(lines.slice(1).every((l) => /负离子/.test(l)), 'the polarity on each row');
  // unlinked: one m/z title per panel
  await page.uncheck('#viewer-root [data-ctl="pin-link"]');
  await frames(page);
  f = svgFacts((await exportBar('svg')).text);
  assert.equal(f.titles, 3, 'one m/z title per panel when not linked');
  await noProblems(t);
  await t.close();
});

test('pinned spectra with two polarities: kept on a switch, marked in the polarity shown only, a click on the other polarity picks without an EIC; an empty live panel stays out of the group and pin() refuses', async () => {
  const t = await openViewer('&pols=2');
  const { page } = t;
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.pins().length), 0);
  await page.evaluate(async () => {
    await LCMS.ui.viewer.showScan(8);
    LCMS.ui.viewer.pin();
    await LCMS.ui.viewer.showRange(9, 10);
    LCMS.ui.viewer.pin();
  });
  await pinsRead(page, 2);
  const pols = await page.evaluate(() => LCMS.ui.viewer.pins().map((d) => d.polarity));
  assert.deepEqual(pols, [-1, -1]);
  let labels = await page.evaluate(() => V.marks(LCMS.ui.viewer.plots().chrom).map((m) => m.label).sort());
  assert.deepEqual(labels, ['1', '2']);

  await page.selectOption('#viewer-root [data-ctl="polarity"]', '1');
  await page.waitForFunction(() => !(LCMS.ui.viewer.plots().spectrum.table[0] || []).length);
  await pinsRead(page, 2);
  labels = await page.evaluate(() => V.marks(LCMS.ui.viewer.plots().chrom).map((m) => m.label));
  assert.deepEqual(labels, [], 'pins of the other polarity are not marked');
  const refused = await page.evaluate(() => LCMS.ui.viewer.pin());
  assert.deepEqual([refused.ok, refused.reason_zh], [false, '先单击色谱选择要固定的谱图']);
  // the empty live panel is out of the group: a double-click takes the pins' union
  const ids = await page.evaluate(() => V.pins().map((o) => o.d.id));
  const st = await page.evaluate(() => ({ inGroup: V.pins()[0].p.spec.syncKey ? LCMS.ui.plots.groupOf(V.pins()[0].p).includes(V.live()) : false,
                                          full: V.pins().map((o) => o.p.fullXRange()) }));
  assert.equal(st.inGroup, false);
  await page.evaluate(() => V.pins()[0].p.setXRange(1000, 1010));
  await frames(page);
  const b1 = await overBox(page, pinBox(ids[0]));
  await page.mouse.dblclick(b1.x + b1.width / 2, b1.y + b1.height / 2);
  await page.waitForTimeout(400);
  const union = [Math.min(...st.full.map((x) => x[0])), Math.max(...st.full.map((x) => x[1]))];
  const r = await page.evaluate(() => V.pins().map((o) => V.range(o.p)));
  r.forEach((x) => assert.ok(near(x[0], union[0]) && near(x[1], union[1]), `the pins' union: ${x} vs ${union}`));

  // a peak of a negative pin clicked while positive is shown: picked, no EIC, a hint
  const peak = await page.evaluate(() => {
    const p = V.pins()[0].p, xs = p.table[0], ys = p.table[1];
    let b = 0; for (let i = 1; i < ys.length; i++) if (ys[i] > ys[b]) b = i;
    return { x: xs[b], left: p.u.valToPos(xs[b], 'x'), top: p.u.valToPos(ys[b] * 0.5, 'y') };
  });
  const pb = await overBox(page, pinBox(ids[0]));
  await page.mouse.click(pb.x + peak.left, pb.y + peak.top);
  await page.waitForFunction(() => LCMS.ui.viewer.pick() !== null, null, { timeout: 5000 });
  await page.waitForTimeout(300);
  const pick = await page.evaluate(() => ({ pick: LCMS.ui.viewer.pick(), eics: LCMS.ui.viewer.eics().length, text: document.getElementById('viewer-root').textContent }));
  assert.equal(pick.pick.polarity, -1);
  assert.ok(Math.abs(pick.pick.mz - peak.x) < 0.1, `picked at the peak: ${pick.pick.mz} vs ${peak.x}`);
  assert.equal(pick.eics, 0, 'no EIC in the other polarity');
  assert.match(pick.text, /谱 \d 为负离子谱：EIC 按当前极性（正离子）提取，可在该图上切换极性并提取/);
  // the panel offers to switch and extract; one click does both
  const offer = `${pinBox(ids[0])} [data-tool="pin-switch-eic"]`;
  await page.waitForSelector(offer, { timeout: 5000 });
  assert.match(await page.textContent(offer), /切换到负离子并提取 EIC/);
  await page.click(offer);
  await page.waitForFunction(() => LCMS.ui.viewer.eics().length === 1 && LCMS.ui.viewer.pick() && LCMS.ui.viewer.pick().polarity === -1, null, { timeout: 5000 });
  assert.equal(await page.inputValue('#viewer-root [data-ctl="polarity"]'), '-1', 'switched to the pin\'s polarity');
  assert.ok(Math.abs((await page.evaluate(() => LCMS.ui.viewer.eics()[0].mz)) - peak.x) < 0.1, 'the EIC of the peak clicked');
  await page.waitForFunction((s) => !document.querySelector(s), offer, { timeout: 5000 });
  await page.waitForFunction(() => V.marks(LCMS.ui.viewer.plots().chrom).length === 2, null, { timeout: 5000 });
  // by keyboard: Enter on the offer; the button goes, the focus stays on that panel
  await page.selectOption('#viewer-root [data-ctl="polarity"]', '1');
  await page.waitForFunction(() => LCMS.ui.viewer.eics().length === 0 || LCMS.ui.viewer.eics().every((e) => e.polarity === 1), null, { timeout: 5000 }).catch(() => {});
  await frames(page);
  const pb2 = await overBox(page, pinBox(ids[0]));
  const peak2 = await page.evaluate(() => { const p = V.pins()[0].p, xs = p.table[0], ys = p.table[1];
    let b = 0; for (let i = 1; i < ys.length; i++) if (ys[i] > ys[b]) b = i;
    return { left: p.u.valToPos(xs[b], 'x'), top: p.u.valToPos(ys[b] * 0.5, 'y') }; });
  await page.mouse.click(pb2.x + peak2.left, pb2.y + peak2.top);
  await page.waitForSelector(offer, { timeout: 5000 });
  const eicsBefore = await page.evaluate(() => LCMS.ui.viewer.eics().length);
  await page.focus(offer);
  await page.keyboard.press('Enter');
  await page.waitForFunction((n) => LCMS.ui.viewer.eics().length > n && LCMS.ui.viewer.pick().polarity === -1, eicsBefore, { timeout: 5000 });
  await page.waitForFunction((s) => !document.querySelector(s), offer, { timeout: 5000 });
  await page.waitForTimeout(200);
  const fd = await focusDesc(page);
  assert.notEqual(fd[0], 'body', 'the focus is not dropped to the page');
  assert.equal(await page.evaluate((id) => { const e = document.activeElement; return !!(e && e.closest('.vw-pinbox[data-pin="' + id + '"]')); }, ids[0]), true,
               `the focus on that panel: ${fd}`);
  await noProblems(t);
  await t.close();
});

// the focused element: [tag, data-ctl or data-tool, the chip's pin id]
const focusDesc = (page) => page.evaluate(() => {
  const e = document.activeElement;
  if (!e || e === document.body) return ['body', '', ''];
  const pin = e.closest('[data-pin]');
  return [e.tagName.toLowerCase(), e.getAttribute('data-ctl') || e.getAttribute('data-tool') || '', pin ? pin.getAttribute('data-pin') : ''];
});

test('pinned spectra: the bar keeps the keyboard focus (Space, ×, Delete), chips give polarity and RT as the titles do, 24 px targets; each panel a named group with its colour', async () => {
  const t = await openViewer('&pols=2');
  const { page } = t;
  await page.evaluate(() => {
    const v = LCMS.ui.viewer;
    v.addPin({ kind: 'scan', rt: 8, polarity: -1 });
    v.addPin({ kind: 'range', rt0: 9.0, rt1: 9.5, polarity: -1 });
    v.addPin({ kind: 'range', rt0: 9.0, rt1: 9.5, polarity: 1 });
  });
  await pinsRead(page, 3);
  await page.locator(BAR).scrollIntoViewIfNeeded();
  const chips = await page.evaluate(() => Array.from(document.querySelectorAll('#viewer-root .vw-pin')).map((c) => {
    const box = (e) => { const b = e.getBoundingClientRect(); return [b.width, b.height]; };
    return { id: c.getAttribute('data-pin'), text: c.querySelector('.vw-pp').textContent + ' ' + c.querySelector('.vw-pl').textContent,
             aria: c.querySelector('[data-ctl="pin-show"]').getAttribute('aria-label'),
             x: box(c.querySelector('[data-ctl="pin-remove"]')), label: box(c.querySelector('label')) };
  }));
  assert.deepEqual(chips.map((c) => c.text).sort(), ['+ RT 9.000–9.500', '− RT 8.000', '− RT 9.000–9.500'], 'polarity and RT to 3 decimals, as in the titles');
  assert.ok(chips.some((c) => c.aria === '显示谱 2：负离子 RT 9.000–9.500 min 平均'), `the checkbox names the pin: ${chips.map((c) => c.aria)}`);
  assert.ok(chips.some((c) => c.aria === '显示谱 3：正离子 RT 9.000–9.500 min 平均'));
  chips.forEach((c) => {
    assert.ok(c.x[0] >= 24 && c.x[1] >= 24, `× is 24 px at least: ${c.x}`);
    assert.ok(c.label[1] >= 24, `the checkbox's label (its hit area) is 24 px high at least: ${c.label}`);
  });
  const panels = await page.evaluate(() => V.pins().map((o) => {
    const el = o.p.el, sw = el.querySelector('.lp-title .lp-tsw');
    return { role: el.getAttribute('role'), name: el.getAttribute('aria-label'), title: el.querySelector('.lp-t').textContent,
             swatch: !!sw && getComputedStyle(sw).backgroundColor !== 'rgba(0, 0, 0, 0)', same: o.p.spec.swatch === o.p.spec.series[0].color,
             remove: el.querySelector('[data-tool="pin-remove"]').getAttribute('aria-label'), slot: o.d.slot,
             width: o.p.spec.series[0].width, wrap: getComputedStyle(el.querySelector('.lp-sub')).wordBreak };
  }));
  panels.forEach((p) => {
    assert.equal(p.role, 'group');
    assert.equal(p.name, p.title, 'the panel is named by its title');
    assert.ok(p.swatch && p.same, `谱 ${p.slot}: a swatch of its colour before the title`);
    assert.equal(p.remove, '移除谱 ' + p.slot);
    assert.equal(p.width, 1.5, 'pin traces at 1.5 px');
    assert.equal(p.wrap, 'keep-all', 'the subtitle wraps between words only');
  });

  // Space on a checkbox: hidden, the focus stays on that checkbox; again: shown
  const second = chips[1].id;
  await page.focus(`#viewer-root .vw-pin[data-pin="${second}"] [data-ctl="pin-show"]`);
  await page.keyboard.press('Space');
  await page.waitForFunction((id) => LCMS.ui.viewer.pins().find((d) => d.id === id).hidden, second);
  assert.deepEqual(await focusDesc(page), ['input', 'pin-show', second]);
  await page.keyboard.press('Space');
  await page.waitForFunction((id) => !LCMS.ui.viewer.pins().find((d) => d.id === id).hidden, second);
  assert.deepEqual(await focusDesc(page), ['input', 'pin-show', second]);
  // Enter on ×: removed, the focus on the next chip's ×
  await page.focus(`#viewer-root .vw-pin[data-pin="${second}"] [data-ctl="pin-remove"]`);
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => LCMS.ui.viewer.pins().length === 2);
  assert.deepEqual(await focusDesc(page), ['button', 'pin-remove', chips[2].id]);
  // Delete on a chip: removed, the focus on the one before (the last chip went)
  await page.keyboard.press('Delete');
  await page.waitForFunction(() => LCMS.ui.viewer.pins().length === 1);
  assert.deepEqual(await focusDesc(page), ['button', 'pin-remove', chips[0].id]);
  await page.keyboard.press('Backspace');
  await page.waitForFunction(() => LCMS.ui.viewer.pins().length === 0);
  assert.deepEqual(await focusDesc(page), ['button', 'pin', ''], 'no chip left: the focus on 固定此谱');
  // a toolbar button keeps the focus when the toolbar is made again
  await page.focus(`${LIVE} [data-tool="y-abs"]`);
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => LCMS.ui.viewer.yMode() === 'abs');
  assert.deepEqual(await focusDesc(page), ['button', 'y-abs', '']);
  await noProblems(t);
  await t.close();
});

test('pinned spectra: 统一纵轴 follows a hidden or removed tallest panel; a panel with nothing in view takes the common top and says 视图内无信号 (in the SVG too); no tooltip for a point outside the view', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.evaluate(() => {
    window.TEXTS = [];
    const f = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (s) { TEXTS.push(String(s)); return f.apply(this, arguments); };
    const v = LCMS.ui.viewer;
    v.setLinked(false);
    v.setYMode('common');
    v.addPin({ kind: 'scan', rt: 8.6, polarity: -1 });
    v.addPin({ kind: 'scan', rt: 9.2, polarity: -1 });   // the apex: the tallest, in the middle
    v.addPin({ kind: 'scan', rt: 10, polarity: -1 });
  });
  await pinsRead(page, 3);
  await page.evaluate(() => LCMS.ui.viewer.showScan(2));
  await liveTitle(page, /RT 2\.000 min/);
  const settle = async () => { await frames(page); await page.waitForTimeout(150); await frames(page); };
  const state = () => page.evaluate(() => V.all().map((p) => ({ top: p.u.scales.y.max, vis: p.visibleMax() })));
  const common = (s, what) => {
    const top = 1.16 * Math.max(...s.map((o) => o.vis || 0));
    s.forEach((o, i) => assert.ok(near(o.top, top, 1e-9), `${what}: panel ${i} top ${o.top} vs ${top}`));
    return top;
  };
  await settle();
  const before = common(await state(), 'all shown');
  const apex = await page.evaluate(() => LCMS.ui.viewer.pins().find((d) => Math.abs(d.rt - 9.2) < 1e-6).id);
  await page.evaluate((id) => LCMS.ui.viewer.setPinHidden(id, true), apex);
  await pinsRead(page, 3);
  await settle();
  const hidden = common(await state(), 'the tallest hidden');
  assert.ok(hidden < before / 5, `the top comes down: ${hidden} after ${before}`);
  await page.evaluate((id) => LCMS.ui.viewer.setPinHidden(id, false), apex);
  await pinsRead(page, 3);
  await settle();
  assert.ok(near(common(await state(), 'shown again'), before, 1e-9));
  await page.evaluate((id) => LCMS.ui.viewer.removePin(id), apex);
  await pinsRead(page, 2);
  await settle();
  assert.ok(near(common(await state(), 'the tallest removed'), hidden, 1e-9));

  // one panel zoomed past the data (unlinked): the common top, 视图内无信号, no tooltip
  const id = await page.evaluate(() => V.pins()[0].d.id);
  await page.evaluate((i) => { TEXTS.length = 0; LCMS.ui.viewer.pinPlots()[i].setXRange(1750, 1800, { group: false }); }, id);
  await settle();
  const e = await page.evaluate((i) => { const p = LCMS.ui.viewer.pinPlots()[i]; return { y: [p.u.scales.y.min, p.u.scales.y.max], vis: p.visibleMax(), empty: p.emptyInView(),
    svg: LCMS.ui.plotexport.plotToSVG(p) }; }, id);
  assert.equal(e.vis, null, 'nothing in view');
  assert.equal(e.empty, true);
  const zoomed = common(await state(), 'one panel with nothing in view');
  assert.ok(zoomed > 0 && e.y[0] === 0 && near(e.y[1], zoomed, 1e-9), `the common top on the empty panel: ${e.y} vs ${zoomed}`);
  assert.ok(await page.evaluate(() => TEXTS.includes('视图内无信号')), 'said on the panel');
  assert.ok(e.svg.includes('class="empty-view"') && e.svg.includes('视图内无信号'), 'said in the SVG');
  const others = await page.evaluate((i) => V.all().filter((p) => p !== LCMS.ui.viewer.pinPlots()[i]).map((p) => p.emptyInView()), id);
  assert.deepEqual(others, others.map(() => false), 'panels with data in view say nothing');
  await page.locator(pinBox(id)).scrollIntoViewIfNeeded();
  const b = await overBox(page, pinBox(id));
  await page.mouse.move(b.x + b.width * 0.5, b.y + b.height * 0.5);
  await page.waitForTimeout(200);
  assert.equal(await page.evaluate((s) => getComputedStyle(document.querySelector(s + ' .lp-tip')).display, pinBox(id)), 'none',
               'no tooltip for the nearest point, which lies outside the view');
  await page.mouse.move(0, 0);
  await noProblems(t);
  await t.close();
});

test('a profile spectrum zoomed between two of its points (a peak top): the line drawn through the view sets the axis, no 视图内无信号; a centroid one stays empty', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.evaluate(() => LCMS.ui.viewer.showScan(9.2));
  await liveTitle(page, /RT 9\.2\d\d min/);
  // near the apex first, so that the detail layer (every point) is in place
  const apex = await page.evaluate(() => { const u = V.live().u, xs = u.data[0], ys = u.data[1]; let k = 0;
    for (let i = 1; i < ys.length; i++) if (ys[i] > ys[k]) k = i; return xs[k]; });
  await page.evaluate((x) => V.live().setXRange(x - 0.4, x + 0.4), apex);
  await page.waitForFunction(() => { const d = V.live().detailState(); return !d.pending; }, null, { timeout: 5000 });
  await frames(page);
  const gap = await page.evaluate(() => { const u = V.live().u, xs = u.data[0], ys = u.data[1], r = V.live().getXRange(); let k = -1;
    for (let i = 0; i < xs.length - 1; i++) if (xs[i] >= r[0] && xs[i + 1] <= r[1] && (k < 0 || ys[i] + ys[i + 1] > ys[k] + ys[k + 1])) k = i;
    return { a: xs[k], b: xs[k + 1], ya: ys[k], yb: ys[k + 1] }; });
  assert.ok(gap.b > gap.a && gap.ya > 0 && gap.yb > 0, `two points at the top: ${JSON.stringify(gap)}`);
  const x0 = gap.a + 0.3 * (gap.b - gap.a), x1 = gap.a + 0.6 * (gap.b - gap.a);
  await page.evaluate((r) => V.live().setXRange(r[0], r[1]), [x0, x1]);
  await frames(page);
  await page.waitForTimeout(150);
  await frames(page);
  const z = await page.evaluate(() => { const p = V.live(), u = p.u, xs = u.data[0], r = p.getXRange();
    return { inside: xs.filter((x) => x >= r[0] && x <= r[1]).length, empty: p.emptyInView(), vis: p.visibleMax(), top: u.scales.y.max }; });
  assert.equal(z.inside, 0, 'no point inside the view');
  assert.equal(z.empty, false, 'not 视图内无信号');
  const lineMax = Math.max(gap.ya + 0.3 * (gap.yb - gap.ya), gap.ya + 0.6 * (gap.yb - gap.ya));
  assert.ok(near(z.vis, lineMax, 1e-6), `the highest point of the line in view: ${z.vis} vs ${lineMax}`);
  assert.ok(z.top > lineMax && z.top < lineMax * 1.3, `the axis over the line, not 0–1: ${z.top}`);
  await noProblems(t);
  await t.close();
  // sticks are drawn at their points only: between two of them there is nothing to see
  const c = await openViewer('&kind=centroid');
  await c.page.evaluate(() => LCMS.ui.viewer.showScan(9.2));
  await liveTitle(c.page, /RT 9\.2\d\d min/);
  const two = await c.page.evaluate(() => { const u = V.live().u, xs = u.data[0], ys = u.data[1]; let k = 0;
    for (let i = 1; i < ys.length - 1; i++) if (ys[i] > ys[k]) k = i; return [xs[k], xs[k + 1]]; });
  await c.page.evaluate((r) => V.live().setXRange(r[0] + 0.3 * (r[1] - r[0]), r[0] + 0.6 * (r[1] - r[0])), two);
  await frames(c.page);
  await c.page.waitForTimeout(150);
  await frames(c.page);
  assert.equal(await c.page.evaluate(() => V.live().emptyInView()), true, 'a centroid spectrum between two sticks: 视图内无信号');
  await noProblems(c);
  await c.close();
});
// a drag in the plot area from (fx0, fy0) to (fx1, fy1), fractions of the box
async function drag2(page, box, fx0, fy0, fx1, fy1) {
  await page.mouse.move(box.x + box.width * fx0, box.y + box.height * fy0);
  await page.mouse.down();
  for (let k = 1; k <= 6; k++) await page.mouse.move(box.x + box.width * (fx0 + (fx1 - fx0) * k / 6), box.y + box.height * (fy0 + (fy1 - fy0) * k / 6));
  await page.mouse.up();
}
test('spectra: a drag up or down zooms y (linked panels: the same per cent, or the same intensity on 绝对强度), a box zooms both; 后退缩放 goes back a step; 重置缩放 drops the y zoom; a TIC zooms alone', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.setViewportSize({ width: 1366, height: 1100 });
  await page.evaluate(() => { LCMS.ui.viewer.addPin({ kind: 'scan', rt: 8, polarity: -1 }); LCMS.ui.viewer.addPin({ kind: 'scan', rt: 9.2, polarity: -1 }); });
  await pinsRead(page, 2);
  await page.evaluate(() => LCMS.ui.viewer.showScan(8.6));
  await liveTitle(page, /RT 8\.6\d\d min/);
  await frames(page);
  const settle = async () => { await frames(page); await page.waitForTimeout(120); await frames(page); };
  const state = () => page.evaluate(() => V.all().map((p) => ({ x: p.getXRange(), y: p.getYRange(), vis: p.visibleMax(), z: p.yZoom(), back: p.canZoomBack(),
    ticks: (p.u.axes[1]._values || []).slice() })));
  const before = await state();
  assert.equal(before.length, 3);
  // 相对强度 (default): a drag up from the foot of the live panel to 40 % of its height
  const lb = await overBox(page, LIVE);
  await drag2(page, lb, 0.5, 0.97, 0.505, 0.6);
  await settle();
  const rel = await state();
  const f = rel[0].z && rel[0].z.rel;
  assert.ok(f > 0 && f < 0.6, `a relative zoom: ${JSON.stringify(rel[0].z)}`);
  rel.forEach((o, i) => {
    assert.ok(o.z && near(o.z.rel, f, 1e-9), `panel ${i}: the same per cent (${JSON.stringify(o.z)})`);
    assert.ok(near(o.y[1], f * o.vis, 1e-6) && o.y[0] === 0, `panel ${i}: top at ${f} of its 100 %: ${o.y} vs ${o.vis}`);
    assert.deepEqual(o.x, before[i].x, `panel ${i}: x unchanged`);
    assert.equal(o.back, true);
  });
  assert.ok(rel[0].ticks.length >= 3 && rel[0].ticks[rel[0].ticks.length - 1] !== '0', `per-cent ticks up to the zoomed top: ${rel[0].ticks}`);
  // a box on a pin: x and y; then 后退缩放 on another panel twice: the box, then the y zoom
  const id = await page.evaluate(() => V.pins()[1].d.id);
  const pb = await overBox(page, pinBox(id));
  await drag2(page, pb, 0.3, 0.5, 0.6, 0.95);
  await settle();
  const box = await state();
  box.forEach((o, i) => assert.ok(o.x[1] - o.x[0] < (before[i].x[1] - before[i].x[0]) * 0.5, `panel ${i}: x zoomed with the group: ${o.x}`));
  assert.ok(box[2].z && box.every((o) => o.z && near(o.z.rel, box[2].z.rel, 1e-9)), 'one y zoom for all');
  await page.click(`${LIVE} [data-tool="zoom-back"]`);
  await settle();
  const back1 = await state();
  back1.forEach((o, i) => { assert.deepEqual(o.x, rel[i].x, `back 1, panel ${i}: x`); assert.ok(o.z && near(o.z.rel, f, 1e-9), `back 1, panel ${i}: y as before the box`); });
  await page.click(`${pinBox(id)} [data-tool="zoom-back"]`);
  await settle();
  const back2 = await state();
  back2.forEach((o, i) => { assert.deepEqual(o.x, before[i].x); assert.equal(o.z, null, `back 2, panel ${i}: no y zoom`);
    assert.ok(near(o.y[1], before[i].y[1], 1e-9), `back 2, panel ${i}: the top from the data again`); assert.equal(o.back, false); });
  assert.equal(await page.locator(`${LIVE} [data-tool="zoom-back"]`).isDisabled(), true, 'nothing to go back to');
  // a y zoom on 相对强度, then 绝对强度: the same intensity on each panel, the panel with the
  // largest signal keeping its picture (f of its highest point in view)
  await drag2(page, await overBox(page, LIVE), 0.5, 0.97, 0.505, 0.7);
  await settle();
  const f2 = (await state())[0].z.rel;
  await page.selectOption('#viewer-root [data-ctl="pin-ymode"]', 'abs');
  await page.waitForFunction(() => LCMS.ui.viewer.yMode() === 'abs');
  await settle();
  const sw = await state();
  const big = Math.max(...sw.map((o) => o.vis));
  sw.forEach((o, i) => {
    assert.ok(o.z && o.z.abs > 0 && o.z.rel == null, `switched, panel ${i}: an intensity (${JSON.stringify(o.z)})`);
    assert.ok(near(o.y[1], f2 * big, 1e-6), `switched, panel ${i}: top ${o.y[1]} = ${f2} x the largest ${big}`);
    assert.equal(o.back, true, `switched, panel ${i}: the steps of 后退缩放 kept`);
  });
  // and back to 相对强度: the same per cent again
  await page.selectOption('#viewer-root [data-ctl="pin-ymode"]', 'rel');
  await page.waitForFunction(() => LCMS.ui.viewer.yMode() === 'rel');
  await settle();
  (await state()).forEach((o, i) => assert.ok(o.z && near(o.z.rel, f2, 1e-6) && near(o.y[1], f2 * o.vis, 1e-6),
    `back on 相对强度, panel ${i}: ${JSON.stringify(o.z)}`));
  // 紧凑 makes the panels again: each keeps its y zoom
  await page.click('#viewer-root [data-ctl="pin-compact"]');
  await settle();
  (await state()).forEach((o, i) => assert.ok(o.z && near(o.z.rel, f2, 1e-6) && o.back, `紧凑, panel ${i}: ${JSON.stringify(o.z)}`));
  await page.click('#viewer-root [data-ctl="pin-compact"]');
  await settle();
  await page.click(`${LIVE} [data-tool="reset-zoom"]`);
  await settle();
  // 绝对强度: the same intensity on each panel
  await page.selectOption('#viewer-root [data-ctl="pin-ymode"]', 'abs');
  await page.waitForFunction(() => LCMS.ui.viewer.yMode() === 'abs');
  await settle();
  const lb2 = await overBox(page, LIVE);
  await drag2(page, lb2, 0.5, 0.97, 0.505, 0.5);
  await settle();
  const abs = await state();
  const top = abs[0].y[1];
  assert.ok(abs[0].z && abs[0].z.abs > 0 && near(abs[0].z.abs, top, 1e-9), `an intensity: ${JSON.stringify(abs[0].z)}`);
  abs.forEach((o, i) => assert.ok(near(o.y[1], top, 1e-9), `panel ${i}: the same top ${o.y[1]} vs ${top}`));
  // 联动 off: each panel keeps its zoom and zooms alone; on again: all take the live panel's
  await page.click('#viewer-root [data-ctl="pin-link"]');
  await settle();
  (await state()).forEach((o, i) => assert.ok(o.z && near(o.z.abs, top, 1e-9), `unlinked, panel ${i}: kept (${JSON.stringify(o.z)})`));
  await drag2(page, await overBox(page, pinBox(id)), 0.5, 0.97, 0.505, 0.3);
  await settle();
  const alone = await state();
  assert.ok(alone[2].z && !near(alone[2].z.abs, top, 1e-6), `the pin zoomed alone: ${JSON.stringify(alone[2].z)}`);
  assert.ok(near(alone[0].z.abs, top, 1e-9) && near(alone[1].z.abs, top, 1e-9), 'the others as they were');
  await page.click('#viewer-root [data-ctl="pin-link"]');
  await settle();
  (await state()).forEach((o, i) => assert.ok(o.z && near(o.z.abs, top, 1e-9) && near(o.y[1], top, 1e-9), `linked again, panel ${i}: the live panel's (${JSON.stringify(o.z)})`));
  // a double-click resets x and y
  const lb3 = await overBox(page, LIVE);
  await page.mouse.dblclick(lb3.x + lb3.width / 2, lb3.y + lb3.height / 2);
  await settle();
  (await state()).forEach((o, i) => assert.equal(o.z, null, `reset, panel ${i}: no y zoom`));
  // the TIC zooms alone (no y zoom group): the BPC keeps its axis
  const chrom = await page.evaluate(() => { const pl = LCMS.ui.viewer.plots(); return { bpc: pl.bpc ? pl.bpc.getYRange() : null }; });
  const tb = await overBox(page, TIC);
  await drag2(page, tb, 0.5, 0.97, 0.505, 0.5);
  await settle();
  const after = await page.evaluate(() => { const pl = LCMS.ui.viewer.plots(); return { tic: pl.chrom.yZoom(), bpc: pl.bpc ? pl.bpc.getYRange() : null, bz: pl.bpc ? pl.bpc.yZoom() : null }; });
  assert.ok(after.tic && after.tic.abs > 0, 'the TIC zoomed');
  if (chrom.bpc) { assert.deepEqual(after.bpc, chrom.bpc, 'the BPC as it was'); assert.equal(after.bz, null); }
  await noProblems(t);
  await t.close();
});
// the labels of 标峰 on each spectrum panel, with the tallest point in view
function peakState(page) {
  return page.evaluate(() => V.all().map((p) => {
    const u = p.u, xs = u.data[0], ys = u.data[1], a = u.scales.x.min, b = u.scales.x.max;
    let k = -1;
    for (let i = 0; i < xs.length; i++) if (xs[i] >= a && xs[i] <= b && ys[i] != null && (k < 0 || ys[i] > ys[k])) k = i;
    // the median in view as plots.js takes it (every k-th point past 4000)
    let i0 = 0; while (i0 < xs.length && xs[i0] < a) i0++;
    let i1 = xs.length - 1; while (i1 >= 0 && xs[i1] > b) i1--;
    const step = Math.max(1, Math.ceil((i1 - i0 + 1) / 4000)), inView = [];
    for (let i = i0; i <= i1; i += step) if (ys[i] != null) inView.push(ys[i]);
    inView.sort((p1, p2) => p1 - p2);
    const sticks = p.spec.series[0] && p.spec.series[0].style === 'sticks';
    return { labels: p.peakLabels(), topX: k >= 0 ? xs[k] : null, topY: k >= 0 ? ys[k] : null, step: k > 0 ? xs[k] - xs[k - 1] : null,
             median: !sticks && inView.length ? inView[inView.length >> 1] : null,
             width: u.bbox.width / devicePixelRatio, ymax: u.scales.y.max };
  }));
}
function checkPeakLabels(st, what) {
  st.forEach((o, i) => {
    const L = o.labels;
    // a panel of noise only (nothing 3 x its median): no label
    if (o.median != null && o.topY < 3 * o.median) { assert.equal(L.length, 0, `${what}, panel ${i}: noise only, no label`); return; }
    assert.ok(L.length >= 1, `${what}, panel ${i}: labels (${JSON.stringify(o)})`);
    assert.ok(L.length <= Math.min(12, Math.max(3, Math.floor(o.width / 70))), `${what}, panel ${i}: at most one per 70 px (${L.length})`);
    for (let j = 1; j < L.length; j++) assert.ok(L[j].y <= L[j - 1].y, `${what}, panel ${i}: tallest first`);
    assert.ok(L[0].y === o.topY && Math.abs(L[0].x - o.topX) <= (o.step || 0.01), `${what}, panel ${i}: the tallest point first (${L[0].x} vs ${o.topX})`);
    L.forEach((l) => {
      assert.ok(l.y >= 0.05 * Math.min(o.topY, o.ymax) - 1e-9, `${what}, panel ${i}: 5 % of the top or more`);
      assert.ok(o.median == null || l.y >= 3 * o.median - 1e-9, `${what}, panel ${i}: ${l.text} above the noise floor (3 x ${o.median})`);
      assert.ok(Math.abs(parseFloat(l.text) - l.x) <= 0.5 * Math.pow(10, -(l.text.split('.')[1] || '').length) + 1e-9, `${what}, panel ${i}: ${l.text} is ${l.x}`);
    });
    for (let a = 0; a < L.length; a++) for (let b = a + 1; b < L.length; b++) {
      const p = L[a].rect, q = L[b].rect;
      assert.ok(p.x + p.w <= q.x || q.x + q.w <= p.x || p.y + p.h <= q.y || q.y + q.h <= p.y, `${what}, panel ${i}: ${L[a].text} and ${L[b].text} overlap`);
    }
  });
}
test('spectra: 标峰 labels the m/z of the tallest peaks in view (tallest first, none overlapping, decimals from the point spacing) on every panel and in the exported image; off, none', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.setViewportSize({ width: 1366, height: 1100 });
  await page.evaluate(() => LCMS.ui.viewer.addPin({ kind: 'scan', rt: 8, polarity: -1 }));
  await pinsRead(page, 1);
  await page.evaluate(() => LCMS.ui.viewer.showScan(8.6));
  await liveTitle(page, /RT 8\.6\d\d min/);
  const settle = async () => { await frames(page); await page.waitForTimeout(150); await frames(page); };
  await settle();
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.peakLabels()), true, 'on by default');
  assert.equal(await page.getAttribute(`${LIVE} [data-tool="peak-labels"]`, 'aria-pressed'), 'true');
  const all = await peakState(page);
  checkPeakLabels(all, 'whole spectrum');
  assert.ok(all[0].labels.length >= 2, `the live spectrum has peaks to label: ${JSON.stringify(all[0].labels.map((l) => l.text))}`);
  // the image: the same labels
  const svg = await page.evaluate(() => LCMS.ui.plotexport.plotToSVG(V.live()));
  assert.match(svg, /class="peak-labels"/);
  all[0].labels.forEach((l) => assert.ok(svg.includes('>' + l.text + '</text>'), `the image has ${l.text}`));
  // zoomed on the tallest peak: the points 0.01 apart give 3 decimals
  const top = all[0].topX;
  await page.evaluate((x) => V.live().setXRange(x - 0.6, x + 0.6), top);
  await settle();
  const z = await peakState(page);
  checkPeakLabels([z[0]], 'zoomed');
  assert.equal((z[0].labels[0].text.split('.')[1] || '').length, 3, `3 decimals at a 0.01 spacing: ${z[0].labels[0].text}`);
  // 标峰 off: none on any panel, nor in the image; on again: back
  await page.click(`${LIVE} [data-tool="peak-labels"]`);
  await settle();
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.peakLabels()), false);
  assert.equal(await page.getAttribute(`${LIVE} [data-tool="peak-labels"]`, 'aria-pressed'), 'false');
  (await peakState(page)).forEach((o, i) => assert.equal(o.labels.length, 0, `off, panel ${i}`));
  assert.doesNotMatch(await page.evaluate(() => LCMS.ui.plotexport.plotToSVG(V.live())), /class="peak-labels"/);
  await page.click(`${LIVE} [data-tool="peak-labels"]`);
  await settle();
  checkPeakLabels(await peakState(page), 'on again');
  await noProblems(t);
  await t.close();
});
test('spectra: 标峰 on centroid sticks labels each stick with x.digits decimals', async () => {
  const c = await openViewer('&kind=centroid');
  await c.page.evaluate(() => LCMS.ui.viewer.showScan(9.2));
  await liveTitle(c.page, /RT 9\.2\d\d min/);
  await frames(c.page);
  await c.page.waitForTimeout(150);
  const st = await peakState(c.page);
  checkPeakLabels([st[0]], 'centroid');
  st[0].labels.forEach((l) => assert.equal((l.text.split('.')[1] || '').length, 4, `4 decimals: ${l.text}`));
  await noProblems(c);
  await c.close();
});
// 扣背景: what a panel draws against the core's subtraction of the view's own answers
async function bgCheck(page, sel, rt, bg, kind) {
  return page.evaluate(async (a) => {
    const v = LCMS.view, pp = LCMS.ui.viewer.pinPlots();
    const p = a.sel === 'live' ? LCMS.ui.viewer.plots().spectrum : pp[a.sel];
    const sc = await v.scanAt(a.rt, { polarity: -1 });
    const b = await v.spectrum(a.bg[0], a.bg[1], { polarity: -1, maxPoints: 200000 });
    const opts = a.kind === 'centroid' ? { kind: 'centroid', tol: +document.querySelector('#viewer-root [data-ctl="eic-tol"]').value,
                                          unit: document.querySelector('#viewer-root [data-ctl="eic-unit"]').value } : { kind: 'profile' };
    const want = LCMSBgSub.subtract(sc.mz, sc.y, b.mz, b.y, opts).y;
    const got = Array.from(p.spec.series[0].src.y);
    let diff = 0, neg = 0, zeros = 0;
    for (let i = 0; i < want.length; i++) { diff = Math.max(diff, Math.abs(got[i] - want[i])); if (got[i] < 0) neg++; if (got[i] === 0) zeros++; }
    const sum = (x) => Array.from(x).reduce((s, y) => s + y, 0);
    return { n: got.length, nw: want.length, diff, neg, zeros, raw: sum(sc.y), left: sum(got), scans: b.scans, label: p.spec.series[0].label,
             sub: p.el.querySelector('.lp-sub').textContent };
  }, { sel, rt, bg, kind });
}
const bgMarks = (page) => page.evaluate(() => {
  const c = LCMS.ui.viewer.plots().chrom;
  return { sticks: V.marks(c).map((m) => [m.x, m.label]), windows: (c.spec.windows || []).map((w) => [w.x0, w.x1]),
           range: c._rangeMode };
});
const bgTools = (page, sel) => page.evaluate((s) => Array.from(document.querySelectorAll(s + ' [data-tool^="bg-"]'))
  .map((b) => b.getAttribute('data-tool') + (b.getAttribute('aria-pressed') === 'true' ? '*' : '')), sel);

test('spectra: 扣背景 takes the averaged spectrum of a time range off the live spectrum (kept from scan to scan) and is pinned with it; the same spectrum with and without is two pins; 取消扣背景', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.evaluate(() => LCMS.ui.viewer.showScan(9.2));
  await liveTitle(page, /RT 9\.2\d\d min/);
  assert.deepEqual(await bgTools(page, LIVE), ['bg-pick'], 'no 取消扣背景 without a background');
  // times in either order; the background is noise only, the same noise as every scan's
  assert.deepEqual(await page.evaluate(() => LCMS.ui.viewer.setBackground('live', { rt0: 1.0, rt1: 0.5 })), { ok: true });
  let s = await bgCheck(page, 'live', 9.2, [0.5, 1.0], 'profile');
  assert.equal(s.n, s.nw);
  assert.equal(s.diff, 0, 'the core subtraction, point for point');
  assert.equal(s.neg, 0, 'nothing below zero');
  assert.ok(s.zeros > s.n * 0.5, `the noise is gone: ${s.zeros} of ${s.n} points at 0`);
  assert.ok(s.left < s.raw && s.left > s.raw * 0.5, `the peaks stay: ${s.left} of ${s.raw}`);
  assert.equal(s.label, '单次扫描 − 背景');
  const m = s.sub.match(/已扣除背景 RT 0\.500–1\.000 min（(\d+) 次扫描平均）/);
  assert.ok(m, s.sub);
  assert.equal(+m[1], s.scans);
  assert.deepEqual(await page.evaluate(() => LCMS.ui.viewer.background()), { rt0: 0.5, rt1: 1.0 });
  let mk = await bgMarks(page);
  assert.deepEqual(mk.sticks.filter((x) => /背景/.test(x[1])), [[0.5, '背景']], 'its bracket on the TIC');
  assert.equal(mk.windows.filter((w) => w[0] === 0.5 && w[1] === 1.0).length, 1);
  assert.deepEqual(await bgTools(page, LIVE), ['bg-pick', 'bg-clear']);

  // another scan: the background is still taken off
  await page.evaluate(() => LCMS.ui.viewer.showScan(9.5));
  await liveTitle(page, /RT 9\.5\d\d min/);
  s = await bgCheck(page, 'live', 9.5, [0.5, 1.0], 'profile');
  assert.equal(s.diff, 0);
  assert.equal(s.label, '单次扫描 − 背景');

  // pinned with it
  const p1 = await page.evaluate(() => LCMS.ui.viewer.pin());
  assert.equal(p1.ok, true);
  assert.deepEqual(p1.pin.bg, { rt0: 0.5, rt1: 1.0 });
  await pinsRead(page, 1);
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.pins()[0].bgApplied), true);
  s = await bgCheck(page, p1.pin.id, 9.5, [0.5, 1.0], 'profile');
  assert.equal(s.diff, 0, 'the pin draws what the live panel drew');
  assert.equal(s.label, '单次扫描 − 背景');
  assert.match(s.sub, /已扣除背景 RT 0\.500–1\.000 min/);
  assert.match(await page.textContent(`${LIVE} .lp-sub`), /已固定为谱 1/);
  assert.deepEqual(await bgTools(page, pinBox(p1.pin.id)), ['bg-pick', 'bg-clear']);
  mk = await bgMarks(page);
  assert.deepEqual(mk.sticks.filter((x) => /背景/.test(x[1])).sort(), [[0.5, '背景'], [0.5, '背景 1']]);
  const again = await page.evaluate(() => LCMS.ui.viewer.pin());
  assert.equal(again.ok, false);
  assert.match(again.reason_zh, /已固定（谱 1）/);

  // 取消扣背景 on the live panel: the data as read; the same spectrum without it is another pin
  await page.click(`${LIVE} [data-tool="bg-clear"]`);
  await page.waitForFunction(() => LCMS.ui.viewer.plots().spectrum.spec.series[0].label === '单次扫描');
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.background()), null);
  const raw = await page.evaluate(async () => {
    const sc = await LCMS.view.scanAt(9.5, { polarity: -1 }), got = LCMS.ui.viewer.plots().spectrum.spec.series[0].src.y;
    return Array.from(sc.y).every((y, i) => y === got[i]);
  });
  assert.equal(raw, true, 'the data as read again');
  assert.doesNotMatch(await page.textContent(`${LIVE} .lp-sub`), /已固定|背景/);
  assert.deepEqual(await bgTools(page, LIVE), ['bg-pick']);
  mk = await bgMarks(page);
  assert.deepEqual(mk.sticks.filter((x) => /背景/.test(x[1])), [[0.5, '背景 1']], 'only the pin\'s bracket');
  const p2 = await page.evaluate(() => LCMS.ui.viewer.pin());
  assert.equal(p2.ok, true);
  assert.equal(p2.pin.slot, 2);
  assert.equal(p2.pin.bg, undefined);
  await pinsRead(page, 2);
  // pin 1 without its background would be pin 2: refused, pin 1 keeps it
  const dup = await page.evaluate((id) => LCMS.ui.viewer.setBackground(id, null), p1.pin.id);
  assert.equal(dup.ok, false);
  assert.match(dup.reason_zh, /与谱 2 相同/);
  assert.deepEqual(await page.evaluate((id) => LCMS.ui.viewer.pins().find((p) => p.id === id).bg, p1.pin.id), { rt0: 0.5, rt1: 1.0 });
  // a background with no scan of the polarity: the spectrum stays as read, and says so
  const none = await page.evaluate(() => LCMS.ui.viewer.setBackground('live', { rt0: 40, rt1: 41 }));
  assert.equal(none.ok, false);
  assert.match(none.reason_zh, /背景范围内没有该极性的扫描/);
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.plots().spectrum.spec.series[0].label), '单次扫描');
  assert.match(await page.textContent(`${LIVE} .lp-sub`), /背景范围内没有该极性的扫描，未扣除背景/);
  await page.evaluate(() => LCMS.ui.viewer.setBackground('live', null));
  // a spectrum with nothing but background: nothing left, and says why
  await page.evaluate(() => LCMS.ui.viewer.showRange(0.5, 1.0));
  await liveTitle(page, /显示用平均谱 · RT 0\.500–1\.000/);
  assert.equal((await page.evaluate(() => LCMS.ui.viewer.setBackground('live', { rt0: 0.5, rt1: 1.0 }))).ok, true);
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.plots().spectrum.spec.series.length), 0);
  assert.equal(await page.textContent(`${LIVE} .lp-empty`), '扣除背景后没有信号');
  await noProblems(t);
  await t.close();
});

test('spectra: 扣背景 on a pin by its button — a plain drag on the TIC picks the range (no zoom), Esc or the button again cancels; the zoomed detail loses the background read over the same m/z range', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.evaluate(() => LCMS.ui.viewer.addPin({ kind: 'range', rt0: 9, rt1: 10, polarity: -1 }));
  await pinsRead(page, 1);
  const id = await page.evaluate(() => LCMS.ui.viewer.pins()[0].id);
  const box = pinBox(id);
  // pressed while picking; the TIC is in range mode; Esc ends it
  await page.click(`${box} [data-tool="bg-pick"]`);
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.backgroundPick()), id);
  assert.deepEqual(await bgTools(page, box), ['bg-pick*']);
  assert.equal((await bgMarks(page)).range, true);
  await page.keyboard.press('Escape');
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.backgroundPick()), null);
  assert.deepEqual(await bgTools(page, box), ['bg-pick']);
  assert.equal((await bgMarks(page)).range, false);
  // the button again cancels too
  await page.click(`${box} [data-tool="bg-pick"]`);
  await page.click(`${box} [data-tool="bg-pick"]`);
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.backgroundPick()), null);
  // picked by a plain drag on the TIC: the TIC keeps its range, the live spectrum stays
  await page.click(`${box} [data-tool="bg-pick"]`);
  const before = await page.evaluate(() => ({ x: LCMS.ui.viewer.plots().chrom.getXRange().slice(), live: V.live().spec.title }));
  const tb = await overBox(page, TIC);
  await drag(page, tb, 0.03, 0.08);
  await page.waitForFunction((pid) => { const p = LCMS.ui.viewer.pins().find((q) => q.id === pid); return p && p.bg && p.bgApplied; }, id, { timeout: 10000 });
  const after = await page.evaluate(() => ({ x: LCMS.ui.viewer.plots().chrom.getXRange().slice(), live: V.live().spec.title }));
  assert.deepEqual(after, before, 'no zoom, no new live spectrum');
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.backgroundPick()), null);
  const bg = await page.evaluate((pid) => LCMS.ui.viewer.pins().find((q) => q.id === pid).bg, id);
  const span = before.x[1] - before.x[0];
  assert.ok(Math.abs(bg.rt0 - (before.x[0] + 0.03 * span)) < span * 0.01 && Math.abs(bg.rt1 - (before.x[0] + 0.08 * span)) < span * 0.01,
            `the dragged times: ${JSON.stringify(bg)} of ${before.x}`);
  await frames(page);
  assert.equal(await page.evaluate((pid) => LCMS.ui.viewer.pinPlots()[pid].spec.series[0].label, id), '平均谱 − 背景');
  assert.deepEqual(await bgTools(page, box), ['bg-pick', 'bg-clear']);
  assert.deepEqual((await bgMarks(page)).sticks.filter((x) => /背景/.test(x[1])), [[bg.rt0, '背景 1']]);

  // zoomed in: the detail and the background over the same m/z range and number of points
  await page.evaluate(() => {
    window.CALLS = [];
    const f = LCMS.view.spectrum;
    LCMS.view.spectrum = function (a, b, o) {
      return Promise.resolve(f.call(this, a, b, o)).then((r) => { if (o && o.channel) CALLS.push({ a, b, o: Object.assign({}, o), r }); return r; });
    };
  });
  await page.evaluate((pid) => LCMS.ui.viewer.pinPlots()[pid].setXRange(1000, 1012, { group: false }), id);
  await page.waitForFunction((pid) => {
    const p = LCMS.ui.viewer.pinPlots()[pid], d = p.detailState();
    return d.layer && !d.pending && CALLS.some((c) => c.o.channel === 'viewer-pin-' + pid + '-detail-bg');
  }, id, { timeout: 10000 });
  const z = await page.evaluate((pid) => {
    const p = LCMS.ui.viewer.pinPlots()[pid];
    const main = CALLS.filter((c) => c.o.channel === 'viewer-pin-' + pid + '-detail').pop();
    const back = CALLS.filter((c) => c.o.channel === 'viewer-pin-' + pid + '-detail-bg').pop();
    const want = LCMSBgSub.subtract(main.r.mz, main.r.y, back.r.mz, back.r.y, { kind: 'profile' }).y;
    const xs = p.table[0], ys = p.table[1];
    let hit = 0, bad = 0;
    for (let i = 0; i < main.r.mz.length; i++) {
      const k = xs.indexOf(main.r.mz[i]);
      if (k < 0) continue;
      hit++;
      if (ys[k] !== want[i]) bad++;
    }
    return { same: JSON.stringify(main.o.mzRange) === JSON.stringify(back.o.mzRange) && main.o.maxPoints === back.o.maxPoints,
             times: [back.a, back.b], pol: back.o.polarity, hit, n: main.r.mz.length, bad, raw: main.r.y.reduce((s, y) => s + y, 0),
             left: want.reduce((s, y) => s + y, 0) };
  }, id);
  assert.equal(z.same, true, 'the same m/z range and points');
  assert.deepEqual(z.times, [bg.rt0, bg.rt1]);
  assert.equal(z.pol, -1);
  assert.ok(z.hit > 0 && z.hit === z.n, `the detail drawn: ${z.hit} of ${z.n}`);
  assert.equal(z.bad, 0, 'each point less its background');
  assert.ok(z.left < z.raw, `${z.left} < ${z.raw}`);

  // 取消扣背景 on the pin: read again as it is, its m/z range kept
  await page.click(`${box} [data-tool="bg-clear"]`);
  await page.waitForFunction((pid) => LCMS.ui.viewer.pinPlots()[pid] && LCMS.ui.viewer.pinPlots()[pid].spec.series[0].label === '平均谱', id, { timeout: 10000 });
  const r = await page.evaluate((pid) => LCMS.ui.viewer.pinPlots()[pid].getXRange(), id);
  assert.ok(Math.abs(r[0] - 1000) < 1e-6 && Math.abs(r[1] - 1012) < 1e-6, `kept: ${r}`);
  assert.equal(await page.evaluate((pid) => LCMS.ui.viewer.pins().find((q) => q.id === pid).bg, id), undefined);
  assert.deepEqual((await bgMarks(page)).sticks.filter((x) => /背景/.test(x[1])), []);
  await noProblems(t);
  await t.close();
});

test('spectra: 扣背景 on centroid sticks takes the tallest background stick within the EIC tolerance', async () => {
  const c = await openViewer('&kind=centroid');
  await c.page.evaluate(() => LCMS.ui.viewer.showScan(9.2));
  await liveTitle(c.page, /RT 9\.2\d\d min/);
  assert.equal((await c.page.evaluate(() => LCMS.ui.viewer.setBackground('live', { rt0: 8.6, rt1: 8.8 }))).ok, true);
  const s = await bgCheck(c.page, 'live', 9.2, [8.6, 8.8], 'centroid');
  assert.equal(s.diff, 0);
  assert.equal(s.neg, 0);
  assert.ok(s.left < s.raw, `${s.left} < ${s.raw}`);
  assert.equal(s.label, '单次扫描 − 背景');
  await noProblems(c);
  await c.close();
});
test('pinned spectra: 相对强度 labels — 3 significant digits, bold, 「低信号」 below 5 % of the largest, moved left over a peak at the right edge (in the SVG too)', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.evaluate(() => {
    window.TEXTS = [];
    const f = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (s, x) { TEXTS.push({ s: String(s), x: x, c: this.canvas, w: this.canvas.width, font: this.font, color: this.fillStyle }); return f.apply(this, arguments); };
    const v = LCMS.ui.viewer;
    v.setYMode('rel');
    v.addPin({ kind: 'scan', rt: 9.2, polarity: -1 });                  // the apex
    v.addPin({ kind: 'range', rt0: 0.5, rt1: 1.0, polarity: -1 });     // noise only
  });
  await pinsRead(page, 2);
  await page.evaluate(() => LCMS.ui.viewer.showScan(9.2));
  await frames(page);
  await page.waitForTimeout(150);
  const labels = await page.evaluate(() => V.pins().map((o) => ({ rt: o.d.rt, lab: o.p.yRefLabel(), ref: o.p.yRef(), fmt: LCMS.ui.plots.fmtRef(o.p.yRef()) })));
  const apex = labels.find((l) => l.rt === 9.2), noise = labels.find((l) => l.rt == null);
  assert.equal(apex.lab.low, false);
  assert.equal(apex.lab.text, '100 % = ' + apex.fmt);
  assert.match(apex.fmt, /^\d\.\d\de\d+$/, `3 significant digits with an exponent: ${apex.fmt}`);
  assert.equal(noise.lab.low, true, 'the noise panel is flagged');
  assert.match(noise.lab.text, /^100 % = \d\.\d\de\d+ · 低信号（为最高者的 (<0\.1|\d+(\.\d)?) %）$/, noise.lab.text);
  assert.deepEqual(await page.evaluate(() => [1234.5, 7239.63, 29.99, 1.05e5, 0.5].map(LCMS.ui.plots.fmtRef)), ['1.23e3', '7.24e3', '3.00e1', '1.05e5', '5.00e-1']);
  const drawn = await page.evaluate((s) => TEXTS.filter((x) => (x.s === s.a || x.s === s.n) && V.pins().some((o) => o.p.u.ctx.canvas === x.c)).map((x) => ({ s: x.s, bold: /^(600|bold)/.test(x.font), color: x.color })), { a: apex.lab.text, n: noise.lab.text });
  const da = drawn.find((x) => x.s === apex.lab.text), dn = drawn.find((x) => x.s === noise.lab.text);
  assert.ok(da && dn, 'both labels drawn');
  assert.ok(da.bold && dn.bold, 'in bold');
  assert.notEqual(dn.color, da.color, 'the low one in its own colour');
  // the apex panel zoomed so that its base peak is at the right edge: the label goes left
  const where = await page.evaluate(() => {
    const p = V.pins().find((o) => o.d.rt === 9.2).p, xs = p.table[0], ys = p.table[1];
    let b = 0; for (let i = 1; i < ys.length; i++) if (ys[i] > ys[b]) b = i;
    return xs[b];
  });
  await page.evaluate((x) => { TEXTS.length = 0; V.pins().find((o) => o.d.rt === 9.2).p.setXRange(x - 1.5, x + 0.004); }, where);
  await frames(page);
  await page.waitForTimeout(150);
  const left = await page.evaluate(() => {
    const p = V.pins().find((o) => o.d.rt === 9.2).p, lab = p.yRefLabel().text;
    const d = TEXTS.filter((x) => x.s === lab && x.c === p.u.ctx.canvas).pop();
    const svg = LCMS.ui.plotexport.plotToSVG(p), m = /<g class="yref"><rect x="([\d.]+)"/.exec(svg), w = +/<svg[^>]* width="([\d.]+)"/.exec(svg)[1];
    return { refLeft: p._refLeft, x: d && d.x / d.w, svgX: m && +m[1] / w };
  });
  assert.equal(left.refLeft, true, 'moved left');
  assert.ok(left.x < 0.3, `drawn at the left: ${left.x}`);
  assert.ok(left.svgX < 0.3, `and in the SVG: ${left.svgX}`);
  await noProblems(t);
  await t.close();
});

test('pinned spectra: a toast for each outcome and the count on 固定此谱; a click on a pinned peak keeps the page where it is and says where the EIC is; the live panel keeps its zoomed detail when pinned', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.evaluate(() => { window.TOASTS = []; LCMS.ui.toast = (text, kind) => TOASTS.push([text, kind]); });
  await page.evaluate(() => LCMS.ui.viewer.showScan(8));
  await liveTitle(page, /扫描 #480 /);
  assert.equal(await page.textContent(`${LIVE} [data-tool="pin"]`), '固定此谱');
  await page.click(`${LIVE} [data-tool="pin"]`);
  await pinsRead(page, 1);
  await page.waitForFunction((s) => document.querySelector(s).textContent === '固定此谱（1/8）', `${LIVE} [data-tool="pin"]`);
  await page.click(`${LIVE} [data-tool="pin"]`);   // the same spectrum again
  await page.evaluate(() => [1, 2, 3, 4, 5, 6, 7, 9].forEach((k) => LCMS.ui.viewer.addPin({ kind: 'scan', rt: k + 0.5, polarity: -1 })));
  await pinsRead(page, 8);
  const toasts = await page.evaluate(() => TOASTS.slice());
  assert.deepEqual(toasts[0], ['已固定为谱 1（− RT 8.000）；对比谱图 1/8', 'ok']);
  assert.deepEqual(toasts[1], ['该谱图已固定（谱 1）', 'warn']);
  assert.deepEqual(toasts[8], ['已固定为谱 8（− RT 7.500）；对比谱图 8/8', 'ok']);
  assert.equal(toasts[9][1], 'warn');
  assert.match(toasts[9][0], /^最多固定 8 张谱图/);
  assert.equal(await page.textContent(`${LIVE} [data-tool="pin"]`), '固定此谱（8/8）');

  // a peak clicked on the third panel: the EIC is made, the panel stays where it was
  const id = await page.evaluate(() => V.pins()[2].d.id);
  await page.locator(pinBox(id)).scrollIntoViewIfNeeded();
  await frames(page);
  const peak = await page.evaluate((i) => {
    const p = LCMS.ui.viewer.pinPlots()[i], xs = p.table[0], ys = p.table[1];
    let b = 0; for (let k = 1; k < ys.length; k++) if (ys[k] > ys[b]) b = k;
    return { x: xs[b], left: p.u.valToPos(xs[b], 'x'), top: p.u.valToPos(ys[b] * 0.5, 'y') };
  }, id);
  const top0 = (await page.locator(pinBox(id)).boundingBox()).y;
  const pb = await overBox(page, pinBox(id));
  await page.mouse.click(pb.x + peak.left, pb.y + peak.top);
  await page.waitForFunction(() => LCMS.ui.viewer.eics().length === 1, null, { timeout: 5000 });
  await page.waitForTimeout(400);
  const top1 = (await page.locator(pinBox(id)).boundingBox()).y;
  assert.ok(Math.abs(top1 - top0) < 30, `the clicked panel stays in view: ${top0} -> ${top1}`);
  assert.ok(await page.evaluate(() => TOASTS.some((x) => /^已提取 EIC：m\/z \d+\.\d{4}（见下方 EIC 图）$/.test(x[0]) && x[1] === 'ok')), 'a toast says where the EIC is');

  // the live spectrum zoomed so that its detail layer shows, then pinned: the layer stays
  await page.evaluate(() => LCMS.ui.viewer.clearPins());
  await pinsRead(page, 0);
  await page.evaluate(async () => { LCMS.ui.viewer.setLinked(true); await LCMS.ui.viewer.showRange(9.0, 9.4); });
  await frames(page);
  await page.evaluate(() => V.live().setXRange(1082.9, 1083.6));
  await page.waitForFunction(() => V.live().detailState().layer, null, { timeout: 5000 });
  const kept = await page.evaluate(async () => {
    const p0 = V.live(), layer = p0.detailState().layer;
    LCMS.ui.viewer.pin();
    await new Promise((r) => setTimeout(r, 30));
    return { same: V.live() === p0, layer: !!V.live().detailState().layer, lo: V.live().detailState().layer && V.live().detailState().layer.lo === layer.lo,
             label: V.live().el.querySelector('[data-tool="pin"]').textContent };
  });
  assert.deepEqual(kept, { same: true, layer: true, lo: true, label: '固定此谱（1/8）' }, 'the zoomed points stay drawn while the toolbar changes');
  await noProblems(t);
  await t.close();
});

test('pinned spectra: 紧凑 fits eight panels into the viewer (inner panels without m/z tick labels), the bar stays at the top while they scroll; kept in this browser', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.evaluate(() => [7, 7.5, 8, 8.5, 9, 9.5, 10, 10.5].forEach((k) => LCMS.ui.viewer.addPin({ kind: 'scan', rt: k, polarity: -1 })));
  await pinsRead(page, 8);
  const measure = () => page.evaluate(() => {
    const root = document.getElementById('viewer-root');
    const boxes = Array.from(document.querySelectorAll('#viewer-root .vw-pinbox')).map((b) => b.getBoundingClientRect().height);
    return { client: root.clientHeight, sum: boxes.reduce((a, b) => a + b, 0), bar: document.querySelector('#viewer-root .vw-pins').getBoundingClientRect().height,
             n: boxes.length, ticks: V.pins().map((o) => !!o.p.spec.x.hideTicks), min: Math.min(...V.pins().map((o) => o.p.u.bbox.height / devicePixelRatio)) };
  });
  const loose = await measure();
  assert.ok(loose.sum + loose.bar > loose.client, `without 紧凑 the eight do not fit: ${loose.sum} + ${loose.bar} vs ${loose.client}`);
  await page.check('#viewer-root [data-ctl="pin-compact"]');
  await page.waitForFunction(() => LCMS.ui.viewer.compact());
  await frames(page);
  const tight = await measure();
  assert.equal(tight.n, 8);
  assert.ok(tight.sum + tight.bar <= tight.client + 2, `with 紧凑 they fit: ${tight.sum} + ${tight.bar} vs ${tight.client}`);
  assert.deepEqual(tight.ticks, [true, true, true, true, true, true, true, false], 'm/z tick labels on the lowest only');
  assert.ok(tight.min >= 20, `each plot area keeps some height: ${tight.min}`);
  assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem('lcmsdeconv.web.viewer')).compact), true, 'kept in this browser');
  // scrolled past the bar: it stays at the top of the viewer
  const stick = await page.evaluate(async () => {
    const root = document.getElementById('viewer-root'), area = root.querySelector('.vw-pinarea');
    root.scrollTop = area.getBoundingClientRect().top - root.getBoundingClientRect().top + root.scrollTop + 150;
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    return { bar: root.querySelector('.vw-pins').getBoundingClientRect().top, root: root.getBoundingClientRect().top, scrolled: root.scrollTop > 0 };
  });
  assert.ok(stick.scrolled && Math.abs(stick.bar - stick.root) <= 1, `the bar at the top: ${stick.bar} vs ${stick.root}`);
  // the y mode from the bar
  await page.selectOption('#viewer-root [data-ctl="pin-ymode"]', 'common');
  await page.waitForFunction(() => LCMS.ui.viewer.yMode() === 'common');
  await page.uncheck('#viewer-root [data-ctl="pin-compact"]');
  await page.waitForFunction(() => !LCMS.ui.viewer.compact());
  await frames(page);
  const back = await measure();
  assert.deepEqual(back.ticks, [false, false, false, false, false, false, false, false]);
  assert.ok(back.sum > tight.sum * 1.5, 'the panels are as high as before');
  await noProblems(t);
  await t.close();
});

test('pinned spectra on the RT plots: every number is drawn (close pins, a narrow page), scans as dashed lines, ranges as bracketed bands', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.evaluate(() => {
    window.TEXTS = [];
    const f = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (s) {
      const pl = this.canvas.closest('.lp-plot');
      if (pl && pl.getAttribute('data-plot') === 'tic') TEXTS.push(String(s));
      return f.apply(this, arguments);
    };
    const v = LCMS.ui.viewer;
    v.addPin({ kind: 'range', rt0: 2.4, rt1: 2.8, polarity: -1 });
    [2.5833, 2.6, 2.6167].forEach((k) => v.addPin({ kind: 'scan', rt: k, polarity: -1 }));
    v.addPin({ kind: 'scan', rt: 9.2, polarity: -1 });
    v.addPin({ kind: 'scan', rt: 9.2167, polarity: -1 });
  });
  await pinsRead(page, 6);
  const drawnAll = async () => {
    await page.evaluate(() => { TEXTS.length = 0; LCMS.ui.viewer.plots().chrom.u.redraw(false); });
    await frames(page);
    return page.evaluate(() => ['1', '2', '3', '4', '5', '6'].filter((k) => !TEXTS.includes(k)));
  };
  assert.deepEqual(await drawnAll(), [], 'no number left out at 1366 px');
  const spec = await page.evaluate(() => {
    const c = LCMS.ui.viewer.plots().chrom.spec, P = LCMS.ui.plots;
    const mine = (s) => LCMS.ui.viewer.pins().some((d) => P.color(P.cssVar('--plot-cat-' + d.slot)) === P.color(s.color));
    return { sticks: (c.sticks || []).filter(mine).map((s) => ({ label: s.label, dash: !!s.dash, keep: !!s.keepLabel })),
             windows: (c.windows || []).filter(mine).map((w) => ({ edge: !!w.edge, alpha: w.alpha })) };
  });
  assert.ok(spec.sticks.filter((s) => s.label && s.label !== '1').every((s) => s.dash && s.keep), `scan marks dashed, labels kept: ${JSON.stringify(spec.sticks)}`);
  assert.ok(spec.sticks.some((s) => s.label === '1' && s.keep), 'the range has its number');
  assert.ok(spec.windows.length === 1 && spec.windows[0].edge && spec.windows[0].alpha < 0.1, `the range a light band with edges: ${JSON.stringify(spec.windows)}`);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(400);
  assert.deepEqual(await drawnAll(), [], 'no number left out at 390 px');
  await noProblems(t);
  await t.close();
});

test('pinned spectra: one spectrum within half the scan interval — a neighbouring scan of a fast run is another; P typed in a field pins nothing; the viewer gives the lowest free slot', async () => {
  const t = await openViewer();
  const { page } = t;
  assert.ok(near(await page.evaluate(() => LCMS.ui.viewer.tol()), 1e-4), 'at most 1e-4 min');
  const r = await page.evaluate(() => [8, 8 + 0.5e-4, 8 + 2e-4].map((k) => LCMS.ui.viewer.addPin({ kind: 'scan', rt: k, polarity: -1 })).map((x) => [x.ok, x.reason_zh || '']));
  assert.deepEqual(r, [[true, ''], [false, '该谱图已固定（谱 1）'], [true, '']], 'within 1e-4 min the same; 2e-4 min apart two');
  // the viewer's own slot rule (no store here to repair it): the lowest free one
  await pinsRead(page, 2);
  await page.evaluate(() => LCMS.ui.viewer.addPin({ kind: 'scan', rt: 9, polarity: -1 }));
  await page.evaluate(() => LCMS.ui.viewer.removePin(LCMS.ui.viewer.pins().find((d) => d.slot === 2).id));
  const slots = await page.evaluate(() => [LCMS.ui.viewer.addPin({ kind: 'scan', rt: 10, polarity: -1 }).pin.slot, LCMS.ui.viewer.addPin({ kind: 'scan', rt: 11, polarity: -1 }).pin.slot]);
  assert.deepEqual(slots, [2, 4]);
  // P while typing in a field of the page that lets keys through: no pin; elsewhere: a pin
  await page.evaluate(() => { LCMS.ui.viewer.clearPins(); return LCMS.ui.viewer.showScan(8); });
  await pinsRead(page, 0);
  await page.evaluate(() => { const i = document.createElement('input'); i.id = 'free-text'; document.getElementById('viewer-root').appendChild(i); });
  await page.focus('#free-text');
  await page.keyboard.press('p');
  await page.keyboard.press('P');
  await page.waitForTimeout(200);
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.pins().length), 0, 'typing P pins nothing');
  assert.equal(await page.inputValue('#free-text'), 'pP');
  await page.evaluate(() => document.activeElement.blur());
  await page.keyboard.press('p');
  await pinsRead(page, 1);

  // a fast run (a scan every 5e-5 min, 3 ms): neighbouring scans are two spectra
  await page.evaluate(() => {
    const c = LCMS.view.chromatograms;
    LCMS.view.chromatograms = () => Promise.resolve(c.call(LCMS.view)).then((list) => list.map((x) => Object.assign({}, x, { t: Float64Array.from(x.t, (v) => v * 0.003) })));
    LCMS.bus.emit('run:opened', { runInfo: LCMS.store.bundle.run });
  });
  await page.waitForFunction(() => LCMS.ui.viewer.tol() < 1e-4, null, { timeout: 10000 });
  const fast = await page.evaluate(() => ({ tol: LCMS.ui.viewer.tol(),
    r: [0.03, 0.03005, 0.03001].map((k) => LCMS.ui.viewer.addPin({ kind: 'scan', rt: k, polarity: -1 }).ok) }));
  assert.ok(near(fast.tol, 2.5e-5, 1e-6), `half of 5e-5 min: ${fast.tol}`);
  assert.deepEqual(fast.r, [true, true, false], 'the next scan is another; 0.2 of an interval is the same');
  await noProblems(t);
  await t.close();
});

test('pinned spectra with two polarities: a note on a pin of the other polarity records that spectrum; 跳转 with the pin hidden shows it in its polarity; an older note without a spectrum stays on the live panel', async () => {
  const t = await openViewer('&pols=2');
  const { page } = t;
  await page.evaluate(() => LCMS.ui.viewer.addPin({ kind: 'scan', rt: 8, polarity: -1 }));
  await pinsRead(page, 1);
  await page.selectOption('#viewer-root [data-ctl="polarity"]', '1');
  await page.evaluate(() => LCMS.ui.viewer.showScan(9.2));
  await liveTitle(page, /RT 9\.\d{3} min/);
  const id = await page.evaluate(() => V.pins()[0].d.id);
  const sel = pinBox(id);
  await page.click(`${sel} [data-tool="add-note"]`);
  const nb = await overBox(page, sel);
  await page.mouse.click(nb.x + nb.width * 0.5, nb.y + nb.height * 0.5);
  await page.fill(`${sel} .lp-prompt input`, '负离子标注');
  await page.press(`${sel} .lp-prompt input`, 'Enter');
  await page.waitForFunction(() => LCMS.store.review.notes.some((n) => n.text === '负离子标注'));
  const n = await page.evaluate(() => LCMS.store.review.notes.find((x) => x.text === '负离子标注'));
  assert.equal(n.polarity, -1, 'the pin\'s polarity, not the one shown');
  assert.deepEqual([n.spectrum.kind, n.spectrum.polarity], ['scan', -1]);
  assert.ok(near(n.spectrum.rt, 8, 1e-6));
  assert.equal(await page.evaluate(() => (V.live().spec.notes || []).some((x) => x.text === '负离子标注')), false, 'not on the live spectrum');
  // the pin hidden, 跳转: negative again, the scan at 8 min as the live spectrum, zoomed at the note
  await page.evaluate((i) => LCMS.ui.viewer.setPinHidden(i, true), id);
  await pinsRead(page, 1);
  await page.click('#viewer-root .vw-notes li:has-text("负离子标注") button:has-text("跳转")');
  await liveTitle(page, /RT 8\.000 min/);
  await page.waitForFunction(() => { const r = V.live().getXRange(); return r[1] - r[0] < 10; }, null, { timeout: 5000 });
  const jump = await page.evaluate(() => ({ pol: document.querySelector('#viewer-root [data-ctl="polarity"]').value, r: V.live().getXRange(),
                                            on: (V.live().spec.notes || []).some((x) => x.text === '负离子标注') }));
  assert.equal(jump.pol, '-1', 'switched to the note\'s polarity');
  assert.ok(near(jump.r[0], n.x - 2, 1e-6) && near(jump.r[1], n.x + 2, 1e-6), `zoomed at the note: ${jump.r} for ${n.x}`);
  assert.equal(jump.on, true, 'shown on the live spectrum, which is now that scan');
  // an older note: no polarity, no spectrum: on the live panel, not on a pin
  await page.evaluate((i) => LCMS.ui.viewer.setPinHidden(i, false), id);
  await pinsRead(page, 1);
  await page.evaluate(() => LCMS.store.addNote({ scope: 'viewer', plot: 'spectrum', x: 1100, text: '旧标注' }));
  await page.waitForFunction(() => (V.live().spec.notes || []).some((x) => x.text === '旧标注'));
  assert.equal(await page.evaluate(() => V.pins().some((o) => (o.p.spec.notes || []).some((x) => x.text === '旧标注'))), false);
  await noProblems(t);
  await t.close();
});

test('pinned spectra: 跳转 to a note on a panel above the view stops that panel below the bar of pins, its title in sight', async () => {
  const t = await openViewer();
  const { page } = t;
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.evaluate(() => [7, 7.5, 8, 8.5, 9, 9.5].forEach((k) => LCMS.ui.viewer.addPin({ kind: 'scan', rt: k, polarity: -1 })));
  await pinsRead(page, 6);
  const d = await page.evaluate(() => LCMS.ui.viewer.pins()[0]);
  await page.evaluate((p) => LCMS.store.addNote({ scope: 'viewer', plot: 'spectrum', x: 1100, text: '顶部面板标注', polarity: p.polarity,
                                                  spectrum: { kind: 'scan', rt: p.rt, polarity: p.polarity } }), d);
  const go = '#viewer-root .vw-notes li:has-text("顶部面板标注") button:has-text("跳转")';
  await page.waitForSelector(go);
  // the list at the bottom: the first panel is far above the view
  await page.evaluate(() => { const r = document.getElementById('viewer-root'); r.scrollTop = r.scrollHeight; });
  await frames(page);
  await page.click(go);
  const sel = `#viewer-root .vw-pinbox[data-pin="${d.id}"]`;
  await page.waitForFunction((s) => { const r = LCMS.ui.viewer.pinPlots(); return Object.values(r).some((p) => p.getXRange()[1] - p.getXRange()[0] < 10); }, sel, { timeout: 5000 });
  await frames(page);
  await frames(page);
  const at = await page.evaluate((s) => {
    const root = document.getElementById('viewer-root'), bar = root.querySelector('.vw-pins'), box = root.querySelector(s);
    const title = box.querySelector('.lp-t');
    return { bar: bar.getBoundingClientRect().bottom, box: box.getBoundingClientRect().top, title: title.getBoundingClientRect().top,
             root: root.getBoundingClientRect(), sticky: getComputedStyle(bar).position };
  }, sel);
  assert.equal(at.sticky, 'sticky');
  assert.ok(at.box >= at.bar - 0.5, `the panel starts below the bar: ${at.box} vs ${at.bar}`);
  assert.ok(at.title >= at.bar && at.title < at.root.bottom, `its title in sight: ${at.title} (bar ${at.bar})`);
  await noProblems(t);
  await t.close();
});
test('pinned spectra of a centroid run: sticks without dots, the relative axis and the stacked SVG', async () => {
  const t = await openViewer('&kind=centroid');
  const { page } = t;
  await page.evaluate(async () => {
    await LCMS.ui.viewer.showScan(9.2);
    LCMS.ui.viewer.pin();
    await LCMS.ui.viewer.showRange(9, 9.5);
    LCMS.ui.viewer.pin();
  });
  await pinsRead(page, 2);
  const r = await page.evaluate(() => V.pins().map(({ p }) => ({ style: p.spec.series[0].style, dots: p.markerIndices(1), values: p.u.axes[1]._values.slice(), yRef: p.yRef(), n: p.table[0].length })));
  r.forEach((o, i) => {
    assert.equal(o.style, 'sticks', `pin ${i + 1} drawn as sticks`);
    assert.equal(o.dots, null, 'no dots on sticks');
    assert.ok(o.n > 0 && o.yRef > 0);
    assert.equal(o.values[o.values.length - 1], '100');
  });
  const svg = await page.evaluate(() => LCMS.ui.plotexport.stackToSVG(V.pins().map((o) => ({ plot: o.p })), { sharedX: true }));
  assert.equal((svg.match(/<svg[\s>]/g) || []).length, 3);
  assert.equal(await page.evaluate((s) => new DOMParser().parseFromString(s, 'image/svg+xml').getElementsByTagName('parsererror').length, svg), 0);
  await noProblems(t);
  await t.close();
});

test('pinned spectra: no run open refuses; a range between two scans pins the nearest scan; a range outside the run gives an empty panel outside the group', async () => {
  const t = await openViewer();
  const { page } = t;
  // a time range holding no scan: the nearest one, said so, and pinned as that scan
  await page.evaluate(() => LCMS.ui.viewer.showRange(8.003, 8.006));
  await page.waitForFunction(() => /最近一次扫描/.test(document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-sub').textContent), null, { timeout: 5000 });
  const p = await page.evaluate(() => LCMS.ui.viewer.pin());
  assert.equal(p.ok, true);
  assert.equal(p.pin.kind, 'scan');
  assert.ok(near(p.pin.rt, 8), `the scan at 8 min: ${p.pin.rt}`);
  await pinsRead(page, 1);
  // outside the run
  const out = await page.evaluate(() => LCMS.ui.viewer.addPin({ kind: 'range', rt0: 30, rt1: 31, polarity: -1 }));
  assert.equal(out.ok, true);
  await pinsRead(page, 2);
  const e = await page.evaluate((i) => {
    const pl = LCMS.ui.viewer.pinPlots()[i];
    return { found: LCMS.ui.viewer.pins().find((d) => d.id === i).found, n: pl.table[0].length, key: pl.spec.syncKey || null,
             text: pl.el.querySelector('.lp-empty').textContent, shown: getComputedStyle(pl.el.querySelector('.lp-empty')).display !== 'none' };
  }, out.pin.id);
  assert.deepEqual(e, { found: false, n: 0, key: null, text: '该时间范围内没有该极性的扫描', shown: true });
  await noProblems(t);
  await t.close();

  // no run open: no pin button, no bar, and pin() says why
  const u = await openViewer('&store=1');
  await u.page.evaluate(() => { LCMS.store.runInfo = null; LCMS.store.bundle = null; LCMS.ui.viewer.reset(); return LCMS.ui.viewer.init(); });
  assert.match(await u.page.textContent('#viewer-root .vw-msg'), /尚未打开数据文件/);
  assert.equal(await u.page.locator('#viewer-root [data-tool="pin"]:visible').count(), 0);
  assert.equal(await u.page.locator(`${BAR}:visible`).count(), 0);
  const none = await u.page.evaluate(() => LCMS.ui.viewer.pin());
  assert.deepEqual([none.ok, none.reason_zh], [false, '尚未打开数据文件']);
  await noProblems(u);
  await u.close();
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
  test(`the page's example data (?mock=1, ${run}) draws in the review and the viewer`, { skip: (!fs.existsSync(MOCK_API) && 'web/app/src/mock_api.js not there') || fixtureSkip('mock_data') || false }, async () => {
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
