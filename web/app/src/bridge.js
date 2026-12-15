/*
 * Main-thread side of the offline lcmsdeconv page's workers (classic script, after boot.js).
 *
 *   LCMS.api   the Python worker (lcmsdeconv in Pyodide): boot, methods, settings, openRun,
 *              process, target, matchTarget, finalResults, exportFile, cancel. Every call
 *              returns a Promise; errors reject with {code, message, message_zh, detail}.
 *   LCMS.view  the View worker (plain JavaScript on the run's raw arrays): chromatograms, eic,
 *              spectrum, scanAt; it answers while Python is busy.
 *   LCMS.saveFile(bytes|Blob|string, filename, mime)   "save as" dialog where the browser has
 *              one, else a download. Resolves {saved, method, name} (name as saved, with the
 *              type's extension added to a name that has none) or {saved:false, cancelled}.
 *
 * Workers start from Blob/data URLs made from the packed worker sources (file:// cannot start a
 * worker from a file): the Python worker as a data: module worker, else as a classic blob:
 * worker (also when Pyodide fails to boot in the module worker); the View worker as a classic
 * blob: worker. Cancel terminates the Python worker (or its boot) and boots a fresh one, which
 * opens the last run again before it takes requests, so that processing can be repeated at once.
 *
 * Error codes: those of the Python side (E_INPUT, E_POLARITY, E_METHOD, E_READ, E_MEM, E_PY),
 * E_CANCELLED, and E_ASSETS (the packed files are missing, damaged or of another build).
 * Events on LCMS.bus: boot:progress, boot:ready, boot:error, boot:warning, run:opened,
 * process:progress, process:done, process:error.
 */
(function () {
  'use strict';

  var LCMS = window.LCMS = window.LCMS || {};
  LCMS.bus = LCMS.bus || makeBus();

  function makeBus() {
    var m = new Map();
    return {
      on: function (name, fn) { if (!m.has(name)) m.set(name, new Set()); m.get(name).add(fn); },
      off: function (name, fn) { if (m.has(name)) m.get(name).delete(fn); },
      emit: function (name, payload) {
        if (!m.has(name)) return;
        Array.from(m.get(name)).forEach(function (fn) {
          try { fn(payload); } catch (e) { setTimeout(function () { throw e; }); }
        });
      }
    };
  }
  function emit(name, payload) { LCMS.bus.emit(name, payload); }

  function apiError(code, message, message_zh, detail) {
    return { code: code, message: message || code, message_zh: message_zh || message || code, detail: detail || '' };
  }
  function asError(e, fallbackZh) {
    if (e && e.code && e.message_zh) return e;
    var text = String((e && (e.stack || e.message)) || e);
    return apiError('E_PY', text.split('\n')[0], fallbackZh || '发生内部错误', text);
  }

  // ------------------------------------------------------------------ worker sources
  function workerSource(which) {
    return LCMS.assets.ready.then(function () {
      var M = LCMS.assets.manifest();
      return LCMS.assets.text(M.boot.workers[which]);
    });
  }

  // a worker that says hello within the time, or null
  function tryWorker(kind, src, ms) {
    return new Promise(function (resolve) {
      var w, url = null, done = false, timer;
      function finish(ok) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        if (!ok) { try { w && w.terminate(); } catch (e) { /* gone */ } if (url) URL.revokeObjectURL(url); }
        resolve(ok ? { worker: w, url: url, route: kind } : null);
      }
      try {
        if (kind === 'module') {
          w = new Worker('data:text/javascript;charset=utf-8,' + encodeURIComponent(src), { type: 'module' });
        } else {
          url = URL.createObjectURL(new Blob([src], { type: 'text/javascript' }));
          w = new Worker(url);
        }
      } catch (e) { finish(false); return; }
      timer = setTimeout(function () { finish(false); }, ms);
      w.onmessage = function (e) { if (e.data && e.data.t === 'hello') finish(true); };
      w.onerror = function (e) { if (e && e.preventDefault) e.preventDefault(); finish(false); };
    });
  }

  // ------------------------------------------------------------------ Python worker
  var PY = {
    worker: null, route: null, booting: null, abortBoot: null, versions: null, bootMs: null, heap: null,
    pending: new Map(), nextId: 1, lastOpen: null, generation: 0, logs: [], routeErrors: []
  };

  function cancelledError() { return apiError('E_CANCELLED', 'cancelled', '已取消'); }
  function log(text) {
    PY.logs.push(text);
    if (PY.logs.length > 200) PY.logs.shift();
  }

  // Start the worker on one route and boot Pyodide in it. Resolves the worker's 'ready'
  // message, or null when the browser refuses this route before the worker says hello.
  function bootOn(route, src, gen) {
    return tryWorker(route, src, 8000).then(function (h) {
      if (!h) return null;
      if (gen !== PY.generation) { h.worker.terminate(); throw cancelledError(); }
      var w = h.worker;
      PY.worker = w;
      PY.route = route;
      var M = LCMS.assets.manifest();
      var assets = {};
      Object.keys(M.assets).forEach(function (id) {
        var a = M.assets[id];
        if (a.kind === 'worker') return;
        var s = LCMS.assets.stored(id);
        assets[id] = { blob: s.blob, gz: s.gz, name: s.name, kind: s.kind };
      });
      return new Promise(function (resolve, reject) {
        // messages of a worker that has been replaced (cancel, route retry) are dropped
        w.onmessage = function (e) { if (w === PY.worker) onPyMessage(e.data, resolve, reject); };
        w.onerror = function (e) {
          if (e && e.preventDefault) e.preventDefault();
          if (w !== PY.worker) return;
          var err = apiError('E_PY', 'worker error: ' + (e && e.message), '处理引擎发生错误并已停止。', e && e.message);
          reject(err);
          failAll(err);
        };
        w.onmessageerror = function () {
          if (w === PY.worker) reject(apiError('E_PY', 'messageerror', '处理引擎通信失败'));
        };
        w.postMessage({ t: 'boot', route: route, build: M.build, plan: M.boot, assets: assets });
      });
    });
  }

  // The routes in order (module worker from a data: URL, then classic worker from a blob: URL).
  // A route is left for the next one when the worker does not start, and also when Pyodide
  // fails to boot in it (a policy may allow the worker but not what Pyodide does inside);
  // damaged assets and a cancel are not retried.
  function startWorker(src, gen) {
    var routes = (LCMS.config && LCMS.config.workerRoutes) || ['module', 'classic'];
    var i = 0, firstError = null;
    PY.routeErrors = [];
    function next() {
      if (gen !== PY.generation) return Promise.reject(cancelledError());
      if (i >= routes.length) {
        return Promise.reject(firstError || apiError('E_PY', 'no worker route',
          '处理引擎无法启动（浏览器不允许启动后台线程）。请把诊断信息发给维护人员。'));
      }
      var route = routes[i++];
      return bootOn(route, src, gen).then(function (ready) {
        if (!ready) { PY.routeErrors.push({ route: route, error: 'no hello' }); return next(); }
        return ready;
      }, function (e) {
        if (gen !== PY.generation || (e && e.code === 'E_CANCELLED')) throw cancelledError();
        if (PY.worker) { try { PY.worker.terminate(); } catch (x) { /* gone */ } }
        PY.worker = null;
        if (e && e.code === 'E_ASSETS') throw e;
        firstError = firstError || e;
        PY.routeErrors.push({ route: route, error: (e && (e.detail || e.message)) || String(e) });
        log('boot on route ' + route + ' failed: ' + ((e && (e.detail || e.message)) || e));
        return next();
      });
    }
    return next();
  }

  // One boot: the worker, Pyodide, and the run that was open before a cancel. Callers wait for
  // all of it, so no request reaches a fresh worker before the run is open there again.
  function startPython() {
    var gen = ++PY.generation;
    var tStart = performance.now();
    var abort;
    var aborted = new Promise(function (resolve, reject) { abort = reject; });
    aborted.catch(function () { /* settles the race below */ });
    PY.abortBoot = function (err) { abort(err); };
    var work = Promise.resolve(LCMS.assets.ready || LCMS.assets.load()).then(function () {
      return workerSource('python');
    }).then(function (src) {
      return startWorker(src, gen);
    }).then(function (ready) {
      if (gen !== PY.generation) throw cancelledError();
      if (!PY.lastOpen) return ready;
      return send('open_run', Object.assign({}, PY.lastOpen, { _no_viewstore: true })).then(function () {
        return ready;
      }, function (e) {
        if (e && e.code === 'E_CANCELLED') throw e;
        emit('boot:warning', { message_zh: '处理引擎已重新启动，但数据文件未能重新打开，请重新选择文件。',
          detail: (e && (e.detail || e.message)) || String(e) });
        return ready;
      });
    }).then(function (ready) {
      if (gen !== PY.generation) throw cancelledError();
      PY.abortBoot = null;
      PY.versions = ready.versions;
      PY.bootMs = Math.round(performance.now() - tStart);
      emit('boot:ready', { versions: ready.versions, boot_ms: PY.bootMs, route: PY.route });
      return { versions: ready.versions, boot_ms: PY.bootMs, route: PY.route };
    });
    var p = Promise.race([work, aborted]);
    p.catch(function (e) {
      if (e && e.code === 'E_CANCELLED') return;
      emit('boot:error', { message_zh: (e && e.message_zh) || '处理引擎无法启动。', detail: (e && (e.detail || e.message)) || String(e) });
    });
    return p;
  }

  function onPyMessage(m, resolveBoot, rejectBoot) {
    if (!m) return;
    var p;
    switch (m.t) {
      case 'progress':
        emit('boot:progress', { stage: m.stage, done: m.done, total: m.total, text_zh: m.text_zh });
        break;
      case 'ready':
        resolveBoot(m);
        break;
      case 'boot-error':
        rejectBoot(apiError(m.code || 'E_PY', 'boot failed: ' + String(m.detail || '').split('\n')[0], m.message_zh, m.detail));
        break;
      case 'log':
        log(m.text);
        break;
      case 'heap':
        PY.heap = m.bytes;
        break;
      case 'event':
        p = PY.pending.get(m.id);
        if (m.kind === 'progress') {
          var ev = m.ev || {};
          if (p && p.onProgress) { try { p.onProgress(ev); } catch (e) { setTimeout(function () { throw e; }); } }
          if (p && p.op === 'process') emit('process:progress', ev);
        }
        break;
      case 'viewstore':
        VIEW.load(m.store);
        break;
      case 'reply':
        p = PY.pending.get(m.id);
        if (!p) break;
        PY.pending.delete(m.id);
        if (m.ok) p.resolve(m.value);
        else p.reject(m.error || apiError('E_PY', 'failed', '处理失败'));
        break;
    }
  }

  function failAll(err) {
    PY.pending.forEach(function (p) { p.reject(err); });
    PY.pending.clear();
  }

  function boot() {
    if (!PY.booting) PY.booting = startPython();
    return PY.booting;
  }

  // one request to the booted worker, sent at once
  function send(op, args, onProgress, transfer) {
    return new Promise(function (resolve, reject) {
      if (!PY.worker) { reject(cancelledError()); return; }
      var id = PY.nextId++;
      PY.pending.set(id, { resolve: resolve, reject: reject, onProgress: onProgress, op: op });
      try {
        PY.worker.postMessage({ t: 'call', id: id, op: op, args: args || {} }, transfer || []);
      } catch (e) {
        PY.pending.delete(id);
        reject(asError(e, '无法把请求发送给处理引擎'));
      }
    });
  }

  // one request to Python; booted first if need be
  function call(op, args, onProgress, transfer) {
    return boot().then(function () { return send(op, args, onProgress, transfer); });
  }

  // Stops whatever Python is doing (or booting) and starts a fresh worker, which opens the last
  // run again before it takes requests; the View worker keeps its data.
  function cancel() {
    var err = cancelledError();
    PY.generation++;
    if (PY.abortBoot) { PY.abortBoot(err); PY.abortBoot = null; }
    if (PY.worker) { try { PY.worker.terminate(); } catch (e) { /* gone */ } }
    PY.worker = null;
    PY.booting = null;
    failAll(err);
    boot().catch(function () { /* reported by boot:error or the next call */ });
    return Promise.resolve({ cancelled: true });
  }

  LCMS.api = {
    boot: boot,
    methods: function () { return call('methods', {}); },
    settings: function (methodYaml) { return call('settings', { method_yaml: methodYaml }); },
    openRun: function (file, opts) {
      opts = opts || {};
      var args = { file: file, uv_csv: opts.uvCsv || null, aliases: opts.aliases || null,
        assume_polarity: opts.assumePolarity || null };
      VIEW.clear();
      return call('open_run', args).then(function (info) {
        PY.lastOpen = args;
        emit('run:opened', { runInfo: info });
        return info;
      });
    },
    process: function (opts, onProgress) {
      opts = opts || {};
      var args = {
        method_yaml: opts.methodYaml, overrides: opts.overrides || {},
        merge_adduct_forms: opts.mergeAdductForms == null ? null : !!opts.mergeAdductForms,
        split_isobaric_forms: opts.splitIsobaricForms == null ? null : !!opts.splitIsobaricForms,
        rt_window: opts.rtWindow || null
      };
      var lock = navigator.locks && navigator.locks.request
        ? function (fn) { return navigator.locks.request('lcmsdeconv-processing', fn); }
        : function (fn) { return fn(); };
      return lock(function () { return call('process', args, onProgress); }).then(function (bundle) {
        emit('process:done', { bundle: bundle });
        return bundle;
      }, function (e) {
        var err = asError(e, '处理失败');
        emit('process:error', { code: err.code, message_zh: err.message_zh, detail: err.detail });
        throw err;
      });
    },
    target: function (spec) { return call('target', { spec: spec }); },
    matchTarget: function (spec, tol) {
      tol = tol || {};
      return call('match_target', { spec: spec, tol_da: tol.tolDa == null ? null : tol.tolDa,
        tol_ppm: tol.tolPpm == null ? null : tol.tolPpm });
    },
    finalResults: function (review, options) { return call('final_results', { review: review || {}, options: options || {} }); },
    exportFile: function (kind, o) {
      o = o || {};
      return call('export', { kind: kind, review: o.review || {}, options: o.options || {} });
    },
    cancel: cancel,
    call: call,
    stats: function () {
      return { route: PY.route, boot_ms: PY.bootMs, heap_bytes: PY.heap, versions: PY.versions,
        busy: PY.pending.size, route_errors: PY.routeErrors.slice(), assets: LCMS.assets.stats ? LCMS.assets.stats() : null, view: VIEW.info };
    },
    logs: function () { return PY.logs.slice(); }
  };

  // ------------------------------------------------------------------ View worker
  var VIEW = {
    worker: null, starting: null, pending: new Map(), nextId: 1, info: null, loaded: null,
    start: function () {
      if (VIEW.starting) return VIEW.starting;
      VIEW.starting = workerSource('view').then(function (src) {
        var url = URL.createObjectURL(new Blob([src], { type: 'text/javascript' }));
        var w = new Worker(url);
        w.onmessage = function (e) {
          var m = e.data || {};
          if (m.t === 'loaded') {
            VIEW.info = m.info;
            if (VIEW.loaded) { VIEW.loaded.resolve(m.info); }
            return;
          }
          if (m.t !== 'r') return;
          var p = VIEW.pending.get(m.id);
          if (!p) return;
          VIEW.pending.delete(m.id);
          if (m.ok) p.resolve(m.value); else p.reject(m.error);
        };
        w.onerror = function (e) {
          if (e && e.preventDefault) e.preventDefault();
          var err = apiError('E_PY', 'view worker error: ' + (e && e.message), '图形查询线程出错');
          VIEW.pending.forEach(function (p) { p.reject(err); });
          VIEW.pending.clear();
        };
        VIEW.worker = w;
        return w;
      });
      return VIEW.starting;
    },
    load: function (store) {
      var transfer = [];
      ['rt', 'pol', 'off', 'mz', 'inten'].forEach(function (k) {
        if (store[k] && store[k].buffer && transfer.indexOf(store[k].buffer) < 0) transfer.push(store[k].buffer);
      });
      (store.chrom || []).forEach(function (c) {
        ['t', 'y'].forEach(function (k) { if (c[k] && c[k].buffer && transfer.indexOf(c[k].buffer) < 0) transfer.push(c[k].buffer); });
      });
      var d = {};
      d.promise = new Promise(function (resolve) { d.resolve = resolve; });
      VIEW.loaded = d;
      VIEW.start().then(function (w) { w.postMessage({ t: 'load', store: store }, transfer); });
    },
    clear: function () {
      VIEW.info = null;
      VIEW.loaded = null;
      if (VIEW.worker) VIEW.worker.postMessage({ t: 'clear' });
    },
    q: function (op, args) {
      if (!VIEW.loaded) return Promise.reject(apiError('E_INPUT', 'no run open', '尚未打开数据文件'));
      return VIEW.loaded.promise.then(function () {
        return new Promise(function (resolve, reject) {
          var id = VIEW.nextId++;
          VIEW.pending.set(id, { resolve: resolve, reject: reject });
          VIEW.worker.postMessage({ t: 'q', id: id, op: op, args: args || {} });
        });
      });
    }
  };

  LCMS.view = {
    ready: function () { return !!VIEW.info; },
    info: function () { return VIEW.info; },
    whenLoaded: function () { return VIEW.loaded ? VIEW.loaded.promise : Promise.reject(apiError('E_INPUT', 'no run open', '尚未打开数据文件')); },
    chromatograms: function () { return VIEW.q('chromatograms', {}); },
    eic: function (mzLo, mzHi, o) {
      o = o || {};
      return VIEW.q('eic', { mzLo: mzLo, mzHi: mzHi, polarity: o.polarity, rtRange: o.rtRange || null });
    },
    spectrum: function (rtLo, rtHi, o) {
      o = o || {};
      return VIEW.q('spectrum', { rtLo: rtLo, rtHi: rtHi, polarity: o.polarity, mzRange: o.mzRange || null, maxPoints: o.maxPoints || 8000 });
    },
    scanAt: function (rt, o) { o = o || {}; return VIEW.q('scanAt', { rt: rt, polarity: o.polarity }); }
  };

  // ------------------------------------------------------------------ saving files
  var TYPES = {
    'image/png': ['PNG 图片', '.png'], 'image/svg+xml': ['SVG 矢量图', '.svg'],
    'text/csv': ['CSV 表格', '.csv'], 'application/json': ['JSON 文件', '.json'],
    'application/pdf': ['PDF 文件', '.pdf'], 'text/plain': ['文本文件', '.txt'],
    'text/html': ['HTML 文件', '.html'],
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ['Excel 工作簿', '.xlsx'],
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': ['Word 文档', '.docx']
  };

  function toBlob(data, mime) {
    if (data instanceof Blob) return mime && !data.type ? new Blob([data], { type: mime }) : data;
    if (typeof data === 'string') return new Blob([data], { type: mime || 'text/plain;charset=utf-8' });
    if (data instanceof ArrayBuffer || ArrayBuffer.isView(data)) return new Blob([data], { type: mime || 'application/octet-stream' });
    return new Blob([JSON.stringify(data, null, 1)], { type: mime || 'application/json' });
  }

  function download(blob, filename) {
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.style.display = 'none';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 60000);
    return { saved: true, method: 'download', name: filename };
  }

  // The name the file is saved under: characters Windows refuses replaced, and the extension of
  // the type added when the name has none (the browser would add it to a download anyway).
  function fileName(filename, type) {
    var name = String(filename || '').replace(/[\\/:*?"<>|\u0000-\u001f]+/g, '_').replace(/^[\s.]+|[\s.]+$/g, '');
    if (!name) name = 'lcmsdeconv-export';
    var t = TYPES[type];
    if (t && !/\.[A-Za-z0-9]{1,5}$/.test(name)) name += t[1];
    return name;
  }

  function saveFile(data, filename, mime) {
    var base = String(mime || '').split(';')[0].trim().toLowerCase();
    var blob = toBlob(data, base || mime);
    base = base || String(blob.type || '').split(';')[0].trim().toLowerCase();
    filename = fileName(filename, base);
    if (typeof window.showSaveFilePicker !== 'function' || (LCMS.config && LCMS.config.noSavePicker)) {
      return Promise.resolve(download(blob, filename));
    }
    var ext = (filename.match(/\.[A-Za-z0-9]+$/) || [''])[0].toLowerCase();
    var t = TYPES[base] || (ext ? ['文件', ext] : null);
    var opts = { suggestedName: filename };
    if (t && base) { var acc = {}; acc[base] = [ext || t[1]]; opts.types = [{ description: t[0], accept: acc }]; }
    return window.showSaveFilePicker(opts).then(function (h) {
      return h.createWritable().then(function (w) {
        return w.write(blob).then(function () { return w.close(); });
      }).then(function () { return { saved: true, method: 'picker', name: h.name }; });
    }, function (e) {
      if (e && e.name === 'AbortError') return { saved: false, cancelled: true };
      // no user gesture left (e.g. after a long export) or the dialog refused: download instead
      return download(blob, filename);
    });
  }

  LCMS.saveFile = saveFile;
})();
