"""Both LadderNet views in one training process (lcmsdeconv.nn.train.train_views), the blocking
wait for the GPU, and the wall-clock limit."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

torch = pytest.importorskip("torch")

ROOT = Path(__file__).resolve().parents[1]


def _synth():
    from lcmsdeconv.synth.compounds import ClassConfig
    from lcmsdeconv.synth.config import SynthConfig

    return SynthConfig(classes=[ClassConfig("ps_rna", (3000.0, 6000.0))], mode="iprp",
                       polarity=-1, instrument_kind="orbitrap",
                       resolution_range=(100000.0, 150000.0))


#: the views as train_all trains them on a GPU too small for all charges at once in both:
#: the window view all at once, the comb view in chunks
VIEWS = (("window", None), ("comb", 16))


def _cfg(view: str, out: Path, chunk, **kw):
    from lcmsdeconv.nn.train import TrainConfig

    base = dict(arch="ladder", model_size="small", epochs=2, train_len=4, val_len=2,
                batch_size=2, num_workers=0, threads=1, out=str(out), log_every=1,
                window=16384, iso_channels=True, view=view, head_chunk=chunk,
                fresh_each_epoch=True, device="cpu", restart=True)
    base.update(kw)
    return TrainConfig(**base)


@pytest.fixture
def losses(monkeypatch):
    """Every training step's losses (loss, ce, heat), by the loss function that computed them:
    each network of a run has its own."""
    from lcmsdeconv.nn.losses import ChargeLoss

    seen: list = []
    real = ChargeLoss.forward

    def recording(self, out, batch):
        res = real(self, out, batch)
        if torch.is_grad_enabled():  # training steps, not validation
            seen.append((id(self), [float(res[k]) for k in ("loss", "ce", "heat")]))
        return res

    monkeypatch.setattr(ChargeLoss, "forward", recording)
    return seen


def _by_net(seen: list) -> list:
    ids = list(dict.fromkeys(i for i, _l in seen))
    return [[v for i, v in seen if i == k] for k in ids]


def _state(out: Path) -> dict:
    return torch.load(out.with_suffix(".resume.pt"), weights_only=False)


def _same_tensors(a: dict, b: dict) -> bool:
    return a.keys() == b.keys() and all(torch.equal(a[k], b[k]) for k in a)


def _same_run(one: Path, two: Path) -> None:
    """The run of ``two`` left what the run of ``one`` left: weights, moving average, optimiser
    state, history and the best checkpoint, bit for bit."""
    a, b = _state(one), _state(two)
    assert _same_tensors(a["model"], b["model"])
    assert _same_tensors(a["ema"], b["ema"])
    assert a["opt"]["state"].keys() == b["opt"]["state"].keys()
    for k in a["opt"]["state"]:
        assert _same_tensors(a["opt"]["state"][k], b["opt"]["state"][k])
    for h1, h2 in zip(a["history"], b["history"], strict=True):
        assert h1["train_loss"] == h2["train_loss"] and h1["best"] == h2["best"]
        assert h1["ema"]["val_loss"] == h2["ema"]["val_loss"]
        assert h1["live"]["val_loss"] == h2["live"]["val_loss"]
    assert (a["epoch"], a["step"], a["best_epoch"]) == (b["epoch"], b["step"], b["best_epoch"])
    assert a["comb"]["charge_acc_given_ion"] == b["comb"]["charge_acc_given_ion"]
    ca, cb = torch.load(one, weights_only=False), torch.load(two, weights_only=False)
    assert _same_tensors(ca["state_dict"], cb["state_dict"])


def test_both_views_in_one_process_train_as_two_runs_of_one_view(tmp_path, losses):
    """One stream of spectra, a step of each network per batch: each network computes the same
    loss at every step, and ends with the same weights, moving average, optimiser state,
    validation history and checkpoint, as a run of its view alone from the same seed. The
    window view's features are the comb view's without the measured channel (the last), the
    labels are the same, the networks start from the same random state, and nothing random
    happens in a training step."""
    from lcmsdeconv.nn.train import train, train_views

    alone = []
    for view, chunk in VIEWS:
        torch.manual_seed(0)
        losses.clear()
        train(_cfg(view, tmp_path / f"one_{view}.pt", chunk), synth_config=_synth())
        alone.append([v for _i, v in losses])
    torch.manual_seed(0)
    losses.clear()
    outs = [tmp_path / f"two_{view}.pt" for view, _c in VIEWS]
    results = train_views([_cfg(view, out, chunk) for (view, chunk), out in zip(VIEWS, outs)],
                          synth_config=_synth())
    together = _by_net(losses)
    assert [len(x) for x in alone] == [4, 4]  # 2 epochs of 2 steps
    assert together == alone  # every step's loss, ce and heat, bit for bit
    for (view, _c), out in zip(VIEWS, outs):
        _same_run(tmp_path / f"one_{view}.pt", out)
        status = json.loads(out.with_suffix(".status.json").read_text())
        assert status["stop_reason"] == "finished" and status["epochs_done"] == 2
        assert status["trained_with"] == [o.name for o in outs if o != out]
    assert [m.view for m, _h in results] == ["window", "comb"]
    assert [m.head_chunk for m, _h in results] == [None, 16]


def test_a_run_of_both_views_stops_at_its_time_limit_and_resumes_both(tmp_path, losses):
    """The wall-clock limit stops the process after a step, both states saved with the reason;
    resumed (any limit or none), both networks finish as an uninterrupted run of both does."""
    from lcmsdeconv.nn.train import train_views

    whole = [tmp_path / f"whole_{view}.pt" for view, _c in VIEWS]
    torch.manual_seed(0)
    train_views([_cfg(v, o, c) for (v, c), o in zip(VIEWS, whole)], synth_config=_synth())
    outs = [tmp_path / f"cut_{view}.pt" for view, _c in VIEWS]
    torch.manual_seed(0)
    train_views([_cfg(v, o, c, max_hours=1e-9) for (v, c), o in zip(VIEWS, outs)],
                synth_config=_synth())
    script = _script()
    for out in outs:
        state = _state(out)
        assert (state["epoch"], state["step"], state["stop_reason"]) == (0, 1, "time_limit")
        status = json.loads(out.with_suffix(".status.json").read_text())
        assert status["stop_reason"] == "time_limit"
        limit = status["time_limit"]
        assert (limit["hours"], limit["epochs_done"], limit["checkpoint_epoch"]) == (1e-9, 0, None)
        assert "no checkpoint yet" in limit["message"]
        assert "--resume continues from epoch 0, step 1" in limit["message"]
        assert script.exit_code(out) == script.TIME_LIMIT == 6
    assert script.run_exit_code(outs) == 6
    torch.manual_seed(123)  # the resumed networks come from their states, not this
    train_views([_cfg(v, o, c, restart=False, resume=True) for (v, c), o in zip(VIEWS, outs)],
                synth_config=_synth())
    for done, out in zip(whole, outs):
        _same_run(done, out)
        assert _state(out)["stop_reason"] == "finished"
    assert script.run_exit_code(outs) == 0


def test_a_single_view_state_resumes_beside_a_fresh_view(tmp_path):
    """Two resume paths of a joint process: a state saved by a run of one view (an earlier
    package, or --one-at-a-time) resumes beside the other view, which keeps its own single-run
    synth fingerprint; and the views start at different steps (the window view at step 1, the
    comb view afresh at step 0), so the one ahead skips the batches it has trained. Both end as
    an uninterrupted run of both, bit for bit."""
    from lcmsdeconv.nn.train import train, train_views

    whole = [tmp_path / f"whole_{view}.pt" for view, _c in VIEWS]
    torch.manual_seed(0)
    train_views([_cfg(v, o, c) for (v, c), o in zip(VIEWS, whole)], synth_config=_synth())
    outs = [tmp_path / f"cut_{view}.pt" for view, _c in VIEWS]
    (wv, wc), (cv, cc) = VIEWS
    torch.manual_seed(0)
    train(_cfg(wv, outs[0], wc, max_hours=1e-9), synth_config=_synth())  # the window view alone
    state = _state(outs[0])
    assert (state["epoch"], state["step"], state["stop_reason"]) == (0, 1, "time_limit")
    assert not outs[1].with_suffix(".resume.pt").exists()
    torch.manual_seed(0)  # the comb view starts afresh from the seed, as in the whole run
    train_views([_cfg(wv, outs[0], wc, restart=False, resume=True),
                 _cfg(cv, outs[1], cc, restart=False, resume=True)], synth_config=_synth())
    for done, out in zip(whole, outs):
        _same_run(done, out)
        assert _state(out)["stop_reason"] == "finished"


def test_the_time_limit_keeps_the_checkpoint_of_the_epochs_completed(tmp_path):
    """Stopped at the limit after an epoch: the checkpoint holds that epoch's weights, the status
    says which epoch, and the run resumes from the next."""
    import time

    import lcmsdeconv.nn.train as tr

    out = tmp_path / "net.pt"
    ahead = {"seconds": 0.0}

    class Clock:
        """The training module's clock, an hour ahead from the first epoch's validation on:
        past the half hour the run is given."""

        def __getattr__(self, name):
            return getattr(time, name)

        def time(self):
            return time.time() + ahead["seconds"]

    real_evaluate = tr.evaluate

    def evaluate(*a, **k):
        ahead["seconds"] = 3600.0
        return real_evaluate(*a, **k)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(tr, "time", Clock())
        mp.setattr(tr, "evaluate", evaluate)
        torch.manual_seed(0)
        tr.train(_cfg("comb", out, 16, max_hours=0.5), synth_config=_synth())
    state = _state(out)
    assert (state["epoch"], state["step"], state["stop_reason"]) == (1, 0, "time_limit")
    status = json.loads(out.with_suffix(".status.json").read_text())
    assert status["time_limit"]["checkpoint_epoch"] == 0 == status["checkpoint_epoch"]
    assert "net.pt holds epoch 0's weights" in status["time_limit"]["message"]
    assert torch.load(out, weights_only=False)["state_dict"].keys()
    tr.train(_cfg("comb", out, 16, restart=False, resume=True), synth_config=_synth())
    assert _state(out)["stop_reason"] == "finished" and len(_state(out)["history"]) == 2


def _script():
    spec = importlib.util.spec_from_file_location("_two_views_train_charge_net",
                                                  ROOT / "scripts" / "train_charge_net.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


def test_the_training_script_trains_both_views_with_their_own_options(tmp_path, monkeypatch):
    """--view window,comb: one config per view, the per-view options split at '/', the outputs
    at ',' (or one path given the views' names); one value stands for both."""
    script = _script()
    assert script.per_view("16/none", ["window", "comb"], script._chunk, "--head-chunk") == [
        16, None]
    assert script.per_view("16", ["window", "comb"], script._chunk, "--head-chunk") == [16, 16]
    assert script.per_view(None, ["window"], script._chunk, "--head-chunk") == [None]
    with pytest.raises(ValueError, match="one per view"):
        script.per_view("16/8/4", ["window", "comb"], script._chunk, "--head-chunk")
    assert script.view_outs("runs/a.pt,runs/b.pt", ["window", "comb"]) == ["runs/a.pt",
                                                                          "runs/b.pt"]
    assert script.view_outs("runs/ladder.pt", ["window", "comb"]) == [
        str(Path("runs/ladder_window.pt")), str(Path("runs/ladder_comb.pt"))]
    seen = {}
    monkeypatch.setattr(script, "train_views",
                        lambda cfgs, synth_config=None: seen.setdefault("cfgs", cfgs))
    monkeypatch.setattr(script, "train", lambda *_a, **_k: pytest.fail("one view only"))
    monkeypatch.setattr(script, "run_exit_code", lambda outs: seen.setdefault("outs", outs) and 0)
    monkeypatch.setattr("sys.argv", [
        "train_charge_net.py", "--recipe", "v5", "--iso-channels", "--view", "window,comb",
        "--head-chunk", "16/none", "--expected-step-seconds", "0.7/none",
        "--gpu-speedups", "tf32,index_select/none", "--gpu-wait", "spin", "--max-hours", "2.5",
        "--device", "cpu", "--workers", "0", "--model-size", "small",
        "--out", f"{tmp_path / 'w.pt'},{tmp_path / 'c.pt'}"])
    with pytest.raises(SystemExit) as stop:
        script.main()
    assert stop.value.code == 0
    window, comb = seen["cfgs"]
    assert (window.view, window.head_chunk, window.expected_step_seconds) == ("window", 16, 0.7)
    assert (comb.view, comb.head_chunk, comb.expected_step_seconds) == ("comb", None, None)
    assert window.gpu_speedups == ("tf32", "index_select") and comb.gpu_speedups == ()
    assert {c.gpu_wait for c in seen["cfgs"]} == {"spin"}
    assert {c.max_hours for c in seen["cfgs"]} == {2.5}
    assert [Path(c.out).name for c in seen["cfgs"]] == ["w.pt", "c.pt"]


# ------------------------------------------------------------------ the blocking wait
class _FakeEvent:
    """torch.cuda.Event for a computer without a GPU: records how it was made and used."""

    made: list = []

    def __init__(self, **kw):
        self.kw = kw
        self.calls: list = []
        _FakeEvent.made.append(self)

    def record(self, *_a):
        self.calls.append("record")

    def synchronize(self):
        self.calls.append("synchronize")


def test_the_blocking_wait_sleeps_on_a_cuda_event(monkeypatch):
    """On CUDA the training process waits for the GPU on an event made with blocking=True
    (cudaEventBlockingSync: asleep, the processor left to the data workers), recorded then waited
    for, one event for the whole run; never with torch.cuda.synchronize, which spins."""
    from lcmsdeconv.nn.train import GPU_WAITS, _gpu_waiter, _GpuWait

    assert GPU_WAITS == ("blocking", "spin")
    assert _gpu_waiter("cpu", "blocking") is None  # no GPU: nothing to wait for
    assert _gpu_waiter("cuda", "spin") is None  # CUDA's own wait
    with pytest.raises(ValueError, match="gpu_wait"):
        _gpu_waiter("cuda", "busy")
    wait = _gpu_waiter("cuda:0", "blocking")
    assert isinstance(wait, _GpuWait)
    _FakeEvent.made = []
    monkeypatch.setattr(torch.cuda, "Event", _FakeEvent)
    monkeypatch.setattr(torch.cuda, "synchronize", lambda *_a: pytest.fail("a spinning wait"))
    wait()
    wait()
    assert len(_FakeEvent.made) == 1 and _FakeEvent.made[0].kw == {"blocking": True}
    assert _FakeEvent.made[0].calls == ["record", "synchronize"] * 2
    import copy

    assert copy.deepcopy(wait) is wait  # the moving average's copy of a network waits alike


def test_every_wait_of_a_run_goes_through_the_blocking_event(monkeypatch):
    """The crawl guard of a head scoring all charges at once, LadderNet's read-back of its active
    bins, and validation each wait through the run's waiter where it has one."""
    from lcmsdeconv.nn.model import build_model
    from lcmsdeconv.nn.train import _crawl_guard, _CrawlGuard

    waits = []
    monkeypatch.setattr(torch.cuda, "synchronize", lambda *_a: waits.append("spin"))
    monkeypatch.setattr(torch.cuda, "memory_reserved", lambda *_a: 1.0 * 2**30)
    model = build_model("small", z_max=30, in_ch=8, arch="ladder", window=16384, iso=True,
                        view="comb", head_chunk=None)
    assert model.gpu_wait is None
    model.gpu_wait = lambda: waits.append("event")
    guard = _crawl_guard("cuda", model, 13.25, 0.15)
    assert isinstance(guard, _CrawlGuard) and guard.stops and guard.wait is model.gpu_wait
    guard.step_starts()
    guard.step_ends()
    assert waits == ["event"]
    # without a waiter (--gpu-wait spin): CUDA's own wait, as before
    assert _CrawlGuard(13.25, stops=True).wait is None
    waits.clear()
    spin = _CrawlGuard(13.25, stops=True)
    spin.step_starts()
    spin.step_ends()
    assert waits == ["spin"]
    # LadderNet waits before it reads the active bins' positions back from a GPU tensor
    waits.clear()
    model._wait_for_gpu(SimpleNamespace(is_cuda=True))
    model._wait_for_gpu(SimpleNamespace(is_cuda=False))
    assert waits == ["event"]
    asked = []
    monkeypatch.setattr(model, "_wait_for_gpu", lambda t: asked.append(tuple(t.shape)))
    x = torch.zeros(1, 8, 16384)
    x[:, 0, 100:110] = 3.0
    x[:, -1] = 1.0
    with torch.no_grad():
        model(x)
    assert asked == [(1, 16384)]  # once a forward pass, on the active-bin mask


def test_validation_reads_the_losses_once_the_waiter_says_the_gpu_is_done(monkeypatch):
    """Validation reads each batch's loss back from the GPU only after the network's waiter (the
    run's blocking event) has waited for it, and slices a window view's channels."""
    import lcmsdeconv.nn.checks as checks
    from lcmsdeconv.nn import train as tr

    order, shapes = [], []

    class Reading:
        def __float__(self):
            order.append("read")
            return 1.0

    class Net(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.gpu_wait = lambda: order.append("wait")

        def forward(self, x):
            shapes.append(tuple(x.shape))
            return {"charge_logits": torch.zeros(x.shape[0], 3, x.shape[2])}

    metrics = {k: 0.0 for k in ("weighted_accuracy", "charge_accuracy_given_ion",
                                "charge_accuracy_given_ion_z2", "harmonic_error",
                                "neighbour_error", "missed_as_background",
                                "background_called_ion")}
    monkeypatch.setattr(checks, "charge_metrics", lambda *_a, **_k: {
        **metrics, "bands_given_ion": {}, "classes_never_predicted": 0})
    sample = (torch.zeros(1, 8, 4), torch.zeros(1, 4, 2), torch.zeros(1, 4, 2),
              torch.zeros(1, 4))
    res = tr.evaluate(Net(), [sample, sample], lambda out, batch: {"loss": Reading()}, "cpu",
                      channels=7)
    assert order == ["wait", "read"] * 2 and res["val_loss"] == 1.0
    assert shapes == [(1, 7, 4)] * 2  # the window view's channels: the stream's first seven
