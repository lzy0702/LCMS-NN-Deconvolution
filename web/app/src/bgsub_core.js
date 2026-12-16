/*
 * lcmsdeconv web: background subtraction of a spectrum (pure computation, no DOM).
 *
 * Classic script for a page (defines self.LCMSBgSub) and a CommonJS module for Node
 * (module.exports); web/app/tests/bgsub_core.test.mjs tests it in plain Node. The viewer's
 * 扣背景 takes the averaged spectrum of a background time range from a spectrum, as MassLynx's
 * Subtract does:
 *
 *   LCMSBgSub.subtract(mz, y, bgMz, bgY, opts) -> {y: [...], removed, changed}
 *     mz, y: the spectrum; bgMz, bgY: the background (both sorted by m/z). y holds what is left
 *     (a value below zero after the subtraction is 0; null stays null), removed the sum of what
 *     was taken, changed the number of points taken from.
 *     opts.kind "profile" (default): the background is read at each m/z on the straight line
 *       between its two points around it; nothing is taken outside its m/z range, nor across a gap
 *       of the background (a step more than opts.gapFactor (3) times the smaller of the steps
 *       beside it: no scan of the background measured there).
 *     opts.kind "centroid": each stick loses the tallest background stick within opts.tol
 *       (default 10) opts.unit ("ppm" (default) or "Da") of its m/z.
 */
(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module && module.exports) module.exports = api;
  if (root) root.LCMSBgSub = api;
}(typeof self !== 'undefined' ? self : (typeof globalThis !== 'undefined' ? globalThis : null), function () {
  'use strict';

  function num(v) { return typeof v === 'number' && isFinite(v) ? v : null; }

  // the background at x on a profile (0 outside it or across a gap)
  function profileAt(bx, by, j, x, gapFactor) {
    var nb = bx.length;
    if (x === bx[j]) return num(by[j]) || 0;
    if (j + 1 >= nb) return 0;
    var step = bx[j + 1] - bx[j];
    if (!(step > 0)) return num(by[j]) || 0;
    var left = j > 0 ? bx[j] - bx[j - 1] : Infinity, right = j + 2 < nb ? bx[j + 2] - bx[j + 1] : Infinity;
    var ref = Math.min(left, right);
    if (isFinite(ref) && step > gapFactor * ref) return 0;
    var a = num(by[j]) || 0, b = num(by[j + 1]) || 0;
    return a + (b - a) * (x - bx[j]) / step;
  }

  function subtract(mz, y, bgMz, bgY, opts) {
    opts = opts || {};
    var n = Math.min(mz ? mz.length : 0, y ? y.length : 0);
    var nb = Math.min(bgMz ? bgMz.length : 0, bgY ? bgY.length : 0);
    var out = new Array(n), removed = 0, changed = 0, i, v, b;
    var centroid = opts.kind === 'centroid';
    var gapFactor = num(opts.gapFactor) || 3;
    var tol = num(opts.tol) != null && opts.tol >= 0 ? opts.tol : 10, da = opts.unit === 'Da';
    var j = 0;
    for (i = 0; i < n; i++) {
      v = num(y[i]);
      var x = mz[i];
      if (v === null || !nb) { out[i] = v === null ? null : v; continue; }
      if (centroid) {
        var w = da ? tol : Math.abs(x) * tol * 1e-6;
        while (j < nb && bgMz[j] < x - w) j++;
        b = 0;
        for (var k = j; k < nb && bgMz[k] <= x + w; k++) if (num(bgY[k]) !== null && bgY[k] > b) b = bgY[k];
      } else {
        if (x < bgMz[0] || x > bgMz[nb - 1]) { out[i] = v; continue; }
        while (j + 1 < nb && bgMz[j + 1] <= x) j++;
        b = profileAt(bgMz, bgY, j, x, gapFactor);
      }
      var left = b > 0 ? Math.max(0, v - b) : v;
      if (left !== v) { removed += v - left; changed++; }
      out[i] = left;
    }
    return { y: out, removed: removed, changed: changed };
  }

  return { subtract: subtract };
}));
