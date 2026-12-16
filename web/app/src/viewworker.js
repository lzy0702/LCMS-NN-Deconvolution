/*
 * View worker of the offline lcmsdeconv page: answers chromatogram, EIC, spectrum, scan, 2D map,
 * TIC and species-spectrum queries on the run's raw data while the Python worker is busy.
 *
 * Plain JavaScript, started by bridge.js as a classic blob: worker. Its source is packed as one
 * asset: heatmap_core.js (self.LCMSHeatmap), tic_core.js (self.LCMSTic) and spectrum_core.js
 * (self.LCMSSpectrum) first, then this file; without them the 'heatmap', 'tic' and 'sumSpectrum'
 * queries answer with an error and the others still work.
 * The run arrives as typed arrays (transferred, not copied):
 *   rt:Float64Array[n] (min), pol:Int8Array[n], off:Uint32Array[n+1], mz:Float64Array[N],
 *   inten:Float32Array[N], kind ("profile" | "centroid"), prof?:Uint8Array[n] (1: a profile
 *   scan; a run of both kinds is "centroid" as a whole), chrom:[{key, name, kind, unit, polarity,
 *   t:Float64Array, y:Float64Array}]
 * Scan i holds the points off[i] .. off[i+1]-1, sorted by m/z. A new 'load' replaces the run
 * (after processing: the run as processing read it).
 *
 * Messages in:  {t:'load', seq, source, store}  {t:'clear'}  {t:'q', id, op, args}
 * Messages out: {t:'loaded', seq, info | error}  {t:'r', id, ok, value | error, ms}
 * Queries (op): info, chromatograms, eic, scanAt,
 *   spectrum     the display average of a time range (binned; `points`: the bins before the cut;
 *                `rt`: [first, last] RT of the scans averaged, when any; `nearest`: true where no scan
 *                of any polarity lies in the range and the nearest scan of the polarity is shown)
 *   heatmap      args = the 2D map request of LCMSHeatmap.handle; the Map's grid is transferred
 *   tic          args = {op: 'windows' | 'trace' | 'suggest', ...} as LCMSTic.handle takes it
 *   sumSpectrum  args = {polarity, rt, scans, mzRange, lo, hi, maxPoints} as LCMSSpectrum.handle
 *                takes it: a species' averaged spectrum as the result's (Run.sum_frames) for the
 *                m/z range in view; E_MISMATCH where the run is not the result's
 */
'use strict';

var S = null;
var work = null; // reusable buffers of the spectrum binning

function err(code, message, message_zh) {
  return { code: code, message: message, message_zh: message_zh, detail: '' };
}

// The run's arrays in one object that stays the same while the run is loaded: the 2D map and
// TIC modules keep their per-run tables in a WeakMap keyed by it.
function load(store, source) {
  var n = store.rt.length;
  var pols = {};
  for (var i = 0; i < n; i++) pols[store.pol[i]] = (pols[store.pol[i]] || 0) + 1;
  var keys = Object.keys(pols).map(Number).sort(function (a, b) { return pols[b] - pols[a]; });
  S = {
    rt: store.rt, pol: store.pol, off: store.off, mz: store.mz, inten: store.inten,
    kind: store.kind === 'profile' || store.kind === 'centroid' ? store.kind : undefined,
    prof: store.prof && store.prof.length === n ? store.prof : undefined,
    chrom: store.chrom || [], n: n, points: store.mz.length, polarities: keys, counts: pols,
    source: source || store.source || null
  };
  work = null;
  return info();
}

function info() {
  if (!S) return null;
  var mzMin = Infinity, mzMax = -Infinity;
  for (var i = 0; i < S.n; i++) {
    var a = S.off[i], b = S.off[i + 1];
    if (b > a) {
      if (S.mz[a] < mzMin) mzMin = S.mz[a];
      if (S.mz[b - 1] > mzMax) mzMax = S.mz[b - 1];
    }
  }
  return {
    scans: S.n, points: S.points, polarities: S.polarities, scans_by_polarity: S.counts,
    rt_range: S.n ? [S.rt[0], S.rt[S.n - 1]] : null,
    mz_range: isFinite(mzMin) ? [mzMin, mzMax] : null,
    kind: S.kind || null, source: S.source,
    modules: { heatmap: !!self.LCMSHeatmap, tic: !!self.LCMSTic, spectrum: !!self.LCMSSpectrum },
    chromatograms: S.chrom.map(function (c) {
      return { key: c.key, name: c.name, kind: c.kind, unit: c.unit, polarity: c.polarity, points: c.t ? c.t.length : 0 };
    })
  };
}

// the polarity a query reads: the one asked for, else the run's most common one
function polarityOf(args) {
  if (args && (args.polarity === 1 || args.polarity === -1 || args.polarity === 0)) return args.polarity;
  if (args && (args.polarity === '+' || args.polarity === 'positive')) return 1;
  if (args && (args.polarity === '-' || args.polarity === 'negative')) return -1;
  return S.polarities.length > 1 ? S.polarities[0] : null; // null: every scan
}

// first index in [lo, hi) with mz[index] >= x
function lowerBound(arr, x, lo, hi) {
  while (lo < hi) {
    var m = (lo + hi) >>> 1;
    if (arr[m] < x) lo = m + 1; else hi = m;
  }
  return lo;
}
// first scan with rt >= t
function scanFrom(t) { return lowerBound(S.rt, t, 0, S.n); }

function scanRange(rtRange) {
  var a = 0, b = S.n;
  if (rtRange && rtRange.length === 2) {
    if (rtRange[0] != null && isFinite(rtRange[0])) a = scanFrom(rtRange[0]);
    if (rtRange[1] != null && isFinite(rtRange[1])) b = lowerBound(S.rt, rtRange[1], 0, S.n);
    while (b < S.n && S.rt[b] <= rtRange[1]) b++;
  }
  return [a, b];
}

function chromatograms() {
  return S.chrom.map(function (c) {
    return {
      key: c.key, name: c.name, kind: c.kind, unit: c.unit, polarity: c.polarity,
      attached: !!c.attached,
      t: new Float64Array(c.t), y: new Float64Array(c.y)
    };
  });
}

// summed intensity in [mzLo, mzHi] per scan of the polarity (and RT range)
function eic(args) {
  var lo = +args.mzLo, hi = +args.mzHi;
  if (!(hi >= lo)) { var x = lo; lo = hi; hi = x; }
  var pol = polarityOf(args);
  var r = scanRange(args.rtRange);
  var t = new Float64Array(r[1] - r[0]), y = new Float64Array(r[1] - r[0]);
  var k = 0;
  for (var i = r[0]; i < r[1]; i++) {
    if (pol !== null && S.pol[i] !== pol) continue;
    var a = S.off[i], b = S.off[i + 1];
    var j = lowerBound(S.mz, lo, a, b), s = 0;
    for (; j < b && S.mz[j] <= hi; j++) s += S.inten[j];
    t[k] = S.rt[i];
    y[k] = s;
    k++;
  }
  return { t: t.slice(0, k), y: y.slice(0, k), polarity: pol };
}

function nearestScan(rt, pol) {
  var i = scanFrom(rt), best = -1, bd = Infinity, q;
  for (q = i; q < S.n; q++) if (pol === null || S.pol[q] === pol) { bd = S.rt[q] - rt; best = q; break; }
  for (q = i - 1; q >= 0; q--) if (pol === null || S.pol[q] === pol) { if (rt - S.rt[q] <= bd) best = q; break; }
  return best;
}

function scanAt(args) {
  var pol = polarityOf(args);
  var i = nearestScan(+args.rt, pol);
  if (i < 0) return { index: -1, rt: null, mz: new Float64Array(0), y: new Float64Array(0), polarity: pol };
  var a = S.off[i], b = S.off[i + 1];
  return { index: i, rt: S.rt[i], polarity: S.pol[i], mz: S.mz.slice(a, b), y: Float64Array.from(S.inten.subarray(a, b)) };
}

// The scans the point spacing is measured on: five spread over the range and the five with the
// most points inside [lo, hi] (a few sparse scans, e.g. at the start of a run, would otherwise
// give bins so wide that neighbouring isotope peaks of the dense scans merge).
function stepScans(scans, lo, hi) {
  var n = scans.length, pick = new Set(), k, top = [];
  var spread = Math.min(n, 5);
  for (k = 0; k < spread; k++) pick.add(scans[Math.min(n - 1, Math.floor((k + 0.5) * n / spread))]);
  for (k = 0; k < n; k++) {
    var s = scans[k], a = S.off[s], b = S.off[s + 1];
    var c = lowerBound(S.mz, hi, a, b) - lowerBound(S.mz, lo, a, b);
    if (c > 1 && (top.length < 5 || c > top[top.length - 1][0])) {
      top.push([c, s]);
      top.sort(function (x, y) { return y[0] - x[0]; });
      if (top.length > 5) top.pop();
    }
  }
  top.forEach(function (t) { pick.add(t[1]); });
  return Array.from(pick).sort(function (x, y) { return x - y; });
}

// typical spacing of neighbouring points (lower decile of the positive steps) in the scans
function typicalStep(scans, lo, hi) {
  var steps = [];
  for (var q = 0; q < scans.length && steps.length < 20000; q++) {
    var i = scans[q], a = lowerBound(S.mz, lo, S.off[i], S.off[i + 1]), b = S.off[i + 1];
    for (var j = a + 1; j < b && S.mz[j] <= hi && steps.length < 20000; j++) {
      var d = S.mz[j] - S.mz[j - 1];
      if (d > 0) steps.push(d);
    }
  }
  if (!steps.length) return (hi - lo) / 1000 || 1e-3;
  steps.sort(function (x, y) { return x - y; });
  return steps[Math.floor(steps.length * 0.1)];
}

// Mean spectrum of the scans in [rtLo, rtHi]: the points go into bins of about the data's own
// spacing (per scan the largest point of a bin counts, so a bin never adds two points of one
// scan), divided by the number of scans; then cut down to maxPoints by keeping each group's
// lowest and highest point, so peak tops stay.
function spectrum(args) {
  var pol = polarityOf(args);
  var r = scanRange([Math.min(args.rtLo, args.rtHi), Math.max(args.rtLo, args.rtHi)]);
  var nearest = false;
  if (r[1] <= r[0]) { // no scan inside: the nearest one
    var q0 = nearestScan((+args.rtLo + +args.rtHi) / 2, pol);
    r = q0 < 0 ? [0, 0] : [q0, q0 + 1];
    nearest = true;
  }
  var scans = [];
  for (var i = r[0]; i < r[1]; i++) if (pol === null || S.pol[i] === pol) scans.push(i);
  var res = spectrumOf(scans, pol, args);
  if (scans.length) res.rt = [S.rt[scans[0]], S.rt[scans[scans.length - 1]]];
  if (nearest) res.nearest = true;
  return res;
}
// the binned mean of the scans given (as above), for args.mzRange where it is given
function spectrumOf(scans, pol, args) {
  var maxPoints = Math.max(16, Math.min(+args.maxPoints || 8000, 1000000));
  if (!scans.length) return { mz: new Float64Array(0), y: new Float64Array(0), scans: 0, polarity: pol };
  var lo = Infinity, hi = -Infinity;
  if (args.mzRange && args.mzRange.length === 2 && args.mzRange[0] != null && args.mzRange[1] != null) {
    lo = Math.min(args.mzRange[0], args.mzRange[1]);
    hi = Math.max(args.mzRange[0], args.mzRange[1]);
  } else {
    scans.forEach(function (s) {
      var a = S.off[s], b = S.off[s + 1];
      if (b > a) { if (S.mz[a] < lo) lo = S.mz[a]; if (S.mz[b - 1] > hi) hi = S.mz[b - 1]; }
    });
  }
  if (!(hi > lo)) {
    if (hi === lo && isFinite(lo)) { hi = lo + 1e-6; } else return { mz: new Float64Array(0), y: new Float64Array(0), scans: scans.length, polarity: pol };
  }
  var MAXBINS = 2000000, MAXSTEP = 0.5;
  // about the data's own spacing; never wider than MAXSTEP, so that peaks of sparse centroid
  // scans stay apart
  var dx = Math.max(Math.min(typicalStep(stepScans(scans, lo, hi), lo, hi) * 0.999, MAXSTEP), (hi - lo) / MAXBINS);
  var nb = Math.min(MAXBINS, Math.floor((hi - lo) / dx) + 1);
  if (!work || work.n < nb) {
    work = { n: nb, acc: new Float64Array(nb), cur: new Float32Array(nb), stamp: new Int32Array(nb),
      wmz: new Float64Array(nb), w: new Float64Array(nb) };
  } else {
    work.acc.fill(0, 0, nb); work.wmz.fill(0, 0, nb); work.w.fill(0, 0, nb);
  }
  work.stamp.fill(-1, 0, nb);
  var acc = work.acc, cur = work.cur, stamp = work.stamp, wmz = work.wmz, w = work.w;
  var first = nb, last = -1;
  for (var k = 0; k < scans.length; k++) {
    var s = scans[k], a = lowerBound(S.mz, lo, S.off[s], S.off[s + 1]), b = S.off[s + 1];
    for (var j = a; j < b; j++) {
      var m = S.mz[j];
      if (m > hi) break;
      var v = S.inten[j];
      var bi = Math.floor((m - lo) / dx);
      if (bi >= nb) bi = nb - 1;
      if (stamp[bi] !== k) { stamp[bi] = k; cur[bi] = v; acc[bi] += v; }
      else if (v > cur[bi]) { acc[bi] += v - cur[bi]; cur[bi] = v; }
      if (v > 0) { wmz[bi] += v * m; w[bi] += v; }
      if (bi < first) first = bi;
      if (bi > last) last = bi;
    }
  }
  var ns = scans.length;
  if (last < first) return { mz: new Float64Array(0), y: new Float64Array(0), scans: ns, polarity: pol };
  // the bins that hold a point (an empty bin between two points is no zero of the spectrum)
  var used = new Int32Array(last - first + 1), nu = 0;
  for (var b0 = first; b0 <= last; b0++) if (stamp[b0] >= 0) used[nu++] = b0;
  var posOf = function (b) { return w[b] > 0 ? wmz[b] / w[b] : lo + (b + 0.5) * dx; };
  var outMz, outY, n = 0;
  if (nu <= maxPoints) {
    outMz = new Float64Array(nu); outY = new Float64Array(nu);
    for (var u = 0; u < nu; u++) { outMz[n] = posOf(used[u]); outY[n] = acc[used[u]] / ns; n++; }
  } else {
    var groups = Math.max(1, Math.floor(maxPoints / 2));
    var per = nu / groups;
    outMz = new Float64Array(groups * 2); outY = new Float64Array(groups * 2);
    for (var g = 0; g < groups; g++) {
      var g0 = Math.floor(g * per), g1 = Math.min(nu, Math.floor((g + 1) * per));
      if (g1 <= g0) continue;
      var iMin = used[g0], iMax = used[g0];
      for (var u2 = g0 + 1; u2 < g1; u2++) {
        var bb = used[u2];
        if (acc[bb] < acc[iMin]) iMin = bb;
        if (acc[bb] > acc[iMax]) iMax = bb;
      }
      var p = iMin < iMax ? [iMin, iMax] : iMin > iMax ? [iMax, iMin] : [iMax];
      for (var z = 0; z < p.length; z++) { outMz[n] = posOf(p[z]); outY[n] = acc[p[z]] / ns; n++; }
    }
  }
  return { mz: outMz.slice(0, n), y: outY.slice(0, n), scans: ns, polarity: pol, bin_width: dx, points: nu };
}

// ------------------------------------------------------------------ 2D maps and TIC
function moduleError(name) {
  return { code: 'E_PY', message: name + ' is not loaded in the view worker',
    message_zh: '图形查询线程缺少计算模块（' + name + '），请重新复制整个文件夹。', detail: '' };
}

// The 2D map (LCMSHeatmap.handle): m/z x time or neutral mass x time; the request's id comes back
function heatmap(args) {
  if (!self.LCMSHeatmap) throw { lcms: moduleError('heatmap_core.js') };
  var map = self.LCMSHeatmap.handle(S, args);
  if (args && args.id != null) map.id = args.id;
  return map;
}

// The TIC or BPC with background ions left out, background-ion suggestions, or the windows of
// regions.tic_exclude entries (LCMSTic.handle)
var TIC_OPS = ['windows', 'trace', 'suggest'];
function tic(args) {
  if (!self.LCMSTic) throw { lcms: moduleError('tic_core.js') };
  if (TIC_OPS.indexOf(args && args.op) < 0) {
    throw { lcms: err('E_INPUT', 'unknown TIC query ' + (args && args.op), '未知的 TIC 查询：' + String(args && args.op)) };
  }
  var v = self.LCMSTic.handle(S, args);
  if (Array.isArray(v)) return { list: v, ms: v.ms };   // an array's own fields do not survive posting
  return v;
}

// A species' averaged spectrum for the m/z range in view (LCMSSpectrum.handle): its faults
// (E_MISMATCH, E_INPUT) keep their codes; without the module, E_INPUT
function sumSpectrum(args) {
  if (!self.LCMSSpectrum) { var me = moduleError('spectrum_core.js'); me.code = 'E_INPUT'; throw { lcms: me }; }
  try {
    return self.LCMSSpectrum.handle(S, args);
  } catch (ex) {
    if (ex && ex.code && ex.message_zh) {
      throw { lcms: { code: ex.code, message: String(ex.message || ex.code), message_zh: ex.message_zh, detail: ex.detail != null ? ex.detail : '' } };
    }
    throw ex;
  }
}

function transferOf(v) {
  var out = [];
  if (!v || typeof v !== 'object') return out;
  if (Array.isArray(v)) { v.forEach(function (x) { out = out.concat(transferOf(x)); }); return out; }
  for (var k in v) {
    var x = v[k];
    if (ArrayBuffer.isView(x)) { if (out.indexOf(x.buffer) < 0) out.push(x.buffer); }
  }
  return out;
}

var OPS = {
  info: function () { return info(); },
  chromatograms: function () { return chromatograms(); },
  eic: eic,
  spectrum: spectrum,
  scanAt: scanAt,
  heatmap: heatmap,
  tic: tic,
  sumSpectrum: sumSpectrum
};

function failure(ex) {
  if (ex && ex.lcms) return ex.lcms;
  var text = String((ex && ex.message) || ex);
  // the TIC module's checks of regions.tic_exclude entries carry their own Chinese text
  if (ex && ex.message_zh) return { code: 'E_INPUT', message: text, message_zh: ex.message_zh, detail: '' };
  var mem = /RangeError|allocation failed|out of memory/i.test(text);
  return { code: mem ? 'E_MEM' : 'E_PY', message: text,
    message_zh: mem ? '内存不足，无法完成此查询。请缩小范围后重试。' : '查询失败', detail: String((ex && ex.stack) || ex) };
}

self.onmessage = function (e) {
  var m = e.data || {};
  if (m.t === 'load') {
    try {
      self.postMessage({ t: 'loaded', seq: m.seq, info: load(m.store, m.source) });
    } catch (ex) {
      // a store that cannot be read (missing arrays): no run is held, and the page is told
      S = null;
      work = null;
      self.postMessage({ t: 'loaded', seq: m.seq, error: { code: 'E_PY', message: 'view store not loaded: ' + String((ex && ex.message) || ex),
        message_zh: '原始数据视图未能载入，自由浏览与二维图暂不可用。', detail: String((ex && ex.stack) || ex) } });
    }
    return;
  }
  if (m.t === 'clear') { S = null; work = null; return; }
  if (m.t !== 'q') return;
  var fn = OPS[m.op];
  if (!fn) { self.postMessage({ t: 'r', id: m.id, ok: false, error: err('E_INPUT', 'unknown query ' + m.op, '未知的查询') }); return; }
  if (!S) { self.postMessage({ t: 'r', id: m.id, ok: false, error: err('E_INPUT', 'no run open', '尚未打开数据文件') }); return; }
  try {
    var t0 = performance.now();
    var v = fn(m.args || {});
    self.postMessage({ t: 'r', id: m.id, ok: true, value: v, ms: Math.round((performance.now() - t0) * 10) / 10 }, transferOf(v));
  } catch (ex) {
    self.postMessage({ t: 'r', id: m.id, ok: false, error: failure(ex) });
  }
};
