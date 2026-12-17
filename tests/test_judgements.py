"""Judgements on species and runs, and their Chinese texts (lcmsdeconv.judgements,
lcmsdeconv.i18n.zh): every code renders in Chinese, every flag the processing writes maps to a
code, and the results are plain JSON."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from lcmsdeconv import judgements as J
from lcmsdeconv.i18n import zh

SRC = Path(J.__file__).resolve().parent
DOCS = SRC.parents[1] / "web" / "app" / "docs"
CJK = re.compile(r"[一-鿿]")


def _chinese(text: str) -> bool:
    return bool(CJK.search(text or ""))


# ------------------------------------------------------------------ codes and texts
def test_every_code_has_scope_level_and_example():
    for code, info in J.CODES.items():
        assert info["scope"] in ("species", "run", "peak", "any"), code
        assert info["level"] in J.LEVELS, code
        for lv in info.get("levels") or ():
            assert lv in J.LEVELS, code
        assert isinstance(info.get("example"), dict), code


def test_every_code_renders_in_chinese():
    items = J.examples()
    assert {j["code"] for j in items} == set(J.CODES)
    for j in items:
        assert set(j) >= {"code", "level", "params", "text_en", "text_zh"}, j["code"]
        assert j["text_en"], j["code"]
        assert _chinese(j["text_zh"]), (j["code"], j["text_zh"])
        if j["code"] != "flag":
            assert not j["text_zh"].startswith(zh.FLAG_PREFIX_ZH), j["code"]
        assert zh.render(j["code"], j["params"]) == j["text_zh"]
        assert zh.render(j) == j["text_zh"]
        json.dumps(j, ensure_ascii=False, allow_nan=False)


def test_every_code_has_a_short_label():
    for code in J.CODES:
        assert _chinese(zh.CODE_LABEL_ZH.get(code, "")), code


def test_unknown_code_and_unknown_flag_keep_the_english():
    text = zh.render("NO_SUCH_CODE", {"text": "some new note"})
    assert text.startswith(zh.FLAG_PREFIX_ZH) and "some new note" in text
    j = J.flag_judgement("a note no rule knows")
    assert j["code"] == "flag" and j["text_en"] == "a note no rule knows"
    assert j["text_zh"].startswith(zh.FLAG_PREFIX_ZH) and "a note no rule knows" in j["text_zh"]


def test_render_survives_missing_parameters():
    for code in J.CODES:
        assert _chinese(zh.render(code, {})), code
        assert _chinese(zh.render(code, None)), code


# ------------------------------------------------------------------ flags of the processing
def _module_flag_constants() -> dict[str, str]:
    """Every module-level ``*_FLAG`` text in the package (``{module:name: text}``)."""
    out = {}
    for p in sorted(SRC.rglob("*.py")):
        if p.name == "judgements.py" or "i18n" in p.parts:
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign):
                names, value = [t.id for t in node.targets if isinstance(t, ast.Name)], node.value
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                names, value = [node.target.id], node.value
            else:
                continue
            for name in names:
                if name.endswith("_FLAG") and isinstance(value, ast.Constant) \
                        and isinstance(value.value, str):
                    out[f"{p.relative_to(SRC)}:{name}"] = value.value
    return out


def _literal_flags() -> dict[str, str]:
    """Every plain text the package appends to a ``flags`` list or passes as ``flags=[...]``."""
    out = {}
    for p in sorted(SRC.rglob("*.py")):
        if p.name == "judgements.py" or "i18n" in p.parts:
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            texts = []
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                    and node.func.attr == "append":
                owner = node.func.value
                name = owner.attr if isinstance(owner, ast.Attribute) else getattr(owner, "id", "")
                if name == "flags" and node.args and isinstance(node.args[0], ast.Constant):
                    texts.append(node.args[0].value)
            if isinstance(node, ast.keyword) and node.arg == "flags" \
                    and isinstance(node.value, ast.List):
                texts += [e.value for e in node.value.elts if isinstance(e, ast.Constant)]
            for t in texts:
                if isinstance(t, str):
                    out[f"{p.relative_to(SRC)}:{node.lineno if hasattr(node, 'lineno') else 0}"] = t
    return out


def _filled(text: str) -> str:
    return re.sub(r"\{[^}]*\}", "12", text)


def test_every_flag_constant_maps_to_a_code():
    consts = _module_flag_constants()
    assert len(consts) >= 15  # the scan finds the package's flags
    for where, text in consts.items():
        code, _params = J.classify_flag(_filled(text))
        assert code != "flag", (where, text)
        assert _chinese(zh.render(code, _params)), where


def test_every_literal_flag_maps_to_a_code():
    lits = _literal_flags()
    assert lits  # solvent, split, possible_harmonic, ...
    for where, text in lits.items():
        code, _params = J.classify_flag(text)
        assert code != "flag", (where, text)


def test_formatted_flags_map_to_codes():
    from lcmsdeconv.deconv.mono import PIECES_FLAG, reason_text
    from lcmsdeconv.features.identify import READ_OFF_FLAG, bound_text, read_off_text
    from lcmsdeconv.features.isobaric import (
        CANDIDATE_FLAG,
        EXPLAINED_FLAG,
        ISOBARIC_FLAG,
        SPLIT_FLAG,
        TRIM_FLAG,
        UNLISTED_FLAG,
    )
    from lcmsdeconv.features.link import FOLD_FLAG, LATER_FLAG
    from lcmsdeconv.process import MONO_FLAG

    cases = {
        "one charge state: charge read from isotope spacing": "ONE_STATE_ISOTOPE_CHARGE",
        "also seen in positive mode": "OTHER_POLARITY",
        "also seen in negative mode": "OTHER_POLARITY",
        "adduct +Na within 0.5 Da of oxidation": "ADDUCT_NEAR_MODIFICATION",
        "compound class dna chosen automatically": "CLASS_AUTO",
        "possible_harmonic": "POSSIBLE_HARMONIC",
        "flat-topped TIC over 35 % of the peak": "SATURATION_FLAT_TOP",
        "MS response 40 % lower at the apex than on the flanks relative to UV (ESI saturation)":
            "SATURATION_ESI_DROP",
        "ambiguous: +K form of 7012.35 Da or oxidation impurity": "FORM_AMBIGUOUS",
        "ambiguous: +K form of 7012.35 Da read one isotope off, or its oxidation impurity":
            "FORM_AMBIGUOUS",
        bound_text("+TPAO", 7012.35, 0.42): "FORM_TOO_STRONG",
        bound_text("+TPAO", 7012.35, 0.42, ["+Na", "+K"]): "FORM_TOO_STRONG",
        f"{READ_OFF_FLAG} ({read_off_text(1)})": "FORM_READ_OFF",
        FOLD_FLAG + "+Na (7034.33 Da), +K (7050.31 Da)": "FORMS_FOLDED",
        LATER_FLAG + "7012.35 Da at 14.20 min": "LATER_ELUTION",
        MONO_FLAG + reason_text("unresolved"): "MONO_NOT_READ",
        PIECES_FLAG.format(ppm=12.0): "MONO_PIECES",
        ISOBARIC_FLAG + "the +TPAO form of 7012.35 Da: split from it by its elution profile "
        "(z -6, apex 10.21 min, parent 10.05 min, 35 % of the form, 2.4 x what its share of the "
        "parent predicts; template mass 7213.80 Da)": "ISOBARIC_SPLIT",
        SPLIT_FLAG + "+TPAO -> 7213.80 Da at 10.21 min": "FORM_SPLIT",
        SPLIT_FLAG + "7213.80 Da at 10.21 min": "FORM_SPLIT",
        EXPLAINED_FLAG + "+TPAO (7213.80 Da at 10.21 min)": "FORM_EXPLAINED",
        UNLISTED_FLAG + "+Na holds the +K form of a species at 7012.35 Da (10.10 min, 3.1 times "
        "as tall), not reported": "FORM_OF_UNLISTED",
        CANDIDATE_FLAG + "+TPAO form at 7213.80 Da, 10.21 min (candidate: 0.20 % of the run, "
        "4.0 % of the form, z -6; below 0.5 % of the run)": "ISOBARIC_CANDIDATE",
        TRIM_FLAG + "+TPAO, 12 % of it (the trailing flank)": "FORM_TRIMMED",
    }
    for text, want in cases.items():
        code, params = J.classify_flag(text)
        assert code == want, (text, code)
        assert _chinese(zh.render(code, params)), text
        json.dumps(params, allow_nan=False)


def test_candidate_reasons_render_in_chinese():
    from lcmsdeconv.features.isobaric import CANDIDATE_FLAG

    code, params = J.classify_flag(
        CANDIDATE_FLAG + "+TPAO form at 7213.80 Da, 10.21 min (candidate: 0.20 % of the run, "
        "4.0 % of the form, z -6; its ions stand above the form on 2 charge states; "
        "below 0.5 % of the run)")
    assert code == "ISOBARIC_CANDIDATE"
    text = zh.render(code, params)
    assert "its ions" not in text and "below" not in text


# ------------------------------------------------------------------ reasons
def _charge_reasons() -> set[str]:
    """The reason texts lcmsdeconv.features.charge_check writes."""
    tree = ast.parse((SRC / "features" / "charge_check.py").read_text(encoding="utf-8"))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "reason"
                                                for t in node.targets):
            if isinstance(node.value, ast.Constant):
                out.add(node.value.value)
        elif isinstance(node, ast.keyword) and node.arg == "reason" \
                and isinstance(node.value, ast.Constant):
            out.add(node.value.value)
        elif isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == "reason" \
                        and isinstance(v, ast.Constant):
                    out.add(v.value)
        elif isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_untested":
            out.update(a.value for a in node.args if isinstance(a, ast.Constant))
    return {r for r in out if isinstance(r, str) and r}


def test_every_charge_check_reason_has_chinese():
    reasons = _charge_reasons()
    assert len(reasons) >= 10
    for r in reasons:
        assert r in zh.CHARGE_REASON_ZH, r
        assert _chinese(zh.charge_reason_zh(r)), r
        assert _chinese(zh.charge_reason_zh("not tested: " + r)), r


def test_every_mono_reason_has_chinese():
    from lcmsdeconv.deconv import mono

    tree = ast.parse(Path(mono.__file__).read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "reason_text")
    table = next(n for n in ast.walk(fn) if isinstance(n, ast.Dict))
    codes = {k.value for k in table.keys if isinstance(k, ast.Constant)}
    assert codes == set(J.MONO_REASON_CODES)
    for code in codes:
        text = mono.reason_text(code)
        assert J.mono_reason_code(text) == code
        assert _chinese(zh.MONO_REASON_ZH[code]), code
        assert zh.mono_reason_zh(text) == zh.MONO_REASON_ZH[code]


# ------------------------------------------------------------------ species and run dicts
def _results() -> tuple[dict, dict]:
    """A small results.json-like run: a main species, an impurity with one charge state and a
    species below the impurity table's floor."""
    from lcmsdeconv.deconv.mono import reason_text
    from lcmsdeconv.features.charge_check import NO_SECOND_FLAG
    from lcmsdeconv.process import MONO_FLAG

    main = {"id": 1, "name": "7012.35 Da", "mass": 7012.35, "mass_type": "average",
            "mass_average": 7012.35, "mass_mono": None,
            "mass_mono_reason": reason_text("unresolved"),
            "charges": {"5": 0.3, "6": 0.5, "7": 0.2}, "charges_confirmed": [5, 6],
            "charges_unconfirmed": [7], "unconfirmed_charge_share": 0.2,
            "annotations": ["main component"], "flags": [], "mass_spread_ppm": 8.0,
            "rt": 10.05, "polarity": -1,
            "charge_check": {"status": "tested", "method": "isotope peaks", "reason": "",
                             "reference_charge": 6,
                             "states": {"6": {"status": "reference", "reason": ""},
                                        "5": {"status": "confirmed", "reason": ""},
                                        "7": {"status": "not confirmed",
                                              "reason": "no signal at the m/z its isotope "
                                                        "peaks predict"}}}}
    imp = {"id": 2, "name": "6708.15 Da", "mass": 6708.15, "mass_type": "average",
           "mass_average": 6708.15, "mass_mono": None,
           "charges": {"6": 1.0}, "charges_confirmed": [6],
           "annotations": ["-304.20 Da vs main", "n-1 (dT)"],
           "flags": [NO_SECOND_FLAG, MONO_FLAG + reason_text("weak"), "a note no rule knows"],
           "mass_spread_ppm": 45.0, "rt": 9.80, "polarity": -1,
           "charge_check": {"status": "untested", "reason": "one charge state",
                            "reference_charge": None, "states": {}}}
    low = {"id": 3, "name": "5000.00 Da", "mass": 5000.0, "mass_type": "average",
           "charges": {"5": 1.0}, "annotations": [], "flags": [], "rt": 12.0, "polarity": -1}
    result = {
        "species": [main, imp, low],
        "impurities": [{"id": 1, "percent": 97.0, "percent_base": 97.0, "n_adduct_forms": 0},
                       {"id": 2, "percent": 0.05, "percent_base": 0.05, "n_adduct_forms": 0}],
        "warnings": ["a warning no pattern knows"],
        "software": {"settings": {"second_charge_state_min_mass": 2000.0,
                                  "impurity_floor_pct": 0.01}},
    }
    return main, result


def test_species_and_run_judgements_are_plain_json():
    main, result = _results()
    for sp in result["species"]:
        items = J.species_judgements(sp, result)
        json.dumps(items, ensure_ascii=False, allow_nan=False)
        for j in items:
            assert j["level"] in J.LEVELS
            assert _chinese(j["text_zh"]), j
    run = J.run_judgements(result)
    json.dumps(run, ensure_ascii=False, allow_nan=False)
    for j in run:
        assert _chinese(j["text_zh"]), j


def test_species_judgements_read_the_species():
    main, result = _results()
    codes = J.codes_of(J.species_judgements(main, result))
    assert "MAIN_COMPONENT" in codes
    assert "CHARGE_UNCONFIRMED" in codes
    imp = result["species"][1]
    items = J.species_judgements(imp, result)
    codes = J.codes_of(items)
    for want in ("NO_SECOND_CHARGE_STATE", "MONO_NOT_READ", "LOW_ABUNDANCE", "MASS_SPREAD",
                 "flag"):
        assert want in codes, (want, codes)
    # most severe first
    order = [J.LEVELS.index(j["level"]) for j in items]
    assert order == sorted(order)
    low = result["species"][2]
    assert "BELOW_FLOOR" in J.codes_of(J.species_judgements(low, result))
    # without the run, only what the species holds
    alone = J.codes_of(J.species_judgements(imp))
    assert "LOW_ABUNDANCE" not in alone and "NO_SECOND_CHARGE_STATE" in alone


def test_unconfirmed_state_rows_carry_their_status():
    main, result = _results()
    j = next(x for x in J.species_judgements(main, result) if x["code"] == "CHARGE_UNCONFIRMED")
    rows = j["params"]["states"]
    assert rows == [{"z": 7, "status": "not confirmed",
                     "reason": "no signal at the m/z its isotope peaks predict", "share_pct": 20.0}]
    assert j["level"] == "warn" and j["params"]["share_pct"] == 20.0
    assert zh.CHARGE_REASON_ZH[rows[0]["reason"]] in j["text_zh"]


def test_peak_judgements():
    for flag, code in (("solvent", "PEAK_SOLVENT"), ("shoulder", "PEAK_SHOULDER"),
                       ("tangent skim (rear)", "PEAK_SKIM_REAR")):
        items = J.peak_judgements({"id": 1, "flags": [flag]})
        assert J.codes_of(items) == [code]
        assert _chinese(items[0]["text_zh"])


# ------------------------------------------------------------------ tables, warnings, titles
def test_columns_have_chinese_labels():
    from lcmsdeconv.tables import PEAK_COLUMNS, species_columns

    rows = [{"mass_type": "mono", "isobaric_with": [1]}]
    keys = {k for k, _ in species_columns(rows, merged=False)}
    keys |= {k for k, _ in species_columns([], merged=True)}
    keys |= {k for k, _ in PEAK_COLUMNS}
    for k in keys:
        assert _chinese(zh.COLUMN_ZH.get(k, "")) or k == "id", k
        assert zh.column_zh(k), k
    assert zh.column_zh("mass", "Average mass (Da)").startswith("平均质量")
    assert "主" in zh.column_zh("percent_base", "% (base form, primary)")


def test_warnings_translate_or_stay_english():
    from lcmsdeconv.core.method import MONO_MIGRATION_WARNING

    assert zh.warning_known(MONO_MIGRATION_WARNING)
    assert _chinese(zh.warning_zh(MONO_MIGRATION_WARNING))
    text = "a warning no pattern knows"
    assert not zh.warning_known(text)
    assert zh.warning_zh(text) == text


def test_every_bundled_method_has_a_chinese_title():
    configs = SRC / "configs"
    for p in sorted(configs.glob("*.yaml")):
        assert _chinese(zh.title_zh(p.stem)), p.stem
    assert zh.title_zh("no_such_method", "x") == "x"


# ------------------------------------------------------------------ documentation
@pytest.mark.skipif(not (DOCS / "judgements.md").is_file(), reason="no web documentation")
def test_every_code_has_a_documentation_anchor():
    text = (DOCS / "judgements.md").read_text(encoding="utf-8")
    anchors = set(re.findall(r"\{#([A-Za-z0-9_.:-]+)\}", text))
    for code in J.CODES:
        assert code.lower().replace("_", "-") in anchors, code


# ------------------------------------------------------------------ forms kept out, region edges
def _kept_out_result() -> tuple[dict, dict]:
    """A species whose merged amount leaves out three forms, one for each recorded reason."""
    from lcmsdeconv.features.annotate import KEPT_OUT_FLAG

    sp = {"id": 5, "name": "25403.4 Da", "mass": 25403.4, "charges": {"20": 1.0},
          "annotations": [], "rt": 9.0, "polarity": -1,
          "flags": [KEPT_OUT_FLAG + "+2Na (contested), +Na (contested), +NH4 (ambiguous)"]}
    forms = [
        {"parent": 5, "adduct": "+2Na", "how": "fitted",
         "kept_out": "contested: beyond its ladder (+2Na 32.9 x what +Na predict)"},
        {"parent": 5, "adduct": "+Na", "how": "fitted",
         "kept_out": "contested: on the envelope of 4 (25427.85 Da, 2.5 envelope sigmas)"},
        {"parent": 5, "adduct": "+NH4", "how": "fitted",
         "kept_out": "ambiguous: +NH4 form or oxidation impurity read one isotope off"},
        {"parent": 7, "adduct": "+2Na", "how": "fitted",
         "kept_out": "contested: beyond its ladder (+2Na+K without a +K column)"},
    ]
    return sp, {"species": [sp], "impurities": [],
                "adduct_forms": {"merged": False, "forms": forms}}


def test_kept_out_reason_reads_every_recorded_form():
    r = J.kept_out_reason("contested: beyond its ladder (+2TEA+K 138642970.0 x what +K and +TEA "
                          "predict)")
    assert r["kind"] == "ladder" and r["ratio"] == 138642970.0 and r["steps"] == ["+K", "+TEA"]
    r = J.kept_out_reason("contested: beyond its ladder (+2Na+K without a +K column)")
    assert r == {"kind": "ladder", "missing": "+K",
                 "reason": "beyond its ladder (+2Na+K without a +K column)"}
    r = J.kept_out_reason("contested: on the envelope of 4 (25427.85 Da, 2.5 envelope sigmas)")
    assert (r["kind"], r["other_id"], r["other_mass"], r["sigmas"]) == ("envelope", 4, 25427.85,
                                                                       2.5)
    r = J.kept_out_reason("ambiguous: +NH4 form or oxidation impurity")
    assert r["kind"] == "ambiguous" and r["modification"] == "oxidation" and not r["read_off"]
    assert J.kept_out_reason("contested: something new")["kind"] == ""
    # the texts these read are the ones the guards write
    src = (SRC / "features" / "annotate.py").read_text(encoding="utf-8")
    for part in ('f"beyond its ladder ({r.adduct} without a "', 'f"+{missing[0]} column)"',
                 'f"beyond its ladder ({r.adduct} {r.amount / pred:.1f} x "',
                 'f"what {steps} predict)"', 'f"on the envelope of {p.id} ({_average(p):.2f} Da, "',
                 'f"{dist:.1f} envelope sigmas)"'):
        assert part in src, part


def test_forms_kept_out_say_their_own_reason():
    sp, result = _kept_out_result()
    j = next(x for x in J.species_judgements(sp, result) if x["code"] == "FORMS_KEPT_OUT")
    kinds = {i["adduct"]: i.get("kind") for i in j["params"]["items"]}
    assert kinds == {"+2Na": "ladder", "+Na": "envelope", "+NH4": "ambiguous"}
    text = j["text_zh"]
    assert "阶梯" in text and "32.9 倍" in text
    assert "#4" in text and "包络" in text
    assert "氧化" in text
    assert "拖尾" not in text
    json.dumps(j, ensure_ascii=False, allow_nan=False)
    # without the run's form records: a neutral reason, not one of the two
    alone = next(x for x in J.species_judgements(sp) if x["code"] == "FORMS_KEPT_OUT")
    assert "阶梯" in alone["text_zh"] and "包络" in alone["text_zh"]
    assert "拖尾" not in alone["text_zh"]
    # the species' own record of them, as the Species object holds it
    own = dict(sp, kept_out={"fitted +2Na": "contested: beyond its ladder (+2Na 32.9 x what +Na "
                                            "predict)"})
    j = next(x for x in J.species_judgements(own) if x["code"] == "FORMS_KEPT_OUT")
    assert j["params"]["items"][0]["kind"] == "ladder"


def test_large_ladder_ratios_read_as_powers_of_ten():
    j = J.make("FORMS_KEPT_OUT", {"items": [{"adduct": "+2TEA", "why": "contested",
                                             "kind": "ladder", "ratio": 59894910.8,
                                             "steps": ["+TEA"]}]})
    assert "5.99×10^7 倍" in j["text_zh"]


def test_region_edge_from_the_result_or_from_added_region_records():
    from types import SimpleNamespace

    frames = [SimpleNamespace(rt=12.1 + 0.01 * i) for i in range(81)]  # 12.10 .. 12.90
    region = SimpleNamespace(id=3, polarity=-1, start=12.1, end=12.9, frames=frames)
    sp = {"id": 9, "name": "6000 Da", "mass": 6000.0, "rt_apex": 12.895, "region_id": 3,
          "polarity": -1, "charges": {"5": 1.0}, "annotations": [], "flags": []}
    obj = SimpleNamespace(regions=[region], species=[], impurities=[])
    assert "REGION_EDGE" in J.codes_of(J.species_judgements(sp, obj))
    summary = {"species": [sp], "impurities": []}
    assert "REGION_EDGE" not in J.codes_of(J.species_judgements(sp, summary))
    records = J.region_records(obj)
    assert records == [{"id": 3, "polarity": -1, "start": 12.1, "end": 12.9,
                        "step": pytest.approx(0.01)}]
    json.dumps(records)
    summary["regions"] = records
    j = next(x for x in J.species_judgements(sp, summary) if x["code"] == "REGION_EDGE")
    assert j["params"]["edge"] == "end"
    inner = dict(sp, rt_apex=12.5)
    assert "REGION_EDGE" not in J.codes_of(J.species_judgements(inner, summary))


def test_no_mass_floor_is_not_named():
    for code in ("NO_SECOND_CHARGE_STATE", "RUN_NO_SECOND"):
        zero = J.make(code, {"confirmed": 1, "species": 2, "share_pct": 1.0, "min_mass": 0.0})
        assert "0 Da" not in zero["text_zh"], zero["text_zh"]
        floor = J.make(code, {"confirmed": 1, "species": 2, "share_pct": 1.0,
                              "min_mass": 2000.0})
        assert "2000 Da" in floor["text_zh"]
    assert "小分子" in J.make("NO_SECOND_CHARGE_STATE", {"min_mass": 0.0})["text_zh"]


def test_peak_table_columns_have_their_own_names():
    assert zh.column_zh("id", "#", table="peaks") == "峰号"
    assert zh.column_zh("area", "Area", table="peaks") == "峰面积"
    assert zh.column_zh("area", "Area", table="peaks", area_unit="mAU*s") == "峰面积 (mAU*s)"
    assert zh.column_zh("rt", "RT (min)", table="peaks").startswith("保留时间")
    assert zh.column_zh("height", "Height", table="peaks") == zh.COLUMN_ZH["height"]
    # the species table keeps its own
    assert zh.column_zh("area", "Area (base form)") == zh.COLUMN_ZH["area"]
    assert zh.column_zh("id") == zh.COLUMN_ZH["id"]


def test_spectrum_coverage_judgements_and_their_levels():
    def cov(explained, items):
        return {"species": [], "spectrum_coverage": {
            "n_regions": 2, "explained_pct": explained, "dropped_pct": 3.0,
            "worst": {"region": 1, "polarity": 1, "rt": 4.2, "unexplained_pct": 60.0},
            "n_signals": 4, "n_unreported": len(items), "unreported": items}}

    item = {"rt": 4.2, "mz": 812.4, "z": 3, "charges": [2, 3], "mass": 2434.2, "pct": 0.4,
            "nearest": {"id": 1, "mass": 2400.0, "delta": 34.2, "same": False}}
    run = {j["code"]: j for j in J.run_judgements(cov(92.0, [item]))}
    assert run["RUN_COVERAGE"]["level"] == "info"
    assert "92.0 %" in run["RUN_COVERAGE"]["text_zh"]
    j = run["RUN_UNREPORTED_SIGNALS"]
    assert j["level"] == "info" and j["params"]["items"][0]["nearest_id"] == 1
    assert "2,434" in j["text_zh"] or "2434" in j["text_zh"]
    json.dumps(list(run.values()), ensure_ascii=False, allow_nan=False)
    # below half explained, and a strong signal no species accounts for: both warn
    strong = dict(item, pct=J.UNREPORTED_WARN_PCT + 1.0)
    run = {j["code"]: j for j in J.run_judgements(cov(J.COVERAGE_WARN_PCT - 1.0, [strong]))}
    assert run["RUN_COVERAGE"]["level"] == "warn"
    assert run["RUN_UNREPORTED_SIGNALS"]["level"] == "warn"
    # nothing unreported: no list
    run = J.codes_of(J.run_judgements(cov(99.0, [])))
    assert "RUN_COVERAGE" in run and "RUN_UNREPORTED_SIGNALS" not in run
    # not measured: neither
    run = J.codes_of(J.run_judgements({"species": []}))
    assert "RUN_COVERAGE" not in run
