// The generated test data of the page tests, made when it is missing.
//
//   import { ensureFixture, fixtureSkip } from './fixtures/ensure_fixtures.mjs';
//   ensureFixture('mock_data')   // -> path of tests/fixtures/mock_data.js, made first if missing
//   ensureFixture('docs')        // -> path of tests/fixtures/docs_fixture.js, made from the
//                                //    current pages (once per test process)
//   fixtureSkip('heatmap')       // -> '' once the file exists; a reason to skip only when
//                                //    LCMS_FIXTURES=skip and the file is missing
//
// None of these files is kept in the repository:
//   mock_data.js        the ?mock=1 development data (about 11 MB) and
//   heatmap_fixture.js  the 2D map test data (about 1.4 MB): make_mock_data.py and
//                       make_heatmap_fixture.py write them from small synthetic runs processed by
//                       the package (about half a minute each, the same bytes every time); made
//                       when missing.
//   docs_fixture.js     the documentation (web/app/docs/*.md) as web/build_app.py builds docs.js:
//                       make_docs_fixture.py, standard library only, well under a second; made
//                       again by the first ensureFixture('docs') of every test process, so that
//                       the tests always see the pages as they are now.
// Specs running at the same time wait for a file being made (a lock folder next to the files),
// and a file appears only when complete (written under a temporary name, then renamed).
//
// Environment:
//   PYTHON           the Python with the package's dependencies (default: .venv/bin/python of
//                    this working tree, else python3, else python); run with -I, nice -n 10,
//                    two threads (docs_fixture.js: any Python 3.9 or later)
//   LCMS_FIXTURES    "skip": mock_data.js and heatmap_fixture.js are not made (the tests that
//                    need a missing one are skipped); docs_fixture.js is not made again (an
//                    existing one is used as it is) and is made only when missing
//   LCMS_FIXTURE_TIMEOUT_S   longest wait for a file being made (default 900)

import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..', '..', '..');
const LOCK = path.join(HERE, '.making.lock');

// stdlib: needs no package dependencies; fresh: made again once per test process
export const FIXTURES = {
  mock_data: { file: 'mock_data.js', script: 'make_mock_data.py', args: [] },
  heatmap: { file: 'heatmap_fixture.js', script: 'make_heatmap_fixture.py', args: [] },
  docs: { file: 'docs_fixture.js', script: 'make_docs_fixture.py', args: [], stdlib: true, fresh: true },
};
const madeHere = new Set();   // fresh files made by this process

function sleep(ms) { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms); }
function note(text) { process.stderr.write(`# fixtures: ${text}\n`); }

function runs(cmd, args) {
  const r = spawnSync(cmd, args, { encoding: 'utf8', timeout: 60000 });
  return !r.error && r.status === 0;
}

/** The Python that makes the files: PYTHON, the working tree's .venv, python3, python (with the
 *  package's dependencies, or any Python 3.9 or later for a file that needs the standard library only). */
export function pythonCommand(stdlib = false) {
  const venv = process.platform === 'win32'
    ? path.join(REPO, '.venv', 'Scripts', 'python.exe') : path.join(REPO, '.venv', 'bin', 'python');
  const cands = [process.env.PYTHON, fs.existsSync(venv) ? venv : null, 'python3', 'python'].filter(Boolean);
  const check = stdlib ? 'import sys; sys.exit(sys.version_info < (3, 9))' : 'import numpy, yaml, onnxruntime';
  for (const c of cands) {
    if (runs(c, ['-I', '-c', check])) return c;
  }
  throw new Error((stdlib ? 'no Python 3.9 or later found' : 'no Python with numpy, pyyaml and onnxruntime found')
    + ' (tried ' + cands.join(', ') + '); set PYTHON to the interpreter the package is installed for');
}

function lockOwnerAlive() {
  let pid = 0;
  try { pid = Number(fs.readFileSync(path.join(LOCK, 'pid'), 'utf8')); } catch { return true; }  // being written
  if (!pid) return true;
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

function withLock(fn) {
  const limit = Date.now() + 1000 * Number(process.env.LCMS_FIXTURE_TIMEOUT_S || 900);
  let told = false;
  for (;;) {
    try {
      fs.mkdirSync(LOCK);
      fs.writeFileSync(path.join(LOCK, 'pid'), String(process.pid));
      break;
    } catch (e) {
      if (e.code !== 'EEXIST') throw e;
      if (!lockOwnerAlive()) { fs.rmSync(LOCK, { recursive: true, force: true }); continue; }
      if (Date.now() > limit) throw new Error(`waited too long for ${LOCK} (another test run making the data)`);
      if (!told) { note('waiting for another test process making the data'); told = true; }
      sleep(500);
    }
  }
  try { return fn(); } finally { fs.rmSync(LOCK, { recursive: true, force: true }); }
}

function make(name) {
  const f = FIXTURES[name];
  const out = path.join(HERE, f.file);
  const tmp = path.join(HERE, `.${f.file}.${process.pid}.tmp`);
  const py = pythonCommand(!!f.stdlib);
  const script = path.join(HERE, f.script);
  let cmd = py;
  let args = ['-I', script, ...f.args, '--out', tmp];
  if (process.platform !== 'win32' && runs('nice', ['-n', '10', 'true'])) { args = ['-n', '10', py, ...args]; cmd = 'nice'; }
  const env = { ...process.env, OMP_NUM_THREADS: '2', OPENBLAS_NUM_THREADS: '2', MKL_NUM_THREADS: '2' };
  if (!f.fresh) note(`${f.file} is missing; making it with ${path.basename(py)} -I ${f.script} (about half a minute)`);
  const t0 = Date.now();
  const r = spawnSync(cmd, args, { cwd: REPO, env, encoding: 'utf8', maxBuffer: 64 << 20,
    timeout: 1000 * Number(process.env.LCMS_FIXTURE_TIMEOUT_S || 900) });
  if (r.error || r.status !== 0 || !fs.existsSync(tmp)) {
    fs.rmSync(tmp, { force: true });
    const tail = `${r.stdout || ''}\n${r.stderr || ''}`.trim().split('\n').slice(-25).join('\n');
    throw new Error(`could not make ${f.file} (${r.error ? r.error.message : 'exit ' + r.status}):\n${tail}`);
  }
  fs.renameSync(tmp, out);
  if (!f.fresh) note(`made ${f.file} (${(fs.statSync(out).size / 1e6).toFixed(2)} MB) in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
  return out;
}

/** Path of the named file (mock_data, heatmap, docs); made first when missing (docs: made again
 *  once per process). Throws when it cannot be. */
export function ensureFixture(name) {
  const f = FIXTURES[name];
  if (!f) throw new Error(`unknown fixture ${name}`);
  const out = path.join(HERE, f.file);
  if (f.fresh && process.env.LCMS_FIXTURES !== 'skip') {
    if (!madeHere.has(name)) { withLock(() => make(name)); madeHere.add(name); }
    return out;
  }
  if (fs.existsSync(out)) return out;
  return withLock(() => (fs.existsSync(out) ? out : make(name)));
}

/** '' when the named file is there (made if missing); with LCMS_FIXTURES=skip and the file
 *  missing, the reason to skip the tests that need it. */
export function fixtureSkip(name) {
  const f = FIXTURES[name];
  const out = path.join(HERE, (f && f.file) || name);
  if (process.env.LCMS_FIXTURES === 'skip' && !fs.existsSync(out)) {
    return `tests/fixtures/${f.file} is missing (LCMS_FIXTURES=skip): python -I web/app/tests/fixtures/${f.script} writes it`;
  }
  ensureFixture(name);
  return '';
}
