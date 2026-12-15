// Tests of the TIC exclusion computation (web/app/src/tic_core.js) in plain Node:
//
//   node web/app/tests/tic_core.test.mjs
//
// The windows, the checked entries, the faults and the traces are compared with the Python side
// (lcmsdeconv.chrom.tic) on the same entries and scans, through the repository's .venv Python
// (LCMSDECONV_PYTHON names another; TIC_SKIP_PYTHON=1 leaves those tests out). Synthetic stores only
// (made here or by the package's own synthetic generator). Prints the timings of a 10^7-point store;
// TIC_SKIP_TIMING=1 leaves them out.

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
const T = require(path.join(HERE, '..', 'src', 'tic_core.js'));
const PYTHON = process.env.LCMSDECONV_PYTHON || path.join(REPO, '.venv', 'bin', 'python');
const HAVE_PY = !process.env.TIC_SKIP_PYTHON && fs.existsSync(PYTHON);

let failed = 0, passed = 0, skipped = 0;
function test(name, fn) {
  try { fn(); passed++; console.log('ok   ' + name); }
  catch (e) { failed++; console.log('FAIL ' + name + '\n     ' + (e && e.stack || e).toString().split('\n').slice(0, 8).join('\n     ')); }
}
function pyTest(name, fn) {
  if (!HAVE_PY) { skipped++; console.log('skip ' + name + ' (no Python at ' + PYTHON + ')'); return; }
  test(name, fn);
}

// run Python (isolated mode) on a JSON input; returns its JSON output
function py(code, input) {
  const r = spawnSync(PYTHON, ['-I', '-c', code], {
    input: JSON.stringify(input), encoding: 'utf8', maxBuffer: 1 << 28,
    env: { ...process.env, OMP_NUM_THREADS: '2', PYTHONWARNINGS: 'ignore' }
  });
  if (r.status !== 0) throw new Error('python failed: ' + r.stderr);
  return JSON.parse(r.stdout);
}

// ------------------------------------------------------------------ synthetic stores
function rng(seed) {
  let s = seed >>> 0 || 1;
  return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; };
}
function gauss(r) { return Math.sqrt(-2 * Math.log(r() + 1e-12)) * Math.cos(2 * Math.PI * r()); }
// scans: [{rt, pol?, mz:[...], y:[...]}] -> store
function storeOf(scans) {
  const n = scans.length;
  const off = new Uint32Array(n + 1);
  for (let i = 0; i < n; i++) off[i + 1] = off[i] + scans[i].mz.length;
  const N = off[n];
  const mz = new Float64Array(N), inten = new Float32Array(N), rt = new Float64Array(n), pol = new Int8Array(n);
  for (let i = 0; i < n; i++) {
    rt[i] = scans[i].rt; pol[i] = scans[i].pol || 1;
    mz.set(scans[i].mz, off[i]); inten.set(scans[i].y, off[i]);
  }
  return { rt, pol, off, mz, inten };
}
// a profile peak (Gaussian, resolving power R, 5 points per FWHM) of `area` at m/z c
function peak(c, area, R, xs, ys) {
  const fwhm = c / R, sd = fwhm / 2.3548, st = fwhm / 5;
  const pts = [];
  for (let x = c - 4 * sd; x < c + 4 * sd; x += st) pts.push(x);
  const w = pts.map((x) => Math.exp(-0.5 * ((x - c) / sd) ** 2));
  const s = w.reduce((a, b) => a + b, 0);
  pts.forEach((x, k) => { xs.push(x); ys.push(area * w[k] / s); });
}
function sortScan(xs, ys) {
  const o = xs.map((_, k) => k).sort((a, b) => xs[a] - xs[b]);
  return { mz: o.map((k) => xs[k]), y: o.map((k) => ys[k]) };
}
// background channels (constant, a few % wobble), an eluting compound (charge states 5..9 of a
// 5 kDa species around 3 min) and sparse noise; both polarities alternate when `both`
const BG = [[102.12773, 0.3], [371.10123, 0.15], [445.12002, 0.2], [279.15909, 0.06], [391.28429, 0.1]];
const BG_NEG = [[166.99371, 0.5], [334.99469, 0.3]];
function sampleStore({ scans = 200, both = false, seed = 5, bgTotal = 2e6, compound = 4e7 } = {}) {
  const r = rng(seed), out = [];
  for (let i = 0; i < scans; i++) {
    const rt = 0.5 + i * (5 / scans);
    for (const pol of both ? [1, -1] : [1]) {
      const xs = [], ys = [];
      const common = 1 + 0.02 * gauss(r);
      for (const [c, sh] of (pol > 0 ? BG : BG_NEG)) peak(c, bgTotal * sh * common * (1 + 0.02 * gauss(r)), 20000, xs, ys);
      const e = compound * Math.exp(-0.5 * ((rt - 3) / 0.12) ** 2);
      if (e > 1) for (let z = 5; z <= 9; z++) peak((5000 + pol * z * 1.00727646688) / z, e / 5, 20000, xs, ys);
      for (let k = 0; k < 40; k++) { xs.push(150 + r() * 1800); ys.push(50 + 50 * r()); }
      const s = sortScan(xs, ys);
      out.push({ rt, pol, mz: s.mz, y: s.y });
    }
  }
  return storeOf(out);
}

// ------------------------------------------------------------------ the entries
const ENTRIES = [
  { mz: 166.99371, tol: 10, tol_unit: 'ppm', polarity: 'negative', charge: 1, isotopes: 1, label: 'HFIP' },
  { mz: 102.12773, tol: 0.05, tol_unit: 'Da', polarity: 'positive', isotopes: 1, label: 'TEA' },
  { mz: 371.10123, tol: 0.05, tol_unit: 'da', polarity: 'Positive', isotopes: 3, label: ' siloxane D5 ' },
  { mz: 500, tol: 7.5, charge: 3, isotopes: 3 },
  { mz: 500.2, tol: 999, charge: 2, isotopes: 2, polarity: 'both' },
  { mz_min: 100, mz_max: 101 },
  { mz_min: 101, mz_max: 101.5, polarity: 'negative', label: 'range' },
  { mz: 101.6, tol: 0.1, tol_unit: 'Da' },
  { mz: 1234.56789, tol: 1000, tol_unit: 'ppm', charge: 10, isotopes: 2 },
  { mz: 59.01385, tol: 5, tol_unit: 'Da', polarity: 'negative' },
  { mz: 0.5, tol: 0.001, tol_unit: 'Da' },
  { mz: 44.9982, label: '' }
];
const BAD = [
  '102.1', [102.1], [{ mz: -1 }], [{ mz: true }], [{ mz: '102' }], [{ mz: 100, tol: 0 }],
  [{ mz: 100, tol: 2000 }], [{ mz: 100, tol: 6, tol_unit: 'Da' }], [{ mz: 100, tol_unit: 'mDa' }],
  [{ mz: 100, isotopes: 4 }], [{ mz: 100, isotopes: 1.5 }], [{ mz: 100, charge: 0 }],
  [{ mz: 100, charge: 11 }], [{ mz: 100, polarity: 'neutral' }], [{ mz: 100, colour: 'red' }],
  [{ mz_min: 5, mz_max: 2 }], [{ mz_min: 5 }], [{ mz_min: 1, mz_max: 2, tol: 3 }],
  [{ mz: 100, label: 'x'.repeat(81) }], [{ mz: 100, tol: null }], [{ mz: null }],
  Array.from({ length: 201 }, () => ({ mz: 100 })), [{ mz: 100 }, 'x', { mz_min: 3, mz_max: 1 }],
  [{ mz: 100, tol: 1.5, tol_unit: 'Da', isotopes: 2.0, charge: 2.0 }]
];

const PY_ENTRIES = `
import json, sys
from lcmsdeconv.chrom import tic as T
d = json.load(sys.stdin)
out = {"windows": {str(p): T.windows_json(d["entries"], p) for p in (1, -1, None)},
       "normalized": T.tic_exclude_setting(d["entries"]),
       "errors": [[[i, en] for i, en, zh in T.entry_errors(v)] for v in d["bad"]],
       "presets": T.additive_ions()}
print(json.dumps(out))
`;

test('point and range windows by hand', () => {
  const w = T.windows([{ mz: 500, tol: 10 }]);
  assert.deepEqual(w, [{ lo: 500 - 500 * 10 * 1e-6, hi: 500 + 500 * 10 * 1e-6 }]);
  const iso = T.windows([{ mz: 500, tol: 10, charge: 2, isotopes: 2 }], 1);
  assert.equal(iso.length, 3);
  iso.forEach((x, k) => {
    const c = 500 + k * 1.0033548378 / 2;
    assert.ok(Math.abs(x.lo - (c - c * 1e-5)) < 1e-12 && Math.abs(x.hi - (c + c * 1e-5)) < 1e-12);
  });
  const ranges = [{ mz_min: 100, mz_max: 101 }, { mz_min: 100.5, mz_max: 102, polarity: 'positive' },
    { mz_min: 102, mz_max: 102.5, polarity: 'positive' }];
  assert.deepEqual(T.windows(ranges, 1), [{ lo: 100, hi: 102.5 }]);
  assert.deepEqual(T.windows(ranges, -1), [{ lo: 100, hi: 101 }]);
  assert.deepEqual(T.windows(ranges, 'negative'), [{ lo: 100, hi: 101 }]);
  assert.deepEqual(T.windows([], 1), []);
});

test('faults are listed with Chinese messages', () => {
  const e = T.check([{ mz_min: 5, mz_max: 2 }]);
  assert.equal(e.length, 1);
  assert.equal(e[0].index, 0);
  assert.equal(e[0].message_zh, '第 1 条：mz_min（5）须小于 mz_max（2）');
  assert.throws(() => T.normalize([{ mz: -1 }]), (err) => /^regions\.tic_exclude：第 1 条：mz 须为大于 0 的 m\/z/.test(err.message_zh));
  assert.deepEqual(T.check(null), []);
  assert.deepEqual(T.normalize([{ mz: 102, label: ' TEA ' }]),
    [{ mz: 102, tol: 10, tol_unit: 'ppm', polarity: 'both', charge: 1, isotopes: 0, label: 'TEA' }]);
});

let PYOUT = null;
pyTest('windows, entries and faults are those of the Python side', () => {
  PYOUT = py(PY_ENTRIES, { entries: ENTRIES, bad: BAD });
  for (const [key, pol] of [['1', 1], ['-1', -1], ['None', null]]) {
    assert.deepEqual(T.windows(ENTRIES, pol), PYOUT.windows[key], 'polarity ' + key);
  }
  // the preset entries too (every entry of each ion), in both polarities
  const presets = PYOUT.presets.flatMap((p) => p.entries);
  assert.ok(presets.length > PYOUT.presets.length);
  PYOUT.presets.forEach((p) => assert.deepEqual(p.entry, p.entries[0]));
  const pp = py(`
import json, sys
from lcmsdeconv.chrom import tic as T
e = json.load(sys.stdin)
print(json.dumps([T.windows_json(e, 1), T.windows_json(e, -1)]))
`, presets);
  assert.deepEqual([T.windows(presets, 1), T.windows(presets, -1)], pp);
  assert.deepEqual(T.normalize(ENTRIES), PYOUT.normalized);
  BAD.forEach((v, k) => {
    const js = T.check(v).map((e) => [e.index, e.message_en]);
    assert.deepEqual(js.map((x) => x[0]), PYOUT.errors[k].map((x) => x[0]), 'fault indices of case ' + k);
    // the English texts agree where the value's Python repr and JavaScript text agree
    if (k !== 1 && k !== 4 && k !== 21 && k !== 22) assert.deepEqual(js, PYOUT.errors[k], 'case ' + k);
  });
});

pyTest('traces are those of the Python side', () => {
  const r = rng(11), scans = [];
  for (let i = 0; i < 60; i++) {
    const xs = [], ys = [];
    for (let k = 0; k < 300; k++) { xs.push(95 + r() * 420); ys.push(Math.round(r() * 1e5)); }
    // points on the windows' ends (both ends are included)
    xs.push(100, 101, 101.5, 102.07773, 102.17773); ys.push(777, 888, 999, 1234, 4321);
    const s = sortScan(xs, ys);
    scans.push({ rt: i * 0.05, pol: i % 3 === 0 ? -1 : 1, mz: s.mz, y: s.y });
  }
  scans.push({ rt: 3.1, pol: 1, mz: [], y: [] });
  const store = storeOf(scans);
  const ref = py(`
import json, sys
import numpy as np
from lcmsdeconv.chrom import tic as T
from lcmsdeconv.core.model import Spectrum
d = json.load(sys.stdin)
frames = [Spectrum(np.asarray(s["mz"], float), np.asarray(s["y"], np.float32), s["rt"], s["pol"]) for s in d["scans"]]
out = {}
for p in (1, -1):
    tr = T.excluded_traces([f for f in frames if f.polarity == p], T.windows(d["entries"], p), p, bpc=True)
    out[str(p)] = {"t": tr.time.tolist(), "tic": tr.tic.tolist(), "all": tr.tic_all.tolist(), "bpc": tr.bpc.tolist(), "share": tr.removed_share}
print(json.dumps(out))
`, { scans: scans.map((s) => ({ ...s, y: Array.from(Float32Array.from(s.y)) })), entries: ENTRIES });
  for (const p of [1, -1]) {
    const wins = T.windows(ENTRIES, p);
    const tic = T.trace(store, p, wins, 'tic'), bpc = T.trace(store, p, wins, 'bpc');
    const R = ref[String(p)];
    assert.deepEqual(Array.from(tic.t), R.t);
    const close = (a, b, what) => a.forEach((v, k) => assert.ok(Math.abs(v - b[k]) <= 1e-9 * Math.max(1, Math.abs(b[k])), what + ' ' + k + ': ' + v + ' vs ' + b[k]));
    close(Array.from(tic.y), R.tic, 'tic');
    close(Array.from(tic.y_all), R.all, 'all');
    assert.deepEqual(Array.from(bpc.y), R.bpc);
    assert.ok(Math.abs(tic.removed_share - R.share) < 1e-12);
    assert.ok(tic.removed_share > 0);
  }
  // entries in place of windows, and no windows: the trace of every ion
  const none = T.trace(store, 1, [], 'tic');
  assert.deepEqual(Array.from(none.y), Array.from(none.y_all));
  assert.equal(none.removed_share, 0);
  assert.deepEqual(Array.from(T.trace(store, 1, ENTRIES, 'tic').y), Array.from(T.trace(store, 1, T.windows(ENTRIES, 1), 'tic').y));
});

test('suggestions: the constant background, not the eluting compound', () => {
  const store = sampleStore({ scans: 300 });
  const presets = [
    { key: 'tea', label: 'TEA', mz: 102.12773, polarity: 'positive', isotopes: 1, entry: { mz: 102.12773, polarity: 'positive', isotopes: 1, label: 'TEA' } },
    { key: 'd5', label: 'siloxane D5', mz: 371.10123, polarity: 'positive', isotopes: 3, entry: { mz: 371.10123, polarity: 'positive', isotopes: 3, label: 'siloxane D5' } },
    { key: 'hfip', label: 'HFIP', mz: 166.99371, polarity: 'negative', isotopes: 1 }
  ];
  const s = T.suggest(store, 1, { presets });
  const mzs = s.map((x) => x.mz);
  assert.equal(s.length, BG.length, JSON.stringify(s));
  // ranked by share: the channels in the order of their share of the background
  const want = BG.slice().sort((a, b) => b[1] - a[1]).map((x) => x[0]);
  want.forEach((m, k) => assert.ok(Math.abs(mzs[k] - m) < 2e-4, k + ': ' + mzs[k] + ' vs ' + m));
  s.forEach((x) => {
    assert.ok(x.presence >= 0.9 && x.cv < 0.1 && x.share > 0.001);
    // a preset's channel: its entries, in Da; any other: one entry, its measured width in ppm
    if (x.key) {
      assert.equal(x.tol_unit, 'Da');
      assert.ok(x.tol > 0 && x.tol <= 0.1, 'tol ' + x.tol);
      assert.ok(x.entries.every((e) => e.tol_unit === 'Da' && e.tol >= x.tol));
    } else {
      assert.equal(x.tol_unit, 'ppm');
      assert.ok(x.tol >= 20 && x.tol <= 100, 'tol ' + x.tol);
      assert.equal(x.entries.length, 1);
    }
    assert.deepEqual(x.entry, x.entries[0]);
    assert.equal(x.tol, x.entry.tol);
    assert.deepEqual(T.check(x.entries), []);
    // the suggested window holds the whole profile peak
    const w = T.windows([x.entry], 1)[0];
    assert.ok(w.lo < x.mz - 2.5 * x.mz / 20000 / 2.3548 && w.hi > x.mz + 2.5 * x.mz / 20000 / 2.3548);
  });
  assert.equal(s.find((x) => Math.abs(x.mz - 102.12773) < 1e-3).label, 'TEA');
  assert.equal(s.find((x) => Math.abs(x.mz - 371.10123) < 1e-3).entry.isotopes, 3);
  assert.equal(s.find((x) => Math.abs(x.mz - 445.12002) < 1e-3).label, undefined);
  // the compound's charge states are present in a quarter of the scans: never suggested
  for (let z = 5; z <= 9; z++) assert.ok(!mzs.some((m) => Math.abs(m - (5000 + z * 1.00727646688) / z) < 0.05));
  // with the suggested entries left out, the TIC loses the background
  const tr = T.trace(store, 1, s.map((x) => x.entry), 'tic');
  assert.ok(tr.removed_share > 0.25 && tr.removed_share < 0.6, 'share ' + tr.removed_share);
  // options: at most `max`, already excluded ions and species' states are passed over
  assert.equal(T.suggest(store, 1, { max: 2 }).length, 2);
  const ex = T.suggest(store, 1, { exclude: [{ mz: 102.12773, tol: 0.05, tol_unit: 'Da' }] });
  assert.ok(!ex.some((x) => Math.abs(x.mz - 102.12773) < 1e-3) && ex.length === BG.length - 1);
  const bundle = { species: { 1: { polarity: 1, view: { states: [{ z: 1, mz_lo: 445.1, mz_hi: 445.14 }] } } } };
  assert.ok(!T.suggest(store, 1, { bundle }).some((x) => Math.abs(x.mz - 445.12002) < 1e-3));
  assert.ok(T.suggest(store, -1, {}).length === 0);
});

test('suggestions per polarity on an alternating run', () => {
  const store = sampleStore({ scans: 150, both: true });
  const pos = T.suggest(store, 1, {}), neg = T.suggest(store, -1, {});
  assert.equal(pos.length, BG.length);
  assert.equal(neg.length, BG_NEG.length);
  assert.ok(Math.abs(neg[0].mz - 166.99371) < 2e-4 && neg[0].polarity === 'negative');
  assert.ok(pos.every((x) => x.entry.polarity === 'positive'));
  const t = T.trace(store, -1, T.windows(neg.map((x) => x.entry), -1), 'tic');
  assert.equal(t.t.length, 150);
});

pyTest('suggestions on the processing test run (TEA, siloxanes, phthalates on two proteins)', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tic-core-'));
  try {
    const meta = py(`
import json, sys
sys.path.insert(0, ${JSON.stringify(REPO)})
import numpy as np
from tests.test_tic_exclude import BACKGROUND, _protein_run, _with_background
from lcmsdeconv.chrom import tic as T
from lcmsdeconv.views import view_store
out = json.load(sys.stdin)
run, truth = _protein_run()
bg = _with_background(run, total=0.5 * float(run.tic(1).intensity.max()))
st = view_store(bg)
for k in ("rt", "pol", "off", "mz", "inten"):
    st[k].tofile(out + "/" + k + ".bin")
print(json.dumps({"n": len(st["rt"]), "N": int(st["off"][-1]), "presets": T.additive_ions(),
                  "background": sorted(BACKGROUND),
                  "states": [[float(c), z] for c in [p.compound.mass for p in truth.peaks] for z in (10, 20)]}))
`, dir);
    const read = (k, C) => new C(new Uint8Array(fs.readFileSync(path.join(dir, k + '.bin'))).buffer);
    const store = { rt: read('rt', Float64Array), pol: read('pol', Int8Array), off: read('off', Uint32Array), mz: read('mz', Float64Array), inten: read('inten', Float32Array) };
    assert.equal(store.rt.length, meta.n);
    const s = T.suggest(store, 1, { presets: meta.presets });
    const keys = s.filter((x) => x.key).map((x) => x.key);
    console.log('     ' + s.length + ' suggestions in ' + s.ms.toFixed(0) + ' ms: ' + s.map((x) => (x.label || x.mz) + ' ' + (100 * x.share).toFixed(1) + '%').join(', '));
    // exactly the background ions, each named after its preset: nothing the proteins carry, and
    // no isotope peak of a background ion apart (the siloxanes' M+4 and M+5 lie in their
    // preset's second entry)
    assert.deepEqual(keys.slice().sort(), meta.background, JSON.stringify(s));
    assert.equal(s.length, meta.background.length);
    const d5 = s.find((x) => x.key === 'd5'), d5p = meta.presets.find((p) => p.key === 'd5');
    assert.equal(d5.entries.length, 2);
    assert.deepEqual(d5.entries.map((e) => [e.mz, e.isotopes, e.label]), d5p.entries.map((e) => [e.mz, e.isotopes, e.label]));
    assert.ok(d5.entries.every((e) => e.tol_unit === 'Da' && e.tol >= 0.05));
    const tr = T.trace(store, 1, s.flatMap((x) => x.entries), 'tic');
    console.log('     the suggested entries leave out ' + (100 * tr.removed_share).toFixed(1) + ' % of the TIC');
    assert.ok(tr.removed_share > 0.5);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

pyTest('entries over both polarities: each scan gets its own polarity\'s windows, as in Python', () => {
  // the hand case: a negative-only entry leaves the positive scans whole
  const hand = storeOf([{ rt: 0.1, pol: 1, mz: [100, 200], y: [5, 1] }, { rt: 0.1, pol: -1, mz: [100, 200], y: [5, 1] },
    { rt: 0.2, pol: 1, mz: [100, 200], y: [6, 2] }, { rt: 0.2, pol: -1, mz: [100, 200], y: [6, 2] }]);
  const neg = [{ mz: 100, tol: 10, polarity: 'negative' }];
  const h = T.trace(hand, null, neg, 'tic');
  assert.deepEqual(Array.from(h.y), [6, 1, 8, 2]);
  assert.deepEqual(h.windows_by_polarity['1'], []);
  assert.equal(h.windows_by_polarity['-1'].length, 1);
  assert.deepEqual(Array.from(T.trace(hand, 1, neg, 'tic').y), [6, 8]);
  assert.deepEqual(Array.from(T.trace(hand, -1, neg, 'tic').y), [1, 2]);
  // windows given as they are apply to every scan
  assert.deepEqual(Array.from(T.trace(hand, null, T.windows(neg, -1), 'tic').y), [1, 1, 2, 2]);
  // a random alternating run against lcmsdeconv.chrom.tic.TicRun with windows by polarity
  const r = rng(29), scans = [];
  for (let i = 0; i < 40; i++) {
    const xs = [], ys = [];
    for (let k = 0; k < 200; k++) { xs.push(95 + r() * 420); ys.push(Math.round(r() * 1e5)); }
    xs.push(100, 101.5, 102.12773, 166.99371); ys.push(777, 999, 4321, 2468);
    const sc = sortScan(xs, ys);
    scans.push({ rt: 0.05 * Math.floor(i / 2), pol: i % 2 ? -1 : 1, mz: sc.mz, y: sc.y });
  }
  const store = storeOf(scans);
  const ref = py(`
import json, sys
import numpy as np
from lcmsdeconv.chrom import tic as T
from lcmsdeconv.core.model import Run, Spectrum
d = json.load(sys.stdin)
frames = [Spectrum(np.asarray(s["mz"], float), np.asarray(s["y"], np.float32), s["rt"], s["pol"]) for s in d["scans"]]
view = T.TicRun(Run(frames), {p: T.windows(d["entries"], p) for p in (1, -1)})
print(json.dumps({"tic": view.tic(None).intensity.tolist(), "bpc": view.bpc(None).intensity.tolist()}))
`, { scans: scans.map((x) => ({ ...x, y: Array.from(Float32Array.from(x.y)) })), entries: ENTRIES });
  const tic = T.trace(store, null, ENTRIES, 'tic'), bpc = T.trace(store, null, ENTRIES, 'bpc');
  tic.y.forEach((v, k) => assert.ok(Math.abs(v - ref.tic[k]) <= 1e-9 * Math.max(1, ref.tic[k]), 'tic ' + k));
  assert.deepEqual(Array.from(bpc.y), ref.bpc);
  // the same windows given by polarity
  const byPol = { 1: T.windows(ENTRIES, 1), '-1': T.windows(ENTRIES, -1) };
  assert.deepEqual(Array.from(T.trace(store, null, byPol, 'tic').y), Array.from(tic.y));
  assert.ok(Array.from(tic.y).some((v, k) => v !== T.trace(store, null, T.windows(ENTRIES, null), 'tic').y[k]));
});

// ------------------------------------------------------------------ timing
if (!process.env.TIC_SKIP_TIMING) {
  test('timing on a 10^7-point store', () => {
    const n = 2500, per = 4000, N = n * per;
    const r = rng(3);
    const off = new Uint32Array(n + 1), mz = new Float64Array(N), inten = new Float32Array(N);
    const rt = new Float64Array(n), pol = new Int8Array(n);
    const bgm = BG.map((x) => x[0]);
    // a fixed sampling grid (as a TOF's or an Orbitrap's profile scans), slightly jittered
    const grid = new Float64Array(per);
    for (let k = 0, x = 100; k < per; k++) { grid[k] = x; x += 0.1 + 0.2 * r(); }
    for (let i = 0; i < n; i++) {
      off[i + 1] = off[i] + per; rt[i] = i * 0.004; pol[i] = 1;
      const base = off[i];
      for (let k = 0; k < per; k++) { mz[base + k] = grid[k] + 1e-6 * r(); inten[base + k] = 100 * r(); }
      // background channels: the points nearest each background m/z carry a constant signal
      for (const m of bgm) {
        let j = base, e = base + per;
        while (j < e && mz[j] < m) j++;
        for (let d = -1; d <= 1; d++) if (j + d >= base && j + d < e) inten[j + d] = (d ? 2e4 : 5e4) * (1 + 0.02 * gauss(r));
      }
    }
    const store = { rt, pol, off, mz, inten };
    const wins = T.windows(BG.map((x) => ({ mz: x[0], tol: 0.5, tol_unit: 'Da', isotopes: 2 })), 1);
    let t = performance.now();
    const a = T.trace(store, 1, wins, 'tic');
    const first = performance.now() - t;
    t = performance.now();
    const b = T.trace(store, 1, wins.slice(0, 3), 'tic');
    const second = performance.now() - t;
    t = performance.now();
    const c = T.trace(store, 1, wins, 'bpc');
    const bpcMs = performance.now() - t;
    t = performance.now();
    const s = T.suggest(store, 1, {});
    const sugMs = performance.now() - t;
    console.log(`     ${N.toExponential(0)} points, ${n} scans: first TIC ${first.toFixed(0)} ms (sums cached), ` +
      `TIC with other windows ${second.toFixed(0)} ms, BPC ${bpcMs.toFixed(0)} ms, suggestions ${sugMs.toFixed(0)} ms (${s.length})`);
    assert.ok(a.removed_share > b.removed_share && c.y.length === n);
    assert.ok(s.length >= BG.length);
  });
}

console.log(`\n${passed} passed, ${failed} failed, ${skipped} skipped`);
process.exit(failed ? 1 : 0);
