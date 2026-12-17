// Tests of the manual calculations on a spectrum (web/app/src/manual_core.js) in plain Node:
//
//   node web/app/tests/manual_core.test.mjs
//
// Made-up spectra only; the page's use of it is tested in ui.spec.mjs.

import assert from 'node:assert/strict';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const M = require(path.join(HERE, '..', 'src', 'manual_core.js'));

let failed = 0, passed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log('ok   ' + name); }
  catch (e) { failed++; console.log('FAIL ' + name + '\n     ' + (e && e.stack || e).toString().split('\n').slice(0, 8).join('\n     ')); }
}
const close = (a, b, tol, what) => assert.ok(Math.abs(a - b) <= tol, `${what || ''} ${a} vs ${b} (±${tol})`);

// a profile spectrum: gaussian peaks [{mz, h, fwhm}] on a grid
function profile(peaks, lo, hi, step) {
  const xs = [], ys = [];
  for (let x = lo; x <= hi; x += step) {
    xs.push(x);
    let y = 0;
    for (const p of peaks) {
      const s = p.fwhm / 2.3548;
      y += p.h * Math.exp(-0.5 * ((x - p.mz) / s) ** 2);
    }
    ys.push(y);
  }
  return { xs, ys };
}
const H = M.PROTON;

test('carrier shifts follow the polarity', () => {
  close(M.carrierShift('H', 1), H, 1e-9);
  close(M.carrierShift('H', -1), -H, 1e-9);
  close(M.carrierShift('NH4', 1), 18.03382555, 1e-9);
  // a carrier of the other polarity falls back to the proton
  close(M.carrierShift('NH4', -1), -H, 1e-9);
  close(M.carrierShift('Cl', -1), 34.96940126, 1e-9);
  close(M.carrierShift('nonsense', 1), H, 1e-9);
  assert.deepEqual(M.carriersFor(-1).map((c) => c.id), ['H', 'Cl', 'formate', 'acetate']);
  close(M.mzFor(1000, 2, H), 500 + H, 1e-9);
});

test('peakAt finds the apex near a click and refines its m/z', () => {
  const { xs, ys } = profile([{ mz: 500.2513, h: 100, fwhm: 0.02 }, { mz: 501.0, h: 40, fwhm: 0.02 }], 499, 502, 0.002);
  const p = M.peakAt(xs, ys, 500.26, 0.03);
  close(p.mz, 500.2513, 0.0005, 'apex');
  close(p.y, 100, 1, 'height');
  // a click on the flank, the window touching only its slope: climbs to the apex
  const q = M.peakAt(xs, ys, 500.28, 0.015);
  close(q.mz, 500.2513, 0.0005);
  assert.equal(M.peakAt(xs, ys, 499.5, 0.01), null);
});

test('peaksIn takes the maxima inside the box only', () => {
  const { xs, ys } = profile([{ mz: 600, h: 100, fwhm: 0.03 }, { mz: 600.5, h: 50, fwhm: 0.03 },
    { mz: 601, h: 5, fwhm: 0.03 }, { mz: 602, h: 80, fwhm: 0.03 }], 599, 603, 0.002);
  let ps = M.peaksIn(xs, ys, 599.5, 601.5, 0, Infinity);
  assert.deepEqual(ps.map((p) => Math.round(p.mz * 10) / 10), [600, 600.5, 601]);
  // the box's lower edge leaves the small peak out, its upper edge the tall one
  ps = M.peaksIn(xs, ys, 599.5, 601.5, 10, 70);
  assert.deepEqual(ps.map((p) => Math.round(p.mz * 10) / 10), [600.5]);
});

test('isotopeCharge reads the charge and the monoisotopic mass of an envelope', () => {
  const mass = 2845.3721, z = 3;
  const peaks = [0, 1, 2, 3].map((k) => ({ mz: (mass + k * 1.00235) / z + H, y: [60, 100, 70, 30][k] }));
  const r = M.isotopeCharge(peaks, { shift: H });
  assert.equal(r.z, 3);
  assert.deepEqual(r.n, [0, 1, 2, 3]);
  close(r.mass_mono, mass, 1e-6, 'mono');
  close(r.mass_top, mass + 1.00235, 1e-6, 'top');
  const mean = (60 * 0 + 100 * 1 + 70 * 2 + 30 * 3) / 260 * 1.00235 + mass;
  close(r.mass_mean, mean, 1e-6, 'mean');
  // the monoisotopic peak named by the analyst (the first picked was a contaminant's)
  const r2 = M.isotopeCharge(peaks, { shift: H, monoIndex: 1 });
  close(r2.mass_mono, mass + 1.00235, 1e-6);
  // a skipped isotope still fits; the double charge is an alternative, never the answer
  const gap = M.isotopeCharge([peaks[0], peaks[2], peaks[3]], { shift: H });
  assert.equal(gap.z, 3);
  assert.deepEqual(gap.n, [0, 2, 3]);
  assert.ok(gap.alternatives.some((a) => a.z === 6));
  // negative mode
  const neg = [0, 1, 2].map((k) => ({ mz: (mass + k * 1.00235) / 2 - H, y: 1 }));
  close(M.isotopeCharge(neg, { shift: -H }).mass_mono, mass, 1e-6);
  // peaks not on an isotope ladder
  assert.equal(M.isotopeCharge([{ mz: 500, y: 1 }, { mz: 500.37, y: 1 }], { shift: H, zMax: 2 }), null);
  assert.equal(M.isotopeCharge([{ mz: 500, y: 1 }]), null);
});

test('chargeSeries reads the neutral mass of a charge-state series', () => {
  const mass = 14305.14, zs = [9, 10, 11, 12, 13];
  // given in an arbitrary order, measured within a few ppm
  const peaks = [12, 9, 13, 10, 11].map((z, k) => ({ mz: (mass / z + H) * (1 + [3, -2, 4, 0, -3][k] * 1e-6), y: 1 }));
  const r = M.chargeSeries(peaks, { shift: H });
  assert.deepEqual(r.charges, [12, 9, 13, 10, 11]);
  close(r.mass, mass, 0.1, 'mass');
  assert.ok(r.ppm < 10, 'spread ' + r.ppm);
  assert.equal(r.gaps, 0);
  // the doubled charges fit as well, with gaps: never chosen
  assert.ok(r.alternatives.every((a) => a.gaps > 0 || a.ppm > r.ppm));
  // a missing charge state in the middle
  const g = M.chargeSeries(zs.filter((z) => z !== 11).map((z) => ({ mz: mass / z + H, y: 1 })), { shift: H });
  assert.deepEqual(g.charges, [9, 10, 12, 13]);
  assert.equal(g.gaps, 1);
  close(g.mass, mass, 0.01);
  // ammonium-carried polymer ions
  const nh4 = 18.03382555;
  const p = M.chargeSeries([2, 3].map((z) => ({ mz: 3000 / z + nh4, y: 1 })), { shift: nh4 });
  assert.deepEqual(p.charges, [2, 3]);
  close(p.mass, 3000, 1e-6);
  // negative ions of an oligonucleotide
  const o = M.chargeSeries([4, 5, 6, 7].map((z) => ({ mz: 6200.9 / z - H, y: 1 })), { shift: -H });
  assert.deepEqual(o.charges, [4, 5, 6, 7]);
  close(o.mass, 6200.9, 1e-6);
  assert.equal(M.chargeSeries([{ mz: 500, y: 1 }]), null);
});

test('parseCharges reads single charges, ranges and lists', () => {
  assert.deepEqual(M.parseCharges('5'), [5]);
  assert.deepEqual(M.parseCharges('3-6'), [3, 4, 5, 6]);
  assert.deepEqual(M.parseCharges('7, 3，5'), [3, 5, 7]);
  assert.deepEqual(M.parseCharges('3-5 9'), [3, 4, 5, 9]);
  assert.deepEqual(M.parseCharges('6~4'), [4, 5, 6]);
  assert.equal(M.parseCharges(''), null);
  assert.equal(M.parseCharges('0'), null);
  assert.equal(M.parseCharges('a'), null);
  assert.equal(M.parseCharges('1-500'), null);
});

test('nearestPeak gives the peak next to a computed m/z with its error', () => {
  const { xs, ys } = profile([{ mz: 715.3402, h: 100, fwhm: 0.02 }, { mz: 715.8, h: 20, fwhm: 0.02 }], 714, 717, 0.002);
  const n = M.nearestPeak(xs, ys, 715.3395, 0.05);
  close(n.mz, 715.3402, 0.0005);
  close(n.ppm, (n.mz - 715.3395) / 715.3395 * 1e6, 1e-9);
  close(n.rel, 1, 0.01);
  assert.equal(M.nearestPeak(xs, ys, 716.5, 0.05), null);
});

console.log(`\n${passed} passed, ${failed} failed`);
if (failed) process.exit(1);
