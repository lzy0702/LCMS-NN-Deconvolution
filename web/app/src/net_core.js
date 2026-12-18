/*
 * The two likeliest charges of a charge network's output, per bin (the Python worker's
 * lcmsNet; lcmsdeconv.nn.infer.ChargePredictor._top2 natively).
 *
 * logits: Float32Array [C, L] (class-major, as onnxruntime returns [1, C, L]); class 0 is
 * "no ion", classes 1..C-1 are the charges 1..C-1. For each of the first n bins: the two
 * largest ion classes (ties go to the lower charge) and their probabilities under the softmax
 * over the ion classes alone, which equals the softmax over every class renormalised over the
 * ion classes; and the apex logit. Pure and allocation-light: the logits are read class by
 * class (contiguous), so the 13 M values of a 131 072-bin window take some 100 ms.
 *
 * Packed in front of pyworker.js (LCMS_NET on the worker's global); loaded by Node's tests.
 */
(function (root) {
  'use strict';

  function top2(logits, C, L, apexLogit, n) {
    n = Math.min(n, L);
    var z1 = new Int16Array(n), z2 = new Int16Array(n);
    var p1 = new Float32Array(n), p2 = new Float32Array(n);
    var m1 = new Float64Array(n), m2 = new Float64Array(n), sum = new Float64Array(n);
    var j, k, v, base;
    if (C < 3) throw new Error('a charge network needs at least two ion classes');
    // the two largest ion logits per bin; strict comparisons keep the lower class on a tie
    base = L;
    for (j = 0; j < n; j++) { m1[j] = logits[base + j]; z1[j] = 1; m2[j] = -Infinity; z2[j] = 2; }
    for (k = 2; k < C; k++) {
      base = k * L;
      for (j = 0; j < n; j++) {
        v = logits[base + j];
        if (v > m1[j]) { m2[j] = m1[j]; z2[j] = z1[j]; m1[j] = v; z1[j] = k; }
        else if (v > m2[j]) { m2[j] = v; z2[j] = k; }
      }
    }
    // the softmax over the ion classes, about the largest
    for (k = 1; k < C; k++) {
      base = k * L;
      for (j = 0; j < n; j++) sum[j] += Math.exp(logits[base + j] - m1[j]);
    }
    for (j = 0; j < n; j++) {
      p1[j] = 1 / sum[j];
      p2[j] = Math.exp(m2[j] - m1[j]) / sum[j];
    }
    var apex = new Float32Array(n);
    apex.set(apexLogit.subarray(0, n));
    return { z1: z1, p1: p1, z2: z2, p2: p2, apex: apex };
  }

  var api = { top2: top2 };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.LCMS_NET = api;
})(typeof self !== 'undefined' ? self : this);
