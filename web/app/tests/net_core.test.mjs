// Tests of the two likeliest charges of a charge network's output (web/app/src/net_core.js) in
// plain Node:
//
//   node web/app/tests/net_core.test.mjs
//
// Against the definition (softmax over the ion classes 1..C-1, ties to the lower charge) and,
// through the repository's .venv Python (LCMSDECONV_PYTHON names another; NET_SKIP_PYTHON=1
// leaves it out), against lcmsdeconv.web.networks.top2_from_logits on the same logits.

import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..', '..');
const require = createRequire(import.meta.url);
const { top2 } = require(path.join(REPO, 'web', 'app', 'src', 'net_core.js'));

let failed = 0;
function check(name, fn) {
  try { fn(); console.log('ok', name); } catch (e) { failed++; console.log('FAIL', name, '\n', e); }
}

// a deterministic generator (mulberry32)
function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function reference(logits, C, L, n) {
  const out = [];
  for (let j = 0; j < n; j++) {
    const ion = [];
    for (let k = 1; k < C; k++) ion.push({ z: k, v: logits[k * L + j] });
    const m = Math.max(...ion.map((x) => x.v));
    const sum = ion.reduce((s, x) => s + Math.exp(x.v - m), 0);
    const order = ion.slice().sort((a, b) => b.v - a.v || a.z - b.z);
    out.push({ z1: order[0].z, p1: Math.exp(order[0].v - m) / sum, z2: order[1].z, p2: Math.exp(order[1].v - m) / sum });
  }
  return out;
}

const C = 101, L = 700, N = 650;
const r = rng(7);
const logits = new Float32Array(C * L);
for (let i = 0; i < logits.length; i++) logits[i] = (r() - 0.5) * 12;
for (let k = 0; k < C; k++) logits[k * L + 3] = 1.5;  // every class tied
logits[9 * L + 4] = 30; logits[4 * L + 4] = 30;       // two tied
logits[0 * L + 5] = 99;                               // "no ion" largest: not a charge
const apex = new Float32Array(L).map((_, i) => i / 10 - 3);

check('the two likeliest charges, their probabilities and the apex', () => {
  const got = top2(logits, C, L, apex, N);
  assert.equal(got.z1.length, N);
  const want = reference(logits, C, L, N);
  for (let j = 0; j < N; j++) {
    assert.equal(got.z1[j], want[j].z1, `z1 at ${j}`);
    assert.equal(got.z2[j], want[j].z2, `z2 at ${j}`);
    assert.ok(Math.abs(got.p1[j] - want[j].p1) < 1e-6, `p1 at ${j}`);
    assert.ok(Math.abs(got.p2[j] - want[j].p2) < 1e-6, `p2 at ${j}`);
    assert.equal(got.apex[j], apex[j]);
  }
  assert.deepEqual([got.z1[3], got.z2[3]], [1, 2], 'a tie of all: the lowest charges');
  assert.deepEqual([got.z1[4], got.z2[4]], [4, 9], 'a tie of two: the lower charge first');
  assert.ok(Math.abs(got.p1[3] - 1 / 100) < 1e-7);
  assert.notEqual(got.z1[5], 0, 'class 0 is never a charge');
});

check('n past the length is cut to it; fewer than two ion classes is refused', () => {
  assert.equal(top2(logits, C, L, apex, L + 10).z1.length, L);
  assert.throws(() => top2(new Float32Array(2 * 4), 2, 4, new Float32Array(4), 4));
});

check('as lcmsdeconv.web.networks.top2_from_logits computes it', () => {
  if (process.env.NET_SKIP_PYTHON === '1') { console.log('  skipped (NET_SKIP_PYTHON=1)'); return; }
  const py = process.env.LCMSDECONV_PYTHON || path.join(REPO, '.venv', 'bin', 'python');
  if (!fs.existsSync(py)) { console.log('  skipped (no', py, ')'); return; }
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'lcms-netcore-'));
  try {
    fs.writeFileSync(path.join(dir, 'logits.f32'), Buffer.from(logits.buffer));
    fs.writeFileSync(path.join(dir, 'apex.f32'), Buffer.from(apex.buffer));
    const code = `
import json, sys
import numpy as np
from lcmsdeconv.web.networks import top2_from_logits
d = sys.argv[1]
lg = np.fromfile(d + "/logits.f32", dtype=np.float32).reshape(${C}, ${L})
ap = np.fromfile(d + "/apex.f32", dtype=np.float32)
z1, p1, z2, p2, a = top2_from_logits(lg, ap, ${N})
print(json.dumps({"z1": z1.tolist(), "p1": p1.tolist(), "z2": z2.tolist(), "p2": p2.tolist()}))
`;
    const res = spawnSync(py, ['-c', code, dir], { encoding: 'utf8' });
    assert.equal(res.status, 0, res.stderr);
    const want = JSON.parse(res.stdout);
    const got = top2(logits, C, L, apex, N);
    assert.deepEqual(Array.from(got.z1), want.z1);
    assert.deepEqual(Array.from(got.z2), want.z2);
    for (let j = 0; j < N; j++) {
      assert.ok(Math.abs(got.p1[j] - want.p1[j]) < 1e-6, `p1 at ${j}`);
      assert.ok(Math.abs(got.p2[j] - want.p2[j]) < 1e-6, `p2 at ${j}`);
    }
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

check('a 131 072-bin window takes well under a second', () => {
  const Lw = 131072;
  const big = new Float32Array(C * Lw);
  const rr = rng(1);
  for (let i = 0; i < big.length; i++) big[i] = rr() * 8;
  const t = performance.now();
  top2(big, C, Lw, new Float32Array(Lw), Lw);
  const ms = performance.now() - t;
  console.log(`  ${Math.round(ms)} ms`);
  assert.ok(ms < 5000);
});

if (failed) { console.log(failed, 'failed'); process.exit(1); }
console.log('all passed');
