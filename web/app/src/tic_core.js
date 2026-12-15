/*
 * lcmsdeconv web: background ions left out of the total ion current (pure computation, no DOM).
 *
 * Classic script for a page or a worker (defines self.LCMSTic) and a CommonJS module for Node
 * (module.exports). The method setting regions.tic_exclude lists m/z windows whose ions are left
 * out of the TIC (mobile-phase additives, contaminants); the Python side is
 * lcmsdeconv.chrom.tic, and LCMSTic.windows gives the same windows as its windows() for the same
 * entries (web/app/tests/tic_core.test.mjs compares them through Python).
 *
 * Entry forms (as the method file holds them):
 *   {mz, tol = 10, tol_unit: "ppm" | "Da" = "ppm", polarity: "both" | "positive" | "negative"
 *    = "both", charge: 1..10 = 1, isotopes: 0..3 = 0, label?}
 *        the window mz +/- tol and one per isotope peak k = 1..isotopes at
 *        mz + k * 1.0033548378 / charge, each +/- tol (ppm of that peak's own m/z, or Da)
 *   {mz_min, mz_max, polarity = "both", label?}      an m/z range
 * Windows include both ends; overlapping or touching windows are merged.
 *
 *   LCMSTic.check(entries)               -> [{index (null: the list), message_en, message_zh}]
 *   LCMSTic.normalize(entries)           -> entries completed as the method loader completes them
 *                                           (throws an Error with .message_zh where check fails)
 *   LCMSTic.windows(entries, polarity)   -> [{lo, hi}]   polarity 1 | -1 | "positive" | "negative"
 *                                           | null (every entry)
 *   LCMSTic.trace(store, polarity, windows, kind = "tic")
 *       -> {t: Float64Array, y: Float64Array, y_all: Float64Array, kind, polarity, removed_share,
 *           windows, windows_by_polarity?, ms}
 *       the TIC ("tic") or base peak ("bpc", the tallest point outside the windows) of the scans
 *       of one polarity (null: every scan) with the windows left out; y_all the same trace over
 *       every ion; removed_share the share of the summed TIC the windows leave out. windows:
 *       [{lo, hi}] or [[lo, hi]] for every scan; entries (each scan gets the windows of its own
 *       polarity's entries where polarity is null); or {1: windows, -1: windows} by polarity.
 *       Where the scans' windows differ by polarity, windows_by_polarity gives them ("1", "-1")
 *       and windows their union.
 *   LCMSTic.suggest(store, polarity, opts)
 *       -> [{mz, tol, tol_unit, presence, cv, share, label?, key?, name_zh?, polarity, entry,
 *            entries}]   (an array, with .ms)
 *       background ions: m/z channels present in >= opts.minPresence (0.9) of the scans with a
 *       coefficient of variation <= opts.maxCv (0.5) and >= opts.minShare (0.001) of the TIC,
 *       each channel the ln m/z bins (opts.binPpm, 20 ppm) around an apex of the summed signal
 *       down to opts.edge (0.02) of the apex, ranked by their share of the TIC, at most
 *       opts.max (20). Channels that overlap a species' charge-state window (opts.bundle:
 *       bundle.species[*].view.states[*].mz_lo/mz_hi, or opts.states: [{lo, hi}]) or lie in
 *       opts.exclude (windows or entries) are left out. entries are the regions.tic_exclude
 *       entries to add (entry the first): a channel one of opts.presets (the settings row's
 *       presets, lcmsdeconv.chrom.tic.additive_ions()) holds takes that preset's label and its
 *       own entries (the siloxanes' second entry for M+4 and M+5 among them) with a tolerance in
 *       Da, the preset's or wider where the measured channel is wider; any other channel one
 *       entry, tol its half width in ppm, no isotope peaks. tol and tol_unit are the first entry's.
 *       Isotope peaks of an entry sit at the 13C spacing: ions with Si, S, Cl or Br need a
 *       tolerance in Da.
 *   LCMSTic.handle(store, req)           -> dispatch on req.op: "windows" | "trace" | "suggest"
 *
 * store (the View worker's, CONTRACT section 3): {rt: Float64Array[n] (min), pol: Int8Array[n],
 * off: Uint32Array[n + 1] (scan i holds the points off[i] .. off[i+1]-1, sorted by m/z),
 * mz: Float64Array[N], inten: Float32Array[N]}. Per-scan sums are cached per store (WeakMap), so
 * a second trace with other windows reads only the points inside the windows (BPC: the scans the
 * windows touch).
 */
(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module && module.exports) module.exports = api;
  if (root) root.LCMSTic = api;
}(typeof self !== 'undefined' ? self : (typeof globalThis !== 'undefined' ? globalThis : null), function () {
  'use strict';

  var KEY = 'regions.tic_exclude';
  var ISOTOPE_SPACING = 1.0033548378;   // lcmsdeconv.chem.elements.C13_C12_DIFF
  var POINT_KEYS = ['mz', 'tol', 'tol_unit', 'polarity', 'charge', 'isotopes', 'label'];
  var RANGE_KEYS = ['mz_min', 'mz_max', 'polarity', 'label'];
  var ENTRY_KEYS = ['charge', 'isotopes', 'label', 'mz', 'mz_max', 'mz_min', 'polarity', 'tol', 'tol_unit'];
  var DEFAULTS = { tol: 10.0, tol_unit: 'ppm', polarity: 'both', charge: 1, isotopes: 0 };
  var POLARITIES = ['both', 'positive', 'negative'];
  var MAX_ENTRIES = 200;
  var MAX_TOL = { ppm: 1000.0, Da: 5.0 };
  var MAX_ISOTOPES = 3;
  var MAX_CHARGE = 10;
  var MAX_LABEL = 80;
  var WARN_SHARE = 0.5;

  var caches = typeof WeakMap === 'function' ? new WeakMap() : null;
  function now() { return (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now(); }
  function has(o, k) { return Object.prototype.hasOwnProperty.call(o, k) && o[k] !== undefined; }

  // ---------------------------------------------------------------- the entries
  function real(v) {
    if (typeof v !== 'number' || !isFinite(v)) return null;
    return v;
  }
  function whole(v) {
    if (typeof v !== 'number' || !isFinite(v) || Math.floor(v) !== v) return null;
    return v;
  }
  function unit(v) {
    if (typeof v !== 'string') return null;
    var s = v.trim().toLowerCase();
    return s === 'ppm' ? 'ppm' : s === 'da' ? 'Da' : null;
  }
  function polarityName(v) {
    if (typeof v !== 'string') return null;
    var s = v.trim().toLowerCase();
    return POLARITIES.indexOf(s) >= 0 ? s : null;
  }
  function show(v) {
    if (v === undefined || v === null) return 'None';
    if (typeof v === 'string') return "'" + v + "'";
    if (typeof v === 'boolean') return v ? 'True' : 'False';
    try { return typeof v === 'object' ? JSON.stringify(v) : String(v); } catch (e) { return String(v); }
  }
  function g(x) { return String(Number(x.toPrecision(6))); }
  function get(e, k, dflt) { return has(e, k) ? e[k] : dflt; }

  // what is wrong with a list of entries (the same faults as lcmsdeconv.chrom.tic.entry_errors)
  function check(value) {
    var out = [];
    function bad(i, en, zh) { out.push({ index: i, message_en: en, message_zh: zh }); }
    if (value === null || value === undefined) return out;
    if (!Array.isArray(value)) {
      bad(null, 'must be a list of entries, not ' + show(value), '须为条目列表，收到 ' + show(value));
      return out;
    }
    if (value.length > MAX_ENTRIES) {
      bad(null, 'holds ' + value.length + ' entries; at most ' + MAX_ENTRIES,
          '共 ' + value.length + ' 条，最多 ' + MAX_ENTRIES + ' 条');
    }
    for (var i = 0; i < value.length; i++) {
      var e = value[i], n = 'entry ' + (i + 1), zn = '第 ' + (i + 1) + ' 条';
      if (!e || typeof e !== 'object' || Array.isArray(e)) {
        bad(i, n + ' must be a mapping such as {mz: 166.9937, tol: 10}, not ' + show(e),
            zn + '须为 {mz: m/z, tol: 容差} 这样的映射，收到 ' + show(e));
        continue;
      }
      var unknown = Object.keys(e).filter(function (k) { return ENTRY_KEYS.indexOf(k) < 0; }).sort();
      if (unknown.length) {
        bad(i, n + ' has unknown keys ' + unknown.join(', ') + ' (known: ' + ENTRY_KEYS.join(', ') + ')',
            zn + '有未知的键 ' + unknown.join('、') + '（可用：' + ENTRY_KEYS.join('、') + '）');
      }
      if ('mz_min' in e || 'mz_max' in e) {
        var mixed = ['mz', 'tol', 'tol_unit', 'charge', 'isotopes'].filter(function (k) { return k in e; }).sort();
        if (mixed.length) {
          bad(i, n + ' is a range (mz_min, mz_max) and cannot also hold ' + mixed.join(', '),
              zn + '是范围（mz_min、mz_max），不能同时有 ' + mixed.join('、'));
        }
        var lo = real(e.mz_min), hi = real(e.mz_max);
        if (lo === null || lo <= 0) bad(i, n + ': mz_min must be an m/z above 0, not ' + show(e.mz_min), zn + '：mz_min 须为大于 0 的 m/z，收到 ' + show(e.mz_min));
        if (hi === null || hi <= 0) bad(i, n + ': mz_max must be an m/z above 0, not ' + show(e.mz_max), zn + '：mz_max 须为大于 0 的 m/z，收到 ' + show(e.mz_max));
        if (lo !== null && hi !== null && lo > 0 && hi > 0 && !(lo < hi)) {
          bad(i, n + ': mz_min (' + g(lo) + ') must be below mz_max (' + g(hi) + ')',
              zn + '：mz_min（' + g(lo) + '）须小于 mz_max（' + g(hi) + '）');
        }
      } else {
        var mz = real(e.mz);
        if (mz === null || mz <= 0) bad(i, n + ': mz must be an m/z above 0, not ' + show(e.mz), zn + '：mz 须为大于 0 的 m/z，收到 ' + show(e.mz));
        var u = unit(get(e, 'tol_unit', DEFAULTS.tol_unit));
        if (u === null) bad(i, n + ': tol_unit must be ppm or Da, not ' + show(e.tol_unit), zn + '：tol_unit 须为 ppm 或 Da，收到 ' + show(e.tol_unit));
        var tol = real(get(e, 'tol', DEFAULTS.tol));
        if (tol === null || tol <= 0) {
          bad(i, n + ': tol must be a tolerance above 0, not ' + show(e.tol), zn + '：tol 须为大于 0 的容差，收到 ' + show(e.tol));
        } else if (u !== null && tol > MAX_TOL[u]) {
          bad(i, n + ': tol ' + g(tol) + ' ' + u + ' is above the limit of ' + g(MAX_TOL[u]) + ' ' + u,
              zn + '：容差 ' + g(tol) + ' ' + u + ' 超过上限 ' + g(MAX_TOL[u]) + ' ' + u);
        }
        var z = whole(get(e, 'charge', DEFAULTS.charge));
        if (z === null || z < 1 || z > MAX_CHARGE) {
          bad(i, n + ': charge must be a whole number from 1 to ' + MAX_CHARGE + ', not ' + show(e.charge),
              zn + '：charge 须为 1 到 ' + MAX_CHARGE + ' 的整数，收到 ' + show(e.charge));
        }
        var k = whole(get(e, 'isotopes', DEFAULTS.isotopes));
        if (k === null || k < 0 || k > MAX_ISOTOPES) {
          bad(i, n + ': isotopes must be a whole number from 0 to ' + MAX_ISOTOPES + ', not ' + show(e.isotopes),
              zn + '：isotopes 须为 0 到 ' + MAX_ISOTOPES + ' 的整数，收到 ' + show(e.isotopes));
        }
      }
      if (polarityName(get(e, 'polarity', 'both')) === null) {
        bad(i, n + ': polarity must be both, positive or negative, not ' + show(e.polarity),
            zn + '：polarity 须为 both、positive 或 negative，收到 ' + show(e.polarity));
      }
      var label = get(e, 'label', null);
      if (label !== null && (typeof label !== 'string' || Array.from(label).length > MAX_LABEL)) {
        bad(i, n + ': label must be a text of at most ' + MAX_LABEL + ' characters',
            zn + '：label 须为不超过 ' + MAX_LABEL + ' 个字符的文字');
      }
    }
    return out;
  }

  // the entries checked and completed, as lcmsdeconv.chrom.tic.tic_exclude_setting gives them
  function normalize(value) {
    var errors = check(value);
    if (errors.length) {
      var err = new Error(KEY + ': ' + errors[0].message_en);
      err.message_zh = KEY + '：' + errors[0].message_zh;
      err.errors = errors;
      throw err;
    }
    var out = [];
    (value || []).forEach(function (e) {
      var d;
      if ('mz_min' in e || 'mz_max' in e) {
        d = { mz_min: +e.mz_min, mz_max: +e.mz_max, polarity: polarityName(get(e, 'polarity', 'both')) };
      } else {
        d = {
          mz: +e.mz, tol: +get(e, 'tol', DEFAULTS.tol), tol_unit: unit(get(e, 'tol_unit', DEFAULTS.tol_unit)),
          polarity: polarityName(get(e, 'polarity', 'both')), charge: get(e, 'charge', DEFAULTS.charge),
          isotopes: get(e, 'isotopes', DEFAULTS.isotopes)
        };
      }
      if (typeof e.label === 'string' && e.label.trim()) d.label = e.label.trim();
      out.push(d);
    });
    return out;
  }

  function polaritySign(p) {
    if (p === 1 || p === '+' || p === 'positive') return 1;
    if (p === -1 || p === '-' || p === 'negative') return -1;
    return null;
  }
  function applies(e, sign) {
    var p = e.polarity || 'both';
    return sign === null || p === 'both' || ((p === 'positive') === (sign > 0));
  }
  // one checked entry's windows, unmerged (the arithmetic of entry_windows, in its order)
  function entryWindows(e) {
    if ('mz_min' in e) return [[+e.mz_min, +e.mz_max]];
    var mz = +e.mz, tol = +e.tol, z = e.charge | 0, out = [];
    for (var k = 0; k <= (e.isotopes | 0); k++) {
      var c = mz + k * ISOTOPE_SPACING / z;
      var h = e.tol_unit === 'ppm' ? c * tol * 1e-6 : tol;
      out.push([c - h, c + h]);
    }
    return out;
  }
  // [[lo, hi]] sorted and merged where they overlap or touch
  function merge(list) {
    var w = list.map(function (x) { return [+x[0], +x[1]]; });
    w.sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; });
    var out = [];
    for (var i = 0; i < w.length; i++) {
      var last = out[out.length - 1];
      if (last && w[i][0] <= last[1]) last[1] = Math.max(last[1], w[i][1]);
      else out.push([w[i][0], w[i][1]]);
    }
    return out;
  }
  function windows(entries, polarity) {
    var sign = polaritySign(polarity), wins = [];
    normalize(entries).forEach(function (e) {
      if (applies(e, sign)) wins = wins.concat(entryWindows(e));
    });
    return merge(wins).map(function (w) { return { lo: w[0], hi: w[1] }; });
  }
  // a list of regions.tic_exclude entries (not of windows)
  function isEntryList(wins) {
    var first = wins && wins.length ? wins[0] : null;
    return !!(first && typeof first === 'object' && !Array.isArray(first) && !('lo' in first));
  }
  // windows given as [{lo, hi}], [[lo, hi]] or entries -> merged [[lo, hi]]
  function asPairs(wins, polarity) {
    if (!wins || !wins.length) return [];
    if (isEntryList(wins)) {
      return windows(wins, polarity).map(function (w) { return [w.lo, w.hi]; });
    }
    var pairs = [];
    for (var i = 0; i < wins.length; i++) {
      var x = wins[i];
      if (!x) continue;
      var lo = +(x.lo != null ? x.lo : x[0]), hi = +(x.hi != null ? x.hi : x[1]);
      if (isFinite(lo) && isFinite(hi) && hi >= lo) pairs.push([lo, hi]);
    }
    return merge(pairs);
  }
  // the windows the scans of each polarity get: {pos, neg, split}. A mapping by polarity
  // ({1: .., -1: ..} or {positive: .., negative: ..}) gives each its own; so do entries traced
  // over every scan (polarity null), each scan getting its own polarity's entries, as
  // lcmsdeconv.chrom.tic.excluded_traces does with windows by polarity. Otherwise one list.
  function windowSets(wins, sign) {
    if (wins && typeof wins === 'object' && !Array.isArray(wins)) {
      var pick = function (names) {
        for (var i = 0; i < names.length; i++) if (wins[names[i]] != null) return wins[names[i]];
        return [];
      };
      return { pos: asPairs(pick(['1', '+1', '+', 'positive']), 1),
               neg: asPairs(pick(['-1', '-', 'negative']), -1), split: true };
    }
    if (sign === null && isEntryList(wins)) {
      return { pos: asPairs(wins, 1), neg: asPairs(wins, -1), split: true };
    }
    var p = asPairs(wins, sign);
    return { pos: p, neg: p, split: false };
  }
  function asWindows(pairs) { return pairs.map(function (p) { return { lo: p[0], hi: p[1] }; }); }

  // ---------------------------------------------------------------- the traces
  function lowerBound(arr, x, lo, hi) {   // first index in [lo, hi) with arr[index] >= x
    while (lo < hi) { var m = (lo + hi) >>> 1; if (arr[m] < x) lo = m + 1; else hi = m; }
    return lo;
  }
  function upperBound(arr, x, lo, hi) {   // first index in [lo, hi) with arr[index] > x
    while (lo < hi) { var m = (lo + hi) >>> 1; if (arr[m] <= x) lo = m + 1; else hi = m; }
    return lo;
  }
  // per-scan TIC and base peak of the store, computed once
  function scanSums(store) {
    var c = caches ? caches.get(store) : store.__ticCache;
    if (c) return c;
    var n = store.rt.length, off = store.off, it = store.inten;
    var tot = new Float64Array(n), bp = new Float64Array(n);
    for (var i = 0; i < n; i++) {
      var s = 0, m = 0;
      for (var j = off[i], b = off[i + 1]; j < b; j++) { var v = it[j]; s += v; if (v > m) m = v; }
      tot[i] = s; bp[i] = off[i + 1] > off[i] ? m : 0;
    }
    c = { tot: tot, bp: bp };
    if (caches) caches.set(store, c); else store.__ticCache = c;
    return c;
  }
  function scansOf(store, sign) {
    var n = store.rt.length, idx = [];
    for (var i = 0; i < n; i++) if (sign === null || store.pol[i] === sign) idx.push(i);
    return idx;
  }

  function trace(store, polarity, wins, kind) {
    var t0 = now();
    kind = kind === 'bpc' ? 'bpc' : 'tic';
    var sign = polaritySign(polarity);
    var sets = windowSets(wins, sign);
    var sums = scanSums(store);
    var idx = scansOf(store, sign), ns = idx.length;
    var mz = store.mz, it = store.inten, off = store.off, pol = store.pol;
    var t = new Float64Array(ns), y = new Float64Array(ns), yAll = new Float64Array(ns);
    var kept = 0, every = 0, pairs, nw;
    var a = new Int32Array(Math.max(sets.pos.length, sets.neg.length));
    var b = new Int32Array(a.length);
    for (var q = 0; q < ns; q++) {
      var i = idx[q], s0 = off[i], s1 = off[i + 1], total = sums.tot[i];
      pairs = pol[i] < 0 ? sets.neg : sets.pos; nw = pairs.length;
      t[q] = store.rt[i];
      var removed = 0, hit = false, from = s0;
      for (var w = 0; w < nw; w++) {
        var ja = lowerBound(mz, pairs[w][0], from, s1), jb = upperBound(mz, pairs[w][1], ja, s1);
        a[w] = ja; b[w] = jb; from = jb;
        if (jb > ja) {
          hit = true;
          for (var j = ja; j < jb; j++) removed += it[j];
        }
      }
      var k = hit ? Math.max(0, total - removed) : total;
      kept += k; every += total;
      if (kind === 'tic') {
        y[q] = k; yAll[q] = total;
      } else {
        yAll[q] = sums.bp[i];
        if (!hit) { y[q] = sums.bp[i]; continue; }
        var m = 0, p = s0;
        for (w = 0; w < nw; w++) {
          for (j = p; j < a[w]; j++) if (it[j] > m) m = it[j];
          if (b[w] > p) p = b[w];
        }
        for (j = p; j < s1; j++) if (it[j] > m) m = it[j];
        y[q] = m;
      }
    }
    var out = {
      t: t, y: y, y_all: yAll, kind: kind, polarity: sign,
      removed_share: every > 0 ? Math.max(0, 1 - kept / every) : 0,
      windows: asWindows(sets.split ? merge(sets.pos.concat(sets.neg)) : sets.pos), ms: 0
    };
    if (sets.split) out.windows_by_polarity = { '1': asWindows(sets.pos), '-1': asWindows(sets.neg) };
    out.ms = now() - t0;
    return out;
  }

  // ---------------------------------------------------------------- suggestions
  function statePairs(opts, sign) {
    var out = [];
    (opts.states || []).forEach(function (s) {
      var lo = s.lo != null ? s.lo : s.mz_lo, hi = s.hi != null ? s.hi : s.mz_hi;
      if (isFinite(lo) && isFinite(hi)) out.push([+lo, +hi]);
    });
    var bundle = opts.bundle;
    if (bundle && bundle.species) {
      var list = Array.isArray(bundle.species) ? bundle.species : Object.keys(bundle.species).map(function (k) { return bundle.species[k]; });
      list.forEach(function (sp) {
        if (!sp || (sign !== null && sp.polarity != null && polaritySign(sp.polarity) !== null && polaritySign(sp.polarity) !== sign)) return;
        var states = (sp.view && sp.view.states) || sp.states || [];
        states.forEach(function (st) {
          if (isFinite(st.mz_lo) && isFinite(st.mz_hi)) out.push([+st.mz_lo, +st.mz_hi]);
        });
      });
    }
    return merge(out);
  }
  function overlaps(pairs, lo, hi) {
    for (var i = 0; i < pairs.length; i++) if (pairs[i][0] <= hi && pairs[i][1] >= lo) return true;
    return false;
  }
  function inside(pairs, x) {
    for (var i = 0; i < pairs.length; i++) if (pairs[i][0] <= x && x <= pairs[i][1]) return true;
    return false;
  }

  function suggest(store, polarity, opts) {
    var t0 = now();
    opts = opts || {};
    var sign = polaritySign(polarity);
    var minPresence = opts.minPresence != null ? +opts.minPresence : 0.9;
    var maxCv = opts.maxCv != null ? +opts.maxCv : 0.5;
    var minShare = opts.minShare != null ? +opts.minShare : 0.001;
    var maxN = opts.max != null ? +opts.max : 20;
    var binPpm = opts.binPpm != null ? +opts.binPpm : 20;
    // a channel ends where the summed signal falls below this share of its apex, or rises again
    var edge = opts.edge != null ? +opts.edge : 0.02;
    var sample = opts.sampleScans != null ? +opts.sampleScans : 400;
    var idx = scansOf(store, sign), ns = idx.length;
    var out = [];
    if (!ns) return out;
    var mz = store.mz, it = store.inten, off = store.off;
    var sums = scanSums(store);
    var tic = 0;
    for (var q = 0; q < ns; q++) tic += sums.tot[idx[q]];
    if (!(tic > 0)) return out;
    // pass 1, on at most `sample` scans spread over the run: the summed signal per ln m/z bin
    var pick = [];
    var stride = Math.max(1, ns / Math.max(1, sample));
    for (var f = 0; f < ns; f += stride) pick.push(idx[Math.floor(f)]);
    var lo = Infinity, hi = -Infinity;
    pick.forEach(function (i) {
      for (var j = off[i]; j < off[i + 1]; j++) if (mz[j] > 0) { if (mz[j] < lo) lo = mz[j]; break; }
      if (off[i + 1] > off[i]) hi = Math.max(hi, mz[off[i + 1] - 1]);
    });
    if (!(hi > lo)) return out;
    var step = Math.log1p(binPpm * 1e-6), l0 = Math.log(lo);
    var nb = Math.floor((Math.log(hi) - l0) / step) + 2;
    if (nb > 8e6) { step *= nb / 8e6; nb = Math.floor((Math.log(hi) - l0) / step) + 2; }
    var sum = new Float64Array(nb), pres = new Uint32Array(nb);
    pick.forEach(function (i) {
      var last = -1, edgeHi = -Infinity, bin = -1;
      for (var j = off[i], e = off[i + 1]; j < e; j++) {
        var v = it[j];
        if (!(v > 0) || !(mz[j] > 0)) continue;
        if (mz[j] >= edgeHi || bin < 0) {
          bin = Math.floor((Math.log(mz[j]) - l0) / step);
          if (bin < 0) bin = 0; else if (bin >= nb) bin = nb - 1;
          edgeHi = Math.exp(l0 + (bin + 1) * step);
        }
        sum[bin] += v;
        if (bin !== last) { pres[bin]++; last = bin; }
      }
    });
    function s3At(k) { return sum[k - 1] + sum[k] + sum[k + 1]; }
    // candidate channels: apexes of the summed signal, present in enough sampled scans
    var np = pick.length, cands = [];
    var need = Math.max(1, Math.floor(0.5 * minPresence * np));
    for (var bI = 1; bI < nb - 1; bI++) {
      var s3 = s3At(bI);
      if (!(sum[bI] > 0) || sum[bI] < sum[bI - 1] || sum[bI] < sum[bI + 1]) continue;
      if (sum[bI] === sum[bI - 1] && bI > 1) continue;   // a flat top counts once
      if (pres[bI] < need) continue;
      cands.push({ bin: bI, s: s3 });
    }
    cands.sort(function (x, y) { return y.s - x.s; });
    cands = cands.slice(0, Math.max(4 * maxN, 60));
    var states = statePairs(opts, sign);
    var excluded = asPairs(opts.exclude || [], sign);
    var presets = (opts.presets || []).filter(function (p) {
      var e = p.entry || p, pp = e.polarity || p.polarity || 'both';
      return sign === null || pp === 'both' || (pp === 'positive') === (sign > 0);
    });
    var ranked = [];
    cands.forEach(function (c) {
      // the channel: the bins around the apex while the summed signal (3-bin sums, which bridge
      // an empty bin between sparse profile points) falls and stays above edge x apex (at most
      // 50 bins to each side)
      var a = c.bin, b = c.bin, top = s3At(c.bin);
      while (a > 1 && s3At(a - 1) > edge * top && s3At(a - 1) <= s3At(a) && c.bin - a < 50) a--;
      while (b < nb - 2 && s3At(b + 1) > edge * top && s3At(b + 1) <= s3At(b) && b - c.bin < 50) b++;
      var wlo = Math.exp(l0 + a * step), whi = Math.exp(l0 + (b + 1) * step);
      // pass 2, every scan of the polarity: the channel's intensity per scan
      var n1 = 0, s1 = 0, s2 = 0, sw = 0, swm = 0;
      for (var r = 0; r < ns; r++) {
        var i = idx[r], j = lowerBound(mz, wlo, off[i], off[i + 1]), e = off[i + 1], v = 0;
        for (; j < e && mz[j] < whi; j++) { v += it[j]; swm += it[j] * mz[j]; }
        if (v > 0) n1++;
        s1 += v; s2 += v * v;
      }
      sw = s1;
      if (!(sw > 0)) return;
      var mean = s1 / ns, sd = Math.sqrt(Math.max(0, s2 / ns - mean * mean));
      var centre = swm / sw;
      var half = Math.max(centre - wlo, whi - centre);
      ranked.push({
        centre: centre, lo: wlo, hi: whi, presence: n1 / ns, cv: mean > 0 ? sd / mean : Infinity,
        share: s1 / tic, tolPpm: Math.min(MAX_TOL.ppm, Math.max(binPpm, Math.ceil(half / centre * 1e6)))
      });
    });
    ranked.sort(function (x, y) { return y.share - x.share; });
    var covered = [];
    for (var u = 0; u < ranked.length && out.length < maxN; u++) {
      var c = ranked[u];
      if (c.presence < minPresence || c.cv > maxCv || c.share < minShare) continue;
      if (overlaps(states, c.lo, c.hi) || inside(excluded, c.centre) || inside(covered, c.centre)) continue;
      var mzr = Math.round(c.centre * 1e5) / 1e5;
      var match = null, best = Infinity;
      presets.forEach(function (p) {
        var pm = +(p.mz != null ? p.mz : (p.entry && p.entry.mz));
        var d = Math.abs(pm - c.centre);
        if (d <= Math.max(c.centre * c.tolPpm * 1e-6, 0.01) && d < best) { best = d; match = p; }
      });
      var polName = sign === null ? 'both' : sign > 0 ? 'positive' : 'negative';
      var entries, tolOut, unitOut;
      if (match) {
        // the preset's own entries (its isotope peaks, the siloxanes' M+4 entry among them) with
        // a tolerance in Da: the preset's, widened to hold the channel measured here. A ppm
        // window of the channel's width would miss isotope peaks off the 13C spacing (an ion
        // with Si: M+2, M+3 8-11 mDa lower).
        var own = (match.entries && match.entries.length) ? match.entries
          : [match.entry || { mz: match.mz, isotopes: match.isotopes || 0, label: match.label }];
        var pmz = +(own[0].mz != null ? own[0].mz : match.mz);
        var reach = c.centre * c.tolPpm * 1e-6 + Math.abs(c.centre - pmz);
        tolOut = Math.min(MAX_TOL.Da, Math.ceil(reach * 1e4) / 1e4);
        unitOut = 'Da';
        entries = own.map(function (e) {
          var u = unit(e.tol_unit || 'ppm'), et = e.tol != null ? +e.tol : 0, m = +e.mz;
          var da = !(et > 0) ? 0 : u === 'Da' ? et : m * et * 1e-6;
          var d = {
            mz: Math.round(m * 1e5) / 1e5, tol: Math.max(tolOut, Math.ceil(da * 1e4) / 1e4), tol_unit: 'Da',
            polarity: polarityName(e.polarity || '') || polName, charge: e.charge || 1, isotopes: e.isotopes || 0
          };
          var lab = e.label || match.label;
          if (lab) d.label = lab;
          return d;
        });
        tolOut = entries[0].tol;
      } else {
        tolOut = c.tolPpm; unitOut = 'ppm';
        entries = [{ mz: mzr, tol: c.tolPpm, tol_unit: 'ppm', polarity: polName, charge: 1, isotopes: 0 }];
      }
      var s = {
        mz: mzr, tol: tolOut, tol_unit: unitOut, presence: Math.round(c.presence * 1e4) / 1e4,
        cv: Math.round(c.cv * 1e4) / 1e4, share: Math.round(c.share * 1e6) / 1e6, polarity: polName,
        entry: entries[0], entries: entries
      };
      if (match) {
        s.label = match.label || (match.entry && match.entry.label);
        if (match.key) s.key = match.key;
        if (match.name_zh) s.name_zh = match.name_zh;
      }
      windows(entries, sign).forEach(function (w) { covered.push([w.lo, w.hi]); });
      out.push(s);
    }
    out.ms = now() - t0;
    return out;
  }

  function handle(store, req) {
    req = req || {};
    if (req.op === 'windows') return windows(req.entries || [], req.polarity);
    if (req.op === 'trace') return trace(store, req.polarity, req.windows || req.entries || [], req.kind);
    if (req.op === 'suggest') return suggest(store, req.polarity, req.opts || req);
    throw new Error('LCMSTic: unknown op ' + req.op);
  }

  return {
    KEY: KEY,
    ISOTOPE_SPACING: ISOTOPE_SPACING,
    POINT_KEYS: POINT_KEYS,
    RANGE_KEYS: RANGE_KEYS,
    DEFAULTS: DEFAULTS,
    MAX_ENTRIES: MAX_ENTRIES,
    MAX_TOL: MAX_TOL,
    MAX_ISOTOPES: MAX_ISOTOPES,
    MAX_CHARGE: MAX_CHARGE,
    WARN_SHARE: WARN_SHARE,
    ALL_IONS_SUFFIX: ' (all ions)',
    check: check,
    normalize: normalize,
    windows: windows,
    trace: trace,
    suggest: suggest,
    handle: handle,
    scanSums: scanSums
  };
}));
