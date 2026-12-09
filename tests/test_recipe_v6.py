"""Recipe v6 (``--recipe v6``): v5 with resin-made peptides on a Q-TOF, whose frames carry the
isotope-charge channels although the instrument is a time-of-flight one.

The option that does it (``SynthConfig.iso_any_instrument``) is off elsewhere and leaves the
earlier recipes' frames and resume fingerprints as they were; a network trained with it records
that it reads the channels by the method (``iso_by_method``), and reads them on a time-of-flight
spectrum only where the method reads isotope charges.
"""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from lcmsdeconv.synth.config import settings_repr
from lcmsdeconv.synth.frames import generate_frame

ROOT = Path(__file__).resolve().parents[1]
W = 131072


def _script():
    spec = importlib.util.spec_from_file_location("train_charge_net",
                                                  ROOT / "scripts" / "train_charge_net.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_v6_is_v5_with_a_peptide_component():
    script = _script()
    v5, v6 = script.mixture_v5(), script.mixture_v6()
    assert len(v6) == len(v5) + 1
    assert sum(w for w, _ in v6) == pytest.approx(1.0)
    share = 1.0 - script.V6_PEPTIDE_WEIGHT
    for (w5, c5), (w6, c6) in zip(v5, v6):
        assert w6 == pytest.approx(w5 * share)
        assert settings_repr(c6) == settings_repr(c5) and not c6.iso_any_instrument
    weight, peptides = v6[-1]
    assert weight == script.V6_PEPTIDE_WEIGHT
    assert peptides.instrument_kind == "tof" and peptides.polarity == 1
    assert peptides.iso_any_instrument and peptides.iso_neighbour_share
    assert peptides.scan_range == "instrument"
    assert [c.extra.get("synthesis") for c in peptides.classes] == ["spps"]
    # the earlier recipes' fingerprints do not name the new setting
    assert "iso_any_instrument" not in settings_repr(v5)
    assert "iso_any_instrument=True" in settings_repr(v6)


def test_peptide_frames_carry_isotope_channels_on_a_time_of_flight_instrument():
    """With the option, the frame's channels are those the reader gives whatever the
    instrument, and the frame says that its method reads isotope charges; without it the same
    frame holds the same spectrum and empty channels."""
    from dataclasses import replace

    from lcmsdeconv.nn import baseline as bl
    from lcmsdeconv.nn.features import isotope_channels

    peptides = _script().mixture_v6()[-1][1]
    peptides.iso_channels = True
    read = 0
    for seed in (1, 2, 3):
        fs = generate_frame(peptides, np.random.default_rng(seed))
        assert fs.meta["kind"] == "tof" and fs.meta["isotope_mode"] is True
        assert bl.isotope_mode(fs.meta) and bl.spectrum_kind(fs.meta) == "tof"
        grid, y, sigma = bl.frame_grid(peptides, fs)
        assert fs.meta["isotope_neighbour_share"] is True
        whole = isotope_channels(grid, y, sigma, bl.frame_instrument(fs.meta), kinds=None,
                                 neighbour_share=True)
        seg = whole[:, fs.b0:fs.b0 + W]
        np.testing.assert_array_equal(fs.features[4:7, :seg.shape[1]], seg)
        # where a charge is read on the labelled signal, it is the label's most of the time
        on = (fs.features[4] > 0) & (fs.topk_z[:, 0] > 0)
        assert on.sum() > 20
        read += int(on.sum())
        assert (fs.features[4][on] == fs.topk_z[:, 0][on]).mean() > 0.55
        plain = generate_frame(replace(peptides, iso_any_instrument=False,
                                       iso_neighbour_share=False),
                               np.random.default_rng(seed))
        np.testing.assert_array_equal(plain.features[:4], fs.features[:4])
        assert not plain.features[4:7].any() and "isotope_mode" not in plain.meta
    assert read > 100
    # the comb the pipeline runs on such a frame reads isotope charges, as the method does
    assert bl.pipeline_comb(fs.meta).instrument is not None
    assert bl.pipeline_comb(plain.meta).instrument is None


def test_a_network_trained_so_reads_its_channels_by_the_method(tmp_path):
    """The checkpoint and the ONNX sidecar record ``iso_by_method``; the predictor then gives
    the network a time-of-flight spectrum's channels where the method reads isotope charges,
    and empty ones where it does not, as every earlier network gets them."""
    pytest.importorskip("torch")
    pytest.importorskip("onnxruntime")
    import json

    from lcmsdeconv.nn import baseline as bl
    from lcmsdeconv.nn.export import export_onnx
    from lcmsdeconv.nn.infer import ChargePredictor
    from lcmsdeconv.nn.model import build_model
    from lcmsdeconv.nn.train import TrainConfig, _save

    def saved(name, **kw):
        path = tmp_path / name
        _save(path, build_model("small", 100, 7, arch="ladder", window=W, iso=True).state_dict(),
              TrainConfig(arch="ladder", model_size="small", window=W, iso_channels=True, **kw),
              7, None, None, "charge_acc_given_ion")
        return path

    by_method, by_kind = saved("v6.pt", iso_by_method=True), saved("v5.pt")
    assert ChargePredictor(by_method).iso_by_method and not ChargePredictor(by_kind).iso_by_method
    onnx = export_onnx(by_method, tmp_path / "v6.onnx")
    assert json.loads(onnx.with_suffix(".json").read_text())["iso_by_method"] is True
    assert ChargePredictor(onnx).iso_by_method
    onnx5 = export_onnx(by_kind, tmp_path / "v5.onnx")
    assert json.loads(onnx5.with_suffix(".json").read_text())["iso_by_method"] is False

    peptides = _script().mixture_v6()[-1][1]
    peptides.iso_channels = True
    fs = generate_frame(peptides, np.random.default_rng(2))
    grid, y, sigma = bl.frame_grid(peptides, fs)
    assert grid.size <= W and fs.b0 == 0

    def seen_by(pred, isotope_mode):
        seen = []
        run = pred._run
        pred._run = lambda feats: (seen.append(feats), run(feats))[1]
        pred.instrument = bl.frame_instrument(fs.meta)
        pred.isotope_mode = isotope_mode
        pred.isotope_neighbour_share = bool(fs.meta.get("isotope_neighbour_share"))
        pred.predict_grid(grid, y, sigma)
        pred._run = run
        assert len(seen) == 1
        return seen[0]

    v6 = ChargePredictor(by_method)
    np.testing.assert_allclose(seen_by(v6, True), fs.features, rtol=0, atol=1e-6)
    assert not seen_by(v6, False)[4:].any()            # a time-of-flight method without them
    assert not seen_by(ChargePredictor(by_kind), True)[4:].any()   # an earlier network: by kind
    # the comb bar gives the predictor the frame's mode, as process_run gives it the method's
    v6.isotope_mode = False
    bl.charges_on_crop(v6, peptides, fs)
    assert v6.isotope_mode is True


def test_training_refuses_a_flag_that_does_not_match_the_mixture():
    pytest.importorskip("torch")
    from lcmsdeconv.nn.train import TrainConfig, train

    script = _script()
    for flag, mix in ((False, script.mixture_v6()), (True, script.mixture_v5())):
        cfg = TrainConfig(arch="ladder", model_size="small", window=W, iso_channels=True,
                          iso_by_method=flag, epochs=1, train_len=1, val_len=1)
        with pytest.raises(ValueError, match="iso_by_method"):
            train(cfg, synth_config=mix)
