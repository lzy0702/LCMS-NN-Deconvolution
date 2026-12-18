"""The charge networks of the web page (lcmsdeconv.web.networks): a predictor whose network runs
elsewhere reads a spectrum as the native predictor does, the page's arithmetic on the logits
(top2_from_logits, which pyworker.js's net_core.js mirrors) equals ChargePredictor._top2, and
the page processes a run with a packed network as the native program does with the same
network. Small untrained LadderNets exported to ONNX stand in for the v6 networks."""

from __future__ import annotations

import json

import numpy as np
import pytest

from lcmsdeconv.chem.instrument import InstrumentModel
from lcmsdeconv.nn.grid import LogMzGrid
from lcmsdeconv.web import networks

W_COMB = 131072
W_WINDOW = 8192


def _export(tmp_path, view: str):
    """A small LadderNet of ``view`` with isotope channels, exported to ONNX with its sidecar."""
    torch = pytest.importorskip("torch")
    pytest.importorskip("onnxruntime")
    from lcmsdeconv.nn.export import export_onnx
    from lcmsdeconv.nn.model import build_model
    from lcmsdeconv.nn.train import TrainConfig, _save

    window = W_COMB if view == "comb" else W_WINDOW
    in_ch = 4 + 3 + (1 if view == "comb" else 0)
    torch.manual_seed(1)
    model = build_model("small", 100, in_ch, arch="ladder", window=window, iso=True, view=view)
    with torch.no_grad():
        for p in model.parameters():
            p.add_(0.05 * torch.randn_like(p))
    ckpt = tmp_path / f"{view}.pt"
    _save(ckpt, model.state_dict(), TrainConfig(arch="ladder", model_size="small", window=window,
                                                iso_channels=True, view=view),
          in_ch, None, None, "charge_acc_given_ion")
    onnx_path = export_onnx(ckpt, tmp_path / f"net_{view}.onnx")
    return onnx_path, json.loads(onnx_path.with_suffix(".json").read_text())


def _ort_runner(onnx_path, calls=None):
    """What the page's lcmsNet does, with the native onnxruntime: the network on the features,
    then the two likeliest charges of the first n bins (top2_from_logits)."""
    import onnxruntime as ort

    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])

    def run(feats, n):
        assert feats.dtype == np.float32 and feats.flags.c_contiguous
        if calls is not None:
            calls.append(feats.shape)
        logits, apex = sess.run(None, {"features": feats[None]})
        return networks.top2_from_logits(logits[0], apex[0, 0], n)

    return run


def _spectrum(grid: LogMzGrid, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    y = np.zeros(grid.size)
    for b in rng.integers(0, grid.size - 10, 400):
        y[b:b + 3] = rng.uniform(20.0, 2000.0)
    return y


@pytest.fixture
def registered():
    yield networks.AVAILABLE
    networks.register([])


@pytest.mark.parametrize("view", ["comb", "window"])
def test_a_network_run_elsewhere_reads_as_the_native_predictor(tmp_path, view, registered):
    from lcmsdeconv.nn.infer import ChargePredictor

    onnx_path, side = _export(tmp_path, view)
    assert networks.register([{"name": "tnet", "info": side}]) == ["tnet"]
    orbi = InstrumentModel("orbitrap", 140000.0)
    native = ChargePredictor(onnx_path, instrument=orbi)
    calls = []
    ext = networks.predictor("tnet", runner=_ort_runner(onnx_path, calls))
    ext.instrument = orbi
    assert ext.backend == "external"
    for k in ("view", "window", "iso_channels", "iso_count", "grid_step", "z_max", "iso_by_method"):
        assert getattr(ext, k) == getattr(native, k), k
    grid = LogMzGrid(300.0, 2200.0, 2e-5, 1)
    y = _spectrum(grid)
    a = native.predict_grid(grid, y, 1.0)
    b = ext.predict_grid(grid, y, 1.0)
    if view == "window":
        assert grid.size > W_WINDOW and len(calls) > 1  # windows, each run elsewhere
    else:
        assert len(calls) == 1
    # the same logits; the probabilities in float64 (page) or float32 (native) softmax: a bin
    # whose two likeliest charges tie to the last digit may swap them
    same = a.top1_z == b.top1_z
    assert same.mean() > 0.9999, (~same).sum()
    np.testing.assert_allclose(a.top1_p[same], b.top1_p[same], atol=2e-5)
    both = same & (a.top2_z == b.top2_z)
    np.testing.assert_allclose(a.top2_p[both], b.top2_p[both], atol=2e-5)
    np.testing.assert_allclose(a.apex, b.apex, atol=1e-6)


def test_the_pages_arithmetic_is_the_native_predictors(tmp_path):
    """top2_from_logits (the page's, in numpy) against ChargePredictor._top2 on the same
    logits, including the bins past n and ties."""
    from lcmsdeconv.nn.infer import ChargePredictor

    rng = np.random.default_rng(3)
    C, L, n = 101, 640, 600
    logits = rng.normal(0.0, 3.0, (C, L)).astype(np.float32)
    logits[:, 5] = 0.0  # every class tied: the lowest two charges
    logits[7, 9] = logits[3, 9] = 40.0  # a tie of two: the lower charge first
    apex = rng.normal(0.0, 1.0, L).astype(np.float32)
    pred = ChargePredictor.external({"arch": "ladder", "view": "comb"}, None, "x")
    pred.backend = "onnx"
    pred._run = lambda feats: (logits, apex)
    want = pred._top2(np.zeros((8, L), np.float32), n)
    got = networks.top2_from_logits(logits, apex, n)
    assert [len(g) for g in got] == [n] * 5
    np.testing.assert_array_equal(got[0], want[0])
    np.testing.assert_allclose(got[1], want[1], atol=1e-6)
    np.testing.assert_allclose(got[3], want[3], atol=1e-6)
    keep = np.ones(n, bool)
    keep[[5, 9]] = False  # native argsort is not stable on exact ties
    np.testing.assert_array_equal(got[2][keep], want[2][keep])
    assert (got[0][5], got[2][5]) == (1, 2) and (got[0][9], got[2][9]) == (3, 7)
    np.testing.assert_array_equal(got[4], apex[:n])


def test_unknown_and_comb_names(registered):
    from lcmsdeconv.web.api import WebError

    networks.register([{"name": "ladder_v6_comb", "info": {"arch": "ladder", "view": "comb"}}])
    for comb in (None, "comb", "none", "classical"):
        assert not networks.is_network(comb)
    assert networks.is_network("ladder_v6_window")
    with pytest.raises(WebError) as e:
        networks.predictor("ladder_v6_window")
    assert e.value.code == "E_METHOD" and "峰梳估计器" in e.value.message_zh
    assert "v6 网络 · comb 视图" in e.value.message_zh
    # outside the page (no JSPI) the page's own runner is refused with a message to act on
    with pytest.raises(WebError) as e:
        networks.predictor("ladder_v6_comb")
    assert e.value.code == "E_METHOD" and "Chrome" in e.value.message_zh


def test_a_named_network_is_looked_up_where_networks_are_installed(tmp_path, monkeypatch):
    from lcmsdeconv.nn import infer

    monkeypatch.setattr(infer, "MODELS_DIR", tmp_path)
    with pytest.raises(FileNotFoundError, match="GPU package"):
        infer.resolve_model("ladder_v6_comb")
    (tmp_path / "ladder_v6_comb.onnx").write_bytes(b"")
    assert infer.resolve_model("ladder_v6_comb") == tmp_path / "ladder_v6_comb.onnx"
    assert infer.resolve_model("runs/x.onnx") == infer.Path("runs/x.onnx")
    assert infer.resolve_model(None) is None


def test_the_settings_offer_the_comb_versions_and_both_networks():
    from lcmsdeconv.deconv import comb_versions as cv
    from lcmsdeconv.settings_meta import SPEC

    row = SPEC["deconvolution.model"]
    combs = [f"comb@{v}" for v in reversed(cv.BUILTIN)][:cv.WEB_LISTED]
    assert [c["value"] for c in row["choices_fn"]()] == [None, "comb", *combs,
                                                          "ladder_v6_window", "ladder_v6_comb"]
    assert not row.get("advanced") and row["doc"] == "charge-reader"
    assert cv.WEB_LISTED == 4 and "comb@v1" in combs and "comb@v2" in combs


def test_comb_versions_are_not_networks():
    for comb in ("comb@v1", "comb@v2", "comb@old-tuned", "/x/comb_v1.json"):
        assert not networks.is_network(comb)


def _sidecar(view="comb", **kw):
    info = {"z_max": 100, "model_size": "full", "in_ch": 8 if view == "comb" else 7,
            "evidence_channels": 0, "arch": "ladder", "singly_charged": "keep",
            "grid_step": 2e-05, "window": 131072, "active_top": 24576, "iso_channels": True,
            "iso_count": 3, "iso_by_method": True, "view": view}
    info.update(kw)
    return info


@pytest.fixture
def clean_networks():
    saved = dict(networks.AVAILABLE), dict(networks.SOURCES)
    yield
    networks.AVAILABLE.clear()
    networks.AVAILABLE.update(saved[0])
    networks.SOURCES.clear()
    networks.SOURCES.update(saved[1])


def test_a_network_sidecar_is_checked_before_the_page_opens_it(clean_networks):
    import json

    from lcmsdeconv.web.api import Session, WebError

    networks.register([{"name": "ladder_v6_window", "info": _sidecar("window"),
                        "sha256": "ab" * 32}])
    s = Session()
    c = s.check_network("ladder_v7_comb.onnx", json.dumps(_sidecar("comb")))
    assert (c["name"], c["in_ch"], c["length"], c["classes"]) == ("ladder_v7_comb", 8, 8192, 101)
    c = s.check_network("v7w", json.dumps(_sidecar("window", z_max=60)))
    assert (c["in_ch"], c["length"], c["classes"]) == (7, 131072, 61)
    refused = [
        ("ladder_v6_window", _sidecar("window"), "同名"),         # a packed network's name
        ("comb", _sidecar(), "峰梳"),                             # the comb's name
        ("x y", _sidecar(), "文件名"),                            # not a usable name
        ("x", _sidecar(in_ch=7), "in_ch"),                        # channels: comb view needs 8
        ("x", _sidecar("window", in_ch=8), "in_ch"),
        ("x", _sidecar(iso_channels=False), "in_ch"),             # 4 + measured = 5
        ("x", _sidecar(view="tile"), "view"),
        ("x", _sidecar(arch="unet"), "ladder"),
        ("x", _sidecar(z_max="100"), "z_max"),
        ("x", _sidecar("window", window=1000), "window"),
        ("x", _sidecar(grid_step=None), "grid_step"),
    ]
    for name, info, why in refused:
        with pytest.raises(WebError) as e:
            s.check_network(name, json.dumps(info))
        assert e.value.code == "E_INPUT" and why in e.value.message_zh, (name, why)
    with pytest.raises(WebError):
        s.check_network("x", "{not json")
    # the first layout (no iso_count): two isotope channels
    side = _sidecar("window", in_ch=6)
    del side["iso_count"]
    assert s.check_network("v5", json.dumps(side))["in_ch"] == 6


def test_a_loaded_network_is_offered_and_recorded(clean_networks):
    from lcmsdeconv.provenance import describe_estimator
    from lcmsdeconv.settings_meta import SPEC
    from lcmsdeconv.web.api import Session

    networks.register([{"name": "ladder_v6_window", "info": _sidecar("window"),
                        "sha256": "ab" * 32}])
    s = Session()
    choice = s.add_network("ladder_v7_comb", _sidecar("comb"), sha256="cd" * 32,
                           file="ladder_v7_comb.onnx")
    assert choice == {"value": "ladder_v7_comb",
                      "label_zh": "ladder_v7_comb（载入的网络 · comb 视图）"}
    values = [c["value"] for c in SPEC["deconvolution.model"]["choices_fn"]()]
    assert values[-1] == "ladder_v7_comb" and networks.is_network("ladder_v7_comb")
    assert [c["value"] for c in s.charge_readers()["choices"]] == values
    pred = networks.predictor("ladder_v7_comb", runner=lambda feats, n: None)
    rec = describe_estimator(pred)[0]
    assert rec == {"kind": "network", "backend": "onnxruntime-web", "file": "ladder_v7_comb.onnx",
                   "sha256": "cd" * 32, "loaded": True, "view": "comb",
                   "isotope_channels": True, "z_max": 100}
    packed = describe_estimator(networks.predictor("ladder_v6_window",
                                                   runner=lambda feats, n: None))[0]
    assert packed["sha256"] == "ab" * 32 and packed["loaded"] is False


def test_the_page_processes_a_run_with_a_packed_network_as_natively(tmp_path, monkeypatch,
                                                                       registered):
    """Session.process with deconvolution.model naming a packed network: the network runs
    through the page's runner (here the native onnxruntime), and the species are the native
    program's with the same network."""
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.process import process_run
    from lcmsdeconv.web.api import Session

    from .test_web_api import _synth

    onnx_path, side = _export(tmp_path, "comb")
    networks.register([{"name": "ladder_v6_comb", "info": side}])
    calls = []
    monkeypatch.setattr(networks, "_page_runner", lambda name: _ort_runner(onnx_path, calls))
    run_file = _synth(tmp_path / "run")
    s = Session()
    s.open_run(str(run_file))
    yaml = next(m for m in s.methods() if m["name"] == "rplc_pos_protein")["yaml"]
    b = s.process(yaml, overrides={"deconvolution.model": "ladder_v6_comb"})
    assert calls, "the network ran through the page's runner"
    assert "model: ladder_v6_comb" in b["method"]["yaml"]
    page = sorted(float(x["mass"]) for x in json.loads(b["files"]["results.json"])["species"])

    from lcmsdeconv.io.mzml import read_mzml

    meth = Method.load("rplc_pos_protein")
    res = process_run(read_mzml(run_file), meth, model_path=str(onnx_path), provenance=False)
    nat = sorted(float(sp.mass) for sp in res.species)
    assert len(page) == len(nat)
    np.testing.assert_allclose(page, nat, rtol=2e-6)
