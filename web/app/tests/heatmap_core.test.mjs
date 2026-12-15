// Tests of the 2D map computation (web/app/src/heatmap_core.js) in plain Node:
//
//   node web/app/tests/heatmap_core.test.mjs
//
// Synthetic stores only (made here). Prints the timings of a 10^7-point store against the targets
// (m/z map 1000 x 600 < 1 s, neutral map 800 x 500 < 5 s). HEATMAP_SKIP_TIMING=1 leaves them out.

import assert from 'node:assert/strict';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const H = require(path.join(HERE, '..', 'src', 'heatmap_core.js'));
const PROTON = 1.00727646688;

let failed = 0, passed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log('ok   ' + name); }
  catch (e) { failed++; console.log('FAIL ' + name + '\n     ' + (e && e.stack || e).toString().split('\n').slice(0, 6).join('\n     ')); }
}

// ------------------------------------------------------------------ synthetic stores
function rng(seed) {
  let s = seed >>> 0 || 1;
  return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; };
}
// scans: [{rt, pol?, mz:[...], y:[...]}] -> store
function storeOf(scans, kind) {
  const n = scans.length;
  const off = new Uint32Array(n + 1);
  for (let i = 0; i < n; i++) off[i + 1] = off[i] + scans[i].mz.length;
  const N = off[n];
  const mz = new Float64Array(N), inten = new Float32Array(N), rt = new Float64Array(n), pol = new Int8Array(n);
  for (let i = 0; i < n; i++) {
    rt[i] = scans[i].rt; pol[i] = scans[i].pol || 1;
    mz.set(scans[i].mz, off[i]); inten.set(scans[i].y, off[i]);
  }
  return { rt, pol, off, mz, inten, kind };
}
function gauss(r) { return Math.sqrt(-2 * Math.log(r() + 1e-12)) * Math.cos(2 * Math.PI * r()); }
// Profile run: points every `spacing` m/z in [mzLo, mzHi]; species are Gaussian in time and m/z,
// with a Gaussian charge distribution over [zlo, zhi]; noise is uniform in [0, noise). With
// `base` set, every point instead starts at base + Gaussian noise of sd `noise` (clipped at 0): a
// raised, noisy baseline such as a dense profile scan of an electrospray run often has.
function profileRun(o) {
  const r = rng(o.seed || 7);
  const raised = o.base != null;
  const nPts = Math.floor((o.mzHi - o.mzLo) / o.spacing) + 1;
  const n = o.nScans, carrier = PROTON * (o.pol || 1);
  const off = new Uint32Array(n + 1);
  for (let i = 0; i < n; i++) off[i + 1] = off[i] + nPts;
  const mz = new Float64Array(n * nPts), inten = new Float32Array(n * nPts), rt = new Float64Array(n), pol = new Int8Array(n);
  const states = [];
  for (const s of o.species) {
    for (let z = s.zlo; z <= s.zhi; z++) {
      const m = s.M / z + carrier;
      const w = Math.exp(-0.5 * ((z - s.zc) / s.zw) ** 2);
      states.push({ m, h: s.height * w, sd: m * o.widthRel, sp: s });
    }
  }
  for (let i = 0; i < n; i++) {
    const t = o.rt0 + (o.rt1 - o.rt0) * i / Math.max(1, n - 1);
    rt[i] = t; pol[i] = o.pol || 1;
    const base = off[i];
    for (let j = 0; j < nPts; j++) {
      mz[base + j] = o.mzLo + j * o.spacing;
      inten[base + j] = raised ? o.base + o.noise * gauss(r) : o.noise * r();
    }
    for (const st of states) {
      const e = Math.exp(-0.5 * ((t - st.sp.rt) / st.sp.rtw) ** 2);
      if (e < 1e-4) continue;
      const j0 = Math.max(0, Math.floor((st.m - 5 * st.sd - o.mzLo) / o.spacing));
      const j1 = Math.min(nPts - 1, Math.ceil((st.m + 5 * st.sd - o.mzLo) / o.spacing));
      for (let j = j0; j <= j1; j++) {
        const x = mz[base + j];
        inten[base + j] += st.h * e * Math.exp(-0.5 * ((x - st.m) / st.sd) ** 2);
      }
    }
    if (raised) for (let j = 0; j < nPts; j++) if (inten[base + j] < 0) inten[base + j] = 0;
  }
  return { rt, pol, off, mz, inten, kind: o.kind || 'profile' };
}
function sum(a) { let s = 0; for (let i = 0; i < a.length; i++) s += a[i]; return s; }
function rowOf(map, y) {   // row index of value y on the map's axis
  const log = map.yscale === 'log';
  const Y = log ? Math.log(y) : y, Y0 = log ? Math.log(map.y0) : map.y0, Y1 = log ? Math.log(map.y1) : map.y1;
  return Math.floor((Y - Y0) / (Y1 - Y0) * map.ny);
}
function rowSums(map) {
  const out = new Float64Array(map.ny);
  for (let y = 0; y < map.ny; y++) for (let x = 0; x < map.nx; x++) out[y] += map.grid[y * map.nx + x];
  return out;
}

// ------------------------------------------------------------------ binning
test('m/z map: bin sums equal the in-range totals (centroids, fewer columns than scans)', () => {
  const r = rng(3), scans = [];
  for (let i = 0; i < 60; i++) {
    const m = [], y = [];
    let x = 100 + r() * 2;
    while (x < 1500) { m.push(x); y.push(1 + Math.round(r() * 1000)); x += 0.5 + r() * 20; }
    scans.push({ rt: i * 0.05, mz: m, y });
  }
  const st = storeOf(scans, 'centroid');
  // t0/t1 on midpoints between scans: scans 10..49 are inside
  const req = { kind: 'mz', polarity: 1, t0: 0.475, t1: 2.475, y0: 300, y1: 1200, nx: 17, ny: 123, yscale: 'linear' };
  let want = 0;
  for (let i = 10; i < 50; i++) scans[i].mz.forEach((m, k) => { if (m >= 300 && m < 1200) want += scans[i].y[k]; });
  const map = H.binMz(st, req);
  assert.equal(map.grid.length, 17 * 123);
  assert.ok(Math.abs(sum(map.grid) - want) / want < 1e-6, `sum ${sum(map.grid)} vs ${want}`);
  const mapLog = H.binMz(st, Object.assign({}, req, { yscale: 'log', nx: 40 }));
  assert.ok(Math.abs(sum(mapLog.grid) - want) / want < 1e-6, 'log axis keeps the totals');
  assert.equal(map.scans_used >= 40, true);
});

test('m/z map: profile points narrower than a cell keep the totals', () => {
  const st = profileRun({ nScans: 30, rt0: 0, rt1: 2.9, mzLo: 500, mzHi: 1500, spacing: 0.02, widthRel: 1e-4, noise: 10,
    species: [{ M: 12000, zlo: 9, zhi: 20, zc: 14, zw: 3, rt: 1.4, rtw: 0.3, height: 5000 }] });
  // scan times 0, 0.1, ..., 2.9; window from 0.45 to 2.45 holds scans 5..24
  let want = 0;
  for (let i = 5; i < 25; i++) for (let j = st.off[i]; j < st.off[i + 1]; j++) if (st.mz[j] >= 700 && st.mz[j] < 1300) want += st.inten[j];
  const map = H.binMz(st, { kind: 'mz', polarity: 1, t0: 0.45, t1: 2.45, y0: 700, y1: 1300, nx: 7, ny: 300 });
  assert.ok(Math.abs(sum(map.grid) - want) / want < 1e-5, `sum ${sum(map.grid)} vs ${want}`);
  const mx = H.binMz(st, { kind: 'mz', polarity: 1, t0: 0.45, t1: 2.45, y0: 700, y1: 1300, nx: 7, ny: 300, agg: 'max' });
  assert.ok(mx.max <= map.max && mx.max > 0, 'max aggregation is not larger than the sum');
});

test('log axis: cells are uniform in ln m/z, edges inclusive below and exclusive above', () => {
  const y0 = 200, y1 = 3200, ny = 40, l0 = Math.log(y0), d = (Math.log(y1) - l0) / ny;
  const m = [y0], y = [1];
  for (let k = 0; k < ny; k++) { m.push(Math.exp(l0 + (k + 0.5) * d)); y.push(10 + k); }
  m.push(y1); y.push(1000);
  const st = storeOf([{ rt: 1, mz: m, y }], 'centroid');
  const map = H.binMz(st, { kind: 'mz', t0: 0.5, t1: 1.5, y0, y1, nx: 1, ny, yscale: 'log' });
  for (let k = 0; k < ny; k++) assert.equal(map.grid[k], 10 + k + (k === 0 ? 1 : 0), 'row ' + k);
  assert.equal(sum(map.grid), sum(Float32Array.from(y)) - 1000, 'the point at y1 is outside');
  // an edge exactly at a cell boundary goes up
  const edge = Math.exp(l0 + 7 * d) * (1 + 1e-12);
  const st2 = storeOf([{ rt: 1, mz: [edge], y: [5] }], 'centroid');
  const m2 = H.binMz(st2, { kind: 'mz', t0: 0.5, t1: 1.5, y0, y1, nx: 1, ny, yscale: 'log' });
  assert.equal(m2.grid[7], 5);
});

test('no empty stripes when columns outnumber scans (time) or cells outnumber points (m/z)', () => {
  const st = profileRun({ nScans: 25, rt0: 0, rt1: 2.4, mzLo: 900, mzHi: 1100, spacing: 0.05, widthRel: 2e-4, noise: 50,
    species: [{ M: 9990, zlo: 10, zhi: 10, zc: 10, zw: 1, rt: 1.2, rtw: 5, height: 1e4 }] });
  const map = H.binMz(st, { kind: 'mz', polarity: 1, t0: 0, t1: 2.4, y0: 900, y1: 1100, nx: 1000, ny: 50 });
  for (let y = 0; y < map.ny; y++) for (let x = 0; x < map.nx; x++) assert.ok(map.grid[y * map.nx + x] > 0, `cell ${x},${y} empty`);
  // zoomed in on m/z far below the point spacing: the profile still fills every row
  const z = H.binMz(st, { kind: 'mz', polarity: 1, t0: 0.9, t1: 1.5, y0: 1000, y1: 1000.6, nx: 300, ny: 400 });
  let empty = 0;
  for (let y = 0; y < z.ny; y++) for (let x = 0; x < z.nx; x++) if (!(z.grid[y * z.nx + x] > 0)) empty++;
  assert.equal(empty, 0, 'no empty cells when zoomed in');
  // values stay those of the points (no thinning): the peak top is close to the point height
  const pk = H.binMz(st, { kind: 'mz', polarity: 1, t0: 1.15, t1: 1.25, y0: 1000.0, y1: 1001.4, nx: 4, ny: 400 });
  let top = 0;
  for (let i = st.off[12]; i < st.off[13]; i++) if (st.mz[i] > 1000 && st.mz[i] < 1001.4) top = Math.max(top, st.inten[i]);
  assert.ok(Math.abs(pk.max - top) / top < 0.05, `top ${pk.max} vs ${top}`);
});

test('polarity filter and the time a scan stands for', () => {
  const scans = [];
  for (let i = 0; i < 40; i++) scans.push({ rt: i * 0.02, pol: i % 2 ? -1 : 1, mz: [500 + (i % 2)], y: [i % 2 ? 7 : 3] });
  const st = storeOf(scans, 'centroid');
  const pos = H.binMz(st, { kind: 'mz', polarity: 1, t0: 0, t1: 0.78, y0: 499, y1: 502, nx: 39, ny: 3 });
  const neg = H.binMz(st, { kind: 'mz', polarity: -1, t0: 0, t1: 0.78, y0: 499, y1: 502, nx: 39, ny: 3 });
  assert.equal(pos.grid.slice(2 * 39).every((v) => v === 0), true, 'no negative-mode point in the positive map');
  assert.ok(pos.grid.slice(39, 78).every((v) => v > 0), 'positive scans fill their row with no gaps');
  assert.ok(neg.grid.slice(2 * 39).filter((v) => v > 0).length >= 37, 'negative scans fill theirs');
  assert.equal(pos.scans_used, 20);
});

// ------------------------------------------------------------------ neutral map
function neutralSeries(extra) {
  return profileRun(Object.assign({ nScans: 40, rt0: 0, rt1: 3.9, mzLo: 400, mzHi: 3000, spacing: 0.02, widthRel: 1e-4, noise: 30,
    species: [
      { M: 10000, zlo: 5, zhi: 15, zc: 9, zw: 3, rt: 1.5, rtw: 0.35, height: 8000 },
      { M: 25000, zlo: 15, zhi: 35, zc: 24, zw: 5, rt: 2.4, rtw: 0.35, height: 6000 }],
    seed: 11 }, extra || {}));
}
const NEUTRAL = neutralSeries();

function checkSeries(map, label) {
  const rows = rowSums(map);
  for (const M of [10000, 25000]) {
    const r0 = rowOf(map, M);
    let best = -1, bv = -1;
    for (let y = r0 - 8; y <= r0 + 8; y++) if (y >= 0 && y < map.ny && rows[y] > bv) { bv = rows[y]; best = y; }
    assert.ok(Math.abs(best - r0) <= 1, `${label}: ${M} Da lands at row ${best}, expected ${r0}`);
    for (const f of [0.5, 2]) {
      const rh = rowOf(map, M * f);
      if (rh < 0 || rh >= map.ny) continue;
      let h = 0;
      for (let y = rh - 1; y <= rh + 1; y++) if (y >= 0 && y < map.ny) h = Math.max(h, rows[y]);
      assert.ok(h <= 0.1 * bv, `${label}: ${M * f} Da (${f} x M) at ${(h / bv * 100).toFixed(1)} % of the true peak`);
    }
  }
}
test('neutral map: multiply charged series land at M, nothing at M/2 or 2M (log axis)', () => {
  const map = H.binNeutral(NEUTRAL, { kind: 'neutral', polarity: 1, y0: 2000, y1: 60000, nx: 200, ny: 600, yscale: 'log', zmin: 2, zmax: 40 });
  assert.equal(map.kind, 'neutral');
  assert.ok(map.max > 0 && map.assigned_bins > 0);
  checkSeries(map, 'log');
});
test('neutral map: the same on a linear mass axis, with columns summing several scans', () => {
  const map = H.binNeutral(NEUTRAL, { kind: 'neutral', polarity: 1, y0: 2000, y1: 60000, nx: 13, ny: 1500, yscale: 'linear', zmin: 2, zmax: 40 });
  checkSeries(map, 'linear');
  assert.ok(map.groups <= 13);
});
test('neutral map: the apex column shows each species at its own time', () => {
  const map = H.binNeutral(NEUTRAL, { kind: 'neutral', polarity: 1, t0: 0, t1: 3.9, y0: 5000, y1: 40000, nx: 39, ny: 400, yscale: 'log', zmin: 2, zmax: 40 });
  const colOf = (t) => Math.min(map.nx - 1, Math.floor((t - map.t0) / (map.t1 - map.t0) * map.nx));
  const at = (t, M) => { const c = colOf(t), r = rowOf(map, M); let v = 0; for (let y = r - 1; y <= r + 1; y++) v = Math.max(v, map.grid[y * map.nx + c]); return v; };
  assert.ok(at(1.5, 10000) > 20 * at(1.5, 25000) || at(1.5, 25000) === 0, '10 kDa dominates at 1.5 min');
  assert.ok(at(2.4, 25000) > 5 * at(0.2, 25000), '25 kDa at its apex');
});
test('neutral map: negative mode uses the negative carrier', () => {
  const st = neutralSeries({ pol: -1, nScans: 12, species: [{ M: 10000, zlo: 5, zhi: 15, zc: 9, zw: 3, rt: 1.5, rtw: 3, height: 8000 }] });
  const map = H.binNeutral(st, { kind: 'neutral', polarity: -1, y0: 3000, y1: 30000, nx: 12, ny: 500, yscale: 'log', zmin: 2, zmax: 30 });
  assert.ok(Math.abs(map.carrier + PROTON) < 1e-12);
  const rows = rowSums(map);
  let best = 0;
  for (let y = 0; y < map.ny; y++) if (rows[y] > rows[best]) best = y;
  assert.ok(Math.abs(best - rowOf(map, 10000)) <= 1, `row ${best} vs ${rowOf(map, 10000)}`);
});

// A raised, noisy baseline: the background between the states of a z series is read at 2z + 1,
// 2z + 3 ... as a comb of the doubled mass, which drew a 2M ghost at 27-51 % of the true peak before
// the profile baseline was taken out (blocks of 256 grid bins, see takeOutBaseline).
function ghostRatios(st, label) {
  const map = H.binNeutral(st, { kind: 'neutral', polarity: 1, t0: -0.05, t1: 3.95, y0: 2000, y1: 60000, nx: 40, ny: 600, yscale: 'log', zmin: 3, zmax: 80 });
  const out = [];
  for (const [M, t] of [[10000, 1.5], [25000, 2.4]]) {
    const c = Math.floor((t - map.t0) / (map.t1 - map.t0) * map.nx);
    const at = (m) => { const r = rowOf(map, m); let v = 0; for (let y = r - 1; y <= r + 1; y++) v = Math.max(v, map.grid[y * map.nx + c]); return v; };
    const peak = at(M);
    assert.ok(peak > 0, `${label}: ${M} Da drawn`);
    out.push({ M, half: at(M / 2) / peak, double: at(2 * M) / peak });
  }
  return { map, out };
}
test('raised noisy baseline: no 2M ghost and no M/2 ghost (profile baseline taken out)', () => {
  const species = [
    { M: 10000, zlo: 5, zhi: 15, zc: 9, zw: 3, rt: 1.5, rtw: 0.35, height: 3000 },
    { M: 25000, zlo: 15, zhi: 35, zc: 24, zw: 5, rt: 2.4, rtw: 0.35, height: 2000 }];
  const lines = [];
  for (const [label, base, noise, limit] of [['baseline 200, noise sd 100', 200, 100, 0.06], ['baseline 500, noise sd 400', 500, 400, 0.12]]) {
    const st = profileRun({ nScans: 40, rt0: 0, rt1: 3.9, mzLo: 400, mzHi: 3000, spacing: 0.02, widthRel: 1e-4, base, noise, species, seed: 5 });
    const { map, out } = ghostRatios(st, label);
    assert.ok(map.baseline_groups > 0, `${label}: baseline taken out`);
    for (const o of out) {
      lines.push(`${label}: ${o.M} Da  2M ${(o.double * 100).toFixed(1)} %  M/2 ${(o.half * 100).toFixed(1)} %`);
      assert.ok(o.double <= limit, `${label}: 2M of ${o.M} Da at ${(o.double * 100).toFixed(1)} % of the true peak`);
      assert.ok(o.half <= limit, `${label}: M/2 of ${o.M} Da at ${(o.half * 100).toFixed(1)} % of the true peak`);
    }
  }
  console.log('     ' + lines.join('\n     '));
  // centroid data keep their points as they are (no baseline step)
  const cen = H.binNeutral(NEUTRAL, { kind: 'neutral', polarity: 1, y0: 2000, y1: 60000, nx: 20, ny: 300, yscale: 'log', zmin: 2, zmax: 40 });
  assert.ok(cen.baseline_groups >= 0);
  const asCentroid = Object.assign({}, NEUTRAL, { kind: 'centroid' });
  const c2 = H.binNeutral(asCentroid, { kind: 'neutral', polarity: 1, y0: 2000, y1: 60000, nx: 20, ny: 300, yscale: 'log', zmin: 2, zmax: 40 });
  assert.equal(c2.baseline_groups, 0, 'no baseline step on centroids');
});

test('z = 1: zmax 1 maps every peak to m/z - carrier; zmin 1 with singleCharge maps lone peaks as z = 1', () => {
  // centroids: a lone ion at 438.307 (M 437.3) and a z = 5..9 series of M 6000
  const scans = [], r = rng(17);
  for (let i = 0; i < 6; i++) {
    const m = [438.30727646688], y = [1000];
    for (let z = 5; z <= 9; z++) { m.push(6000 / z + PROTON); y.push(2000); }
    for (let k = 0; k < 200; k++) { m.push(300 + k * 7.31 + r()); y.push(1 + 4 * r()); }
    const idx = m.map((v, k) => k).sort((a, b) => m[a] - m[b]);
    scans.push({ rt: i * 0.1, mz: idx.map((k) => m[k]), y: idx.map((k) => y[k]) });
  }
  const st = storeOf(scans, 'centroid');
  const z1 = H.binNeutral(st, { kind: 'neutral', polarity: 1, y0: 100, y1: 10000, nx: 6, ny: 400, yscale: 'log', zmin: 1, zmax: 1 });
  const r500 = rowOf(z1, 437.3);
  assert.ok(rowSums(z1)[r500] >= 6000 - 1e-6, 'the lone ion sits at 437.3 Da');
  assert.ok(rowSums(z1)[rowOf(z1, 6000 / 7)] > 0, 'z = 1 reads the series states as their own masses');
  const withSingle = H.binNeutral(st, { kind: 'neutral', polarity: 1, y0: 100, y1: 10000, nx: 6, ny: 400, yscale: 'log', zmin: 1, zmax: 12, singleCharge: true });
  const without = H.binNeutral(st, { kind: 'neutral', polarity: 1, y0: 100, y1: 10000, nx: 6, ny: 400, yscale: 'log', zmin: 1, zmax: 12, singleCharge: false });
  assert.ok(rowSums(withSingle)[rowOf(withSingle, 437.3)] > 0, 'singleCharge: the lone ion at 437.3 Da');
  assert.equal(rowSums(without)[rowOf(without, 437.3)], 0, 'without singleCharge the lone ion is not drawn');
  for (const m of [withSingle, without]) {
    const rows = rowSums(m), r = rowOf(m, 6000);
    assert.ok(Math.max(rows[r - 1], rows[r], rows[r + 1]) >= 5 * 6 * 2000 * 0.99, 'the series still lands at 6000 Da');
  }
});

test('exclude windows drop their points (m/z and neutral maps)', () => {
  const st = NEUTRAL;
  const base = { kind: 'mz', polarity: 1, t0: 0, t1: 3.9, y0: 400, y1: 3000, nx: 40, ny: 520 };
  const all = H.binMz(st, base);
  const ex = [{ lo: 1000, hi: 1010 }, { lo: 1005, hi: 1020 }, { lo: 2500, hi: 2510.5 }];
  const cut = H.binMz(st, Object.assign({ exclude: ex }, base));
  let gone = 0;
  for (let i = 0; i < st.mz.length; i++) {
    const m = st.mz[i];
    if ((m >= 1000 && m <= 1020) || (m >= 2500 && m <= 2510.5)) gone += st.inten[i];
  }
  assert.ok(Math.abs(sum(all.grid) - sum(cut.grid) - gone) / gone < 0.02, `removed ${sum(all.grid) - sum(cut.grid)} vs ${gone}`);
  const r = rowOf(cut, 1010);
  assert.equal(cut.grid.slice(r * cut.nx, (r + 1) * cut.nx).every((v) => v === 0), true, 'the window row is empty');
  assert.equal(cut.excluded_windows, 2, 'overlapping windows merged');
  const n0 = H.binNeutral(st, { kind: 'neutral', polarity: 1, y0: 2000, y1: 60000, nx: 40, ny: 300, yscale: 'log', zmin: 2, zmax: 40 });
  const n1 = H.binNeutral(st, { kind: 'neutral', polarity: 1, y0: 2000, y1: 60000, nx: 40, ny: 300, yscale: 'log', zmin: 2, zmax: 40, exclude: [{ lo: 400, hi: 3000 }] });
  assert.ok(n0.max > 0);
  assert.equal(n1.max, 0, 'everything excluded: nothing drawn');
});

// ------------------------------------------------------------------ statistics and colours
test('percentiles over the non-zero cells', () => {
  const g = new Float32Array(1000);
  for (let i = 0; i < 101; i++) g[i * 7] = i;          // 0 stays out (not > 0): values 1..100
  const [p0, p50, p100] = H.percentiles(g, [0, 50, 100]);
  assert.equal(p0, 1); assert.equal(p100, 100);
  assert.ok(Math.abs(p50 - 50.5) < 1e-9);
  const big = new Float32Array(1200000);
  for (let i = 0; i < big.length; i++) big[i] = (i % 1000) + 1;
  const [q50, q995] = H.percentiles(big, [50, 99.5]);
  assert.ok(Math.abs(q50 - 500) < 5 && Math.abs(q995 - 995) < 5, `sampled ${q50} ${q995}`);
  assert.deepEqual(H.percentiles(new Float32Array(10), [50]), [0]);
  const map = H.binMz(NEUTRAL, { kind: 'mz', polarity: 1, nx: 50, ny: 80 });
  assert.ok(map.p50 > 0 && map.p50 <= map.p75 && map.p75 <= map.p90 && map.p90 <= map.p99 && map.p99 <= map.p995 && map.p995 <= map.max);
  const nm = H.binNeutral(NEUTRAL, { kind: 'neutral', polarity: 1, y0: 2000, y1: 60000, nx: 40, ny: 300, yscale: 'log', zmin: 2, zmax: 40 });
  assert.ok(nm.p50 <= nm.p75 && nm.p75 <= nm.p90 && nm.p90 <= nm.p99, 'neutral map carries p75 and p90 (the auto floor)');
});

test('colorize: floor transparent, ceiling full colour, monotone between (linear, log, sqrt)', () => {
  const nx = 6, ny = 2;
  const g = Float32Array.from([0, 1, 2, 10, 100, 1000, /* row 1 (top) */ 5, 5, 5, 5, 5, 2000]);
  for (const scale of ['linear', 'log', 'sqrt']) {
    for (const theme of ['light', 'dark']) {
      const img = H.colorize(g, nx, ny, { scale, floor: 2, ceiling: 100, ramp: 'gray', theme });
      const px = (x, yTop) => Array.from(img.slice((yTop * nx + x) * 4, (yTop * nx + x) * 4 + 4));
      // row 0 of the image is the top: grid row 1
      assert.deepEqual(px(0, 0)[3], 255, 'top row is the highest grid row');
      assert.equal(px(0, 1)[3], 0, `${scale}: 0 transparent`);
      assert.equal(px(1, 1)[3], 0, `${scale}: below floor transparent`);
      assert.equal(px(2, 1)[3], 0, `${scale}: at floor transparent`);
      const stops = H.rampStops({ ramp: 'gray', theme });
      const far = stops[stops.length - 1].match(/[0-9a-f]{2}/gi).map((h) => parseInt(h, 16));
      assert.deepEqual(px(4, 1).slice(0, 3), far, `${scale}: at ceiling full colour`);
      assert.deepEqual(px(5, 1).slice(0, 3), far, `${scale}: above ceiling full colour`);
      assert.deepEqual(px(5, 0).slice(0, 3), far);
      const lum = (p) => p[0] + p[1] + p[2];
      const a = lum(px(0, 0)), b = lum(px(3, 1)), c = lum(px(4, 1));
      if (theme === 'light') assert.ok(a > b && b > c, `${scale}/${theme}: darker with intensity ${a} ${b} ${c}`);
      else assert.ok(a < b && b < c, `${scale}/${theme}: brighter with intensity ${a} ${b} ${c}`);
    }
  }
  // the three scales place 10 differently between 2 and 100
  const mid = (scale) => H.scalePos(10, 2, 100, scale);
  assert.ok(mid('log') > mid('sqrt') && mid('sqrt') > mid('linear'));
  const blue = H.colorize(Float32Array.from([50]), 1, 1, { scale: 'linear', floor: 0, ceiling: 100, ramp: 'blue' });
  assert.ok(blue[2] > blue[0], 'blue ramp is blue');
});

test('multi-hue ramps 蓝绿黄 (viridis) and 黑红黄 (inferno): lightness rises, same stops in both themes', () => {
  assert.deepEqual(H.RAMP_NAMES, ['gray', 'blue', 'viridis', 'inferno']);
  for (const ramp of ['viridis', 'inferno']) {
    assert.equal(H.isMultiHue(ramp), true);
    const light = H.rampStops({ ramp, theme: 'light' }), dark = H.rampStops({ ramp, theme: 'dark' });
    assert.deepEqual(light, dark, `${ramp}: one ramp for both themes`);
    const L = light.map((c) => H.oklab(c)[0]);
    for (let i = 1; i < L.length; i++) assert.ok(L[i] > L[i - 1], `${ramp}: OKLab L rises at stop ${i} (${L[i - 1].toFixed(3)} -> ${L[i].toFixed(3)})`);
    const g = Float32Array.from([0, 1, 50, 100, 400]);
    for (const theme of ['light', 'dark']) {
      const img = H.colorize(g, 5, 1, { scale: 'linear', floor: 1, ceiling: 100, ramp, theme });
      assert.equal(img[3], 0); assert.equal(img[7], 0, `${ramp}: at floor transparent`);
      const far = light[light.length - 1].match(/[0-9a-f]{2}/gi).map((h) => parseInt(h, 16));
      assert.deepEqual(Array.from(img.slice(12, 15)), far, `${ramp}: ceiling is the last stop`);
      assert.deepEqual(Array.from(img.slice(16, 19)), far, `${ramp}: above the ceiling stays the last stop`);
      assert.equal(img[11], 255);
    }
  }
  assert.equal(H.isMultiHue('gray'), false); assert.equal(H.isMultiHue('blue'), false);
});

test('species colours: 20 fixed hues per theme, bands, minimum ΔE, deterministic extension', () => {
  const hue = (hex) => { const [L, a, b] = H.oklab(hex); return { L, C: Math.hypot(a, b), h: (Math.atan2(b, a) * 180 / Math.PI + 360) % 360 }; };
  const c = H.speciesColors(60);
  assert.equal(c.light.length, 60); assert.equal(c.dark.length, 60);
  assert.deepEqual(c.light.slice(0, 20), H.SPECIES_LIGHT); assert.deepEqual(c.dark.slice(0, 20), H.SPECIES_DARK);
  assert.deepEqual(H.speciesColors(60), c, 'same colours on every call');
  assert.deepEqual(H.speciesColors(30).light, c.light.slice(0, 30), 'a longer list extends a shorter one');
  const bands = { light: [0.45, 0.70, 0.12], dark: [0.62, 0.85, 0.10] };
  let maxHue = 0;
  for (let i = 0; i < 60; i++) {
    for (const t of ['light', 'dark']) {
      const v = hue(c[t][i]), [L0, L1, C0] = bands[t];
      assert.ok(v.L >= L0 - 0.002 && v.L <= L1 + 0.002, `${t}[${i}] ${c[t][i]}: L ${v.L.toFixed(3)} outside ${L0}-${L1}`);
      assert.ok(v.C >= C0 - 0.002, `${t}[${i}] ${c[t][i]}: chroma ${v.C.toFixed(3)} below ${C0}`);
    }
    const a = hue(c.light[i]).h, b = hue(c.dark[i]).h;
    let d = Math.abs(a - b); d = Math.min(d, 360 - d);
    maxHue = Math.max(maxHue, d);
  }
  assert.ok(maxHue <= 3, `index i has the same hue in both themes (largest difference ${maxHue.toFixed(1)}°)`);
  assert.equal(new Set(c.light).size, 60); assert.equal(new Set(c.dark).size, 60);
  const st = H.speciesStats(60);
  for (const t of ['light', 'dark']) {
    console.log(`     ${t}: min ΔE first 12 ${st[t].min12.toFixed(1)}, first 20 ${st[t].min20.toFixed(1)}, first 60 ${st[t].min60.toFixed(1)}; L ${st[t].L[0].toFixed(3)}-${st[t].L[1].toFixed(3)}, chroma >= ${st[t].chromaMin.toFixed(3)}`);
    assert.ok(st[t].min12 >= 15, `${t}: first 12 min ΔE ${st[t].min12.toFixed(1)} < 15`);
    assert.ok(st[t].min20 >= 10, `${t}: first 20 min ΔE ${st[t].min20.toFixed(1)} < 10`);
    assert.ok(st[t].min60 >= 5, `${t}: first 60 min ΔE ${st[t].min60.toFixed(1)} < 5`);
  }
  assert.ok(Math.abs(H.deltaE('#000000', '#ffffff') - 100) < 0.01, 'ΔE is OKLab distance x 100');
  const m = H.minDeltaE(['#ff0000', '#00ff00', '#ff0001'], 3);
  assert.ok(m.de < 1 && m.i === 0 && m.j === 2);
  const big = H.speciesColors(200);
  assert.equal(new Set(big.light).size, 200, '200 species: 200 colours');
});

test('handle dispatches on kind and echoes the request id', () => {
  const m1 = H.handle(NEUTRAL, { kind: 'mz', id: 41, nx: 10, ny: 10 });
  const m2 = H.handle(NEUTRAL, { kind: 'neutral', id: 42, nx: 10, ny: 10, zmin: 2, zmax: 40 });
  assert.equal(m1.kind, 'mz'); assert.equal(m1.id, 41);
  assert.equal(m2.kind, 'neutral'); assert.equal(m2.id, 42);
  assert.ok(m1.grid instanceof Float32Array);
  const empty = H.handle(NEUTRAL, { kind: 'mz', polarity: -1, nx: 10, ny: 10 });
  assert.equal(empty.scans_used, 0); assert.equal(empty.max, 0);
  assert.throws(() => H.handle(null, { kind: 'mz' }));
});

// ------------------------------------------------------------------ timings
if (!process.env.HEATMAP_SKIP_TIMING) {
  test('timings on a 10^7-point store', () => {
    const t0 = Date.now();
    const big = profileRun({ nScans: 1000, rt0: 0, rt1: 20, mzLo: 500, mzHi: 3000, spacing: 0.25, widthRel: 2e-4, noise: 40, kind: 'profile',
      species: [
        { M: 15000, zlo: 8, zhi: 25, zc: 15, zw: 4, rt: 6, rtw: 0.3, height: 5000 },
        { M: 28000, zlo: 15, zhi: 45, zc: 28, zw: 6, rt: 11, rtw: 0.4, height: 4000 },
        { M: 7000, zlo: 4, zhi: 12, zc: 7, zw: 2, rt: 15, rtw: 0.3, height: 3000 }], seed: 5 });
    const N = big.mz.length;
    console.log(`     store: ${N} points, ${big.rt.length} scans (made in ${Date.now() - t0} ms)`);
    const res = {};
    for (const [label, req, target] of [
      ['m/z map 1000 x 600, whole run', { kind: 'mz', polarity: 1, nx: 1000, ny: 600, yscale: 'linear' }, 1000],
      ['m/z map 1000 x 600, log axis', { kind: 'mz', polarity: 1, nx: 1000, ny: 600, yscale: 'log' }, 1000],
      ['neutral map 800 x 500, whole run (zmax 60)', { kind: 'neutral', polarity: 1, nx: 800, ny: 500, yscale: 'log', zmin: 2, zmax: 60, y0: 2000, y1: 100000 }, 5000],
      ['neutral map 800 x 500, whole run (zmax 80)', { kind: 'neutral', polarity: 1, nx: 800, ny: 500, yscale: 'linear', zmin: 3, zmax: 80, y0: 2000, y1: 200000 }, 5000],
      ['neutral map 800 x 500, 2 min window', { kind: 'neutral', polarity: 1, nx: 800, ny: 500, yscale: 'log', zmin: 2, zmax: 60, t0: 5, t1: 7, y0: 2000, y1: 100000 }, 5000]]) {
      H.handle(big, Object.assign({}, req, { nx: 50, ny: 50 }));   // warm up
      const s = Date.now();
      const m = H.handle(big, req);
      const ms = Date.now() - s;
      res[label] = ms;
      console.log(`     ${label}: ${ms} ms (target < ${target} ms)${m.coarsened ? `, coarsened: step ${m.step.toExponential(2)}, ${m.groups} time groups` : m.step ? `, step ${m.step.toExponential(2)}, ${m.groups} time groups` : ''}`);
    }
    const nm = H.handle(big, { kind: 'neutral', polarity: 1, nx: 800, ny: 500, yscale: 'log', zmin: 2, zmax: 60, y0: 2000, y1: 100000 });
    const rows = rowSums(nm);
    for (const M of [7000, 15000, 28000]) {
      const r = rowOf(nm, M);
      let best = r;
      for (let y = r - 6; y <= r + 6; y++) if (rows[y] > rows[best]) best = y;
      assert.ok(Math.abs(best - r) <= 1, `${M} Da at row ${best} vs ${r} on the big store`);
    }
  });
}

console.log(`\n${passed} passed, ${failed} failed`);
if (failed) process.exit(1);
