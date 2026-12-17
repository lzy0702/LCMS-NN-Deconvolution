"""The exported files: spreadsheet, Word, PDF, figures, the CJK font and the font subset tool."""

from __future__ import annotations

import importlib.util
import io
import re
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
    assert envelope_for(b["species"]["9"], fin["target"], fin["match"]) is None  # no match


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


# ------------------------------------------------------------------ awkward analyst text
LONG = "该物种的同位素峰形与理论值不符，可能是共流出的杂质造成的干扰，需要复查原始数据并与参比品比对。" * 60


def _review_with(comment: str, note: str = "") -> dict:
    rv = make_review()
    rv["decisions"]["4"]["comment"] = comment
    if note:
        rv["notes"].append({"id": "n9", "scope": "viewer", "plot": "tic", "x": 5.0, "text": note})
        rv["notes"].append({"id": "n10", "scope": "species", "species_id": 4, "plot": "eic",
                            "x": 5.0, "text": note})
    return rv


def test_pdf_with_a_comment_longer_than_a_page():
    pytest.importorskip("reportlab")
    _font_or_skip()
    rv = _review_with(LONG, LONG)
    _, _, data = export("pdf", make_bundle(), rv, {"figures": False, "species_pages": [4]})
    assert data.startswith(b"%PDF")


def test_overview_table_shortens_a_long_comment():
    from lcmsdeconv.report.document import COMMENT_IN_TABLE, Table, build_document

    doc = build_document(make_bundle(), _review_with(LONG), {"figures": False,
                                                             "species_pages": [4]})
    species = next(b for b in doc.blocks if isinstance(b, Table) and PERCENT_FINAL_LABEL
                   in b.columns)
    cell = species.rows[0][species.columns.index("备注")]
    assert cell.endswith("…") and len(cell) <= COMMENT_IN_TABLE + 1
    assert LONG in doc.text()  # in full in the review section and on the species' page


def test_xlsx_keeps_text_starting_with_equals_as_text():
    openpyxl = pytest.importorskip("openpyxl")
    rv = _review_with("=存疑 复查")
    rv["decisions"]["7"]["comment"] = '=HYPERLINK("http://example.invalid","a")'
    _, _, data = export("xlsx", make_bundle(), rv, {})
    ws = openpyxl.load_workbook(io.BytesIO(data))["物种结果"]
    col = [c.value for c in ws[1]].index("备注")
    cells = {r[0].value: r[col] for r in ws.iter_rows(min_row=2)}
    assert cells[4].value == "=存疑 复查" and cells[4].data_type == "s"
    assert cells[7].data_type == "s" and cells[7].value.startswith("=HYPERLINK")


@pytest.mark.parametrize("kind", ["docx", "xlsx", "pdf", "html", "final_csv", "final_json",
                                  "review_json"])
def test_control_characters_and_lone_surrogates_in_analyst_text(kind):
    pytest.importorskip({"docx": "docx", "xlsx": "openpyxl", "pdf": "reportlab"}.get(kind,
                                                                                    "json"))
    if kind == "pdf":
        _font_or_skip()
    rv = _review_with("复查\x0b完成\x01\ud800", "峰\x08尾")
    rv["reviewer"] = "QA\x02"
    _, _, data = export(kind, make_bundle(), rv, {"figures": False, "species_pages": [4]})
    assert data
    if kind == "docx":
        import docx

        text = "\n".join(p.text for p in docx.Document(io.BytesIO(data)).paragraphs)
        assert "\x01" not in text and "\x0b" not in text


@pytest.mark.parametrize("which", ["overview", "eic"])
def test_svg_figure_is_valid_xml_with_control_characters_in_a_note(which):
    from xml.dom import minidom

    rv = _review_with("", "峰\x08尾\x01\ud800")
    _, _, data = export("figure_svg", make_bundle(), rv, {"figure": which, "species_id": 4})
    assert minidom.parseString(data).documentElement.tagName == "svg"


def test_docx_tables_have_one_layout_element():
    pytest.importorskip("docx")
    import re
    import zipfile

    _, _, data = export("docx", make_bundle(), make_review(sample=True), {"figures": False})
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()
    props = re.findall(r"<w:tblPr>.*?</w:tblPr>", xml)
    assert props and all(p.count("<w:tblLayout ") == 1 for p in props)
    assert all(p.index("<w:tblLayout ") < p.index("<w:tblLook ") for p in props
               if "<w:tblLook " in p)


def test_single_state_species_keeps_its_form_rows():
    from lcmsdeconv.report.document import Table, build_document

    b = make_bundle()
    for r in b["rows"]:  # species 4 (followed by its +Na form) with one confirmed state
        if r.get("species_id") == 4:
            r["flags"] = ["no_second_charge_state"]
    doc = build_document(b, make_review(), {"figures": False})
    tables = [t for t in doc.blocks if isinstance(t, Table) and PERCENT_FINAL_LABEL in t.columns]
    assert len(tables) == 2
    main_names = [r[1] for r in tables[0].rows]
    single_names = [r[1] for r in tables[1].rows]
    assert "main" in single_names and "main" not in main_names
    assert any("+Na form of 2,229.07" in n for n in single_names)
    assert not any("+Na form" in n for n in main_names)


def test_uv_notes_follow_the_uv_time_axis():
    from lcmsdeconv.report.figures import overview_figure, uv_delay_min

    b = make_bundle()
    assert uv_delay_min(b) == pytest.approx(0.05)  # from the species views
    b["uv_delay"] = {"delay_min": 0.1, "delay_from": "display"}
    assert uv_delay_min(b) == pytest.approx(0.1)
    rv = {"notes": [{"id": "a", "scope": "viewer", "plot": "uv", "x": 4.95, "text": "UV"},
                    {"id": "b", "scope": "viewer", "plot": "tic", "x": 4.95, "text": "TIC"}]}
    fig = overview_figure(b, rv)
    lines = {ax.get_ylabel(): [ln.get_xdata()[0] for ln in ax.get_lines()
                               if ln.get_linestyle() == "--"] for ax in fig.axes}
    assert lines["UV 214nm (mAU)"] == [pytest.approx(5.05)]  # MS time + delay = UV time
    assert lines["TIC+ (counts)"] == [pytest.approx(4.95)]
    b["uv_delay"] = {"delay_min": 0.1, "delay_from": "none"}
    for sp in b["species"].values():
        sp["view"]["uv"]["delay_from"] = "none"
    assert uv_delay_min(b) is None


def test_pdf_keeps_a_note_with_its_english_original():
    pytest.importorskip("reportlab")
    from lcmsdeconv.report.document import Document, Para
    from lcmsdeconv.report.fonts import reportlab_font
    from lcmsdeconv.report.pdf_writer import story_of

    _font_or_skip()
    doc = Document("测试", {}, [Para("提示", "bullet"), Para("a note", "en"), Para("正文")])
    story = story_of(doc, reportlab_font())
    assert story[0].getKeepWithNext() and not story[1].getKeepWithNext()


def _review_with_spectrum_notes() -> dict:
    rv = make_review()
    rv["notes"] += [
        {"id": "s1", "scope": "viewer", "plot": "spectrum", "x": 745.123, "text": "单次扫描上的峰",
         "polarity": 1, "spectrum": {"kind": "scan", "rt": 5.4123, "polarity": 1}},
        {"id": "s2", "scope": "viewer", "plot": "spectrum", "x": [745.0, 746.5], "text": "平均谱上的峰",
         "polarity": 1, "spectrum": {"kind": "range", "rt0": 5.1, "rt1": 5.3, "polarity": 1}},
        {"id": "s3", "scope": "viewer", "plot": "spectrum", "x": 812.5, "text": "旧标注"},
    ]
    return rv


def test_spectrum_notes_name_their_spectrum_in_the_report():
    from lcmsdeconv.report.document import build_document

    b, rv = make_bundle(), _review_with_spectrum_notes()
    doc = build_document(b, rv, {"figures": False}, final=final_results(b, rv))
    text = doc.text()
    assert "745.123 m/z（扫描 RT 5.412 min）" in text
    assert "745.000–746.500 m/z（RT 5.100–5.300 min 平均）" in text
    assert "812.500 m/z" in text and "812.500 m/z（" not in text  # an older note: as before
    assert "4.900–5.100 min" in text  # notes on RT plots: unchanged


def test_spectrum_notes_name_their_spectrum_in_the_xlsx():
    openpyxl = pytest.importorskip("openpyxl")
    _, _, data = export("xlsx", make_bundle(), _review_with_spectrum_notes(), {})
    rows = {r[8]: r for r in openpyxl.load_workbook(io.BytesIO(data))["标注"].iter_rows(min_row=2, values_only=True)}
    assert rows["单次扫描上的峰"][4] == "745.123（扫描 RT 5.412 min）"
    assert rows["平均谱上的峰"][4] == "745.0–746.5（RT 5.100–5.300 min 平均）"
    assert rows["旧标注"][4] == "812.5"
    assert rows["主峰"][4] == "5.0"


def test_notes_with_a_position_that_is_not_a_number_are_skipped():
    rv = {"notes": [{"id": "a", "scope": "viewer", "plot": "tic", "x": "abc", "text": "x"},
                    {"id": "b", "scope": "viewer", "plot": "uv", "x": [1.0, None], "text": "y"},
                    {"id": "c", "scope": "species", "species_id": 4, "plot": "eic",
                     "x": float("nan"), "text": "z"}]}
    for which in ("overview", "eic"):
        _, _, data = export("figure_png", make_bundle(), rv, {"figure": which, "species_id": 4})
        assert data.startswith(b"\x89PNG")


# ------------------------------------------------------------------ modified oligonucleotides
OLIGO_SAMPLE = {"kind": "oligo_sequence", "name": "FLP",
                "sequence": "GalNAc dG dMeC dA dT dT dMeC dT dA *dA dT dA dG dMeC dA dG dMeC",
                "linkage_convention": "star_po", "reference_mass": 6777.92,
                "end_groups": {"GalNAc": {"mass": 1631.73, "mass_kind": "average"},
                               "Amino6": {"smiles": "*P(=O)(O)OCCCCCCN"}}}


def test_sample_with_modified_residues_and_end_groups():
    from lcmsdeconv.report.document import build_document
    from lcmsdeconv.report.final import spec_value_text

    assert spec_value_text("linkage_convention", "star_po").startswith("'*' = 磷酸二酯（PO）")
    assert spec_value_text("composition", {"dMeC": 4, "dA": 3}) == "dMeC 4, dA 3"
    assert spec_value_text("composition", {"A": 3, "C": 2}) == "A3 C2"
    assert spec_value_text("synthesis", "boc") == "Boc/Bzl"
    assert spec_value_text("protecting_groups", ["mob"]) == "4-甲氧基苄基（Mob）"
    ends = spec_value_text("end_groups", OLIGO_SAMPLE["end_groups"])
    assert ends == "GalNAc：质量 +1631.73 Da（平均）；Amino6：SMILES *P(=O)(O)OCCCCCCN"
    review = make_review()
    review["sample"] = OLIGO_SAMPLE
    b = make_bundle()
    text = build_document(b, review, {"figures": False}, final=final_results(b, review)).text()
    for s in ("连接约定", "'*' = 磷酸二酯（PO），未标出的为硫代（PS）", "端基定义",
              "GalNAc：质量 +1631.73 Da（平均）", "文献质量", "6,777.92",
              "—（端基只给出质量，没有分子式）", "（平均）"):
        assert s in text, s
    openpyxl = pytest.importorskip("openpyxl")
    _, _, data = export("xlsx", b, review, {})
    rows = list(openpyxl.load_workbook(io.BytesIO(data))["样品信息与理论值"].iter_rows(
        values_only=True))
    # the key and the value as before, the Chinese reading beside them
    assert ("样品信息", "kind", "oligo_sequence", "类型：核酸序列") in rows
    assert any(r[:2] == ("样品信息", "end_groups") and "GalNAc" in str(r[2])
               and r[3] == "端基定义：" + ends for r in rows)
    ref = [r for r in rows if r[1] == "文献质量 (Da)"]
    assert len(ref) == 1 and str(ref[0][2]).startswith("6777.92（平均）")
    assert re.search(r"计算值减文献值 [+-]\d+\.\d\d Da$", ref[0][2]), ref[0][2]
    assert any(r[0] == "相关产物（计算值，仅供比对）" and "Δ（平均）" in str(r[2]) for r in rows)


def test_sample_sheet_keeps_the_keys_and_values_of_an_earlier_sample():
    openpyxl = pytest.importorskip("openpyxl")
    review = make_review()
    review["sample"] = {"kind": "oligo_composition", "composition": {"A": 3, "C": 2, "G": 4, "T": 1},
                        "mass_kind": "average"}
    _, _, data = export("xlsx", make_bundle(), review, {})
    ws = openpyxl.load_workbook(io.BytesIO(data))["样品信息与理论值"]
    assert [c.value for c in ws[1]] == ["类别", "项目", "值", "说明"]
    rows = {r[1]: r for r in ws.iter_rows(min_row=2, values_only=True) if r[0] == "样品信息"}
    assert rows["kind"][2] == "oligo_composition" and rows["kind"][3] == "类型：核酸碱基组成"
    assert rows["composition"][2] == "A: 3; C: 2; G: 4; T: 1"
    assert rows["composition"][3] == "组成：A3 C2 G4 T1"
    assert rows["mass_kind"][2] == "average" and rows["mass_kind"][3] == "质量类型：平均"


def test_adc_dar_and_glycoform_tables():
    """An ADC sample: the report holds the payload (DAR) and glycoform distributions."""
    pytest.importorskip("lcmsdeconv.chem.target")
    from lcmsdeconv.chem.target import compute
    from lcmsdeconv.chem.target import match as match_target
    from lcmsdeconv.report.document import build_document

    spec = {"kind": "protein", "name": "ADC",
            "chains": [{"name": "重链", "sequence": "EVQLVESGGGLVQPGGSLRK", "copies": 2,
                        "glycan_sites": 1}],
            "payload": {"formula": "C47H62N4O13S", "attach": "cys", "max_dar": 4}}
    t = compute(spec)
    assert t["ok"], t["errors_zh"]
    step = next(x for x in t["related"] if x["kind"] == "dar_1")["delta_average"]
    species = [{"id": i, "name": f"DAR {n}", "mass": t["average_mass"] + n * step,
                "mass_type": "average", "mass_average": t["average_mass"] + n * step,
                "area": a}
               for i, (n, a) in enumerate(((0, 10.0), (2, 60.0), (4, 30.0)))]
    m = match_target(t, species)
    assert m["dar"]["average"] == pytest.approx(2.4, abs=1e-6)
    review = make_review()
    review["sample"] = spec
    b = make_bundle()
    fin = final_results(b, review, {"target": t, "match": m})
    text = build_document(b, review, {"figures": False}, final=fin).text()
    for s in ("蛋白（多条链）", "重链（20 个残基，2 份，1 个糖基化位点）", "载荷分布（DAR）",
              "平均载荷数（DAR）2.40", "2×轻链 + 2×重链", "糖型分布", "G0F/G0F",
              "C47H62N4O13S，半胱氨酸"):
        assert s in text, s


def test_formula_line_of_a_sample_given_by_its_mass():
    from lcmsdeconv.report.document import build_document

    b = make_bundle()
    review = make_review()
    review["sample"] = {"kind": "mass", "mass": 5162.25, "mass_kind": "average", "name": "NC"}
    text = build_document(b, review, {"figures": False}, final=final_results(b, review)).text()
    assert "分子式" in text and "端基只给出质量" not in text


# ------------------------------------------------------------------ spectrum coverage
def _with_coverage(bundle: dict) -> dict:
    sig = {"mz": 812.41, "intensity": 5.0e5, "pct": 3.2, "z": 3, "charges": [2, 3],
           "mass": 2434.2, "mass_from": "isotopes", "peaks": 9, "fitted_share": 0.04,
           "nearest": {"id": 4, "mass": 2400.0, "delta": 34.2, "same": False},
           "kind": "unreported"}
    lone = {"mz": 640.2, "intensity": 1.0e5, "pct": 0.6, "z": None, "charges": [],
            "mass": None, "mass_from": None, "peaks": 1, "fitted_share": 0.7, "nearest": None,
            "kind": "on_fit"}
    region = {"region": 2, "polarity": -1, "start": 4.0, "end": 4.6, "rt": 4.3,
              "observed": 1.6e7, "explained_pct": 88.5, "unexplained_pct": 11.5,
              "dropped_pct": 2.0, "n_signals": 2, "signals": [sig, lone]}
    bundle["spectrum_coverage"] = {
        "n_regions": 1, "observed": 1.6e7, "explained_pct": 88.5, "unexplained_pct": 11.5,
        "dropped_pct": 2.0, "worst": {"region": 2, "polarity": -1, "rt": 4.3,
                                      "unexplained_pct": 11.5},
        "n_signals": 2, "n_unreported": 1, "unreported": [], "regions": [region]}
    return bundle


def test_xlsx_lists_the_unexplained_signals():
    openpyxl = pytest.importorskip("openpyxl")
    _, _, data = export("xlsx", _with_coverage(make_bundle()), make_review(), {})
    wb = openpyxl.load_workbook(io.BytesIO(data))
    assert wb.sheetnames[-2:] == ["未解释信号", "设置与版本"]
    ws = wb["未解释信号"]
    head = [c.value for c in ws[1]]
    rows = [dict(zip(head, r)) for r in ws.iter_rows(min_row=2, max_row=3, values_only=True)]
    assert rows[0]["区域"] == 2 and rows[0]["极性"] == "−"
    assert rows[0]["电荷 z"] == 3 and rows[0]["质量 (Da)"] == pytest.approx(2434.2)
    assert rows[0]["读法"] == "同位素间距" and rows[0]["类别"] == "无对应物种"
    assert rows[0]["最接近的已报告物种"] == 4 and rows[0]["质量差 (Da)"] == pytest.approx(34.2)
    assert rows[1]["质量 (Da)"] is None and rows[1]["类别"] == "在已拟合包络上"
    assert rows[1]["该处已解释 (%)"] == pytest.approx(70.0)
    # a bundle without the record has no such sheet
    _, _, data = export("xlsx", make_bundle(), make_review(), {})
    assert "未解释信号" not in openpyxl.load_workbook(io.BytesIO(data)).sheetnames


def test_summary_and_placeholder_carry_the_coverage():
    from lcmsdeconv.report.document import build_document, placeholder_values

    b, rv = _with_coverage(make_bundle()), make_review()
    fin = final_results(b, rv)
    text = build_document(b, rv, {"figures": False}, final=fin).text()
    assert "谱图解释率" in text and "88.5 %（1 个区域，按信号加权）" in text
    assert "无对应物种 1 条" in text
    assert placeholder_values(b, fin)["谱图解释率"] == "88.5 %"
    assert placeholder_values(make_bundle(), final_results(make_bundle(), rv))["谱图解释率"] == ""


# ------------------------------------------------------------------ 手工计算 and mark notes
def _review_with_manual() -> dict:
    review = make_review()
    review["decisions"]["4"]["charge_notes"] = {"5": "同位素峰被干扰"}
    review["decisions"]["4"]["judgement_notes"] = {"INSOURCE_FRAGMENT": "已核对，非碎片"}
    review["run_notes"] = {"RUN_DECOY_FDR": "仅供参考"}
    review["manual"] = [
        {"id": "m1", "kind": "charge", "mode": "isotope", "created_at": "2026-12-15T09:30:00+08:00",
         "spectrum": {"from": "viewer", "kind": "scan", "rt": 5.01, "polarity": 1}, "carrier": "H",
         "peaks": [{"mz": 745.37, "y": 10}, {"mz": 745.70, "y": 8}], "z": 3, "mono_index": 0,
         "mass_mono": 2233.088, "mass_mean": 2233.5, "mass_top": 2233.088, "mass": 2233.088,
         "note": "与主峰一致"},
        {"id": "m2", "kind": "check", "created_at": "2026-12-15T09:31:00+08:00",
         "spectrum": {"from": "review", "kind": "species", "species_id": 4, "polarity": 1,
                      "species": {"mass": 2233.09}},
         "carrier": "H", "mass": 2249.08, "z": 3, "mz": 750.70, "nearest": None,
         "status": "not_found", "note": "无氧化形式"},
    ]
    return review


def test_final_results_carry_the_mark_notes_and_manual_records():
    final = final_results(make_bundle(), _review_with_manual())
    row = next(r for r in final["rows"] if r["species_id"] == 4 and r["row_kind"] == "species")
    assert row["mark_notes_zh"] == "z=5：同位素峰被干扰；INSOURCE_FRAGMENT：已核对，非碎片"
    manual = final["summary"]["manual"]
    assert [m["kind_zh"] for m in manual] == ["选峰计算", "质量核对"]
    assert "z=3" in manual[0]["content_zh"] and "2233.0880" in manual[0]["content_zh"]
    assert manual[1]["status_zh"] == "未找到" and manual[1]["spectrum_zh"] == "物种 2233.1 Da（正）"
    assert final["summary"]["run_notes"] == {"RUN_DECOY_FDR": "仅供参考"}
    assert "标记备注" in [c["zh"] for c in final["final_columns"]]


def test_report_lists_manual_records_and_notes():
    name, _mime, data = export("html", make_bundle(), _review_with_manual(), {"figures": False})
    text = data.decode("utf-8")
    assert "手工计算记录" in text and "无氧化形式" in text and "未找到" in text
    assert "z=5：同位素峰被干扰" in text
    assert "对运行判别意见的备注" in text and "仅供参考" in text


def test_xlsx_lists_manual_records():
    openpyxl = pytest.importorskip("openpyxl")
    _, _, data = export("xlsx", make_bundle(), _review_with_manual(), {})
    wb = openpyxl.load_workbook(io.BytesIO(data))
    rows = [[c.value for c in r] for r in wb["标注"].iter_rows(min_row=2)]
    assert any(r[0] == "手工计算：质量核对" and r[5] == "未找到" for r in rows)
    assert any(r[0] == "运行判别意见备注" and r[8] == "仅供参考" for r in rows)
    assert any(r[0] == "审阅结论" and "同位素峰被干扰" in (r[8] or "") for r in rows)
