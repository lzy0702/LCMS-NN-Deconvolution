"""Digests of the command-line program's default outputs on seeded synthetic runs.

New options must leave the native program's outputs byte for byte as they were while they are
at their defaults. This script measures that on small seeded ``lcmsdeconv synth`` runs (a
protein, an oligonucleotide, a peptide and a polarity-switching small-molecule run), each
processed by ``lcmsdeconv process`` with the bundled method that fits it, once with the default
engine (no ``--model``: the comb estimator, as no ``charge_unet.onnx`` is bundled; with the HTML
report, as ``process`` writes it by default) and once with the in-repository proof network
(``models/charge_unet_proof.onnx``; ``--no-report``). It records:

* ``results.json``, normalised: ``timings`` and an ``engine`` block dropped, and the versions in
  ``software`` (``lcmsdeconv``, and ``method_written_by`` where the method file carries one) set
  to ``"<version>"`` (a version bump, with the bundled methods stamped again, changes nothing
  else), then written again by ``json.dumps(indent=2)`` with its keys in file order and LF line
  ends; besides its digest, a short digest of each top-level key, so that a difference can be
  placed. The native program writes no ``engine`` block, so where one is present it is listed
  among those keys all the same: a default run that starts writing one differs;
* ``report.html``: its text with each embedded figure replaced by ``<figure N>``, the processing
  time by ``<time>`` and the version in its footer by ``<version>`` (LF line ends), and each
  figure's PNG bytes apart;
* the exact bytes of every other file ``process`` writes there (``species.csv``,
  ``adduct_forms.csv``, ``peaks_*.csv``; the platform's line ends read as LF);
* the synthetic inputs (``run.mzML``, ``truth.json``);
* ``Method.load(name).to_yaml()`` of every bundled method and ``Method().to_yaml()`` (the
  defaults of ``core/method.py``), with the ``lcmsdeconv_version`` line read as ``<version>``;
* what the digests rest on besides the code (:func:`machine`): the platform, the versions of the
  numerical and plotting libraries and canaries of their arithmetic on this CPU (libm, numpy's
  sort order for ties, BLAS and LAPACK, FFT, onnxruntime's kernels, matplotlib's rendering of a
  small figure as the report draws them). Digests are comparable between two machines only where
  all of these agree.

BLAS splits some products between its threads, so the last bits of the amounts depend on the
thread count. Run as a script, this one sets OMP_NUM_THREADS, OPENBLAS_NUM_THREADS and
MKL_NUM_THREADS to 1 before numpy is loaded: the digests are those of single-threaded BLAS on
any machine. (onnxruntime keeps its own thread pool; the proof network gave the same outputs
with 1 and 2 threads and onnxruntime's default.)

Each file is stored as its SHA-256 and size, never its content. Modes::

    python scripts/native_golden.py record        # write tests/data/native_golden.json
    python scripts/native_golden.py check         # recompute and compare with that file
    python scripts/native_golden.py emit DIR      # write DIR/native_golden.json and DIR/runs/
    python scripts/native_golden.py compare A B   # compare two emitted directories (or files)
    python scripts/native_golden.py env           # print the environment record only

``record`` belongs at a commit whose outputs are the reference. ``emit`` measures whichever
lcmsdeconv the running Python imports (``--package-root`` makes sure it is the checkout meant);
the CI job ``native-golden`` emits with the merge base and with HEAD on one runner and compares.
The environment variable ``LCMSDECONV_ALIAS_FILE`` is ignored while the runs are made.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import difflib
import hashlib
import importlib.util
import io
import json
import os
import platform
import re
import sys
import tempfile
import time
import warnings
from pathlib import Path

#: the BLAS thread counts the digests are made with: set here, before numpy is loaded (nothing
#: above loads it)
THREADS = {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
if __name__ == "__main__":
    os.environ.update(THREADS)

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "data" / "native_golden.json"
FORMAT = 1

#: the seeded synthetic runs: their ``lcmsdeconv synth`` options and the bundled method that
#: fits each (small: all of them take some 35 s on one core with numba installed, the ``fast``
#: extra, and some 110 s without it, where ``synth`` renders in numpy)
RUNS: dict[str, dict] = {
    "protein": {"method": "rplc_pos_protein",
                "synth": ["--preset", "protein", "--peaks", "2", "--minutes", "1.5",
                          "--rate", "1", "--seed", "3"]},
    "oligo": {"method": "iprp_neg_oligo",
              "synth": ["--preset", "oligo", "--peaks", "2", "--minutes", "1.5",
                        "--rate", "1", "--seed", "3"]},
    "peptide": {"method": "qtof_rplc_pos_peptide",
                "synth": ["--preset", "peptide", "--peaks", "2", "--minutes", "1.5",
                          "--rate", "1", "--seed", "3"]},
    "switching": {"method": "small_molecule_switching",
                  "synth": ["--preset", "small_molecule", "--switch-polarity", "--peaks", "3",
                            "--minutes", "1.5", "--rate", "2", "--seed", "5"]},
}

#: the engines: ``default`` gives no ``--model`` (the comb estimator where no charge_unet.onnx is
#: installed) and writes the HTML report, as ``process`` does by default; ``proof`` names the
#: in-repository proof network and writes no report (the report's code is the same)
ENGINES: dict[str, list[str]] = {
    "default": [],
    "proof": ["--model", "<package>/models/charge_unet_proof.onnx", "--no-report"],
}

PROOF_MODEL = "models/charge_unet_proof.onnx"
#: the synthetic inputs recorded (``synth`` writes them)
INPUTS = ("run.mzML", "truth.json")
#: the distributions whose versions the digests rest on
LIBRARIES = ("numpy", "scipy", "pandas", "onnxruntime", "PyYAML", "pyteomics", "psims", "lxml",
             "matplotlib")
#: what report.html's normalisation replaces: the embedded figures, the processing time and the
#: version in the footer
_REPORT_FIGURE = re.compile(r"data:image/png;base64,([A-Za-z0-9+/=]*)")
_REPORT_TIME = re.compile(r"(<b>Processing</b>)[0-9.]+ s")
_REPORT_VERSION = re.compile(r"(Generated by lcmsdeconv )\S+?(\.\s)")
#: what ``record`` writes first in tests/data/native_golden.json
ABOUT = ("Digests of lcmsdeconv's default outputs on seeded synthetic runs "
         "(scripts/native_golden.py; tests/test_native_unchanged.py). Comparable only where "
         "'env' agrees.")


# ------------------------------------------------------------------ the plan
def plan() -> dict:
    """Every run's command lines and seed, with ``<run>`` for its directory and ``<package>``
    for the installed lcmsdeconv package's directory."""
    out = {}
    for name, run in RUNS.items():
        synth = run["synth"]
        cmds = {"synth": ["lcmsdeconv", "synth", *synth, "--out", "<run>"]}
        for engine, extra in ENGINES.items():
            cmds[engine] = ["lcmsdeconv", "process", "<run>/run.mzML", "--method", run["method"],
                            *extra, "--out", f"<run>/{engine}", "--quiet"]
        out[name] = {"seed": int(synth[synth.index("--seed") + 1]), "method": run["method"],
                     "commands": cmds}
    return out


# ------------------------------------------------------------------ digests
def _record(data: bytes) -> dict:
    return {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def _short(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def lf(data: bytes) -> bytes:
    """``data`` with the platform's line ends (``os.linesep``) read as LF."""
    sep = os.linesep.encode()
    return data if sep == b"\n" else data.replace(sep, b"\n")


def normalise_results(data: bytes) -> bytes:
    """``results.json`` as compared: ``timings`` and ``engine`` dropped, ``software.lcmsdeconv``
    and ``software.method_written_by`` (the version stamped in the method file; None stays None)
    read as ``"<version>"``, the rest as parsed (keys in file order) written by
    ``json.dumps(indent=2)`` with LF line ends."""
    d = json.loads(data.decode("utf-8"))
    d.pop("timings", None)
    d.pop("engine", None)
    software = d.get("software")
    if isinstance(software, dict):
        if "lcmsdeconv" in software:
            software["lcmsdeconv"] = "<version>"
        if software.get("method_written_by") is not None:
            software["method_written_by"] = "<version>"
    return (json.dumps(d, indent=2) + "\n").encode("utf-8")


def results_record(data: bytes) -> dict:
    """The record of a results.json: of its normalised bytes, with a short digest of each
    top-level key's value. An ``engine`` block, which the normalisation drops and the native
    program does not write, is listed among the keys where present, so that it cannot come in
    unnoticed."""
    norm = normalise_results(data)
    keys = {k: _short(json.dumps(v).encode()) for k, v in json.loads(norm).items()}
    raw = json.loads(data.decode("utf-8"))
    if "engine" in raw:
        keys["engine"] = _short(json.dumps(raw["engine"]).encode())
    return _record(norm) | {"keys": keys}


def normalise_report(data: bytes) -> tuple[bytes, list[bytes]]:
    """``report.html`` as compared: its text (LF line ends) with the n-th embedded figure
    replaced by ``<figure n>``, the processing time by ``<time>`` and the version in its footer
    by ``<version>``; and the figures' PNG bytes, in order."""
    figures: list[bytes] = []

    def figure(m: re.Match) -> str:
        figures.append(base64.b64decode(m.group(1)))
        return f"data:image/png;base64,<figure {len(figures)}>"

    text = _REPORT_FIGURE.sub(figure, lf(data).decode("utf-8"))
    text = _REPORT_TIME.sub(r"\1<time> s", text)
    text = _REPORT_VERSION.sub(r"\1<version>\2", text)
    return text.encode("utf-8"), figures


def report_record(data: bytes) -> dict:
    """The record of a report.html: of its normalised text, with the record of each figure."""
    text, figures = normalise_report(data)
    return _record(text) | {"figures": [_record(f) for f in figures]}


def normalise_yaml(text: str) -> bytes:
    """A method's YAML as compared: its ``lcmsdeconv_version`` line (the package's version)
    read as ``<version>``; LF line ends."""
    lines = text.splitlines(keepends=True)
    if lines and lines[0].startswith("lcmsdeconv_version:"):
        lines[0] = "lcmsdeconv_version: <version>\n"
    return "".join(lines).encode("utf-8")


def output_records(outdir: Path) -> dict:
    """The record of every file ``process`` wrote in ``outdir``, by name."""
    out = {}
    for path in sorted(p for p in outdir.rglob("*") if p.is_file()):
        rel = path.relative_to(outdir).as_posix()
        data = path.read_bytes()
        if rel == "results.json":
            out[rel] = results_record(data)
        elif rel == "report.html":
            out[rel] = report_record(data)
        else:
            out[rel] = _record(lf(data))
    return out


# ------------------------------------------------------------------ the machine
def _digests_module():
    spec = importlib.util.spec_from_file_location("_native_golden_digests",
                                                  ROOT / "tests" / "_digests.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def numeric_canaries(model: Path | None = None) -> dict:
    """Short digests of small fixed computations whose last bits depend on the CPU and the
    libraries' code paths, as the processing does: ``tests/_digests.canary()`` (libm and
    numpy's random draws), numpy's order for tied values (its sorts differ between AVX-512,
    AVX2 and baseline code), BLAS and LAPACK products and solves, FFT and convolution, a small
    figure as the report draws it (:func:`plot_canary`), and the proof network's outputs on a
    fixed input in onnxruntime (its kernels are chosen by CPU)."""
    import numpy as np
    from scipy.optimize import nnls

    digests = _digests_module()
    digest = digests.arrays_digest
    out = {"canary": digests.canary()}

    rng = np.random.default_rng(11)
    sorts = []
    for n in (5, 17, 64, 257, 1000, 4099):
        a = rng.integers(0, max(2, n // 8), n)
        sorts += [np.argsort(a), np.argsort(a.astype(np.float64)), np.argsort(-a.astype(np.float32)),
                  np.argsort(rng.integers(0, 3, (n, 6)).astype(np.float64), axis=0)]
    out["sort"] = digest(*sorts)

    a = rng.normal(size=(301, 37))
    b = rng.normal(size=301)
    c = rng.normal(size=(37, 53))
    gram = a.T @ a
    out["blas"] = digest(gram, a.T @ b, a @ c, np.linalg.solve(gram + np.eye(37), a.T @ b),
                         np.linalg.lstsq(a, b, rcond=None)[0], nnls(np.abs(a), np.abs(b))[0])

    x = rng.normal(size=4099)
    out["fft"] = digest(np.fft.rfft(x), np.convolve(x, np.hanning(31), mode="same"))
    out["plot"] = plot_canary()

    if model is not None and model.exists():
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        sess = ort.InferenceSession(str(model), opts, providers=["CPUExecutionProvider"])
        feats = np.zeros((1, 4, 4096), dtype=np.float32)
        idx = rng.integers(0, 4096, 300)
        feats[0, 0, idx] = rng.uniform(0.0, 5.0, idx.size).astype(np.float32)
        feats[0, 1:] = rng.uniform(0.0, 1.0, (3, 4096)).astype(np.float32)
        out["onnxruntime"] = digest(*sess.run(None, {"features": feats}))
    return out


def plot_canary() -> str:
    """A short digest of a small figure's PNG bytes, drawn as the report draws its figures
    (lines, a filled area, labels, an annotation and a legend through the Agg backend, saved at
    110 dpi with a tight box): it depends on matplotlib's version, its font and rasteriser and
    the matplotlibrc in effect."""
    import matplotlib
    import numpy as np

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    t = np.linspace(0.0, 1.5, 181)
    y = np.exp(-0.5 * ((t - 0.7) / 0.06) ** 2) * 1.0e5
    fig, ax = plt.subplots(figsize=(4, 2))
    ax.plot(t, y, lw=0.9, color="#1b6ec2", label="10,644.9 Da (A)")
    ax.fill_between(t, 0.0, y, alpha=0.18, color="#1b6ec2")
    ax.annotate("0.70", (0.7, 1.0e5), fontsize=7, ha="center", va="bottom")
    ax.set_xlabel("Retention time (min)", fontsize=9)
    ax.set_ylabel("TIC", fontsize=9, parse_math=False)
    ax.tick_params(labelsize=8)
    ax.legend(fontsize=7, frameon=False)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return hashlib.sha256(buf.getvalue()).hexdigest()[:24]


def machine(package: Path | None = None) -> dict:
    """What the digests rest on besides the code: platform, Python, the BLAS thread settings
    (:data:`THREADS`), the versions of the :data:`LIBRARIES` and :func:`numeric_canaries` (with
    the package's proof network)."""
    from importlib.metadata import PackageNotFoundError, version

    libs = {}
    for dist in LIBRARIES:
        try:
            libs[dist] = version(dist)
        except PackageNotFoundError:
            libs[dist] = None
    model = None if package is None else package / PROOF_MODEL
    return {"system": platform.system(), "machine": platform.machine(),
            "python": f"{sys.version_info[0]}.{sys.version_info[1]}",
            "threads": {var: os.environ.get(var) for var in THREADS}, "libraries": libs,
            "numerics": numeric_canaries(model)}


def not_comparable(recorded: dict, here: dict, names=("recorded", "here")) -> list[str]:
    """How the ``env`` ``here`` differs from the ``recorded`` one, a line each (empty where
    digests made in the two are comparable)."""
    out = []

    def differ(key, a, b):
        if a != b:
            out.append(f"{key}: {b} {names[1]}, {a} {names[0]}")

    for key in ("system", "machine", "python"):
        differ(key, recorded.get(key), here.get(key))
    for group in ("threads", "libraries", "numerics"):
        rec, now = recorded.get(group) or {}, here.get(group) or {}
        for key in sorted(set(rec) | set(now)):
            differ(f"{group}.{key}", rec.get(key), now.get(key))
    return out


# ------------------------------------------------------------------ running
def package_dir() -> Path:
    import lcmsdeconv

    return Path(lcmsdeconv.__file__).resolve().parent


@contextlib.contextmanager
def _quiet_cli():
    """No alias file from the environment; the CLI's printing kept off the console."""
    saved = os.environ.pop("LCMSDECONV_ALIAS_FILE", None)
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="hdf5plugin is missing")
            with contextlib.redirect_stdout(io.StringIO()):
                yield
    finally:
        if saved is not None:
            os.environ["LCMSDECONV_ALIAS_FILE"] = saved


def _cli(argv: list[str], run_dir: Path, package: Path) -> None:
    from lcmsdeconv.cli import main

    args = [a.replace("<run>", run_dir.as_posix()).replace("<package>", package.as_posix())
            for a in argv[1:]]
    main.main(args=args, prog_name="lcmsdeconv", standalone_mode=False)


def method_records() -> dict:
    """``Method().to_yaml()`` and ``Method.load(name).to_yaml()`` of every bundled method."""
    from lcmsdeconv.core.method import Method, bundled_methods

    out = {"Method()": _record(normalise_yaml(Method().to_yaml()))}
    for name in bundled_methods():
        out[name] = _record(normalise_yaml(Method.load(name).to_yaml()))
    return out


def compute(workdir: Path, log=None) -> dict:
    """Make every run in ``workdir`` (``<workdir>/<run>/``) and return the digests."""
    import lcmsdeconv
    from lcmsdeconv.nn.infer import bundled_model_path

    package = package_dir()
    installed = bundled_model_path()
    out = {"format": FORMAT, "lcmsdeconv": lcmsdeconv.__version__, "env": machine(package),
           "proof_model": _record((package / PROOF_MODEL).read_bytes()),
           "default_model": None if installed is None else installed.name,
           "plan": plan(), "methods": method_records(), "runs": {}}
    for name, run in out["plan"].items():
        run_dir = Path(workdir) / name
        rec: dict = {}
        for step, argv in run["commands"].items():
            t0 = time.perf_counter()
            with _quiet_cli():
                _cli(argv, run_dir, package)
            if log is not None:
                log(f"  {name} {step}: {time.perf_counter() - t0:.1f} s")
            if step == "synth":
                rec["inputs"] = {f: _record(lf((run_dir / f).read_bytes())) for f in INPUTS}
            else:
                rec[step] = output_records(run_dir / step)
        out["runs"][name] = rec
    return out


# ------------------------------------------------------------------ comparing
def _flat(d: dict) -> dict:
    """The compared records of a digest file by a path: ``runs/<run>/<engine>/<file>``,
    ``runs/<run>/inputs/<file>``, ``methods/<name>``, ``proof_model``, ``default_model`` (not
    ``env`` and ``lcmsdeconv``, which say where and with what the digests were made)."""
    out = {"proof_model": d.get("proof_model"), "default_model": d.get("default_model")}
    for run, rec in (d.get("runs") or {}).items():
        for part, files in rec.items():
            for f, r in files.items():
                out[f"runs/{run}/{part}/{f}"] = r
    for name, r in (d.get("methods") or {}).items():
        out[f"methods/{name}"] = r
    return out


def differences(expected: dict, got: dict) -> list[str]:
    """Each record that differs, as a line: changed (with the results.json keys that differ),
    added or removed; first, where the runs' commands differ, that."""
    out = []
    if expected.get("plan") != got.get("plan"):
        out.append("the runs (commands, seeds, methods) are not those recorded: record again")
    a, b = _flat(expected), _flat(got)
    for key in sorted(set(a) | set(b)):
        if key not in b:
            out.append(f"removed  {key}")
        elif key not in a:
            out.append(f"added    {key}")
        elif a[key] != b[key]:
            line = f"changed  {key}"
            ra, rb = a[key], b[key]
            if isinstance(ra, dict) and isinstance(rb, dict) and "keys" in ra and "keys" in rb:
                ka, kb = ra["keys"], rb["keys"]
                keys = [k for k in dict.fromkeys([*ka, *kb]) if ka.get(k) != kb.get(k)]
                line += f"  (keys: {', '.join(keys) or 'order'})"
            elif (isinstance(ra, dict) and isinstance(rb, dict) and "figures" in ra
                  and "figures" in rb):
                fa, fb = ra["figures"], rb["figures"]
                parts = ["text"] if ra.get("sha256") != rb.get("sha256") else []
                parts += [f"figure {i + 1}" for i in range(max(len(fa), len(fb)))
                          if fa[i:i + 1] != fb[i:i + 1]]
                line += f"  ({', '.join(parts)})"
            elif isinstance(ra, dict) and isinstance(rb, dict):
                line += f"  (size {ra.get('size')} -> {rb.get('size')})"
            else:
                line += f"  ({ra!r} -> {rb!r})"
            out.append(line)
    return out


def _text_diff(a: Path, b: Path, limit: int = 60) -> list[str]:
    """A unified diff of two output files (results.json and report.html normalised), at most
    ``limit`` lines."""
    da, db = a.read_bytes(), b.read_bytes()
    if a.name == "results.json":
        da, db = normalise_results(da), normalise_results(db)
    elif a.name == "report.html":
        da, db = normalise_report(da)[0], normalise_report(db)[0]
    la = lf(da).decode("utf-8", "replace").splitlines()
    lb = lf(db).decode("utf-8", "replace").splitlines()
    lines = list(difflib.unified_diff(la, lb, str(a), str(b), lineterm="", n=2))
    if len(lines) > limit:
        lines = lines[:limit] + [f"... {len(lines) - limit} more diff lines"]
    return lines


# ------------------------------------------------------------------ modes
def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _measure(workdir: Path, package_root: str | None) -> dict:
    package = package_dir()
    if package_root is not None:
        root = Path(package_root).resolve()
        if root != package and root not in package.parents:
            raise SystemExit(f"lcmsdeconv is imported from {package}, not from {root}")
    import lcmsdeconv

    _log(f"lcmsdeconv {lcmsdeconv.__version__} from {package}")
    t0 = time.perf_counter()
    got = compute(workdir, log=_log)
    _log(f"computed in {time.perf_counter() - t0:.1f} s")
    return got


def _dump(d: dict) -> str:
    return json.dumps(d, indent=1) + "\n"


def load_golden(path: Path = GOLDEN) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_emitted(where: str) -> tuple[dict, Path | None]:
    p = Path(where)
    if p.is_dir():
        return load_golden(p / "native_golden.json"), p / "runs"
    return load_golden(p), None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    for mode, text in (("record", "recompute and write tests/data/native_golden.json"),
                       ("check", "recompute and compare with tests/data/native_golden.json")):
        p = sub.add_parser(mode, help=text)
        p.add_argument("--package-root", default=None,
                       help="fail unless lcmsdeconv is imported from within this directory")
    p = sub.add_parser("emit", help="recompute into DIR: DIR/native_golden.json and DIR/runs/")
    p.add_argument("dir")
    p.add_argument("--package-root", default=None,
                   help="fail unless lcmsdeconv is imported from within this directory")
    p = sub.add_parser("compare", help="compare two emitted directories (or digest files)")
    p.add_argument("a")
    p.add_argument("b")
    sub.add_parser("env", help="print the environment record (no runs)")
    args = ap.parse_args(argv)

    if args.mode == "env":
        print(_dump(machine(package_dir())), end="")
        return 0

    if args.mode == "compare":
        (da, ra), (db, rb) = _load_emitted(args.a), _load_emitted(args.b)
        env = not_comparable(da.get("env") or {}, db.get("env") or {}, names=("in A", "in B"))
        if env:
            _log("note: the two were made in different environments:\n  " + "\n  ".join(env))
        diff = differences(da, db)
        if not diff:
            print(f"native outputs equal: {len(_flat(da))} records")
            return 0
        print(f"native outputs differ ({len(diff)} of {len(_flat(da))} records):")
        print("\n".join(f"  {line}" for line in diff))
        if ra is not None and rb is not None:
            for line in diff:
                if not line.startswith("changed  runs/"):
                    continue
                run, part, rel = line.split()[1].split("/", 3)[1:]
                if rel.endswith(".mzML"):  # too long to show
                    continue
                where = Path(run) / rel if part == "inputs" else Path(run) / part / rel
                print("\n".join(_text_diff(ra / where, rb / where)))
        return 1

    if args.mode == "emit":
        out = Path(args.dir)
        out.mkdir(parents=True, exist_ok=True)
        got = _measure(out / "runs", args.package_root)
        (out / "native_golden.json").write_text(_dump(got), encoding="utf-8")
        _log(f"wrote {out / 'native_golden.json'}")
        return 0

    with tempfile.TemporaryDirectory(prefix="native_golden_") as tmp:
        got = _measure(Path(tmp), args.package_root)
    if args.mode == "record":
        if got["default_model"] is not None:
            raise SystemExit(f"a {got['default_model']} is installed, so the default engine is "
                             "not the comb estimator: remove it before recording")
        GOLDEN.write_text(_dump({"about": ABOUT} | got), encoding="utf-8")
        print(f"wrote {GOLDEN.relative_to(ROOT)}: {len(_flat(got))} records")
        return 0

    expected = load_golden()
    env = not_comparable(expected.get("env") or {}, got["env"])
    diff = differences(expected, got)
    if env:
        print("note: this environment is not the recording one, so differences may come from "
              "it:\n  " + "\n  ".join(env))
    if not diff:
        print(f"native outputs as recorded: {len(_flat(got))} records")
        return 0
    print(f"native outputs differ from {GOLDEN.relative_to(ROOT)} "
          f"({len(diff)} of {len(_flat(expected))} records):")
    print("\n".join(f"  {line}" for line in diff))
    return 1


if __name__ == "__main__":
    sys.exit(main())
