// Tests of the species-spectrum computation (web/app/src/spectrum_core.js) in plain Node:
//
//   node web/app/tests/spectrum_core.test.mjs
//
// The averaged spectrum the View worker computes for a zoomed m/z range is compared with the Python
// side (lcmsdeconv.views.average_spectrum: Run.sum_frames on the scans lcmsdeconv.views._spectrum
// selects and cuts, divided by their number, and the steps no scan measured) on the same scans,
// through the repository's .venv Python (LCMSDECONV_PYTHON names another; SPECTRUM_SKIP_PYTHON=1
// leaves those tests out); the package is imported from this working tree's src/. Synthetic scans only (made here). For the whole mz_range
// and three sub-ranges: the m/z values are identical, the intensities agree within 1e-6 of the
// highest, a zero of the Python sum is a zero here, and the gaps (steps no scan measured) are those
// lcmsdeconv.core.profile.union_cover finds (on one shared axis: those of its own spacing). Steps
// whose gap decision is within 1e-8 of the threshold (decided by the last bit of the logarithm,
// which differs between numpy and the browser) are left out of the comparison and counted. Prints
// the time of a 30-scan x 50 000-point request; SPECTRUM_SKIP_TIMING=1 leaves it out.

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..', '..');
const require = createRequire(import.meta.url);
const L = require(path.join(HERE, '..', 'src', 'spectrum_core.js'));
const PYTHON = process.env.LCMSDECONV_PYTHON || path.join(REPO, '.venv', 'bin', 'python');
const HAVE_PY = !process.env.SPECTRUM_SKIP_PYTHON && fs.existsSync(PYTHON);

let failed = 0, passed = 0, skipped = 0;
function test(name, fn) {
  try { fn(); passed++; console.log('ok   ' + name); }
  catch (e) { failed++; console.log('FAIL ' + name + '\n     ' + (e && e.stack || e).toString().split('\n').slice(0, 8).join('\n     ')); }
}
function pyTest(name, fn) {
  if (!HAVE_PY) { skipped++; console.log('skip ' + name + ' (no Python at ' + PYTHON + ')'); return; }
  test(name, fn);
}

// run Python (isolated mode, this working tree's package) on a JSON input; returns its JSON output
function py(code, input) {
  const head = `import sys\nsys.path.insert(0, ${JSON.stringify(path.join(REPO, 'src'))})\n`;
  const r = spawnSync(PYTHON, ['-I', '-c', head + code], {
    input: JSON.stringify(input), encoding: 'utf8', maxBuffer: 1 << 29,
    env: { ...process.env, OMP_NUM_THREADS: '2', OPENBLAS_NUM_THREADS: '2', PYTHONWARNINGS: 'ignore' }
  });
  if (r.status !== 0) throw new Error('python failed: ' + r.stderr);
  return JSON.parse(r.stdout);
}

// ------------------------------------------------------------------ synthetic scans
function rng(seed) {
  let s = seed >>> 0 || 1;
  return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; };
}
function gauss(r) { return Math.sqrt(-2 * Math.log(r() + 1e-12)) * Math.cos(2 * Math.PI * r()); }
// scans: [{rt, pol, prof, mz:[...], y:[...]}] -> the View worker's store
function storeOf(scans, kind) {
  const n = scans.length;
  const off = new Uint32Array(n + 1);
  for (let i = 0; i < n; i++) off[i + 1] = off[i] + scans[i].mz.length;
  const N = off[n];
  const mz = new Float64Array(N), inten = new Float32Array(N), rt = new Float64Array(n), pol = new Int8Array(n);
  const prof = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    rt[i] = scans[i].rt; pol[i] = scans[i].pol; prof[i] = scans[i].prof ? 1 : 0;
    mz.set(scans[i].mz, off[i]); inten.set(scans[i].y, off[i]);
  }
  const st = { rt, pol, off, mz, inten, kind: kind || (scans.every((s) => s.prof) ? 'profile' : 'centroid') };
  if (scans.some((s) => s.prof) && scans.some((s) => !s.prof)) st.prof = prof;
  return st;
}
// A species' isotope peaks at charges zs (profile shape: Gaussian, resolving power R) read at the
// grid points; m/z values on a log grid of relative step `step` from m/z 600, each scan's grid
// moved by `ppm` (its own calibration); points below `floor` are left out (vendor thresholding).
const PROTON = 1.00727646688, C13 = 1.003355;
function profileScan(r, { rt, pol = -1, mass = 6794, zs = [5, 6, 7], amp = 1e6, R = 60000, step = 6e-6, ppm = 0,
                          lo = 600, hi = 1400, floor = 400, noise = 60, keepAll = false, neg = false }) {
  const xs = [], ys = [];
  const peaks = [];
  for (const z of zs) {
    for (let k = 0; k < 12; k++) {
      const a = Math.exp(-0.5 * ((k - 4) / 2.2) ** 2);
      const c = (mass + k * C13 + pol * z * PROTON) / z;
      peaks.push([c, amp * a / z, c / R / 2.3548]);
    }
  }
  const n = Math.floor(Math.log(hi / lo) / step);
  for (let i = 0; i <= n; i++) {
    const x = lo * Math.exp(i * step) * (1 + ppm * 1e-6);
    let v = noise * (r() - (neg ? 0.6 : 0)) + (r() < 0.004 ? 3000 * r() : 0);
    for (const [c, a, sd] of peaks) { const d = (x - c) / sd; if (d > -6 && d < 6) v += a * Math.exp(-0.5 * d * d); }
    if (keepAll || Math.abs(v) >= floor) { xs.push(x); ys.push(Math.fround(v)); }
  }
  return { rt, pol, prof: true, mz: xs, y: ys };
}
function centroidScan(r, { rt, pol = -1, n = 300, lo = 600, hi = 1400 }) {
  const xs = [];
  for (let i = 0; i < n; i++) xs.push(lo + (hi - lo) * r());
  xs.sort((a, b) => a - b);
  return { rt, pol, prof: false, mz: xs, y: xs.map(() => Math.fround(100 + 1e5 * r() * r())) };
}

// The cases: [name, scans, kind?, request {polarity, rt, mzRange}]
function cases() {
  const out = [];
  let r = rng(11);
  // grid scans with gaps (one fixed log grid, thresholded scan by scan)
  out.push(['grid scans with gaps', Array.from({ length: 12 }, (_, i) => profileScan(r, { rt: 5 + i * 0.02, amp: 1e6 * (1 + 0.3 * Math.sin(i)) })), null,
    { polarity: -1, rt: [5.02, 5.2], mzRange: [700.3, 1380.7] }]);
  r = rng(12);
  // each scan calibrated on its own (points interleave)
  out.push(['per-scan ppm offsets', Array.from({ length: 10 }, (_, i) => profileScan(r, { rt: 1 + i * 0.03, ppm: 1.5 * gauss(r) })), null,
    { polarity: -1, rt: [1, 1.27], mzRange: [690, 1395] }]);
  r = rng(13);
  // repeated m/z values: exact repeats and repeats within 1e-9 (relative)
  const rep = Array.from({ length: 5 }, (_, i) => profileScan(r, { rt: 2 + i * 0.03, ppm: 0.7 * gauss(r) }));
  rep.forEach((s, i) => {
    const mz = [], y = [];
    s.mz.forEach((x, k) => {
      mz.push(x); y.push(s.y[k]);
      if (k % 37 === 5) { mz.push(i % 2 ? x : x * (1 + 4e-10)); y.push(Math.fround(s.y[k] * 0.5)); }
    });
    s.mz = mz; s.y = y;
  });
  out.push(['repeated m/z', rep, null, { polarity: -1, rt: [2, 2.2], mzRange: [700, 1300] }]);
  r = rng(14);
  // isolated points: a sparse scan (high threshold) among dense ones
  out.push(['isolated points', [profileScan(r, { rt: 3, floor: 2500, ppm: 1 }), profileScan(r, { rt: 3.03, ppm: -1 }),
    profileScan(r, { rt: 3.06, floor: 2500 })], null, { polarity: -1, rt: [3, 3.06], mzRange: [650, 1350] }]);
  r = rng(15);
  // identical axes: every scan on the same points (one has gaps where all have them)
  const base = profileScan(r, { rt: 4, keepAll: true, lo: 800, hi: 1100 });
  const same = Array.from({ length: 6 }, (_, i) => ({ rt: 4 + i * 0.02, pol: -1, prof: true, mz: base.mz.slice(),
    y: base.y.map((v, k) => Math.fround(Math.abs(v) * (0.5 + r()) + (k % 3)) ) }));
  out.push(['identical axes', same, null, { polarity: -1, rt: [4, 4.1], mzRange: [820, 1080] }]);
  const gapAxis = base.mz.filter((_, k) => Math.floor(k / 400) % 3 !== 1);
  const sameGaps = Array.from({ length: 4 }, (_, i) => ({ rt: 4 + i * 0.02, pol: -1, prof: true, mz: gapAxis.slice(),
    y: gapAxis.map(() => Math.fround(1000 * r())) }));
  out.push(['identical axes with gaps', sameGaps, null, { polarity: -1, rt: [4, 4.06], mzRange: [810, 1090] }]);
  // one axis holding repeated m/z values (exact and within 1e-9)
  const repAxis = [];
  gapAxis.forEach((x, k) => { repAxis.push(x); if (k % 53 === 7) repAxis.push(k % 2 ? x : x * (1 + 3e-10)); });
  const sameRep = Array.from({ length: 3 }, (_, i) => ({ rt: 4.5 + i * 0.02, pol: -1, prof: true, mz: repAxis.slice(),
    y: repAxis.map(() => Math.fround(800 * r())) }));
  out.push(['identical axes with repeated m/z', sameRep, null, { polarity: -1, rt: [4.5, 4.54], mzRange: [810, 1090] }]);
  r = rng(16);
  // one scan (rt0 = rt1)
  out.push(['one scan', [profileScan(r, { rt: 6 }), profileScan(r, { rt: 6.05, ppm: 2 })], null, { polarity: -1, rt: [6, 6], mzRange: [700, 1300] }]);
  r = rng(17);
  // centroid scans
  out.push(['centroid', Array.from({ length: 8 }, (_, i) => centroidScan(r, { rt: 7 + i * 0.02 })), 'centroid',
    { polarity: -1, rt: [7, 7.14], mzRange: [640, 1360] }]);
  r = rng(18);
  // profile and centroid scans in one run (prof)
  out.push(['mixed profile and centroid', [profileScan(r, { rt: 8 }), centroidScan(r, { rt: 8.02 }), profileScan(r, { rt: 8.04, ppm: 1.2 }),
    centroidScan(r, { rt: 8.06 })], 'centroid', { polarity: -1, rt: [8, 8.06], mzRange: [700, 1300] }]);
  r = rng(19);
  // scans with no point in mz_range still count; the other polarity and other times are not read
  out.push(['empty slices and other scans', [profileScan(r, { rt: 9, lo: 1500, hi: 1700 }), profileScan(r, { rt: 9.02, ppm: 0.5 }),
    profileScan(r, { rt: 9.03, pol: 1 }), profileScan(r, { rt: 9.04, ppm: -0.5 }), profileScan(r, { rt: 9.5 })], null,
    { polarity: -1, rt: [9, 9.04], mzRange: [700, 1300] }]);
  r = rng(20);
  // negative values: no clip at zero
  out.push(['negative values', Array.from({ length: 4 }, (_, i) => profileScan(r, { rt: 10 + i * 0.02, neg: true, floor: 30, ppm: gauss(r) })), null,
    { polarity: -1, rt: [10, 10.06], mzRange: [700, 1300] }]);
  return out;
}

const PY_SUM = `
import json
import numpy as np
from lcmsdeconv.core.model import Run, Spectrum
from lcmsdeconv.core.profile import GAP_FACTOR, local_spacing, scan_points
from lcmsdeconv.views import average_spectrum, decimate_index

AMBIG = 1e-8

out = []
for c in json.load(sys.stdin):
    scans = [Spectrum(np.asarray(s["mz"], dtype=float), np.asarray(s["y"], dtype=np.float32), s["rt"], s["pol"],
                      is_profile=bool(s["prof"])) for s in c["scans"]]
    run = Run(scans)
    pol, (h0, h1), (lo, hi) = c["polarity"], c["rt"], c["mzRange"]
    sel = [f for f in scans if (1 if f.polarity >= 0 else -1) == pol and h0 <= f.rt <= h1]
    parts = [f.sliced(lo, hi) for f in sel]
    parts = [f for f in parts if f.mz.size]
    x, y, cover = average_spectrum(run, parts, len(sel))
    n = x.size
    # the steps whose gap decision is at the threshold, in some profile scan
    amb_step = np.zeros(max(n - 1, 0), dtype=bool)
    amb_pt = np.zeros(n, dtype=bool)
    for f in parts:
        if f.is_profile is False:
            continue
        xp, _vp = scan_points(f.mz, f.intensity)
        if xp.size < 2:
            continue
        g = np.diff(np.log(xp))
        sp = local_spacing(g)
        for k in np.flatnonzero(np.abs(g - GAP_FACTOR * sp) <= AMBIG * GAP_FACTOR * sp):
            j0, j1 = int(np.searchsorted(x, xp[k])), int(np.searchsorted(x, xp[k + 1]))
            amb_step[j0:j1] = True
            amb_pt[j0 + 1:j1] = True
    dec = {}
    for m in c.get("decimate", []):
        dec[str(m)] = decimate_index(y, m).tolist()
    out.append({"x": x.tolist(), "y": y.tolist(), "gaps": np.flatnonzero(~cover).tolist(),
                "amb_step": np.flatnonzero(amb_step).tolist(), "amb_pt": np.flatnonzero(amb_pt).tolist(),
                "scans": len(sel), "decimate": dec})
print(json.dumps(out))
`;

// ------------------------------------------------------------------ pure JavaScript
test('localSpacing equals numpy (blocks of 65 and of 5, remainder, cap at 3x the median)', () => {
  // the expected values are those of lcmsdeconv.core.profile.local_spacing (numpy 2.5)
  const g = [3e-6, 2.5e-6, 1e-4, 2.7e-6, 2.6e-6, 2.4e-6, 9e-5, 2.2e-6, 2.9e-6, 3.1e-6, 2.3e-6, 2.35e-6, 5e-4,
             2.45e-6, 2.55e-6, 2.65e-6, 2.75e-6, 2.85e-6, 2.95e-6, 3.05e-6, 3.15e-6, 3.25e-6, 3.35e-6];
  assert.deepEqual(Array.from(L.localSpacing(g)), g.map(() => 2.47e-06));
  assert.deepEqual(Array.from(L.localSpacing(g, 5)), [
    2.5800000000000003e-06, 2.5800000000000003e-06, 2.5800000000000003e-06, 2.5360000000000004e-06, 2.492e-06,
    2.448e-06, 2.4039999999999998e-06, 2.36e-06, 2.356e-06, 2.352e-06, 2.348e-06, 2.344e-06, 2.34e-06, 2.418e-06,
    2.496e-06, 2.5740000000000003e-06, 2.652e-06, 2.73e-06, 2.83e-06, 2.9300000000000003e-06, 3.0300000000000002e-06,
    3.0300000000000002e-06, 3.0300000000000002e-06]);
  // a block of isolated points: capped at 3x the median block
  const iso = [1e-6, 1e-6, 1e-6, 1e-6, 1e-6, 1e-3, 1e-3, 1e-3, 1e-3, 1e-3, 1e-6, 1e-6, 1e-6, 1e-6, 1e-6];
  assert.deepEqual(Array.from(L.localSpacing(iso, 5)), [1e-06, 1e-06, 1e-06, 1.4000000000000001e-06,
    1.8000000000000001e-06, 2.2e-06, 2.6000000000000005e-06, 3e-06, 2.6e-06, 2.2e-06, 1.7999999999999997e-06,
    1.3999999999999997e-06, 1e-06, 1e-06, 1e-06]);
  assert.equal(L.localSpacing([]).length, 0);
});

test('gapMask, scanPoints and decimateIndex', () => {
  const x = [], step = 2e-6;
  for (let i = 0; i < 200; i++) if (i < 80 || i >= 85) x.push(1000 * Math.exp(i * step));
  const gm = L.gapMask(x);
  assert.equal(gm.length, x.length - 1);
  assert.deepEqual(Array.from(gm).map((v, i) => v ? i : -1).filter((i) => i >= 0), [79]);
  const sp = L.scanPoints([1, 2, 2, 3, 3 * (1 + 5e-10), 4], [1, 2, 4, 6, 8, 9]);
  assert.deepEqual(Array.from(sp.x), [1, 2, 3, 4]);
  assert.deepEqual(Array.from(sp.v), [1, 3, 7, 9]);
  const same = Float64Array.from([1, 2, 3]);
  assert.equal(L.scanPoints(same, same).x, same, 'nothing repeated: the input itself');
  assert.deepEqual(Array.from(L.decimateIndex([0, 5, 1, 9, 2, 2, 8, 0, 3], 4)), [0, 3, 6, 7]);
  assert.deepEqual(Array.from(L.decimateIndex([4, 4, 4, 4, 4], 2)), [0]);
  assert.deepEqual(Array.from(L.decimateIndex([1, NaN, -1, 2], 2)), [2, 3]);
  assert.deepEqual(Array.from(L.decimateIndex([3, 1, 2], 8)), [0, 1, 2]);
});

test('E_MISMATCH where the run holds another number of scans; E_INPUT on a bad request', () => {
  const r = rng(3);
  const st = storeOf([profileScan(r, { rt: 1 }), profileScan(r, { rt: 1.1, ppm: 1 })]);
  const req = { polarity: -1, rt: [1, 1.1], scans: 3, mzRange: [700, 1300] };
  assert.throws(() => L.handle(st, req), (e) => e.code === 'E_MISMATCH' && e.detail.expected === 3 && e.detail.found === 2 && /对不上/.test(e.message_zh));
  assert.throws(() => L.handle(st, { ...req, scans: 2, polarity: 0 }), (e) => e.code === 'E_INPUT');
  assert.throws(() => L.handle(st, { ...req, scans: 2, mzRange: [5, 1] }), (e) => e.code === 'E_INPUT');
  assert.throws(() => L.handle(null, { ...req, scans: 2 }), (e) => e.code === 'E_INPUT');
  const a = L.handle(st, { ...req, scans: 2 });
  assert.equal(a.scans, 2);
  assert.ok(a.complete && a.points === a.mz.length && a.mz.length > 1000);
  // the prepared scans are kept for the request: a sub-range reads the same values
  const k0 = a.mz.length >> 1;
  const b = L.handle(st, { ...req, scans: 2, lo: a.mz[k0], hi: a.mz[k0 + 50] });
  assert.equal(b.mz.length, 51);
  const k = a.mz.indexOf(b.mz[0]);
  assert.equal(k, k0);
  b.y.forEach((v, i) => assert.equal(v, a.y[k + i]));
});

// ------------------------------------------------------------------ against Python
function compare(name, ans, ref, lo, hi, stats) {
  // the Python points inside [lo, hi]
  const i0 = ref.x.findIndex((v) => v >= lo), i1 = ref.x.length - [...ref.x].reverse().findIndex((v) => v <= hi);
  const xs = ref.x.slice(i0, i1), ys = ref.y.slice(i0, i1);
  assert.equal(ans.points, xs.length, `${name}: the number of points`);
  assert.equal(ans.mz.length, xs.length, `${name}: complete answer`);
  for (let i = 0; i < xs.length; i++) if (ans.mz[i] !== xs[i]) assert.fail(`${name}: m/z ${i}: ${ans.mz[i]} vs ${xs[i]}`);
  const top = Math.max(1e-300, ...ref.y.map(Math.abs));
  const ambPt = new Set(ref.amb_pt), ambStep = new Set(ref.amb_step);
  let worst = 0;
  for (let i = 0; i < xs.length; i++) {
    if (ambPt.has(i0 + i)) { stats.ambiguous++; continue; }
    const d = Math.abs(ans.y[i] - ys[i]);
    worst = Math.max(worst, d / top);
    if (d > 1e-6 * top) assert.fail(`${name}: intensity at m/z ${xs[i]}: ${ans.y[i]} vs ${ys[i]} (top ${top})`);
    if (ys[i] === 0 && ans.y[i] !== 0) assert.fail(`${name}: Python has 0 at m/z ${xs[i]}, here ${ans.y[i]}`);
  }
  stats.worst = Math.max(stats.worst, worst);
  const want = ref.gaps.filter((j) => j >= i0 && j + 1 < i1 && !ambStep.has(j)).map((j) => j - i0);
  const got = Array.from(ans.gaps).filter((j) => !ambStep.has(j + i0));
  assert.deepEqual(got, want, `${name}: gaps`);
}

pyTest('the average of the scans equals Run.sum_frames over the whole mz_range and sub-ranges', () => {
  const list = cases();
  const refs = py(PY_SUM, list.map(([, scans, , q]) => ({ scans, ...q, decimate: [64, 500] })));
  const stats = { worst: 0, ambiguous: 0, points: 0 };
  list.forEach(([name, scans, kind, q], ci) => {
    const ref = refs[ci];
    const st = storeOf(scans, kind);
    const req = { ...q, scans: ref.scans };
    const whole = L.handle(st, req);
    assert.equal(whole.complete, true);
    compare(name + ' (whole range)', whole, ref, q.mzRange[0], q.mzRange[1], stats);
    stats.points += whole.points;
    if (ref.x.length > 10) {
      const r = rng(100 + ci);
      const n = ref.x.length;
      const a = Math.floor(n * 0.2 + r() * n * 0.1), b = Math.floor(n * 0.5 + r() * n * 0.2);
      const subs = [[ref.x[a], ref.x[b]],                                        // on points
                    [ref.x[a] + 0.3 * (ref.x[a + 1] - ref.x[a]), ref.x[b] - 1e-7], // between points
                    [q.mzRange[0] - 5, ref.x[Math.floor(n * 0.1)] + 1e-4]];         // from before the range
      subs.forEach(([lo, hi], si) => {
        const ans = L.handle(st, { ...req, lo, hi });
        compare(`${name} (sub-range ${si + 1})`, ans, ref, Math.max(lo, q.mzRange[0]), Math.min(hi, q.mzRange[1]), stats);
      });
    }
    // the points views.decimate keeps of the same intensities
    Object.keys(ref.decimate).forEach((m) => {
      assert.deepEqual(Array.from(L.decimateIndex(ref.y, +m)), ref.decimate[m], `${name}: decimate to ${m}`);
    });
  });
  console.log(`     ${list.length} cases, ${stats.points} points: largest difference ${stats.worst.toExponential(2)} of the highest point; ` +
              `${stats.ambiguous} points in steps at the gap threshold left out`);
});

pyTest('a cut-down answer: the kept points of the average, gaps over the kept steps, first and last point kept', () => {
  const [name, scans, kind, q] = cases()[1];
  const ref = py(PY_SUM, [{ scans, ...q }])[0];
  const st = storeOf(scans, kind);
  const ans = L.handle(st, { ...q, scans: ref.scans, maxPoints: 400 });
  assert.equal(ans.complete, false);
  assert.equal(ans.points, ref.x.length);
  assert.ok(ans.mz.length <= 402, name);
  assert.equal(ans.mz[0], ref.x[0]);
  assert.equal(ans.mz[ans.mz.length - 1], ref.x[ref.x.length - 1]);
  const pos = Array.from(ans.mz).map((v) => ref.x.indexOf(v));
  assert.ok(pos.every((p, i) => p >= 0 && (i === 0 || p > pos[i - 1])), 'kept points are points of the average, in order');
  const keep = Array.from(L.decimateIndex(Float64Array.from(ans.mz.length ? pos.map((p) => ref.y[p]) : []), 1e9));
  assert.equal(keep.length, pos.length);
  const gapSet = new Set(ref.gaps), ambStep = new Set(ref.amb_step);
  const want = [];
  let skip = 0;
  for (let i = 0; i + 1 < pos.length; i++) {
    let gap = false, amb = false;
    for (let j = pos[i]; j < pos[i + 1]; j++) { if (gapSet.has(j)) gap = true; if (ambStep.has(j)) amb = true; }
    if (amb) { skip++; continue; }
    if (gap) want.push(i);
  }
  const got = Array.from(ans.gaps).filter((i) => {
    for (let j = pos[i]; j < pos[i + 1]; j++) if (ambStep.has(j)) return false;
    return true;
  });
  assert.deepEqual(got, want);
  console.log(`     ${ans.mz.length} of ${ans.points} points kept, ${ans.gaps.length} gaps (${skip} kept steps at the gap threshold left out)`);
});

if (!process.env.SPECTRUM_SKIP_TIMING) {
  test('timing: 30 scans x 50 000 points', () => {
    const r = rng(7);
    const scans = Array.from({ length: 30 }, (_, i) => profileScan(r, { rt: 1 + i * 0.01, ppm: 1.5 * gauss(r), step: 1.6e-5, lo: 500, hi: 1150, floor: -1 }));
    const st = storeOf(scans);
    const pts = scans.reduce((a, s) => a + s.mz.length, 0);
    const req = { polarity: -1, rt: [1, 1.29], scans: 30, mzRange: [500, 1150], maxPoints: 12000 };
    let t = performance.now();
    const a = L.handle(st, req);
    const first = performance.now() - t;
    t = performance.now();
    const b = L.handle(st, { ...req, lo: 800, hi: 820, maxPoints: 60000 });
    const zoom = performance.now() - t;
    console.log(`     ${pts} points in 30 scans: whole range ${first.toFixed(0)} ms (${a.points} union points, scans prepared), ` +
                `a 20 m/z zoom ${zoom.toFixed(0)} ms (${b.points} points)`);
    assert.ok(a.points > 1e6 && b.complete);
  });
}

console.log(`\n${passed} passed, ${failed} failed, ${skipped} skipped`);
process.exit(failed ? 1 : 0);
