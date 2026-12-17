// Report templates in the page (src/report_template_core.js), plain Node: the editor's copy of
// what a template can hold is the Python side's (lcmsdeconv.report.template.spec), and a template
// is read the same way on both sides (normalize against check_template, through the repository's
// .venv Python), so the editor shows what the Word and PDF reports will do.
//
//   node web/app/tests/report_template_core.test.mjs
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..', '..');
const require = createRequire(import.meta.url);
const T = require(path.join(REPO, 'web', 'app', 'src', 'report_template_core.js'));
const PYTHON = process.env.LCMSDECONV_PYTHON || path.join(REPO, '.venv', 'bin', 'python');

function py(code, input) {
  const r = spawnSync(PYTHON, ['-I', '-c', code], {
    cwd: REPO, input: JSON.stringify(input), encoding: 'utf-8', maxBuffer: 1 << 26,
    env: { ...process.env, PYTHONPATH: path.join(REPO, 'src') },
  });
  if (r.status !== 0) throw new Error('python failed: ' + r.stderr);
  return JSON.parse(r.stdout);
}

const CASES = [
  null,
  {},
  { schema: 'lcmsdeconv.report-template/1', name: '甲', title: '{运行} 报告', footer_text: '' },
  { colour: 'red', "it's": 1, sections: [{ id: 'summary', heading: ' 概要 ' }, { id: 'species', include: false }, 'method', { id: 'nope' }, { id: 'summary', include: false }] },
  { sections: ['review'], numbering: 'roman', species_columns: ['name', 'mass', 'bogus', 'name'] },
  { sections: 'all', species_columns: [], title_fields: ['run', 'reviewer', 'x'] },
  { title_fields: 'run', info: [{ label: '项目', value: '{运行}' }, { label: ' ', value: ' ' }, 'x', { label: 3 }] },
  { info: Array.from({ length: 25 }, (_, i) => ({ label: 'L' + i, value: 'v' })) },
  { signatures: ['编制', ' ', '审核', 'a', 'b', 'c', 'd', 'e'], intro: 3, closing: 'x'.repeat(4005) },
  { signatures: '编制', info: 'x', numbering: 'arabic', header_text: null },
  { sections: [{ id: 'notes', include: 0 }, { id: 'sample', include: null }, { id: 'method', heading: 5 }] },
];

test('the page has the Python side\'s spec of a template', () => {
  const want = py('import json, sys\nfrom lcmsdeconv.report.template import spec\nprint(json.dumps(spec(), ensure_ascii=False))', null);
  assert.deepEqual(T.SPEC, want);
  assert.deepEqual(T.defaultTemplate(), want.default);
});

test('a template is read as the report reads it: the same template and the same warnings', () => {
  const want = py([
    'import json, sys',
    'from lcmsdeconv.report.template import check_template',
    'out = []',
    'for c in json.load(sys.stdin):',
    '    t, w = check_template(c)',
    '    out.append({"tpl": t, "warnings": w})',
    'print(json.dumps(out, ensure_ascii=False))',
  ].join('\n'), CASES);
  CASES.forEach((c, i) => assert.deepEqual(T.normalize(c), want[i], 'case ' + i + ': ' + JSON.stringify(c).slice(0, 80)));
  for (const bad of [[1, 2], 'text', 5]) assert.throws(() => T.normalize(bad), /JSON 对象/);
  assert.throws(() => T.normalize({ schema: 'lcmsdeconv.web.compare/1' }), /schema/);
});

test('placeholders, paragraphs and section numbers as on the Python side', () => {
  const texts = ['{运行} 于 {报告日期}，{{原样}} {不存在}', '', '{ 运行 }{}', '甲\n乙\n\n\n丙\r\n', '}}{{'];
  const values = { 运行: 'R1', 报告日期: '2026-12-17' };
  const want = py([
    'import json, sys',
    'from lcmsdeconv.report.template import fill, paragraphs, section_number',
    'd = json.load(sys.stdin)',
    'out = {"fill": [], "par": [], "num": []}',
    'for t in d["texts"]:',
    '    u = set()',
    '    out["fill"].append([fill(t, d["values"], u), sorted(u)])',
    '    out["par"].append(paragraphs(t))',
    'for n in ("chinese", "arabic", "none"):',
    '    out["num"].append([section_number(i, n) for i in range(22)])',
    'print(json.dumps(out, ensure_ascii=False))',
  ].join('\n'), { texts, values });
  texts.forEach((t, i) => {
    const u = [];
    assert.equal(T.fill(t, values, u), want.fill[i][0]);
    assert.deepEqual(u.sort(), want.fill[i][1]);
    assert.deepEqual(T.paragraphs(t), want.par[i]);
  });
  ['chinese', 'arabic', 'none'].forEach((n, k) => {
    assert.deepEqual(Array.from({ length: 22 }, (_, i) => T.sectionNumber(i, n)), want.num[k]);
  });
});

test('the outline: numbered headings of the sections shown, texts filled', () => {
  const { tpl } = T.normalize({
    title: '{运行} 报告', footer_text: '{标题}', numbering: 'arabic',
    sections: [{ id: 'species', heading: '结果' }, { id: 'summary', include: false }, 'method'],
    species_columns: ['name', 'percent_final'], info: [{ label: '批号', value: '{未知}' }],
    intro: '甲\n\n乙', signatures: ['编制'],
  });
  const o = T.outline(tpl, { 运行: 'R1' });
  assert.equal(o.title, 'R1 报告');
  assert.equal(o.footer, 'R1 报告');
  assert.deepEqual(o.sections.slice(0, 3).map((s) => s.heading), ['1. 样品信息与理论值', '2. 色谱图与峰表', '3. 结果']);
  assert.ok(!o.sections.some((s) => s.id === 'summary'));
  assert.deepEqual(o.columns, ['物种', '最终 %']);
  assert.deepEqual(o.info, [['批号', '{未知}']]);
  assert.deepEqual(o.unknown, ['未知']);
  assert.deepEqual(o.intro, ['甲', '乙']);
  assert.deepEqual(o.signatures, ['编制']);
  assert.equal(T.outline(T.defaultTemplate(), {}).title, 'LC-MS 去卷积结果与审阅报告');
  const v = T.values({ run: { name: 'R' }, method: { name: 'm' } }, { n_species: 5, n_reviewed: 2, generated_at: '2026-12-17T10:20:30+08:00' });
  assert.equal(v['运行'], 'R');
  assert.equal(v['未审数'], 3);
  assert.equal(v['报告日期'], '2026-12-17');
  assert.equal(v['报告时间'], '2026-12-17 10:20:30');
});
