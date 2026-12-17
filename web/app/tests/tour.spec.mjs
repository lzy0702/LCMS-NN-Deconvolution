// Tests of the operation guide overlay (ui/tour.js: LCMS.tour, the engine; ui/tourtext.js:
// LCMS.tourText, the entries) in headless Chromium on file://, with the development stand-in for
// the engine (?mock=1: src/mock_api.js and tests/fixtures/mock_data.js).
//
//   node --test web/app/tests/tour.spec.mjs
//
// The page is assembled as in ui.spec.mjs (makeSite is copied here: importing ui.spec would run
// its tests). tests/fixtures/mock_data.js is made when missing (fixtures/ensure_fixtures.mjs); with
// LCMS_FIXTURES=skip and the file missing every test here is skipped and says so.
//
// States: S0 fresh; S1 a run opened (not processed); S2 processed, the largest species selected;
// S3 the free viewer after a click on the chromatogram and one on a spectrum peak.
//
// Environment: PLAYWRIGHT_MODULE, UI_WORK_DIR, UI_KEEP as in ui.spec.mjs; UI_SHOTS: folder for
// screenshots of the overlay (each geometry case, both themes).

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
const WIDE = { width: 1600, height: 900 };
const NARROW = { width: 800, height: 700 };
const NO_FIXTURE = fixtureSkip('mock_data');
const TABS = ['process', 'results', 'review', 'viewer', 'heatmap', 'export', 'compare', 'docs'];

function log(...a) { console.log('#', ...a); }

function uiTest(name, opts, fn) {
  if (typeof opts === 'function') { fn = opts; opts = {}; }
  return test(name, NO_FIXTURE ? { ...opts, skip: NO_FIXTURE } : opts, fn);
}

/** The built folder's layout, assembled from the sources (as ui.spec.mjs). Returns the folder. */
function makeSite(workDir = process.env.UI_WORK_DIR || os.tmpdir()) {
  fs.mkdirSync(workDir, { recursive: true });
  const dir = fs.mkdtempSync(path.join(workDir, 'lcms-tour-'));
  for (const f of ['index.html', 'app.css']) fs.copyFileSync(path.join(APP, 'src', f), path.join(dir, f));
  fs.symlinkSync(path.join(APP, 'src'), path.join(dir, 'src'), 'dir');
  fs.symlinkSync(path.join(APP, 'tests'), path.join(dir, 'tests'), 'dir');
  if (fs.existsSync(path.join(APP, 'vendor'))) fs.symlinkSync(path.join(APP, 'vendor'), path.join(dir, 'vendor'), 'dir');
  else {
    fs.mkdirSync(path.join(dir, 'vendor', 'uplot'), { recursive: true });
    fs.writeFileSync(path.join(dir, 'vendor', 'uplot', 'uPlot.iife.min.js'), '');
    fs.writeFileSync(path.join(dir, 'vendor', 'uplot', 'uPlot.min.css'), '');
  }
  fs.copyFileSync(ensureFixture('docs'), path.join(dir, 'docs.js'));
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

let browser, site, url;

before(async () => {
  if (NO_FIXTURE) { log(NO_FIXTURE); return; }
  site = makeSite();
  url = pathToFileURL(path.join(site, 'index.html')).href;
  if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
  browser = await chromium.launch();
  log('page', url);
});
after(async () => {
  if (browser) await browser.close();
  if (site && !process.env.UI_KEEP) fs.rmSync(site, { recursive: true, force: true });
});

/** A fresh page at `view`; collects console errors and page errors. */
async function openPage(view = VIEW, opts = {}, query = '?mock=1&fast=1') {
  const ctx = await browser.newContext({ viewport: view, locale: 'zh-CN', deviceScaleFactor: 1, ...opts });
  const page = await ctx.newPage();
  const errors = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text() + ' @ ' + JSON.stringify(m.location())); });
  page.on('pageerror', (e) => errors.push('pageerror: ' + (e.stack || e.message)));
  await page.goto(url + query);
  await page.waitForFunction(() => window.LCMS && LCMS.ui && LCMS.ui.shell && LCMS.ui.shell.current && LCMS.help && LCMS.tour);
  return { page, ctx, errors };
}

async function waitReady(page) {
  await page.waitForFunction(() => LCMS.ui.process.state.engine === 'ready' && document.querySelectorAll('#method-select option').length > 0);
  await page.waitForFunction(() => !LCMS.ui.process.state.settingsLoading && document.querySelectorAll('#settings-root .set-row').length > 0);
}

/** S1: the stand-in run opened, not processed. */
async function toS1(page, name = 'demo_oligo.mzML') {
  await waitReady(page);
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.setInputFiles('#file-run', { name, mimeType: 'application/xml', buffer: Buffer.from('<mzML/> stand-in ' + name) });
  await page.waitForSelector('#run-info-card');
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
}

/** S2: processed, the largest species selected; returns the species ids by area. */
async function toS2(page) {
  if (!(await page.evaluate(() => !!LCMS.store.runInfo))) await toS1(page);
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  await page.click('#btn-process');
  await page.waitForFunction(() => LCMS.store.bundle && LCMS.ui.shell.current === 'results', null, { timeout: 20000 });
  await page.waitForSelector('#species-table tbody tr[data-sid]');
  const sids = await page.evaluate(() => Object.values(LCMS.store.bundle.species).sort((a, b) => (b.area || 0) - (a.area || 0)).map((s) => s.id));
  await page.evaluate((id) => LCMS.bus.emit('species:select', { species_id: id }), sids[0]);
  return sids;
}

/** 结果对比 with two results saved (the result shown and a copy of it under another name), so that
 *  every card of the page is there; once per page. */
async function twoSets(page) {
  await page.evaluate(() => {
    const C = LCMS.ui.compare;
    if (C.sets().length >= 2) return;
    if (!C.sets().length) C.addCurrent();
    const s = JSON.parse(JSON.stringify(C.sets()[0]));
    s.id = 'copy'; s.key = 'copy'; s.name = 'copy';
    C.importData({ schema: 'lcmsdeconv.web.compare/1', sets: [s] });
  });
}

/** S3: the free viewer after a click at the centre of the chromatogram and one on a spectrum peak. */
async function toS3(page) {
  await showTab(page, 'viewer');
  const chrom = '#pane-viewer .vw-body .lp-plot[data-plot="tic"] .u-over';
  await page.waitForSelector(chrom);
  const cb = await (await page.$(chrom)).boundingBox();
  await page.mouse.click(cb.x + cb.width / 2, cb.y + cb.height / 2);
  const spec = '#pane-viewer .lp-plot[data-plot="spectrum"] .u-over';
  await page.waitForSelector(spec);
  await page.waitForTimeout(400);
  for (const f of [0.3, 0.5, 0.7, 0.4, 0.6, 0.2, 0.8, 0.35, 0.45, 0.55, 0.65, 0.25, 0.75]) {
    const sb = await (await page.$(spec)).boundingBox();
    await page.mouse.click(sb.x + sb.width * f, sb.y + sb.height * 0.95);
    await page.waitForTimeout(200);
    if (await page.evaluate(() => !!LCMS.ui.viewer.pick())) break;
  }
  assert.ok(await page.evaluate(() => !!LCMS.ui.viewer.pick()), 'a spectrum peak chosen');
  await page.waitForTimeout(500);
}

/** Show a tab and give its modules time to draw (plots, the 2D map, the documentation). */
async function showTab(page, tab) {
  await page.evaluate((t) => LCMS.ui.shell.show(t), tab);
  if (tab === 'review' && (await page.evaluate(() => !!LCMS.store.bundle))) await page.waitForSelector('#review-plots [data-plot="spectrum"] .u-over');
  if (tab === 'docs') await page.waitForSelector('#docs-article');
  await page.waitForTimeout(tab === 'viewer' || tab === 'heatmap' || tab === 'review' ? 700 : 250);
}

const frames = (page) => page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
/** Open the overlay and wait until its layout holds still (late drawing of the page lays it out again). */
async function openTour(page, opts) {
  await page.evaluate((o) => LCMS.tour.open(o || {}), opts || null);
  await page.waitForSelector('#tour:not([hidden])');
  await frames(page);
  let last = '';
  for (let i = 0; i < 10; i++) {
    const now = await page.evaluate(() => JSON.stringify(LCMS.tour.report()));
    if (now === last) return;
    last = now;
    await page.waitForTimeout(250);
    await frames(page);
  }
}
async function closeTour(page) {
  await page.evaluate(() => LCMS.tour.close());
  await page.waitForSelector('#tour', { state: 'hidden' });
}
const report = (page) => page.evaluate(() => LCMS.tour.report());
/** The overlay's drawn rectangles (from the page), by kind. */
const rects = (page) => page.evaluate(() => {
  const box = (el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; };
  const all = (sel) => Array.from(document.querySelectorAll(sel)).filter((el) => !el.hidden && el.getClientRects().length)
    .map((el) => ({ id: el.getAttribute('data-tour-id'), peek: el.classList.contains('is-peek'), adjacent: el.classList.contains('is-adjacent'), ...box(el) }));
  const list = document.getElementById('tour-list');
  return {
    W: window.innerWidth, H: window.innerHeight,
    cards: all('#tour .tour-card'), rings: all('#tour .tour-ring'), badges: all('#tour .tour-badge'),
    leaders: Array.from(document.querySelectorAll('#tour .tour-leader')).map((l) => l.getAttribute('data-tour-id')),
    // the segments of the leader lines (straight, or with bends); last: the one that ends at the target
    lines: Array.from(document.querySelectorAll('#tour .tour-leader')).flatMap((l) => {
      const id = l.getAttribute('data-tour-id');
      if (l.tagName.toLowerCase() === 'line') {
        return [{ id, last: true, x1: +l.getAttribute('x1'), y1: +l.getAttribute('y1'), x2: +l.getAttribute('x2'), y2: +l.getAttribute('y2') }];
      }
      const p = l.getAttribute('points').trim().split(/\s+/).map((s) => s.split(',').map(Number));
      return p.slice(1).map((q, i) => ({ id, last: i === p.length - 2, x1: p[i][0], y1: p[i][1], x2: q[0], y2: q[1] }));
    }),
    bar: box(document.querySelector('#tour .tour-bar')),
    list: list && !list.hidden ? box(list) : null,
  };
});
async function shot(page, name) {
  if (!SHOTS) return;
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(SHOTS, 'tour_' + name + '.png') });
}

const inter = (a, b) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
/** The part of a inside b (an empty box when they do not meet). */
const clip = (a, b) => {
  const x = Math.max(a.x, b.x), y = Math.max(a.y, b.y);
  return { x, y, w: Math.max(0, Math.min(a.x + a.w, b.x + b.w) - x), h: Math.max(0, Math.min(a.y + a.h, b.y + b.h) - y) };
};
const gapOf = (a, b) => Math.max(b.x - (a.x + a.w), a.x - (b.x + b.w), b.y - (a.y + a.h), a.y - (b.y + b.h));
const ROOM_SHARE = 0.35;
const roomyFor = (r, c) => r.w >= c.w + 24 - 2 && r.h >= c.h + 24 - 2 && c.w * c.h <= ROOM_SHARE * r.w * r.h + 50;
const contains = (r, c) => c.x >= r.x - 1 && c.y >= r.y - 1 && c.x + c.w <= r.x + r.w + 1 && c.y + c.h <= r.y + r.h + 1;
const inside = (a, W, H, tol = 0.5) => a.x >= -tol && a.y >= -tol && a.x + a.w <= W + tol && a.y + a.h <= H + tol;
/** Does the segment l pass through the box r (Liang-Barsky)? */
const segHits = (l, r) => {
  let t0 = 0, t1 = 1;
  const dx = l.x2 - l.x1, dy = l.y2 - l.y1;
  const p = [-dx, dx, -dy, dy], q = [l.x1 - r.x, r.x + r.w - l.x1, l.y1 - r.y, r.y + r.h - l.y1];
  for (let i = 0; i < 4; i++) {
    if (p[i] === 0) { if (q[i] <= 0) return false; continue; }
    const t = q[i] / p[i];
    if (p[i] < 0) { if (t > t1) return false; if (t > t0) t0 = t; } else { if (t < t0) return false; if (t < t1) t1 = t; }
  }
  return t1 - t0 > 1e-6;
};
/** Do the segments a and b cross (properly)? */
const segCross = (a, b) => {
  const d = (p, q, r) => (q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x);
  const A = { x: a.x1, y: a.y1 }, B = { x: a.x2, y: a.y2 }, C = { x: b.x1, y: b.y1 }, D = { x: b.x2, y: b.y2 };
  return d(A, B, C) * d(A, B, D) < 0 && d(C, D, A) * d(C, D, B) < 0;
};

// ------------------------------------------------------------------------------------------------
// (a) every tab in every state: each entry is resolved, drawn and listed as its state says.

/** In the page: the checks of (a) for the overlay open on `tab`; a list of problems. */
const CHECK_TAB = (tab) => {
  const out = [];
  const rep = LCMS.tour.report();
  const states = ['shown', 'badge', 'overflow', 'covered', 'offscreen', 'pending', 'absent'];
  const box = (el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; };
  const rendered = (el) => {
    if (!el || !el.isConnected || !el.getClientRects().length) return false;
    if (el.checkVisibility && !el.checkVisibility({ visibilityProperty: true })) return false;
    if (getComputedStyle(el).visibility === 'hidden') return false;
    for (let p = el.parentElement; p; p = p.parentElement) {
      if (p.tagName === 'DETAILS' && !p.open) { const s = el.closest('summary'); if (!(s && s.parentElement === p)) return false; }
    }
    const r = el.getBoundingClientRect();
    return r.width >= 4 && r.height >= 4;
  };
  // the anchor resolved again here, independently of the engine
  const own = (e) => {
    const alts = Array.isArray(e.anchor) ? e.anchor : [e.anchor];
    return alts.some((sel) => Array.from(document.querySelectorAll(sel)).some((el) => {
      let x = el;
      if (e.within) { x = Array.from(el.querySelectorAll(e.within)).find(rendered) || null; if (!x) return false; }
      if (e.up) x = x.closest(e.up) || x;
      return rendered(x) && !x.closest('#tour');
    }));
  };
  if (!rep.open || rep.tab !== tab) out.push('overlay not open on ' + tab + ' (' + rep.tab + ')');
  const entries = LCMS.tourText.forPage(tab);
  if (rep.entries.length !== entries.length) out.push('report lists ' + rep.entries.length + ' of ' + entries.length + ' entries');
  for (const e of entries) {
    const r = rep.entries.find((x) => x.id === e.id);
    if (!r) { out.push(e.id + ': not in the report'); continue; }
    if (!states.includes(r.state)) { out.push(e.id + ': state ' + r.state); continue; }
    const sel = (cls) => document.querySelector('#tour ' + cls + '[data-tour-id="' + CSS.escape(e.id) + '"]');
    if (['shown', 'badge', 'overflow'].includes(r.state)) {
      const ring = sel('.tour-ring'), badge = sel('.tour-badge');
      // a target of several elements may be lit by one ring per element: their union
      const ringBox = () => {
        const bs = Array.from(document.querySelectorAll('#tour .tour-ring[data-tour-id="' + CSS.escape(e.id) + '"]')).map(box);
        const x = Math.min(...bs.map((b) => b.x)), y = Math.min(...bs.map((b) => b.y));
        return { x, y, w: Math.max(...bs.map((b) => b.x + b.w)) - x, h: Math.max(...bs.map((b) => b.y + b.h)) - y };
      };
      if (!ring) out.push(e.id + ': no ring');
      if (!badge || badge.hidden) out.push(e.id + ': no badge');
      if (!r.number) out.push(e.id + ': no number');
      const vis = LCMS.tour.resolve(e.id).visible;
      const pad = typeof e.pad === 'number' ? e.pad : 4;
      if (ring && vis) {
        const g = ringBox();
        const ok = g.x <= vis.x + 2 && g.x >= vis.x - pad - 2 && g.y <= vis.y + 2 && g.y >= vis.y - pad - 2 &&
          g.x + g.w >= vis.x + vis.w - 2 && g.x + g.w <= vis.x + vis.w + pad + 2 &&
          g.y + g.h >= vis.y + vis.h - 2 && g.y + g.h <= vis.y + vis.h + pad + 2;
        if (!ok) out.push(e.id + ': ring ' + JSON.stringify(g) + ' does not match the target ' + JSON.stringify(vis) + ' + pad ' + pad);
      }
      if (badge && !badge.hidden && ring) {
        const b = box(badge), g = ringBox();
        if (b.w < 18 || b.h < 18) out.push(e.id + ': badge size');
        const near = b.x + b.w >= g.x - 2 && b.x <= g.x + g.w + 2 && b.y + b.h >= g.y - 2 && b.y <= g.y + g.h + 2;
        if (!near) out.push(e.id + ': badge away from its ring');
      }
    }
    if (r.state === 'shown') {
      const card = sel('.tour-card:not(.is-peek)');
      if (!rep.narrow && (!card || card.style.visibility === 'hidden')) out.push(e.id + ': shown without a card');
      if (!rep.narrow && (e.mode || 'callout') !== 'callout') out.push(e.id + ': shown but mode ' + e.mode);
    }
    if (r.state === 'badge' && e.mode !== 'badge') out.push(e.id + ': badge state for mode ' + e.mode);
    if (r.state === 'pending') {
      const li = document.querySelector('#tour-list .tour-li[data-state="pending"][data-tour-id="' + CSS.escape(e.id) + '"]');
      const pre = li && li.querySelector('.tour-li-pre');
      if (!pre || !pre.textContent.trim()) out.push(e.id + ': pending without a prerequisite row');
    }
    if (r.state === 'covered') {
      // under the open list: no spotlight and no card, the row says so
      if (sel('.tour-ring') || sel('.tour-card:not(.is-peek)')) out.push(e.id + ': covered but drawn');
      const li = document.querySelector('#tour-list .tour-li[data-state="covered"][data-tour-id="' + CSS.escape(e.id) + '"]');
      const mark = li && li.querySelector('.tour-li-mark');
      if (!mark || !/列表下面/.test(mark.textContent)) out.push(e.id + ': covered without its mark');
    }
    if (r.state === 'offscreen') {
      const li = document.querySelector('#tour-list .tour-li[data-state="offscreen"][data-tour-id="' + CSS.escape(e.id) + '"]');
      const b = li && li.querySelector('.tour-li-scroll');
      if (!b || b.textContent.trim() !== '滚动到此处') out.push(e.id + ': offscreen without 「滚动到此处」');
    }
    if (r.state !== 'absent' && !document.querySelector('#tour-list .tour-li[data-tour-id="' + CSS.escape(e.id) + '"]')) out.push(e.id + ': no list row');
    if (r.state === 'absent' && document.querySelector('#tour-list .tour-li[data-tour-id="' + CSS.escape(e.id) + '"]')) out.push(e.id + ': absent but listed');
    if (typeof e.anchor !== 'function' && !e.shown_when && !e.feature) {
      const mine = own(e), theirs = r.state !== 'pending' && r.state !== 'absent';
      if (mine !== theirs) out.push(e.id + ': rendered here ' + mine + ', engine says ' + r.state);
    }
    if (typeof e.anchor !== 'function' && e.shown_when && !own(e) && r.state !== 'pending') out.push(e.id + ': not rendered here, engine says ' + r.state);
  }
  return { problems: out, states: rep.entries.map((x) => x.id + '=' + x.state) };
};

const stateOf = (rep, id) => { const e = rep.entries.find((x) => x.id === id); return e ? e.state : 'missing'; };
const RENDERED = ['shown', 'badge', 'overflow', 'covered', 'offscreen'];

uiTest('every tab in every state: each entry resolved, drawn and listed by its state (a)', async () => {
  const { page, ctx, errors } = await openPage(WIDE);
  await waitReady(page);
  const failures = [];
  const sweep = async (state, tabs) => {
    const out = {};
    for (const tab of tabs) {
      await showTab(page, tab);
      await openTour(page);
      const r = await page.evaluate(CHECK_TAB, tab);
      for (const p of r.problems) failures.push(state + ' ' + tab + ': ' + p);
      out[tab] = await report(page);
      log(state, tab, r.states.join(' '));
      await closeTour(page);
    }
    return out;
  };
  const top = (id) => id.startsWith('top.');
  const pre = (rep, id) => (rep.entries.find((x) => x.id === id) || {}).pre_zh || '';

  // S0: nothing opened; export and docs are there, the tabs of a run wait for it
  const s0 = await sweep('S0', TABS);
  for (const tab of ['results', 'review', 'viewer', 'heatmap']) {
    for (const e of s0[tab].entries.filter((x) => !top(x.id))) {
      if (e.state !== 'pending' && e.state !== 'absent') failures.push('S0 ' + tab + ': ' + e.id + ' is ' + e.state + ', not pending');
      if (e.state === 'pending' && !e.pre_zh) failures.push('S0 ' + tab + ': ' + e.id + ' has no prerequisite');
    }
  }
  // the report template editor's entries come in only while it is open, in the place of the page's
  const tplEd = (id) => id.startsWith('export.tpl-');
  for (const tab of ['export', 'docs']) {
    for (const e of s0[tab].entries.filter((x) => !top(x.id))) {
      const want = tplEd(e.id) ? ['absent'] : RENDERED;
      if (!want.includes(e.state)) failures.push('S0 ' + tab + ': ' + e.id + ' is ' + e.state);
    }
  }
  await page.evaluate(() => { LCMS.ui.shell.show('export'); LCMS.ui.reportTemplate.openEditor(null, '新模板'); });
  await page.waitForSelector('#tpl-editor');
  const s0e = await sweep('S0 template editor', ['export']);
  for (const e of s0e.export.entries.filter((x) => !top(x.id))) {
    const want = tplEd(e.id) ? RENDERED : ['absent'];
    if (!want.includes(e.state)) failures.push('S0 template editor: ' + e.id + ' is ' + e.state);
  }
  await page.evaluate(() => LCMS.ui.reportTemplate.closeEditor(true));

  // S1: a run opened
  await toS1(page);
  const s1 = await sweep('S1', TABS);
  for (const id of ['viewer.bar', 'viewer.chrom', 'viewer.spectrum', 'viewer.eicbar']) {
    if (!RENDERED.includes(stateOf(s1.viewer, id))) failures.push('S1 viewer: ' + id + ' is ' + stateOf(s1.viewer, id));
  }
  assert.equal(stateOf(s1.viewer, 'viewer.pick'), 'pending');
  assert.match(pre(s1.viewer, 'viewer.pick'), /单击质谱中的峰后出现/);

  // S2: processed, a species selected
  await toS2(page);
  const s2 = await sweep('S2', TABS);
  for (const id of ['review.list', 'review.nav', 'review.verdict', 'review.include', 'review.comment', 'review.notes', 'review.plots', 'review.tools']) {
    if (!RENDERED.includes(stateOf(s2.review, id))) failures.push('S2 review: ' + id + ' is ' + stateOf(s2.review, id));
  }

  // S3: the viewer after a chromatogram click and a peak click
  await toS3(page);
  const s3 = await sweep('S3', ['viewer']);
  for (const id of ['viewer.pick', 'viewer.eic']) {
    if (!RENDERED.includes(stateOf(s3.viewer, id))) failures.push('S3 viewer: ' + id + ' is ' + stateOf(s3.viewer, id));
  }
  assert.deepEqual(failures, []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (b) geometry: cards apart and off the rings, everything inside the window, leader lines exactly
// where a card is not beside its target; the narrow layout. A card may lie over the spotlight of a
// large target only (the card fits in it with 12 px to spare and covers at most 35 % of it; all
// cards on it together at most 35 %), and inside its own spotlight only when that target is large.

const GEOMETRY_CASES = [
  ['process', 'S0'], ['export', 'S0'], ['docs', 'S0'], ['heatmap', 'S1'], ['results', 'S2'], ['review', 'S2'], ['compare', 'S2'],
  ['viewer', 'S3'],
];

async function geometryAt(view, label) {
  const { page, ctx, errors } = await openPage(view);
  await waitReady(page);
  const failures = [];
  let state = 'S0';
  for (const [tab, want] of GEOMETRY_CASES) {
    if (want === 'S1' && state === 'S0') { await toS1(page); state = 'S1'; }
    if (want === 'S2' && state !== 'S2' && state !== 'S3') { await toS2(page); state = 'S2'; }
    if (want === 'S3' && state !== 'S3') { await toS3(page); state = 'S3'; }
    if (tab === 'compare') await twoSets(page);
    await showTab(page, tab);
    await openTour(page);
    const rep = await report(page);
    const g = await rects(page);
    const where = label + ' ' + tab + ' ' + want + ': ';
    const cards = g.cards.filter((c) => !c.peek);
    for (let i = 0; i < cards.length; i++) {
      for (let j = i + 1; j < cards.length; j++) {
        const d = gapOf(cards[i], cards[j]);
        if (d < 4) failures.push(where + 'cards ' + cards[i].id + ' and ' + cards[j].id + ' are ' + d.toFixed(1) + ' px apart');
      }
      const e0 = rep.entries.find((x) => x.id === cards[i].id) || {};
      for (const r of g.rings) {
        if (inter(cards[i], r) <= 0) continue;
        if (!roomyFor(r, cards[i])) failures.push(where + 'card ' + cards[i].id + ' covers the ring of ' + r.id);
        else if (r.id === cards[i].id && !(e0.side === 'inside' && contains(r, cards[i]))) failures.push(where + 'card ' + cards[i].id + ' overlaps its own ring');
      }
      if (!inside(cards[i], g.W, g.H)) failures.push(where + 'card ' + cards[i].id + ' outside the window');
      const hasLine = g.leaders.includes(cards[i].id);
      if (hasLine === cards[i].adjacent) failures.push(where + 'card ' + cards[i].id + (cards[i].adjacent ? ' adjacent with' : ' apart without') + ' a leader line');
      const e = rep.entries.find((x) => x.id === cards[i].id);
      if (!e || !e.card || e.leader !== hasLine || e.adjacent !== cards[i].adjacent) failures.push(where + 'report of ' + cards[i].id + ' differs from the drawing');
    }
    for (const r of g.rings) {
      const covered = cards.reduce((a, c) => a + inter(c, r), 0);
      if (covered > ROOM_SHARE * r.w * r.h + 50) failures.push(where + 'cards cover ' + Math.round(100 * covered / (r.w * r.h)) + ' % of the ring of ' + r.id);
    }
    for (const b of g.badges) if (!inside(b, g.W, g.H)) failures.push(where + 'badge ' + b.id + ' outside the window');
    // a leader line ends inside its own target and crosses no card, no other number and no other
    // line; other lit targets it crosses only where no other spot was left (counted in the log)
    let ringCross = 0;
    for (const l of g.lines) {
      const own = g.rings.filter((r) => r.id === l.id);
      const ends = own.some((o) => l.x2 > o.x + 1 && l.x2 < o.x + o.w - 1 && l.y2 > o.y + 1 && l.y2 < o.y + o.h - 1);
      if (l.last && own.length && !ends) failures.push(where + 'leader of ' + l.id + ' ends outside its target');
      for (const c of cards) if (c.id !== l.id && segHits(l, c)) failures.push(where + 'leader of ' + l.id + ' crosses the card of ' + c.id);
      for (const b of g.badges) if (b.id !== l.id && segHits(l, b)) failures.push(where + 'leader of ' + l.id + ' crosses the number of ' + b.id);
      for (const m of g.lines) if (m.id > l.id && segCross(l, m)) failures.push(where + 'leaders of ' + l.id + ' and ' + m.id + ' cross');
      for (const r of g.rings) if (r.id !== l.id && segHits(l, { x: r.x + 1, y: r.y + 1, w: r.w - 2, h: r.h - 2 })) ringCross++;
    }
    if (!inside(g.bar, g.W, g.H)) failures.push(where + 'bar outside the window');
    if (g.list && !inside(g.list, g.W, g.H)) failures.push(where + 'list outside the window');
    const callouts = await page.evaluate((t) => LCMS.tourText.forPage(t).filter((e) => (e.mode || 'callout') === 'callout').map((e) => e.id), tab);
    if (view.width >= 1600) {
      for (const e of rep.entries) if (e.state === 'overflow' && callouts.includes(e.id)) failures.push(where + e.id + ' has no room for its card');
    }
    if (view.width < 900) {
      if (!(await page.$('#tour.tour.is-narrow'))) failures.push(where + 'not narrow');
      if (cards.length) failures.push(where + cards.length + ' cards in the narrow layout');
      if (!g.list) failures.push(where + 'list not open');
      for (const e of rep.entries.filter((x) => x.number)) {
        const ok = await page.evaluate((id) => !!document.querySelector('#tour-list .tour-li[data-tour-id="' + CSS.escape(id) + '"]') &&
          !!document.querySelector('#tour .tour-ring[data-tour-id="' + CSS.escape(id) + '"]'), e.id);
        if (!ok) failures.push(where + e.id + ' without a list row or a ring');
      }
    }
    log(label, tab, want, 'cards', cards.length, 'rings', g.rings.length, 'leaders', g.leaders.length,
        'over a target', cards.filter((c) => g.rings.some((r) => inter(c, r) > 0)).map((c) => c.id).join(',') || '-',
        'overflow', rep.entries.filter((e) => e.state === 'overflow').map((e) => e.id).join(',') || '-', 'list', !!g.list,
        'short cards', rep.entries.filter((e) => e.compact).length, 'targets crossed by lines', ringCross);
    await shot(page, label + '_' + tab);
    await closeTour(page);
  }
  assert.deepEqual(failures, []);
  assert.deepEqual(errors, []);
  await ctx.close();
}

uiTest('geometry at 1600 x 900 (b)', () => geometryAt(WIDE, '1600'));
uiTest('geometry at 1280 x 800 (b)', () => geometryAt({ width: 1280, height: 800 }, '1280'));
uiTest('geometry at 800 x 700: badges and the list as a bottom sheet (b)', () => geometryAt(NARROW, '800'));

// ------------------------------------------------------------------------------------------------
// (c) opening and closing, the focus, the dialog semantics and the keys kept from the page.

/** Count the key events that reach the page's own listeners (window, bubbling). */
const COUNT_KEYS = () => {
  window.__pageKeys = 0;
  window.addEventListener('keydown', () => { window.__pageKeys++; });
  window.addEventListener('keyup', () => { window.__pageKeys++; });
};
const pageKeys = (page) => page.evaluate(() => window.__pageKeys);
const focusIn = (page) => page.evaluate(() => !!(document.activeElement && document.activeElement.closest('#tour')));

uiTest('open and close, focus, dialog semantics, keys kept from the page (c)', async () => {
  const { page, ctx, errors } = await openPage(WIDE);
  await waitReady(page);
  await page.evaluate(COUNT_KEYS);

  // the button: opens, aria, focus on the title, Tab stays inside, Esc closes back to the button
  await page.click('#tour-open');
  await page.waitForSelector('#tour:not([hidden])');
  assert.equal(await page.getAttribute('#tour-open', 'aria-expanded'), 'true');
  assert.equal(await page.getAttribute('#tour', 'role'), 'dialog');
  assert.equal(await page.getAttribute('#tour', 'aria-modal'), 'true');
  const titleId = await page.getAttribute('#tour', 'aria-labelledby');
  assert.match(await page.textContent('#' + titleId), /操作说明 · 处理/);
  assert.equal(await page.evaluate(() => document.activeElement.id), 'tour-title');
  const n = await page.evaluate(() => Array.from(document.querySelectorAll('#tour button, #tour a[href], #tour [tabindex="0"]'))
    .filter((el) => !el.disabled && el.tabIndex >= 0 && el.getClientRects().length).length);
  for (let i = 0; i < n + 2; i++) {
    await page.keyboard.press(i % 3 === 2 ? 'Shift+Tab' : 'Tab');
    assert.ok(await focusIn(page), 'focus inside the overlay after ' + (i + 1) + ' Tab presses');
  }
  await page.keyboard.press('Escape');
  await page.waitForSelector('#tour', { state: 'hidden' });
  assert.equal(await page.evaluate(() => document.activeElement.id), 'tour-open');
  assert.equal(await page.getAttribute('#tour-open', 'aria-expanded'), 'false');

  // ? opens and closes; F1 opens with its browser help cancelled
  await page.keyboard.press('?');
  await page.waitForSelector('#tour:not([hidden])');
  await page.keyboard.press('?');
  await page.waitForSelector('#tour', { state: 'hidden' });
  await page.evaluate(() => {
    window.__f1 = null;
    window.addEventListener('keydown', (e) => { if (e.key === 'F1') window.__f1 = e.defaultPrevented; }, true);
  });
  await page.keyboard.press('F1');
  await page.waitForSelector('#tour:not([hidden])');
  assert.equal(await page.evaluate(() => window.__f1), true, 'F1 default prevented');
  await page.click('#tour .tour-close');
  await page.waitForSelector('#tour', { state: 'hidden' });

  // ? typed into a field is a character, not the overlay
  await page.fill('#set-search', '');
  await page.focus('#set-search');
  await page.keyboard.type('a?');
  assert.equal(await page.inputValue('#set-search'), 'a?');
  assert.equal(await page.evaluate(() => LCMS.tour.isOpen()), false);
  await page.fill('#set-search', '');

  // a click on the dimmed page closes (here: inside a spotlight, where no card can be)
  await openTour(page);
  const ring = (await rects(page)).rings[0];
  await page.mouse.click(ring.x + ring.w / 2, ring.y + ring.h / 2);
  await page.waitForSelector('#tour', { state: 'hidden' });

  // Ctrl+Enter on 处理 starts nothing while the overlay is open
  await toS1(page);
  await page.evaluate(() => { window.__started = 0; LCMS.bus.on('process:started', () => { window.__started++; }); });
  await openTour(page);
  await page.keyboard.press('Control+Enter');
  await page.waitForTimeout(300);
  assert.equal(await page.evaluate(() => window.__started), 0, 'Ctrl+Enter kept from the page');
  assert.equal(await page.evaluate(() => LCMS.tour.isOpen()), true);
  await closeTour(page);

  // heatmap: Space kept from the map
  await showTab(page, 'heatmap');
  await openTour(page);
  let before0 = await pageKeys(page);
  await page.keyboard.down('Space');
  await page.keyboard.up('Space');
  assert.equal(await pageKeys(page), before0, 'Space reached the page');
  assert.equal(await page.$$eval('.hm-panning', (x) => x.length), 0);
  await closeTour(page);

  // note mode on a viewer plot: Esc closes the overlay and leaves the note mode on
  await showTab(page, 'viewer');
  await page.click('#pane-viewer .lp-plot[data-plot="tic"] [data-tool="add-note"]');
  await page.waitForSelector('#pane-viewer .lp-notemode');
  await openTour(page);
  await page.keyboard.press('Escape');
  await page.waitForSelector('#tour', { state: 'hidden' });
  assert.ok(await page.$('#pane-viewer .lp-notemode'), 'note mode still on');
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.querySelector('.lp-notemode'));

  // review: the page's single keys do nothing while the overlay is open
  await toS2(page);
  await showTab(page, 'results');
  await page.focus('#flt-text');
  await page.keyboard.type('?');
  assert.equal(await page.inputValue('#flt-text'), '?');
  assert.equal(await page.evaluate(() => LCMS.tour.isOpen()), false);
  await page.fill('#flt-text', '');
  await showTab(page, 'review');
  const snap = () => page.evaluate(() => JSON.stringify({ sel: LCMS.store.selected, d: LCMS.store.review.decisions, n: LCMS.store.review.notes.length }));
  const was = await snap();
  await openTour(page);
  before0 = await pageKeys(page);
  for (const k of ['j', 'k', '1', 't', 'n', 'Enter', 'ArrowDown']) await page.keyboard.press(k);
  await page.waitForTimeout(200);
  assert.equal(await snap(), was, 'review unchanged');
  assert.equal(await pageKeys(page), before0, 'keys reached the page');
  assert.equal(await page.evaluate(() => LCMS.tour.isOpen()), true);

  // Alt+2: the tab changes, the overlay follows
  await page.keyboard.press('Alt+2');
  await page.waitForFunction(() => LCMS.ui.shell.current === 'results' && LCMS.tour.current() === 'results');
  assert.match(await page.textContent('#tour-title'), /操作说明 · 结果/);
  assert.equal(await page.evaluate(() => document.activeElement.id), 'tour-title');

  // Esc order: the error dialog over the overlay closes first
  await page.evaluate(() => LCMS.ui.shell.showError('测试', { message_zh: '测试用的错误' }));
  await page.waitForSelector('#error-dialog[open]');
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.getElementById('error-dialog').open);
  assert.equal(await page.evaluate(() => LCMS.tour.isOpen()), true, 'overlay stays while the dialog closes');
  await page.keyboard.press('Escape');
  await page.waitForSelector('#tour', { state: 'hidden' });

  // a docked help panel stays open behind the overlay and after it
  await page.evaluate(() => LCMS.help.open('flt-text', { from: null, focus: false }));
  assert.equal(await page.evaluate(() => LCMS.help.docked()), true);
  await openTour(page);
  assert.equal(await page.evaluate(() => LCMS.help.isOpen()), true);
  await page.keyboard.press('Escape');
  await page.waitForSelector('#tour', { state: 'hidden' });
  assert.equal(await page.evaluate(() => LCMS.help.isOpen()), true, 'help still open');
  await page.evaluate(() => LCMS.help.close());
  assert.deepEqual(errors, []);
  await ctx.close();

  // over the page (1000 px), the help panel gives way to the overlay
  const o = await openPage({ width: 1000, height: 800 });
  await o.page.evaluate(() => LCMS.help.open('theme-select', { from: null, focus: true }));
  assert.equal(await o.page.evaluate(() => LCMS.help.docked()), false);
  await o.page.keyboard.press('?');
  await o.page.waitForSelector('#tour:not([hidden])');
  assert.equal(await o.page.evaluate(() => LCMS.help.isOpen()), false);
  assert.ok(await focusIn(o.page));
  await o.page.keyboard.press('Escape');
  await o.page.waitForSelector('#tour', { state: 'hidden' });
  assert.deepEqual(o.errors, []);
  await o.ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (d) 「详细说明」 opens the entry's help (or its documentation page) and closes the overlay.

async function clickMore(page, id) {
  await openTour(page);
  const card = '#tour .tour-card[data-tour-id="' + id + '"] .tour-more';
  if (await page.$(card)) { await page.click(card); return; }
  if (await page.evaluate(() => document.getElementById('tour-list').hidden)) await page.click('#tour .tour-list-toggle');
  const row = '#tour-list .tour-li[data-tour-id="' + id + '"] .tour-more';
  await page.locator(row).scrollIntoViewIfNeeded();
  await page.click(row);
}

uiTest('「详细说明」 opens the help entry or the documentation page (d)', async () => {
  const { page, ctx, errors } = await openPage(WIDE);
  await toS2(page);
  await showTab(page, 'review');
  await clickMore(page, 'review.verdict');
  await page.waitForSelector('#tour', { state: 'hidden' });
  await page.waitForSelector('#help-panel:not([hidden])');
  assert.equal(await page.evaluate(() => LCMS.help.current()), 'review-verdict');
  await page.evaluate(() => LCMS.help.close());

  await showTab(page, 'viewer');
  await clickMore(page, 'viewer.chrom');
  await page.waitForSelector('#tour', { state: 'hidden' });
  await page.waitForSelector('#help-panel:not([hidden])');
  assert.equal(await page.evaluate(() => LCMS.help.current()), 'plot:common');
  await page.evaluate(() => LCMS.help.close());

  await showTab(page, 'process');
  await clickMore(page, 'process.run');
  await page.waitForSelector('#tour', { state: 'hidden' });
  await page.waitForSelector('#docs-article[data-page="index"]');
  assert.equal(await page.evaluate(() => LCMS.ui.shell.current), 'docs');
  assert.deepEqual(errors, []);
  await ctx.close();

  // 1366 x 768: the docked panel narrows the 处理 tab to one column; the option's "?" in the
  // entry's target counts as the one that opened the panel, so it stays in view and marked, and
  // takes the focus back when the panel closes
  const o = await openPage(VIEW);
  await waitReady(o.page);
  await toSampleState(o.page, { kind: 'oligo_sequence', sequence: 'dA*dC dG dT dA dC dG dT', backbone: 'dna' }, ['#sample-seqchips .sq-chip']);
  const q = '#sample-root > .field:has(> #sample-sequence) [data-help="sample:sequence"]';
  await o.page.evaluate((s) => document.querySelector(s).scrollIntoView({ block: 'center' }), q);
  await frames(o.page);
  const where = (s) => o.page.evaluate((x) => {
    const b = document.querySelector(x), r = b.getBoundingClientRect(), p = document.getElementById('pane-process').getBoundingClientRect();
    return { top: r.top, inView: r.top >= Math.max(p.top, 0) && r.bottom <= Math.min(p.bottom, innerHeight), expanded: b.getAttribute('aria-expanded'),
             focused: document.activeElement === b, columns: getComputedStyle(document.querySelector('#pane-process .process-grid') || document.body).gridTemplateColumns };
  }, s);
  const before = await where(q);
  await clickMore(o.page, 'process.sample-seq');
  await o.page.waitForSelector('#tour', { state: 'hidden' });
  await o.page.waitForSelector('#help-panel:not([hidden])');
  await frames(o.page);
  assert.equal(await o.page.evaluate(() => LCMS.help.current()), 'sample:sequence');
  assert.ok(await o.page.evaluate(() => document.body.classList.contains('help-docked')), 'the panel is docked');
  const docked = await where(q);
  log('「详细说明」 of process.sample-seq at 1366: the "?" at', Math.round(before.top), '→', Math.round(docked.top), 'columns', before.columns, '→', docked.columns);
  assert.ok(docked.inView, 'the "?" stays in view when the docked panel narrows the page');
  assert.equal(docked.expanded, 'true');
  await o.page.evaluate(() => LCMS.help.close());
  await frames(o.page);
  const closed = await where(q);
  assert.ok(closed.focused, 'closing the panel gives the focus back to the "?"');
  assert.ok(closed.inView, 'the "?" stays in view when the page widens again');
  assert.deepEqual(o.errors, []);
  await o.ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (e) contrast of the overlay's colours in both themes (WCAG AA: text 4.5, components 3).

const CONTRAST = () => {
  const parse = (c) => {
    const m = /rgba?\(([^)]+)\)/.exec(c || '');
    if (!m) {
      const hx = /^#([0-9a-f]{6})$/i.exec((c || '').trim());
      return hx ? [0, 2, 4].map((i) => parseInt(hx[1].slice(i, i + 2), 16)).concat([1]) : [0, 0, 0, 1];
    }
    const p = m[1].split(/[\s,/]+/).filter(Boolean).map(Number);
    return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
  };
  const over = (f, b) => { const a = f[3]; return [0, 1, 2].map((i) => f[i] * a + b[i] * (1 - a)).concat([1]); };
  const lum = (c) => { const v = c.slice(0, 3).map((x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); }); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const tok = (n) => parse(getComputedStyle(document.documentElement).getPropertyValue(n).trim());
  const cs = (sel) => getComputedStyle(document.querySelector(sel));
  const bg = tok('--bg'), panel = tok('--panel'), scrim = tok('--tour-scrim');
  const dim = [over(scrim, bg), over(scrim, panel)];
  const card = cs('#tour .tour-card');
  const cardBg = parse(card.backgroundColor);
  const kbd = cs('#tour .tour-card kbd');
  const badge = cs('#tour .tour-badge');
  const ring = cs('#tour .tour-ring');
  const worst = (c) => Math.min(...dim.map((d) => ratio(c, d)));
  const halo = tok('--tour-halo');
  const rows = {
    'card text / card': [ratio(parse(card.color), cardBg), 4.5],
    'card muted / card': [ratio(parse(cs('#tour .tour-bar-sum').color), parse(cs('#tour .tour-bar').backgroundColor)), 4.5],
    'link / card': [ratio(parse(cs('#tour .tour-card .tour-more').color), cardBg), 4.5],
    'kbd text / kbd': [ratio(parse(kbd.color), parse(kbd.backgroundColor)), 4.5],
    'kbd border / card': [ratio(parse(kbd.borderTopColor), cardBg), 3],
    'badge text / badge': [ratio(parse(badge.color), parse(badge.backgroundColor)), 4.5],
    'card face or border / dimmed page': [Math.max(worst(cardBg), worst(parse(card.borderTopColor))), 3],
    'badge face or halo / dimmed page': [Math.max(worst(parse(badge.backgroundColor)), worst(parse(badge.borderTopColor))), 3],
    'ring / lit page': [Math.min(ratio(parse(ring.borderTopColor), bg), ratio(parse(ring.borderTopColor), panel)), 3],
    'ring / halo': [ratio(parse(ring.borderTopColor), halo), 3],
    'leader line / dimmed page': [worst(tok('--tour-line')), 3],
  };
  return Object.entries(rows).map(([k, [v, min]]) => ({ k, v: Math.round(v * 100) / 100, min }));
};

uiTest('contrast of the overlay in the light and the dark theme (e)', async () => {
  const { page, ctx, errors } = await openPage(WIDE);
  await toS2(page);
  await showTab(page, 'review');
  const failures = [];
  for (const th of ['light', 'dark']) {
    await page.evaluate((t) => LCMS.ui.theme.set(t), th);
    await page.waitForTimeout(150);
    await openTour(page);
    assert.ok(await page.$('#tour .tour-card kbd'), 'a card with a key');
    const rows = await page.evaluate(CONTRAST);
    log(th, rows.map((r) => r.k + ' ' + r.v).join(' | '));
    for (const r of rows) if (r.v < r.min) failures.push(th + ': ' + r.k + ' ' + r.v + ' < ' + r.min);
    await shot(page, 'review_' + th);
    await closeTour(page);
  }
  assert.deepEqual(failures, []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (f) coverage: the entries are well formed; every control of a tab lies in one of its entries'
// targets (or is listed below with the reason); every gesture of the hint lines is described.

/** Every entry the overlay carries today, by page: removing one (or renaming it) fails (f), also
 *  an entry whose target holds no control of its own (a status chip, a list, the shortcut table).
 *  The pin entries wait for their feature (feature()), but their data is here. A new entry needs
 *  no change here (adding one stays a change of ui/tourtext.js only). */
const ENTRY_IDS = {
  top: 'tabs save theme tour',
  process: 'input runinfo extras run method settings setrow tx sample sample-formula sample-transform sample-oligo sample-linkage sample-seq ' +
    'sample-comp sample-endgroups sample-paste sample-peptide sample-synthesis sample-mass sample-conjugates sample-extra sample-ref sample-tol ' +
    'sample-result sample-match',
  results: 'summary filters table peaks unmatched stale',
  review: 'list stale nav verdict include states judgements comment notes keys plots tools pin-compare uv eic states-zoom plot-notes',
  viewer: 'bar chrom tools spectrum pin spectrum-y uv pick pins pinstack eicbar eic notes',
  heatmap: 'view marks charge zoom export thresholds range map legend',
  export: 'options files template review preview tpl-actions tpl-form tpl-ph tpl-preview',
  compare: 'sets settings overview controls table',
  docs: 'search toc article',
};

/** Controls with no entry of their own, and why (selector, reason). */
const ALLOW = {
  topbar: [],
  process: [
    ['#settings-root .set-row :is(input, select, textarea, button, summary, a[href])', 'settings rows: process.setrow describes one row for all'],
    ['#settings-root details.set-group > summary', 'settings group headers (process.setrow: 单击分组标题展开或折叠)'],
  ],
  results: [],
  review: [
    ['#review-plots .lp-plot:not([data-plot="tic"]) :is(.u-over, .lp-tools *, .lp-legend *, .lp-head *)', 'the other plots: review.plots and review.tools describe the TIC plot for all'],
  ],
  viewer: [
    ['#pane-viewer .lp-plot:not([data-plot="tic"]):not([data-plot="spectrum"]) :is(.u-over, .lp-tools *, .lp-legend *, .lp-head *)', 'the other chromatograms: viewer.chrom and viewer.tools describe them for all'],
    ['#pane-viewer .lp-plot[data-plot="spectrum"] :is(.lp-tools *, .lp-legend *, .lp-head *)', 'the spectrum\'s toolbar: the same tools as viewer.tools describes'],
  ],
  heatmap: [],
  export: [],
  compare: [],
  docs: [],
};

const SWEEP_TARGETS = ({ tab, allow }) => {
  const shown = (el) => {
    if (el.closest('[hidden]') || !el.getClientRects().length) return false;
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none';
  };
  const desc = (el) => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/).join('.') : '') +
    (el.getAttribute('data-ctl') ? '[data-ctl=' + el.getAttribute('data-ctl') + ']' : '') +
    (el.getAttribute('data-tool') ? '[data-tool=' + el.getAttribute('data-tool') + ']' : '') +
    ' "' + (el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 24) + '"';
  // each element of a target on its own (not the box around all of them): a control between the
  // elements of an `all` entry is in no target
  const targets = [];
  for (const e of LCMS.tourText.forPage(tab)) {
    const r = LCMS.tour.resolve(e.id);
    if (r.els.length) targets.push({ id: e.id, els: r.els, boxes: r.els.map((x) => x.getBoundingClientRect()) });
  }
  const within = (r, b) => b && r.left >= b.left - 1 && r.top >= b.top - 1 && r.right <= b.right + 1 && r.bottom <= b.bottom + 1;
  const SEL = 'button, a[href], input, select, textarea, summary, [tabindex="0"], .u-over, canvas[data-role="map"]';
  const missing = [];
  const used = allow.map(() => 0);
  let n = 0;
  for (const root of [document.getElementById('pane-' + tab), document.querySelector('header.topbar')]) {
    for (const el of root.querySelectorAll(SEL)) {
      const vis = el.type === 'file' ? shown(el.closest('.file-pick, #dropzone') || el.parentElement) : shown(el);
      if (!vis || el.hasAttribute('data-help')) continue;
      n++;
      const r = el.getBoundingClientRect();
      if (targets.some((t) => t.els.some((x) => x === el || x.contains(el)) || t.boxes.some((b) => within(r, b)))) continue;
      const k = allow.findIndex(([s]) => el.matches(s));
      if (k >= 0) { used[k]++; continue; }
      missing.push(desc(el));
    }
  }
  return { n, targets: targets.length, missing, used: allow.map(([s], i) => used[i] + ' ' + s) };
};

// rows as a paper's supporting table prints them (the footnote says what * marks), as help.spec.mjs
const SI_TABLE = `Name Sequence (5'→3') Avg. MW (Da)
FLP GalNAc dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC 6793.98
NC dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC 5162.25
8-mer oC fA oA *oG *oU *fC *fG *dT 2,601.80
* PO linkage; all other linkages are phosphorothioate (PS).`;

/** The states of the sample information editor (ui/sample.js), as help.spec.mjs drives them: the
 *  stored sample (or 'paste': rows read from SI_TABLE and the first one used), what to wait for,
 *  the process entries that must be on the page and those that must wait (each kind's fields only
 *  in that kind). */
const SAMPLE_STATES = [
  ['formula, computed', { kind: 'formula', formula: 'C10H13N5O4', reference_mass: 267.24 }, ['#sample-average', '#sample-refcmp'],
    'sample sample-formula sample-transform sample-extra sample-ref sample-tol sample-result sample-match',
    'sample-oligo sample-linkage sample-seq sample-comp sample-endgroups sample-paste sample-peptide sample-synthesis sample-mass sample-conjugates'],
  ['nucleic acid sequence with end groups', {
    kind: 'oligo_sequence', sequence: 'dA*dC dG dT dA dC dG dT', backbone: 'dna', five_prime: 'Mod5',
    end_groups: { Mod5: { smiles: '*P(=O)(O)OCCCCCCN' }, X1: { mass: 100.5, mass_kind: 'mono' } },
  }, ['#sample-seqchips .sq-chip', '#sample-to-starpo', '.eg-bound .eg-row', '#sample-endgroups .eg-row', 'details.sq-legend-box', '.eg-kind'],
    'sample-oligo sample-linkage sample-seq sample-endgroups sample-paste sample-conjugates sample-extra sample-ref sample-result',
    'sample-formula sample-comp sample-peptide sample-mass'],
  ['an unknown word at the 5′ end', { kind: 'oligo_sequence', sequence: 'GalNAc dG dX dA', backbone: 'dna' },
    ['#sample-seqpreview button.sq-unknown', '.eg-define'], 'sample-seq sample-endgroups', 'sample-comp'],
  ['* = PO', { kind: 'oligo_sequence', sequence: 'A*CGTACGT', linkage_convention: 'star_po' }, ['#sample-ps-note'],
    'sample-linkage sample-seq', 'sample-comp'],
  ['rows read from a pasted table', 'paste', ['#sample-paste-rows tr.used', '.eg-implied'],
    'sample-seq sample-endgroups sample-paste sample-ref', 'sample-comp sample-peptide'],
  ['nucleic acid composition', { kind: 'oligo_composition', backbone: 'rna', composition: { A: 2, C: 2, G: 2, U: 2, mA: 1 }, ps_count: 3 },
    ['#sample-bases', '#sample-comp-other'], 'sample-oligo sample-comp sample-conjugates sample-result',
    'sample-linkage sample-seq sample-endgroups sample-paste sample-peptide'],
  ['nucleic acid composition with end groups (an end\'s own row and the list)', {
    kind: 'oligo_composition', backbone: 'dna', composition: { A: 2, C: 2, G: 2, T: 2 }, five_prime: 'Mod5',
    end_groups: { Mod5: { smiles: '*P(=O)(O)OCCCCCCN' }, X1: { mass: 100.5, mass_kind: 'mono' } },
  }, ['#sample-bases', '.eg-bound .eg-row', '#sample-endgroups .eg-row', '#sample-eg-add'],
    'sample-oligo sample-comp sample-endgroups', 'sample-linkage sample-seq sample-paste'],
  ['peptide sequence', { kind: 'peptide_sequence', sequence: 'GIVEQCCTSICSLYQLENYCN', disulfides: 1, n_term: 'acetyl',
    conjugates: [{ id: 'aeea', count: 2 }] },
  ['#sample-nterm', 'textarea[aria-label="序列 N→C"]', '#sample-conjugates .eg-row'],
  'sample-peptide sample-synthesis sample-conjugates sample-extra sample-ref sample-result',
  'sample-formula sample-transform sample-oligo sample-linkage sample-seq sample-comp sample-endgroups sample-paste sample-mass'],
  ['amino acid composition', { kind: 'peptide_composition', composition: { G: 2, A: 1, C: 2 } }, ['#sample-aa'],
    'sample-peptide sample-synthesis', 'sample-seq sample-comp sample-transform'],
  ['expected mass', { kind: 'mass', mass: 7012.35, mass_kind: 'mono' }, ['#sample-mass'], 'sample-mass sample-tol sample-result sample-match',
    'sample-formula sample-extra sample-ref sample-seq sample-peptide sample-conjugates'],
];

/** Put the sample editor into one of SAMPLE_STATES (the 处理 tab shown). */
async function toSampleState(page, spec, waits) {
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  if (spec === 'paste') {
    // the table is read with the kind the editor has (a nucleic acid sequence after the states
    // before it, as in help.spec.mjs); its first row is used
    await page.evaluate(() => LCMS.store.setSample(null));
    if (!(await page.$eval('#sample-paste', (d) => d.open))) await page.click('#sample-paste > summary');
    await page.fill('#sample-paste-text', SI_TABLE);
    await page.click('#sample-paste-parse');
    await page.waitForSelector('#sample-paste-rows .paste-use');
    await page.click('#sample-paste-rows .paste-use[data-i="0"]');
  } else {
    await page.evaluate((s) => LCMS.store.setSample(s), spec);
  }
  for (const w of waits) await page.waitForSelector(w);
  await page.waitForTimeout(150);
}

uiTest('coverage: well formed entries, every control in a target, every hint gesture described (f)', async () => {
  const { page, ctx, errors } = await openPage(WIDE);
  await waitReady(page);
  // (1) the entries themselves
  const bad = await page.evaluate(({ tabs, want }) => {
    const out = [];
    const T = LCMS.tourText;
    if (!T || !Array.isArray(T.entries) || T.version !== 1) return ['LCMS.tourText missing or not version 1'];
    const have = new Set(T.entries.map((e) => e.id));
    for (const [p, list] of Object.entries(want)) {
      for (const slug of list.split(/\s+/)) if (!have.has(p + '.' + slug)) out.push(p + '.' + slug + ': no such entry');
    }
    const P = (window.LCMS_DOCS && window.LCMS_DOCS.pages) || [];
    const docs = new Set((Array.isArray(P) ? P.map((p) => p.id) : Object.keys(P)).map((id) => String(id).toLowerCase()));
    if (!docs.size) out.push('no documentation pages');
    const ids = new Set();
    for (const e of T.entries) {
      const at = e.id || '(no id)';
      if (ids.has(e.id)) out.push(at + ': id used twice');
      ids.add(e.id);
      if (e.page !== '*' && !tabs.includes(e.page)) out.push(at + ': page ' + e.page);
      if (!String(e.id).startsWith((e.page === '*' ? 'top' : e.page) + '.')) out.push(at + ': id does not name its page');
      if (typeof e.order !== 'number') out.push(at + ': order');
      if (!e.title_zh) out.push(at + ': no title');
      if (!Array.isArray(e.lines_zh) || e.lines_zh.length < 1 || e.lines_zh.length > 4) out.push(at + ': ' + (e.lines_zh || []).length + ' lines');
      for (const ln of e.lines_zh || []) {
        if (/[<>]/.test(String(ln).replace(/<kbd>[^<>]*<\/kbd>/g, ''))) out.push(at + ': markup other than <kbd> in "' + ln + '"');
      }
      if (e.help && !LCMS.help.entry(e.help)) out.push(at + ': help ' + e.help + ' unknown');
      if (e.doc && !docs.has(String(e.doc).split('#')[0].toLowerCase())) out.push(at + ': doc ' + e.doc + ' unknown');
      const exempt = e.page === 'export' || e.page === 'docs' || ['top.tabs', 'top.theme', 'top.tour'].includes(e.id);
      if (!exempt && !e.pre_zh) out.push(at + ': no pre_zh');
      if (e.mode && !['callout', 'badge'].includes(e.mode)) out.push(at + ': mode ' + e.mode);
      if (e.place && !['auto', 'bottom', 'top', 'left', 'right'].includes(e.place)) out.push(at + ': place ' + e.place);
      if (!(typeof e.anchor === 'string' || typeof e.anchor === 'function' || (Array.isArray(e.anchor) && e.anchor.every((a) => typeof a === 'string')))) out.push(at + ': anchor');
      if (T.byId(e.id) !== e) out.push(at + ': byId');
    }
    for (const t of tabs) {
      const list = T.forPage(t);
      for (let i = 1; i < list.length; i++) if (list[i - 1].order > list[i].order) out.push(t + ': forPage not sorted');
      if (list.some((e) => e.page !== t && e.page !== '*')) out.push(t + ': forPage gives other pages');
    }
    return out;
  }, { tabs: TABS, want: ENTRY_IDS });
  assert.deepEqual(bad, []);

  // (2) the control sweep: review in S2, viewer in S3, heatmap in S1, the others in S2
  const failures = [];
  const sweep = async (tab) => {
    await showTab(page, tab);
    const r = await page.evaluate(SWEEP_TARGETS, { tab, allow: ALLOW[tab].concat(ALLOW.topbar) });
    log(tab, 'controls', r.n, 'targets', r.targets, 'outside', r.missing.length, 'allowed:', r.used.join(' | '));
    for (const m of r.missing) failures.push(tab + ': ' + m);
  };
  await toS1(page);
  await sweep('heatmap');
  const hints = {};
  hints.heatmap = await page.$eval('#pane-heatmap .hm-hint', (el) => el.textContent);
  await toS2(page);
  for (const tab of ['process', 'results', 'review', 'export', 'docs']) await sweep(tab);
  // the report template editor in the export page's place, with a row of its own in the title block
  await page.evaluate(() => { LCMS.ui.shell.show('export'); LCMS.ui.reportTemplate.openEditor(null, '新模板'); });
  await page.click('#tpl-info-add');
  await sweep('export');
  await page.evaluate(() => LCMS.ui.reportTemplate.closeEditor(true));
  await twoSets(page);
  await sweep('compare');
  // the sample editor in each of its states: every control in an entry's target; the overlay over
  // it draws and lists each entry as its state says, the kind's own entries are on the page and
  // the other kinds' wait
  for (const [what, spec, waits, on, off] of SAMPLE_STATES) {
    await toSampleState(page, spec, waits);
    const r = await page.evaluate(SWEEP_TARGETS, { tab: 'process', allow: ALLOW.process.concat(ALLOW.topbar) });
    log('process, sample: ' + what, 'controls', r.n, 'targets', r.targets, 'outside', r.missing.length);
    for (const m of r.missing) failures.push('process, sample: ' + what + ': ' + m);
    await openTour(page);
    const c = await page.evaluate(CHECK_TAB, 'process');
    for (const p of c.problems) failures.push('process, sample: ' + what + ': ' + p);
    const rep = await report(page);
    for (const id of on.split(' ')) {
      if (!RENDERED.includes(stateOf(rep, 'process.' + id))) failures.push('process, sample: ' + what + ': process.' + id + ' is ' + stateOf(rep, 'process.' + id));
    }
    for (const id of off.split(' ')) {
      if (stateOf(rep, 'process.' + id) !== 'pending') failures.push('process, sample: ' + what + ': process.' + id + ' is ' + stateOf(rep, 'process.' + id) + ', not pending');
    }
    await closeTour(page);
  }
  await page.evaluate(() => LCMS.store.setSample(null));
  await showTab(page, 'heatmap');
  hints.legend = await page.$eval('#pane-heatmap .hm-lhint', (el) => el.textContent);
  await toS3(page);
  await sweep('viewer');
  hints.viewer = await page.$eval('#pane-viewer .vw-hint', (el) => el.textContent);
  // the result cleared: the notes with their button on 结果 and 审阅
  await page.evaluate(() => LCMS.store.dropResults('测试：结果已清除'));
  for (const tab of ['results', 'review']) {
    await sweep(tab);
    const n = await page.evaluate((t) => document.querySelectorAll('#pane-' + t + ' .stale-note button').length, tab);
    if (!n) failures.push(tab + ': no stale note');
  }
  assert.deepEqual(failures, []);

  // (3) the gestures of the one-line hints: each effect (after " = ") is in that tab's lines
  const joined = await page.evaluate((tabs) => Object.fromEntries(tabs.map((t) => [t,
    LCMS.tourText.forPage(t).map((e) => e.lines_zh.join('\n')).join('\n').replace(/<\/?kbd>/g, '')])), ['viewer', 'heatmap']);
  const effects = (text, sep) => text.split(sep).map((c) => c.trim()).filter((c) => c.includes(' = ')).map((c) => c.slice(c.indexOf(' = ') + 3).trim());
  const lost = [];
  for (const eff of effects(hints.viewer, ' · ')) if (!joined.viewer.includes(eff)) lost.push('viewer: ' + eff);
  for (const eff of effects(hints.heatmap, ' · ')) if (!joined.heatmap.includes(eff)) lost.push('heatmap: ' + eff);
  for (const eff of effects(hints.legend, '；')) if (!joined.heatmap.includes(eff.replace(/[。]$/, ''))) lost.push('heatmap legend: ' + eff);
  log('hint effects', effects(hints.viewer, ' · ').length + effects(hints.heatmap, ' · ').length + effects(hints.legend, '；').length);
  assert.deepEqual(lost, []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (g) print: the overlay, its button and the pointer are never printed.

uiTest('print leaves out the overlay, its button and the pointer (g)', async () => {
  const { page, ctx, errors } = await openPage(VIEW);
  await waitReady(page);
  const display = (sel) => page.$eval(sel, (el) => getComputedStyle(el).display);
  await page.evaluate(() => LCMS.tour.hint.show());
  await page.waitForSelector('.tour-hint');
  await page.emulateMedia({ media: 'print' });
  assert.equal(await display('.tour-hint'), 'none');
  assert.equal(await display('#tour-open'), 'none');
  await page.emulateMedia({ media: 'screen' });
  assert.notEqual(await display('.tour-hint'), 'none');
  await openTour(page);
  assert.equal(await page.$('.tour-hint'), null, 'opening the overlay dismisses the pointer');
  await page.emulateMedia({ media: 'print' });
  assert.equal(await display('#tour'), 'none');
  assert.notEqual(await display('body'), 'none', 'the page itself is printed while the overlay is open');
  assert.notEqual(await display('#main'), 'none');
  await page.emulateMedia({ media: 'screen' });
  assert.notEqual(await display('#tour'), 'none');
  assert.notEqual(await display('#tour-open'), 'none');
  await closeTour(page);
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (h) pages without the module, and the one-time pointer.

uiTest('test pages without the overlay; the one-time pointer (h)', async () => {
  const ctx = await browser.newContext({ viewport: VIEW, deviceScaleFactor: 1 });
  for (const [file, fixture] of [['plots_harness.html', null], ['heatmap_harness.html', 'heatmap']]) {
    if (fixture && fixtureSkip(fixture)) { log('skipped', file, fixtureSkip(fixture)); continue; }
    if (fixture) ensureFixture(fixture);
    const page = await ctx.newPage();
    const problems = [];
    page.on('pageerror', (e) => problems.push(e.message));
    await page.goto(pathToFileURL(path.join(HERE, file)).href);
    await page.waitForFunction(() => window.HARNESS && window.HARNESS.ready, null, { timeout: 15000 });
    assert.equal(await page.evaluate(() => typeof (window.LCMS && window.LCMS.tour)), 'undefined', file);
    assert.deepEqual(problems.concat(await page.evaluate(() => window.HARNESS.errors || [])), [], file);
    await page.close();
  }
  await ctx.close();

  // ?mock=1: no pointer
  let o = await openPage(VIEW);
  await o.page.waitForTimeout(2200);
  assert.equal(await o.page.$('.tour-hint'), null);
  await o.ctx.close();

  // tourhint=1 with empty storage: the pointer under the button, once
  o = await openPage(VIEW, {}, '?mock=1&fast=1&tourhint=1');
  await o.page.waitForSelector('.tour-hint', { timeout: 6000 });
  assert.equal(await o.page.getAttribute('.tour-hint', 'role'), 'status');
  assert.match(await o.page.textContent('.tour-hint'), /操作说明/);
  const hb = await o.page.$eval('.tour-hint', (el) => el.getBoundingClientRect().toJSON());
  const bb = await o.page.$eval('#tour-open', (el) => el.getBoundingClientRect().toJSON());
  assert.ok(hb.top >= bb.bottom && hb.top - bb.bottom < 20, 'under the button');
  assert.equal(await o.page.evaluate(() => !!(document.activeElement && document.activeElement.closest('.tour-hint'))), false, 'the pointer takes no focus');
  await shot(o.page, 'hint');
  await o.page.click('.tour-hint-ok');
  await o.page.waitForSelector('.tour-hint', { state: 'detached' });
  assert.equal(await o.page.evaluate(() => localStorage.getItem('lcms.tour.hinted')), '1');
  await o.page.reload();
  await o.page.waitForFunction(() => window.LCMS && LCMS.tour && LCMS.ui.shell.current);
  await o.page.waitForTimeout(2200);
  assert.equal(await o.page.$('.tour-hint'), null, 'shown once');
  assert.deepEqual(o.errors, []);
  await o.ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (i) the page under the overlay: 「滚动到此处」 brings a target clear of the bar, the wheel scrolls
// the page (never a plot's own zoom), the list docks where it hides less and leaves what it covers
// to its rows, messages stay above the bar.

/** Open the list (if closed) and click 「滚动到此处」 on the row of `id`; wait for the layout. */
async function scrollToRow(page, id) {
  if (await page.evaluate(() => document.getElementById('tour-list').hidden)) await page.click('#tour .tour-list-toggle');
  const btn = '#tour-list .tour-li[data-tour-id="' + id + '"] .tour-li-scroll';
  await page.locator(btn).scrollIntoViewIfNeeded();
  await page.click(btn);
  await page.waitForTimeout(500);
  await frames(page);
}
const ringOf = (page, id) => page.evaluate((i) => {
  const el = document.querySelector('#tour .tour-ring[data-tour-id="' + CSS.escape(i) + '"]');
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return { x: r.left, y: r.top, w: r.width, h: r.height };
}, id);

uiTest('scroll to a target, the wheel over the overlay, the list beside the targets (i)', async () => {
  const { page, ctx, errors } = await openPage(VIEW);
  await waitReady(page);
  await toS1(page);
  const failures = [];
  const clearOfBar = async (id, where) => {
    const rep = await report(page);
    const st = stateOf(rep, id);
    if (!['shown', 'badge', 'overflow'].includes(st)) { failures.push(where + ': ' + id + ' is ' + st + ' after 「滚动到此处」'); return; }
    const g = await ringOf(page, id);
    const bar = (await rects(page)).bar;
    if (!g || g.y + g.h > bar.y + 1) failures.push(where + ': ' + id + ' still under the bar ' + JSON.stringify(g));
  };

  // the free viewer at 1366 x 768: the EIC bar starts under the overlay's bar
  await showTab(page, 'viewer');
  await page.evaluate(() => { for (const el of document.querySelectorAll('#pane-viewer *')) if (el.scrollTop) el.scrollTop = 0; });
  await openTour(page);
  log('viewer.eicbar', stateOf(await report(page), 'viewer.eicbar'));
  if (stateOf(await report(page), 'viewer.eicbar') === 'offscreen') {
    await scrollToRow(page, 'viewer.eicbar');
    await clearOfBar('viewer.eicbar', 'S1 viewer');
  }
  await closeTour(page);

  // the 2D map: the wheel over the overlay leaves the map's zoom alone
  await showTab(page, 'heatmap');
  await openTour(page);
  const t0 = await page.inputValue('#pane-heatmap [data-ctl="t0"]');
  const mb = await (await page.$('#pane-heatmap .hm-plot')).boundingBox();
  await page.mouse.move(mb.x + mb.width / 2, mb.y + mb.height / 2);
  await page.mouse.wheel(0, -300);
  await page.waitForTimeout(300);
  assert.equal(await page.inputValue('#pane-heatmap [data-ctl="t0"]'), t0, 'the map did not zoom');
  assert.equal(await page.evaluate(() => LCMS.tour.isOpen()), true);
  await closeTour(page);

  // 审阅: 「滚动到此处」 for the notes button, then the wheel scrolls the panel back
  await toS2(page);
  await showTab(page, 'review');
  await page.evaluate(() => { document.getElementById('review-panel').scrollTop = 0; });
  await openTour(page);
  log('review.notes', stateOf(await report(page), 'review.notes'));
  if (stateOf(await report(page), 'review.notes') === 'offscreen') {
    await scrollToRow(page, 'review.notes');
    await clearOfBar('review.notes', 'S2 review');
  }
  await page.evaluate(() => { const l = document.getElementById('tour-list'); if (!l.hidden) document.querySelector('#tour .tour-list-toggle').click(); });
  await frames(page);
  const panel = await (await page.$('#review-panel')).boundingBox();
  const top0 = await page.evaluate(() => document.getElementById('review-panel').scrollTop);
  await page.mouse.move(panel.x + panel.width / 2, panel.y + 60);
  await page.mouse.wheel(0, top0 > 100 ? -400 : 400);
  await page.waitForTimeout(400);
  await frames(page);
  const top1 = await page.evaluate(() => document.getElementById('review-panel').scrollTop);
  if (top1 === top0) failures.push('the wheel did not scroll the review panel');
  assert.equal(await page.evaluate(() => LCMS.tour.isOpen()), true, 'the wheel leaves the overlay open');
  await page.waitForTimeout(300);
  const chk = await page.evaluate(CHECK_TAB, 'review');
  for (const p of chk.problems) failures.push('after the wheel: ' + p);

  // the list opened by hand: no lit target mostly under it, no card under it, covered rows marked;
  // it docks on the side that hides less of the targets (a main working area's share three times)
  let covered = 0;
  for (const tab of ['process', 'review', 'results', 'viewer']) {
    await closeTour(page);
    await showTab(page, tab);
    await openTour(page);
    if (await page.evaluate(() => document.getElementById('tour-list').hidden)) await page.click('#tour .tour-list-toggle');
    await page.waitForTimeout(300);
    await frames(page);
    const g = await rects(page);
    const rep = await report(page);
    for (const r of g.rings) if (inter(r, g.list) > 0.5 * r.w * r.h + 1) failures.push(tab + ': ring of ' + r.id + ' mostly under the list');
    for (const c of g.cards.filter((x) => !x.peek)) if (inter(c, g.list) > 0) failures.push(tab + ': card of ' + c.id + ' under the list');
    for (const b of g.badges) if (inter(b, g.list) > 0) failures.push(tab + ': number of ' + b.id + ' under the list');
    const chk2 = await page.evaluate(CHECK_TAB, tab);
    for (const p of chk2.problems) failures.push(tab + ' with the list: ' + p);
    const side = await page.evaluate(() => {
      const l = document.getElementById('tour-list').getBoundingClientRect();
      const here = { x: l.left, y: l.top, w: l.width, h: l.height }, there = { ...here, x: innerWidth - l.right };
      const cut = (a, b) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
      const out = { here: 0, there: 0, main: [] };
      for (const e of LCMS.tour.report().entries.filter((x) => x.number)) {
        const v = LCMS.tour.resolve(e.id).visible;
        if (!v || !v.w || !v.h) continue;
        const k = LCMS.tourText.byId(e.id).priority ? 3 : 1;
        out.here += k * cut(v, here) / (v.w * v.h);
        out.there += k * cut(v, there) / (v.w * v.h);
        if (k > 1) out.main.push(e.id + ' ' + Math.round(100 * cut(v, here) / (v.w * v.h)) + ' %');
      }
      return out;
    });
    if (side.here > side.there + 0.1) failures.push(tab + ': the list hides ' + side.here.toFixed(2) + ' of the targets, ' + side.there.toFixed(2) + ' on the other side (' + side.main.join(', ') + ')');
    covered += rep.entries.filter((e) => e.state === 'covered').length;
    log(tab, 'list', JSON.stringify(g.list), 'covered', rep.entries.filter((e) => e.state === 'covered').map((e) => e.id).join(',') || '-');
    await shot(page, '1366_list_' + tab);
    // a message while the overlay is open: above the bar, beside the list
    await page.evaluate(() => LCMS.ui.toast('测试消息', 'info', 3000));
    await page.waitForTimeout(150);
    const t = await page.$eval('#toasts .toast:last-child', (el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; });
    const stack = await page.$eval('#toasts', (el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; });
    const pad = await page.$eval('#tour-list', (el) => parseFloat(getComputedStyle(el).paddingBottom));
    if (inter(t, g.bar) > 0) failures.push(tab + ': the message covers the bar');
    // over the list only where no spot is free (the lit targets tile the page): then inside its
    // foot, and its rows scroll clear of the messages
    if (inter(t, g.list) > 0) {
      const inside = stack.x >= g.list.x - 0.5 && stack.x + stack.w <= g.list.x + g.list.w + 0.5 &&
        stack.y >= g.list.y - 0.5 && stack.y + stack.h <= g.list.y + g.list.h + 0.5;
      if (!inside) failures.push(tab + ': the message covers the list and reaches out of it');
      if (pad < stack.h) failures.push(tab + ': the list rows do not scroll clear of the message (' + pad + ' < ' + stack.h + ')');
      log(tab, 'message over the list foot', JSON.stringify(stack));
    }
    // and clear of the lit targets, the cards and the numbers (where the list does not hide them)
    const seen = (r) => inter(t, r) - inter(t, clip(r, g.list));
    for (const r of g.rings) if (seen(r) > 0) failures.push(tab + ': the message covers the ring of ' + r.id);
    for (const c of g.cards.filter((x) => !x.peek)) if (inter(t, c) > 0) failures.push(tab + ': the message covers the card of ' + c.id);
    for (const b of g.badges) if (inter(t, b) > 0) failures.push(tab + ': the message covers the number of ' + b.id);
  }

  // the 2D map in neutral mass: the toolbar wraps and the two export buttons end up on two rows;
  // one ring each, none around other targets
  await closeTour(page);
  await showTab(page, 'heatmap');
  await page.evaluate(() => {
    const k = document.querySelector('#pane-heatmap [data-ctl="kind"]');
    k.value = k.options[k.options.length - 1].value;
    k.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await page.waitForTimeout(800);
  await openTour(page);
  const ex = await page.evaluate(() => {
    const box = (el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; };
    const mine = Array.from(document.querySelectorAll('#tour .tour-ring[data-tour-id="heatmap.export"]')).map(box);
    const els = LCMS.tour.resolve('heatmap.export').els.map(box);
    const around = [];
    for (const r of document.querySelectorAll('#tour .tour-ring:not([data-tour-id="heatmap.export"])')) {
      const o = box(r);
      if (mine.some((m) => o.x >= m.x - 1 && o.y >= m.y - 1 && o.x + o.w <= m.x + m.w + 1 && o.y + o.h <= m.y + m.h + 1)) around.push(r.getAttribute('data-tour-id'));
    }
    return { rows: new Set(els.map((b) => Math.round(b.y))).size, rings: mine.length, around };
  });
  log('heatmap.export in neutral mass', JSON.stringify(ex));
  if (ex.rows > 1 && ex.rings < 2) failures.push('heatmap.export: one ring over ' + ex.rows + ' rows');
  if (ex.around.length) failures.push('heatmap.export: its ring is around ' + ex.around.join(', '));
  for (const p of (await page.evaluate(CHECK_TAB, 'heatmap')).problems) failures.push('heatmap in neutral mass: ' + p);
  assert.ok(covered > 0, 'some target is under the open list');
  assert.deepEqual(failures, []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (j) keyboard and screen readers: numbers without a full card take the focus and show the card;
// the bar comes first in reading order; a click on a card keeps the focus; the tab change is
// announced; a key held since before opening is released to the page; closing leaves nothing.

uiTest('numbers in the Tab order, reading order, focus, announcements, held keys, closing (j)', async () => {
  const { page, ctx, errors } = await openPage(WIDE);
  await waitReady(page);
  await toS1(page);
  await showTab(page, 'process');
  await openTour(page);

  // reading order and description
  const order = await page.evaluate(() => {
    const t = document.getElementById('tour-title'), c = document.querySelector('#tour .tour-card');
    const d = document.getElementById(document.getElementById('tour').getAttribute('aria-describedby') || '');
    return { before: !!(c && (t.compareDocumentPosition(c) & Node.DOCUMENT_POSITION_FOLLOWING)), desc: d ? d.textContent : '' };
  });
  assert.ok(order.before, 'the title comes before the cards');
  assert.match(order.desc, /已标出/);
  const nums = await page.evaluate(() => {
    const rep = LCMS.tour.report();
    return Array.from(document.querySelectorAll('#tour .tour-card:not(.is-peek)')).map((c) => rep.entries.find((e) => e.id === c.getAttribute('data-tour-id')).number);
  });
  assert.ok(nums.length > 2, 'cards drawn');
  assert.deepEqual(nums, [...nums].sort((a, b) => a - b), 'the cards in the order of their numbers');

  // a 'badge' entry: its number is in the Tab order and shows the card when focused
  const id = 'process.runinfo';
  assert.equal(stateOf(await report(page), id), 'badge');
  let found = false;
  for (let i = 0; i < 60 && !found; i++) {
    await page.keyboard.press('Tab');
    found = await page.evaluate((x) => { const a = document.activeElement; return !!(a && a.classList.contains('tour-badge') && a.getAttribute('data-tour-id') === x); }, id);
  }
  assert.ok(found, 'Tab reaches the number of ' + id);
  await page.waitForSelector('#tour .tour-card.is-peek[data-tour-id="' + id + '"]');
  // its card is placed like the others: clear of them and of the focused number
  const pk = await page.evaluate(() => {
    const box = (el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; };
    return { peek: box(document.querySelector('#tour .tour-card.is-peek')), badge: box(document.activeElement),
             cards: Array.from(document.querySelectorAll('#tour .tour-card:not(.is-peek)')).map((c) => ({ id: c.getAttribute('data-tour-id'), ...box(c) })) };
  });
  assert.equal(inter(pk.peek, pk.badge), 0, 'the card of a focused number leaves the number clear');
  assert.deepEqual(pk.cards.filter((c) => inter(pk.peek, c) > 0).map((c) => c.id), [], 'the card of a focused number covers no other card');
  const sr = await page.evaluate(() => { const a = document.activeElement; const d = document.getElementById(a.getAttribute('aria-describedby') || ''); return d ? d.textContent : ''; });
  assert.match(sr, /数据概况/);

  // a click on a card's text keeps the focus in the overlay (the title of a card clear of the peek)
  const card = (await page.evaluateHandle(() => {
    const p = document.querySelector('#tour .tour-card.is-peek').getBoundingClientRect();
    const clear = (r) => r.right < p.left || r.left > p.right || r.bottom < p.top || r.top > p.bottom;
    return [...document.querySelectorAll('#tour .tour-card:not(.is-peek) .tour-card-title')].find((t) => clear(t.getBoundingClientRect())) || null;
  })).asElement();
  assert.ok(card, 'a card title clear of the peek');
  await card.click();
  assert.ok(await focusIn(page), 'focus stays in the overlay after a click on a card');

  // the tab change is announced
  await page.keyboard.press('Alt+2');
  await page.waitForFunction(() => LCMS.tour.current() === 'results');
  await page.waitForFunction(() => /已切换到「结果」页/.test(document.querySelector('#tour [aria-live]').textContent), null, { timeout: 2000 });
  await closeTour(page);

  // closing leaves no rings, cards or numbers behind; the report still answers
  const left = await page.evaluate(() => document.querySelectorAll('#tour .tour-ring, #tour .tour-card, #tour .tour-badge, #tour line, #tour polyline').length);
  assert.equal(left, 0);
  assert.equal((await report(page)).open, false);

  // Space held over the 2D map before opening: its release reaches the map, a drag zooms after
  await showTab(page, 'heatmap');
  const mb = await (await page.$('#pane-heatmap .hm-plot canvas')).boundingBox();
  await page.mouse.move(mb.x + mb.width / 2, mb.y + mb.height / 2);
  await page.keyboard.down('Space');
  await page.keyboard.press('F1');
  await page.waitForSelector('#tour:not([hidden])');
  await page.keyboard.up('Space');
  await page.keyboard.press('Escape');
  await page.waitForSelector('#tour', { state: 'hidden' });
  await page.mouse.move(mb.x + mb.width * 0.3, mb.y + mb.height * 0.3);
  await page.mouse.down();
  await page.mouse.move(mb.x + mb.width * 0.5, mb.y + mb.height * 0.5, { steps: 4 });
  assert.equal(await page.$$eval('#pane-heatmap .hm-panning', (x) => x.length), 0, 'a left drag after the release does not pan');
  await page.mouse.up();

  // the one-time pointer: a click elsewhere dismisses it
  await page.evaluate(() => LCMS.tour.hint.show());
  await page.waitForSelector('.tour-hint');
  await page.mouse.click(10, 300);
  await page.waitForSelector('.tour-hint', { state: 'detached' });
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (k) the narrow layout: 「滚动到此处」 brings a target out from under the list (the list closes,
// the number takes the focus and shows its card); a target that no scrolling brings into view in
// this window is marked so in its row.

uiTest('narrow: 「滚动到此处」 clears the target of the list, a target out of reach is marked (k)', async () => {
  const { page, ctx, errors } = await openPage(NARROW);
  await waitReady(page);
  await toS1(page);
  await showTab(page, 'viewer');
  await page.evaluate(() => { for (const el of document.querySelectorAll('#pane-viewer *')) if (el.scrollTop) el.scrollTop = 0; });
  await openTour(page);
  const id = 'viewer.eicbar';
  assert.equal(stateOf(await report(page), id), 'offscreen');
  await scrollToRow(page, id);
  await page.waitForTimeout(300);
  const o = await page.evaluate((i) => {
    const l = document.getElementById('tour-list');
    const top = (l.hidden ? document.querySelector('#tour .tour-bar') : l).getBoundingClientRect().top;
    const ring = document.querySelector('#tour .tour-ring[data-tour-id="' + i + '"]');
    const r = ring ? ring.getBoundingClientRect() : null;
    const a = document.activeElement;
    return { open: !l.hidden, clear: r ? Math.max(0, Math.min(r.bottom, top) - r.top) / r.height : 0,
             focus: a && a.classList.contains('tour-badge') ? a.getAttribute('data-tour-id') : (a ? a.className : ''),
             peek: !!document.querySelector('#tour .tour-card.is-peek[data-tour-id="' + i + '"]') };
  }, id);
  log('narrow, 「滚动到此处」', id, JSON.stringify(o));
  assert.ok(o.clear > 0.5, id + ' clear of the list and the bar');
  if (!o.open) {
    assert.equal(o.focus, id, 'the list closed, the number has the focus');
    assert.ok(o.peek, 'and shows its card');
  }
  await closeTour(page);
  assert.deepEqual(errors, []);
  await ctx.close();

  // 390 px wide: the article of 说明 is too small in view for any scrolling to bring it in
  const p2 = await openPage({ width: 390, height: 844 });
  await waitReady(p2.page);
  await showTab(p2.page, 'docs');
  await openTour(p2.page);
  const art = 'docs.article';
  assert.equal(stateOf(await report(p2.page), art), 'offscreen');
  await scrollToRow(p2.page, art);
  await p2.page.waitForTimeout(600);
  await frames(p2.page);
  const mark = await p2.page.evaluate((i) => {
    const m = document.querySelector('#tour-list .tour-li[data-tour-id="' + i + '"] .tour-li-mark');
    return m ? m.textContent : '';
  }, art);
  log('390, 「滚动到此处」', art, stateOf(await report(p2.page), art), mark);
  if (stateOf(await report(p2.page), art) === 'offscreen') assert.match(mark, /滚动也看不到/, 'the row says no scrolling brings it into view');
  assert.deepEqual(p2.errors, []);
  await p2.ctx.close();
});
