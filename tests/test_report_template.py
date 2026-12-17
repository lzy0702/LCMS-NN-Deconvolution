"""Report templates (lcmsdeconv.report.template): what the Word, PDF and HTML reports hold."""

from __future__ import annotations

import io
import zipfile

import pytest

from lcmsdeconv.report.document import (
    Heading,
    KeyValue,
    Para,
    Table,
    build_document,
    placeholder_values,
    render_html,
)
from lcmsdeconv.report.final import export, final_results
from lcmsdeconv.report.template import (
    SCHEMA,
    SECTIONS,
    SPECIES_COLUMNS,
    TITLE_FIELDS,
    check_template,
    default_template,
    fill,
    paragraphs,
    section_number,
    spec,
)
from tests.test_final_results import make_bundle, make_review

OPTS = {"figures": False, "now": "2026-12-17T10:20:30+08:00"}


def _headings(doc, level=1):
    return [b.text for b in doc.blocks if isinstance(b, Heading) and b.level == level]


def _species_table(doc):
    return next(b for b in doc.blocks if isinstance(b, Table) and "编号" in b.columns
                and "物种" in b.columns and "电荷态结论" not in b.columns)


def test_no_template_is_the_default_one():
    tpl, warn = check_template(None)
    assert tpl == default_template() and warn == []
    assert check_template({}) == (default_template(), [])
    assert [s["id"] for s in tpl["sections"]] == [k for k, _ in SECTIONS]
    assert tpl["species_columns"] == [k for k, *_ in SPECIES_COLUMNS]
    assert tpl["title_fields"] == [k for k, _ in TITLE_FIELDS]
    sp = spec()
    assert sp["schema"] == SCHEMA and sp["default"] == tpl
    assert set(sp["placeholders"]) >= {"运行", "报告日期", "审阅人", "物种数"}


def test_a_template_is_read_as_the_report_uses_it():
    tpl, warn = check_template({
        "schema": SCHEMA, "name": "甲", "colour": "red",
        "sections": [{"id": "summary", "include": True, "heading": " 概要 "},
                     {"id": "species", "include": False}, "method", {"id": "nope"},
                     {"id": "summary", "include": False}],
        "species_columns": ["name", "mass", "bogus", "name"],
        "title_fields": ["run", "reviewer", "x"],
        "numbering": "roman",
        "info": [{"label": "项目", "value": "{运行}"}, {"label": "", "value": " "}, "x"],
        "signatures": ["编制", " ", "审核"] + [f"r{i}" for i in range(9)],
        "intro": 3,
    })
    ids = [s["id"] for s in tpl["sections"]]
    # the sections it names first, in its order; the others at their default places
    assert ids[:3] == ["sample", "summary", "chromatograms"]
    assert ids.index("species") < ids.index("method")
    assert sorted(ids) == sorted(k for k, _ in SECTIONS)
    summary = next(s for s in tpl["sections"] if s["id"] == "summary")
    assert summary == {"id": "summary", "include": True, "heading": "概要"}
    assert not next(s for s in tpl["sections"] if s["id"] == "species")["include"]
    assert tpl["species_columns"] == ["name", "mass"]
    assert tpl["title_fields"] == ["run", "reviewer"]
    assert tpl["numbering"] == "chinese"
    assert tpl["info"] == [{"label": "项目", "value": "{运行}"}]
    assert tpl["signatures"] == ["编制", "审核", "r0", "r1", "r2", "r3"]
    assert tpl["intro"] == "" and tpl["name"] == "甲"
    text = "\n".join(warn)
    for bit in ("'colour'", "'nope'", "'bogus'", "'x'", "roman", "签名栏超过 6 项", "intro"):
        assert bit in text, bit
    assert check_template({"species_columns": []})[0]["species_columns"] == \
        default_template()["species_columns"]
    with pytest.raises(ValueError, match="schema"):
        check_template({"schema": "lcmsdeconv.web.compare/1"})
    with pytest.raises(ValueError):
        check_template(["not", "an", "object"])


def test_placeholders_paragraphs_and_numbers():
    unknown = set()
    assert fill("{运行} 于 {报告日期}，{{原样}} {不存在}", {"运行": "R1", "报告日期": "2026-12-17"},
                unknown) == "R1 于 2026-12-17，{原样} {不存在}"
    assert unknown == {"不存在"}
    assert fill("", {}) == ""
    assert paragraphs("甲\n乙\n\n\n丙\r\n") == ["甲\n乙", "丙"]
    assert [section_number(i, "chinese") for i in (0, 4, 9, 10, 11)] == \
        ["一、", "五、", "十、", "十一、", "十二、"]
    assert section_number(2, "arabic") == "3. " and section_number(2, "none") == ""


def test_the_report_follows_the_template():
    bundle, review = make_bundle(), make_review(sample=True)
    tpl = {
        "schema": SCHEMA, "name": "公司模板",
        "title": "{运行} 的 LC-MS 分析报告",
        "header_text": "某公司 · {方法}", "footer_text": "{标题} · 内部",
        "title_fields": ["run", "reviewer"],
        "info": [{"label": "批号", "value": "B-001"}, {"label": "日期", "value": "{报告日期}"}],
        "intro": "第一段 {物种数} 个物种。\n续行\n\n第二段 {未知名}",
        "sections": [{"id": "species", "include": True, "heading": "结果"},
                     {"id": "summary", "include": True, "heading": ""},
                     {"id": "review", "include": False, "heading": ""},
                     {"id": "sample", "include": False}, {"id": "chromatograms", "include": False},
                     {"id": "judgements", "include": False},
                     {"id": "species_pages", "include": False},
                     {"id": "notes", "include": False}, {"id": "method", "include": True}],
        "numbering": "arabic",
        "species_columns": ["id", "name", "percent_final", "comment"],
        "closing": "结论：{计入数} 个物种计入总量。",
        "signatures": ["编制", "审核", "批准"],
    }
    doc = build_document(bundle, review, {**OPTS, "template": tpl})
    run = bundle["run"]["name"]
    assert doc.title == f"{run} 的 LC-MS 分析报告"
    assert _headings(doc, 0) == [doc.title]
    assert _headings(doc) == ["1. 结果", "2. 结果概要", "3. 处理方法与版本"]
    kv = next(b for b in doc.blocks if isinstance(b, KeyValue))
    assert [k for k, _ in kv.rows] == ["运行", "审阅人", "批号", "日期"]
    assert kv.rows[-1][1] == "2026-12-17"
    paras = [b.text for b in doc.blocks if isinstance(b, Para) and b.style == "body"]
    n = final_results(bundle, review, OPTS)["summary"]["n_species"]
    assert f"第一段 {n} 个物种。\n续行" in paras and "第二段 {未知名}" in paras
    assert any(p.startswith("结论：") for p in paras)
    table = _species_table(doc)
    assert table.columns[0] == "编号" and table.columns[1] == "物种" and table.columns[-1] == "备注"
    assert len(table.columns) == 4 and all(len(r) == 4 for r in table.rows)
    # no review section: the note on shortened comments names none
    assert "全文见" not in table.notes[0] and "只列开头。" in table.notes[0]
    sig = [b for b in doc.blocks if isinstance(b, Table) and b.columns == ["职责", "签名", "日期"]]
    assert [r[0] for r in sig[0].rows] == ["编制", "审核", "批准"]
    # the closing, the signatures, then the software's own two lines last
    assert doc.blocks[-1].style == "en" and doc.blocks[-2].text.startswith("本报告由 lcmsdeconv 生成")
    assert doc.meta["header"] == f"某公司 · {bundle['method']['name']}"
    assert doc.meta["footer"] == f"{doc.title} · 内部"
    assert doc.meta["template"] == "公司模板"
    assert doc.meta["template_warnings"] == ["模板中的占位符 {未知名} 未知，按原文写出。"]
    # the export page's title wins over the template's, placeholders filled
    doc2 = build_document(bundle, review, {**OPTS, "template": tpl, "title": "{运行}：复核"})
    assert doc2.title == f"{run}：复核" and doc2.meta["footer"] == f"{run}：复核 · 内部"


def test_the_review_section_is_named_where_it_is():
    bundle, review = make_bundle(), make_review()
    review["unmatched"] = [{"species_id": 99, "mass": 1.0, "rt": 1.0, "verdict": "confirmed"}]
    # a section the list leaves out goes back to its default place: here after the review
    secs = [{"id": k} for k in ("review", "summary", "sample", "chromatograms", "species")]
    doc = build_document(bundle, review, {**OPTS, "template": {"sections": secs}})
    kv = dict(next(b for b in doc.blocks if isinstance(b, KeyValue)).rows)
    if final_results(bundle, review, OPTS)["summary"].get("n_unmatched"):
        assert "（见第一节）" in kv["审阅状态"]
    assert _species_table(doc).notes[0].endswith("全文见「一、审阅结论与备注」。")
    plain = build_document(bundle, review, {**OPTS, "template": {"sections": secs,
                                                                 "numbering": "none"}})
    assert _headings(plain)[:2] == ["审阅结论与备注", "结果概要"]
    assert _species_table(plain).notes[0].endswith("全文见「审阅结论与备注」。")


def test_the_target_column_only_where_there_is_something_to_compare_with():
    bundle = make_bundle()
    with_sample = build_document(bundle, make_review(sample=True), OPTS)
    without = build_document(bundle, make_review(), OPTS)
    has = final_results(bundle, make_review(sample=True), OPTS).get("match") is not None
    assert ("样品比对" in _species_table(with_sample).columns) is has
    assert "样品比对" not in _species_table(without).columns


def test_placeholder_values_cover_every_placeholder_but_the_title():
    from lcmsdeconv.report.template import PLACEHOLDERS

    bundle, review = make_bundle(), make_review(sample=True)
    v = placeholder_values(bundle, final_results(bundle, review, OPTS))
    assert set(v) == set(PLACEHOLDERS) - {"标题"}
    assert v["报告日期"] == "2026-12-17" and v["报告时间"] == "2026-12-17 10:20:30"
    assert v["物种数"] == v["已审数"] + v["未审数"]


def test_header_footer_and_line_breaks_in_word_html_and_pdf():
    pytest.importorskip("docx")
    bundle, review = make_bundle(), make_review()
    tpl = {"header_text": "页眉 {运行}", "footer_text": "页脚文字", "intro": "甲\n乙"}
    opts = {**OPTS, "template": tpl}
    _, _, data = export("docx", bundle, review, opts)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        header = "".join(z.read(n).decode("utf-8") for n in names if n.startswith("word/header"))
        footer = "".join(z.read(n).decode("utf-8") for n in names if n.startswith("word/footer"))
        body = z.read("word/document.xml").decode("utf-8")
    assert f"页眉 {bundle['run']['name']}" in header and "页脚文字" in footer
    assert "<w:br/>" in body
    html = render_html(build_document(bundle, review, opts))
    assert "甲<br>乙" in html and "页脚文字" in html
    pytest.importorskip("reportlab")
    from lcmsdeconv.report import fonts

    try:
        fonts.find_cjk_font(truetype=True)
    except fonts.CJKFontNotFound:
        pytest.skip("no CJK font on this system")
    name, mime, pdf = export("pdf", bundle, review, opts)
    assert mime == "application/pdf" and pdf.startswith(b"%PDF")
