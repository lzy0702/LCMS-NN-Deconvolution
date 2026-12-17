"""Final results: the software's values with a review, and the recomputed percent.

The bundle here is built by hand (lcmsdeconv.web.bundle/1 shape, small and deterministic): a
peptide main species with resolved isotopes at z = 2-4 (z = 5 unconfirmed), an impurity, a
deamidated form, a species with one charge state, a minor species and an adduct-form sub-row.
"""

from __future__ import annotations

import copy
import csv
import io
import json

import numpy as np
import pytest

from lcmsdeconv.report import final as F

PROTON = 1.007276466812
#: GLSDGEWQQVLNVWGKVEAD (C99H148N26O33): monoisotopic 2229.0702 Da
SEQUENCE = "GLSDGEWQQVLNVWGKVEAD"
MAIN_MONO = 2229.0725
PATTERN = [0.8366, 1.0, 0.6494, 0.30, 0.1097, 0.033, 0.0087, 0.002]

#: (id, name, mono mass, rt, area (base), area merged, charges listed, unconfirmed, flags)
SPECIES = [
    (4, "main", MAIN_MONO, 5.0, 800.0, 830.0, [2, 3, 4], [5], []),
    (7, "unknown -128.09 Da", MAIN_MONO - 128.0950, 4.6, 100.0, 104.0, [2, 3], [], []),
    (2, "unknown +0.98 Da", MAIN_MONO + 0.9840, 5.3, 60.0, 61.0, [2, 3], [], []),
    (9, "unknown +15.99 Da", MAIN_MONO + 15.9949, 5.6, 40.0, 40.0, [3], [],
     ["no_second_charge_state"]),
    (11, "unknown -57.02 Da", MAIN_MONO - 57.0215, 6.1, 20.0, 25.0, [2, 3], [], []),
]


def _gauss(x, mu, sigma):
    return np.exp(-0.5 * ((x - mu) / sigma) ** 2)


def _states(mass, listed, unconfirmed, apex, scale):
    t = np.linspace(apex - 0.5, apex + 0.5, 200)
    out = []
    for z in listed + unconfirmed:
        mz = (mass + z * PROTON) / z
        width = 4.0 / z
        out.append({"z": z, "mz": mz, "mz_lo": mz - 0.02, "mz_hi": mz + width,
                    "status": "listed" if z in listed else "unconfirmed",
                    "eic": {"t": t.tolist(),
                            "y": (scale / z * _gauss(t, apex, 0.06)
                                  * (1.0 if z in listed else 0.05)).tolist()}})
    return out


def _spectrum(mass, zs, scale):
    # a coarse grid with fine windows over each state's isotopes (as a profile spectrum
    # decimated to at most 4000 points keeps them)
    parts = [np.linspace(400.0, 1300.0, 1500)]
    for z in zs:
        c = (mass + z * PROTON) / z
        parts.append(np.linspace(c - 1.0, c + 9.0 / z, 500))
    mz = np.unique(np.concatenate(parts))
    y = np.zeros_like(mz)
    for z in zs:
        for k, a in enumerate(PATTERN):
            c = (mass + k * 1.003355 + z * PROTON) / z
            y += scale / z * a * _gauss(mz, c, c / 40000.0)
    return mz, y


def make_bundle(merged: bool = False) -> dict:
    """A small bundle (lcmsdeconv.web.bundle/1) with view data for every species."""
    t = np.linspace(0.0, 10.0, 1200)
    tic = np.zeros_like(t)
    uv = np.zeros_like(t)
    species, rows = {}, []
    main_area = SPECIES[0][4] if not merged else SPECIES[0][5]
    total = sum(s[5 if merged else 4] for s in SPECIES) + 5.0  # one small species off the table
    for sid, name, mono, rt, area, area_m, listed, unconf, flags in SPECIES:
        tic += area * _gauss(t, rt, 0.08)
        uv += 3 * area * _gauss(t, rt + 0.05, 0.09)
        mz, y = _spectrum(mono, listed, area * 100)
        comb = [{"z": z, "mz": (mono + z * PROTON) / z,
                 "status": "listed" if z in listed else "unconfirmed",
                 "isotopes": [(mono + k * 1.003355 + z * PROTON) / z for k in range(6)],
                 "abundances": PATTERN[:6]}
                for z in listed + unconf]
        view = {"rt_window": [rt - 0.5, rt + 0.5], "apex_rt": rt,
                "states": _states(mono, listed, unconf, rt, area * 50),
                "deconv_eic": {"t": np.linspace(rt - 0.5, rt + 0.5, 200).tolist(),
                               "y": (area * _gauss(np.linspace(rt - 0.5, rt + 0.5, 200), rt,
                                                   0.06)).tolist()},
                "spectrum": {"mz": mz.tolist(), "y": y.tolist(), "rt": [rt - 0.1, rt + 0.1]},
                "comb": comb,
                "uv": {"t": t[(t > rt - 0.5) & (t < rt + 0.5)].tolist(),
                       "y": uv[(t > rt - 0.5) & (t < rt + 0.5)].tolist(), "name": "UV 214nm",
                       "delay_min": 0.05}}
        judg = [{"code": "CHARGES_CONFIRMED", "level": "info", "params": {},
                 "text_en": "charge states confirmed by isotope peaks",
                 "text_zh": "电荷态由同位素峰确认"}]
        if "no_second_charge_state" in flags:
            judg.append({"code": "ONE_CHARGE_STATE", "level": "warn", "params": {},
                         "text_en": "only one charge state confirmed",
                         "text_zh": "只有一个电荷态得到确认"})
        delta = mono - MAIN_MONO
        sp = {"id": sid, "name": name, "mass": mono, "mass_type": "mono", "mass_mono": mono,
              "mass_average": mono + 1.32, "polarity": 1, "rt_apex": rt, "rt_start": rt - 0.15,
              "rt_end": rt + 0.15, "area": area, "area_all_forms": area_m,
              "percent_base": 100 * area / total, "percent_merged": 100 * area_m / total,
              "charges_listed": listed, "charges_unconfirmed": unconf,
              "charge_check": {"status": "tested", "reference_charge": listed[0],
                               "states": {str(z): {"status": "confirmed", "reason": ""}
                                          for z in listed}
                               | {str(z): {"status": "not confirmed",
                                           "reason": "isotope peaks missing"} for z in unconf}},
              "flags": flags, "annotations": ["main component"] if sid == 4 else [],
              "adducts": {"base": area, "+Na": 0.0}, "adduct_fractions": {"base": 1.0},
              "judgements": judg, "view": view}
        species[str(sid)] = sp
        rows.append({"id": sid, "name": name, "mass": mono, "delta_vs_main": delta, "rt": rt,
                     "area": area, "area_all_forms": area_m, "area_merged": area_m,
                     "percent": 100 * (area_m if merged else area) / total,
                     "percent_base": 100 * area / total, "percent_merged": 100 * area_m / total,
                     "charges": f"{min(listed)}-{max(listed)}" if len(listed) > 1
                     else str(listed[0]),
                     "mass_spread_ppm": 1.5, "adducts": {"base": 0.96, "+Na": 0.04},
                     "flags": flags, "mass_type": "mono", "mass_mono": mono,
                     "mass_average": mono + 1.32,
                     "annotation": "main component" if sid == 4 else f"{delta:+.3f} Da vs main",
                     "species_id": sid, "form_row": False,
                     "judgement_codes": [j["code"] for j in judg]})
        if sid == 4 and not merged:
            rows.append({"id": None, "name": "    +Na form of 2,229.07", "mass": mono + 21.98,
                         "rt": rt, "area_all_forms": 30.0, "area_merged": 30.0,
                         "percent_merged": 100 * 30.0 / total, "annotation": "3.6 % of its forms",
                         "form_row": True, "species_id": None, "parent_id": 4,
                         "judgement_codes": []})
    assert main_area
    columns = [{"key": k, "en": en, "zh": zh} for k, en, zh in (
        ("name", "Species", "名称"), ("mass", "Mass (Da)", "质量 (Da)"),
        ("mass_mono", "Monoisotopic (Da)", "单同位素质量 (Da)"),
        ("mass_average", "Average (Da)", "平均质量 (Da)"),
        ("delta_vs_main", "Δ vs main", "Δ主峰"), ("rt", "RT (min)", "保留时间 (min)"),
        ("area", "Area (base form)", "面积（基本形式）"),
        ("area_all_forms", "Area (all forms)", "面积（全部形式）"),
        ("area_merged", "Area (merged)", "面积（合并）"),
        ("percent_base", "% (base form, primary)", "含量 %（基本形式，主）"),
        ("percent_merged", "% (all forms)", "含量 %（全部形式）"),
        ("charges", "Charges", "电荷态"), ("mass_spread_ppm", "Spread (ppm)", "质量偏差 (ppm)"),
        ("adducts", "Adducts", "加合物"), ("annotation", "Annotation", "注释"))]
    peak_cols = [{"key": k, "en": en, "zh": zh} for k, en, zh in (
        ("id", "#", "编号"), ("rt", "RT (min)", "保留时间"), ("start", "Start", "起点"),
        ("end", "End", "终点"), ("area", "Area", "面积"), ("height", "Height", "峰高"),
        ("width_half", "Width 50%", "半峰宽"), ("area_pct", "Area %", "面积 %"),
        ("tailing", "Tailing", "拖尾因子"), ("code", "Code", "基线代码"))]
    uv_rows = [{"id": i + 1, "rt": s[3] + 0.05, "start": s[3] - 0.2, "end": s[3] + 0.25,
                "area": 3 * s[4], "height": 3 * s[4], "width_half": 0.2,
                "area_pct": 100 * s[4] / 1020.0, "tailing": 1.1, "code": "BB",
                "is_main": s[0] == 4} for i, s in enumerate(SPECIES)]
    results = {"purity": {"signal": "UV 214nm", "rows": uv_rows,
                          "ms": {"main_percent": 100 * 800 / total, "basis": "base form"}}}
    return {
        "schema": "lcmsdeconv.web.bundle/1",
        "run": {"name": "demo_run", "file": "demo_run.mzML", "n_scans": 1200,
                "rt_range": [0.0, 10.0], "mz_range": [300.0, 2000.0], "polarities": [1],
                "ms_levels": [1], "chromatograms": [], "estimated_mb": 12, "notes_zh": []},
        "method": {"name": "qtof_rplc_pos_peptide", "yaml": "name: qtof_rplc_pos_peptide\n"},
        "software": {"lcmsdeconv": "0.1.3", "method_written_by": "0.1.3",
                     "settings": {"mass_type": "mono", "merge_adduct_forms": merged}},
        "merged": merged,
        "columns": columns,
        "rows": rows,
        "species": species,
        "chromatograms": [
            {"key": "tic+", "name": "TIC+", "kind": "tic", "unit": "counts", "polarity": 1,
             "t": t.tolist(), "y": tic.tolist()},
            {"key": "uv", "name": "UV 214nm", "kind": "uv", "unit": "mAU", "polarity": None,
             "t": t.tolist(), "y": uv.tolist()},
        ],
        "peak_tables": [{"name": "UV 214nm", "kind": "uv", "columns": peak_cols,
                         "rows": uv_rows}],
        "run_judgements": [{"code": "ADDUCTS_LISTED", "level": "info", "params": {},
                            "text_en": "adduct forms listed, not merged",
                            "text_zh": "加合物形式单独列出，未合并"}],
        "warnings": ["1 adduct form identified and listed beside its parent"],
        "warnings_zh": ["识别出 1 个加合物形式，列在其母体旁"],
        "files": {"results.json": json.dumps(results), "species.csv": "id,name\n4,main\n"},
        "timings": {"total_s": 1.5},
    }


def make_review(sample: bool = False) -> dict:
    review = {
        "schema": "lcmsdeconv.web.review/1",
        "run": {"name": "demo_run", "file": "demo_run.mzML", "fingerprint": "abc"},
        "method": {"name": "qtof_rplc_pos_peptide"}, "reviewer": "QA",
        "created_at": "2026-12-15T09:00:00+08:00", "updated_at": "2026-12-15T10:00:00+08:00",
        "sample": None,
        "decisions": {
            "4": {"verdict": "confirmed", "charges": {"5": "rejected"}, "comment": "主峰，质量正确",
                  "include_in_total": None, "decided_at": "2026-12-15T09:10:00+08:00"},
            "7": {"verdict": "rejected", "charges": {}, "comment": "源内碎片",
                  "include_in_total": None, "decided_at": "2026-12-15T09:12:00+08:00"},
            "2": {"verdict": "uncertain", "charges": {}, "comment": "可能为脱酰胺",
                  "include_in_total": None, "decided_at": "2026-12-15T09:13:00+08:00"},
            "11": {"verdict": "rejected", "charges": {}, "comment": "否决但按要求计入",
                   "include_in_total": True, "decided_at": "2026-12-15T09:14:00+08:00"},
        },
        "notes": [
            {"id": "n1", "scope": "species", "species_id": 4, "plot": "eic", "x": [4.9, 5.1],
             "text": "峰顶区域", "created_at": "2026-12-15T09:20:00+08:00"},
            {"id": "n2", "scope": "viewer", "plot": "tic", "x": 5.0, "text": "主峰",
             "created_at": "2026-12-15T09:21:00+08:00"},
            {"id": "n3", "scope": "species", "species_id": 4, "plot": "spectrum",
             "x": [745.0, 746.5], "text": "z=3 同位素", "created_at": "2026-12-15T09:22:00+08:00"},
        ],
    }
    if sample:
        review["sample"] = {"kind": "peptide_sequence", "sequence": SEQUENCE, "name": "测试肽"}
    return review


def _row(final, sid):
    return next(r for r in final["rows"] if r["species_id"] == sid and r["row_kind"] == "species")


# ------------------------------------------------------------------ the percent rule
def test_rejected_species_leave_the_total_and_explicit_choice_wins():
    fin = F.final_results(make_bundle(), make_review(), {"now": "2026-12-15T11:00:00+08:00"})
    total = 800.0 + 60.0 + 40.0 + 20.0  # 7 rejected; 11 rejected but included by the review
    assert _row(fin, 4)["percent_final"] == pytest.approx(100 * 800 / total)
    assert _row(fin, 7)["percent_final"] is None and _row(fin, 7)["include_in_total"] is False
    assert _row(fin, 11)["include_in_total"] is True
    assert _row(fin, 11)["include_source"] == "review"
    assert _row(fin, 11)["percent_final"] == pytest.approx(100 * 20 / total)
    assert _row(fin, 9)["verdict"] is None and _row(fin, 9)["verdict_zh"] == "未审"
    assert _row(fin, 9)["include_in_total"] is True
    assert _row(fin, 2)["verdict_zh"] == "存疑" and _row(fin, 2)["include_source"] == "default"
    form = [r for r in fin["rows"] if r["row_kind"] == "form"]
    assert len(form) == 1 and form[0]["percent_final"] is None
    assert form[0]["include_in_total"] is None
    s = fin["summary"]
    assert s["counts"] == {"confirmed": 1, "rejected": 2, "uncertain": 1, "unreviewed": 1}
    assert s["n_included"] == 4 and s["n_excluded"] == 1
    assert s["sum_percent_final"] == pytest.approx(100.0)
    assert s["reviewer"] == "QA" and s["generated_at"] == "2026-12-15T11:00:00+08:00"
    assert s["basis"] == "base form"


def test_software_values_are_unchanged():
    b = make_bundle()
    before = copy.deepcopy(b)
    fin = F.final_results(b, make_review())
    assert b == before
    for src, r in zip(b["rows"], fin["rows"]):
        for k, v in src.items():
            if k != "species_id":
                assert r[k] == v


def test_explicit_exclusion_of_a_confirmed_species():
    review = make_review()
    review["decisions"]["4"]["include_in_total"] = False
    fin = F.final_results(make_bundle(), review)
    assert _row(fin, 4)["percent_final"] is None
    assert _row(fin, 2)["percent_final"] == pytest.approx(100 * 60 / 120.0)


def test_merged_basis_uses_the_merged_area():
    fin = F.final_results(make_bundle(merged=True), make_review())
    total = 830.0 + 61.0 + 40.0 + 25.0
    assert fin["basis"]["area_key"] == "area_merged"
    assert _row(fin, 4)["percent_final"] == pytest.approx(100 * 830 / total)
    assert _row(fin, 4)["percent_software"] == pytest.approx(_row(fin, 4)["percent_merged"])


def test_without_review_every_species_counts():
    fin = F.final_results(make_bundle(), None)
    rows = [r for r in fin["rows"] if r["row_kind"] == "species"]
    assert all(r["verdict_zh"] == "未审" and r["include_in_total"] for r in rows)
    assert sum(r["percent_final"] for r in rows) == pytest.approx(100.0)
    assert fin["summary"]["counts"]["unreviewed"] == len(rows)


def test_charge_verdicts_and_comment():
    fin = F.final_results(make_bundle(), make_review())
    r = _row(fin, 4)
    assert r["charge_verdicts_zh"] == "z=5 否决"
    assert r["comment"] == "主峰，质量正确"
    assert "电荷态由同位素峰确认" in r["judgements_zh"]


# ------------------------------------------------------------------ target
def test_target_match_columns():
    pytest.importorskip("lcmsdeconv.chem.target")
    fin = F.final_results(make_bundle(), make_review(sample=True))
    assert fin["target"]["ok"]
    assert _row(fin, 4)["target_match"] == "目标分子"
    assert abs(_row(fin, 4)["target_delta_ppm"]) < 5
    assert "脱酰胺" in _row(fin, 2)["target_match"]
    # the sequence has a Lys, so the species 128.09 Da light is its deletion sequence
    assert "缺 1 个 Lys" in _row(fin, 7)["target_match"]
    assert _row(fin, 9)["target_match"] == ""  # +15.99 Da with no Met: nothing matches it
    assert {c["key"] for c in fin["final_columns"]} >= {"target_match", "target_delta_da"}
    assert fin["match"]["best"] == 4


def test_no_target_columns_without_sample():
    fin = F.final_results(make_bundle(), make_review())
    assert "target_match" not in _row(fin, 4)
    assert fin["target"] is None and fin["match"] is None


# ------------------------------------------------------------------ files
def test_final_csv_has_a_bom_and_chinese_headers():
    fin = F.final_results(make_bundle(), make_review())
    data = F.final_csv(fin)
    assert data.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    head = rows[0]
    for h in ("物种编号", "名称", "审阅结论", "计入总量", F.PERCENT_FINAL_LABEL, "备注", "判别意见"):
        assert h in head
    assert len(rows) == len(fin["rows"]) + 1
    i = head.index("审阅结论")
    by_id = {r[0]: r for r in rows[1:]}
    assert by_id["7"][i] == "否决"
    assert by_id["7"][head.index(F.PERCENT_FINAL_LABEL)] == ""
    assert float(by_id["4"][head.index(F.PERCENT_FINAL_LABEL)]) == pytest.approx(
        100 * 800 / 920)
    assert "+Na 4.00%" in by_id["4"][head.index("加合物")]


def test_final_json_round_trips():
    fin = F.final_results(make_bundle(), make_review())
    back = json.loads(F.final_json(fin).decode("utf-8"))
    assert back["schema"] == F.SCHEMA
    assert back["summary"]["counts"]["rejected"] == 2
    assert back["percent_rule_zh"].startswith("「最终 %")


@pytest.mark.parametrize("kind,name,mime", [
    ("review_json", "demo_run.review.json", "application/json"),
    ("final_json", "demo_run_final.json", "application/json"),
    ("final_csv", "demo_run_final.csv", "text/csv;charset=utf-8"),
    ("results_json", "demo_run_results.json", "application/json"),
    ("species_csv", "demo_run_species.csv", "text/csv;charset=utf-8"),
])
def test_export_kinds_and_filenames(kind, name, mime):
    fname, m, data = F.export(kind, make_bundle(), make_review(), {})
    assert (fname, m) == (name, mime)
    assert isinstance(data, bytes) and data


def test_review_json_export_keeps_the_decisions():
    _, _, data = F.export("review_json", make_bundle(), make_review(), {"now": "T"})
    doc = json.loads(data.decode("utf-8"))
    assert doc["schema"] == "lcmsdeconv.web.review/1"
    assert doc["decisions"]["11"]["include_in_total"] is True
    assert doc["updated_at"] == "T" and doc["created_at"] == "2026-12-15T09:00:00+08:00"
    assert doc["run"]["fingerprint"] == "abc"
    assert len(doc["notes"]) == 3


PINS = [{"id": "p1", "slot": 1, "kind": "scan", "polarity": 1, "rt": 5.0, "index": 120,
         "from": "viewer", "hidden": False, "created_at": "2026-12-15T09:30:00+08:00"},
        {"id": "p2", "slot": 3, "kind": "range", "polarity": 1, "rt0": 4.9, "rt1": 5.1, "scans": 25,
         "from": "species", "species": {"mass": 2345.67, "name": ""}, "hidden": True,
         "created_at": "2026-12-15T09:31:00+08:00"}]


def test_review_json_export_keeps_the_pinned_spectra():
    review = make_review()
    review["viewer_pins"] = copy.deepcopy(PINS)
    _, _, data = F.export("review_json", make_bundle(), review, {"now": "T"})
    assert json.loads(data.decode("utf-8"))["viewer_pins"] == PINS


def test_checked_review_keeps_the_pinned_spectra():
    review = make_review()
    review["viewer_pins"] = copy.deepcopy(PINS)
    # a decision on a species that is not there: the review is rebuilt, the pins stay
    review["decisions"]["99"] = {"verdict": "confirmed", "charges": {}, "comment": "",
                                 "species": {"mass": 9999.0, "rt": 1.0}}
    out = F.checked_review(make_bundle(), review)
    assert out is not review and "99" not in out["decisions"]
    assert out["viewer_pins"] == PINS
    assert review["viewer_pins"] == PINS


def test_spectrum_source_of_a_note():
    scan = {"plot": "spectrum", "spectrum": {"kind": "scan", "rt": 5.4123, "polarity": -1}}
    rng = {"plot": "spectrum", "spectrum": {"kind": "range", "rt0": 5.3, "rt1": 5.1, "polarity": 1}}
    assert F.spectrum_source_zh(scan) == "（扫描 RT 5.412 min）"
    assert F.spectrum_source_zh(rng) == "（RT 5.100–5.300 min 平均）"
    assert F.spectrum_source_zh({"plot": "spectrum"}) == ""
    assert F.spectrum_source_zh({"spectrum": {"kind": "scan", "rt": None}}) == ""
    assert F.spectrum_source_zh(None) == ""


def test_unknown_export_kind():
    with pytest.raises(ValueError, match="未知的导出类型"):
        F.export("pptx", make_bundle(), None, {})


def test_safe_filename_and_run_stem():
    assert F.safe_filename('a<b>:c"d/e\\f|g?h*') == "a_b__c_d_e_f_g_h_"
    assert F.safe_filename("  ") == "run" and F.safe_filename("CON") == "run"
    assert F.safe_filename("样品 1. ") == "样品 1"
    assert F.run_stem({"run": {"name": "批次A.mzML"}}) == "批次A"
    assert len(F.safe_filename("长" * 200).encode("utf-8")) <= 120


def test_decisions_keyed_by_number_are_read():
    review = make_review()
    review["decisions"] = {int(k): v for k, v in review["decisions"].items()}
    fin = F.final_results(make_bundle(), review)
    assert _row(fin, 7)["verdict"] == "rejected" and _row(fin, 7)["percent_final"] is None


def test_the_other_basis_where_the_bundle_holds_its_rows():
    b = make_bundle()
    merged = make_bundle(merged=True)
    b["rows_by_basis"] = {"base": b["rows"], "merged": merged["rows"]}
    b["columns_by_basis"] = {"base": b["columns"], "merged": merged["columns"]}
    fin = F.final_results(b, make_review(), {"basis": "merged"})
    assert fin["basis"]["merged"] and fin["summary"]["basis"] == "all forms"
    assert _row(fin, 4)["percent_final"] == pytest.approx(100 * 830 / (830 + 61 + 40 + 25))
    assert not any(r["row_kind"] == "form" for r in fin["rows"])
    assert F.final_results(b, make_review(), {"basis": "base"})["basis"]["merged"] is False


def test_html_report_export():
    name, mime, data = F.export("html", make_bundle(), make_review(),
                                {"figures": False, "species_pages": "none"})
    assert (name, mime) == ("demo_run_report.html", "text/html;charset=utf-8")
    assert "四、物种结果（最终）".encode() in data


def test_csv_comments_are_not_read_as_formulas():
    rv = make_review()
    rv["decisions"]["4"]["comment"] = "=1+1"
    rv["decisions"]["7"]["comment"] = "-5 Da 偏移"
    rv["decisions"]["2"]["comment"] = "@SUM(A1)"
    _, _, data = F.export("final_csv", make_bundle(), rv)
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    col = rows[0].index("备注")
    got = {r[0]: r[col] for r in rows[1:]}
    assert got["4"] == "'=1+1" and got["7"] == "-5 Da 偏移" and got["2"] == "'@SUM(A1)"
    fin = json.loads(F.export("final_json", make_bundle(), rv)[2])
    assert _row(fin, 4)["comment"] == "=1+1"  # the JSON keeps the text as typed


def test_text_helpers():
    assert F.xml_text("a\x01b\x0bc\td\ne\ud800") == "abc\td\ne"
    assert F.utf8("峰\ud800") == "峰�".encode()
    assert F.text_cell("+K 加合物") == "'+K 加合物" and F.text_cell("+5.2 ppm") == "+5.2 ppm"
    assert F.text_cell("") == "" and F.text_cell("正常") == "正常"


# ------------------------------------------------------------------ review entries and species
def _anchor_of(bundle, sid):
    return F.species_anchor(bundle["species"][str(sid)])


def test_a_decision_recorded_on_another_species_is_not_applied():
    """Processing again can give a species another id and the id to another species: a decision
    whose recorded species is not the species of its id goes to ``unmatched``, not to it."""
    b = make_bundle()
    rv = make_review()
    # made on species 7 (-128 Da, RT 4.6), now under id 2 (+0.98 Da, RT 5.3)
    rv["decisions"]["2"]["species"] = _anchor_of(b, 7)
    rv["notes"].append({"id": "n4", "scope": "species", "species_id": 2, "plot": "eic", "x": 5.3,
                        "text": "看这里", "species": _anchor_of(b, 7)})
    fin = F.final_results(b, rv)
    assert _row(fin, 2)["verdict"] is None and _row(fin, 2)["comment"] == ""
    s = fin["summary"]
    assert s["n_unmatched"] == 1
    u = s["unmatched"][0]
    assert u["former_id"] == "2" and u["verdict"] == "uncertain" and u["n_notes"] == 1
    assert u["mass"] == pytest.approx(MAIN_MONO - 128.0950)
    assert u["reason_zh"] == F.NOT_THAT_SPECIES_ZH
    assert "1 项结论或标注未能对应到本次结果中的物种" in s["unmatched_zh"]
    # the review given is not changed
    assert "species" in rv["decisions"]["2"] and "unmatched" not in rv


def test_a_decision_recorded_on_its_own_species_stays():
    b = make_bundle()
    rv = make_review()
    for sid in ("4", "7", "2", "11"):
        sp = copy.deepcopy(_anchor_of(b, sid))
        sp["mass"] += 0.02          # within 30 ppm / 0.05 Da
        sp["mass_mono"] += 0.02
        sp["rt_apex"] += 0.1        # within 0.25 min
        rv["decisions"][sid]["species"] = sp
    fin = F.final_results(b, rv)
    assert fin["summary"]["n_unmatched"] == 0
    assert _row(fin, 2)["verdict"] == "uncertain" and _row(fin, 7)["verdict"] == "rejected"


def test_anchor_score_tolerances():
    b = make_bundle()
    sp = b["species"]["4"]
    a = F.species_anchor(sp)
    assert F.anchor_score(a, sp) == pytest.approx(0.0)
    far = dict(a, mass=a["mass"] + 0.2, mass_mono=a["mass_mono"] + 0.2,
               mass_average=a["mass_average"] + 0.2)
    assert F.anchor_score(far, sp) is None                      # 90 ppm away
    late = dict(a, rt_apex=a["rt_apex"] + 0.4, rt_start=a["rt_apex"] + 0.3,
                rt_end=a["rt_apex"] + 0.5)
    assert F.anchor_score(late, sp) is None                     # apexes 0.4 min apart, disjoint
    inside = dict(a, rt_apex=a["rt_apex"] + 0.14)
    assert F.anchor_score(inside, sp) is not None
    assert F.anchor_score(dict(a, polarity=-1), sp) is None     # other polarity
    avg = dict(a, mass_type="average", mass=a["mass_average"])  # main mass of another type
    assert F.anchor_score(avg, sp) == pytest.approx(0.0)        # matched by mono and average


def test_a_decision_on_an_id_the_result_lacks_goes_to_unmatched():
    b = make_bundle()
    rv = make_review()
    rv["decisions"]["99"] = {"verdict": "confirmed", "charges": {}, "comment": "x",
                             "include_in_total": None, "species": _anchor_of(b, 9)}
    fin = F.final_results(b, rv)
    assert fin["summary"]["n_unmatched"] == 1
    assert fin["summary"]["unmatched"][0]["reason_zh"] == F.NO_SUCH_SPECIES_ZH


def test_unmatched_entries_kept_by_the_page_are_listed_in_every_export():
    b = make_bundle()
    rv = make_review()
    rv["unmatched"] = [{"former_id": 0, "species": dict(_anchor_of(b, 9), mass=12582.19),
                        "decision": {"verdict": "uncertain", "charges": {"11": "uncertain"},
                                     "comment": "待查"},
                        "notes": [{"id": "n9", "text": "旧标注"}],
                        "reason_zh": "本次结果中没有质量和保留时间与之相符的物种"}]
    fin = F.final_results(b, rv)
    assert fin["summary"]["n_unmatched"] == 1
    assert fin["summary"]["unmatched"][0]["comment"] == "待查"
    html = F.export("html", b, rv, {"figures": False, "species_pages": "none"})[2].decode()
    assert "未能对应到本次结果中的物种" in html and 'class="warn"' in html
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.load_workbook(io.BytesIO(F.export("xlsx", b, rv, {"figures": False})[2]))
    cells = [str(c) for ws in wb.worksheets for row in ws.iter_rows(values_only=True)
             for c in row if c is not None]
    row = next(c for c in cells if c == "未对应到物种")
    assert row and "原 #0" in cells and any("待查" in c for c in cells)
    assert any("未能对应到本次结果中的物种" in c for c in cells)
    # the review file keeps them as they are
    back = json.loads(F.export("review_json", b, rv)[2])
    assert back["unmatched"][0]["former_id"] == 0


def test_needs_attention_on_the_other_basis_reads_the_row_levels():
    """On the basis the judgements were made on, a species' own levels; on the other basis the
    row's ``judgement_levels`` (the same judgements read on that basis)."""
    b = make_bundle()
    merged = make_bundle(merged=True)
    for rows in (b["rows"], merged["rows"]):
        for r in rows:
            if r.get("form_row"):
                continue
            r["judgement_levels"] = {j: "info" for j in r["judgement_codes"]}
    # on the merged basis species 2 carries a warning its own judgements do not
    next(r for r in merged["rows"] if r["species_id"] == 2)["judgement_levels"]["X"] = "warn"
    b["rows_by_basis"] = {"base": b["rows"], "merged": merged["rows"]}
    b["columns_by_basis"] = {"base": b["columns"], "merged": merged["columns"]}
    b["judgements_basis"] = "base"
    own = F.final_results(b, None, {"basis": "base"})
    assert _row(own, 9)["needs_attention"] and not _row(own, 2)["needs_attention"]
    other = F.final_results(b, None, {"basis": "merged"})
    assert _row(other, 2)["needs_attention"] and not _row(other, 9)["needs_attention"]
    assert F.needs_attention(b["species"]["9"]) is True
    assert F.needs_attention(b["species"]["9"], {"ONE_CHARGE_STATE": "info"}) is False
