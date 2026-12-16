/*
 * lcmsdeconv web: a species' averaged spectrum at full resolution (pure computation, no DOM).
 *
 * Classic script for a page or a worker (defines self.LCMSSpectrum) and a CommonJS module for Node
 * (module.exports). The review's spectrum of a species (bundle species[id].view.spectrum) is the
 * average of the species' scans as lcmsdeconv.views._spectrum makes it: the scans summed by
 * lcmsdeconv.core.model.Run.sum_frames, divided by their number, then cut down for the bundle.
 * When the plot is zoomed, the View worker computes the same average again for the m/z range in
 * view, from the run as processing read it; this file is that computation. It repeats the Python
 * side step by step, and both change together (web/app/tests/spectrum_core.test.mjs compares
 * them through Python):
 *
 *   - the scans: those of the polarity with rt0 <= rt <= rt1, in the store's order; their count
 *     must be the bundle's `scans` (else E_MISMATCH: the run is not the one the result was made
 *     from); each cut to the bundle's mz_range as Spectrum.sliced cuts it (first point >= lo,
 *     last point <= hi); a scan with no point there still counts in the divisor;
 *   - scans that share one m/z axis (the same values) are added point by point;
 *   - otherwise the sum lives on the union of the scans' m/z values (sorted, each value once):
 *     a profile scan is read by linear interpolation within its own segments, its own value at
 *     its points and nothing inside its gaps or outside its range (lcmsdeconv.core.profile:
 *     scan_points, gap_mask, local_spacing, profile_on_axis); its gaps are judged on its whole
 *     slice of mz_range, so a sub-range gets the same values as the whole range; the sum is kept
 *     non-negative when every profile scan is; centroid scans then add their points where they
 *     lie;
 *   - the sum is stored as float32 and divided by the number of scans.
 *
 * Only the union points inside the asked range [lo, hi] are computed. With more of them than
 * maxPoints the answer is cut down as lcmsdeconv.views.decimate cuts (decimateIndex; the first
 * and last point are kept as well, so the answer starts and ends on the asked range's own points).
 * `gaps` lists the answer's steps k -> k+1 over which some m/z was measured by no scan (no profile
 * piece spans it): the average is zero there, between the points (lcmsdeconv.core.profile.union_cover,
 * as the bundle's `gaps`; a step counts as inside the piece that holds its first end).
 *
 * The decision that a step of a scan is a gap compares two logarithm differences; a step that is
 * exactly at the threshold (a gap of three grid steps on a fixed grid) is decided by the last bit
 * of the logarithm, which differs between numpy builds and the browser: there the two sides can
 * differ.
 *
 *   LCMSSpectrum.handle(store, req) -> {mz: Float64Array, y: Float64Array, gaps: Int32Array,
 *       complete, points, scans, range: [first, last], ms}
 *     req = {polarity: 1 | -1, rt: [rt0, rt1], scans: N, mzRange: [lo, hi], lo?, hi?, maxPoints?}
 *     errors (thrown Error with .code, .message_zh, .detail): E_MISMATCH (detail {expected,
 *     found}), E_INPUT (a bad request)
 *   LCMSSpectrum.localSpacing(g), gapMask(x), scanPoints(x, v), decimateIndex(y, maxPoints)
 *     the Python functions of the same names (local_spacing, gap_mask, scan_points, and the
 *     indices views.decimate keeps)
 *
 * store (the View worker's): {rt: Float64Array[n] (min), pol: Int8Array[n], off: Uint32Array[n+1]
 * (scan i holds the points off[i] .. off[i+1]-1, sorted by m/z), mz: Float64Array[N],
 * inten: Float32Array[N], kind: "profile" | "centroid", prof?: Uint8Array[n] (1: a profile scan;
 * without it the run's kind decides)}. The prepared scans of the last request are kept per store,
 * so a zoom reads only the union of the range it asks for.
 */
(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module && module.exports) module.exports = api;
  if (root) root.LCMSSpectrum = api;
}(typeof self !== 'undefined' ? self : (typeof globalThis !== 'undefined' ? globalThis : null), function () {
  'use strict';

  // lcmsdeconv.core.profile
  var GAP_FACTOR = 3.0;
  var GAP_WINDOW = 65;
  var SPACING_Q = 20.0 / 100;   // SPACING_PERCENTILE as numpy's quantile
  var SPACING_SPREAD = 3.0;
  var REPEAT_REL = 1e-9;
  var MAX_POINTS = 1000000;

  var caches = typeof WeakMap === 'function' ? new WeakMap() : null;

  function now() { return (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now(); }

  function fault(code, message, messageZh, detail) {
    var e = new Error(message);
    e.code = code;
    e.message_zh = messageZh;
    e.detail = detail == null ? '' : detail;
    return e;
  }
  function inputError(message, messageZh) { return fault('E_INPUT', message, messageZh); }

  function lowerBound(arr, x, lo, hi) {   // first index in [lo, hi) with arr[index] >= x
    while (lo < hi) { var m = (lo + hi) >>> 1; if (arr[m] < x) lo = m + 1; else hi = m; }
    return lo;
  }
  function upperBound(arr, x, lo, hi) {   // first index in [lo, hi) with arr[index] > x
    while (lo < hi) { var m = (lo + hi) >>> 1; if (arr[m] <= x) lo = m + 1; else hi = m; }
    return lo;
  }

  // numpy's percentile (method "linear") of the sorted values a[0..w-1]
  function quantileSorted(a, w, q) {
    var vi = w * q + (1 + q * (1 - 1 - 1)) - 1;   // numpy's virtual index, in its order of operations
    if (vi >= w - 1) return a[w - 1];
    if (vi < 0) return a[0];
    var i = Math.floor(vi), t = vi - i;
    var lo = a[i], hi = a[i + 1], d = hi - lo;
    return t >= 0.5 ? hi - d * (1 - t) : lo + d * t;
  }
  function median(vals) {
    var s = Float64Array.from(vals).sort(), n = s.length;
    return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2;
  }

  /** local_spacing: the scan's own spacing around each of its consecutive spacings g. */
  function localSpacing(g, window) {
    var n = g.length;
    var out = new Float64Array(n);
    if (!n) return out;
    var w = Math.max(1, Math.min(window || GAP_WINDOW, n));
    var nb = Math.floor(n / w);
    var vals = [], centres = [];
    var block = new Float64Array(w);
    for (var b = 0; b < nb; b++) {
      for (var k = 0; k < w; k++) block[k] = g[b * w + k];
      block.sort();
      vals.push(quantileSorted(block, w, SPACING_Q));
      centres.push(b * w + 0.5 * (w - 1));
    }
    if (n > nb * w) {   // the remainder, judged with the spacings just before it
      for (var r = 0; r < w; r++) block[r] = g[n - w + r];
      block.sort();
      vals.push(quantileSorted(block, w, SPACING_Q));
      centres.push(n - 0.5 * (w + 1));
    }
    var cap = SPACING_SPREAD * median(vals);
    for (var v = 0; v < vals.length; v++) vals[v] = Math.min(vals[v], cap);
    // numpy's interp over the block centres, held at the ends
    var m = centres.length, j = 0;
    for (var x = 0; x < n; x++) {
      if (x <= centres[0]) { out[x] = vals[0]; continue; }
      if (x >= centres[m - 1]) { out[x] = vals[m - 1]; continue; }
      while (j + 1 < m && centres[j + 1] <= x) j++;
      if (centres[j] === x) { out[x] = vals[j]; continue; }
      var slope = (vals[j + 1] - vals[j]) / (centres[j + 1] - centres[j]);
      out[x] = slope * (x - centres[j]) + vals[j];
    }
    return out;
  }

  /** gap_mask: for each pair of neighbours of the sorted positive axis x, is the spacing a gap?
   *  (Uint8Array of x.length - 1; 1 = a gap) */
  function gapMask(x, factor) {
    var n = x.length;
    if (n < 2) return new Uint8Array(0);
    var f = factor || GAP_FACTOR;
    var g = new Float64Array(n - 1);
    var prev = Math.log(x[0]);
    for (var k = 1; k < n; k++) { var l = Math.log(x[k]); g[k - 1] = l - prev; prev = l; }
    var s = localSpacing(g);
    var out = new Uint8Array(n - 1);
    for (var i = 0; i < n - 1; i++) out[i] = g[i] > f * s[i] ? 1 : 0;
    return out;
  }

  /** scan_points: the scan's points, a repeated m/z (within REPEAT_REL) kept once with the mean of
   *  its values. x must be sorted (store scans are). Returns {x, v} (the inputs when nothing repeats). */
  function scanPoints(x, v) {
    var n = x.length, rep = false;
    for (var k = 1; k < n; k++) if (x[k] - x[k - 1] <= REPEAT_REL * Math.abs(x[k])) { rep = true; break; }
    if (!rep) return { x: x, v: v };
    var ox = [], ov = [], sum = v[0], cnt = 1;
    ox.push(x[0]);
    for (var i = 1; i < n; i++) {
      if (x[i] - x[i - 1] > REPEAT_REL * Math.abs(x[i])) {
        ov.push(sum / cnt);
        ox.push(x[i]);
        sum = v[i]; cnt = 1;
      } else { sum += v[i]; cnt++; }
    }
    ov.push(sum / cnt);
    return { x: Float64Array.from(ox), v: Float64Array.from(ov) };
  }

  /** The indices lcmsdeconv.views.decimate keeps of y cut down to maxPoints: maxPoints / 2
   *  consecutive groups of the points, of each its first lowest and first highest point. */
  function decimateIndex(y, maxPoints) {
    var n = y.length, i;
    if (!(maxPoints > 0) || n <= maxPoints) {
      var all = new Int32Array(n);
      for (i = 0; i < n; i++) all[i] = i;
      return all;
    }
    var bins = Math.max(1, Math.floor(maxPoints / 2));
    var k = Math.ceil(n / bins);
    bins = Math.ceil(n / k);
    var out = [];
    for (var b = 0; b < bins; b++) {
      var s = b * k, e = Math.min(n, s + k);
      var iMin = s, iMax = s;
      var vMin = isFinite(y[s]) ? y[s] : 0, vMax = vMin;
      for (i = s + 1; i < e; i++) {
        var v = isFinite(y[i]) ? y[i] : 0;
        if (v < vMin) { vMin = v; iMin = i; }
        if (v > vMax) { vMax = v; iMax = i; }
      }
      if (iMin < iMax) { out.push(iMin); out.push(iMax); }
      else if (iMax < iMin) { out.push(iMax); out.push(iMin); }
      else out.push(iMin);
    }
    return Int32Array.from(out);
  }

  // ------------------------------------------------------------------ the request
  function finite(v) { return typeof v === 'number' && isFinite(v); }
  function readRequest(S, req) {
    req = req || {};
    var pol = req.polarity === 1 || req.polarity === -1 ? req.polarity
      : req.polarity === '+' || req.polarity === 'positive' ? 1
        : req.polarity === '-' || req.polarity === 'negative' ? -1 : null;
    if (pol === null) throw inputError('sumSpectrum: polarity must be 1 or -1', '谱图查询缺少极性');
    var rt = req.rt;
    if (!rt || rt.length !== 2 || !finite(+rt[0]) || !finite(+rt[1]) || +rt[0] > +rt[1]) {
      throw inputError('sumSpectrum: rt must be [rt0, rt1]', '谱图查询的保留时间范围无效');
    }
    var nScans = +req.scans;
    if (!(nScans >= 1) || Math.floor(nScans) !== nScans) throw inputError('sumSpectrum: scans must be a positive integer', '谱图查询的扫描次数无效');
    var mzr = req.mzRange;
    if (!mzr || mzr.length !== 2 || !finite(+mzr[0]) || !finite(+mzr[1]) || +mzr[0] > +mzr[1]) {
      throw inputError('sumSpectrum: mzRange must be [lo, hi]', '谱图查询的 m/z 范围无效');
    }
    var a = req.lo != null ? +req.lo : +mzr[0], b = req.hi != null ? +req.hi : +mzr[1];
    if (!finite(a) || !finite(b) || a > b) throw inputError('sumSpectrum: lo and hi must be numbers, lo <= hi', '谱图查询的显示范围无效');
    var maxPoints = req.maxPoints != null ? Math.floor(+req.maxPoints) : MAX_POINTS;
    if (!(maxPoints >= 4)) throw inputError('sumSpectrum: maxPoints must be at least 4', '谱图查询的点数上限无效');
    if (!S || !S.rt || !S.off || !S.mz || !S.inten) throw inputError('no run open', '尚未打开数据文件');
    return {
      pol: pol, rt0: +rt[0], rt1: +rt[1], scans: nScans, mzLo: +mzr[0], mzHi: +mzr[1],
      lo: Math.max(a, +mzr[0]), hi: Math.min(b, +mzr[1]), maxPoints: Math.min(maxPoints, MAX_POINTS)
    };
  }

  function isProfile(S, i) {
    if (S.prof && S.prof.length === S.rt.length) return S.prof[i] !== 0;
    return S.kind !== 'centroid';
  }

  // The scans of a request cut to mz_range, prepared once (kept for the store's last request):
  // [{start, end, profile, x, v, piece, nonneg}] in scan order, with `same` when they share one axis.
  function prepare(S, q) {
    var key = [q.pol, q.rt0, q.rt1, q.scans, q.mzLo, q.mzHi].join('|');
    var c = caches ? caches.get(S) : null;
    if (c && c.key === key) return c.prep;
    var n = S.rt.length, sel = [];
    for (var i = 0; i < n; i++) {
      if (S.pol[i] !== q.pol) continue;
      var t = S.rt[i];
      if (t >= q.rt0 && t <= q.rt1) sel.push(i);
    }
    if (sel.length !== q.scans) {
      throw fault('E_MISMATCH', 'the run holds ' + sel.length + ' scans of the polarity in the time range, the result ' + q.scans,
        '打开的原始数据与结果对不上（该时间范围内有 ' + sel.length + ' 次扫描，结果为 ' + q.scans + ' 次）',
        { expected: q.scans, found: sel.length });
    }
    var parts = [];
    sel.forEach(function (s) {
      var a = S.off[s], b = S.off[s + 1];
      var start = lowerBound(S.mz, q.mzLo, a, b), end = upperBound(S.mz, q.mzHi, start, b);
      if (end > start) parts.push({ scan: s, start: start, end: end, profile: isProfile(S, s) });
    });
    // scans that share one axis are added point by point
    var same = parts.length > 0;
    for (var p = 1; p < parts.length && same; p++) {
      var r0 = parts[0], rp = parts[p];
      if (rp.end - rp.start !== r0.end - r0.start) { same = false; break; }
      for (var k = 0; k < r0.end - r0.start; k++) if (S.mz[r0.start + k] !== S.mz[rp.start + k]) { same = false; break; }
    }
    var anyProfile = parts.some(function (x) { return x.profile; });
    var prep = { parts: parts, same: same, anyProfile: anyProfile, nonneg: true, axisCover: null };
    if (same) {
      if (anyProfile) prep.axisCover = axisCover(S.mz.subarray(parts[0].start, parts[0].end));
    } else {
      parts.forEach(function (x) {
        if (!x.profile) return;
        var sp = scanPoints(S.mz.subarray(x.start, x.end), S.inten.subarray(x.start, x.end));
        x.x = sp.x;
        x.v = sp.v;
        var gm = gapMask(sp.x);
        x.piece = new Uint8Array(gm.length);
        for (var g = 0; g < gm.length; g++) x.piece[g] = gm[g] ? 0 : 1;
        var nn = true;
        for (var j = 0; j < sp.v.length; j++) if (!(sp.v[j] >= 0)) { nn = false; break; }
        if (!nn) prep.nonneg = false;
      });
    }
    if (caches) caches.set(S, { key: key, prep: prep });
    return prep;
  }

  // Scans on one axis: the steps of the axis inside a piece of it (union_cover of one scan on its
  // own points; a repeated m/z is one point, its zero-width step belongs to the piece after it).
  function axisCover(ax) {
    var n = ax.length, cover = new Uint8Array(Math.max(0, n - 1)), j;
    var sp = scanPoints(ax, ax), gm = gapMask(sp.x);
    if (sp.x === ax) {
      for (j = 0; j < gm.length; j++) cover[j] = gm[j] ? 0 : 1;
      return cover;
    }
    for (var k = 0; k < gm.length; k++) {
      if (gm[k]) continue;
      var j1 = lowerBound(ax, sp.x[k + 1], 0, n);
      for (j = lowerBound(ax, sp.x[k], 0, n); j < j1; j++) cover[j] = 1;
    }
    return cover;
  }

  // the union of the scans' m/z values within [lo, hi], sorted, each value once
  function unionAxis(S, parts, lo, hi) {
    var total = 0, ranges = [];
    parts.forEach(function (x) {
      var a = lowerBound(S.mz, lo, x.start, x.end), b = upperBound(S.mz, hi, a, x.end);
      ranges.push([a, b]);
      total += b - a;
    });
    var all = new Float64Array(total), k = 0;
    ranges.forEach(function (r) { all.set(S.mz.subarray(r[0], r[1]), k); k += r[1] - r[0]; });
    all.sort();
    var m = 0;
    for (var i = 0; i < all.length; i++) if (i === 0 || all[i] !== all[m - 1]) all[m++] = all[i];
    return all.subarray(0, m);
  }

  // A profile scan (x, v, piece) read at the union points U: added to total; cover[j] = 1 where
  // the step U[j] -> U[j + 1] lies inside one of its pieces.
  function addProfile(x, v, piece, U, total, cover) {
    var m = x.length, nU = U.length;
    if (!m || !nU) return;
    var j = lowerBound(U, x[0], 0, nU);
    if (j >= nU) return;
    var k = upperBound(x, U[j], 0, m) - 1;
    while (j < nU) {
      var q = U[j];
      while (k + 1 < m && x[k + 1] <= q) k++;
      if (k >= m - 1) {   // the scan's last point, or beyond it
        if (x[m - 1] === q) total[j] += v[m - 1];
        break;
      }
      if (piece[k]) {
        if (x[k] === q) total[j] += v[k];
        else total[j] += (v[k + 1] - v[k]) / (x[k + 1] - x[k]) * (q - x[k]) + v[k];
        if (j + 1 < nU) cover[j] = 1;
        j++;
      } else {
        if (x[k] === q) total[j] += v[k];
        // nothing inside the gap: on to the gap's far end
        j = lowerBound(U, x[k + 1], j + 1, nU);
      }
    }
  }

  /** The 'sumSpectrum' query (see the file's text). */
  function handle(S, req) {
    var t0 = now();
    var q = readRequest(S, req);
    var prep = prepare(S, q);
    var U, total, cover, j, i;
    if (prep.same) {
      var r0 = prep.parts[0];
      var a = lowerBound(S.mz, q.lo, r0.start, r0.end), b = upperBound(S.mz, q.hi, a, r0.end);
      U = S.mz.slice(a, b);
      total = new Float64Array(U.length);
      prep.parts.forEach(function (x) {
        var off = x.start - r0.start;
        for (var jj = 0; jj < U.length; jj++) total[jj] += S.inten[a + off + jj];
      });
      cover = new Uint8Array(Math.max(0, U.length - 1));
      if (prep.axisCover) for (j = 0; j + 1 < U.length; j++) cover[j] = prep.axisCover[a - r0.start + j];
    } else {
      U = unionAxis(S, prep.parts, q.lo, q.hi);
      total = new Float64Array(U.length);
      cover = new Uint8Array(Math.max(0, U.length - 1));
      prep.parts.forEach(function (x) { if (x.profile) addProfile(x.x, x.v, x.piece, U, total, cover); });
      if (prep.nonneg) for (j = 0; j < total.length; j++) if (total[j] < 0) total[j] = 0;
      prep.parts.forEach(function (x) {
        if (x.profile) return;
        var a2 = lowerBound(S.mz, q.lo, x.start, x.end), b2 = upperBound(S.mz, q.hi, a2, x.end);
        for (var p = a2; p < b2; p++) total[lowerBound(U, S.mz[p], 0, U.length)] += S.inten[p];
      });
    }
    var nU = U.length, y = new Float64Array(nU);
    for (j = 0; j < nU; j++) y[j] = Math.fround(total[j]) / q.scans;
    var complete = nU <= q.maxPoints, idx;
    if (complete) idx = null;
    else {
      // the first and last point as well, so that the answer starts and ends on the range's points
      var kept = decimateIndex(y, q.maxPoints), list = [];
      if (kept[0] !== 0) list.push(0);
      for (i = 0; i < kept.length; i++) list.push(kept[i]);
      if (list[list.length - 1] !== nU - 1) list.push(nU - 1);
      idx = Int32Array.from(list);
    }
    var outMz, outY, gaps = [];
    if (!idx) {
      outMz = Float64Array.from(U);
      outY = y;
      for (j = 0; j + 1 < nU; j++) if (!cover[j]) gaps.push(j);
    } else {
      // a kept step is a gap when any step of the union inside it is
      var unc = new Int32Array(nU);
      for (j = 1; j < nU; j++) unc[j] = unc[j - 1] + (cover[j - 1] ? 0 : 1);
      outMz = new Float64Array(idx.length);
      outY = new Float64Array(idx.length);
      for (i = 0; i < idx.length; i++) {
        outMz[i] = U[idx[i]];
        outY[i] = y[idx[i]];
        if (i + 1 < idx.length && unc[idx[i + 1]] - unc[idx[i]] > 0) gaps.push(i);
      }
    }
    return {
      mz: outMz, y: outY, gaps: Int32Array.from(gaps), complete: complete, points: nU, scans: q.scans,
      range: nU ? [U[0], U[nU - 1]] : [q.lo, q.hi], ms: Math.round((now() - t0) * 10) / 10
    };
  }

  return {
    GAP_FACTOR: GAP_FACTOR,
    GAP_WINDOW: GAP_WINDOW,
    SPACING_PERCENTILE: SPACING_Q * 100,
    SPACING_SPREAD: SPACING_SPREAD,
    REPEAT_REL: REPEAT_REL,
    localSpacing: localSpacing,
    gapMask: gapMask,
    scanPoints: scanPoints,
    decimateIndex: decimateIndex,
    handle: handle
  };
}));
