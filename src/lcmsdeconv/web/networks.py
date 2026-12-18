"""The charge networks the web page packs, run with onnxruntime-web.

The page (web/app/src/pyworker.js) packs onnxruntime-web's WebAssembly build and the GPU
package's v6 networks, and hands their sidecars to :func:`register` at start-up (through
``worker_entry.boot``). A method whose ``deconvolution.model`` names one of them is processed
with :func:`predictor`: a :class:`lcmsdeconv.nn.infer.ChargePredictor` whose network runs in the
worker's JavaScript. ``lcmsNet(name, feats, n)`` returns a Promise of the two likeliest charges
of the first ``n`` bins among the ion classes, with their renormalised probabilities and the
apex logit, computed from the logits as ``ChargePredictor._top2`` computes them; Python waits
for it with JSPI (``pyodide.ffi.run_sync``), which Chrome and Edge 137 and later have. The
features, the windows and the restrained votes are lcmsdeconv's own code, as natively.

The page's onnxruntime sums in another order than the native one (WebAssembly, one thread), so
its logits differ from the native program's in their last digits, by up to a few hundredths on
a window-view network's 131 072 bins; a bin whose two likeliest charges are that close can swap
them.
"""

from __future__ import annotations

import numpy as np

#: the networks this page packs, by name: their sidecars (``nn.infer.ChargePredictor``'s keys)
AVAILABLE: dict[str, dict] = {}

#: the names a method uses for the comb estimator (``deconv.classical.make_predictor``); None
#: (the bundled model, not installed in the page) is the comb estimator as well
COMB_NAMES = (None, "comb", "none", "classical")

LABEL_ZH = {"ladder_v6_window": "v6 网络 · 窗口视图", "ladder_v6_comb": "v6 网络 · comb 视图"}


def register(networks) -> list[str]:
    """Make ``networks`` ([{"name", "info"}], the page's boot plan) available; returns their
    names."""
    AVAILABLE.clear()
    for n in networks or []:
        AVAILABLE[str(n["name"])] = dict(n.get("info") or {})
    return list(AVAILABLE)


def is_network(model) -> bool:
    """Whether a method's ``deconvolution.model`` asks for a network (not the comb estimator)."""
    return model not in COMB_NAMES


def predictor(name: str, runner=None):
    """The predictor of the packed network ``name``; ``runner`` (tests) replaces the page's
    onnxruntime-web (see :meth:`lcmsdeconv.nn.infer.ChargePredictor.external`)."""
    from ..nn.infer import ChargePredictor
    from .api import WebError

    if name not in AVAILABLE:
        packed = "、".join(LABEL_ZH.get(n, n) for n in AVAILABLE) or "无"
        raise WebError(
            "E_METHOD", f"deconvolution.model: {name!r} is not a network this page packs "
                        f"({', '.join(AVAILABLE) or 'none'})",
            f"方法的「电荷读取」（deconvolution.model）为 {name}，网页版只能用峰梳估计器或本页内置的"
            f"网络（{packed}）。请在设置中改选。")
    return ChargePredictor.external(AVAILABLE[name], runner or _page_runner(name), name)


def _page_runner(name: str):
    """The runner that hands the features to the worker's ``lcmsNet`` and waits for it."""
    from .api import WebError

    try:
        from pyodide.ffi import can_run_sync, run_sync  # type: ignore[import-not-found]
    except ImportError:  # outside the page, or a Pyodide without JSPI support
        can_run_sync = None
    if can_run_sync is None or not can_run_sync():
        raise WebError(
            "E_METHOD", "this browser cannot run a charge network in the page (it needs "
                        "WebAssembly JavaScript Promise Integration: Chrome or Edge 137 or later)",
            "此浏览器不能在网页中运行电荷网络（需要 Chrome 或 Edge 137 及以上版本）。请升级浏览器，"
            "或在设置中把「电荷读取」改回峰梳估计器。")
    import js  # type: ignore[import-not-found]

    def run(feats: np.ndarray, n: int):
        res = run_sync(js.lcmsNet(name, feats, int(n)))
        try:
            z1 = np.frombuffer(res.z1.to_bytes(), dtype=np.int16)
            p1 = np.frombuffer(res.p1.to_bytes(), dtype=np.float32)
            z2 = np.frombuffer(res.z2.to_bytes(), dtype=np.int16)
            p2 = np.frombuffer(res.p2.to_bytes(), dtype=np.float32)
            apex = np.frombuffer(res.apex.to_bytes(), dtype=np.float32)
        finally:
            destroy = getattr(res, "destroy", None)
            if callable(destroy):
                destroy()
        return z1, p1, z2, p2, apex

    return run


def top2_from_logits(logits: np.ndarray, apex_logit: np.ndarray, n: int):
    """The page's computation of the two likeliest charges (``lcmsNet`` in pyworker.js), in
    numpy: per bin, the softmax over the ion classes 1..C-1 alone (equal to the softmax over
    every class renormalised over the ion classes), the two largest with ties to the lower
    class. For tests that check the page's arithmetic against ``ChargePredictor._top2``."""
    ion = logits[1:, :n].astype(np.float64)
    e = np.exp(ion - ion.max(axis=0, keepdims=True))
    p = e / e.sum(axis=0, keepdims=True)
    order = np.argsort(-p, axis=0, kind="stable")[:2]
    cols = np.arange(n)
    return ((order[0] + 1).astype(np.int16), p[order[0], cols].astype(np.float32),
            (order[1] + 1).astype(np.int16), p[order[1], cols].astype(np.float32),
            apex_logit[:n].astype(np.float32))
