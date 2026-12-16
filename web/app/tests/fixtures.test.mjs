// Tests of the check that decides when the generated test data are made again
// (tests/fixtures/ensure_fixtures.mjs), in plain Node, on small folders made here:
//
//   node --test web/app/tests/fixtures.test.mjs
//
// mock_data.js and heatmap_fixture.js are made by the package; a digest of the package's files and
// the fixture's script is kept next to each, and a file made from other files is made again.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { FIXTURES, inputsDigest } from './fixtures/ensure_fixtures.mjs';

function tree(files) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lcms-fixtures-'));
  for (const [rel, text] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(root, rel)), { recursive: true });
    fs.writeFileSync(path.join(root, rel), text);
  }
  return root;
}

test('the digest follows every file of the package and the script, but not __pycache__', () => {
  const root = tree({
    'make.py': 'FIXTURE_FORMAT = 2\n',
    'src/pkg/__init__.py': '',
    'src/pkg/settings_meta.py': 'HELP = "反卷积精修的迭代次数。"\n',
    'src/pkg/configs/m.yaml': 'a: 1\n',
    'src/pkg/__pycache__/settings_meta.cpython-311.pyc': 'x',
  });
  try {
    const rels = ['make.py', 'src/pkg'];
    const d0 = inputsDigest(root, rels);
    assert.match(d0, /^[0-9a-f]{64}$/);
    assert.equal(inputsDigest(root, rels), d0, 'the same files: the same digest');
    fs.writeFileSync(path.join(root, 'src/pkg/__pycache__/settings_meta.cpython-311.pyc'), 'y');
    fs.writeFileSync(path.join(root, 'src/pkg/__pycache__/other.cpython-311.pyc'), 'z');
    assert.equal(inputsDigest(root, rels), d0, 'compiled files left out');
    // a help text of a setting changed: the bundled settings rows change with it
    fs.writeFileSync(path.join(root, 'src/pkg/settings_meta.py'), 'HELP = "精修的迭代次数：每次迭代……"\n');
    const d1 = inputsDigest(root, rels);
    assert.notEqual(d1, d0, 'a changed file of the package');
    fs.writeFileSync(path.join(root, 'src/pkg/settings_meta.py'), 'HELP = "反卷积精修的迭代次数。"\n');
    assert.equal(inputsDigest(root, rels), d0, 'back as it was');
    fs.writeFileSync(path.join(root, 'make.py'), 'FIXTURE_FORMAT = 2\n# another way to make it\n');
    assert.notEqual(inputsDigest(root, rels), d0, 'a changed script');
    fs.writeFileSync(path.join(root, 'make.py'), 'FIXTURE_FORMAT = 2\n');
    fs.writeFileSync(path.join(root, 'src/pkg/configs/n.yaml'), 'b: 2\n');
    assert.notEqual(inputsDigest(root, rels), d0, 'a new file');
    fs.rmSync(path.join(root, 'src/pkg/configs/n.yaml'));
    fs.renameSync(path.join(root, 'src/pkg/configs/m.yaml'), path.join(root, 'src/pkg/configs/m2.yaml'));
    assert.notEqual(inputsDigest(root, rels), d0, 'a renamed file');
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('the data the package makes are checked against the package; the documentation is made every time', () => {
  assert.deepEqual(FIXTURES.mock_data.inputs, ['src/lcmsdeconv']);
  assert.deepEqual(FIXTURES.heatmap.inputs, ['src/lcmsdeconv']);
  assert.equal(FIXTURES.docs.inputs, undefined);
  assert.equal(FIXTURES.docs.fresh, true);
});
