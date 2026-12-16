// The generated test data of the page tests, made when it is missing.
//
//   import { ensureFixture, fixtureSkip } from './fixtures/ensure_fixtures.mjs';
//   ensureFixture('mock_data')   // -> path of tests/fixtures/mock_data.js, made first if missing
//   ensureFixture('docs')        // -> path of tests/fixtures/docs_fixture.js, made from the
//                                //    current pages (once per test process)
//   fixtureSkip('heatmap')       // -> '' once the file exists; a reason to skip only when
//                                //    LCMS_FIXTURES=skip and the file is missing
//
// A script that sets FIXTURE_FORMAT = N (make_mock_data.py) writes "fixture format N" in its file's
// first line; a file with another number, or none, is made again (it was written by an older
// script and holds data the tests no longer read). mock_data.js and heatmap_fixture.js are also
// made again when the package (src/lcmsdeconv, without __pycache__) or their script changed since
// they were made: a digest of those files is kept next to each (<file>.inputs), so that data the
// package writes (bundles, settings rows and their help texts) never lag behind it.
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
//                    need a missing one or one of an older format are skipped; one made from
//                    other package files is used as it is, with a note); docs_fixture.js is not
//                    made again (an existing one is used as it is) and is made only when missing
//   LCMS_FIXTURE_TIMEOUT_S   longest wait for a file being made (default 900)

import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..', '..', '..');
const LOCK = path.join(HERE, '.making.lock');

// stdlib: needs no package dependencies; fresh: made again once per test process; inputs: what
// the file is made from besides its script (folders or files under the repository root)
const PACKAGE = ['src/lcmsdeconv'];
export const FIXTURES = {
  mock_data: { file: 'mock_data.js', script: 'make_mock_data.py', args: [], inputs: PACKAGE },
  heatmap: { file: 'heatmap_fixture.js', script: 'make_heatmap_fixture.py', args: [], inputs: PACKAGE },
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

/** The format the named fixture's script writes (FIXTURE_FORMAT = N), or null when it sets none. */
function wantedFormat(f) {
  let text = '';
  try { text = fs.readFileSync(path.join(HERE, f.script), 'utf8'); } catch { return null; }
  const m = /^FIXTURE_FORMAT\s*=\s*(\d+)/m.exec(text);
  return m ? Number(m[1]) : null;
}

/** The format written in the file's first line ("fixture format N"), or null. */
function fileFormat(file) {
  let head = '';
  try {
    const fd = fs.openSync(file, 'r');
    const buf = Buffer.alloc(200);
    const n = fs.readSync(fd, buf, 0, 200, 0);
    fs.closeSync(fd);
    head = buf.subarray(0, n).toString('utf8').split('\n')[0];
  } catch { return null; }
  const m = /fixture format (\d+)/.exec(head);
  return m ? Number(m[1]) : null;
}

/** sha256 (hex) of the files under root at the paths rels (files, or folders walked in full;
 *  __pycache__ folders and .pyc files left out): their paths, sizes and contents, in path order. */
export function inputsDigest(root, rels) {
  const files = [];
  const walk = (rel) => {
    const abs = path.join(root, rel);
    let st;
    try { st = fs.statSync(abs); } catch { return; }
    if (st.isDirectory()) {
      for (const name of fs.readdirSync(abs)) {
        if (name === '__pycache__' || name.endsWith('.pyc')) continue;
        walk(rel + '/' + name);
      }
    } else if (st.isFile()) files.push(rel);
  };
  rels.forEach(walk);
  files.sort();
  const h = crypto.createHash('sha256');
  for (const rel of files) {
    const data = fs.readFileSync(path.join(root, rel));
    h.update(`${rel}\0${data.length}\0`);
    h.update(data);
  }
  return h.digest('hex');
}

/** The digest of what the file of fixture f is made from now (its script and f.inputs), or null
 *  when it lists no inputs; worked out once per process. */
const digests = new Map();
function currentInputs(f) {
  if (!f.inputs) return null;
  if (!digests.has(f.file)) {
    const script = path.relative(REPO, path.join(HERE, f.script)).split(path.sep).join('/');
    digests.set(f.file, inputsDigest(REPO, [script, ...f.inputs]));
  }
  return digests.get(f.file);
}
const sidecar = (out) => out + '.inputs';

/** Whether the file of fixture f can be used as it is: {kind, why} with kind '' (yes), 'missing',
 *  'format' (written by a script of another FIXTURE_FORMAT) or 'inputs' (made from other files
 *  than those there now, or its digest is not kept). */
function staleness(name) {
  const f = FIXTURES[name];
  const out = path.join(HERE, f.file);
  if (!fs.existsSync(out)) return { kind: 'missing', why: 'missing' };
  const want = wantedFormat(f);
  const have = fileFormat(out);
  if (want != null && have !== want) {
    return { kind: 'format', why: `written by an older ${f.script} (format ${have == null ? 'none' : have}, now ${want})` };
  }
  const now = currentInputs(f);
  if (now == null) return { kind: '', why: '' };
  let kept = '';
  try { kept = fs.readFileSync(sidecar(out), 'utf8').trim(); } catch { /* none kept */ }
  if (kept === now) return { kind: '', why: '' };
  return { kind: 'inputs', why: kept ? `made from other files of ${f.script} or ${f.inputs.join(', ')} than those there now`
                                     : `made without a record of the files it was made from` };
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
  const inputs = currentInputs(f);   // before the script runs: a change made meanwhile is seen next time
  if (!f.fresh) note(`making ${f.file} with ${path.basename(py)} -I ${f.script} (about half a minute)`);
  const t0 = Date.now();
  const r = spawnSync(cmd, args, { cwd: REPO, env, encoding: 'utf8', maxBuffer: 64 << 20,
    timeout: 1000 * Number(process.env.LCMS_FIXTURE_TIMEOUT_S || 900) });
  if (r.error || r.status !== 0 || !fs.existsSync(tmp)) {
    fs.rmSync(tmp, { force: true });
    const tail = `${r.stdout || ''}\n${r.stderr || ''}`.trim().split('\n').slice(-25).join('\n');
    throw new Error(`could not make ${f.file} (${r.error ? r.error.message : 'exit ' + r.status}):\n${tail}`);
  }
  fs.renameSync(tmp, out);
  if (inputs) fs.writeFileSync(sidecar(out), inputs + '\n');
  if (!f.fresh) note(`made ${f.file} (${(fs.statSync(out).size / 1e6).toFixed(2)} MB) in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
  return out;
}

/** Path of the named file (mock_data, heatmap, docs); made first when missing, of an older
 *  format than its script writes, or made from other files of the package or its script than
 *  those there now (docs: made again once per process). Throws when it cannot be. */
export function ensureFixture(name) {
  const f = FIXTURES[name];
  if (!f) throw new Error(`unknown fixture ${name}`);
  const out = path.join(HERE, f.file);
  if (f.fresh && process.env.LCMS_FIXTURES !== 'skip') {
    if (!madeHere.has(name)) { withLock(() => make(name)); madeHere.add(name); }
    return out;
  }
  if (!staleness(name).kind) return out;
  if (process.env.LCMS_FIXTURES === 'skip' && staleness(name).kind === 'inputs') return out;
  return withLock(() => {
    const st = staleness(name);
    if (!st.kind) return out;
    if (st.kind !== 'missing') note(`${f.file} was ${st.why}; making it again`);
    return make(name);
  });
}

/** '' when the named file is there (made if missing, of an older format or made from other
 *  files); with LCMS_FIXTURES=skip and the file missing or of an older format, the reason to skip
 *  the tests that need it (one made from other files is used as it is, with a note). */
export function fixtureSkip(name) {
  const f = FIXTURES[name];
  if (!f) throw new Error(`unknown fixture ${name}`);
  const st = staleness(name);
  if (process.env.LCMS_FIXTURES === 'skip' && (st.kind === 'missing' || st.kind === 'format')) {
    return `tests/fixtures/${f.file} is ${st.why} (LCMS_FIXTURES=skip): python -I web/app/tests/fixtures/${f.script} writes it`;
  }
  if (process.env.LCMS_FIXTURES === 'skip' && st.kind === 'inputs') note(`${f.file} was ${st.why}; used as it is (LCMS_FIXTURES=skip)`);
  ensureFixture(name);
  return '';
}
