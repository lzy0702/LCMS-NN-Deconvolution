/*
 * Python worker of the offline lcmsdeconv page: runs lcmsdeconv inside Pyodide.
 *
 * Packed as an asset and started by bridge.js, as a module worker from a data: URL or, where
 * that is refused, as a classic worker from a blob: URL (file:// cannot start a worker from a
 * file). It therefore uses no import/export statements and no top-level await.
 *
 * Messages in:  {t:'boot', route, build, plan, assets:{id:{blob, gz, name}}}
 *               {t:'call', id, op, args}       (File objects in args.file / args.uv_csv)
 * Messages out: {t:'hello'}  {t:'progress', stage, done, total, text_zh}
 *               {t:'ready', versions, boot_ms, route, jspi, beat}  {t:'boot-error', code, message_zh, detail}
 *               {t:'event', id, kind, ev}   {t:'viewstore', id, source, store}   {t:'heap', bytes}
 *               {t:'beat'}   {t:'reply', id, ok, value | error (+ fatal), heap}
 * Every message carries at: the worker's clock (ms since 1970, performance.timeOrigin + now()).
 *
 * After a successful open_run (unless args._no_viewstore) and after a successful process, the
 * run's arrays (Session.viewstore(): "opened", or "processed": the run as processing read it)
 * are posted as {t:'viewstore'} before the reply, so the View worker holds them before the
 * caller hears of the result.
 *
 * Heartbeat: while Python works, this worker's own event loop does not run, so it can post only
 * what Python hands it. Besides the progress texts, a sys.monitoring hook on the fit's NNLS
 * functions calls lcmsBeat() at most once a second while they are called ({t:'beat'}); the page
 * judges a stall on the time since the last message of any kind.
 *
 * Charge networks: where the build packs onnxruntime-web and networks (plan.ort, plan.networks),
 * lcmsNet(name, feats, n) runs one on the features Python computed and resolves the two
 * likeliest charges of the first n bins (net_core.js); Python waits for it with JSPI
 * (lcmsdeconv.web.networks). onnxruntime-web and each network are loaded at their first use.
 *
 * Pyodide starts from the asset bytes with no network: self.fetch is replaced by a lookup in
 * the asset map, and any other URL is refused. The user's files are mounted read-only with
 * WORKERFS at /in (read in slices; never copied into memory as a whole).
 */
'use strict';

var BASE = 'https://lcms-assets.invalid/';
var py = null;           // the Pyodide instance
var entry = null;        // lcmsdeconv.web.worker_entry
var currentId = null;    // request whose events are being posted
var queue = Promise.resolve();
var T0 = performance.now();
var mounted = [];
var ASSETS = null;       // the asset map (Blobs), kept for the charge networks
var NET_PLAN = null;     // {ort: {mjs, wasm}, networks: [{name, model, info}]} or null
var NET_ORT = null;      // {mjs, wasm} where the build packs onnxruntime-web (loaded networks too)
var ortLoading = null;   // Promise of the onnxruntime-web module
var netSessions = {};    // name -> Promise of its InferenceSession

function stamp() { return Math.round((performance.timeOrigin + performance.now()) * 10) / 10; }
function post(msg, transfer) { msg.at = stamp(); self.postMessage(msg, transfer || []); }
function now() { return Math.round(performance.now() - T0); }
function errText(e) { return String((e && (e.stack || e.message)) || e).slice(0, 8000); }
function progress(stage, done, total, text_zh) {
  post({ t: 'progress', stage: stage, done: done, total: total, text_zh: text_zh || '' });
}

// ------------------------------------------------------------------ assets
function gunzip(blob) {
  return new Response(blob.stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()
    .then(function (b) { return new Uint8Array(b); });
}
// an asset's bytes; a failure here is marked as damaged assets (not retried on another route)
function rawBytes(a) {
  var p = !a ? Promise.reject(new Error('asset missing'))
    : a.gz ? gunzip(a.blob) : a.blob.arrayBuffer().then(function (b) { return new Uint8Array(b); });
  return p.catch(function (e) {
    var err = e instanceof Error ? e : new Error(String(e));
    err.assets = true;
    throw err;
  });
}
function blobUrl(u8) {
  return URL.createObjectURL(new Blob([u8], { type: 'text/javascript' }));
}

// Only the asset map answers: Pyodide asks for BASE + file name (the core, the stdlib, the
// lock's wheels); every other request is refused, so nothing leaves the machine.
function installFetch(byName) {
  var blocked = function (url) { return Promise.reject(new TypeError('blocked: ' + url)); };
  self.fetch = function (input, init) {
    var url = typeof input === 'string' ? input : (input && input.url) || String(input);
    if (url.indexOf(BASE) !== 0) return blocked(url);
    var name = decodeURIComponent(url.slice(BASE.length).split(/[?#]/)[0].split('/').pop());
    var data = byName[name];
    if (!data) return blocked(url);
    var type = /\.wasm$/.test(name) ? 'application/wasm'
      : /\.m?js$/.test(name) ? 'text/javascript'
        : /\.json$/.test(name) ? 'application/json' : 'application/octet-stream';
    return Promise.resolve(new Response(data, { status: 200, headers: { 'Content-Type': type } }));
  };
}

// ------------------------------------------------------------------ boot
function boot(msg) {
  var plan = msg.plan, A = msg.assets, P = plan.pyodide;
  ASSETS = A;
  NET_PLAN = plan.ort && plan.networks && plan.networks.length ? { ort: plan.ort, networks: plan.networks } : null;
  NET_ORT = plan.ort || null;
  var t0 = performance.now();
  var byName = {};
  var ids = [P.mjs, P.asm_mjs, P.wasm, P.stdlib, P.lock].concat(
    Object.keys(A).filter(function (id) { return A[id].kind === 'pyodide-wheel'; }));
  var steps = 4 + plan.wheels.length;
  var step = 0;
  progress('engine', step, steps, '正在解压处理引擎…');
  var bytes = {};
  return Promise.all(ids.map(function (id) {
    return rawBytes(A[id]).then(function (u8) { bytes[id] = u8; byName[A[id].name] = u8; });
  })).then(function () {
    installFetch(byName);
    if (msg.route === 'classic') {
      // Pyodide refuses a classic worker (it probes importScripts); it runs here unchanged
      // once the probe fails
      self.importScripts = function () { throw new Error('module worker only'); };
    }
    progress('engine', ++step, steps, '正在启动 Python…');
    return import(blobUrl(bytes[P.mjs]));
  }).then(function (mod) {
    return import(blobUrl(bytes[P.asm_mjs])).then(function (asm) {
      return mod.loadPyodide({
        indexURL: BASE,
        packageBaseUrl: BASE,
        lockFileContents: new TextDecoder().decode(bytes[P.lock]),
        createPyodideModule: asm.default,
        env: { HOME: '/home/pyodide', MPLBACKEND: 'Agg', OMP_NUM_THREADS: '1' },
        stdout: function (s) { post({ t: 'log', stream: 'stdout', text: String(s).slice(0, 4000) }); },
        stderr: function (s) { post({ t: 'log', stream: 'stderr', text: String(s).slice(0, 4000) }); }
      });
    });
  }).then(function (pyodide) {
    py = pyodide;
    progress('engine', ++step, steps, '正在安装 Python 包…');
    var names = plan.packages;
    return py.loadPackage(names, {
      messageCallback: function () { },
      errorCallback: function (m) { post({ t: 'log', stream: 'stderr', text: String(m) }); }
    });
  }).then(function () {
    var site = py.runPython('import site; site.getsitepackages()[0]');
    var chain = Promise.resolve();
    plan.wheels.forEach(function (id) {
      chain = chain.then(function () { return rawBytes(A[id]); }).then(function (u8) {
        py.unpackArchive(u8, 'whl', { extractDir: site });
        progress('engine', ++step, steps, '正在安装 ' + A[id].name.split('-')[0] + '…');
      });
    });
    return chain;
  }).then(function () {
    if (plan.font && A[plan.font]) {
      return rawBytes(A[plan.font]).then(function (u8) {
        var path = plan.font_path || '/fonts/lcms-cjk.ttf';
        py.FS.mkdirTree(path.slice(0, path.lastIndexOf('/')));
        py.FS.writeFile(path, u8);
      });
    }
  }).then(function () {
    bytes = null; byName = null;
    py.FS.mkdirTree('/in');
    py.FS.mkdirTree('/work');
    py.runPython('import importlib; importlib.invalidate_caches()');
    progress('engine', ++step, steps, '正在载入 lcmsdeconv…');
    entry = py.pyimport('lcmsdeconv.web.worker_entry');
    var v = toPlain(entry.boot(JSON.stringify({
      font_path: plan.font ? (plan.font_path || '/fonts/lcms-cjk.ttf') : null, build: msg.build,
      networks: NET_PLAN ? NET_PLAN.networks.map(function (n) { return { name: n.name, info: n.info, sha256: n.sha256 || null }; }) : []
    })));
    v.pyodide = v.pyodide || py.version;
    v.build = msg.build;
    var beat = installBeat();
    progress('engine', steps, steps, '处理引擎已就绪');
    post({
      t: 'ready', versions: v, boot_ms: Math.round(performance.now() - t0), route: msg.route,
      jspi: typeof WebAssembly.Suspending === 'function', heap: heapBytes(), beat: beat
    });
  });
}

// ------------------------------------------------------------------ heartbeat
// sys.monitoring (Python 3.12+) calls the hook only on the code objects it is set on, so the
// rest of the program runs as before; the hook posts at most one beat a second. Installed after
// worker_entry.boot, so it sees the functions the fit really calls. Nothing is changed when
// sys.monitoring or a free tool id is missing.
var BEAT_PY = [
  'def _lcms_page_beat():',
  '    import sys, time',
  '    mon = getattr(sys, "monitoring", None)',
  '    if mon is None:',
  '        return []',
  '    import js',
  '    from lcmsdeconv.deconv import nnls_solve as ns',
  '    codes = [(n, getattr(getattr(ns, n, None), "__code__", None)) for n in ("weighted_nnls", "_weighted_nnls")]',
  '    codes = [(n, c) for n, c in codes if c is not None]',
  '    tool = next((i for i in (4, 3) if mon.get_tool(i) is None), None)',
  '    if not codes or tool is None:',
  '        return []',
  '    mon.use_tool_id(tool, "lcmsdeconv page heartbeat")',
  '    beat = js.lcmsBeat',
  '    last = [time.monotonic()]',
  '    def on_start(code, offset):',
  '        t = time.monotonic()',
  '        if t - last[0] >= 1.0:',
  '            last[0] = t',
  '            beat()',
  '    mon.register_callback(tool, mon.events.PY_START, on_start)',
  '    for _n, c in codes:',
  '        mon.set_local_events(tool, c, mon.events.PY_START)',
  '    return [n for n, _c in codes]',
  '_lcms_page_beat()'
].join('\n');

function installBeat() {
  self.lcmsBeat = function () { post({ t: 'beat' }); };
  try {
    var hooked = toPlain(py.runPython(BEAT_PY));
    return { hooked: Array.isArray(hooked) ? hooked : [] };
  } catch (e) {
    post({ t: 'log', stream: 'stderr', text: 'heartbeat not installed: ' + errText(e).slice(0, 600) });
    return { hooked: [], error: errText(e).split('\n')[0].slice(0, 200) };
  }
}

function heapBytes() {
  try { return py._module.HEAP8.length; } catch (e) { return null; }
}

// A value from Python: JavaScript already (to_js was applied), or a proxy to convert.
function toPlain(v) {
  if (v && typeof v.toJs === 'function') {
    var out = v.toJs({ dict_converter: Object.fromEntries });
    if (typeof v.destroy === 'function') v.destroy();
    return out;
  }
  return v;
}

// every ArrayBuffer in a reply, to transfer instead of copy
function buffers(v, out, seen) {
  if (!v || typeof v !== 'object') return out;
  if (ArrayBuffer.isView(v)) { if (out.indexOf(v.buffer) < 0) out.push(v.buffer); return out; }
  if (seen.has(v)) return out;
  seen.add(v);
  if (Array.isArray(v)) { for (var i = 0; i < v.length; i++) buffers(v[i], out, seen); return out; }
  for (var k in v) if (Object.prototype.hasOwnProperty.call(v, k)) buffers(v[k], out, seen);
  return out;
}

// ------------------------------------------------------------------ files
// The run (and UV CSV) as read-only WORKERFS files under /in; earlier mounts are dropped.
function mountFiles(files) {
  var FS = py.FS;
  try { FS.unmount('/in'); } catch (e) { /* nothing mounted */ }
  try { FS.rmdir('/in'); } catch (e) { /* not empty or absent */ }
  FS.mkdirTree('/in');
  var list = [], seen = {};
  files.forEach(function (f) {
    if (!f) return;
    if (seen[f.name]) return;
    seen[f.name] = true;
    list.push(f);
  });
  if (list.length) FS.mount(FS.filesystems.WORKERFS, { files: list }, '/in');
  mounted = list.map(function (f) { return f.name; });
}

function prepareArgs(op, args) {
  args = Object.assign({}, args || {});
  if (op === 'open_run') {
    var file = args.file, uv = args.uv_csv;
    if (!file || typeof file.name !== 'string') throw codeError('E_INPUT', 'no file given', '请选择数据文件');
    if (uv && uv.name === file.name) {
      uv = new File([uv], 'uv_' + uv.name, { type: uv.type });
    }
    mountFiles([file, uv]);
    args.path = '/in/' + file.name;
    args.uv_csv = uv ? '/in/' + uv.name : null;
    delete args.file;
  }
  return args;
}

function codeError(code, message, message_zh) {
  var e = new Error(message);
  e.lcms = { code: code, message: message, message_zh: message_zh, detail: '' };
  return e;
}

// ------------------------------------------------------------------ charge networks
function ortModule() {
  if (!ortLoading) {
    ortLoading = Promise.all([rawBytes(ASSETS[NET_ORT.mjs]), rawBytes(ASSETS[NET_ORT.wasm])])
      .then(function (b) {
        return import(blobUrl(b[0])).then(function (ort) {
          ort.env.wasm.wasmBinary = b[1];
          ort.env.wasm.numThreads = 1;   // file:// pages are not cross-origin isolated
          ort.env.wasm.proxy = false;
          return ort;
        });
      });
    ortLoading.catch(function () { ortLoading = null; });
  }
  return ortLoading;
}

function netSession(name) {
  if (!netSessions[name]) {
    var n = (NET_PLAN ? NET_PLAN.networks : []).filter(function (x) { return x.name === name; })[0];
    if (!n) return Promise.reject(new Error('network not packed: ' + name));
    post({ t: 'event', id: currentId, kind: 'progress', ev: { text: 'loading charge network ' + name,
      text_zh: '正在载入电荷网络 ' + name + '（首次使用）…', stage: 'network', network: name } });
    netSessions[name] = Promise.all([ortModule(), rawBytes(ASSETS[n.model])]).then(function (r) {
      return r[0].InferenceSession.create(r[1], { executionProviders: ['wasm'], graphOptimizationLevel: 'all' })
        .then(function (sess) { return { ort: r[0], sess: sess }; });
    });
    netSessions[name].catch(function () { delete netSessions[name]; });
  }
  return netSessions[name];
}

// A network the user loads from files (.onnx with its .json sidecar): Python checks the sidecar
// (check_network: names, view, channels), onnxruntime-web opens the model, which must have the
// input "features" and the outputs "charge_logits" and "apex_logit", and runs it once on zeros of
// the sidecar's shape ([1, in_ch, length]); the logits must hold z_max + 1 classes over the
// length. Only then is it registered (add_network) with its file's SHA-256, for this session.
function hexOf(buf) {
  return Array.prototype.map.call(new Uint8Array(buf), function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
}

function pyStep(op, args) {
  return callPy(op, JSON.stringify(args)).then(function (r) {
    if (!r || !r.ok) {
      var e = new Error((r && r.error && r.error.message) || op + ' failed');
      e.lcms = (r && r.error) || { code: 'E_PY', message: op + ' failed', message_zh: '处理引擎没有返回结果', detail: '' };
      throw e;
    }
    return r.value;
  });
}

function loadNetwork(args) {
  var onnx = args.onnx, checked, bytes, sha;
  if (!onnx || typeof onnx.arrayBuffer !== 'function') return Promise.reject(codeError('E_INPUT', 'no .onnx file given', '请选择网络的 .onnx 文件'));
  if (typeof args.sidecar !== 'string') return Promise.reject(codeError('E_INPUT', 'no .json sidecar given', '请同时选择网络的 .json 侧车文件'));
  return pyStep('check_network', { name: onnx.name, info_text: args.sidecar }).then(function (c) {
    checked = c;
    if (!NET_ORT) throw codeError('E_INPUT', 'this page was built without onnxruntime-web', '此网页版本未内置 onnxruntime-web，不能运行电荷网络。');
    return onnx.arrayBuffer();
  }).then(function (buf) {
    bytes = new Uint8Array(buf);
    return crypto.subtle.digest('SHA-256', bytes);
  }).then(function (d) {
    sha = hexOf(d);
    post({ t: 'event', id: currentId, kind: 'progress', ev: { text: 'checking network ' + checked.name,
      text_zh: '正在检查网络 ' + checked.name + '（试运行一次）…', stage: 'network', network: checked.name } });
    return ortModule();
  }).then(function (ort) {
    return ort.InferenceSession.create(bytes, { executionProviders: ['wasm'], graphOptimizationLevel: 'all' }).catch(function (e) {
      throw codeError('E_INPUT', 'onnxruntime-web cannot open ' + onnx.name + ': ' + errText(e).split('\n')[0],
        '无法打开网络文件 ' + onnx.name + '（不是 onnxruntime-web 能读的 ONNX 模型）。');
    }).then(function (sess) {
      var ins = sess.inputNames || [], outs = sess.outputNames || [];
      if (ins.indexOf('features') < 0 || outs.indexOf('charge_logits') < 0 || outs.indexOf('apex_logit') < 0) {
        throw codeError('E_INPUT', onnx.name + ': inputs ' + ins.join(',') + ', outputs ' + outs.join(',') +
          ' (needs features -> charge_logits, apex_logit)',
          '网络 ' + checked.name + ' 的输入输出名不符（应为 features → charge_logits、apex_logit），不是本程序导出的电荷网络。');
      }
      var C = checked.in_ch, L = checked.length;
      var x = new ort.Tensor('float32', new Float32Array(C * L), [1, C, L]);
      return sess.run({ features: x }).catch(function (e) {
        throw codeError('E_INPUT', onnx.name + ': dry run on [1, ' + C + ', ' + L + '] failed: ' + errText(e).split('\n')[0],
          '网络 ' + checked.name + ' 在侧车文件所说的输入（' + C + ' 个通道 × ' + L + ' 个点）上试运行失败：网络与其 .json 侧车文件不符。');
      }).then(function (out) {
        var lg = out.charge_logits, ax = out.apex_logit;
        var ok = lg && lg.dims && lg.dims.length === 3 && lg.dims[1] === checked.classes && lg.dims[2] === L &&
          ax && ax.dims && ax.dims[ax.dims.length - 1] === L;
        var got = lg && lg.dims ? lg.dims.join('×') : '?';
        if (lg && lg.dispose) lg.dispose();
        if (ax && ax.dispose) ax.dispose();
        if (!ok) {
          throw codeError('E_INPUT', onnx.name + ': charge_logits ' + got + ', expected 1×' + checked.classes + '×' + L,
            '网络 ' + checked.name + ' 输出的电荷类别为 ' + got + '，与侧车文件的 z_max（应为 1×' + checked.classes + '×' + L + '）不符。');
        }
        return { ort: ort, sess: sess };
      });
    });
  }).then(function (s) {
    netSessions[checked.name] = Promise.resolve(s);
    return pyStep('add_network', { name: checked.name, info: checked.info, sha256: sha, file: onnx.name });
  }).then(function (choice) {
    return { choice: choice, name: checked.name, sha256: sha, view: checked.info.view, z_max: checked.info.z_max,
      in_ch: checked.in_ch, size: bytes.length };
  });
}

function handleLoadNetwork(m) {
  currentId = m.id;
  var t0 = performance.now();
  return loadNetwork(m.args || {}).then(function (v) {
    post({ t: 'reply', id: m.id, ok: true, value: v, ms: Math.round(performance.now() - t0), heap: heapBytes() });
  }, function (e) {
    post({ t: 'reply', id: m.id, ok: false, error: e.lcms || { code: 'E_INPUT', message: errText(e).split('\n')[0], message_zh: '网络无法载入：' + errText(e).split('\n')[0], detail: errText(e) } });
  }).then(function () { currentId = null; });
}

// feats: Python's float32 array [C, L] (a PyProxy, read before this returns); resolves
// {z1, p1, z2, p2, apex} for the first n bins (LCMS_NET.top2 of net_core.js)
self.lcmsNet = function (name, feats, n) {
  var buf = feats.getBuffer('f32');
  var shape, data;
  try {
    shape = buf.shape.slice();
    data = new Float32Array(buf.data);
  } finally {
    buf.release();
  }
  post({ t: 'beat' });
  return netSession(name).then(function (s) {
    var input = new s.ort.Tensor('float32', data, [1, shape[0], shape[1]]);
    return s.sess.run({ features: input }).then(function (out) {
      var logits = out.charge_logits, apex = out.apex_logit;
      try {
        var r = self.LCMS_NET.top2(logits.data, logits.dims[1], logits.dims[2], apex.data, n);
        post({ t: 'beat' });
        return r;
      } finally {
        if (logits.dispose) logits.dispose();
        if (apex.dispose) apex.dispose();
      }
    });
  });
};

// ------------------------------------------------------------------ calls
function callPy(op, argsJson) {
  var fn = entry.call;
  var r = typeof fn.callPromising === 'function' ? fn.callPromising(op, argsJson) : fn(op, argsJson);
  return Promise.resolve(r).then(toPlain);
}

function handleCall(m) {
  currentId = m.id;
  var noViewstore = !!(m.args && m.args._no_viewstore);
  var args;
  try {
    args = prepareArgs(m.op, m.args);
    delete args._no_viewstore;
  } catch (e) {
    post({ t: 'reply', id: m.id, ok: false, error: e.lcms || { code: 'E_PY', message: errText(e), message_zh: '请求无效', detail: errText(e) } });
    return Promise.resolve();
  }
  var t0 = performance.now();
  return callPy(m.op, JSON.stringify(args)).then(function (r) {
    if (!r || !r.ok) {
      post({ t: 'reply', id: m.id, ok: false, error: (r && r.error) || { code: 'E_PY', message: 'no reply', message_zh: '处理引擎没有返回结果', detail: '' }, ms: Math.round(performance.now() - t0), heap: heapBytes() });
      return;
    }
    var after = Promise.resolve(null);
    if ((m.op === 'open_run' && !noViewstore) || m.op === 'process') {
      after = postViewstore(m.id, m.op === 'process' ? 'processed' : 'opened');
    }
    return after.then(function (vsMs) {
      // the heap size goes with the reply, so that a look at it right after the call is current
      var reply = { t: 'reply', id: m.id, ok: true, value: r.value, ms: Math.round(performance.now() - t0), heap: heapBytes() };
      if (vsMs != null) reply.viewstore_ms = vsMs;
      post(reply, buffers(r.value, [], new Set()));
    });
  }).catch(function (e) {
    // an exception that left Python's own error handling: Pyodide itself failed (memory, a
    // fatal error); the page starts a fresh worker
    var text = errText(e);
    var mem = /memory|RangeError|Aborted\(OOM\)|out of bounds|allocation failed/i.test(text);
    post({
      t: 'reply', id: m.id, ok: false, error: {
        code: mem ? 'E_MEM' : 'E_PY', message: text.split('\n')[0].slice(0, 400),
        message_zh: mem ? '内存不足。请关闭其他标签页，或设置分析时间窗后重试。' : '处理引擎发生内部错误。',
        detail: text, fatal: true
      }
    });
  }).then(function () {
    currentId = null;
    post({ t: 'heap', bytes: heapBytes() });
  });
}

// The run's arrays for the View worker (posted before the reply; transferred). A failure here
// does not fail the call: the View worker keeps what it holds and the page is told. Resolves the
// time it took (ms).
function postViewstore(id, source) {
  var t = performance.now();
  return callPy('viewstore', '{}').then(function (vs) {
    if (vs && vs.ok) {
      post({ t: 'viewstore', id: id, source: (vs.value && vs.value.source) || source, store: vs.value },
        buffers(vs.value, [], new Set()));
    } else {
      post({ t: 'event', id: id, kind: 'viewstore-error', ev: (vs && vs.error) || {} });
    }
    return Math.round(performance.now() - t);
  }, function (e) {
    post({ t: 'event', id: id, kind: 'viewstore-error', ev: { code: 'E_PY', message: errText(e).split('\n')[0], detail: errText(e) } });
    return Math.round(performance.now() - t);
  });
}

// Python's progress callback lands here synchronously and is posted at once.
self.lcmsEvent = function (kind, json) {
  var ev;
  try { ev = JSON.parse(json); } catch (e) { ev = { text: String(json) }; }
  post({ t: 'event', id: currentId, kind: String(kind), ev: ev });
};

self.onmessage = function (e) {
  var m = e.data || {};
  if (m.t === 'boot') {
    queue = queue.then(function () { return boot(m); }).catch(function (err) {
      if (err && err.assets) {
        post({ t: 'boot-error', code: 'E_ASSETS', message_zh: '资源文件无法读取，请重新复制整个文件夹。', detail: errText(err) });
      } else {
        post({ t: 'boot-error', code: 'E_PY', message_zh: '处理引擎无法启动（浏览器策略或版本）。', detail: errText(err) });
      }
    });
  } else if (m.t === 'call') {
    queue = queue.then(function () {
      if (!entry) {
        post({ t: 'reply', id: m.id, ok: false, error: { code: 'E_PY', message: 'engine not started', message_zh: '处理引擎尚未启动', detail: '' } });
        return;
      }
      return m.op === 'load_network' ? handleLoadNetwork(m) : handleCall(m);
    });
  }
};

post({ t: 'hello', at: now() });
