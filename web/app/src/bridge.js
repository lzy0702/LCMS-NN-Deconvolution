/*
 * Main-thread side of the offline lcmsdeconv page's workers (classic script, after boot.js).
 *
 *   LCMS.api   the Python worker (lcmsdeconv in Pyodide): boot, methods, settings, openRun,
 *              process, target, matchTarget, finalResults, exportFile, cancel; health and
 *              keepWaiting (the stall watch, below). Every call returns a Promise; errors reject
 *              with {code, message, message_zh, detail}.
 *   LCMS.view  the View worker (plain JavaScript on the run's raw arrays): chromatograms, eic,
 *              spectrum, scanAt, heatmap (2D maps, heatmap_core.js), tic (TIC without
 *              background ions and their suggestions, tic_core.js) and sumSpectrum (a species'
 *              averaged spectrum at full resolution for a zoomed m/z range, spectrum_core.js);
 *              it answers while Python is busy. After processing it holds the run as processing read it (the polarity
 *              stated then, the lock-mass correction): the Python worker posts that store before
 *              its reply, so a query made once process:done has fired reads it; queries made
 *              while a store is on its way wait for it. openRun and process resolve (and
 *              run:opened / process:done are emitted) once the View worker has taken the new
 *              store (or failed to; the wait is cut off after LCMS.config.viewSettleMs, 30 s), so
 *              from then on LCMS.view.ready() is true and LCMS.view.info() describes that store.
 *              ready() and info() are synchronous (a boolean, the info object or null);
 *              whenLoaded() is the Promise of the newest store's info.
 *   LCMS.saveFile(bytes|Blob|string, filename, mime)   "save as" dialog where the browser has
 *              one, else a download. Resolves {saved, method, name} (name as saved, with the
 *              type's extension added to a name that has none) or {saved:false, cancelled}.
 *
 * Workers start from Blob/data URLs made from the packed worker sources (file:// cannot start a
 * worker from a file): the Python worker as a data: module worker, else as a classic blob:
 * worker (also when Pyodide fails to boot in the module worker); the View worker as a classic
 * blob: worker. Cancel terminates the Python worker (or its boot) and boots a fresh one, which
 * opens the last run again before it takes requests, so that processing can be repeated at once.
 * A call that fails with E_MEM (or a failure of Pyodide itself) restarts the worker the same way.
 *
 * Stall watch: Python runs long synchronous steps, so the Python worker can post only what
 * Python hands it (progress texts, and a heartbeat at most once a second while the fit runs).
 * While a call is pending, the time since the worker's last message is counted only while the
 * page is visible: a hidden tab's timers are throttled (about once a minute) while workers run
 * on, so hidden time never counts towards a stall; the count starts again when the page is shown.
 * Past the threshold (LCMS.config.stallMs, default 5 min, or 4 x the longest silence seen so far,
 * whichever is longer) engine:stalled is emitted once; the next message emits engine:resumed.
 * Nothing is stopped automatically.
 *
 * Error codes: those of the Python side (E_INPUT, E_POLARITY, E_METHOD, E_READ, E_MEM, E_PY),
 * E_CANCELLED, E_ASSETS (the packed files are missing, damaged or of another build) and, for
 * view queries replaced by a newer one on the same channel, E_STALE.
 * Events on LCMS.bus: boot:progress, boot:ready, boot:error, boot:warning, run:opened,
 * run:closed {reason: 'reopen_failed', after: 'cancel' | 'E_MEM' | 'fatal' | 'restart',
 * message_zh, detail}, process:progress, process:done, process:error,
 * results:dropped {reason: 'E_MEM' | 'fatal', code, op, message_zh}, engine:stalled {op,
 * quiet_ms, counted_ms, threshold_ms, last_text, message_zh}, engine:resumed {op, quiet_ms}.
 * LCMS.config: workerRoutes, noSavePicker, stallMs, stallCheckMs, viewSettleMs.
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
  function cfg(name, dflt) {
    var c = LCMS.config || {};
    return c[name] != null ? c[name] : dflt;
  }

  function apiError(code, message, message_zh, detail) {
    return { code: code, message: message || code, message_zh: message_zh || message || code, detail: detail || '' };
  }
  function asError(e, fallbackZh) {
    if (e && e.code && e.message_zh) return e;
    var text = String((e && (e.stack || e.message)) || e);
    return apiError('E_PY', text.split('\n')[0], fallbackZh || '发生内部错误', text);
  }
  function noRunError() { return apiError('E_INPUT', 'no run open', '尚未打开数据文件'); }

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
    pending: new Map(), nextId: 1, lastOpen: null, generation: 0, logs: [], routeErrors: [],
    restartCause: null, beat: null, viewstoreMs: null,
    // the comb profiles and networks loaded from files: loaded again into a fresh worker
    sideLoads: []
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
    var routes = cfg('workerRoutes', ['module', 'classic']);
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

  var RUN_CLOSED_ZH = '处理引擎已重新启动，但数据文件未能重新打开，请重新选择文件。';

  // One boot: the worker, Pyodide, and the run that was open before a restart. Callers wait for
  // all of it, so no request reaches a fresh worker before the run is open there again.
  function startPython() {
    var gen = ++PY.generation;
    var tStart = performance.now();
    var abort;
    var aborted = new Promise(function (resolve, reject) { abort = reject; });
    aborted.catch(function () { /* settles the race below */ });
    PY.abortBoot = function (err) { abort(err); };
    watchUpdate();
    var work = Promise.resolve(LCMS.assets.ready || LCMS.assets.load()).then(function () {
      return workerSource('python');
    }).then(function (src) {
      return startWorker(src, gen);
    }).then(function (ready) {
      if (gen !== PY.generation) throw cancelledError();
      if (!PY.lastOpen) return ready;
      var cause = PY.restartCause;
      return send('open_run', Object.assign({}, PY.lastOpen, { _no_viewstore: true })).then(function () {
        return ready;
      }, function (e) {
        if (e && e.code === 'E_CANCELLED') throw e;
        var detail = (e && (e.detail || e.message)) || String(e);
        PY.lastOpen = null;
        emit('boot:warning', { message_zh: RUN_CLOSED_ZH, detail: detail });
        emit('run:closed', { reason: 'reopen_failed', after: cause || 'restart', message_zh: RUN_CLOSED_ZH, detail: detail });
        return ready;
      });
    }).then(function (ready) {
      if (gen !== PY.generation) throw cancelledError();
      // what was loaded from files before a restart, loaded again (in the order it was loaded)
      var chain = Promise.resolve();
      PY.sideLoads.forEach(function (s) {
        chain = chain.then(function () { return send(s.op, s.args); }).catch(function (e) {
          if (e && e.code === 'E_CANCELLED') throw e;
          emit('boot:warning', { message_zh: '重新启动后未能再次载入 ' + s.label + '：' + ((e && e.message_zh) || ''), detail: (e && (e.detail || e.message)) || String(e) });
        });
      });
      return chain.then(function () { return ready; });
    }).then(function (ready) {
      if (gen !== PY.generation) throw cancelledError();
      PY.abortBoot = null;
      PY.restartCause = null;
      PY.versions = ready.versions;
      PY.beat = ready.beat || null;
      PY.bootMs = Math.round(performance.now() - tStart);
      watchUpdate();
      emit('boot:ready', { versions: ready.versions, boot_ms: PY.bootMs, route: PY.route });
      return { versions: ready.versions, boot_ms: PY.bootMs, route: PY.route };
    });
    var p = Promise.race([work, aborted]);
    p.catch(function (e) {
      if (gen === PY.generation) { PY.abortBoot = null; watchUpdate(); }
      if (e && e.code === 'E_CANCELLED') return;
      emit('boot:error', { message_zh: (e && e.message_zh) || '处理引擎无法启动。', detail: (e && (e.detail || e.message)) || String(e) });
    });
    return p;
  }

  function onPyMessage(m, resolveBoot, rejectBoot) {
    if (!m) return;
    heard(m);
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
      case 'beat':
        break;
      case 'event':
        p = PY.pending.get(m.id);
        if (m.kind === 'progress') {
          var ev = m.ev || {};
          if (ev.text) WATCH.lastText = String(ev.text);
          if (p && p.onProgress) { try { p.onProgress(ev); } catch (e) { setTimeout(function () { throw e; }); } }
          if (p && p.op === 'process') emit('process:progress', ev);
        } else if (m.kind === 'viewstore-error') {
          var ve = m.ev || {};
          log('view store not posted: ' + (ve.message || ve.code || ''));
          emit('boot:warning', {
            message_zh: '原始数据视图未能更新，自由浏览与二维图显示的可能仍是之前读取的数据。',
            detail: ve.detail || ve.message || ''
          });
        }
        break;
      case 'viewstore':
        VIEW.load(m.store, m.source || (m.store && m.store.source) || null);
        break;
      case 'reply':
        p = PY.pending.get(m.id);
        if (!p) break;
        PY.pending.delete(m.id);
        watchUpdate();
        if (m.viewstore_ms != null) PY.viewstoreMs = m.viewstore_ms;
        if (typeof m.heap === 'number') PY.heap = m.heap;
        if (m.ok) p.resolve(m.value);
        else {
          var err = m.error || apiError('E_PY', 'failed', '处理失败');
          p.reject(err);
          if (err.code === 'E_MEM' || err.fatal) restartAfter(err, p.op);
        }
        break;
    }
  }

  function failAll(err) {
    PY.pending.forEach(function (p) { p.reject(err); });
    PY.pending.clear();
    watchUpdate();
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
      watchUpdate();
      try {
        PY.worker.postMessage({ t: 'call', id: id, op: op, args: args || {} }, transfer || []);
      } catch (e) {
        PY.pending.delete(id);
        watchUpdate();
        reject(asError(e, '无法把请求发送给处理引擎'));
      }
    });
  }

  // one request to Python; booted first if need be
  function call(op, args, onProgress, transfer) {
    return boot().then(function () { return send(op, args, onProgress, transfer); });
  }

  // Ends the worker (or its boot) and boots a fresh one, which opens the last run again before
  // it takes requests; the View worker keeps its data. The calls still waiting get `err`.
  function restartWorker(err, cause) {
    PY.generation++;
    PY.restartCause = cause;
    if (PY.abortBoot) { PY.abortBoot(err); PY.abortBoot = null; }
    if (PY.worker) { try { PY.worker.terminate(); } catch (e) { /* gone */ } }
    PY.worker = null;
    PY.booting = null;
    failAll(err);
    boot().catch(function () { /* reported by boot:error or the next call */ });
  }

  // Stops whatever Python is doing (or booting) and starts a fresh worker.
  function cancel() {
    restartWorker(cancelledError(), 'cancel');
    return Promise.resolve({ cancelled: true });
  }

  // After a call failed with E_MEM, or Pyodide itself failed: the worker's memory cannot be
  // trusted, so a fresh one is started. Python's results are gone with the old worker:
  // results:dropped tells the page to drop what it shows from them.
  function restartAfter(err, op) {
    var mem = err.code === 'E_MEM';
    var reason = mem ? 'E_MEM' : 'fatal';
    var zh = mem ? '内存不足，处理引擎已重新启动。之前的处理结果已清除，请关闭其他标签页或设置分析时间窗后重新处理。'
      : '处理引擎发生严重错误，已重新启动。之前的处理结果已清除，请重新处理。';
    log('restarting the engine after ' + err.code + ' in ' + op);
    restartWorker(apiError(err.code, 'engine restarted after ' + err.code, zh, err.detail), reason);
    emit('results:dropped', { reason: reason, code: err.code, op: op, message_zh: zh });
  }

  // ------------------------------------------------------------------ stall watch
  // Decides from plain numbers (performance.now() ms) whether the engine counts as stalled:
  // only while a call is pending and the page is visible; the silence counted starts at the
  // later of the last message, the moment the page became visible and a "keep waiting".
  function decideStall(s) {
    var quiet = Math.max(0, s.now - s.lastAt);
    if (!s.busy) return { stalled: false, quiet_ms: quiet, counted_ms: 0, why: 'idle' };
    if (s.visibleSince == null) return { stalled: false, quiet_ms: quiet, counted_ms: 0, why: 'hidden' };
    var from = Math.max(s.lastAt, s.visibleSince, s.ackAt || 0);
    var counted = Math.max(0, s.now - from);
    return { stalled: counted > s.thresholdMs, quiet_ms: quiet, counted_ms: counted, why: counted > s.thresholdMs ? 'silent' : 'ok' };
  }

  function epochNow() { return (performance.timeOrigin || Date.now() - performance.now()) + performance.now(); }
  function pageVisible() { return document.visibilityState !== 'hidden'; }

  var WATCH = {
    lastAt: performance.now(), ackAt: 0, visibleSince: pageVisible() ? performance.now() : null,
    lastWorkerAt: null, longestGap: 0, beats: 0, lastText: '', stalled: false, timer: null, busy: false
  };

  function engineBusy() { return PY.pending.size > 0 || !!PY.abortBoot; }
  function currentOp() {
    var first = PY.pending.values().next();
    return first.done ? (PY.abortBoot ? 'boot' : null) : first.value.op;
  }
  function thresholdMs() { return Math.max(cfg('stallMs', 300000), 4 * WATCH.longestGap); }

  // every message of the Python worker
  function heard(m) {
    var t = performance.now();
    if (m && m.t === 'beat') WATCH.beats++;
    if (WATCH.busy && m && typeof m.at === 'number') {
      if (WATCH.lastWorkerAt != null) WATCH.longestGap = Math.max(WATCH.longestGap, m.at - WATCH.lastWorkerAt);
      WATCH.lastWorkerAt = m.at;
    }
    var quiet = t - WATCH.lastAt;
    WATCH.lastAt = t;
    if (WATCH.stalled) {
      WATCH.stalled = false;
      emit('engine:resumed', { op: currentOp(), quiet_ms: Math.round(quiet) });
    }
  }

  // starts or stops the watch as calls come and go
  function watchUpdate() {
    var b = engineBusy();
    if (b && !WATCH.busy) {
      WATCH.busy = true;
      WATCH.lastAt = performance.now();
      WATCH.ackAt = 0;
      WATCH.lastWorkerAt = epochNow();
      WATCH.stalled = false;
      WATCH.timer = setInterval(checkStall, cfg('stallCheckMs', 5000));
    } else if (!b && WATCH.busy) {
      WATCH.busy = false;
      WATCH.stalled = false;
      clearInterval(WATCH.timer);
      WATCH.timer = null;
    }
  }

  function watchState() {
    return { busy: engineBusy(), now: performance.now(), lastAt: WATCH.lastAt, ackAt: WATCH.ackAt,
      visibleSince: WATCH.visibleSince, thresholdMs: thresholdMs() };
  }

  function checkStall() {
    var d = decideStall(watchState());
    if (d.stalled && !WATCH.stalled) {
      WATCH.stalled = true;
      var min = Math.max(1, Math.round(d.counted_ms / 60000));
      emit('engine:stalled', {
        op: currentOp(), quiet_ms: Math.round(d.quiet_ms), counted_ms: Math.round(d.counted_ms),
        threshold_ms: Math.round(thresholdMs()), last_text: WATCH.lastText,
        message_zh: '处理引擎已有约 ' + min + ' 分钟没有回应，可能已停止响应。可以继续等待，或取消后重新开始。'
      });
    }
    return d;
  }

  function onVisibility() {
    if (pageVisible()) {
      if (WATCH.visibleSince == null) WATCH.visibleSince = performance.now();
      checkStall();
    } else {
      WATCH.visibleSince = null;
    }
  }
  document.addEventListener('visibilitychange', onVisibility);
  // a page coming back from the browser's freezing (Page Lifecycle): count from now
  document.addEventListener('resume', function () { WATCH.visibleSince = pageVisible() ? performance.now() : null; });

  function health() {
    var s = watchState();
    var d = decideStall(s);
    return {
      busy: s.busy, op: currentOp(), visible: s.visibleSince != null, stalled: WATCH.stalled,
      quiet_ms: Math.round(d.quiet_ms), counted_ms: Math.round(d.counted_ms), threshold_ms: Math.round(s.thresholdMs),
      longest_gap_ms: Math.round(WATCH.longestGap), beats: WATCH.beats, last_text: WATCH.lastText,
      heartbeat: PY.beat
    };
  }

  // 「继续等待」: the silence is counted again from now; engine:stalled may come again later
  function keepWaiting() {
    WATCH.ackAt = performance.now();
    WATCH.stalled = false;
    return health();
  }

  LCMS.api = {
    boot: boot,
    methods: function () { return call('methods', {}); },
    settings: function (methodYaml) { return call('settings', { method_yaml: methodYaml }); },
    /** The charge readers: {choices, combs, latest, listed} (comb versions and networks). */
    chargeReaders: function () { return call('charge_readers', {}); },
    /** Load a comb profile file (File): {value: 'comb@vN', label_zh, profile}; kept for restarts. */
    loadComb: function (file) {
      return Promise.resolve(file.text()).then(function (text) {
        var args = { text: text };
        return call('load_comb', args).then(function (v) {
          PY.sideLoads.push({ op: 'load_comb', args: args, label: '峰梳文件 ' + file.name });
          return v;
        });
      });
    },
    /** A comb version's profile file: {filename, mime, bytes}. */
    combProfileFile: function (model) { return call('comb_profile_file', { model: model == null ? null : model }); },
    /** Load a network: its .onnx File and the .json sidecar File; {choice, name, sha256, ...}. */
    loadNetwork: function (onnx, sidecar) {
      return Promise.resolve(sidecar.text()).then(function (text) {
        var args = { onnx: onnx, sidecar: text };
        return call('load_network', args).then(function (v) {
          PY.sideLoads = PY.sideLoads.filter(function (s) { return !(s.op === 'load_network' && s.name === v.name); });
          PY.sideLoads.push({ op: 'load_network', args: args, name: v.name, label: '网络 ' + onnx.name });
          return v;
        });
      });
    },
    openRun: function (file, opts) {
      opts = opts || {};
      var args = { file: file, uv_csv: opts.uvCsv || null, aliases: opts.aliases || null,
        assume_polarity: opts.assumePolarity || null };
      VIEW.clear();
      return call('open_run', args).then(function (info) {
        PY.lastOpen = args;
        // the run's arrays were posted before this reply: announce the run once the View worker holds them
        return VIEW.settled().then(function () {
          emit('run:opened', { runInfo: info });
          return info;
        });
      }, function (e) {
        // a failed open leaves the engine without a run: a restart must not open the earlier one
        PY.lastOpen = null;
        throw e;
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
        // the processed store was posted to the View worker before this reply; process:done
        // once the worker holds it, so that info() and every later query describe it
        return VIEW.settled().then(function () {
          emit('process:done', { bundle: bundle });
          return bundle;
        });
      }, function (e) {
        var err = asError(e, '处理失败');
        emit('process:error', { code: err.code, message_zh: err.message_zh, detail: err.detail });
        throw err;
      });
    },
    target: function (spec) { return call('target', { spec: spec }); },
    /** The residue, spacer and end-group library the oligonucleotide notation reads (static). */
    targetLibrary: function () { return call('target_library', {}); },
    /** Pasted table rows (name, sequence, mass), each computed: o = {backbone, linkageConvention,
     *  endGroups, massKind}, each optional. */
    targetRows: function (text, o) {
      o = o || {};
      return call('target_rows', { text: String(text || ''), backbone: o.backbone || null,
        linkage_convention: o.linkageConvention || null, end_groups: o.endGroups || null, mass_kind: o.massKind || null });
    },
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
    health: health,
    keepWaiting: keepWaiting,
    decideStall: decideStall,
    stats: function () {
      return { route: PY.route, boot_ms: PY.bootMs, heap_bytes: PY.heap, versions: PY.versions,
        busy: PY.pending.size, route_errors: PY.routeErrors.slice(), assets: LCMS.assets.stats ? LCMS.assets.stats() : null,
        view: VIEW.info, viewstore_ms: PY.viewstoreMs, health: health() };
    },
    logs: function () { return PY.logs.slice(); }
  };

  // ------------------------------------------------------------------ View worker
  // Each store sent gets a number; the worker answers 'loaded' with it. VIEW.loaded is the
  // newest store's promise; a query waits until the newest store (at the time it is sent) is in.
  var VIEW = {
    worker: null, starting: null, pending: new Map(), nextId: 1, info: null, loaded: null,
    seq: 0, waiting: [], channels: {}, source: null,
    start: function () {
      if (VIEW.starting) return VIEW.starting;
      VIEW.starting = workerSource('view').then(function (src) {
        var url = URL.createObjectURL(new Blob([src], { type: 'text/javascript' }));
        var w = new Worker(url);
        w.onmessage = function (e) {
          var m = e.data || {};
          if (m.t === 'loaded') {
            VIEW.waiting = VIEW.waiting.filter(function (d) {
              if (d.seq > m.seq) return true;
              d.done = true;
              if (d.seq === m.seq && m.error) { d.reject(m.error); return false; }
              if (d.seq === m.seq && VIEW.loaded === d) VIEW.info = m.info;
              d.resolve(m.info);
              return false;
            });
            return;
          }
          if (m.t !== 'r') return;
          var p = VIEW.pending.get(m.id);
          if (!p) return;
          VIEW.pending.delete(m.id);
          if (m.ok) p.resolve(m.value, m.ms); else p.reject(m.error);
        };
        w.onerror = function (e) {
          if (e && e.preventDefault) e.preventDefault();
          var err = apiError('E_PY', 'view worker error: ' + (e && e.message), '图形查询线程出错');
          VIEW.pending.forEach(function (p) { p.reject(err); });
          VIEW.pending.clear();
          // a store the worker never confirms would hold every query (and openRun / process)
          VIEW.waiting.forEach(function (d) { d.done = true; d.reject(err); });
          VIEW.waiting = [];
        };
        VIEW.worker = w;
        return w;
      });
      return VIEW.starting;
    },
    load: function (store, source) {
      var transfer = [];
      ['rt', 'pol', 'off', 'mz', 'inten', 'prof'].forEach(function (k) {
        if (store[k] && store[k].buffer && transfer.indexOf(store[k].buffer) < 0) transfer.push(store[k].buffer);
      });
      (store.chrom || []).forEach(function (c) {
        ['t', 'y'].forEach(function (k) { if (c[k] && c[k].buffer && transfer.indexOf(c[k].buffer) < 0) transfer.push(c[k].buffer); });
      });
      var d = { seq: ++VIEW.seq, source: source || null, done: false };
      d.promise = new Promise(function (resolve, reject) { d.resolve = resolve; d.reject = reject; });
      d.promise.catch(function () { /* the queries waiting on it report it */ });
      VIEW.loaded = d;
      VIEW.source = d.source;
      VIEW.info = null;   // until the worker holds this store (info() describes what a query reads)
      VIEW.waiting.push(d);
      VIEW.start().then(function (w) {
        w.postMessage({ t: 'load', seq: d.seq, source: d.source, store: store }, transfer);
      }, function (e) {
        VIEW.waiting = VIEW.waiting.filter(function (x) { return x !== d; });
        d.done = true;
        d.reject(asError(e, '图形查询线程无法启动'));
      });
    },
    // Resolves (never rejects) once the newest store is in the worker or has failed to load,
    // at the latest after viewSettleMs: openRun and process wait on it before they announce.
    settled: function () {
      var d = VIEW.loaded;
      if (!d || d.done) return Promise.resolve();
      return new Promise(function (resolve) {
        var timer = setTimeout(function () {
          log('view store ' + d.seq + ' not confirmed after ' + cfg('viewSettleMs', 30000) + ' ms');
          resolve();
        }, cfg('viewSettleMs', 30000));
        d.promise.then(null, function () { /* reported by the queries */ }).then(function () {
          clearTimeout(timer);
          resolve();
        });
      });
    },
    clear: function () {
      VIEW.info = null;
      VIEW.loaded = null;
      VIEW.source = null;
      // in order with the stores posted before (they wait for the same start)
      if (VIEW.starting) VIEW.starting.then(function (w) { w.postMessage({ t: 'clear' }); }, function () { /* none */ });
    },
    // the newest store's info, once it is in the worker (also when another arrives meanwhile)
    ready: function () {
      var d = VIEW.loaded;
      if (!d) return Promise.reject(noRunError());
      return d.promise.then(function (info) { return VIEW.loaded === d ? info : VIEW.ready(); });
    },
    q: function (op, args) {
      return VIEW.ready().then(function () {
        return new Promise(function (resolve, reject) {
          var id = VIEW.nextId++;
          VIEW.pending.set(id, {
            resolve: function (value, ms) {
              // an array's own fields do not survive posting: the worker wraps lists
              if (value && Array.isArray(value.list) && op === 'tic') { var l = value.list; l.ms = value.ms != null ? value.ms : ms; value = l; }
              resolve(value);
            },
            reject: reject
          });
          VIEW.worker.postMessage({ t: 'q', id: id, op: op, args: args || {} });
        });
      });
    },
    // At most one query of a channel in the worker at a time; a newer one waiting replaces an
    // older one waiting (that one rejects with E_STALE). For views that only want the newest.
    // A channel with nothing in the worker and nothing waiting is forgotten (channels are named
    // after plots, e.g. a pinned spectrum's, and come and go with them).
    // Across channels at most viewChannelSlots (2) such queries are in the worker; the next one
    // sent is the waiting one of lowest priority (0 first: a plot in sight; default 1), then the
    // oldest. Eight pinned spectra zoomed together thus fill the panels in sight first.
    channelQ: function (channel, op, args, priority) {
      var c = VIEW.channels[channel] || (VIEW.channels[channel] = { busy: false, next: null });
      return new Promise(function (resolve, reject) {
        if (c.next) c.next.reject(apiError('E_STALE', 'replaced by a newer request', '已被更新的请求取代'));
        var pr = priority == null ? 1 : Number(priority);
        c.next = { op: op, args: args, resolve: resolve, reject: reject, priority: isFinite(pr) ? pr : 1, seq: ++VIEW.chanSeq };
        pumpChannels();
      });
    },
    chanSeq: 0, chanBusy: 0
  };
  function pumpChannels() {
    var slots = Math.max(1, cfg('viewChannelSlots', 2));
    while (VIEW.chanBusy < slots) {
      var best = null, name = null;
      Object.keys(VIEW.channels).forEach(function (k) {
        var c = VIEW.channels[k], j = c.next;
        if (c.busy || !j) return;
        if (!best || j.priority < best.priority || (j.priority === best.priority && j.seq < best.seq)) { best = j; name = k; }
      });
      if (!best) return;
      runChannel(name, VIEW.channels[name]);
    }
  }
  function runChannel(name, c) {
    var job = c.next;
    c.next = null;
    c.busy = true;
    VIEW.chanBusy++;
    VIEW.q(job.op, job.args).then(job.resolve, job.reject).then(function () {
      c.busy = false;
      VIEW.chanBusy--;
      if (!c.next && VIEW.channels[name] === c) delete VIEW.channels[name];
      pumpChannels();
    });
  }

  // a bundle cut down to what the background-ion suggestions read (species polarity and the
  // m/z windows of their charge states), so that the whole result is not copied to the worker
  function statesOnly(bundle) {
    var out = {};
    var sp = (bundle && bundle.species) || {};
    Object.keys(sp).forEach(function (k) {
      var s = sp[k] || {};
      var st = (s.view && s.view.states) || s.states || [];
      out[k] = { polarity: s.polarity, view: { states: st.map(function (x) { return { mz_lo: x.mz_lo, mz_hi: x.mz_hi }; }) } };
    });
    return { species: out };
  }

  LCMS.view = {
    // synchronous: true once the newest store is in the View worker (from run:opened on)
    ready: function () { return !!(VIEW.loaded && VIEW.loaded.done && VIEW.info); },
    // synchronous: that store's info ({scans, points, polarities, scans_by_polarity, rt_range,
    // mz_range, kind, source, modules, chromatograms}), or null while none is (yet) in
    info: function () { return VIEW.info; },
    // the newest store's source ('opened' | 'processed'), also while it is on its way
    source: function () { return VIEW.source; },
    // Promise of the newest store's info (rejects with E_INPUT when no run is open)
    whenLoaded: function () { return VIEW.ready(); },
    chromatograms: function () { return VIEW.q('chromatograms', {}); },
    eic: function (mzLo, mzHi, o) {
      o = o || {};
      return VIEW.q('eic', { mzLo: mzLo, mzHi: mzHi, polarity: o.polarity, rtRange: o.rtRange || null });
    },
    // o: {polarity, mzRange, maxPoints, channel?, priority?}; with a channel (for the fetches of a
    // zoomed view only), at most one such query in the worker at a time (VIEW.channelQ: a newer one
    // waiting replaces an older one, E_STALE). Resolves {mz, y, scans, polarity, bin_width, points,
    // rt?: [first, last] RT of the scans averaged, nearest?: true where no scan lies in the range
    // and the nearest scan of the polarity is shown}.
    spectrum: function (rtLo, rtHi, o) {
      o = o || {};
      var args = { rtLo: rtLo, rtHi: rtHi, polarity: o.polarity, mzRange: o.mzRange || null, maxPoints: o.maxPoints || 8000 };
      return o.channel ? VIEW.channelQ(o.channel, 'spectrum', args, o.priority) : VIEW.q('spectrum', args);
    },
    scanAt: function (rt, o) { o = o || {}; return VIEW.q('scanAt', { rt: rt, polarity: o.polarity }); },
    // A species' averaged spectrum (spectrum_core.js) for the m/z range [lo, hi] in view: req =
    // {polarity, rt: [rt0, rt1], scans, mzRange: [lo, hi], lo, hi, maxPoints, channel?} with rt,
    // scans and mzRange as the bundle's view.spectrum gives them. Resolves {mz, y (Float64Array),
    // gaps (Int32Array), complete, points, scans, range, ms}. Rejects with E_MISMATCH (detail
    // {expected, found}: the run open is not the one the result was made from), E_INPUT, or
    // E_STALE when a newer request of the same channel (default 'sumSpectrum') replaces it.
    sumSpectrum: function (req) {
      req = Object.assign({}, req || {});
      var channel = req.channel || 'sumSpectrum', priority = req.priority;
      delete req.channel;
      delete req.priority;
      return VIEW.channelQ(channel, 'sumSpectrum', req, priority);
    },
    // 2D map: req as LCMSHeatmap.handle takes it ({id, kind, polarity, t0, t1, y0, y1, nx, ny,
    // yscale, agg, exclude?, neutral: zmin, zmax, carrier, step?, evidenceFloor, singleCharge});
    // resolves the Map with req.id echoed. req.channel (optional): see VIEW.channelQ.
    heatmap: function (req) {
      req = Object.assign({}, req || {});
      var id = req.id, channel = req.channel, priority = req.priority;
      delete req.channel;
      delete req.priority;
      var p = channel ? VIEW.channelQ(channel, 'heatmap', req, priority) : VIEW.q('heatmap', req);
      return p.then(function (map) { if (map && id != null) map.id = id; return map; });
    },
    // TIC without background ions (tic_core.js): {op:'trace', polarity, windows | entries,
    // kind:'tic'|'bpc'}, {op:'suggest', polarity, opts:{bundle?, states?, presets?, exclude?, ...}}
    // (resolves the list, with .ms), {op:'windows', entries, polarity}.
    tic: function (req) {
      req = Object.assign({}, req || {});
      if (req.opts) {
        req.opts = Object.assign({}, req.opts);
        if (req.opts.bundle) req.opts.bundle = statesOnly(req.opts.bundle);
      }
      if (req.bundle) req.bundle = statesOnly(req.bundle);
      return VIEW.q('tic', req);
    }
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
    if (typeof window.showSaveFilePicker !== 'function' || cfg('noSavePicker', false)) {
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
  LCMS.saveFile.fileName = fileName;
})();
