// Tests of the comparison of several results (web/app/src/compare_core.js) in plain Node:
//
//   node web/app/tests/compare_core.test.mjs
//
// Made-up species lists only; the page's use of it is tested in ui.spec.mjs.

import assert from 'node:assert/strict';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const C = require(path.join(HERE, '..', 'src', 'compare_core.js'));

let failed = 0, passed = 0;
function test(name, fn) {
  try { fn(); passed++; console.log('ok   ' + name); }
  catch (e) { failed++; console.log('FAIL ' + name + '\n     ' + (e && e.stack || e).toString().split('\n').slice(0, 8).join('\n     ')); }
}

const sp = (id, mass, rt, pct, extra = {}) => ({
  id, name: 'S' + id, mass, mass_type: 'average', mass_mono: null, mass_average: mass, polarity: -1,
  rt, rt_start: rt - 0.1, rt_end: rt + 0.1, pct, ...extra,
});
const set = (name, species, settings = {}) => ({ name, species, settings });

test('settingsMap flattens the method file and adds the run switches', () => {
  const yaml = [
    'lcmsdeconv_version: 0.1.3',
    'name: iprp_neg_oligo',
    'instrument:',
    '  kind: tof',
    '  resolution: 30000.0',
    'deconvolution:',
    '  mass_range:',
    '  - 1000.0',
    '  - 60000.0',
    '  charges: [2, 30]',
    '  adducts: []',
    '  nested:',
    '    deep: "x y"   # a comment',
    'linking:',
    '  insource_candidates: true',
    'regions:',
    '  tic_exclude:',
    '  - mz: 922.0098',
    '    tol_ppm: 10',
    '    name: ref',
    '  - mz: 1221.99',
    '    tol_ppm: 10',
    '  x: 1',
    'integration:',
    '  tic:',
    '    timed_events:',
    '    - time: 1.0',
    '      event: integrator_off',
    '    peak_width: 0.2',
    '  uv:',
    '    timed_events: []',
  ].join('\n');
  const m = C.settingsMap(yaml, { merge_adduct_forms: true, split_isobaric_forms: null, rt_window: [1, 5] });
  assert.equal(m['name'], 'iprp_neg_oligo');
  assert.equal(m['instrument.kind'], 'tof');
  assert.equal(m['instrument.resolution'], '30000');
  assert.equal(m['deconvolution.mass_range'], '[1000, 60000]');
  assert.equal(m['deconvolution.charges'], '[2, 30]');
  assert.equal(m['deconvolution.adducts'], '[]');
  assert.equal(m['deconvolution.nested.deep'], 'x y');
  assert.equal(m['linking.insource_candidates'], 'true');
  assert.equal(m['regions.tic_exclude'], '[{mz: 922.0098, tol_ppm: 10, name: ref}, {mz: 1221.99, tol_ppm: 10}]');
  assert.equal(m['regions.x'], '1');
  assert.equal(m['integration.tic.timed_events'], '[{time: 1, event: integrator_off}]');
  assert.equal(m['integration.tic.peak_width'], '0.2');
  assert.equal(m['integration.uv.timed_events'], '[]');
  assert.ok(!Object.keys(m).some((k) => /tic_exclude\.|timed_events\./.test(k)), Object.keys(m).join(' '));
  assert.equal(m['cli.merge_adduct_forms'], 'true');
  assert.equal(m['cli.rt_window'], '[1, 5]');
  assert.ok(!('cli.split_isobaric_forms' in m));
  // the run's changed settings on top, written as the method text writes them
  const o = C.settingsMap('linking:\n  insource_min_ratio: 5.0\n  x: 2.0e-05\n', { overrides: { 'linking.insource_min_ratio': 3, 'a.b': [1, 2.5] }, mergeAdductForms: false });
  assert.equal(o['linking.insource_min_ratio'], '3');
  assert.equal(o['linking.x'], '0.00002');
  assert.equal(o['a.b'], '[1, 2.5]');
  assert.equal(o['cli.merge_adduct_forms'], 'false');
  assert.equal(C.settingsMap('a:\n  b: 3\n')['a.b'], C.settingsMap('a:\n  b: 3.0\n')['a.b']);
  assert.ok(!('instrument' in m) && !('deconvolution' in m) && !('deconvolution.nested' in m));
});

test('settingsDiff lists the keys that differ, a missing key included', () => {
  const a = set('A', [], { 'name': 'm', 'linking.x': '1', 'lcmsdeconv_version': '0.1.3', 'k': 'same' });
  const b = set('B', [], { 'name': 'm', 'linking.x': '2', 'lcmsdeconv_version': '0.1.4', 'k': 'same', 'new': 'v' });
  const c = set('C', [], { 'name': 'm', 'linking.x': '1', 'k': 'same' });
  assert.deepEqual(C.settingsDiff([a, b, c]), [
    { key: 'linking.x', values: ['1', '2', '1'] },
    { key: 'new', values: [null, 'v', null] },
  ]);
  assert.deepEqual(C.settingsDiff([a, c]), []);
});

test('match: shared, only in some, mass and amount differences against the reference', () => {
  const A = set('A', [sp(0, 7000, 5.0, 80), sp(1, 6695, 4.9, 10), sp(2, 3000, 2.0, 10)]);
  const B = set('B', [sp(5, 7000.1, 5.01, 70), sp(6, 6695.05, 4.92, 20), sp(7, 4000, 3.0, 10)]);
  const Cc = set('C', [sp(9, 7000.05, 5.0, 75), sp(8, 3000.02, 2.05, 25)]);
  const r = C.match([A, B, Cc]);
  assert.equal(r.groups.length, 4);
  const byMass = Object.fromEntries(r.groups.map((g) => [Math.round(g.mass), g]));
  assert.deepEqual(byMass[7000].members.map((m) => m && m.id), [0, 5, 9]);
  assert.equal(byMass[7000].present, 3);
  assert.ok(Math.abs(byMass[7000].dmass_ppm[1] - 1e6 * 0.1 / 7000) < 1e-9);
  assert.ok(Math.abs(byMass[7000].dpct[1] - -10) < 1e-12);
  assert.equal(byMass[7000].pct_range, 10);
  assert.deepEqual(byMass[6695].members.map((m) => m && m.id), [1, 6, null]);
  // a set without the species counts as 0 % for the range
  assert.equal(byMass[6695].pct_range, 20);
  assert.deepEqual(byMass[3000].members.map((m) => m && m.id), [2, null, 8]);
  assert.deepEqual(byMass[4000].members.map((m) => m && m.id), [null, 7, null]);
  assert.equal(byMass[4000].ref, 1, 'the first set with the species where the reference lacks it');
  assert.deepEqual(r.sets, [{ n: 3, shared: 1, only: 0 }, { n: 3, shared: 1, only: 1 }, { n: 2, shared: 1, only: 0 }]);
  assert.deepEqual(r.overlap, [[3, 2, 2], [2, 3, 1], [2, 1, 2]]);
  // the reference set changes the differences
  const r2 = C.match([A, B, Cc], { ref: 1 });
  const g = r2.groups.find((x) => Math.round(x.mass) === 7000);
  assert.equal(g.ref, 1);
  assert.ok(Math.abs(g.dpct[0] - 10) < 1e-12);
});

test('match: tolerances, polarity and elution keep species apart', () => {
  const A = set('A', [sp(0, 7000, 5.0, 50), sp(1, 9000, 5.0, 50)]);
  const B = set('B', [sp(0, 7000.5, 5.0, 50), sp(1, 9000, 8.0, 50, { rt_start: 7.9, rt_end: 8.1 })]);
  let r = C.match([A, B]);
  assert.equal(r.groups.length, 4, '0.5 Da at 7000 Da is beyond 30 ppm; 3 min apart is another species');
  r = C.match([A, B], { ppm: 100 });
  assert.equal(r.groups.length, 3);
  const P = set('P', [sp(0, 7000, 5.0, 50, { polarity: 1 })]);
  assert.equal(C.match([A, P]).groups.length, 3);
  // an apex within the other's bounds is the same species even beyond the RT tolerance
  const W = set('W', [sp(3, 9000, 5.6, 50, { rt_start: 4.5, rt_end: 6.0 })]);
  assert.equal(C.match([A, W]).groups.filter((g) => g.present === 2).length, 1);
});

test('match: one species of a set per group, the closest pair first', () => {
  const A = set('A', [sp(0, 7000, 5.0, 50)]);
  const B = set('B', [sp(1, 7000.15, 5.0, 25), sp(2, 7000.02, 5.0, 25)]);
  const r = C.match([A, B]);
  assert.equal(r.groups.length, 2);
  const shared = r.groups.find((g) => g.present === 2);
  assert.equal(shared.members[1].id, 2);
  // a third set must fit every member of the group
  const Cc = set('C', [sp(4, 7000.22, 5.0, 50)]);
  const r3 = C.match([A, B, Cc]);
  const g3 = r3.groups.find((g) => g.members[0] && g.members[0].id === 0);
  assert.equal(g3.members[2], null, '7000.22 is within 30 ppm of 7000.02 but not of 7000');
});

test('monoisotopic masses are compared where both have one', () => {
  const a = sp(0, 7000, 5, 50, { mass_type: 'mono', mass_mono: 6996.0, mass_average: 7000 });
  const b = sp(1, 7003, 5, 50, { mass_type: 'average', mass_mono: 6996.05, mass_average: 7000.8 });
  const r = C.match([set('A', [a]), set('B', [b])]);
  assert.equal(r.groups.length, 1);
  assert.ok(Math.abs(r.groups[0].dmass_da[1] - 0.05) < 1e-9);
});

test('snapshot keeps the table species, leaves out forms, takes the highest judgement level', () => {
  const bundle = {
    method: { name: 'm', yaml: 'name: m\nlinking:\n  insource_candidates: true\n' },
    cli: { merge_adduct_forms: null },
    software: { lcmsdeconv: '0.1.3' },
    run: { name: 'run', file: 'run.mzML' },
    species_order: [2, 0, 1, 3],
    species: {
      0: { id: 0, name: ' main ', mass: 7000, mass_type: 'average', mass_average: 7000, mass_mono: null, polarity: -1,
           rt_apex: 5, rt_start: 4.8, rt_end: 5.2, percent: 80, area: 1, area_all_forms: 2, in_table: true,
           charges_listed: [3, 4, 5, 6], judgements: [{ level: 'info' }, { level: 'warn' }], adduct_form_of: null },
      1: { id: 1, name: '+Na', mass: 7022, polarity: -1, in_table: true, adduct_form_of: 0, judgements: [] },
      2: { id: 2, name: '', mass: 6695, polarity: -1, rt_apex: 4.9, percent: null, percent_base: 12, in_table: true,
           charges_listed: [4, 7], judgements: [] },
      3: { id: 3, name: 'x', mass: 100, polarity: -1, in_table: false },
    },
  };
  const s = C.snapshot(bundle, { name: 'first', verdicts: { 0: 'confirmed' } });
  assert.equal(s.schema, C.SCHEMA);
  assert.equal(s.name, 'first');
  assert.deepEqual(s.species.map((x) => x.id), [2, 0]);
  assert.equal(s.species[1].name, 'main');
  assert.equal(s.species[1].charges, '3–6');
  assert.equal(s.species[0].charges, '4, 7');
  assert.equal(s.species[1].level, 'warn');
  assert.equal(s.species[0].pct, 12);
  assert.equal(s.species[1].verdict, 'confirmed');
  assert.equal(s.settings['linking.insource_candidates'], 'true');
  assert.equal(s.software, '0.1.3');
  assert.deepEqual(s.run, { name: 'run', file: 'run.mzML', fingerprint: null });
});

test('csvRows: a header and a row per group, empty cells where a set lacks the species', () => {
  const A = set('A', [sp(0, 7000, 5.0, 80)]);
  const B = set('B', [sp(5, 7000.1, 5.0, 70), sp(6, 4000, 3, 30)]);
  const r = C.match([A, B]);
  const rows = C.csvRows([A, B], r, ['A', 'B']);
  assert.equal(rows.length, 3);
  assert.equal(rows[0].length, 7 + 2 * 6);
  assert.equal(rows[0][7], 'A 物种编号');
  const lone = rows.find((x) => x[2] === 4000);
  assert.deepEqual(lone.slice(7, 13), ['', '', '', '', '', '']);
  assert.equal(lone[6], '1/2');
});

console.log(`\n${passed} passed, ${failed} failed`);
if (failed) process.exit(1);
