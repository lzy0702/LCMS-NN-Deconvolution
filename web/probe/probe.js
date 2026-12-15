/*
 * Browser environment probe for the offline lcmsdeconv web front end.
 *
 * Classic script, loaded after assets/manifest.js. It makes no network request: the packed
 * assets arrive as <script> chunks that call LCMS_ASSET(), and every worker is started from a
 * data: or blob: URL. The report holds browser and system facts (versions, processor count,
 * memory), check results and timings only; it never includes file names, folder paths or the
 * page URL.
 */
(function () {
  'use strict';

  var M = window.LCMS_PROBE_MANIFEST || null;
  var params = new URLSearchParams(location.search);
  var BG_SECONDS = intParam('bg', 1, 7200, 600);
  var START = performance.now();

  var STATUS_LABEL = { pass: '通过', warn: '注意', fail: '失败', info: '信息', wait: '检查中' };
  var CHECKS = [
    [1, 'browser', '浏览器及版本'],
    [2, 'protocol', '打开方式'],
    [3, 'webassembly', 'WebAssembly'],
    [4, 'jit', 'JIT 速度（校准）'],
    [5, 'jspi', 'JSPI（异步调用桥）'],
    [6, 'memory', '内存'],
    [7, 'workers', '后台线程（Worker）'],
    [8, 'storage', '浏览器存储'],
    [9, 'file_access', '文件保存接口'],
    [10, 'assets', '资源文件（约 25 MB）'],
    [11, 'primitives', '基础功能'],
    [12, 'fonts', 'Word 报告字体'],
    [13, 'background', '后台标签页'],
    [14, 'csp', '外部连接封锁'],
    [16, 'isolation', '共享内存（多线程推理）']
  ];
  var MSG_UNZIP = '请先把压缩包完整解压到一个文件夹，再双击其中的 index.html。';
  var TEST_TEXT = 'lcmsdeconv 环境探测写入的测试文件，可以删除。\r\n';

  var report = {
    schema: 'lcms-probe-report/1',
    probe_version: M ? M.version : null,
    build: M ? M.build : null,
    generated_at: null,
    complete: false,
    protocol: location.protocol,
    host_kind: hostKind(),
    browser: {},
    hardware: {
      hardware_concurrency: navigator.hardwareConcurrency || null,
      device_memory_gb: navigator.deviceMemory || null,
      js_heap_size_limit: (performance.memory && performance.memory.jsHeapSizeLimit) || null
    },
    checks: CHECKS.map(function (c) {
      return { id: c[0], key: c[1], status: 'wait', message: '', ms: null, data: {} };
    }),
    asset_load: null,
    ort: null,
    threading: null,
    file_tests: { save_picker: null, directory_picker: null, download: null },
    background_test: null,
    elapsed_ms: null
  };

  // ------------------------------------------------------------------ helpers
  function intParam(name, lo, hi, dflt) {
    var v = parseInt(params.get(name), 10);
    return isFinite(v) ? Math.min(hi, Math.max(lo, v)) : dflt;
  }
  function hostKind() {
    if (location.protocol === 'file:') return 'file';
    var h = location.hostname;
    if (h === 'localhost' || h === '127.0.0.1' || h === '[::1]' || h === '::1') return 'loopback';
    return location.protocol === 'https:' ? 'https-host' : 'http-host';
  }
  function $(id) { return document.getElementById(id); }
  function r1(x) { return Math.round(x * 10) / 10; }
  function ms(t0) { return r1(performance.now() - t0); }
  function sleep(t) { return new Promise(function (r) { setTimeout(r, t); }); }
  // Error texts and stacks can carry blob: URLs, the page URL (with the folder path) or the
  // server's host name; the report keeps none of them.
  var PRIVATE = privateStrings();
  function privateStrings() {
    var out = [];
    var add = function (v) {
      if (!v || v.length < 2) return;
      out.push(v);
      try { out.push(decodeURI(v)); } catch (e) { /* keep the encoded form only */ }
    };
    var href = location.href.split('#')[0].split('?')[0];
    add(href.slice(0, href.lastIndexOf('/') + 1));
    var dir = location.pathname.slice(0, location.pathname.lastIndexOf('/') + 1);
    add(dir);
    if (location.protocol === 'file:') {
      try { add(decodeURI(dir).replace(/^\/(?=[A-Za-z]:)/, '').replace(/\//g, '\\')); } catch (e) { /* ignore */ }
    }
    add(location.host);
    out.slice().forEach(function (v) { out.push(JSON.stringify(v).slice(1, -1)); });
    return out.filter(function (v, i) { return v.length > 1 && out.indexOf(v) === i; })
      .sort(function (a, b) { return b.length - a.length; });
  }
  function scrub(text) {
    var s = String(text == null ? '' : text);
    for (var i = 0; i < PRIVATE.length; i++) s = s.split(PRIVATE[i]).join('…');
    return s.replace(/blob:[^\s"'()<>]+/g, 'blob:…')
      .replace(/file:\/\/\/[A-Za-z0-9%._~\/:!$&*+,;=@-]*/g, 'file:…')
      .replace(/https?:\/\/[A-Za-z0-9%._~\/:!$&*+,;=@?\[\]-]+/g, function (u) {
        return u.indexOf('example.invalid') >= 0 ? u : 'http:…';
      });
  }
  function errText(e) {
    if (!e) return 'unknown';
    var s = (e.name || 'Error') + (e.message ? ': ' + e.message : '');
    return scrub(s.slice(0, 240));
  }
  function median(a) {
    if (!a.length) return null;
    var s = a.slice().sort(function (x, y) { return x - y; });
    var m = s.length >> 1;
    return s.length % 2 ? s[m] : r1((s[m - 1] + s[m]) / 2);
  }
  function hex(buf) {
    var u = new Uint8Array(buf), s = '';
    for (var i = 0; i < u.length; i++) s += (u[i] < 16 ? '0' : '') + u[i].toString(16);
    return s;
  }
  function sha256(u8) {
    return crypto.subtle.digest('SHA-256', u8).then(hex);
  }
  function check(key) {
    for (var i = 0; i < report.checks.length; i++) if (report.checks[i].key === key) return report.checks[i];
    return null;
  }
  function setCheck(key, status, message, data, t0) {
    var c = check(key);
    c.status = status;
    c.message = message;
    if (data) c.data = data;
    if (t0 != null) c.ms = ms(t0);
    renderChecks();
  }
  function withTimeout(p, t, label) {
    return Promise.race([p, sleep(t).then(function () { throw new Error((label || 'timeout') + ' after ' + t + ' ms'); })]);
  }

  // Start a worker from source text: 'data-module' (data: URL, module), 'blob-module' or
  // 'blob-classic'. Resolves with the first message that is not a progress note
  // ({progress: ...}), or {error} on failure or timeout; either way with the progress notes seen.
  function makeWorker(kind, src) {
    var url = null, w;
    if (kind === 'data-module') {
      w = new Worker('data:text/javascript;charset=utf-8,' + encodeURIComponent(src), { type: 'module' });
    } else {
      url = URL.createObjectURL(new Blob([src], { type: 'text/javascript' }));
      w = kind === 'blob-module' ? new Worker(url, { type: 'module' }) : new Worker(url);
    }
    return { w: w, url: url };
  }
  function runWorker(kind, src, msg, timeoutMs) {
    return new Promise(function (resolve) {
      var h = null, done = false, timer, progress = [];
      function finish(r) {
        if (done) return;
        done = true;
        r.progress = progress;
        clearTimeout(timer);
        try { if (h) h.w.terminate(); } catch (e) { /* already gone */ }
        if (h && h.url) URL.revokeObjectURL(h.url);
        resolve(r);
      }
      timer = setTimeout(function () { finish({ error: 'timeout after ' + Math.round(timeoutMs) + ' ms', timed_out: true }); }, timeoutMs);
      try {
        h = makeWorker(kind, src);
      } catch (e) {
        finish({ error: errText(e) });
        return;
      }
      h.w.onmessage = function (e) {
        if (e.data && e.data.progress) { progress.push(e.data); return; }
        finish({ data: e.data });
      };
      h.w.onerror = function (e) {
        if (e && e.preventDefault) e.preventDefault();
        finish({ error: scrub('worker error' + (e && e.message ? ': ' + e.message : '')) });
      };
      h.w.onmessageerror = function () { finish({ error: 'messageerror' }); };
      try { h.w.postMessage(msg || {}); } catch (e) { finish({ error: errText(e) }); }
    });
  }

  // ------------------------------------------------------------------ rendering
  function chip(status) {
    return '<span class="chip s-' + status + '">' + STATUS_LABEL[status] + '</span>';
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }
  function renderChecks() {
    var html = '';
    for (var i = 0; i < CHECKS.length; i++) {
      var c = report.checks[i];
      html += '<tr><td class="num">' + c.id + '</td><td>' + esc(CHECKS[i][2]) + '</td><td>' + chip(c.status) +
        '</td><td>' + esc(c.message) + (c.ms != null ? ' <span class="detail">（' + c.ms + ' ms）</span>' : '') + '</td></tr>';
    }
    $('checks').innerHTML = html;
    var n = { pass: 0, warn: 0, fail: 0, info: 0, wait: 0 };
    report.checks.forEach(function (c) { n[c.status]++; });
    var s = $('summary');
    if (n.wait) {
      s.className = 'chip s-wait';
      s.textContent = '正在检查…（已完成 ' + (report.checks.length - n.wait) + '/' + report.checks.length + '）';
    } else {
      s.className = 'chip s-' + (n.fail ? 'fail' : n.warn ? 'warn' : 'pass');
      s.textContent = '检查完成：通过 ' + n.pass + '，注意 ' + n.warn + '，失败 ' + n.fail + '，信息 ' + n.info;
    }
  }
  function perfRow(label, value, detail) {
    var tr = document.createElement('tr');
    tr.innerHTML = '<td style="width:16em">' + esc(label) + '</td><td class="num">' + esc(value) + '</td><td class="detail">' + esc(detail || '') + '</td>';
    $('perf').appendChild(tr);
  }
  function reportText() {
    return scrub(JSON.stringify(report, null, 2));
  }
  function renderReport() {
    report.elapsed_ms = ms(START);
    report.generated_at = new Date().toISOString();
    $('report').textContent = reportText();
  }
  // the report can be copied or saved as soon as the fast checks and the asset load are done;
  // later results are added to it as they arrive
  function enableReport(pending) {
    renderReport();
    $('btn-copy').disabled = false;
    $('btn-report').disabled = false;
    $('report-state').textContent = pending
      ? '推理测试仍在进行，完成后报告会自动补全；现在复制或保存的报告不含尚未完成的部分。'
      : '';
  }
  function busy(text) {
    var s = $('summary');
    s.className = 'chip s-wait';
    s.textContent = text;
  }

  // ------------------------------------------------------------------ #1 browser
  var MIN_MAJOR = 137;
  function browserVerdict(brand, version, major, t0, extra) {
    var name = brand + ' ' + version;
    report.browser.name = brand;
    report.browser.major = major;
    var d = { major: major };
    for (var k in extra || {}) d[k] = extra[k];
    if (major >= MIN_MAJOR) setCheck('browser', 'pass', name, d, t0);
    else setCheck('browser', 'warn', name + '：浏览器版本低于 ' + MIN_MAJOR + '，神经网络不可用，只能使用梳状法。请联系 IT 更新 Edge。', d, t0);
  }
  // navigator.userAgentData exists only in secure contexts (and in Chromium 90 or later), so its
  // absence alone says nothing about the browser: read the user-agent string instead.
  function checkBrowserFromUa(ua, t0) {
    report.browser.brands = null;
    report.browser.version_source = 'user-agent';
    var d = { source: 'user-agent', secure_context: !!window.isSecureContext };
    // "Edg/" before "Chrome/", which Edge's string also carries; "HeadlessChrome/" counts as Chrome
    var m = /Edg\/(\d+)[\d.]*/.exec(ua), brand = 'Microsoft Edge';
    if (!m) { m = /(?:Chrome|Chromium)\/(\d+)[\d.]*/.exec(ua); brand = 'Chrome'; }
    if (m) {
      browserVerdict(brand, m[0].split('/')[1], parseInt(m[1], 10), t0, d);
      return;
    }
    d.firefox = /\bFirefox\//.test(ua);
    d.safari = /\bSafari\//.test(ua) && /\bVersion\//.test(ua);
    if (d.firefox || d.safari) {
      report.browser.name = d.firefox ? 'Firefox' : 'Safari';
      setCheck('browser', 'fail', '不支持此浏览器（' + report.browser.name + '），请使用 Chrome 或 Edge。', d, t0);
    } else {
      setCheck('browser', 'warn', '无法识别浏览器及版本，请使用 Chrome 或 Edge（' + MIN_MAJOR + ' 或更高版本）。', d, t0);
    }
  }
  function checkBrowser() {
    var t0 = performance.now();
    var ua = navigator.userAgent;
    report.browser.user_agent = ua;
    var uad = navigator.userAgentData;
    if (!uad) {
      checkBrowserFromUa(ua, t0);
      return Promise.resolve();
    }
    report.browser.brands = uad.brands;
    report.browser.mobile = uad.mobile;
    report.browser.platform = uad.platform;
    var hi = uad.getHighEntropyValues
      ? uad.getHighEntropyValues(['fullVersionList', 'platformVersion', 'architecture', 'bitness', 'wow64'])
      : Promise.resolve({});
    return hi.catch(function () { return {}; }).then(function (v) {
      report.browser.full_version_list = v.fullVersionList || null;
      report.browser.platform_version = v.platformVersion || null;
      report.browser.architecture = v.architecture || null;
      report.browser.bitness = v.bitness || null;
      report.browser.wow64 = v.wow64 == null ? null : v.wow64;
      var list = v.fullVersionList || uad.brands;
      var pick = null;
      ['Microsoft Edge', 'Google Chrome', 'Chromium'].some(function (name) {
        for (var i = 0; i < list.length; i++) if (list[i].brand === name) { pick = list[i]; return true; }
        return false;
      });
      if (!pick) {
        setCheck('browser', 'fail', '不支持此浏览器，请使用 Chrome 或 Edge。', { brands: list }, t0);
        return;
      }
      browserVerdict(pick.brand, pick.version, parseInt(pick.version, 10), t0, { source: 'user-agent-data' });
    });
  }

  // ------------------------------------------------------------------ #2 protocol, #16 isolation
  function checkProtocol() {
    var k = report.host_kind;
    if (k === 'file') setCheck('protocol', 'pass', '离线文件模式（file://），双击 index.html 打开');
    else if (k === 'loopback') setCheck('protocol', 'pass', '本机服务器模式（' + location.protocol.replace(':', '') + '，本机地址）');
    else if (k === 'https-host') setCheck('protocol', 'pass', '内网服务器模式（HTTPS）');
    else setCheck('protocol', 'warn', '普通 http 地址不是安全来源，共享内存和部分功能不可用；请用 HTTPS 或双击 index.html 打开。');
  }
  function adaptiveThreads() {
    var hc = navigator.hardwareConcurrency || 1;
    return self.crossOriginIsolated ? Math.max(1, Math.min(8, hc - 1)) : 1;
  }
  var MSG_INSECURE = '这是普通 http 地址，不是安全来源，';
  var MSG_INSECURE_FIX = '请改用 HTTPS 或双击 index.html 打开。';
  // COOP/COEP take effect only in a secure context: on plain http to a non-loopback host the
  // browser ignores them, so their absence is then not the server's fault.
  function checkIsolation() {
    var d = {
      cross_origin_isolated: !!self.crossOriginIsolated,
      shared_array_buffer: typeof SharedArrayBuffer === 'function',
      secure_context: !!window.isSecureContext,
      hardware_concurrency: navigator.hardwareConcurrency || null,
      adaptive_threads: adaptiveThreads()
    };
    if (d.cross_origin_isolated && d.shared_array_buffer) {
      setCheck('isolation', 'pass', '共享内存可用；推理线程数（自动）= ' + d.adaptive_threads + '（逻辑处理器 ' + d.hardware_concurrency + ' 个）', d);
    } else if (report.host_kind === 'file') {
      setCheck('isolation', 'info', '离线文件模式没有共享内存，神经网络单线程（预期如此）', d);
    } else if (!d.secure_context) {
      setCheck('isolation', 'warn', '普通 http 地址不是安全来源，共享内存不可用，神经网络单线程。' + MSG_INSECURE_FIX, d);
    } else {
      setCheck('isolation', 'warn', '服务器未设置 COOP/COEP，神经网络单线程', d);
    }
  }
  // section 3 text while thread scaling cannot run
  function threadsOffText() {
    if (report.host_kind === 'file') return null; // the page's own text covers file://
    if (!window.isSecureContext) return '普通 http 地址不是安全来源，浏览器不提供共享内存，本节不运行。' + MSG_INSECURE_FIX;
    if (!self.crossOriginIsolated) return '服务器未设置 COOP/COEP 响应头，没有共享内存，本节不运行。';
    return '共享内存可用；资源加载和单线程推理完成后，在此测试多线程推理。';
  }
  function setThreadsOff(text) {
    if (text) $('threads-off').textContent = text;
  }

  // ------------------------------------------------------------------ #3, #4 WebAssembly and JIT
  // A 2e7-iteration f64 loop as a 77-byte wasm module, against the same loop in JS.
  function jitModule() {
    var f64 = function (v) { return Array.prototype.slice.call(new Uint8Array(new Float64Array([v]).buffer)); };
    var body = [0x01, 0x01, 0x7c, // one f64 local
      0x02, 0x40, 0x03, 0x40, // block, loop
      0x20, 0x00, 0x45, 0x0d, 0x01, // br_if 1 when n == 0
      0x20, 0x01, 0x44].concat(f64(1.0000001), [0xa2, 0x44], f64(1.0), [0xa0, 0x21, 0x01,
      0x20, 0x00, 0x41, 0x01, 0x6b, 0x21, 0x00, // n -= 1
      0x0c, 0x00, 0x0b, 0x0b, 0x20, 0x01, 0x0b]);
    var code = [0x01, body.length].concat(body);
    return new Uint8Array([0x00, 0x61, 0x73, 0x6d, 0x01, 0x00, 0x00, 0x00,
      0x01, 0x06, 0x01, 0x60, 0x01, 0x7f, 0x01, 0x7c, 0x03, 0x02, 0x01, 0x00,
      0x07, 0x07, 0x01, 0x03, 0x72, 0x75, 0x6e, 0x00, 0x00, 0x0a, code.length].concat(code));
  }
  function checkWasm() {
    var ok = typeof WebAssembly === 'object' && typeof WebAssembly.validate === 'function';
    var valid = ok && WebAssembly.validate(new Uint8Array([0x00, 0x61, 0x73, 0x6d, 0x01, 0x00, 0x00, 0x00]));
    if (ok && valid) setCheck('webassembly', 'pass', '可用', { present: true });
    else setCheck('webassembly', 'fail', 'WebAssembly 被禁用（可能是 Edge 增强安全模式或 JIT 策略）。请 IT 对本地文件放行（JavaScriptJitAllowedForSites）。', { present: ok });
    return ok && valid;
  }
  function checkJit(wasmOk) {
    var t0 = performance.now();
    var N = 2e7, d = { iterations: N };
    function js(n) { var x = 0; for (var i = n; i > 0; i--) x = x * 1.0000001 + 1.0; return x; }
    var p = wasmOk ? WebAssembly.instantiate(jitModule()).then(function (r) {
      var run = r.instance.exports.run;
      run(1000);
      var ts = [];
      for (var k = 0; k < 3; k++) { var t = performance.now(); d.wasm_value = run(N); ts.push(performance.now() - t); }
      d.wasm_ms = r1(Math.min.apply(null, ts));
    }).catch(function (e) { d.wasm_error = errText(e); }) : Promise.resolve();
    return p.then(function () {
      js(1000);
      var tj = [];
      for (var k = 0; k < 3; k++) { var t = performance.now(); d.js_value = js(N); tj.push(performance.now() - t); }
      d.js_ms = r1(Math.min.apply(null, tj));
      if (d.wasm_ms != null) d.ratio = Math.round(d.wasm_ms / d.js_ms * 100) / 100;
      d.values_equal = d.wasm_value === d.js_value;
      var txt = 'wasm ' + (d.wasm_ms != null ? d.wasm_ms : '—') + ' ms，JS ' + d.js_ms + ' ms' + (d.ratio != null ? '，比值 ' + d.ratio : '');
      if (d.wasm_ms == null) setCheck('jit', 'fail', 'WebAssembly 无法运行：' + (d.wasm_error || '不可用') + '（' + txt + '）', d, t0);
      else if (d.wasm_ms > 300) setCheck('jit', 'fail', 'WebAssembly 在解释模式下运行，处理将慢 10 倍以上（' + txt + '）', d, t0);
      else if (d.ratio > 1.5) setCheck('jit', 'warn', 'WebAssembly 未完全优化，处理会慢约 2 倍（' + txt + '）', d, t0);
      else if (d.js_ms > 150) setCheck('jit', 'warn', 'JIT 已禁用（' + txt + '）', d, t0);
      else setCheck('jit', 'pass', '正常（' + txt + '）', d, t0);
    });
  }

  // ------------------------------------------------------------------ #5 JSPI
  // A hand-written module: (import "env" "f" (func (result i32))), and an export "run" that
  // calls f and adds 1. f is an async JS function wrapped in WebAssembly.Suspending, and "run" is
  // wrapped in WebAssembly.promising, so the call suspends the wasm stack until f's promise
  // settles and resolves with 41 + 1.
  var JSPI_WASM = [0x00, 0x61, 0x73, 0x6d, 0x01, 0x00, 0x00, 0x00,
    0x01, 0x05, 0x01, 0x60, 0x00, 0x01, 0x7f, // type 0: () -> i32
    0x02, 0x09, 0x01, 0x03, 0x65, 0x6e, 0x76, 0x01, 0x66, 0x00, 0x00, // import env.f, type 0
    0x03, 0x02, 0x01, 0x00, // one function, type 0
    0x07, 0x07, 0x01, 0x03, 0x72, 0x75, 0x6e, 0x00, 0x01, // export "run" = function 1
    0x0a, 0x09, 0x01, 0x07, 0x00, 0x10, 0x00, 0x41, 0x01, 0x6a, 0x0b]; // call 0; i32.const 1; i32.add
  async function jspiFunctional(bytes) {
    var R = {
      suspending: typeof WebAssembly === 'object' && 'Suspending' in WebAssembly,
      promising: typeof WebAssembly === 'object' && typeof WebAssembly.promising === 'function'
    };
    if (!R.suspending || !R.promising) { R.ok = false; R.reason = 'absent'; return R; }
    try {
      var f = new WebAssembly.Suspending(async function () {
        await new Promise(function (r) { setTimeout(r, 25); });
        return 41;
      });
      var inst = (await WebAssembly.instantiate(new Uint8Array(bytes), { env: { f: f } })).instance;
      var run = WebAssembly.promising(inst.exports.run);
      var t0 = performance.now();
      var p = run();
      R.returned_promise = p instanceof Promise;
      R.value = await p;
      R.ms = Math.round((performance.now() - t0) * 10) / 10;
      R.ok = R.value === 42 && R.returned_promise && R.ms >= 20;
    } catch (e) {
      R.ok = false;
      R.error = String((e && e.name) || e) + ': ' + String((e && e.message) || '').slice(0, 200);
    }
    return R;
  }
  function checkJspi() {
    var t0 = performance.now();
    var src = 'self.onmessage = async function (e) { var f = ' + jspiFunctional.toString() +
      '; postMessage(await f(e.data.bytes)); };';
    return Promise.all([
      jspiFunctional(JSPI_WASM),
      runWorker('blob-classic', src, { bytes: JSPI_WASM }, 10000)
    ]).then(function (res) {
      var d = { page: res[0], worker: res[1].data || { error: res[1].error } };
      var iso = !!self.crossOriginIsolated;
      if (d.worker.ok && d.page.ok) {
        setCheck('jspi', 'pass', '支持（页面和后台线程中实测异步调用成功，返回 ' + d.worker.value + '，等待 ' + d.worker.ms + ' ms）', d, t0);
      } else if (d.worker.suspending && d.worker.promising) {
        setCheck('jspi', 'warn', '浏览器声明支持 JSPI，但实测失败：' + (d.worker.error || d.page.error || '返回值不对') + '。神经网络不可用，只能使用梳状法。', d, t0);
      } else {
        setCheck('jspi', 'warn', '浏览器不支持 JSPI，神经网络不可用，只能使用梳状法。' + (iso ? '（本机或内网服务器模式可改用共享内存桥。）' : ''), d, t0);
      }
    });
  }

  // ------------------------------------------------------------------ #6 memory
  var MEMORY_SRC = [
    'self.onmessage = function () {',
    '  var R = {}, mem;',
    '  try { mem = new WebAssembly.Memory({ initial: 1, maximum: 40960 }); }',
    '  catch (e) { R.create_error = e.name + ": " + e.message; postMessage(R); return; }',
    '  function step(pages, key) {',
    '    var t = performance.now();',
    '    try {',
    '      mem.grow(pages - mem.buffer.byteLength / 65536);',
    '      var u8 = new Uint8Array(mem.buffer); u8[u8.length - 1] = 1;',
    '      R[key] = { ok: true, bytes: mem.buffer.byteLength, ms: Math.round(performance.now() - t) };',
    '    } catch (e) { R[key] = { ok: false, error: e.name }; }',
    '  }',
    '  step(24576, "gb_1_5");',
    '  if (R.gb_1_5.ok) step(40960, "gb_2_5");',
    '  postMessage(R);',
    '};'].join('\n');
  function checkMemory() {
    var t0 = performance.now();
    return runWorker('blob-classic', MEMORY_SRC, {}, 20000).then(function (r) {
      var d = r.data || { error: r.error };
      d.device_memory_gb = navigator.deviceMemory || null;
      d.js_heap_size_limit = (performance.memory && performance.memory.jsHeapSizeLimit) || null;
      var mem = d.device_memory_gb ? '浏览器报告本机内存约 ' + d.device_memory_gb + ' GB；' : '';
      if (d.gb_2_5 && d.gb_2_5.ok) setCheck('memory', 'pass', mem + 'WebAssembly 内存可增长到 1.5 GB 和 2.5 GB', d, t0);
      else if (d.gb_1_5 && d.gb_1_5.ok) setCheck('memory', 'warn', mem + '可增长到 1.5 GB，但不到 2.5 GB：神经网络可能内存不足', d, t0);
      else setCheck('memory', 'warn', mem + '可用内存不足，只能处理小文件，且不宜使用神经网络', d, t0);
    });
  }

  // ------------------------------------------------------------------ #7 workers
  var IMPORT_TEST_SRC = [
    'self.onmessage = async function () {',
    '  var R = { opaque_origin: String(self.origin) === "null", isolated: !!self.crossOriginIsolated };',
    '  try {',
    '    var u = URL.createObjectURL(new Blob(["export const v = 7;"], { type: "text/javascript" }));',
    '    var m = await import(u);',
    '    R.ok = m.v === 7;',
    '  } catch (e) { R.ok = false; R.error = String((e && e.name) || e); }',
    '  postMessage(R);',
    '};'].join('\n');
  function checkWorkers() {
    var t0 = performance.now();
    return Promise.all([
      runWorker('data-module', IMPORT_TEST_SRC, {}, 10000),
      runWorker('blob-classic', IMPORT_TEST_SRC, {}, 10000),
      runWorker('blob-module', IMPORT_TEST_SRC, {}, 10000)
    ]).then(function (res) {
      var d = {};
      ['data_module', 'blob_classic', 'blob_module'].forEach(function (k, i) {
        d[k] = res[i].data || { ok: false, error: res[i].error };
      });
      var a = d.data_module.ok, b = d.blob_classic.ok;
      if (a && b) setCheck('workers', 'pass', 'data: 模块线程和 blob 经典线程均可用（主方案）', d, t0);
      else if (b) setCheck('workers', 'info', 'data: 模块线程被拒绝，将使用备用启动方式（blob 经典线程）', d, t0);
      else if (a) setCheck('workers', 'pass', 'data: 模块线程可用；blob 经典线程不可用', d, t0);
      else setCheck('workers', 'fail', '浏览器不允许后台线程，处理引擎无法启动。请把“复制诊断信息”发给维护人员。', d, t0);
    });
  }

  // ------------------------------------------------------------------ #8 storage
  function idbTest() {
    var name = 'lcms-probe-check-' + Math.random().toString(36).slice(2);
    var del = function () {
      return new Promise(function (res) {
        var q = indexedDB.deleteDatabase(name);
        q.onsuccess = q.onerror = q.onblocked = function () { res(); };
      });
    };
    return new Promise(function (resolve, reject) {
      if (!window.indexedDB) { reject(new Error('indexedDB missing')); return; }
      var rq = indexedDB.open(name, 1);
      rq.onupgradeneeded = function () { rq.result.createObjectStore('s'); };
      rq.onerror = function () { reject(rq.error); };
      rq.onsuccess = function () {
        var db = rq.result;
        var tx = db.transaction('s', 'readwrite');
        tx.objectStore('s').put(new Uint8Array([1, 2, 3]), 'k');
        tx.oncomplete = function () {
          var g = db.transaction('s').objectStore('s').get('k');
          g.onsuccess = function () {
            var v = g.result;
            db.close();
            if (v && v.length === 3 && v[2] === 3) resolve(true);
            else reject(new Error('read back differs'));
          };
          g.onerror = function () { db.close(); reject(g.error); };
        };
        tx.onerror = function () { db.close(); reject(tx.error); };
      };
    }).then(function (v) { return del().then(function () { return v; }); },
      function (e) { return del().then(function () { throw e; }); });
  }
  function checkStorage() {
    var t0 = performance.now(), d = {};
    try {
      localStorage.setItem('lcms-probe-check', '1');
      d.local_storage = localStorage.getItem('lcms-probe-check') === '1';
      localStorage.removeItem('lcms-probe-check');
    } catch (e) { d.local_storage = false; d.local_storage_error = errText(e); }
    return withTimeout(idbTest(), 5000, 'indexedDB').then(function () { d.indexeddb = true; },
      function (e) { d.indexeddb = false; d.indexeddb_error = errText(e); }).then(function () {
      if (d.indexeddb && d.local_storage) setCheck('storage', 'pass', 'IndexedDB 和 localStorage 可读写', d, t0);
      else setCheck('storage', 'warn', '无法在浏览器中自动保存，请记得手动保存审核文件。', d, t0);
    });
  }

  // ------------------------------------------------------------------ #9, #11, #12, #13
  function checkFileAccess() {
    var d = {
      show_save_file_picker: typeof window.showSaveFilePicker === 'function',
      show_directory_picker: typeof window.showDirectoryPicker === 'function',
      show_open_file_picker: typeof window.showOpenFilePicker === 'function'
    };
    if (d.show_save_file_picker && d.show_directory_picker) setCheck('file_access', 'pass', '“另存为”和选择文件夹接口存在（实际能否写入请用第 4 节的按钮测试）', d);
    else if (!window.isSecureContext) setCheck('file_access', 'info', '将以下载方式保存文件（普通 http 地址不是安全来源，浏览器不提供“另存为”和选择文件夹接口）', d);
    else setCheck('file_access', 'info', '将以下载方式保存文件', d);
  }
  function checkPrimitives() {
    var d = {
      from_base64: typeof Uint8Array.fromBase64 === 'function',
      decompression_stream: typeof DecompressionStream === 'function',
      crypto_subtle: !!(window.crypto && crypto.subtle),
      secure_context: !!window.isSecureContext,
      web_locks: !!(navigator.locks && navigator.locks.request)
    };
    // crypto.subtle exists only in secure contexts: on plain http its absence is no sign of age
    var missing = [];
    if (!d.crypto_subtle) missing.push('crypto.subtle');
    if (!d.decompression_stream) missing.push('DecompressionStream');
    d.insecure_only = !d.secure_context && !d.crypto_subtle && d.decompression_stream;
    if (d.insecure_only) {
      setCheck('primitives', 'fail', MSG_INSECURE + '浏览器关闭了校验功能（crypto.subtle）；' + MSG_INSECURE_FIX, d);
    } else if (missing.length) {
      setCheck('primitives', 'fail', '浏览器缺少必要功能（' + missing.join('、') + '），版本过旧。' +
        (d.secure_context ? '' : '另外，' + MSG_INSECURE + '校验功能不可用；' + MSG_INSECURE_FIX), d);
    } else {
      setCheck('primitives', 'pass', '解压、校验均可用；安全上下文：' + (d.secure_context ? '是' : '否') + '；base64 解码：' + (d.from_base64 ? 'fromBase64' : 'atob（备用）'), d);
    }
    return d;
  }
  function fontPresent(name) {
    var c = document.createElement('canvas').getContext('2d');
    var text = '中文字体测试 WMwi 0123';
    return ['monospace', 'serif', 'sans-serif'].some(function (base) {
      c.font = '32px ' + base;
      var w0 = c.measureText(text).width;
      c.font = '32px "' + name + '", ' + base;
      return c.measureText(text).width !== w0;
    });
  }
  function checkFonts() {
    var d = {};
    ['Microsoft YaHei', 'SimSun', 'DengXian', 'SimHei'].forEach(function (f) {
      var k = f.replace(/\s+/g, '_').toLowerCase();
      d[k] = fontPresent(f);
      try { d[k + '_fonts_check'] = document.fonts.check("12px '" + f + "'"); } catch (e) { d[k + '_fonts_check'] = null; }
    });
    if (d.microsoft_yahei && d.simsun) setCheck('fonts', 'pass', '微软雅黑、宋体可用', d);
    else setCheck('fonts', 'info', 'Word 报告在本机显示时可能替换字体（' + (!d.microsoft_yahei ? '未检测到微软雅黑 ' : '') + (!d.simsun ? '未检测到宋体' : '') + '）', d);
  }
  function checkBackground() {
    setCheck('background', 'info', '处理期间请保持此标签页在前台；后台标签可能被浏览器休眠。（可用第 5 节测试本机情况）',
      { page_lifecycle: 'onfreeze' in document, visibility: document.visibilityState });
  }

  // ------------------------------------------------------------------ #14 CSP
  function checkCsp() {
    var t0 = performance.now();
    return new Promise(function (resolve) {
      var violation = null, fetchResult = null, done = false;
      function onViolation(e) {
        if (String(e.blockedURI || '').indexOf('example.invalid') >= 0) {
          violation = { directive: e.effectiveDirective || e.violatedDirective, disposition: e.disposition };
          maybe();
        }
      }
      function finish() {
        if (done) return;
        done = true;
        document.removeEventListener('securitypolicyviolation', onViolation);
        var d = { violation: violation, fetch: fetchResult };
        var ok = violation && violation.disposition === 'enforce' && fetchResult && fetchResult.indexOf('rejected') === 0;
        if (ok) {
          setCheck('csp', 'pass', '外部连接已被网页的安全策略封锁（实测）', d, t0);
          var p = $('privacy');
          p.className = 'chip s-pass';
          p.textContent = '数据只在本机处理（外部连接已封锁）';
        } else {
          setCheck('csp', 'fail', '外部连接封锁未生效', d, t0);
          var q = $('privacy');
          q.className = 'chip s-fail';
          q.textContent = '外部连接封锁未生效';
        }
        resolve();
      }
      function maybe() { if (violation && fetchResult) finish(); }
      document.addEventListener('securitypolicyviolation', onViolation);
      try {
        fetch('https://example.invalid/', { cache: 'no-store' }).then(function () { fetchResult = 'resolved'; },
          function (e) { fetchResult = 'rejected: ' + ((e && e.name) || 'error'); }).then(maybe);
      } catch (e) {
        fetchResult = 'rejected: ' + ((e && e.name) || 'error');
      }
      setTimeout(finish, 3000);
    });
  }

  // ------------------------------------------------------------------ #10 assets
  var ASSET = { parts: {}, decodeMs: 0, errors: [], foreign: 0, decoder: null };
  function decodeB64(b64) {
    if (typeof Uint8Array.fromBase64 === 'function') { ASSET.decoder = 'fromBase64'; return Uint8Array.fromBase64(b64); }
    ASSET.decoder = 'atob';
    var s = atob(b64), u = new Uint8Array(s.length);
    for (var i = 0; i < s.length; i++) u[i] = s.charCodeAt(i);
    return u;
  }
  window.LCMS_ASSET = function (build, id, part, parts, gz, b64) {
    if (!M || build !== M.build) { ASSET.foreign++; return; }
    var t = performance.now();
    try {
      var u8 = decodeB64(b64);
      ASSET.decodeMs += performance.now() - t;
      (ASSET.parts[id] = ASSET.parts[id] || [])[part] = u8;
    } catch (e) {
      ASSET.errors.push({ id: id, part: part, error: errText(e) });
    }
  };
  function gunzip(u8) {
    return new Response(new Blob([u8]).stream().pipeThrough(new DecompressionStream('gzip')))
      .arrayBuffer().then(function (b) { return new Uint8Array(b); });
  }
  function loadScript(src) {
    return new Promise(function (resolve) {
      var s = document.createElement('script');
      s.src = src;
      s.onload = function () { s.remove(); resolve(true); };
      s.onerror = function () { s.remove(); resolve(false); };
      document.head.appendChild(s);
    });
  }
  function loadAssets() {
    var t0 = performance.now();
    var R = { ok: false, files: 0, chunk_bytes: M.chunk_bytes_total, missing: [], corrupt: [] };
    report.asset_load = R;
    var files = [];
    Object.keys(M.assets).sort().forEach(function (id) {
      M.assets[id].parts.forEach(function (p) { files.push(p.file); });
    });
    R.files = files.length;
    var loaded = {};
    var all = Promise.all(files.map(function (f) {
      return loadScript(f).then(function (ok) { if (ok) loaded[f] = true; else R.missing.push(f); });
    }));
    return withTimeout(all, 20000, 'script load').catch(function () { R.timeout = true; }).then(function () {
      R.script_load_ms = ms(t0);
      R.decode_ms = r1(ASSET.decodeMs);
      R.decoder = ASSET.decoder;
      if (ASSET.foreign) R.foreign_build_chunks = ASSET.foreign;
      var out = {};
      var tHash = performance.now(), hashMs = 0, gzMs = 0;
      var ids = Object.keys(M.assets).sort();
      var chain = Promise.resolve();
      var allFiles = function (a) { return a.parts.map(function (p) { return p.file; }).join('、'); };
      ids.forEach(function (id) {
        chain = chain.then(function () {
          var a = M.assets[id], parts = ASSET.parts[id] || [];
          for (var i = 0; i < a.parts.length; i++) {
            if (!parts[i]) {
              // a file that loaded but never registered its part is damaged (for example a
              // syntax error from truncation); one that did not load at all is missing
              var f = a.parts[i].file;
              var failed = ASSET.errors.some(function (e) { return e.id === id && e.part === i; });
              if (failed) { /* reported as a decoding error below */ }
              else if (loaded[f]) { if (R.corrupt.indexOf(f) < 0) R.corrupt.push(f); }
              else if (R.missing.indexOf(f) < 0) R.missing.push(f);
              return;
            }
          }
          // each part against its own hash, so a damaged file is named; a manifest without part
          // hashes falls back to the hash of the whole stored asset
          var perPart = a.parts.every(function (p) { return !!p.sha256; });
          var th = performance.now();
          var verified = perPart
            ? a.parts.reduce(function (acc, p, k) {
              return acc.then(function (bad) {
                if (bad) return bad;
                return sha256(parts[k]).then(function (h) { return h === p.sha256 ? null : p.file; });
              });
            }, Promise.resolve(null))
            : sha256(parts.length === 1 ? parts[0] : concat(parts)).then(function (h) {
              return h === a.stored_sha256 ? null : allFiles(a);
            });
          return verified.then(function (bad) {
            hashMs += performance.now() - th;
            if (bad) { R.corrupt.push(bad); return; }
            var stored = parts.length === 1 ? parts[0] : concat(parts);
            if (!a.gz) { out[id] = stored; return; }
            var tg = performance.now();
            return gunzip(stored).then(function (raw) {
              gzMs += performance.now() - tg;
              var th2 = performance.now();
              return sha256(raw).then(function (h2) {
                hashMs += performance.now() - th2;
                if (h2 !== a.sha256) R.corrupt.push(allFiles(a));
                else out[id] = raw;
              });
            }, function () { R.corrupt.push(allFiles(a)); });
          });
        });
      });
      return chain.then(function () {
        R.verify_ms = ms(tHash);
        R.sha256_ms = r1(hashMs);
        R.gunzip_ms = r1(gzMs);
        R.total_ms = ms(t0);
        ASSET.parts = {};
        R.ok = !R.missing.length && !R.corrupt.length && !ASSET.foreign && !ASSET.errors.length;
        if (ASSET.errors.length) R.decode_errors = ASSET.errors.slice(0, 5);
        var mb = (M.chunk_bytes_total / 1e6).toFixed(1);
        var d = { files: R.files, chunk_bytes: R.chunk_bytes, total_ms: R.total_ms };
        if (ASSET.foreign) setCheck('assets', 'fail', '文件夹中混有不同版本的文件，请删除旧文件夹后重新解压。', d, t0);
        else if (R.missing.length) setCheck('assets', 'fail', '缺少文件 ' + R.missing[0] + '。' + MSG_UNZIP, d, t0);
        else if (R.corrupt.length) setCheck('assets', 'fail', '文件 ' + R.corrupt[0] + ' 已损坏，请重新复制整个文件夹。', d, t0);
        else if (ASSET.errors.length && /RangeError/.test(ASSET.errors[0].error)) setCheck('assets', 'fail', '内存不足，请关闭其他标签页后重试。', d, t0);
        else if (ASSET.errors.length) setCheck('assets', 'fail', '文件 ' + partFile(ASSET.errors[0]) + ' 无法解码（' + ASSET.errors[0].error + '），请重新复制整个文件夹。', d, t0);
        else setCheck('assets', 'pass', '全部 ' + R.files + ' 个文件完整（SHA-256 一致），共 ' + mb + ' MB，加载并校验用时 ' + (R.total_ms / 1000).toFixed(2) + ' 秒', d, t0);
        perfRow('资源加载（' + mb + ' MB，' + R.files + ' 个文件）', R.total_ms + ' ms',
          '载入脚本 ' + R.script_load_ms + ' ms，base64 解码 ' + R.decode_ms + ' ms（' + R.decoder + '），SHA-256 ' + R.sha256_ms + ' ms，解压 ' + R.gunzip_ms + ' ms');
        return R.ok ? out : null;
      });
    });
  }
  function partFile(err) {
    var a = M.assets[err.id], p = a && a.parts[err.part];
    return p ? p.file : String(err.id);
  }
  function concat(parts) {
    var n = 0, i;
    for (i = 0; i < parts.length; i++) n += parts[i].length;
    var u = new Uint8Array(n), o = 0;
    for (i = 0; i < parts.length; i++) { u.set(parts[i], o); o += parts[i].length; }
    return u;
  }

  // ------------------------------------------------------------------ ORT round trip and threads
  var ORT_SRC = [
    'self.onmessage = async function (ev) {',
    '  var d = ev.data, t0;',
    '  var R = { threads: d.threads, isolated: !!self.crossOriginIsolated, sab: typeof SharedArrayBuffer === "function" };',
    '  var r1 = function (x) { return Math.round(x * 10) / 10; };',
    '  try {',
    '    var url = function (b) { return URL.createObjectURL(new Blob([b], { type: "text/javascript" })); };',
    '    t0 = performance.now();',
    '    var ort = await import(url(d.ortMjs));',
    '    ort.env.logLevel = "error";',
    '    ort.env.wasm.numThreads = d.threads;',
    '    ort.env.wasm.proxy = false;',
    '    ort.env.wasm.wasmBinary = d.wasm;',
    '    ort.env.wasm.wasmPaths = { mjs: url(d.glueMjs) };',
    '    R.import_ms = r1(performance.now() - t0);',
    '    postMessage({ progress: "imported", ms: R.import_ms });',
    '    t0 = performance.now();',
    '    var s = await ort.InferenceSession.create(d.model, { executionProviders: ["wasm"], intraOpNumThreads: d.threads });',
    '    R.session_ms = r1(performance.now() - t0);',
    '    postMessage({ progress: "session", ms: R.session_ms });',
    '    var n = d.shape.reduce(function (a, b) { return a * b; }, 1), x = new Float32Array(n), st = 12345;',
    '    for (var i = 0; i < n; i++) {',
    '      st = (Math.imul(st, 1103515245) + 12345) >>> 0;',
    '      x[i] = (st / 4294967296) < 0.05 ? 5 * (st % 1000) / 1000 : 0.05 * (st % 997) / 997;',
    '    }',
    '    var feeds = {}; feeds[d.input] = new ort.Tensor("float32", x, d.shape);',
    '    var first = null; R.calls_ms = []; R.repeat_identical = true;',
    '    for (var k = 0; k < d.warmup + d.calls; k++) {',
    '      t0 = performance.now();',
    '      var o = await s.run(feeds);',
    '      var t = r1(performance.now() - t0);',
    '      if (k < d.warmup) R.warmup_ms = t; else R.calls_ms.push(t);',
    '      postMessage({ progress: "call", k: k, ms: t });',
    '      var outs = d.outputs.map(function (name) { return o[name].data; });',
    '      if (!first) { first = outs.map(function (a) { return a.slice(); }); R.output_dims = d.outputs.map(function (name) { return o[name].dims; }); }',
    '      else outs.forEach(function (a, j) { var b = first[j]; if (a.length !== b.length) R.repeat_identical = false; else for (var q = 0; q < a.length; q++) if (a[q] !== b[q]) { R.repeat_identical = false; break; } });',
    '    }',
    '    var parts = first.map(function (a) { return new Uint8Array(a.buffer, a.byteOffset, a.byteLength); });',
    '    var total = parts.reduce(function (z, p) { return z + p.length; }, 0), all = new Uint8Array(total), off = 0;',
    '    parts.forEach(function (p) { all.set(p, off); off += p.length; });',
    '    var h = new Uint8Array(await crypto.subtle.digest("SHA-256", all)), hx = "";',
    '    for (var m = 0; m < h.length; m++) hx += (h[m] < 16 ? "0" : "") + h[m].toString(16);',
    '    R.output_sha256 = hx;',
    '    try { await s.release(); } catch (e) { /* the worker ends anyway */ }',
    '  } catch (e) { R.error = String((e && e.stack) || e).slice(0, 600); }',
    '  postMessage(R);',
    '};'].join('\n');
  var ORT_CALLS = 3, ORT_WARMUP = 1;
  // time allowed for one thread count, over all worker routes: a start that hangs (for example
  // when the browser cannot start the inference threads) is cut off and recorded
  var ORT_BUDGET_MS = intParam('ortbudget', 1, 600, 60) * 1000;
  function ortMessage(A, threads) {
    var mdl = M.model;
    return {
      ortMjs: A['ort-mjs'], glueMjs: A['ort-glue'], wasm: A['ort-wasm'], model: A.model,
      threads: threads, input: mdl.input.name, shape: mdl.input.shape, outputs: mdl.outputs,
      calls: ORT_CALLS, warmup: ORT_WARMUP
    };
  }
  // what a run was doing when it stopped, from its last progress note
  function stuckAt(progress) {
    var p = progress && progress.length ? progress[progress.length - 1] : null;
    if (!p) return 'load';
    if (p.progress === 'imported') return 'session';
    if (p.progress === 'session') return 'run 1';
    return 'run ' + (p.k + 2);
  }
  function stageText(st) {
    if (st === 'load') return '载入推理引擎';
    if (st === 'session') return '建立会话';
    return '第 ' + st.split(' ')[1] + ' 次推理（第 1 次为预热）';
  }
  function ortErrorText(R) {
    if (!R.timed_out) return R.error;
    var t = (R.tried || []).filter(function (x) { return x.stuck_at; });
    var st = t.length ? t[t.length - 1].stuck_at : null;
    return '超过 ' + Math.round(ORT_BUDGET_MS / 1000) + ' 秒未完成' + (st ? '（停在：' + stageText(st) + '）' : '') + '，已中止';
  }
  // Each run in a fresh worker. On file:// the primary route is a data: module worker; when the
  // page is cross-origin isolated a blob: module worker is used instead, since a data: worker has
  // an opaque origin and is never isolated. A classic blob worker is the fallback either way.
  function ortRun(A, threads, routes) {
    var tried = [], deadline = performance.now() + ORT_BUDGET_MS;
    var next = function (i) {
      if (i >= routes.length) {
        var out = { threads: threads, error: 'all routes failed', tried: tried };
        if (tried.some(function (t) { return t.timed_out; })) { out.timed_out = true; out.error = 'timeout after ' + ORT_BUDGET_MS + ' ms'; }
        return Promise.resolve(out);
      }
      var left = deadline - performance.now();
      if (i > 0 && left < 1000) {
        tried.push({ route: routes[i], error: 'not tried: time budget used up', timed_out: true });
        return next(i + 1);
      }
      return runWorker(routes[i], ORT_SRC, ortMessage(A, threads), Math.max(left, 1000)).then(function (r) {
        var R = r.data || { threads: threads, error: r.error };
        R.route = routes[i];
        if (R.error) R.error = scrub(R.error);
        if (R.error) {
          var t = { route: routes[i], error: R.error, stuck_at: stuckAt(r.progress) };
          if (r.timed_out) t.timed_out = true;
          tried.push(t);
          return next(i + 1);
        }
        if (tried.length) R.failed_routes = tried;
        R.median_ms = median(R.calls_ms);
        R.min_ms = Math.min.apply(null, R.calls_ms);
        return R;
      });
    };
    return next(0);
  }
  function runOrt(A) {
    var iso = !!self.crossOriginIsolated;
    busy('正在测试推理（单线程）…');
    var routes = iso ? ['blob-module', 'blob-classic'] : ['data-module', 'blob-classic'];
    var t0 = performance.now();
    return ortRun(A, 1, routes).then(function (R) {
      R.total_ms = ms(t0);
      R.model = { name: M.model.name, sha256: M.model.sha256, input_shape: M.model.input.shape };
      report.ort = R;
      if (R.error) {
        perfRow('推理测试（1 线程）', R.timed_out ? '超时' : '失败', ortErrorText(R));
      } else {
        perfRow('推理测试（1 线程，' + R.route + '）', R.median_ms + ' ms / 次',
          '建立会话 ' + R.session_ms + ' ms；各次 ' + R.calls_ms.join('、') + ' ms；重复结果一致：' + (R.repeat_identical ? '是' : '否') + '；输出摘要 ' + R.output_sha256.slice(0, 16));
      }
      perfRow('推理线程数（自动规则）', String(adaptiveThreads()),
        iso ? '共享内存可用：逻辑处理器数 − 1，最少 1，最多 8' : '没有共享内存：固定 1 线程');
      renderReport();
      if (!iso) {
        setThreadsOff(threadsOffText());
        report.threading = { cross_origin_isolated: false, shared_array_buffer: typeof SharedArrayBuffer === 'function', adaptive_threads: 1, scaling: [] };
        return;
      }
      if (R.timed_out) {
        setThreadsOff('单线程推理测试超时，本节不运行。');
        report.threading = { cross_origin_isolated: true, shared_array_buffer: typeof SharedArrayBuffer === 'function', adaptive_threads: adaptiveThreads(), scaling: [], skipped: 'single-thread run timed out' };
        return;
      }
      return runScaling(A, R);
    });
  }
  function scalingCounts() {
    var hc = navigator.hardwareConcurrency || 1;
    var want = [1, 2, 4, hc - 1, adaptiveThreads()];
    var out = [];
    want.forEach(function (n) { if (n >= 1 && n <= hc && out.indexOf(n) < 0) out.push(n); });
    return out.sort(function (a, b) { return a - b; });
  }
  function runScaling(A, single) {
    var counts = scalingCounts();
    var T = {
      cross_origin_isolated: true, shared_array_buffer: typeof SharedArrayBuffer === 'function',
      hardware_concurrency: navigator.hardwareConcurrency || null, adaptive_threads: adaptiveThreads(),
      counts: counts, scaling: []
    };
    report.threading = T;
    $('threads-off').hidden = true;
    $('threads-on').hidden = false;
    var chain = Promise.resolve(), stopped = null;
    var row = function (n, html) {
      var tr = document.createElement('tr');
      tr.innerHTML = '<td class="num">' + n + '</td>' + html;
      $('threads').appendChild(tr);
    };
    counts.forEach(function (n) {
      chain = chain.then(function () {
        // after a run that hung, larger thread counts would most likely hang as well
        if (stopped) {
          T.not_run = (T.not_run || []).concat([n]);
          row(n, '<td colspan="4">未运行（' + stopped + ' 线程时超时）</td>');
          return;
        }
        busy('正在测试多线程推理（' + n + ' 线程）…');
        var p = (n === 1 && single && !single.error) ? Promise.resolve(single) : ortRun(A, n, ['blob-module', 'blob-classic']);
        return p.then(function (R) {
          T.scaling.push(R);
          if (R.timed_out) stopped = n;
          row(n, R.error
            ? '<td colspan="4">' + (R.timed_out ? '超时：' : '失败：') + esc(ortErrorText(R)) + '</td>'
            : '<td class="num">' + R.session_ms + '</td><td class="num">' + R.median_ms +
              '</td><td class="num">' + esc(R.calls_ms.join(', ')) + '</td><td class="num">' + esc(R.output_sha256.slice(0, 16)) + '</td>');
          renderReport();
        });
      });
    });
    return chain.then(function () {
      var ok = T.scaling.filter(function (r) { return !r.error; });
      var digests = ok.map(function (r) { return r.output_sha256; });
      T.digests_equal = ok.length > 0 && digests.every(function (h) { return h === digests[0]; });
      var base = ok.filter(function (r) { return r.threads === 1; })[0];
      if (base) ok.forEach(function (r) { r.speedup = Math.round(base.median_ms / r.median_ms * 100) / 100; });
      $('threads-note').textContent = '各线程数输出摘要' + (T.digests_equal ? '完全相同' : '不同（请把报告发回）') +
        '。' + (base ? '相对 1 线程的加速：' + ok.map(function (r) { return r.threads + ' 线程 ×' + r.speedup; }).join('，') : '');
    });
  }

  // ------------------------------------------------------------------ user-initiated file tests
  function saveTest() {
    var out = $('res-save');
    if (typeof window.showSaveFilePicker !== 'function') return finishFileTest('save_picker', out, { ok: false, error: 'unsupported' });
    out.textContent = '请在对话框中选择保存位置…';
    var t0 = performance.now();
    window.showSaveFilePicker({ suggestedName: 'lcms-probe-test.txt', types: [{ description: '文本文件', accept: { 'text/plain': ['.txt'] } }] })
      .then(function (h) {
        return h.createWritable().then(function (w) {
          return w.write(TEST_TEXT).then(function () { return w.close(); });
        });
      }).then(function () { finishFileTest('save_picker', out, { ok: true, ms: ms(t0) }); },
        function (e) { finishFileTest('save_picker', out, { ok: false, error: (e && e.name) || 'Error' }); });
  }
  function dirTest() {
    var out = $('res-dir');
    if (typeof window.showDirectoryPicker !== 'function') return finishFileTest('directory_picker', out, { ok: false, error: 'unsupported' });
    out.textContent = '请在对话框中选择一个文件夹…';
    var R = { ok: false };
    var name = 'lcms-probe-test-' + Math.random().toString(36).slice(2, 10) + '.txt';
    window.showDirectoryPicker({ mode: 'readwrite' }).then(function (dir) {
      return dir.getFileHandle(name).then(function () { throw new DOMException('test name exists', 'InvalidStateError'); },
        function (e) { if (!e || e.name !== 'NotFoundError') throw e; })
        .then(function () { return dir.getFileHandle(name, { create: true }); })
        .then(function (fh) {
          return fh.createWritable().then(function (w) { return w.write(TEST_TEXT).then(function () { return w.close(); }); })
            .then(function () { R.write = true; return fh.getFile(); })
            .then(function (f) { return f.text(); })
            .then(function (t) { R.read_back = t === TEST_TEXT; });
        })
        .then(function () { return dir.removeEntry(name).then(function () { R.removed = true; }, function (e) { R.removed = false; R.remove_error = e.name; }); });
    }).then(function () { R.ok = !!(R.write && R.read_back); finishFileTest('directory_picker', out, R); },
      function (e) { R.error = (e && e.name) || 'Error'; finishFileTest('directory_picker', out, R); });
  }
  function downloadBlob(blob, name) {
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 30000);
  }
  function downloadTest() {
    var out = $('res-download');
    try {
      downloadBlob(new Blob([TEST_TEXT], { type: 'text/plain' }), 'lcms-probe-download-test.txt');
      finishFileTest('download', out, { ok: true, triggered: true });
    } catch (e) {
      finishFileTest('download', out, { ok: false, error: (e && e.name) || 'Error' });
    }
  }
  function finishFileTest(key, el, R) {
    report.file_tests[key] = R;
    var text;
    if (R.ok && key === 'download') text = '已触发下载。请确认“下载”文件夹中出现 lcms-probe-download-test.txt（可删除）。';
    else if (R.ok && key === 'directory_picker') text = '成功：写入、读回' + (R.removed ? '并删除了测试文件' : '成功，但删除测试文件失败（' + R.remove_error + '），请手动删除 lcms-probe-test-*.txt');
    else if (R.ok) text = '成功：测试文件已写入（可删除）';
    else if (R.error === 'AbortError' && key === 'directory_picker') text = '已取消（AbortError）。如果出现“含有系统文件”提示，请先在桌面上新建一个空文件夹，再选择这个新文件夹重试；如是误操作，请再试一次。';
    else if (R.error === 'AbortError') text = '已取消（AbortError）。如是误操作，请再试一次。';
    else if (R.error === 'NotAllowedError') text = '未获得写入许可（NotAllowedError）。如是误点了拒绝，请再试一次，并在浏览器的提示中选择允许。';
    else if (R.error === 'unsupported') text = '此浏览器没有该接口，将以下载方式保存文件';
    else text = '失败：' + R.error;
    el.textContent = text;
    el.className = R.ok ? '' : 'muted';
    renderReport();
  }

  // ------------------------------------------------------------------ background timer test
  var BG_WORKER_SRC = [
    'var t0 = 0, last = 0, n = 0, maxGap = 0, iv = null;',
    'self.onmessage = function (e) {',
    '  if (e.data === "start") {',
    '    t0 = last = performance.now();',
    '    iv = setInterval(function () { var t = performance.now(); if (t - last > maxGap) maxGap = t - last; last = t; n++; }, 1000);',
    '  } else {',
    '    clearInterval(iv);',
    '    postMessage({ ticks: n, max_gap_ms: Math.round(maxGap), elapsed_ms: Math.round(performance.now() - t0) });',
    '  }',
    '};'].join('\n');
  var bgRunning = false;
  var BG_GAP_WARN_MS = 5000;
  function startBackgroundTest() {
    if (bgRunning) return;
    bgRunning = true;
    $('btn-bg').disabled = true;
    var seconds = BG_SECONDS;
    var R = { duration_s: seconds, web_locks: !!(navigator.locks && navigator.locks.request), lock_granted: null,
      hidden_ms: 0, hidden_count: 0, freeze_count: 0, resume_count: 0 };
    var hiddenSince = document.hidden ? performance.now() : null;
    function onVis() {
      if (document.hidden) { R.hidden_count++; hiddenSince = performance.now(); }
      else if (hiddenSince != null) { R.hidden_ms += performance.now() - hiddenSince; hiddenSince = null; }
    }
    function onFreeze() { R.freeze_count++; }
    function onResume() { R.resume_count++; }
    document.addEventListener('visibilitychange', onVis);
    document.addEventListener('freeze', onFreeze);
    document.addEventListener('resume', onResume);
    var h = null;
    try { h = makeWorker('blob-classic', BG_WORKER_SRC); } catch (e) { R.worker_error = errText(e); }

    function body() {
      return new Promise(function (resolve) {
        var t0 = performance.now(), w0 = Date.now(), last = t0, ticks = 0, maxGap = 0;
        var due = t0 + seconds * 1000;
        if (h) h.w.postMessage('start');
        var iv = setInterval(function () {
          var t = performance.now();
          if (t - last > maxGap) maxGap = t - last;
          last = t;
          ticks++;
          var left = Math.max(0, Math.round((due - t) / 1000));
          $('bg-status').textContent = '进行中：剩余约 ' + Math.floor(left / 60) + ' 分 ' + (left % 60) + ' 秒。请把本页放到后台，稍后回来。';
        }, 1000);
        setTimeout(function () {
          var t = performance.now();
          clearInterval(iv);
          R.elapsed_ms = Math.round(t - t0);
          R.wall_minus_monotonic_ms = Math.round((Date.now() - w0) - (t - t0));
          R.end_late_ms = Math.round(t - due);
          R.main_ticks = ticks;
          R.expected_ticks = Math.floor((t - t0) / 1000);
          R.main_max_gap_ms = Math.round(Math.max(maxGap, t - last));
          if (!h) { resolve(); return; }
          var got = false;
          h.w.onmessage = function (e) { got = true; R.worker = e.data; resolve(); };
          h.w.postMessage('stop');
          setTimeout(function () { if (!got) { R.worker = { error: 'no reply' }; resolve(); } }, 5000);
        }, seconds * 1000);
      });
    }
    $('bg-status').textContent = '进行中…请把本页放到后台。';
    var run = R.web_locks
      ? navigator.locks.request('lcms-probe-background-test', function (lock) { R.lock_granted = !!lock; return body(); })
      : body();
    Promise.resolve(run).catch(function (e) { R.error = errText(e); }).then(function () {
      if (hiddenSince != null) R.hidden_ms += performance.now() - hiddenSince;
      R.hidden_ms = Math.round(R.hidden_ms);
      document.removeEventListener('visibilitychange', onVis);
      document.removeEventListener('freeze', onFreeze);
      document.removeEventListener('resume', onResume);
      if (h) { h.w.terminate(); URL.revokeObjectURL(h.url); }
      report.background_test = R;
      var s = '完成：共 ' + Math.round(R.elapsed_ms / 1000) + ' 秒，其中后台 ' + Math.round(R.hidden_ms / 1000) + ' 秒；' +
        '页面计时器 ' + R.main_ticks + '/' + R.expected_ticks + ' 次，最长间隔 ' + (R.main_max_gap_ms / 1000).toFixed(1) + ' 秒，结束推迟 ' +
        (R.end_late_ms / 1000).toFixed(1) + ' 秒' + (R.worker && R.worker.ticks != null ? '；后台线程计时器 ' + R.worker.ticks + ' 次，最长间隔 ' + (R.worker.max_gap_ms / 1000).toFixed(1) + ' 秒' : '') + '。';
      // Chrome lets a hidden page's chained timers run only about once a minute after five
      // minutes in the background, so a gap of a few seconds already means the page was throttled
      R.delayed = R.main_max_gap_ms > BG_GAP_WARN_MS || R.end_late_ms > BG_GAP_WARN_MS;
      if (R.hidden_ms < 1000 && seconds >= 60) s += '本页一直在前台，结果不能说明后台情况；如方便，请重新测试并把本页放到后台。';
      else if (R.delayed) {
        s += '注意：后台时页面计时器最长被推迟 ' + (R.main_max_gap_ms / 1000).toFixed(0) + ' 秒（处理期间请让本页留在前台）。' +
          (R.worker && R.worker.max_gap_ms != null ? '后台线程的计时器通常不受同样的限制，其最长间隔 ' + (R.worker.max_gap_ms / 1000).toFixed(1) + ' 秒，可作对比。' : '');
      } else if (R.hidden_ms >= 1000) s += '后台时计时器基本准时。';
      $('bg-status').textContent = s;
      $('btn-bg').disabled = false;
      bgRunning = false;
      renderReport();
    });
  }

  // ------------------------------------------------------------------ report buttons
  function copyReport() {
    var text = reportText();
    var st = $('copy-status');
    var fallback = function () {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      var ok = false;
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      ta.remove();
      st.textContent = ok ? '已复制到剪贴板。' : '无法自动复制，请手动选中下方文字复制。';
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { st.textContent = '已复制到剪贴板。'; }, fallback);
    } else {
      fallback();
    }
  }
  function saveReport() {
    var name = 'lcms-probe-report-' + (report.build || 'unknown') + '.json';
    downloadBlob(new Blob([reportText()], { type: 'application/json' }), name);
    $('copy-status').textContent = '已触发下载：' + name;
  }

  // ------------------------------------------------------------------ main
  function wire() {
    $('btn-save').addEventListener('click', saveTest);
    $('btn-dir').addEventListener('click', dirTest);
    $('btn-download').addEventListener('click', downloadTest);
    $('btn-bg').addEventListener('click', startBackgroundTest);
    $('btn-copy').addEventListener('click', copyReport);
    $('btn-report').addEventListener('click', saveReport);
    var dur = BG_SECONDS >= 60 ? Math.round(BG_SECONDS / 60) + ' 分钟' : BG_SECONDS + ' 秒';
    $('bg-dur').textContent = dur;
    $('bg-dur2').textContent = dur;
    $('build').textContent = M ? M.build : '—';
    $('mode').textContent = { file: '离线文件（file://）', loopback: '本机服务器', 'https-host': '内网 HTTPS 服务器', 'http-host': '普通 http 服务器' }[report.host_kind];
  }

  async function main() {
    wire();
    renderChecks();
    checkProtocol();
    checkIsolation();
    setThreadsOff(threadsOffText());
    var prim = checkPrimitives();
    checkFileAccess();
    checkBackground();
    try { checkFonts(); } catch (e) { setCheck('fonts', 'info', '无法检测字体：' + errText(e)); }
    var wasmOk = checkWasm();
    await checkBrowser().catch(function (e) { setCheck('browser', 'warn', '无法读取浏览器版本：' + errText(e)); });
    await checkJit(wasmOk).catch(function (e) { setCheck('jit', 'fail', errText(e)); });
    await Promise.all([
      checkCsp(),
      checkStorage(),
      wasmOk ? checkJspi() : Promise.resolve(setCheck('jspi', 'warn', '浏览器不支持 JSPI，神经网络不可用，只能使用梳状法。')),
      wasmOk ? checkMemory() : Promise.resolve(setCheck('memory', 'warn', 'WebAssembly 不可用，未测试')),
      checkWorkers()
    ].map(function (p) { return p.catch(function (e) { console.error(e); }); }));
    report.fast_checks_ms = ms(START);
    var A = null;
    if (!M) {
      setCheck('assets', 'fail', '缺少文件 assets/manifest.js。' + MSG_UNZIP);
    } else if (prim.insecure_only) {
      setCheck('assets', 'fail', MSG_INSECURE + '浏览器关闭了校验功能，无法检查资源文件；' + MSG_INSECURE_FIX);
    } else if (!prim.crypto_subtle || !prim.decompression_stream) {
      setCheck('assets', 'fail', '浏览器缺少解压或校验功能，无法检查资源文件。');
    } else {
      busy('正在加载资源（约 ' + (M.chunk_bytes_total / 1e6).toFixed(0) + ' MB）…');
      A = await loadAssets().catch(function (e) {
        setCheck('assets', 'fail', /RangeError/.test(String(e && e.name)) ? '内存不足，请关闭其他标签页后重试。' : '资源加载失败：' + errText(e));
        return null;
      });
    }
    var ortPending = !!(A && wasmOk);
    if (!ortPending && self.crossOriginIsolated) setThreadsOff('资源加载或 WebAssembly 检查未通过，本节不运行。');
    enableReport(ortPending);
    if (ortPending) {
      await runOrt(A).catch(function (e) { report.ort = report.ort || { error: errText(e) }; });
    }
    report.complete = true;
    renderChecks();
    enableReport(false);
  }

  var done = main().catch(function (e) {
    report.fatal_error = errText(e);
    enableReport(false);
  });
  // automation hooks (used by probe.spec.mjs); the page works without them
  window.LCMS_PROBE = {
    done: done,
    report: function () { return JSON.parse(reportText()); },
    scrub: scrub,
    backgroundSeconds: BG_SECONDS
  };
})();
