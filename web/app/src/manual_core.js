/*
 * lcmsdeconv web: manual calculations on a spectrum (pure computation, no DOM).
 *
 * Classic script for a page (defines self.LCMSManual) and a CommonJS module for Node
 * (module.exports); web/app/tests/manual_core.test.mjs tests it in plain Node. The page's
 * 「手工计算」 (LCMS.ui.manual) picks peaks on a spectrum and works out their charge and neutral
 * mass, and works out the m/z of a neutral mass at given charges:
 *
 *   LCMSManual.carrierShift(carrier, polarity) -> number
 *     What one charge adds to m/z: m/z = M / z + shift. H: +1.00728 (positive) or -1.00728
 *     (negative); NH4, Na, K, Li (positive) and Cl, formate, acetate (negative): the ion's mass.
 *     A carrier of the other polarity, or one not known, gives the proton's.
 *
 *   LCMSManual.peakAt(xs, ys, x, halfWidth) -> {mz, y, i} | null
 *     The peak nearest x: the highest point within x ± halfWidth, its m/z refined over the points
 *     above half its height on either side (intensity-weighted; a centroid list keeps its m/z).
 *
 *   LCMSManual.peaksIn(xs, ys, x0, x1, yLo, yHi, opts) -> [{mz, y, i}]
 *     The peaks whose apex lies in the box: local maxima inside x0..x1 with a height in yLo..yHi
 *     (opts.minSep: maxima closer than this many points to a higher one are left out, default 2).
 *
 *   LCMSManual.isotopeCharge(peaks, opts) -> result | null
 *     Peaks of one isotope envelope (two or more): the smallest charge z for which every peak lies
 *     a whole number of isotope steps (1.00235 / z) from the first within opts.tol (m/z units,
 *     default max(0.01, 20 ppm of the m/z)). result: {z, n: [steps per peak], rms, max_err,
 *     mono_index, mz_mono, mass_mono, mz_mean, mass_mean, mz_top, mass_top, alternatives:
 *     [{z, rms}]}: mass_mono is the neutral mass of the peak at opts.monoIndex (default 0, the
 *     lowest m/z), mass_mean that of the intensity-weighted mean m/z of the peaks (the average
 *     mass only when the whole envelope is picked), mass_top that of the highest peak.
 *
 *   LCMSManual.chargeSeries(peaks, opts) -> result | null
 *     Peaks of one species at different charges (two or more, isotopes not resolved): charges
 *     z_i that put every peak on one neutral mass, M_i = z_i (mz_i - shift). Every charge of the
 *     highest-m/z peak up to opts.zMax (default 100) is tried, the others taking the charge
 *     nearest M / (mz_i - shift); kept where the charges are distinct. Of those whose relative
 *     spread is within 1.5 times the best (or opts.ppm, default 100 ppm), the one with the fewest
 *     skipped charges is taken, then the lowest. result: {mass, sd, ppm, charges: [z per peak in
 *     the order given], masses, residual_ppm, gaps, alternatives: [{charges, mass, ppm, gaps}]}.
 *
 *   LCMSManual.mzFor(mass, z, shift) -> number   m/z = M / z + shift
 *   LCMSManual.parseCharges(text, zMax) -> [z] | null
 *     "5", "3-8", "3,5,7" or "3-5, 9" (whole numbers 1..zMax, default 200; at most 200 charges).
 *
 *   LCMSManual.nearestPeak(xs, ys, mz, tol) -> {mz, y, ppm, rel} | null
 *     The highest peak within mz ± tol (rel: its height over the highest point of the spectrum).
 */
(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module && module.exports) module.exports = api;
  if (root) root.LCMSManual = api;
}(typeof self !== 'undefined' ? self : (typeof globalThis !== 'undefined' ? globalThis : null), function () {
  'use strict';

  var PROTON = 1.00727646688;
  // the average spacing of isotope peaks of organic molecules (averagine; 13C alone: 1.00336)
  var ISOTOPE_STEP = 1.00235;
  // the carriers a method may name (deconvolution.charge_carrier): their ion masses and polarity
  var CARRIERS = {
    H: {mass: PROTON, polarity: 0, zh: 'H+ / H−（质子化或去质子）'},
    NH4: {mass: 18.03382555, polarity: 1, zh: 'NH4+'},
    Na: {mass: 22.9892207, polarity: 1, zh: 'Na+'},
    K: {mass: 38.96315791, polarity: 1, zh: 'K+'},
    Li: {mass: 7.01545486, polarity: 1, zh: 'Li+'},
    Cl: {mass: 34.96940126, polarity: -1, zh: 'Cl−'},
    formate: {mass: 44.99820285, polarity: -1, zh: '甲酸根 HCOO−'},
    acetate: {mass: 59.01385292, polarity: -1, zh: '乙酸根 CH3COO−'}
  };

  function num(v) { return typeof v === 'number' && isFinite(v) ? v : null; }
  function sign(p) { return p < 0 ? -1 : 1; }

  function carrierShift(carrier, polarity) {
    var s = sign(polarity), c = CARRIERS[carrier];
    if (c && c.polarity === s) return c.mass;
    return s * PROTON;
  }
  /** The carriers of a polarity, H first: [{id, zh}]. */
  function carriersFor(polarity) {
    var s = sign(polarity);
    return Object.keys(CARRIERS).filter(function (k) { return CARRIERS[k].polarity === 0 || CARRIERS[k].polarity === s; })
      .map(function (k) { return {id: k, zh: k === 'H' ? (s < 0 ? '去质子（H−）' : '质子化（H+）') : CARRIERS[k].zh}; });
  }

  function mzFor(mass, z, shift) { return mass / z + shift; }

  // ------------------------------------------------------------------ peaks
  // the apex's m/z: weighted over the points above half its height on either side
  function refine(xs, ys, i) {
    var top = ys[i], half = top / 2, lo = i, hi = i;
    while (lo > 0 && ys[lo - 1] >= half && ys[lo - 1] <= ys[lo]) lo--;
    while (hi < xs.length - 1 && ys[hi + 1] >= half && ys[hi + 1] <= ys[hi]) hi++;
    if (lo === hi) return xs[i];
    var sw = 0, sx = 0;
    for (var k = lo; k <= hi; k++) { var w = ys[k] - half; if (w > 0) { sw += w; sx += w * xs[k]; } }
    return sw > 0 ? sx / sw : xs[i];
  }
  function lowerBound(xs, x) {
    var lo = 0, hi = xs.length;
    while (lo < hi) { var mid = (lo + hi) >> 1; if (xs[mid] < x) lo = mid + 1; else hi = mid; }
    return lo;
  }
  function peakAt(xs, ys, x, halfWidth) {
    if (!xs || !ys || !xs.length || num(x) === null) return null;
    var hw = num(halfWidth) !== null && halfWidth > 0 ? halfWidth : 0.05;
    var a = lowerBound(xs, x - hw), b = lowerBound(xs, x + hw + 1e-12);
    var best = -1;
    for (var k = a; k < b && k < xs.length; k++) {
      if (ys[k] == null || !isFinite(ys[k])) continue;
      if (best < 0 || ys[k] > ys[best]) best = k;
    }
    if (best < 0 || !(ys[best] > 0)) return null;
    // a slope of a higher peak outside the window: climb to its apex when it is close by
    var i = best;
    while (i > 0 && ys[i - 1] > ys[i] && xs[i - 1] >= x - 2 * hw) i--;
    while (i < xs.length - 1 && ys[i + 1] > ys[i] && xs[i + 1] <= x + 2 * hw) i++;
    return {mz: refine(xs, ys, i), y: ys[i], i: i};
  }
  function peaksIn(xs, ys, x0, x1, yLo, yHi, opts) {
    if (!xs || !ys || !xs.length) return [];
    var lo = Math.min(x0, x1), hi = Math.max(x0, x1);
    var yl = num(yLo) !== null ? Math.min(yLo, num(yHi) !== null ? yHi : Infinity) : -Infinity;
    var yh = num(yHi) !== null ? Math.max(yHi, num(yLo) !== null ? yLo : -Infinity) : Infinity;
    var minSep = opts && num(opts.minSep) !== null ? opts.minSep : 2;
    var a = lowerBound(xs, lo), b = lowerBound(xs, hi + 1e-12), out = [];
    for (var k = a; k < b && k < xs.length; k++) {
      var y = ys[k];
      if (!(y > 0) || y < yl || y > yh) continue;
      var left = k > 0 ? ys[k - 1] : -Infinity, right = k < xs.length - 1 ? ys[k + 1] : -Infinity;
      if (!(y >= left && y > right) && !(y > left && y >= right)) continue;
      out.push({mz: refine(xs, ys, k), y: y, i: k});
    }
    // maxima a point or two from a higher one: one peak's noisy top
    out.sort(function (p, q) { return q.y - p.y; });
    var kept = [];
    out.forEach(function (p) {
      if (!kept.some(function (q) { return Math.abs(q.i - p.i) <= minSep; })) kept.push(p);
    });
    return kept.sort(function (p, q) { return p.mz - q.mz; });
  }
  function nearestPeak(xs, ys, mz, tol) {
    if (!xs || !xs.length || num(mz) === null) return null;
    var t = num(tol) !== null && tol > 0 ? tol : 0.05;
    var a = lowerBound(xs, mz - t), b = lowerBound(xs, mz + t + 1e-12), best = -1, top = 0;
    for (var j = 0; j < ys.length; j++) if (ys[j] > top) top = ys[j];
    for (var k = a; k < b && k < xs.length; k++) {
      var left = k > 0 ? ys[k - 1] : -Infinity, right = k < xs.length - 1 ? ys[k + 1] : -Infinity;
      if (!(ys[k] > 0) || ys[k] < left || ys[k] < right) continue;
      if (best < 0 || ys[k] > ys[best]) best = k;
    }
    if (best < 0) return null;
    var at = refine(xs, ys, best);
    return {mz: at, y: ys[best], ppm: (at - mz) / mz * 1e6, rel: top > 0 ? ys[best] / top : null};
  }

  // ------------------------------------------------------------------ isotope-resolved
  function sorted(peaks) {
    return (peaks || []).filter(function (p) { return p && num(p.mz) !== null; })
      .map(function (p) { return {mz: p.mz, y: num(p.y) !== null ? p.y : 0}; })
      .sort(function (a, b) { return a.mz - b.mz; });
  }
  function isotopeCharge(peaks, opts) {
    var o = opts || {}, ps = sorted(peaks);
    if (ps.length < 2) return null;
    var shift = num(o.shift) !== null ? o.shift : PROTON;
    var zMax = num(o.zMax) !== null ? o.zMax : 100;
    var step = num(o.step) !== null ? o.step : ISOTOPE_STEP;
    var tolOf = function (mz) { return num(o.tol) !== null ? o.tol : Math.max(0.01, mz * 20e-6); };
    var fits = [];
    for (var z = 1; z <= zMax; z++) {
      var d = step / z, n = [0], errs = [0], ok = true;
      for (var k = 1; k < ps.length; k++) {
        var nk = Math.round((ps[k].mz - ps[0].mz) / d);
        if (nk <= n[k - 1]) { ok = false; break; }
        var e = ps[k].mz - (ps[0].mz + nk * d);
        if (Math.abs(e) > tolOf(ps[k].mz)) { ok = false; break; }
        n.push(nk);
        errs.push(e);
      }
      if (!ok) continue;
      // the positions fitted with the first peak free: the residuals of a line of slope d
      var mean = 0;
      errs.forEach(function (e) { mean += e; });
      mean /= errs.length;
      var ss = 0, mx = 0;
      errs.forEach(function (e) { ss += (e - mean) * (e - mean); mx = Math.max(mx, Math.abs(e - mean)); });
      fits.push({z: z, n: n, rms: Math.sqrt(ss / errs.length), max_err: mx});
    }
    if (!fits.length) return null;
    var best = fits[0];
    var mi = num(o.monoIndex) !== null && o.monoIndex >= 0 && o.monoIndex < ps.length ? Math.floor(o.monoIndex) : 0;
    var z0 = best.z, mass = function (mz) { return z0 * (mz - shift); };
    var sy = 0, sxy = 0, top = ps[0];
    ps.forEach(function (p) { sy += p.y; sxy += p.y * p.mz; if (p.y > top.y) top = p; });
    var mzMean = sy > 0 ? sxy / sy : null;
    return {
      z: z0, n: best.n, rms: best.rms, max_err: best.max_err, mono_index: mi,
      mz_mono: ps[mi].mz, mass_mono: mass(ps[mi].mz),
      mz_mean: mzMean, mass_mean: mzMean === null ? null : mass(mzMean),
      mz_top: top.mz, mass_top: mass(top.mz), peaks: ps,
      alternatives: fits.slice(1, 4).map(function (f) { return {z: f.z, rms: f.rms}; })
    };
  }

  // ------------------------------------------------------------------ charge series
  function chargeSeries(peaks, opts) {
    var o = opts || {};
    var given = (peaks || []).filter(function (p) { return p && num(p.mz) !== null; });
    if (given.length < 2) return null;
    var shift = num(o.shift) !== null ? o.shift : PROTON;
    var zMax = num(o.zMax) !== null ? o.zMax : 100;
    var ppmTol = num(o.ppm) !== null ? o.ppm : 100;
    // highest m/z first: the lowest charge
    var order = given.map(function (p, i) { return i; }).sort(function (a, b) { return given[b].mz - given[a].mz; });
    var mzs = order.map(function (i) { return given[i].mz - shift; });
    if (mzs.some(function (v) { return !(v > 0); })) return null;
    var cands = [];
    for (var z0 = 1; z0 <= zMax; z0++) {
      var m0 = z0 * mzs[0], zs = [z0], ok = true;
      for (var k = 1; k < mzs.length; k++) {
        var zk = Math.round(m0 / mzs[k]);
        if (zk <= zs[k - 1] || zk > zMax * 4) { ok = false; break; }
        zs.push(zk);
      }
      if (!ok) continue;
      var ms = zs.map(function (z, k) { return z * mzs[k]; });
      var mean = ms.reduce(function (a, b) { return a + b; }, 0) / ms.length;
      var ss = ms.reduce(function (a, m) { return a + (m - mean) * (m - mean); }, 0);
      var sd = ms.length > 1 ? Math.sqrt(ss / (ms.length - 1)) : 0;
      var gaps = 0;
      for (var g = 1; g < zs.length; g++) gaps += zs[g] - zs[g - 1] - 1;
      cands.push({z0: z0, zs: zs, ms: ms, mass: mean, sd: sd, ppm: sd / mean * 1e6, gaps: gaps});
    }
    if (!cands.length) return null;
    var bestPpm = Math.min.apply(null, cands.map(function (c) { return c.ppm; }));
    var lim = Math.max(1.5 * bestPpm, ppmTol);
    var good = cands.filter(function (c) { return c.ppm <= lim; });
    good.sort(function (a, b) { return a.gaps - b.gaps || a.z0 - b.z0; });
    var pick = good.length ? good[0] : cands.slice().sort(function (a, b) { return a.ppm - b.ppm; })[0];
    // back to the order the peaks were given in
    var charges = new Array(given.length), masses = new Array(given.length), resid = new Array(given.length);
    order.forEach(function (gi, k) {
      charges[gi] = pick.zs[k];
      masses[gi] = pick.ms[k];
      resid[gi] = (pick.ms[k] - pick.mass) / pick.mass * 1e6;
    });
    var others = (good.length ? good : cands).filter(function (c) { return c !== pick; })
      .sort(function (a, b) { return a.ppm - b.ppm; }).slice(0, 3).map(function (c) {
        var ch = new Array(given.length);
        order.forEach(function (gi, k) { ch[gi] = c.zs[k]; });
        return {charges: ch, mass: c.mass, ppm: c.ppm, gaps: c.gaps};
      });
    return {mass: pick.mass, sd: pick.sd, ppm: pick.ppm, charges: charges, masses: masses, residual_ppm: resid,
            gaps: pick.gaps, alternatives: others, within: pick.ppm <= ppmTol};
  }

  function parseCharges(text, zMax) {
    var lim = num(zMax) !== null ? zMax : 200, out = [], seen = {};
    var parts = String(text == null ? '' : text).split(/[,，;；\s]+/).filter(Boolean);
    if (!parts.length) return null;
    for (var k = 0; k < parts.length; k++) {
      var m = /^(\d+)\s*(?:[-–~～至到]\s*(\d+))?$/.exec(parts[k]);
      if (!m) return null;
      var a = Number(m[1]), b = m[2] ? Number(m[2]) : a;
      if (a < 1 || b < 1 || a > lim || b > lim) return null;
      if (b < a) { var t = a; a = b; b = t; }
      for (var z = a; z <= b; z++) {
        if (!seen[z]) { seen[z] = 1; out.push(z); }
        if (out.length > 200) return null;
      }
    }
    return out.sort(function (p, q) { return p - q; });
  }

  return {
    PROTON: PROTON, ISOTOPE_STEP: ISOTOPE_STEP, CARRIERS: CARRIERS,
    carrierShift: carrierShift, carriersFor: carriersFor, mzFor: mzFor,
    peakAt: peakAt, peaksIn: peaksIn, nearestPeak: nearestPeak,
    isotopeCharge: isotopeCharge, chargeSeries: chargeSeries, parseCharges: parseCharges
  };
}));
