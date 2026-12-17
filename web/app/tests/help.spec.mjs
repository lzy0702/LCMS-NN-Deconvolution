// Tests of the option help (ui/helppanel.js: the "?" of every option and the side panel it opens;
// ui/helptext.js and the settings rows: the texts) in headless Chromium on file://, with the
// development stand-in for the engine (?mock=1: src/mock_api.js and tests/fixtures/mock_data.js).
//
//   node --test web/app/tests/help.spec.mjs
//
// The page is assembled as in ui.spec.mjs (makeSite is copied here: importing ui.spec would run
// its tests). tests/fixtures/mock_data.js is made when missing (fixtures/ensure_fixtures.mjs); with
// LCMS_FIXTURES=skip and the file missing every test here is skipped and says so.
//
// Environment: PLAYWRIGHT_MODULE, UI_WORK_DIR, UI_KEEP as in ui.spec.mjs; UI_SHOTS: folder for
// screenshots of the panel (docked at 1600 x 900, over the page at 800 x 700, both themes).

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

function log(...a) { console.log('#', ...a); }

function uiTest(name, opts, fn) {
  if (typeof opts === 'function') { fn = opts; opts = {}; }
  return test(name, NO_FIXTURE ? { ...opts, skip: NO_FIXTURE } : opts, fn);
}

/** The built folder's layout, assembled from the sources (as ui.spec.mjs). Returns the folder. */
function makeSite(workDir = process.env.UI_WORK_DIR || os.tmpdir()) {
  fs.mkdirSync(workDir, { recursive: true });
  const dir = fs.mkdtempSync(path.join(workDir, 'lcms-help-'));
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
async function openPage(view = VIEW, opts = {}) {
  const ctx = await browser.newContext({ viewport: view, locale: 'zh-CN', deviceScaleFactor: 1, ...opts });
  const page = await ctx.newPage();
  const errors = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text() + ' @ ' + JSON.stringify(m.location())); });
  page.on('pageerror', (e) => errors.push('pageerror: ' + (e.stack || e.message)));
  await page.goto(url + '?mock=1&fast=1');
  await page.waitForFunction(() => window.LCMS && LCMS.ui && LCMS.ui.shell && LCMS.ui.shell.current && LCMS.help);
  return { page, ctx, errors };
}

async function waitReady(page) {
  await page.waitForFunction(() => LCMS.ui.process.state.engine === 'ready' && document.querySelectorAll('#method-select option').length > 0);
  await page.waitForFunction(() => !LCMS.ui.process.state.settingsLoading && document.querySelectorAll('#settings-root .set-row').length > 0);
}

/** Process the stand-in run and select its largest species; returns the species ids by area. */
async function processRun(page, name = 'demo_oligo.mzML') {
  await waitReady(page);
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  await page.setInputFiles('#file-run', { name, mimeType: 'application/xml', buffer: Buffer.from('<mzML/> stand-in ' + name) });
  await page.waitForSelector('#run-info-card');
  await page.waitForFunction(() => !document.getElementById('btn-process').disabled);
  await page.click('#btn-process');
  await page.waitForFunction(() => LCMS.store.bundle && LCMS.ui.shell.current === 'results', null, { timeout: 20000 });
  await page.waitForSelector('#species-table tbody tr[data-sid]');
  const sids = await page.evaluate(() => Object.values(LCMS.store.bundle.species).sort((a, b) => (b.area || 0) - (a.area || 0)).map((s) => s.id));
  await page.evaluate((id) => LCMS.bus.emit('species:select', { species_id: id }), sids[0]);
  return sids;
}

async function shot(page, name) {
  if (!SHOTS) return;
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(SHOTS, 'help_' + name + '.png') });
}

const panelOpen = (page) => page.waitForSelector('#help-panel:not([hidden])');
const panelClosed = (page) => page.waitForSelector('#help-panel', { state: 'hidden' });
// rows as a paper's supporting table prints them (the footnote says what * marks), as theme.spec.mjs
const SI_TABLE = `Name Sequence (5'→3') Avg. MW (Da)
FLP GalNAc dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC 6793.98
NC dG dMeC dA dT dT dMeC dT dA dA dT dA dG dMeC dA dG dMeC 5162.25
8-mer oC fA oA *oG *oU *fC *fG *dT 2,601.80
* PO linkage; all other linkages are phosphorothioate (PS).`;

const activeHelp = (page) => page.evaluate(() => {
  const a = document.activeElement;
  return { help: a && a.getAttribute('data-help'), inPanel: !!(a && a.closest('#help-panel')), id: a && a.id };
});

// ------------------------------------------------------------------------------------------------
// (a) coverage: every option shown on a tab has its "?", every text is complete.

/** Controls of each tab and the "?" that explains them: [selector, help id, scope]. A visible
 *  control matching the selector needs the "?" with that id visible in the same tab (inside the
 *  control's closest `scope` element when one is given). */
const OPTIONS = {
  topbar: [
    ['#theme-select', 'theme-select'],
  ],
  process: [
    ['#btn-choose-run, #file-run', 'file-run'],
    ['.file-pick:has(#file-uv) button, #file-uv', 'file-uv'],
    ['.file-pick:has(#file-alias) button, #file-alias', 'file-alias'],
    ['#assume-polarity', 'assume-polarity'],
    ['#method-select', 'method-select'],
    ['#set-show-advanced', 'set-show-advanced'],
    // the sample information editor (ui/sample.js); the first selector an element matches counts
    ['#sample-kind, #sample-name, #sample-root > .row:first-child > button', 'sample:kind'],
    ['#sample-formula', 'sample:formula'],
    ['#sample-backbone', 'sample:backbone'],
    ['#sample-5p, #sample-3p, #sample-5p-new, #sample-3p-new', 'sample:ends'],
    ['#sample-linkage, #sample-to-starpo', 'sample:linkage'],
    ['#sample-bases input', 'sample:composition'],
    ['#sample-ps', 'sample:ps'],
    ['#sample-comp-other', 'sample:comp-other'],
    ['.eg-implied', 'sample:eg-implied', '.eg-row'],
    ['#sample-conjugates :is(input, select, button), #sample-cj-add', 'sample:conjugates', '.cj-field'],
    ['.eg-row :is(input, select, button), #sample-eg-add', 'sample:endgroups', '.eg-bound, .eg-field'],
    ['#sample-paste-convsel, #sample-paste-kind', 'sample:paste-reading', '#sample-paste'],
    ['#sample-paste > summary, #sample-paste-text, #sample-paste-parse, .paste-use, .paste-notes > summary', 'sample:paste', '.paste-head'],
    ['#sample-sequence[aria-label="序列 5′→3′"], #sample-seqpreview :is(button, summary), .eg-define', 'sample:sequence'],
    ['#sample-sequence[aria-label="序列 N→C"]', 'sample:peptide-sequence'],
    ['#sample-nterm, #sample-cterm', 'sample:peptide-ends'],
    ['#sample-ss', 'sample:disulfides'],
    ['#sample-chains :is(input, textarea, button), #sample-chain-add', 'sample:chains', '.ch-field'],
    ['#sample-glycostate, #sample-glycan', 'sample:glycan'],
    ['#sample-glycans > summary, #sample-glycans input', 'sample:glycan-list', '.paste-head'],
    ['#sample-payload > summary, #sample-payload :is(input, select)', 'sample:payload', '.paste-head'],
    ['#sample-synthesis', 'sample:synthesis'],
    ['#sample-pg > summary, #sample-pg input', 'sample:protecting-groups', '#sample-pg'],
    ['#sample-transformations', 'sample:transformations'],
    ['#sample-smg > summary, #sample-smg input', 'sample:sm-groups', '#sample-smg'],
    ['#sample-aa input', 'sample:aa-composition'],
    ['#sample-mass, #sample-masskind', 'sample:mass'],
    ['#sample-extra', 'sample:extra'],
    ['#sample-refmass, #sample-refkind', 'sample:refmass'],
    ['#sample-tol, #sample-tolunit', 'sample:tol'],
    ['#rc-mode button, #rc-polarity, #rc-uv-channel', 'runchrom'],
    ['#rc-uv-time button', 'runchrom-align'],
    ['#rc-win-start, #rc-win-end, #rc-win-clear', 'runchrom-range'],
    ['#rc-pairs button', 'runchrom-pairs'],
    ['#runchrom-root :is([data-tool="save-image"], [data-tool="export-csv"], [data-tool="add-note"], [data-tool="zoom-back"], [data-tool="reset-zoom"])', 'plot:common', '.lp-plot'],
  ],
  results: [
    ['#basis-switch button', 'basis-switch'],
    ['#results-coverage .cov-body button', 'coverage', '#results-coverage'],
    ['#col-picker summary, #col-picker input, #col-picker button', 'col-picker'],
    ['#flt-text', 'flt-text'],
    ['#flt-minPct', 'flt-minPct'],
    ['#flt-rtMin, #flt-rtMax', 'flt-rt'],
    ['#flt-massMin, #flt-massMax', 'flt-mass'],
    ['#flt-polarity', 'flt-polarity'],
    ['#flt-level', 'flt-level'],
    ['#flt-verdict', 'flt-verdict'],
    ['#flt-hideForms', 'flt-hideForms'],
    ['#flt-onlyTarget', 'flt-onlyTarget'],
    ['#flt-hideRejected', 'flt-hideRejected'],
    ['#flt-insource', 'flt-insource'],
    ['#flt-batch', 'flt-batch'],
    ['#results-add-compare', 'cmp-add'],
    ['#run-judgements :is(.mark-note-btn, .mark-note-input)', 'mark-notes', '#run-judgements'],
  ],
  review: [
    ['#rl-unreviewed', 'rl-unreviewed'],
    ['#review-heatmap, #review-heatmap-kind', 'review-heatmap'],
    ['#verdict-confirmed, #verdict-rejected, #verdict-uncertain, #verdict-clear', 'review-verdict'],
    ['#review-auto', 'review-auto'],
    ['#include-null, #include-true, #include-false', 'review-include'],
    ['#review-comment', 'review-comment'],
    ['#review-add-note', 'review-notes'],
    ['.rv-chip', 'review:states-zoom'],
    ['[data-tool="uv-aligned"], [data-tool="uv-raw"]', 'plot:uv-align', '.lp-plot'],
    ['[data-tool="deconv-scale"]', 'plot:deconv-scale', '.lp-plot'],
    ['[data-tool^="tic-"]', 'plot:tic-mode', '.lp-plot'],
    ['[data-tool="pin-compare"]', 'review:pin-compare', '.lp-plot'],
    ['#review-judgements :is(.mark-note-btn, .mark-note-input)', 'mark-notes', '.help-target'],
    ['.states-table .mark-note-input', 'review-charge-verdicts', '.help-target'],
    // 手工计算 (ui/manual.js): the spectrum's 「选峰」 tool and the panel's three sections
    ['[data-tool="manual-pick"]', 'manual:pick', '.lp-plot'],
    ['details.manual [data-tour="manual-pick"] :is(button, input, select)', 'manual:pick', '.manual-sec'],
    ['details.manual [data-tour="manual-check"] :is(button, input, select)', 'manual:check', '.manual-sec'],
    ['details.manual [data-tour="manual-records"] :is(button, input, select, textarea)', 'manual:records', '.manual-sec'],
    ['[data-tool="save-image"], [data-tool="export-csv"], [data-tool="add-note"], [data-tool="zoom-back"], [data-tool="reset-zoom"]', 'plot:common', '.lp-plot'],
  ],
  viewer: [
    ['[data-ctl="polarity"]', 'viewer:polarity'],
    ['[data-ctl="show-tic"], [data-ctl="show-bpc"], [data-ctl="show-uv"]', 'viewer:traces'],
    ['[data-ctl="species-overlay"]', 'viewer:species-overlay'],
    ['[data-ctl="tic-exclude-peak"]', 'viewer:tic-exclude-peak'],
    ['[data-ctl^="eic-"]', 'viewer:eic'],
    ['[data-tool="pin"]', 'viewer:pin', '.lp-plot'],
    ['[data-tool^="y-"]', 'viewer:spectrum-y', '.lp-plot'],
    ['[data-tool="peak-labels"]', 'viewer:peak-labels', '.lp-plot'],
    ['[data-tool="bg-pick"], [data-tool="bg-clear"]', 'viewer:background', '.lp-plot'],
    ['[data-tool="pin-remove"], [data-tool="pin-switch-eic"]', 'viewer:pins', '.lp-plot'],
    ['[data-ctl="pin-show"], [data-ctl="pin-remove"], [data-ctl="pins-clear"], [data-ctl="pin-compact"]', 'viewer:pins', '.vw-pins'],
    ['[data-ctl="pin-link"]', 'viewer:pin-link'],
    ['[data-ctl="pin-ymode"]', 'viewer:spectrum-y'],
    ['[data-ctl="pins-export"]', 'viewer:pins-export'],
    // 手工计算 (ui/manual.js): the spectrum's 「选峰」 tool and the panel's three sections
    ['[data-tool="manual-pick"]', 'manual:pick', '.lp-plot'],
    ['details.manual [data-tour="manual-pick"] :is(button, input, select)', 'manual:pick', '.manual-sec'],
    ['details.manual [data-tour="manual-check"] :is(button, input, select)', 'manual:check', '.manual-sec'],
    ['details.manual [data-tour="manual-records"] :is(button, input, select, textarea)', 'manual:records', '.manual-sec'],
    ['[data-tool="uv-aligned"], [data-tool="uv-raw"]', 'plot:uv-align', '.lp-plot'],
    ['[data-tool^="tic-"]', 'plot:tic-mode', '.lp-plot'],
    ['[data-tool="save-image"], [data-tool="export-csv"], [data-tool="add-note"], [data-tool="zoom-back"], [data-tool="reset-zoom"]', 'plot:common', '.lp-plot'],
  ],
  heatmap: [
    ['[data-ctl="kind"]', 'heatmap:kind'],
    ['[data-ctl="polarity"]', 'heatmap:polarity'],
    ['[data-ctl="yscale"] button', 'heatmap:yscale'],
    ['[data-ctl="iscale"] button', 'heatmap:iscale'],
    ['[data-ctl="ramp"] button', 'heatmap:ramp'],
    ['[data-ctl="marks"], [data-ctl="labels"]', 'heatmap:marks'],
    ['[data-ctl="adducts"]', 'heatmap:adducts'],
    ['[data-ctl="hide-excluded"]', 'heatmap:hide-excluded'],
    ['[data-ctl="zmin"], [data-ctl="zmax"], [data-ctl="single"]', 'heatmap:charge'],
    ['[data-ctl="save-image"], [data-ctl="export-csv"], .hm-menuwrap button', 'heatmap:export'],
    ['[data-ctl="floor"], [data-ctl="floor-slider"], [data-ctl="auto"]', 'heatmap:floor'],
    ['[data-ctl="ceiling"], [data-ctl="ceiling-slider"]', 'heatmap:ceiling'],
    ['[data-ctl="t0"], [data-ctl="t1"], [data-ctl="y0"], [data-ctl="y1"], [data-ctl="apply"], [data-ctl="back"], [data-ctl="reset"]', 'heatmap:range'],
    ['.hm-legend li input, .hm-legend li button', 'heatmap:legend'],
  ],
  export: [
    ['#exp-title', 'exp-title'],
    ['#exp-analyst', 'exp-analyst'],
    ['#exp-species', 'exp-species'],
    ['#exp-figures', 'exp-figures'],
    ['button[data-kind]', 'export-files'],
    ['#btn-save-review, #btn-load-review, #file-review', 'review-file'],
    ['#tpl-select, #tpl-edit, #tpl-new, #tpl-dup, #tpl-del, #tpl-import, #tpl-export, #file-template', 'exp-template'],
    // the report template editor, in the page's place while it is open
    ['#tpl-save, #tpl-cancel, #tpl-reset', 'tpl-editor'],
    ['#tpl-name, #tpl-title, #tpl-header, #tpl-footer', 'tpl-basic'],
    ['.tpl-field, #tpl-info input, #tpl-info button, #tpl-info-add', 'tpl-titleblock'],
    ['#tpl-intro, #tpl-closing, #tpl-signatures', 'tpl-text'],
    ['#tpl-numbering, #tpl-sections input, #tpl-sections button', 'tpl-sections'],
    ['#tpl-columns input, #tpl-columns button', 'tpl-columns'],
    ['.tpl-ph', 'tpl-placeholders'],
  ],
  compare: [
    ['#cmp-add', 'cmp-add'],
    ['#cmp-sets input, #cmp-sets button', 'cmp-sets'],
    ['#cmp-save, #cmp-load, #file-compare, #cmp-clear', 'cmp-file'],
    ['#cmp-ppm, #cmp-da, #cmp-rt', 'cmp-tol'],
    ['#cmp-view, #cmp-dpct, #cmp-dppm', 'cmp-view'],
    ['#cmp-csv', 'cmp-csv'],
    ['#cmp-table button', 'cmp-table'],
  ],
  docs: [],
};
OPTIONS.review.push(['#review-panel .help-target:has([data-help="review-charge-verdicts"]) button:not(.help-q)', 'review-charge-verdicts']);
OPTIONS.export.push(['.help-target:has([data-help="review-file"]) button:not(.help-q)', 'review-file']);

/** Every help id of the page's options outside the settings rows: the keys LCMS.helpText must
 *  have, and the "?" buttons the sweeps below must find. */
const HELP_IDS = [
  'assume-polarity', 'basis-switch', 'cmp-add', 'cmp-csv', 'cmp-file', 'cmp-overview', 'cmp-sets', 'cmp-settings', 'cmp-table',
  'cmp-tol', 'cmp-view', 'col-picker', 'coverage', 'exp-analyst', 'exp-figures', 'exp-species', 'exp-template', 'exp-title',
  'export-files', 'file-alias', 'file-run', 'file-uv', 'flt-batch', 'flt-hideForms', 'flt-hideRejected', 'flt-insource', 'flt-level', 'flt-mass',
  'flt-minPct', 'flt-onlyTarget', 'flt-polarity', 'flt-rt', 'flt-text', 'flt-verdict', 'heatmap:adducts',
  'heatmap:ceiling', 'heatmap:charge', 'heatmap:export', 'heatmap:floor', 'heatmap:hide-excluded', 'heatmap:iscale',
  'heatmap:kind', 'heatmap:legend', 'heatmap:marks', 'heatmap:polarity', 'heatmap:ramp', 'heatmap:range',
  'heatmap:yscale', 'manual:check', 'manual:pick', 'manual:records', 'mark-notes', 'method-select', 'plot:common', 'plot:deconv-scale', 'plot:tic-mode', 'plot:uv-align',
  'review-auto', 'review-charge-verdicts', 'review-comment', 'review-file', 'review-heatmap', 'review-include',
  'review-notes', 'review-verdict', 'review:pin-compare', 'review:states-zoom', 'rl-unreviewed', 'runchrom', 'runchrom-align',
  'runchrom-pairs', 'runchrom-range', 'sample:aa-composition',
  'sample:backbone', 'sample:comp-other', 'sample:composition', 'sample:conjugates', 'sample:disulfides', 'sample:eg-implied', 'sample:endgroups',
  'sample:ends', 'sample:extra', 'sample:formula', 'sample:kind', 'sample:linkage', 'sample:mass', 'sample:paste',
  'sample:paste-reading', 'sample:peptide-ends', 'sample:peptide-sequence', 'sample:protecting-groups',
  'sample:chains', 'sample:glycan', 'sample:glycan-list', 'sample:payload',
  'sample:ps', 'sample:refmass', 'sample:sequence', 'sample:sm-groups', 'sample:synthesis',
  'sample:tol', 'sample:transformations', 'set-show-advanced', 'theme-select', 'tpl-basic', 'tpl-columns', 'tpl-editor', 'tpl-placeholders',
  'tpl-sections', 'tpl-text', 'tpl-titleblock', 'viewer:background', 'viewer:eic', 'viewer:pin', 'viewer:pin-link', 'viewer:pins',
  'viewer:peak-labels', 'viewer:pins-export', 'viewer:polarity', 'viewer:species-overlay', 'viewer:spectrum-y', 'viewer:tic-exclude-peak',
  'viewer:traces',
];
/** Controls with no "?" of their own, and why. */
const ALLOW = {
  topbar: [['[role="tab"], [id^="tab-"]', 'navigation between the tabs'],
           ['#tour-open', 'opens the operation guide overlay (ui/tour.js)']],
  process: [
    ['#btn-process, #btn-cancel', 'plain actions'],
    ['#method-info summary', 'shows the method file; explained by method-select'],
    ['#set-search', 'search box of the settings'],
    ['.set-reset-all', 'plain action'],
    ['details.set-group > summary', 'group of settings rows'],
    ['#settings-root .set-row :is(input, select, textarea, button)', 'the row\'s own "?" (setting:<key>, checked apart)'],
    ['#sample-result summary', 'disclosures of the computed values (详细信息, 相关形式), explained by the sample "?" above them'],
    ['#runchrom-root .lp-menu *, #runchrom-root .lp-note *', 'menus and prompts of a plot, open only after a click'],
  ],
  results: [
    ['#flt-reset', 'plain action'],
    ['#run-judgements summary, details.warnings > summary, #peak-tables summary, #results-coverage > summary', 'disclosures of lists'],
    ['#results-polymer > summary, #results-polymer button.link', 'the polymer series list (shown only where series were found) and its row links'],
    ['#species-table *', 'rows of the result table'],
  ],
  review: [
    ['#review-prev, #review-next', 'plain actions (keys J / K)'],
    ['#review-list .rl-item, #review-list .rl-item *', 'the species list'],
    ['.lp-menu *, .lp-note *', 'menus and prompts of a plot, open only after a click'],
    ['details.manual > summary', 'opens the 手工计算 panel; each of its sections has its "?"'],
  ],
  viewer: [['.lp-menu *, .lp-note *', 'menus and prompts of a plot, open only after a click'],
           ['details.manual > summary', 'opens the 手工计算 panel; each of its sections has its "?"']],
  heatmap: [['.hm-menu *', 'menu of the save button, open only after a click']],
  export: [['#exp-refresh', 'plain action']],
  compare: [],
  docs: [['#pane-docs *', 'the 说明 tab is the documentation']],
};

/** In the page: the visible controls of `root` without their "?" (a list of descriptions). */
const SWEEP = ({ rootSel, options, allow }) => {
  const root = document.querySelector(rootSel);
  // checkVisibility(): the content of a closed <details> keeps its boxes, but is not shown
  const shown = (el) => {
    if (el.closest('[hidden]')) return false;
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && el.checkVisibility();
  };
  const desc = (el) => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
    (el.getAttribute('data-ctl') ? '[data-ctl=' + el.getAttribute('data-ctl') + ']' : '') +
    (el.getAttribute('data-tool') ? '[data-tool=' + el.getAttribute('data-tool') + ']' : '') +
    ' "' + (el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 24) + '"';
  const trigger = (help, scopeEl) => Array.from((scopeEl || root).querySelectorAll('[data-help]'))
    .some((b) => b.getAttribute('data-help') === help && shown(b));
  const missing = [];
  const ctl = Array.from(root.querySelectorAll('input, select, textarea, button, summary'))
    .filter((el) => (el.type === 'file' ? shown(el.closest('.file-pick') || el.parentElement) : shown(el)));
  for (const el of ctl) {
    if (el.hasAttribute('data-help')) continue;
    const opt = options.find(([sel]) => el.matches(sel));
    if (opt) {
      const scope = opt[2] ? el.closest(opt[2]) : null;
      if (!trigger(opt[1], scope)) missing.push(desc(el) + ': no visible "?" ' + opt[1]);
      continue;
    }
    if (allow.some(([sel]) => el.matches(sel))) continue;
    missing.push(desc(el) + ': no "?" and not listed');
  }
  const qs = Array.from(root.querySelectorAll('[data-help]')).filter(shown);
  // every "?" keeps its round 18 px (16 px in dense bars) whatever its container does to buttons
  for (const b of qs) {
    const r = b.getBoundingClientRect(), want = b.classList.contains('help-q-sm') ? 16 : 18;
    if (Math.abs(r.width - want) > 0.5 || Math.abs(r.height - want) > 0.5) {
      missing.push(desc(b) + ': "?" ' + b.getAttribute('data-help') + ' is ' + r.width.toFixed(1) + ' x ' + r.height.toFixed(1) + ' px');
    }
  }
  const helps = qs.map((b) => b.getAttribute('data-help'));
  return { controls: ctl.length, helps, missing };
};

uiTest('every option shown has its "?" and every explanation is complete (a)', async () => {
  const { page, ctx, errors } = await openPage(VIEW);
  const sids = await processRun(page);
  const failures = [];
  const seen = new Set();
  const tabs = ['process', 'results', 'review', 'viewer', 'heatmap', 'export', 'compare', 'docs'];
  for (const tab of tabs) {
    await page.evaluate((t) => LCMS.ui.shell.show(t), tab);
    if (tab === 'process') {
      // every settings group open and the advanced rows shown
      await page.evaluate(() => {
        const adv = document.getElementById('set-show-advanced');
        if (adv && !adv.checked) adv.click();
      });
      await page.waitForTimeout(200);
      await page.evaluate(() => document.querySelectorAll('#settings-root details.set-group').forEach((g) => { g.open = true; }));
    }
    if (tab === 'review') {
      await page.evaluate((id) => LCMS.bus.emit('species:select', { species_id: id }), sids[0]);
      await page.waitForSelector('#review-plots [data-plot="spectrum"] .u-over');
    }
    if (tab === 'viewer' || tab === 'heatmap') await page.waitForTimeout(600);
    if (tab === 'docs') await page.waitForSelector('#docs-article');
    const r = await page.evaluate(SWEEP, { rootSel: '#pane-' + tab, options: OPTIONS[tab], allow: ALLOW[tab] });
    log(tab, 'controls', r.controls, '"?"', r.helps.length, 'missing', r.missing.length);
    r.helps.forEach((x) => seen.add(x));
    for (const m of r.missing) failures.push(tab + ': ' + m);
  }
  const top = await page.evaluate(SWEEP, { rootSel: 'header.topbar', options: OPTIONS.topbar, allow: ALLOW.topbar });
  for (const m of top.missing) failures.push('topbar: ' + m);
  top.helps.forEach((x) => seen.add(x));

  // controls that only some runs or states show, brought out and swept again: the polarity
  // filter, a peak chosen on the viewer's spectrum, a pinned spectrum (its bar, chip and panel),
  // the map's polarity choice, the neutral-mass
  // map (adduct switch, charge range) and an ion left out of the TIC (the plots' TIC switch, the
  // map's 隐藏已排除的离子)
  const sweepAgain = async (tab, what) => {
    const r = await page.evaluate(SWEEP, { rootSel: '#pane-' + tab, options: OPTIONS[tab], allow: ALLOW[tab] });
    log(tab, '(' + what + ')', 'controls', r.controls, '"?"', r.helps.length, 'missing', r.missing.length);
    r.helps.forEach((x) => seen.add(x));
    for (const m of r.missing) failures.push(tab + ' (' + what + '): ' + m);
  };
  // 结果对比 with two results saved (the second a copy under another name): every card and control
  await page.evaluate(() => {
    LCMS.ui.compare.addCurrent();
    const s = JSON.parse(JSON.stringify(LCMS.ui.compare.sets()[0]));
    s.id = 'copy'; s.key = 'copy'; s.name = 'copy';
    LCMS.ui.compare.importData({ schema: 'lcmsdeconv.web.compare/1', sets: [s] });
    LCMS.ui.shell.show('compare');
  });
  await page.waitForSelector('#cmp-table button.cmp-open');
  await sweepAgain('compare', 'two results');
  // the report template editor in the export page's place, with a row of its own in the title block
  await page.evaluate(() => { LCMS.ui.shell.show('export'); LCMS.ui.reportTemplate.openEditor(null, '新模板'); });
  await page.click('#tpl-info-add');
  await page.waitForSelector('#tpl-info .tpl-info-label');
  await sweepAgain('export', 'the template editor');
  await page.evaluate(() => LCMS.ui.reportTemplate.closeEditor(true));
  await page.evaluate(() => { LCMS.ui.shell.show('results'); LCMS.store.setFilters({ polarity: 'negative' }); });
  await page.waitForSelector('#flt-polarity');
  await sweepAgain('results', 'polarity filter');
  await page.evaluate(() => LCMS.store.setFilters({ polarity: 'all' }));
  // 谱图解释率 open: its tables, the species buttons and its "?"
  await page.evaluate(() => { document.getElementById('results-coverage').open = true; });
  await page.waitForSelector('#results-coverage .cov-body button.link', { state: 'visible' });
  await sweepAgain('results', 'the spectrum coverage open');
  await page.evaluate(() => { document.getElementById('results-coverage').open = false; });
  await page.evaluate(() => LCMS.ui.shell.show('viewer'));
  await page.evaluate(() => LCMS.ui.viewer.setPick(600.5));
  await page.waitForSelector('#viewer-root [data-ctl="tic-exclude-peak"]', { state: 'visible' });
  await sweepAgain('viewer', 'a chosen peak');
  await page.evaluate(() => LCMS.ui.viewer.pin());
  await page.waitForSelector('#viewer-root [data-plot="spectrum-pin"] [data-tool="pin-remove"]');
  await page.waitForSelector('#viewer-root [data-ctl="pins"] [data-ctl="pin-show"]', { state: 'visible' });
  await sweepAgain('viewer', 'a pinned spectrum');
  // the stand-in run has one polarity, and its result no adduct mass shifts (adduct_shifts): both
  // given here, so that the map shows its polarity choice and 显示加合物形式
  await page.evaluate(() => {
    const b = LCMS.store.bundle;
    for (const r of [b.run, LCMS.store.runInfo]) if (r) r.polarities = ['negative', 'positive'];
    b.adduct_shifts = { Na: 21.98194 };
    LCMS.ui.shell.show('heatmap');
  });
  await page.selectOption('#pane-heatmap [data-ctl="kind"]', 'neutral');
  await page.waitForTimeout(800);
  await sweepAgain('heatmap', 'neutral mass');
  await page.evaluate(() => LCMS.ui.settings.addTicExclude([{ mz: 600.5, tol: 0.05, tol_unit: 'Da', polarity: 'negative',
    charge: 1, isotopes: 1, label: 'm/z 600.5000' }], {}));
  await page.waitForTimeout(400);
  await sweepAgain('heatmap', 'an ion left out of the TIC');
  await page.evaluate((id) => { LCMS.ui.shell.show('review'); LCMS.bus.emit('species:select', { species_id: id }); }, sids[0]);
  await page.waitForSelector('#review-plots [data-tool="tic-all"]');
  await sweepAgain('review', 'an ion left out of the TIC');
  await page.evaluate(() => LCMS.ui.shell.show('viewer'));
  await page.waitForSelector('#viewer-root [data-tool="tic-all"]');
  await sweepAgain('viewer', 'an ion left out of the TIC');
  // 手工计算 open on the free viewer and on 审阅: pick mode on, the peaks of the spectrum's range
  // picked (their table), a mass checked (its rows) and one row judged (a record, with its own
  // buttons and note)
  const manualAgain = async (tab) => {
    await page.evaluate((t) => {
      LCMS.ui.shell.show(t);
      document.getElementById('manual-' + t).open = true;
      const s = LCMS.ui.manual._hosts[t];
      if (!s.picking) LCMS.ui.manual.api(t).setPicking(true);
      const p = s.host.plot();
      const r = p.getXRange();
      LCMS.ui.manual.box(t, r[0], r[1], null, p, null);
    }, tab);
    await page.waitForSelector('#manual-peaks-' + tab);
    await page.fill('#manual-mass-' + tab, '1200');
    await page.fill('#manual-z-' + tab, '1-2');
    await page.click('#manual-check-go-' + tab);
    await page.click('#manual-check-' + tab + ' tr[data-z="2"] button[data-status="found"]');
    await page.waitForSelector('#manual-records-' + tab + ' tbody tr');
    await sweepAgain(tab, 'the manual panel');
    await page.evaluate((t) => { LCMS.ui.manual.api(t).setPicking(false); document.getElementById('manual-' + t).open = false; }, tab);
  };
  await manualAgain('viewer');
  await page.evaluate((id) => { LCMS.ui.shell.show('review'); LCMS.bus.emit('species:select', { species_id: id }); }, sids[0]);
  await page.waitForSelector('#review-plots [data-plot="spectrum"] .u-over');
  await manualAgain('review');
  // the sample information editor: each kind, and what only some input shows (an end's own
  // definition row, a row for a word of the sequence, the switch to * = PO, the sequence's
  // reading and its legend, an unknown word, rows read from a pasted table)
  const sampleAgain = async (what, spec, waits) => {
    await page.evaluate((s) => { LCMS.ui.shell.show('process'); LCMS.store.setSample(s); }, spec);
    for (const w of waits) await page.waitForSelector(w);
    await sweepAgain('process', 'sample: ' + what);
  };
  await sampleAgain('formula, computed', { kind: 'formula', formula: 'C10H13N5O4', reference_mass: 267.24 },
    ['#sample-average', '#sample-refcmp']);
  await sampleAgain('nucleic acid sequence', {
    kind: 'oligo_sequence', sequence: 'dA*dC dG dT dA dC dG dT', backbone: 'dna', five_prime: 'Mod5',
    end_groups: { Mod5: { smiles: '*P(=O)(O)OCCCCCCN' }, X1: { mass: 100.5, mass_kind: 'mono' } },
  }, ['#sample-seqchips .sq-chip', '#sample-to-starpo', '.eg-bound .eg-row', '#sample-endgroups .eg-row', 'details.sq-legend-box', '.eg-kind']);
  await sampleAgain('an unknown word at the 5′ end', { kind: 'oligo_sequence', sequence: 'GalNAc dG dX dA', backbone: 'dna' },
    ['#sample-seqpreview button.sq-unknown', '.eg-define']);
  await sampleAgain('* = PO', { kind: 'oligo_sequence', sequence: 'A*CGTACGT', linkage_convention: 'star_po' }, ['#sample-ps-note']);
  await page.evaluate(() => LCMS.store.setSample(null));
  await page.click('#sample-paste > summary');
  await page.fill('#sample-paste-text', SI_TABLE);
  await page.click('#sample-paste-parse');
  await page.waitForSelector('#sample-paste-rows .paste-use');
  await page.click('#sample-paste-rows .paste-use[data-i="0"]');
  await page.waitForSelector('#sample-paste-rows tr.used');
  await page.waitForSelector('.eg-implied');
  await sweepAgain('process', 'sample: rows read from a pasted table');
  await sampleAgain('nucleic acid composition', { kind: 'oligo_composition', backbone: 'rna', composition: { A: 2, C: 2, G: 2, U: 2, mA: 1 }, ps_count: 3 },
    ['#sample-bases', '#sample-comp-other']);
  await sampleAgain('nucleic acid composition with end groups (an end\'s own row and the list)', {
    kind: 'oligo_composition', backbone: 'dna', composition: { A: 2, C: 2, G: 2, T: 2 }, five_prime: 'Mod5',
    end_groups: { Mod5: { smiles: '*P(=O)(O)OCCCCCCN' }, X1: { mass: 100.5, mass_kind: 'mono' } },
  }, ['#sample-bases', '.eg-bound .eg-row', '#sample-endgroups .eg-row', '#sample-eg-add']);
  await sampleAgain('peptide sequence', { kind: 'peptide_sequence', sequence: 'GIVEQCCTSICSLYQLENYCN', disulfides: 1, n_term: 'acetyl',
    conjugates: [{ id: 'aeea', count: 2 }] },
  ['#sample-nterm', 'textarea[aria-label="序列 N→C"]', '#sample-conjugates .eg-row', '#sample-cj-add']);
  await sampleAgain('amino acid composition', { kind: 'peptide_composition', composition: { G: 2, A: 1, C: 2 } }, ['#sample-aa']);
  await sampleAgain('protein: chains, glycoforms and an ADC payload', {
    kind: 'protein', name: 'ADC',
    chains: [{ name: '重链', sequence: 'EVQLVESGGGLVQPGGSLRK', copies: 2, glycan_sites: 1 },
      { name: '轻链', sequence: 'DIQMTQSPSSLSASVGDRVC', copies: 2 }],
    disulfides: 2, payload: { formula: 'C47H62N4O13S', attach: 'cys', max_dar: 4 },
  }, ['#sample-chains .ch-row', '#sample-glycan', '#sample-glycans', '#sample-payload-value']);
  await page.evaluate(() => { document.getElementById('sample-glycans').open = true; });
  await page.waitForSelector('#sample-glycans input');
  await sweepAgain('process', 'sample: the glycoform box open');
  await sampleAgain('expected mass', { kind: 'mass', mass: 7012.35, mass_kind: 'mono' }, ['#sample-mass']);
  // every option's "?" was found
  const unseen = HELP_IDS.filter((x) => !seen.has(x));
  for (const x of unseen) failures.push(x + ': no "?" found on any tab');

  // every settings row (advanced ones shown) carries the "?" of its key
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  const rows = await page.evaluate(() => Array.from(document.querySelectorAll('#settings-root .set-row')).map((r) => {
    const key = r.getAttribute('data-key');
    const q = r.querySelector('[data-help]');
    return { key, help: q && q.getAttribute('data-help'), n: r.querySelectorAll('[data-help]').length };
  }));
  assert.ok(rows.length > 40, 'settings rows shown: ' + rows.length);
  for (const r of rows) {
    if (r.help !== 'setting:' + r.key || r.n !== 1) failures.push(`settings row ${r.key}: "?" ${r.help} (${r.n})`);
  }
  assert.equal(await page.locator('.set-help').count(), 0, 'no inline help boxes left');

  // the texts: every "?" shown names an entry; every entry is complete, its links exist, and it
  // reads on its own (no 同上 / 上项 / 下项)
  const texts = await page.evaluate((helps) => {
    const out = [];
    const docs = (window.LCMS_DOCS && LCMS_DOCS.pages) || [];
    const pages = Array.isArray(docs) ? docs : Object.keys(docs).map((k) => Object.assign({ id: k }, docs[k]));
    const anchorOk = (t) => {
      const [pid, anchor] = String(t).split('#');
      const p = pages.find((x) => x.id === pid);
      if (!p) return false;
      if (!anchor) return true;
      const ids = new Set(Array.from((p.html || '').matchAll(/id="([^"]+)"/g)).map((m) => m[1].toLowerCase()));
      const a = anchor.toLowerCase();
      return ids.has(a) || ids.has(a.replace(/-/g, '_')) || ids.has(a.replace(/_/g, '-'));
    };
    const relative = /同上|上项|下项|上一项|下一项/;
    const T = LCMS.helpText || {};
    for (const id of helps) {
      if (id.startsWith('setting:')) {
        if (!LCMS.help.entry(id)) out.push(id + ': no settings row');
      } else if (!T[id]) out.push(id + ': no entry in LCMS.helpText');
    }
    for (const [id, e] of Object.entries(T)) {
      for (const f of ['title_zh', 'what_zh', 'default_zh', 'when_zh']) {
        // an action (a button that does something) has no default
        if (f === 'default_zh' && e.action) {
          if (e.default_zh) out.push(id + ': an action with a default');
          continue;
        }
        const v = [].concat(e[f] || []).join('').trim();
        if (!v) out.push(id + ': ' + f + ' empty');
      }
      if (e.doc && !anchorOk(e.doc)) out.push(id + ': doc ' + e.doc + ' not found');
      for (const s of e.see || []) if (!anchorOk(s)) out.push(id + ': see ' + s + ' not found');
      const all = JSON.stringify(e);
      if (relative.test(all)) out.push(id + ': refers to a neighbouring option (' + all.match(relative)[0] + ')');
    }
    for (const r of LCMS.ui.settings.rows()) {
      if (!/[一-鿿]/.test(r.help_zh || '')) out.push('setting:' + r.key + ': no help_zh');
      if (relative.test(r.help_zh || '')) out.push('setting:' + r.key + ': refers to a neighbouring row');
      if (r.doc && !anchorOk(r.doc.indexOf('#') >= 0 ? r.doc : 'settings#' + r.doc)) out.push('setting:' + r.key + ': doc ' + r.doc + ' not found');
    }
    return { out, entries: Object.keys(T).length, keys: Object.keys(T).sort() };
  }, [...seen]);
  log('help ids shown', seen.size, 'entries in LCMS.helpText', texts.entries);
  for (const t of texts.out) failures.push(t);
  // LCMS.helpText holds exactly the options' entries
  for (const x of HELP_IDS) if (!texts.keys.includes(x)) failures.push(x + ': no entry in LCMS.helpText');
  for (const x of texts.keys) if (!HELP_IDS.includes(x)) failures.push(x + ': entry in LCMS.helpText for no listed option');
  // a "?" whose page control stands for a settings row (未标极性的扫描按, cli.assume_polarity) lists
  // what that control offers and the entry's default, not the row's choices
  const pol = await page.evaluate(() => {
    LCMS.ui.shell.show('process');
    LCMS.help.open('assume-polarity');
    const out = {};
    const dl = document.querySelector('#help-panel .help-facts');
    for (const dt of dl ? dl.querySelectorAll('dt') : []) out[dt.textContent.trim()] = dt.nextElementSibling.textContent.trim();
    const sel = document.getElementById('assume-polarity');
    LCMS.help.close();
    return { facts: out, options: Array.from(sel.options).map((o) => o.textContent.trim()).join('、'),
             current: sel.options[sel.selectedIndex].textContent.trim(), def: LCMS.helpText['assume-polarity'].default_zh };
  });
  log('assume-polarity facts', JSON.stringify(pol.facts));
  assert.equal(pol.facts['可选值'], pol.options);
  assert.equal(pol.facts['当前值'], pol.current);
  assert.equal(pol.facts['默认值'], pol.def);
  assert.equal(pol.facts['方法中的值'], undefined);
  // every entry of LCMS.helpText opens a panel with its title
  const opened = await page.evaluate(() => Object.keys(LCMS.helpText || {}).filter((id) => {
    const ok = LCMS.help.open(id);
    const t = document.getElementById('help-title').textContent;
    return !ok || t !== String(LCMS.helpText[id].title_zh);
  }));
  for (const id of opened) failures.push(id + ': the panel does not show its title');
  await page.evaluate(() => LCMS.help.close());
  assert.deepEqual(failures, []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (b) open, switch, close; keys and focus

uiTest('a "?" opens, switches and closes the panel; Esc, ×, focus and the page keys (b)', async () => {
  const { page, ctx, errors } = await openPage(VIEW);
  const sids = await processRun(page);
  await page.evaluate(() => LCMS.ui.shell.show('results'));
  const changes = [];
  await page.exposeFunction('helpChanged', (d) => changes.push(d));
  await page.evaluate(() => LCMS.bus.on('help:changed', (d) => window.helpChanged(d)));
  const qa = page.locator('#pane-results [data-help="flt-minPct"]');
  const qb = page.locator('#pane-results [data-help="flt-level"]');
  // markup of a "?"
  const attrs = await qa.evaluate((b) => ({ tag: b.tagName, type: b.type, cls: b.className, ctl: b.getAttribute('aria-controls'),
    exp: b.getAttribute('aria-expanded'), label: b.getAttribute('aria-label'), id: b.id, text: b.textContent }));
  assert.equal(attrs.tag, 'BUTTON');
  assert.equal(attrs.type, 'button');
  assert.match(attrs.cls, /\bqbtn\b/);
  assert.match(attrs.cls, /\bhelp-q\b/);
  assert.equal(attrs.ctl, 'help-panel');
  assert.equal(attrs.exp, 'false');
  assert.match(attrs.label, /^说明：/);
  assert.equal(attrs.id, '');
  assert.equal(attrs.text, '?');

  await qa.click();
  await panelOpen(page);
  const titleA = await page.evaluate(() => LCMS.helpText['flt-minPct'].title_zh);
  assert.equal(await page.textContent('#help-title'), titleA);
  assert.equal((await activeHelp(page)).help, 'flt-minPct', 'docked, a click leaves the focus on the "?"');
  assert.equal(await qa.getAttribute('aria-expanded'), 'true');
  assert.equal(await page.evaluate(() => {
    const cur = document.querySelectorAll('.help-current');
    return cur.length === 1 && !!cur[0].querySelector('#flt-minPct');
  }), true, 'the option is marked');
  assert.equal(await page.getAttribute('#help-panel', 'aria-modal'), 'false');
  assert.equal(await page.evaluate(() => document.body.classList.contains('help-docked')), true);
  // the panel's sections in order: key, text, facts, when, documentation
  const order = await page.evaluate(() => Array.from(document.querySelectorAll('#help-body > *')).map((e) => e.className || e.tagName));
  log('panel sections', order.join(' | '));
  assert.ok(order.indexOf('help-key') < order.indexOf('help-when'));
  assert.ok(order.findIndex((c) => /help-doc/.test(c)) > order.indexOf('help-when'));

  // another "?" switches the same panel
  await qb.click();
  await page.waitForFunction((t) => document.getElementById('help-title').textContent === t,
    await page.evaluate(() => LCMS.helpText['flt-level'].title_zh));
  assert.equal(await qa.getAttribute('aria-expanded'), 'false');
  assert.equal(await qb.getAttribute('aria-expanded'), 'true');
  assert.equal(await page.locator('.help-current').count(), 1);
  // the same "?" again closes it, the focus stays on it
  await qb.click();
  await panelClosed(page);
  assert.equal((await activeHelp(page)).help, 'flt-level');
  assert.equal(await qb.getAttribute('aria-expanded'), 'false');
  assert.equal(await page.locator('.help-current').count(), 0);
  // Esc closes it and gives the focus back to its "?"
  await qa.click();
  await panelOpen(page);
  await page.keyboard.press('Escape');
  await panelClosed(page);
  assert.equal((await activeHelp(page)).help, 'flt-minPct');
  // Esc on a "?" (docked) closes too
  await qa.click();
  await panelOpen(page);
  await qa.focus();
  await page.keyboard.press('Escape');
  await panelClosed(page);
  // Esc on another "?" closes it, the focus stays on that "?"
  await qa.click();
  await panelOpen(page);
  await qb.focus();
  await page.keyboard.press('Escape');
  await panelClosed(page);
  assert.equal((await activeHelp(page)).help, 'flt-level');
  // × closes
  await qa.click();
  await panelOpen(page);
  await page.click('#help-close');
  await panelClosed(page);
  assert.equal((await activeHelp(page)).help, 'flt-minPct');
  // from the keyboard the focus goes into the text, which the arrow keys scroll; Shift+Tab at
  // the panel's start goes back to the "?" and Tab at its end on to the control after the "?"
  await qa.focus();
  await page.keyboard.press('Enter');
  await panelOpen(page);
  assert.equal((await activeHelp(page)).id, 'help-body', 'Enter on the "?" moves the focus into the text');
  await page.keyboard.press('Shift+Tab');
  assert.equal((await activeHelp(page)).id, 'help-close');
  await page.keyboard.press('Shift+Tab');
  assert.equal((await activeHelp(page)).help, 'flt-minPct', 'Shift+Tab at the start goes back to the "?"');
  await page.keyboard.press('Enter');
  await panelClosed(page);
  await page.keyboard.press('Tab');
  const afterQ = await page.evaluate(() => { const a = document.activeElement; return a.id || a.getAttribute('data-help') || a.tagName; });
  await page.keyboard.press('Shift+Tab');
  await page.keyboard.press('Enter');
  await panelOpen(page);
  const ends = await page.evaluate(() => {
    const own = Array.from(document.querySelectorAll('#help-panel a[href], #help-panel button, #help-panel [tabindex]'))
      .filter((e) => e.tabIndex >= 0 && e.getClientRects().length);
    own[own.length - 1].focus();
    return own.length;
  });
  assert.ok(ends >= 2);
  await page.keyboard.press('Tab');
  assert.equal(await page.evaluate(() => { const a = document.activeElement; return a.id || a.getAttribute('data-help') || a.tagName; }),
    afterQ, 'Tab at the end goes on to the control after the "?"');
  assert.equal(await page.isVisible('#help-panel'), true, 'the docked panel stays open');
  await page.evaluate(() => LCMS.help.close());
  // a click on the switch's label toggles the switch and opens nothing
  const before = await page.isChecked('#flt-hideForms');
  await page.click('label:has(#flt-hideForms)');
  assert.equal(await page.isChecked('#flt-hideForms'), !before);
  assert.equal(await page.isHidden('#help-panel'), true);
  await page.click('label:has(#flt-hideForms)');
  // docked: Esc in a field is the field's, not the panel's
  await qa.click();
  await panelOpen(page);
  await page.focus('#flt-text');
  await page.keyboard.press('Escape');
  assert.equal(await page.isVisible('#help-panel'), true, 'Esc in a field leaves the docked panel open');
  // docked, after a click on a "?" the review's keys keep working
  await page.evaluate((id) => { LCMS.ui.shell.show('review'); LCMS.bus.emit('species:select', { species_id: id }); }, sids[0]);
  await page.click('#pane-review [data-help="review-verdict"]');
  await page.waitForFunction(() => document.getElementById('help-title').textContent === LCMS.helpText['review-verdict'].title_zh);
  const sel0 = await page.evaluate(() => String(LCMS.store.selected));
  await page.keyboard.press('j');
  await page.waitForFunction((s) => String(LCMS.store.selected) !== s, sel0);
  assert.equal(await page.isVisible('#help-panel'), true, 'the docked panel stays open');
  // keys typed in the panel stay there; Alt+digit and Ctrl+S still work
  await page.evaluate(() => LCMS.help.close());
  await page.focus('#pane-review [data-help="review-verdict"]');
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.getElementById('help-title').textContent === LCMS.helpText['review-verdict'].title_zh);
  assert.equal((await activeHelp(page)).inPanel, true, 'Enter on the "?" moves the focus into the panel');
  const state0 = await page.evaluate(() => [String(LCMS.store.selected), JSON.stringify(LCMS.store.review.decisions)]);
  await page.keyboard.press('j');
  await page.keyboard.press('1');
  const state1 = await page.evaluate(() => [String(LCMS.store.selected), JSON.stringify(LCMS.store.review.decisions)]);
  assert.equal(state1[0], state0[0], 'J in the panel does not move the selection');
  assert.equal(state1[1], state0[1], '1 in the panel gives no verdict');
  await page.evaluate(() => {
    window.__saves = 0;
    LCMS.ui.exporter = LCMS.ui.exporter || {};
    LCMS.ui.exporter.saveReview = () => { window.__saves++; };
  });
  await page.focus('#help-title');
  await page.keyboard.press('Control+s');
  assert.equal(await page.evaluate(() => window.__saves), 1, 'Ctrl+S saves the review from the panel');
  await page.keyboard.press('Alt+2');
  await page.waitForFunction(() => LCMS.ui.shell.current === 'results');
  assert.equal(await page.isVisible('#help-panel'), true, 'the docked panel stays over a tab switch');
  await page.evaluate(() => LCMS.help.close());
  // as its help says: with only the unreviewed listed, a verdict goes on to the species below
  // the decided one (which leaves the list), not back to the top
  await page.evaluate(() => {
    LCMS.ui.shell.show('review');
    const v = document.getElementById('flt-verdict');
    v.value = 'none';
    v.dispatchEvent(new Event('change', { bubbles: true }));
    LCMS.ui.results.autoAdvance = true;
  });
  const listed = await page.evaluate(() => LCMS.ui.results.reviewIds().map(String));
  assert.ok(listed.length >= 4, 'unreviewed species listed: ' + listed.length);
  await page.evaluate((id) => LCMS.ui.results.select(LCMS.ui.results.reviewIds().find((x) => String(x) === id)), listed[2]);
  await page.focus('#rl-items');
  await page.keyboard.press('1');
  await page.waitForFunction((id) => !LCMS.ui.results.reviewIds().map(String).includes(id), listed[2]);
  assert.equal(await page.evaluate(() => String(LCMS.store.selected)), listed[3], 'the species below is selected');
  // help:changed told every change
  assert.ok(changes.length >= 8, 'help:changed events: ' + changes.length);
  assert.deepEqual(Object.keys(changes[0]).sort(), ['docked', 'id', 'open']);
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (c) layout: docked beside the page, or over it on a narrow window

uiTest('docked at 1600 px the page narrows and its plots follow; over the page at 800 px (c)', async () => {
  const { page, ctx, errors } = await openPage(WIDE);
  const sids = await processRun(page);
  await page.evaluate((id) => { LCMS.ui.shell.show('review'); LCMS.bus.emit('species:select', { species_id: id }); }, sids[0]);
  await page.waitForSelector('#review-plots [data-plot="spectrum"] .u-over');
  const plotW = () => page.evaluate(() => Array.from(document.querySelectorAll('#review-plots .lp-canvas')).map((b) => {
    const c = b.querySelector('canvas');
    return { box: b.clientWidth, canvas: c ? Math.round(c.getBoundingClientRect().width) : 0 };
  }).filter((x) => x.box > 0));
  const w0 = await plotW();
  assert.ok(w0.length >= 3, 'review plots: ' + w0.length);
  await page.click('#pane-review [data-help="review-verdict"]');
  await panelOpen(page);
  assert.equal(await page.getAttribute('#help-panel', 'aria-modal'), 'false');
  await page.waitForFunction((before) => {
    const now = Array.from(document.querySelectorAll('#review-plots .lp-canvas')).filter((b) => b.clientWidth > 0)
      .map((b) => { const c = b.querySelector('canvas'); return c ? c.getBoundingClientRect().width : 0; });
    return now.length && now.every((w, i) => before[i] && w < before[i].canvas - 20);
  }, w0, { timeout: 5000 });
  await page.waitForTimeout(200);
  const w1 = await plotW();
  for (const [i, p] of w1.entries()) {
    assert.ok(Math.abs(p.canvas - p.box) <= 2, `plot ${i}: canvas ${p.canvas} in a box of ${p.box}`);
    assert.ok(p.box < w0[i].box, `plot ${i}: narrower (${w0[i].box} -> ${p.box})`);
  }
  // nothing of the page lies under the panel
  const under = await page.evaluate(() => {
    const left = document.getElementById('help-panel').getBoundingClientRect().left;
    const pane = document.querySelector('#main .pane:not([hidden]), #main section[id^="pane-"]:not([hidden])');
    return Array.from(pane.querySelectorAll('input, select, textarea, button, canvas, table'))
      .filter((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.right > left + 1; })
      .map((e) => e.tagName + '#' + e.id + '.' + e.className);
  });
  assert.deepEqual(under, []);
  // a toast keeps clear of the panel
  await page.evaluate(() => LCMS.ui.toast('示例提示', 'info', 4000));
  const toast = await page.evaluate(() => {
    const t = document.querySelector('.toasts');
    return { right: t.getBoundingClientRect().right, left: document.getElementById('help-panel').getBoundingClientRect().left };
  });
  assert.ok(toast.right <= toast.left, `toasts end at ${toast.right}, the panel begins at ${toast.left}`);
  await shot(page, 'docked_review');
  // the 2D map fits its narrower box
  await page.evaluate(() => LCMS.ui.shell.show('heatmap'));
  await page.waitForSelector('#heatmap-root canvas[data-role="map"]');
  await page.waitForTimeout(500);
  const hm = await page.evaluate(() => {
    const p = document.querySelector('#heatmap-root .hm-plot'), c = p.querySelector('canvas[data-role="map"]');
    return { box: p.clientWidth, canvas: c.width / (window.devicePixelRatio || 1), right: p.getBoundingClientRect().right,
      left: document.getElementById('help-panel').getBoundingClientRect().left };
  });
  assert.ok(Math.abs(hm.canvas - Math.max(200, hm.box)) <= 2, `2D map ${hm.canvas} in a box of ${hm.box}`);
  assert.ok(hm.right <= hm.left + 1, 'the 2D map ends before the panel');
  await shot(page, 'docked_heatmap');
  // closing gives the width back
  await page.evaluate(() => LCMS.help.close());
  await page.evaluate(() => LCMS.ui.shell.show('review'));
  await page.waitForFunction((before) => {
    const now = Array.from(document.querySelectorAll('#review-plots .lp-canvas')).filter((b) => b.clientWidth > 0).map((b) => b.clientWidth);
    return now.length && now.every((w, i) => before[i] && Math.abs(w - before[i].box) <= 2);
  }, w0, { timeout: 5000 });

  // the window narrowed below 1200 px with the panel open: it moves over the page
  await page.click('#pane-review [data-help="review-verdict"]');
  await panelOpen(page);
  await page.setViewportSize(NARROW);
  await page.waitForFunction(() => document.getElementById('help-panel').getAttribute('aria-modal') === 'true');
  assert.equal((await activeHelp(page)).inPanel, true, 'focus in the panel once it is over the page');
  await page.setViewportSize(WIDE);
  await page.waitForFunction(() => document.getElementById('help-panel').getAttribute('aria-modal') === 'false');
  assert.equal(await page.evaluate(() => document.getElementById('main').inert), false);
  await page.evaluate(() => LCMS.help.close());
  assert.deepEqual(errors, []);
  await ctx.close();

  // 800 px from the start
  const n = await openPage(NARROW);
  await waitReady(n.page);
  await n.page.evaluate(() => document.querySelector('#settings-root details.set-group').open = true);
  const q = n.page.locator('#settings-root .set-row [data-help^="setting:"]').first();
  const qid = await q.getAttribute('data-help');
  await q.click();
  await panelOpen(n.page);
  assert.equal(await n.page.getAttribute('#help-panel', 'aria-modal'), 'true');
  assert.equal(await n.page.isVisible('#help-scrim'), true);
  const inert = await n.page.evaluate(() => ['header.topbar', '#notices', '#main', 'footer.statusbar']
    .map((s) => document.querySelector(s)).filter(Boolean).map((e) => e.inert));
  assert.ok(inert.length >= 2 && inert.every(Boolean), 'the page behind is inert: ' + inert);
  const box = await n.page.evaluate(() => { const r = document.getElementById('help-panel').getBoundingClientRect(); return { left: r.left, width: r.width }; });
  assert.ok(box.left > 0 && box.width <= 420, 'panel ' + JSON.stringify(box));
  // a toast keeps clear of the panel over the page too
  await n.page.evaluate(() => LCMS.ui.toast('示例提示', 'info', 4000));
  const nt = await n.page.evaluate(() => ({ right: document.querySelector('.toasts').getBoundingClientRect().right,
    left: document.getElementById('help-panel').getBoundingClientRect().left }));
  assert.ok(nt.right <= nt.left, `toasts end at ${nt.right}, the panel begins at ${nt.left}`);
  await shot(n.page, 'overlay_settings');
  await n.page.mouse.click(20, 350);
  await panelClosed(n.page);
  assert.equal(await n.page.isHidden('#help-scrim'), true);
  assert.equal(await n.page.evaluate(() => document.getElementById('main').inert), false);
  assert.equal((await activeHelp(n.page)).help, qid, 'focus back on the "?"');
  // Esc from anywhere in the panel closes it over the page
  await q.click();
  await panelOpen(n.page);
  await n.page.keyboard.press('Tab');
  await n.page.keyboard.press('Escape');
  await panelClosed(n.page);
  assert.deepEqual(n.errors, []);
  await n.ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (d) contrast of the panel in both themes

/** In the page: the texts of the help panel and of the "?" buttons that are expanded below WCAG AA. */
const PANEL_AUDIT = () => {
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
  const low = [];
  let checked = 0;
  const els = [...document.querySelectorAll('#help-panel *'), ...document.querySelectorAll('[data-help][aria-expanded="true"]')];
  for (const el of els) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    if (!Array.from(el.childNodes).some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
    const fg0 = parse(cs.color);
    if (!fg0 || fg0[3] === 0) continue;
    const bg = bgOf(el);
    const fg = over(fg0, bg);
    checked++;
    const ratio = cr(fg, bg);
    const size = parseFloat(cs.fontSize), bold = +cs.fontWeight >= 600;
    const min = size >= 24 || (bold && size >= 18.66) ? 3 : 4.5;
    if (ratio < min) low.push(`${ratio.toFixed(2)} < ${min}: ${el.tagName.toLowerCase()}.${el.className} "${el.textContent.trim().slice(0, 20)}"`);
  }
  return { checked, low: [...new Set(low)] };
};

uiTest('the panel reads at WCAG AA in the light and the dark theme (d)', async () => {
  const { page, ctx, errors } = await openPage(WIDE);
  await processRun(page);
  await page.evaluate(() => LCMS.ui.shell.show('process'));
  const failures = [];
  for (const th of ['light', 'dark']) {
    await page.evaluate((t) => LCMS.ui.theme.set(t), th);
    for (const id of ['setting:deconvolution.charge_range', 'flt-minPct']) {
      await page.evaluate((x) => {
        LCMS.ui.shell.show(x.startsWith('setting:') ? 'process' : 'results');
        const b = document.querySelector('[data-help="' + x + '"]');
        const d = b && b.closest('details');
        if (d) d.open = true;
        if (b) { b.scrollIntoView(); b.click(); } else LCMS.help.open(x);
      }, id);
      await panelOpen(page);
      await page.waitForFunction((x) => LCMS.help.current() === x, id);
      // hover on the expanded "?" too
      const q = page.locator('[data-help="' + id + '"][aria-expanded="true"]').first();
      const parts = await page.evaluate(() => ({
        facts: !!document.querySelector('#help-panel .help-facts'),
        code: !!document.querySelector('#help-panel .help-key code'),
        excerpt: !!document.querySelector('#help-panel .help-excerpt'),
        link: !!document.querySelector('#help-panel .help-doclink'),
      }));
      assert.deepEqual(parts, { facts: true, code: true, excerpt: true, link: true }, id + ' panel parts');
      const { checked, low } = await page.evaluate(PANEL_AUDIT);
      log(th, id, 'texts checked', checked, 'below AA', low.length);
      assert.ok(checked > 8, `${th} ${id}: texts found`);
      for (const l of low) failures.push(`${th} ${id}: ${l}`);
      if (await q.count() && await q.isVisible()) {
        await q.hover();
        const hov = await page.evaluate(PANEL_AUDIT);
        for (const l of hov.low) failures.push(`${th} ${id} (hover): ${l}`);
      }
      await shot(page, `${th}_${id.replace(/[^a-z]+/gi, '_')}`);
      await page.evaluate(() => LCMS.help.close());
    }
  }
  assert.deepEqual(failures, []);
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (e) the documentation link

uiTest('the panel\'s documentation link opens the 说明 tab at its section (e)', async () => {
  for (const view of [VIEW, NARROW]) {
    const { page, ctx, errors } = await openPage(view);
    await processRun(page);
    await page.evaluate(() => LCMS.ui.shell.show('results'));
    const doc = await page.evaluate(() => LCMS.helpText['flt-minPct'].doc);
    const [pid, anchor] = doc.split('#');
    await page.click('#pane-results [data-help="flt-minPct"]');
    await panelOpen(page);
    const href = await page.getAttribute('#help-panel .help-doclink', 'data-doc');
    assert.equal(href, doc);
    await page.click('#help-panel .help-doclink');
    await page.waitForFunction(() => LCMS.ui.shell.current === 'docs');
    await page.waitForSelector(`#docs-article[data-page="${pid}"]`);
    const at = await page.evaluate((a) => {
      const el = document.querySelector('#docs-article #' + CSS.escape(a));
      if (!el) return null;
      const r = el.getBoundingClientRect();
      return { top: r.top, h: window.innerHeight };
    }, anchor);
    assert.ok(at && at.top >= 0 && at.top < at.h, 'section #' + anchor + ' in view: ' + JSON.stringify(at));
    if (view === NARROW) {
      assert.equal(await page.isHidden('#help-panel'), true, 'the panel over the page closed first');
      assert.equal(await page.evaluate(() => !!document.activeElement.closest('#docs-article')), true,
        'the focus goes to the opened section');
      assert.equal(await page.evaluate(() => document.getElementById('main').inert), false);
    }
    assert.deepEqual(errors, []);
    await ctx.close();
  }
});

// ------------------------------------------------------------------------------------------------
// (f) the test pages of the plots and the 2D map run without the panel

uiTest('the plots\' and the 2D map\'s test pages load without the panel and show no "?" (f)', async () => {
  ensureFixture('heatmap');
  for (const name of ['plots_harness.html', 'heatmap_harness.html']) {
    const ctx = await browser.newContext({ viewport: VIEW, deviceScaleFactor: 1 });
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push('pageerror: ' + (e.stack || e.message)));
    await page.goto(pathToFileURL(path.join(HERE, name)).href);
    await page.waitForFunction(() => window.HARNESS && window.HARNESS.ready, null, { timeout: 15000 });
    const r = await page.evaluate(() => ({ errs: window.HARNESS.errors || [], helps: document.querySelectorAll('[data-help]').length,
      panel: !!document.getElementById('help-panel') }));
    log(name, JSON.stringify(r));
    assert.deepEqual(r.errs, [], name);
    assert.equal(r.helps, 0, name);
    assert.equal(r.panel, false, name);
    assert.deepEqual(errors, [], name);
    await ctx.close();
  }
});

// ------------------------------------------------------------------------------------------------
// (g) the settings editor with the panel open

uiTest('the settings editor keeps working with a row\'s explanation open (g)', async () => {
  const { page, ctx, errors } = await openPage(WIDE);
  await waitReady(page);
  await page.selectOption('#method-select', 'iprp_neg_oligo');
  await waitReady(page);
  // a number row of the shown groups
  const key = await page.evaluate(() => {
    const r = Array.from(document.querySelectorAll('#settings-root .set-row'))
      .find((x) => x.querySelectorAll('input[type=number]').length === 1);
    return r && r.getAttribute('data-key');
  });
  assert.ok(key, 'a number row');
  const rowSel = `#settings-root .set-row[data-key="${key}"]`;
  await page.evaluate((s) => { const d = document.querySelector(s).closest('details'); if (d) d.open = true; }, rowSel);
  await page.click(`${rowSel} [data-help="setting:${key}"]`);
  await panelOpen(page);
  const facts = async () => page.evaluate(() => {
    const out = {};
    const dl = document.querySelector('#help-panel .help-facts');
    if (!dl) return out;
    for (const dt of dl.querySelectorAll('dt')) out[dt.textContent.trim()] = dt.nextElementSibling ? dt.nextElementSibling.textContent.trim() : '';
    return out;
  });
  const f0 = await facts();
  log('facts', JSON.stringify(f0));
  assert.ok(f0['当前值'] !== undefined && f0['方法中的值'] !== undefined && f0['默认值'] !== undefined, 'facts listed');
  assert.ok(!/已修改/.test(f0['当前值']));
  // a range with one end left open reads as from / up to the other end
  const rng = await page.evaluate(() => {
    const S = LCMS.ui.settings, r = S.row('cli.rt_window');
    return r ? [S.display(r, [7, null]), S.display(r, [null, 5]), S.display(r, [null, null]), S.display(r, [3, 9])] : null;
  });
  assert.deepEqual(rng, ['≥ 7', '≤ 5', '（未设）', '3–9']);
  // change the value: the row is marked, the panel follows
  const input = page.locator(`${rowSel} input[type=number]`);
  const v0 = await input.inputValue();
  const v1 = String((Number(v0) || 0) + 7);
  await input.fill(v1);
  await input.press('Tab');
  await page.waitForFunction((s) => document.querySelector(s).classList.contains('changed'), rowSel);
  await page.waitForFunction(() => /已修改/.test((document.querySelector('#help-panel .help-facts') || {}).textContent || ''));
  const f1 = await facts();
  assert.ok(f1['当前值'].includes(v1), '当前值 ' + f1['当前值'] + ' shows ' + v1);
  assert.equal(await page.getAttribute(`${rowSel} [data-help="setting:${key}"]`, 'aria-expanded'), 'true', 'the redrawn row keeps its mark');
  assert.equal(await page.locator(`${rowSel}.help-current`).count(), 1);
  // 恢复 of the row
  await page.click(`${rowSel} button:has-text("恢复")`);
  await page.waitForFunction((s) => !document.querySelector(s).classList.contains('changed'), rowSel);
  await page.waitForFunction(() => !/已修改/.test((document.querySelector('#help-panel .help-facts') || {}).textContent || ''));
  // 全部恢复为方法值
  await input.fill(v1);
  await input.press('Tab');
  await page.waitForFunction((s) => document.querySelector(s).classList.contains('changed'), rowSel);
  await page.click('.set-reset-all');
  await page.waitForFunction(() => /与方法相同/.test(document.querySelector('.set-count').textContent));
  await page.waitForFunction(() => !/已修改/.test((document.querySelector('#help-panel .help-facts') || {}).textContent || ''));
  assert.equal(await page.isVisible('#help-panel'), true);
  // search: the rows are filtered, the panel stays and its row keeps the mark
  await page.fill('#set-search', key.split('.').pop());
  await page.waitForTimeout(300);
  const shown = await page.evaluate(() => Array.from(document.querySelectorAll('#settings-root .set-row')).filter((r) => r.getBoundingClientRect().height > 0).length);
  assert.ok(shown >= 1 && shown < 20, 'rows found by the search: ' + shown);
  assert.equal(await page.isVisible('#help-panel'), true);
  assert.equal(await page.getAttribute(`${rowSel} [data-help="setting:${key}"]`, 'aria-expanded'), 'true');
  await page.fill('#set-search', '');
  assert.equal(await page.locator('div.set-help').count(), 0);
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (h) the sample information editor: its "?" from the keyboard and across its redraws

uiTest('the sample editor\'s "?" work from the keyboard and across its redraws, the focus stays (h)', async () => {
  const { page, ctx, errors } = await openPage(WIDE);
  await waitReady(page);
  await page.evaluate(() => { LCMS.ui.shell.show('process'); document.getElementById('sample-root').scrollIntoView(); });
  // a choice that redraws the form keeps the focus on it
  await page.focus('#sample-kind');
  await page.selectOption('#sample-kind', 'oligo_sequence');
  await page.waitForSelector('#sample-linkage');
  assert.equal((await activeHelp(page)).id, 'sample-kind', 'the redrawn form keeps the focus on its control');
  // Tab from a control reaches its "?"; Enter opens the panel with the focus in the text
  await page.focus('#sample-linkage');
  await page.keyboard.press('Tab');
  assert.equal((await activeHelp(page)).help, 'sample:linkage', 'Tab from the list reaches its "?"');
  await page.keyboard.press('Enter');
  await panelOpen(page);
  assert.equal(await page.textContent('#help-title'), await page.evaluate(() => LCMS.helpText['sample:linkage'].title_zh));
  assert.equal((await activeHelp(page)).inPanel, true, 'Enter on the "?" moves the focus into the panel');
  assert.equal(await page.evaluate(() => !!document.querySelector('.help-current #sample-linkage')), true, 'the option is marked');
  // a change that redraws the form: the new "?" keeps the mark, the list keeps the focus, the
  // panel's 当前值 follows
  await page.focus('#sample-linkage');
  await page.selectOption('#sample-linkage', 'star_po');
  await page.waitForSelector('#sample-ps-note');
  await page.waitForFunction(() => {
    const q = document.querySelector('#sample-root [data-help="sample:linkage"]');
    return !!q && q.getAttribute('aria-expanded') === 'true' && !!document.querySelector('.help-current #sample-linkage');
  });
  assert.equal((await activeHelp(page)).id, 'sample-linkage', 'the list keeps the focus over the redraw');
  await page.waitForFunction(() => /磷酸二酯（PO），未标出/.test((document.querySelector('#help-panel .help-facts') || {}).textContent || ''));
  // typing a sequence: its reading comes in below, the focus stays in the box
  await page.focus('#sample-sequence');
  await page.keyboard.type('dA*dC dG dT dA');
  await page.waitForSelector('#sample-seqchips .sq-chip');
  assert.equal((await activeHelp(page)).id, 'sample-sequence', 'the sequence box keeps the focus');
  // one "?" for two controls marks both (5′ 端 and 3′ 端)
  await page.click('#sample-root [data-help="sample:ends"]');
  await page.waitForFunction(() => document.getElementById('help-title').textContent === LCMS.helpText['sample:ends'].title_zh);
  assert.equal(await page.evaluate(() => !!document.querySelector('.help-current #sample-5p') && !!document.querySelector('.help-current #sample-3p')), true);
  // 新建… of an end: a definition row under that end with its own "?", the focus in its value
  await page.click('#sample-5p-new');
  await page.waitForSelector('.eg-bound .eg-row');
  assert.match((await activeHelp(page)).id || '', /^sample-eg-.*-value$/, 'the new row\'s value has the focus');
  assert.equal(await page.locator('.eg-bound [data-help="sample:endgroups"]').count(), 1);
  // copies of one "?" (the 5′ end's own row and the list): after a redraw the mark stays with the
  // copy that was clicked, and a click on the other copy shows its option instead of closing
  const egMarks = () => page.evaluate(() => ({
    title: document.getElementById('help-panel').hidden ? null : document.getElementById('help-title').textContent,
    expanded: Array.from(document.querySelectorAll('#sample-root [data-help="sample:endgroups"]'))
      .map((q) => (q.closest('.eg-bound') ? 'bound' : 'list') + '=' + q.getAttribute('aria-expanded')).join(','),
    marked: Array.from(document.querySelectorAll('#sample-root .help-current')).map((x) => x.classList.contains('eg-bound') ? 'bound' : x.classList.contains('eg-field') ? 'list' : x.className).join(','),
  }));
  const egTitle = await page.evaluate(() => LCMS.helpText['sample:endgroups'].title_zh);
  const redrawBound = async (type) => {
    await page.selectOption('.eg-bound .eg-type', type);
    await page.waitForFunction((t) => document.querySelector('.eg-bound .eg-type').value === t, type);
    await page.waitForTimeout(150);
  };
  await page.click('#sample-root .eg-field [data-help="sample:endgroups"]');
  await page.waitForFunction((t) => document.getElementById('help-title').textContent === t, egTitle);
  assert.deepEqual(await egMarks(), { title: egTitle, expanded: 'bound=false,list=true', marked: 'list' }, 'the list\'s "?" marks the list');
  await redrawBound('net_formula');
  assert.deepEqual(await egMarks(), { title: egTitle, expanded: 'bound=false,list=true', marked: 'list' }, 'after a redraw the list keeps the mark');
  await page.click('#sample-root .eg-bound [data-help="sample:endgroups"]');
  await page.waitForTimeout(150);
  assert.deepEqual(await egMarks(), { title: egTitle, expanded: 'bound=true,list=false', marked: 'bound' }, 'the 5′ row\'s "?" shows its row, the panel stays');
  await redrawBound('smiles');
  assert.deepEqual(await egMarks(), { title: egTitle, expanded: 'bound=true,list=false', marked: 'bound' }, 'after a redraw the 5′ row keeps the mark');
  await page.click('#sample-root .eg-bound [data-help="sample:endgroups"]');
  await panelClosed(page);
  assert.equal((await activeHelp(page)).help, 'sample:endgroups', 'a second click on the redrawn "?" closes, the focus stays on it');
  // the paste box's "?" sits beside its summary line and does not open the box
  const pq = page.locator('#sample-root [data-help="sample:paste"]');
  const geo = await pq.evaluate((q) => {
    const s = document.querySelector('#sample-paste > summary').getBoundingClientRect(), r = q.getBoundingClientRect();
    return { dy: Math.abs((r.top + r.bottom) / 2 - (s.top + s.bottom) / 2), right: r.left >= s.right - 1 };
  });
  assert.ok(geo.dy <= 4 && geo.right, 'the "?" beside the summary: ' + JSON.stringify(geo));
  await pq.click();
  await page.waitForFunction(() => document.getElementById('help-title').textContent === LCMS.helpText['sample:paste'].title_zh);
  assert.equal(await page.evaluate(() => document.getElementById('sample-paste').open), false, 'the box stays closed');
  await shot(page, 'sample_docked');
  // every "?" of the editor shown is reached by Tab: walk the order from 类型 to the end of the
  // editor (a closed <details> keeps boxes for its content but neither shows it nor lets Tab
  // reach it: checkVisibility() tells what is shown)
  const want = await page.evaluate(() => Array.from(document.querySelectorAll('#sample-root [data-help]'))
    .filter((q) => q.checkVisibility()).map((q) => q.getAttribute('data-help')));
  await page.focus('#sample-kind');
  const reached = new Map();
  for (let i = 0; i < 300; i++) {
    await page.keyboard.press('Tab');
    const a = await page.evaluate(() => {
      const e = document.activeElement;
      return { inRoot: !!(e && e.closest('#sample-root')), idx: Array.from(document.querySelectorAll('#sample-root [data-help]')).indexOf(e),
               help: e && e.getAttribute('data-help') };
    });
    if (!a.inRoot) break;
    if (a.idx >= 0) reached.set(a.idx, a.help);
  }
  assert.ok(want.length >= 8, '"?" shown in the editor: ' + want.join(','));
  assert.deepEqual([...reached.values()], want, 'the "?" reached by Tab, in order');
  // on a narrow window the editor and its page do not scroll sideways: every box of the editor
  // ends inside it
  await page.evaluate(() => LCMS.help.close());
  await page.setViewportSize(NARROW);
  await page.waitForTimeout(200);
  const fit = await page.evaluate(() => {
    const r = document.getElementById('sample-root'), R = r.getBoundingClientRect(), pane = document.getElementById('pane-process');
    const out = Array.from(r.querySelectorAll('*')).filter((e) => e.getClientRects().length && e.getBoundingClientRect().right > R.right + 0.5)
      .slice(0, 8).map((e) => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + '.' + e.className);
    return { out, pane: [pane.scrollWidth, pane.clientWidth], doc: [document.documentElement.scrollWidth, window.innerWidth] };
  });
  await page.evaluate(() => document.getElementById('sample-root').scrollIntoView());
  await shot(page, 'sample_narrow');
  assert.deepEqual(fit.out, [], 'boxes past the editor\'s right edge at 800 px');
  assert.ok(fit.pane[0] <= fit.pane[1] && fit.doc[0] <= fit.doc[1], 'no sideways scroll at 800 px: ' + JSON.stringify(fit));
  assert.deepEqual(errors, []);
  await ctx.close();
});

// ------------------------------------------------------------------------------------------------
// (i) the docked panel narrows the page: at 1366 x 768 the 处理 tab's two columns become one, and
// the sample editor (the second column) would move below the settings. The "?" that opened the
// panel, and the option it marks, stay where they were in the window; closing it the same way.

uiTest('docking the panel keeps the sample editor\'s "?" and its option in the window (i)', async () => {
  const { page, ctx, errors } = await openPage(VIEW);
  await waitReady(page);
  await page.evaluate(() => { LCMS.ui.shell.show('process'); LCMS.store.setSample({ kind: 'oligo_sequence', sequence: 'dA*dC dG dT', backbone: 'dna' }); });
  await page.waitForSelector('#sample-root [data-help="sample:linkage"]');
  const where = (sel) => page.evaluate((s) => {
    const q = document.querySelector(s), r = q.getBoundingClientRect();
    const pane = document.getElementById('pane-process').getBoundingClientRect();
    const cur = document.querySelector('.help-current'), c = cur ? cur.getBoundingClientRect() : null;
    return { top: Math.round(r.top), inView: r.top >= pane.top && r.bottom <= pane.bottom,
             cols: getComputedStyle(document.querySelector('.process-grid')).gridTemplateColumns.split(' ').length,
             marked: c ? c.bottom > pane.top && c.top < pane.bottom : null };
  }, sel);
  for (const [what, sel, scrollTop] of [['the page at its top', '#sample-root [data-help="sample:linkage"]', 0],
                                        ['the page scrolled', '#sample-root [data-help="sample:sequence"]', 150]]) {
    await page.evaluate((y) => { document.getElementById('pane-process').scrollTop = y; }, scrollTop);
    await page.waitForTimeout(150);
    const before = await where(sel);
    assert.equal(before.cols, 2, what + ': two columns before the panel opens');
    await page.click(sel);
    await panelOpen(page);
    await page.waitForTimeout(150);
    const open = await where(sel);
    assert.equal(open.cols, 1, what + ': the docked panel leaves room for one column (the case this test is about)');
    assert.ok(open.inView && Math.abs(open.top - before.top) <= 2 && open.marked,
      what + ': the "?" and its option stay in the window: ' + JSON.stringify({ before, open }));
    assert.equal((await activeHelp(page)).help, await page.getAttribute(sel, 'data-help'), what + ': the focus stays on the "?"');
    await page.click(sel);
    await panelClosed(page);
    await page.waitForTimeout(150);
    const closed = await where(sel);
    assert.ok(closed.cols === 2 && closed.inView && Math.abs(closed.top - before.top) <= 2,
      what + ': closed, the "?" is where it was: ' + JSON.stringify({ before, closed }));
  }
  assert.deepEqual(errors, []);
  await ctx.close();
});
