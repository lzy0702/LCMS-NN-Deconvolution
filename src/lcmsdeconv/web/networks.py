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

import re

import numpy as np

#: the networks this page can run, by name: their sidecars (``nn.infer.ChargePredictor``'s
#: keys): those it packs and those loaded from files in this session (:func:`add_loaded`)
AVAILABLE: dict[str, dict] = {}
#: where each of them came from: {"file", "sha256", "loaded"} (``loaded``: from a file the user
#: chose in this session, not packed)
SOURCES: dict[str, dict] = {}
#: a loaded network's name (its file's name without .onnx), as a method names it
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,63}")
#: the views the page runs (``ChargePredictor.view``)
VIEWS = ("window", "comb")

#: the names a method uses for the latest comb estimator (``deconv.classical.make_predictor``);
#: None (the bundled model, not installed in the page) is the comb estimator as well. A given
#: comb version is ``comb@v1`` and the like (:mod:`lcmsdeconv.deconv.comb_versions`).
COMB_NAMES = (None, "comb", "none", "classical")

LABEL_ZH = {"ladder_v6_window": "v6 网络 · 窗口视图", "ladder_v6_comb": "v6 网络 · comb 视图"}


def register(networks) -> list[str]:
    """Make ``networks`` ([{"name", "info", "sha256"?}], the page's boot plan) available; returns
    their names."""
    AVAILABLE.clear()
    SOURCES.clear()
    for n in networks or []:
        name = str(n["name"])
        AVAILABLE[name] = dict(n.get("info") or {})
        SOURCES[name] = {"file": f"{name}.onnx", "sha256": n.get("sha256"), "loaded": False}
    return list(AVAILABLE)


def label_zh(name: str) -> str:
    """A network's name as the settings list shows it."""
    if name in LABEL_ZH:
        return LABEL_ZH[name]
    info = AVAILABLE.get(name) or {}
    view = {"window": "窗口视图", "comb": "comb 视图"}.get(info.get("view"), "")
    loaded = "载入的网络" if (SOURCES.get(name) or {}).get("loaded") else "网络"
    return f"{name}（{loaded}{' · ' + view if view else ''}）"


def network_input_channels(info: dict) -> int:
    """The input channels a network with sidecar ``info`` reads, as
    :class:`lcmsdeconv.nn.infer.ChargePredictor` builds its input: the four base features and
    the comb's evidence channels, then the isotope channels, then (comb view) the measured
    channel."""
    # a sidecar without iso_count: the first layout's two isotope channels
    iso = int(info.get("iso_count") or 2) if info.get("iso_channels") else 0
    return (4 + int(info.get("evidence_channels", 0) or 0) + iso
            + (1 if info.get("view") == "comb" else 0))


def check_sidecar(name: str, info_text: str) -> dict:
    """A network file's name and its sidecar's text, checked before the page opens the network:
    ``{"name", "info", "in_ch", "length", "classes"}`` with the input the page dry-runs it on
    (``in_ch`` channels of ``length`` bins) and the charge classes its output must have. Raises
    :class:`lcmsdeconv.web.api.WebError`."""
    import json

    from ..nn.constants import DOWNSAMPLE
    from .api import WebError

    def bad(message: str, message_zh: str):
        return WebError("E_INPUT", f"network {name}: {message}", f"网络 {name}：{message_zh}")

    name = str(name or "").strip()
    if name.lower().endswith(".onnx"):
        name = name[:-5]
    if not NAME_RE.fullmatch(name):
        raise WebError("E_INPUT", f"network file name {name!r}: use letters, digits and _ . + -",
                       f"网络文件名 {name!r} 无法用作名称（只能用字母、数字和 _ . + -，"
                       "不超过 64 个字符）。请改名后再载入。")
    if name.lower() in ("comb", "none", "classical") or name.lower().startswith("comb@"):
        raise bad("the name is the comb estimator's", "这个名称是峰梳估计器的，请改名后再载入。")
    if name in SOURCES and not SOURCES[name].get("loaded"):
        raise bad("a network the page packs has this name",
                  "本页已内置同名网络，请改名后再载入。")
    try:
        info = json.loads(info_text)
    except (TypeError, ValueError) as exc:
        raise bad(f"the sidecar is not JSON ({exc})", f"侧车文件不是 JSON（{exc}）。") from exc
    if not isinstance(info, dict):
        raise bad("the sidecar is not a JSON object", "侧车文件不是 JSON 对象。")
    if info.get("arch") != "ladder":
        raise bad(f"arch {info.get('arch')!r}: the page runs ladder networks only",
                  f"arch 为 {info.get('arch')!r}，网页只能运行 ladder 结构的电荷网络。")
    if info.get("view") not in VIEWS:
        raise bad(f"view {info.get('view')!r}: must be window or comb",
                  f"view 为 {info.get('view')!r}，应为 window 或 comb。")
    checks = (("z_max", 2, 200), ("in_ch", 4, 64), ("window", DOWNSAMPLE, 1 << 22))
    for key, lo, hi in checks:
        v = info.get(key)
        if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
            raise bad(f"{key} {v!r}: a whole number {lo}-{hi} is needed",
                      f"侧车文件的 {key} 为 {v!r}，应为 {lo}–{hi} 的整数。")
    if info["view"] == "window" and info["window"] % DOWNSAMPLE:
        raise bad(f"window {info['window']} is not a multiple of {DOWNSAMPLE}",
                  f"window {info['window']} 不是 {DOWNSAMPLE} 的倍数。")
    if info.get("iso_channels") and info.get("iso_count") not in (None, 2, 3):
        raise bad(f"iso_count {info.get('iso_count')!r}: 2 or 3", "iso_count 应为 2 或 3。")
    step = info.get("grid_step")
    if not isinstance(step, (int, float)) or isinstance(step, bool) or not 0 < step < 1e-2:
        raise bad(f"grid_step {step!r}", f"侧车文件的 grid_step 为 {step!r}，无法使用。")
    need = network_input_channels(info)
    if info["in_ch"] != need:
        raise bad(f"in_ch {info['in_ch']} does not match its view and isotope channels "
                  f"({need} inputs)",
                  f"侧车文件的 in_ch 为 {info['in_ch']}，与其视图和同位素通道应有的 {need} "
                  "个输入不符。")
    length = 8192 if info["view"] == "comb" else int(info["window"])
    return {"name": name, "info": info, "in_ch": need, "length": length,
            "classes": int(info["z_max"]) + 1}


def add_loaded(name: str, info: dict, sha256: str | None, file: str | None) -> dict:
    """Make a network the page has loaded from a file and checked available under ``name``
    (:func:`check_sidecar` first); returns its settings choice ``{"value", "label_zh"}``."""
    AVAILABLE[name] = dict(info)
    SOURCES[name] = {"file": file or f"{name}.onnx", "sha256": sha256, "loaded": True}
    return {"value": name, "label_zh": label_zh(name)}


def source(name: str) -> dict:
    """Where network ``name`` came from (``SOURCES``), for the result's record."""
    return dict(SOURCES.get(name) or {"file": f"{name}.onnx", "sha256": None, "loaded": False})


def is_network(model) -> bool:
    """Whether a method's ``deconvolution.model`` asks for a network (not the comb estimator,
    of any version)."""
    from ..deconv.comb_versions import is_comb

    return not is_comb(model)


def predictor(name: str, runner=None):
    """The predictor of the packed network ``name``; ``runner`` (tests) replaces the page's
    onnxruntime-web (see :meth:`lcmsdeconv.nn.infer.ChargePredictor.external`)."""
    from ..nn.infer import ChargePredictor
    from .api import WebError

    if name not in AVAILABLE:
        packed = "、".join(label_zh(n) for n in AVAILABLE) or "无"
        raise WebError(
            "E_METHOD", f"deconvolution.model: {name!r} is not a network this page packs "
                        f"({', '.join(AVAILABLE) or 'none'})",
            f"方法的「电荷读取」（deconvolution.model）为 {name}，网页版只能用峰梳估计器、本页内置的"
            f"网络或在本次会话中载入的网络（{packed}）。请在设置中改选，或先用「载入网络…」载入"
            f"{name}.onnx 及其 .json。")
    pred = ChargePredictor.external(AVAILABLE[name], runner or _page_runner(name), name)
    pred.source = source(name)
    return pred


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
