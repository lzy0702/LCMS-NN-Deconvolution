// End-to-end tests of the built probe folder in headless Chromium (Playwright).
//
// Build the folder first, then run:
//
//   .venv/bin/python -I web/probe/build_probe.py
//   PROBE_DIR=web/probe/dist node --test web/probe/probe.spec.mjs
//
// Environment:
//   PROBE_DIR          built folder (default: dist/ next to this file)
//   PLAYWRIGHT_MODULE  path or name of the playwright module (default: "playwright")
//   PWSH               path to a pwsh binary; when set, serve.ps1 is tested too
//
// (a) file://: every check reports, the functional JSPI test and the CSP check pass, the ORT
//     round trip works, and no request leaves file:, blob: and data:.
// (b) a Node server on 127.0.0.1 with COOP/COEP/CSP: the page is cross-origin isolated, thread
//     scaling runs at 1, 2 and 4 threads (where the machine has them) with equal output digests,
//     and no request goes to another origin.
// (c) with PWSH: as (b), through serve.ps1 (HttpListener and the TcpListener fallback), plus
//     path traversal, method, host and .ps1 refusals and the response headers.
// (d) the same Node server under a non-loopback host name on plain http (mapped to 127.0.0.1
//     with --host-resolver-rules): not a secure context, so the page must blame the plain http
//     address, not the browser's age or the server's headers.
// (e) file:// copies with a damaged later part, a truncated part and a missing part: the page
//     names the file at fault.
// (f) ?ortbudget=1 on the Node server: the inference run is cut off after 1 s, recorded as a
//     timeout, thread scaling is skipped, and the report is still complete and can be saved.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DIR = path.resolve(process.env.PROBE_DIR || path.join(HERE, 'dist'));
const BG_SECONDS = 3;
const ORT_CALLS = 3;
const MODEL_LENGTH = 131072;
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');

if (!fs.existsSync(path.join(DIR, 'index.html')) || !fs.existsSync(path.join(DIR, 'assets', 'manifest.js'))) {
  throw new Error(`no built probe folder at ${DIR}; run build_probe.py first or set PROBE_DIR`);
}

const CSP = "default-src 'none'; script-src 'self' blob: data: 'wasm-unsafe-eval' 'unsafe-eval'; " +
  "worker-src 'self' blob: data:; connect-src 'self' blob: data:; img-src 'self' blob: data:; " +
  "font-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; base-uri 'none'; " +
  "form-action 'none'; frame-ancestors 'none'";
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.txt': 'text/plain; charset=utf-8' };

function log(...a) { console.log('#', ...a); }

// ------------------------------------------------------------------ the page under test
async function runProbe(browser, url, allowed) {
  const context = await browser.newContext({ acceptDownloads: true });
  const outside = [];
  const seen = new Set();
  context.on('request', (r) => { seen.add(new URL(r.url()).protocol); if (!allowed(r.url())) outside.push(r.url()); });
  await context.route('**/*', (route) => {
    const u = route.request().url();
    if (allowed(u)) return route.continue();
    outside.push(u);
    return route.abort();
  });
  const page = await context.newPage();
  const pageErrors = [];
  page.on('pageerror', (e) => pageErrors.push(String(e)));
  const t0 = Date.now();
  await page.goto(url);
  await page.waitForFunction(() => window.LCMS_PROBE, null, { timeout: 15000 });
  // the report buttons work before the inference runs have finished
  await page.waitForFunction(() => !document.getElementById('btn-copy').disabled, null, { timeout: 60000 });
  const early = await page.evaluate(() => ({
    report: window.LCMS_PROBE.report(),
    save_enabled: !document.getElementById('btn-report').disabled,
    state: document.getElementById('report-state').textContent,
  }));
  await page.evaluate(() => window.LCMS_PROBE.done);
  const runMs = Date.now() - t0;
  const finalState = await page.textContent('#report-state');

  // background timer test, shortened by ?bg=
  await page.click('#btn-bg');
  await page.waitForFunction(() => window.LCMS_PROBE.report().background_test, null, { timeout: (BG_SECONDS + 30) * 1000 });

  // plain download
  const [dl] = await Promise.all([page.waitForEvent('download'), page.click('#btn-download')]);
  const dlText = fs.readFileSync(await dl.path(), 'utf8');

  // the pickers open native dialogs, which a headless run cannot answer: replace them with
  // in-memory stand-ins to exercise the page's write, read-back and remove steps
  await page.evaluate(() => {
    const files = new Map();
    const writable = (name) => ({ write: async (t) => { files.set(name, String(t)); }, close: async () => {} });
    window.showSaveFilePicker = async () => ({ createWritable: async () => writable('save') });
    window.showDirectoryPicker = async () => ({
      getFileHandle: async (name, opt) => {
        if (!files.has(name)) {
          if (!opt || !opt.create) throw new DOMException('absent', 'NotFoundError');
          files.set(name, '');
        }
        return { createWritable: async () => writable(name), getFile: async () => ({ text: async () => files.get(name) }) };
      },
      removeEntry: async (name) => { files.delete(name); },
    });
  });
  await page.click('#btn-save');
  await page.waitForFunction(() => window.LCMS_PROBE.report().file_tests.save_picker, null, { timeout: 10000 });
  await page.click('#btn-dir');
  await page.waitForFunction(() => window.LCMS_PROBE.report().file_tests.directory_picker, null, { timeout: 10000 });

  const [rdl] = await Promise.all([page.waitForEvent('download'), page.click('#btn-report')]);
  const savedText = fs.readFileSync(await rdl.path(), 'utf8');
  const shown = await page.textContent('#report');
  const report = await page.evaluate(() => window.LCMS_PROBE.report());
  const privacy = await page.textContent('#privacy');
  // the scrubber removes the page and folder URL from error texts, encoded or not
  const scrubbed = await page.evaluate(() => {
    const u = location.href;
    return window.LCMS_PROBE.scrub(`Error at ${u}:1:2 (${decodeURI(u)}) ${JSON.stringify(location.pathname)} blob:${location.origin}/x-y`);
  });
  await context.close();
  return { report, savedText, shown, scrubbed, outside, pageErrors, dlText, runMs, privacy, early, finalState, protocols: [...seen].sort() };
}

// open the page, wait until it has finished, and return what it shows (no user actions)
async function loadProbe(browser, url, allowed) {
  const context = await browser.newContext();
  const outside = [];
  await context.route('**/*', (route) => {
    const u = route.request().url();
    if (allowed(u)) return route.continue();
    outside.push(u);
    return route.abort();
  });
  const page = await context.newPage();
  const pageErrors = [];
  page.on('pageerror', (e) => pageErrors.push(String(e)));
  await page.goto(url);
  await page.waitForFunction(() => window.LCMS_PROBE, null, { timeout: 15000 });
  await page.evaluate(() => window.LCMS_PROBE.done);
  const out = await page.evaluate(() => ({
    report: window.LCMS_PROBE.report(),
    shown: document.getElementById('report').textContent,
    threadsOff: document.getElementById('threads-off').textContent,
    copyEnabled: !document.getElementById('btn-copy').disabled,
  }));
  await context.close();
  return { ...out, outside, pageErrors };
}

function checkTable(report) {
  return report.checks.map((c) => `  #${c.id} ${c.status} ${c.message}`).join('\n');
}

// run assertions; on failure print the whole check table so that a flaky check can be diagnosed
function withTable(report, fn) {
  try {
    fn();
  } catch (e) {
    log('checks:\n' + checkTable(report));
    throw e;
  }
}

function checkById(report, id) {
  return report.checks.find((c) => c.id === id);
}

function assertCommon(r) {
  withTable(r.report, () => assertCommonChecks(r));
}

function assertCommonChecks(r) {
  const rep = r.report;
  assert.deepEqual(r.pageErrors, [], 'page errors');
  assert.deepEqual(r.outside, [], 'requests outside the allowed origins');
  for (const c of rep.checks) {
    assert.ok(['pass', 'warn', 'fail', 'info'].includes(c.status), `check ${c.id} has no result`);
    assert.ok(c.message, `check ${c.id} has no message`);
  }
  assert.deepEqual(rep.checks.map((c) => c.id), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 16]);
  for (const id of [1, 2, 3, 5, 7, 8, 10, 11, 14]) {
    assert.equal(checkById(rep, id).status, 'pass', `check ${id}: ${checkById(rep, id).message}`);
  }
  // the JIT speed check compares two timings and can turn amber on a busy machine
  assert.ok(['pass', 'warn'].includes(checkById(rep, 4).status), `check 4: ${checkById(rep, 4).message}`);
  const jspi = checkById(rep, 5).data;
  assert.equal(jspi.worker.ok, true, 'JSPI functional test in a worker');
  assert.equal(jspi.worker.value, 42);
  assert.equal(jspi.page.ok, true, 'JSPI functional test on the page');
  const jit = checkById(rep, 4).data;
  assert.ok(jit.wasm_ms > 0 && jit.js_ms > 0 && jit.ratio > 0, 'JIT timings');
  assert.equal(jit.values_equal, true);
  const csp = checkById(rep, 14).data;
  assert.equal(csp.violation.disposition, 'enforce');
  assert.match(csp.fetch, /^rejected/);
  assert.match(r.privacy, /外部连接已封锁/);
  const mem = checkById(rep, 6).data;
  assert.ok(mem.gb_1_5 && typeof mem.gb_1_5.ok === 'boolean', 'memory test ran');
  assert.equal(rep.asset_load.ok, true);
  assert.ok(rep.asset_load.chunk_bytes > 24e6 && rep.asset_load.chunk_bytes < 28e6, 'about 25 MB of chunks');
  assert.equal(rep.ort.error, undefined, `ORT: ${rep.ort.error}`);
  assert.equal(rep.ort.threads, 1);
  assert.equal(rep.ort.calls_ms.length, ORT_CALLS);
  assert.equal(rep.ort.repeat_identical, true);
  assert.match(rep.ort.output_sha256, /^[0-9a-f]{64}$/);
  assert.deepEqual(rep.ort.output_dims, [[1, 101, MODEL_LENGTH], [1, 1, MODEL_LENGTH]]);
  assert.deepEqual(rep.ort.model.input_shape, [1, 4, MODEL_LENGTH]);
  // the buttons were enabled after the asset load and before the inference result was in
  assert.equal(r.early.save_enabled, true);
  assert.equal(r.early.report.complete, false);
  assert.equal(r.early.report.ort, null, 'report buttons enabled only after the inference run');
  assert.equal(r.early.report.asset_load.ok, true);
  assert.match(r.early.state, /推理测试仍在进行/);
  assert.equal(rep.complete, true);
  assert.equal(r.finalState, '');
  const bg = rep.background_test;
  assert.equal(bg.duration_s, BG_SECONDS);
  assert.ok(bg.elapsed_ms >= BG_SECONDS * 1000 - 50, 'background test ran its full time');
  assert.ok(bg.main_ticks >= 1 && bg.worker && bg.worker.ticks >= 1, 'timer ticks recorded');
  assert.equal(rep.file_tests.download.ok, true);
  assert.equal(rep.file_tests.save_picker.ok, true);
  assert.equal(rep.file_tests.directory_picker.ok, true);
  assert.equal(rep.file_tests.directory_picker.removed, true);
  assert.match(r.dlText, /lcmsdeconv/);
  // the saved report is the same object, and it names no path or URL of the folder
  const saved = JSON.parse(r.savedText);
  assert.equal(saved.build, rep.build);
  for (const text of [r.savedText, r.shown, r.scrubbed]) {
    assert.ok(!text.includes(DIR), 'report contains the folder path');
    assert.ok(!/file:\/\/\//.test(text), 'report contains a file URL');
    assert.ok(!/127\.0\.0\.1:\d+|localhost:\d+/.test(text), 'report contains the server address');
  }
  for (const text of [r.savedText, r.shown]) assert.ok(!/[/\\]index\.html/.test(text), 'report contains a page URL');
}

function summary(label, r) {
  const rep = r.report;
  const c = (id) => checkById(rep, id);
  const out = {
    label, run_ms: r.runMs, protocols: r.protocols,
    browser: rep.browser.full_version_list && rep.browser.full_version_list.map((b) => b.brand + ' ' + b.version).join(', '),
    jit: c(4).data, jspi_worker: c(5).data.worker, memory: { gb_1_5: c(6).data.gb_1_5, gb_2_5: c(6).data.gb_2_5 },
    workers: c(7).message,
    asset_load: rep.asset_load, fast_checks_ms: rep.fast_checks_ms,
    ort: { route: rep.ort.route, session_ms: rep.ort.session_ms, warmup_ms: rep.ort.warmup_ms, calls_ms: rep.ort.calls_ms, median_ms: rep.ort.median_ms, sha: rep.ort.output_sha256 },
    isolation: c(16).data,
    threading: rep.threading && rep.threading.scaling && rep.threading.scaling.map((s) => ({ threads: s.threads, route: s.route, isolated: s.isolated, session_ms: s.session_ms, median_ms: s.median_ms, calls_ms: s.calls_ms, speedup: s.speedup, sha: s.output_sha256 && s.output_sha256.slice(0, 16), error: s.error })),
    digests_equal: rep.threading && rep.threading.digests_equal,
    background: rep.background_test,
  };
  log(JSON.stringify(out));
  return out;
}

function assertHosted(r) {
  assertCommon(r);
  withTable(r.report, () => assertHostedChecks(r));
}

function assertHostedChecks(r) {
  const rep = r.report;
  assert.equal(checkById(rep, 16).status, 'pass', checkById(rep, 16).message);
  assert.equal(rep.threading.cross_origin_isolated, true);
  const cores = rep.hardware.hardware_concurrency;
  const got = rep.threading.scaling.filter((s) => !s.error).map((s) => s.threads);
  for (const n of [1, 2, 4].filter((n) => n <= cores)) assert.ok(got.includes(n), `thread count ${n} missing`);
  for (const s of rep.threading.scaling) {
    assert.equal(s.error, undefined, `threads ${s.threads}: ${s.error}`);
    assert.equal(s.isolated, true, `worker for ${s.threads} threads is not isolated`);
    assert.equal(s.repeat_identical, true);
  }
  assert.equal(rep.threading.digests_equal, true, 'output digests differ across thread counts');
  assert.equal(rep.threading.scaling[0].output_sha256, rep.ort.output_sha256);
}

// ------------------------------------------------------------------ a test server
function startNodeServer(root) {
  const base = path.resolve(root) + path.sep;
  const server = http.createServer((req, res) => {
    const headers = {
      'Cross-Origin-Opener-Policy': 'same-origin', 'Cross-Origin-Embedder-Policy': 'require-corp',
      'Cross-Origin-Resource-Policy': 'same-origin', 'Content-Security-Policy': CSP,
      'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
    };
    let rel;
    try { rel = decodeURIComponent(new URL(req.url, 'http://x').pathname); } catch { rel = null; }
    if (rel === '/') rel = '/index.html';
    const full = rel && path.resolve(base, '.' + rel);
    const type = full && MIME[path.extname(full)];
    if (!type || !full.startsWith(base) || !fs.existsSync(full) || !fs.statSync(full).isFile()) {
      res.writeHead(404, headers);
      res.end();
      return;
    }
    res.writeHead(200, { ...headers, 'Content-Type': type });
    fs.createReadStream(full).pipe(res);
  });
  return new Promise((resolve) => server.listen(0, '127.0.0.1', () => resolve(server)));
}

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.once('error', reject);
    s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); });
  });
}

// one raw request, sent as written (no URL normalisation)
function rawRequest(port, text) {
  return new Promise((resolve, reject) => {
    const sock = net.connect(port, '127.0.0.1');
    const chunks = [];
    sock.setTimeout(10000, () => { sock.destroy(); reject(new Error('raw request timed out')); });
    sock.on('connect', () => sock.write(text));
    sock.on('data', (d) => {
      chunks.push(d);
      const all = Buffer.concat(chunks);
      const end = all.indexOf('\r\n\r\n');
      if (end >= 0) {
        const head = all.subarray(0, end).toString('latin1');
        const m = /content-length:\s*(\d+)/i.exec(head);
        const want = m ? Number(m[1]) : 0;
        const isHead = text.startsWith('HEAD ');
        if (isHead || all.length - end - 4 >= want) { sock.destroy(); finish(all, end); }
      }
    });
    sock.on('end', () => { const all = Buffer.concat(chunks); finish(all, all.indexOf('\r\n\r\n')); });
    sock.on('error', reject);
    let done = false;
    function finish(all, end) {
      if (done) return;
      done = true;
      const head = all.subarray(0, end < 0 ? all.length : end).toString('latin1').split('\r\n');
      const status = Number((head[0] || '').split(' ')[1]);
      const headers = {};
      for (const line of head.slice(1)) { const i = line.indexOf(':'); if (i > 0) headers[line.slice(0, i).trim().toLowerCase()] = line.slice(i + 1).trim(); }
      resolve({ status, headers, body: end < 0 ? Buffer.alloc(0) : all.subarray(end + 4) });
    }
  });
}

// the Host header names the server as its printed URL does (localhost or 127.0.0.1)
let serverHost = null;
function get(port, target, { method = 'GET', host = null } = {}) {
  const body = method === 'GET' || method === 'HEAD' ? '' : 'Content-Length: 0\r\n';
  return rawRequest(port, `${method} ${target} HTTP/1.1\r\nHost: ${host || serverHost}\r\n${body}Connection: close\r\n\r\n`);
}

async function startServePs1(extraArgs) {
  const port = await freePort();
  const child = spawn(process.env.PWSH, ['-NoLogo', '-NoProfile', '-NonInteractive', '-File', path.join(DIR, 'serve.ps1'),
    '-Port', String(port), '-NoBrowser', ...extraArgs], {
    cwd: DIR, stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, POWERSHELL_TELEMETRY_OPTOUT: '1', POWERSHELL_UPDATECHECK: 'Off', POWERSHELL_CLI_TELEMETRY_OPTOUT: '1' },
  });
  let out = '';
  child.stdout.on('data', (d) => { out += d.toString(); });
  child.stderr.on('data', (d) => { out += d.toString(); });
  const url = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      clearInterval(poll);
      child.kill('SIGKILL');
      reject(new Error('serve.ps1 did not start: ' + out));
    }, 60000);
    const poll = setInterval(() => {
      const m = /(http:\/\/(?:localhost|127\.0\.0\.1):(\d+)\/index\.html)/.exec(out);
      if (m) { clearTimeout(timer); clearInterval(poll); resolve(m[1]); }
    }, 100);
    child.on('exit', (code) => { clearTimeout(timer); clearInterval(poll); reject(new Error(`serve.ps1 exited ${code}: ${out}`)); });
  });
  return { child, url, port: Number(new URL(url).port), output: () => out };
}

function stop(child) {
  return new Promise((resolve) => {
    if (child.exitCode !== null) { resolve(); return; }
    child.once('exit', () => resolve());
    child.kill('SIGTERM');
    setTimeout(() => { if (child.exitCode === null) child.kill('SIGKILL'); }, 5000);
  });
}

async function checkServerRules(port, host) {
  serverHost = host;
  const ok = await get(port, '/index.html');
  assert.equal(ok.status, 200);
  for (const [k, v] of [['cross-origin-opener-policy', 'same-origin'], ['cross-origin-embedder-policy', 'require-corp'],
    ['cross-origin-resource-policy', 'same-origin'], ['cache-control', 'no-store'], ['x-content-type-options', 'nosniff']]) {
    assert.equal(ok.headers[k], v, k);
  }
  assert.match(ok.headers['content-security-policy'], /default-src 'none'/);
  assert.match(ok.headers['content-type'], /^text\/html/);
  assert.equal(Number(ok.headers['content-length']), fs.statSync(path.join(DIR, 'index.html')).size);
  assert.equal((await get(port, '/')).status, 200);
  const head = await get(port, '/index.html', { method: 'HEAD' });
  assert.equal(head.status, 200);
  assert.equal(head.body.length, 0);
  assert.equal((await get(port, '/probe.js')).headers['content-type'], 'text/javascript; charset=utf-8');
  const refused = {
    '/../README.txt': [400, 404], '/assets/../../README.txt': [400, 404], '/%2e%2e/README.txt': [400, 404],
    '/%2E%2E/%2E%2E/etc/passwd': [400, 404], '/..%2fREADME.txt': [400, 404], '/assets/..%2f..%2fREADME.txt': [400, 404],
    '/%252e%252e/README.txt': [400, 404], '/..\\README.txt': [400, 404], '/assets%5c..%5cindex.html': [400, 404],
    '/serve.ps1': [404], '/SERVE.PS1': [404], '/Serve.ps1': [404], '/serve.ps1.': [400], '/serve.ps1%20': [400],
    '/serve.ps1::$DATA': [400], '/serve.ps1%00.txt': [400], '/assets/': [400, 404], '/assets': [404],
    '//etc/passwd': [400], '/nothing.html': [404], '/index.html/': [400],
  };
  for (const [target, want] of Object.entries(refused)) {
    const r = await get(port, target);
    assert.ok(want.includes(r.status), `${target}: status ${r.status}, want ${want}`);
    assert.ok(!r.body.toString('latin1').includes('param('), `${target} served the script`);
  }
  assert.equal((await get(port, '/index.html', { method: 'POST' })).status, 405);
  assert.equal((await get(port, '/index.html', { method: 'PUT' })).status, 405);
  // another host name: refused by serve.ps1 (403) or by the listener's prefix match (400/404)
  for (const host of ['evil.example', `evil.example:${port}`, `127.0.0.2:${port}`]) {
    const r = await get(port, '/index.html', { host });
    assert.ok([400, 403, 404].includes(r.status), `Host ${host}: status ${r.status}`);
    assert.ok(!r.body.toString('latin1').includes('<html'), `Host ${host} got the page`);
  }
}

// ------------------------------------------------------------------ tests
const browser = await chromium.launch();
test.after(async () => { await browser.close(); });

test('(a) file:// in headless Chromium', { timeout: 300000 }, async () => {
  const url = pathToFileURL(path.join(DIR, 'index.html')).href + `?bg=${BG_SECONDS}`;
  const allowed = (u) => /^(file|blob|data):/.test(u);
  const r = await runProbe(browser, url, allowed);
  summary('file', r);
  assertCommon(r);
  assert.equal(r.report.protocol, 'file:');
  assert.equal(r.report.ort.route, 'data-module');
  assert.equal(checkById(r.report, 16).status, 'info');
  assert.equal(r.report.threading.cross_origin_isolated, false);
});

test('(b) hosted on 127.0.0.1 with COOP/COEP (Node server)', { timeout: 600000 }, async () => {
  const server = await startNodeServer(DIR);
  try {
    const origin = `http://127.0.0.1:${server.address().port}`;
    const allowed = (u) => u.startsWith(origin + '/') || /^(blob|data):/.test(u);
    const r = await runProbe(browser, `${origin}/index.html?bg=${BG_SECONDS}`, allowed);
    summary('node-hosted', r);
    assertHosted(r);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

for (const [label, args] of [['HttpListener', []], ['TcpListener fallback', ['-UseTcpListener']]]) {
  test(`(c) served by serve.ps1 under pwsh (${label})`, { timeout: 600000, skip: !process.env.PWSH && 'PWSH not set' }, async () => {
    const srv = await startServePs1(args);
    try {
      log(label, 'serve.ps1 says:', srv.output().trim().split('\n')[0]);
      await checkServerRules(srv.port, new URL(srv.url).host);
      const origin = new URL(srv.url).origin;
      const allowed = (u) => u.startsWith(origin + '/') || /^(blob|data):/.test(u);
      const r = await runProbe(browser, `${srv.url}?bg=${BG_SECONDS}`, allowed);
      summary('serve.ps1 ' + label, r);
      assertHosted(r);
      assert.equal(r.report.host_kind, 'loopback');
    } finally {
      await stop(srv.child);
    }
  });
}

test('(d) plain http on a non-loopback host name (not a secure context)', { timeout: 300000 }, async () => {
  const server = await startNodeServer(DIR);
  const httpBrowser = await chromium.launch({ args: ['--host-resolver-rules=MAP probe.test 127.0.0.1'] });
  try {
    const origin = `http://probe.test:${server.address().port}`;
    const allowed = (u) => u.startsWith(origin + '/') || /^(blob|data):/.test(u);
    const r = await loadProbe(httpBrowser, `${origin}/index.html`, allowed);
    const rep = r.report;
    log(JSON.stringify({ label: 'http-host', checks: rep.checks.map((c) => [c.id, c.status, c.message]), threads_off: r.threadsOff }));
    withTable(rep, () => {
      assert.deepEqual(r.pageErrors, [], 'page errors');
      assert.deepEqual(r.outside, [], 'requests outside the allowed origins');
      assert.equal(rep.host_kind, 'http-host');
      assert.equal(checkById(rep, 11).data.secure_context, false);
      // the browser is identified from the user-agent string, not reported as unsupported
      assert.equal(checkById(rep, 1).status, 'pass', checkById(rep, 1).message);
      assert.equal(checkById(rep, 1).data.source, 'user-agent');
      assert.equal(checkById(rep, 2).status, 'warn');
      for (const id of [10, 11]) {
        const c = checkById(rep, id);
        assert.equal(c.status, 'fail');
        assert.match(c.message, /普通 http 地址/, `check ${id}`);
        assert.doesNotMatch(c.message, /版本过旧|缺少解压/, `check ${id}`);
      }
      const iso = checkById(rep, 16);
      assert.equal(iso.status, 'warn');
      assert.match(iso.message, /普通 http 地址/);
      assert.doesNotMatch(iso.message, /COOP/);
      assert.match(checkById(rep, 9).message, /安全来源/);
      assert.equal(checkById(rep, 14).status, 'pass');
      assert.match(r.threadsOff, /普通 http 地址/);
      assert.equal(rep.ort, null);
      assert.equal(rep.complete, true);
      assert.equal(r.copyEnabled, true);
      assert.ok(!r.shown.includes('probe.test'), 'report contains the host name');
    });
  } finally {
    await httpBrowser.close();
    await new Promise((resolve) => server.close(resolve));
  }
});

test('(e) damaged, truncated and missing part files are named', { timeout: 300000 }, async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'lcms-probe-'));
  try {
    const copy = path.join(tmp, 'probe');
    fs.cpSync(DIR, copy, { recursive: true });
    const text = fs.readFileSync(path.join(copy, 'assets', 'manifest.js'), 'utf8');
    const manifest = JSON.parse(text.slice(text.indexOf('{'), text.lastIndexOf('}') + 1));
    // the asset with the most parts; its last part is not the one the old message named
    const asset = Object.values(manifest.assets).sort((a, b) => b.parts.length - a.parts.length)[0];
    assert.ok(asset.parts.length >= 3, 'an asset with three or more parts');
    const last = asset.parts[asset.parts.length - 1].file;
    const middle = asset.parts[1].file;
    const url = pathToFileURL(path.join(copy, 'index.html')).href;
    const allowed = (u) => /^(file|blob|data):/.test(u);
    const run = async (label) => {
      const r = await loadProbe(browser, url, allowed);
      const c = checkById(r.report, 10);
      log(label, c.status, c.message);
      assert.deepEqual(r.outside, []);
      assert.equal(r.report.ort, null, 'no inference run on damaged assets');
      assert.equal(r.copyEnabled, true);
      return { c, r };
    };

    // one changed base64 character in the last part: decodes, but its hash differs
    const lastPath = path.join(copy, last);
    const orig = fs.readFileSync(lastPath, 'latin1');
    const mid = orig.indexOf(',"', orig.indexOf(',"') + 2) + 2 + 1000;
    const bad = orig.slice(0, mid) + (orig[mid] === 'A' ? 'B' : 'A') + orig.slice(mid + 1);
    fs.writeFileSync(lastPath, bad, 'latin1');
    let { c } = await run('damaged part:');
    assert.equal(c.status, 'fail');
    assert.ok(c.message.includes(last) && /已损坏/.test(c.message), c.message);
    fs.writeFileSync(lastPath, orig, 'latin1');

    // a truncated part file: the script fails to parse, so its part never arrives
    const midPath = path.join(copy, middle);
    const midText = fs.readFileSync(midPath, 'latin1');
    fs.writeFileSync(midPath, midText.slice(0, midText.length >> 1), 'latin1');
    ({ c } = await run('truncated part:'));
    assert.equal(c.status, 'fail');
    assert.ok(c.message.includes(middle) && /已损坏/.test(c.message), c.message);
    fs.writeFileSync(midPath, midText, 'latin1');

    // a missing part file
    fs.rmSync(lastPath);
    ({ c } = await run('missing part:'));
    assert.equal(c.status, 'fail');
    assert.ok(c.message.includes(last) && /缺少文件/.test(c.message), c.message);
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test('(f) an inference run over its time budget is cut off and recorded', { timeout: 300000 }, async () => {
  const server = await startNodeServer(DIR);
  try {
    const origin = `http://127.0.0.1:${server.address().port}`;
    const allowed = (u) => u.startsWith(origin + '/') || /^(blob|data):/.test(u);
    // a 1 s budget is shorter than session creation plus the warm-up call
    const r = await loadProbe(browser, `${origin}/index.html?ortbudget=1`, allowed);
    const rep = r.report;
    log(JSON.stringify({ label: 'budget', ort: rep.ort, threading: rep.threading }));
    withTable(rep, () => {
      assert.deepEqual(r.pageErrors, []);
      assert.equal(rep.asset_load.ok, true);
      assert.equal(rep.ort.timed_out, true);
      assert.match(rep.ort.error, /^timeout after 1000 ms/);
      assert.match(rep.ort.tried[0].stuck_at, /^(load|session|run \d+)$/);
      assert.equal(rep.threading.cross_origin_isolated, true);
      assert.deepEqual(rep.threading.scaling, []);
      assert.match(rep.threading.skipped, /timed out/);
      assert.match(r.threadsOff, /超时/);
      assert.equal(rep.complete, true);
      assert.equal(r.copyEnabled, true);
    });
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});
