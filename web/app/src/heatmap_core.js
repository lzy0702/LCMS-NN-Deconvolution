/*
 * lcmsdeconv web: 2D maps of a run (pure computation, no DOM).
 *
 * Classic script for a page or a worker (defines self.LCMSHeatmap) and a CommonJS module for Node
 * (module.exports). Works on the run's raw arrays (the View worker's store) without copying them:
 *   rt Float64Array[nScans] (min, ascending), pol Int8Array[nScans], off Uint32Array[nScans + 1]
 *   (scan i holds the points off[i] .. off[i+1]-1, sorted by m/z), mz Float64Array[N],
 *   inten Float32Array[N], kind "profile" | "centroid" (guessed from the data when missing).
 *
 *   LCMSHeatmap.binMz(store, req)      -> Map   intensity on an m/z x time grid
 *   LCMSHeatmap.binNeutral(store, req) -> Map   intensity on a neutral mass x time grid (display aid)
 *   LCMSHeatmap.handle(store, req)     -> Map   dispatch on req.kind: "mz" | "neutral"
 *   LCMSHeatmap.percentiles(grid, ps)  -> number[]   ps in percent (50, 99, 99.5), over the non-zero
 *                                                    cells, read on at most 200 000 of them
 *   LCMSHeatmap.colorize(grid, nx, ny, opts) -> Uint8ClampedArray RGBA (row 0 = top = highest y)
 *       opts = {scale: "linear" | "log" | "sqrt", floor, ceiling, theme: "light" | "dark",
 *               ramp: "gray" | "blue" (one hue, from the surface's side) | "viridis" (蓝绿黄) |
 *                     "inferno" (黑红黄) (several hues, lightness rising with intensity)}
 *   LCMSHeatmap.speciesColors(n)       -> {light: [hex x n], dark: [hex x n]}   species colours by
 *                                         index (the species' place in the result's species_order)
 *   LCMSHeatmap.oklab(hex), deltaE(hexA, hexB), minDeltaE(list, n)   colour distances (OKLab x 100)
 *
 * req = {kind, polarity (1 | -1 | null = every scan), t0, t1, y0, y1, nx, ny,
 *        yscale: "linear" | "log", agg: "sum" | "max", exclude?: [{lo, hi}] (m/z windows left out),
 *        neutral only: zmin, zmax, carrier (default 1.00727646688 x polarity sign), step (ln grid
 *        step), evidenceFloor (default 0.05), singleCharge (bool)}
 * Map = {kind, polarity, grid: Float32Array(nx*ny) (row-major, row 0 = y0), nx, ny, t0, t1, y0, y1,
 *        yscale, agg, max, min (smallest non-zero cell), nonzero, p50, p75, p90, p99, p995,
 *        scans_used, ms, coarsened, ... (neutral: zmin, zmax, step, groups, carrier,
 *        baseline_groups)}
 *
 * Time: a scan stands for the time between the midpoints to its neighbours of the same polarity
 * (at most one typical scan spacing to each side). A column takes each scan in proportion to the
 * share of the scan's time it covers, divided by the smaller of the scan's time and the column's:
 * with fewer columns than scans the scans are summed (each counted once in all), with more columns
 * than scans each scan fills the columns of its time (no empty stripes).
 * m/z: cells are uniform in the displayed coordinate (log axis: uniform in ln m/z). A profile point
 * stands for the m/z between the midpoints to its neighbours (at most 1e-4 x m/z to each side): when
 * that is narrower than a cell the point is added to its cell, when wider it fills the cells it
 * covers. Centroids are added to their cell.
 *
 * Neutral map: per time column, the summed spectrum on a u = ln(m/z - carrier) grid;
 * ch0 = clip(log10(1 + I/noise), 0, 5) with a robust noise estimate (as estimate_noise_sigma);
 * charge evidence for each z >= 2 as lcmsdeconv.nn.features.comb_evidence (a bin's ch0 times the mean
 * ch0 at the shifts to the charge states z +/- 1, 2, 3); each bin takes its best z where the evidence
 * is > 0 and >= evidenceFloor x the column's best, and its intensity is put at ln M = u + ln z. It is
 * a picture, not the software's deconvolution, and is never used for amounts.
 * Profile data with a raised baseline (a continuous background under the peaks): where most bins of
 * a stretch of the spectrum hold signal, the background level is taken out first and only bins
 * clearly above it (2 x noise) are read. Otherwise the background between two charge states, read at
 * charge 2z + 1 (its neighbours at +/-1 and +/-3 are real states), builds a ghost line at 2M.
 */
(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module && module.exports) module.exports = api;
  if (root) root.LCMSHeatmap = api;
}(typeof self !== 'undefined' ? self : (typeof globalThis !== 'undefined' ? globalThis : null), function () {
  'use strict';

  var PROTON = 1.00727646688;
  var MAX_CELLS = 8000000;
  var MAX_U_BINS = 32768;
  var MIN_STEP = 1e-4;
  // Work allowed for one neutral map: (time groups) x (u bins) x (charges); above it the u step,
  // then the number of time groups, is made coarser (Map.coarsened).
  var NEUTRAL_BUDGET = 2.5e8;
  var MAX_COARSE_STEP = 6e-4;
  var PROFILE_HALF_REL = 1e-4;   // a profile point spreads at most this share of its m/z to each side
  // background under profile peaks (neutral map): blocks of BASE_BLOCK u bins; a block whose bins
  // hold signal at BASE_DENSE or more has a background level; bins must stand BASE_GATE x noise above it
  var BASE_BLOCK = 256;
  var BASE_DENSE = 0.6;
  var BASE_GATE = 2;

  var caches = typeof WeakMap === 'function' ? new WeakMap() : null;
  function now() {
    return (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
  }

  function lowerBound(arr, x, lo, hi) {   // first index in [lo, hi) with arr[i] >= x
    while (lo < hi) { var m = (lo + hi) >>> 1; if (arr[m] < x) lo = m + 1; else hi = m; }
    return lo;
  }
  function upperBound(arr, x, lo, hi) {   // first index in [lo, hi) with arr[i] > x
    while (lo < hi) { var m = (lo + hi) >>> 1; if (arr[m] <= x) lo = m + 1; else hi = m; }
    return lo;
  }
  function polKey(p) {
    if (p === 1 || p === -1) return p;
    if (p === '+' || p === 'positive') return 1;
    if (p === '-' || p === 'negative') return -1;
    if (typeof p === 'number' && p !== 0 && isFinite(p)) return p > 0 ? 1 : -1;
    return 0;
  }
  function cacheOf(store) {
    if (!caches) return store.__heatmapCache || (store.__heatmapCache = {});
    var c = caches.get(store);
    if (!c) { c = {}; caches.set(store, c); }
    return c;
  }
  function median(arr, n) {
    if (!n) return 0;
    var a = Float64Array.prototype.slice.call(arr, 0, n).sort();
    return n % 2 ? a[(n - 1) >> 1] : 0.5 * (a[n / 2 - 1] + a[n / 2]);
  }

  // "profile" or "centroid": the store's own word, else a guess (many closely spaced points per scan).
  function kindOf(store) {
    if (store.kind === 'profile' || store.kind === 'centroid') return store.kind;
    var c = cacheOf(store);
    if (c.kind) return c.kind;
    var n = store.rt.length, gaps = new Float64Array(4000), ng = 0, pts = new Float64Array(64), np = 0;
    for (var q = 0; q < 64 && n; q++) {
      var s = Math.floor((q + 0.5) * n / 64);
      var a = store.off[s], b = store.off[s + 1];
      pts[np++] = b - a;
      for (var j = a + 1; j < b && ng < gaps.length; j += Math.max(1, ((b - a) / 60) | 0)) {
        var m = store.mz[j];
        if (m > 0) gaps[ng++] = (m - store.mz[j - 1]) / m;
      }
    }
    var g = median(gaps, ng), p = median(pts, np);
    c.kind = (p >= 500 && g > 0 && g < 4e-5) ? 'profile' : 'centroid';
    return c.kind;
  }

  // Scans of a polarity: index, time and the time each stands for [a, b).
  function scanTable(store, polarity) {
    var key = polKey(polarity);
    var c = cacheOf(store);
    var tk = 'scans' + key;
    if (c[tk]) return c[tk];
    var n = store.rt.length, pol = store.pol, cnt = 0, i;
    for (i = 0; i < n; i++) if (!key || !pol || pol[i] === key) cnt++;
    var idx = new Int32Array(cnt), t = new Float64Array(cnt), a = new Float64Array(cnt), b = new Float64Array(cnt);
    var k = 0, mzMin = Infinity, mzMax = -Infinity, off = store.off, mz = store.mz;
    for (i = 0; i < n; i++) {
      if (key && pol && pol[i] !== key) continue;
      idx[k] = i; t[k] = store.rt[i]; k++;
      var p0 = off[i], p1 = off[i + 1];
      if (p1 > p0) { if (mz[p0] < mzMin) mzMin = mz[p0]; if (mz[p1 - 1] > mzMax) mzMax = mz[p1 - 1]; }
    }
    var d = new Float64Array(Math.max(0, cnt - 1)), nd = 0;
    for (i = 1; i < cnt; i++) if (t[i] > t[i - 1]) d[nd++] = t[i] - t[i - 1];
    var spacing = nd ? median(d, nd) : 0;
    for (i = 0; i < cnt; i++) {
      if (cnt === 1 || !(spacing > 0)) { a[i] = -Infinity; b[i] = Infinity; continue; }
      var left = i > 0 ? (t[i] - t[i - 1]) / 2 : spacing / 2;
      var right = i + 1 < cnt ? (t[i + 1] - t[i]) / 2 : spacing / 2;
      a[i] = t[i] - Math.min(left, spacing);
      b[i] = t[i] + Math.min(right, spacing);
    }
    c[tk] = { idx: idx, t: t, a: a, b: b, n: cnt, spacing: spacing, mzMin: mzMin, mzMax: mzMax, polarity: key };
    return c[tk];
  }

  // Excluded m/z windows, sorted and merged: {lo: Float64Array, hi: Float64Array} or null.
  function windowsOf(list) {
    if (!list || !list.length) return null;
    var w = [];
    for (var i = 0; i < list.length; i++) {
      var x = list[i];
      if (!x) continue;
      var lo = +(x.lo != null ? x.lo : x[0]), hi = +(x.hi != null ? x.hi : x[1]);
      if (!(isFinite(lo) && isFinite(hi))) continue;
      if (hi < lo) { var s = lo; lo = hi; hi = s; }
      w.push([lo, hi]);
    }
    if (!w.length) return null;
    w.sort(function (p, q) { return p[0] - q[0]; });
    var m = [w[0]];
    for (i = 1; i < w.length; i++) {
      var last = m[m.length - 1];
      if (w[i][0] <= last[1]) last[1] = Math.max(last[1], w[i][1]); else m.push(w[i]);
    }
    return { lo: Float64Array.from(m.map(function (p) { return p[0]; })), hi: Float64Array.from(m.map(function (p) { return p[1]; })), n: m.length };
  }

  // Adds the points of scan s with m/z in [P.mzLo, P.mzHi) to row[0..n) at the position
  // f = (Y(m/z - P.shift) - P.Y0) * P.inv (Y = ln on a log axis). Returns the number of cells
  // touched (listed in touched[], flagged in mark[]).
  function binScan(S, s, P, row, mark, touched, nt) {
    var mz = S.mz, it = S.inten;
    var a = S.off[s], b = S.off[s + 1];
    if (b <= a) return nt;
    var j0 = lowerBound(mz, P.mzLo, a, b), j1 = lowerBound(mz, P.mzHi, j0, b);
    var profile = P.profile, log = P.log, shift = P.shift, Y0 = P.Y0, inv = P.inv, n = P.n, maxAgg = P.max;
    if (profile) { if (j0 > a) j0--; if (j1 < b) j1++; }
    if (j1 <= j0) return nt;
    var exLo = P.ex ? P.ex.lo : null, exHi = P.ex ? P.ex.hi : null, nw = P.ex ? P.ex.n : 0, w = 0;
    if (nw) w = lowerBound(exHi, mz[j0], 0, nw);
    var capRel = log ? PROFILE_HALF_REL * inv : PROFILE_HALF_REL * inv;   // log: ln(1+x) ~ x
    var fPrev = NaN, fCur, fNext, m, v, k;
    if (profile) {
      fPrev = j0 > a ? (log ? Math.log(mz[j0 - 1] - shift) : mz[j0 - 1] - shift) : NaN;
      fPrev = (fPrev - Y0) * inv;
    }
    m = mz[j0];
    fCur = ((log ? Math.log(m - shift) : m - shift) - Y0) * inv;
    for (var j = j0; j < j1; j++) {
      m = mz[j];
      if (j + 1 < b) { var mn = mz[j + 1]; fNext = ((log ? Math.log(mn - shift) : mn - shift) - Y0) * inv; } else fNext = NaN;
      v = it[j];
      var skip = !(v > 0);
      if (!skip && nw) {
        while (w < nw && exHi[w] < m) w++;
        if (w < nw && exLo[w] <= m) skip = true;
      }
      if (!skip) {
        if (!profile) {
          k = Math.floor(fCur);
          if (k >= 0 && k < n) {
            if (!mark[k]) { mark[k] = 1; touched[nt++] = k; }
            if (maxAgg) { if (v > row[k]) row[k] = v; } else row[k] += v;
          }
        } else {
          var cap = log ? capRel : capRel * m;
          var left = fCur - fPrev, right = fNext - fCur;
          if (!(left > 0)) left = right > 0 ? right : 0;
          if (!(right > 0)) right = left;
          left = left * 0.5; right = right * 0.5;
          if (left > cap) left = cap;
          if (right > cap) right = cap;
          if (left + right <= 1) {
            k = Math.floor(fCur);
            if (k >= 0 && k < n) {
              if (!mark[k]) { mark[k] = 1; touched[nt++] = k; }
              if (maxAgg) { if (v > row[k]) row[k] = v; } else row[k] += v;
            }
          } else {
            var lo = fCur - left, hi = fCur + right;
            var k0 = Math.floor(lo), k1 = Math.floor(hi), kc = Math.floor(fCur);
            if (k0 < 0) k0 = 0;
            if (k1 > n - 1) k1 = n - 1;
            for (k = k0; k <= k1; k++) {
              var ov = (hi < k + 1 ? hi : k + 1) - (lo > k ? lo : k);
              if (!(ov > 0)) continue;
              if (!mark[k]) { mark[k] = 1; touched[nt++] = k; }
              if (maxAgg) { if ((ov >= 0.5 || k === kc) && v > row[k]) row[k] = v; } else row[k] += v * ov;
            }
          }
        }
      }
      fPrev = fCur; fCur = fNext;
    }
    return nt;
  }

  function finite(x, d) { x = +x; return isFinite(x) ? x : d; }
  function clampInt(x, lo, hi, d) { x = Math.round(+x); if (!isFinite(x)) x = d; return Math.max(lo, Math.min(hi, x)); }

  function baseReq(store, req, kind) {
    req = req || {};
    var pol = polKey(req.polarity);
    var tab = scanTable(store, pol);
    var r = {
      kind: kind, polarity: pol || null, nx: clampInt(req.nx, 1, 4096, 800), ny: clampInt(req.ny, 1, 4096, 500),
      yscale: req.yscale === 'log' ? 'log' : 'linear', agg: req.agg === 'max' ? 'max' : 'sum',
      tab: tab, ex: windowsOf(req.exclude), id: req.id
    };
    while (r.nx * r.ny > MAX_CELLS) { r.nx = Math.ceil(r.nx / 2); r.ny = Math.ceil(r.ny / 2); }
    var tLo = tab.n ? tab.t[0] : 0, tHi = tab.n ? tab.t[tab.n - 1] : 1;
    r.t0 = finite(req.t0, tLo);
    r.t1 = finite(req.t1, tHi);
    if (r.t1 < r.t0) { var s = r.t0; r.t0 = r.t1; r.t1 = s; }
    if (!(r.t1 > r.t0)) { var pad = tab.spacing > 0 ? tab.spacing : 0.01; r.t0 -= pad; r.t1 += pad; }
    return r;
  }
  function yRange(r, req, lo, hi) {
    r.y0 = finite(req.y0, lo);
    r.y1 = finite(req.y1, hi);
    if (r.y1 < r.y0) { var s = r.y0; r.y0 = r.y1; r.y1 = s; }
    if (r.yscale === 'log') {
      if (!(r.y0 > 0)) r.y0 = r.y1 > 0 ? r.y1 / 1000 : 1;
      if (!(r.y1 > r.y0)) r.y1 = r.y0 * 1.01;
    } else if (!(r.y1 > r.y0)) { r.y1 = r.y0 + 1; }
  }

  function emptyMap(r, extra) {
    var m = {
      kind: r.kind, polarity: r.polarity, grid: new Float32Array(r.nx * r.ny), nx: r.nx, ny: r.ny,
      t0: r.t0, t1: r.t1, y0: r.y0, y1: r.y1, yscale: r.yscale, agg: r.agg,
      max: 0, min: 0, nonzero: 0, p50: 0, p75: 0, p90: 0, p99: 0, p995: 0, scans_used: 0, ms: 0, coarsened: false,
      excluded_windows: r.ex ? r.ex.n : 0
    };
    if (r.id != null) m.id = r.id;
    for (var k in extra) m[k] = extra[k];
    return m;
  }

  // column-major accumulation (c * ny + row) -> row-major grid (row * nx + c) and its statistics
  function finish(r, col, map, t0ms) {
    var nx = r.nx, ny = r.ny, grid = map.grid;
    var mx = 0, mn = Infinity, nz = 0;
    for (var c = 0; c < nx; c++) {
      var base = c * ny;
      for (var y = 0; y < ny; y++) {
        var v = col[base + y];
        if (v > 0) {
          grid[y * nx + c] = v;
          nz++;
          if (v > mx) mx = v;
          if (v < mn) mn = v;
        }
      }
    }
    map.max = mx;
    map.min = nz ? mn : 0;
    map.nonzero = nz;
    var p = percentiles(grid, [50, 75, 90, 99, 99.5]);
    map.p50 = p[0]; map.p75 = p[1]; map.p90 = p[2]; map.p99 = p[3]; map.p995 = p[4];
    map.ms = Math.round((now() - t0ms) * 10) / 10;
    return map;
  }

  // scans whose time overlaps [t0, t1]: [q0, q1) in the table
  function overlapping(tab, t0, t1) {
    var q0 = lowerBound(tab.b, t0, 0, tab.n);      // b is ascending
    while (q0 < tab.n && !(tab.b[q0] > t0)) q0++;
    var q1 = lowerBound(tab.a, t1, q0, tab.n);     // first with a >= t1
    return [q0, q1];
  }

  // ------------------------------------------------------------------ m/z x time
  function binMz(store, req) {
    var T = now();
    var r = baseReq(store, req, 'mz');
    var tab = r.tab;
    yRange(r, req || {}, tab.n && isFinite(tab.mzMin) ? tab.mzMin : 100, tab.n && isFinite(tab.mzMax) ? tab.mzMax : 2000);
    var map = emptyMap(r, {});
    if (!tab.n) { map.ms = Math.round((now() - T) * 10) / 10; return map; }
    var nx = r.nx, ny = r.ny, t0 = r.t0, t1 = r.t1, dt = (t1 - t0) / nx;
    var log = r.yscale === 'log';
    var Y0 = log ? Math.log(r.y0) : r.y0, Y1 = log ? Math.log(r.y1) : r.y1;
    var P = {
      mzLo: r.y0, mzHi: r.y1, profile: kindOf(store) === 'profile', log: log, shift: 0, Y0: Y0,
      inv: ny / (Y1 - Y0), n: ny, max: r.agg === 'max', ex: r.ex
    };
    var col = new Float32Array(nx * ny);
    var row = new Float64Array(ny), mark = new Uint8Array(ny), touched = new Int32Array(ny);
    var qr = overlapping(tab, t0, t1), used = 0;
    for (var q = qr[0]; q < qr[1]; q++) {
      var aq = tab.a[q], bq = tab.b[q];
      var lo = aq > t0 ? aq : t0, hi = bq < t1 ? bq : t1;
      if (!(hi > lo)) continue;
      var nt = binScan(store, tab.idx[q], P, row, mark, touched, 0);
      used++;
      if (nt) {
        var c0 = Math.floor((lo - t0) / dt), c1 = Math.floor((hi - t0) / dt);
        if (c0 < 0) c0 = 0;
        if (c1 > nx - 1) c1 = nx - 1;
        var i, base, kk;
        if (!P.max) {
          var norm = Math.min(bq - aq, dt);
          for (var c = c0; c <= c1; c++) {
            var cs = t0 + c * dt, ce = cs + dt;
            var ov = (hi < ce ? hi : ce) - (lo > cs ? lo : cs);
            if (!(ov > 0)) continue;
            var wgt = ov / norm;
            base = c * ny;
            for (i = 0; i < nt; i++) { kk = touched[i]; col[base + kk] += row[kk] * wgt; }
          }
        } else {
          // max: the scan's own column, and every column whose centre lies in the scan's time
          var tq = tab.t[q], own = tq >= t0 && tq <= t1 ? Math.min(nx - 1, Math.floor((tq - t0) / dt)) : -1;
          for (var c2 = c0; c2 <= c1; c2++) {
            var mid = t0 + (c2 + 0.5) * dt;
            if (c2 !== own && !(mid >= aq && mid < bq)) continue;
            base = c2 * ny;
            for (i = 0; i < nt; i++) { kk = touched[i]; if (row[kk] > col[base + kk]) col[base + kk] = row[kk]; }
          }
        }
        for (i = 0; i < nt; i++) { kk = touched[i]; row[kk] = 0; mark[kk] = 0; }
      }
    }
    map.scans_used = used;
    return finish(r, col, map, T);
  }

  // ------------------------------------------------------------------ neutral mass x time
  // robust noise level of a spectrum (as lcmsdeconv.chem.instrument.estimate_noise_sigma), read on
  // a sample of its non-zero bins
  var noiseWork = { s: new Float64Array(1536), d: new Float64Array(1536) };
  function noiseSigma(spec, touched, nt) {
    if (nt < 8) return 1;
    var S = noiseWork.s, D = noiseWork.d;
    var stride = Math.max(1, Math.ceil(nt / S.length)), ns = 0, i;
    for (i = 0; i < nt && ns < S.length; i += stride) S[ns++] = spec[touched[i]];
    var sorted = Float64Array.prototype.slice.call(S, 0, ns).sort();
    var thr = sorted[Math.min(ns - 1, Math.floor(0.6 * (ns - 1) + 0.5))];
    // first differences of the low values in their m/z order (touched[] is in order of filling,
    // so walk the bins in order)
    var nd = 0, prev = NaN, cntLow = 0;
    var dstride = Math.max(1, Math.ceil(nt * 0.6 / D.length));
    var lo = touched[0], hi = touched[0];
    for (i = 1; i < nt; i++) { if (touched[i] < lo) lo = touched[i]; if (touched[i] > hi) hi = touched[i]; }
    for (var b = lo; b <= hi; b++) {
      var y = spec[b];
      if (!(y > 0) || y > thr) continue;
      if (prev === prev) {
        if (cntLow % dstride === 0 && nd < D.length) D[nd++] = y - prev;
        cntLow++;
      }
      prev = y;
    }
    if (nd < 8) return Math.max(thr, 1e-3);
    var dd = Float64Array.prototype.slice.call(D, 0, nd).sort();
    var md = dd[nd >> 1];
    for (i = 0; i < nd; i++) dd[i] = Math.abs(dd[i] - md);
    dd.sort();
    var sigma = 1.4826 * dd[nd >> 1] / Math.SQRT2;
    if (!(sigma > 0) || !isFinite(sigma)) {
      var mean = 0, n2 = 0;
      for (i = 0; i < ns; i++) if (sorted[i] <= thr) { mean += sorted[i]; n2++; }
      mean /= Math.max(1, n2);
      var v = 0;
      for (i = 0; i < ns; i++) if (sorted[i] <= thr) v += (sorted[i] - mean) * (sorted[i] - mean);
      sigma = Math.max(Math.sqrt(v / Math.max(1, n2)), 1e-3);
    }
    return sigma;
  }

  // shifts of comb_shifts(step, zmax, (1, 2, 3)) for z in [max(2, zmin), zmax], zero shifts left out
  function combShifts(step, zlo, zhi) {
    var list = [], start = new Int32Array(zhi + 2), count = new Int32Array(zhi + 2), reach = 0;
    for (var z = zlo; z <= zhi; z++) {
      start[z] = list.length;
      for (var k = 1; k <= 3; k++) {
        var up = Math.round(Math.log(z / (z + k)) / step);
        if (up !== 0) list.push(up);
        if (z - k >= 1) {
          var dn = Math.round(Math.log(z / (z - k)) / step);
          if (dn !== 0) list.push(dn);
        }
      }
      count[z] = list.length - start[z];
    }
    for (var i = 0; i < list.length; i++) reach = Math.max(reach, Math.abs(list[i]));
    return { sh: Int32Array.from(list), start: start, count: count, reach: reach };
  }

  // Columns -> time groups: the scans whose time falls in a column (a column without one takes the
  // scan whose time covers its centre); neighbouring columns with the same scans form one group.
  function timeGroups(tab, t0, t1, nx, maxGroups) {
    var dt = (t1 - t0) / nx;
    var first = new Int32Array(nx).fill(-1), count = new Int32Array(nx);
    var q0 = lowerBound(tab.t, t0, 0, tab.n), q1 = upperBound(tab.t, t1, q0, tab.n), q, c;
    for (q = q0; q < q1; q++) {
      c = Math.min(nx - 1, Math.floor((tab.t[q] - t0) / dt));
      if (first[c] < 0) first[c] = q;
      count[c]++;
    }
    var inRange = q1 - q0;
    for (c = 0; c < nx; c++) {
      if (count[c]) continue;
      var tc = t0 + (c + 0.5) * dt;
      var j = lowerBound(tab.t, tc, 0, tab.n), best = -1;
      for (var cand = j - 1; cand <= j; cand++) {
        if (cand >= 0 && cand < tab.n && tc >= tab.a[cand] && tc < tab.b[cand]) best = cand;
      }
      if (best >= 0) { first[c] = best; count[c] = 1; }
    }
    var groups = [];
    for (c = 0; c < nx; c++) {
      if (first[c] < 0) continue;
      var g = groups.length ? groups[groups.length - 1] : null;
      if (g && g.c1 === c - 1 && g.first === first[c] && g.count === count[c]) { g.c1 = c; continue; }
      groups.push({ first: first[c], count: count[c], c0: c, c1: c });
    }
    var merged = false;
    if (groups.length > maxGroups) {
      // blocks of neighbouring columns, each summing the scans of its columns
      var per = Math.ceil(nx / maxGroups), out = [];
      for (var c0 = 0; c0 < nx; c0 += per) {
        var c1 = Math.min(nx - 1, c0 + per - 1), lo = Infinity, hi = -Infinity;
        for (c = c0; c <= c1; c++) if (first[c] >= 0) { lo = Math.min(lo, first[c]); hi = Math.max(hi, first[c] + count[c] - 1); }
        if (lo <= hi) out.push({ first: lo, count: hi - lo + 1, c0: c0, c1: c1 });
      }
      groups = out;
      merged = true;
    }
    return { groups: groups, inRange: inRange, perCol: Math.max(1, inRange / nx), merged: merged };
  }

  var neutralWork = null;
  function neutralBuffers(L, pad, ny) {
    var w = neutralWork;
    if (!w || w.L < L || w.pad < pad || w.ny < ny) {
      w = neutralWork = {
        L: L, pad: pad, ny: ny, spec: new Float64Array(L), mark: new Uint8Array(L), touched: new Int32Array(L),
        ch0: new Float32Array(L + 2 * pad), chn: new Float32Array(L + 2 * pad), zOf: new Int16Array(L), best: new Float32Array(L),
        cand: new Int32Array(L), cv: new Float32Array(L),
        gv: new Float64Array(ny), gmark: new Uint8Array(ny), gtouched: new Int32Array(ny),
        lvl: new Float64Array(Math.ceil(L / BASE_BLOCK) + 2), blk: new Float64Array(BASE_BLOCK)
      };
    }
    return w;
  }

  // Takes a raised background out of a profile spectrum on the u grid (bins touched[0..nt) of spec):
  // per block of BASE_BLOCK bins whose bins mostly hold signal, the level min(p50, p25 + 0.674 sigma)
  // (read on every 4th value), linear between block centres; bins not BASE_GATE x sigma above it
  // become 0, the others keep their height above it. Returns true when a background was found.
  function takeOutBaseline(spec, touched, nt, sigma, W) {
    if (nt < 16 || !(sigma > 0)) return false;
    var lo = touched[0], hi = touched[0], i, b;
    for (i = 1; i < nt; i++) { b = touched[i]; if (b < lo) lo = b; if (b > hi) hi = b; }
    var span = hi - lo + 1;
    if (nt < 0.5 * BASE_DENSE * span) return false;   // sparse (thresholded profile): no background
    var nb = Math.ceil(span / BASE_BLOCK), lvl = W.lvl, buf = W.blk, any = false;
    for (var k = 0; k < nb; k++) {
      var b0 = lo + k * BASE_BLOCK, b1 = Math.min(hi + 1, b0 + BASE_BLOCK), n = 0, cnt = 0;
      for (b = b0; b < b1; b++) {
        var v = spec[b];
        if (v > 0) { if ((cnt & 3) === 0) buf[n++] = v; cnt++; }
      }
      lvl[k] = 0;
      if (cnt < BASE_DENSE * (b1 - b0) || n < 8) continue;
      var s = buf.subarray(0, n).sort();
      var level = Math.min(s[n >> 1], s[(n - 1) >> 2] + 0.674 * sigma);
      if (level > sigma) { lvl[k] = level; any = true; }
    }
    if (!any) return false;
    var gate = BASE_GATE * sigma, last = nb - 1;
    for (i = 0; i < nt; i++) {
      b = touched[i];
      var f = (b - lo) / BASE_BLOCK - 0.5, k0 = Math.floor(f), w = f - k0;
      var ka = k0 < 0 ? 0 : k0 > last ? last : k0, kb = k0 + 1 > last ? last : k0 + 1 < 0 ? 0 : k0 + 1;
      var base = lvl[ka] + (lvl[kb] - lvl[ka]) * w;
      if (!(base > 0)) continue;
      var d = spec[b] - base;
      spec[b] = d > gate ? d : 0;
    }
    return true;
  }

  // Charge evidence of the bins cand[0..nc) for every z (charge loop outside, so that the shifts
  // stay in registers): keeps each bin's best evidence and its z; returns the best overall.
  function combPass(cand, nc, ch0, chn, pad, zlo, zmax, comb, invCnt, bestEv, zOf, colBest) {
    if (!nc) return colBest;
    var sh = comb.sh, i, b, p, ev, acc;
    for (var z = zlo; z <= zmax; z++) {
      var s0 = comb.start[z], cn = comb.count[z], ic = invCnt[z];
      if (!cn) continue;
      if (cn === 6) {
        var a1 = sh[s0], a2 = sh[s0 + 1], a3 = sh[s0 + 2], a4 = sh[s0 + 3], a5 = sh[s0 + 4], a6 = sh[s0 + 5];
        for (i = 0; i < nc; i++) {
          b = cand[i]; p = pad + b;
          acc = chn[p + a1] + chn[p + a2] + chn[p + a3] + chn[p + a4] + chn[p + a5] + chn[p + a6];
          ev = ch0[p] * acc * ic;
          if (ev > bestEv[b]) { bestEv[b] = ev; zOf[b] = z; }
        }
      } else {
        for (i = 0; i < nc; i++) {
          b = cand[i]; p = pad + b; acc = 0;
          for (var k = 0; k < cn; k++) acc += chn[p + sh[s0 + k]];
          ev = ch0[p] * acc * ic;
          if (ev > bestEv[b]) { bestEv[b] = ev; zOf[b] = z; }
        }
      }
    }
    for (i = 0; i < nc; i++) if (bestEv[cand[i]] > colBest) colBest = bestEv[cand[i]];
    return colBest;
  }

  function binNeutral(store, req) {
    var T = now();
    req = req || {};
    var r = baseReq(store, req, 'neutral');
    var tab = r.tab;
    var sign = r.polarity === -1 ? -1 : 1;
    var carrier = req.carrier != null && isFinite(+req.carrier) ? +req.carrier : PROTON * sign;
    var zmin = clampInt(req.zmin, 1, 400, 1), zmax = clampInt(req.zmax, 1, 400, 60);
    if (zmax < zmin) { var zs = zmin; zmin = zmax; zmax = zs; }
    var floorFrac = req.evidenceFloor != null && isFinite(+req.evidenceFloor) ? Math.max(0, +req.evidenceFloor) : 0.05;
    var single = !!req.singleCharge;
    var dataLo = tab.n && isFinite(tab.mzMin) ? tab.mzMin : 100, dataHi = tab.n && isFinite(tab.mzMax) ? tab.mzMax : 2000;
    yRange(r, req, Math.max(1, (dataLo - carrier) * zmin), Math.max(2, (dataHi - carrier) * zmax));
    var extra = { zmin: zmin, zmax: zmax, carrier: carrier, evidence_floor: floorFrac, single_charge: single, step: null, groups: 0 };
    var map = emptyMap(r, extra);
    if (!tab.n) { map.ms = Math.round((now() - T) * 10) / 10; return map; }

    // u range to read: the data's, where some charge of the range lands in [y0, y1], and the comb's reach
    var zlo = Math.max(2, zmin);
    var reachU = zmax >= 2 ? Math.log((zlo + 3) / zlo) : 0;
    var uData0 = Math.log(Math.max(dataLo - carrier, 1e-6)), uData1 = Math.log(Math.max(dataHi - carrier, 2e-6));
    var uNeed0 = Math.log(r.y0) - Math.log(zmax) - reachU, uNeed1 = Math.log(r.y1) - Math.log(zmin) + reachU;
    var uLo = Math.max(uData0, uNeed0), uHi = Math.min(uData1, uNeed1);
    if (!(uHi > uLo)) { map.ms = Math.round((now() - T) * 10) / 10; return map; }
    var step = req.step != null && +req.step > 0 ? +req.step : Math.max(MIN_STEP, (uHi - uLo) / MAX_U_BINS);
    step = Math.max(step, (uHi - uLo) / (MAX_U_BINS - 1));
    var nzEff = zmax >= 2 ? (zmax - zlo + 1) : 0;
    var tg = timeGroups(tab, r.t0, r.t1, r.nx, r.nx);
    var nGroups = tg.groups.length;
    var coarsened = false;
    var cost = function (st) { return nGroups * ((uHi - uLo) / st + 1) * Math.max(1, nzEff); };
    if (req.step == null && cost(step) > NEUTRAL_BUDGET) {
      var want = step * cost(step) / NEUTRAL_BUDGET;
      var st2 = Math.min(Math.max(step, MAX_COARSE_STEP), want);
      if (st2 > step) { step = st2; coarsened = true; }
      if (cost(step) > NEUTRAL_BUDGET * 1.1) {
        var maxG = Math.max(40, Math.floor(NEUTRAL_BUDGET / (((uHi - uLo) / step + 1) * Math.max(1, nzEff))));
        if (maxG < nGroups) { tg = timeGroups(tab, r.t0, r.t1, r.nx, maxG); nGroups = tg.groups.length; coarsened = true; }
      }
    }
    var L = Math.floor((uHi - uLo) / step) + 1;
    var comb = zmax >= 2 ? combShifts(step, zlo, zmax) : { sh: new Int32Array(0), start: new Int32Array(1), count: new Int32Array(1), reach: 0 };
    var pad = comb.reach + 1;
    var W = neutralBuffers(L, pad, r.ny);
    var spec = W.spec, mark = W.mark, touched = W.touched, ch0 = W.ch0, zOf = W.zOf, ch0Best = W.best, cand = W.cand;
    // centroids are one bin wide: the comb reads their neighbours through a +/-1 bin maximum, so
    // that rounding a shift to whole bins does not miss them (profile peaks span several bins)
    var centroid = kindOf(store) !== 'profile';
    var chn = centroid ? W.chn : W.ch0;
    var gv = W.gv, gmark = W.gmark, gtouched = W.gtouched;
    var invCnt = new Float64Array(zmax + 2);
    for (var z = zlo; z <= zmax; z++) invCnt[z] = comb.count[z] ? 1 / comb.count[z] : 0;
    var lnz = new Float64Array(zmax + 2);
    for (z = 1; z <= zmax; z++) lnz[z] = Math.log(z);

    var P = {
      mzLo: Math.exp(uLo - step / 2) + carrier, mzHi: Math.exp(uHi + step / 2) + carrier,
      profile: kindOf(store) === 'profile', log: true, shift: carrier, Y0: uLo - step / 2, inv: 1 / step, n: L,
      max: false, ex: r.ex
    };
    var nx = r.nx, ny = r.ny, log = r.yscale === 'log';
    var Y0 = log ? Math.log(r.y0) : r.y0, Y1 = log ? Math.log(r.y1) : r.y1, invY = ny / (Y1 - Y0);
    var col = new Float32Array(nx * ny);
    var maxAgg = r.agg === 'max';
    var profile = P.profile;
    var used = 0, assigned = 0, baseGroups = 0;

    for (var gi = 0; gi < tg.groups.length; gi++) {
      var g = tg.groups[gi];
      var nt = 0, q;
      for (q = g.first; q < g.first + g.count; q++) nt = binScan(store, tab.idx[q], P, spec, mark, touched, nt);
      used += g.count;
      if (!nt) continue;
      var scale = maxAgg ? 1 : tg.perCol / g.count;
      var i, b, v;
      // which charge each bin is read at (0: none)
      if (zmax === 1) {
        for (i = 0; i < nt; i++) zOf[touched[i]] = 1;
      } else {
        var noise = noiseSigma(spec, touched, nt);
        if (profile && takeOutBaseline(spec, touched, nt, noise, W)) baseGroups++;
        var inoise = 1 / Math.max(noise, 1e-12), cmax = 0;
        for (i = 0; i < nt; i++) {
          b = touched[i];
          v = spec[b] > 0 ? Math.log(1 + spec[b] * inoise) * Math.LOG10E : 0;
          if (v > 5) v = 5;
          ch0[pad + b] = v;
          if (v > cmax) cmax = v;
        }
        if (centroid) {
          for (i = 0; i < nt; i++) {
            b = touched[i];
            v = ch0[pad + b];
            for (var dn = -1; dn <= 1; dn++) if (v > chn[pad + b + dn]) chn[pad + b + dn] = v;
          }
        }
        // two passes: the strong bins first, then the others whose bound ch0 x cmax can still reach
        // the floor of the best evidence found so far (the floor only rises, so none is lost)
        var colBest = 0, cut = 0.6 * cmax, nc = 0;
        for (i = 0; i < nt; i++) {
          b = touched[i];
          zOf[b] = 0; ch0Best[b] = 0;
          if (ch0[pad + b] >= cut && ch0[pad + b] > 0) cand[nc++] = b;
        }
        colBest = combPass(cand, nc, ch0, chn, pad, zlo, zmax, comb, invCnt, ch0Best, zOf, colBest);
        nc = 0;
        var bound = floorFrac * colBest / Math.max(cmax, 1e-12);
        for (i = 0; i < nt; i++) {
          b = touched[i];
          var c0v = ch0[pad + b];
          if (c0v < cut && c0v > 0 && c0v >= bound) cand[nc++] = b;
        }
        colBest = combPass(cand, nc, ch0, chn, pad, zlo, zmax, comb, invCnt, ch0Best, zOf, colBest);
        var need = floorFrac * colBest;
        for (i = 0; i < nt; i++) {
          b = touched[i];
          var e = ch0Best[b];
          if (!(zOf[b] > 0 && e > 0 && e >= need)) zOf[b] = (zmin === 1 && single) ? 1 : 0;
        }
      }
      // put each bin's intensity at its neutral mass
      var gn = 0;
      for (i = 0; i < nt; i++) {
        b = touched[i];
        z = zOf[b];
        v = spec[b];
        if (z > 0 && v > 0) {
          assigned++;
          var u = uLo + b * step, F, wdt;
          if (log) { F = (u + lnz[z] - Y0) * invY; wdt = step * invY; }
          else { var M = Math.exp(u) * z; F = (M - Y0) * invY; wdt = M * step * invY; }
          var val = v * scale;
          if (wdt <= 1) {
            var kk = Math.floor(F);
            if (kk >= 0 && kk < ny) {
              if (!gmark[kk]) { gmark[kk] = 1; gtouched[gn++] = kk; }
              if (maxAgg) { if (val > gv[kk]) gv[kk] = val; } else gv[kk] += val;
            }
          } else {
            var lo = F - wdt / 2, hi = F + wdt / 2, k0 = Math.floor(lo), k1 = Math.floor(hi);
            if (k0 < 0) k0 = 0;
            if (k1 > ny - 1) k1 = ny - 1;
            for (var kq = k0; kq <= k1; kq++) {
              var ov = (hi < kq + 1 ? hi : kq + 1) - (lo > kq ? lo : kq);
              if (!(ov > 0)) continue;
              if (!gmark[kq]) { gmark[kq] = 1; gtouched[gn++] = kq; }
              if (maxAgg) { if (val > gv[kq]) gv[kq] = val; } else gv[kq] += val * ov;
            }
          }
        }
        spec[b] = 0; mark[b] = 0; ch0[pad + b] = 0; zOf[b] = 0;
        if (centroid) { chn[pad + b - 1] = 0; chn[pad + b] = 0; chn[pad + b + 1] = 0; }
      }
      for (var c = g.c0; c <= g.c1; c++) {
        var base = c * ny;
        for (i = 0; i < gn; i++) { var y = gtouched[i]; if (maxAgg) { if (gv[y] > col[base + y]) col[base + y] = gv[y]; } else col[base + y] += gv[y]; }
      }
      for (i = 0; i < gn; i++) { gv[gtouched[i]] = 0; gmark[gtouched[i]] = 0; }
    }
    map.scans_used = used;
    map.step = step;
    map.groups = tg.groups.length;
    map.coarsened = coarsened;
    map.assigned_bins = assigned;
    map.baseline_groups = baseGroups;
    return finish(r, col, map, T);
  }
  function handle(store, req) {
    if (!store || !store.rt || !store.off || !store.mz || !store.inten) throw new Error('no run data');
    var kind = req && req.kind === 'neutral' ? 'neutral' : 'mz';
    return kind === 'neutral' ? binNeutral(store, req) : binMz(store, req);
  }

  // ------------------------------------------------------------------ statistics and colours
  function percentiles(grid, ps) {
    var n = grid.length, nz = 0, i;
    for (i = 0; i < n; i++) if (grid[i] > 0) nz++;
    if (!nz) return ps.map(function () { return 0; });
    var stride = Math.max(1, Math.ceil(nz / 200000));
    var buf = new Float32Array(Math.ceil(nz / stride)), k = 0, seen = 0;
    for (i = 0; i < n; i++) {
      var v = grid[i];
      if (v > 0) { if (seen % stride === 0 && k < buf.length) buf[k++] = v; seen++; }
    }
    buf = buf.subarray(0, k).sort();
    return ps.map(function (p) {
      var f = Math.max(0, Math.min(100, +p)) / 100 * (k - 1);
      var lo = Math.floor(f), hi = Math.min(k - 1, lo + 1);
      return buf[lo] + (buf[hi] - buf[lo]) * (f - lo);
    });
  }

  // Single-hue ramps (from the surface's side to the far end), per theme.
  var RAMPS = {
    light: { gray: ['#e3e3e3', '#8c8c8c', '#191919'], blue: ['#dcebfa', '#3f86d8', '#0b2f5e'] },
    dark: { gray: ['#30343a', '#8d949c', '#f0f2f4'], blue: ['#1b3350', '#3f8be6', '#d3e6ff'] }
  };
  function hexRgb(h) {
    var m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(String(h || '').trim());
    return m ? [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)] : [0, 0, 0];
  }
  function rampStops(opts) {
    opts = opts || {};
    if (opts.stops && opts.stops.length >= 2) return opts.stops.slice();
    var th = RAMPS[opts.theme === 'dark' ? 'dark' : 'light'];
    return (th[opts.ramp === 'blue' ? 'blue' : 'gray']).slice();
  }
  // 256 RGB entries along the ramp
  function lut(opts) {
    var stops = rampStops(opts).map(hexRgb), out = new Uint8Array(256 * 3), segs = stops.length - 1;
    for (var i = 0; i < 256; i++) {
      var t = i / 255 * segs, s = Math.min(segs - 1, Math.floor(t)), f = t - s;
      for (var c = 0; c < 3; c++) out[i * 3 + c] = Math.round(stops[s][c] + (stops[s + 1][c] - stops[s][c]) * f);
    }
    return out;
  }
  // 0..1 position of v between floor and ceiling on the intensity scale (may fall outside)
  function scalePos(v, floor, ceiling, scale) {
    if (scale === 'log') {
      var f = floor > 0 ? floor : (ceiling > 0 ? ceiling * 1e-6 : 1e-12);
      var c = ceiling > f ? ceiling : f * 1.0001;
      return v > 0 ? (Math.log(v) - Math.log(f)) / (Math.log(c) - Math.log(f)) : -Infinity;
    }
    var fl = floor, ce = ceiling > fl ? ceiling : fl + Math.abs(fl || 1) * 1e-4;
    if (scale === 'sqrt') {
      var sf = Math.sqrt(Math.max(0, fl)), sc = Math.sqrt(Math.max(0, ce));
      if (!(sc > sf)) sc = sf + 1e-12;
      return (Math.sqrt(Math.max(0, v)) - sf) / (sc - sf);
    }
    return (v - fl) / (ce - fl);
  }
  // RGBA image of the grid; row 0 = top = highest y. Cells <= floor (and empty cells) are transparent,
  // cells >= ceiling take the ramp's far end.
  function colorize(grid, nx, ny, opts) {
    opts = opts || {};
    var floor = +opts.floor, ceiling = +opts.ceiling, scale = opts.scale === 'log' || opts.scale === 'sqrt' ? opts.scale : 'linear';
    if (!isFinite(floor)) floor = 0;
    if (!isFinite(ceiling) || !(ceiling > floor)) ceiling = floor > 0 ? floor * 1.0001 : (floor + 1e-12);
    var L = lut(opts), out = new Uint8ClampedArray(nx * ny * 4);
    var lf = 0, ilr = 1, sf = 0, isr = 1, ilin = 1 / (ceiling - floor);
    if (scale === 'log') {
      var f0 = floor > 0 ? floor : ceiling * 1e-6;
      lf = Math.log(f0); ilr = 1 / Math.max(1e-12, Math.log(ceiling) - lf);
    } else if (scale === 'sqrt') {
      sf = Math.sqrt(Math.max(0, floor)); isr = 1 / Math.max(1e-12, Math.sqrt(ceiling) - sf);
    }
    for (var y = 0; y < ny; y++) {
      var src = y * nx, dst = (ny - 1 - y) * nx * 4;
      for (var x = 0; x < nx; x++) {
        var v = grid[src + x];
        if (!(v > floor) || !(v > 0)) continue;
        var t;
        if (v >= ceiling) t = 1;
        else if (scale === 'log') t = (Math.log(v) - lf) * ilr;
        else if (scale === 'sqrt') t = (Math.sqrt(v) - sf) * isr;
        else t = (v - floor) * ilin;
        var li = t <= 0 ? 0 : t >= 1 ? 255 : Math.round(t * 255);
        var o = dst + x * 4, l3 = li * 3;
        out[o] = L[l3]; out[o + 1] = L[l3 + 1]; out[o + 2] = L[l3 + 2]; out[o + 3] = 255;
      }
    }
    return out;
  }

  return {
    PROTON: PROTON,
    binMz: binMz,
    binNeutral: binNeutral,
    handle: handle,
    percentiles: percentiles,
    colorize: colorize,
    rampStops: rampStops,
    scalePos: scalePos,
    kindOf: kindOf,
    scanTable: scanTable,
    windowsOf: windowsOf,
    combShifts: combShifts,
    noiseSigma: noiseSigma
  };
}));
