// Tests of the 2D map 「二维图」 (src/ui/heatmap.js on src/heatmap_core.js) in headless Chromium
// from file://, on the test page heatmap_harness.html and its synthetic fixture.
//
//   PLAYWRIGHT_MODULE=<path to playwright/index.mjs> node --test web/app/tests/heatmap.spec.mjs
//
// Environment:
//   PLAYWRIGHT_MODULE   path or name of the playwright module (default: "playwright")
//   HEATMAP_SHOT_DIR    when set, light and dark screenshots at 1366x768 are written there
//   HEATMAP_SKIP_TIMING when set, the in-browser timing of a 10^7-point run is skipped
//
// The fixture (fixtures/heatmap_fixture.js) is a thinned synthetic protein run with its result,
// made by fixtures/make_heatmap_fixture.py; it is not kept in the repository and is made here when
// it is missing (fixtures/ensure_fixtures.mjs, about a quarter of a minute; PYTHON names the
// interpreter; with LCMS_FIXTURES=skip a missing fixture skips the tests that read it).

import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { fixtureSkip } from './fixtures/ensure_fixtures.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const HARNESS = pathToFileURL(path.join(HERE, 'heatmap_harness.html')).href;
const NO_FIXTURE = fixtureSkip('heatmap');   // '' once the fixture is there (made when missing)
// a test that reads the fixture run: skipped (with the reason) only when it is missing and LCMS_FIXTURES=skip
function fxTest(name, opts, fn) {
  if (typeof opts === 'function') { fn = opts; opts = {}; }
  return test(name, NO_FIXTURE ? { ...opts, skip: NO_FIXTURE } : opts, fn);
}
const SHOTS = process.env.HEATMAP_SHOT_DIR || '';
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');

const LIGHT_1 = '#0571e1';   // species colour 1, light theme (LCMSHeatmap.SPECIES_LIGHT[0])
const DARK_1 = '#549efe';    // species colour 1, dark theme (LCMSHeatmap.SPECIES_DARK[0])

let browser;
before(async () => { browser = await chromium.launch(); });
after(async () => { if (browser) await browser.close(); });

// Opens the test page; returns {page, problems, close}; problems collects console errors.
async function open(query = '') {
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 }, deviceScaleFactor: 1 });
  const page = await context.newPage();
  const problems = [];
  page.on('console', (m) => { if (m.type() === 'error') problems.push('console: ' + m.text()); });
  page.on('pageerror', (e) => problems.push('pageerror: ' + e.message));
  await page.goto(HARNESS + query);
  await page.waitForFunction(() => window.HARNESS && window.HARNESS.ready, null, { timeout: 15000 });
  return { page, problems, close: () => context.close() };
}
async function noProblems(t) {
  const errs = await t.page.evaluate(() => window.HARNESS.errors);
  assert.deepEqual(t.problems.concat(errs), [], 'no console errors');
}
// waits until no map is pending (the view debounces requests by 120 ms)
async function settle(page) {
  await page.waitForTimeout(170);
  await page.waitForFunction(() => {
    const i = window.HARNESS.inst, s = i.state;
    return !s.busy && i.stats.responses === i.stats.requests && !!i.getMap();
  }, null, { timeout: 30000 });
  await page.waitForTimeout(30);
}
async function stats(page) { return page.evaluate(() => Object.assign({}, window.HARNESS.inst.stats)); }
async function view(page) { return page.evaluate(() => window.HARNESS.inst.getView()); }
async function mapInfo(page) {
  return page.evaluate(() => {
    const m = window.HARNESS.inst.getMap();
    return m && { kind: m.kind, yscale: m.yscale, t0: m.t0, t1: m.t1, y0: m.y0, y1: m.y1, nx: m.nx, ny: m.ny, max: m.max, p50: m.p50, p995: m.p995, nonzero: m.nonzero, excluded_windows: m.excluded_windows || 0, coarsened: !!m.coarsened };
  });
}
// page coordinates of the plot area
async function plotBox(page) {
  const cb = await page.locator('[data-role=map]').boundingBox();
  const g = await page.evaluate(() => window.HARNESS.inst.geometry());
  return { x: cb.x + g.left, y: cb.y + g.top, w: g.pw, h: g.ph, g, cb };
}
// counts of the drawn pixels inside the plot area: not the surface colour, dark ones, and near each given colour
async function pixels(page, colors = []) {
  return page.evaluate((colors) => {
    const inst = window.HARNESS.inst, g = inst.geometry();
    const c = document.querySelector('[data-role=map]');
    const dpr = c.width / g.width;
    const tmp = document.createElement('canvas').getContext('2d');
    const rgb = (col) => { tmp.fillStyle = '#000000'; tmp.fillStyle = col; const h = tmp.fillStyle; return [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)); };
    const surf = rgb(inst.state.theme.surface);
    const want = colors.map(rgb);
    const x0 = Math.round(g.left * dpr) + 2, y0 = Math.round(g.top * dpr) + 2;
    const w = Math.floor(g.pw * dpr) - 4, h = Math.floor(g.ph * dpr) - 4;
    const d = c.getContext('2d').getImageData(x0, y0, w, h).data;
    let drawn = 0, dark = 0;
    const near = want.map(() => 0);
    for (let i = 0; i < d.length; i += 4) {
      const r = d[i], gg = d[i + 1], b = d[i + 2];
      if (Math.abs(r - surf[0]) + Math.abs(gg - surf[1]) + Math.abs(b - surf[2]) > 12) drawn++;
      if (r + gg + b < 150) dark++;
      for (let k = 0; k < want.length; k++) {
        if (Math.abs(r - want[k][0]) + Math.abs(gg - want[k][1]) + Math.abs(b - want[k][2]) < 40) near[k]++;
      }
    }
    return { drawn, dark, near, surface: surf };
  }, colors);
}
async function events(page, name) {
  return page.evaluate((n) => window.HARNESS.events.filter((e) => e.name === n).map((e) => e.payload), name);
}
async function setMarks(page, on) {
  const cb = page.locator('[data-ctl=marks]');
  if ((await cb.isChecked()) !== on) await cb.click();
}
async function shot(page, name) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, name) });
}
function close(a, b, tol, msg) { assert.ok(Math.abs(a - b) <= tol, `${msg}: ${a} vs ${b} (tol ${tol})`); }

// ------------------------------------------------------------------ rendering
fxTest('renders the m/z map and the neutral-mass map on linear and log mass axes', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  assert.equal(await page.locator('[data-ctl=polarity]').isVisible(), false, 'one polarity: no polarity selector');
  for (const kind of ['mz', 'neutral']) {
    await page.selectOption('[data-ctl=kind]', kind);
    for (const ys of ['linear', 'log']) {
      await page.click(`[data-ctl=yscale] button[data-value=${ys}]`);
      await settle(page);
      const m = await mapInfo(page), v = await view(page);
      assert.equal(m.kind, kind);
      assert.equal(m.yscale, ys);
      assert.ok(m.max > 0 && m.nonzero > 100, `${kind}/${ys}: map has signal (${m.nonzero} cells)`);
      close(m.t0, v.t0, 1e-9, 'map time matches the view'); close(m.y1, v.y1, 1e-6 * v.y1, 'map mass matches the view');
      await setMarks(page, false);
      const px = await pixels(page);
      // the neutral map's automatic display threshold is its 90th percentile: few, strong cells
      assert.ok(px.drawn > (kind === 'neutral' ? 200 : 500), `${kind}/${ys}: map pixels drawn (${px.drawn})`);
      await setMarks(page, true);
      assert.equal(await page.locator(`[data-ctl=yscale] button[data-value=${ys}]`).getAttribute('aria-pressed'), 'true');
      const note = await page.locator('.hm-note').isVisible();
      assert.equal(note, kind === 'neutral', 'the display-aid note shows on the neutral map only');
      if (kind === 'neutral') {
        assert.ok(await page.locator('[data-ctl=zmin]').isVisible(), 'charge range inputs on the neutral map');
        assert.equal(await page.locator('[data-ctl=zmin]').inputValue(), '3', 'charge range from the method (3-80)');
        assert.equal(await page.locator('[data-ctl=zmax]').inputValue(), '80');
      } else {
        assert.equal(await page.locator('[data-ctl=zmin]').isVisible(), false);
      }
    }
    await page.click('[data-ctl=yscale] button[data-value=linear]');
    await settle(page);
  }
  const status = await page.locator('[data-role=status]').textContent();
  assert.match(status, /中性质量图 \d+ × \d+ 格/);
  await noProblems(t);
  await t.close();
});

// ------------------------------------------------------------------ navigation
fxTest('box zoom, wheel (time), Shift+wheel (mass), pan, double-click and 后退 re-bin the map', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  const full = await view(page);
  let b = await plotBox(page);
  let s0 = await stats(page);

  // box zoom: 25%-75% of the time axis, 30%-60% of the mass axis
  await page.mouse.move(b.x + b.w * 0.25, b.y + b.h * 0.3);
  await page.mouse.down();
  await page.mouse.move(b.x + b.w * 0.5, b.y + b.h * 0.45, { steps: 4 });
  await page.mouse.move(b.x + b.w * 0.75, b.y + b.h * 0.6, { steps: 4 });
  await page.mouse.up();
  await settle(page);
  const vz = await view(page);
  const tspan = full.t1 - full.t0, yspan = full.y1 - full.y0;
  close(vz.t0, full.t0 + 0.25 * tspan, tspan * 0.01, 'box zoom t0');
  close(vz.t1, full.t0 + 0.75 * tspan, tspan * 0.01, 'box zoom t1');
  close(vz.y1, full.y1 - 0.3 * yspan, yspan * 0.01, 'box zoom y1');
  close(vz.y0, full.y1 - 0.6 * yspan, yspan * 0.01, 'box zoom y0');
  let s1 = await stats(page);
  assert.ok(s1.requests > s0.requests, 'box zoom asked for a new map');
  let m = await mapInfo(page);
  close(m.t0, vz.t0, 1e-9, 'new map covers the zoomed view'); close(m.y0, vz.y0, 1e-6, 'new map y0');
  assert.equal(await page.locator('[data-ctl=back]').isDisabled(), false, '后退 enabled after a zoom');
  assert.equal((await events(page, 'viewer:goto')).length, 0, 'a drag is not a click');

  // wheel over the plot: time axis only
  b = await plotBox(page);
  await page.mouse.move(b.x + b.w * 0.5, b.y + b.h * 0.5);
  s0 = await stats(page);
  await page.mouse.wheel(0, -240);
  await settle(page);
  const vw = await view(page);
  assert.ok(vw.t1 - vw.t0 < (vz.t1 - vz.t0) * 0.9, 'wheel up zooms in on time');
  close(vw.y0, vz.y0, 1e-9, 'wheel keeps the mass range'); close(vw.y1, vz.y1, 1e-9, 'wheel keeps the mass range');
  s1 = await stats(page);
  assert.ok(s1.requests > s0.requests, 'wheel asked for a new map');

  // Shift+wheel: mass axis only
  s0 = s1;
  await page.keyboard.down('Shift');
  await page.mouse.wheel(0, -240);
  await page.keyboard.up('Shift');
  await settle(page);
  const vs = await view(page);
  assert.ok(vs.y1 - vs.y0 < (vw.y1 - vw.y0) * 0.9, 'Shift+wheel zooms in on mass');
  close(vs.t0, vw.t0, 1e-9, 'Shift+wheel keeps the time range');
  s1 = await stats(page);
  assert.ok(s1.requests > s0.requests, 'Shift+wheel asked for a new map');
  m = await mapInfo(page);
  close(m.y1, vs.y1, 1e-6 * vs.y1, 'map follows the mass zoom');

  // right-drag pan: same spans, moved
  b = await plotBox(page);
  s0 = await stats(page);
  await page.mouse.move(b.x + b.w * 0.6, b.y + b.h * 0.5);
  await page.mouse.down({ button: 'right' });
  await page.mouse.move(b.x + b.w * 0.4, b.y + b.h * 0.4, { steps: 6 });
  await page.mouse.up({ button: 'right' });
  await settle(page);
  const vp = await view(page);
  close(vp.t1 - vp.t0, vs.t1 - vs.t0, 1e-9, 'pan keeps the time span');
  close(vp.y1 - vp.y0, vs.y1 - vs.y0, 1e-6, 'pan keeps the mass span');
  assert.ok(vp.t0 > vs.t0, 'dragging left moves the view to later times');
  assert.ok(vp.y0 < vs.y0, 'dragging up moves the view to lower masses');
  s1 = await stats(page);
  assert.ok(s1.requests > s0.requests, 'pan asked for a new map');

  // Space + left drag pans too
  s0 = s1;
  await page.mouse.move(b.x + b.w * 0.5, b.y + b.h * 0.5);
  await page.keyboard.down('Space');
  await page.mouse.down();
  await page.mouse.move(b.x + b.w * 0.6, b.y + b.h * 0.5, { steps: 5 });
  await page.mouse.up();
  await page.keyboard.up('Space');
  await settle(page);
  const vsp = await view(page);
  close(vsp.t1 - vsp.t0, vp.t1 - vp.t0, 1e-9, 'Space-drag keeps the time span');
  assert.ok(vsp.t0 < vp.t0, 'Space-drag to the right moves the view to earlier times');
  close(vsp.y0, vp.y0, 1e-6, 'a horizontal drag keeps the mass range');
  s1 = await stats(page);
  assert.ok(s1.requests > s0.requests, 'Space-drag asked for a new map');

  // double-click: whole run; 后退 returns to the view before it
  s0 = s1;
  await page.mouse.dblclick(b.x + b.w * 0.5, b.y + b.h * 0.5);
  await settle(page);
  const vd = await view(page);
  close(vd.t0, full.t0, 1e-9, 'double-click shows the whole time range'); close(vd.y1, full.y1, 1e-6, 'double-click shows the whole mass range');
  s1 = await stats(page);
  assert.ok(s1.requests > s0.requests, 'double-click asked for a new map');
  await page.waitForTimeout(350);
  assert.equal((await events(page, 'viewer:goto')).length, 0, 'a double-click is not a click');
  s0 = s1;
  await page.click('[data-ctl=back]');
  await settle(page);
  const vb = await view(page);
  close(vb.t0, vsp.t0, 1e-9, '后退 returns to the previous t0'); close(vb.y0, vsp.y0, 1e-6, '后退 returns to the previous y0');
  s1 = await stats(page);
  assert.ok(s1.requests > s0.requests, '后退 asked for a new map');
  m = await mapInfo(page);
  close(m.t0, vb.t0, 1e-9, 'map follows 后退');

  // typed range
  await page.fill('[data-ctl=t0]', '1.8');
  await page.fill('[data-ctl=t1]', '2.4');
  await page.fill('[data-ctl=y0]', '1000');
  await page.fill('[data-ctl=y1]', '1400');
  await page.click('[data-ctl=apply]');
  await settle(page);
  m = await mapInfo(page);
  close(m.t0, 1.8, 1e-9, 'typed t0'); close(m.y1, 1400, 1e-9, 'typed y1');
  await noProblems(t);
  await t.close();
});

// ------------------------------------------------------------------ thresholds
fxTest('display and saturation thresholds (slider, number box, 自动) change the drawn pixels', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  await setMarks(page, false);
  const m = await mapInfo(page);
  const thr0 = await page.evaluate(() => window.HARNESS.inst.thresholds());
  close(thr0.floor, m.p50, m.p50 * 0.01, 'default display threshold = median of the non-zero cells');
  close(thr0.ceiling, m.p995, m.p995 * 0.01, 'default saturation threshold = 99.5th percentile');
  const p0 = await pixels(page);

  // slider: End = the largest cell (nothing left above it), Home = the smallest
  await page.focus('[data-ctl=floor-slider]');
  await page.keyboard.press('End');
  const pEnd = await pixels(page);
  assert.ok(pEnd.drawn < p0.drawn * 0.05, `display threshold at the maximum hides the map (${pEnd.drawn} of ${p0.drawn})`);
  assert.ok(+(await page.inputValue('[data-ctl=floor]')).replace('e', 'e+') > thr0.floor, 'number box follows the slider');
  await page.keyboard.press('Home');
  const pHome = await pixels(page);
  assert.ok(pHome.drawn > p0.drawn, `display threshold at the minimum shows more cells (${pHome.drawn} > ${p0.drawn})`);
  for (let i = 0; i < 5; i++) await page.keyboard.press('ArrowRight');
  assert.equal(await page.inputValue('[data-ctl=floor-slider]'), '5', 'arrow keys move the slider');

  // number box: saturation threshold just above the display threshold makes most drawn cells dark
  await page.fill('[data-ctl=floor]', String(Math.round(m.p50)));
  await page.press('[data-ctl=floor]', 'Enter');
  const pMid = await pixels(page);
  await page.fill('[data-ctl=ceiling]', String(Math.round(m.p50 * 1.5)));
  await page.press('[data-ctl=ceiling]', 'Enter');
  const thr1 = await page.evaluate(() => window.HARNESS.inst.thresholds());
  close(thr1.ceiling, Math.round(m.p50 * 1.5), m.p50 * 0.02, 'number box sets the saturation threshold');
  const pSat = await pixels(page);
  assert.ok(pSat.dark > pMid.dark * 1.5, `lower saturation threshold darkens the map (${pSat.dark} > ${pMid.dark})`);
  const slider = +(await page.inputValue('[data-ctl=ceiling-slider]'));
  assert.ok(slider > 0 && slider < 1000, 'slider follows the number box');

  // intensity scale changes the colours, not the drawn set
  await page.click('[data-ctl=iscale] button[data-value=linear]');
  const pLin = await pixels(page);
  assert.equal(pLin.drawn, pSat.drawn, 'same cells above the display threshold');
  await page.click('[data-ctl=iscale] button[data-value=log]');

  // 自动
  await page.click('[data-ctl=auto]');
  const thr2 = await page.evaluate(() => window.HARNESS.inst.thresholds());
  close(thr2.floor, m.p50, m.p50 * 1e-6, '自动 display threshold'); close(thr2.ceiling, m.p995, m.p995 * 1e-6, '自动 saturation threshold');
  const pAuto = await pixels(page);
  assert.equal(pAuto.drawn, p0.drawn, '自动 restores the default picture');
  assert.equal(pAuto.dark, p0.dark, '自动 restores the default picture (dark cells)');

  // blue ramp
  await page.click('[data-ctl=ramp] button[data-value=blue]');
  const blue = await page.evaluate(() => {
    const inst = window.HARNESS.inst, g = inst.geometry(), c = document.querySelector('[data-role=map]');
    const d = c.getContext('2d').getImageData(g.left + 2, g.top + 2, g.pw - 4, g.ph - 4).data;
    let bl = 0;
    for (let i = 0; i < d.length; i += 4) if (d[i + 2] > d[i] + 40) bl++;
    return bl;
  });
  assert.ok(blue > 200, `blue ramp draws blue cells (${blue})`);
  // thresholds are absolute: a zoom keeps them
  const b = await plotBox(page);
  await page.mouse.move(b.x + b.w * 0.5, b.y + b.h * 0.5);
  await page.mouse.wheel(0, -200);
  await settle(page);
  const thr3 = await page.evaluate(() => window.HARNESS.inst.thresholds());
  assert.deepEqual(thr3, thr2, 'thresholds kept after a zoom');
  await noProblems(t);
  await t.close();
});

fxTest('neutral map: automatic display threshold at the 90th percentile, at most a thousandth of the strongest cell; the display threshold stays below saturation, with a hint', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  await page.selectOption('[data-ctl=kind]', 'neutral');
  await settle(page);
  const m = await page.evaluate(() => { const x = window.HARNESS.inst.getMap(); return { p50: x.p50, p75: x.p75, p90: x.p90, p995: x.p995, max: x.max }; });
  assert.ok(m.p50 < m.p90 && m.p90 < m.p995);
  m.auto = Math.min(m.p90, 1e-3 * m.max);   // the 90th percentile, capped at a thousandth of the strongest cell
  const thr = () => page.evaluate(() => window.HARNESS.inst.thresholds());
  let v = await thr();
  close(v.floor, m.auto, m.auto * 1e-6, 'neutral display threshold = min(90th percentile of the non-zero cells, max / 1000)');
  close(v.ceiling, m.p995, m.p995 * 1e-6, 'saturation threshold = 99.5th percentile');
  const hint = page.locator('[data-role=threshold-hint]');
  assert.equal(await hint.isVisible(), false, 'no hint at first');
  // display threshold above the saturation threshold: the saturation threshold moves up
  const hi = Math.round(m.p995 * 3);
  await page.fill('[data-ctl=floor]', String(hi));
  await page.press('[data-ctl=floor]', 'Enter');
  v = await thr();
  close(v.floor, hi, hi * 0.01, 'display threshold taken');
  assert.ok(v.ceiling > v.floor, `saturation threshold moved above it (${v.ceiling} > ${v.floor})`);
  assert.ok(await hint.isVisible());
  assert.match(await hint.textContent(), /显示阈值须低于饱和阈值：已把饱和阈值调为/);
  // saturation threshold below the display threshold: the display threshold moves down
  const lo = Math.round(v.floor / 10);
  await page.fill('[data-ctl=ceiling]', String(lo));
  await page.press('[data-ctl=ceiling]', 'Enter');
  v = await thr();
  close(v.ceiling, lo, lo * 0.01, 'saturation threshold taken');
  assert.ok(v.floor < v.ceiling, `display threshold moved below it (${v.floor} < ${v.ceiling})`);
  assert.match(await hint.textContent(), /饱和阈值须高于显示阈值：已把显示阈值调为/);
  // saturation threshold 0 refused
  await page.fill('[data-ctl=ceiling]', '0');
  await page.press('[data-ctl=ceiling]', 'Enter');
  assert.deepEqual(await thr(), v, '0 refused');
  assert.match(await hint.textContent(), /饱和阈值必须大于 0/);
  // the sliders keep the order too
  await page.focus('[data-ctl=floor-slider]');
  await page.keyboard.press('End');
  v = await thr();
  assert.ok(v.floor < v.ceiling, `slider: display ${v.floor} < saturation ${v.ceiling}`);
  // 自动: both back, hint gone
  await page.click('[data-ctl=auto]');
  v = await thr();
  close(v.floor, m.auto, m.auto * 1e-6, '自动'); close(v.ceiling, m.p995, m.p995 * 1e-6, '自动');
  assert.equal(await hint.isVisible(), false, 'hint cleared');
  await noProblems(t);
  await t.close();
});

fxTest('colour bar and sliders: floating-point residue is left out of their range, weak real cells are not', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  // the next maps carry one residue cell (as sums of cancelling terms leave them) and, when asked,
  // one weak real cell (window.WEAK x the strongest one); expect = the smallest cell that is not residue
  await page.evaluate(() => {
    const st = window.HARNESS.inst.state, get = st.getMap;
    st.getMap = (req) => Promise.resolve(get(req)).then((m) => {
      m.grid[0] = 1.54e-14;
      if (window.WEAK) m.grid[1] = m.max * window.WEAK;
      let lo = Infinity;
      for (let i = 1; i < m.grid.length; i++) if (m.grid[i] > 0 && m.grid[i] < lo) lo = m.grid[i];
      m.min = 1.54e-14;
      m.expect = lo;
      return m;
    });
  });
  const look = async () => {
    await page.evaluate(() => window.HARNESS.inst.redraw(true));
    await settle(page);
    return page.evaluate(() => {
      const m = window.HARNESS.inst.getMap();
      return { min: m.min, max: m.max, expect: m.expect, labels: [...document.querySelectorAll('.hm-cbl span')].map((x) => x.textContent) };
    });
  };
  const num = (s) => +s.replace('e', 'e+').replace('e+-', 'e-');
  let r = await look();
  assert.equal(r.min, 1.54e-14);
  assert.ok(r.expect > r.max * 1e-7, `the fixture's smallest real cell (${r.expect})`);
  assert.doesNotMatch(r.labels[0], /e-1\d/, `lower label ${r.labels[0]}`);
  close(num(r.labels[0]), r.expect, r.expect * 0.01, 'lower label = the smallest cell that is not residue');
  // the display-threshold slider at its low end: that cell
  await page.focus('[data-ctl=floor-slider]');
  await page.keyboard.press('Home');
  let thr = await page.evaluate(() => window.HARNESS.inst.thresholds());
  close(thr.floor, r.expect, r.expect * 0.01, 'slider minimum');
  const svg = await page.evaluate(() => window.HARNESS.inst.toSVG());
  assert.ok(!/>1\.54e-14</.test(svg), 'no residue on the exported colour bar');
  // a weak real cell, 1e-8 of the strongest one: the low end of both
  await page.evaluate(() => { window.WEAK = 1e-8; });
  r = await look();
  close(r.expect, r.max * 1e-8, r.max * 1e-9, 'the weak cell is the smallest');
  close(num(r.labels[0]), r.expect, r.expect * 0.01, 'lower label = the weak cell');
  await page.focus('[data-ctl=floor-slider]');
  await page.keyboard.press('Home');
  thr = await page.evaluate(() => window.HARNESS.inst.thresholds());
  close(thr.floor, r.expect, r.expect * 0.01, 'slider minimum = the weak cell');
  await noProblems(t);
  await t.close();
});

// ------------------------------------------------------------------ species marks and legend
const rgbOf = (hex) => `rgb(${parseInt(hex.slice(1, 3), 16)}, ${parseInt(hex.slice(3, 5), 16)}, ${parseInt(hex.slice(5, 7), 16)})`;

fxTest('every species has its own colour, in the order of the result table; hiding, zoom and theme keep it', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  const info = await page.evaluate(() => {
    const inst = window.HARNESS.inst, st = inst.state;
    const drawn = {};
    st.marksDrawn.forEach((m) => { drawn[m.id] = (drawn[m.id] || 0) + 1; });
    return { idx: inst.colorIndices(), light: inst.colors('light'), dark: inst.colors('dark'), drawn,
      order: window.HEATMAP_FIXTURE.bundle.species_order, pal: window.LCMSHeatmap.speciesColors(20),
      species: st.species.map((s) => ({ id: s.id, percent: s.percent, name: s.name })) };
  });
  // colour index = place in species_order; colour = that entry of the theme's list
  info.order.forEach((id, i) => assert.equal(info.idx[id], i, `colour index of species ${id}`));
  for (const s of info.species) {
    assert.equal(info.light[s.id], info.pal.light[info.idx[s.id]], `light colour of ${s.name}`);
    assert.equal(info.dark[s.id], info.pal.dark[info.idx[s.id]], `dark colour of ${s.name}`);
  }
  assert.equal(new Set(Object.values(info.light)).size, info.species.length, 'no two species share a colour (light)');
  assert.equal(new Set(Object.values(info.dark)).size, info.species.length, 'no two species share a colour (dark)');
  // the legend: one swatch per species, numbered by colour index, nothing grey, no colour slots
  const sws = await page.$$eval('li[data-species] .hm-sw', (els) => els.map((e) => ({ id: e.closest('li').getAttribute('data-species'), n: e.getAttribute('data-color'), bg: getComputedStyle(e).backgroundColor })));
  assert.equal(sws.length, info.species.length, 'every species listed');
  for (const w of sws) {
    assert.equal(w.n, String(info.idx[w.id] + 1), `swatch number of ${w.id}`);
    assert.equal(w.bg, rgbOf(info.light[w.id]), `swatch colour of ${w.id}`);
  }
  assert.equal(await page.locator('.hm-lmsg, button.hm-slot').count(), 0, 'no colour slots to give or take');
  // species of the result table first, counted as the table counts them; the species it does not
  // list on their own (in_table false) under a heading of their own
  const split = await page.evaluate(() => {
    const sp = window.HARNESS.inst.state.species;
    const ids = (sel) => Array.from(document.querySelectorAll(sel)).map((li) => li.getAttribute('data-species'));
    return { heads: Array.from(document.querySelectorAll('.hm-legend h4')).map((e) => e.textContent),
      listed: sp.filter((s) => s.in_table !== false).map((s) => String(s.id)),
      apart: sp.filter((s) => s.in_table === false).map((s) => String(s.id)),
      first: ids('.hm-legend ul:not(.hm-apart-list) li[data-species]'), second: ids('.hm-legend ul.hm-apart-list li[data-species]') };
  });
  assert.ok(split.apart.length > 0, 'the fixture has species the table does not list');
  assert.deepEqual(split.heads, [`物种（${split.listed.length}）`, `未单独列出（${split.apart.length}）`]);
  assert.deepEqual(split.first.slice().sort(), split.listed.slice().sort());
  assert.deepEqual(split.second.slice().sort(), split.apart.slice().sort());
  const main = String(info.order[0]);
  assert.equal(info.light[main], LIGHT_1, 'the first species of the table has the first colour');
  let px = await pixels(page, [LIGHT_1]);
  assert.ok(px.near[0] > 100, `marks of the main species drawn in colour 1 (${px.near[0]} px)`);
  const other = String(info.order.find((id) => String(id) !== main && info.drawn[id]));
  const cOther = info.light[other];
  const pOther = await pixels(page, [cOther]);
  assert.ok(pOther.near[0] > 10, `another species drawn in its colour (${pOther.near[0]} px)`);

  // hiding the main species changes no other colour
  await page.locator(`li[data-species="${main}"] input[type=checkbox]`).uncheck();
  await page.mouse.move(5, 5);   // off the legend row (pointing at a row dims the other species)
  px = await pixels(page, [LIGHT_1, cOther]);
  assert.ok(px.near[0] < 10, `hidden species not drawn (${px.near[0]} px)`);
  assert.ok(px.near[1] >= pOther.near[0] * 0.8, `the other species keeps its colour (${px.near[1]} px)`);
  assert.deepEqual(await page.evaluate(() => window.HARNESS.inst.colorIndices()), info.idx, 'hiding moves no colour');
  assert.equal(await page.locator(`li[data-species="${main}"].hm-off`).count(), 1, 'hidden row marked');
  const hits = await page.evaluate((id) => window.HARNESS.inst.state.marksDrawn.filter((m) => String(m.id) === id).length, main);
  assert.equal(hits, 0, 'no hit boxes for a hidden species');
  await page.locator(`li[data-species="${main}"] input[type=checkbox]`).check();

  // a zoom keeps the colours
  const b = await plotBox(page);
  await page.mouse.move(b.x + b.w * 0.5, b.y + b.h * 0.5);
  await page.mouse.wheel(0, -300);
  await settle(page);
  assert.deepEqual(await page.evaluate(() => window.HARNESS.inst.colorIndices()), info.idx, 'zoom moves no colour');
  assert.deepEqual(await page.evaluate(() => window.HARNESS.inst.colors('light')), info.light);

  // theme switch: same index, the dark list
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
  await page.waitForTimeout(100);
  assert.deepEqual(await page.evaluate(() => window.HARNESS.inst.colors()), info.dark, 'dark theme: same index, dark colour');
  assert.equal(await page.locator(`li[data-species="${main}"] .hm-sw`).evaluate((e) => getComputedStyle(e).backgroundColor), rgbOf(DARK_1));
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'light'));
  await page.waitForTimeout(100);

  // neutral map: boxes in the species' colours; pointing at a legend row dims the others
  await page.selectOption('[data-ctl=kind]', 'neutral');
  await page.mouse.move(5, 5);
  await settle(page);
  const second = String(info.order[1]);
  const c2 = info.light[second];
  px = await pixels(page, [c2]);
  assert.ok(px.near[0] > 30, `neutral-map box of the second species in colour 2 (${px.near[0]} px)`);
  await page.hover(`li[data-species="${main}"]`);
  const pDim = await pixels(page, [c2]);
  assert.ok(pDim.near[0] < px.near[0] / 2, `pointing at another species' row dims this one (${pDim.near[0]} < ${px.near[0]})`);
  await page.mouse.move(5, 5);
  assert.ok(await page.evaluate(() => window.HARNESS.inst.state.marksDrawn.length) >= 5, 'neutral boxes are hit targets');
  await setMarks(page, false);
  px = await pixels(page, [c2]);
  assert.ok(px.near[0] < 5, 'marks off');
  await noProblems(t);
  await t.close();
});

fxTest('legend: a click on a name selects the species (species:select), a double click zooms to it', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  const sp = await page.evaluate(() => window.HARNESS.inst.state.species.find((s) => s.name === 'unknown -23076.5 Da'));
  const id = String(sp.id);
  await page.click(`li[data-species="${id}"] button.hm-name`);
  let ev = await events(page, 'species:select');
  assert.deepEqual(ev[ev.length - 1], { species_id: sp.id, id: sp.id, source: 'heatmap' });
  assert.equal(await page.locator(`li[data-species="${id}"].hm-selrow`).count(), 1, 'row marked as selected');
  await page.click(`li[data-species="${id}"] button.hm-name`);
  assert.equal((await events(page, 'species:select')).length, ev.length, 'a second click on the selected species sends nothing');
  const v0 = await view(page);
  await page.dblclick(`li[data-species="${id}"] button.hm-name`);
  await settle(page);
  const v1 = await view(page);
  assert.ok(v1.t1 - v1.t0 < (v0.t1 - v0.t0) * 0.8, `time range narrowed (${v0.t0}-${v0.t1} -> ${v1.t0}-${v1.t1})`);
  assert.ok(v1.t0 <= sp.rt_apex && sp.rt_apex <= v1.t1, 'the species apex in view');
  const mzs = sp.view.states.map((s) => s.mz);
  assert.ok(v1.y0 <= Math.min(...mzs) && Math.max(...mzs) <= v1.y1 && v1.y1 - v1.y0 < v0.y1 - v0.y0, 'its charge states in view');
  await noProblems(t);
  await t.close();
});

fxTest('more than 20 species: every one its own colour (fixed 20, then the extension), order from species_order', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  const res = await page.evaluate(() => {
    const F = window.HEATMAP_FIXTURE, b = JSON.parse(JSON.stringify(F.bundle));
    const base = b.species['8'];
    b.species = {};
    const ids = [];
    for (let i = 0; i < 26; i++) {
      const s = JSON.parse(JSON.stringify(base));
      s.id = 100 + i; s.name = 'sp' + i; s.mass = base.mass + 40 * i; s.percent = 26 - i;
      b.species[String(s.id)] = s; ids.push(s.id);
    }
    b.species_order = ids.slice().reverse();
    window.LCMS.bus.emit('process:done', { bundle: b });
    const inst = window.HARNESS.inst;
    return { ids, idx: inst.colorIndices(), light: inst.colors('light'), dark: inst.colors('dark'), pal: window.LCMSHeatmap.speciesColors(26),
      sw: Array.from(document.querySelectorAll('li[data-species] .hm-sw')).map((e) => getComputedStyle(e).backgroundColor) };
  });
  res.ids.slice().reverse().forEach((id, i) => {
    assert.equal(res.idx[id], i, `colour index of ${id}`);
    assert.equal(res.light[id], res.pal.light[i]); assert.equal(res.dark[id], res.pal.dark[i]);
  });
  assert.equal(new Set(Object.values(res.light)).size, 26, '26 colours, light');
  assert.equal(new Set(Object.values(res.dark)).size, 26, '26 colours, dark');
  assert.equal(res.sw.length, 26); assert.equal(new Set(res.sw).size, 26, 'legend swatches all different');
  await settle(page);
  await noProblems(t);
  await t.close();
});

fxTest('ramps 蓝绿黄 and 黑红黄 colour the map; species marks get a halo of the surface colour on them', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  const sceneInfo = () => page.evaluate(() => {
    const sc = window.HARNESS.inst.state.scene;
    const boxes = sc.items.filter((i) => i.type === 'box'), segs = sc.items.filter((i) => i.type === 'seg');
    return { boxes: boxes.length, boxHalo: boxes.filter((i) => !i.nohalo).length, segs: segs.length, segHalo: segs.filter((i) => i.halo).length };
  });
  let s = await sceneInfo();
  assert.ok(s.boxes > 10 && s.boxHalo === 0, `grey ramp: boxes without halo (${s.boxHalo} of ${s.boxes})`);
  for (const [ramp, top, zh] of [['viridis', '#fde725', '蓝绿黄'], ['inferno', '#fcffa4', '黑红黄']]) {
    const btn = page.locator(`[data-ctl=ramp] button[data-value=${ramp}]`);
    assert.equal((await btn.textContent()).trim(), zh);
    await btn.click();
    assert.equal(await btn.getAttribute('aria-pressed'), 'true');
    s = await sceneInfo();
    assert.equal(s.boxHalo, s.boxes, `${ramp}: every box has a halo`);
    assert.equal(s.segHalo, s.segs, `${ramp}: every tick has a halo`);
    await setMarks(page, false);
    const px = await pixels(page, [top]);
    assert.ok(px.near[0] > 20, `${ramp}: saturated cells in the ramp's top colour (${px.near[0]} px)`);
    const hue = await page.evaluate(() => {
      const inst = window.HARNESS.inst, g = inst.geometry(), c = document.querySelector('[data-role=map]');
      const d = c.getContext('2d').getImageData(g.left + 2, g.top + 2, g.pw - 4, g.ph - 4).data;
      let col = 0;
      for (let i = 0; i < d.length; i += 4) if (Math.max(d[i], d[i + 1], d[i + 2]) - Math.min(d[i], d[i + 1], d[i + 2]) > 60) col++;
      return col;
    });
    assert.ok(hue > 300, `${ramp}: coloured cells (${hue} px)`);
    await setMarks(page, true);
    await shot(page, `heatmap_light_${ramp}_mz.png`);
  }
  await page.click('[data-ctl=ramp] button[data-value=gray]');
  s = await sceneInfo();
  assert.equal(s.boxHalo, 0, 'back to grey: no halo');
  await noProblems(t);
  const d = await open('?theme=dark');
  await settle(d.page);
  await d.page.click('[data-ctl=ramp] button[data-value=inferno]');
  await d.page.selectOption('[data-ctl=kind]', 'neutral');
  await settle(d.page);
  await shot(d.page, 'heatmap_dark_inferno_neutral.png');
  await d.page.click('[data-ctl=ramp] button[data-value=viridis]');
  await d.page.selectOption('[data-ctl=kind]', 'mz');
  await settle(d.page);
  await shot(d.page, 'heatmap_dark_viridis_mz.png');
  await noProblems(d);
  await d.close();
  await t.close();
});

fxTest('m/z map: charge states closer than a box are drawn as short ticks beside the trace, boxes again after a zoom', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  const main = await page.evaluate(() => String(window.HEATMAP_FIXTURE.bundle.species_order[0]));
  const mainItems = () => page.evaluate((id) => {
    const sc = window.HARNESS.inst.state.scene;
    const it = sc.items.filter((i) => String(i.id) === id);
    return { boxes: it.filter((i) => i.type === 'box').map((i) => ({ y0: i.y0, y1: i.y1, x0: i.x0, x1: i.x1 })),
      segs: it.filter((i) => i.type === 'seg').map((i) => ({ x0: i.x0, x1: i.x1, y: i.y, hit: !!i.hit })),
      hits: window.HARNESS.inst.state.marksDrawn.filter((m) => String(m.id) === id).length };
  }, main);
  let m = await mainItems();
  assert.ok(m.segs.length >= 10, `crowded high-charge states as ticks (${m.segs.length})`);
  assert.ok(m.boxes.length >= 3, `separated states still as boxes (${m.boxes.length})`);
  for (const s of m.segs) assert.ok(s.x1 - s.x0 <= 8, 'a tick is short');
  // boxes never overlap each other
  const bx = m.boxes.slice().sort((a, b) => a.y0 - b.y0);
  for (let i = 1; i < bx.length; i++) assert.ok(bx[i].y0 >= bx[i - 1].y1, `boxes ${i - 1} and ${i} overlap`);
  assert.equal(m.hits, m.boxes.length + m.segs.length / 2, 'one hit target per state');
  await shot(page, 'heatmap_light_mz_ticks.png');
  await page.evaluate(() => window.HARNESS.inst.setView({ y0: 560, y1: 700 }));
  await settle(page);
  m = await mainItems();
  assert.equal(m.segs.length, 0, 'zoomed in: no ticks');
  assert.ok(m.boxes.length >= 5, `zoomed in: boxes (${m.boxes.length})`);
  await noProblems(t);
  await t.close();
});

fxTest('labels: the pointed or selected species first, then by amount (the main species keeps its label)', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  await page.selectOption('[data-ctl=kind]', 'neutral');
  await page.mouse.move(5, 5);
  await settle(page);
  const order = await page.evaluate(() => window.HEATMAP_FIXTURE.bundle.species_order.map(String));
  const labels = () => page.evaluate(() => window.HARNESS.inst.state.scene.labels.map((l) => ({ id: String(l.id), text: l.text })));
  let L = await labels();
  assert.equal(L[0].id, order[0], 'the largest species placed first');
  assert.ok(L[0].text.startsWith('main · '), L[0].text);
  const pct = await page.evaluate(() => { const o = {}; window.HARNESS.inst.state.species.forEach((s) => { o[s.id] = s.percent || 0; }); return o; });
  for (let i = 1; i < L.length; i++) assert.ok(pct[L[i - 1].id] >= pct[L[i].id], `label ${i} placed after a larger species`);
  // select a small species next to the main one: its label goes first
  const lys = await page.evaluate(() => String(window.HARNESS.inst.state.species.find((s) => /Lys loss/.test(s.name)).id));
  await page.evaluate((id) => window.HARNESS.inst.select(+id), lys);
  L = await labels();
  assert.equal(L[0].id, lys, 'the selected species placed first');
  assert.ok(L.some((l) => l.id === order[0]), 'the main species still labelled');
  // the export places the same labels
  const svg = await page.evaluate(() => window.HARNESS.inst.toSVG());
  assert.ok(svg.includes('main · 28113.8 Da'), 'main label in the SVG');
  await noProblems(t);
  await t.close();
});

fxTest('neutral map: a label is not put on or inside another species\' box; one with no clear place is left out', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  await page.selectOption('[data-ctl=kind]', 'neutral');
  await page.mouse.move(5, 5);
  await settle(page);
  const res = await page.evaluate(() => {
    const sc = window.HARNESS.inst.state.scene;
    const boxes = sc.items.filter((i) => i.type === 'box' && !i.adduct);
    return { labels: sc.labels.map((l) => ({ id: String(l.id), text: l.text, box: l.box })),
      boxes: boxes.map((b) => ({ id: String(b.id), x0: b.x0, x1: b.x1, y0: b.y0, y1: b.y1 })),
      n: window.HARNESS.inst.state.species.length };
  });
  assert.ok(res.labels.length >= 3, `labels placed (${res.labels.length})`);
  for (const l of res.labels.slice(1)) {   // the first (largest) keeps its first free place
    const b = { x0: l.box.x, x1: l.box.x + l.box.w, y0: l.box.y, y1: l.box.y + l.box.h };
    for (const o of res.boxes) {
      if (o.id === l.id) continue;
      const hit = b.x0 < o.x1 && b.x1 > o.x0 && b.y0 < o.y1 && b.y1 > o.y0;
      assert.ok(!hit, `label "${l.text}" on the box of species ${o.id}`);
    }
  }
  // pointing at a species shows its label
  const unlabelled = await page.evaluate(() => {
    const st = window.HARNESS.inst.state, have = new Set(st.scene.labels.map((l) => String(l.id)));
    const s = st.species.find((x) => !have.has(String(x.id)) && st.scene.items.some((i) => String(i.id) === String(x.id)));
    return s ? String(s.id) : null;
  });
  if (unlabelled) {
    await page.hover(`li[data-species="${unlabelled}"] .hm-name`);
    await page.waitForTimeout(150);
    assert.ok(await page.evaluate((id) => window.HARNESS.inst.state.scene.labels.some((l) => String(l.id) === id), unlabelled),
      'the pointed species gets its label');
  }
  await noProblems(t);
  await t.close();
});

// labels in the scene that lie on another species' box or tick (with the boxes they are on)
async function labelsOnOthers(page) {
  return page.evaluate(() => {
    const sc = window.HARNESS.inst.state.scene;
    const marks = sc.items.filter((i) => !i.adduct).map((i) => (i.type === 'box'
      ? { id: String(i.id), x0: i.x0, x1: i.x1, y0: i.y0, y1: i.y1 } : { id: String(i.id), x0: i.x0, x1: i.x1, y0: i.y - 1, y1: i.y + 1 }));
    const on = [];
    for (const l of sc.labels) {
      const b = { x0: l.box.x, x1: l.box.x + l.box.w, y0: l.box.y, y1: l.box.y + l.box.h };
      const o = marks.find((m) => m.id !== String(l.id) && b.x0 < m.x1 && b.x1 > m.x0 && b.y0 < m.y1 && b.y1 > m.y0);
      if (o) on.push({ id: String(l.id), text: l.text, on: o.id });
    }
    const n = {};
    sc.labels.forEach((l) => { n[l.id] = (n[l.id] || 0) + 1; });
    return { on, n };
  });
}

fxTest('m/z map: a charge label is not put on another species\' box; the selected species keeps its labels', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  await page.evaluate(() => window.HARNESS.inst.setView({ y0: 560, y1: 700 }));
  await settle(page);
  await page.mouse.move(5, 5);
  // two species beside the main one, with its charge states: both places of each of its charge
  // labels (right and left of its boxes) are on their boxes
  const main = await page.evaluate(() => {
    const b = window.HEATMAP_FIXTURE.bundle, id = String(b.species_order[0]), m = b.species[id];
    const sp = Object.assign({}, b.species);
    const side = (nid, a, z) => Object.assign({}, m, { id: nid, name: 'side ' + nid, percent: 0.01, percent_base: 0.01, rt_start: a, rt_end: z, rt_apex: (a + z) / 2 });
    sp['901'] = side(901, m.rt_start - 0.3, m.rt_start - 0.03);
    sp['902'] = side(902, m.rt_end + 0.03, m.rt_end + 0.3);
    window.HARNESS.inst.setSpecies(Object.assign({}, b, { species: sp, species_order: b.species_order.concat([901, 902]) }));
    return id;
  });
  await settle(page);
  let r = await labelsOnOthers(page);
  assert.deepEqual(r.on, [], 'no charge label on another species\' box');
  assert.ok(!r.n[main], `the main species' labels, with no clear place, are left out (${r.n[main] || 0})`);
  assert.ok(Object.keys(r.n).length >= 2, 'other species keep labels: ' + JSON.stringify(r.n));
  // selected: its labels are drawn all the same
  await page.evaluate((id) => window.HARNESS.inst.select(+id), main);
  r = await labelsOnOthers(page);
  assert.ok(r.n[main] >= 3, `the selected species' charge labels are shown (${r.n[main] || 0})`);
  assert.ok(r.on.every((o) => o.id === main), 'only the selected species\' labels may lie on other boxes: ' + JSON.stringify(r.on.slice(0, 3)));
  await noProblems(t);
  await t.close();
});

fxTest('neutral map: the largest species keeps its label with no clear place, also while another species is selected', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  await page.selectOption('[data-ctl=kind]', 'neutral');
  await page.mouse.move(5, 5);
  await settle(page);
  await page.evaluate(() => {
    const b = window.HEATMAP_FIXTURE.bundle, m = b.species[String(b.species_order[0])];
    window.HARNESS.inst.setView({ y0: m.mass - 1100, y1: m.mass + 1100 });
  });
  await settle(page);
  // four small species around the largest one: above and below its box, before and after its time
  // window, so that every place of its label lies on one of their boxes
  const main = await page.evaluate(() => {
    const inst = window.HARNESS.inst, b = window.HEATMAP_FIXTURE.bundle, id = String(b.species_order[0]), m = b.species[id];
    const box = inst.state.scene.items.find((i) => i.type === 'box' && !i.adduct && String(i.id) === id);
    const v = inst.getView(), g = inst.geometry();
    const massAt = (py) => {
      const f = (g.top + g.ph - py) / g.ph;
      return v.yscale === 'log' ? Math.exp(Math.log(v.y0) + f * (Math.log(v.y1) - Math.log(v.y0))) : v.y0 + f * (v.y1 - v.y0);
    };
    const sp = Object.assign({}, b.species);
    const side = (nid, mass, a, z) => Object.assign({}, m, { id: nid, name: 'side ' + nid, mass, percent: 0.01, percent_base: 0.01, rt_start: a, rt_end: z, rt_apex: (a + z) / 2 });
    sp['901'] = side(901, massAt(box.y0 - 17), m.rt_start, m.rt_end);
    sp['902'] = side(902, massAt(box.y1 + 17), m.rt_start, m.rt_end);
    sp['903'] = side(903, m.mass, m.rt_end + 0.02, m.rt_end + 0.5);
    sp['904'] = side(904, m.mass, m.rt_start - 0.5, m.rt_start - 0.02);
    inst.setSpecies(Object.assign({}, b, { species: sp, species_order: b.species_order.concat([901, 902, 903, 904]) }));
    return id;
  });
  await settle(page);
  let r = await labelsOnOthers(page);
  assert.equal(r.n[main], 1, 'the largest species keeps its label');
  assert.ok(r.on.some((o) => o.id === main), 'its label had no clear place: ' + JSON.stringify(r.on));
  for (const id of ['901', '902', '903', '904']) {
    await page.evaluate((x) => window.HARNESS.inst.select(+x), id);
    r = await labelsOnOthers(page);
    assert.equal(r.n[id], 1, `the selected species ${id} labelled`);
    assert.equal(r.n[main], 1, `species ${id} selected: the largest species still labelled`);
  }
  await noProblems(t);
  await t.close();
});

// the count above the legend's list on the m/z map, as the tagged species are (r from check())
function noteSays(r) {
  const n = r.below.length, nz = r.empty.length, head = '当前显示阈值下有 ' + n + ' 个物种框内为空（标“低于显示阈值”）；';
  const want = !nz ? head + '调低显示阈值即可看到。' : nz === n ? head + '这些框内没有信号，调低显示阈值也看不到。'
    : head + '调低显示阈值可看到其中 ' + (n - nz) + ' 个的信号，另 ' + nz + ' 个框内没有信号。';
  assert.equal(r.note, want);
}

fxTest('species with no cell above the display threshold: legend tag 低于显示阈值 and a count in the legend, also in the export; the plot keeps its size', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  await page.selectOption('[data-ctl=kind]', 'neutral');
  await page.mouse.move(5, 5);
  await settle(page);
  // the tagged species, checked against the map: no cell inside its drawn box above the threshold
  const check = () => page.evaluate(() => {
    const inst = window.HARNESS.inst, m = inst.getMap(), v = inst.getView(), g = inst.geometry(), floor = inst.thresholds().floor;
    const tv = (px) => v.t0 + (px - g.left) / g.pw * (v.t1 - v.t0);
    const yv = (py) => v.y0 + (g.top + g.ph - py) / g.ph * (v.y1 - v.y0);
    const peak = {};
    for (const it of inst.state.scene.items) {
      if (it.type !== 'box' || it.adduct) continue;
      const cx0 = Math.max(0, Math.floor((tv(it.x0) - m.t0) / (m.t1 - m.t0) * m.nx)), cx1 = Math.min(m.nx - 1, Math.floor((tv(it.x1) - m.t0) / (m.t1 - m.t0) * m.nx));
      const cy0 = Math.max(0, Math.floor((yv(it.y1) - m.y0) / (m.y1 - m.y0) * m.ny)), cy1 = Math.min(m.ny - 1, Math.floor((yv(it.y0) - m.y0) / (m.y1 - m.y0) * m.ny));
      let best = 0;
      for (let y = cy0; y <= cy1; y++) for (let x = cx0; x <= cx1; x++) best = Math.max(best, m.grid[y * m.nx + x]);
      peak[it.id] = Math.max(peak[it.id] || 0, best);
    }
    const below = inst.belowFloor().sort();
    const shown = [...document.querySelectorAll('li[data-species] .hm-below')].filter((x) => !x.hidden);
    const tags = shown.map((x) => x.closest('li').dataset.species).sort();
    // tagged species whose boxes hold no signal at all (their tooltip says a lower threshold shows nothing)
    const empty = shown.filter((x) => /没有信号.*调低显示阈值也看不到/.test(x.title)).map((x) => x.closest('li').dataset.species).sort();
    const bn = document.querySelector('[data-role=below-note]');
    return { floor, max: m.max, below, tags, empty, peak, note: bn && !bn.hidden ? bn.textContent : '', plot: [document.querySelector('.hm-plot').clientWidth, document.querySelector('.hm-plot').clientHeight],
      requests: inst.stats.requests, mapNote: document.querySelector('.hm-note').textContent };
  });
  let r = await check();
  const first = r;
  assert.deepEqual(r.tags, r.below, 'legend tags = the species judged below the threshold');
  assert.equal(r.note === '', r.below.length === 0, 'the count in the legend only when some are tagged');
  for (const [id, pk] of Object.entries(r.peak)) {
    assert.equal(r.below.includes(String(id)), !(pk > r.floor), `species ${id}: peak ${pk} vs display threshold ${r.floor}`);
  }
  // a display threshold at half the strongest cell: the main species stays, most others are tagged
  const main = await page.evaluate(() => String(window.HEATMAP_FIXTURE.bundle.species_order[0]));
  await page.fill('[data-ctl=floor]', String(Math.round(r.max * 0.5)));
  await page.press('[data-ctl=floor]', 'Enter');
  r = await check();
  assert.ok(!r.below.includes(main), 'the main species is above it');
  assert.ok(r.below.length >= 3, `species tagged: ${r.below}`);
  assert.deepEqual(r.tags, r.below);
  for (const [id, pk] of Object.entries(r.peak)) assert.equal(r.below.includes(String(id)), !(pk > r.floor), `species ${id}`);
  assert.match(r.note, new RegExp('当前显示阈值下有 ' + r.below.length + ' 个物种框内为空（标“低于显示阈值”），常见于只有一个电荷态的物种.*改看 m/z 图'));
  // a threshold redraws, it does not change the layout (the plot keeps its size: no map fetched again)
  assert.deepEqual(r.plot, first.plot, 'plot size');
  assert.equal(r.requests, first.requests, 'no map fetched again');
  assert.equal(r.mapNote, first.mapNote, 'the note above the map stays as it is');
  const tip = await page.getAttribute('li[data-species] .hm-below:not([hidden])', 'title');
  assert.match(tip, /调低显示阈值/);
  const svg = await page.evaluate(() => window.HARNESS.inst.toSVG());
  assert.ok(svg.includes('* 低于显示阈值：框内为空'), 'the exported legend marks them');
  // the threshold at the bottom of its slider: none left
  await page.focus('[data-ctl=floor-slider]');
  await page.keyboard.press('Home');
  r = await check();
  assert.deepEqual(r.tags, r.below);
  assert.ok(r.below.every((id) => !(r.peak[id] > r.floor)));
  assert.equal(r.note === '', r.below.length === 0);
  // the m/z map: the legend tags and the count follow its own threshold
  await page.selectOption('[data-ctl=kind]', 'mz');
  await settle(page);
  assert.equal(await page.isVisible('.hm-note'), false);
  await page.fill('[data-ctl=floor]', String(Math.round(await page.evaluate(() => window.HARNESS.inst.getMap().max) * 0.5)));
  await page.press('[data-ctl=floor]', 'Enter');
  r = await check();
  assert.deepEqual(r.tags, r.below);
  assert.ok(r.below.length >= 3, `m/z map, species tagged: ${r.below}`);
  noteSays(r);
  await shot(page, 'heatmap_light_below_floor.png');
  // m/z 560-700 at the automatic threshold: a tagged species whose boxes hold no signal at all is
  // counted apart (a lower display threshold shows nothing there), with its own tooltip
  await page.click('[data-ctl=auto]');
  await page.evaluate(() => window.HARNESS.inst.setView({ y0: 560, y1: 700 }));
  await settle(page);
  r = await check();
  assert.deepEqual(r.tags, r.below);
  assert.ok(r.empty.length >= 1 && r.empty.length < r.below.length, `tagged ${r.below}, no signal ${r.empty}`);
  for (const id of r.empty) if (id in r.peak) assert.equal(r.peak[id], 0, `species ${id}: nothing in its boxes`);
  noteSays(r);
  const tips = await page.$$eval('li[data-species] .hm-below:not([hidden])', (a) => a.map((x) => x.title));
  assert.ok(tips.some((x) => /调低显示阈值即可看到/.test(x)) && tips.some((x) => /调低显示阈值也看不到/.test(x)), tips.join(' | '));
  await noProblems(t);
  await t.close();
});

fxTest('process:done takes the processed run: its polarity, fresh maps and the species', async () => {
  const t = await open('?nobundle=1');
  const { page } = t;
  await settle(page);
  const before = await page.evaluate(() => ({ pol: window.HARNESS.inst.getView().polarity, scans: window.HARNESS.inst.getMap().scans_used, legend: document.querySelectorAll('li[data-species]').length, req: window.HARNESS.inst.stats.requests }));
  assert.equal(before.pol, 1); assert.equal(before.scans, 180); assert.equal(before.legend, 0);
  // the processed run is negative (its polarity stated at processing): the store and the bundle say so
  await page.evaluate(() => {
    window.HARNESS.store.pol.fill(-1);
    const b = JSON.parse(JSON.stringify(window.HEATMAP_FIXTURE.bundle));
    b.run.polarities = [-1];
    b.run.polarity_tags = { positive: 0, negative: b.run.n_scans, untagged: 0 };
    Object.values(b.species).forEach((s) => { s.polarity = -1; });
    window.LCMS.bus.emit('process:done', { bundle: b });
  });
  await settle(page);
  const after = await page.evaluate(() => {
    const inst = window.HARNESS.inst, m = inst.getMap();
    return { pol: inst.getView().polarity, mapPol: m.polarity, scans: m.scans_used, max: m.max, legend: document.querySelectorAll('li[data-species]').length,
      marks: inst.state.marksDrawn.length, req: inst.stats.requests, status: document.querySelector('[data-role=status]').textContent,
      sel: document.querySelector('[data-ctl=polarity]').value };
  });
  assert.equal(after.pol, -1, 'polarity of the processed run');
  assert.equal(after.mapPol, -1, 'a new map of that polarity');
  assert.equal(after.scans, 180, 'all its scans'); assert.ok(after.max > 0);
  assert.ok(after.req > before.req, 'map requested again');
  assert.equal(after.legend, 11, 'species listed'); assert.ok(after.marks > 10, 'species marked');
  assert.match(after.status, /180 次扫描/);
  await noProblems(t);
  await t.close();
});

// ------------------------------------------------------------------ tooltip and clicks
fxTest('tooltip text; a click emits viewer:goto, a click on a mark emits species:select', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  // zoom on the main species so its marks are large
  const main = await page.evaluate(() => {
    const st = window.HARNESS.inst.state;
    return st.species.slice().sort((a, b) => (b.percent || 0) - (a.percent || 0))[0];
  });
  await page.evaluate((id) => window.LCMS.bus.emit('heatmap:show', { species_id: id, kind: 'mz' }), main.id);
  await settle(page);
  assert.equal(await page.locator(`li[data-species="${main.id}"].hm-selrow`).count(), 1, 'heatmap:show selects the species');
  const v = await view(page);
  assert.ok(v.t0 <= main.rt_start && v.t1 >= main.rt_end, 'heatmap:show zooms to the species');
  const b = await plotBox(page);
  // an empty point and a point on a mark of the main species (topmost there)
  const pts = await page.evaluate((id) => {
    const inst = window.HARNESS.inst, st = inst.state, g = inst.geometry();
    const at = (x, y) => st.marksDrawn.filter((m) => x >= m.x0 && x <= m.x1 && y >= m.y0 && y <= m.y1);
    let empty = null, onMark = null;
    for (let fy = 0.05; fy < 0.95 && !empty; fy += 0.013) {
      for (let fx = 0.05; fx < 0.95; fx += 0.05) {
        const x = g.left + g.pw * fx, y = g.top + g.ph * fy;
        const a = at(x, y), a2 = at(x, y - 6).concat(at(x, y + 6));
        if (!a.length && !a2.length) { empty = { x, y }; break; }
      }
    }
    for (let i = st.marksDrawn.length - 1; i >= 0 && !onMark; i--) {
      const m = st.marksDrawn[i];
      if (String(m.id) !== String(id)) continue;
      const x = (m.x0 + m.x1) / 2, y = (m.y0 + m.y1) / 2;
      const a = at(x, y);
      if (a.length && String(a[a.length - 1].id) === String(id) && x > g.left && x < g.left + g.pw && y > g.top && y < g.top + g.ph) onMark = { x, y, z: m.z };
    }
    return { empty, onMark };
  }, main.id);
  assert.ok(pts.empty && pts.onMark, 'found an empty point and a mark');

  // tooltip on the empty point
  await page.mouse.move(b.cb.x + pts.empty.x, b.cb.y + pts.empty.y);
  const tip = page.locator('.hm-tip');
  assert.ok(await tip.isVisible(), 'tooltip shown');
  const tt = await tip.textContent();
  assert.match(tt, /RT \d+\.\d{3} min/);
  assert.match(tt, /m\/z \d+\.\d+/);
  assert.match(tt, /强度 /);
  // tooltip on the mark names the species and its charge
  await page.mouse.move(b.cb.x + pts.onMark.x, b.cb.y + pts.onMark.y);
  const tt2 = await tip.textContent();
  assert.ok(tt2.includes(main.name), 'tooltip names the species');
  assert.ok(tt2.includes('z = ' + Math.abs(pts.onMark.z)), 'tooltip gives the charge state');
  assert.equal(await page.locator(`li[data-species="${main.id}"].hm-hl`).count(), 1, 'legend row highlighted while pointing at its mark');

  // click on the empty point: viewer:goto with the time and m/z under the pointer
  await page.mouse.click(b.cb.x + pts.empty.x, b.cb.y + pts.empty.y);
  await page.waitForTimeout(400);
  const go = await events(page, 'viewer:goto');
  assert.equal(go.length, 1, 'one viewer:goto');
  const vv = await view(page);
  const expRt = vv.t0 + (pts.empty.x - b.g.left) / b.g.pw * (vv.t1 - vv.t0);
  const expMz = vv.y0 + (b.g.top + b.g.ph - pts.empty.y) / b.g.ph * (vv.y1 - vv.y0);
  close(go[0].rt, expRt, (vv.t1 - vv.t0) / b.g.pw * 1.5, 'viewer:goto rt');
  close(go[0].mz, expMz, (vv.y1 - vv.y0) / b.g.ph * 1.5, 'viewer:goto mz');
  assert.equal(go[0].polarity, 1);
  // click on the mark: species:select
  await page.mouse.click(b.cb.x + pts.onMark.x, b.cb.y + pts.onMark.y);
  await page.waitForTimeout(400);
  const sel = await events(page, 'species:select');
  assert.equal(sel.length, 1, 'one species:select');
  assert.equal(String(sel[0].species_id), String(main.id));
  assert.equal(sel[0].source, 'heatmap');
  assert.equal((await events(page, 'viewer:goto')).length, 1, 'a click on a mark does not move the viewer');

  // neutral map: viewer:goto carries the mass
  await page.selectOption('[data-ctl=kind]', 'neutral');
  await settle(page);
  const nb = await plotBox(page);
  const np = await page.evaluate(() => {
    const inst = window.HARNESS.inst, st = inst.state, g = inst.geometry();
    for (let fy = 0.05; fy < 0.95; fy += 0.02) for (let fx = 0.05; fx < 0.95; fx += 0.05) {
      const x = g.left + g.pw * fx, y = g.top + g.ph * fy;
      if (!st.marksDrawn.some((m) => x >= m.x0 - 2 && x <= m.x1 + 2 && y >= m.y0 - 2 && y <= m.y1 + 2)) return { x, y };
    }
    return null;
  });
  await page.mouse.click(nb.cb.x + np.x, nb.cb.y + np.y);
  await page.waitForTimeout(400);
  const go2 = await events(page, 'viewer:goto');
  assert.equal(go2.length, 2);
  assert.ok(go2[1].mass > 0 && go2[1].mz === undefined, 'neutral map: viewer:goto {rt, mass}');
  // another view's species:select highlights the row
  await page.evaluate((id) => window.LCMS.bus.emit('species:select', { species_id: id }), main.id);
  assert.equal(await page.locator(`li[data-species="${main.id}"].hm-selrow`).count(), 1);
  await noProblems(t);
  await t.close();
});

// ------------------------------------------------------------------ export
fxTest('SVG export: well-formed, embedded PNG image, axes, Chinese labels and legend; light theme', async () => {
  const t = await open('?theme=dark');
  const { page } = t;
  await settle(page);
  await page.click('[data-ctl=save-image]');
  await page.click('[data-export=svg]');
  await page.waitForFunction(() => window.HARNESS.saved.length === 1);
  const rec = await page.evaluate(() => window.HARNESS.saved[0]);
  assert.equal(rec.name, 'synthetic_protein_二维图_mz-时间.svg');
  assert.equal(rec.mime, 'image/svg+xml');
  const res = await page.evaluate((text) => {
    const doc = new DOMParser().parseFromString(text, 'image/svg+xml');
    const err = doc.getElementsByTagName('parsererror').length;
    const svg = doc.documentElement;
    const imgs = Array.from(doc.getElementsByTagName('image')).map((i) => i.getAttribute('href') || '');
    const texts = Array.from(doc.getElementsByTagName('text')).map((x) => x.textContent);
    return { err, root: svg.nodeName, w: +svg.getAttribute('width'), h: +svg.getAttribute('height'), imgs: imgs.map((s) => s.slice(0, 22)), texts, bg: doc.querySelector('rect').getAttribute('fill') };
  }, rec.text);
  assert.equal(res.err, 0, 'SVG parses as XML');
  assert.equal(res.root, 'svg');
  assert.ok(res.imgs.length >= 1 && res.imgs[0] === 'data:image/png;base64,', 'map embedded as a PNG image');
  for (const s of ['保留时间 (min)', 'm/z', '物种', '强度']) assert.ok(res.texts.includes(s), `text ${s}`);
  assert.ok(res.texts.some((s) => s.includes('二维图') && s.includes('synthetic_protein')), 'title');
  assert.ok(res.texts.some((s) => s.includes('main')), 'legend lists the species');
  assert.ok(res.texts.some((s) => /显示阈值 .* 饱和阈值/.test(s)), 'thresholds stated');
  assert.equal(res.bg, '#ffffff', 'export is light even in the dark theme');
  assert.ok(rec.text.includes(LIGHT_1) && !rec.text.includes(DARK_1), 'export uses the light palette');
  const ev = await events(page, 'plot:exported');
  assert.deepEqual(ev[0], { kind: 'svg', filename: rec.name, plot: 'heatmap', saved_as: rec.name });
  // neutral map export
  await page.selectOption('[data-ctl=kind]', 'neutral');
  await settle(page);
  const svg2 = await page.evaluate(() => window.HARNESS.inst.toSVG());
  assert.ok(svg2.includes('中性质量 (Da)') && svg2.includes('显示辅助'), 'neutral export has its axis title and note');
  await noProblems(t);
  await t.close();
});

fxTest('PNG export decodes at twice the size; CSV export has its header lines and the matrix', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  await page.click('[data-ctl=save-image]');
  await page.click('[data-export=png]');
  await page.waitForFunction(() => window.HARNESS.saved.length === 1, null, { timeout: 15000 });
  const png = await page.evaluate(async () => {
    const rec = window.HARNESS.saved[0];
    const svg = window.HARNESS.inst.toSVG();
    const m = /width="(\d+)" height="(\d+)"/.exec(svg);
    const blob = await (await fetch('data:image/png;base64,' + rec.base64)).blob();
    const bmp = await createImageBitmap(blob);
    const c = document.createElement('canvas');
    c.width = bmp.width; c.height = bmp.height;
    const ctx = c.getContext('2d');
    ctx.drawImage(bmp, 0, 0);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    let nonwhite = 0;
    for (let i = 0; i < d.length; i += 16) if (d[i] < 200 || d[i + 1] < 200 || d[i + 2] < 200) nonwhite++;
    return { name: rec.name, mime: rec.mime, w: bmp.width, h: bmp.height, sw: +m[1], sh: +m[2], nonwhite };
  });
  assert.equal(png.name, 'synthetic_protein_二维图_mz-时间.png');
  assert.equal(png.w, png.sw * 2); assert.equal(png.h, png.sh * 2);
  assert.ok(png.nonwhite > 1000, `PNG has the map drawn (${png.nonwhite})`);

  // CSV of the current view
  await page.click('[data-ctl=export-csv]');
  await page.waitForFunction(() => window.HARNESS.saved.length === 2);
  const csv = await page.evaluate(() => window.HARNESS.saved[1]);
  const m = await mapInfo(page);
  assert.equal(csv.name, 'synthetic_protein_二维图_mz-时间.csv');
  assert.equal(csv.text.charCodeAt(0), 0xfeff, 'BOM for Excel');
  const lines = csv.text.slice(1).split('\r\n').filter((l) => l.length);
  const head = lines.filter((l) => l.startsWith('# '));
  assert.ok(head.length >= 8, 'header lines');
  assert.ok(head[0].includes('二维图数据'));
  assert.ok(head.some((l) => l.includes('格子 (cells): ' + m.nx + ' 列')), 'header states the matrix size');
  const rows = lines.filter((l) => !l.startsWith('#'));
  assert.equal(rows.length, m.ny + 1, 'one row of time centres + ny rows');
  assert.equal(rows[0].split(',').length, m.nx + 1);
  assert.equal(rows[1].split(',').length, m.nx + 1);
  assert.ok(+rows[1].split(',')[0] < +rows[rows.length - 1].split(',')[0], 'mass ascending');
  const sum = rows.slice(1).reduce((a, r) => a + r.split(',').slice(1).reduce((x, v) => x + +v, 0), 0);
  const gsum = await page.evaluate(() => Array.from(window.HARNESS.inst.getMap().grid).reduce((a, b) => a + b, 0));
  close(sum, gsum, gsum * 1e-4, 'CSV cells sum to the map');

  // more than 4 million cells: refused with a Chinese message
  await page.evaluate(() => window.HARNESS.inst.setResolution({ nx: 2100, ny: 2000 }));
  await settle(page);
  await page.click('[data-ctl=export-csv]');
  await page.waitForTimeout(100);
  const err = await events(page, 'plot:export-error');
  assert.equal(err.length, 1);
  assert.match(err[0].message_zh, /超过 400 万/);
  assert.match(await page.locator('[data-role=status]').textContent(), /导出失败/);
  await page.evaluate(() => window.HARNESS.inst.setResolution(null));
  await settle(page);
  await noProblems(t);
  await t.close();
});

// ------------------------------------------------------------------ themes and screenshots
fxTest('light and dark themes (screenshots at 1366x768); theme switch redraws', async () => {
  const t = await open();
  const { page } = t;
  await settle(page);
  let px = await pixels(page);
  assert.deepEqual(px.surface, [255, 255, 255]);
  await shot(page, 'heatmap_light_mz.png');
  await page.selectOption('[data-ctl=kind]', 'neutral');
  await settle(page);
  await shot(page, 'heatmap_light_neutral.png');
  // switch the page to dark: the map redraws in the dark theme
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
  await page.waitForTimeout(100);
  const corner = await page.evaluate(() => Array.from(document.querySelector('[data-role=map]').getContext('2d').getImageData(3, 3, 1, 1).data.slice(0, 3)));
  assert.deepEqual(corner, [0x17, 0x19, 0x1c], 'dark plot surface');
  const c1 = await page.evaluate(() => window.HARNESS.inst.colors()[window.HEATMAP_FIXTURE.bundle.species_order[0]]);
  assert.equal(c1, DARK_1, 'dark species colours');
  await t.close();

  const d = await open('?theme=dark');
  await settle(d.page);
  px = await pixels(d.page, [DARK_1]);
  assert.deepEqual(px.surface, [0x17, 0x19, 0x1c]);
  assert.ok(px.near[0] > 50, 'dark-theme marks in the dark palette');
  const bright = await d.page.evaluate(() => {
    const inst = window.HARNESS.inst, g = inst.geometry(), c = document.querySelector('[data-role=map]');
    const dd = c.getContext('2d').getImageData(g.left + 2, g.top + 2, g.pw - 4, g.ph - 4).data;
    let n = 0;
    for (let i = 0; i < dd.length; i += 4) if (dd[i] > 200 && dd[i + 1] > 200 && dd[i + 2] > 200) n++;
    return n;
  });
  assert.ok(bright > 50, 'strong cells are light on the dark surface');
  const fg = await d.page.locator('.hm-legend h4:not(.hm-apart)').evaluate((e) => getComputedStyle(e).color);
  assert.equal(fg, 'rgb(230, 232, 235)', 'legend text in the dark text colour');
  await shot(d.page, 'heatmap_dark_mz.png');
  await d.page.selectOption('[data-ctl=kind]', 'neutral');
  await settle(d.page);
  await shot(d.page, 'heatmap_dark_neutral.png');
  await noProblems(d);
  await d.close();
});

// ------------------------------------------------------------------ excluded ions, empty states
fxTest('「隐藏已排除的离子」 drops the excluded m/z windows; hidden when the page passes none', async () => {
  const t = await open('?exclude=1');
  const { page } = t;
  await settle(page);
  const cb = page.locator('[data-ctl=hide-excluded]');
  assert.ok(await cb.isVisible(), 'option shown when the page passes exclusions');
  assert.equal(await cb.isChecked(), false, 'off by default');
  const rowsSum = () => page.evaluate(() => {
    const m = window.HARNESS.inst.getMap();
    let s = 0;
    for (let y = 0; y < m.ny; y++) {
      const lo = m.y0 + y / m.ny * (m.y1 - m.y0), hi = lo + (m.y1 - m.y0) / m.ny;
      if (lo >= 1500.5 && hi <= 1519.5) for (let x = 0; x < m.nx; x++) s += m.grid[y * m.nx + x];
    }
    return s;
  });
  await page.fill('[data-ctl=y0]', '1450');
  await page.fill('[data-ctl=y1]', '1570');
  await page.click('[data-ctl=apply]');
  await settle(page);
  const before = await rowsSum();
  assert.ok(before > 0, 'signal inside the 1500-1520 window before');
  const s0 = await stats(page);
  await cb.check();
  await settle(page);
  assert.ok((await stats(page)).requests > s0.requests, 'the option asks for a new map');
  const m = await mapInfo(page);
  assert.equal(m.excluded_windows, 2);
  assert.equal(await rowsSum(), 0, 'nothing drawn inside the excluded window');
  assert.match(await page.locator('[data-role=status]').textContent(), /已隐藏 2 个排除窗口/);
  // the page's exclusions change: the map follows
  await page.evaluate(() => window.LCMS.bus.emit('tic:exclude-changed', { windows: [{ lo: 1000, hi: 1001 }] }));
  await settle(page);
  assert.equal((await mapInfo(page)).excluded_windows, 1);
  assert.ok(await rowsSum() > 0, 'signal back once the window is no longer excluded');
  await noProblems(t);
  await t.close();

  const n = await open();
  await settle(n.page);
  assert.equal(await n.page.locator('[data-ctl=hide-excluded]').isVisible(), false, 'no option without exclusions');
  await noProblems(n);
  await n.close();
});

fxTest('no run open: message instead of the map; run without a result: map without species', async () => {
  const t = await open('?norun=1');
  await t.page.waitForTimeout(300);
  assert.ok(await t.page.locator('.hm-nomsg').isVisible());
  assert.match(await t.page.locator('.hm-nomsg').textContent(), /尚未打开数据文件/);
  assert.equal(await t.page.locator('[data-role=map]').isVisible(), false);
  await noProblems(t);
  // a run is opened later
  await t.page.evaluate(() => {
    window.LCMS.heatmapStore = null;
    window.LCMS.bus.emit('run:opened', { runInfo: window.HEATMAP_FIXTURE.run_info });
  });
  await t.page.waitForTimeout(300);
  assert.equal(await t.page.locator('.hm-nomsg').isVisible(), true, 'still no data to draw without a store');
  await t.close();

  const u = await open('?nobundle=1');
  await settle(u.page);
  assert.match(await u.page.locator('[data-role=legend]').textContent(), /没有物种结果/);
  const m = await mapInfo(u.page);
  assert.ok(m.max > 0, 'map drawn without a result');
  // the result arrives
  await u.page.evaluate(() => window.LCMS.bus.emit('process:done', { bundle: window.HEATMAP_FIXTURE.bundle }));
  await u.page.waitForTimeout(100);
  assert.equal(await u.page.locator('li[data-species]').count(), 11, 'legend filled after process:done');
  await u.page.evaluate(() => window.LCMS.bus.emit('results:cleared'));
  await u.page.waitForTimeout(100);
  assert.equal(await u.page.locator('li[data-species]').count(), 0, 'legend cleared');
  await noProblems(u);
  await u.close();
});

// ------------------------------------------------------------------ in-browser timing
test('in-browser timing on a 10^7-point profile run', { skip: !!process.env.HEATMAP_SKIP_TIMING }, async () => {
  const t = await open('?norun=1');
  const r = await t.page.evaluate(() => {
    const H = window.LCMSHeatmap;
    const nS = 1000, per = 10000, n = nS * per;
    const rt = new Float64Array(nS), pol = new Int8Array(nS).fill(1), off = new Uint32Array(nS + 1);
    const mz = new Float64Array(n), inten = new Float32Array(n);
    let seed = 7;
    const rnd = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
    const series = [[10000, 5, 15, 4.0], [25000, 15, 35, 6.0]];
    for (let s = 0; s < nS; s++) {
      rt[s] = s * 0.01;
      off[s] = s * per;
      const base = s * per;
      for (let i = 0; i < per; i++) {
        const x = 400 + 1600 * i / per;
        mz[base + i] = x;
        let v = 20 + 10 * rnd();
        for (const [M, z0, z1, apex] of series) {
          const e = Math.exp(-0.5 * ((rt[s] - apex) / 0.3) ** 2);
          if (e < 1e-3) continue;
          for (let z = z0; z <= z1; z++) {
            const c = (M + z * 1.00727646688) / z, d = (x - c) / 0.05;
            if (d > -6 && d < 6) v += 1e5 * e * Math.exp(-0.5 * d * d);
          }
        }
        inten[base + i] = v;
      }
    }
    off[nS] = n;
    const store = { rt, pol, off, mz, inten, kind: 'profile' };
    const t0 = performance.now();
    const a = H.binMz(store, { kind: 'mz', polarity: 1, t0: 0, t1: 10, y0: 400, y1: 2000, nx: 1000, ny: 600, yscale: 'linear' });
    const t1 = performance.now();
    const b = H.binNeutral(store, { kind: 'neutral', polarity: 1, t0: 0, t1: 10, y0: 2000, y1: 60000, nx: 800, ny: 500, yscale: 'linear', zmin: 1, zmax: 60, carrier: 1.00727646688 });
    const t2 = performance.now();
    return { mzMs: t1 - t0, neutralMs: t2 - t1, coarsened: b.coarsened, step: b.step, groups: b.groups, aMax: a.max, bMax: b.max };
  });
  console.log(`  in-browser, 10^7 points: m/z map 1000x600 ${r.mzMs.toFixed(0)} ms (target < 1000); ` +
    `neutral map 800x500 z 1-60 ${r.neutralMs.toFixed(0)} ms (target < 5000; coarsened ${r.coarsened}, ln step ${r.step.toExponential(2)}, ${r.groups} time groups)`);
  assert.ok(r.aMax > 0 && r.bMax > 0);
  assert.ok(r.mzMs < 1000, 'm/z map within its target');
  assert.ok(r.neutralMs < 5000, 'neutral map within its target');
  await t.close();
});
