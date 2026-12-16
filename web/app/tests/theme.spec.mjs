// Tests of the light and dark appearance (ui/theme.js, the colour tokens of app.css, the plots'
// theme handling) in headless Chromium on file://, with the development stand-in for the engine
// (?mock=1) and the plots' test page.
//
//   node --test web/app/tests/theme.spec.mjs
//
// The page tests need tests/fixtures/mock_data.js (see ui.spec.mjs), made when it is missing
// (fixtures/ensure_fixtures.mjs); with LCMS_FIXTURES=skip and the file missing they are skipped
// and say so. The plots test page and the source checks run without it. The page's docs.js is
// tests/fixtures/docs_fixture.js, made from the current web/app/docs/*.md on every run.
//
// Environment:
//   PLAYWRIGHT_MODULE  path or name of the playwright module (default: "playwright")
//   THEME_WORK_DIR     folder for the assembled page and the downloads (default: the system temp folder)
//   THEME_SHOTS        folder for screenshots of every main view in both themes at 1366 x 768 (none when unset)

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
const SHOTS = process.env.THEME_SHOTS || '';
const VIEW = { width: 1366, height: 768 };
const NO_FIXTURE = fixtureSkip('mock_data');
const HARNESS = pathToFileURL(path.join(HERE, 'plots_harness.html')).href;

const DARK_SURFACE = [23, 25, 28];      // --plot-surface / --bg of the dark theme (#17191c)
const LIGHT_SURFACE = [255, 255, 255];
// the palettes of the two themes (slot order); exported images carry the light one only
const LIGHT_CAT = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6', '#e34948'];
const DARK_CAT = ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#0ca30c', '#9085e9', '#e66767'];

function log(...a) { console.log('#', ...a); }
function pageTest(name, fn) { return test(name, NO_FIXTURE ? { skip: NO_FIXTURE } : {}, fn); }

/** The built folder's layout, assembled from the sources (as ui.spec.mjs does). */
function makeSite(workDir = process.env.THEME_WORK_DIR || os.tmpdir()) {
  fs.mkdirSync(workDir, { recursive: true });
  const dir = fs.mkdtempSync(path.join(workDir, 'lcms-theme-'));
  for (const f of ['index.html', 'app.css']) fs.copyFileSync(path.join(APP, 'src', f), path.join(dir, f));
  fs.symlinkSync(path.join(APP, 'src'), path.join(dir, 'src'), 'dir');
  fs.symlinkSync(path.join(APP, 'tests'), path.join(dir, 'tests'), 'dir');
  fs.symlinkSync(path.join(APP, 'vendor'), path.join(dir, 'vendor'), 'dir');
  fs.copyFileSync(ensureFixture('docs'), path.join(dir, 'docs.js'));   // the current pages, as the build makes docs.js
  const html = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
  for (const m of html.matchAll(/<(?:script|link)[^>]+(?:src|href)="([^"]+)"/g)) {
    const p = path.join(dir, m[1]);
    if (!fs.existsSync(p)) { fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, ''); }
  }
  return dir;
}

let browser, site, url, downloads;
before(async () => {
  browser = await chromium.launch();
  if (NO_FIXTURE) { log(NO_FIXTURE); return; }
  site = makeSite();
  url = pathToFileURL(path.join(site, 'index.html')).href;
  downloads = path.join(site, '_downloads');
  fs.mkdirSync(downloads, { recursive: true });
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
});
after(async () => {
  if (browser) await browser.close();
  if (site && !process.env.THEME_KEEP) fs.rmSync(site, { recursive: true, force: true });
});

async function newContext(opts = {}) {
  return browser.newContext({ viewport: VIEW, acceptDownloads: true, locale: 'zh-CN', colorScheme: 'light', ...opts });
}
/** A page of `ctx`; collects console errors and page errors, and the 'theme:changed' events. */
async function openPage(ctx, query = '?mock=1&fast=1') {
  const page = await ctx.newPage();
  const errors = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', (e) => errors.push('pageerror: ' + (e.stack || e.message)));
  await page.goto(url + query);
  await page.waitForFunction(() => window.LCMS && LCMS.ui && LCMS.ui.shell && LCMS.ui.shell.current && LCMS.bus);
  await page.evaluate(() => {
    window.__themeEvents = [];
    LCMS.bus.on('theme:changed', (p) => window.__themeEvents.push(p));
  });
  return { page, errors };
}
const themeOf = (page) => page.evaluate(() => document.documentElement.getAttribute('data-theme'));
async function waitReady(page) {
  await page.waitForFunction(() => LCMS.ui.process.state.engine === 'ready' && document.querySelectorAll('#method-select option').length > 0);
  await page.waitForFunction(() => !LCMS.ui.process.state.settingsLoading && document.querySelectorAll('#settings-root .set-row').length > 0);
}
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
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(SHOTS, name + '.png') });
}
function hexRgb(h) { h = h.replace('#', ''); return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)); }

// ------------------------------------------------------------------ contrast (WCAG 2.x relative luminance)
function parseCss(c) {
  c = String(c).trim();
  let m = /^#([0-9a-f]{6})$/i.exec(c);
  if (m) return [...hexRgb(m[1]), 1];
  m = /^#([0-9a-f]{3})$/i.exec(c);
  if (m) return [...hexRgb(m[1].replace(/(.)/g, '$1$1')), 1];
  m = /^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$/i.exec(c);
  if (m) return [+m[1], +m[2], +m[3], m[4] != null ? +m[4] : 1];
  throw new Error('colour not understood: ' + c);
}
function over(fg, bg) {   // alpha-composite fg over an opaque bg
  const a = fg[3];
  return [0, 1, 2].map((i) => fg[i] * a + bg[i] * (1 - a)).concat(1);
}
function lum(c) {
  const l = c.slice(0, 3).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
  return 0.2126 * l[0] + 0.7152 * l[1] + 0.0722 * l[2];
}
function contrast(a, b) { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); }

// [foreground, background, minimum]: 4.5 body text, 3 component borders (WCAG 1.4.3, 1.4.11)
const TEXT_PAIRS = [
  ['--fg', '--bg'], ['--fg', '--panel'], ['--fg', '--panel-2'], ['--fg', '--hover'], ['--fg', '--sel'],
  ['--fg', '--changed-bg'], ['--fg', '--mark-bg'],
  ['--muted', '--bg'], ['--muted', '--panel'], ['--muted', '--panel-2'], ['--muted', '--hover'], ['--muted', '--sel'],
  ['--faint', '--bg'], ['--faint', '--panel'], ['--faint', '--panel-2'], ['--faint', '--hover'], ['--faint', '--sel'],
  ['--info', '--bg'], ['--info', '--panel'], ['--accent', '--bg'],
  ['--on-accent', '--accent'], ['--on-accent', '--accent-dark'],
  ['--on-accent-muted', '--accent'], ['--on-accent-muted', '--accent-dark'],
  ['--ok', '--bg'], ['--warn', '--bg'], ['--bad', '--bg'], ['--unc', '--bg'],
  ['--ok', '--panel'], ['--warn', '--panel'], ['--bad', '--panel'], ['--info', '--panel'],
  ['--ok', '--ok-bg'], ['--warn', '--warn-bg'], ['--bad', '--bad-bg'], ['--info', '--info-bg'], ['--unc', '--unc-bg'],
  ['--ok-text', '--ok-bg'], ['--warn-text', '--warn-bg'], ['--bad-text', '--bad-bg'], ['--info-text', '--info-bg'],
  ['--on-status', '--ok'], ['--on-status', '--bad'], ['--on-status', '--unc'], ['--on-status', '--target'],
  ['--kbd-on-fg', '--kbd-on-bg', '--ok'], ['--kbd-on-fg', '--kbd-on-bg', '--bad'], ['--kbd-on-fg', '--kbd-on-bg', '--unc'],
  ['--derived', '--bg'], ['--unc', '--panel'],
  ['--toast-fg', '--toast-bg'], ['--toast-status-fg', '--toast-ok'], ['--toast-status-fg', '--toast-warn'], ['--toast-status-fg', '--toast-bad'],
  ['--plot-ink', '--plot-surface'], ['--plot-ink-2', '--plot-surface'], ['--plot-note', '--plot-surface'],
  ['--plot-mark', '--plot-surface'],
].map((p) => [...p, 4.5]);
const BORDER_PAIRS = [
  ['--control-border', '--bg'], ['--control-border', '--panel'], ['--control-border', '--panel-2'],
  ['--accent', '--panel'], ['--plot-trace', '--plot-surface'], ['--plot-window', '--plot-surface'],
].map((p) => [...p, 3]);

// every token the page defines (the names from app.css), with its current computed value
const TOKEN_NAMES = [...new Set((fs.readFileSync(path.join(APP, 'src', 'app.css'), 'utf8').match(/--[\w-]+(?=\s*:)/g) || []))];
async function tokenValues(page) {
  return page.evaluate((names) => {
    const cs = getComputedStyle(document.documentElement);
    const out = {};
    for (const n of names) out[n] = cs.getPropertyValue(n).trim();
    return out;
  }, TOKEN_NAMES);
}
// A pair is [foreground, background, minimum] or [foreground, background, the layer under a
// translucent background, minimum] (e.g. the shortcut key chip on a pressed verdict button).
function checkContrast(tokens, label) {
  const bad = [], rows = [];
  for (const p of TEXT_PAIRS.concat(BORDER_PAIRS)) {
    const [f, b] = p, under = p.length === 4 ? p[2] : null, min = p[p.length - 1];
    for (const t of [f, b, under].filter(Boolean)) assert.ok(tokens[t], `${label}: token ${t} defined`);
    let base = [...hexRgb(tokens['--bg'] || '#ffffff'), 1];
    if (under) base = over(parseCss(tokens[under]), base);
    const bg = over(parseCss(tokens[b]), base);
    const fg = over(parseCss(tokens[f]), bg);
    const r = contrast(fg, bg);
    const name = `${f} on ${b}${under ? ' over ' + under : ''}`;
    rows.push(`${name} ${r.toFixed(2)}`);
    if (r < min) bad.push(`${name}: ${r.toFixed(2)} < ${min}`);
  }
  return { bad, rows };
}

// ---------------------------------------------------------------------------------- source checks
test('no hex colour left in the UI scripts outside the light theme constants', () => {
  const dir = path.join(APP, 'src', 'ui');
  const found = [];
  for (const f of fs.readdirSync(dir).filter((x) => x.endsWith('.js'))) {
    if (f === 'heatmap.js') continue;   // the heatmap module keeps its own fallbacks of the same tokens
    let src = fs.readFileSync(path.join(dir, f), 'utf8');
    if (f === 'plots.js') {
      const a = src.indexOf('var THEME_LIGHT = Object.freeze({');
      const b = src.indexOf('});', a);
      assert.ok(a > 0 && b > a, 'THEME_LIGHT in plots.js');
      src = src.slice(0, a) + src.slice(b);
    }
    src.split('\n').forEach((line, i) => {
      const code = line.replace(/\/\/.*$/, '');
      if (/#[0-9a-fA-F]{3,8}\b/.test(code) || /rgba?\(\s*\d/.test(code)) found.push(`${f}:${i + 1}: ${line.trim()}`);
    });
  }
  assert.deepEqual(found, []);
});

test('app.css: colours only in the token blocks', () => {
  const css = fs.readFileSync(path.join(APP, 'src', 'app.css'), 'utf8');
  const withoutTokens = css.replace(/:root(\[data-theme="dark"\])?\s*\{[^}]*\}/g, '').replace(/\/\*[\s\S]*?\*\//g, '');
  const hex = withoutTokens.match(/#[0-9a-fA-F]{3,8}\b|rgba?\(\s*\d[^)]*\)/g) || [];
  assert.deepEqual(hex, []);
});

// ---------------------------------------------------------------------------------- the page
pageTest('the choice persists across reloads; the top bar control and theme:changed', async () => {
  const ctx = await newContext();
  const { page, errors } = await openPage(ctx);
  assert.equal(await page.evaluate(() => LCMS.ui.theme.get()), 'system');
  assert.equal(await themeOf(page), 'light');
  assert.equal(await page.$eval('#theme-select', (s) => s.value), 'system');
  assert.deepEqual(await page.$$eval('#theme-select option', (o) => o.map((x) => x.value)), ['system', 'light', 'dark']);
  assert.match(await page.$eval('#theme-select option[value=system]', (o) => o.textContent), /跟随系统（浅色）/);
  await page.selectOption('#theme-select', 'dark');
  assert.equal(await themeOf(page), 'dark');
  assert.equal(await page.evaluate(() => localStorage.getItem('lcms.theme')), 'dark');
  assert.deepEqual(await page.evaluate(() => window.__themeEvents), [{ theme: 'dark', resolved: 'dark' }]);
  assert.equal(await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme), 'dark');
  assert.equal(await page.evaluate(() => getComputedStyle(document.body).backgroundColor), 'rgb(23, 25, 28)');
  await page.reload();
  await page.waitForFunction(() => window.LCMS && LCMS.ui.shell && LCMS.ui.shell.current);
  assert.equal(await themeOf(page), 'dark');
  assert.equal(await page.$eval('#theme-select', (s) => s.value), 'dark');
  await page.evaluate(() => LCMS.ui.theme.set('light'));
  await page.reload();
  await page.waitForFunction(() => window.LCMS && LCMS.ui.shell && LCMS.ui.shell.current);
  assert.equal(await themeOf(page), 'light');
  assert.equal(await page.evaluate(() => LCMS.ui.theme.get()), 'light');
  assert.equal(await page.evaluate(() => { try { LCMS.ui.theme.set('blue'); return 'set'; } catch (e) { return 'refused'; } }), 'refused');
  assert.deepEqual(errors, []);
  await ctx.close();
});

pageTest('storage that throws: the page works and follows the system', async () => {
  const ctx = await newContext({ colorScheme: 'dark' });
  await ctx.addInitScript(() => {
    Object.defineProperty(window, 'localStorage', { configurable: true, get() { throw new DOMException('storage refused', 'SecurityError'); } });
  });
  const { page, errors } = await openPage(ctx);
  assert.equal(await page.evaluate(() => LCMS.ui.theme.get()), 'system');
  assert.equal(await themeOf(page), 'dark');
  assert.equal(await page.evaluate(() => LCMS.ui.theme.storageOk()), false);
  // a choice still applies for this visit, without an error
  await page.selectOption('#theme-select', 'light');
  assert.equal(await themeOf(page), 'light');
  assert.match(await page.$eval('.theme-pick', (e) => e.title), /浏览器存储不可用/);
  await page.reload();
  await page.waitForFunction(() => window.LCMS && LCMS.ui.shell && LCMS.ui.shell.current);
  assert.equal(await themeOf(page), 'dark', 'back to the system theme after a reload');
  assert.deepEqual(errors.filter((e) => !/storage/i.test(e)), []);
  await ctx.close();
});

pageTest('"system" follows the operating system, also when it changes while the page is open', async () => {
  const ctx = await newContext({ colorScheme: 'light' });
  const { page, errors } = await openPage(ctx);
  assert.equal(await themeOf(page), 'light');
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.waitForFunction(() => document.documentElement.getAttribute('data-theme') === 'dark');
  assert.deepEqual(await page.evaluate(() => window.__themeEvents), [{ theme: 'system', resolved: 'dark' }]);
  assert.match(await page.$eval('#theme-select option[value=system]', (o) => o.textContent), /跟随系统（深色）/);
  assert.equal(await page.evaluate(() => LCMS.ui.theme.token('--bg')), '#17191c');
  // an explicit choice is not overridden by the system; the 跟随系统（…） label still follows it
  const systemLabel = () => page.$eval('#theme-select option[value=system]', (o) => o.textContent);
  await page.selectOption('#theme-select', 'light');
  await page.emulateMedia({ colorScheme: 'light' });
  await page.waitForFunction(() => /（浅色）/.test(document.querySelector('#theme-select option[value=system]').textContent));
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.waitForTimeout(100);
  assert.equal(await themeOf(page), 'light');
  assert.match(await systemLabel(), /跟随系统（深色）/, 'label while 浅色 is chosen and the system turns dark');
  await page.selectOption('#theme-select', 'system');
  assert.equal(await themeOf(page), 'dark');
  await page.emulateMedia({ colorScheme: 'light' });
  await page.waitForFunction(() => document.documentElement.getAttribute('data-theme') === 'light');
  assert.deepEqual(errors, []);
  await ctx.close();
});

pageTest('no flash: the theme is set before the first paint', async () => {
  for (const [scheme, stored, expect] of [['dark', null, 'dark'], ['light', 'dark', 'dark'], ['dark', 'light', 'light']]) {
    const ctx = await newContext({ colorScheme: scheme });
    await ctx.addInitScript((st) => {
      try { if (st) localStorage.setItem('lcms.theme', st); else localStorage.removeItem('lcms.theme'); } catch (e) { /* the test notes it */ }
      window.__first = {};
      new MutationObserver((recs, obs) => {
        if (document.body && !window.__first.body) {
          window.__first.body = document.documentElement.getAttribute('data-theme');
          obs.disconnect();
        }
      }).observe(document, { childList: true, subtree: true });
      requestAnimationFrame(() => {
        window.__first.frame = document.documentElement.getAttribute('data-theme');
        window.__first.bg = document.body ? getComputedStyle(document.body).backgroundColor : null;
      });
    }, stored);
    const page = await ctx.newPage();
    await page.goto(url + '?mock=1&fast=1');
    await page.waitForFunction(() => window.__first && window.__first.frame);
    const first = await page.evaluate(() => window.__first);
    log('first paint', scheme, stored, JSON.stringify(first));
    assert.equal(first.body, expect, 'data-theme when <body> is parsed');
    assert.equal(first.frame, expect, 'data-theme at the first frame');
    if (first.bg) assert.equal(first.bg, expect === 'dark' ? 'rgb(23, 25, 28)' : 'rgb(255, 255, 255)');
    await ctx.close();
  }
});

pageTest('contrast of the token pairs in both themes (WCAG AA)', async () => {
  const ctx = await newContext();
  const { page } = await openPage(ctx);
  const report = {};
  for (const th of ['light', 'dark']) {
    await page.evaluate((t) => LCMS.ui.theme.set(t), th);
    const tokens = await tokenValues(page);
    const { bad, rows } = checkContrast(tokens, th);
    report[th] = rows;
    log(th, rows.join(' | '));
    assert.deepEqual(bad, [], th);
    // the categorical palette against the plot surface (graphical objects): reported, not asserted
    const surf = parseCss(tokens['--plot-surface']);
    log(th, 'palette on surface', [1, 2, 3, 4, 5, 6, 7, 8].map((i) => contrast(parseCss(tokens['--plot-cat-' + i]), surf).toFixed(2)).join(' '));
  }
  // the export theme is the page's light theme
  await page.evaluate(() => LCMS.ui.theme.set('light'));
  const light = await tokenValues(page);
  const exp = await page.evaluate(() => LCMS.ui.plots.THEME_LIGHT);
  const norm = (v) => parseCss(v).map((x) => +x.toFixed(3)).join(',');
  for (const k of Object.keys(exp)) assert.equal(norm(light[k]), norm(exp[k]), 'THEME_LIGHT ' + k + ' = app.css light value');
  await ctx.close();
});

/** Pixels of a plot's canvas: the corner outside the plot area, and the most common colour along
 * the top of the plot area outside its shaded windows and note ranges (where only the surface and
 * grid lines are drawn). */
async function canvasSurface(page, plotSel) {
  return page.evaluate((sel) => {
    const root = document.querySelector(sel);
    const plot = LCMS.ui.plots.all().find((p) => !p.destroyed && p.el === root);
    const u = plot.u, ctx = u.ctx, b = u.bbox;
    const corner = Array.from(ctx.getImageData(2, 2, 1, 1).data);
    const shaded = (plot.spec.windows || []).map((w) => [w.x0, w.x1])
      .concat((plot.spec.notes || []).concat(plot.localNotes || []).filter((n) => Array.isArray(n.x)).map((n) => n.x))
      .map(([a, c]) => [u.valToPos(Math.min(a, c), 'x', true) - 2, u.valToPos(Math.max(a, c), 'x', true) + 2]);
    const count = new Map();
    const y = Math.round(b.top + 3);
    const row = ctx.getImageData(Math.round(b.left), y, Math.round(b.width), 1).data;
    for (let i = 0; i < row.length; i += 4) {
      const x = b.left + i / 4;
      if (shaded.some(([a, c]) => x >= a && x <= c)) continue;
      const k = row[i] + ',' + row[i + 1] + ',' + row[i + 2] + ',' + row[i + 3];
      count.set(k, (count.get(k) || 0) + 1);
    }
    const top = [...count.entries()].sort((a, c) => c[1] - a[1])[0];
    return { corner, mode: top ? top[0].split(',').map(Number) : null, sampled: top ? [...count.values()].reduce((a, c) => a + c, 0) : 0 };
  }, plotSel);
}

pageTest('switching while zoomed in the review keeps zoom, selection and notes; plots redraw in the theme', async () => {
  const ctx = await newContext();
  const { page, errors } = await openPage(ctx);
  await processRun(page, 'demo_oligo.mzML');
  const sid = await page.evaluate(() => Object.values(LCMS.store.bundle.species).sort((a, b) => (b.area || 0) - (a.area || 0))[0].id);
  await page.evaluate((id) => { LCMS.bus.emit('species:select', { species_id: id }); LCMS.ui.shell.show('review'); }, sid);
  await page.waitForSelector('#review-plots [data-plot="spectrum"] .u-over');
  const plotsShown = await page.$$eval('#review-plots .lp-plot', (p) => p.map((x) => x.dataset.plot));
  log('review plots', plotsShown.join(', '));
  // zoom the spectrum by dragging, pick a charge state, add a note on the TIC
  const box = await page.locator('#review-plots [data-plot="spectrum"] .u-over').boundingBox();
  await page.mouse.move(box.x + box.width * 0.3, box.y + box.height * 0.5);
  await page.mouse.down();
  for (let k = 1; k <= 6; k++) await page.mouse.move(box.x + box.width * (0.3 + 0.3 * k / 6), box.y + box.height * 0.5);
  await page.mouse.up();
  const chip = page.locator('#review-plots .rv-chip').first();
  if (await chip.count()) await chip.click();
  const before = await page.evaluate(() => {
    const ps = Object.fromEntries(LCMS.ui.plots.all().filter((p) => !p.destroyed && p.el.closest('#review-plots')).map((p) => [p.spec.id, p]));
    return {
      ranges: Object.fromEntries(Object.entries(ps).map(([k, p]) => [k, p.getXRange()])),
      hidden: Object.fromEntries(Object.entries(ps).map(([k, p]) => [k, JSON.stringify(p._hidden)])),
      selected: String(LCMS.store.selected),
      pressed: Array.from(document.querySelectorAll('#review-plots .rv-chip[aria-pressed=true]')).map((b) => b.dataset.z),
      notes: LCMS.store.review.notes.length,
      tab: LCMS.ui.shell.current,
    };
  });
  await shot(page, 'review_zoomed_light');
  const lightPx = await canvasSurface(page, '#review-plots [data-plot="tic"]');
  assert.deepEqual(lightPx.corner.slice(0, 3), LIGHT_SURFACE);
  assert.deepEqual(lightPx.mode.slice(0, 3), LIGHT_SURFACE);
  await page.selectOption('#theme-select', 'dark');
  await page.waitForTimeout(150);
  const after = await page.evaluate(() => {
    const ps = Object.fromEntries(LCMS.ui.plots.all().filter((p) => !p.destroyed && p.el.closest('#review-plots')).map((p) => [p.spec.id, p]));
    return {
      ranges: Object.fromEntries(Object.entries(ps).map(([k, p]) => [k, p.getXRange()])),
      hidden: Object.fromEntries(Object.entries(ps).map(([k, p]) => [k, JSON.stringify(p._hidden)])),
      selected: String(LCMS.store.selected),
      pressed: Array.from(document.querySelectorAll('#review-plots .rv-chip[aria-pressed=true]')).map((b) => b.dataset.z),
      notes: LCMS.store.review.notes.length,
      tab: LCMS.ui.shell.current,
    };
  });
  assert.deepEqual(after, before, 'zoom, selection, notes and tab unchanged by the switch');
  for (const id of plotsShown) {
    const px = await canvasSurface(page, `#review-plots [data-plot="${id}"]`);
    assert.deepEqual(px.corner.slice(0, 3), DARK_SURFACE, id + ': canvas outside the plot area');
    if (px.sampled > 20) assert.deepEqual(px.mode.slice(0, 3), DARK_SURFACE, id + ': plot area');
    log(id, 'plot area pixels sampled', px.sampled);
  }
  const tokenSurface = await page.evaluate(() => LCMS.ui.theme.token('--plot-surface'));
  assert.deepEqual(hexRgb(tokenSurface), DARK_SURFACE);
  // the plot colours follow: the first charge-state colour on screen is the dark palette's
  const resolved = await page.evaluate(() => LCMS.ui.plots.color(LCMS.ui.plots.chargeColor(1)));
  assert.equal(resolved, DARK_CAT[0]);
  await shot(page, 'review_zoomed_dark');
  await page.selectOption('#theme-select', 'light');
  const back = await canvasSurface(page, '#review-plots [data-plot="tic"]');
  assert.deepEqual(back.corner.slice(0, 3), LIGHT_SURFACE);
  assert.deepEqual(errors, []);
  await ctx.close();
});

pageTest('an image saved in the dark theme is white with the light palette', async () => {
  const ctx = await newContext({ colorScheme: 'dark' });
  const { page, errors } = await openPage(ctx);
  await processRun(page, 'demo_oligo.mzML');
  const sid = await page.evaluate(() => Object.values(LCMS.store.bundle.species).sort((a, b) => (b.area || 0) - (a.area || 0))[0].id);
  await page.evaluate((id) => { LCMS.bus.emit('species:select', { species_id: id }); LCMS.ui.shell.show('review'); }, sid);
  await page.waitForSelector('#review-plots [data-plot="spectrum"] .u-over');
  assert.equal(await themeOf(page), 'dark');
  assert.match(await page.getAttribute('#review-plots [data-plot="spectrum"] [data-tool="save-image"]', 'title'), /白底浅色/);
  // through the button: the downloaded SVG
  const [dl] = await Promise.all([
    page.waitForEvent('download', { timeout: 15000 }),
    (async () => {
      await page.click('#review-plots [data-plot="spectrum"] [data-tool="save-image"]');
      await page.click('#review-plots [data-plot="spectrum"] [data-export="svg"]');
    })(),
  ]);
  const file = path.join(downloads, 'dark_' + dl.suggestedFilename());
  await dl.saveAs(file);
  const svg = fs.readFileSync(file, 'utf8');
  assert.match(svg, /<rect x="0" y="0" width="\d+" height="\d+" fill="#ffffff"\/>/, 'white background');
  const lower = svg.toLowerCase();
  for (const c of DARK_CAT.concat(['#17191c', '#e6e8eb', '#a9b2bb', '#d9dde1'])) assert.ok(!lower.includes(c), 'no dark colour ' + c);
  assert.ok(!/var\(--/.test(svg) && !/color-mix/.test(svg), 'colours resolved');
  const usedLight = LIGHT_CAT.filter((c) => lower.includes(c));
  log('light palette colours in the SVG:', usedLight.join(' '));
  assert.ok(usedLight.length >= 1, 'charge-state colours of the light palette');
  // the PNG: white corners, and the plot area mostly white
  const png = await page.evaluate(async () => {
    const plot = LCMS.ui.plots.all().find((p) => !p.destroyed && p.spec.id === 'spectrum' && p.el.closest('#review-plots'));
    const blob = await LCMS.ui.plotexport.plotToPNG(plot, 2);
    const bmp = await createImageBitmap(blob);
    const c = document.createElement('canvas');
    c.width = bmp.width; c.height = bmp.height;
    const ctx = c.getContext('2d');
    ctx.drawImage(bmp, 0, 0);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    let white = 0, dark = 0, n = 0;
    for (let i = 0; i < d.length; i += 4 * 11) {
      n++;
      if (d[i] === 255 && d[i + 1] === 255 && d[i + 2] === 255) white++;
      if (d[i] < 40 && d[i + 1] < 40 && d[i + 2] < 40 && Math.abs(d[i] - 23) < 3 && Math.abs(d[i + 2] - 28) < 3) dark++;
    }
    return { corner: Array.from(ctx.getImageData(1, 1, 1, 1).data), white: white / n, darkSurface: dark / n, w: c.width, h: c.height };
  });
  log('PNG', JSON.stringify(png));
  assert.deepEqual(png.corner, [255, 255, 255, 255]);
  assert.ok(png.white > 0.6, 'mostly white');
  assert.equal(png.darkSurface, 0, 'no dark surface pixels');
  assert.deepEqual(errors, []);
  await ctx.close();
});

pageTest('自由浏览: pinned spectra, their marks and chips take the dark palette; the comparison image is light', async () => {
  const ctx = await newContext({ colorScheme: 'dark' });
  const { page, errors } = await openPage(ctx);
  await processRun(page, 'demo_oligo.mzML');
  await page.evaluate(() => LCMS.ui.shell.show('viewer'));
  await page.waitForSelector('#viewer-root [data-plot="spectrum"] [data-tool="pin"]');
  assert.equal(await themeOf(page), 'dark');
  // a scan (slot 1) and an averaged range (slot 2)
  const rts = await page.evaluate(async () => {
    const c = (await LCMS.view.chromatograms()).filter((x) => x.t && x.t.length)[0];
    return [c.t[Math.floor(c.t.length * 0.3)], c.t[Math.floor(c.t.length * 0.6)]];
  });
  await page.evaluate(() => LCMS.ui.viewer.pin());
  await page.evaluate((t) => LCMS.ui.viewer.showRange(t[0], t[1]), rts);
  await page.evaluate(() => LCMS.ui.viewer.pin());
  await page.waitForFunction(() => {
    const ps = LCMS.ui.viewer.pins();
    return ps.length === 2 && ps.every((p) => p.found === true && p.shown);
  });
  await page.waitForTimeout(150);
  // the colours as drawn: each pin's trace, its chip's swatch and its mark on the chromatogram
  const look = () => page.evaluate(() => {
    const t = document.createElement('canvas').getContext('2d');
    const rgb = (css) => { t.clearRect(0, 0, 1, 1); t.fillStyle = '#000'; t.fillStyle = css; t.fillRect(0, 0, 1, 1); return Array.from(t.getImageData(0, 0, 1, 1).data.slice(0, 3)); };
    const plots = LCMS.ui.viewer.pinPlots();
    return LCMS.ui.viewer.pins().map((p) => {
      const u = plots[p.id].u;
      const sw = document.querySelector('#viewer-root [data-ctl="pins"] [data-pin="' + p.id + '"] .vw-sw');
      const stick = (LCMS.ui.viewer.plots().chrom.spec.sticks || []).find((s) => s.label === String(p.slot));
      return { slot: p.slot, trace: rgb(u.series[1].stroke(u, 1)), chip: rgb(getComputedStyle(sw).backgroundColor),
               mark: stick ? rgb(LCMS.ui.plots.color(stick.color)) : null };
    });
  });
  const dark = await look();
  log('pins in the dark theme', JSON.stringify(dark));
  for (const p of dark) {
    const want = hexRgb(DARK_CAT[p.slot - 1]);
    assert.deepEqual(p.trace, want, 'slot ' + p.slot + ': trace');
    assert.deepEqual(p.chip, want, 'slot ' + p.slot + ': chip');
    assert.deepEqual(p.mark, want, 'slot ' + p.slot + ': mark on the chromatogram');
  }
  await shot(page, 'dark_viewer_pins');
  // the comparison saved from the menu: white, light palette, no dark colour
  const [dl] = await Promise.all([
    page.waitForEvent('download', { timeout: 15000 }),
    (async () => {
      await page.click('#viewer-root [data-ctl="pins-export"]');
      await page.click('#viewer-root [data-ctl="pins"] [data-export="svg"]');
    })(),
  ]);
  const file = path.join(downloads, 'pins_' + dl.suggestedFilename());
  await dl.saveAs(file);
  const lower = fs.readFileSync(file, 'utf8').toLowerCase();
  assert.match(lower, /fill="#ffffff"/, 'white background');
  for (const c of DARK_CAT.concat(['#17191c', '#e6e8eb', '#a9b2bb', '#d9dde1'])) assert.ok(!lower.includes(c), 'no dark colour ' + c);
  assert.ok(!/var\(--/.test(lower) && !/color-mix/.test(lower), 'colours resolved');
  for (const s of [1, 2]) assert.ok(lower.includes(LIGHT_CAT[s - 1]), 'slot ' + s + ' in the light palette');
  // the PNG of the same stack: white corner, mostly white, no dark surface
  const png = await page.evaluate(async () => {
    const V = LCMS.ui.viewer, plots = V.pinPlots();
    const entries = [{ plot: V.plots().spectrum, key: '', label: '当前谱', polarity: '' }]
      .concat(V.pins().map((p) => ({ plot: plots[p.id], key: p.slot, label: '谱 ' + p.slot, polarity: '' })));
    const blob = await LCMS.ui.plotexport.svgToPNG(LCMS.ui.plotexport.stackToSVG(entries, { title: '对比谱图', sharedX: true }), 2);
    const bmp = await createImageBitmap(blob);
    const c = document.createElement('canvas');
    c.width = bmp.width; c.height = bmp.height;
    const ctx = c.getContext('2d');
    ctx.drawImage(bmp, 0, 0);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    let white = 0, dark = 0, n = 0;
    for (let i = 0; i < d.length; i += 4 * 11) {
      n++;
      if (d[i] === 255 && d[i + 1] === 255 && d[i + 2] === 255) white++;
      if (Math.abs(d[i] - 23) < 3 && Math.abs(d[i + 1] - 25) < 3 && Math.abs(d[i + 2] - 28) < 3) dark++;
    }
    return { corner: Array.from(ctx.getImageData(1, 1, 1, 1).data), white: white / n, darkSurface: dark / n };
  });
  log('stack PNG', JSON.stringify(png));
  assert.deepEqual(png.corner, [255, 255, 255, 255]);
  assert.ok(png.white > 0.6, 'mostly white');
  assert.equal(png.darkSurface, 0, 'no dark surface pixels');
  // back to light: the same slots take the light palette
  await page.selectOption('#theme-select', 'light');
  await page.waitForTimeout(150);
  for (const p of await look()) {
    const want = hexRgb(LIGHT_CAT[p.slot - 1]);
    assert.deepEqual([p.trace, p.chip, p.mark], [want, want, want], 'slot ' + p.slot + ' in the light theme');
  }
  assert.deepEqual(errors, []);
  await ctx.close();
});

pageTest('every main view in both themes (screenshots)', async () => {
  const ctx = await newContext();
  const { page, errors } = await openPage(ctx);
  await waitReady(page);
  for (const th of ['light', 'dark']) {
    await page.evaluate((t) => LCMS.ui.theme.set(t), th);
    // process page, settings, sample information
    await page.evaluate(() => LCMS.ui.shell.show('process'));
    await shot(page, `${th}_01_process`);
  }
  await processRun(page, 'demo_oligo.mzML');
  // sample information with a result
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.selectOption('#sample-kind', 'oligo_sequence');
  await page.fill('#sample-sequence', 'A*C*G*T*ACGTACGTACGT');
  await page.waitForFunction(() => document.getElementById('sample-average'));
  const sid = await page.evaluate(() => Object.values(LCMS.store.bundle.species).sort((a, b) => (b.area || 0) - (a.area || 0))[0].id);
  for (const th of ['light', 'dark']) {
    await page.evaluate((t) => LCMS.ui.theme.set(t), th);
    await page.evaluate(() => LCMS.ui.shell.show('process'));
    await page.evaluate(() => { document.getElementById('pane-process').scrollTop = 0; });
    await shot(page, `${th}_02_process_run`);
    await page.evaluate(() => {
      const g = document.querySelector('#settings-root details.set-group');
      if (g) g.open = true;
      const q = document.querySelector('#settings-root .set-row .qbtn');
      if (q && q.getAttribute('aria-expanded') !== 'true') q.click();
      document.getElementById('settings-root').scrollIntoView();
    });
    await shot(page, `${th}_03_settings`);
    // the explanation opened above stays in the side panel until closed
    await page.evaluate(() => LCMS.help && LCMS.help.close());
    await page.evaluate(() => document.getElementById('sample-root').scrollIntoView());
    await shot(page, `${th}_04_sample`);
    // results with a filter set
    await page.evaluate(() => LCMS.ui.shell.show('results'));
    await page.selectOption('#flt-level', 'warn');
    await page.waitForTimeout(300);
    await shot(page, `${th}_05_results_filtered`);
    await page.click('#flt-reset');
    // review with its four plots and a verdict
    await page.evaluate((id) => { LCMS.bus.emit('species:select', { species_id: id }); LCMS.ui.shell.show('review'); }, sid);
    await page.waitForSelector('#review-plots [data-plot="spectrum"] .u-over');
    await shot(page, `${th}_06_review`);
    // free viewer
    await page.evaluate(() => LCMS.ui.shell.show('viewer'));
    await page.waitForTimeout(500);
    await shot(page, `${th}_07_viewer`);
    await page.evaluate(() => LCMS.ui.shell.show('export'));
    await shot(page, `${th}_08_export`);
    await page.evaluate(() => LCMS.ui.shell.show('docs'));
    await page.waitForSelector('#docs-article');
    await shot(page, `${th}_09_docs`);
    // a toast and the error dialog
    await page.evaluate(() => { LCMS.ui.toast('已保存图片：示例.svg', 'ok', 8000); LCMS.ui.showError('无法读取文件', { code: 'E_READ', message_zh: '文件不是 mzML。', detail: 'not mzML' }); });
    await shot(page, `${th}_10_dialog`);
    await page.keyboard.press('Escape');
  }
  const plotsShown = await page.$$eval('#review-plots .lp-plot', (p) => p.map((x) => x.dataset.plot));
  log('review plots', plotsShown.join(', '));
  assert.deepEqual(errors, []);
  await ctx.close();
});

pageTest('printing is light: the dark values are for the screen, the plots redraw on white while printing', async () => {
  const ctx = await newContext({ colorScheme: 'dark' });
  const { page, errors } = await openPage(ctx);
  await processRun(page, 'demo_oligo.mzML');
  assert.equal(await themeOf(page), 'dark');
  const colours = () => page.evaluate(() => ({
    body: getComputedStyle(document.body).color,
    bg: getComputedStyle(document.body).backgroundColor,
    docs: (() => { const p = document.querySelector('#docs-article p'); return p ? getComputedStyle(p).color : null; })(),
    scheme: getComputedStyle(document.documentElement).colorScheme,
  }));
  await page.evaluate(() => LCMS.ui.shell.show('docs'));
  await page.waitForSelector('#docs-article p');
  // print media without print events (as page.pdf() or a print preview of some browsers): light values
  await page.emulateMedia({ media: 'print' });
  const printed = await colours();
  log('print media, dark choice', JSON.stringify(printed));
  assert.deepEqual(printed, { body: 'rgb(29, 35, 41)', bg: 'rgb(255, 255, 255)', docs: 'rgb(29, 35, 41)', scheme: 'light' });
  await page.emulateMedia({ media: 'screen' });
  assert.equal((await colours()).body, 'rgb(230, 232, 235)', 'dark again on screen');
  // Ctrl+P: 'beforeprint' switches the page (and so the plots) to light; 'afterprint' switches back
  const sid = await page.evaluate(() => Object.values(LCMS.store.bundle.species).sort((a, b) => (b.area || 0) - (a.area || 0))[0].id);
  await page.evaluate((id) => { LCMS.bus.emit('species:select', { species_id: id }); LCMS.ui.shell.show('review'); }, sid);
  await page.waitForSelector('#review-plots [data-plot="spectrum"] .u-over');
  const ticSel = '#review-plots [data-plot="tic"]';
  assert.deepEqual((await canvasSurface(page, ticSel)).corner.slice(0, 3), DARK_SURFACE);
  await page.evaluate(() => { window.__themeEvents.length = 0; window.dispatchEvent(new Event('beforeprint')); });
  assert.equal(await themeOf(page), 'light');
  assert.deepEqual(await page.evaluate(() => [LCMS.ui.theme.get(), LCMS.ui.theme.resolved(), document.getElementById('theme-select').value]),
    ['system', 'light', 'system'], 'the choice (跟随系统, dark here) stays while printing');
  assert.deepEqual((await canvasSurface(page, ticSel)).corner.slice(0, 3), LIGHT_SURFACE, 'plot redrawn on white for the printout');
  await page.evaluate(() => window.dispatchEvent(new Event('afterprint')));
  assert.equal(await themeOf(page), 'dark');
  assert.deepEqual((await canvasSurface(page, ticSel)).corner.slice(0, 3), DARK_SURFACE);
  assert.deepEqual(await page.evaluate(() => window.__themeEvents),
    [{ theme: 'system', resolved: 'light', print: true }, { theme: 'system', resolved: 'dark' }]);
  // printing in the light theme changes nothing
  await page.selectOption('#theme-select', 'light');
  await page.evaluate(() => { window.__themeEvents.length = 0; window.dispatchEvent(new Event('beforeprint')); window.dispatchEvent(new Event('afterprint')); });
  assert.deepEqual(await page.evaluate(() => window.__themeEvents), []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

/** Every rendered text of the page (also where a pane or the wide species table is scrolled away)
 * against the background it is drawn on (the element's and its ancestors' backgrounds composited;
 * opacity applied): the texts below WCAG AA. */
const DOM_AUDIT = () => {
  function parse(c) {
    const m = /rgba?\(([^)]+)\)/.exec(c || '');
    if (!m) return null;
    const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number);
    return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
  }
  function over(fg, bg) { const a = fg[3]; return [0, 1, 2].map((i) => fg[i] * a + bg[i] * (1 - a)).concat(1); }
  function lum(c) { const l = c.slice(0, 3).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * l[0] + 0.7152 * l[1] + 0.0722 * l[2]; }
  function cr(a, b) { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); }
  function bgOf(el) {
    const stack = [];
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const c = parse(getComputedStyle(e).backgroundColor);
      if (c && c[3] > 0) { stack.push(c); if (c[3] >= 1) break; }
    }
    let bg = stack.length && stack[stack.length - 1][3] >= 1 ? stack.pop()
      : parse(getComputedStyle(document.documentElement).backgroundColor) || [255, 255, 255, 1];
    while (stack.length) bg = over(stack.pop(), bg);
    return bg;
  }
  function opacity(el) { let o = 1; for (let e = el; e && e.nodeType === 1; e = e.parentElement) o *= +getComputedStyle(e).opacity; return o; }
  const low = [];
  let checked = 0;
  for (const el of document.querySelectorAll('body *')) {
    if (el.closest('canvas, svg, script, style, [hidden], .toast')) continue;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    const ctl = /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName) && !/^(checkbox|radio|range|file|color)$/.test(el.type || '');
    const ownText = Array.from(el.childNodes).some((n) => n.nodeType === 3 && n.textContent.trim());
    if (!ownText && !ctl) continue;
    if (el.disabled || el.closest('button:disabled, [aria-disabled=true]')) continue;   // WCAG exempts inactive controls
    const fg0 = parse(cs.color);
    const o = opacity(el);
    if (!fg0 || fg0[3] === 0 || o < 0.1) continue;   // text not shown (a busy button's label, a hidden switch input)
    const bg = bgOf(el);
    let fg = over(fg0, bg);
    if (o < 1) fg = over([...fg.slice(0, 3), o], bg);
    checked++;
    const ratio = cr(fg, bg);
    const size = parseFloat(cs.fontSize), bold = +cs.fontWeight >= 600;
    const min = size >= 24 || (bold && size >= 18.66) ? 3 : 4.5;
    if (ratio < min) {
      const text = (ctl ? (el.value || '') : Array.from(el.childNodes).filter((n) => n.nodeType === 3).map((n) => n.textContent).join('')).trim().slice(0, 30);
      low.push(`${ratio.toFixed(2)} < ${min}: ${el.tagName.toLowerCase()}.${String(el.className).slice(0, 40)} ${cs.color} on rgb(${bg.slice(0, 3).map(Math.round).join(',')}) "${text}"`);
    }
  }
  return { checked, low: [...new Set(low)] };
};

// rows as a paper's supporting table prints them (the footnote says what * marks)
const SI_TABLE = `Name Sequence (5'→3') Avg. MW (Da)
FLP GalNAc dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC 6793.98
NC dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC 5162.25
8-mer oC fA oA *oG *oU *fC *fG *dT 2,601.80
* PO linkage; all other linkages are phosphorothioate (PS).`;

pageTest('contrast of every text shown on the main views in both themes (WCAG AA)', async () => {
  const ctx = await newContext();
  await ctx.addInitScript(() => {
    // every column of the species table, so that the hidden-by-default ones are checked too
    try { localStorage.setItem('lcmsdeconv.web.columns-hidden', '[]'); } catch (e) { /* default columns */ }
  });
  const { page, errors } = await openPage(ctx);
  await processRun(page, 'demo_oligo.mzML');
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.selectOption('#sample-kind', 'oligo_sequence');
  await page.fill('#sample-sequence', 'A*C*G*T*ACGTACGTACGT');
  await page.waitForFunction(() => document.getElementById('sample-average'));
  const sids = await page.evaluate(() => Object.values(LCMS.store.bundle.species).sort((a, b) => (b.area || 0) - (a.area || 0)).map((s) => s.id));
  // verdicts of each kind, a charge-state verdict and a comment, so that their marks are checked too
  await page.evaluate((ids) => {
    const S = LCMS.store, sp = S.species(ids[0]);
    S.setDecision(ids[0], 'confirmed');
    if (ids[1] != null) S.setDecision(ids[1], 'rejected');
    if (ids[2] != null) S.setDecision(ids[2], 'uncertain');
    const z = sp && sp.view && sp.view.states && sp.view.states[0] && sp.view.states[0].z;
    if (z) S.setStateVerdict(ids[0], z, 'rejected');
    S.setComment(ids[0], '示例备注');
  }, sids);
  const views = {
    process: async () => { await page.evaluate(() => { LCMS.ui.shell.show('process'); document.getElementById('pane-process').scrollTop = 0; }); },
    settings: async () => {
      await page.evaluate(() => {
        LCMS.ui.shell.show('process');
        document.querySelectorAll('#settings-root details.set-group').forEach((g) => { g.open = true; });
        document.getElementById('settings-root').scrollIntoView();
      });
    },
    sample: async () => { await page.evaluate(() => { LCMS.ui.shell.show('process'); document.getElementById('sample-root').scrollIntoView(); }); },
    // residue chips, PS/PO marks, end-group rows (one unused), a paper mass outside tolerance
    sample_oligo: async () => {
      await page.evaluate(() => {
        LCMS.ui.shell.show('process');
        LCMS.store.setSample({
          kind: 'oligo_sequence', sequence: 'oC fA oA *oG *oU *fC *fG *dT', backbone: 'dna', five_prime: 'Mod5', three_prime: 'Mod3',
          linkage_convention: 'star_po', reference_mass: 2500, reference_mass_kind: 'average',
          end_groups: { Mod5: { smiles: '*P(=O)(O)OCCCCCCN' }, Mod3: { r_formula: 'C3H7O' }, X1: { smiles: '*OC' } },
        });
      });
      await page.waitForSelector('#sample-refcmp');
      await page.waitForSelector('#sample-seqchips .sq-chip');
      await page.evaluate(() => { const d = document.querySelector('details.sq-legend-box'); if (d) d.open = true; document.getElementById('sample-root').scrollIntoView(); });
    },
    // a code the engine does not know: marked in the line, a button to define it, the error
    sample_unknown: async () => {
      await page.evaluate(() => LCMS.store.setSample({ kind: 'oligo_sequence', sequence: 'GalNAc dG dX dA', backbone: 'dna', five_prime: 'OH', three_prime: 'OH' }));
      await page.waitForSelector('#sample-seqpreview .sq-unknown');
    },
    // rows pasted from a table: computed beside the table's mass; a row with an undefined end used
    sample_paste: async () => {
      await page.evaluate(() => LCMS.store.setSample(null));
      await page.evaluate(() => { const d = document.getElementById('sample-paste'); if (d && !d.open) d.querySelector('summary').click(); });
      await page.fill('#sample-paste-text', SI_TABLE);
      await page.click('#sample-paste-parse');
      await page.waitForSelector('#sample-paste-rows .paste-use');
      await page.click('#sample-paste-rows .paste-use[data-i="0"]');
      await page.waitForSelector('#sample-paste-rows tr.used');
      await page.waitForSelector('.eg-implied');
      await page.evaluate(() => document.getElementById('sample-paste').scrollIntoView());
    },
    results_selected_hovered: async () => {
      await page.evaluate((id) => { LCMS.ui.shell.show('results'); LCMS.bus.emit('species:select', { species_id: id }); }, sids[0]);
      const rows = page.locator('#species-table tbody tr[data-sid]:not(.sel)');
      if (await rows.count()) await rows.first().hover();
    },
    review: async () => {
      await page.evaluate((id) => { LCMS.bus.emit('species:select', { species_id: id }); LCMS.ui.shell.show('review'); }, sids[0]);
      await page.waitForSelector('#review-plots [data-plot="spectrum"] .u-over');
      await page.mouse.move(2, 2);
    },
    review_panel_end: async () => { await page.evaluate(() => { const p = document.getElementById('review-panel'); if (p) p.scrollTop = p.scrollHeight; }); },
    review_rejected: async () => {
      if (sids[1] == null) return;
      await page.evaluate((id) => { LCMS.bus.emit('species:select', { species_id: id }); LCMS.ui.shell.show('review'); }, sids[1]);
      await page.waitForSelector('#review-plots [data-plot="spectrum"] .u-over');
    },
    viewer: async () => { await page.evaluate(() => LCMS.ui.shell.show('viewer')); await page.waitForTimeout(300); },
    export: async () => { await page.evaluate(() => LCMS.ui.shell.show('export')); },
    docs: async () => { await page.evaluate(() => LCMS.ui.shell.show('docs')); await page.waitForSelector('#docs-article'); },
  };
  const failures = [];
  for (const th of ['light', 'dark']) {
    await page.evaluate((t) => LCMS.ui.theme.set(t), th);
    for (const [name, go] of Object.entries(views)) {
      await go();
      await page.waitForTimeout(150);
      const { checked, low } = await page.evaluate(DOM_AUDIT);
      log(th, name, 'texts checked', checked, 'below AA', low.length);
      assert.ok(checked > 10, `${th} ${name}: texts found`);
      for (const l of low) failures.push(`${th} ${name}: ${l}`);
    }
  }
  // the include cell of the table (faint when it is the default) on a selected and a hovered row
  const incl = await page.evaluate(() => document.querySelectorAll('#species-table td.faint').length);
  log('faint include cells in the species table', incl);
  assert.deepEqual(failures, []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ---------------------------------------------------------------------------------- the plots' test page
test('plots test page: the dots on sparse spectrum points are drawn on the canvas in the trace colour of the theme shown', async () => {
  const ctx = await browser.newContext({ viewport: VIEW });
  const page = await ctx.newPage();
  const problems = [];
  page.on('console', (m) => { if (m.type() === 'error') problems.push(m.text()); });
  page.on('pageerror', (e) => problems.push(e.message));
  await page.goto(HARNESS + '?mode=unit');
  await page.waitForFunction(() => window.HARNESS && window.HARNESS.ready, null, { timeout: 15000 });
  await page.addStyleTag({ content: fs.readFileSync(path.join(APP, 'src', 'app.css'), 'utf8') });
  // what the canvas shows around a dot and halfway to the next one, a few pixels each way
  const look = () => page.evaluate(() => {
    const p = window.__dots, u = p.u, c = u.ctx, xs = u.data[0], ys = u.data[1];
    const idx = p.markerIndices(1) || [];
    const rgb = (css) => {   // a CSS colour as the canvas paints it
      const t = document.createElement('canvas').getContext('2d');
      t.fillStyle = css; t.fillRect(0, 0, 1, 1);
      return Array.from(t.getImageData(0, 0, 1, 1).data.slice(0, 3));
    };
    const stroke = rgb(u.series[1].stroke(u, 1)), fill = rgb(u.series[1].points.fill(u, 1));
    const k = idx[Math.floor(idx.length / 2)];
    const cx = u.valToPos(xs[k], 'x', true), cy = Math.round(u.valToPos(ys[k], 'y', true));
    const mid = (cx + u.valToPos(xs[k + 1], 'x', true)) / 2;
    // the background: the colour most pixels have halfway between two dots
    const counts = {}, around = c.getImageData(Math.round(mid) - 3, cy - 3, 7, 7).data;
    for (let q = 0; q < 49; q++) { const key = around[4 * q] + ',' + around[4 * q + 1] + ',' + around[4 * q + 2]; counts[key] = (counts[key] || 0) + 1; }
    const bg = Object.keys(counts).sort((a, b) => counts[b] - counts[a])[0].split(',').map(Number);
    const dist = (a, b) => Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]);
    // the pixels of a 7 x 7 window off the line's own row and off its middle column (a grid line
    // may run there): their distance from the background, and the one that differs most
    const win = (x0) => {
      const d = c.getImageData(Math.round(x0) - 3, cy - 3, 7, 7).data;
      let sum = 0, best = null, bestD = -1;
      for (let q = 0; q < 49; q++) {
        if (Math.floor(q / 7) === 3 || q % 7 === 3) continue;   // the line's row, the middle column
        const px = [d[4 * q], d[4 * q + 1], d[4 * q + 2]], dd = dist(px, bg);
        sum += dd;
        if (dd > bestD) { bestD = dd; best = px; }
      }
      return { sum, best };
    };
    return { dots: idx.length, stroke, fill, bg, atDot: win(cx), between: win(mid), dist: dist };
  });
  await page.evaluate(() => {
    const d = document.createElement('div');
    document.getElementById('unit-root').appendChild(d);
    // a flat line: off its own row only the dots paint
    const mz = Array.from({ length: 40 }, (_, i) => 1000 + i * 0.05), y = mz.map(() => 50);
    window.__dots = LCMS.ui.plots.create(d, { id: 'spectrum', title: '谱', x: { label: 'm/z' }, y: { label: '强度', min0: true },
                                              series: [LCMS.ui.plots.spectrumSeries('质谱', mz, y, 'profile')] });
  });
  const shown = {};
  for (const theme of ['light', 'dark']) {
    await page.evaluate((th) => document.documentElement.setAttribute('data-theme', th), theme);
    await page.waitForTimeout(150);
    shown[theme] = await look();
  }
  const dist = (a, b) => Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]);
  for (const theme of ['light', 'dark']) {
    const r = shown[theme];
    log(`dots ${theme}: trace`, r.stroke, 'background', r.bg, 'darkest at a dot', r.atDot.best, 'sum', r.atDot.sum, 'between', r.between.sum);
    assert.equal(r.dots, 40, `${theme}: a dot on each of the 40 points`);
    assert.deepEqual(r.fill, r.stroke, `${theme}: the dots take the trace colour`);
    assert.ok(r.atDot.sum > 3 * Math.max(1, r.between.sum), `${theme}: the canvas shows a dot at the point and none halfway to the next (${r.atDot.sum} vs ${r.between.sum})`);
    assert.ok(dist(r.atDot.best, r.stroke) < dist(r.atDot.best, r.bg), `${theme}: the dot is painted in the trace colour (${r.atDot.best} vs ${r.stroke}, background ${r.bg})`);
  }
  if (dist(shown.light.stroke, shown.dark.stroke) > 30) {
    assert.ok(dist(shown.light.atDot.best, shown.dark.atDot.best) > 30, 'the dots on the canvas change with the theme');
  }
  assert.deepEqual(problems, []);
  await ctx.close();
});

test('plots test page: plots follow data-theme with the page stylesheet, and fall back to light without it', async () => {
  const ctx = await browser.newContext({ viewport: VIEW });
  const page = await ctx.newPage();
  const problems = [];
  page.on('console', (m) => { if (m.type() === 'error') problems.push(m.text()); });
  page.on('pageerror', (e) => problems.push(e.message));
  await page.goto(HARNESS + '?mode=review');
  await page.waitForFunction(() => window.HARNESS && window.HARNESS.ready, null, { timeout: 15000 });
  await page.click('[data-species="1"]');
  await page.waitForSelector('#review-plots .lp-plot[data-plot="tic"] .u-over');
  const sel = '#review-plots .lp-plot[data-plot="tic"]';
  // without app.css: light fallbacks
  let px = await canvasSurface(page, sel);
  assert.deepEqual(px.corner.slice(0, 3), LIGHT_SURFACE);
  // the page's stylesheet, then the dark theme
  await page.addStyleTag({ content: fs.readFileSync(path.join(APP, 'src', 'app.css'), 'utf8') });
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
  await page.waitForTimeout(100);
  let sampled = 0;
  for (const id of ['uv', 'tic', 'eic', 'spectrum']) {
    if (!(await page.$(`#review-plots .lp-plot[data-plot="${id}"] .u-over`))) continue;
    px = await canvasSurface(page, `#review-plots .lp-plot[data-plot="${id}"]`);
    assert.deepEqual(px.corner.slice(0, 3), DARK_SURFACE, id);
    if (px.sampled > 20) { assert.deepEqual(px.mode.slice(0, 3), DARK_SURFACE, id); sampled++; }
  }
  assert.ok(sampled >= 1, 'plot area sampled in at least one plot');
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, 'harness_dark.png') });
  // the export from the dark page stays light
  const svg = await page.evaluate(() => LCMS.ui.plotexport.plotToSVG(LCMS.ui.plots.all().find((p) => !p.destroyed)));
  assert.match(svg, /fill="#ffffff"\/>/);
  assert.ok(!svg.toLowerCase().includes('#17191c'));
  await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'light'));
  await page.waitForTimeout(100);
  px = await canvasSurface(page, sel);
  assert.deepEqual(px.corner.slice(0, 3), LIGHT_SURFACE);
  // Windows high contrast: the system's colours
  await page.emulateMedia({ forcedColors: 'active' });
  await page.waitForTimeout(150);
  const forced = await page.evaluate(() => LCMS.ui.plots.theme()['--plot-ink']);
  log('forced colours: --plot-ink ->', forced);
  assert.match(forced, /^rgb/);
  assert.deepEqual(problems, []);
  await ctx.close();
});
