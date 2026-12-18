"""Comb versions (lcmsdeconv.deconv.comb_versions): the frozen profiles, their files, side-loading,
and the estimator each one builds."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from lcmsdeconv.deconv import comb_versions as cv
from lcmsdeconv.deconv.classical import CombPredictor, gap_filled, make_predictor

#: the profile files the package ships (lcmsdeconv/configs/comb)
SHIPPED = Path(cv.__file__).resolve().parents[1] / "configs" / "comb"


@pytest.fixture(autouse=True)
def clean_loaded():
    yield
    cv.LOADED.clear()
    cv.SHOWN.clear()


def test_v1_is_the_comb_as_it_was():
    """comb v1 builds the estimator the earlier releases built (CombPredictor's defaults, the
    ladder cut at 60, no gap bridging, no wider ladder)."""
    old = CombPredictor(z_max=60)
    v1 = make_predictor("comb@v1", z_max=80)
    assert v1.version == "v1" and v1.z_max == 60
    for k in ("neighbours", "min_snr", "isotope_resolution_factor", "isotope_agreement",
              "isotope_z_max", "ladder_span_div", "bridge_gaps"):
        assert getattr(v1, k) == getattr(old, k), k
    assert v1.settings() == cv.BUILTIN["v1"]["settings"]


def test_the_latest_is_what_comb_means():
    assert cv.LATEST == next(reversed(cv.BUILTIN)) == "v2"
    for name in ("comb", "none", "classical", "", None):
        assert cv.profile(name)["version"] == cv.LATEST
    v2 = make_predictor("comb", z_max=80)
    assert v2.version == "v2" and v2.z_max == 80 and v2.bridge_gaps
    assert make_predictor("comb@v2", z_max=150).z_max == 100   # the ladder's cap
    assert make_predictor("comb@v2", z_max=3).z_max == 3       # the method's upper charge


def test_profile_files_round_trip_and_the_shipped_files_match():
    for v in cv.BUILTIN:
        text = cv.profile_json(v)
        version, p = cv.load_profile(text)
        assert version == v and p["settings"] == cv.BUILTIN[v]["settings"]
        shipped = SHIPPED / f"comb_{v}.json"
        assert shipped.read_text(encoding="utf-8") == text, f"{shipped.name}: regenerate it"
    assert sorted(p.stem for p in SHIPPED.glob("*.json")) == sorted(
        f"comb_{v}" for v in cv.BUILTIN)


def test_a_profile_file_names_a_comb_natively(tmp_path):
    f = tmp_path / "comb_v1.json"
    f.write_text(cv.profile_json("v1"), encoding="utf-8")
    assert make_predictor(str(f), z_max=80).version == "v1"
    other = json.loads(cv.profile_json("v1"))
    other["version"], other["settings"]["min_snr"] = "v1-snr4", 4.0
    f2 = tmp_path / "comb_v1_snr4.json"
    f2.write_text(json.dumps(other), encoding="utf-8")
    p = make_predictor(str(f2), z_max=40)
    assert p.version == "v1-snr4" and p.min_snr == 4.0 and p.z_max == 40
    assert "comb@v1-snr4" in cv.names()


def _doc(**change):
    d = json.loads(cv.profile_json("v1"))
    d["version"] = "old"
    for k, v in change.items():
        if k in cv.SETTINGS:
            d["settings"][k] = v
        else:
            d[k] = v
    return d


@pytest.mark.parametrize("doc, why", [
    ({"format": "something-else"}, "不是峰梳文件"),
    ({"format_version": cv.FORMAT_VERSION + 1}, "更新的程序"),
    ({"version": ""}, "版本名"),
    ({"version": "a@b"}, "版本名"),
    ({"min_snr": -1.0}, "min_snr"),
    ({"ladder_z_cap": 60.5}, "ladder_z_cap"),
    ({"ladder_z_cap": True}, "ladder_z_cap"),
    ({"bridge_gaps": 1}, "bridge_gaps"),
    ({"neighbours": []}, "neighbours"),
    ({"neighbours": [1, 99]}, "neighbours"),
])
def test_a_profile_file_is_checked(doc, why):
    d = _doc(**{k: v for k, v in doc.items()})
    with pytest.raises(cv.CombProfileError) as e:
        cv.register_text(json.dumps(d))
    assert why in e.value.message_zh
    assert not cv.LOADED and not cv.SHOWN


def test_unknown_or_missing_settings_are_refused():
    d = _doc()
    d["settings"]["future_setting"] = 1
    with pytest.raises(cv.CombProfileError, match="does not know") as e:
        cv.register_text(json.dumps(d))
    assert "不认识" in e.value.message_zh
    d = _doc()
    del d["settings"]["min_snr"]
    with pytest.raises(cv.CombProfileError, match="missing"):
        cv.register_text(json.dumps(d))
    with pytest.raises(cv.CombProfileError):
        cv.register_text("not json")


def test_a_built_in_version_cannot_be_loaded_with_other_settings():
    assert cv.register_text(cv.profile_json("v1"))["model"] == "comb@v1"
    d = json.loads(cv.profile_json("v1"))
    d["settings"]["min_snr"] = 5.0
    with pytest.raises(cv.CombProfileError) as e:
        cv.register_text(json.dumps(d))
    assert "内置" in e.value.message_zh
    # nor a loaded one twice with different settings
    cv.register_text(json.dumps(_doc()))
    with pytest.raises(cv.CombProfileError):
        cv.register_text(json.dumps(_doc(min_snr=5.0)))
    assert cv.LOADED["old"]["settings"]["min_snr"] == 3.0


def test_an_unknown_version_says_how_to_get_it():
    with pytest.raises(cv.CombProfileError) as e:
        make_predictor("comb@v0", z_max=40)
    assert "载入" in e.value.message_zh


def test_the_list_holds_the_latest_four_and_the_loaded_ones(monkeypatch):
    six = {f"v{i}": {"date": "2027-01-01", "summary_zh": "", "settings": dict(
        cv.BUILTIN["v1"]["settings"])} for i in range(1, 7)}
    monkeypatch.setattr(cv, "BUILTIN", six)
    monkeypatch.setattr(cv, "LATEST", "v6")
    assert cv.names(cv.WEB_LISTED) == ["comb@v6", "comb@v5", "comb@v4", "comb@v3"]
    # an older built-in version is listed once its file is loaded; every one still resolves
    assert cv.profile("comb@v1")["version"] == "v1"
    cv.register_text(json.dumps({**json.loads(cv.profile_json("v1"))}))
    assert cv.names(cv.WEB_LISTED)[-1] == "comb@v1"
    assert cv.label_zh("comb@v6").endswith("最新）")


def test_gaps_between_coarse_samples_are_bridged():
    s = np.zeros(60)
    s[::6] = np.arange(10) + 1.0           # a sample every 6 bins
    out = gap_filled(s)
    assert out[3] == pytest.approx(1.5) and out[0] == 1.0 and out[54] == 10.0 and out[57] == 0.0
    dense = np.ones(50)
    assert gap_filled(dense) is dense
    s2 = s.copy()
    s2[24:48] = 0.0                         # a gap of 30 bins (5 median spacings): kept
    assert np.all(gap_filled(s2)[25:48] == 0.0)


def test_the_result_records_the_comb_version(tmp_path):
    from lcmsdeconv.core.method import Method
    from lcmsdeconv.io.mzml import read_mzml
    from lcmsdeconv.process import process_run

    from .test_web_api import _synth

    run = read_mzml(_synth(tmp_path))
    m = Method.load("rplc_pos_protein")
    m.deconvolution.model = "comb@v1"
    rec = process_run(run, m).summary()["software"]["charge_reader"]
    assert rec["kind"] == "comb" and rec["version"] == "v1"
    assert rec["settings"] == cv.BUILTIN["v1"]["settings"]
