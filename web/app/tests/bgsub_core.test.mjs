// Tests of the background subtraction (web/app/src/bgsub_core.js) in plain Node:
//
//   node web/app/tests/bgsub_core.test.mjs

import assert from 'node:assert/strict';
import path from 'node:path';
import test from 'node:test';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const B = require(path.join(HERE, '..', 'src', 'bgsub_core.js'));
const near = (a, b, e = 1e-9) => Math.abs(a - b) <= e;

test('profile: the background read on the straight line between its points, nothing below zero', () => {
  const bgMz = [100, 100.1, 100.2, 100.3], bgY = [10, 20, 30, 40];
  const r = B.subtract([100.05, 100.1, 100.25, 100.3], [50, 15, 100, 40], bgMz, bgY);
  assert.ok(near(r.y[0], 50 - 15), `100.05: 15 taken (${r.y[0]})`);
  assert.equal(r.y[1], 0, '100.1: 20 taken from 15 leaves 0');
  assert.ok(near(r.y[2], 100 - 35));
  assert.equal(r.y[3], 0);
  assert.ok(near(r.removed, 15 + 15 + 35 + 40));
  assert.equal(r.changed, 4);
});

test('profile: nothing taken outside the background or across its gaps; null stays null', () => {
  const bgMz = [200, 200.01, 200.02, 201, 201.01, 201.02], bgY = [5, 5, 5, 5, 5, 5];
  const r = B.subtract([199.9, 200.015, 200.5, 201.015, 201.5, 200.005], [9, 9, 9, 9, 9, null], bgMz, bgY);
  assert.equal(r.y[0], 9, 'below the background');
  assert.ok(near(r.y[1], 4), 'inside');
  assert.equal(r.y[2], 9, 'in the gap 200.02-201 (a step of 0.98 against 0.01 beside it)');
  assert.ok(near(r.y[3], 4));
  assert.equal(r.y[4], 9, 'above the background');
  assert.equal(r.y[5], null);
});

test('profile: a background of two points is one line; an empty background takes nothing', () => {
  const r = B.subtract([1, 1.5, 2], [10, 10, 10], [1, 2], [2, 4]);
  assert.deepEqual(r.y.map((v) => +v.toFixed(9)), [8, 7, 6]);
  const e = B.subtract([1, 2], [3, 4], [], []);
  assert.deepEqual(e.y, [3, 4]);
  assert.equal(e.removed, 0);
});

test('centroid: the tallest background stick within the tolerance (ppm or Da)', () => {
  const bgMz = [500.0, 500.004, 600.0], bgY = [30, 50, 80];
  // 10 ppm of 500 = 0.005: both 500.0 and 500.004 are within it of 500.002
  let r = B.subtract([500.002, 550, 600.007], [100, 100, 100], bgMz, bgY, { kind: 'centroid', tol: 10, unit: 'ppm' });
  assert.equal(r.y[0], 50, 'the taller of the two');
  assert.equal(r.y[1], 100, 'no background stick near 550');
  assert.equal(r.y[2], 100, '600.007 is 11.7 ppm from 600');
  r = B.subtract([500.002, 600.007], [40, 100], bgMz, bgY, { kind: 'centroid', tol: 0.01, unit: 'Da' });
  assert.equal(r.y[0], 0, '40 - 50 is cut to 0');
  assert.equal(r.y[1], 20, 'within 0.01 Da');
  assert.equal(r.changed, 2);
  assert.ok(near(r.removed, 40 + 80));
});
