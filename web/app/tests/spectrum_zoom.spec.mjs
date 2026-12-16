// Tests of the zoomed spectrum in the review and the free viewer, on the page's example data
// (?mock=1: web/app/src/mock_api.js answers LCMS.view, the species' spectrum from spectrum_core.js)
// in headless Chromium from file://:
//
//   PLAYWRIGHT_MODULE=<path to playwright/index.mjs> node --test web/app/tests/spectrum_zoom.spec.mjs
//
// The example run's scans are thinned (fixtures/make_mock_data.py), so the points computed again
// differ from the result's: these tests check what is asked and that the answer is drawn, not the
// values (web/app/tests/spectrum_core.test.mjs compares the values with the engine's).

import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { fixtureSkip } from './fixtures/ensure_fixtures.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const HARNESS = pathToFileURL(path.join(HERE, 'plots_harness.html')).href;
const MOCK_API = path.join(HERE, '..', 'src', 'mock_api.js');
const SKIP = (!fs.existsSync(MOCK_API) && 'web/app/src/mock_api.js not there') || fixtureSkip('mock_data') || false;
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');

let browser;
before(async () => { browser = await chromium.launch(); });
after(async () => { if (browser) await browser.close(); });

async function open(mode, extra = '') {
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 } });
  const page = await context.newPage();
  const problems = [];
  page.on('console', (m) => { if (m.type() === 'error') problems.push('console: ' + m.text()); });
  page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
  await page.goto(`${HARNESS}?mode=${mode}&mock=1&fast=1${extra}`);
  await page.waitForFunction(() => window.HARNESS && window.HARNESS.ready, null, { timeout: 30000 });
  return { page, problems, close: () => context.close() };
}
async function noProblems(t) {
  const errs = await t.page.evaluate(() => window.HARNESS.errors);
  assert.deepEqual(t.problems.concat(errs), [], 'no console errors');
}
// records the calls of LCMS.view[name] (the arguments, and the answer or error code); with
// firstMax, a 'spectrum' call without an m/z range asks for at most that many points
async function spy(page, name, firstMax) {
  await page.evaluate(([n, cap]) => {
    const v = LCMS.view, orig = v[n];
    window.__calls = window.__calls || {};
    const list = window.__calls[n] = [];
    v[n] = function () {
      if (cap && n === 'spectrum' && arguments[2] && !arguments[2].mzRange) arguments[2] = Object.assign({}, arguments[2], { maxPoints: cap });
      const rec = { args: JSON.parse(JSON.stringify(Array.from(arguments))) };
      list.push(rec);
      return Promise.resolve(orig.apply(v, arguments)).then((r) => { rec.points = r && r.points; rec.n = r && r.mz ? r.mz.length : null; return r; },
                                                         (e) => { rec.error = e && e.code; throw e; });
    };
  }, [name, firstMax || 0]);
}
const calls = (page, name) => page.evaluate((n) => (window.__calls[n] || []).map((c) => Object.assign({}, c)), name);
// the species of the open result whose spectrum holds fewer points than its average
async function partialSpecies(page) {
  return page.evaluate(() => {
    const b = LCMS.store.bundle;
    const ids = Object.keys(b.species).filter((k) => { const s = b.species[k].view && b.species[k].view.spectrum; return s && s.points > s.mz.length && (s.full || []).length; });
    return ids.length ? b.species[ids[0]].id : null;
  });
}
async function selectSpecies(page, id) {
  await page.click(`[data-species="${id}"]`);
  await page.waitForFunction(() => document.querySelector('#review-plots .lp-plot[data-plot="spectrum"] canvas'));
}
const SPEC = '#review-plots .lp-plot[data-plot="spectrum"]';
// a 2 m/z range from the middle of the strongest charge state's whole range out beyond it (the
// example run is thinned to its peaks: its scans hold points near the strong charge states only)
function edgeRange(page) {
  return page.evaluate(() => {
    const p = LCMS.ui.review.plots().spectrum, s = p.spec.series[0].src;
    let best = null, top = -1;
    p.spec.detail.full.forEach((f) => {
      s.x.forEach((x, i) => { if (x >= f[0] && x <= f[1] && s.y[i] > top) { top = s.y[i]; best = f; } });
    });
    const a = (best[0] + best[1]) / 2;
    return [a, a + 2];
  });
}

test('review: a zoom outside the whole ranges computes the points again from the run; a charge state\'s range asks for nothing', { skip: SKIP }, async () => {
  const t = await open('review');
  const { page } = t;
  const id = await partialSpecies(page);
  assert.ok(id != null, 'a species whose spectrum is cut down outside its charge states (in tests/fixtures/mock_data.js as make_mock_data.py writes it now)');
  await spy(page, 'sumSpectrum');
  await selectSpecies(page, id);
  const sub0 = await page.textContent(`${SPEC} .lp-sub`);
  assert.ok(!/未载入原始数据|对不上/.test(sub0), 'the run is there: no note');
  // a charge state's button: its zoom range is kept whole
  await page.click('#review-plots .rv-chip[data-z]:not([data-z="all"])');
  await page.waitForTimeout(500);
  assert.equal((await calls(page, 'sumSpectrum')).length, 0, 'nothing asked inside a range kept whole');
  // between the charge states
  const r = await edgeRange(page);
  await page.evaluate((rr) => LCMS.ui.review.plots().spectrum.setXRange(rr[0], rr[1]), r);
  await page.waitForFunction(() => { const p = LCMS.ui.review.plots().spectrum; return p.detailState().layer; }, null, { timeout: 10000 });
  const c = await calls(page, 'sumSpectrum');
  const want = await page.evaluate((sid) => {
    const sp = LCMS.store.bundle.species[sid], s = sp.view.spectrum;
    return { rt: s.rt, scans: s.scans, mzRange: s.mz_range, polarity: sp.polarity < 0 || /^neg|^-/.test(String(sp.polarity)) ? -1 : 1 };
  }, id);
  assert.equal(c.length, 1);
  const req = c[0].args[0];
  assert.equal(req.channel, 'review-spectrum');
  assert.deepEqual([req.rt, req.scans, req.mzRange, req.polarity], [want.rt, want.scans, want.mzRange, want.polarity], 'the species\' scans and m/z range');
  assert.ok(req.lo <= r[0] - 0.9 && req.hi >= r[1] + 0.9, 'the view and half its width either side');
  assert.ok(req.maxPoints >= 4000 && req.maxPoints <= 60000);
  assert.equal(c[0].error, undefined);
  const after = await page.evaluate((q) => {
    const p = LCMS.ui.review.plots().spectrum;
    return { n: p.visibleSeries()[0].s.rawX.filter((x) => x >= q.lo && x <= q.hi).length, st: p.detailState() };
  }, req);
  assert.deepEqual([after.st.layer.lo, after.st.layer.hi, after.st.layer.points], [req.lo, req.hi, c[0].points]);
  assert.equal(after.n, c[0].n, 'the computed points in place of the result\'s there');
  // 全谱: the result's points again
  await page.click('#review-plots .rv-chip[data-z="all"]');
  await page.waitForFunction(() => LCMS.ui.review.plots().spectrum.detailState().layer === null, null, { timeout: 5000 });
  await noProblems(t);
  await t.close();
});

test('review: without the run, or with a run that does not match, a note after the subtitle says the result\'s points stay; exported images leave it out', { skip: SKIP }, async () => {
  const t = await open('review');
  const { page } = t;
  const id = await partialSpecies(page);
  assert.ok(id != null, 'a species whose spectrum is cut down outside its charge states');
  // a run with another number of scans in the species' time range
  await page.evaluate((sid) => { LCMS.store.bundle.species[sid].view.spectrum.scans += 1; }, id);
  await selectSpecies(page, id);
  const r = await edgeRange(page);
  await page.evaluate((rr) => LCMS.ui.review.plots().spectrum.setXRange(rr[0], rr[1]), r);
  await page.waitForFunction((s) => /原始数据与结果对不上/.test(document.querySelector(s + ' .lp-sub').textContent), SPEC, { timeout: 10000 });
  assert.equal(await page.evaluate(() => LCMS.ui.review.plots().spectrum.detailState().unavailable), 'E_MISMATCH');
  const svg = await page.evaluate(() => LCMS.ui.plotexport.plotToSVG(LCMS.ui.review.plots().spectrum));
  assert.ok(/扫描平均/.test(svg) && !/对不上|放大时/.test(svg), 'the exported image has the subtitle without the note');
  await page.evaluate((sid) => { LCMS.store.bundle.species[sid].view.spectrum.scans -= 1; }, id);
  // the run open but not as processing read it
  const other = '[data-species]:not([data-species="' + id + '"])';
  await page.evaluate(() => { const v = LCMS.view; window.__source = v.source; v.source = () => 'opened'; });
  await page.click(other);
  await selectSpecies(page, id);
  assert.match(await page.textContent(`${SPEC} .lp-sub`), /原始数据不是处理时读取的版本：放大时只显示结果中保存的点/);
  // no View: said at once
  await page.evaluate(() => { LCMS.view.source = window.__source; LCMS.view = null; });
  await page.click(other);
  await selectSpecies(page, id);
  assert.match(await page.textContent(`${SPEC} .lp-sub`), /未载入原始数据：放大时只显示结果中保存的点/);
  assert.ok(!/放大时/.test(await page.evaluate(() => LCMS.ui.plotexport.plotToSVG(LCMS.ui.review.plots().spectrum))), 'not in the exported image');
  await noProblems(t);
  await t.close();
});

test('review: while the processed run is still on its way to the View worker a zoom waits for it and no note is shown; a run that failed to load says so', { skip: SKIP }, async () => {
  const t = await open('review');
  const { page } = t;
  const id = await partialSpecies(page);
  assert.ok(id != null, 'a species whose spectrum is cut down outside its charge states');
  // the processed store on its way: source 'processed', not ready yet (the bridge holds a query
  // made meanwhile until the store is in)
  await page.evaluate(() => { const v = LCMS.view; window.__ready = v.ready; v.ready = () => false; });
  await spy(page, 'sumSpectrum');
  await selectSpecies(page, id);
  assert.ok(!/未载入原始数据|对不上|不是处理时/.test(await page.textContent(`${SPEC} .lp-sub`)), 'no note while the run is on its way');
  const r = await edgeRange(page);
  await page.evaluate((rr) => LCMS.ui.review.plots().spectrum.setXRange(rr[0], rr[1]), r);
  await page.waitForFunction(() => LCMS.ui.review.plots().spectrum.detailState().layer, null, { timeout: 10000 });
  assert.equal((await calls(page, 'sumSpectrum')).length, 1, 'computed from the run');
  assert.ok(!/放大时/.test(await page.textContent(`${SPEC} .lp-sub`)));
  // the store failed to load: the query fails and the run is not there
  await page.evaluate(() => {
    const v = LCMS.view;
    window.__sum = v.sumSpectrum;
    v.sumSpectrum = () => Promise.reject({ code: 'E_PY', message: 'view worker error', message_zh: '图形查询线程出错' });
  });
  const other = '[data-species]:not([data-species="' + id + '"])';
  await page.click(other);
  await selectSpecies(page, id);
  await page.evaluate((rr) => LCMS.ui.review.plots().spectrum.setXRange(rr[0], rr[1]), r);
  await page.waitForFunction((s) => /未载入原始数据：放大时只显示结果中保存的点/.test(document.querySelector(s + ' .lp-sub').textContent), SPEC, { timeout: 10000 });
  assert.equal(await page.evaluate(() => LCMS.ui.review.plots().spectrum.detailState().unavailable), 'none');
  await page.evaluate(() => { LCMS.view.sumSpectrum = window.__sum; LCMS.view.ready = window.__ready; });
  await noProblems(t);
  await t.close();
});

test('free viewer: a zoomed range spectrum is averaged again for the m/z range in view; a scan is not', { skip: SKIP }, async () => {
  const t = await open('viewer');
  const { page } = t;
  await page.waitForFunction(() => document.querySelector('#viewer-root .lp-plot[data-plot="tic"] .u-over'));
  // the first answer cut down to 4000 points (the page asks for 20 000; the example run has fewer)
  await spy(page, 'spectrum', 4000);
  // a range over most of the run
  const tic = page.locator('#viewer-root .lp-plot[data-plot="tic"] .u-over').first();
  await tic.scrollIntoViewIfNeeded();
  const box = await tic.boundingBox();
  await page.keyboard.down('Shift');
  await page.mouse.move(box.x + box.width * 0.05, box.y + box.height * 0.5);
  await page.mouse.down();
  for (let k = 1; k <= 6; k++) await page.mouse.move(box.x + box.width * (0.05 + 0.9 * k / 6), box.y + box.height * 0.5);
  await page.mouse.up();
  await page.keyboard.up('Shift');
  await page.waitForFunction(() => /显示用平均谱/.test(document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t').textContent));
  const first = (await calls(page, 'spectrum'))[0];
  assert.ok(first && first.points > first.n, `the first answer is cut down (${first && first.n} of ${first && first.points} bins)`);
  const p = await page.evaluate(() => { const s = LCMS.ui.viewer.plots().spectrum; return { full: s.spec.detail.full, x: s.table[0] }; });
  assert.deepEqual(p.full, [], 'not every bin is shown');
  const mid = p.x[Math.floor(p.x.length / 2)];
  await page.evaluate((m) => LCMS.ui.viewer.plots().spectrum.setXRange(m - 1, m + 1), mid);
  await page.waitForFunction(() => LCMS.ui.viewer.plots().spectrum.detailState().layer, null, { timeout: 10000 });
  const c = await calls(page, 'spectrum');
  assert.equal(c.length, 2);
  const [rt0, rt1, o] = c[1].args;
  assert.deepEqual([rt0, rt1], [first.args[0], first.args[1]], 'the same time range');
  assert.ok(o.mzRange[0] <= mid - 1.9 && o.mzRange[1] >= mid + 1.9, 'the m/z range in view and half its width either side');
  assert.ok(o.maxPoints >= 4000);
  assert.equal(o.polarity, first.args[2].polarity);
  assert.equal(o.channel, 'viewer-spectrum', 'one channel: a zoom waiting for the worker gives way to a newer one');
  assert.equal(first.args[2].channel, undefined, 'the first answer is not on that channel');
  // a single scan: nothing more to ask
  const chrom = await overBox(page, '#viewer-root .lp-plot[data-plot="tic"]');
  await page.mouse.click(chrom.x + chrom.width * 0.4, chrom.y + chrom.height * 0.5);
  await page.waitForFunction(() => /扫描 #/.test(document.querySelector('#viewer-root .lp-plot[data-plot="spectrum"] .lp-t').textContent));
  assert.equal(await page.evaluate(() => LCMS.ui.viewer.plots().spectrum.spec.detail), null);
  await noProblems(t);
  await t.close();
});

async function overBox(page, sel) {
  const over = page.locator(`${sel} .u-over`).first();
  await over.scrollIntoViewIfNeeded();
  return over.boundingBox();
}
