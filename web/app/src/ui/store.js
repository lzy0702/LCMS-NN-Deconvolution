/* lcmsdeconv web page: event bus, shared helpers and the page state (run, result bundle, review,
 * sample information, display filters). Loaded first of the page scripts; classic script, no
 * modules. The review is saved to the browser's storage after every change (per run
 * fingerprint) and restored when the same run is opened again. */
(function () {
  'use strict';

  var LCMS = window.LCMS = window.LCMS || {};
  LCMS.ui = LCMS.ui || {};

  // ------------------------------------------------------------------ event bus
  function makeBus() {
    var map = new Map();
    return {
      on: function (name, fn) {
        if (!map.has(name)) map.set(name, new Set());
        map.get(name).add(fn);
        return fn;
      },
      off: function (name, fn) {
        var s = map.get(name);
        if (s) s.delete(fn);
      },
      emit: function (name, payload) {
        var s = map.get(name);
        if (!s) return;
        Array.from(s).forEach(function (fn) {
          try { fn(payload); } catch (err) { console.error('[' + name + ']', err); }
        });
      },
      has: function (name) {
        var s = map.get(name);
        return !!(s && s.size);
      }
    };
  }
  LCMS.bus = LCMS.bus || makeBus();
  if (!LCMS.bus.has) {
    // A bus made elsewhere without has(): keep count of the listeners added from here on
    // (the page's own scripts all load after this one), so has(name) can answer.
    (function (b) {
      var sets = new Map(), on0 = b.on, off0 = b.off;
      b.on = function (name, fn) {
        if (!sets.has(name)) sets.set(name, new Set());
        sets.get(name).add(fn);
        on0.call(b, name, fn);
        return fn;
      };
      b.off = function (name, fn) {
        var s = sets.get(name);
        if (s) s.delete(fn);
        off0.call(b, name, fn);
      };
      b.has = function (name) {
        var s = sets.get(name);
        return !!(s && s.size);
      };
    })(LCMS.bus);
  }
  var bus = LCMS.bus;

  // ------------------------------------------------------------------ development data (?mock=1)
  // The development stand-in for the engine is loaded only when the page is opened with ?mock=1;
  // it must run before the page scripts start, so it is written into the document here.
  LCMS.mock = /[?&]mock=1(?:&|$)/.test(location.search);
  if (LCMS.mock && document.readyState === 'loading') {
    document.write('<script src="tests/fixtures/mock_data.js"><\/script>' +
                   '<script src="src/mock_api.js"><\/script>');
  }

  // ------------------------------------------------------------------ helpers
  var U = LCMS.ui.util = {};

  /** Element builder: h('div', {class: 'x', onclick: fn, dataset: {k: v}}, child, 'text', [more]) */
  U.h = function (tag, attrs) {
    var el = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v === null || v === undefined || v === false) return;
        if (k === 'class') el.className = v;
        else if (k === 'text') el.textContent = v;
        else if (k === 'html') el.innerHTML = v;
        else if (k === 'dataset') Object.keys(v).forEach(function (d) { el.dataset[d] = v[d]; });
        else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
        else if (k.slice(0, 2) === 'on' && typeof v === 'function') el.addEventListener(k.slice(2), v);
        else if (v === true) el.setAttribute(k, '');
        else if (k in el && k !== 'list' && k !== 'form' && typeof v !== 'string') el[k] = v;
        else el.setAttribute(k, v);
      });
    }
    for (var i = 2; i < arguments.length; i++) U.append(el, arguments[i]);
    return el;
  };
  U.append = function (el, c) {
    if (c === null || c === undefined || c === false) return el;
    if (Array.isArray(c)) { c.forEach(function (x) { U.append(el, x); }); return el; }
    el.appendChild(c instanceof Node ? c : document.createTextNode(String(c)));
    return el;
  };
  U.clear = function (el) { while (el && el.firstChild) el.removeChild(el.firstChild); return el; };
  U.$ = function (sel, root) { return (root || document).querySelector(sel); };
  U.$$ = function (sel, root) { return Array.from((root || document).querySelectorAll(sel)); };

  /** Number format like Python's: ',.2f', '+.3f', '.4f', ',.0f'. */
  U.fmt = function (v, spec) {
    if (v === null || v === undefined || v === '') return '—';
    if (typeof v !== 'number') {
      var n = Number(v);
      if (!isFinite(n) || typeof v === 'boolean') return String(v);
      v = n;
    }
    if (!isFinite(v)) return String(v);
    var m = /^(\+)?(,)?\.(\d+)f$/.exec(spec || '') || [null, '', '', null];
    var digits = m[3] === null ? (Math.abs(v) >= 100 ? 2 : 4) : Number(m[3]);
    var s = Math.abs(v).toFixed(digits);
    if (m[2]) {
      var parts = s.split('.');
      parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
      s = parts.join('.');
    }
    if (v < 0 && Number(s.replace(/,/g, '')) !== 0) s = '−' + s;
    else if (m[1] && v >= 0) s = '+' + s;
    return s;
  };
  U.fmtTime = function (ms) {
    var s = Math.max(0, Math.round(ms / 1000));
    var h = Math.floor(s / 3600), mi = Math.floor((s % 3600) / 60), se = s % 60;
    var two = function (x) { return (x < 10 ? '0' : '') + x; };
    return h ? h + ':' + two(mi) + ':' + two(se) : mi + ':' + two(se);
  };
  U.clock = function (d) {
    d = d || new Date();
    var two = function (x) { return (x < 10 ? '0' : '') + x; };
    return two(d.getHours()) + ':' + two(d.getMinutes());
  };
  U.nowIso = function () {
    var d = new Date(), off = -d.getTimezoneOffset();
    var two = function (x) { return (x < 10 ? '0' : '') + x; };
    var sign = off >= 0 ? '+' : '-';
    off = Math.abs(off);
    return d.getFullYear() + '-' + two(d.getMonth() + 1) + '-' + two(d.getDate()) + 'T' +
      two(d.getHours()) + ':' + two(d.getMinutes()) + ':' + two(d.getSeconds()) +
      sign + two(Math.floor(off / 60)) + ':' + two(off % 60);
  };
  U.debounce = function (fn, ms) {
    var t = null;
    var d = function () {
      var self = this, args = arguments;
      clearTimeout(t);
      t = setTimeout(function () { t = null; fn.apply(self, args); }, ms);
    };
    d.flush = function () { if (t) { clearTimeout(t); t = null; fn(); } };
    return d;
  };
  /** A text field's input handler that waits while an input method (IME, e.g. pinyin) is
   *  composing: fn runs `ms` after the last change, and once the composition is committed;
   *  never with the uncommitted letters. Returns the debounced function (flush() runs a pending
   *  call at once, except during a composition; composing() says whether one is open). */
  U.onText = function (el, fn, ms) {
    var composing = false;
    var d = U.debounce(fn, ms || 0);
    var flush0 = d.flush;
    el.addEventListener('compositionstart', function () { composing = true; });
    el.addEventListener('compositionend', function () { composing = false; d(); });
    el.addEventListener('input', function (e) { if (composing || e.isComposing) return; d(); });
    d.flush = function () { if (!composing) flush0(); };
    d.composing = function () { return composing; };
    return d;
  };
  /** True when a keyboard event is typed into a text field (shortcut keys must not fire). */
  U.isTyping = function (e) {
    var t = e && e.target;
    if (!t || !t.tagName) return false;
    if (t.isContentEditable) return true;
    if (t.tagName === 'TEXTAREA' || t.tagName === 'SELECT') return true;
    if (t.tagName === 'INPUT') {
      var ty = (t.type || 'text').toLowerCase();
      return ['checkbox', 'radio', 'button', 'submit', 'reset', 'range', 'file'].indexOf(ty) < 0;
    }
    return false;
  };
  /** Chinese text of an error from the engine ({code, message, message_zh, detail}) or a JS error. */
  U.errorText = function (err) {
    if (!err) return '未知错误';
    if (typeof err === 'string') return err;
    return err.message_zh || err.message || String(err);
  };
  U.errorDetail = function (err) {
    if (!err || typeof err !== 'object') return '';
    var parts = [];
    if (err.code) parts.push('代码 code: ' + err.code);
    if (err.message && err.message !== err.message_zh) parts.push('原文 original: ' + err.message);
    if (err.detail) parts.push(typeof err.detail === 'string' ? err.detail : JSON.stringify(err.detail, null, 2));
    if (!parts.length && err.stack) parts.push(err.stack);
    return parts.join('\n');
  };
  /** 32-bit FNV-1a twice (two seeds): a short stable hash of a string, as 16 hex digits. */
  U.hash = function (str) {
    function fnv(seed) {
      var h = seed >>> 0;
      for (var i = 0; i < str.length; i++) {
        h ^= str.charCodeAt(i);
        h = Math.imul(h, 0x01000193) >>> 0;
      }
      return ('0000000' + h.toString(16)).slice(-8);
    }
    return fnv(0x811c9dc5) + fnv(0x01234567);
  };
  /** A run's fingerprint: the engine's when the run information carries one, else a hash of the
   *  file's size and the run's shape (scan count, ranges). Holds no path and no file name. */
  U.runFingerprint = function (runInfo, file) {
    if (!runInfo) return null;
    var fp = runInfo.fingerprint;
    if (fp) {
      if (typeof fp === 'string') return fp;
      if (fp.sha256) return 'sha256:' + fp.sha256;
      return 'fp:' + U.hash(JSON.stringify(fp));
    }
    var parts = [file && file.size !== undefined ? file.size : '', runInfo.n_scans,
      (runInfo.rt_range || []).map(function (x) { return Number(x).toFixed(4); }).join(','),
      (runInfo.mz_range || []).map(function (x) { return Number(x).toFixed(4); }).join(','),
      (runInfo.polarities || []).join(','), (runInfo.ms_levels || []).join(',')];
    return 'fp1:' + U.hash(parts.join('|'));
  };
  U.safeName = function (s) {
    return String(s || 'run').replace(/\.(mzml|mzmlb)$/i, '').replace(/[\\/:*?"<>|\s]+/g, '_').slice(0, 80) || 'run';
  };

  // Browser storage, wrapped: it can be missing or refuse writes (policy, private window, quota).
  var storage = U.storage = {
    ok: null,
    reason: '',
    check: function () {
      try {
        var k = 'lcmsdeconv.web.probe';
        window.localStorage.setItem(k, '1');
        window.localStorage.removeItem(k);
        storage.ok = true;
      } catch (err) {
        storage.ok = false;
        storage.reason = String(err && err.name || err);
      }
      return storage.ok;
    },
    get: function (key) {
      try { return window.localStorage.getItem(key); } catch (err) { return null; }
    },
    set: function (key, value) {
      try {
        window.localStorage.setItem(key, value);
        return true;
      } catch (err) {
        storage.ok = false;
        storage.reason = String(err && err.name || err);
        bus.emit('storage:status', {ok: false, reason: storage.reason});
        return false;
      }
    },
    remove: function (key) {
      try { window.localStorage.removeItem(key); } catch (err) { /* nothing to do */ }
    },
    keys: function (prefix) {
      var out = [];
      try {
        for (var i = 0; i < window.localStorage.length; i++) {
          var k = window.localStorage.key(i);
          if (k && k.indexOf(prefix) === 0) out.push(k);
        }
      } catch (err) { /* none */ }
      return out;
    }
  };
  storage.check();

  // ------------------------------------------------------------------ verdict vocabulary
  U.VERDICTS = ['confirmed', 'rejected', 'uncertain'];
  U.VERDICT_ZH = {confirmed: '确认', rejected: '否决', uncertain: '存疑'};
  U.VERDICT_ICON = {confirmed: '✔', rejected: '✘', uncertain: '?'};
  U.LEVEL_ZH = {info: '提示', warn: '需关注', problem: '问题'};
  U.LEVEL_RANK = {info: 1, warn: 2, problem: 3};

  // ------------------------------------------------------------------ the page state
  var REVIEW_SCHEMA = 'lcmsdeconv.web.review/1';
  var DRAFT_PREFIX = 'lcmsdeconv.web.review.';
  var FILTER_KEY = 'lcmsdeconv.web.filters';

  function defaultFilters() {
    return {text: '', minPct: null, rtMin: null, rtMax: null, massMin: null, massMax: null,
            polarity: 'all', level: 'any', verdict: 'all', hideForms: false, onlyTarget: false,
            hideRejected: false};
  }

  function newReview() {
    var now = U.nowIso();
    return {schema: REVIEW_SCHEMA, run: {name: '', file: '', fingerprint: null}, method: {name: ''},
            reviewer: '', created_at: now, updated_at: now, sample: null, decisions: {}, notes: []};
  }

  var S = LCMS.store = {
    stale: null,          // {reason_zh, at} when the result shown before was cleared (input changed)
    runInfo: null,        // RunInfo of the open run
    runFile: null,        // the File chosen (never stored)
    fingerprint: null,
    bundle: null,         // Bundle after processing
    review: newReview(),
    sample: null,         // TargetSpec, mirrors review.sample
    targetResult: null,   // last TargetResult
    match: null,          // last MatchResult for the bundle
    filters: defaultFilters(),
    selected: null,       // species id selected
    dirty: false,         // changes since the review was last saved to a file
    savedAt: null,        // Date of the last save to a file
    restored: null,       // {count, at} when a draft was restored from the browser
    autosave: true
  };

  (function loadFilters() {
    var raw = storage.get(FILTER_KEY);
    if (!raw) return;
    try {
      var f = JSON.parse(raw);
      var base = defaultFilters();
      Object.keys(base).forEach(function (k) { if (k in f) base[k] = f[k]; });
      base.text = '';  // the search box is not kept
      S.filters = base;
    } catch (err) { /* ignore a damaged entry */ }
  })();

  S.defaultFilters = defaultFilters;
  S.setFilters = function (patch, extra) {
    Object.assign(S.filters, patch || {});
    var keep = Object.assign({}, S.filters, {text: ''});
    storage.set(FILTER_KEY, JSON.stringify(keep));
    bus.emit('filters:changed', Object.assign({filters: S.filters}, extra || {}));
  };
  S.resetFilters = function () {
    S.filters = defaultFilters();
    storage.remove(FILTER_KEY);
    bus.emit('filters:changed', {filters: S.filters});
  };

  // -------------------------------------------------- run and bundle
  S.setRun = function (runInfo, file) {
    if (file !== undefined) S.runFile = file;
    var fp = U.runFingerprint(runInfo, S.runFile);
    var same = S.runInfo && fp === S.fingerprint;
    S.runInfo = runInfo;
    if (same) return false;
    S.fingerprint = fp;
    S.bundle = null;
    S.stale = null;
    S.match = null;
    S.selected = null;
    var review = newReview();
    review.run = {name: runInfo.name || '', file: runInfo.file || '', fingerprint: fp};
    var restored = restoreDraft(fp);
    if (restored) {
      review = restored;
      review.run = {name: runInfo.name || review.run.name || '', file: runInfo.file || review.run.file || '', fingerprint: fp};
      if (!review.sample && S.sample) review.sample = S.sample;
    } else if (S.sample) {
      review.sample = S.sample;  // entered before the run was opened: keep it
    }
    S.review = review;
    S.sample = review.sample || null;
    S.dirty = false;
    S.savedAt = null;
    S.restored = restored ? {count: Object.keys(restored.decisions || {}).length,
                             notes: (restored.notes || []).length, at: restored.updated_at} : null;
    bus.emit('review:changed', {restored: !!restored});
    bus.emit('sample:changed', {target: S.sample});
    return true;
  };
  bus.on('run:opened', function (p) {
    if (p && p.runInfo) S.setRun(p.runInfo);
  });

  S.setBundle = function (bundle) {
    if (!bundle || bundle === S.bundle) return false;
    S.bundle = bundle;
    S.stale = null;
    S.basis = null;
    if (bundle.method && bundle.method.name) S.review.method = {name: bundle.method.name};
    if (!S.runInfo && bundle.run) S.setRun(bundle.run);
    S.selected = null;
    S.match = null;
    return true;
  };
  bus.on('process:done', function (p) { if (p && p.bundle) S.setBundle(p.bundle); });

  /** The engine no longer holds the result shown (the run was opened again, or processing was
   *  cancelled and the engine restarted): drop it so that nothing exports or matches against it.
   *  The review stays (same run, same fingerprint). Emits 'results:cleared' {reason_zh}. */
  S.dropResults = function (reasonZh) {
    if (!S.bundle) return false;
    S.bundle = null;
    S.match = null;
    S.selected = null;
    S.basis = null;
    S.stale = {reason_zh: reasonZh || '输入已更改，原处理结果已清除，请重新处理。', at: new Date()};
    bus.emit('results:cleared', {reason_zh: S.stale.reason_zh});
    bus.emit('species:select', {species_id: null});   // the plots of the dropped result go
    return true;
  };

  // -------------------------------------------------- the engine lost what the page shows
  // The review (verdicts, per-state verdicts, comments, 计入总量, notes, sample information) is
  // held apart from the result in S.review: dropping the result never touches it, and it is
  // matched to the result by species id again after the next processing.
  S.KEPT_ZH = '审阅结论、备注和标注已保留。';

  // results:dropped {reason: 'E_MEM' | 'fatal', code, op, message_zh}: the engine was restarted
  // after running out of memory (or a failure of Pyodide itself); the result it held is gone.
  // restarting stays true until the fresh engine is up (boot:ready / boot:error) or has answered
  // (run:opened, process:done), so that a run:closed of the same restart can say why the engine
  // was restarted.
  S.dropped = null;   // {reason: 'E_MEM'|'fatal', code, op, message_zh, at, restarting} of the last such restart
  bus.on('results:dropped', function (p) {
    p = p || {};
    var mem = p.code === 'E_MEM' || p.reason === 'E_MEM';
    S.dropped = {reason: mem ? 'E_MEM' : 'fatal', code: p.code || null, op: p.op || null,
                 message_zh: p.message_zh || '', at: new Date(), restarting: true};
    var why = mem
      ? '内存不足，处理引擎已重新启动：原处理结果已清除，请重新处理。'
      : '处理引擎发生严重错误并已重新启动：原处理结果已清除，请重新处理。';
    S.dropResults(why + S.KEPT_ZH);
  });
  ['boot:ready', 'boot:error', 'run:opened', 'process:done'].forEach(function (n) {
    bus.on(n, function () { if (S.dropped) S.dropped.restarting = false; });
  });

  // run:closed {reason: 'reopen_failed', after, message_zh, detail}: the restarted engine could not
  // open the run again (it holds no run and no result). The run's information, its fingerprint
  // and the review stay in the page, so that choosing the same file again continues the review;
  // the free viewer and the 2D map still show the run (the View worker keeps its data).
  // cause: 'E_MEM' | 'fatal' when the engine was restarted for running out of memory or a failure
  // of Pyodide (after says so, or a results:dropped came first in the same restart), else null.
  S.runClosed = null;  // {reason, after, cause, message_zh, detail, at} until a run is opened again
  bus.on('run:closed', function (p) {
    p = p || {};
    var after = p.after || null;
    var cause = after === 'E_MEM' || after === 'fatal' ? after
      : S.dropped && S.dropped.restarting ? S.dropped.reason : null;
    S.runClosed = {reason: p.reason || 'reopen_failed', after: after, cause: cause,
                   message_zh: p.message_zh || '处理引擎已重新启动，但数据文件未能重新打开，请重新选择文件。',
                   detail: p.detail || '', at: new Date()};
    var why = (cause === 'E_MEM' ? '内存不足，处理引擎已重新启动，但数据文件未能重新打开：'
      : cause === 'fatal' ? '处理引擎发生严重错误并已重新启动，但数据文件未能重新打开：'
      : '处理引擎已重新启动，但数据文件未能重新打开：') +
      '原处理结果已清除，请重新读入数据文件后再处理。' + S.KEPT_ZH;
    if (!S.dropResults(why) && S.stale) {
      // the result went just before (results:dropped, a cancel): the pages now say what to do next
      S.stale = {reason_zh: why, at: new Date()};
      bus.emit('results:cleared', {reason_zh: why});
    }
  });
  // (registered after the run:opened listener above, which keeps the review of the same run)
  bus.on('run:opened', function () {
    var was = S.runClosed;
    S.runClosed = null;
    if (was && S.stale && !S.bundle) {
      // the same run read in again: the pages no longer ask for the file, only for processing
      S.stale = {reason_zh: '数据文件已重新读入：原处理结果已清除，请重新处理。' + S.KEPT_ZH, at: new Date()};
      bus.emit('results:cleared', {reason_zh: S.stale.reason_zh});
    }
  });

  // -------------------------------------------------- ions left out of the TIC
  // S.ticExclude: the valid regions.tic_exclude entries the settings now hold (a list; [] = none),
  // null while no method is shown. Set by the settings panel (settings.js), which also emits
  // 'tic:exclude-changed'; the TIC plots and the 2D map read it (the map falls back to the entries
  // the result was processed with, bundle.tic_exclude.entries, while it is null).
  S.ticExclude = null;

  /** Species of a result as the table lists them: {listed, unlisted, total}. listed = the table's
   *  species rows (adduct form rows not counted); unlisted = species the table does not list on
   *  their own (in_table false: an adduct form marked apart, or below the listing floor). */
  S.speciesCounts = function (bundle) {
    var b = bundle || S.bundle;
    if (!b) return {listed: 0, unlisted: 0, total: 0};
    var sp = b.species || {};
    var keys = Object.keys(sp);
    var listed = (b.rows || []).filter(function (r) {
      return r && !r.form_row && r.species_id !== null && r.species_id !== undefined;
    }).length;
    if (!(b.rows || []).length) listed = keys.filter(function (k) { return sp[k] && sp[k].in_table !== false; }).length;
    var unlisted = keys.filter(function (k) { return sp[k] && sp[k].in_table === false; }).length;
    return {listed: listed, unlisted: unlisted, total: keys.length};
  };
  /** "5 个物种（另有 2 个未单独列出）" */
  S.speciesText = function (bundle, short) {
    var c = S.speciesCounts(bundle);
    return c.listed + ' 个物种' + (c.unlisted && !short ? '（另有 ' + c.unlisted + ' 个未单独列出）' : '');
  };
  bus.on('species:select', function (p) {
    if (p && p.species_id !== undefined) S.selected = p.species_id;
  });

  // amount basis shown: null = as processed; 'base' or 'merged' where the bundle holds both tables
  S.basis = null;
  S.isMerged = function () { return S.basis ? S.basis === 'merged' : !!(S.bundle && S.bundle.merged); };
  S.rows = function () {
    var b = S.bundle;
    if (!b) return [];
    if (S.basis && b.rows_by_basis && b.rows_by_basis[S.basis]) return b.rows_by_basis[S.basis];
    return b.rows || [];
  };
  S.columns = function () {
    var b = S.bundle;
    if (!b) return [];
    if (S.basis && b.columns_by_basis && b.columns_by_basis[S.basis]) return b.columns_by_basis[S.basis];
    return b.columns || [];
  };
  S.setBasis = function (basis) {
    var b = S.bundle;
    var own = b && b.merged ? 'merged' : 'base';
    S.basis = !basis || basis === own ? null : basis;
    bus.emit('basis:changed', {basis: S.basis || own});
  };

  S.species = function (id) {
    var b = S.bundle;
    if (!b || id === null || id === undefined) return null;
    return (b.species || {})[String(id)] || null;
  };
  S.decision = function (id) {
    return S.review.decisions[String(id)] || null;
  };
  /** 计入总量 as it counts: the explicit value, else rejected -> false, otherwise true. */
  S.effectiveInclude = function (id) {
    var d = S.decision(id);
    if (d && d.include_in_total !== null && d.include_in_total !== undefined) return !!d.include_in_total;
    return !(d && d.verdict === 'rejected');
  };

  // -------------------------------------------------- review edits
  function touch(id) {
    var now = U.nowIso();
    S.review.updated_at = now;
    S.dirty = true;
    scheduleSave();
    bus.emit('review:changed', id === undefined ? {} : {species_id: id});
  }
  function decisionFor(id) {
    var key = String(id);
    var d = S.review.decisions[key];
    if (!d) {
      d = {verdict: null, charges: {}, comment: '', include_in_total: null, decided_at: null};
      S.review.decisions[key] = d;
    }
    return d;
  }
  function pruneDecision(id) {
    var key = String(id), d = S.review.decisions[key];
    if (!d) return;
    if (!d.verdict && !Object.keys(d.charges || {}).length && !d.comment &&
        (d.include_in_total === null || d.include_in_total === undefined)) {
      delete S.review.decisions[key];
    }
  }
  function cleanId(id) {
    var n = Number(id);
    return isFinite(n) && String(n) === String(id) ? n : id;
  }

  S.setDecision = function (id, verdict) {
    if (id === null || id === undefined) return;
    if (verdict && U.VERDICTS.indexOf(verdict) < 0) throw new Error('unknown verdict ' + verdict);
    var d = decisionFor(id);
    d.verdict = verdict || null;
    d.decided_at = U.nowIso();
    pruneDecision(id);
    touch(cleanId(id));
  };
  S.setStateVerdict = function (id, z, verdict) {
    if (verdict && U.VERDICTS.indexOf(verdict) < 0) throw new Error('unknown verdict ' + verdict);
    var d = decisionFor(id);
    d.charges = d.charges || {};
    if (verdict) d.charges[String(z)] = verdict; else delete d.charges[String(z)];
    d.decided_at = U.nowIso();
    pruneDecision(id);
    touch(cleanId(id));
  };
  S.setComment = function (id, text) {
    var d = decisionFor(id);
    d.comment = String(text || '');
    if (d.comment) d.decided_at = U.nowIso();
    pruneDecision(id);
    touch(cleanId(id));
  };
  S.setInclude = function (id, value) {
    var d = decisionFor(id);
    d.include_in_total = value === null || value === undefined ? null : !!value;
    d.decided_at = U.nowIso();
    pruneDecision(id);
    touch(cleanId(id));
  };
  S.setAnalyst = function (name) {
    S.review.reviewer = String(name || '');
    touch();
  };

  var noteSeq = 0;
  /** Add a note: {scope:"species"|"viewer", species_id?, plot, x, y?, text}; returns the stored note. */
  S.addNote = function (note) {
    var n = Object.assign({}, note || {});
    if (!n.id) {
      var used = {};
      S.review.notes.forEach(function (x) { used[x.id] = true; });
      do { noteSeq += 1; n.id = 'n' + noteSeq; } while (used[n.id]);
    }
    n.scope = n.scope || (n.species_id !== undefined && n.species_id !== null ? 'species' : 'viewer');
    n.text = String(n.text || '');
    n.created_at = n.created_at || U.nowIso();
    S.review.notes.push(n);
    touch(n.species_id === undefined ? undefined : n.species_id);
    bus.emit('note:changed', {op: 'add', note: n});
    return n;
  };
  S.updateNote = function (id, patch) {
    var n = S.review.notes.find(function (x) { return x.id === id; });
    if (!n) return null;
    Object.assign(n, patch || {});
    n.id = id;
    touch(n.species_id === undefined ? undefined : n.species_id);
    bus.emit('note:changed', {op: 'update', note: n});
    return n;
  };
  S.removeNote = function (id) {
    var i = S.review.notes.findIndex(function (x) { return x.id === id; });
    if (i < 0) return false;
    var n = S.review.notes.splice(i, 1)[0];
    touch(n.species_id === undefined ? undefined : n.species_id);
    bus.emit('note:changed', {op: 'remove', note: n});
    return true;
  };
  S.notesFor = function (id) {
    return S.review.notes.filter(function (n) { return String(n.species_id) === String(id); });
  };

  S.setSample = function (spec) {
    S.sample = spec || null;
    S.review.sample = S.sample;
    S.match = null;
    touch();
    bus.emit('sample:changed', {target: S.sample});
  };

  // -------------------------------------------------- serialise, load, autosave
  S.serialise = function () {
    var r = S.review;
    var out = {
      schema: REVIEW_SCHEMA,
      run: {name: r.run.name || '', file: r.run.file || '', fingerprint: r.run.fingerprint || S.fingerprint || null},
      method: {name: (r.method && r.method.name) || ''},
      reviewer: r.reviewer || '',
      created_at: r.created_at,
      updated_at: r.updated_at,
      sample: r.sample || null,
      decisions: {},
      notes: r.notes.slice()
    };
    Object.keys(r.decisions).sort(function (a, b) { return Number(a) - Number(b); }).forEach(function (k) {
      var d = r.decisions[k];
      var o = {charges: Object.assign({}, d.charges || {}), comment: d.comment || '',
               include_in_total: d.include_in_total === undefined ? null : d.include_in_total,
               decided_at: d.decided_at || null};
      if (d.verdict) o = Object.assign({verdict: d.verdict}, o);
      out.decisions[k] = o;
    });
    return JSON.stringify(out, null, 2);
  };
  S.reviewFilename = function () {
    var name = (S.runInfo && S.runInfo.name) || S.review.run.name || 'run';
    return U.safeName(name) + '.review.json';
  };
  S.markSaved = function () {
    S.dirty = false;
    S.savedAt = new Date();
    bus.emit('review:saved', {at: S.savedAt});
  };

  function validate(obj) {
    if (!obj || typeof obj !== 'object') throw new Error('不是审阅文件（内容不是 JSON 对象）');
    if (obj.schema !== REVIEW_SCHEMA) {
      throw new Error('不是本程序的审阅文件（schema 应为 ' + REVIEW_SCHEMA + '，实为 ' + (obj.schema || '无') + '）');
    }
    if (obj.decisions && typeof obj.decisions !== 'object') throw new Error('审阅文件中的 decisions 格式不对');
    if (obj.notes && !Array.isArray(obj.notes)) throw new Error('审阅文件中的 notes 格式不对');
  }
  function normaliseDecisions(src) {
    var out = {};
    Object.keys(src || {}).forEach(function (k) {
      var d = src[k] || {};
      var v = U.VERDICTS.indexOf(d.verdict) >= 0 ? d.verdict : null;
      var charges = {};
      Object.keys(d.charges || {}).forEach(function (z) {
        if (U.VERDICTS.indexOf(d.charges[z]) >= 0) charges[z] = d.charges[z];
      });
      out[k] = {verdict: v, charges: charges, comment: String(d.comment || ''),
                include_in_total: d.include_in_total === true || d.include_in_total === false ? d.include_in_total : null,
                decided_at: d.decided_at || null};
    });
    return out;
  }

  /** Load a review file (text or object). Returns {ok, warnings_zh:[..], decisions, notes}. A file
   *  of another run (other fingerprint) is still loaded, by species id, with a warning. */
  S.loadReview = function (json) {
    var obj = typeof json === 'string' ? JSON.parse(json) : json;
    validate(obj);
    var warnings = [];
    var fileFp = obj.run && obj.run.fingerprint;
    var fileFpText = fileFp && typeof fileFp === 'object' ? (fileFp.sha256 ? 'sha256:' + fileFp.sha256 : JSON.stringify(fileFp)) : fileFp;
    if (S.fingerprint && fileFpText && fileFpText !== S.fingerprint) {
      warnings.push('审阅文件的数据指纹与当前打开的运行不同（文件：' + ((obj.run && obj.run.name) || '未命名') +
                    '）。已按物种编号载入，请核对每条结论。');
    } else if (S.fingerprint && !fileFpText) {
      warnings.push('审阅文件没有数据指纹，无法确认它属于当前运行。已按物种编号载入。');
    }
    var decisions = normaliseDecisions(obj.decisions);
    if (S.bundle) {
      var missing = Object.keys(decisions).filter(function (k) { return !S.species(k); });
      if (missing.length) {
        warnings.push(missing.length + ' 条结论对应的物种编号（' + missing.slice(0, 8).join('、') +
                      (missing.length > 8 ? '…' : '') + '）在当前结果中不存在，已保留在审阅文件中。');
      }
    }
    var r = newReview();
    r.run = {name: (S.runInfo && S.runInfo.name) || (obj.run && obj.run.name) || '',
             file: (S.runInfo && S.runInfo.file) || (obj.run && obj.run.file) || '',
             fingerprint: S.fingerprint || fileFpText || null};
    r.method = {name: (S.bundle && S.bundle.method && S.bundle.method.name) || (obj.method && obj.method.name) || ''};
    r.reviewer = String(obj.reviewer || '');
    r.created_at = obj.created_at || r.created_at;
    r.updated_at = U.nowIso();
    r.sample = obj.sample || null;
    r.decisions = decisions;
    r.notes = (obj.notes || []).filter(function (n) { return n && typeof n === 'object'; }).map(function (n, i) {
      return Object.assign({}, n, {id: n.id || ('n' + (i + 1)), text: String(n.text || '')});
    });
    S.review = r;
    S.sample = r.sample;
    S.match = null;
    saveDraftNow();
    S.dirty = false;
    S.savedAt = null;
    bus.emit('review:changed', {loaded: true});
    bus.emit('sample:changed', {target: S.sample});
    return {ok: true, warnings_zh: warnings, decisions: Object.keys(decisions).length, notes: r.notes.length};
  };

  /** Start a new, empty review for the open run (the browser's draft is replaced too). */
  S.clearReview = function () {
    var r = newReview();
    r.run = Object.assign({}, S.review.run);
    r.method = Object.assign({}, S.review.method);
    r.reviewer = S.review.reviewer;
    r.sample = S.review.sample;
    S.review = r;
    touch();
  };

  function draftKey(fp) { return DRAFT_PREFIX + fp; }
  function restoreDraft(fp) {
    if (!fp) return null;
    var raw = storage.get(draftKey(fp));
    if (!raw) return null;
    try {
      var obj = JSON.parse(raw);
      validate(obj);
      var r = newReview();
      Object.assign(r, obj);
      r.decisions = normaliseDecisions(obj.decisions);
      r.notes = Array.isArray(obj.notes) ? obj.notes : [];
      return r;
    } catch (err) {
      return null;
    }
  }
  function saveDraftNow() {
    if (!S.autosave || !S.fingerprint || storage.ok === false) return false;
    return storage.set(draftKey(S.fingerprint), S.serialise());
  }
  var scheduleSave = U.debounce(function () {
    if (saveDraftNow()) bus.emit('review:autosaved', {at: new Date()});
  }, 300);
  /** Commit edits still waiting in a text field (the comment box: 'review:flush'), then write
   *  the browser draft at once. Called before every save, export and final-results request. */
  S.flushAutosave = function () {
    bus.emit('review:flush', {});
    scheduleSave.flush();
  };
  S.drafts = function () {
    return storage.keys(DRAFT_PREFIX).map(function (k) {
      var raw = storage.get(k) || '';
      var obj = null;
      try { obj = JSON.parse(raw); } catch (err) { obj = null; }
      return {key: k, bytes: raw.length * 2, name: obj && obj.run && obj.run.name,
              updated_at: obj && obj.updated_at,
              count: obj && obj.decisions ? Object.keys(obj.decisions).length : 0};
    });
  };
  S.clearDrafts = function () {
    storage.keys(DRAFT_PREFIX).forEach(storage.remove);
  };
  window.addEventListener('pagehide', function () { S.flushAutosave(); });
  window.addEventListener('beforeunload', function (e) {
    S.flushAutosave();
    // with browser storage working the draft is kept; warn only when it is not
    if (S.dirty && storage.ok === false) {
      e.preventDefault();
      e.returnValue = '';
    }
  });
})();
