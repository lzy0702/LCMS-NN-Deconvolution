/* lcmsdeconv web page: event bus, shared helpers and the page state (run, result bundle, review,
 * sample information, display filters). Loaded first of the page scripts; classic script, no
 * modules. The review is saved to the browser's storage after every change (per run
 * fingerprint) and restored when the same run is opened again. Review entries on a species
 * (decisions, notes on its plots) record the species they were made on and are matched to each
 * new result by mass and retention time, not by species id (S.reconcile). The review also holds
 * the spectra pinned in the free viewer for comparison (viewer_pins: their times and polarity,
 * no data; S.pins, S.setPins, S.normalisePins), kept only for the data file they were made on.
 * The analyst's own calculations on a spectrum (手工计算: picked peaks with their charge and
 * neutral mass, m/z worked out from a mass and marked found or not found, each with a note) are
 * kept in manual (S.manual, S.addManual, S.updateManual, S.removeManual); notes on the
 * software's marks are kept on the species' decision (charge_notes: per charge state;
 * judgement_notes: per judgement code) and on the run (run_notes: per run judgement code). */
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
            hideRejected: false, insource: 'all'};
  }

  function newReview() {
    var now = U.nowIso();
    return {schema: REVIEW_SCHEMA, run: {name: '', file: '', fingerprint: null}, method: {name: ''},
            reviewer: '', created_at: now, updated_at: now, sample: null, decisions: {}, notes: [],
            unmatched: [], result: null, viewer_pins: [], manual: [], run_notes: {}};
  }

  // ------------------------------------------------------------------ manual calculations
  // A record of 手工计算 (LCMS.ui.manual):
  //   {id: "m3", kind: "charge" | "check", created_at, updated_at, note,
  //    spectrum: {from: "viewer" | "review", kind: "scan" | "range" | "species", polarity, rt?, rt0?,
  //               rt1?, species_id?, species? (anchor)}   the spectrum it was made on
  //    carrier,                                           the ion carrying each charge (H, NH4, ...)
  //    charge:  mode: "isotope" | "series", peaks: [{mz, y}], z? (isotope), mono_index?, mass_mono?,
  //             mass_mean?, mass_top?, charges? (series, per peak), mass, sd?, ppm?
  //    check:   mass, z, mz, nearest: {mz, ppm, rel} | null, status: "found" | "not_found" | null}
  var MANUAL_KINDS = {charge: 1, check: 1};
  var MANUAL_STATUS = {found: 1, not_found: 1};
  function finiteOr(v) {
    if (typeof v === 'string' && v.trim() !== '') v = Number(v);
    return typeof v === 'number' && isFinite(v) ? v : null;
  }
  function normaliseManualOne(m) {
    if (!m || typeof m !== 'object' || !MANUAL_KINDS[m.kind]) return null;
    var o = {id: String(m.id || ''), kind: m.kind, created_at: m.created_at || null, updated_at: m.updated_at || null,
             note: String(m.note || ''), carrier: String(m.carrier || 'H')};
    var sp = m.spectrum && typeof m.spectrum === 'object' ? m.spectrum : {};
    o.spectrum = {from: sp.from === 'review' ? 'review' : 'viewer',
                  kind: sp.kind === 'range' || sp.kind === 'species' ? sp.kind : 'scan',
                  polarity: pinPolarity(sp.polarity) || 1};
    ['rt', 'rt0', 'rt1'].forEach(function (k) { if (finiteOr(sp[k]) !== null) o.spectrum[k] = finiteOr(sp[k]); });
    if (sp.species_id !== undefined && sp.species_id !== null) o.spectrum.species_id = sp.species_id;
    if (sp.species && typeof sp.species === 'object') o.spectrum.species = normaliseAnchor(sp.species);
    if (m.kind === 'charge') {
      o.mode = m.mode === 'series' ? 'series' : 'isotope';
      o.peaks = (Array.isArray(m.peaks) ? m.peaks : []).map(function (p) {
        return p && finiteOr(p.mz) !== null ? {mz: finiteOr(p.mz), y: finiteOr(p.y)} : null;
      }).filter(Boolean);
      if (!o.peaks.length) return null;
      ['z', 'mono_index', 'mass_mono', 'mass_mean', 'mass_top', 'mass', 'sd', 'ppm'].forEach(function (k) {
        if (finiteOr(m[k]) !== null) o[k] = finiteOr(m[k]);
      });
      if (Array.isArray(m.charges)) o.charges = m.charges.map(finiteOr);
      if (o.mass === undefined) return null;
    } else {
      o.mass = finiteOr(m.mass);
      o.z = finiteOr(m.z);
      o.mz = finiteOr(m.mz);
      if (o.mass === null || o.z === null || o.mz === null) return null;
      var n = m.nearest && typeof m.nearest === 'object' ? m.nearest : null;
      o.nearest = n && finiteOr(n.mz) !== null ? {mz: finiteOr(n.mz), ppm: finiteOr(n.ppm), rel: finiteOr(n.rel)} : null;
      o.status = MANUAL_STATUS[m.status] ? m.status : null;
    }
    return o;
  }
  /** The valid records of a list: {records, dropped}; ids made unique (m1, m2, ...). */
  function normaliseManual(list) {
    var out = [], dropped = 0, used = {};
    (Array.isArray(list) ? list : []).forEach(function (m) {
      var o = normaliseManualOne(m);
      if (!o) { dropped++; return; }
      if (!o.id || used[o.id]) {
        var k = out.length + 1;
        while (used['m' + k]) k++;
        o.id = 'm' + k;
      }
      used[o.id] = true;
      out.push(o);
    });
    return {records: out, dropped: dropped};
  }
  function normaliseNoteMap(src, keyOk) {
    var out = {};
    if (!src || typeof src !== 'object') return out;
    Object.keys(src).forEach(function (k) {
      var t = String(src[k] == null ? '' : src[k]);
      if (t && (!keyOk || keyOk(k))) out[k] = t;
    });
    return out;
  }

  // ------------------------------------------------------------------ pinned spectra
  // A spectrum pinned in the free viewer: what it is, never its data (read again from the run):
  //   {id: "p3", slot: 1..8, kind: "scan" | "range", polarity: 1 | -1,
  //    rt, index?                  a scan (index: its place in the file's order, informative)
  //    rt0, rt1, scans?            a time range (scans: the count when it was pinned, informative)
  //    from: "viewer" | "species", species?: {mass, name}, hidden, created_at,
  //    bg?: {rt0, rt1}             the background time range taken off it (扣背景)}
  // The viewer keeps the rules of slots, the limit and duplicates; this keeps the list valid.
  var MAX_PINS = 8;
  function pinPolarity(v) {
    if (typeof v === 'string') {
      if (/^\s*(neg|-)/i.test(v)) return -1;
      if (/^\s*(pos|\+)/i.test(v)) return 1;
      v = Number(v);
    }
    return typeof v === 'number' && isFinite(v) && v !== 0 ? (v < 0 ? -1 : 1) : null;
  }
  function pinNum(v) {
    if (typeof v === 'string' && v.trim() !== '') v = Number(v);
    return typeof v === 'number' && isFinite(v) ? v : null;
  }
  function pinInt(v) {
    v = pinNum(v);
    return v !== null && v >= 0 && Math.floor(v) === v ? v : null;
  }
  /** The valid pins of a list, as stored: {pins, dropped} (dropped: entries left out, as invalid
   *  or beyond the eighth). Entries need a kind, finite times and a polarity; rt0 > rt1 is
   *  swapped; ids are made unique ("p<n>"); slots are integers 1..8, unique (an invalid or
   *  repeated slot takes the lowest free one). */
  function normalisePins(list) {
    var src = Array.isArray(list) ? list : [], out = [], dropped = 0;
    src.forEach(function (p) {
      if (!p || typeof p !== 'object' || (p.kind !== 'scan' && p.kind !== 'range')) { dropped++; return; }
      var polarity = pinPolarity(p.polarity);
      if (polarity === null) { dropped++; return; }
      var o = {id: typeof p.id === 'string' && p.id ? p.id : null, slot: p.slot, kind: p.kind, polarity: polarity};
      if (p.kind === 'scan') {
        o.rt = pinNum(p.rt);
        if (o.rt === null) { dropped++; return; }
        var idx = pinInt(p.index);
        if (idx !== null) o.index = idx;
      } else {
        var a = pinNum(p.rt0), b = pinNum(p.rt1);
        if (a === null || b === null) { dropped++; return; }
        o.rt0 = Math.min(a, b);
        o.rt1 = Math.max(a, b);
        var sc = pinInt(p.scans);
        if (sc !== null) o.scans = sc;
      }
      o.from = p.from === 'species' ? 'species' : 'viewer';
      if (p.species && typeof p.species === 'object') {
        o.species = {mass: pinNum(p.species.mass), name: String(p.species.name || '')};
      }
      if (p.bg && typeof p.bg === 'object') {
        var b0 = pinNum(p.bg.rt0), b1 = pinNum(p.bg.rt1);
        if (b0 !== null && b1 !== null) o.bg = {rt0: Math.min(b0, b1), rt1: Math.max(b0, b1)};
      }
      o.hidden = p.hidden === true;
      o.created_at = typeof p.created_at === 'string' && p.created_at ? p.created_at : U.nowIso();
      if (out.length >= MAX_PINS) { dropped++; return; }
      out.push(o);
    });
    // ids: unique, "p<n>" where missing or repeated
    var ids = {}, n = 0;
    out.forEach(function (o) { if (o.id && !ids[o.id]) ids[o.id] = true; else o.id = null; });
    out.forEach(function (o) {
      if (o.id) return;
      do { n += 1; } while (ids['p' + n]);
      o.id = 'p' + n;
      ids[o.id] = true;
    });
    // slots: kept where valid and first; the others take the lowest free one
    var used = {};
    out.forEach(function (o) {
      var sl = pinInt(o.slot);
      if (sl !== null && sl >= 1 && sl <= MAX_PINS && !used[sl]) used[sl] = true; else o.slot = null;
      if (o.slot !== null) o.slot = sl;
    });
    out.forEach(function (o) {
      if (o.slot !== null) return;
      for (var k = 1; k <= MAX_PINS; k++) if (!used[k]) { o.slot = k; used[k] = true; return; }
    });
    return {pins: out, dropped: dropped};
  }
  function copyPin(p) {
    var o = Object.assign({}, p);
    if (p.species) o.species = Object.assign({}, p.species);
    if (p.bg) o.bg = Object.assign({}, p.bg);
    return o;
  }

  // ------------------------------------------------------------------ review entries and species
  // Species ids are given by processing, in the order the species were found: processing the run
  // again with other settings can give the same species another id, and the id to another
  // species. Each decision and each note on a species therefore records the species it was made
  // on (its anchor: polarity, masses, retention time; U.speciesAnchor), and after every
  // processing, and when a review file is loaded against a result, S.reconcile() matches the
  // entries to the result's species by anchor (U.anchorScore), not by id. An entry that no
  // species matches goes to review.unmatched: shown with a warning, kept in the review file, and
  // never applied to (nor exported with) another species. report/final.py checks the same rule
  // before every export (checked_review) with the same tolerances.
  var ANCHOR = U.ANCHOR = {ppm: 30, da: 0.05, rt_min: 0.25, rt_edge: 0.02};
  var ANCHOR_KEYS = ['mass', 'mass_type', 'mass_mono', 'mass_average', 'rt_apex', 'rt_start', 'rt_end', 'polarity', 'name'];
  function finite(v) { return typeof v === 'number' && isFinite(v) ? v : null; }
  /** What identifies a species apart from its id (kept with each review entry as 'species'). */
  U.speciesAnchor = function (sp) {
    if (!sp) return null;
    var out = {};
    ANCHOR_KEYS.forEach(function (k) {
      var v = sp[k];
      out[k] = v === undefined ? null : v;
    });
    out.name = String(out.name || '').trim();
    return out;
  };
  /** How far species sp is from the species a review entry recorded, in tolerances (0: the same
   *  values); null where it is not that species: another polarity, no mass of the same kind
   *  (monoisotopic, average, or the main mass of the same type) within 30 ppm (at least
   *  0.05 Da), or apexes more than 0.25 min apart with neither apex inside the other's elution
   *  bounds. */
  U.anchorScore = function (a, sp) {
    if (!a || !sp) return null;
    var pa = finite(a.polarity), ps = finite(sp.polarity);
    if (pa && ps && (pa > 0) !== (ps > 0)) return null;
    var best = null;
    var pairs = [['mass_mono', 'mass_mono'], ['mass_average', 'mass_average']];
    if ((a.mass_type || null) === (sp.mass_type || null)) pairs.push(['mass', 'mass']);
    pairs.forEach(function (k) {
      var x = finite(a[k[0]]), y = finite(sp[k[1]]);
      if (x === null || y === null) return;
      var d = Math.abs(x - y) / Math.max(ANCHOR.da, ANCHOR.ppm * 1e-6 * Math.abs(x));
      if (d <= 1 && (best === null || d < best)) best = d;
    });
    if (best === null) return null;
    var ra = finite(a.rt_apex), rs = finite(sp.rt_apex);
    if (ra !== null && rs !== null) {
      var dr = Math.abs(ra - rs);
      var inside = function (t, lo, hi) {
        lo = finite(lo); hi = finite(hi);
        return lo !== null && hi !== null && t >= lo - ANCHOR.rt_edge && t <= hi + ANCHOR.rt_edge;
      };
      if (dr > ANCHOR.rt_min && !inside(ra, sp.rt_start, sp.rt_end) && !inside(rs, a.rt_start, a.rt_end)) return null;
      best += dr / ANCHOR.rt_min;
    }
    return best;
  };
  function hasContent(d) {
    return !!d && !!(d.verdict || Object.keys(d.charges || {}).length || d.comment ||
                     Object.keys(d.charge_notes || {}).length || Object.keys(d.judgement_notes || {}).length ||
                     d.include_in_total === true || d.include_in_total === false);
  }
  U.hasDecision = hasContent;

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
    restored: null,       // {count, notes, pins, pinsDropped, at} when a draft was restored from the browser
    rematch: null,        // what the last S.reconcile() did (see there); not saved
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
    S.rematch = null;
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
                             notes: (restored.notes || []).length, pins: (restored.viewer_pins || []).length,
                             pinsDropped: draftPinsDropped, at: restored.updated_at} : null;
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
    S.reconcile();
    return true;
  };

  /** The processing a result comes from, as a short key: the effective method (settings
   *  changed included), the run switches, the run and the software version. */
  var keyCache = typeof WeakMap === 'function' ? new WeakMap() : null;
  S.resultKey = function (bundle) {
    var b = bundle || S.bundle;
    if (!b) return null;
    if (keyCache && keyCache.has(b)) return keyCache.get(b);
    var cli = b.cli || {};
    var sw = b.software || {};
    var key = 'r1:' + U.hash([(b.method && b.method.yaml) || '', JSON.stringify([cli.merge_adduct_forms, cli.split_isobaric_forms,
      cli.rt_window, cli.assume_polarity]), sw.lcmsdeconv || sw.version || '', S.fingerprint || ''].join('|'));
    if (keyCache) keyCache.set(b, key);
    return key;
  };

  /** Match the review's entries on species (decisions, notes on a species, entries left over
   *  from before) to the species of the result shown, by what each entry recorded of its
   *  species (U.anchorScore; an entry recorded without it, by a page before this rule, by its
   *  id), one decision per species, the closest pairs first. Entries are moved to their
   *  species' ids; entries no species matches go to review.unmatched. Sets S.rematch {at,
   *  moved:[{from, to, mass}], restored, unmatched, byId, total} and emits 'review:rematched'
   *  (and 'review:changed' {rematched:true} when anything moved). */
  S.reconcile = function () {
    var b = S.bundle;
    if (!b) return null;
    var r = S.review;
    var species = b.species || {};
    var ids = Object.keys(species);
    var key = S.resultKey(b);
    var items = [], byKey = {};
    var itemFor = function (k) {
      k = String(k);
      if (!byKey[k]) { byKey[k] = {former: k, anchor: null, decision: null, notes: [], from: 'review'}; items.push(byKey[k]); }
      return byKey[k];
    };
    Object.keys(r.decisions || {}).forEach(function (k) {
      var it = itemFor(k);
      it.decision = r.decisions[k];
      it.anchor = r.decisions[k].species || null;
    });
    var noteItem = new Map();
    (r.notes || []).forEach(function (n) {
      if (!n || n.scope === 'viewer' || n.species_id === null || n.species_id === undefined) return;
      var it = itemFor(n.species_id);
      it.notes.push(n);
      noteItem.set(n, it);
      if (!it.anchor && n.species) it.anchor = n.species;
    });
    (r.unmatched || []).forEach(function (u) {
      if (!u) return;
      items.push({former: String(u.former_id), anchor: u.species || null, decision: u.decision || null,
                  notes: Array.isArray(u.notes) ? u.notes.slice() : [], from: 'unmatched', entry: u});
    });
    if (!items.length) {
      r.result = {key: key, method: (b.method && b.method.name) || ''};
      S.rematch = {at: new Date(), moved: [], restored: 0, unmatched: 0, byId: 0, total: 0};
      bus.emit('review:rematched', S.rematch);
      return S.rematch;
    }
    var pairs = [];
    items.forEach(function (it, i) {
      if (it.anchor) {
        ids.forEach(function (sid) {
          var sc = U.anchorScore(it.anchor, species[sid]);
          if (sc !== null) pairs.push({i: i, sid: sid, s: sc});
        });
      } else if (species[it.former] && it.from === 'review') {
        it.byId = true;   // recorded without its species: by its id, after every recorded entry
        pairs.push({i: i, sid: it.former, s: 1e9});
      }
    });
    pairs.sort(function (x, y) { return x.s - y.s || x.i - y.i; });
    var target = {}, holder = {};
    pairs.forEach(function (p) {
      if (target[p.i] !== undefined) return;
      var it = items[p.i];
      if (hasContent(it.decision)) {
        if (holder[p.sid] !== undefined) return;
        holder[p.sid] = p.i;
      }
      target[p.i] = p.sid;
    });
    var decisions = {}, unmatched = [], moved = [], nById = 0, nRestored = 0;
    var newNotes = new Map();   // note -> its updated copy (or null: unmatched)
    var now = U.nowIso();
    items.forEach(function (it, i) {
      var sid = target[i];
      if (sid === undefined) {
        if (!hasContent(it.decision) && !it.notes.length) return;
        var wanted = pairs.some(function (p) { return p.i === i; });
        var reason = it.entry && it.entry.reason_zh && it.from === 'unmatched' ? it.entry.reason_zh
          : wanted ? '与之相符的物种已有另一条审阅结论'
          : !it.anchor ? '审阅记录没有保存物种的质量和保留时间，本次结果中也没有编号为 ' + it.former + ' 的物种'
          : '本次结果中没有质量和保留时间与之相符的物种';
        unmatched.push({former_id: cleanId(it.former), species: it.anchor, decision: hasContent(it.decision) ? it.decision : null,
                        notes: it.notes.map(function (n) { return n; }), reason_zh: reason,
                        since: (it.entry && it.entry.since) || now, result: (it.entry && it.entry.result) || (r.result && r.result.key) || null});
        it.notes.forEach(function (n) { newNotes.set(n, null); });
        return;
      }
      var anchor = U.speciesAnchor(species[sid]);
      if (it.byId) nById++;
      if (it.from === 'unmatched') nRestored++;
      if (it.decision) {
        var d = Object.assign({}, it.decision, {species: anchor});
        if (hasContent(d)) decisions[sid] = d;
      }
      it.notes.forEach(function (n) {
        newNotes.set(n, Object.assign({}, n, {species_id: cleanId(sid), species: anchor}));
      });
      if (String(sid) !== it.former || it.from === 'unmatched') {
        moved.push({from: cleanId(it.former), to: cleanId(sid), mass: anchor.mass, restored: it.from === 'unmatched'});
      }
    });
    var notes = [];
    (r.notes || []).forEach(function (n) {
      if (!newNotes.has(n)) { notes.push(n); return; }
      var x = newNotes.get(n);
      if (x) notes.push(x);
    });
    items.forEach(function (it, i) {
      if (it.from !== 'unmatched' || target[i] === undefined) return;
      it.notes.forEach(function (n) { var x = newNotes.get(n); if (x) notes.push(x); });
    });
    var before = JSON.stringify([Object.keys(r.decisions || {}).sort(), (r.unmatched || []).length,
      (r.notes || []).map(function (n) { return n && n.species_id; })]);
    r.decisions = decisions;
    r.notes = notes;
    r.unmatched = unmatched;
    var prev = r.result && r.result.key;
    r.result = {key: key, method: (b.method && b.method.name) || ''};
    var after = JSON.stringify([Object.keys(decisions).sort(), unmatched.length,
      notes.map(function (n) { return n && n.species_id; })]);
    var changed = before !== after || moved.length > 0;
    S.rematch = {at: new Date(), moved: moved, restored: nRestored, unmatched: unmatched.length, byId: nById,
                 total: items.length, other_result: !!(prev && prev !== key), seen: false};
    if (changed) {
      S.review.updated_at = now;
      S.dirty = true;
      saveDraftNow();
    }
    bus.emit('review:rematched', S.rematch);
    if (changed) bus.emit('review:changed', {rematched: true});
    return S.rematch;
  };

  /** Give an entry of review.unmatched (by its index) to species id: its decision becomes the
   *  species' decision (replacing one it has) and its notes go to the species. */
  S.assignUnmatched = function (index, id) {
    var u = (S.review.unmatched || [])[index];
    var sp = S.species(id);
    if (!u || !sp) return false;
    var anchor = U.speciesAnchor(sp);
    var key = String(id);
    if (u.decision && hasContent(u.decision)) {
      S.review.decisions[key] = Object.assign({}, u.decision, {species: anchor, result: S.resultKey(),
                                                              decided_at: U.nowIso()});
    }
    (u.notes || []).forEach(function (n) {
      S.review.notes.push(Object.assign({}, n, {species_id: cleanId(id), species: anchor}));
    });
    S.review.unmatched.splice(index, 1);
    touch(cleanId(id));
    bus.emit('note:changed', {op: 'assign'});
    return true;
  };
  /** Delete an entry of review.unmatched (by its index). */
  S.dropUnmatched = function (index) {
    var list = S.review.unmatched || [];
    if (index < 0 || index >= list.length) return false;
    list.splice(index, 1);
    touch();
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
    // the species it is made on, and the result: matched again by these after a new processing
    var sp = S.species(id);
    if (sp) { d.species = U.speciesAnchor(sp); d.result = S.resultKey(); }
    return d;
  }
  function pruneDecision(id) {
    var key = String(id), d = S.review.decisions[key];
    if (!d) return;
    if (!hasContent(d)) {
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
  /** A note on one charge state's reading (the software's mark): text '' removes it. */
  S.setChargeNote = function (id, z, text) {
    var d = decisionFor(id);
    d.charge_notes = d.charge_notes || {};
    var t = String(text || '');
    if (t) d.charge_notes[String(z)] = t; else delete d.charge_notes[String(z)];
    if (!Object.keys(d.charge_notes).length) delete d.charge_notes;
    if (t) d.decided_at = U.nowIso();
    pruneDecision(id);
    touch(cleanId(id));
  };
  /** A note on one of the species' judgements (by its code): text '' removes it. */
  S.setJudgementNote = function (id, code, text) {
    var d = decisionFor(id);
    d.judgement_notes = d.judgement_notes || {};
    var t = String(text || '');
    if (t) d.judgement_notes[String(code)] = t; else delete d.judgement_notes[String(code)];
    if (!Object.keys(d.judgement_notes).length) delete d.judgement_notes;
    if (t) d.decided_at = U.nowIso();
    pruneDecision(id);
    touch(cleanId(id));
  };
  /** A note on one of the run's judgements (by its code): text '' removes it. */
  S.setRunNote = function (code, text) {
    var r = S.review;
    r.run_notes = r.run_notes || {};
    var t = String(text || '');
    if (t) r.run_notes[String(code)] = t; else delete r.run_notes[String(code)];
    touch();
  };
  S.runNote = function (code) {
    return (S.review.run_notes && S.review.run_notes[String(code)]) || '';
  };

  // the records of 手工计算 (copies; change them with addManual / updateManual / removeManual)
  S.manual = function () {
    return (S.review.manual || []).map(function (m) { return JSON.parse(JSON.stringify(m)); });
  };
  S.normaliseManual = normaliseManual;
  /** Keep a record of 手工计算; returns it as stored (id given, times stamped). */
  S.addManual = function (rec) {
    var r = S.review;
    r.manual = r.manual || [];
    var now = U.nowIso();
    var o = normaliseManualOne(Object.assign({}, rec, {id: '', created_at: now, updated_at: now}));
    if (!o) throw new Error('invalid manual record');
    var used = {};
    r.manual.forEach(function (m) { used[m.id] = true; });
    var k = r.manual.length + 1;
    while (used['m' + k]) k++;
    o.id = 'm' + k;
    r.manual.push(o);
    touch();
    bus.emit('manual:changed', {op: 'add', record: o});
    return JSON.parse(JSON.stringify(o));
  };
  /** Change a record (its note, status, ...); returns it as stored, or null. */
  S.updateManual = function (id, patch) {
    var list = S.review.manual || [];
    var i = list.findIndex(function (m) { return m.id === id; });
    if (i < 0) return null;
    var o = normaliseManualOne(Object.assign({}, list[i], patch || {}, {id: id, kind: list[i].kind, created_at: list[i].created_at,
                                                                       updated_at: U.nowIso()}));
    if (!o) return null;
    list[i] = o;
    touch();
    bus.emit('manual:changed', {op: 'update', record: o});
    return JSON.parse(JSON.stringify(o));
  };
  S.removeManual = function (id) {
    var list = S.review.manual || [];
    var i = list.findIndex(function (m) { return m.id === id; });
    if (i < 0) return false;
    var o = list.splice(i, 1)[0];
    touch();
    bus.emit('manual:changed', {op: 'remove', record: o});
    return true;
  };

  S.setInclude = function (id, value) {
    var d = decisionFor(id);
    d.include_in_total = value === null || value === undefined ? null : !!value;
    d.decided_at = U.nowIso();
    pruneDecision(id);
    touch(cleanId(id));
  };
  /** One verdict and/or 计入总量 for many species at once (the 「批量判定」 of the results
   *  page): ``patch`` {verdict?: verdict|null, include_in_total?: true|false|null}; a key left
   *  out is not changed. One draft save and one review:changed for the lot. Returns a function
   *  that puts every species back as it was (its decision, or none). */
  S.batchDecide = function (ids, patch) {
    patch = patch || {};
    if ('verdict' in patch && patch.verdict && U.VERDICTS.indexOf(patch.verdict) < 0) {
      throw new Error('unknown verdict ' + patch.verdict);
    }
    var before = {};
    var now = U.nowIso();
    (ids || []).forEach(function (id) {
      if (id === null || id === undefined) return;
      var key = String(id), old = S.review.decisions[key];
      before[key] = old ? JSON.parse(JSON.stringify(old)) : null;
      var d = decisionFor(id);
      if ('verdict' in patch) d.verdict = patch.verdict || null;
      if ('include_in_total' in patch) {
        d.include_in_total = patch.include_in_total === null || patch.include_in_total === undefined ? null : !!patch.include_in_total;
      }
      d.decided_at = now;
      pruneDecision(id);
    });
    if (Object.keys(before).length) touch();
    return function undo() {
      Object.keys(before).forEach(function (key) {
        if (before[key]) S.review.decisions[key] = before[key];
        else delete S.review.decisions[key];
      });
      if (Object.keys(before).length) touch();
    };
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
    if (n.species_id !== undefined && n.species_id !== null && !n.species && S.species(n.species_id)) {
      n.species = U.speciesAnchor(S.species(n.species_id));
    }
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

  S.normalisePins = normalisePins;
  /** The pinned spectra of the review (copies; write changes back with S.setPins). */
  S.pins = function () {
    var r = S.review;
    return r && Array.isArray(r.viewer_pins) ? r.viewer_pins.map(copyPin) : [];
  };
  /** Replace the pinned spectra (the list is normalised first); saves the draft and emits
   *  review:changed. Returns the list as stored (copies). */
  S.setPins = function (list) {
    S.review.viewer_pins = normalisePins(list).pins;
    touch();
    return S.pins();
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
    var one = function (d) {
      var o = {charges: Object.assign({}, d.charges || {}), comment: d.comment || '',
               include_in_total: d.include_in_total === undefined ? null : d.include_in_total,
               decided_at: d.decided_at || null};
      if (d.verdict) o = Object.assign({verdict: d.verdict}, o);
      if (d.species) o.species = d.species;      // the species it was made on
      if (d.result) o.result = d.result;         // the processing it was made on
      // notes on the software's marks (left out where there are none: older files stay the same)
      if (d.charge_notes && Object.keys(d.charge_notes).length) o.charge_notes = Object.assign({}, d.charge_notes);
      if (d.judgement_notes && Object.keys(d.judgement_notes).length) o.judgement_notes = Object.assign({}, d.judgement_notes);
      return o;
    };
    Object.keys(r.decisions).sort(function (a, b) { return Number(a) - Number(b); }).forEach(function (k) {
      out.decisions[k] = one(r.decisions[k]);
    });
    if (r.result) out.result = r.result;
    // the free viewer's pinned spectra (left out where there are none: older files stay the same)
    if (Array.isArray(r.viewer_pins) && r.viewer_pins.length) out.viewer_pins = r.viewer_pins.map(copyPin);
    // 手工计算 and the notes on the run's judgements (left out where there are none)
    if (Array.isArray(r.manual) && r.manual.length) out.manual = JSON.parse(JSON.stringify(r.manual));
    if (r.run_notes && Object.keys(r.run_notes).length) out.run_notes = Object.assign({}, r.run_notes);
    // entries no species of the result matches: kept, never applied to a species
    out.unmatched = (r.unmatched || []).map(function (u) {
      return {former_id: u.former_id, species: u.species || null, decision: u.decision ? one(u.decision) : null,
              notes: (u.notes || []).slice(), reason_zh: u.reason_zh || '', since: u.since || null, result: u.result || null};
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
      out[k] = normaliseDecision(src[k]);
    });
    return out;
  }
  function normaliseDecision(d) {
    d = d || {};
    var charges = {};
    Object.keys(d.charges || {}).forEach(function (z) {
      if (U.VERDICTS.indexOf(d.charges[z]) >= 0) charges[z] = d.charges[z];
    });
    var o = {verdict: U.VERDICTS.indexOf(d.verdict) >= 0 ? d.verdict : null, charges: charges,
             comment: String(d.comment || ''),
             include_in_total: d.include_in_total === true || d.include_in_total === false ? d.include_in_total : null,
             decided_at: d.decided_at || null};
    if (d.species && typeof d.species === 'object') o.species = normaliseAnchor(d.species);
    if (typeof d.result === 'string') o.result = d.result;
    var cn = normaliseNoteMap(d.charge_notes, function (z) { return /^-?\d+$/.test(z); });
    if (Object.keys(cn).length) o.charge_notes = cn;
    var jn = normaliseNoteMap(d.judgement_notes);
    if (Object.keys(jn).length) o.judgement_notes = jn;
    return o;
  }
  function normaliseAnchor(a) {
    if (!a || typeof a !== 'object') return null;
    var o = {};
    ANCHOR_KEYS.forEach(function (k) {
      var v = a[k];
      o[k] = k === 'name' || k === 'mass_type' ? (v === null || v === undefined ? (k === 'name' ? '' : null) : String(v))
        : finite(typeof v === 'string' ? Number(v) : v);
    });
    return o;
  }
  function normaliseUnmatched(list) {
    if (!Array.isArray(list)) return [];
    return list.filter(function (u) { return u && typeof u === 'object'; }).map(function (u) {
      return {former_id: u.former_id === undefined ? null : u.former_id, species: normaliseAnchor(u.species),
              decision: u.decision ? normaliseDecision(u.decision) : null,
              notes: Array.isArray(u.notes) ? u.notes.filter(function (n) { return n && typeof n === 'object'; }) : [],
              reason_zh: String(u.reason_zh || ''), since: u.since || null, result: u.result || null};
    }).filter(function (u) { return hasContent(u.decision) || u.notes.length; });
  }

  /** Load a review file (text or object). Returns {ok, warnings_zh:[..], decisions, notes, pins,
   *  rematch}. With a result shown, the file's entries are matched to its species by mass and
   *  retention time (S.reconcile); a file of another run (other fingerprint) is still loaded,
   *  with a warning, but not its pinned spectra (times in another file mean other scans). */
  S.loadReview = function (json) {
    var obj = typeof json === 'string' ? JSON.parse(json) : json;
    validate(obj);
    var warnings = [];
    var fileFp = obj.run && obj.run.fingerprint;
    var fileFpText = fileFp && typeof fileFp === 'object' ? (fileFp.sha256 ? 'sha256:' + fileFp.sha256 : JSON.stringify(fileFp)) : fileFp;
    var otherRun = !!(S.fingerprint && fileFpText && fileFpText !== S.fingerprint);
    if (otherRun) {
      warnings.push('审阅文件的数据指纹与当前打开的运行不同（文件：' + ((obj.run && obj.run.name) || '未命名') +
                    '）。已按物种的质量和保留时间对应载入，请核对每条结论。');
    } else if (S.fingerprint && !fileFpText) {
      warnings.push('审阅文件没有数据指纹，无法确认它属于当前运行。已按物种的质量和保留时间对应载入。' +
                    (Array.isArray(obj.viewer_pins) && obj.viewer_pins.length
                      ? '其中的对比谱图可能不属于此运行（对比谱图按保留时间记录），请核对。' : ''));
    }
    var decisions = normaliseDecisions(obj.decisions);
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
    r.unmatched = normaliseUnmatched(obj.unmatched);
    r.result = obj.result && typeof obj.result === 'object' ? obj.result : null;
    var filePins = Array.isArray(obj.viewer_pins) ? obj.viewer_pins : [];
    if (otherRun) {
      r.viewer_pins = [];
      if (filePins.length) {
        warnings.push('审阅文件来自另一数据文件，其中 ' + filePins.length + ' 张对比谱图未载入（对比谱图按保留时间记录，只适用于原数据文件）');
      }
    } else {
      var np = normalisePins(filePins);
      r.viewer_pins = np.pins;
      if (np.dropped) warnings.push(np.dropped + ' 条对比谱图的定义无效，已忽略');
    }
    var nm = normaliseManual(obj.manual);
    r.manual = nm.records;
    if (nm.dropped) warnings.push(nm.dropped + ' 条手工计算记录无效，已忽略');
    if (otherRun && nm.records.length) {
      warnings.push('其中 ' + nm.records.length + ' 条手工计算记录是在另一数据文件的谱图上做的，已载入，请核对。');
    }
    r.run_notes = normaliseNoteMap(obj.run_notes);
    S.review = r;
    S.sample = r.sample;
    S.match = null;
    S.rematch = null;
    var rm = null;
    if (S.bundle) {
      rm = S.reconcile();
      if (rm && rm.byId) {
        warnings.push(rm.byId + ' 条结论或标注在审阅文件中没有记录物种的质量和保留时间（较早的审阅文件），已按物种编号对应，请核对。');
      }
      if (rm && rm.unmatched) {
        warnings.push(rm.unmatched + ' 项结论或标注在当前结果中找不到质量和保留时间相符的物种，已保留在审阅文件中，' +
                      '不会计入任何物种；可在“审阅结论”中把它们对应到正确的物种。');
      }
      if (rm && rm.moved.length) {
        warnings.push(rm.moved.length + ' 项结论或标注的物种编号与审阅文件中不同，已按质量和保留时间对应到当前编号。');
      }
    }
    saveDraftNow();
    S.dirty = false;
    S.savedAt = null;
    bus.emit('review:changed', {loaded: true});
    bus.emit('sample:changed', {target: S.sample});
    return {ok: true, warnings_zh: warnings, decisions: Object.keys(S.review.decisions).length, notes: S.review.notes.length,
            pins: S.review.viewer_pins.length, manual: S.review.manual.length, unmatched: S.review.unmatched.length, rematch: rm};
  };

  /** Start a new, empty review for the open run (the browser's draft is replaced too; the
   *  pinned spectra go with the rest). */
  S.clearReview = function () {
    var r = newReview();
    r.run = Object.assign({}, S.review.run);
    r.method = Object.assign({}, S.review.method);
    r.reviewer = S.review.reviewer;
    r.sample = S.review.sample;
    S.review = r;
    S.rematch = null;
    touch();
    bus.emit('review:rematched', null);
  };

  function draftKey(fp) { return DRAFT_PREFIX + fp; }
  // pins of the last restored draft left out as invalid (S.restored.pinsDropped; said in the toast)
  var draftPinsDropped = 0;
  function restoreDraft(fp) {
    draftPinsDropped = 0;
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
      r.unmatched = normaliseUnmatched(obj.unmatched);
      r.result = obj.result && typeof obj.result === 'object' ? obj.result : null;
      var np = normalisePins(obj.viewer_pins);
      r.viewer_pins = np.pins;
      draftPinsDropped = np.dropped;
      r.manual = normaliseManual(obj.manual).records;
      r.run_notes = normaliseNoteMap(obj.run_notes);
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
