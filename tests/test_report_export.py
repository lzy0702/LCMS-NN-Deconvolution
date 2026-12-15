"""The exported files: spreadsheet, Word, PDF, figures, the CJK font and the font subset tool."""

from __future__ import annotations

import importlib.util
import io
import shutil
import subprocess
from pathlib import Path

import pytest

from lcmsdeconv.report import fonts
from lcmsdeconv.report.final import PERCENT_FINAL_LABEL, export, final_results
from tests.test_final_results import SPECIES, make_bundle, make_review

TITLE = "LC-MS 去卷积结果与审阅报告"


def _font_or_skip(truetype=True):
    try:
        return fonts.find_cjk_font(truetype=truetype)
    except fonts.CJKFontNotFound:
        pytest.skip("no CJK font on this system")


# ------------------------------------------------------------------ spreadsheet
def test_xlsx_has_the_sheets():
    openpyxl = pytest.importorskip("openpyxl")
    name, mime, data = export("xlsx", make_bundle(), make_review(sample=True), {})
    assert name == "demo_run.xlsx" and mime.endswith("spreadsheetml.sheet")
    wb = openpyxl.load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["物种结果", "软件原始结果", "电荷态", "峰表 UV 214nm", "样品信息与理论值",
                             "标注", "设置与版本"]
    ws = wb["物种结果"]
    head = [c.value for c in ws[1]]
    assert "审阅结论" in head and PERCENT_FINAL_LABEL in head
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref.startswith("A1:")
    col = head.index(PERCENT_FINAL_LABEL) + 1
    values = {ws.cell(r, 1).value: ws.cell(r, col) for r in range(2, ws.max_row + 1)}
    assert values[4].value == pytest.approx(100 * 800 / 920)
    assert values[4].number_format == "0.0000"
    assert values[7].value is None
    charges = wb["电荷态"]
    assert charges.max_row == 1 + sum(len(s[6]) + len(s[7]) for s in SPECIES)
    notes = [[c.value for c in r] for r in wb["标注"].iter_rows(min_row=2)]
    assert any(r[0] == "审阅结论" and r[1] == 11 for r in notes)
    assert any(r[0] == "自由浏览标注" and r[8] == "主峰" for r in notes)
    sample = [[c.value for c in r] for r in wb["样品信息与理论值"].iter_rows()]
    assert any(r[1] == "分子式" and r[2] == "C99H148N26O33" for r in sample)
    assert any(r[0] == "理论同位素分布" for r in sample)


def test_xlsx_without_review():
    openpyxl = pytest.importorskip("openpyxl")
    _, _, data = export("xlsx", make_bundle(merged=True), None, {})
    wb = openpyxl.load_workbook(io.BytesIO(data))
    assert "物种结果" in wb.sheetnames
    rows = list(wb["样品信息与理论值"].iter_rows(values_only=True))
    assert rows[1][1] == "未填写"


# ------------------------------------------------------------------ document model
def test_document_holds_every_section():
    from lcmsdeconv.report.document import Figure, build_document, render_html

    b, rv = make_bundle(), make_review(sample=True)
    doc = build_document(b, rv, {"figures": False}, final=final_results(b, rv))
    text = doc.text()
    for h in ("一、样品信息与理论值", "二、结果概要", "三、色谱图与峰表", "四、物种结果（最终）",
              "五、审阅结论与备注", "六、软件判别意见（逐物种）", "七、逐物种详情", "八、人工标注",
              "九、处理方法与版本", "仅一个确认电荷态的物种（另列）", "目标分子", "源内碎片",
              "only one charge state confirmed", "只有一个电荷态得到确认"):
        assert h in text, h
    assert not any(isinstance(x, Figure) for x in doc.blocks)
    html = render_html(doc)
    assert html.startswith("<!doctype html>") and TITLE in html


def test_species_pages_selection():
    from lcmsdeconv.report.document import select_species

    b, rv = make_bundle(), make_review()
    fin = final_results(b, rv)
    assert select_species(b, fin, rv, {"species_pages": "none"}) == []
    assert select_species(b, fin, rv, {"species_pages": [9, 4]}) == [4, 9]
    assert select_species(b, fin, rv, {"species_pages": "all", "max_species_pages": 2}) == [4, 7]
    assert set(select_species(b, fin, rv, {"top_n": 1})) == {4, 7, 2, 9, 11}


# ------------------------------------------------------------------ Word
def test_docx_opens_and_holds_the_title_and_table():
    docx = pytest.importorskip("docx")
    name, mime, data = export("docx", make_bundle(), make_review(sample=True),
                              {"species_pages": [4]})
    assert name == "demo_run_report.docx" and mime.endswith("wordprocessingml.document")
    d = docx.Document(io.BytesIO(data))
    texts = [p.text for p in d.paragraphs]
    assert TITLE in texts
    heads = [[c.text for c in t.rows[0].cells] for t in d.tables]
    assert any(PERCENT_FINAL_LABEL in h for h in heads)
    species = next(t for t in d.tables if PERCENT_FINAL_LABEL in [c.text for c in t.rows[0].cells])
    assert species.rows[1].cells[1].text == "main"
    assert len(d.inline_shapes) == 3  # the overview and the species' two figures
    rfonts = d.styles["Normal"].element.rPr.rFonts
    from docx.oxml.ns import qn

    assert rfonts.get(qn("w:eastAsia")) == "宋体"
    h1 = d.styles["Heading 1"].element.rPr.rFonts
    assert h1.get(qn("w:eastAsia")) == "微软雅黑" and h1.get(qn("w:asciiTheme")) is None
    xml = species._tbl.xml
    assert "w:tblHeader" in xml and "w:strike" in xml


# ------------------------------------------------------------------ PDF
def test_pdf_embeds_the_font_and_holds_chinese_text(tmp_path):
    pytest.importorskip("reportlab")
    _font_or_skip()
    name, mime, data = export("pdf", make_bundle(), make_review(sample=True),
                              {"species_pages": [4]})
    assert (name, mime) == ("demo_run_report.pdf", "application/pdf")
    assert data.startswith(b"%PDF")
    assert b"/FontFile2" in data
    if shutil.which("pdftotext"):
        p = tmp_path / "r.pdf"
        p.write_bytes(data)
        text = subprocess.run(["pdftotext", str(p), "-"], capture_output=True,
                              text=True).stdout
        assert TITLE in text and "审阅结论" in text and "目标分子" in text


def test_pdf_lists_characters_the_font_lacks():
    pytest.importorskip("reportlab")
    _font_or_skip()
    from lcmsdeconv.report.document import Document, Para
    from lcmsdeconv.report.fonts import reportlab_font
    from lcmsdeconv.report.pdf_writer import missing_characters, write_pdf

    doc = Document("测试", {}, [Para("正常文字"), Para("\U0001F9EA")])  # a test tube emoji
    assert missing_characters(doc, reportlab_font()) == ["\U0001F9EA"]
    assert write_pdf(doc).startswith(b"%PDF")


# ------------------------------------------------------------------ figures
@pytest.mark.parametrize("fmt", ["png", "svg"])
@pytest.mark.parametrize("which", ["overview", "eic", "spectrum"])
def test_figures_render_as_png_and_svg(which, fmt):
    name, mime, data = export(f"figure_{fmt}", make_bundle(), make_review(sample=True),
                              {"figure": which, "species_id": 4})
    tail = "" if which == "overview" else "_4"
    assert name == f"demo_run_{which}{tail}.{fmt}"
    if fmt == "png":
        assert mime == "image/png" and data.startswith(b"\x89PNG")
    else:
        assert mime == "image/svg+xml" and b"<svg" in data[:2000]


def test_theoretical_envelope_only_for_the_matched_species():
    pytest.importorskip("lcmsdeconv.chem.target")
    from lcmsdeconv.report.figures import envelope_for

    b = make_bundle()
    fin = final_results(b, make_review(sample=True))
    env = envelope_for(b["species"]["4"], fin["target"], fin["match"])
    assert env is not None and env[0].size == len(fin["target"]["pattern"]["mass"])
    shifted = envelope_for(b["species"]["2"], fin["target"], fin["match"])  # deamidated
    assert shifted is not None and shifted[0][0] - env[0][0] == pytest.approx(0.984, abs=0.01)
    assert envelope_for(b["species"]["7"], fin["target"], fin["match"]) is None


def test_figure_of_an_unknown_species():
    with pytest.raises(ValueError):
        export("figure_png", make_bundle(), None, {"figure": "eic", "species_id": 99})


# ------------------------------------------------------------------ fonts
def test_font_from_the_environment_variable(monkeypatch, tmp_path):
    font = _font_or_skip()
    monkeypatch.setenv(fonts.ENV_VAR, f"{font.path}#{font.index}")
    got = fonts.find_cjk_font(truetype=True)
    assert (got.path, got.index, got.source) == (font.path, font.index, "env")
    bad = tmp_path / "not-a-font.ttf"
    bad.write_bytes(b"hello world, no font here")
    monkeypatch.setenv(fonts.ENV_VAR, str(bad))
    with pytest.raises(fonts.CJKFontNotFound, match=fonts.ENV_VAR):
        fonts.find_cjk_font()


def test_no_font_is_a_clear_error(monkeypatch):
    monkeypatch.delenv(fonts.ENV_VAR, raising=False)
    monkeypatch.setattr(fonts, "BUNDLED_PATH", "/nonexistent/lcms-cjk.ttf")
    monkeypatch.setattr(fonts, "SYSTEM_FONTS", [("/nonexistent/a.ttc", 0)])
    with pytest.raises(fonts.CJKFontNotFound, match="找不到可用的中文"):
        fonts.find_cjk_font()


def test_sfnt_tables_reads_a_collection():
    font = _font_or_skip(truetype=False)
    tables = fonts.sfnt_tables(font.path, font.index)
    assert "cmap" in tables and ("glyf" in tables or "CFF " in tables)


# ------------------------------------------------------------------ font subset tool
def _subset_module():
    path = Path(__file__).resolve().parents[1] / "web" / "tools" / "font_subset.py"
    spec = importlib.util.spec_from_file_location("font_subset", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_gb2312_character_set():
    mod = _subset_module()
    hanzi = mod.gb2312_chars(symbols=False)
    assert len(hanzi) == 6763 and "谱" in hanzi and "图" in hanzi


def test_font_subset_writes_a_usable_truetype_font(tmp_path):
    pytest.importorskip("fontTools")
    font = _font_or_skip()
    mod = _subset_module()
    out = tmp_path / "lcms-cjk.ttf"
    chars = mod.wanted_chars(gb2312=False, repo_text=False, chars="去卷积结果与审阅报告谱图")
    info = mod.subset_font(font.path, out, font.index, chars)
    assert info["glyphs"] < 1000 and out.stat().st_size < 1_000_000
    tables = fonts.sfnt_tables(out)
    assert "glyf" in tables and "cmap" in tables
    sub = fonts.CJKFont(str(out), 0, "env", "glyf")
    from fontTools.ttLib import TTFont

    cmap = TTFont(str(out)).getBestCmap()
    assert all(ord(c) in cmap for c in "去卷积结果与审阅报告谱图A1%")
    assert sub.truetype
