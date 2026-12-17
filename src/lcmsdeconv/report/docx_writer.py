"""Word (.docx) rendering of a :class:`~lcmsdeconv.report.document.Document` (python-docx).

No font is embedded: body text names 宋体 for East Asian characters and Calibri for Latin ones,
headings 微软雅黑; both come with Chinese Windows (other systems substitute). A4 portrait, Word's
built-in heading and table styles, header rows repeated on every page of a long table. Every
text goes through :func:`~lcmsdeconv.report.final.xml_text` (characters a .docx cannot hold, such
as control characters pasted into a comment, are dropped).
"""

from __future__ import annotations

import io

from .document import Document, Figure, Heading, KeyValue, PageBreak, Para, Table
from .final import xml_text

BODY_EAST_ASIA = "宋体"
HEADING_EAST_ASIA = "微软雅黑"
LATIN = "Calibri"
GREY = (0x86, 0x8E, 0x96)


def _rfonts(element, latin: str | None, east_asia: str | None) -> None:
    """Set the run fonts of a style's or a run's properties, East Asian included, and drop the
    theme fonts that would override them."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    rpr = element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rfonts.get(qn(attr)) is not None:
            del rfonts.attrib[qn(attr)]
    if latin:
        rfonts.set(qn("w:ascii"), latin)
        rfonts.set(qn("w:hAnsi"), latin)
    if east_asia:
        rfonts.set(qn("w:eastAsia"), east_asia)


def _setup(document) -> None:
    from docx.enum.section import WD_ORIENT
    from docx.shared import Cm, Pt, RGBColor

    sec = document.sections[0]
    sec.orientation = WD_ORIENT.PORTRAIT
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin, sec.bottom_margin = Cm(2.0), Cm(1.8)
    styles = document.styles
    normal = styles["Normal"]
    normal.font.size = Pt(10.5)
    normal.font.name = LATIN
    _rfonts(normal.element, LATIN, BODY_EAST_ASIA)
    normal.paragraph_format.space_after = Pt(3)
    for name, size in (("Title", 18), ("Heading 1", 14), ("Heading 2", 12.5), ("Heading 3", 11)):
        st = styles[name]
        st.font.size = Pt(size)
        st.font.name = LATIN
        st.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)
        _rfonts(st.element, LATIN, HEADING_EAST_ASIA)
    cap = styles["Caption"]
    cap.font.size = Pt(8.5)
    cap.font.italic = False
    cap.font.color.rgb = RGBColor(0x49, 0x50, 0x57)
    _rfonts(cap.element, LATIN, BODY_EAST_ASIA)


def _footer(document, text: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    p = document.sections[0].footer.paragraphs[0]
    run = p.add_run((xml_text(text) + "  第 ") if text else "第 ")
    run.font.size = Pt(8)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = "1"
    r.append(t)
    fld.append(r)
    p._p.append(fld)
    tail = p.add_run(" 页")
    tail.font.size = Pt(8)


def _header(document, text: str) -> None:
    from docx.shared import Pt, RGBColor

    run = document.sections[0].header.paragraphs[0].add_run(xml_text(text))
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor(*GREY)


def _repeat_header(row) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    trpr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trpr.append(el)


def _shade(cell, fill: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcpr.append(shd)


def _cell_text(cell, text: str, size: float, bold=False, strike=False, grey=False,
               align: str = "l") -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.space_before = Pt(0)
    p.alignment = {"r": WD_ALIGN_PARAGRAPH.RIGHT, "c": WD_ALIGN_PARAGRAPH.CENTER}.get(
        align, WD_ALIGN_PARAGRAPH.LEFT)
    run = p.add_run(xml_text(text))
    run.font.size = Pt(size)
    run.font.bold = bold or None
    run.font.strike = strike or None
    if grey:
        run.font.color.rgb = RGBColor(*GREY)


def _widths(table: Table, total_cm: float) -> list[float]:
    n = len(table.columns)
    if table.widths and len(table.widths) == n:
        w = [max(0.1, float(x)) for x in table.widths]
    else:  # from the content: the longest cell of each column, within bounds
        w = []
        for j in range(n):
            longest = max([len(str(table.columns[j]))]
                          + [len(str(r[j])) for r in table.rows[:200] if j < len(r)])
            w.append(min(max(longest, 3), 30))
    s = sum(w)
    return [total_cm * x / s for x in w]


def _fixed_layout(table, widths_cm: list[float]) -> None:
    """A fixed layout (``autofit = False`` writes ``<w:tblLayout w:type="fixed"/>`` in its
    place in the table properties), so a long cell wraps instead of widening its column, and the
    column widths in the table grid, which LibreOffice and Word both follow."""
    from docx.shared import Cm

    table.autofit = False
    for col, w in zip(table.columns, widths_cm):
        col.width = Cm(w)


def _table(document, block: Table, total_cm: float = 17.0) -> None:
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.shared import Cm, Pt

    n = len(block.columns)
    t = document.add_table(rows=1, cols=n)
    t.style = document.styles["Table Grid"]
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    widths = _widths(block, total_cm)
    _fixed_layout(t, widths)
    hdr = t.rows[0]
    if block.repeat_header:
        _repeat_header(hdr)
    for j, name in enumerate(block.columns):
        cell = hdr.cells[j]
        cell.width = Cm(widths[j])
        _shade(cell, "E9ECEF")
        _cell_text(cell, name, block.font_size, bold=True)
    styles = block.row_styles or [""] * len(block.rows)
    align = block.align or []
    for i, r in enumerate(block.rows):
        cells = t.add_row().cells
        st = styles[i] if i < len(styles) else ""
        for j in range(n):
            cells[j].width = Cm(widths[j])
            _cell_text(cells[j], r[j] if j < len(r) else "", block.font_size,
                       bold=st == "main", strike=st == "rejected",
                       grey=st in ("form", "muted", "rejected"),
                       align=align[j] if j < len(align) else "l")
    for note in block.notes:
        p = document.add_paragraph()
        run = p.add_run(xml_text(note))
        run.font.size = Pt(8)
    document.add_paragraph().paragraph_format.space_after = Pt(2)


def _kv(document, block: KeyValue) -> None:
    from docx.shared import Cm

    t = document.add_table(rows=0, cols=2)
    t.style = document.styles["Table Grid"]
    _fixed_layout(t, [4.5, 12.5])
    for k, v in block.rows:
        cells = t.add_row().cells
        cells[0].width, cells[1].width = Cm(4.5), Cm(12.5)
        _shade(cells[0], "F1F3F5")
        _cell_text(cells[0], k, 9, bold=True)
        _cell_text(cells[1], v, 9)
    document.add_paragraph()


def _para(document, block: Para, keep_with_next: bool = False) -> None:
    from docx.shared import Pt, RGBColor

    p = document.add_paragraph()
    text = xml_text(block.text)
    if block.style == "bullet":
        p.paragraph_format.left_indent = Pt(10)
        text = "· " + text
    run = p.add_run(text)
    if block.style in ("small", "en", "note"):
        run.font.size = Pt(8.5)
        run.font.color.rgb = RGBColor(*GREY) if block.style != "small" else RGBColor(0x49, 0x50,
                                                                                      0x57)
        if block.style == "en":
            p.paragraph_format.left_indent = Pt(10)
    elif block.style == "warn":
        run.font.color.rgb = RGBColor(0x92, 0x40, 0x0E)
    elif block.style == "strong":
        run.font.bold = True
    elif block.style == "code":
        run.font.size = Pt(8)
        run.font.name = "Consolas"
        p.paragraph_format.space_after = Pt(0)
    if keep_with_next:
        p.paragraph_format.keep_with_next = True


def write_docx(doc: Document) -> bytes:
    """``doc`` as the bytes of a .docx file."""
    import docx
    from docx.shared import Cm

    d = docx.Document()
    _setup(d)
    d.core_properties.title = xml_text(doc.title)
    d.core_properties.author = "lcmsdeconv"
    d.core_properties.comments = xml_text(f"lcmsdeconv {doc.meta.get('version') or ''}".strip())
    _footer(d, doc.meta.get("footer", f"{doc.meta.get('run') or ''} · lcmsdeconv 报告"))
    if doc.meta.get("header"):
        _header(d, doc.meta["header"])
    blocks = doc.blocks
    for i, b in enumerate(blocks):
        if isinstance(b, Heading):
            d.add_heading(xml_text(b.text), level=0 if b.level == 0 else min(3, b.level))
        elif isinstance(b, Para):
            # a note stays on the page of its English original
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            _para(d, b, keep_with_next=b.style != "en" and isinstance(nxt, Para)
                  and nxt.style == "en")
        elif isinstance(b, Table):
            _table(d, b)
        elif isinstance(b, KeyValue):
            _kv(d, b)
        elif isinstance(b, Figure):
            d.add_picture(io.BytesIO(b.png), width=Cm(min(b.width_cm, 17.0)))
            if b.caption:
                d.add_paragraph(xml_text(b.caption), style="Caption")
        elif isinstance(b, PageBreak):
            d.add_page_break()
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
