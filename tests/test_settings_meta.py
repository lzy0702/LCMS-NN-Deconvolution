"""The settings registry (lcmsdeconv.settings_meta): a row for every setting of every method, in
Chinese, that round-trips through apply_overrides, with Chinese messages for refused values."""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

import pytest

from lcmsdeconv import settings_meta as S
from lcmsdeconv.core import method as M

CONFIGS = Path(M.__file__).resolve().parents[1] / "configs"
DOCS = Path(M.__file__).resolve().parents[3] / "web" / "app" / "docs"
CJK = re.compile(r"[一-鿿]")
BUNDLED = sorted(p.stem for p in CONFIGS.glob("*.yaml"))
TYPES = {"bool", "int", "float", "choice", "str", "list", "json"}


def _expected_keys(method: M.Method) -> set[str]:
    """Every setting a method file holds: each dataclass field of each section (the nested
    sections and fields the file never holds aside) and each integration signal's fields."""
    keys = {"name", "description"}
    for section, cls in S.SECTIONS:
        for f in dataclasses.fields(cls):
            if (section, f.name) in S._NESTED or (cls, f.name) in S._NOT_WRITTEN:
                continue
            keys.add(f"{section}.{f.name}")
    for signal in method.to_dict().get("integration") or {}:
        for f in dataclasses.fields(M.IntegrationSettings):
            keys.add(f"integration.{signal}.{f.name}")
    return keys


@pytest.mark.parametrize("name", [None] + BUNDLED)
def test_rows_cover_every_setting(name):
    m = M.Method() if name is None else M.Method.load(name)
    rows = S.rows(m)
    keys = [r["key"] for r in rows]
    assert len(keys) == len(set(keys))
    assert set(keys) - set(S.CLI_KEYS) == _expected_keys(m)
    assert keys[:len(S.CLI_KEYS)] == list(S.CLI_KEYS)
    for sig in ("uv", "tic", "deic"):
        assert f"integration.{sig}.slope_sensitivity" in keys


def test_rows_are_chinese_typed_and_json():
    rows = S.rows("iprp_neg_oligo")
    json.dumps(rows, ensure_ascii=False, allow_nan=False)
    groups = [g for g, _, _ in S.GROUPS]
    seen = []
    for r in rows:
        assert {"key", "group_zh", "label_zh", "help_zh", "type", "value", "default", "doc",
                "advanced"} <= set(r), r["key"]
        assert r["type"] in TYPES, r["key"]
        assert CJK.search(r["label_zh"]) and CJK.search(r["group_zh"]), r["key"]
        assert CJK.search(r["help_zh"]), r["key"]
        assert re.fullmatch(r"settings#[a-z0-9-]+", r["doc"]), r["key"]
        assert isinstance(r["advanced"], bool)
        if r["type"] == "choice":
            # names such as Orbitrap, DNA or UV stay as written
            assert r["choices"] and all(c["label_zh"] for c in r["choices"]), r["key"]
            assert any(S._same(r["value"], c["value"]) for c in r["choices"]), r["key"]
        if r["group"] not in seen:
            seen.append(r["group"])
    assert seen == [g for g in groups if g in seen]  # rows come group by group


def test_cli_rows():
    rows = {r["key"]: r for r in S.rows()}
    for key in ("cli.merge_adduct_forms", "cli.split_isobaric_forms", "cli.rt_window",
                "cli.assume_polarity"):
        r = rows[key]
        assert r["group"] == "cli" and r["value"] is None and r["default"] is None
        assert r.get("nullable") is True
    assert rows["cli.rt_window"]["type"] == "list" and rows["cli.rt_window"]["length"] == 2
    assert {c["value"] for c in rows["cli.merge_adduct_forms"]["choices"]} == {None, True, False}


@pytest.mark.parametrize("name", BUNDLED)
def test_values_round_trip(name):
    m = M.Method.load(name)
    base = m.to_dict()
    overrides = {r["key"]: r["value"] for r in S.rows(m)}
    out = S.apply_overrides(base, overrides)
    assert out == base
    assert S.method_with_overrides(m, overrides).to_dict() == base
    # the same through JSON, as the page sends them
    sent = json.loads(json.dumps(overrides))
    assert S.apply_overrides(base, sent) == base


def test_overrides_change_only_their_setting():
    m = M.Method.load("iprp_neg_oligo")
    base = m.to_dict()
    out = S.apply_overrides(base, {"deconvolution.mass_type": "mono",
                                   "regions.rt_window": [1.0, None],
                                   "integration.uv.peak_width": "0.2",
                                   "deconvolution.isotope_charges": "true"})
    assert out["deconvolution"]["mass_type"] == "mono"
    assert out["regions"]["rt_window"] == [1.0, None]
    assert out["integration"]["uv"]["peak_width"] == 0.2
    assert out["deconvolution"]["isotope_charges"] is True
    assert base["deconvolution"]["mass_type"] != "mono"  # the input is not changed
    changed = M.Method.from_dict(out)
    assert changed.deconvolution.mass_type == "mono"


def test_json_settings_accept_text():
    base = M.Method().to_dict()
    events = '[{"time": 0.0, "event": "integration_off", "value": null}]'
    out = S.apply_overrides(base, {"integration.uv.timed_events": events,
                                   "quant.calibration.levels": "[[1, 100], [2, 210]]"})
    assert out["integration"]["uv"]["timed_events"][0]["event"] == "integration_off"
    assert out["quant"]["calibration"]["levels"] == [[1, 100], [2, 210]]


@pytest.mark.parametrize("key, value", [
    ("deconvolution.mass_type", "heaviest"),           # not a choice
    ("instrument.resolution", "fast"),                 # not a number
    ("deconvolution.mass_range", [1000.0]),            # a range needs two values
    ("regions.rt_window", [5.0, 1.0]),                 # start after end
    ("deconvolution.refine_iterations", 1.5),          # not a whole number
    ("no.such.setting", 1),                            # no such setting
    ("cli.no_such_switch", True),                      # no such run switch
    ("cli.merge_adduct_forms", "maybe"),               # not a choice
])
def test_refused_values_say_why_in_chinese(key, value):
    with pytest.raises(S.SettingsError) as info:
        S.apply_overrides(M.Method().to_dict(), {key: value})
    err = info.value
    assert err.errors and all(set(e) == {"key", "message_zh", "message_en"} for e in err.errors)
    assert any(CJK.search(e["message_zh"]) for e in err.errors)
    assert all(e["message_en"] for e in err.errors)
    assert CJK.search(err.message_zh)
    json.dumps(err.errors, ensure_ascii=False)


def test_not_strict_ignores_unknown_keys():
    base = M.Method().to_dict()
    assert S.apply_overrides(base, {"no.such.setting": 1}, strict=False) == base


def test_cli_switches_are_checked_not_written():
    base = M.Method().to_dict()
    ov = {"cli.merge_adduct_forms": True, "cli.split_isobaric_forms": False,
          "cli.rt_window": [1.0, None], "cli.assume_polarity": "negative"}
    assert S.apply_overrides(base, ov) == base
    opts = S.cli_options(ov)
    assert opts == {"merge_adduct_forms": True, "split_isobaric_forms": False,
                    "rt_window": [1.0, None], "assume_polarity": "negative"}
    assert S.cli_options({}) == {"merge_adduct_forms": None, "split_isobaric_forms": None,
                                 "rt_window": None, "assume_polarity": None}
    with pytest.raises(S.SettingsError):
        S.cli_options({"cli.rt_window": [5.0, 1.0]})
    with pytest.raises(S.SettingsError):
        S.cli_options({"cli.assume_polarity": "sideways"})


def test_rows_read_every_method_form():
    m = M.Method.load("iprp_neg_oligo")
    by_obj = S.rows(m)
    assert S.rows(m.to_dict()) == by_obj
    assert S.rows("iprp_neg_oligo") == by_obj
    assert S.rows(m.to_yaml()) == by_obj


@pytest.mark.skipif(not (DOCS / "settings.md").is_file(), reason="no web documentation")
def test_every_row_has_a_documentation_anchor():
    text = (DOCS / "settings.md").read_text(encoding="utf-8")
    anchors = set(re.findall(r"\{#([A-Za-z0-9_.:-]+)\}", text))
    for a in S.doc_anchors():
        assert a in anchors, a
    for r in S.rows():
        assert r["doc"].split("#", 1)[1] in anchors, r["key"]
    for key in S.row_keys():
        if not key.startswith("integration."):
            assert f"`{key}`" in text, key


# ------------------------------------------------------------------ content checks
@pytest.mark.parametrize("key, value", [
    ("deconvolution.charge_range", [50, 2]),           # reversed
    ("deconvolution.mass_range", [60000.0, 1000.0]),   # reversed
    ("deconvolution.mass_range", [1000.0, 1000.0]),    # empty
    ("deconvolution.mz_range", [2000.0, 500.0]),       # reversed
    ("deconvolution.adducts.include", ["Zz"]),         # no adduct, no formula
    ("deconvolution.adducts.exclude", ["H-2"]),        # a formula that takes mass away
    ("integration.uv.timed_events", [{"t": 1}]),       # no time, no event
    ("integration.tic.timed_events", [{"time": 1.0, "event": "no_such_event"}]),
    ("integration.uv.timed_events", [{"time": 1.0, "event": "peak_width", "value": "x"}]),
    ("integration.uv.timed_events", ["integration_off"]),
    ("quant.calibration.levels", [[1.0, 100.0], [2.0]]),
    ("name", ""),                                      # a method needs a name
])
def test_refused_content_says_why_in_chinese(key, value):
    with pytest.raises(S.SettingsError) as info:
        S.apply_overrides(M.Method.load("iprp_neg_oligo"), {key: value})
    err = info.value
    assert all(e["key"] == key for e in err.errors)
    assert all(CJK.search(e["message_zh"]) and e["message_en"] for e in err.errors)
    json.dumps(err.errors, ensure_ascii=False)


@pytest.mark.parametrize("key, value", [
    ("deconvolution.charge_range", [3, 3]),
    ("deconvolution.mz_range", [None, 1500.0]),
    ("deconvolution.adducts.include", ["Na", "C7H17N"]),
    ("integration.uv.timed_events", [{"time": 1.5, "event": "Integration Off", "value": None},
                                     [2.0, "slope_sensitivity", 3.0]]),
    ("quant.calibration.levels", [[1, 100], [2, 210.5]]),
])
def test_accepted_content(key, value):
    out = S.apply_overrides(M.Method.load("iprp_neg_oligo"), {key: value})
    M.Method.from_dict(out)


def test_empty_text_of_an_optional_setting_is_not_set():
    out = S.apply_overrides(M.Method.load("iprp_neg_oligo"),
                            {"acquisition.uv_channel": "", "report.title": "  ",
                             "description": ""})
    assert out["acquisition"]["uv_channel"] is None
    assert out["report"]["title"] is None
    assert out["description"] == ""


def test_changing_the_analyser_type_moves_its_dependants():
    m = M.Method.load("rplc_pos_protein")
    assert (m.instrument.kind, m.instrument.mz_exponent) == ("tof", 0.0)
    orbi = S.method_with_overrides(m, {"instrument.kind": "orbitrap"}).instrument
    assert (orbi.kind, orbi.mz_exponent, orbi.mz_ref) == ("orbitrap", -0.5, 200.0)
    assert orbi.resolution == m.instrument.resolution  # the resolution is the user's to set
    own = S.method_with_overrides(m, {"instrument.kind": "orbitrap",
                                      "instrument.mz_exponent": -0.4,
                                      "instrument.mz_ref": 400.0}).instrument
    assert (own.mz_exponent, own.mz_ref) == (-0.4, 400.0)
    fticr = S.method_with_overrides(m, {"instrument.kind": "fticr"}).instrument
    assert (fticr.mz_exponent, fticr.mz_ref) == (-1.0, 400.0)
    back = S.method_with_overrides(S.method_with_overrides(m, {"instrument.kind": "orbitrap"}),
                                   {"instrument.kind": "tof"}).instrument
    assert (back.mz_exponent, back.mz_ref) == (0.0, 1000.0)
    # the same type sent again changes nothing; a reference m/z set by hand stays
    same = S.apply_overrides(m, {"instrument.kind": "tof"})
    assert same == m.to_dict()
    hand = S.method_with_overrides(m, {"instrument.mz_ref": 600.0})
    kept = S.method_with_overrides(hand, {"instrument.kind": "orbitrap"}).instrument
    assert (kept.mz_ref, kept.mz_exponent) == (600.0, -0.5)
    assert "_kind_before" not in S.apply_overrides(m, {"instrument.resolution": 20000.0})[
        "instrument"]


def test_run_arguments_are_process_run_keywords():
    import inspect

    from lcmsdeconv.process import process_run

    opts = S.cli_options({"cli.merge_adduct_forms": True, "cli.rt_window": [1.0, None],
                          "cli.assume_polarity": "negative"})
    args = S.run_arguments(opts)
    assert "rt_window" not in args
    params = inspect.signature(process_run).parameters
    assert set(args) <= set(params)
    assert args == {"merge_adduct_forms": True, "split_isobaric_forms": None,
                    "assume_polarity": "negative"}
