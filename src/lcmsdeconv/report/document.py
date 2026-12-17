"""A format-neutral model of the exported report, and the builder that fills it.

:func:`build_document` turns a processed run (the browser bundle) and its review into a
:class:`Document`: a title block, the sample information and its theoretical values, the summary
with the counts per verdict, the chromatograms and peak tables, the final species table, the
review's verdicts and comments, the software's judgement notes per species, a page per species
with its figures, the analyst's notes, and the method and versions. The Word, PDF and HTML
renderers (:mod:`.docx_writer`, :mod:`.pdf_writer`, :func:`render_html`) only lay these blocks
out, so the three hold the same content.
"""

from __future__ import annotations

import base64
import json
import math
from dataclasses import dataclass, field
from html import escape

from .final import (
    PERCENT_FINAL_LABEL,
    PERCENT_RULE_EN,
    PERCENT_RULE_ZH,
    SPEC_ZH,
    VERDICT_ORDER,
    VERDICT_ZH,
    adducts_text,
    cell_text,
    decision_of,
    final_results,
    spec_value_text,
    species_of,
    spectrum_source_zh,
)
from .template import SECTIONS, SPECIES_COLUMNS

DEFAULT_TITLE = "LC-MS 去卷积结果与审阅报告"
LEVEL_ZH = {"info": "提示", "warn": "需关注", "problem": "问题"}
STATE_STATUS_ZH = {"listed": "已列出", "unconfirmed": "未确认", "fitted": "仅拟合"}
CHECK_STATUS_ZH = {"confirmed": "已确认", "not confirmed": "未确认", "not_confirmed": "未确认",
                   "untested": "未检验", "reference": "参照", "tested": "已检验",
                   "not tested": "未检验"}
PLOT_ZH = {"tic": "TIC", "bpc": "BPC", "uv": "UV", "eic": "EIC", "spectrum": "质谱",
           "deconv": "去卷积 EIC"}
NO_SECOND_FLAG = "no_second_charge_state"
#: the characters of a comment the overview species table shows (the full text is in the
#: review section and on the species' page)
COMMENT_IN_TABLE = 60


# ------------------------------------------------------------------ blocks
@dataclass
class Heading:
    level: int  # 0: the document's title; 1-3: section levels
    text: str


@dataclass
class Para:
    text: str
    #: body, small, en (an English original, small and grey), note, warn, bullet, strong, code
    style: str = "body"


@dataclass
class Table:
    columns: list[str]
    rows: list[list[str]]
    #: relative column widths (None: from the content)
    widths: list[float] | None = None
    notes: list[str] = field(default_factory=list)
    repeat_header: bool = True
    #: per row: "" or main, rejected (struck through), form (an adduct-form sub-row), muted
    row_styles: list[str] | None = None
    #: per column: "l", "r" or "c"
    align: list[str] | None = None
    font_size: float = 8.0


@dataclass
class Figure:
    png: bytes
    caption: str = ""
    width_cm: float = 16.0
    svg: bytes | None = None


@dataclass
class KeyValue:
    rows: list[tuple[str, str]]


@dataclass
class PageBreak:
    pass


@dataclass
class Document:
    title: str
    meta: dict
    blocks: list = field(default_factory=list)

    def add(self, *blocks) -> Document:
        self.blocks.extend(b for b in blocks if b is not None)
        return self

    def text(self) -> str:
        """Every text of the document (for checks: fonts, search)."""
        out = [self.title, str(self.meta.get("header") or ""), str(self.meta.get("footer") or "")]
        for b in self.blocks:
            if isinstance(b, (Heading, Para)):
                out.append(b.text)
            elif isinstance(b, Table):
                out += b.columns + [c for r in b.rows for c in r] + b.notes
            elif isinstance(b, Figure):
                out.append(b.caption)
            elif isinstance(b, KeyValue):
                out += [x for kv in b.rows for x in kv]
        return "\n".join(out)


# ------------------------------------------------------------------ formatting
def fmt(v, nd: int = 2, thousands: bool = True) -> str:
    if v is None or isinstance(v, bool):
        return "—" if v is None else ("是" if v else "否")
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if not math.isfinite(f):
        return "—"
    return f"{f:,.{nd}f}" if thousands else f"{f:.{nd}f}"


def _judgement_cell(sp: dict) -> str:
    counts: dict[str, int] = {}
    for j in sp.get("judgements") or ():
        lv = j.get("level") or "info"
        counts[lv] = counts.get(lv, 0) + 1
    parts = [f"{LEVEL_ZH[k]} {counts[k]}" for k in ("problem", "warn", "info") if counts.get(k)]
    return " / ".join(parts) or "—"


def _x_text(x) -> str:
    if isinstance(x, (list, tuple)) and len(x) == 2:
        return f"{fmt(x[0], 3, False)}–{fmt(x[1], 3, False)}"
    return fmt(x, 3, False) if x is not None else "—"


def _results_json(bundle: dict) -> dict:
    text = (bundle.get("files") or {}).get("results.json")
    if not text:
        return {}
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return {}


def _coverage(bundle: dict, rj: dict) -> dict:
    """The run's spectrum coverage (:mod:`lcmsdeconv.features.coverage`): the bundle's, else
    results.json's; empty where it was not measured."""
    cov = bundle.get("spectrum_coverage") or rj.get("spectrum_coverage")
    return cov if isinstance(cov, dict) else {}


def select_species(bundle: dict, final: dict, review: dict | None, options: dict) -> list:
    """The species given a page: options["species_pages"] "default" (those reviewed, those
    needing attention and the 20 largest, in table order), "all", "none" or a list of ids;
    at most options["max_species_pages"] (default 60)."""
    sel = options.get("species_pages", "default")
    rows = [r for r in final["rows"] if r["row_kind"] == "species"
            and species_of(bundle, r["species_id"])]
    if sel == "none" or sel is False:
        return []
    if isinstance(sel, (list, tuple)):
        wanted = [str(s) for s in sel]
        ids = [r["species_id"] for r in rows if str(r["species_id"]) in wanted]
    elif sel == "all":
        ids = [r["species_id"] for r in rows]
    else:
        top_n = int(options.get("top_n", 20))
        ranked = sorted(rows, key=lambda r: -(r.get("area_basis") or 0.0))[:top_n]
        top = {str(r["species_id"]) for r in ranked}
        ids = [r["species_id"] for r in rows
               if r["verdict"] is not None or r["needs_attention"] or str(r["species_id"]) in top
               or any(str(n.get("species_id")) == str(r["species_id"])
                      for n in (review or {}).get("notes") or ())]
    return ids[: int(options.get("max_species_pages", 60))]


# ------------------------------------------------------------------ builder
def build_document(bundle: dict, review: dict | None = None, options: dict | None = None,
                   final: dict | None = None) -> Document:
    """The report of ``bundle`` under ``review`` (see the module's docstring). ``final``: the
    final results already computed (:func:`lcmsdeconv.report.final.final_results`).
    ``options``: ``title``, ``reviewer``, ``now``, ``species_pages``, ``max_species_pages``,
    ``top_n``, ``figures`` (default True), ``include_method_yaml``, ``versions``, ``dpi``, and
    ``template``: a report template (:mod:`lcmsdeconv.report.template`; none: the default one).
    What the template left out, and the placeholders it does not know, are in the document's
    ``meta["template_warnings"]``."""
    from .template import TITLE_FIELDS, check_template, fill, paragraphs, section_number

    options = dict(options or {})
    review = review or {}
    final = final or final_results(bundle, review, options)
    tpl, tpl_warn = check_template(options.get("template"))
    s = final["summary"]
    run = bundle.get("run") or {}
    software = bundle.get("software") or {}
    rj = _results_json(bundle)
    values = placeholder_values(bundle, final, rj)
    unknown: set = set()
    title = fill(options.get("title") or tpl["title"] or DEFAULT_TITLE, values, unknown)
    values["标题"] = title

    def text(t: str) -> str:
        return fill(t, values, unknown)

    # the sections shown, in order, with their numbered headings
    shown = [sec for sec in tpl["sections"] if sec["include"]]
    headings = {sec["id"]: section_number(i, tpl["numbering"])
                + (sec["heading"] and text(sec["heading"]) or SECTION_HEADINGS[sec["id"]])
                for i, sec in enumerate(shown)}
    review_at = next((i for i, sec in enumerate(shown) if sec["id"] == "review"), None)
    review_ref = ""
    if review_at is not None:  # how the other sections name the review section
        if tpl["numbering"] == "chinese":
            review_ref = f"第{section_number(review_at, 'chinese')[:-1]}节"
        elif tpl["numbering"] == "arabic":
            review_ref = f"第 {review_at + 1} 节"
        else:
            review_ref = f"「{headings['review']}」一节"
    doc = Document(title=title, meta={
        "run": run.get("name") or "", "method": (bundle.get("method") or {}).get("name") or "",
        "version": software.get("lcmsdeconv") or "", "generated_at": s["generated_at"],
        "reviewer": s["reviewer"], "header": text(tpl["header_text"]),
        "footer": text(tpl["footer_text"]), "template": tpl["name"]})
    figures = options.get("figures", True)
    dpi = options.get("dpi")

    # ---- title block
    status = (f"已审 {s['n_reviewed']} / 共 {s['n_species']}；未审 "
              f"{s['n_species'] - s['n_reviewed']}（其中需关注 "
              f"{s['n_needs_attention'] - s['n_needs_attention_reviewed']}）")
    if s.get("n_unmatched"):
        status += (f"；另有 {s['n_unmatched']} 项审阅结论或标注未能对应到本次结果中的物种"
                   + (f"（见{review_ref}）" if review_ref else ""))
    rows = {
        "run": run.get("name") or "—",
        "file": run.get("file") or "—",
        "fingerprint": _fingerprint(run.get("fingerprint")
                                    or (review.get("run") or {}).get("fingerprint")),
        "method": (bundle.get("method") or {}).get("name") or "—",
        "software": f"lcmsdeconv {software.get('lcmsdeconv') or ''}".strip(),
        "basis": s["basis_zh"],
        "reviewer": s["reviewer"] or "—",
        "status": status,
        "review_updated": s["review_updated_at"] or "—",
        "generated": s["generated_at"],
    }
    kv = [(label, rows[k]) for k, label in TITLE_FIELDS if k in tpl["title_fields"]]
    kv += [(text(r["label"]), text(r["value"])) for r in tpl["info"]]
    doc.add(Heading(0, title), KeyValue(kv) if kv else None)
    for p in paragraphs(text(tpl["intro"])):
        doc.add(Para(p, "body"))

    ctx = {"bundle": bundle, "review": review, "final": final, "options": options, "rj": rj,
           "figures": figures, "dpi": dpi, "columns": tpl["species_columns"],
           "review_heading": headings.get("review"), "software": software, "run": run}
    for sec in shown:
        _SECTION_WRITERS[sec["id"]](doc, headings[sec["id"]], ctx)

    for p in paragraphs(text(tpl["closing"])):
        doc.add(Para(p, "body"))
    if tpl["signatures"]:
        doc.add(Table(["职责", "签名", "日期"], [[text(r), "", ""] for r in tpl["signatures"]],
                      widths=[1.4, 3.0, 2.0], repeat_header=False, font_size=9.0))
    doc.add(Para("本报告由 lcmsdeconv 生成。软件原始数值未作改动；「最终 %」为按审阅结果重算的派生值。",
                 "small"))
    doc.add(Para("Generated by lcmsdeconv. The software's values are unchanged; percent_final is "
                 "derived from the review.", "en"))
    doc.meta["template_warnings"] = tpl_warn + [
        f"模板中的占位符 {{{u}}} 未知，按原文写出。" for u in sorted(unknown)]
    return doc


#: the sections' default headings
SECTION_HEADINGS = dict(SECTIONS)


def placeholder_values(bundle: dict, final: dict, rj: dict | None = None) -> dict:
    """The values of a template's placeholders (:data:`lcmsdeconv.report.template.PLACEHOLDERS`
    but 标题) for this report."""
    rj = _results_json(bundle) if rj is None else rj
    s = final["summary"]
    run = bundle.get("run") or {}
    counts = s.get("counts_zh") or {}
    pur = rj.get("purity") or {}
    ms = (pur.get("ms") or {}).get("main_percent")
    uv = [r for r in pur.get("rows") or () if r.get("is_main")]
    po = rj.get("potency") or {}
    gen = str(s.get("generated_at") or "")
    cov = _coverage(bundle, rj)
    return {
        "运行": run.get("name") or "",
        "文件": run.get("file") or "",
        "方法": (bundle.get("method") or {}).get("name") or "",
        "软件版本": (bundle.get("software") or {}).get("lcmsdeconv") or "",
        "审阅人": s.get("reviewer") or "",
        "报告日期": gen[:10],
        "报告时间": gen[:19].replace("T", " "),
        "审阅更新时间": str(s.get("review_updated_at") or "")[:19].replace("T", " "),
        "物种数": s["n_species"],
        "已审数": s["n_reviewed"],
        "未审数": s["n_species"] - s["n_reviewed"],
        "确认数": counts.get(VERDICT_ZH["confirmed"], 0),
        "否决数": counts.get(VERDICT_ZH["rejected"], 0),
        "存疑数": counts.get(VERDICT_ZH["uncertain"], 0),
        "计入数": s["n_included"],
        "计量基准": s["basis_zh"],
        "MS纯度": f"{fmt(ms, 3)} %" if ms is not None else "",
        "UV纯度": f"{fmt(uv[0].get('area_pct'), 3)} %" if uv else "",
        "含量": (f"{fmt(po.get('amount'), 4)} {po.get('unit') or ''}".strip()
               if po.get("amount") is not None else ""),
        "分析窗口": _x_text(run.get("rt_window")) + " min" if run.get("rt_window") else "",
        "谱图解释率": (f"{fmt(cov.get('explained_pct'), 1)} %"
                  if cov.get("explained_pct") is not None else ""),
    }


# ------------------------------------------------------------------ sections
def _sec_sample(doc: Document, heading: str, ctx: dict) -> None:
    doc.add(Heading(1, heading))
    _sample_section(doc, ctx["final"])


def _sec_summary(doc: Document, heading: str, ctx: dict) -> None:
    bundle, s, rj, run = ctx["bundle"], ctx["final"]["summary"], ctx["rj"], ctx["run"]
    doc.add(Heading(1, heading))
    doc.add(Table(["审阅结论", *[VERDICT_ZH[v] for v in VERDICT_ORDER], "合计"],
                  [["物种数", *[str(s["counts_zh"][VERDICT_ZH[v]]) for v in VERDICT_ORDER],
                    str(s["n_species"])]], align=["l"] + ["r"] * 5))
    kv = [("计入总量的物种", f"{s['n_included']} 个（不计入 {s['n_excluded']} 个；"
                             f"其中 {s['n_included_by_review']} 个由审阅明确设定）"),
          ("计入物种的软件 % 之和", f"{fmt(s['sum_percent_software_included'], 3)} %"
                               f"（{s['basis_zh']}）"),
          ("需关注的物种", f"{s['n_needs_attention']} 个，已审 {s['n_needs_attention_reviewed']} 个")]
    pur = rj.get("purity") or {}
    ms = pur.get("ms") or {}
    if ms.get("main_percent") is not None:
        kv.append(("MS 纯度（主成分）", f"{fmt(ms.get('main_percent'), 3)} %"
                   + (f"（{ms.get('basis')}）" if ms.get("basis") else "")))
    main_uv = [r for r in pur.get("rows") or () if r.get("is_main")]
    if main_uv:
        kv.append((f"UV 纯度（{pur.get('signal') or 'UV'} 主峰面积 %）",
                   f"{fmt(main_uv[0].get('area_pct'), 3)} %"))
    po = rj.get("potency") or {}
    if po.get("amount") is not None:
        kv.append(("含量测定", f"{fmt(po.get('amount'), 4)} {po.get('unit') or ''}"))
    if run.get("rt_window"):
        kv.append(("分析窗口", _x_text(run.get("rt_window")) + " min"))
    cov = _coverage(bundle, rj)
    if cov.get("explained_pct") is not None:
        text = (f"{fmt(cov.get('explained_pct'), 1)} %（{cov.get('n_regions') or 0} 个区域，"
                f"按信号加权）；未解释信号 {cov.get('n_signals') or 0} 条")
        if cov.get("n_unreported"):
            text += f"，其中无对应物种 {cov['n_unreported']} 条"
        kv.append(("谱图解释率", text))
    doc.add(KeyValue(kv))
    _polymer_tables(doc, rj, ctx)
    rjs = bundle.get("run_judgements") or []
    if rjs:
        doc.add(Heading(3, "整次运行的判别意见"))
        for j in rjs:
            doc.add(Para(f"[{LEVEL_ZH.get(j.get('level'), '提示')}] {j.get('text_zh') or ''}",
                         "bullet"))
            if j.get("text_en"):
                doc.add(Para(j["text_en"], "en"))
    warns = bundle.get("warnings") or []
    if warns:
        doc.add(Heading(3, "软件警告"))
        zh = bundle.get("warnings_zh") or []
        for i, w in enumerate(warns):
            if i < len(zh) and zh[i]:
                doc.add(Para(zh[i], "warn"))
            doc.add(Para(str(w), "en"))


def _polymer_tables(doc: Document, rj: dict, ctx: dict) -> None:
    """The polymer series of results.json's ``polymer``: one row each, and the distribution
    and Kendrick mass defect figure."""
    block = rj.get("polymer")
    if not isinstance(block, dict) or not block.get("series"):
        return
    doc.add(Heading(3, "聚合物系列" + (f"：{block['polymer_zh']}" if block.get("polymer_zh")
                                     else "（未指定聚合物，扫描常见单元）")))
    rows = []
    for s in block["series"]:
        eg = s.get("end_group") or {}
        n = (f"{s['n_min']}–{s['n_max']}" if s.get("n_min") is not None
             else f"{s.get('n_lengths')} 个")
        note = []
        if s.get("ion_form_zh"):
            note.append(s["ion_form_zh"] + (f"（系列 {s['form_of']} 的离子形式）"
                                             if s.get("form_of") is not None else ""))
        if s.get("mean_composition"):
            note.append("平均组成 " + " : ".join(fmt(c, 1) for c in s["mean_composition"]))
        if not eg:
            note.append(f"端基未知：余数 {fmt(s.get('end_mass_mod_unit'), 3)} Da")
        rows.append([str(s.get("id")), str(s.get("unit") or ""), eg.get("name_zh") or "—", n,
                     fmt(s.get("mn"), 1), fmt(s.get("mw"), 1), fmt(s.get("dispersity"), 3),
                     fmt(s.get("share_pct"), 1), "；".join(note) or "—"])
    doc.add(Table(["系列", "单元", "端基", "聚合度", "Mn", "Mw", "分散度", "占信号 %", "备注"],
                  rows, align=["r", "l", "l", "l", "r", "r", "r", "r", "l"]))
    doc.add(Para("Mn、Mw 按质谱信号加权：电喷雾对不同链长的响应不同，适合批间比较，不等于 SEC 或光散射的结果。",
                 "small"))
    if ctx.get("figures"):
        from .figures import polymer_figure, render

        doc.add(Figure(render(polymer_figure(block), "png", ctx.get("dpi")),
                       "图：聚合物系列的聚合度分布（左，含其它离子形式）与 Kendrick 质量亏损（右，按系列着色）"))


def _sec_chromatograms(doc: Document, heading: str, ctx: dict) -> None:
    bundle = ctx["bundle"]
    doc.add(Heading(1, heading))
    if ctx["figures"]:
        from .figures import overview_figure, overview_traces, render

        traces = overview_traces(bundle)
        names = "、".join(dict.fromkeys(str(c.get("name") or c.get("kind"))
                                        for c in traces)) or "色谱图"
        uv_note = ("；UV 按检测器原始时间绘制，与 UV 峰表一致"
                   if any(c.get("kind") == "uv" for c in traces) else "")
        fig = overview_figure(bundle, ctx["review"])
        doc.add(Figure(render(fig, "png", ctx["dpi"]), f"图：{names} 总览（阴影为峰表中的积分峰，"
                                                       f"橙色为人工标注{uv_note}）"))
    for t in bundle.get("peak_tables") or ():
        _peak_table(doc, t)


def _sec_species(doc: Document, heading: str, ctx: dict) -> None:
    bundle, final = ctx["bundle"], ctx["final"]
    s = final["summary"]
    doc.add(Heading(1, heading))
    doc.add(Para(f"主要计量基准：{s['basis_zh']}。{PERCENT_RULE_ZH}", "body"))
    doc.add(Para(PERCENT_RULE_EN, "en"))
    rows = final["rows"]
    # a species flagged with one confirmed charge state goes to its own table together with its
    # adduct-form sub-rows (the rows that follow it up to the next species)
    main_rows, single_rows, in_single = [], [], False
    for r in rows:
        if r["row_kind"] == "species":
            in_single = NO_SECOND_FLAG in _flags(r)
        (single_rows if in_single else main_rows).append(r)
    single = [r for r in single_rows if r["row_kind"] == "species"]
    cols, ref = ctx["columns"], ctx["review_heading"]
    doc.add(_species_table(bundle, final, main_rows, cols, ref))
    if single:
        doc.add(Heading(3, "仅一个确认电荷态的物种（另列）"))
        pct = sum(r.get("percent_software") or 0.0 for r in single)
        doc.add(Para(f"{len(single)} 个物种（占软件 % 的 {fmt(pct, 2)} %）只有一个确认的电荷态，"
                     "多电荷类分子通常不凭一个电荷态计入结果。它们在此单列供审阅，"
                     "仍按上述规则计入「最终 %」（除非审阅设定不计入）。", "small"))
        doc.add(Para(f"{len(single)} species have fewer than two charge states confirmed as "
                     f"their own (flag {NO_SECOND_FLAG}); listed apart for review and counted "
                     "unless the review excludes them.", "en"))
        doc.add(_species_table(bundle, final, single_rows, cols, ref))


def _sec_review(doc: Document, heading: str, ctx: dict) -> None:
    final = ctx["final"]
    s, rows = final["summary"], final["rows"]
    doc.add(Heading(1, heading))
    decided = [r for r in rows if r["row_kind"] == "species"
               and (r["verdict"] is not None or r["comment"] or r["include_source"] == "review"
                    or r["charge_verdicts"] or r.get("mark_notes_zh"))]
    if decided:
        doc.add(Table(["编号", "物种", "质量 (Da)", "审阅结论", "电荷态结论", "计入总量", "备注",
                       "时间"],
                      [[str(r["species_id"]), _name(r), fmt(r.get("mass"), 2),
                        r["verdict_zh"], r["charge_verdicts_zh"] or "—",
                        r["include_in_total_zh"] + ("（审阅设定）" if r["include_source"] == "review"
                                                    else ""),
                        "；".join(t for t in (r["comment"], r.get("mark_notes_zh")) if t) or "—",
                        (r.get("decided_at") or "")[:19].replace("T", " ")]
                       for r in decided],
                      widths=[0.6, 1.6, 1.2, 0.9, 1.6, 1.1, 3.0, 1.4],
                      row_styles=["rejected" if r["verdict"] == "rejected" else ""
                                  for r in decided],
                      align=["r", "l", "r", "l", "l", "l", "l", "l"]))
    else:
        doc.add(Para("尚无审阅结论。所有物种按「未审」列出，并按默认规则计入总量。", "note"))
    if s.get("unmatched_zh"):
        doc.add(Para(s["unmatched_zh"], "warn"))
    run_notes = s.get("run_notes") or {}
    if run_notes:
        texts = {j.get("code"): j.get("text_zh") or "" for j in
                 ctx["bundle"].get("run_judgements") or []}
        doc.add(Heading(2, "对运行判别意见的备注"))
        doc.add(Table(["判别意见", "备注"],
                      [[f"{code} {texts.get(code, '')}".strip(), note]
                       for code, note in sorted(run_notes.items())],
                      widths=[5.0, 5.0]))


def _sec_judgements(doc: Document, heading: str, ctx: dict) -> None:
    bundle = ctx["bundle"]
    doc.add(Heading(1, heading))
    any_j = False
    for r in ctx["final"]["rows"]:
        if r["row_kind"] != "species":
            continue
        sp = species_of(bundle, r["species_id"])
        js = sp.get("judgements") or []
        if not js:
            continue
        any_j = True
        jnotes = decision_of(ctx["review"], r["species_id"]).get("judgement_notes") or {}
        doc.add(Para(f"#{r['species_id']} {_name(r)}（{fmt(r.get('mass'), 2)} Da）", "strong"))
        for j in js:
            doc.add(Para(f"[{LEVEL_ZH.get(j.get('level'), '提示')}] {j.get('text_zh') or ''}",
                         "bullet"))
            if j.get("text_en"):
                doc.add(Para(j["text_en"], "en"))
            if jnotes.get(j.get("code")):
                doc.add(Para(f"审阅备注：{jnotes[j['code']]}", "note"))
    if not any_j:
        doc.add(Para("软件没有给出逐物种的判别意见。", "note"))


def _sec_species_pages(doc: Document, heading: str, ctx: dict) -> None:
    bundle, review, final, options = ctx["bundle"], ctx["review"], ctx["final"], ctx["options"]
    ids = select_species(bundle, final, review, options)
    doc.add(PageBreak(), Heading(1, heading))
    sel = options.get("species_pages", "default")
    doc.add(Para(f"本节包括 {len(ids)} 个物种"
                 + ("（已审、需关注及面积最大的前 20 个）" if sel in (None, "default") else "")
                 + "。", "small"))
    by_id = {str(r["species_id"]): r for r in final["rows"] if r["row_kind"] == "species"}
    for i, sid in enumerate(ids):
        _species_page(doc, bundle, review, final, by_id[str(sid)], ctx["figures"], ctx["dpi"],
                      first=i == 0)


def _sec_notes(doc: Document, heading: str, ctx: dict) -> None:
    doc.add(PageBreak(), Heading(1, heading))
    notes = list(ctx["review"].get("notes") or [])
    if notes:
        doc.add(Table(["范围", "物种", "图", "位置", "内容", "时间"],
                      [["自由浏览" if n.get("scope") == "viewer" else "物种",
                        str(n.get("species_id")) if n.get("species_id") is not None else "—",
                        PLOT_ZH.get(n.get("plot"), n.get("plot") or "—"),
                        _note_pos(n),
                        str(n.get("text") or ""), str(n.get("created_at") or "")[:19]
                        .replace("T", " ")] for n in notes],
                      widths=[0.9, 0.7, 0.9, 1.6, 4.2, 1.5]))
    else:
        doc.add(Para("没有人工标注。", "note"))
    manual = ctx["final"]["summary"].get("manual") or []
    if manual:
        doc.add(Heading(2, "手工计算记录"))
        doc.add(Table(["时间", "类型", "谱图", "内容", "结论", "备注"],
                      [[m["created_at"], m["kind_zh"], m["spectrum_zh"], m["content_zh"],
                        m["status_zh"] or "—", m["note"] or "—"] for m in manual],
                      widths=[1.4, 0.9, 1.7, 4.0, 0.8, 2.0]))


def _sec_method(doc: Document, heading: str, ctx: dict) -> None:
    bundle, software, run, options = ctx["bundle"], ctx["software"], ctx["run"], ctx["options"]
    doc.add(Heading(1, heading))
    vkv = [("lcmsdeconv", str(software.get("lcmsdeconv") or "—")),
           ("方法", (bundle.get("method") or {}).get("name") or "—"),
           ("方法文件写入版本", str(software.get("method_written_by") or "—"))]
    for k, v in (options.get("versions") or {}).items():
        vkv.append((str(k), str(v)))
    if run.get("n_scans") is not None:
        vkv.append(("扫描数", str(run.get("n_scans"))))
    if run.get("rt_range"):
        vkv.append(("保留时间范围", _x_text(run.get("rt_range")) + " min"))
    if run.get("mz_range"):
        vkv.append(("m/z 范围", _x_text(run.get("mz_range"))))
    if run.get("polarities"):
        vkv.append(("极性", "、".join("正" if p == 1 else "负" for p in run["polarities"])))
    timings = bundle.get("timings") or {}
    if timings.get("total_s") is not None:
        vkv.append(("处理时间", f"{fmt(timings['total_s'], 1)} s"))
    try:
        from .fonts import find_cjk_font, font_report

        vkv.append(("报告字体", font_report(find_cjk_font(truetype=True))))
    except Exception:  # no font: the PDF writer says so
        pass
    doc.add(KeyValue(vkv))
    settings = software.get("settings") or {}
    if settings:
        doc.add(Heading(3, "处理设置（results.json 的 software.settings）"))
        doc.add(Table(["设置", "值"], [[k, cell_text(k, v) or "—"] for k, v in settings.items()],
                      widths=[2.5, 3.0], font_size=7.5))
    if options.get("include_method_yaml") and (bundle.get("method") or {}).get("yaml"):
        doc.add(Heading(3, "方法文件 (YAML)"))
        for line in str(bundle["method"]["yaml"]).splitlines():
            doc.add(Para(line or " ", "code"))


_SECTION_WRITERS = {
    "sample": _sec_sample, "summary": _sec_summary, "chromatograms": _sec_chromatograms,
    "species": _sec_species, "review": _sec_review, "judgements": _sec_judgements,
    "species_pages": _sec_species_pages, "notes": _sec_notes, "method": _sec_method}


def _fingerprint(fp) -> str:
    if isinstance(fp, dict):
        fp = fp.get("sha256") or ""
    return str(fp or "") or "—"


def _flags(r: dict) -> list:
    f = r.get("flags") or []
    return f if isinstance(f, (list, tuple)) else [x.strip() for x in str(f).split(";")]


def _name(r: dict) -> str:
    n = str(r.get("name") or "").strip()
    return n or "—"


def _sample_section(doc: Document, final: dict) -> None:
    spec, target, match = final.get("sample"), final.get("target"), final.get("match")
    if not spec and not target:
        doc.add(Para("未填写样品信息（目标分子）。填写后，报告会给出理论值、与各物种的比对和理论同位素包络。",
                     "note"))
        return
    rows = []
    for k, v in (spec or {}).items():
        if v in (None, "", {}, []):
            continue
        rows.append((SPEC_ZH.get(k, k), spec_value_text(k, v)))
    if rows:
        doc.add(Heading(3, "样品信息"), KeyValue(rows))
    if not target:
        return
    if not target.get("ok"):
        doc.add(Para("样品信息有误，无法计算理论值：" + "；".join(target.get("errors_zh") or []),
                     "warn"))
        return
    def da(v, nd):  # a mass-only target (an end group given by its mass) has one kind
        return "—" if v is None else f"{fmt(v, nd)} Da"

    mass_only = bool((target.get("details") or {}).get("part_formula"))
    kv = [("分子式", target.get("formula")
           or ("—（端基只给出质量，没有分子式）" if mass_only else "—")),
          ("单同位素质量", da(target.get("mono_mass"), 4)),
          ("平均质量", da(target.get("average_mass"), 2)),
          ("最高丰度质量", da(target.get("most_abundant_mass"), 4))]
    ref = (target.get("details") or {}).get("reference")
    if isinstance(ref, dict) and ref.get("mass") is not None:
        kind = {"mono": "单同位素", "average": "平均"}.get(ref.get("kind"), "")
        kv.append(("文献质量", f"{fmt(ref['mass'], 4)} Da（{kind}），计算值减文献值 "
                              f"{fmt(ref.get('delta_da'), 2)} Da"))
    doc.add(Heading(3, "理论值（计算值，仅供比对）"), KeyValue(kv))
    if target.get("description_zh"):
        doc.add(Para(target["description_zh"], "small"))
    for w in target.get("warnings_zh") or ():
        doc.add(Para(w, "warn"))
    rel = target.get("related") or []
    if rel:
        doc.add(Table(["相关产物（计算值，仅供比对）", "Δ (Da)", "单同位素质量 (Da)",
                       "平均质量 (Da)", "说明"],
                      [[r.get("label_zh") or "", _related_delta(r),
                        fmt(r.get("mono_mass"), 4), fmt(r.get("average_mass"), 2),
                        _related_note(r)] for r in rel],
                      widths=[2.6, 1.0, 1.4, 1.4, 3.0],
                      align=["l", "r", "r", "r", "l"]))
    if match is not None:
        ms = match.get("matches") or []
        if ms:
            doc.add(Heading(3, "与各物种的比对"))
            doc.add(Table(["物种", "比对对象", "质量类型", "实测 (Da)", "理论 (Da)", "Δ (Da)", "Δ (ppm)"],
                          [[f"#{m.get('species_id')} {m.get('species_name') or ''}".strip(),
                            m.get("label_zh") or "",
                            {"mono": "单同位素", "average": "平均"}.get(m.get("basis"), ""),
                            fmt(m.get("species_mass"), 4), fmt(m.get("theoretical_mass"), 4),
                            fmt(m.get("delta_da"), 4), fmt(m.get("delta_ppm"), 1)] for m in ms],
                          widths=[1.8, 2.2, 1.0, 1.4, 1.4, 1.0, 0.9],
                          align=["l", "l", "l", "r", "r", "r", "r"]))
        _distributions(doc, match)
        for n in match.get("notes_zh") or ():
            doc.add(Para(n, "note"))


def _distributions(doc: Document, match: dict) -> None:
    """The payload (DAR) and glycoform distributions a protein target's match gives: the share of
    each form among the species matched, and the average DAR."""
    dar = match.get("dar")
    if isinstance(dar, dict) and dar.get("distribution"):
        doc.add(Heading(3, "载荷分布（DAR）"))
        doc.add(Table(["载荷数（n）", "相对量", "占比 (%)"],
                      [[str(d.get("n")), fmt(d.get("amount"), 1), fmt(d.get("percent"), 1)]
                       for d in dar["distribution"]],
                      widths=[1.6, 1.6, 1.4], align=["r", "r", "r"]))
        doc.add(Para(f"平均载荷数（DAR）{fmt(dar.get('average'), 2)}；{dar.get('basis_zh') or ''}。"
                     "还原后分别测定轻重链时，整体 DAR 为各链平均值之和（IgG：2×轻链 + 2×重链）。",
                     "small"))
    gly = match.get("glycoforms")
    if isinstance(gly, dict) and gly.get("distribution"):
        doc.add(Heading(3, "糖型分布"))
        doc.add(Table(["糖型", "相对量", "占比 (%)"],
                      [[str(d.get("label")), fmt(d.get("amount"), 1), fmt(d.get("percent"), 1)]
                       for d in gly["distribution"]],
                      widths=[2.4, 1.6, 1.4], align=["l", "r", "r"]))
        doc.add(Para(f"{gly.get('basis_zh') or ''}。", "small"))


def _related_note(r: dict) -> str:
    """What a related product's row says beside its masses: why it is expected (``basis_zh``)
    and which other products MS1 cannot tell it apart from (``isobaric_zh``)."""
    return "；".join(x for x in (r.get("basis_zh"), r.get("isobaric_zh")) if x)


def _related_delta(r: dict) -> str:
    """A related product's change: the monoisotopic one, else the average one (marked)."""
    if r.get("delta") is not None:
        return fmt(r.get("delta"), 4)
    if r.get("delta_average") is not None:
        return f"{fmt(r.get('delta_average'), 2)}（平均）"
    return "—"


def _peak_table(doc: Document, t: dict) -> None:
    cols = t.get("columns") or []
    keys = [(c.get("key"), c.get("zh") or c.get("en") or c.get("key")) if isinstance(c, dict)
            else (c[0], c[1]) for c in cols]
    if not keys and t.get("rows"):
        keys = [(k, k) for k in t["rows"][0]]
    rows = t.get("rows") or []
    if not rows:
        return
    nd = {"rt": 3, "start": 3, "end": 3, "area": 1, "height": 1, "width_half": 4, "area_pct": 3,
          "tailing": 2, "reading_pct": 3}
    doc.add(Heading(3, f"峰表：{t.get('name') or ''}"))
    doc.add(Table([h for _, h in keys],
                  [[fmt(r.get(k), nd[k]) if k in nd else cell_text(k, r.get(k)) or "—"
                    for k, _ in keys] for r in rows],
                  align=["l" if k in ("code", "note", "counted", "name") else "r"
                         for k, _ in keys],
                  row_styles=["main" if r.get("is_main") else "" for r in rows]))


def _species_table(bundle: dict, final: dict, rows: list[dict],
                   columns: list[str] | None = None, review_heading: str | None = "五、审阅结论与备注"
                   ) -> Table:
    """The species table of ``rows`` with the template's ``columns`` (default: every one); the
    sample comparison only where the sample information gave something to compare with.
    ``review_heading``: the heading the note on shortened comments names (None: the report has
    no review section)."""
    target = final.get("match") is not None
    spec = {k: (h, w, a) for k, h, w, a in SPECIES_COLUMNS}
    spec["area"] = (f"面积（{_short_basis(final)}）", *spec["area"][1:])
    spec["percent_final"] = (PERCENT_FINAL_LABEL, *spec["percent_final"][1:])
    keys = [k for k in (columns or [k for k, *_ in SPECIES_COLUMNS]) if k != "target" or target]
    out, styles = [], []
    for r in rows:
        form = r["row_kind"] == "form"
        sp = species_of(bundle, r["species_id"]) if not form else {}
        m = ""
        if target and not form:
            m = r.get("target_match") or ""
            if m and r.get("target_delta_da") is not None:
                m += f"（{float(r['target_delta_da']):+.2f} Da）"
        cell = {
            "id": "" if form else str(r["species_id"]),
            "name": ("└ " + _name(r).strip()) if form else _name(r),
            "mass": fmt(r.get("mass"), 2),
            "rt": fmt(r.get("rt"), 3),
            "area": fmt(r.get("area_all_forms") if form else r.get("area_basis"), 0),
            "percent_software": fmt(r.get("percent_merged") if form
                                    else r.get("percent_software"), 3),
            "percent_final": "" if form else (fmt(r["percent_final"], 3)
                                              if r["percent_final"] is not None else "不计入"),
            "charges": "" if form else str(r.get("charges") or "—"),
            "judgement": "" if form else _judgement_cell(sp),
            "verdict": "" if form else r["verdict_zh"],
            "include": "" if form else r["include_in_total_zh"],
            "target": m,
            "comment": (r.get("annotation") or "") if form else _short(r["comment"] or ""),
        }
        out.append([cell[k] for k in keys])
        styles.append("form" if form else "rejected" if r["verdict"] == "rejected"
                      else "muted" if not r["include_in_total"] else
                      "main" if "main component" in str(r.get("annotation") or "") else "")
    note = "删除线：审阅否决；灰色：不计入总量；└ 开头的行为加合物形式子行（不单独计入）。"
    if "comment" in keys:
        note += (f"备注超过 {COMMENT_IN_TABLE} 字时此表只列开头"
                 + (f"，全文见「{review_heading}」。" if review_heading else "。"))
    return Table([spec[k][0] for k in keys], out, widths=[spec[k][1] for k in keys],
                 row_styles=styles, align=[spec[k][2] for k in keys], notes=[note],
                 font_size=7.5)


def _short(text: str, n: int | None = None) -> str:
    """``text`` cut to its first ``n`` characters (default :data:`COMMENT_IN_TABLE`) and '…'."""
    n = n or COMMENT_IN_TABLE
    text = str(text)
    return text if len(text) <= n else text[:n].rstrip() + "…"


def _short_basis(final: dict) -> str:
    return "全部形式" if final["basis"]["merged"] else "基本形式"


def _species_page(doc: Document, bundle: dict, review: dict, final: dict, r: dict,
                  figures: bool, dpi, first: bool = False) -> None:
    sid = r["species_id"]
    sp = species_of(bundle, sid)
    doc.add(None if first else PageBreak(),
            Heading(2, f"物种 #{sid} {_name(r)}（{fmt(r.get('mass'), 2)} Da）"))
    mt = {"mono": "单同位素", "average": "平均"}.get(sp.get("mass_type") or r.get("mass_type"), "")
    kv = [("质量", f"{fmt(sp.get('mass', r.get('mass')), 4)} Da" + (f"（{mt}）" if mt else "")),
          ("单同位素 / 平均质量", f"{fmt(sp.get('mass_mono', r.get('mass_mono')), 4)} / "
                             f"{fmt(sp.get('mass_average', r.get('mass_average')), 2)} Da"),
          ("保留时间", f"顶点 {fmt(sp.get('rt_apex', r.get('rt')), 3)} min，积分 "
                   f"{fmt(sp.get('rt_start'), 3)}–{fmt(sp.get('rt_end'), 3)} min"),
          ("面积（主要基准）", fmt(r.get("area_basis"), 1)),
          ("软件 %（基本形式 / 全部形式）",
           f"{fmt(r.get('percent_base'), 3)} / {fmt(r.get('percent_merged'), 3)}"),
          (PERCENT_FINAL_LABEL, fmt(r.get("percent_final"), 3) if r.get("percent_final")
           is not None else "不计入"),
          ("电荷态（已列出 / 未确认）",
           f"{_zlist(sp.get('charges_listed')) or r.get('charges') or '—'} / "
           f"{_zlist(sp.get('charges_unconfirmed')) or r.get('charges_unconfirmed') or '—'}"),
          ("加合物", adducts_text(sp.get("adduct_fractions") or r.get("adducts")) or "—"),
          ("审阅结论", r["verdict_zh"]),
          ("电荷态结论", r["charge_verdicts_zh"] or "—"),
          ("计入总量", r["include_in_total_zh"] + ("（审阅设定）" if r["include_source"] == "review"
                                               else "（默认规则）")),
          ("备注", r["comment"] or "—")]
    if r.get("target_match"):
        kv.append(("样品比对", f"{r['target_match']}，Δ {fmt(r.get('target_delta_da'), 4)} Da"
                           f"（{fmt(r.get('target_delta_ppm'), 1)} ppm）"))
    flags = _flags(r)
    if flags:
        kv.append(("标记（原文）", "; ".join(str(f) for f in flags)))
    doc.add(KeyValue(kv))
    if figures and sp.get("view"):
        from .figures import render, species_eic_figure, species_spectrum_figure

        doc.add(Figure(render(species_eic_figure(bundle, sid, review), "png", dpi),
                       f"图：物种 #{sid} 的 UV、TIC、各电荷态 EIC 与去卷积 EIC（灰色阴影为积分窗口）",
                       width_cm=16.0))
        doc.add(Figure(render(species_spectrum_figure(bundle, sid, review, final.get("target"),
                                                      final.get("match")), "png", dpi),
                       f"图：物种 #{sid} 的质谱、电荷梳与最强电荷态放大"
                       + ("（橙色为理论同位素包络）" if r.get("target_match") else ""),
                       width_cm=16.0))
    states = (sp.get("view") or {}).get("states") or []
    if states:
        check = sp.get("charge_check") if isinstance(sp.get("charge_check"), dict) else {}
        cstates = (check or {}).get("states") or {}
        ref = (check or {}).get("reference_charge")
        zv = {str(k): v for k, v in (r.get("charge_verdicts") or {}).items()}
        cnotes = {str(k): v for k, v in
                  (decision_of(review, sid).get("charge_notes") or {}).items()}
        trows = []
        for st in states:
            z = st.get("z")
            c = cstates.get(str(z)) or {}
            cs = CHECK_STATUS_ZH.get(c.get("status"), c.get("status") or "—")
            if ref is not None and str(ref) == str(z):
                cs = "参照" + ("" if cs in ("—", "参照") else f"（{cs}）")
            trows.append([str(z), fmt(st.get("mz"), 4), f"{fmt(st.get('mz_lo'), 3)}–"
                          f"{fmt(st.get('mz_hi'), 3)}",
                          STATE_STATUS_ZH.get(st.get("status"), st.get("status") or "—"), cs,
                          str(c.get("reason") or ""),
                          "；".join(t for t in (VERDICT_ZH.get(zv.get(str(z)), "")
                                               if zv.get(str(z)) else "",
                                               cnotes.get(str(z)) or "") if t) or "—"])
        doc.add(Table(["z", "m/z", "EIC 范围 (m/z)", "软件状态", "同位素峰检验", "原因（原文）",
                       "审阅结论与备注"], trows, widths=[0.4, 1.1, 1.8, 0.8, 1.0, 3.0, 0.8],
                      align=["r", "r", "r", "l", "l", "l", "l"], font_size=7.0))
    js = sp.get("judgements") or []
    jnotes = decision_of(review, sid).get("judgement_notes") or {}
    if js:
        doc.add(Heading(3, "软件判别意见"))
        for j in js:
            doc.add(Para(f"[{LEVEL_ZH.get(j.get('level'), '提示')}] {j.get('text_zh') or ''}",
                         "bullet"))
            if j.get("text_en"):
                doc.add(Para(j["text_en"], "en"))
            if jnotes.get(j.get("code")):
                doc.add(Para(f"审阅备注：{jnotes[j['code']]}", "note"))
    notes = [n for n in (review or {}).get("notes") or ()
             if str(n.get("species_id")) == str(sid)]
    if notes:
        doc.add(Heading(3, "标注"))
        for n in notes:
            where = PLOT_ZH.get(n.get("plot"), n.get("plot") or "")
            doc.add(Para(f"{where} {_x_text(n.get('x'))}：{n.get('text') or ''}", "bullet"))


def _note_pos(n: dict) -> str:
    # a spectrum note of the free viewer also names the spectrum it was made on
    if n.get("plot") == "spectrum":
        return _x_text(n.get("x")) + " m/z" + spectrum_source_zh(n)
    return _x_text(n.get("x")) + " min"


def _zlist(v) -> str:
    if not v:
        return ""
    if isinstance(v, (list, tuple)):
        return ", ".join(str(z) for z in v)
    return str(v)


# ------------------------------------------------------------------ HTML
_CSS = """
body{font:14px/1.6 "Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif;color:#1a1a1a;
background:#fff;margin:0;padding:24px 32px;max-width:1100px}
h1{font-size:22px}h2{font-size:17px;border-bottom:1px solid #ddd;padding-bottom:3px;margin-top:28px}
h3{font-size:15px}h4{font-size:14px}
table{border-collapse:collapse;margin:6px 0 10px;font-size:12px}
th,td{border:1px solid #ccc;padding:3px 6px;vertical-align:top}th{background:#f1f3f5}
td.r{text-align:right}td.c{text-align:center}tr.rejected td{text-decoration:line-through;color:#868e96}
tr.form td,tr.muted td{color:#868e96}tr.main td{font-weight:600}
table.kv th{text-align:left;font-weight:600;width:14em}
p.en,p.small{font-size:12px;color:#495057}p.en{color:#868e96}p.note{color:#868e96}
p.warn{background:#fef3c7;color:#92400e;padding:4px 8px;border-left:3px solid #b45309}
p.code{font-family:monospace;font-size:11px;margin:0;white-space:pre}
p.strong{font-weight:600}figure{margin:8px 0}figure img{max-width:100%}
figcaption{font-size:12px;color:#495057}hr.pb{border:0;border-top:1px dashed #ddd;margin:24px 0}
@media print{hr.pb{page-break-after:always;border:0}}
"""


def render_html(doc: Document) -> str:
    """The document as one self-contained HTML page (figures embedded): the preview, and the
    print fallback."""
    e = escape
    out = ["<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">",
           f"<title>{e(doc.title)}</title><style>{_CSS}</style></head><body>"]
    if doc.meta.get("header"):
        out.append(f"<p class=\"small\">{e(doc.meta['header'])}</p>")
    for b in doc.blocks:
        if isinstance(b, Heading):
            lv = min(4, b.level + 1)
            out.append(f"<h{lv}>{e(b.text)}</h{lv}>")
        elif isinstance(b, Para):
            out.append(f"<p class=\"{e(b.style)}\">{'· ' if b.style == 'bullet' else ''}"
                       f"{e(b.text).replace(chr(10), '<br>')}</p>")
        elif isinstance(b, KeyValue):
            out.append("<table class=\"kv\">" + "".join(
                f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in b.rows) + "</table>")
        elif isinstance(b, Table):
            head = "".join(f"<th>{e(c)}</th>" for c in b.columns)
            body = []
            for i, r in enumerate(b.rows):
                cls = (b.row_styles or [""] * len(b.rows))[i] or ""
                tds = "".join(f"<td class=\"{(b.align or [])[j] if j < len(b.align or []) else ''}"
                              f"\">{e(c)}</td>" for j, c in enumerate(r))
                body.append(f"<tr class=\"{cls}\">{tds}</tr>")
            out.append(f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}"
                       "</tbody></table>")
            for n in b.notes:
                out.append(f"<p class=\"small\">{e(n)}</p>")
        elif isinstance(b, Figure):
            src = "data:image/png;base64," + base64.b64encode(b.png).decode()
            out.append(f"<figure><img src=\"{src}\" alt=\"{e(b.caption)}\">"
                       f"<figcaption>{e(b.caption)}</figcaption></figure>")
        elif isinstance(b, PageBreak):
            out.append("<hr class=\"pb\">")
    if doc.meta.get("footer"):
        out.append(f"<p class=\"small\">{e(doc.meta['footer'])}</p>")
    out.append("</body></html>")
    return "\n".join(out)
