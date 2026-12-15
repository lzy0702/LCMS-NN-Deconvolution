"""Entry point of the browser page's Python worker.

The page runs lcmsdeconv inside Pyodide in a Web Worker (web/app/src/pyworker.js). Once the
wheels are installed, the worker imports this module, calls :func:`boot` once and then
:func:`call` for each request: ``call(op, args_json)`` runs one method of
:class:`lcmsdeconv.web.api.Session` with the JSON arguments and returns
``{"ok": True, "value": ...}`` or ``{"ok": False, "error": {code, message, message_zh, detail}}``.

Inside Pyodide the reply is converted to JavaScript with ``to_js`` (dicts become plain objects,
numpy arrays become typed arrays, bytes a Uint8Array). Outside Pyodide (tests, a desktop Python)
the same functions return the Python values, so the dispatch can be exercised natively.

Progress of a long call reaches the page while Python runs: the progress callback calls the
worker's ``lcmsEvent(kind, json)`` synchronously, which posts a message to the main thread.

Pyodide's numpy has no BLAS, so a product such as ``A.T @ A`` of the fit's template matrix
(about 30 000 × 450) takes some 100 s there against 0.1 s natively. In Pyodide, :func:`boot`
therefore swaps the two Gram-matrix steps of :mod:`lcmsdeconv.deconv.nnls_solve` for versions
that form the same matrix as a sparse product (the templates are under 5 % filled) or with
scipy's BLAS (:func:`install_speedups`); the fit is otherwise the same code. Natively nothing is
swapped and nothing here changes how lcmsdeconv processes a run.
"""

from __future__ import annotations

import json
import re
import sys
import time
import traceback
from pathlib import Path
from typing import Any

IN_PYODIDE = sys.platform == "emscripten"

#: error codes of the page's API (see the page's bridge): the Chinese text shown for each when
#: the exception carries none of its own
MESSAGES_ZH = {
    "E_INPUT": "不支持此输入文件，或文件内容不完整。",
    "E_POLARITY": "无法确定部分扫描的极性，请选择极性的解读方式（正离子、负离子或按切换周期）。",
    "E_METHOD": "方法设置无效，请检查后重试。",
    "E_READ": "读取数据文件失败。",
    "E_MEM": "内存不足。请关闭其他标签页，或设置分析时间窗后重试。",
    "E_PY": "处理时发生错误。",
    "E_CANCELLED": "已取消。",
}

_session = None
_session_error: str | None = None
_events = None  # the worker's lcmsEvent(kind, json) in Pyodide; a callable in tests


def set_event_sink(fn) -> None:
    """Where progress events go outside Pyodide: fn(kind, payload_dict)."""
    global _events
    _events = fn


def _emit(kind: str, payload: dict) -> None:
    if _events is not None:
        _events(kind, payload)
        return
    if IN_PYODIDE:
        import js  # type: ignore[import-not-found]

        fn = getattr(js, "lcmsEvent", None)
        if fn is not None:
            fn(kind, json.dumps(payload, ensure_ascii=False, default=str))


def session():
    """The worker's one Session (created at the first call that needs it)."""
    global _session, _session_error
    if _session is None:
        from .api import Session

        _session = Session()
        _session_error = None
    return _session


def versions() -> dict:
    out: dict[str, Any] = {"python": sys.version.split()[0]}
    try:
        from .. import __version__

        out["lcmsdeconv"] = __version__
    except Exception:  # noqa: BLE001 - a version is informative only
        out["lcmsdeconv"] = None
    for mod in ("numpy", "scipy", "pandas", "lxml", "h5py", "pyteomics", "psims"):
        m = sys.modules.get(mod)
        if m is None:
            try:
                m = __import__(mod)
            except Exception:  # noqa: BLE001
                out[mod] = None
                continue
        v = getattr(m, "__version__", None)
        if mod == "lxml" and v is None:
            v = ".".join(str(x) for x in getattr(getattr(m, "etree", None), "LXML_VERSION", ())[:3]) or None
        out[mod] = v
    if IN_PYODIDE:
        try:
            import pyodide  # type: ignore[import-not-found]

            out["pyodide"] = getattr(pyodide, "__version__", None)
        except Exception:  # noqa: BLE001
            out["pyodide"] = None
    return out


def boot(options_json: str | None = None) -> Any:
    """Import what the first call needs, so that errors show at start-up; returns the versions
    (and ``api_error`` when lcmsdeconv.web.api cannot be imported)."""
    global _session_error
    opts = json.loads(options_json) if options_json else {}
    speedups = opts.get("speedups", IN_PYODIDE)
    installed = install_speedups() if speedups else []
    fixes = install_reader_fixes() if opts.get("reader_fixes", IN_PYODIDE) else []
    font = opts.get("font_path")
    if font and Path(font).is_file():
        import os

        os.environ.setdefault("LCMSDECONV_CJK_FONT", font)
    v = versions()
    try:
        session()
    except Exception:  # noqa: BLE001 - reported to the page; calls then fail with E_PY
        _session_error = traceback.format_exc()
        v["api_error"] = _session_error[-4000:]
    v["font"] = font if font and Path(font).is_file() else None
    v["speedups"] = installed
    v["reader_fixes"] = fixes
    if speedups and _SPEEDUP_SKIPPED:
        v["speedups_skipped"] = list(_SPEEDUP_SKIPPED)
    return _out(v)


# ------------------------------------------------------------------ WebAssembly speed-ups
#: SHA-256 (first 16 hex digits) of the source of each function :func:`install_speedups`
#: replaces, as the replacement was written against. A changed original is left in place.
_SPEEDUP_SOURCES = {
    "weighted_nnls": "1c7659f389f306c3",
    "_weighted_nnls": "7c38d51493de7d2f",
}
_SPEEDUP_SKIPPED: list[str] = []
#: templates filled below this fraction are multiplied as sparse matrices
SPARSE_FILL = 0.05


def gram(Aw):
    """``(Aw.T @ Aw, S)``: the Gram matrix without numpy's matmul, and the sparse copy of
    ``Aw`` it was formed from (None when ``Aw`` was dense enough for scipy's BLAS)."""
    import numpy as np

    if Aw.ndim != 2 or Aw.dtype != np.float64 or Aw.size == 0:
        return Aw.T @ Aw, None
    if np.count_nonzero(Aw) <= SPARSE_FILL * Aw.size:
        from scipy import sparse

        S = sparse.csc_matrix(Aw)
        return np.asarray((S.T @ S).toarray()), S
    from scipy.linalg import blas

    g = np.triu(blas.dsyrk(1.0, Aw, trans=1, lower=0))
    return g + np.triu(g, 1).T, None


def _source_key(fn) -> str | None:
    import hashlib
    import inspect

    try:
        return hashlib.sha256(inspect.getsource(fn).encode()).hexdigest()[:16]
    except (OSError, TypeError):
        return None


def install_speedups() -> list[str]:
    """Replace :func:`lcmsdeconv.deconv.nnls_solve.weighted_nnls` and its helper by copies
    that form the Gram matrix with :func:`gram` (and rebind modules that imported the public
    one). A function whose source no longer matches :data:`_SPEEDUP_SOURCES` is kept as it is
    and listed in ``_SPEEDUP_SKIPPED``. Returns the names replaced; calling it again is a no-op."""
    import numpy as np

    from ..deconv import nnls_solve as ns

    if getattr(ns, "_web_speedups", None) is not None:
        return list(ns._web_speedups)
    _SPEEDUP_SKIPPED.clear()
    orig_public, orig_helper = ns.weighted_nnls, ns._weighted_nnls
    for name, fn in (("weighted_nnls", orig_public), ("_weighted_nnls", orig_helper)):
        if _source_key(fn) != _SPEEDUP_SOURCES[name]:
            _SPEEDUP_SKIPPED.append(name)
    done: list[str] = []

    if "_weighted_nnls" not in _SPEEDUP_SKIPPED:
        def _weighted_nnls(A, b, w, ridge, maxiter_factor):
            if w is not None:
                Aw = A * w[:, None]
                bw = b * w
            else:
                Aw, bw = A, b
            n = Aw.shape[1]
            if Aw.shape[0] <= 2 * n:  # already small; solve directly
                try:
                    x, _ = ns.nnls(Aw, bw, maxiter=maxiter_factor * n)
                    return x, None
                except Exception:  # noqa: BLE001 - as the original
                    return np.zeros(n), None
            g, S = gram(Aw)
            rhs = np.asarray(S.T @ bw) if S is not None else Aw.T @ bw
            scale = float(np.trace(g)) / max(n, 1)
            if not np.isfinite(scale) or scale <= 0:
                return np.zeros(n), g
            for extra in (ridge, 1e-8, 1e-6, 1e-4):
                try:
                    lower = ns.cholesky(g + extra * scale * np.eye(n), lower=True)
                    d = ns.solve_triangular(lower, rhs, lower=True)
                    x, _ = ns.nnls(lower.T, d, maxiter=maxiter_factor * n)
                    return x, g
                except (ns.LinAlgError, ValueError):
                    continue
            try:
                x, _ = ns.nnls(Aw, bw, maxiter=maxiter_factor * n)
                return x, g
            except Exception:  # noqa: BLE001 - as the original
                return np.zeros(n), g

        _weighted_nnls.__doc__ = orig_helper.__doc__
        ns._weighted_nnls = _weighted_nnls
        done.append("_weighted_nnls")

    if "weighted_nnls" not in _SPEEDUP_SKIPPED:
        def weighted_nnls(A, b, w=None, ridge: float = 1e-10, maxiter_factor: int = 10,
                          return_gram: bool = False):
            if A.size == 0:
                x = np.zeros(A.shape[1] if A.ndim == 2 else 0)
                return (x, np.zeros((x.size, x.size))) if return_gram else x
            x, g = ns._weighted_nnls(A, b, w, ridge, maxiter_factor)
            if not return_gram:
                return x
            if g is None:
                g, _ = gram(A * w[:, None] if w is not None else A)
            return x, g

        weighted_nnls.__doc__ = orig_public.__doc__
        weighted_nnls.__wrapped__ = orig_public  # type: ignore[attr-defined]
        for mod in list(sys.modules.values()):
            if getattr(mod, "__name__", "").startswith("lcmsdeconv") and \
                    getattr(mod, "weighted_nnls", None) is orig_public:
                mod.weighted_nnls = weighted_nnls
        done.append("weighted_nnls")
    ns._web_speedups = tuple(done)
    return done


# ------------------------------------------------------------------ reader fix
#: SHA-256 (first 16 hex digits) of pyteomics' ``mzmlb.HDF5ByteBuffer._read`` as the fix below
#: was written against (pyteomics 5.0.2); another version is left as it is.
_READ_SOURCE = "50edd630c3c82646"


def install_reader_fixes() -> list[str]:
    """Make pyteomics' mzMLb byte stream advance by the bytes it returned.

    ``HDF5ByteBuffer._read`` moves its offset by the number of bytes asked for, also when the
    mzML document ends sooner. ``io.BufferedReader`` takes the raw stream's ``tell()`` as true,
    so once a buffered read runs past the end of the document (Python 3.14's buffer is 128 KiB,
    and so are Pyodide's) the reader's idea of where its buffer starts is off by the overshoot,
    and the parser, sent back to the start, reads from the middle of the document: an mzMLb file
    whose XML is under 128 KiB then fails with "Start tag expected". With the offset moved by
    the bytes read, the stream is the same document. Returns the names replaced (none when
    pyteomics is missing or its function differs from the one this was written against)."""
    try:
        from pyteomics import mzmlb
    except Exception:  # noqa: BLE001 - no mzMLb support to fix
        return []
    cls = getattr(mzmlb, "HDF5ByteBuffer", None)
    fn = getattr(cls, "_read", None)
    if fn is None or getattr(fn, "_web_fixed", False):
        return ["HDF5ByteBuffer._read"] if fn is not None else []
    if _source_key(fn) != _READ_SOURCE:
        return []
    import numpy as np

    def _read(self, n=-1):
        if n == -1:
            n = self.size + 1
        dat = bytearray(np.array(self.buffer[self.offset:self.offset + n]))
        self.offset += len(dat)
        return dat

    _read.__doc__ = fn.__doc__
    _read._web_fixed = True  # type: ignore[attr-defined]
    cls._read = _read
    return ["HDF5ByteBuffer._read"]


# ------------------------------------------------------------------ errors
def error_info(exc: BaseException) -> dict:
    """{code, message, message_zh, detail} for an exception: as lcmsdeconv.web.api words it
    where that module is there, else the exception's own code and Chinese text where it has
    them, else a code chosen by its type."""
    try:
        from .api import error_info as api_error_info

        d = api_error_info(exc)
        if isinstance(d, dict) and str(d.get("code", "")).startswith("E_"):
            d = plain(d)
            if not d.get("detail"):
                d["detail"] = "".join(traceback.format_exception(type(exc), exc,
                                                                 exc.__traceback__))[-8000:]
            return d
    except Exception:  # noqa: BLE001 - fall back to the wording below
        pass
    code = getattr(exc, "code", None)
    if not (isinstance(code, str) and code.startswith("E_")):
        code = _code_for(exc)
    message = str(exc) or type(exc).__name__
    zh = getattr(exc, "message_zh", None) or MESSAGES_ZH.get(code, MESSAGES_ZH["E_PY"])
    detail = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    return {"code": code, "message": f"{type(exc).__name__}: {message}"[:2000],
            "message_zh": zh, "detail": detail[-8000:]}


def _code_for(exc: BaseException) -> str:
    names = {c.__name__ for c in type(exc).__mro__}
    if isinstance(exc, MemoryError):
        return "E_MEM"
    if "PolaritySettingError" in names:
        return "E_METHOD"
    if "PolarityError" in names:
        return "E_POLARITY"
    if "MethodError" in names or "ValidationError" in names:
        return "E_METHOD"
    if names & {"VocabularyError", "XMLSyntaxError", "OSError", "EOFError", "BadZipFile",
                "UnicodeDecodeError"}:
        return "E_READ"
    return "E_PY"


# ------------------------------------------------------------------ conversion
_NUMERIC_KINDS = {"f": "float", "i": "int", "u": "uint", "b": "bool"}
_TYPED = {("f", 8), ("f", 4), ("i", 1), ("i", 2), ("i", 4), ("u", 1), ("u", 2), ("u", 4)}


def plain(value: Any) -> Any:
    """``value`` with numpy scalars as Python numbers, 64-bit integer and boolean arrays as
    float64 / uint8 arrays, tuples and sets as lists, paths as strings and bytes-likes as bytes;
    float and small-integer numpy arrays stay arrays (typed arrays in the page)."""
    try:
        import numpy as np
    except Exception:  # noqa: BLE001
        np = None
    if value is None or isinstance(value, (bool, int, float, str)):
        if np is not None and isinstance(value, np.generic):
            return value.item()
        return value
    if isinstance(value, dict):
        return {str(k) if not isinstance(k, str) else k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return [plain(v) for v in sorted(value, key=repr)]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value)
    if np is not None:
        if isinstance(value, np.generic):
            return value.item()
        if isinstance(value, np.ndarray):
            a = value
            if a.dtype.kind == "b":
                a = a.astype(np.uint8)
            elif a.dtype.kind in "iu" and (a.dtype.kind, a.dtype.itemsize) not in _TYPED:
                a = a.astype(np.float64)
            elif a.dtype.kind == "f" and a.dtype.itemsize not in (4, 8):
                a = a.astype(np.float64)
            elif a.dtype.kind not in "fiu":
                return plain(a.tolist())
            if a.ndim != 1:
                return [plain(x) for x in a]
            return np.ascontiguousarray(a)
    if hasattr(value, "to_dict"):
        return plain(value.to_dict())
    return str(value)


def _out(value: Any) -> Any:
    """The value for the page: plain Python here, a JavaScript object inside Pyodide."""
    value = plain(value)
    if not IN_PYODIDE:
        return value
    import js  # type: ignore[import-not-found]
    from pyodide.ffi import to_js  # type: ignore[import-not-found]

    def default(obj, _convert, _cache):
        if isinstance(obj, _Arr):
            a = obj.a
            if isinstance(a, bytes):
                u8 = js.Uint8Array.new(len(a))
                if len(a):
                    u8.assign(a)
                return u8
            return _typed(a)
        return str(obj)

    return to_js(_wrap_arrays(value), dict_converter=js.Object.fromEntries,
                 default_converter=default, create_pyproxies=False)


class _Arr:
    """A numpy array or bytes to be copied into a fresh typed array (never a view into the heap)."""

    __slots__ = ("a",)

    def __init__(self, a):
        self.a = a


def _wrap_arrays(v: Any) -> Any:
    try:
        import numpy as np
    except Exception:  # noqa: BLE001
        np = None
    if isinstance(v, dict):
        return {k: _wrap_arrays(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_wrap_arrays(x) for x in v]
    if isinstance(v, bytes) or (np is not None and isinstance(v, np.ndarray)):
        return _Arr(v)
    return v


def _typed(a):
    import js  # type: ignore[import-not-found]

    ctor = {("f", 8): js.Float64Array, ("f", 4): js.Float32Array, ("i", 1): js.Int8Array,
            ("i", 2): js.Int16Array, ("i", 4): js.Int32Array, ("u", 1): js.Uint8Array,
            ("u", 2): js.Uint16Array, ("u", 4): js.Uint32Array}[(a.dtype.kind, a.dtype.itemsize)]
    t = ctor.new(len(a))
    if len(a):
        t.assign(a)
    return t


# ------------------------------------------------------------------ dispatch
_REGION = re.compile(r"deconvolving region (\S+) \(([-\d.]+)-([-\d.]+) min\)")


def _progress_cb(op: str, t0: float):
    def progress(text) -> None:
        ev: dict[str, Any] = {"text": str(text), "t_ms": round((time.perf_counter() - t0) * 1000)}
        m = _REGION.search(str(text))
        if m:
            ev["stage"] = "region"
            ev["region"] = m.group(1)
            ev["rt"] = [float(m.group(2)), float(m.group(3))]
        elif "adduct evidence" in str(text):
            ev["stage"] = "adducts"
        _emit("progress", ev)
    return progress


def dispatch(op: str, args: dict) -> Any:
    """Run one operation on the Session; returns a Python value."""
    s = session()
    a = args or {}
    if op == "methods":
        return s.methods()
    if op == "settings":
        return s.settings(a.get("method_yaml"))
    if op == "open_run":
        return s.open_run(a["path"], uv_csv=a.get("uv_csv"), aliases=a.get("aliases"),
                          assume_polarity=a.get("assume_polarity"))
    if op == "viewstore":
        return s.viewstore()
    if op == "process":
        t0 = time.perf_counter()
        rt = a.get("rt_window")
        return s.process(a["method_yaml"], overrides=a.get("overrides") or None,
                         merge_adduct_forms=a.get("merge_adduct_forms"),
                         split_isobaric_forms=a.get("split_isobaric_forms"),
                         rt_window=tuple(rt) if rt is not None else None,
                         progress=_progress_cb(op, t0))
    if op == "target":
        return s.target(a.get("spec") or {})
    if op == "match_target":
        return s.match_target(a.get("spec") or {}, tol_da=a.get("tol_da"),
                              tol_ppm=a.get("tol_ppm"))
    if op == "final_results":
        return s.final_results(a.get("review") or {}, a.get("options") or {})
    if op == "export":
        filename, mime, data = s.export(a["kind"], a.get("review") or {}, a.get("options") or {})
        if isinstance(data, str):
            data = data.encode("utf-8")
        return {"filename": filename, "mime": mime, "bytes": bytes(data)}
    if op == "ping":
        return {"pong": True, "args": a}
    # any other public Session method, called with the arguments by name
    fn = getattr(s, op, None) if re.fullmatch(r"[a-z][a-z0-9_]*", op or "") else None
    if callable(fn):
        return fn(**a)
    raise ValueError(f"unknown operation {op!r}")


def call(op: str, args_json: str | None = None) -> Any:
    """One request from the page: ``{"ok": True, "value": ...}`` or ``{"ok": False, "error": ...}``
    (converted for JavaScript inside Pyodide)."""
    try:
        args = json.loads(args_json) if args_json else {}
        value = dispatch(op, args)
        reply = {"ok": True, "value": value}
    except BaseException as exc:  # noqa: BLE001 - every failure goes back to the page
        if isinstance(exc, (KeyboardInterrupt, SystemExit)) and not IN_PYODIDE:
            raise
        reply = {"ok": False, "error": error_info(exc)}
    try:
        return _out(reply)
    except Exception as exc:  # noqa: BLE001 - a value that cannot be converted
        return _out({"ok": False, "error": error_info(exc)})
