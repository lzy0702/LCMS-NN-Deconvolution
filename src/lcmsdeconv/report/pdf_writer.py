"""PDF rendering of a :class:`~lcmsdeconv.report.document.Document` (reportlab Platypus).

The CJK TrueType font of :mod:`lcmsdeconv.report.fonts` is embedded (reportlab embeds the subset
of glyphs the file uses), so the PDF shows the same on any computer and its text can be searched
and copied. Chinese text wraps per character (``wordWrap='CJK'``); long tables repeat their header
row on every page, and a row taller than a page (a long comment) is split across pages. A note
stays on the page of its English original. Characters the font lacks are listed on the last page
with their code points (Word or the print fallback can show them).
"""

from __future__ import annotations

import io
import struct
from xml.sax.saxutils import escape

from .document import Document, Figure, Heading, KeyValue, PageBreak, Para, Table

MM = 72.0 / 25.4
PAGE_W, PAGE_H = 210 * MM, 297 * MM
MARGIN = 18 * MM
FRAME_W = PAGE_W - 2 * MARGIN


def _png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG image")
    return struct.unpack(">II", data[16:24])


def _styles(font: str) -> dict:
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle

    base = ParagraphStyle("body", fontName=font, fontSize=10.5, leading=15, wordWrap="CJK",
                          spaceAfter=3)
    grey = colors.HexColor("#868e96")
    return {
        "title": ParagraphStyle("title", parent=base, fontSize=18, leading=24, spaceAfter=10),
        # headings stay on the page of what follows them
        "h1": ParagraphStyle("h1", parent=base, fontSize=14, leading=20, spaceBefore=10,
                             spaceAfter=6, textColor=colors.HexColor("#1a1a1a"), keepWithNext=1),
        "h2": ParagraphStyle("h2", parent=base, fontSize=12.5, leading=18, spaceBefore=6,
                             spaceAfter=5, keepWithNext=1),
        "h3": ParagraphStyle("h3", parent=base, fontSize=11, leading=16, spaceBefore=5,
                             spaceAfter=3, keepWithNext=1),
        "body": base,
        "strong": ParagraphStyle("strong", parent=base, spaceBefore=4, keepWithNext=1),
        "small": ParagraphStyle("small", parent=base, fontSize=8.5, leading=12,
                                textColor=colors.HexColor("#495057")),
        "en": ParagraphStyle("en", parent=base, fontSize=8, leading=11, textColor=grey,
                             leftIndent=10),
        "note": ParagraphStyle("note", parent=base, fontSize=9, leading=13, textColor=grey),
        "warn": ParagraphStyle("warn", parent=base, fontSize=9.5, leading=14,
                               textColor=colors.HexColor("#92400e"),
                               backColor=colors.HexColor("#fef3c7"), borderPadding=3,
                               spaceBefore=3, spaceAfter=5),
        "bullet": ParagraphStyle("bullet", parent=base, leftIndent=10, fontSize=10,
                                 leading=14),
        "code": ParagraphStyle("code", parent=base, fontSize=7.5, leading=9.5, spaceAfter=0),
        "caption": ParagraphStyle("caption", parent=base, fontSize=8.5, leading=12,
                                  textColor=colors.HexColor("#495057"), spaceAfter=8),
    }


def _p(text: str, style, strike: bool = False, bold: bool = False):
    from reportlab.platypus import Paragraph

    t = escape(str(text)).replace("\n", "<br/>")
    if strike:
        t = f"<strike>{t}</strike>"
    if bold:  # one face only: bold drawn as a slightly heavier colour
        t = f"<font color='#000000'>{t}</font>"
    return Paragraph(t, style)


def _cell_style(font: str, size: float, align: str, color=None):
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle

    kw = {"textColor": color} if color is not None else {}
    return ParagraphStyle(f"c{size}{align}{color}", fontName=font, fontSize=size,
                          leading=size * 1.3, wordWrap="CJK",
                          alignment={"r": TA_RIGHT, "c": TA_CENTER}.get(align, TA_LEFT), **kw)


def _rl_table(data, col_widths, repeat_rows: int = 0):
    """A reportlab table whose rows may split across pages (``splitInRow``, where the installed
    reportlab has it), so one cell longer than a page does not stop the whole PDF."""
    from reportlab.platypus import Table as RLTable

    try:
        return RLTable(data, colWidths=col_widths, repeatRows=repeat_rows, splitInRow=1)
    except TypeError:  # pragma: no cover - an older reportlab without splitInRow
        return RLTable(data, colWidths=col_widths, repeatRows=repeat_rows)


def _widths(block: Table) -> list[float]:
    n = len(block.columns)
    if block.widths and len(block.widths) == n:
        w = [max(0.1, float(x)) for x in block.widths]
    else:
        w = []
        for j in range(n):
            longest = max([len(str(block.columns[j]))]
                          + [len(str(r[j])) for r in block.rows[:200] if j < len(r)])
            w.append(min(max(longest, 3), 30))
    s = sum(w)
    return [FRAME_W * x / s for x in w]


def _table(block: Table, font: str):
    from reportlab.lib import colors
    from reportlab.platypus import TableStyle

    size = block.font_size
    grey = colors.HexColor("#868e96")
    align = block.align or []
    head = [_p(c, _cell_style(font, size, "l")) for c in block.columns]
    data = [head]
    styles = block.row_styles or [""] * len(block.rows)
    cache: dict = {}

    def style(a, muted):
        key = (a, muted)
        if key not in cache:
            cache[key] = _cell_style(font, size, a, grey if muted else None)
        return cache[key]

    for i, r in enumerate(block.rows):
        st = styles[i] if i < len(styles) else ""
        muted = st in ("form", "muted", "rejected")
        data.append([_p(r[j] if j < len(r) else "", style(align[j] if j < len(align) else "l",
                                                          muted), strike=st == "rejected")
                     for j in range(len(block.columns))])
    t = _rl_table(data, _widths(block), 1 if block.repeat_header else 0)
    cmds = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#adb5bd")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9ecef")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 2.5), ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
            ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]
    for i, st in enumerate(styles):
        if st == "main":
            cmds.append(("BACKGROUND", (0, i + 1), (-1, i + 1), colors.HexColor("#f1f3f5")))
    t.setStyle(TableStyle(cmds))
    return t


def _kv(block: KeyValue, font: str):
    from reportlab.lib import colors
    from reportlab.platypus import TableStyle

    ks = _cell_style(font, 9, "l")
    data = [[_p(k, ks), _p(v, ks)] for k, v in block.rows]
    t = _rl_table(data, [FRAME_W * 0.28, FRAME_W * 0.72])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#ced4da")),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f3f5")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("TOPPADDING", (0, 0), (-1, -1), 2),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return t


def _image(block: Figure):
    from reportlab.platypus import Image

    w_px, h_px = _png_size(block.png)
    w = min(block.width_cm * 10 * MM, FRAME_W)
    h = w * h_px / w_px
    max_h = PAGE_H - 2 * MARGIN - 40
    if h > max_h:
        w, h = w * max_h / h, max_h
    return Image(io.BytesIO(block.png), width=w, height=h)


def missing_characters(doc: Document, font: str) -> list[str]:
    """The characters of ``doc``'s text the font registered as ``font`` has no glyph for."""
    from .fonts import reportlab_cmap

    cmap = reportlab_cmap(font)
    seen = set()
    for ch in doc.text():
        if ch not in seen and ord(ch) >= 32 and ord(ch) not in cmap and ch not in "­":
            seen.add(ch)
    return sorted(seen)


def story_of(doc: Document, name: str) -> list:
    """The reportlab flowables of ``doc`` with the font registered as ``name``."""
    from reportlab.platypus import PageBreak as RLPageBreak
    from reportlab.platypus import Spacer

    st = _styles(name)
    story = []
    blocks = doc.blocks
    for i, b in enumerate(blocks):
        if isinstance(b, Heading):
            story.append(_p(b.text, st["title" if b.level == 0 else f"h{min(3, b.level)}"]))
        elif isinstance(b, Para):
            text = ("· " + b.text) if b.style == "bullet" else b.text
            para = _p(text, st.get(b.style, st["body"]))
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            if b.style != "en" and isinstance(nxt, Para) and nxt.style == "en":
                para.keepWithNext = 1  # a note and its English original on one page
            story.append(para)
        elif isinstance(b, Table):
            story.append(_table(b, name))
            for n in b.notes:
                story.append(_p(n, st["small"]))
            story.append(Spacer(1, 6))
        elif isinstance(b, KeyValue):
            story += [_kv(b, name), Spacer(1, 6)]
        elif isinstance(b, Figure):
            # the image keeps its caption (and a heading before it keeps the image) on one
            # page; a KeepTogether wrapper here would stop a heading from joining them
            img = _image(b)
            story.append(img)
            if b.caption:
                img.keepWithNext = 1
                story.append(_p(b.caption, st["caption"]))
        elif isinstance(b, PageBreak):
            story.append(RLPageBreak())
    missing = missing_characters(doc, name)
    if missing:
        story.append(_p("以下字符不在 PDF 所用的字体中，可能显示为空白；如需显示，请导出 Word 或使用"
                        "「打印 / 另存为 PDF」：" + "、".join(f"U+{ord(c):04X}" for c in missing),
                        st["warn"]))
    return story


def write_pdf(doc: Document, font=None) -> bytes:
    """``doc`` as the bytes of a PDF file (A4), with the CJK font ``font`` (a
    :class:`~lcmsdeconv.report.fonts.CJKFont`; default: the first TrueType CJK font found)
    embedded."""
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate

    from .fonts import reportlab_font

    name = reportlab_font(font)
    story = story_of(doc, name)
    footer = doc.meta.get("footer", f"{doc.meta.get('run') or ''} · lcmsdeconv 报告")
    header = doc.meta.get("header") or ""

    def on_page(canvas, d):
        canvas.saveState()
        canvas.setFont(name, 7.5)
        canvas.setFillColor(colors.HexColor("#868e96"))
        if header:
            canvas.drawString(MARGIN, PAGE_H - 10 * MM, header)
        canvas.drawString(MARGIN, 10 * MM, footer)
        canvas.drawRightString(PAGE_W - MARGIN, 10 * MM, f"第 {d.page} 页")
        canvas.restoreState()

    buf = io.BytesIO()
    pdf = SimpleDocTemplate(buf, pagesize=(PAGE_W, PAGE_H), leftMargin=MARGIN,
                            rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=MARGIN,
                            title=doc.title, author="lcmsdeconv",
                            creator=f"lcmsdeconv {doc.meta.get('version') or ''}".strip(),
                            subject=doc.meta.get("run") or "")
    pdf.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
