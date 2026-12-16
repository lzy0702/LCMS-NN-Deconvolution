// Tests of the 处理 page's TIC and UV card (ui/runchrom.js) in headless Chromium from file://:
// the card after a run is read in, the processing range (a drag, Shift + drag, typed values, ends
// past the data left open, the method's window shown, 清除), the UV–TIC peak pairs (clicks taken
// to the peak tops, the mean UV − TIC written to saturation.uv_delay_min, the spread warning,
// deleting a pair), the UV drawn in MS time with the delay, the values reaching
// LCMS.api.process, what a method chosen again and another run do, a run without UV, the UV
// trace shown with a UV file attached, and the peak-top helper on traces made here.
//
//   LANG=C.UTF-8 PLAYWRIGHT_MODULE=<path to playwright/index.mjs> node --test web/app/tests/runchrom.spec.mjs
//
// The page runs with its development stand-in for the engine (?mock=1: src/mock_api.js and
// tests/fixtures/mock_data.js, made by fixtures/ensure_fixtures.mjs when missing; with
// LCMS_FIXTURES=skip and the file missing the tests are skipped and say so).
//
// Environment:
//   PLAYWRIGHT_MODULE  path or name of the playwright module (default: "playwright")
//   UI_WORK_DIR        folder for the assembled page (default: the system temp folder)
//   RUNCHROM_SHOTS     when set, screenshots of the card (light and dark, 1366 wide) are written there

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
const SHOTS = process.env.RUNCHROM_SHOTS || '';
const VIEW = { width: 1366, height: 900 };
const NO_FIXTURE = fixtureSkip('mock_data');
const WIN = 'cli.rt_window', MWIN = 'regions.rt_window', DELAY = 'saturation.uv_delay_min';
const CHANNEL = 'acquisition.uv_channel';

function pageTest(name, fn) {
  return test(name, NO_FIXTURE ? { skip: NO_FIXTURE } : {}, fn);
}

/** The built folder's layout, assembled from the sources (as ui.spec.mjs does). */
function makeSite(workDir = process.env.UI_WORK_DIR || os.tmpdir()) {
  fs.mkdirSync(workDir, { recursive: true });
  const dir = fs.mkdtempSync(path.join(workDir, 'lcms-rc-'));
  for (const f of ['index.html', 'app.css']) fs.copyFileSync(path.join(APP, 'src', f), path.join(dir, f));
  for (const d of ['src', 'tests']) fs.symlinkSync(path.join(APP, d), path.join(dir, d), 'dir');
  if (fs.existsSync(path.join(APP, 'vendor'))) fs.symlinkSync(path.join(APP, 'vendor'), path.join(dir, 'vendor'), 'dir');
  fs.copyFileSync(ensureFixture('docs'), path.join(dir, 'docs.js'));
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
  await page.waitForFunction(() => LCMS.ui.process.state.engine === 'ready' && document.querySelectorAll('#method-select option').length > 0);
  return { page, ctx, errors };
}
/** Open a stand-in data file and wait for the card's plots and the method's settings. */
async function openRun(page, name = 'demo_oligo.mzML') {
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.setInputFiles('#file-run', { name, mimeType: 'application/xml', buffer: Buffer.from('<mzML/> stand-in ' + name) });
  await page.waitForFunction(() => !document.getElementById('runchrom-card').hidden &&
    document.querySelector('#rc-tic .u-over') && document.querySelector('#rc-uv .u-over'));
  await page.waitForFunction((k) => !LCMS.ui.process.state.settingsLoading && LCMS.ui.settings.row(k), WIN);
}
/** The trace of a kind as the card holds it, and the time of its highest point. */
async function trace(page, kind) {
  return page.evaluate((k) => {
    const c = LCMS.ui.runchrom.state.chroms.find((x) => x.kind === k);
    let i = 0;
    for (let j = 1; j < c.y.length; j++) if (c.y[j] > c.y[i]) i = j;
    return { t0: c.t[0], t1: c.t[c.t.length - 1], top: c.t[i], step: c.t[i + 1] - c.t[i], n: c.t.length };
  }, kind);
}
/** Page coordinates of time t (on the plot's own axis) on plot 'tic' or 'uv', at height f (the plot scrolled into view). */
async function at(page, key, t, f = 0.5) {
  return page.evaluate(({ key, t, f }) => {
    const pl = LCMS.ui.runchrom.plots()[key];
    pl.u.over.scrollIntoView({ block: 'center' });   // the UV plot can sit under the status bar
    const r = pl.u.over.getBoundingClientRect();
    return { x: r.left + pl.u.valToPos(t, 'x'), y: r.top + r.height * f };
  }, { key, t, f });
}
async function drag(page, key, ta, tb, shift = false) {
  const a = await at(page, key, ta), b = await at(page, key, tb);
  if (shift) await page.keyboard.down('Shift');
  await page.mouse.move(a.x, a.y);
  await page.mouse.down();
  await page.mouse.move(b.x, b.y, { steps: 10 });
  await page.mouse.up();
  if (shift) await page.keyboard.up('Shift');
  await page.waitForTimeout(120);
}
async function click(page, key, t) {
  const p = await at(page, key, t);
  await page.mouse.click(p.x, p.y);
  await page.waitForTimeout(450);   // a plot's single click waits out a double-click
}
const value = (page, k) => page.evaluate((key) => LCMS.ui.settings.value(key), k);
const near = (a, b, tol, what) => assert.ok(Math.abs(a - b) <= tol, `${what}: ${a} vs ${b} (± ${tol})`);

pageTest('the card waits for a run, then shows the TIC and the UV with its controls', async () => {
  const { page, ctx, errors } = await openPage();
  try {
    assert.equal(await page.evaluate(() => document.getElementById('runchrom-card').hidden), true, 'hidden without a run');
    await openRun(page);
    const s = await page.evaluate(() => ({
      modes: Array.from(document.querySelectorAll('#rc-mode button')).map((b) => [b.textContent, b.disabled, b.classList.contains('on')]),
      uvTime: Array.from(document.querySelectorAll('#rc-uv-time button')).map((b) => [b.textContent, b.disabled]),
      from: document.getElementById('rc-win-from').textContent,
      delay: LCMS.ui.runchrom.delayNow(),
      titles: Array.from(document.querySelectorAll('#runchrom-root .lp-plot')).map((p) => p.getAttribute('aria-label')),
      helps: Array.from(document.querySelectorAll('#runchrom-root [data-help]')).map((b) => b.getAttribute('data-help')),
    }));
    assert.deepEqual(s.modes, [['查看', false, true], ['选择处理范围', false, false], ['配对 UV–TIC 峰', false, false]]);
    assert.equal(s.delay.d, null, 'the stand-in method gives no delay');
    assert.deepEqual(s.uvTime, [['原始', false], ['对齐到 MS', true]], 'nothing to align with before a delay is known');
    assert.match(s.from, /未设定：处理整个运行/);
    for (const id of ['runchrom', 'runchrom-align', 'runchrom-range', 'runchrom-pairs']) assert.ok(s.helps.includes(id), id + ' has its "?"');
    if (SHOTS) await page.locator('#runchrom-card').screenshot({ path: path.join(SHOTS, 'runchrom_light.png') });
    assert.deepEqual(errors, []);
  } finally { await ctx.close(); }
});

pageTest('the processing range: a drag, Shift + drag, typed values, open ends, the method\'s window, 清除', async () => {
  const { page, ctx, errors } = await openPage();
  try {
    await openRun(page);
    const tic = await trace(page, 'tic');
    // a plain drag zooms in 查看
    await drag(page, 'tic', 1.2, 2.4);
    assert.equal(await value(page, WIN), null, 'a drag in 查看 zooms only');
    await page.evaluate(() => LCMS.ui.runchrom.plots().tic.resetZoom());
    await page.click('#rc-mode button[data-mode="range"]');
    await drag(page, 'tic', 1.2, 2.4);
    let w = await value(page, WIN);
    near(w[0], 1.2, 0.02, 'start'); near(w[1], 2.4, 0.02, 'end');
    const shown = await page.evaluate(() => ({
      start: document.getElementById('rc-win-start').value, end: document.getElementById('rc-win-end').value,
      from: document.getElementById('rc-win-from').textContent, overlay: LCMS.ui.runchrom.plots().tic.spec.windows,
      status: document.getElementById('rc-status').textContent }));
    assert.equal(Number(shown.start), w[0]); assert.equal(Number(shown.end), w[1]);
    assert.match(shown.from, /本次运行/);
    assert.equal(shown.overlay.length, 1); assert.equal(shown.overlay[0].x0, w[0]); assert.equal(shown.overlay[0].x1, w[1]);
    assert.match(shown.status, /处理范围：/);
    // ends past the data are left open
    await page.evaluate(({ a, b }) => LCMS.ui.runchrom.plots().tic.spec.onRangeSelect(a, b), { a: tic.t0 - 0.2, b: 2.0 });
    assert.deepEqual(await value(page, WIN), [null, 2]);
    await page.evaluate(({ a, b }) => LCMS.ui.runchrom.plots().tic.spec.onRangeSelect(a, b), { a: 1.0, b: tic.t1 + 1 });
    assert.deepEqual(await value(page, WIN), [1, null]);
    // typed: start 1.5 (end left open); a start after the end is refused
    await page.fill('#rc-win-start', '1.5');
    await page.fill('#rc-win-end', '3');
    await page.locator('#rc-win-end').dispatchEvent('change');
    assert.deepEqual(await value(page, WIN), [1.5, 3]);
    await page.fill('#rc-win-start', '3.5');
    await page.locator('#rc-win-start').dispatchEvent('change');
    assert.deepEqual(await value(page, WIN), [1.5, 3], 'start after end: unchanged');
    assert.match(await page.textContent('#rc-status'), /起点须早于终点/);
    // Shift + drag in 查看
    await page.click('#rc-mode button[data-mode="view"]');
    await drag(page, 'uv', 1.4, 2.2, true);
    w = await value(page, WIN);
    near(w[0], 1.4, 0.02, 'Shift start'); near(w[1], 2.2, 0.02, 'Shift end');
    // 清除: the method's window (none) again; the method's own window is shown when it has one
    await page.click('#rc-win-clear');
    assert.equal(await value(page, WIN), null);
    assert.match(await page.textContent('#rc-win-from'), /未设定/);
    await page.evaluate((k) => LCMS.ui.settings.set(k, [0.8, 3]), MWIN);
    const m = await page.evaluate(() => ({ from: document.getElementById('rc-win-from').textContent,
      start: document.getElementById('rc-win-start').value, clear: document.getElementById('rc-win-clear').disabled,
      overlay: LCMS.ui.runchrom.plots().tic.spec.windows }));
    assert.match(m.from, /方法的分析时间窗/);
    assert.equal(m.start, '0.8'); assert.equal(m.clear, true, 'nothing of this run to clear');
    assert.equal(m.overlay[0].x0, 0.8);
    // too short a drag changes nothing
    await page.evaluate(() => LCMS.ui.runchrom.plots().tic.spec.onRangeSelect(1.5, 1.505));
    assert.equal(await value(page, WIN), null);
    assert.deepEqual(errors, []);
  } finally { await ctx.close(); }
});

pageTest('pairs: clicks go to the peak tops, the mean UV − TIC becomes saturation.uv_delay_min and reaches processing', async () => {
  const { page, ctx, errors } = await openPage();
  try {
    await openRun(page);
    const uv = await trace(page, 'uv'), tic = await trace(page, 'tic');
    await page.click('#rc-mode button[data-mode="pair"]');
    // on the flanks, not on the tops
    await click(page, 'uv', uv.top + 0.04);
    const pend = await page.evaluate(() => LCMS.ui.runchrom.state.pending);
    near(pend.uv, uv.top, uv.step, 'UV click taken to the top');
    assert.match(await page.textContent('#rc-pending'), /请再点 TIC/);
    await click(page, 'tic', tic.top - 0.03);
    const pairs = await page.evaluate(() => LCMS.ui.runchrom.pairs());
    assert.equal(pairs.length, 1);
    near(pairs[0].ms, tic.top, tic.step, 'TIC click taken to the top');
    const d1 = pairs[0].uv - pairs[0].ms;
    const rows = await page.$$eval('#rc-pair-table tbody tr', (trs) => trs.map((r) => Array.from(r.cells).slice(0, 4).map((c) => c.textContent)));
    assert.equal(rows.length, 1);
    assert.equal(rows[0][3], (d1 >= 0 ? '+' : '−') + Math.abs(d1).toFixed(3));
    assert.match(await page.textContent('#rc-pair-mean'), /平均 UV − TIC：/);
    // apply
    await page.click('#rc-apply-delay');
    const applied = await page.evaluate((k) => ({ v: LCMS.ui.settings.value(k), ov: LCMS.ui.settings.getOverrides(),
      dis: document.getElementById('rc-apply-delay').disabled, now: document.getElementById('rc-delay-now').textContent }), DELAY);
    assert.equal(applied.v, Math.round(d1 * 1e4) / 1e4);
    assert.equal(applied.ov[DELAY], applied.v);
    assert.equal(applied.dis, true, 'already applied');
    assert.match(applied.now, /即上面配对的平均值/);
    // a second pair far from the first: the spread is pointed out; deleting it clears that
    await page.evaluate(({ a, b }) => LCMS.ui.runchrom.addPair(a, b), { a: 2.7, b: 2.4 });
    assert.ok(await page.$('#rc-pair-spread'), 'spread warning');
    assert.equal(await page.evaluate(() => document.getElementById('rc-apply-delay').disabled), false, 'a new mean to apply');
    await page.click('#rc-pair-table tbody tr[data-pair="2"] button');
    assert.equal(await page.$('#rc-pair-spread'), null);
    assert.equal((await page.evaluate(() => LCMS.ui.runchrom.pairs())).length, 1);
    // the values reach LCMS.api.process
    await page.click('#rc-mode button[data-mode="range"]');
    await drag(page, 'tic', 1.1, 2.9);
    const win = await value(page, WIN);
    await page.evaluate(() => {
      window._calls = [];
      const real = LCMS.api.process;
      LCMS.api.process = function (opts) { window._calls.push(JSON.parse(JSON.stringify(opts))); return real.apply(this, arguments); };
    });
    await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
    await page.click('#btn-process');
    await page.waitForFunction(() => window._calls.length === 1);
    const call = await page.evaluate(() => window._calls[0]);
    assert.equal(call.overrides[DELAY], applied.v);
    assert.deepEqual(call.rtWindow, win);
    await page.waitForFunction(() => LCMS.store.bundle, null, { timeout: 30000 });
    if (SHOTS) await page.locator('#runchrom-card').screenshot({ path: path.join(SHOTS, 'runchrom_pairs.png') });
    assert.deepEqual(errors, []);
  } finally { await ctx.close(); }
});

pageTest('the UV in MS time with the delay; a drag on the UV in its own time is taken back to MS time', async () => {
  const { page, ctx, errors } = await openPage();
  try {
    await openRun(page);
    const uv = await trace(page, 'uv');
    await page.evaluate((k) => LCMS.ui.settings.set(k, 0.1), DELAY);
    assert.equal(await page.evaluate(() => document.querySelector('#rc-uv-time button[data-mode="aligned"]').disabled), false);
    await page.click('#rc-uv-time button[data-mode="aligned"]');
    let s = await page.evaluate(() => { const p = LCMS.ui.runchrom.plots().uv; return { x0: p.u.data[0][0], sub: p.spec.subtitle }; });
    near(s.x0, uv.t0 - 0.1, 1e-9, 'aligned UV');
    assert.match(s.sub, /\+0\.100 min 对齐到 MS/);
    // a pair clicked on the aligned UV is kept in UV time
    await page.click('#rc-mode button[data-mode="pair"]');
    await click(page, 'uv', uv.top - 0.1);
    near(await page.evaluate(() => LCMS.ui.runchrom.state.pending.uv), uv.top, uv.step, 'UV time of a click on the aligned UV');
    await page.click('#rc-pending-cancel');
    // the delay changed while aligned: drawn again in the new place
    await page.evaluate((k) => LCMS.ui.settings.set(k, 0.2), DELAY);
    s = await page.evaluate(() => LCMS.ui.runchrom.plots().uv.u.data[0][0]);
    near(s, uv.t0 - 0.2, 1e-9, 'moved with the new delay');
    // raw: the window is drawn in UV time, and a drag on the UV is taken back to MS time
    await page.click('#rc-uv-time button[data-mode="raw"]');
    await page.evaluate((k) => LCMS.ui.settings.set(k, [1.5, 2]), WIN);
    const ov = await page.evaluate(() => LCMS.ui.runchrom.plots().uv.spec.windows[0]);
    near(ov.x0, 1.7, 1e-9, 'window start in UV time'); near(ov.x1, 2.2, 1e-9, 'window end in UV time');
    await page.evaluate(() => LCMS.ui.runchrom.plots().uv.spec.onRangeSelect(1.7, 2.4));
    assert.deepEqual(await value(page, WIN), [1.5, 2.2]);
    // no delay any more: back to raw, 对齐到 MS unavailable
    await page.click('#rc-uv-time button[data-mode="aligned"]');
    await page.evaluate((k) => LCMS.ui.settings.reset(k), DELAY);
    s = await page.evaluate(() => ({ al: LCMS.ui.runchrom.state.aligned,
      dis: document.querySelector('#rc-uv-time button[data-mode="aligned"]').disabled, x0: LCMS.ui.runchrom.plots().uv.u.data[0][0] }));
    assert.deepEqual([s.al, s.dis], [false, true]);
    near(s.x0, uv.t0, 1e-9, 'raw again');
    if (SHOTS) {
      await page.emulateMedia({ colorScheme: 'dark' });
      await page.waitForTimeout(200);
      await page.locator('#runchrom-card').screenshot({ path: path.join(SHOTS, 'runchrom_dark.png') });
    }
    assert.deepEqual(errors, []);
  } finally { await ctx.close(); }
});

pageTest('a method chosen again keeps the pairs; another run clears them; a run without UV cannot pair', async () => {
  const { page, ctx, errors } = await openPage();
  try {
    await openRun(page);
    await page.evaluate(() => { LCMS.ui.runchrom.addPair(1.95, 1.83); LCMS.ui.runchrom.applyDelay(); });
    assert.equal(await value(page, DELAY), 0.12);
    // the method again: the settings start over at the method's values, the pairs stay
    const method = await page.evaluate(() => document.getElementById('method-select').value);
    await page.selectOption('#method-select', method);
    await page.evaluate(() => { const s = document.getElementById('method-select'); s.dispatchEvent(new Event('change')); });
    await page.waitForFunction((k) => !LCMS.ui.process.state.settingsLoading && LCMS.ui.settings.row(k), DELAY);
    assert.equal(await value(page, DELAY), null);
    const st = await page.evaluate(() => ({ n: LCMS.ui.runchrom.pairs().length, dis: document.getElementById('rc-apply-delay').disabled }));
    assert.deepEqual(st, { n: 1, dis: false });
    // another file: its own pairs
    await page.setInputFiles('#file-run', { name: 'other_oligo.mzML', mimeType: 'application/xml', buffer: Buffer.from('<mzML/> other') });
    await page.waitForFunction(() => LCMS.store.runInfo && LCMS.store.runInfo.file === 'other_oligo.mzML' && document.querySelector('#rc-tic .u-over'));
    assert.equal(await page.evaluate(() => LCMS.ui.runchrom.pairs().length), 0);
    // a run with no UV trace
    await page.evaluate(() => {
      const real = LCMS.view.chromatograms;
      LCMS.view.chromatograms = () => Promise.resolve(real()).then((l) => l.filter((c) => c.kind !== 'uv'));
      return LCMS.ui.runchrom.load();
    });
    const nouv = await page.evaluate(() => ({
      pair: document.querySelector('#rc-mode button[data-mode="pair"]').disabled,
      uvTime: !!document.getElementById('rc-uv-time'), uvPlot: getComputedStyle(document.getElementById('rc-uv')).display,
      hint: document.getElementById('rc-pairs').textContent, tic: !!document.querySelector('#rc-tic .u-over') }));
    assert.deepEqual([nouv.pair, nouv.uvTime, nouv.uvPlot, nouv.tic], [true, false, 'none', true]);
    assert.match(nouv.hint, /没有 UV 曲线/);
    assert.equal(await page.evaluate(() => LCMS.ui.runchrom.setMode('pair')), false, 'no pairing without a UV trace');
    assert.deepEqual(errors, []);
  } finally { await ctx.close(); }
});

pageTest('with a UV file attached the card shows the UV processing reads: the file, over the method\'s channel', async () => {
  const { page, ctx, errors } = await openPage();
  try {
    await openRun(page);
    const own = await page.evaluate(() => LCMS.ui.runchrom.state.chroms.filter((c) => c.kind === 'uv').map((c) => c.name));
    assert.equal(own.length, 1);
    // the method names the run's own trace; the attached file is read all the same
    await page.evaluate(([k, n]) => LCMS.ui.settings.set(k, n), [CHANNEL, own[0]]);
    await page.setInputFiles('#file-uv', { name: 'uv.csv', mimeType: 'text/csv', buffer: Buffer.from('time,abs\n0,0\n') });
    await page.waitForFunction(() => {
      const st = LCMS.ui.runchrom.state;
      return st.chroms.filter((c) => c.kind === 'uv').length === 2 && st.uvKey && document.querySelector('#rc-uv .u-over');
    });
    const got = await page.evaluate(() => {
      const st = LCMS.ui.runchrom.state, sel = document.getElementById('rc-uv-channel');
      const att = st.chroms.find((c) => c.attached);
      return { key: st.uvKey, att: att && att.key, sel: sel && sel.value, n: sel ? sel.options.length : 0,
               info: LCMS.store.runInfo.chromatograms.filter((c) => c.kind === 'uv').map((c) => [c.name, !!c.attached]) };
    });
    assert.equal(await value(page, CHANNEL), own[0], 'the setting still names the run\'s own trace');
    const name = own[0] === 'UV' ? 'UV (CSV)' : 'UV';
    assert.deepEqual(got, { key: 'uv:' + name, att: 'uv:' + name, sel: 'uv:' + name, n: 2,
                            info: [[name, true], [own[0], false]] });
    // the run's own trace can still be chosen for the view
    await page.selectOption('#rc-uv-channel', 'uv:' + own[0]);
    assert.equal(await page.evaluate(() => LCMS.ui.runchrom.state.uvKey), 'uv:' + own[0]);
    assert.deepEqual(errors, []);
  } finally { await ctx.close(); }
});

pageTest('the peak top near a click: uphill past the window, the parabola\'s vertex, a neighbouring peak left alone', async () => {
  const { page, ctx, errors } = await openPage();
  try {
    const r = await page.evaluate(() => {
      const A = LCMS.ui.runchrom.apex;
      const t = [], y = [];
      for (let i = 0; i <= 200; i++) {
        const x = i * 0.05;
        t.push(x);
        y.push(100 * Math.exp(-0.5 * ((x - 5.03) / 0.12) ** 2) + 30 * Math.exp(-0.5 * ((x - 6.0) / 0.1) ** 2));
      }
      return {
        flank: A(t, y, 5.3, 0.05),            // window 5.25-5.35 on the flank: uphill to the top
        top: A(t, y, 5.0, 0.02),
        small: A(t, y, 6.05, 0.06),           // the smaller peak, not the larger one beside it
        none: A(t, y, 20, 0.1),
        edge: A([0, 1, 2], [5, 3, 1], 0.2, 0.5),
        stats: LCMS.ui.runchrom.pairStats([{ uv: 2, ms: 1.9 }, { uv: 3.15, ms: 3 }]),
        empty: LCMS.ui.runchrom.pairStats([]),
      };
    });
    near(r.flank.t, 5.03, 0.006, 'flank click'); near(r.top.t, 5.03, 0.006, 'top click');
    near(r.small.t, 6.0, 0.006, 'smaller peak');
    assert.equal(r.none, null);
    assert.equal(r.edge.t, 0, 'a top at the first point stays there');
    near(r.stats.mean, 0.125, 1e-12, 'mean'); near(r.stats.min, 0.1, 1e-12, 'min'); near(r.stats.max, 0.15, 1e-12, 'max');
    near(r.stats.sd, Math.sqrt(2 * 0.025 ** 2), 1e-12, 'sd');
    assert.equal(r.empty, null);
    assert.deepEqual(errors, []);
  } finally { await ctx.close(); }
});
