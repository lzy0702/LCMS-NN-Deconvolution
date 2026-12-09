"""The one-click GPU training script: setup is skipped while it holds, then training starts."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

GPU = Path(__file__).resolve().parents[1] / "gpu_training"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"_gpu_{name}", GPU / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def setup_mod(tmp_path, monkeypatch):
    """gpu_training/setup.py pointed at a scratch package folder, with a working GPU."""
    mod = _load("setup")
    for rel in mod.SETUP_INPUTS:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(f"contents of {rel}\n")
    vpy = tmp_path / ".venv" / "bin" / "python"
    vpy.parent.mkdir(parents=True)
    vpy.write_text("")
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(mod, "VPY", vpy)
    monkeypatch.setattr(mod, "LOG", tmp_path / "gpu_training" / "setup.log")
    monkeypatch.setattr(mod, "MACHINE", tmp_path / "gpu_training" / "machine.json")
    monkeypatch.setattr(mod, "DONE", tmp_path / "gpu_training" / "setup_done.json")
    monkeypatch.setattr(mod, "torch_on_gpu", lambda: ("torch 2.x+cu130 on the GPU", ""))
    mod.MACHINE.write_text(json.dumps({"workers": 8}))
    return mod


def _record(mod, **changes):
    done = {"finished": "2026-11-23 08:00", "torch": "torch", "probe": True, "smoke": True,
            "fingerprint": mod.fingerprint(), **changes}
    mod.DONE.write_text(json.dumps(done))


def test_a_finished_setup_holds(setup_mod):
    _record(setup_mod)
    holds, why = setup_mod.setup_is_current()
    assert holds, why


@pytest.mark.parametrize("breakage, expected", [
    ("no record", "no setup has finished"),
    ("no venv", ".venv does not exist"),
    ("package changed", "package has changed"),
    ("probe skipped", "skipped the measurement"),
    ("no machine.json", "machine.json is missing"),
    ("no gpu", "no longer computes on the GPU"),
    ("unreadable record", "cannot be read"),
])
def test_setup_runs_again_when_it_no_longer_holds(setup_mod, monkeypatch, breakage, expected):
    _record(setup_mod, probe=breakage != "probe skipped")
    if breakage == "no record":
        setup_mod.DONE.unlink()
    elif breakage == "no venv":
        setup_mod.VPY.unlink()
    elif breakage == "package changed":
        (setup_mod.ROOT / "pyproject.toml").write_text("a new dependency\n")
    elif breakage == "no machine.json":
        setup_mod.MACHINE.unlink()
    elif breakage == "no gpu":
        monkeypatch.setattr(setup_mod, "torch_on_gpu", lambda: (None, "CUDA error: no kernel"))
    elif breakage == "unreadable record":
        setup_mod.DONE.write_text("{not json")
    holds, why = setup_mod.setup_is_current()
    assert not holds and expected in why


def test_if_needed_skips_every_step_while_the_setup_holds(setup_mod, monkeypatch):
    _record(setup_mod)

    def no_step(*args, **kwargs):
        raise AssertionError("a setup step ran although the setup holds")

    monkeypatch.setattr(setup_mod, "run", no_step)
    monkeypatch.setattr(setup_mod, "driver", no_step)
    monkeypatch.setattr(sys, "argv", ["setup.py", "--if-needed"])
    assert setup_mod.main() == 0
    assert setup_mod.DONE.exists()  # the record is kept, not rewritten
    assert "already done" in setup_mod.LOG.read_text()


def test_a_full_setup_drops_the_old_record_before_it_starts(setup_mod, monkeypatch):
    _record(setup_mod)
    monkeypatch.setattr(setup_mod, "driver", lambda: {})  # stops at the driver check
    monkeypatch.setattr(sys, "argv", ["setup.py"])
    assert setup_mod.main() == 1
    assert not setup_mod.DONE.exists()


@pytest.fixture
def oneclick(tmp_path, monkeypatch):
    """gpu_training/setup_and_train.py with its two steps recorded instead of run."""
    mod = _load("setup_and_train")
    vpy = tmp_path / "python"
    vpy.write_text("")
    monkeypatch.setattr(mod, "VPY", vpy)
    calls: list = []
    codes = {"setup": 0, "train": 0}

    def fake_run(cmd):
        step = "setup" if "gpu_training/setup.py" in cmd else "train"
        calls.append((step, [str(c) for c in cmd]))
        return codes[step]

    monkeypatch.setattr(mod, "run", fake_run)
    return mod, calls, codes


def test_double_click_sets_up_if_needed_then_trains(oneclick):
    mod, calls, _codes = oneclick
    assert mod.main([]) == 0
    assert [step for step, _cmd in calls] == ["setup", "train"]
    assert calls[0][1] == [sys.executable, "gpu_training/setup.py", "--if-needed"]
    assert calls[1][1] == [str(mod.VPY), "gpu_training/train_all.py"]


def test_limits_reach_both_steps_and_workers_the_training(oneclick):
    mod, calls, _codes = oneclick
    assert mod.main(["--ram-gb", "12", "--gpu-memory-gb", "10", "--workers", "6"]) == 0
    setup, train = calls[0][1], calls[1][1]
    assert setup[2:] == ["--ram-gb", "12", "--gpu-memory-gb", "10", "--if-needed"]
    assert train[2:] == ["--ram-gb", "12", "--gpu-memory-gb", "10", "--workers", "6"]


def test_redo_setup_runs_the_whole_setup(oneclick):
    mod, calls, _codes = oneclick
    assert mod.main(["--redo-setup"]) == 0
    assert "--if-needed" not in calls[0][1]


def test_no_training_after_a_failed_setup(oneclick, capsys):
    mod, calls, codes = oneclick
    codes["setup"] = 1
    assert mod.main([]) == 1
    assert [step for step, _cmd in calls] == ["setup"]
    assert "the training was not started" in capsys.readouterr().out


@pytest.mark.parametrize("rc, says", [(3, "Paused"), (130, "last saved state is kept"),
                                      (4, "RAM budget"), (1, "stopped (exit code 1)")])
def test_the_training_outcome_is_explained(oneclick, capsys, rc, says):
    mod, _calls, codes = oneclick
    codes["train"] = rc
    assert mod.main([]) == rc
    assert says in capsys.readouterr().out


def test_windows_scripts_keep_crlf_and_find_the_one_click_script():
    bat = (GPU / "setup_and_train.bat").read_bytes()
    assert bat.count(b"\r\n") == bat.count(b"\n")  # every line ends with CRLF
    text = bat.decode("ascii")
    assert 'cd /d "%~dp0\\.."' in text
    assert "gpu_training\\setup_and_train.py %*" in text
    assert text.rstrip().endswith("exit /b %RC%")


def test_batch_size_and_restart_reach_the_training(oneclick):
    mod, calls, _codes = oneclick
    assert mod.main(["--batch-size", "16", "--restart"]) == 0
    assert calls[0][1][-1] == "--if-needed" and "--batch-size" not in calls[0][1]
    assert calls[1][1][2:] == ["--batch-size", "16", "--restart"]


#: what setup measured on the GPU at the recipe's batch of 4: the comb view needs more
MACHINE = {"gpu_views": {"window": {"batch": 4, "peak_gb": 3.0, "step_seconds": 0.2},
                         "comb": {"batch": 4, "peak_gb": 5.0, "step_seconds": 0.25}}}


@pytest.mark.parametrize("view, batch, fits, largest", [
    ("window", 4, True, None), ("window", 16, True, None), ("window", 18, True, None),
    ("window", 20, False, 18), ("comb", 8, True, None), ("comb", 12, False, 11),
    ("comb", 1, True, None)])
def test_a_larger_batch_must_fit_under_the_gpu_cap_in_each_view(view, batch, fits, largest):
    train_all = _load("train_all")
    problem = train_all.batch_problem(batch, MACHINE, 14.0, view)
    assert (problem is None) == fits, problem
    if not fits:
        assert f"--batch-size {largest}" in problem and f"the {view} view" in problem
    assert "at least 1" in train_all.batch_problem(0, MACHINE, 14.0, view)


def test_batch_check_needs_a_measurement_of_this_recipe():
    train_all = _load("train_all")
    # nothing measured, or an earlier package's measurement (one peak at its batch of 8)
    for machine in ({}, {"gpu_peak_gb": 4.0}, {"gpu_views": {"comb": {"batch": 4}}}):
        assert train_all.batch_problem(64, machine, 14.0, "comb") is None
    # a cap lowered below what setup measured
    lowered = train_all.batch_problem(4, MACHINE, 4.0, "comb")
    assert lowered is not None and "--batch-size 3" in lowered


def test_runs_are_chosen_by_name():
    train_all = _load("train_all")
    assert train_all.parse_runs(None) == ["window", "comb"]
    assert train_all.parse_runs("comb, window-plain,comb") == ["comb", "window-plain"]
    with pytest.raises(SystemExit, match="unknown run stage1"):
        train_all.parse_runs("stage1")
    runs = {n: train_all.make_run(n) for n in train_all.RUN_TABLE}
    assert {n: (r["view"], r["out"]) for n, r in runs.items()} == {
        "window": ("window", "runs/ladder_v6_window.pt"),
        "comb": ("comb", "runs/ladder_v6_comb.pt"),
        "window-plain": ("window", "runs/ladder_v6_window_plain.pt"),
        "comb-plain": ("comb", "runs/ladder_v6_comb_plain.pt")}
    for name, run in runs.items():
        a = run["args"]
        assert a[a.index("--recipe") + 1] == "v6" and a[a.index("--view") + 1] == run["view"]
        assert ("--iso-channels" in a) == (not name.endswith("plain"))
        for flag, value in (("--model-size", "full"), ("--singly-charged", "keep"),
                            ("--epochs", "20"), ("--train-len", "6000"), ("--val-len", "128"),
                            ("--lr", "2e-3"), ("--seed", "0")):
            assert a[a.index(flag) + 1] == value, flag
        assert run["spectra"] == 120000
    smoke = train_all.make_run("comb", smoke=True)
    assert smoke["out"] == "runs/smoke_v6_comb.pt"
    a = smoke["args"]
    assert a[a.index("--epochs", a.index("--epochs") + 1) + 1] == "1"  # the smoke's own last
    assert a[-2:] == ["--batch-size", "2"]


def test_time_estimate_takes_the_slower_of_workers_and_gpu():
    train_all = _load("train_all")
    machine = {**MACHINE, "v6_spectra_per_second": 30.0, "v6_workers": 10}
    runs = [train_all.make_run("window"), train_all.make_run("comb")]
    text = train_all.time_estimate(runs, machine, 10)
    # window: the workers' 30 spectra/s (the GPU could take 20 at 0.2 s per 4); comb: 16
    assert "window 1.8 h at 20 spectra/s" in text and "comb 2.3 h at 16 spectra/s" in text
    assert "about 4.1 h" in text
    assert train_all.time_estimate(runs, {}, 10) is None


def test_the_two_stage_scripts_of_an_earlier_package_are_answered(monkeypatch, capsys):
    train_all = _load("train_all")
    monkeypatch.setattr(sys, "argv", ["train_all.py", "--only", "1"])
    assert train_all.main() == 1
    assert "two-stage recipe" in capsys.readouterr().out


def test_setup_reruns_the_measurement_when_the_training_code_changes(setup_mod):
    _record(setup_mod)
    for rel in ("gpu_training/train_all.py", "src/lcmsdeconv/nn/model.py",
                "scripts/train_charge_net.py"):
        assert rel in setup_mod.SETUP_INPUTS
    (setup_mod.ROOT / "src/lcmsdeconv/nn/model.py").write_text("a new network\n")
    holds, why = setup_mod.setup_is_current()
    assert not holds and "package has changed" in why


def test_runs_reach_the_training(oneclick):
    mod, calls, _codes = oneclick
    assert mod.main(["--runs", "comb"]) == 0
    assert calls[1][1][2:] == ["--runs", "comb"]


def test_the_upload_holds_every_finished_run(tmp_path, monkeypatch):
    import zipfile

    train_all = _load("train_all")
    monkeypatch.setattr(train_all, "ROOT", tmp_path)
    monkeypatch.setattr(train_all, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(train_all, "MACHINE", tmp_path / "gpu_training" / "machine.json")
    (tmp_path / "runs").mkdir()
    for name, status in (("window", "finished"), ("comb", None), ("comb-plain", "finished")):
        base = tmp_path / train_all.RUN_TABLE[name]["out"]
        for suffix in (".pt", ".onnx", ".json", ".log.jsonl", ".resume.pt"):
            base.with_suffix(suffix).write_text(name)
        base.with_suffix(".status.json").write_text(json.dumps(
            {"epoch": 20 if status else 3, "step": 0, "epochs": 20, "stop_reason": status}))
    chosen = [train_all.make_run("comb")]  # trained now; window and comb-plain finished before
    runs = train_all.finished_runs(chosen)
    assert [r["name"] for r in runs] == ["comb", "window", "comb-plain"]
    names = zipfile.ZipFile(train_all.pack(runs, "")).namelist()
    assert "runs/ladder_v6_window.onnx" in names and "runs/ladder_v6_comb_plain.json" in names
    assert "runs/ladder_v6_comb.status.json" in names
    assert not any(n.endswith(".resume.pt") for n in names)


def _with_unchunked(whole):
    """MACHINE with the window view's step measured with all charges at once: (peak GB, step s)."""
    views = {v: dict(m) for v, m in MACHINE["gpu_views"].items()}
    if whole:
        views["window"]["unchunked"] = {"batch": 4, "peak_gb": whole[0], "step_seconds": whole[1]}
    return {"gpu_views": views}


@pytest.mark.parametrize("whole, gpu_gb, batch, failed, chunk", [
    ((6.0, 0.15), 14.0, 4, [], None),        # 6 x 1.5 = 9 GB under 14 - 0.75 - 2, and faster
    ((7.5, 0.15), 14.0, 4, [], None),        # 11.25 GB: just under
    ((8.0, 0.15), 14.0, 4, [], 16),          # 12 GB: within 2 GB of the 13.25 the cap leaves
    ((8.87, 0.1487), 14.0, 4, [], 16),       # the user's: 13.3 GB (varied batches took 13.17)
    ((10.5, 0.15), 14.0, 4, [], 16),         # 15.75 GB: no room
    ((6.0, 0.15), 11.0, 4, [], 16),          # a lower cap: 9 GB against 8.25
    ((6.0, 0.195), 14.0, 4, [], 16),         # hardly faster than the chunked 0.2 s
    ((6.0, 0.15), 14.0, 8, [], 16),          # a larger batch than measured
    ((6.0, 0.15), 14.0, 2, [], None),        # a smaller one
    ((6.0, 0.15), 14.0, 4, ["window"], 16),  # a run of this view ran out of GPU memory
    ((None, None), 14.0, 4, [], 16),         # out of GPU memory in setup
    (None, 14.0, 4, [], 16),                 # not measured (an earlier package's setup)
])
def test_all_charges_at_once_only_where_measured_faster_with_room(whole, gpu_gb, batch, failed,
                                                                 chunk):
    train_all = _load("train_all")
    machine = {**_with_unchunked(whole), "unchunked_failed": failed}
    assert train_all.head_chunk_for(machine, "window", gpu_gb, batch) == chunk
    assert train_all.head_chunk_for(machine, "comb", gpu_gb, batch) == 16  # measured chunked only


def test_time_estimate_follows_the_chunk_choice():
    train_all = _load("train_all")
    machine = {**_with_unchunked((8.0, 0.1)), "v6_spectra_per_second": 30.0, "v6_workers": 10}
    run = train_all.make_run("window")
    assert "window 1.8 h at 20 spectra/s" in train_all.time_estimate([run], machine, 10)
    run["head_chunk"] = None  # the GPU could then take 40 spectra/s: the workers set the pace
    assert "window 1.2 h at 30 spectra/s" in train_all.time_estimate([run], machine, 10)


def _train_all_in(tmp_path, monkeypatch):
    train_all = _load("train_all")
    monkeypatch.setattr(train_all, "ROOT", tmp_path)
    monkeypatch.setattr(train_all, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(train_all, "MACHINE", tmp_path / "gpu_training" / "machine.json")
    (tmp_path / "runs").mkdir()
    (tmp_path / "gpu_training").mkdir()
    train_all.MACHINE.write_text(json.dumps({"workers": 6}))
    return train_all


class _FakeTraining:
    """subprocess.Popen for train_all: records the command, prints ``lines`` and exits ``rc``."""

    def __init__(self, record: list, script: list):
        self.record, self.script = record, script

    def __call__(self, cmd, **_kw):
        self.record.append(cmd)
        lines, rc = self.script[min(len(self.record), len(self.script)) - 1]
        proc = type("Proc", (), {})()
        proc.stdout, proc.wait = iter(lines), (lambda: rc)
        return proc


@pytest.mark.parametrize("state, then", [
    ("none", "--restart"),    # nothing saved before the failure
    ("saved", "--resume"),    # a state saved before it: resumed from
    ("stale", "--restart"),   # a restart's failure before it saved: not the state it set aside
])
def test_a_run_out_of_gpu_memory_unchunked_continues_in_chunks(tmp_path, monkeypatch, state,
                                                               then):
    import os
    import time

    train_all = _train_all_in(tmp_path, monkeypatch)
    stage = train_all.make_run("window")
    stage["head_chunk"] = None
    out = tmp_path / stage["out"]
    if state != "none":
        out.with_suffix(".resume.pt").write_text("state")
        out.with_suffix(".status.json").write_text(json.dumps({"epoch": 3, "epochs": 20}))
    if state == "stale":
        old = time.time() - 3600
        os.utime(out.with_suffix(".resume.pt"), (old, old))
    commands = []
    oom = ["epoch 3 step 20/1500\n", "torch.OutOfMemoryError: CUDA out of memory. Tried to\n"]
    monkeypatch.setattr(train_all.subprocess, "Popen",
                        _FakeTraining(commands, [(oom, 1), (["done\n"], 0)]))
    restart = state == "stale"
    assert train_all.run_stage(stage, {"workers": 6}, [], "cuda", restart) == 0
    assert len(commands) == 2 and "--head-chunk" not in commands[0]
    assert commands[0][-1] == ("--resume" if state == "saved" else "--restart")
    assert commands[1][commands[1].index("--head-chunk") + 1] == "16"
    assert commands[1][-1] == then
    machine = json.loads(train_all.MACHINE.read_text())
    assert machine["unchunked_failed"] == ["window"] and machine["workers"] == 6
    roomy = _with_unchunked((6.0, 0.1))  # all at once but for the record
    assert train_all.head_chunk_for(roomy, "window", 14.0, 4) is None
    assert train_all.head_chunk_for({**roomy, **machine}, "window", 14.0, 4) == 16


def test_other_failures_and_chunked_runs_are_not_retried(tmp_path, monkeypatch):
    train_all = _train_all_in(tmp_path, monkeypatch)
    commands = []
    oom = ["torch.OutOfMemoryError: CUDA out of memory.\n"]
    monkeypatch.setattr(train_all.subprocess, "Popen",
                        _FakeTraining(commands, [(oom, 1), (["done\n"], 0)]))
    chunked = train_all.make_run("comb")  # already in chunks: nothing left to try
    assert train_all.run_stage(chunked, {"workers": 6}, [], "cuda", False) == 1
    whole = train_all.make_run("window")
    whole["head_chunk"] = None
    commands.clear()
    monkeypatch.setattr(train_all.subprocess, "Popen",
                        _FakeTraining(commands, [(["ValueError: no\n"], 1), (["done\n"], 0)]))
    assert train_all.run_stage(whole, {"workers": 6}, [], "cuda", False) == 1
    assert len(commands) == 1 and "unchunked_failed" not in train_all.MACHINE.read_text()
    # the crawl guard stops unchunked runs only; a chunked one that stopped so is not retried
    commands.clear()
    monkeypatch.setattr(train_all.subprocess, "Popen",
                        _FakeTraining(commands, [([], train_all.GPU_CRAWL), (["done\n"], 0)]))
    assert train_all.run_stage(chunked, {"workers": 6}, [], "cuda", False) == train_all.GPU_CRAWL
    assert len(commands) == 1 and "unchunked_failed" not in train_all.MACHINE.read_text()


@pytest.mark.parametrize("restart", [False, True])
def test_a_run_the_crawl_guard_stops_continues_in_chunks_with_its_speedups(tmp_path, monkeypatch,
                                                                          capsys, restart):
    """Exit code 5: the training's crawl guard found its steps slowed to seconds with the GPU
    memory near the cap (lcmsdeconv.nn.train.crawling), which raises no out-of-memory error,
    and saved the state. The run resumes from that state (a restart's too: it saved it in this
    session) 16 charges at a time with the same GPU speedups, and machine.json remembers it."""
    import os
    import time

    train_all = _train_all_in(tmp_path, monkeypatch)
    stage = train_all.make_run("window")
    stage["head_chunk"], stage["gpu_speedups"] = None, ["cudnn_benchmark", "index_select"]
    stage["cap_step_seconds"] = {"chunks": 0.1815, "all": 0.1487}
    out = tmp_path / stage["out"]
    commands = []
    crawl = ["  epoch 0 step 40/1500 loss 0.9134 ce 0.8011 heat 0.5615\n",
             "GPU memory crawl (3 of the last 5 training steps took 2.6-16.7 s against 0.15 s "
             "early in this session, ...): state saved to runs/ladder_v6_window.resume.pt\n"]

    class Guarded(_FakeTraining):
        """The training: the first stops at the crawl guard, which saves the state first."""

        def __call__(self, cmd, **kw):
            proc = super().__call__(cmd, **kw)
            if len(self.record) == 1:
                out.with_suffix(".resume.pt").write_text("state")
                out.with_suffix(".status.json").write_text(json.dumps(
                    {"epoch": 0, "step": 43, "epochs": 20, "stop_reason": "gpu_memory_crawl"}))
                later = time.time() + 1.0  # saved during the session, after it started
                os.utime(out.with_suffix(".resume.pt"), (later, later))
            return proc

    monkeypatch.setattr(train_all.subprocess, "Popen",
                        Guarded(commands, [(crawl, train_all.GPU_CRAWL), (["done\n"], 0)]))
    assert train_all.run_stage(stage, {"workers": 6}, [], "cuda", restart) == 0
    assert len(commands) == 2 and "--head-chunk" not in commands[0]
    assert commands[0][-1] == "--restart"  # nothing saved before (or set aside by a restart)
    assert (_flag(commands[1], "--head-chunk"), commands[1][-1]) == ("16", "--resume")
    assert [_flag(c, "--gpu-speedups") for c in commands] == ["cudnn_benchmark,index_select"] * 2
    # the guard's pace follows the chunking: setup's step at the cap all at once, then in chunks
    assert [_flag(c, "--expected-step-seconds") for c in commands] == ["0.1487", "0.1815"]
    assert json.loads(train_all.MACHINE.read_text()) == {"workers": 6,
                                                         "unchunked_failed": ["window"]}
    assert train_all.failed_views == {"window"}  # later runs of the view in this call: chunks
    text = capsys.readouterr().out
    assert ("window: the GPU slowed to seconds a step scoring all charges at once, its memory "
            "near the cap; continuing with 16 at a time (remembered in machine.json for this "
            "view)") in text
    assert "window: resuming with 6 data workers, scoring 16 charges at a time; GPU speedups " \
           "cudnn_benchmark, index_select" in text


def test_a_crawl_stopped_with_ctrl_c_is_remembered_for_the_next_start(tmp_path, monkeypatch):
    """Ctrl+C while the crawl guard stops the run (likely, with steps of seconds): train_all
    stops too, but machine.json remembers the view, so the next start goes on in chunks."""
    train_all = _train_all_in(tmp_path, monkeypatch)
    stage = train_all.make_run("window")
    stage["head_chunk"], stage["gpu_speedups"] = None, []
    commands = []
    monkeypatch.setattr(train_all.subprocess, "Popen",
                        _FakeTraining(commands, [([], train_all.GPU_CRAWL), (["done\n"], 0)]))
    monkeypatch.setitem(train_all.interrupted, "count", 1)
    assert train_all.run_stage(stage, {"workers": 6}, [], "cuda", False) == train_all.GPU_CRAWL
    assert len(commands) == 1  # not continued now: train_all is stopping
    assert json.loads(train_all.MACHINE.read_text())["unchunked_failed"] == ["window"]
    assert train_all.head_chunk_for({**_roomy(USER_MACHINE), "gpu_speedups": {},
                                     **json.loads(train_all.MACHINE.read_text())},
                                    "window", 14.0, 4) == 16


def test_the_smoke_always_starts_afresh_and_checks_again(tmp_path, monkeypatch):
    from types import SimpleNamespace

    train_all = _train_all_in(tmp_path, monkeypatch)
    for name in train_all.DEFAULT_RUNS:  # an earlier setup's smoke, finished and exported
        base = tmp_path / train_all.make_run(name, smoke=True)["out"]
        for suffix in (".pt", ".resume.pt", ".onnx"):
            base.with_suffix(suffix).write_text("earlier package")
        base.with_suffix(".status.json").write_text(
            json.dumps({"epoch": 1, "epochs": 1, "stop_reason": "finished"}))
    commands, checks = [], []
    monkeypatch.setattr(train_all.subprocess, "Popen", _FakeTraining(commands, [([], 0)]))
    monkeypatch.setattr(train_all.subprocess, "run",
                        lambda cmd, **_kw: checks.append(cmd) or SimpleNamespace(returncode=0))
    monkeypatch.setattr(train_all.signal, "signal", lambda *_a: None)
    monkeypatch.setattr(sys, "argv", ["train_all.py", "--smoke", "--device", "cpu",
                                      "--workers", "1"])
    assert train_all.main() == 0
    # both views of the smoke in one process, as the runs train
    assert len(commands) == 1 and commands[0][-1] == "--restart"
    assert _flag(commands[0], "--view") == "window,comb"
    assert _flag(commands[0], "--out") == "runs/smoke_v6_window.pt,runs/smoke_v6_comb.pt"
    assert sum("export-onnx" in c for c in checks) == 2
    assert sum("gpu_training/check_model.py" in c for c in checks) == 2
    # one at a time: a process for each, as before
    commands.clear()
    checks.clear()
    monkeypatch.setattr(sys, "argv", ["train_all.py", "--smoke", "--device", "cpu",
                                      "--workers", "1", "--one-at-a-time"])
    assert train_all.main() == 0
    assert len(commands) == 2 and all(c[-1] == "--restart" for c in commands)
    assert [_flag(c, "--view") for c in commands] == ["window", "comb"]
    assert sum("export-onnx" in c for c in checks) == 2


def test_a_model_failing_the_predictor_check_is_checked_again(tmp_path, monkeypatch):
    from types import SimpleNamespace

    train_all = _train_all_in(tmp_path, monkeypatch)
    stage = train_all.make_run("comb")
    ckpt = tmp_path / stage["out"]
    ckpt.write_text("checkpoint")
    calls, check = [], {"rc": 1}

    def fake_run(cmd, **_kw):
        calls.append(cmd)
        if "export-onnx" in cmd:
            ckpt.with_suffix(".onnx").write_text("model")
            return SimpleNamespace(returncode=0)
        return SimpleNamespace(returncode=check["rc"])

    monkeypatch.setattr(train_all.subprocess, "run", fake_run)
    assert train_all.export(stage) is None
    assert ckpt.with_suffix(".onnx").exists() and ckpt.with_suffix(".unchecked").exists()
    names = __import__("zipfile").ZipFile(train_all.pack([stage], "")).namelist()
    assert "runs/ladder_v6_comb.onnx" in names and "runs/ladder_v6_comb.unchecked" in names
    check["rc"] = 0
    assert train_all.export(stage) == ckpt.with_suffix(".onnx") and len(calls) == 4
    assert not ckpt.with_suffix(".unchecked").exists()
    assert train_all.export(stage) == ckpt.with_suffix(".onnx") and len(calls) == 4  # done


@pytest.mark.parametrize("rel", ["src/lcmsdeconv/synth/dataset.py",
                                 "src/lcmsdeconv/chem/isotopes.py"])
def test_setup_runs_again_when_any_package_code_changes(setup_mod, rel):
    other = setup_mod.ROOT / rel  # not in SETUP_INPUTS
    assert rel not in setup_mod.SETUP_INPUTS
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text("frames\n")
    _record(setup_mod)
    assert setup_mod.setup_is_current()[0]
    other.write_text("other frames\n")
    holds, why = setup_mod.setup_is_current()
    assert not holds and "package has changed" in why


def test_all_charges_at_once_only_where_the_gpu_sets_the_pace():
    train_all = _load("train_all")
    machine = _with_unchunked((6.0, 0.15))  # chunked: 4 spectra in 0.2 s, 20 per second
    assert train_all.head_chunk_for(machine, "window", 14.0, 4, 30.0) is None
    assert train_all.head_chunk_for(machine, "window", 14.0, 4, 20.0) == 16  # workers' pace
    assert train_all.head_chunk_for(machine, "window", 14.0, 4, None) is None  # not measured
    assert train_all.data_rate({"v6_spectra_per_second": 30.0, "v6_workers": 10}, 5) == 15.0
    assert train_all.data_rate({}, 5) is None
    # measured on the spectra of an earlier recipe: no rate for this one
    assert train_all.data_rate({"v3_spectra_per_second": 30.0, "v3_workers": 10}, 5) is None


def test_an_interrupted_export_or_check_is_done_again(tmp_path, monkeypatch):
    from types import SimpleNamespace

    train_all = _train_all_in(tmp_path, monkeypatch)
    stage = train_all.make_run("comb")
    ckpt = tmp_path / stage["out"]
    ckpt.write_text("checkpoint")
    calls = []

    def closed_during_the_check(cmd, **_kw):
        calls.append(cmd)
        if "export-onnx" in cmd:
            ckpt.with_suffix(".onnx").write_text("model")
            return SimpleNamespace(returncode=0)
        raise KeyboardInterrupt

    monkeypatch.setattr(train_all.subprocess, "run", closed_during_the_check)
    with pytest.raises(KeyboardInterrupt):
        train_all.export(stage)
    assert ckpt.with_suffix(".onnx").exists() and ckpt.with_suffix(".unchecked").exists()
    monkeypatch.setattr(train_all.subprocess, "run",
                        lambda cmd, **_kw: calls.append(cmd) or SimpleNamespace(returncode=0))
    assert train_all.export(stage) == ckpt.with_suffix(".onnx")
    assert sum("export-onnx" in c for c in calls) == 2
    assert not ckpt.with_suffix(".unchecked").exists()


def test_without_onnxruntime_the_model_is_exported_unchecked_and_kept(tmp_path, monkeypatch,
                                                                     capsys):
    """The export needs PyTorch only; its parity check and the predictor's check run the model
    on ONNX Runtime. Where that cannot be imported (a runtime whose setup was skipped), the
    model is exported without the checks, kept and packed, marked unchecked with the reason, and
    the status of a run the time limit stopped says so; with ONNX Runtime back, it is exported
    and checked again."""
    import zipfile

    train_all = _train_all_in(tmp_path, monkeypatch)
    stage = train_all.make_run("comb")
    _stopped_at_the_limit(tmp_path, stage)
    ckpt = tmp_path / stage["out"]
    calls = []

    def fake_run(cmd, **_kw):
        calls.append(cmd)
        if "export-onnx" in cmd:
            Path(cmd[cmd.index("-o") + 1]).write_text("onnx")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(train_all.subprocess, "run", fake_run)
    monkeypatch.setattr(train_all, "onnxruntime_importable", lambda: False)
    assert train_all.export(stage) is None
    assert len(calls) == 1 and "--no-verify" in calls[0] and "--strict" not in calls[0]
    assert ckpt.with_suffix(".onnx").exists()
    reason = train_all.unchecked_reason(stage)
    assert reason == ("parity and predictor check need onnxruntime; run python "
                      "gpu_training/check_model.py runs/ladder_v6_comb.onnx where it is "
                      "installed")
    train_all.note_export(stage, None)
    status = json.loads(ckpt.with_suffix(".status.json").read_text())
    assert status["export"]["onnx"] == "ladder_v6_comb.onnx"
    assert status["export"]["checked"] is False and status["export"]["unchecked"] == reason
    names = zipfile.ZipFile(train_all.pack([stage], "partial_", states=True)).namelist()
    assert "runs/ladder_v6_comb.onnx" in names and "runs/ladder_v6_comb.unchecked" in names
    # the same at the time limit: exported again (still unchecked), noted and packed
    assert train_all.stop_at_time_limit([stage], 2.0) == train_all.TIME_LIMIT
    assert len(calls) == 2 and "--no-verify" in calls[1]
    assert (f"comb after 3 of 20 epochs, exported from the checkpoint of epoch 2 but not checked "
            f"({reason})") in capsys.readouterr().out
    # ONNX Runtime installed later: exported again, with both checks
    monkeypatch.setattr(train_all, "onnxruntime_importable", lambda: True)
    assert train_all.export(stage) == ckpt.with_suffix(".onnx")
    assert "--strict" in calls[2] and "gpu_training/check_model.py" in calls[3]
    assert not ckpt.with_suffix(".unchecked").exists()


def test_the_onnx_export_itself_needs_no_onnxruntime(tmp_path):
    """export-onnx --no-verify (train_all's export without ONNX Runtime) in a process where
    onnxruntime cannot be imported writes the model; --strict would fail there."""
    import subprocess

    import torch

    from lcmsdeconv.nn.model import build_model

    model = build_model("proof", z_max=100, in_ch=4, arch="unet")
    ckpt = tmp_path / "tiny.pt"
    torch.save({"arch": "unet", "model_size": "proof", "z_max": 100, "in_ch": 4,
                "state_dict": model.state_dict()}, ckpt)
    train_all = _load("train_all")
    code = ("import sys; sys.modules['onnxruntime'] = None\n"
            "from lcmsdeconv.cli import main\n"
            "main(sys.argv[1:])")
    onnx = tmp_path / "tiny.onnx"
    done = subprocess.run([sys.executable, "-c", code, "export-onnx", str(ckpt), "-o", str(onnx),
                           "--length", "4096", "--no-verify"], capture_output=True, text=True,
                          env=dict(os.environ, PYTHONWARNINGS="ignore"), timeout=600)
    assert done.returncode == 0, done.stderr[-2000:]
    assert onnx.exists() and onnx.stat().st_size > 0
    # and train_all's own test of ONNX Runtime agrees with such a process
    probe = subprocess.run([sys.executable, "-c", "import sys; sys.modules['onnxruntime'] = None;"
                            "import importlib.util as u; print(u.find_spec('onnxruntime'))"],
                           capture_output=True, text=True, timeout=120)
    assert probe.stdout.strip() == "None"
    assert train_all.onnxruntime_importable()  # installed where the tests run


def test_a_view_out_of_gpu_memory_stays_in_chunks_for_its_later_runs(tmp_path, monkeypatch):
    from types import SimpleNamespace

    train_all = _train_all_in(tmp_path, monkeypatch)
    train_all.MACHINE.write_text(json.dumps({**_with_unchunked((6.0, 0.1)), "workers": 6,
                                             "v6_spectra_per_second": 60.0, "v6_workers": 6}))
    for name in ("window", "window-plain"):
        (tmp_path / train_all.RUN_TABLE[name]["out"]).write_text("checkpoint")
    commands = []
    oom = ["torch.OutOfMemoryError: CUDA out of memory.\n"]
    monkeypatch.setattr(train_all.subprocess, "Popen",
                        _FakeTraining(commands, [(oom, 1), ([], 0), ([], 0)]))
    monkeypatch.setattr(train_all.subprocess, "run",
                        lambda cmd, **_kw: SimpleNamespace(returncode=0))
    monkeypatch.setattr(train_all.signal, "signal", lambda *_a: None)
    monkeypatch.setattr(sys, "argv", ["train_all.py", "--runs", "window,window-plain",
                                      "--device", "cpu"])
    assert train_all.main() == 0
    chunks = [c[c.index("--head-chunk") + 1] if "--head-chunk" in c else "all" for c in commands]
    assert chunks == ["all", "16", "16"]  # window, its fallback, then window-plain


@pytest.mark.parametrize("cap, kept", [(14.0, True), (12.0, False)])
def test_measuring_again_keeps_a_view_out_of_gpu_memory_in_chunks(tmp_path, monkeypatch, cap,
                                                                  kept):
    import torch

    import lcmsdeconv.nn.machine as nn_machine

    probe = _load("probe")
    # small enough for the window view all at once beside the comb view in chunks, both in one
    # process, under either cap: (3.5 + 2.0) x 1.5 <= 12 - 0.75 - 2
    step = {"batch": 4, "peak_gb": 2.0, "step_seconds": 0.8,
            "unchunked": {"batch": 4, "peak_gb": 3.5, "step_seconds": 0.5}}
    views = {"window": dict(step), "comb": dict(step)}
    monkeypatch.setattr(probe, "gpu_steps", lambda *_a: {"gpu": "Fake GPU", "gpu_total_gb": 16.0,
                                                         "gpu_views": views})
    monkeypatch.setattr(probe, "workers_run", lambda n, **_k: {
        "workers": n, "startup_seconds": 1.0, "spectra_per_second": 10.0 * n, "worker_gb": 0.5,
        "worker_commit_gb": 0.6, "workers_total_gb": 0.5 * n})
    asked = []

    # on a GPU, by processes of their own (tests/test_gpu_speedups.py checks how)
    def speedups(view_names, batch, chunks, gpu_gb):
        asked.append((view_names, batch, chunks, gpu_gb))
        return {"gpu_speedups": {"window": [], "comb": ["tf32"]},
                "speedup_timings": {"window": {"none": 500.0}, "comb": {"none": 500.0,
                                                                        "tf32": 450.0}}}

    monkeypatch.setattr(probe, "measure_speedups", speedups)
    # how the data workers run fastest: not measured here (tests/test_probe_hybrid.py)
    monkeypatch.setattr(probe, "measure_data_loading", lambda *_a, **_k: None)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(nn_machine, "single_threaded_workers", lambda: None)
    out = tmp_path / "machine.json"
    out.write_text(json.dumps({"gpu": "Fake GPU", "gpu_memory_gb": 14.0, "gpu_batch": 4,
                               "unchunked_failed": ["window"]}))
    monkeypatch.setattr(sys, "argv", ["probe.py", "--workers", "4", "--gpu-memory-gb", str(cap),
                                      "--out", str(out)])
    assert probe.main() == 0
    info = json.loads(out.read_text())
    assert info.get("unchunked_failed") == (["window"] if kept else None)
    # the comb view trains with a speedup: in chunks, whatever the room
    assert info["head_chunks"] == {"window": 16 if kept else None, "comb": 16}
    # the speedups are measured in chunks, the only way runs use them
    assert asked == [(["window", "comb"], 4, {"window": 16, "comb": 16}, cap)]
    assert info["speedup_chunks"] == {"window": 16, "comb": 16}
    assert info["gpu_speedups"] == {"window": [], "comb": ["tf32"]}
    assert info["recipe"] == "v6" and info["v6_workers"] == 4


# ------------------------------------------------------------------ data workers and RAM budget
def _computer(monkeypatch, total_gb: float, cores: int):
    """lcmsdeconv.nn.machine on a computer of ``total_gb`` GB of memory, as psutil reads it, and
    ``cores`` cores."""
    import psutil

    import lcmsdeconv.nn.machine as nn_machine

    monkeypatch.setattr(psutil, "virtual_memory",
                        lambda: SimpleNamespace(total=int(total_gb * 2**30)))
    monkeypatch.setattr(nn_machine, "cpu_cores", lambda: cores)
    return nn_machine


@pytest.mark.parametrize("total, budget", [
    (8, 4), (16, 12), (32, 16), (64, 32), (96, 48), (128, 48),
    # what Windows reports of the memory fitted, a little less
    (7.7, 4), (15.7, 12), (31.8, 16), (63.7, 32), (95.7, 48), (127.7, 48)])
def test_the_default_ram_budget_follows_the_computers_memory(monkeypatch, total, budget):
    """Half the memory, at least 16 GB and at most 48, and 4 GB left to the system."""
    nn_machine = _computer(monkeypatch, total, 24)
    assert nn_machine.physical_ram_gb() == pytest.approx(total)
    assert nn_machine.default_ram_budget_gb() == budget
    assert nn_machine.default_ram_budget_gb(total) == budget


def test_without_psutil_the_ram_budget_is_16_gb(monkeypatch):
    import lcmsdeconv.nn.machine as nn_machine

    monkeypatch.setitem(sys.modules, "psutil", None)  # import psutil fails
    assert nn_machine.physical_ram_gb() is None
    assert nn_machine.default_ram_budget_gb() == 16.0
    assert nn_machine.half_ram_gb() == 8.0  # the training script's, as before


@pytest.mark.parametrize("total, workers", [(128, 22), (96, 22), (64, 22), (32, 13), (16, 9)])
def test_the_processor_sets_the_workers_where_the_memory_holds_them(monkeypatch, total, workers):
    """The user's computer: 24 cores, 0.88 GB a worker and 2.4 GB for the training process, as
    setup measured them, within setup's default budget. From 64 GB on, the processor's 22 (every
    core but the two the training process keeps); on 32 GB the 13 of a 16 GB budget, as before;
    an explicit budget wins."""
    nn_machine = _computer(monkeypatch, total, 24)
    assert nn_machine.cpu_workers() == 22
    budget = nn_machine.default_ram_budget_gb()
    assert nn_machine.auto_workers(budget, worker_gb=0.88, main_gb=2.4) == workers
    assert nn_machine.auto_workers(16.0, worker_gb=0.88, main_gb=2.4) == 13
    assert [nn_machine.cpu_workers(c) for c in (1, 2, 4, 8, 12, 24)] == [1, 1, 3, 6, 10, 22]


@pytest.mark.parametrize("total, cores, workers", [
    (16, 24, 2), (20, 24, 4), (24, 24, 5), (31.8, 24, 9), (64, 24, 22), (128, 24, 22),
    (16, 8, 2), (32, 8, 6)])
def test_the_training_script_takes_half_the_memory_without_a_budget(monkeypatch, total, cores,
                                                                    workers):
    """scripts/train_charge_net.py without --max-ram-gb (auto_workers without a budget): half the
    computer's memory with a worker taken as WORKER_GB, as before setup's default followed the
    memory, so no 16 GB below a computer of 32 GB."""
    nn_machine = _computer(monkeypatch, total, cores)
    assert nn_machine.half_ram_gb() == pytest.approx(total / 2)
    assert nn_machine.auto_workers() == workers


def _hybrid_rate(n: int) -> float:
    """Spectra per second of ``n`` data workers on a processor of 8 performance and 16 efficient
    cores, a model of the user's (setup: 10 workers alone at 23.4; training: 20 at 26-27): each
    worker beyond the eighth adds less. 22 workers: 27.8."""
    return 2.6 * min(n, 8) + 0.5 * max(0, n - 8)


def _probe_on(monkeypatch, tmp_path, total: float, cores: int = 24, worker_gb: float = 0.88,
              fails=lambda n: False, argv=(), gpu=None, speedups=None):
    """probe.py on a computer of ``total`` GB and ``cores`` cores, its data workers stood in for:
    each measurement is recorded, delivers _hybrid_rate(n) spectra per second and takes
    ``worker_gb`` a worker, or fails to run where ``fails(n)``. Without ``gpu`` (gpu_steps'
    result) the GPU is not measured; ``speedups`` is measure_speedups' result. Returns
    machine.json and the numbers of workers measured."""
    import torch

    probe = _load("probe")
    nn_machine = _computer(monkeypatch, total, cores)
    monkeypatch.setattr(nn_machine, "single_threaded_workers", lambda: None)
    monkeypatch.setattr(probe, "process_gb", lambda proc: 1.5)  # 2.4 GB with the validation
    asked = []

    def workers_run(n, **_kw):
        asked.append(n)
        if fails(n):
            raise OSError("[WinError 1455] The paging file is too small for this operation")
        return {"workers": n, "startup_seconds": 30.0, "timed_seconds": 60.0,
                "timed_spectra": int(60 * _hybrid_rate(n)),
                "spectra_per_second": round(_hybrid_rate(n), 2), "worker_gb": worker_gb,
                "worker_commit_gb": 1.6, "workers_total_gb": worker_gb * n}

    monkeypatch.setattr(probe, "workers_run", workers_run)
    # how the data workers run fastest: not measured here (tests/test_probe_hybrid.py)
    monkeypatch.setattr(probe, "measure_data_loading", lambda *_a, **_k: None)
    if gpu is not None:
        monkeypatch.setattr(probe, "gpu_steps", lambda *_a: gpu)
        monkeypatch.setattr(probe, "measure_speedups", lambda *_a: speedups)
        monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    out = tmp_path / "machine.json"
    monkeypatch.setattr(sys, "argv", ["probe.py", *([] if gpu else ["--no-gpu"]), "--out",
                                      str(out), *argv])
    assert probe.main() == 0
    return json.loads(out.read_text()), asked


@pytest.mark.parametrize("total, worker_gb, asked, chosen, budget", [
    (96, 0.88, [22], 22, 48),     # the processor's share at once: a 48 GB budget holds it
    (32, 0.88, [10, 13], 13, 16),  # 10 by the safe estimate of a worker, 13 by its measurement
    (32, 2.0, [10, 6], 6, 16),     # workers larger than the estimate: fewer, measured again
])
def test_the_probe_measures_the_workers_at_the_number_it_chooses(tmp_path, monkeypatch, total,
                                                                 worker_gb, asked, chosen,
                                                                 budget):
    info, measured = _probe_on(monkeypatch, tmp_path, total, worker_gb=worker_gb)
    assert measured == asked and [m["workers"] for m in info["measured"]] == asked
    assert info["workers"] == info["v6_workers"] == chosen
    # the speed of that many workers, not of fewer scaled up
    assert info["v6_spectra_per_second"] == round(_hybrid_rate(chosen), 1)
    assert (info["ram_budget_gb"], info["ram_budget_default"]) == (budget, True)
    assert info["physical_ram_gb"] == total and info["processor_workers"] == 22
    assert info["pace"]["window"]["set_by"] == "workers"  # the GPU was not measured


def test_the_probe_keeps_fewer_workers_where_more_do_not_run(tmp_path, monkeypatch, capsys):
    # 22 do not start (the paging file): half as many are measured and chosen
    info, asked = _probe_on(monkeypatch, tmp_path, 96, fails=lambda n: n > 12)
    assert asked == [22, 11] and info["workers"] == 11
    assert info["v6_spectra_per_second"] == round(_hybrid_rate(11), 1)
    assert "as many as ran: 22 did not" in capsys.readouterr().out
    # the 13 the memory holds do not run: the 10 measured first are kept, not scaled up, and
    # the reason is that more did not run, not the budget
    info, asked = _probe_on(monkeypatch, tmp_path, 32, fails=lambda n: n > 12)
    assert asked == [10, 13] and info["workers"] == 10
    assert info["v6_spectra_per_second"] == round(_hybrid_rate(10), 1)
    text = capsys.readouterr().out
    assert "Chosen: 10 data workers (as many as ran: 13 did not)" in text
    assert "as many as the RAM budget holds" not in text
    # 22 do not start and 11 do, but workers of 5 GB fit the budget of 48 GB only 8 times: the
    # budget sets the number, measured again at 8
    info, asked = _probe_on(monkeypatch, tmp_path, 96, worker_gb=5.0, fails=lambda n: n > 12)
    assert asked == [22, 11, 8] and info["workers"] == 8
    assert "Chosen: 8 data workers (as many as the RAM budget holds" in capsys.readouterr().out


def test_workers_and_budget_asked_for_win(tmp_path, monkeypatch):
    info, asked = _probe_on(monkeypatch, tmp_path, 96, argv=["--workers", "8"])
    assert asked == [8] and info["workers"] == info["v6_workers"] == 8
    info, asked = _probe_on(monkeypatch, tmp_path, 96, argv=["--ram-gb", "16"])
    assert asked == [10, 13] and info["workers"] == 13
    assert (info["ram_budget_gb"], info["ram_budget_default"]) == (16, False)


class _SlowSpectra:
    """Spectra that take ``seconds`` each to make, asleep (the host's load does not matter)."""

    def __init__(self, n: int, seconds: float):
        self.n, self.seconds = n, seconds

    def __len__(self):
        return self.n

    def __getitem__(self, i):
        import time

        import torch

        time.sleep(self.seconds)
        return torch.zeros(8), torch.zeros(2)


def _multiprocessing_helpers() -> set:
    """Process ids of multiprocessing's own helpers, which outlive the data workers they served
    (until this process ends): the resource tracker that the spawn and forkserver start methods
    run, and the fork server."""
    pids = set()
    for module, helper, attr in (("resource_tracker", "_resource_tracker", "_pid"),
                                 ("forkserver", "_forkserver", "_forkserver_pid")):
        try:
            mod = importlib.import_module(f"multiprocessing.{module}")
        except ImportError:  # not on this platform
            continue
        pid = getattr(getattr(mod, helper, None), attr, None)
        if pid:
            pids.add(pid)
    return pids


def test_the_workers_are_timed_in_full_flow_then_stopped(monkeypatch):
    """With the platform's start method: fork (Linux up to Python 3.13), spawn (Windows, macOS)
    or forkserver (Linux from Python 3.14)."""
    import psutil

    probe = _load("probe")
    monkeypatch.delenv("LCMSDECONV_MP_CONTEXT", raising=False)
    monkeypatch.setattr(probe, "WORKER_SECONDS", 1.5)
    monkeypatch.setattr(probe, "MEMORY_EVERY", 0.5)
    me = psutil.Process()
    before = {p.pid for p in me.children(recursive=True)}  # left by earlier tests
    run = probe.workers_run(2, dataset=_SlowSpectra(1_000_000, 0.02))
    # two workers, each a batch of 4 in 0.08 s: 100 spectra per second together
    assert run["workers"] == 2 and run["timed_seconds"] >= 1.5
    assert 60.0 <= run["spectra_per_second"] <= 110.0
    assert run["timed_spectra"] >= 3 * 2 * 4  # three rounds at least, after two to warm up
    assert run["workers_total_gb"] >= run["worker_gb"] >= 0.0
    left = before | _multiprocessing_helpers()
    alive = [p for p in me.children(recursive=True)
             if p.pid not in left and p.status() != psutil.STATUS_ZOMBIE]
    assert alive == []  # the workers ended with the measurement


def test_the_probe_compares_the_workers_with_the_gpu_on_a_real_batch(tmp_path, monkeypatch,
                                                                     capsys):
    """The user's GPU: 153 ms a step at the active-bin cap (26 spectra/s); 22 workers deliver
    27.8 spectra/s (the model). On the runs' first training batch the GPU takes 95 ms with its
    speedups (42 spectra/s): the workers set the pace; at 180 ms (22 spectra/s) the GPU would."""
    step = {"batch": 4, "peak_gb": 3.0, "step_seconds": 0.153}
    gpu = {"gpu": "Fake GPU", "gpu_total_gb": 16.0,
           "gpu_views": {"window": dict(step), "comb": dict(step)}}
    for ms, set_by, verdict in ((95.0, "workers", "the data workers set the pace"),
                                (180.0, "gpu", "the GPU sets the pace")):
        speedups = {"gpu_speedups": {"window": ["tf32"], "comb": []},
                    "speedup_timings": {"window": {"none": 1.1 * ms, "tf32": ms},
                                        "comb": {"none": ms}}}
        info, asked = _probe_on(monkeypatch, tmp_path, 96, gpu=gpu, speedups=speedups)
        text = capsys.readouterr().out
        assert asked == [22] and info["head_chunks"] == {"window": 16, "comb": 16}
        pace = info["pace"]["window"]
        assert pace["set_by"] == set_by and pace["data_spectra_per_second"] == 27.8
        assert pace["gpu_spectra_per_second"] == round(4 / (ms / 1000), 1)
        assert pace["gpu_at_cap_spectra_per_second"] == 26.1
        assert (f"window run: the GPU took {ms:.0f} ms a step on the runs' first training batch "
                f"({4000 / ms:.0f} spectra/s) and 153 ms with every spectrum at the active-bin "
                f"cap (26 spectra/s, the slowest a step can be)") in text
        assert verdict in text and "Chosen: 22 data workers (the processor's share" in text
        assert "the default for this computer's 96 GB of memory" in text
        assert info["expected_hours"] <= info["expected_hours_at_most"]


#: machine.json of the setup before the budget followed the computer (the user's: 16 GB, 13
#: workers, their speed scaled from 10)
OLD_MACHINE = {
    "recipe": "v6", "workers": 13, "ram_budget_gb": 16.0, "gpu_memory_gb": 14.0, "gpu_batch": 4,
    "head_chunk": 16, "head_chunks": {"window": 16, "comb": 16}, "main_gb": 2.4,
    "worker_gb": 0.88, "expected_ram_gb": 13.8, "v6_spectra_per_second": 30.4, "v6_workers": 13,
    "expected_hours": 2.8, "cores": 24, "gpu": "Fake GPU", "gpu_total_gb": 16.0,
    "gpu_views": {"window": {"batch": 4, "peak_gb": 3.0, "step_seconds": 0.153},
                  "comb": {"batch": 4, "peak_gb": 3.2, "step_seconds": 0.16}},
    "gpu_speedups": {"window": ["tf32"], "comb": []},
    "speedup_timings": {"window": {"none": 100.0, "tf32": 95.0}, "comb": {"none": 105.0}}}
#: the same computer measured by this setup: the default budget, 20 workers measured as 20
NEW_MACHINE = {**OLD_MACHINE, "workers": 20, "ram_budget_gb": 48.0, "ram_budget_default": True,
               "physical_ram_gb": 95.7, "v6_spectra_per_second": 26.8, "v6_workers": 20,
               "processor_workers": 20}
#: an earlier package's: no record of the speedups or of the chunking they were measured with
OLDER_MACHINE = {k: v for k, v in OLD_MACHINE.items()
                 if k not in ("head_chunks", "gpu_speedups", "speedup_timings")}


def _flag(cmd, name):
    return cmd[cmd.index(name) + 1]


@pytest.mark.parametrize("which", ["older", "old", "new", "none"])
def test_train_all_reads_the_machine_json_of_any_setup(tmp_path, monkeypatch, capsys, which):
    _computer(monkeypatch, 96, 24)
    train_all = _train_all_in(tmp_path, monkeypatch)
    machine = {"older": OLDER_MACHINE, "old": OLD_MACHINE, "new": NEW_MACHINE}.get(which)
    if machine is None:
        train_all.MACHINE.unlink()
    else:
        train_all.MACHINE.write_text(json.dumps(machine))
    for name in train_all.DEFAULT_RUNS:  # what the trainings leave, for the export
        (tmp_path / train_all.RUN_TABLE[name]["out"]).write_text("checkpoint")
    commands = []
    monkeypatch.setattr(train_all.subprocess, "Popen", _FakeTraining(commands, [([], 0)]))
    monkeypatch.setattr(train_all.subprocess, "run",
                        lambda cmd, **_kw: SimpleNamespace(returncode=0))
    monkeypatch.setattr(train_all.signal, "signal", lambda *_a: None)
    monkeypatch.setattr(sys, "argv", ["train_all.py", "--device", "cpu", "--one-at-a-time"])
    assert train_all.main() == 0
    text = capsys.readouterr().out
    # without machine.json: this computer's default budget and as many workers as it holds
    # by the estimate of a worker (WORKER_GB), up to the processor's 22
    workers, ram = {"older": (13, "16"), "old": (13, "16"), "new": (20, "48"),
                    "none": (22, "48")}[which]
    assert [_flag(c, "--workers") for c in commands] == [str(workers)] * 2
    assert all(_flag(c, "--max-ram-gb") == ram for c in commands)
    assert f"{workers} data workers, 4 spectra per step, RAM budget {ram} GB" in text
    assert ("setup now takes half the computer's memory by default, 48 GB here" in text) == (
        which in ("older", "old"))
    if which == "none":
        assert "h of training from the start" not in text
        return
    estimate = text[text.index("[train_all] about "):].splitlines()[0]
    if which == "older":  # no speedup measurement: the GPU at the active-bin cap, 26 spectra/s
        assert "window 1.4 h at 26 spectra/s, set by the GPU at the active-bin cap" in estimate
        assert "no GPU speedups: gpu_training/machine.json does not say" in text
    else:  # the first training batch: 42 spectra/s with tf32 against the workers' 30 or 27
        hours, pace = ("1.2", "30") if which == "old" else ("1.4", "27")
        assert f"window {hours} h at {pace} spectra/s, set by the data workers" in estimate
        assert f"comb {hours} h at {pace} spectra/s, set by the data workers" in estimate
        # at the active-bin cap (26 and 25 spectra/s) the GPU would be slower than 30, not 27
        assert ("up to 2.9 h should every step take as long as with every spectrum at the "
                "active-bin cap" in estimate) == (which == "old")


def test_more_workers_than_setup_measured_do_not_name_the_gpu_as_the_pace(tmp_path, monkeypatch,
                                                                         capsys):
    """The user's case: setup measured 13 workers (30.4 spectra/s) within 16 GB, training ran
    with --ram-gb 48 and so 20 workers (22 now), which delivered 26-27 spectra/s. Scaled up to 22
    they would be faster than the GPU (42 and 38 spectra/s on the first training batch), so the
    GPU is not named as what sets the pace, and the command that measures 22 is."""
    _computer(monkeypatch, 96, 24)
    train_all = _train_all_in(tmp_path, monkeypatch)
    train_all.MACHINE.write_text(json.dumps(OLD_MACHINE))
    for name in train_all.DEFAULT_RUNS:
        (tmp_path / train_all.RUN_TABLE[name]["out"]).write_text("checkpoint")
    commands = []
    monkeypatch.setattr(train_all.subprocess, "Popen", _FakeTraining(commands, [([], 0)]))
    monkeypatch.setattr(train_all.subprocess, "run",
                        lambda cmd, **_kw: SimpleNamespace(returncode=0))
    monkeypatch.setattr(train_all.signal, "signal", lambda *_a: None)
    monkeypatch.setattr(sys, "argv", ["train_all.py", "--device", "cpu", "--ram-gb", "48",
                                      "--one-at-a-time"])
    assert train_all.main() == 0
    assert [_flag(c, "--workers") for c in commands] == ["22"] * 2
    estimate = capsys.readouterr().out.split("[train_all] about ")[1].splitlines()[0]
    assert "window 0.9 h at 42 spectra/s, set by the GPU or by the data workers" in estimate
    assert "comb 1.0 h at 38 spectra/s, set by the GPU or by the data workers" in estimate
    assert "set by the GPU on setup's first training batch" not in estimate
    assert ("setup's for 13, scaled to 22: an upper bound (on a processor with efficiency cores "
            "each further worker adds less), so the time may be longer and the data workers may "
            "set the pace; to measure 22: ") in estimate
    assert "probe.py --ram-gb 48 --gpu-memory-gb 14" in estimate


@pytest.mark.parametrize("machine", [OLDER_MACHINE, OLD_MACHINE, NEW_MACHINE],
                         ids=["older", "old", "new"])
def test_a_ram_pause_resumes_with_two_workers_fewer(tmp_path, monkeypatch, capsys, machine):
    train_all = _train_all_in(tmp_path, monkeypatch)
    train_all.MACHINE.write_text(json.dumps(machine))
    commands = []
    budget = ["memory budget of 16 GB reached (16.2 GB in use): state saved\n"]
    monkeypatch.setattr(train_all.subprocess, "Popen", _FakeTraining(
        commands, [(budget, train_all.MEMORY), (["done\n"], 0)]))
    stage = train_all.make_run("window")
    pool = {"workers": machine["workers"]}
    assert train_all.run_stage(stage, pool, ["--max-ram-gb", "16"], "cuda", False) == 0
    n = machine["workers"]
    assert [_flag(c, "--workers") for c in commands] == [str(n), str(n - 2)]
    assert [c[-1] for c in commands] == ["--restart", "--resume"]
    after = json.loads(train_all.MACHINE.read_text())
    assert after == {**machine, "workers": n - 2}  # remembered, nothing else changed
    assert f"the RAM budget was reached; resuming with {n - 2} workers" in capsys.readouterr().out


def test_the_estimate_names_what_sets_the_pace_and_its_bounds():
    train_all = _load("train_all")
    assert train_all.speedup_name(["index_select", "tf32"]) == "tf32+index_select"
    assert train_all.speedup_name([]) == "none"
    assert _load("probe").config_name(("index_select", "tf32")) == "tf32+index_select"
    machine = {**OLD_MACHINE, "v6_spectra_per_second": 30.0, "v6_workers": 10,
               "gpu_views": {"window": {"batch": 4, "peak_gb": 3.0, "step_seconds": 0.25,
                                        "unchunked": {"batch": 4, "peak_gb": 5.0,
                                                      "step_seconds": 0.125}}},
               "speedup_timings": {"window": {"tf32": 100.0}}}
    run = train_all.make_run("window")
    run["gpu_speedups"] = ["tf32"]
    # the first training batch: 40 spectra/s, the workers' 30 set the pace; at the active-bin
    # cap the GPU would take 16 a second
    text = train_all.time_estimate([run], machine, 10)
    assert "window 1.2 h at 30 spectra/s, set by the data workers" in text
    assert "up to 2.3 h should every step take as long as with every spectrum at the " in text
    # another number of workers than setup measured: scaled, and said so
    text = train_all.time_estimate([run], machine, 8)
    assert "window 1.5 h at 24 spectra/s" in text
    assert "the data workers' rate is setup's for 10, scaled to 8" in text
    assert "upper bound" not in text  # fewer: each is at least as fast as measured
    # more than measured (the user's 13 measured, 20 trained): scaled up, the rate is an upper
    # bound, so a GPU slower than it may or may not set the pace, and the measurement is named
    text = train_all.time_estimate([run], machine, 20, "probe.py --ram-gb 48")
    assert "window 0.9 h at 40 spectra/s, set by the GPU or by the data workers" in text
    assert ("setup's for 10, scaled to 20: an upper bound (on a processor with efficiency cores "
            "each further worker adds less), so the time may be longer and the data workers may "
            "set the pace; to measure 20: probe.py --ram-gb 48") in text
    assert train_all.training_hours([run], machine, 20)["runs"][0]["set_by"] == "either"
    # scaled up and still slower than the GPU: the workers set the pace all the same
    text = train_all.time_estimate([run], machine, 13)
    assert "window 0.9 h at 39 spectra/s, set by the data workers" in text
    assert "scaled to 13: an upper bound" in text and "so the time may be longer" in text
    assert "may set the pace" not in text and "to measure" not in text
    # a chunking other than the one the speedups were measured with: the active-bin cap
    run["head_chunk"] = None
    rates = train_all.gpu_rates(machine, run)
    assert rates["batch"] is None and rates["cap"] == 32.0
    assert "window 1.2 h at 30 spectra/s, set by the data workers" in train_all.time_estimate(
        [run], machine, 10)
    machine["speedup_timings"]["window"]["tf32"] = 160.0  # 25 spectra/s on the first batch
    run["head_chunk"] = 16
    assert "set by the GPU on setup's first training batch" in train_all.time_estimate(
        [run], machine, 10)


# ------------------------------------------------------------------ speedups only in chunks
#: machine.json of the user's setup of 2026-11-25 (package f6b8186, the RTX 4080 SUPER of the
#: profile of that day), as far as train_all's choices go: all charges at once measured faster
#: at the active-bin cap (window 149 against 182 ms, 8.87 GB reserved) with the GPU setting the
#: pace, then cuDNN's benchmark and the index_select head kept for both views on the runs' first
#: training batch, all charges at once (81 against 125 ms). The profile of the same computer
#: (window view): on eight of the runs' batches that configuration gave no result within 900 s,
#: nor did cuDNN's benchmark alone; the index_select head alone, all charges at once, took the
#: reserve to 13.17 GB of the 13.25 the cap left, with steps of up to 16 s; in chunks of 8, 16 or
#: 32 the same speedups took 104-106 ms a step with 3.1-6.0 GB reserved
USER_MACHINE = {
    "recipe": "v4", "workers": 20, "ram_budget_gb": 32.0, "ram_budget_default": True,
    "gpu": "NVIDIA GeForce RTX 4080 SUPER", "gpu_total_gb": 16.0, "gpu_memory_gb": 14.0,
    "gpu_batch": 4, "head_chunk": 16, "head_chunks": {"window": None, "comb": None},
    "main_gb": 2.47, "worker_gb": 0.74, "v4_spectra_per_second": 52.0, "v4_workers": 20,
    "gpu_views": {
        "window": {"batch": 4, "peak_gb": 2.98, "allocated_gb": 2.14, "step_seconds": 0.1815,
                   "unchunked": {"batch": 4, "peak_gb": 8.87, "allocated_gb": 6.67,
                                 "step_seconds": 0.1487}},
        "comb": {"batch": 4, "peak_gb": 2.86, "allocated_gb": 2.16, "step_seconds": 0.1933,
                 "unchunked": {"batch": 4, "peak_gb": 8.94, "allocated_gb": 6.69,
                               "step_seconds": 0.1608}}},
    "gpu_speedups": {"window": ["cudnn_benchmark", "index_select"],
                     "comb": ["cudnn_benchmark", "index_select"]},
    "speedup_timings": {
        "window": {"none": 124.88, "cudnn_benchmark": 110.04, "tf32": 124.53,
                   "index_select": 96.88, "fused_adamw": 124.35,
                   "cudnn_benchmark+index_select": 80.94},
        "comb": {"none": 135.99, "cudnn_benchmark": 125.14, "tf32": 136.66,
                 "index_select": 107.36, "fused_adamw": 135.34,
                 "cudnn_benchmark+index_select": 91.03}}}


def _roomy(machine: dict, peak_gb: float = 6.0) -> dict:
    """``machine`` with all charges at once measured at ``peak_gb`` in both views: 6 GB x 1.5 =
    9 GB, under the 11.25 GB a cap of 14 GB leaves with 2 GB to spare."""
    views = {v: {**m, "unchunked": {**m["unchunked"], "peak_gb": peak_gb}}
             for v, m in machine["gpu_views"].items()}
    return {**machine, "gpu_views": views}


@pytest.mark.parametrize("cap", [14.0, 12.0])
def test_a_view_with_gpu_speedups_trains_in_chunks(cap):
    train_all = _load("train_all")
    for view in ("window", "comb"):  # the user's setup: in chunks, with its speedups
        for rate in (52.0, None):  # setup's workers (recipe v4), and none for this recipe
            assert train_all.head_chunk_for(USER_MACHINE, view, cap, 4, rate) == 16
        assert train_all.speedups_for(USER_MACHINE, view) == ["cudnn_benchmark", "index_select"]
        # without speedups the user's peaks leave too little room either: 8.87 x 1.5 = 13.3 GB
        # and 8.94 x 1.5 = 13.4 GB against 11.25 (14 GB) or 9.25 (12 GB)
        assert train_all.head_chunk_for({**USER_MACHINE, "gpu_speedups": {}}, view, cap, 4,
                                        52.0) == 16
    roomy = _roomy(USER_MACHINE)
    assert train_all.head_chunk_for(roomy, "window", 14.0, 4, 52.0) == 16  # speedups: chunks
    for none in ({}, {"window": []}, {"window": ["turbo"]}, ["window"]):  # no known speedup
        assert train_all.head_chunk_for({**roomy, "gpu_speedups": none}, "window", 14.0, 4,
                                        52.0) is None
    # and only where the GPU sets the pace: in chunks it takes 22 spectra a second (4 in the
    # 182 ms of a chunked step), more than data workers delivering 20 would give it
    assert train_all.head_chunk_for({**roomy, "gpu_speedups": {}}, "window", 14.0, 4,
                                    20.0) == 16


def test_train_all_trains_the_users_setup_in_chunks_with_its_speedups(tmp_path, monkeypatch,
                                                                     capsys):
    """train_all on the user's machine.json as it is: both runs 16 charges at a time, with
    cuDNN's benchmark and the index_select head, without setup running again."""
    train_all = _train_all_in(tmp_path, monkeypatch)
    train_all.MACHINE.write_text(json.dumps(USER_MACHINE))
    for name in train_all.DEFAULT_RUNS:  # what the trainings leave, for the export
        (tmp_path / train_all.RUN_TABLE[name]["out"]).write_text("checkpoint")
    commands = []
    monkeypatch.setattr(train_all.subprocess, "Popen", _FakeTraining(commands, [([], 0)]))
    monkeypatch.setattr(train_all.subprocess, "run",
                        lambda cmd, **_kw: SimpleNamespace(returncode=0))
    monkeypatch.setattr(train_all.signal, "signal", lambda *_a: None)
    monkeypatch.setattr(sys, "argv", ["train_all.py", "--device", "cpu"])
    assert train_all.main() == 0
    # both views in one process: one value for both, or one per view separated by '/'
    assert [_flag(c, "--view") for c in commands] == ["window,comb"]
    assert [_flag(c, "--head-chunk") for c in commands] == ["16"]
    assert [_flag(c, "--gpu-speedups") for c in commands] == ["cudnn_benchmark,index_select"]
    # the crawl guard's pace: setup's step at the cap, in chunks, of each view
    assert [_flag(c, "--expected-step-seconds") for c in commands] == ["0.1815/0.1933"]
    assert [_flag(c, "--out") for c in commands] == [
        "runs/ladder_v6_window.pt,runs/ladder_v6_comb.pt"]
    text = capsys.readouterr().out
    assert text.count("scoring 16 charges at a time; GPU speedups cudnn_benchmark, "
                      "index_select") == 2
    assert "all charges at once" not in text


def test_the_crawl_guards_pace_is_setups_step_at_the_cap_in_the_runs_chunking():
    train_all = _load("train_all")
    assert train_all.cap_step_seconds(USER_MACHINE, "window", 4) == {"chunks": 0.1815,
                                                                     "all": 0.1487}
    assert train_all.cap_step_seconds(USER_MACHINE, "comb", 8) == {"chunks": 0.3866,
                                                                   "all": 0.3216}
    assert train_all.cap_step_seconds({}, "window", 4) == {"chunks": None, "all": None}
    earlier = {"gpu_views": {"window": {"batch": 4, "peak_gb": 2.98, "step_seconds": 0.1815}}}
    assert train_all.cap_step_seconds(earlier, "window", 4) == {"chunks": 0.1815, "all": None}


def test_the_estimate_takes_a_speedup_timing_only_with_its_chunking():
    train_all = _load("train_all")
    probe = _load("probe")
    machine = {**_roomy(USER_MACHINE), "speedup_chunks": {"window": 16, "comb": 16},
               "speedup_timings": {"window": {"none": 150.0, "tf32": 100.0}}}
    run = {"view": "window", "head_chunk": 16, "gpu_speedups": ["tf32"]}
    assert train_all.gpu_rates(machine, run)["batch_ms"] == 100.0
    assert probe.window_step_seconds(machine, machine, 16, ["tf32"]) == 0.1
    run = {"view": "window", "head_chunk": None, "gpu_speedups": []}  # measured in chunks only
    rates = train_all.gpu_rates(machine, run)
    assert rates["batch_ms"] is None and rates["cap_ms"] == pytest.approx(148.7)
    assert probe.window_step_seconds(machine, machine, None, []) == 0.1487  # the cap's step
    # an earlier setup measured them with the chunking it chose for the runs (head_chunks)
    older = {k: v for k, v in machine.items() if k != "speedup_chunks"}
    assert train_all.gpu_rates(older, run)["batch_ms"] == 150.0
    assert probe.window_step_seconds(older, older, None, []) == 0.15
    assert train_all.gpu_rates(older, {**run, "head_chunk": 16})["batch_ms"] is None


def test_the_probe_measures_the_speedups_in_chunks_then_chooses_the_chunking(tmp_path,
                                                                            monkeypatch, capsys):
    """All charges at once measured faster with room to spare and the GPU setting the pace: a
    view whose speedups are kept trains in chunks, as they were measured; one without speedups
    all at once. The data-loading test trains the window view as its runs will. machine.json
    records the chunking the speedups were measured with, the memory each step reserved and the
    GPU memory free when the measurement began."""
    import torch

    import lcmsdeconv.nn.machine as nn_machine

    probe = _load("probe")
    # the two views train together: the window view in chunks and the comb view all at once
    # take (3 + 4) x 1.5 = 10.5 GB, under the 11.25 a cap of 14 GB leaves with 2 GB to spare
    step = {"batch": 4, "peak_gb": 3.0, "step_seconds": 0.8,
            "unchunked": {"batch": 4, "peak_gb": 4.0, "step_seconds": 0.5}}
    monkeypatch.setattr(probe, "gpu_steps", lambda *_a: {
        "gpu": "Fake GPU", "gpu_total_gb": 16.0,
        "gpu_views": {"window": dict(step), "comb": dict(step)}})
    monkeypatch.setattr(probe, "workers_run", lambda n, **_k: {
        "workers": n, "startup_seconds": 1.0, "spectra_per_second": 10.0 * n, "worker_gb": 0.5,
        "worker_commit_gb": 0.6, "workers_total_gb": 0.5 * n})
    asked, loads = [], []
    reserved = {"window": {"none": 4.1, "cudnn_benchmark+index_select": 4.06},
                "comb": {"none": 4.2}}

    def speedups(view_names, batch, chunks, gpu_gb):
        asked.append(dict(chunks))
        return {"gpu_speedups": {"window": ["cudnn_benchmark", "index_select"], "comb": []},
                "speedup_timings": {
                    "window": {"none": 400.0, "cudnn_benchmark+index_select": 250.0},
                    "comb": {"none": 400.0}},
                "speedup_reserved_gb": reserved}

    def data_loading(workers, rate, batch, chunk, speedups, lr, step_seconds):
        loads.append((chunk, list(speedups), step_seconds))
        return None

    monkeypatch.setattr(probe, "measure_speedups", speedups)
    monkeypatch.setattr(probe, "measure_data_loading", data_loading)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "mem_get_info", lambda *_a: (12.5 * 2**30, 15.99 * 2**30))
    monkeypatch.setattr(nn_machine, "single_threaded_workers", lambda: None)
    out = tmp_path / "machine.json"
    monkeypatch.setattr(sys, "argv", ["probe.py", "--workers", "4", "--out", str(out)])
    assert probe.main() == 0
    info = json.loads(out.read_text())
    assert asked == [{"window": 16, "comb": 16}]
    assert info["speedup_chunks"] == {"window": 16, "comb": 16}
    assert info["head_chunks"] == {"window": 16, "comb": None}
    assert loads == [(16, ["cudnn_benchmark", "index_select"], 0.25)]
    pace = info["pace"]
    assert pace["window"]["gpu_spectra_per_second"] == 16.0  # 4 spectra in 250 ms, in chunks
    # the comb view's "none" was timed in chunks: its run, all at once, is paced by the cap's step
    assert pace["comb"]["gpu_spectra_per_second"] is None
    assert pace["comb"]["gpu_at_cap_spectra_per_second"] == 8.0
    # the two together: every spectrum takes a step of each network, 1 / (0.8 / 4 + 0.5 / 4)
    # spectra a second at the cap; the comb view's all at once was not timed on the batch
    both = pace["window+comb"]
    assert both["gpu_spectra_per_second"] is None
    assert both["gpu_at_cap_spectra_per_second"] == 3.1 and both["set_by"] == "gpu_cap"
    assert info["speedup_reserved_gb"] == reserved and info["gpu_free_gb_at_setup"] == 12.5
    text = capsys.readouterr().out
    assert "memory capped at 14 GB; 12.5 of 16.0 GB free now" in text
    assert "window view, 16 charges at a time:" in text and "comb view, 16 charges at a time:" \
        in text
    assert "window view: training will score 16 charges at a time" in text
    assert "comb view: training will score all charges at once" in text


def test_the_free_gpu_memory_is_read_where_the_driver_tells_it(monkeypatch):
    import torch

    probe = _load("probe")
    monkeypatch.setattr(torch.cuda, "mem_get_info", lambda *_a: (13.004 * 2**30, 16 * 2**30))
    assert probe.gpu_memory_now() == (13.0, 16.0)

    def no_driver(*_a):
        raise RuntimeError("Found no NVIDIA driver on your system")

    monkeypatch.setattr(torch.cuda, "mem_get_info", no_driver)
    assert probe.gpu_memory_now() is None  # the probe goes on without the reading


# ------------------------------------------------------------------ both views in one process
def test_runs_of_the_two_views_train_together_unless_asked_one_at_a_time():
    train_all = _load("train_all")
    runs = {n: train_all.make_run(n) for n in train_all.RUN_TABLE}

    def names(stages, together=True):
        return [train_all.job_name(j) for j in train_all.make_jobs(stages, together)]

    assert names([runs["window"], runs["comb"]]) == ["window+comb"]
    assert names([runs["window"], runs["comb"]], together=False) == ["window", "comb"]
    # each with the first later run of the other view alike in all else
    assert names([runs[n] for n in ("comb", "window-plain", "window", "comb-plain")]) == [
        "comb+window", "window-plain+comb-plain"]
    assert names([runs["window"], runs["window-plain"]]) == ["window", "window-plain"]
    assert names([runs["window"], runs["comb-plain"]]) == ["window", "comb-plain"]  # isotopes
    assert names([runs["comb"]]) == ["comb"]
    assert names([train_all.make_run("window", smoke=True), runs["comb"]]) == ["window", "comb"]


def test_a_process_of_both_views_gets_each_views_options():
    train_all = _load("train_all")
    window, comb = train_all.make_run("window"), train_all.make_run("comb")
    window.update(head_chunk=None, gpu_speedups=["tf32", "index_select"],
                  cap_step_seconds={"chunks": 0.7035, "all": 0.5133})
    comb.update(head_chunk=16, gpu_speedups=[],
                cap_step_seconds={"chunks": 0.8101, "all": 0.618})
    cmd = train_all.job_command([window, comb], "cuda", 2, None, ["--max-ram-gb", "12"],
                                "--resume", hours=3.25)
    assert _flag(cmd, "--view") == "window,comb" and cmd.count("--view") == 1
    assert "--iso-channels" in cmd and _flag(cmd, "--recipe") == "v6"
    assert _flag(cmd, "--head-chunk") == "none/16"
    assert _flag(cmd, "--expected-step-seconds") == "0.5133/0.8101"
    assert _flag(cmd, "--gpu-speedups") == "tf32,index_select/none"
    assert _flag(cmd, "--out") == "runs/ladder_v6_window.pt,runs/ladder_v6_comb.pt"
    assert _flag(cmd, "--max-hours") == "3.250" and cmd[-1] == "--resume"
    # one run alone: its command as before, without a time limit unless one is set
    alone = train_all.job_command([comb], "cuda", 2, None, [], "--restart")
    assert _flag(alone, "--view") == "comb" and _flag(alone, "--head-chunk") == "16"
    assert _flag(alone, "--expected-step-seconds") == "0.8101"
    assert _flag(alone, "--gpu-speedups") == "none" and "--max-hours" not in alone
    assert alone[-3:] == ["runs/ladder_v6_comb.pt", "--keep-pause-files", "--restart"]


#: the user's measurements (USER_MACHINE) on a GPU of 24 GB, an RTX 4090 say
LARGE = {**USER_MACHINE, "gpu": "NVIDIA GeForce RTX 4090", "gpu_total_gb": 24.0}


@pytest.mark.parametrize("total, windows, cap", [
    (None, False, 14.0), (14.6, False, 14.0), (16.0, True, 14.0),  # a T4, the user's 4080
    (22.5, False, 21.5), (22.5, True, 20.5), (24.0, False, 23.0),  # an L4; a 4090
    (39.6, False, 38.6)])                                            # an A100 of 40 GB
def test_a_large_gpu_gives_its_memory_to_the_training(total, windows, cap):
    train_all = _load("train_all")
    assert train_all.default_gpu_memory_gb(total, windows=windows) == cap
    assert train_all.large_gpu({"gpu_total_gb": total}) == (cap > 14.0)


@pytest.mark.parametrize("mib, cap", [
    (15095, 14.0), (16376, 14.0),                    # a T4, a 16 GB card
    (22478, 21.0), (22491, 21.0), (23034, 21.5),     # what an L4 or A10G may report
    (24564, 23.0), (40537, 38.6)])                   # a 4090, an A100 of 40 GB
def test_setup_s_cap_and_the_large_gpu_rule_read_one_figure(monkeypatch, mib, cap):
    """Setup's default cap and train_all.large_gpu both read PyTorch's total_memory, unrounded
    (setup records the bytes): a GPU just below 22 GiB, as an L4 may report, gets both the cap
    and the rule of a large GPU, not the 14 GB cap beside the large-GPU rule."""
    import torch

    train_all, probe = _load("train_all"), _load("probe")
    total = mib * 2**20
    monkeypatch.setattr(torch.cuda, "get_device_properties",
                        lambda *_a: SimpleNamespace(name="Fake GPU", total_memory=total))
    assert probe.gpu_total_bytes() == total
    machine = {"gpu_total_bytes": total, "gpu_total_gb": round(total / 2**30, 2)}
    assert train_all.gpu_total_gib(machine) == total / 2**30
    assert train_all.default_gpu_memory_gb(probe.gpu_total_bytes() / 2**30, windows=False) == cap
    assert train_all.default_gpu_memory_gb(train_all.gpu_total_gib(machine), windows=False) == cap
    assert train_all.large_gpu(machine) == (cap > 14.0)
    # a machine.json of an earlier setup: its rounded figure
    assert train_all.large_gpu({"gpu_total_gb": round(total / 2**30, 1)}) == (cap > 14.0)
    assert train_all.gpu_total_gib({}) is None and not train_all.large_gpu({"gpu_total_gb": "?"})


def test_on_a_large_gpu_the_speedups_score_all_charges_at_once_where_the_estimate_fits():
    """With GPU speedups the estimate takes SPEEDUPS_UNCHUNKED_MARGIN (2.0: the 4080's 1.48 was
    where its cap stopped the reserve, a lower bound): the user's peaks (window 8.87 GB, comb
    8.94 GB all at once) give 17.7 and 17.9 GB. On a 24 GB GPU with the cap near its memory
    (23 GB: 20.25 GB of room once the CUDA context and the 2 GB to spare are taken) a run of one
    view scores all charges at once with its speedups; with the cap of 14 GB it stays in chunks,
    as on the 16 GB GPU."""
    train_all = _load("train_all")
    assert train_all.SPEEDUPS_UNCHUNKED_MARGIN == 2.0 and train_all.UNCHUNKED_MARGIN == 1.5
    for view in ("window", "comb"):
        assert train_all.unchunked_margin(LARGE, view) == 2.0
        assert train_all.head_chunk_for(LARGE, view, 23.0, 4, 52.0) is None
        assert train_all.head_chunk_for(LARGE, view, 14.0, 4, 52.0) == 16  # 17.7 > 11.25
        assert train_all.head_chunk_for(USER_MACHINE, view, 23.0, 4, 52.0) == 16  # 16 GB GPU
        assert train_all.head_chunk_for({**LARGE, "unchunked_failed": [view]}, view, 23.0,
                                        4, 52.0) == 16
        assert train_all.head_chunk_for(LARGE, view, 23.0, 8, 52.0) == 16  # batch unmeasured
    # an L4 (21.95 GiB as PyTorch may count it, cap 21.0: 18.25 GB of room): one view alone
    l4 = {**LARGE, "gpu_total_gb": 21.95}
    assert train_all.head_chunk_for(l4, "window", 21.0, 4, 52.0) is None  # 17.74 <= 18.25
    assert train_all.speedups_for(LARGE, "window") == ["cudnn_benchmark", "index_select"]
    # both views in one process: with the comb view in chunks (2.86 GB; it saves the least all
    # at once) (8.87 + 2.86) x 2.0 = 23.5 GB, too much for 20.25 on the 24 GB card or 18.25 on
    # the L4: both in chunks, the speedups' fastest way that held on the 4080
    assert train_all.job_peak_gb(LARGE, {"window": None, "comb": 16}, 4) == pytest.approx(11.73)
    assert train_all.head_chunks_for(LARGE, ["window", "comb"], 23.0, 4, 52.0) == {
        "window": 16, "comb": 16}
    assert train_all.head_chunks_for(l4, ["window", "comb"], 21.0, 4, 52.0) == {
        "window": 16, "comb": 16}
    # without speedups the measured factor (1.29) is covered by 1.5: 17.6 GB fits in 20.25
    plain = {**LARGE, "gpu_speedups": {"window": [], "comb": []}}
    assert train_all.unchunked_margin(plain, "window") == 1.5
    assert train_all.head_chunks_for(plain, ["window", "comb"], 23.0, 4, 52.0) == {
        "window": None, "comb": 16}
    # an A100 of 40 GB holds both all at once: (8.87 + 8.94) x 2.0 = 35.6 GB under
    # 38.6 - 0.75 - 2
    a100 = {**LARGE, "gpu_total_gb": 39.6}
    assert train_all.head_chunks_for(a100, ["window", "comb"], 38.6, 4, 52.0) == {
        "window": None, "comb": None}
    # the cap of 14 GB on the large GPU: in chunks both
    assert train_all.head_chunks_for(LARGE, ["window", "comb"], 14.0, 4, 52.0) == {
        "window": 16, "comb": 16}


def test_beside_another_network_all_at_once_pays_where_alone_it_would_not():
    """The GPU takes a step of each network per spectrum: in chunks the window view alone takes
    22 spectra a second (4 in 0.1815 s), more than workers delivering 15 give it, so chunks cost
    nothing; beside the comb view's steps the GPU takes 10.7 a second, fewer than 15."""
    train_all = _load("train_all")
    assert train_all.head_chunk_for(LARGE, "window", 23.0, 4, 15.0) == 16
    assert train_all.head_chunk_for(LARGE, "window", 23.0, 4, 15.0,
                                    others_seconds=0.1933 / 4) is None
    a100 = {**LARGE, "gpu_total_gb": 39.6}  # where both fit all at once
    assert train_all.head_chunks_for(a100, ["window", "comb"], 38.6, 4, 15.0)["window"] is None
    assert train_all.head_chunks_for(a100, ["window", "comb"], 38.6, 4, 5.0) == {
        "window": 16, "comb": 16}  # the workers set the pace either way


def test_two_views_that_do_not_fit_together_train_one_after_the_other(tmp_path, monkeypatch,
                                                                      capsys):
    train_all = _train_all_in(tmp_path, monkeypatch)
    train_all.MACHINE.write_text(json.dumps(USER_MACHINE))
    assert train_all.together_problem(USER_MACHINE, ["window", "comb"], 14.0, 4) is None
    problem = train_all.together_problem(USER_MACHINE, ["window", "comb"], 5.0, 4)
    assert "need about 5.8 GB of GPU memory together" in problem  # 2.98 + 2.86
    for name in train_all.DEFAULT_RUNS:
        (tmp_path / train_all.RUN_TABLE[name]["out"]).write_text("checkpoint")
    commands = []
    monkeypatch.setattr(train_all.subprocess, "Popen", _FakeTraining(commands, [([], 0)]))
    monkeypatch.setattr(train_all.subprocess, "run",
                        lambda cmd, **_kw: SimpleNamespace(returncode=0))
    monkeypatch.setattr(train_all.signal, "signal", lambda *_a: None)
    monkeypatch.setattr(sys, "argv", ["train_all.py", "--device", "cpu", "--gpu-memory-gb", "5"])
    assert train_all.main() == 0
    assert [_flag(c, "--view") for c in commands] == ["window", "comb"]
    assert "they train one after the other" in capsys.readouterr().out


def _both(train_all, chunks=(None, None)):
    window, comb = train_all.make_run("window"), train_all.make_run("comb")
    for st, chunk in zip((window, comb), chunks):
        st.update(head_chunk=chunk, gpu_speedups=["index_select"],
                  cap_step_seconds={"chunks": 0.7, "all": 0.5})
    return [window, comb]


def _saved(tmp_path, stage, reason, epoch=3):
    import os
    import time

    out = tmp_path / stage["out"]
    out.with_suffix(".resume.pt").write_text("state")
    out.with_suffix(".status.json").write_text(json.dumps(
        {"epoch": epoch, "step": 40, "epochs": 20, "stop_reason": reason}))
    later = time.time() + 1.0  # saved in the session, after it started
    os.utime(out.with_suffix(".resume.pt"), (later, later))


def test_a_crawl_in_a_process_of_both_views_puts_that_view_in_chunks(tmp_path, monkeypatch,
                                                                     capsys):
    """The crawl guard of the comb view stopped the process (its status says so; the window
    view's says paused): the comb view resumes in chunks, the window view as it was."""
    train_all = _train_all_in(tmp_path, monkeypatch)
    job = _both(train_all)
    commands = []

    class Crawled(_FakeTraining):
        def __call__(self, cmd, **kw):
            proc = super().__call__(cmd, **kw)
            if len(self.record) == 1:
                _saved(tmp_path, job[0], "paused")
                _saved(tmp_path, job[1], "gpu_memory_crawl")
            return proc

    monkeypatch.setattr(train_all.subprocess, "Popen",
                        Crawled(commands, [([], train_all.GPU_CRAWL), ([], 0)]))
    assert train_all.run_job(job, {"workers": 2}, [], "cuda", False) == 0
    assert len(commands) == 2 and "--head-chunk" not in commands[0]
    assert _flag(commands[0], "--expected-step-seconds") == "0.5"
    assert (_flag(commands[1], "--head-chunk"), commands[1][-1]) == ("none/16", "--resume")
    assert _flag(commands[1], "--expected-step-seconds") == "0.5/0.7"
    assert json.loads(train_all.MACHINE.read_text())["unchunked_failed"] == ["comb"]
    assert train_all.failed_views == {"comb"}
    text = capsys.readouterr().out
    assert "comb: the GPU slowed to seconds a step scoring all charges at once" in text
    assert "window: the GPU slowed" not in text
    # each run's console log holds the whole output of the process
    for st in job:
        log = (tmp_path / st["out"]).with_suffix(".console.log").read_text()
        assert log.count("=== ") == 2 and "--view window,comb" in log


@pytest.mark.parametrize("told, chunks", [(True, "16/none"), (False, "16")])
def test_out_of_gpu_memory_in_a_process_of_both_views(tmp_path, monkeypatch, told, chunks):
    """The view whose training step failed goes on in chunks; where the output does not tell
    which (an error outside the training steps), both."""
    train_all = _train_all_in(tmp_path, monkeypatch)
    job = _both(train_all)
    commands = []
    oom = [*(["the training step of the window view failed\n"] if told else []),
           "torch.OutOfMemoryError: CUDA out of memory.\n"]
    monkeypatch.setattr(train_all.subprocess, "Popen",
                        _FakeTraining(commands, [(oom, 1), ([], 0)]))
    assert train_all.run_job(job, {"workers": 2}, [], "cuda", False) == 0
    assert _flag(commands[1], "--head-chunk") == chunks
    failed = json.loads(train_all.MACHINE.read_text())["unchunked_failed"]
    assert failed == (["window"] if told else ["window", "comb"])


def test_a_restart_resumes_one_view_and_starts_the_other_afresh(tmp_path, monkeypatch):
    """After a fallback in a restarted process, a view whose state was saved in this session
    resumes; one whose state is older (the restart's to discard) is not resumed from it."""
    import os

    train_all = _train_all_in(tmp_path, monkeypatch)
    job = _both(train_all)
    stale = (tmp_path / job[1]["out"]).with_suffix(".resume.pt")
    commands = []

    class Saved(_FakeTraining):
        def __call__(self, cmd, **kw):
            proc = super().__call__(cmd, **kw)
            if len(self.record) == 1:
                _saved(tmp_path, job[0], "gpu_memory_crawl")
                stale.write_text("an earlier run's state")
                os.utime(stale, (1.0, 1.0))
            return proc

    monkeypatch.setattr(train_all.subprocess, "Popen",
                        Saved(commands, [([], train_all.GPU_CRAWL), ([], 0)]))
    assert train_all.run_job(job, {"workers": 2}, [], "cuda", True) == 0
    assert [c[-1] for c in commands] == ["--restart", "--resume"]
    assert not stale.exists()  # the comb view starts from the beginning, as the restart asked


def test_a_finished_view_is_left_out_of_the_process(tmp_path, monkeypatch, capsys):
    train_all = _train_all_in(tmp_path, monkeypatch)
    job = _both(train_all)
    out = tmp_path / job[0]["out"]
    out.write_text("checkpoint")
    out.with_suffix(".resume.pt").write_text("state")
    out.with_suffix(".status.json").write_text(json.dumps(
        {"epoch": 20, "step": 0, "epochs": 20, "stop_reason": "finished"}))
    _saved(tmp_path, job[1], "paused")
    commands = []
    monkeypatch.setattr(train_all.subprocess, "Popen", _FakeTraining(commands, [([], 0)]))
    assert train_all.run_job(job, {"workers": 2}, [], "cuda", False) == 0
    assert _flag(commands[0], "--view") == "comb" and commands[0][-1] == "--resume"
    assert "window: already finished" in capsys.readouterr().out


# ------------------------------------------------------------------ the wall-clock limit
def _stopped_at_the_limit(tmp_path, stage, epochs_done=3):
    out = tmp_path / stage["out"]
    out.write_text("checkpoint of epoch 2")
    out.with_suffix(".resume.pt").write_text("state")
    out.with_suffix(".status.json").write_text(json.dumps({
        "epoch": 3, "step": 812, "epochs": 20, "stop_reason": "time_limit",
        "epochs_done": epochs_done, "checkpoint_epoch": 2,
        "time_limit": {"hours": 1.77, "epochs_done": epochs_done, "checkpoint_epoch": 2,
                       "message": "stopped at the wall-clock limit"}}))


def test_the_time_limit_exports_and_packs_the_completed_epochs(tmp_path, monkeypatch, capsys):
    """--max-hours: the training gets the time left less what stopping, the two exports and the
    zip take; stopped there (exit code 6), each network's checkpoint (the best of the epochs
    completed) is exported and checked, its status says so, the zip is a partial upload, and
    train_all ends with exit code 6. Started again, the training resumes."""
    import zipfile

    train_all = _train_all_in(tmp_path, monkeypatch)
    commands, checks = [], []

    class Limited(_FakeTraining):
        def __call__(self, cmd, **kw):
            proc = super().__call__(cmd, **kw)
            if len(self.record) == 1:
                for name in train_all.DEFAULT_RUNS:
                    _stopped_at_the_limit(tmp_path, train_all.make_run(name))
            return proc

    def fake_run(cmd, **_kw):
        checks.append(cmd)
        if "export-onnx" in cmd:
            Path(cmd[cmd.index("-o") + 1]).write_text("onnx")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(train_all.subprocess, "Popen",
                        Limited(commands, [(["wall-clock limit of 1.77 h reached\n"],
                                            train_all.TIME_LIMIT), ([], 0)]))
    monkeypatch.setattr(train_all.subprocess, "run", fake_run)
    monkeypatch.setattr(train_all.signal, "signal", lambda *_a: None)
    monkeypatch.setattr(sys, "argv", ["train_all.py", "--device", "cpu", "--max-hours", "2"])
    assert train_all.main() == train_all.TIME_LIMIT == 6
    assert len(commands) == 1 and commands[0][-1] == "--restart"
    # 2 h less 3 minutes to stop, 2 x 5 to export and check, 1 to pack: about 1.767 h
    assert 1.76 <= float(_flag(commands[0], "--max-hours")) <= 1.767
    assert sum("export-onnx" in c for c in checks) == 2
    assert sum("gpu_training/check_model.py" in c for c in checks) == 2
    for name in train_all.DEFAULT_RUNS:
        status = json.loads((tmp_path / train_all.RUN_TABLE[name]["out"]).with_suffix(
            ".status.json").read_text())
        assert status["stop_reason"] == "time_limit"
        assert {k: status["export"][k] for k in ("onnx", "checked", "checkpoint_epoch")} == {
            "onnx": f"ladder_v6_{name}.onnx", "checked": True, "checkpoint_epoch": 2}
        assert train_all.stage_status(tmp_path / train_all.RUN_TABLE[name]["out"]) == "paused"
    zips = sorted((tmp_path / "runs").glob("upload_partial_*.zip"))
    assert len(zips) == 1
    names = zipfile.ZipFile(zips[0]).namelist()
    for name in ("ladder_v6_window", "ladder_v6_comb"):
        assert f"runs/{name}.onnx" in names and f"runs/{name}.status.json" in names
        # the training states too, for a computer that does not keep its files (Colab)
        assert f"runs/{name}.resume.pt" in names
    # but not this runtime's machine.json under its own name: unpacked into a fresh copy on
    # another GPU, it would replace that runtime's measurements (its cap, size and speedups)
    assert "gpu_training/machine.json" not in names
    assert "gpu_training/machine.source.json" in names
    assert json.loads(zipfile.ZipFile(zips[0]).read("gpu_training/machine.source.json")) == \
        json.loads(train_all.MACHINE.read_text())
    text = capsys.readouterr().out
    assert "time limit: 2 h, until" in text
    assert ("stopped at the time limit of 2 h with the training states saved: window after 3 "
            "of 20 epochs, exported from the checkpoint of epoch 2; comb after 3 of 20 epochs, "
            "exported from the checkpoint of epoch 2. Upload this file: ") in text
    # started again without a limit: the training resumes where the limit stopped it
    monkeypatch.setattr(sys, "argv", ["train_all.py", "--device", "cpu"])
    assert train_all.main() == 0
    assert len(commands) == 2
    assert commands[1][-1] == "--resume" and "--max-hours" not in commands[1]
    # the final upload, for the developers, keeps machine.json as it is
    final = [z for z in (tmp_path / "runs").glob("upload_*.zip") if "partial" not in z.name]
    assert len(final) == 1
    assert "gpu_training/machine.json" in zipfile.ZipFile(final[0]).namelist()


def test_too_little_time_left_starts_no_training(tmp_path, monkeypatch, capsys):
    import time

    train_all = _train_all_in(tmp_path, monkeypatch)
    commands = []
    monkeypatch.setattr(train_all.subprocess, "Popen", _FakeTraining(commands, [([], 0)]))
    job = _both(train_all)
    soon = time.time() + 60.0 * (train_all.MIN_TRAIN_MINUTES - 1)
    assert train_all.run_job(job, {"workers": 2}, [], "cuda", False, soon) == 6
    assert commands == []
    assert "too few to start the training" in capsys.readouterr().out
    # with time enough, the process gets what is left
    later = time.time() + 3600.0
    assert train_all.run_job(job, {"workers": 2}, [], "cuda", False, later) == 0
    assert 0.99 <= float(_flag(commands[0], "--max-hours")) <= 1.0


def test_the_double_click_passes_on_what_setup_left_of_the_time_limit(oneclick, capsys):
    mod, calls, codes = oneclick
    codes["train"] = 6
    assert mod.main(["--max-hours", "4", "--one-at-a-time"]) == 6
    train = calls[1][1]
    assert "--one-at-a-time" in train
    assert 3.99 <= float(train[train.index("--max-hours") + 1]) <= 4.0
    assert "--max-hours" not in calls[0][1]  # setup itself is not limited
    assert "Stopped at the time limit (--max-hours)" in capsys.readouterr().out
